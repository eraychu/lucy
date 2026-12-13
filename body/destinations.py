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
import threading
import time

# Sense of space (§8C.7): where she places herself because of Eray's focus and cursor — see the section at the end.
UZAY_NIYETLERI = ("kenara_cekil", "ortaya_gel", "yaklas", "imlece_git")
NIYETLER = ("kesif",) + UZAY_NIYETLERI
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
            ekran: str = "", imlec: tuple | None = None) -> dict | None:
    """Niyetin somut yeri: `{"x": gövde ortası, "monitor": ad}` ya da uygun yer yoksa None. `ekran` (sol / sag /
    diger): yalnız o yöndeki monitörler aday olur (`yandaki`); o yönde monitör yoksa None, boş yer yoksa pencereleri
    en az örttüğü yer (doğrudan istek pencere yüzünden başarısız olmaz). Uzay niyetleri (`UZAY_NIYETLERI`): yer Eray'ın
    etkin penceresi ve imleciyle (`imlec`, yoksa Qt'den) bağlantılı çözülür, sonuç `yer/yone/konum` ile döner."""
    if niyet not in NIYETLER or not monitors:
        return None
    if niyet in UZAY_NIYETLERI:
        return _uzay_yeri(niyet, pet, monitors, windows, rng, imlec)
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


# ---------------------------------------------------------------- sense of space (§8C.7)
# Where she places herself because of what Eray is doing: out of his way (`kenara_cekil`), into the open middle
# (`ortaya_gel`), beside the window he looks at (`yaklas`), next to his cursor (`imlece_git`, one leg of the chase that
# `core/mind/body_fiils` runs). Same K4 split as `kesif`: the backend says the intent, the shell collects the real
# geometry and calls `resolve`. Her mind decides WHETHER and WHEN (the life loop's `git`); this module only says where,
# from geometry. Candidates are scored like the K8 seats (`izle_params`: the covering penalty, the travel effort, the
# sharpness of the draw are persona numbers); the active window is never covered if any spot avoids it.
_PET_ORANI = 1.5           # engineering: window height / width (pet_config YUKSEKLIK / GENISLIK) when `pet` has no "h"
_KOSE_TOL = 4              # px: a floor spot within this of a work-area end is "the corner"

_KAYIT_LOCK = threading.Lock()
_KAYIT: dict = {"monitors": [], "aktif": None, "imlec": None, "at": 0.0, "son": {}}


def yerlesim() -> dict:
    """The layout the shell resolved against last (Qt logical px): `monitors`, the `aktif` window box, the `imlec`
    (cursor), `at`; `son` = the last space place chosen ({niyet, x, monitor, yer, yone, konum, at}). The shell writes it
    inside `resolve`; the backend (her words about where she is) only reads it."""
    with _KAYIT_LOCK:
        return {"monitors": [dict(m) for m in _KAYIT["monitors"]], "aktif": _KAYIT["aktif"], "imlec": _KAYIT["imlec"],
                "at": _KAYIT["at"], "son": dict(_KAYIT["son"])}


def son_yer(niyet: str = "", since: float = 0.0) -> dict | None:
    """The last space place chosen, if it is `niyet` (any when empty) and newer than `since`."""
    with _KAYIT_LOCK:
        s = dict(_KAYIT["son"])
    if not s or (niyet and s.get("niyet") != niyet) or float(s.get("at") or 0.0) < float(since):
        return None
    return s


def reset_for_tests() -> None:
    with _KAYIT_LOCK:
        _KAYIT.update(monitors=[], aktif=None, imlec=None, at=0.0, son={})


def _kayit_yaz(monitors, aktif, imlec, son: dict | None = None) -> None:
    with _KAYIT_LOCK:
        _KAYIT.update(monitors=[{"ad": m.get("ad"), "geom": tuple(m["geom"])} for m in monitors], aktif=aktif,
                      imlec=imlec, at=time.time())
        if son is not None:
            _KAYIT["son"] = dict(son, at=time.time())


def _imlec_oku() -> tuple[float, float] | None:
    """The cursor in Qt logical px (the shell's coordinate space). GUI thread only (the shell's `_roam_destination`
    calls `resolve` there); no Qt or no application -> None (tests pass `imlec`)."""
    try:
        from PySide6.QtGui import QCursor, QGuiApplication

        if QGuiApplication.instance() is None:
            return None
        p = QCursor.pos()
        return float(p.x()), float(p.y())
    except (ImportError, RuntimeError, AttributeError):
        return None


