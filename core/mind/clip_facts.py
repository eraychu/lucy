"""Facts about a clip's MOTION that a still contact sheet cannot show (the sense behind `kendime_bak`), pure and offline.

Input is what `tools/own_clip_probe.render_look_sheet(measure=True)` samples from the render: frames
`{"t": s, "q": {bone: [x, y, z, w]}, "p": {bone: [x, y, z]}, "r": [x, z]}` (local rotations, world positions, hips
travel), the model facing +z, her right side at -x. No model, no I/O, nothing decided: every line is a measurement of the
sampled body, in the body's own frame (so a turning body does not fool it).

  * `el_olgulari`   one hand over time: where it is (head / shoulder / chest level, offset from the head), the spans it
                    is raised, how many times it swings to and fro and how far (a wave is 3 swings of 25 cm, which six
                    stills alias to nothing), its fastest moment;
  * `bas_olgulari`  the head's nod / shake / tilt swings (from the head's local rotation);
  * `govde_olgulari` torso lean and hips height against the start;
  * `yuz_ortusu`    whether a hand covers the face when the front camera looks at her (the hand and the head projected
                    like the contact sheet's own front view);
  * `hareket_ozeti` all of the above as Turkish lines, the way the tool says them.

The thresholds are engineering numbers for "what counts as a swing / a raised hand", not rules for her.
"""
from __future__ import annotations

import math

SWING_M = 0.06            # a hand swing counts when the hand turns back after moving at least this far (m)
SWING_DEG = 8.0           # a head swing counts at this many degrees of turning back (a nod is 10-15)
RAISED_D = -0.26          # hand at or above shoulder level: its height over the head bone, scaled to a 0.6 m hips-to-head body (m)
SPAN_GAP_S = 0.35         # raised spans closer than this are one span
SPAN_MIN_S = 0.30         # a raised span shorter than this is a blip
LEAN_MIN_DEG = 12.0       # a torso lean smaller than this is not reported
HIPS_MIN_M = 0.10         # a hips drop / rise smaller than this is not reported
HAND_R_M = 0.045          # a hand point's radius when it is tested against the face (half a palm, m)
FACE_R_M = 0.085          # the face's radius around the point 9 cm above the head bone (m)
FACE_UP_M = 0.09
COVER_GAP_S = 0.15        # covering frames closer than this are one episode
FRONT_CAM = {"pos": (0.0, 1.0, 3.3), "look": (0.0, 0.95, 0.0), "fov": 36.0, "aspect": 166 / 230}   # = the sheet's "önden" view
MAX_SPANS = 3
REST_SWING_M = 0.08       # a hand that is never raised needs a bigger swing to be mentioned (it is wobble otherwise)
FOOT_BONES = ("leftFoot", "rightFoot", "leftToes", "rightToes")

TARAF_AD = {"right": "sağ el", "left": "sol el"}
EKSEN_AD = {"yan": "yana-içe (sağa-sola)", "yuk": "aşağı-yukarı", "ileri": "ileri-geri"}


# ----------------------------------------------------------------------------- small vector helpers

def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _dot(a, b) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _len(a) -> float:
    return math.sqrt(_dot(a, a))


def _unit(a):
    n = _len(a)
    return (a[0] / n, a[1] / n, a[2] / n) if n > 1e-9 else (0.0, 0.0, 0.0)


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _s(x: float) -> str:
    return f"{x:.1f}".rstrip("0").rstrip(".") if abs(x) < 10 else f"{x:.0f}"


def _cm(m: float) -> str:
    return f"{abs(m) * 100:.0f} cm"


def kareler(measure: dict | None, t0: float | None = None, t1: float | None = None) -> list[dict]:
    """The sampled frames inside [t0, t1] (the whole clip when no window)."""
    fr = list((measure or {}).get("frames") or [])
    if t0 is None and t1 is None:
        return fr
    lo = -1e9 if t0 is None else float(t0) - 1e-6
    hi = 1e9 if t1 is None else float(t1) + 1e-6
    return [f for f in fr if lo <= float(f.get("t", 0.0)) <= hi]


def zemin_y(frames: list[dict]) -> float | None:
    """The floor height of a clip: its lowest foot / toe point (m, world). None when the feet were not sampled."""
    ys = [pt[1] for f in frames for b in FOOT_BONES if (pt := (f.get("p") or {}).get(b))]
    return min(ys) if ys else None


