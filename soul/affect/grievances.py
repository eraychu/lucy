"""Kırgınlık defteri — ilişki kanalının ilk dilimi (K4; ADR-031).

Öfke dakikalar içinde söner; kırgınlık sönmez. Önceden yalnız hakaret "küsme turu" açıyordu; dokunma öfkesi,
habersiz yokluk vb. hiçbir iz bırakmıyordu → tek "özür dilerim" her şeyi siliyor, Lucy bir saat önce
söylendiği şey için "ben zaten kızmadım" diyordu (canlı test 2026-11-18).

Her kırgınlık: neden (Türkçe), tür, şiddet, onarım, tekrar, açılış zamanı, dile getirildi mi.
- Kalan = (şiddet − onarım) × zaman sönümü (yarılanma `HALF_LIFE_H`).
- Özür yalnız İLGİLİ kırgınlığı, samimiyeti oranında onarır (`repair`). Tek özür en fazla yarısını.
- Kapanış: onarım ≥ şiddet×0.95 VE en kısa süre geçti — ya da kalan neredeyse sıfır.
- Kalan kırgınlık eksenlere TABAN olur (`soul/mood._mood_floor`, tek hesap; burada ikinci bir kopyası yok): öfke sönse de
  kırgınlık yok sayılamaz.

Saf fonksiyonlar: `mood.py`'nin veri sözlüğü üzerinde çalışır (tek depo `data/mood.json`, kopya yok).
"""
from __future__ import annotations

import math
import re
import time

# Two things, separated (Eray 2026-11-29: "çabuk yumuşasın ama uzun süre laf atabilir ... onu çabuk unutmasın ama
# yumuşaması biraz çabuk olsun"): the MEMORY of a hurt lives long (the record, `HALF_LIFE_H`); its weight on her
# mood (coldness, the anger floor that makes her refuse) fades much faster (`MOOD_HALF_LIFE_H`). Natural-flow rates.
HALF_LIFE_H = 8.0           # the memory: she does not forget soon
MOOD_HALF_LIFE_H = 0.6      # the mood weight: she softens fairly soon
MERGE_WINDOW_SEC = 2 * 3600  # aynı tür kırgınlık bu sürede birleşir (tekrar sayılır)
DEEPEN = 0.15               # a repeat of the same kind deepens the hurt by this share of its weight (0.8 -> +0.12)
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


def residual(g: dict, now: float | None = None, half_life_h: float = HALF_LIFE_H) -> float:
    """What is left of a hurt: the memory (`HALF_LIFE_H`) or, with `MOOD_HALF_LIFE_H`, its weight on her mood. The
    mood weight counts from the last time it happened (a repeat brings it back), the memory from when it opened."""
    t = _now(now)
    since = float(g.get("last") or g.get("at") or t) if half_life_h != HALF_LIFE_H else float(g.get("at") or t)
    age_h = max(0.0, t - since) / 3600.0
    raw = max(0.0, float(g.get("severity") or 0.0) - float(g.get("repaired") or 0.0))
    return raw * (0.5 ** (age_h / max(1e-6, half_life_h)))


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
            # The deepening scales with how heavy the hurt is (it was a flat +0.12 whatever the remark): repeated mild
            # complaints deepen it a little, repeated harsh contempt (~0.8) still deepens by about the old 0.12.
            base = max(old, sev)
            g["severity"] = round(min(1.0, base + DEEPEN * base), 3)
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
# Kırgınlık sürer ama aynı laf üst üste sokulmaz. C3, ADR-044: Lucy'nin kırgınlığı en son ne zaman dile getirdiği
# zamanla sönen bir izdir (`last_mention`; persona `ic_dunya.kuslik.sitem_izi_tau_sn`). Kaç cevap verdiği sayılmaz.
# 6g (ADR-043): söyleyiş kelime köküyle TESPİT EDİLMEZ ("Claude" geçen nötr bir cümle "N kez dile getirdin" yazdırıyordu);
# Lucy dile getirdiyse bunu KENDİ işaretler: cevabının sonuna `[sitem: <kimlik>]` (kimlik duygu bloğunda kırgınlığın
# yanında yazar; etiket görünmez/seslendirilmez, `will.IRADE_ETIKETLERI`). Etiketin sözdizimi biçim işidir.
_SITEM_RE = re.compile(r"\[\s*sitem\s*:\s*([^\[\]\n]{1,80})\]", re.IGNORECASE)


def gid(g: dict) -> str:
    """Kırgınlığın kimliği (modelin `[sitem: …]` etiketinde yazdığı): kayıtlıysa o, yoksa açılış anından türer
    (`k` + saniye; dahili tür adını istem metnine sızdırmaz)."""
    if g.get("id"):
        return str(g["id"])
    at = g.get("at")
    return f"k{int(float(at)) % 1000000}" if at else ""


def voiced_ids(raw: str) -> list:
    """Cevabın `[sitem: kimlik, kimlik]` etiketlerindeki kimlikler (biçim işi; etiket yoksa boş)."""
    out: list = []
    for m in _SITEM_RE.finditer(str(raw or "")):
        for part in re.split(r"[,;\s]+", m.group(1).strip()):
            if part and part not in out:
                out.append(part)
    return out


def note_reply(data: dict, reply: str, now: float | None = None) -> list:
    """Lucy cevabında bir kırgınlığı dile getirdiğini `[sitem: kimlik]` ile işaretlediyse söyleyiş anını yaz
    (`last_mention`). Etiket yoksa ya da kimlik bilinmiyorsa hiçbir şey yazılmaz (kelime eşleşmesi yok)."""
    ids = set(voiced_ids(reply))
    hit = []
    if not ids:
        return hit
    for g in _items(data):
        if gid(g) in ids:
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


def _ago_tr(sec: float) -> str:
    m = int(max(0.0, sec) // 60)
    return "az önce" if m < 2 else f"{m} dk önce" if m < 90 else f"{m // 60} saat önce"


def voice_hint(g: dict, *, now: float | None = None) -> str:
    """Facts about what she already said about it (when, how many times), not an invitation to raise it: a hurt is a
    memory she may return to when something connects, not an open item for every line (2026-11-29)."""
    t = _now(now)
    n = int(g.get("mentions") or 0)
    ident = gid(g)
    tail = f" [kimlik: {ident}]" if ident else ""
    if not g.get("last_mention"):
        return "henüz dile getirmedin" + tail
    return f"{n} kez dile getirdin, en son {_ago_tr(t - float(g['last_mention']))}" + tail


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
