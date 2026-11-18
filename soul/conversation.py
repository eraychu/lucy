"""Konuşma durumu: çeşitlilik + takılma izni (docs/LUCY_KARAKTER_PLANI.md §2.1–2.2).

İLKE: Bu modül Lucy'ye CÜMLE yazmaz. Yalnız gerçek durumu bildirir:
  * Lucy'nin kendi son cümlelerinden çıkan konuşma alışkanlıkları ("son 4 cevabının 3'ü soruyla bitti").
  * Eray'ın son mesajından, saatten, bağdan ve Lucy'nin öfkesinden çıkan TAKILMA İZNİ (açık/ölçülü/kapalı).
Ne söyleneceğine LLM karar verir; kod yalnız neyin uygun olduğunu söyler.
"""
from __future__ import annotations

import re
import time
from collections import Counter

_WORD_RE = re.compile(r"[0-9a-zçğıöşüâîû']+")
_TAG_RE = re.compile(r"\[[^\[\]\n]{1,80}\]")

# Eray'ın gerçekten zor bir anda olduğunu gösteren ifadeler (takılma KAPANIR).
_DISTRESS_RE = re.compile(
    r"(yoruldum|yorgunum|bitkinim|moral(im)? (bozuk|sıfır)|üzgünüm|üzüldüm|çok kötüyüm|kötü hissed|"
    r"ağlıyorum|ağladım|hastayım|ateşim|başım (çok )?ağrıyor|midem|stres(liyim)?|panik|kaygı|"
    r"canım yanıyor|sıkıntıdayım|yalnız hissed|kimse yok|vefat|öldü|kaybettim|ayrıldık|kalbim kırıldı|"
    r"sınavdan kaldım|kovuldum)",
    re.IGNORECASE,
)
# Ciddi/teknik dert: takılma ÖLÇÜLÜ (yardım önce gelir).
_SERIOUS_RE = re.compile(r"(acil|hemen lazım|çalışmıyor|bozuldu|hata veriyor|sınav(ım)? (yarın|bugün)|teslim)",
                         re.IGNORECASE)


def _clean(text: str) -> str:
    return " ".join(_TAG_RE.sub(" ", str(text or "")).split())


def _first_word(text: str) -> str:
    ws = _WORD_RE.findall(_clean(text).casefold())
    return ws[0] if ws else ""


def variety_line(recent_lines, window: int = 5) -> str:
    """Lucy'nin kendi son cümlelerinden konuşma alışkanlığı uyarısı (gerekmiyorsa boş)."""
    lines = [_clean(x) for x in list(recent_lines or [])[-window:] if _clean(x)]
    if len(lines) < 3:
        return ""
    notes = []
    q = sum(1 for x in lines if x.rstrip().endswith("?"))
    if q >= max(2, len(lines) // 2 + 1):
        notes.append(f"son {len(lines)} cevabının {q}'i soruyla bitti; bu turda soru sormak zorunda değilsin")
    openers = Counter(w for w in (_first_word(x) for x in lines) if w)
    rep = [w for w, n in openers.most_common() if n >= 2]
    if rep:
        notes.append("art arda aynı açılışı kullandın (" + ", ".join(rep[:3]) + "); başka türlü başla")
    phrases = Counter()
    for x in lines:
        ws = _WORD_RE.findall(x.casefold())
        phrases.update({" ".join(ws[i:i + 3]) for i in range(len(ws) - 2)})
    stale = [p for p, n in phrases.most_common(3) if n >= 2]
    if stale:
        notes.append("tekrarladığın kalıp: «" + "», «".join(stale[:2]) + "»")
    if not notes:
        return ""
    return "[KONUŞMA ÇEŞİTLİLİĞİ] " + "; ".join(notes) + ". Susmak ya da tek kelime de bir cevaptır."


def tease_license(user_text: str = "", *, bond: str = "new", anger: float = 0.0,
                  hour: int | None = None) -> tuple[str, str]:
    """(seviye, gerekçe). seviye: 'açık' | 'ölçülü' | 'kapalı'."""
    t = str(user_text or "")
    if _DISTRESS_RE.search(t):
        return "kapalı", "Eray zor bir anda görünüyor; dalga geçme, yanında ol"
    if anger >= 0.75:
        return "ölçülü", "çok kızgınsın; takılman acımasızlaşmasın"
    if _SERIOUS_RE.search(t):
        return "ölçülü", "ciddi/acil bir derdi var; önce yardım, takılma sonra ve hafif"
    h = time.localtime().tm_hour if hour is None else int(hour)
    if 2 <= h < 6:
        return "açık", "gece çok geç; uyumadığı için ona rahatça takılabilirsin"
    if bond in ("close", "partner"):
        return "açık", "aranız yakın; saçmaladığında dalga geç, zorbalayabilirsin"
    if bond == "friend":
        return "açık", "aranız ısındı; takılabilirsin ama dozunu kaçırma"
    return "ölçülü", "henüz çok yakın değilsiniz; hafif takıl"


def last_user_text() -> str:
    """Son kullanıcı mesajı (sohbet geçmişinden, salt okunur)."""
    try:
        from memory.database import get_history
        for m in reversed(get_history(limit=4)):
            if m.get("role") == "user":
                return str(m.get("content") or "")
    except Exception:  # noqa: BLE001 — veritabanı yoksa izin hesaplanır, metin boş sayılır
        return ""
    return ""


def prompt_lines(recent_lines, *, bond: str, anger: float, user_text: str | None = None) -> list[str]:
    """Bilinç bloğuna girecek satırlar."""
    level, why = tease_license(last_user_text() if user_text is None else user_text, bond=bond, anger=anger)
    out = [f"[TAKILMA İZNİ] {level} — {why}."]
    v = variety_line(recent_lines)
    if v:
        out.append(v)
    return out