def _eksen(p: dict):
    """(left, forward) horizontal unit vectors of the body in this frame, from the two upper arms (shoulders as a fallback)."""
    a = p.get("leftUpperArm") or p.get("leftShoulder")
    b = p.get("rightUpperArm") or p.get("rightShoulder")
    if not a or not b:
        return None
    sol = _unit((a[0] - b[0], 0.0, a[2] - b[2]))
    if sol == (0.0, 0.0, 0.0):
        return None
    return sol, (-sol[2], 0.0, sol[0])          # forward = left x up


def _boy(p: dict) -> float:
    """Hips-to-head distance (m) in this frame (a 0.6 m body when unknown): scales the level thresholds."""
    h, k = p.get("hips"), p.get("head")
    return max(0.3, _len(_sub(k, h))) if h and k else 0.6


def seviye_adi(d: float) -> str:
    """The hand's height over the head bone (`d`, m, scaled to a 0.6 m body) in words."""
    if d >= 0.18:
        return "başın üstünde"
    if d >= -0.12:
        return "baş/yüz hizasında"
    if d >= RAISED_D:
        return "omuz hizasında"
    if d >= -0.40:
        return "göğüs hizasında"
    if d >= -0.50:
        return "karın/bel hizasında"
    return "kalça hizasında ya da daha aşağıda"


# ----------------------------------------------------------------------------- swings

def uclar(ts: list[float], vs: list[float], esik: float) -> list[tuple[float, float]]:
    """Confirmed turning points of a signal (zig-zag with a hysteresis of `esik`): [(t, value)] alternating peak / trough; a
    turning point counts once the signal has come back `esik` from it, so the start and an unfinished end are not turning
    points. Wobble below `esik` is ignored."""
    if len(vs) < 3:
        return []
    hi_t, hi_v, lo_t, lo_v = ts[0], vs[0], ts[0], vs[0]
    yon = 0                                    # 0 = no direction yet, 1 = heading up, -1 = heading down
    out: list[tuple[float, float]] = []
    for t, v in zip(ts[1:], vs[1:]):
        if v > hi_v:
            hi_t, hi_v = t, v
        if v < lo_v:
            lo_t, lo_v = t, v
        if yon == 0:
            if hi_v - lo_v >= esik:           # the first real move names the direction; the start is no turning point
                yon = 1 if hi_t > lo_t else -1
            continue
        if yon == 1 and hi_v - v >= esik:
            out.append((hi_t, hi_v))
            yon = -1
            hi_t, hi_v, lo_t, lo_v = t, v, t, v
        elif yon == -1 and v - lo_v >= esik:
            out.append((lo_t, lo_v))
            yon = 1
            hi_t, hi_v, lo_t, lo_v = t, v, t, v
    return out


def salinim(ts: list[float], vs: list[float], esik: float) -> dict | None:
    """`{"uc": turning points, "tam": full to-and-fro movements (a peak and a trough make one), "genlik": mean end-to-end
    size, "t0", "t1": first and last turning point, "toplam": summed size}` or None when the signal does not turn back
    by `esik` (a peak and a trough are the least that is a swing; one excursion that returns to where it started counts as one)."""
    u = uclar(ts, vs, esik)
    if len(u) == 1 and abs(vs[-1] - vs[0]) < esik:     # out and back once (a nod, a head turn, a hand raised and lowered)
        return {"uc": 1, "tam": 1.0, "genlik": abs(u[0][1] - vs[0]), "t0": ts[0], "t1": ts[-1], "toplam": 2 * abs(u[0][1] - vs[0])}
    if len(u) < 2:
        return None
    adim = [abs(u[i + 1][1] - u[i][1]) for i in range(len(u) - 1)]
    return {"uc": len(u), "tam": len(u) / 2.0, "genlik": sum(adim) / len(adim), "t0": u[0][0], "t1": u[-1][0],
            "toplam": sum(adim)}


def _en_iyi_salinim(ts: list[float], seri: dict[str, list[float]], esik: float) -> tuple[str, dict] | None:
    """The axis that swings the most (largest summed swing size) among `seri`'s, or None."""
    en = None
    for ad, vs in seri.items():
        s = salinim(ts, vs, esik)
        if s and (en is None or s["toplam"] > en[1]["toplam"]):
            en = (ad, s)
    return en


# ----------------------------------------------------------------------------- a hand over time

