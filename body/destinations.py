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


# ---------------------------------------------------------------- C5 V1: watching-together seats (K8)
# Eray (K8): "aktif pencereye oturabilir ama tam ekranda sığamaz ... yere oturabilir ... güzel bir yer ayarlayabilir".
# Seats are scored candidates, not a rule: the watched window's top edge (only when she physically fits: room above it
# and inside an up-jump's reach; fullscreen leaves none), another window's ledge, or a floor spot. Score = view of the
# picture x liking x fatigue x cover penalty; a seat that covers the picture is drawn only when every seat covers it
# (a single fullscreen monitor). "Her own window" is not offered (G-SEC). Rects here are Qt logical px (l, t, r, b).
KIPLER = ("yanina", "otur", "uzak")
_SEAT_MIN_W = 90           # geometry: pet_windows.LEDGE_MIN_WIDTH (a narrower top is no seat)
_ROOM_RATIO = 0.6          # geometry: room above a top edge she needs (choose_seat_window's pet_h * 0.6)
_SAME_RECT_TOL = 0.9       # geometry: IoU at which a listed window is the watched window
_EDGE_TOL = 2              # px: a rect within this of a monitor's work area covers it (fullscreen)
# Engineering fallbacks (persona unreadable); the real values are persona `ic_dunya.izle_beden`.
_IZLE_YEDEK = {"gorus_olcek": 1.0, "tirmanma": 0.7, "yer_rahatligi": 0.5, "ortme_cezasi": 4.0, "keskinlik": 3.0,
               "yol_emegi": 0.3}


def izle_params() -> dict:
    out = dict(_IZLE_YEDEK)
    try:
        from soul import persona

        raw = (persona.ic_dunya() or {}).get("izle_beden") or {}
        for k in out:
            try:
                v = float(raw.get(k, out[k]))
            except (TypeError, ValueError):
                continue
            if math.isfinite(v) and v >= 0.0:
                out[k] = v
    except (ImportError, AttributeError, TypeError, ValueError, OSError):
        pass
    return out


def _box(w) -> tuple[float, float, float, float]:
    if isinstance(w, (tuple, list)):
        a, b, c, d = (float(v) for v in w)
        return a, b, c, d
    return (float(_get(w, "left")), float(_get(w, "top")), float(_get(w, "right")), float(_get(w, "bottom")))


def _area(b) -> float:
    return max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])


def _inter(a, b) -> float:
    return max(0.0, min(a[2], b[2]) - max(a[0], b[0])) * max(0.0, min(a[3], b[3]) - max(a[1], b[1]))


def _gap(a, b) -> float:
    """Distance between two boxes (0 when they touch or overlap)."""
    dx = max(0.0, max(a[0], b[0]) - min(a[2], b[2]))
    dy = max(0.0, max(a[1], b[1]) - min(a[3], b[3]))
    return math.hypot(dx, dy)


def _monitor_at(monitors: list[dict], x: float, y: float) -> dict | None:
    for m in monitors:
        mx, my, mw, mh = m["geom"]
        if mx <= x < mx + mw and my <= y < my + mh:
            return m
    return None


def tam_ekran(rect, monitors: list[dict]) -> bool:
    """The watched rect covers the whole work area of the monitor under its centre (fullscreen video / game)."""
    r = _box(rect)
    m = _monitor_at(monitors, (r[0] + r[2]) / 2.0, (r[1] + r[3]) / 2.0)
    if m is None:
        return False
    mx, my, mw, mh = m["geom"]
    return (r[0] <= mx + _EDGE_TOL and r[1] <= my + _EDGE_TOL and r[2] >= mx + mw - _EDGE_TOL
            and r[3] >= my + mh - _EDGE_TOL)


def _same(a, b) -> bool:
    i = _inter(a, b)
    u = _area(a) + _area(b) - i
    return u > 0 and i / u >= _SAME_RECT_TOL


def _floor_spots(watched, monitors: list[dict], pw: float, ph: float, uzak: bool) -> list[tuple[float, str, tuple]]:
    """Floor spots per monitor: in every free span (the body box clear of the picture) the point nearest to the
    picture (`uzak`: the farthest). A monitor with no free span offers its two ends (they cover; scored as such)."""
    half = pw / 2.0
    wc = (watched[0] + watched[2]) / 2.0
    out = []
    for m in monitors:
        mx, my, mw, mh = m["geom"]
        floor = float(my + mh)
        if mw <= pw:
            continue
        spans = [(mx + half, mx + mw - half)]
        if watched[3] > floor - ph and watched[1] < floor:
            spans = _subtract(spans, (watched[0] - half, watched[2] + half))
        pts = []
        for lo, hi in spans:
            if hi < lo:
                continue
            if uzak:
                pts.append(lo if abs(lo - wc) > abs(hi - wc) else hi)
            else:
                pts.append(min(max(wc, lo), hi))
        if not pts:
            pts = [mx + half, mx + mw - half]
        ad = str(m.get("ad") or "")
        for x in pts:
            out.append((float(x), ad, (x - half, floor - ph, x + half, floor)))
    return out


