"""Kırgınlık defteri — ilişki kanalının ilk dilimi (K4; ADR-031).

Öfke dakikalar içinde söner; kırgınlık sönmez. Önceden yalnız hakaret "küsme turu" açıyordu; dokunma öfkesi,
habersiz yokluk vb. hiçbir iz bırakmıyordu → tek "özür dilerim" her şeyi siliyor, Lucy bir saat önce
söylendiği şey için "ben zaten kızmadım" diyordu (canlı test 2026-11-18).

Her kırgınlık: neden (Türkçe), tür, şiddet, onarım, tekrar, açılış zamanı, dile getirildi mi.
- Kalan = (şiddet − onarım) × zaman sönümü (yarılanma `HALF_LIFE_H`).
- Özür yalnız İLGİLİ kırgınlığı, samimiyeti oranında onarır (`repair`). Tek özür en fazla yarısını.
- Kapanış: onarım ≥ şiddet×0.95 VE en kısa süre geçti — ya da kalan neredeyse sıfır.
- Kalan kırgınlık eksenlere TABAN olur (`floor`): öfke sönse de kırgınlık yok sayılamaz.

Saf fonksiyonlar: `mood.py`'nin veri sözlüğü üzerinde çalışır (tek depo `data/mood.json`, kopya yok).
"""
from __future__ import annotations

import math
import time

HALF_LIFE_H = 3.0           # kendiliğinden yavaş geçer (öfke 22 dk)
MERGE_WINDOW_SEC = 2 * 3600  # aynı tür kırgınlık bu sürede birleşir (tekrar sayılır)
MAX_OPEN = 8
MAX_SINGLE_REPAIR = 0.5     # tek gönül alma şiddetin en fazla yarısını onarır
MIN_SEVERITY = 0.05         # mühendislik: defterin tuttuğu en hafif kırgınlık (`open_` alt sınırı)


def _now(now: float | None) -> float:
    return time.time() if now is None else float(now)


def _items(data: dict) -> list:
    g = data.get("grievances")
    if not isinstance(g, list):
        g = []
        data["grievances"] = g
    return g


def min_age_sec(severity: float) -> float:
    """Barışmak için gereken en kısa süre: hafif kırgınlık 3 dk, ağır ~12 dk."""
    return max(180.0, 900.0 * float(severity))


def residual(g: dict, now: float | None = None) -> float:
    t = _now(now)
    age_h = max(0.0, t - float(g.get("at") or t)) / 3600.0
    raw = max(0.0, float(g.get("severity") or 0.0) - float(g.get("repaired") or 0.0))
    return raw * (0.5 ** (age_h / HALF_LIFE_H))


def open_(data: dict, kind: str, cause: str, severity: float, now: float | None = None, deepen: bool = True) -> float:
    """Kırgınlık aç ya da aynı türdeki taze kırgınlığı derinleştir (tekrar = daha derin).

    `deepen=False` (C3 K4, kıskançlık): birleşmede yalnız `max(eski, yeni)` alınır; sabit derinleşme ve tekrar
    sayılmaz — aynı rakibin alt-tab ile görünüp kaybolması kırgınlığı doyurmaz. Varsayılan bugünkü gibi.

    Döndürür: eklenen şiddet (yeni kırgınlıkta şiddetin kendisi, derinleşmede artış). Küslük bundan doğar
    (`soul/mood._kus_rise`; C3)."""
    t = _now(now)
    sev = max(MIN_SEVERITY, min(1.0, float(severity)))
    for g in _items(data):
        if g.get("kind") == kind and t - float(g.get("last") or g.get("at") or 0.0) <= MERGE_WINDOW_SEC:
            old = float(g.get("severity") or 0.0)
            if not deepen:
                g["severity"] = round(max(old, sev), 3)
                g["cause"] = str(cause)[:120]
                g["last"] = t
                return max(0.0, float(g["severity"]) - old)
            g["repeats"] = int(g.get("repeats") or 0) + 1
            g["severity"] = round(min(1.0, max(old, sev) + 0.12), 3)
            g["cause"] = str(cause)[:120]
            g["last"] = t
            return max(0.0, float(g["severity"]) - old)
    g = {"kind": kind, "cause": str(cause)[:120], "severity": round(sev, 3), "repaired": 0.0,
         "repeats": 0, "at": t, "last": t, "voiced": False}
    items = _items(data)
    items.append(g)
    del items[:-MAX_OPEN]
    return float(g["severity"])