def _el_noktalari(frames: list[dict], taraf: str) -> list[dict]:
    """Per frame: t, the hand's offset from the head along the body's own axes (`yan` outwards from the midline, `yuk` up,
    `ileri` forward), `d` its height over the head bone scaled to a 0.6 m body, the world point, the body frame."""
    out = []
    for f in frames:
        p = f.get("p") or {}
        el, bas, kalca = p.get(taraf + "Hand"), p.get("head"), p.get("hips")
        ax = _eksen(p)
        if not (el and bas and kalca and ax):
            continue
        sol, ileri = ax
        v = _sub(el, bas)
        dis = -1.0 if taraf == "right" else 1.0                 # her right is -x (toward -sol); outward from the midline
        olc = 0.6 / _boy(p)
        out.append({"t": float(f.get("t", 0.0)), "yan": dis * _dot(v, sol), "yuk": v[1], "ileri": _dot(v, ileri),
                    "d": v[1] * olc, "p": el, "y": el[1]})
    return out


def _spanlar(pts: list[dict]) -> list[tuple[float, float, list[dict]]]:
    """Time spans where the hand is at shoulder level or higher: [(t0, t1, points)]."""
    ham: list[list[dict]] = []
    for q in pts:
        if q["d"] >= RAISED_D:
            if ham and q["t"] - ham[-1][-1]["t"] <= SPAN_GAP_S:
                ham[-1].append(q)
            else:
                ham.append([q])
    return [(s[0]["t"], s[-1]["t"], s) for s in ham if s[-1]["t"] - s[0]["t"] >= SPAN_MIN_S]