def watch_seats(watched, monitors: list[dict], windows: list, pet: dict, *, kip: str = "yanina",
                fullscreen: bool | None = None, seat_drop: float = 0.0, sevgi: float = 0.5, yorgunluk: float = 0.0,
                params: dict | None = None) -> list[dict]:
    """Scored seats around the watched picture. `pet`: {"x": window left, "w", "h"}; `windows`: listed windows
    (logical, Lucy's own excluded) with hwnd. -> [{"tur": "kenar"|"zemin", "x": body centre, "monitor", "hwnd",
    "kendi" (the watched window's own top), "otur", "ortme" (share of her body over the picture), "gorus", "skor"}].
    `kip`: yanina (stand next to it, or a ledge seat), otur (sit: a ledge or the floor), uzak (walk away)."""
    from body import crossing

    if kip not in KIPLER or not monitors:
        return []
    p = dict(_IZLE_YEDEK, **(params if params is not None else izle_params()))
    w = _box(watched)
    pw, ph = float(max(1, int(pet.get("w") or 0))), float(max(1, int(pet.get("h") or 0)))
    half = pw / 2.0
    cx0 = float(pet.get("x") or 0) + half
    full = tam_ekran(w, monitors) if fullscreen is None else bool(fullscreen)
    sev = max(0.0, min(1.0, float(sevgi)))
    yor = max(0.0, min(1.0, float(yorgunluk)))
    ref = max(1.0, p["gorus_olcek"] * ph)
    geoms = [tuple(m["geom"]) for m in monitors]
    seats: list[dict] = []

    def add(tur: str, x: float, ad: str, box, **kw) -> None:
        ortme = _inter(box, w) / max(1.0, _area(box))
        gorus = 1.0 / (1.0 + _gap(box, w) / ref)
        oturur = bool(kw.pop("otur", False))
        # Travel effort (physics): the walk there, in her own heights, weighs more on a tired body; the spot she is
        # already at costs nothing, so it wins a tie. A sulky walk-away wants the distance, so `uzak` skips it.
        yol = abs(float(x) - cx0) / ph
        if kip == "uzak":
            skor = 1.0 - gorus
        else:
            skor = (0.3 + 0.7 * gorus) ** (0.5 + sev)          # liking sharpens the wish for a close view
            if tur == "kenar":
                skor *= max(0.0, 1.0 - p["tirmanma"] * yor)     # climbing up costs a tired body
            if oturur:
                skor *= 1.0 + p["yer_rahatligi"] * yor          # a tired body wants to sit
            skor /= 1.0 + p["yol_emegi"] * (1.0 + yor) * yol
        skor *= (1.0 - min(1.0, ortme)) ** p["ortme_cezasi"]
        seats.append(dict(kw, tur=tur, x=int(round(x)), monitor=ad, ortme=round(ortme, 4), gorus=round(gorus, 4),
                          skor=max(0.0, skor), otur=oturur, yol=round(yol, 3)))

    if kip != "uzak":
        for win in windows or []:
            r = _box(win)
            if r[2] - r[0] < max(_SEAT_MIN_W, pw * 0.5):
                continue
            kendi = _same(r, w)
            if kendi and full:
                continue   # K8: in fullscreen she cannot fit on the picture's top edge
            m = _monitor_at(monitors, (r[0] + r[2]) / 2.0, (r[1] + r[3]) / 2.0)
            if m is None or r[1] - m["geom"][1] < _ROOM_RATIO * ph:
                continue   # no room above the top edge (stuck to the monitor's top / fullscreen)
            lc, _why = crossing.ledge_crossing(r[0], r[2], r[1], cx0, geoms, ph)
            if lc is None:
                continue   # S1: a top out of an up-jump's reach is not a candidate (no teleport)
            x = max(r[0] + half, min(r[2] - half, cx0))   # S1 sits at her x clamped into the window
            box = (x - half, r[1] - ph + seat_drop, x + half, r[1] + seat_drop)
            add("kenar", x, str(m.get("ad") or ""), box, hwnd=int(_get(win, "hwnd", 0) or 0), kendi=kendi, otur=True)
    for x, ad, box in _floor_spots(w, monitors, pw, ph, kip == "uzak"):
        add("zemin", x, ad, box, hwnd=0, kendi=False, otur=kip == "otur")
    return seats


def pick_seat(seats: list[dict], rng, keskinlik: float | None = None) -> dict | None:
    """One seat drawn by score (`skor ** keskinlik`): mostly the best, sometimes another good one (ADR-044). Seats
    that cover the picture are drawn only when every seat covers it."""
    if not seats:
        return None
    clear = [s for s in seats if s["ortme"] <= 0.0]
    pool = clear or seats
    k = izle_params()["keskinlik"] if keskinlik is None else float(keskinlik)
    wts = [max(0.0, float(s["skor"])) ** max(0.0, k) for s in pool]
    tot = sum(wts)
    if tot <= 0.0:
        return min(pool, key=lambda s: s["ortme"])
    u = rng.random() * tot
    for s, wt in zip(pool, wts):
        if u <= wt:
            return s
        u -= wt
    return pool[-1]