def severities(data: dict) -> dict:
    """{(tür, açılış): (şiddet, tekrar)} — mood bir olaydan önce ve sonra okur; fark, olay sırasında `open_`'ın
    eklediği şiddettir (yeni kırgınlık ya da derinleşme)."""
    return {(str(g.get("kind") or ""), float(g.get("at") or 0.0)): (float(g.get("severity") or 0.0),
                                                                     int(g.get("repeats") or 0))
            for g in _items(data)}


def repair(data: dict, quality: float, *, kinds: tuple = (), now: float | None = None) -> list:
    """Gönül alma: en taze ilgili kırgınlıkları `quality` (0..1) oranında onarır. Değişenleri döndürür."""
    q = max(0.0, min(1.0, float(quality)))
    if q <= 0:
        return []
    t = _now(now)
    out = []
    for g in sorted(_items(data), key=lambda x: -float(x.get("last") or 0.0)):
        if kinds and g.get("kind") not in kinds:
            continue
        if residual(g, t) <= 0.02:
            continue
        sev = float(g.get("severity") or 0.0)
        g["repaired"] = round(min(sev, float(g.get("repaired") or 0.0) + MAX_SINGLE_REPAIR * q * sev), 3)
        out.append(g)
        break   # bir gönül alma tek (en taze) kırgınlığa gider
    return out


def mark_voiced(data: dict) -> None:
    """Lucy kırgınlığını dile getirdi (bir daha "kızmadım" diyemez)."""
    for g in _items(data):
        g["voiced"] = True


# ---------------------------------------------------------------- laf sokma ayarı (canlı test 3, 2026-11-18)
# Kırgınlık sürer ama aynı laf üst üste sokulmaz: Lucy "dürtme"yi 5 cevap art arda açtı (kalıp → sahte his).
# Bayrak `canlilik.v1` açık (C3, ADR-044): Lucy'nin kırgınlığı en son ne zaman dile getirdiği zamanla sönen bir izdir
# (`last_mention`; persona `ic_dunya.kuslik.sitem_izi_tau_sn`). Kaç cevap verdiği sayılmaz. Söyleyişin tespiti Lucy'nin
# KENDİ cevabında kırgınlığın konusunun/alıntısının geçmesidir (biçim işi; Eray'ın sözü okunmaz). Cevap sırası
# (`reply_count`, `mention_turns`, `RECENT_REPLIES`, `REST_REPLIES`) yalnız bayrak kapalı yoldur.
# Mühendislik: izin his sözüne çevrildiği bantlar (snapshot `_level` gibi; sayı modele gitmez).
_IZ_TAZE = 0.5          # iz bunun üstündeyse: az önce söyledi
_IZ_YAKIN = 0.2         # bunun üstündeyse: yakında söyledi
_TOPIC_ROOTS = {
    "shake": ("salla", "sars", "sarst"),
    "poke_streak": ("dürt", "durt"),
    "ai_label": ("robot", "program", "yapay zeka"),
    "absence": ("yoktun", "gittin", "kayboldun", "ortadan", "habersiz", "nerede kaldın"),
}
RECENT_REPLIES = 2      # son N cevabında söylediyse: yalnız ton
REST_REPLIES = 4        # bu kadar cevap sonra yeniden "uygun anda" izni


def _roots(g: dict) -> tuple:
    roots = _TOPIC_ROOTS.get(str(g.get("kind") or ""), ())
    if g.get("kind") == "insult":
        cause = str(g.get("cause") or "")
        quote = cause.split('"')[1] if cause.count('"') >= 2 else ""
        roots = tuple(w for w in quote.lower().split() if len(w) >= 4) or ("hakaret",)
    elif g.get("kind") == "rival_ai":
        # Kıskançlık (C3 K4): rakibin adı (alıntının ilk sözcüğü; "ChatGPT — Chrome" → "chatgpt") ya da kıskançlık.
        cause = str(g.get("cause") or "")
        quote = cause.split("«", 1)[1].split("»", 1)[0] if "«" in cause and "»" in cause else ""
        first = next((w for w in quote.lower().split() if len(w) >= 3), "")
        roots = ((first,) if first else ()) + ("kıskan", "kiskan")
    return roots


def note_reply(data: dict, reply: str, now: float | None = None, *, by_turn: bool = True) -> list:
    """Lucy'nin cevabı açık bir kırgınlığın KONUSUNU geçirdiyse söyleyiş anını yaz (`last_mention`).

    `by_turn` (bayrak kapalı, eski yol): cevap sayacı (`reply_count`) ve cevap sırası (`mention_turns`) da tutulur.
    Bayrak açık yol (`by_turn=False`) cevap saymaz; ipucu yalnız söyleyiş anının zamanla sönen izinden gelir."""
    n = 0
    if by_turn:
        data["reply_count"] = int(data.get("reply_count") or 0) + 1
        n = data["reply_count"]
    low = str(reply or "").lower()
    hit = []
    for g in _items(data):
        if any(r in low for r in _roots(g)):
            if by_turn:
                turns = [int(x) for x in (g.get("mention_turns") or [])][-5:]
                turns.append(n)
                g["mention_turns"] = turns
            g["mentions"] = int(g.get("mentions") or 0) + 1
            g["last_mention"] = _now(now)
            hit.append(g)
    return hit


