"""Gizli bilgi süzgeci — G-SEC ölçüt (c) (ADR-013) ve gizli bilgi taraması (B1, ADR-026) için TEK kalıp kaynağı.

Pano her değişiklikte süzgeçsiz `memory/jarvis.db` `clipboard_history`'ye yazılıyor, `clipboard_get` ham panoyu
bulut LLM'e veriyordu (parolalar dahil). Bu modül:

- `classify(text)` → gizli bilgi türü ya da "" (bütün metin tek başına gizli mi: anahtar, IBAN, kart, TC, parola),
- `redact(text)` → metin içindeki yapısal gizlileri `[gizli: tür]` ile değiştirir,
- `findings(text)` → (tür, başlangıç) listesi — tarayıcı için; gizli METNİ asla döndürmez.

Kontrol toplamlı kalıplar (IBAN mod-97, kart Luhn, TC kimlik algoritması) yanlış pozitifi düşürür.
Parola sezgisi yalnız "bütün pano tek parça" durumunda uygulanır (metin içinde kod/kimlikleri bozmasın).
"""
from __future__ import annotations

import re

# --- yapısal anahtarlar (metin içinde de aranır) ---
_KEY_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("özel anahtar", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z ]*PRIVATE KEY-----|$)")),
    ("api anahtarı", re.compile(r"\b(?:sk-(?:proj-|ant-)?[A-Za-z0-9_\-]{16,}|gsk_[A-Za-z0-9]{16,}|"
                                r"AIza[A-Za-z0-9_\-]{30,}|ghp_[A-Za-z0-9]{30,}|gho_[A-Za-z0-9]{30,}|"
                                r"github_pat_[A-Za-z0-9_]{30,}|xox[abprs]-[A-Za-z0-9\-]{10,}|"
                                r"AKIA[0-9A-Z]{16}|hf_[A-Za-z0-9]{30,})")),
    ("token", re.compile(r"\bBearer\s+[A-Za-z0-9._\-]{16,}|\beyJ[A-Za-z0-9_\-]{8,}\.eyJ[A-Za-z0-9_\-]{8,}\."
                         r"[A-Za-z0-9_\-]{8,}")),
    ("parola alanı", re.compile(r"(?i)\b(?:password|passwd|pwd|şifre|sifre|parola|api[_-]?key|secret|token)"
                                r"\s*[:=]\s*\S{4,}")),
]
_IBAN_RE = re.compile(r"\b[A-Z]{2}\d{2}(?:[ ]?[A-Z0-9]){11,30}\b")
_CARD_RE = re.compile(r"\b(?:\d[ -]?){13,19}\b")
_TC_RE = re.compile(r"\b[1-9]\d{10}\b")


def _iban_ok(s: str) -> bool:
    s = s.replace(" ", "").upper()
    if not (15 <= len(s) <= 34):
        return False
    moved = s[4:] + s[:4]
    digits = "".join(str(int(c, 36)) for c in moved)
    return int(digits) % 97 == 1


def _luhn_ok(s: str) -> bool:
    d = [int(c) for c in re.sub(r"\D", "", s)]
    if not (13 <= len(d) <= 19) or len(set(d)) == 1:
        return False
    total = 0
    for i, n in enumerate(reversed(d)):
        if i % 2:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0


def _tc_ok(s: str) -> bool:
    d = [int(c) for c in s]
    if len(d) != 11 or d[0] == 0:
        return False
    d10 = ((sum(d[0:9:2]) * 7) - sum(d[1:8:2])) % 10
    return d10 == d[9] and sum(d[:10]) % 10 == d[10]


def _password_like(t: str) -> bool:
    """Bütün metin tek parça ve parola gibi mi? (boşluksuz, 8–64, ≥3 karakter sınıfı, URL/yol/e-posta değil)"""
    if not (8 <= len(t) <= 64) or re.search(r"\s", t):
        return False
    if re.match(r"^(?:https?://|www\.|[A-Za-z]:[\\/]|/|\\\\)", t) or "@" in t and "." in t.split("@")[-1]:
        return False
    classes = sum(bool(re.search(p, t)) for p in (r"[a-zçğıöşü]", r"[A-ZÇĞİÖŞÜ]", r"\d", r"[^\w]"))
    return classes >= 3