def _aktif_kutu(windows: list) -> tuple[float, float, float, float] | None:
    for w in windows or []:
        if _get(w, "active", False):
            return _box(w)
    return None


def _monitor_adi(monitors: list[dict], m: dict) -> str:
    """Her words for a monitor, possessive ("sol monitörün", "ekranın"): by the order along x (the same naming as the
    shell's place line `_screen_place`)."""
    order = sorted(monitors, key=lambda k: k["geom"][0])
    if len(order) < 2:
        return "ekranın"
    i = next((j for j, k in enumerate(order) if k["geom"] == m["geom"]), 0)
    if i == 0:
        return "sol monitörün"
    if i == len(order) - 1:
        return "sağ monitörün"
    return "orta monitörün" if len(order) == 3 else f"{i + 1}. monitörün"


def konum_tarifi(x: float, m: dict, monitors: list[dict], pw: float) -> dict:
    """Where on the floor of monitor `m` a body centred at `x` stands, in her words: {"yer": "sağ monitörün sağ alt
    köşesi", "yone": "...köşesine", "konum": "...köşesinde"} (a corner when the body touches a work-area end)."""
    mx, _my, mw, _mh = m["geom"]
    half = pw / 2.0
    tol = max(float(_KOSE_TOL), pw / 8.0)
    if x - half - mx <= tol:
        govde, ek = "sol alt köşesi", ("ne", "nde")
    elif (mx + mw) - (x + half) <= tol:
        govde, ek = "sağ alt köşesi", ("ne", "nde")
    else:
        f = (x - mx) / max(1.0, float(mw))
        govde = "alt kenarının " + ("sol yanı" if f < 1 / 3 else "sağ yanı" if f > 2 / 3 else "ortası")
        ek = ("na", "nda")
    yer = f"{_monitor_adi(monitors, m)} {govde}"
    return {"yer": yer, "yone": yer + ek[0], "konum": yer + ek[1]}


def _bos_araliklar(m: dict, pw: float, ph: float, engeller: list) -> list[tuple[float, float]]:
    """Free spans of one monitor's floor (body-centre x): the body box clear of every obstacle box that reaches the
    floor zone. A monitor narrower than her has none."""
    mx, my, mw, mh = m["geom"]
    half = pw / 2.0
    floor = float(my + mh)
    if mw <= pw:
        return []
    spans = [(mx + half, mx + mw - half)]
    for b in engeller:
        if b[3] > floor - ph and b[1] < floor:
            spans = _subtract(spans, (b[0] - half, b[2] + half))
    return [(lo, hi) for lo, hi in spans if hi >= lo]


def _drawn(cands: list[tuple[float, float, dict]], rng, keskinlik: float) -> tuple[float, dict] | None:
    """One candidate drawn by score (`skor ** keskinlik`): mostly the best, sometimes another good one (ADR-044).
    cands: (skor, x, monitor). All-zero scores -> the best by the raw order (nothing is good; the least bad)."""
    if not cands:
        return None
    wts = [max(0.0, c[0]) ** max(0.0, keskinlik) for c in cands]
    tot = sum(wts)
    if tot <= 0.0:
        c = max(cands, key=lambda c: c[0])
        return c[1], c[2]
    u = rng.random() * tot
    for c, wt in zip(cands, wts):
        if u <= wt:
            return c[1], c[2]
        u -= wt
    return cands[-1][1], cands[-1][2]


