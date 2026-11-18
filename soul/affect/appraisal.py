"""Değerlendirme (appraisal) — olay → duygu etkisi + NEDEN (ADR-031).

Önceden duygu yalnız sayılardı; model "neden kızgınım" bilgisini göremiyor, sebep uyduruyordu
("yanağım yanıyor", "pokenin anlamı ne"). Burada her doğrulanmış olay Türkçe bir neden kaydı bırakır,
gerekirse kırgınlık defterine yazar. Sayısal eksen değişimleri `soul/mood.py` çekirdeğinde kalır; bu modül
o çekirdeğin veri sözlüğü üzerinde, onun kilidi altında çalışan saf yardımcılardır (tek depo, kopya yok).

Kod cümle yazmaz (ADR-010): buradaki metinler Lucy'nin söyleyeceği cümleler değil, modelin okuyacağı
durum/neden kayıtlarıdır. Deterministik, 0 token. Arayüz ileride ucuz modelle ton değerlendirmesine açıktır.
"""
from __future__ import annotations

import re
import threading
import time

from soul.affect import grievances as G

MAX_APPRAISALS = 40
MAX_TONE = 6

DATIVE = {"head": "başıma", "ear": "kulağıma", "cheek": "yanağıma", "face": "yüzüme", "chest": "göğsüme",
          "shoulder": "omzuma", "waist": "belime", "legs": "bacaklarıma", "body": "bana"}
ACCUSATIVE = {"head": "başımı", "ear": "kulağımı", "cheek": "yanağımı", "face": "yüzümü", "chest": "göğsümü",
              "shoulder": "omzumu", "waist": "belimi", "legs": "bacaklarımı", "body": "beni"}

LEAVING_RE = re.compile(
    r"(?<![a-zçğıöşü])(gidiyorum|geliyorum|birazdan|d[öo]nece[ğg]im|d[öo]nerim|[çc][ıi]k[ıi]yorum|"
    r"yeme[ğg]e|yemek yiy|uyuyorum|uyumaya|kalk[ıi]yorum|bekle beni|hemen gel|du[şs]a|tuvalet|"
    r"az sonra|biraz sonra|afk)", re.IGNORECASE)
TIRED_RE = re.compile(r"(?<![a-zçğıöşü])(yoruldum|yorgunum|bitkinim|uykum|[üu]zg[üu]n[üu]m|moralim|"
                      r"canım s[ıi]k|kafam [çc]ok dolu|ba[şs][ıi]m a[ğg]r|hastay[ıi]m|k[öo]t[üu]y[üu]m)",
                      re.IGNORECASE)

_PENDING_LOCK = threading.Lock()
_PENDING: list[dict] = []


def _now(now: float | None) -> float:
    return time.time() if now is None else float(now)


def _ring(data: dict, key: str, cap: int) -> list:
    v = data.get(key)
    if not isinstance(v, list):
        v = []
        data[key] = v
    del v[:-cap]
    return v


def record(data: dict, kind: str, cause: str, effect: str, weight: float = 0.5, now: float | None = None) -> dict:
    """Neden kaydı: "neden böyle hissediyorum"un kanıtı (son 40)."""
    rec = {"t": round(_now(now), 1), "kind": kind, "cause": str(cause)[:120], "effect": effect,
           "w": round(float(weight), 2)}
    ring = _ring(data, "appraisals", MAX_APPRAISALS)
    ring.append(rec)
    del ring[:-MAX_APPRAISALS]
    with _PENDING_LOCK:
        _PENDING.append(rec)
        del _PENDING[:-20]
    return rec


def drain() -> list[dict]:
    """Yayınlanmayı bekleyen değerlendirmeler (mood kilidi dışında AFFECT_CHANGED için)."""
    with _PENDING_LOCK:
        out = list(_PENDING)
        _PENDING.clear()
    return out


def recent(data: dict, kind: str, within_sec: float, now: float | None = None) -> int:
    t = _now(now)
    return sum(1 for a in (data.get("appraisals") or [])
               if a.get("kind") == kind and t - float(a.get("t") or 0.0) <= within_sec)


def _tone(data: dict, label: str, now: float) -> None:
    ring = _ring(data, "tone", MAX_TONE)
    ring.append({"t": round(now, 1), "tone": label})
    del ring[:-MAX_TONE]