def findings(text: str) -> list[tuple[str, int]]:
    """(tür, başlangıç konumu) — gizli metni İÇERMEZ."""
    t = str(text or "")
    out: list[tuple[str, int]] = []
    for kind, rx in _KEY_PATTERNS:
        out += [(kind, m.start()) for m in rx.finditer(t)]
    out += [("IBAN", m.start()) for m in _IBAN_RE.finditer(t) if _iban_ok(m.group())]
    out += [("kart numarası", m.start()) for m in _CARD_RE.finditer(t) if _luhn_ok(m.group())]
    out += [("TC kimlik", m.start()) for m in _TC_RE.finditer(t) if _tc_ok(m.group())]
    return sorted(out, key=lambda x: x[1])


def classify(text: str) -> str:
    """Metin (pano) gizli bilgi içeriyor mu? Tür ya da ""."""
    t = str(text or "").strip()
    if not t:
        return ""
    f = findings(t)
    if f:
        return f[0][0]
    return "parola benzeri" if _password_like(t) else ""


# --- 6l: Lucy's own API token (the key that separates Eray from his tools on this PC) ---
_TOKEN_MASK = "[GİZLİ]"
_TOKEN_QS = re.compile(r"(?i)(\btoken=)[A-Za-z0-9_\-%.~]{8,}")
_TOKEN_HDR = re.compile(r"(?i)(x-jarvis-token[\"']?\s*[:=]\s*[\"']?)[A-Za-z0-9_\-%.~]{8,}")


def redact_token(text: str) -> str:
    """Mask the API token in `text`: the exact current value (wherever it appears) and any `token=<value>` /
    `X-Jarvis-Token: <value>` shape. Cheap, never raises; the one filter every log sink and every tool result that
    reaches a model passes through (6l)."""
    t = str(text or "")
    if not t:
        return t
    try:
        from core import api_auth

        tok = api_auth.known_token()
        if len(tok) >= 8 and tok in t:
            t = t.replace(tok, _TOKEN_MASK)
    except Exception:  # noqa: BLE001, S110 — a filter never breaks logging (and must not log from inside the log path)
        pass
    try:   # 6m: the per-process "typed in Lucy's own window" secret is masked like the token (it should never get here)
        from core import local_session

        sec = local_session.known_secret()
        if len(sec) >= 8 and sec in t:
            t = t.replace(sec, _TOKEN_MASK)
    except Exception:  # noqa: BLE001, S110 — same rule as above
        pass
    t = _TOKEN_QS.sub(lambda m: m.group(1) + _TOKEN_MASK, t)
    return _TOKEN_HDR.sub(lambda m: m.group(1) + _TOKEN_MASK, t)


def mask_result(res):
    """6l: a tool result on its way to a model / the next step: the API token is masked in it, whatever shape (plain text,
    a `Parcali` keeping its guide/data split, a dict/list of text). Anything else passes unchanged."""
    try:
        if isinstance(res, str):
            parts = getattr(res, "parcalar", None)
            if parts is not None:
                new = tuple((v, redact_token(t)) for v, t in parts)
                return type(res)(new) if new != tuple(parts) else res
            masked = redact_token(res)
            return masked if masked != res else res
        if isinstance(res, dict):
            return {k: mask_result(v) for k, v in res.items()}
        if isinstance(res, (list, tuple)):
            return type(res)(mask_result(v) for v in res)
    except Exception:  # noqa: BLE001, S110 — masking never breaks a tool call; the unmasked value is returned as before
        pass
    return res


def redact(text: str) -> str:
    """Metin içindeki gizlileri `[gizli: tür]` yap. Bütün metin parola benzeriyse tamamı gizlenir."""
    t = redact_token(str(text or ""))
    if _password_like(t.strip()):
        return "[gizli: parola benzeri]"
    for kind, rx in _KEY_PATTERNS:
        t = rx.sub(f"[gizli: {kind}]", t)
    t = _IBAN_RE.sub(lambda m: "[gizli: IBAN]" if _iban_ok(m.group()) else m.group(), t)
    t = _CARD_RE.sub(lambda m: "[gizli: kart numarası]" if _luhn_ok(m.group()) else m.group(), t)
    t = _TC_RE.sub(lambda m: "[gizli: TC kimlik]" if _tc_ok(m.group()) else m.group(), t)
    return t
