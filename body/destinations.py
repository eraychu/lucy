"""Yer seçimi — Lucy'nin kendiliğinden yürüyüşünün NEREYE gideceği (CT1 B9; C5 §6'nın alt kümesi). Saf, Qt'siz.

K4 (C5): niyet backend'de, geometri kabukta. Backend yalnız niyeti söyler (`initiative` → `{"niyet": "kesif"}`);
kabuk (`body/locomotion._roam_destination`) ekran ve pencere geometrisini toplar, yeri burada çözer.

Bu dilimde yalnız `kesif` niyeti: boş bir yere gitmek. Aday x'ler monitörlerin içinde, Lucy'nin bulunmadığı ve
Eray'ın etkin penceresini örtmeyen aralıklardır; boş bir alan üzerinde düzgün dağılımla seçilir. Boş monitörün alanı
`ic_dunya.hareket.bos_ekran_tercihi` ağırlığıyla sayılır (iç dünyanın günlük kaymalı akışı; sabit yön oranı değil):
monitör boşken Lucy çoğunlukla orada takılır, doluyken boş alan nerede çoksa oraya. C5 diğer niyetleri (`odak_yani`,
`kenar_otur`, `uzaklas`, `yaklas`/`geri_cekil`) ve oturma/`walk_target` hedeflerini ekler.

Biçimler:
- `pet`: `{"x": sol kenar, "w": genişlik}` (Lucy'nin penceresi; `walk_to` x'i gövdenin ORTASIDIR).
- `monitors`: `[{"ad", "geom": (x, y, w, h), "bos": bool}]` (çalışma alanı).
- `windows`: `pet_windows.WindowRect` ya da `{"left", "top", "right", "bottom", "active"}` sözlükleri.
"""
from __future__ import annotations

import math

NIYETLER = ("kesif",)
# Mühendislik (davranış sayısı değil): yedek tercih, persona okunamazsa. Gerçek değer persona `ic_dunya.hareket`.
_YEDEK_TERCIH = 2.0


def _get(w, key: str, default=0):
    return w.get(key, default) if isinstance(w, dict) else getattr(w, key, default)


def _tercih() -> float:
    try:
        from core.mind import urges

        return float(urges.params()["hareket"]["bos_ekran_tercihi"])
    except (ImportError, KeyError, TypeError, ValueError):
        return _YEDEK_TERCIH


def _subtract(spans: list[tuple[float, float]], cut: tuple[float, float]) -> list[tuple[float, float]]:
    """Açık aralık `cut`'ı kapalı aralıklardan çıkar."""
    a, b = cut
    out = []
    for lo, hi in spans:
        if b <= lo or a >= hi:
            out.append((lo, hi))
            continue
        if a > lo:
            out.append((lo, a))
        if b < hi:
            out.append((b, hi))
    return out


def mark_empty(monitors: list[dict], windows: list) -> list[dict]:
    """Her monitöre `bos` yaz: merkezi o monitörde olan görünür pencere yoksa boştur (kabuğun pencere listesi Lucy'nin
    kendi pencerelerini ve küçültülmüşleri zaten dışarıda bırakır)."""
    out = []
    for m in monitors:
        mx, my, mw, mh = m["geom"]
        dolu = False
        for w in windows:
            cx = (_get(w, "left") + _get(w, "right")) / 2.0
            cy = (_get(w, "top") + _get(w, "bottom")) / 2.0
            if mx <= cx < mx + mw and my <= cy < my + mh:
                dolu = True
                break
        out.append(dict(m, bos=not dolu))
    return out


# Eray'ın doğrudan "şu ekrana geç" isteğinin yönü (initiative `_GIT_EKRAN`; Anlama `hizli_eylem git`). Boş = yön yok.
EKRANLAR = ("sol", "sag", "diger")


def _merkez(m: dict) -> float:
    mx, _my, mw, _mh = m["geom"]
    return mx + mw / 2.0


def yandaki(monitors: list[dict], pet: dict, ekran: str) -> list[dict]:
    """Lucy'nin bulunduğu monitöre göre istenen yöndeki monitörler: `sol` merkezi solda, `sag` sağda, `diger` geri
    kalan hepsi. Lucy'nin monitörü gövdesinin ortasını içeren (yoksa merkezi en yakın) monitördür. Yön bilinmiyorsa
    ya da o yönde monitör yoksa boş liste (dürüst başarısızlık; rastgele bir yere gidilmez)."""
    if ekran not in EKRANLAR or not monitors:
        return []
    pet_cx = float(pet.get("x") or 0) + max(1, int(pet.get("w") or 0)) / 2.0
    icinde = [m for m in monitors if m["geom"][0] <= pet_cx < m["geom"][0] + m["geom"][2]]
    cur = icinde[0] if icinde else min(monitors, key=lambda m: abs(_merkez(m) - pet_cx))
    digerleri = [m for m in monitors if m is not cur]
    if ekran == "sol":
        return [m for m in digerleri if _merkez(m) < _merkez(cur)]
    if ekran == "sag":
        return [m for m in digerleri if _merkez(m) > _merkez(cur)]
    return digerleri