def _med(xs: list[float]) -> float:
    s = sorted(xs)
    return s[len(s) // 2] if s else 0.0


def _hiz(pts: list[dict]) -> tuple[float, float]:
    """(fastest hand speed m/s, its time) from the sampled points (central difference over two frames)."""
    en = (0.0, 0.0)
    for i in range(1, len(pts) - 1):
        dt = pts[i + 1]["t"] - pts[i - 1]["t"]
        if dt > 1e-6:
            v = _len(_sub(pts[i + 1]["p"], pts[i - 1]["p"])) / dt
            if v > en[0]:
                en = (v, pts[i]["t"])
    return en


def el_olgulari(frames: list[dict], taraf: str, zemin: float | None = None) -> dict | None:
    """Measured facts of one hand (`taraf` "right" / "left") over `frames`, or None when the bones are missing:
    `{"max_d": highest height over the head bone (m, 0.6 m body), "seviye": its words, "spanlar": [{t0, t1, seviye, yan,
    ileri, yer (height over the floor `zemin`, m, or None), salinim: {...}|None, eksen}], "salinim", "eksen", "hiz": (m/s, t),
    "yol": path length (m)}`."""
    pts = _el_noktalari(frames, taraf)
    if len(pts) < 3:
        return None
    zemin = zemin_y(frames) if zemin is None else zemin
    mx = max(q["d"] for q in pts)
    out: dict = {"taraf": taraf, "max_d": mx, "seviye": seviye_adi(mx), "spanlar": [], "hiz": _hiz(pts),
                 "yol": sum(_len(_sub(pts[i + 1]["p"], pts[i]["p"])) for i in range(len(pts) - 1))}
    for t0, t1, s in _spanlar(pts):
        ts = [q["t"] for q in s]
        en = _en_iyi_salinim(ts, {"yan": [q["yan"] for q in s], "yuk": [q["yuk"] for q in s],
                                  "ileri": [q["ileri"] for q in s]}, SWING_M)
        out["spanlar"].append({"t0": t0, "t1": t1, "seviye": seviye_adi(_med([q["d"] for q in s])),
                               "yan": _med([q["yan"] for q in s]), "ileri": _med([q["ileri"] for q in s]),
                               "yer": None if zemin is None else _med([q["y"] for q in s]) - zemin,
                               "eksen": en[0] if en else "", "salinim": en[1] if en else None})
    if not out["spanlar"]:       # hand never raised: swings over the whole window
        en = _en_iyi_salinim([q["t"] for q in pts], {"yan": [q["yan"] for q in pts], "yuk": [q["yuk"] for q in pts],
                                                      "ileri": [q["ileri"] for q in pts]}, SWING_M)
        out["eksen"], out["salinim"] = (en[0], en[1]) if en and en[1]["genlik"] >= REST_SWING_M else ("", None)
    return out


def _salinim_metni(eksen: str, s: dict) -> str:
    n = s["tam"]
    sayi = f"{int(round(n))}" if abs(n - round(n)) < 0.26 else f"≈{n:.1f}"
    return (f"{sayi} kez {EKSEN_AD.get(eksen, eksen)} gidip geliyor ({_s(s['t0'])}–{_s(s['t1'])} sn arası), "
            f"genlik ≈ {s['genlik'] * 100:.0f} cm (uçtan uca)")


def _konum_metni(yan: float, ileri: float, yer: float | None = None) -> str:
    yer_ = "tam yüz hizasında" if abs(yan) < 0.08 else f"başın {'dışında' if yan > 0 else 'içinde (gövde ortasına doğru)'} ≈ {_cm(yan)}"
    on = f", ≈ {_cm(ileri)} {'önde' if ileri > 0 else 'arkada'}" if abs(ileri) >= 0.05 else ""
    return yer_ + on + (f", ayak seviyesinden ≈ {yer * 100:.0f} cm yukarıda" if yer is not None else "")


def el_satiri(o: dict) -> str:
    ad = TARAF_AD[o["taraf"]]
    if o["spanlar"]:
        parca = []
        for s in o["spanlar"][:MAX_SPANS]:
            x = f"{ad} {_s(s['t0'])}–{_s(s['t1'])} sn: {s['seviye']} ({_konum_metni(s['yan'], s['ileri'], s.get('yer'))})"
            x += ", " + _salinim_metni(s["eksen"], s["salinim"]) if s["salinim"] else ", sallanmadan duruyor/yavaş gidiyor"
            parca.append(x)
        if len(o["spanlar"]) > MAX_SPANS:
            parca.append(f"(+{len(o['spanlar']) - MAX_SPANS} kalkış daha)")
        return "; ".join(parca) + "."
    x = f"{ad} omuz hizasına çıkmıyor (en yüksek: {o['seviye']}; toplam yol ≈ {_cm(o['yol'])})"
    if o["salinim"]:
        x += ", " + _salinim_metni(o["eksen"], o["salinim"])
    return x + "."


# ----------------------------------------------------------------------------- head, torso

def _donus_vektoru(q) -> tuple[float, float, float]:
    """A unit quaternion [x, y, z, w] as a rotation vector in degrees (x pitch, y yaw, z roll for a small turn)."""
    x, y, z, w = q
    if w < 0:
        x, y, z, w = -x, -y, -z, -w
    s = math.sqrt(x * x + y * y + z * z)
    if s < 1e-9:
        return (0.0, 0.0, 0.0)
    a = math.degrees(2.0 * math.atan2(s, w))
    return (x / s * a, y / s * a, z / s * a)


HEAD_AD = {"x": "aşağı-yukarı eğilip kalkıyor (onay gibi)", "y": "sağa-sola dönüyor (hayır gibi)", "z": "yana yatıp doğruluyor"}


def bas_olgulari(frames: list[dict]) -> dict | None:
    """The head's local rotation swings: `{"eksen": "x|y|z", "salinim": {...}, "en_cok": largest turn (deg)}`, None when the
    head never turns back at least twice by `SWING_DEG`."""
    seri: dict[str, list[float]] = {"x": [], "y": [], "z": []}
    ts: list[float] = []
    for f in frames:
        q = (f.get("q") or {}).get("head")
        if not q:
            continue
        v = _donus_vektoru(q)
        ts.append(float(f.get("t", 0.0)))
        for k, a in zip("xyz", v):
            seri[k].append(a)
    if len(ts) < 3:
        return None
    en = _en_iyi_salinim(ts, seri, SWING_DEG)
    if not en:
        return None
    return {"eksen": en[0], "salinim": en[1], "en_cok": max(abs(a) for a in seri[en[0]])}


def govde_olgulari(frames: list[dict]) -> dict:
    """`{"ileri": (deg, t) the largest forward lean, "geri": (deg, t) backward, "alcal": (m, t) hips lowest against the
    start, "yuksel": (m, t) highest}`; missing parts are absent."""
    out: dict = {}
    egim: list[tuple[float, float]] = []
    kalca: list[tuple[float, float]] = []
    for f in frames:
        p = f.get("p") or {}
        h, k, ax = p.get("hips"), p.get("head"), _eksen(p)
        if h:
            kalca.append((float(f.get("t", 0.0)), h[1]))
        if h and k and ax:
            v = _sub(k, h)
            egim.append((float(f.get("t", 0.0)), math.degrees(math.atan2(_dot(v, ax[1]), v[1]))))
    if egim:
        ileri, geri = max(egim, key=lambda x: x[1]), min(egim, key=lambda x: x[1])
        if ileri[1] >= LEAN_MIN_DEG:
            out["ileri"] = (ileri[1], ileri[0])
        if -geri[1] >= LEAN_MIN_DEG:
            out["geri"] = (-geri[1], geri[0])
    if len(kalca) >= 2:
        y0 = kalca[0][1]
        lo, hi = min(kalca, key=lambda x: x[1]), max(kalca, key=lambda x: x[1])
        if y0 - lo[1] >= HIPS_MIN_M:
            out["alcal"] = (y0 - lo[1], lo[0])
        if hi[1] - y0 >= HIPS_MIN_M:
            out["yuksel"] = (hi[1] - y0, hi[0])
    return out


# ----------------------------------------------------------------------------- does a hand cover the face (front view)

def _kamera(cam: dict) -> dict:
    pos, look = tuple(cam["pos"]), tuple(cam["look"])
    f = _unit(_sub(look, pos))
    r = _unit(_cross(f, (0.0, 1.0, 0.0)))
    u = _cross(r, f)
    return {"pos": pos, "f": f, "r": r, "u": u, "tan": math.tan(math.radians(cam["fov"]) / 2.0)}


def _ekran(c: dict, p) -> tuple[float, float, float]:
    """(x, y) in metres on the plane through the point, parallel to the image, and the depth along the view."""
    v = _sub(p, c["pos"])
    return _dot(v, c["r"]), _dot(v, c["u"]), _dot(v, c["f"])


def _el_nokta_kumesi(p: dict, taraf: str):
    """The hand as a few points: wrist, palm centre, knuckle and an extrapolated fingertip (the sampled bones only)."""
    w, k = p.get(taraf + "Hand"), p.get(taraf + "MiddleProximal")
    if not w:
        return []
    if not k:
        return [w]
    tip = (k[0] + (k[0] - w[0]) * 0.85, k[1] + (k[1] - w[1]) * 0.85, k[2] + (k[2] - w[2]) * 0.85)
    mid = ((w[0] + k[0]) / 2, (w[1] + k[1]) / 2, (w[2] + k[2]) / 2)
    return [w, mid, k, tip]


def yuz_ortusu(frames: list[dict], cam: dict | None = None) -> dict | None:
    """Does a hand cover the face as the front camera sees her? `{"gorunur": frames where the face looks at the camera,
    "toplam": frames tested, "sag": [(t0, t1)], "sol": [(t0, t1)], "sure": {taraf: seconds}}` or None when the bones are
    missing. A hand point covers the face when it is nearer the camera than the face and its picture lies within the
    face's disc (+ the hand's radius)."""
    c = _kamera(cam or FRONT_CAM)
    bakis: dict[str, list[float]] = {"right": [], "left": []}
    toplam = gorunur = 0
    dt = None
    prev = None
    for f in frames:
        p = f.get("p") or {}
        bas, boyun, ax = p.get("head"), p.get("neck"), _eksen(p)
        if not (bas and ax):
            continue
        t = float(f.get("t", 0.0))
        if prev is not None and t > prev:
            dt = t - prev if dt is None else min(dt, t - prev)
        prev = t
        toplam += 1
        kam_yon = _unit((c["pos"][0] - bas[0], 0.0, c["pos"][2] - bas[2]))
        if _dot(ax[1], kam_yon) < 0.35:
            continue                                   # she is turned away from the front camera: no face to cover
        gorunur += 1
        yukari = _unit(_sub(bas, boyun)) if boyun else (0.0, 1.0, 0.0)
        yuz = tuple(bas[i] + yukari[i] * FACE_UP_M for i in range(3))
        fx, fy, fz = _ekran(c, yuz)
        for taraf in ("right", "left"):
            for pt in _el_nokta_kumesi(p, taraf):
                x, y, z = _ekran(c, pt)
                if z <= 0.1:
                    continue
                if fz - z < 0.03:                      # not clearly nearer the camera than the face
                    continue
                ol = fz / z                            # bring the point onto the face's plane
                if math.hypot(x * ol - fx, y * ol - fy) < FACE_R_M + HAND_R_M:
                    bakis[taraf].append(t)
                    break
    if not toplam:
        return None
    out: dict = {"gorunur": gorunur, "toplam": toplam, "sag": [], "sol": [], "sure": {}}
    adim = dt or 0.07
    for taraf, anahtar in (("right", "sag"), ("left", "sol")):
        ts = bakis[taraf]
        ep: list[list[float]] = []
        for t in ts:
            if ep and t - ep[-1][1] <= max(COVER_GAP_S, adim * 1.5):
                ep[-1][1] = t
            else:
                ep.append([t, t])
        out[anahtar] = [(a, b) for a, b in ep]
        out["sure"][taraf] = len(ts) * adim
    return out


def yuz_ortusu_satiri(o: dict | None) -> str:
    if not o:
        return ""
    if o["gorunur"] < max(1, o["toplam"] // 2):
        return "Önden bakışta yüzü görünmüyor (arkasını ya da yanını dönmüş); yüz örtülmesi ölçülemedi."
    parca = []
    for anahtar, taraf in (("sag", "right"), ("sol", "left")):
        ep = o[anahtar]
        if ep:
            liste = ", ".join(f"{_s(a)}–{_s(b)}" if b - a >= 0.05 else f"{_s(a)}" for a, b in ep[:MAX_SPANS])
            parca.append(f"{TARAF_AD[taraf]} {liste} sn'de (toplam ≈ {o['sure'][taraf]:.1f} sn)")
    if not parca:
        return "Önden bakışta hiçbir el yüzü örtmüyor."
    return "Önden bakışta yüz örtülüyor: " + "; ".join(parca) + " (elin resmi yüzün önüne denk geliyor)."


# ----------------------------------------------------------------------------- the lines the tool says

def hareket_ozeti(measure: dict | None, t0: float | None = None, t1: float | None = None,
                  zemin: float | None = None) -> list[str]:
    """Turkish lines about how the limbs move over [t0, t1] (the whole clip when no window). Empty when there is nothing
    to measure. `zemin`: the clip's floor height when the frames are only a window (a jump's window has no floor in it).
    A fact list, not a judgement."""
    fr = kareler(measure, t0, t1)
    if len(fr) < 3:
        return []
    satir: list[str] = []
    eller = {t: el_olgulari(fr, t, zemin) for t in ("right", "left")}
    for taraf in ("right", "left"):
        o = eller[taraf]
        if o:
            satir.append(el_satiri(o))
    sag, sol = eller["right"], eller["left"]
    if sag and sol and max(sag["hiz"][0], sol["hiz"][0]) > 0.0:
        taraf, h = ("right", sag["hiz"]) if sag["hiz"][0] >= sol["hiz"][0] else ("left", sol["hiz"])
        satir.append(f"En hızlı el: {TARAF_AD[taraf]} {h[0]:.1f} m/sn (≈ {_s(h[1])} sn'de).")
    b = bas_olgulari(fr)
    if b:
        satir.append(f"Baş {_salinim_metni_bas(b)}.")
    g = govde_olgulari(fr)
    gp = []
    if "ileri" in g:
        gp.append(f"en çok {g['ileri'][0]:.0f}° öne eğiliyor (≈ {_s(g['ileri'][1])} sn'de)")
    if "geri" in g:
        gp.append(f"en çok {g['geri'][0]:.0f}° geriye yaslanıyor (≈ {_s(g['geri'][1])} sn'de)")
    if "alcal" in g:
        gp.append(f"kalça başlangıca göre en çok {_cm(g['alcal'][0])} alçalıyor (≈ {_s(g['alcal'][1])} sn'de)")
    if "yuksel" in g:
        gp.append(f"kalça başlangıca göre en çok {_cm(g['yuksel'][0])} yükseliyor (≈ {_s(g['yuksel'][1])} sn'de)")
    if gp:
        satir.append("Gövde: " + "; ".join(gp) + ".")
    y = yuz_ortusu_satiri(yuz_ortusu(fr))
    if y:
        satir.append(y)
    return satir


def _salinim_metni_bas(b: dict) -> str:
    s = b["salinim"]
    n = s["tam"]
    sayi = f"{int(round(n))}" if abs(n - round(n)) < 0.26 else f"≈{n:.1f}"
    return (f"{HEAD_AD[b['eksen']]}: {sayi} kez gidip geliyor ({_s(s['t0'])}–{_s(s['t1'])} sn arası), "
            f"genlik ≈ {s['genlik']:.0f}° (uçtan uca)")