def _uzay_yeri(niyet: str, pet: dict, monitors: list[dict], windows: list, rng, imlec: tuple | None) -> dict | None:
    """The concrete floor spot of a space intent: {"x": body centre, "monitor", "yer", "yone", "konum", "niyet"} or
    None (no honest place: the shell reports `yer_yok`). Pure given `imlec` (read from Qt only when not passed)."""
    p = izle_params()
    pw = float(max(1, int(pet.get("w") or 0)))
    ph = float(pet.get("h") or pw * _PET_ORANI)
    half = pw / 2.0
    cx0 = float(pet.get("x") or 0) + half
    aktif = _aktif_kutu(windows)
    cur = imlec if imlec is not None else _imlec_oku()
    _kayit_yaz(monitors, aktif, cur)
    full = aktif is not None and tam_ekran(aktif, monitors)
    ref = max(1.0, p["gorus_olcek"] * ph)
    engeller = [aktif] if aktif else []

    def kutu(x: float, m: dict) -> tuple[float, float, float, float]:
        floor = float(m["geom"][1] + m["geom"][3])
        return (x - half, floor - ph, x + half, floor)

    def ortme(b) -> float:
        return min(1.0, _inter(b, aktif) / max(1.0, _area(b))) if aktif else 0.0

    def yol(x: float) -> float:
        return abs(x - cx0) / ph

    cands: list[tuple[float, float, dict]] = []
    if niyet == "kenara_cekil":
        # Out of his way: the farthest ends of the free floor from his window and cursor, nearer ends preferred.
        refs = ([aktif] if aktif else []) + ([(cur[0], cur[1], cur[0], cur[1])] if cur else [])
        for m in monitors:
            mx, _my, mw, _mh = m["geom"]
            spans = _bos_araliklar(m, pw, ph, engeller)
            xs = [v for lo, hi in spans for v in (lo, hi)] or ([mx + half, mx + mw - half] if mw > pw else [])
            for x in dict.fromkeys(xs):
                b = kutu(x, m)
                yeter = 1.0
                for r in refs:
                    g = _gap(b, r) / ref
                    yeter *= g / (1.0 + g)      # out of the way: 0 touching, saturating with distance
                skor = yeter * (1.0 - ortme(b)) ** p["ortme_cezasi"] / (1.0 + p["yol_emegi"] * yol(x))
                cands.append((skor, x, m))
    elif niyet == "yaklas":
        # Beside the window he looks at, not on its content: the nearest free floor spot to it (never fullscreen).
        if aktif is None or full:
            return None
        for m in monitors:
            for lo, hi in _bos_araliklar(m, pw, ph, engeller):
                wc = (aktif[0] + aktif[2]) / 2.0
                x = min(max(wc, lo), hi)
                b = kutu(x, m)
                if ortme(b) > 0.0:
                    continue
                gorus = 1.0 / (1.0 + _gap(b, aktif) / ref)
                cands.append((gorus / (1.0 + p["yol_emegi"] * yol(x)), x, m))
    elif niyet == "ortaya_gel":
        # The open middle of the monitor he is on (else the cursor's, else hers); not over what he looks at.
        if full:
            return None
        pt = ((aktif[0] + aktif[2]) / 2.0, (aktif[1] + aktif[3]) / 2.0) if aktif else cur
        m = (_monitor_at(monitors, pt[0], pt[1]) if pt else None) or next(
            (k for k in monitors if k["geom"][0] <= cx0 < k["geom"][0] + k["geom"][2]), monitors[0])
        mx, _my, mw, _mh = m["geom"]
        centre = mx + mw / 2.0
        for lo, hi in _bos_araliklar(m, pw, ph, engeller):
            n = max(1, int((hi - lo) // max(1.0, half / 2.0)))
            for i in range(n + 1):
                x = lo + (hi - lo) * i / n
                mitte = max(0.0, 1.0 - abs(x - centre) / max(1.0, mw / 2.0 - half))
                cands.append(((0.05 + mitte) / (1.0 + p["yol_emegi"] * yol(x)), x, m))
    elif niyet == "imlece_git":
        # Beside his cursor on the floor of the monitor it is on; the window he works in stays uncovered.
        if cur is None or full:
            return None
        m = _monitor_at(monitors, cur[0], cur[1]) or next(
            (k for k in monitors if k["geom"][0] <= cur[0] < k["geom"][0] + k["geom"][2]), None)
        if m is None:
            return None
        spans = _bos_araliklar(m, pw, ph, engeller)
        if not spans:
            return None
        x = min((min(max(cur[0], lo), hi) for lo, hi in spans), key=lambda v: abs(v - cur[0]))
        cands.append((1.0, x, m))
    pick = _drawn(cands, rng, p["keskinlik"])
    if pick is None:
        return None
    x, m = pick
    x = _inside(x, math.ceil(m["geom"][0] + half), math.floor(m["geom"][0] + m["geom"][2] - half))
    yer = konum_tarifi(x, m, monitors, pw)
    out = dict(yer, x=x, monitor=str(m.get("ad") or ""), niyet=niyet)
    _kayit_yaz(monitors, aktif, cur, son=out)
    return out