# ------------------------------------------------------------------ kullanıcı sözü
def utterance(data: dict, text: str, trigger: str, apology_q: float = 0.0, now: float | None = None) -> None:
    """`mood._analyze` sonrası: neden kaydı, kırgınlık defteri, konuşma tonu."""
    t = _now(now)
    raw = " ".join(str(text or "").split())
    quote = raw[:40] + ("…" if len(raw) > 40 else "")
    if LEAVING_RE.search(raw):
        data["leave_notice_at"] = t
    if trigger == "insult":
        G.open_(data, "insult", f"bana \"{quote}\" dedi", 0.55, t)
        record(data, "insult", f"Eray bana \"{quote}\" dedi", "öfke ve kırgınlık", 0.8, t)
        _tone(data, "gergin", t)
    elif trigger == "ai_label":
        G.open_(data, "ai_label", "beni robot / program diye küçümsedi", 0.35, t)
        record(data, "ai_label", f"beni küçümsedi (\"{quote}\")", "kırgınlık", 0.6, t)
        _tone(data, "gergin", t)
    elif trigger in ("apology", "apology_softened", "apology_weak", "made_up") or (
            apology_q > 0 and trigger in ("affection", "affection_during_sulk")):
        # "özür dilerim canım" hem sevgi hem özürdür: özür olarak onarır (samimiyeti hitap yükseltir).
        changed = G.repair(data, apology_q, now=t)
        what = (f"{changed[0]['cause']} — {G.repair_state_tr(changed[0])}" if changed
                else "ortada açık bir kırgınlık yoktu")
        record(data, "apology", f"özür diledi ({what})", "yumuşama", 0.4 + 0.4 * apology_q, t)
        _tone(data, "sıcak", t)
    elif trigger in ("affection", "affection_during_sulk"):
        changed = G.repair(data, 0.25, now=t)
        record(data, "affection", "bana tatlı / sevgi dolu bir söz söyledi"
               + (" (naz: kırgınlık biraz yumuşadı)" if changed else ""), "utanma ve keyif", 0.5, t)
        _tone(data, "sıcak", t)
    elif trigger == "thanks":
        record(data, "thanks", "teşekkür etti", "keyif", 0.3, t)
        _tone(data, "sıcak", t)
    elif trigger == "joke":
        record(data, "joke", "şakalaştı / güldü", "oyunbazlık", 0.3, t)
        _tone(data, "şakacı", t)
    elif trigger == "short_reply":
        record(data, "short_reply", "üst üste kısa, ilgisiz cevaplar verdi", "hafif kırgınlık", 0.3, t)
        _tone(data, "ilgisiz", t)
    elif TIRED_RE.search(raw):
        record(data, "user_tired", "yorgun / keyifsiz olduğunu söyledi", "şefkat", 0.4, t)
        _tone(data, "yorgun", t)
    else:
        _tone(data, "nötr", t)


# ------------------------------------------------------------------ dokunma (doğrulanmış, ADR-033)
def touch(data: dict, kind: str, region: str, intensity: float, now: float | None = None) -> dict:
    """Neden kaydı + gerekiyorsa kırgınlık. Döndürür: ek eksen değişimleri (mood uygular)."""
    t = _now(now)
    k = str(kind or "").lower()
    r = str(region or "").lower()
    extra: dict = {}
    if k == "headpat":
        changed = G.repair(data, 0.3 * max(0.3, float(intensity)), kinds=("shake", "poke_streak"), now=t)
        record(data, "headpat", f"{ACCUSATIVE.get(r, 'başımı')} okşadı"
               + (" (sarsmanın kırgınlığı biraz yumuşadı)" if changed else ""), "yumuşama ve utanma", 0.4, t)
    elif k == "poke":
        streak = recent(data, "poke", 60.0, t) + 1
        cause = f"{DATIVE.get(r, 'bana')} dürttü" + (f" (son 1 dk'da {streak}. kez)" if streak >= 2 else "")
        record(data, "poke", cause, "sinir" if streak >= 3 else "şaşırma", 0.3 + 0.1 * min(4, streak), t)
        if streak >= 3:
            G.open_(data, "poke_streak", f"üst üste {DATIVE.get(r, 'bana')} dürttü", 0.25, t)
            extra = {"anger": 0.06}
        if r == "chest":
            extra["flustered"] = extra.get("flustered", 0.0) + 0.06
    elif k in ("shake", "harsh_shake"):
        n = recent(data, "shake", 120.0, t) + 1
        record(data, "shake", "beni tutup sarstı" + (f" (2 dk'da {n}. kez)" if n >= 2 else ""),
               "öfke", 0.5 + 0.1 * min(4, n), t)
        if n >= 2:
            G.open_(data, "shake", "beni tutup defalarca sarstı", 0.45, t)
    return extra


# ------------------------------------------------------------------ varlık (core/presence)
def absence(data: dict, minutes: float, bond: str, now: float | None = None) -> dict:
    """Eray döndü: ne kadar yoktu, haber vermiş miydi, bağ ne kadar yakın. Döndürür: eksen değişimleri."""
    t = _now(now)
    m = max(0.0, float(minutes))
    left_at = t - m * 60.0
    notice_at = float(data.get("leave_notice_at") or 0.0)
    noticed = notice_at and (left_at - 900.0) <= notice_at <= (left_at + 120.0)
    close = bond in ("close", "partner")
    deltas: dict = {}
    if m < 10:
        return deltas
    if close:
        deltas.update(valence=0.06, energy=0.08, playful=0.04)
    effect = "özlem ve dönüşüne sevinme" if close else "fark etme"
    cause = f"Eray yaklaşık {m:.0f} dk bilgisayarın başında yoktu, döndü" + (" (gideceğini söylemişti)" if noticed else "")
    if m >= 60 and not noticed:
        G.open_(data, "absence", f"haber vermeden {m:.0f} dk ortadan kayboldu", 0.2 if close else 0.1, t)
        deltas["hurt"] = 0.10 if close else 0.04
        effect = "özlem ve hafif sitem" if close else "hafif sitem"
    record(data, "absence", cause, effect, 0.5, t)
    return deltas


def tone_summary(data: dict) -> str:
    items = [x.get("tone") for x in (data.get("tone") or [])[-MAX_TONE:]]
    items = [x for x in items if x and x != "nötr"]
    if not items:
        return ""
    counts: dict = {}
    for x in items:
        counts[x] = counts.get(x, 0) + 1
    order = sorted(counts.items(), key=lambda kv: -kv[1])
    return ", ".join(k for k, _ in order[:2])


def last_tone(data: dict) -> str:
    items = data.get("tone") or []
    return str(items[-1].get("tone")) if items else ""