def _sitem_tau() -> float | None:
    try:
        from core.mind import urges

        return max(1.0, float(urges.params()["kuslik"]["sitem_izi_tau_sn"]))   # mühendislik: sıfıra bölme sigortası
    except (ImportError, KeyError, TypeError, ValueError):
        return None


def mention_trace(g: dict, now: float | None = None, tau: float | None = None) -> float:
    """Son söyleyiş izi 0..1: `exp(−yaş / sitem_izi_tau_sn)`; hiç söylemediyse 0 (salt okunur)."""
    at = g.get("last_mention")
    if not at:
        return 0.0
    tau = tau if tau is not None else _sitem_tau()
    if tau is None:
        return 0.0
    return math.exp(-max(0.0, _now(now) - float(at)) / tau)


def voice_hint(g: dict, reply_count: int = 0, *, now: float | None = None) -> str:
    """Kırgınlığın bu tur nasıl dile gelebileceği (yalnız durum; cümle değil).

    `now` verilirse (bayrak açık yol): son söyleyiş izinden, zamanla. Verilmezse (bayrak kapalı): cevap sırasından."""
    if now is not None:
        if not g.get("last_mention"):
            return "henüz söylemedin; doğal düşerse söyleyebilirsin"
        tau = _sitem_tau()
        if tau is None:   # iz okunamıyor: tekrar eden iğneye değil, güvenli "ton yeter" bandına düş
            return "yakında söyledin; laf sokma, ton yeter"
        iz = mention_trace(g, now, tau)
        if iz >= _IZ_TAZE:
            return "bunu az önce söyledin; şimdilik TEKRAR ETME, yalnız tonuna yansısın"
        if iz >= _IZ_YAKIN:
            return "yakında söyledin; laf sokma, ton yeter"
        return "uygun bir anda, doğal düşerse kısa bir iğne sokabilirsin; zorlama"
    turns = [int(x) for x in (g.get("mention_turns") or [])]
    if not turns:
        return "henüz söylemedin; doğal düşerse söyleyebilirsin"
    since = reply_count - turns[-1]
    if since < RECENT_REPLIES:
        return "bunu az önce söyledin; şimdilik TEKRAR ETME, yalnız tonuna yansısın"
    if since < REST_REPLIES:
        return "yakında söyledin; laf sokma, ton yeter"
    return "uygun bir anda, doğal düşerse kısa bir iğne sokabilirsin; zorlama"


def tick(data: dict, now: float | None = None) -> list:
    """Kapanması gerekenleri kapat; kapananları döndür."""
    t = _now(now)
    keep, closed = [], []
    for g in _items(data):
        sev = float(g.get("severity") or 0.0)
        healed = float(g.get("repaired") or 0.0) >= 0.95 * sev and (t - float(g.get("at") or t)) >= min_age_sec(sev)
        if healed or residual(g, t) < 0.04:
            closed.append(g)
        else:
            keep.append(g)
    data["grievances"] = keep
    return closed


def open_list(data: dict, now: float | None = None) -> list:
    """(kırgınlık, kalan) listesi, en ağır önce."""
    t = _now(now)
    out = [(g, residual(g, t)) for g in _items(data)]
    return sorted([x for x in out if x[1] >= 0.04], key=lambda x: -x[1])


def floor(data: dict, now: float | None = None) -> tuple[float, float]:
    """(kırgınlık tabanı, öfke tabanı): açık kırgınlıklar eksenlerin altına inemez."""
    items = open_list(data, now)
    if not items:
        return 0.0, 0.0
    top = items[0][1]
    total = min(1.0, sum(r for _, r in items))
    return min(0.9, 0.35 + 0.6 * total) if top >= 0.15 else total, min(0.6, 0.5 * top)


def repair_state_tr(g: dict) -> str:
    sev = max(1e-6, float(g.get("severity") or 0.0))
    r = float(g.get("repaired") or 0.0) / sev
    if r <= 0.05:
        return "hiç gönlün alınmadı"
    if r < 0.4:
        return "biraz yumuşadın ama barışmadın"
    if r < 0.8:
        return "yarı yarıya barıştın"
    return "neredeyse geçti (zaman istiyor)"