def resolve(niyet: str, pet: dict, monitors: list[dict], windows: list, rng, tercih: float | None = None,
            ekran: str = "") -> dict | None:
    """Niyetin somut yeri: `{"x": gövde ortası, "monitor": ad}` ya da uygun yer yoksa None. `ekran` (sol / sag /
    diger): yalnız o yöndeki monitörler aday olur (`yandaki`); o yönde monitör yoksa None, boş yer yoksa pencereleri
    en az örttüğü yer (doğrudan istek pencere yüzünden başarısız olmaz)."""
    if niyet not in NIYETLER or not monitors:
        return None
    if ekran:
        monitors = yandaki(monitors, pet, ekran)
        if not monitors:
            return None
    pw = max(1, int(pet.get("w") or 0))
    half = pw / 2.0
    pet_cx = float(pet.get("x") or 0) + half
    weight = _tercih() if tercih is None else float(tercih)
    active = [(float(_get(w, "left")), float(_get(w, "right"))) for w in windows if _get(w, "active", False)]
    adaylar: list[tuple[float, float, str, float]] = []   # (lo, hi, monitör, ağırlık)
    for m in monitors:
        mx, _my, mw, _mh = m["geom"]
        spans = [(mx + half, mx + mw - half)] if mw > pw else []
        for left, right in active:   # gövde etkin pencereyi örtmez
            spans = _subtract(spans, (left - half, right + half))
        # Lucy'nin bulunmadığı bölge: kendi genişliği kadar yer değiştirmeyen yürüyüş gezinme değildir (geometri).
        spans = _subtract(spans, (pet_cx - pw, pet_cx + pw))
        k = weight if m.get("bos") else 1.0
        adaylar.extend((lo, hi, str(m.get("ad") or ""), k) for lo, hi in spans if hi > lo)
    toplam = sum((hi - lo) * k for lo, hi, _ad, k in adaylar)
    if toplam <= 0.0:
        # Eray asked for that screen: windows covering it do not make the request fail. She is an overlay, so she
        # stands where she covers the least (X1 live: a window filling the left monitor gave `yer_yok`). Idle
        # roaming (no `ekran`) keeps avoiding the active window.
        return _least_covering(monitors, active, pw, rng) if ekran else None
    u = rng.random() * toplam
    for lo, hi, ad, k in adaylar:
        pay = (hi - lo) * k
        if u <= pay:
            return {"x": _inside(lo + (u / pay) * (hi - lo), lo, hi), "monitor": ad}
        u -= pay
    lo, hi, ad, _k = adaylar[-1]
    return {"x": _inside(hi, lo, hi), "monitor": ad}


def _least_covering(monitors: list[dict], active: list[tuple[float, float]], pw: int, rng) -> dict | None:
    """The floor spot on `monitors` where the body covers the least of the active windows (overlap px); ties are
    drawn uniformly. None only when no monitor is wide enough for the body."""
    half = pw / 2.0
    best: list[tuple[float, str]] = []
    best_cov = math.inf
    for m in monitors:
        mx, _my, mw, _mh = m["geom"]
        lo, hi = mx + half, mx + mw - half
        if hi < lo:
            continue
        n = max(1, int((hi - lo) // max(1.0, half / 2.0)))
        for i in range(n + 1):
            x = lo + (hi - lo) * i / n
            cov = sum(max(0.0, min(x + half, r) - max(x - half, left)) for left, r in active)
            if cov < best_cov - 1e-6:
                best_cov, best = cov, [(x, str(m.get("ad") or ""))]
            elif abs(cov - best_cov) <= 1e-6:
                best.append((x, str(m.get("ad") or "")))
    if not best:
        return None
    x, ad = best[min(len(best) - 1, int(rng.random() * len(best)))]
    return {"x": int(round(x)), "monitor": ad}


def _inside(x: float, lo: float, hi: float) -> int:
    """Tamsayıya yuvarlarken aralığın dışına taşma (sınırdaki yuvarlama gövdeyi etkin pencereye sokmasın)."""
    a, b = math.ceil(lo), math.floor(hi)
    return int(min(max(round(x), a), b)) if a <= b else int(round(x))
