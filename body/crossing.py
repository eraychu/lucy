"""C5 X1: monitor-crossing physics (pure; no Qt). The route's floor profile and the maneuver plan.

Coordinates: Qt logical px, y down. `edge` is the monitor boundary column, `dir` the walk direction (+1 right).
`u = dir * (centre_x - edge)`: u <= 0 = still over the source monitor, u > 0 = past the edge. A floor is the work
area's `bottom()` (y + h - 1), the same value `GeometryMixin._bottom_y` stands on (window bottom = floor).

Variety comes from the inner state and physics (ADR-044): a softmax over fit scores picks the style (probabilistic
firing), motor noise jitters the continuous launch parameters. No timers, counters or "last style" memory.
"""
from __future__ import annotations

import math

GRAVITY = 2400.0      # px/s^2; the same as body/pet_config.DROP_GRAVITY (tests/crossing_test.py checks)
STEP_RATIO = 0.03     # a floor change up to 3 % of the window height is a plain step (no maneuver)
TAU = 0.5             # softmax temperature over fit scores (r4: 0.45 gave ~95 % one style in a common state)
MOTOR_NOISE = 0.08    # log-normal sigma on the continuous launch parameters
STYLES = ("step_off", "hop", "run_jump", "up_jump", "edge_sit")
CARRY = frozenset({"step_off", "run_jump"})   # launched in stride (no brake at the edge)
FRONT_RATIO = 0.08    # the leading foot/hand reaches this far ahead of the window centre (x window height)
SCOOT_RATE = 0.25     # edge_sit: she scoots over the edge at this many window heights per second
UP_REACH_RATIO = 1.0  # physics: an up-jump reaches a floor up to about her own (window) height above her feet


def _unit(state: dict, key: str, default: float) -> float:
    try:
        v = float((state or {}).get(key, default))
    except (TypeError, ValueError):
        return default
    return min(1.0, max(0.0, v)) if math.isfinite(v) else default


def _feat(state: dict) -> tuple[float, float, float, float]:
    return (_unit(state, "fatigue", 0.0), _unit(state, "arousal", 0.5),
            _unit(state, "playful", 0.0), _unit(state, "caution", 0.0))


# ----------------------------------------------------------------------------------------------- route profile
def monitors_from_geoms(geoms) -> list[dict]:
    """[(x, y, w, h)] work areas -> [{lo, hi, floor}] (floor = QRect.bottom())."""
    out = []
    for g in geoms or ():
        try:
            x, y, w, h = (int(v) for v in g)
        except (TypeError, ValueError):
            continue
        if w > 0 and h > 0:
            out.append({"lo": x, "hi": x + w, "floor": y + h - 1})
    return out


def _monitor_at(mons: list[dict], cx: float, floor: float | None) -> dict | None:
    cands = [m for m in mons if m["lo"] <= cx < m["hi"]]
    if not cands:
        return None
    if floor is None:
        return cands[0]
    return min(cands, key=lambda m: abs(m["floor"] - floor))


def _next_monitor(mons: list[dict], cur: dict, d: int) -> dict | None:
    if d > 0:
        cands = [m for m in mons if m is not cur and m["lo"] >= cur["hi"] - 1]
        return min(cands, key=lambda m: (m["lo"], abs(m["floor"] - cur["floor"])), default=None)
    cands = [m for m in mons if m is not cur and m["hi"] <= cur["lo"] + 1]
    return min(cands, key=lambda m: (-m["hi"], abs(m["floor"] - cur["floor"])), default=None)


def crossings(cx0: float, cx1: float, floor0: float, geoms, h: float) -> list[dict]:
    """Monitor edges between window centres `cx0` -> `cx1` whose floor changes more than a step (or with a void
    between the work areas). Each: {edge, dir, from_floor, to_floor, gap, from_lo, from_hi, to_lo, to_hi}.
    Unknown layout -> []."""
    mons = monitors_from_geoms(geoms)
    cur = _monitor_at(mons, cx0, floor0)
    if cur is None or abs(cx1 - cx0) < 1:
        return []
    d = 1 if cx1 > cx0 else -1
    step = STEP_RATIO * max(1.0, float(h))
    out = []
    for _ in range(len(mons)):
        if cur["lo"] <= cx1 < cur["hi"]:
            break
        nxt = _next_monitor(mons, cur, d)
        if nxt is None:
            break
        edge = cur["hi"] if d > 0 else cur["lo"]
        gap = max(0, (nxt["lo"] - cur["hi"]) if d > 0 else (cur["lo"] - nxt["hi"]))
        if abs(nxt["floor"] - cur["floor"]) > step or gap > step:
            out.append({"edge": edge, "dir": d, "from_floor": cur["floor"], "to_floor": nxt["floor"], "gap": gap,
                        "from_lo": cur["lo"], "from_hi": cur["hi"], "to_lo": nxt["lo"], "to_hi": nxt["hi"]})
        cur = nxt
    return out


def ledge_crossing(lo: float, hi: float, top: float, cx0: float, geoms, h: float) -> tuple[dict | None, str]:
    """C5 S1: a window's top edge [lo, hi] at y `top` as a route's last crossing. The side facing the centre `cx0`
    (inside the span: the nearer side) is approached on the floor in front of it; the flight lands on `top` only
    while descending through it and between the window's sides (a one-way floor: `ledge`). A top more than an
    up-jump's reach above that floor is no crossing. -> (crossing, "") or (None, reason)."""
    mons = monitors_from_geoms(geoms)
    if not mons:
        return None, "ekran düzeni okunamadı"
    if cx0 < lo:
        sides = [(lo, 1), (hi, -1)]
    elif cx0 > hi:
        sides = [(hi, -1), (lo, 1)]
    else:
        sides = sorted(((lo, 1), (hi, -1)), key=lambda s: abs(cx0 - s[0]))
    why = "pencerenin yanında duracak yer yok"
    for edge, d in sides:
        col = edge - d * 1.0
        below = [m for m in mons if m["lo"] <= col < m["hi"] and m["floor"] > top]
        if not below:
            continue
        m = min(below, key=lambda k: k["floor"])          # the floor right under the window's top
        rise = m["floor"] - float(top)
        if rise > UP_REACH_RATIO * max(1.0, float(h)):
            why = f"çok yüksek ({rise:.0f} px, sıçrayışın {UP_REACH_RATIO * h:.0f} px)"
            continue
        return {"edge": float(edge), "dir": d, "from_floor": m["floor"], "to_floor": float(top), "gap": 0,
                "from_lo": m["lo"], "from_hi": m["hi"], "to_lo": float(lo), "to_hi": float(hi), "ledge": True}, ""
    return None, why


def floor_under(c: dict, u: float) -> float | None:
    """The planned floor under the centre at `u` (None over the void between work areas, and past a window's far
    side: a window top ends there)."""
    if u <= 0:
        return c["from_floor"]
    if u < c.get("gap", 0):
        return None
    if c.get("ledge") and u > c["to_hi"] - c["to_lo"]:
        return None
    return c["to_floor"]


# ------------------------------------------------------------------------------------------------ the planner
def fit_scores(gap: dict, state: dict) -> dict:
    """Fit of each feasible style to the gap and the body's state (logits; higher = more natural now)."""
    h = max(1.0, float(gap["h"]))
    dy, dx = float(gap["dy"]), max(0.0, float(gap.get("dx", 0.0)))
    f, a, p, c = _feat(state)
    step = STEP_RATIO * h
    if dy < -step:
        return {"up_jump": 0.0}            # the only way up; tired = barely clears, lively = overshoots
    r = max(0.0, dy) / h
    reach = float(gap.get("reach", math.inf))
    short = min(1.0, max(0.0, 1.0 - reach / (0.8 * h))) if math.isfinite(reach) else 0.0
    s = {
        "hop": 0.5 + 0.8 * p + 0.4 * a - 0.9 * f - 0.4 * c,
        "run_jump": 0.0 + 1.0 * a + 0.9 * p - 1.8 * f - 1.2 * c + 0.3 * min(1.0, dx / h) - 1.0 * short,
    }
    if dy > step and dx <= step:          # a floor to step / slide down to, no void to clear
        s["step_off"] = 0.3 + 0.4 * a - 1.2 * c - 0.3 * f - 0.8 * max(0.0, r - 0.5) - 0.3 * short
        # Fatigue weighs in convexly (X1 r4): a little tired barely changes how she gets down, worn out she sits and
        # slides; the linear term made a mild 0.45 fatigue pick the seat in ~95 % of crossings.
        s["edge_sit"] = -0.3 + 1.4 * c + 1.3 * f * f + 0.6 * min(r, 2.0) - 0.6 * a - 0.4 * p
    return s


def softmax(scores: dict, tau: float = TAU) -> dict:
    if not scores:
        return {}
    m = max(scores.values())
    e = {k: math.exp((v - m) / tau) for k, v in scores.items()}
    z = sum(e.values())
    return {k: v / z for k, v in e.items()}


def _pick(probs: dict, rng) -> str:
    x, acc = rng.random(), 0.0
    for k in sorted(probs):
        acc += probs[k]
        if x < acc:
            return k
    return sorted(probs)[-1]


def fall_time(vy: float, drop: float, g: float = GRAVITY) -> float | None:
    """Time until the bottom has moved `drop` px down (drop < 0 = above the launch) while descending."""
    disc = vy * vy + 2.0 * g * drop
    if disc < 0:
        return None
    return (-vy + math.sqrt(disc)) / g


def _up_solve(rise: float, h: float, clear: float, land: float, runway: float, g: float = GRAVITY):
    """Up-jump from rest: the leading foot crosses the edge only once the body is above the upper floor (with a
    15 % time margin). Raise the apex until the needed run-up fits the runway. -> (vy, standoff, vx, T)."""
    front = FRONT_RATIO * h
    for _ in range(40):
        vy = -math.sqrt(2.0 * g * (rise + clear))
        t_up = (-vy - math.sqrt(max(0.0, vy * vy - 2.0 * g * rise))) / g
        t_land = fall_time(vy, -rise, g)
        k = 1.15 * t_up / t_land
        if k < 0.9:
            standoff = (land * k + front) / (1.0 - k)
            if standoff <= runway or clear >= 0.6 * h:
                vx = (standoff + land) / t_land
                return vy, standoff, vx, t_land
        clear += 0.03 * h
    vx = (runway + land) / t_land
    return vy, runway, vx, t_land


def plan(gap: dict, speed: float, state: dict, rng, exclude=()) -> dict:
    """One crossing maneuver. `gap`: {dy (to_floor - from_floor, > 0 = down), dx (void), h (window height),
    reach (px past the edge to the final target), runway (px of floor behind the edge), span (px of target floor
    past the edge)}. `speed` = the approach cruise (px/s). Returns the launch parameters; `vx` for carry styles is a
    minimum, the takeoff scales the speed actually carried (`boost`)."""
    h = max(1.0, float(gap["h"]))
    dy, dx = float(gap["dy"]), max(0.0, float(gap.get("dx", 0.0)))
    reach = float(gap.get("reach", math.inf))
    span = float(gap.get("span", math.inf))
    runway = float(gap.get("runway", math.inf))
    f, a, p, c = _feat(state)
    scores = {k: v for k, v in fit_scores(gap, state).items() if k not in exclude} or {"hop": 0.0}
    if dy < -STEP_RATIO * h:
        scores = {"up_jump": 0.0}
    probs = softmax(scores)
    style = _pick(probs, rng)

    def noise(sig=MOTOR_NOISE):
        return math.exp(rng.gauss(0.0, sig))

    def clip(v, lo, hi):
        return min(hi, max(lo, v))

    speed = max(0.3 * h, float(speed or 0.0))
    out = {"style": style, "probs": {k: round(v, 3) for k, v in probs.items()}, "carry": style in CARRY,
           "standoff": 1.0, "prep": 0.0, "crouch": 0.0, "vy": 0.0, "boost": 1.0, "dwell": 0.0,
           "soft": clip(0.3 + 0.5 * c + 0.2 * f - 0.2 * a + rng.gauss(0.0, 0.05), 0.0, 1.0)}
    m_land = (0.04 if style in CARRY else 0.08) * h + dx   # centre past the edge on landing
    far = max(m_land, min(reach, span - 0.1 * h)) if math.isfinite(min(reach, span)) else math.inf
    if style == "up_jump":
        rise = -dy
        clear = max(0.08 * h, (0.10 + 0.12 * a + 0.06 * p - 0.06 * f) * h * noise())
        land = clip((0.15 + 0.10 * a) * h * noise() + dx, m_land, max(m_land, far))
        vy, standoff, vx, _t = _up_solve(rise, h, clear, land, max(runway, 0.06 * h))
        crouch = clip((0.45 + 0.30 * rise / h) * noise(), 0.3, 0.95)
        out.update(standoff=standoff, vx=vx, vy=vy, crouch=crouch, clear=clear)
    elif style == "hop":
        hop_h = max(0.03 * h, (0.08 + 0.06 * p + 0.05 * a - 0.04 * f) * h * noise())
        vy = -math.sqrt(2.0 * GRAVITY * hop_h)
        standoff = 0.05 * h
        t_land = fall_time(vy, dy)
        land = clip((0.22 + 0.12 * a + 0.10 * p) * h * noise() + dx, m_land, max(m_land, far))
        vx = (standoff + land) / t_land
        t_back = 2.0 * -vy / GRAVITY        # back at the launch floor's level: must be past the edge by then
        vx = max(vx, (standoff + 0.02 * h + dx) / t_back)
        out.update(standoff=standoff, vx=vx, vy=vy, crouch=clip((0.28 + 0.15 * a + 0.10 * p - 0.10 * f) * noise(),
                                                                0.12, 0.6))
    elif style == "run_jump":
        hop_h = max(0.04 * h, (0.12 + 0.08 * a + 0.08 * p) * h * noise())
        vy = -math.sqrt(2.0 * GRAVITY * hop_h)
        t_land = fall_time(vy, dy)
        t_back = 2.0 * -vy / GRAVITY
        vmin = max((1.0 + m_land) / t_land, (1.0 + 0.02 * h + dx) / t_back)
        out.update(vy=vy, vx=vmin, boost=(1.2 + 0.25 * a + 0.10 * p) * noise())
    elif style == "step_off":
        t_land = fall_time(0.0, dy)
        out.update(vx=(1.0 + m_land) / t_land)
    else:  # edge_sit: sit at the edge (floor `sitting`, self), scoot over it, slide down (a physical fall)
        t_land = fall_time(0.0, dy)
        out.update(standoff=0.04 * h, dwell=(0.6 + 1.4 * c + 1.0 * f) * noise(0.15),
                   vx=max(0.3 * h * noise(), (m_land + 1.0) / t_land))
    if not out["carry"]:
        out["prep"] = (0.16 + 0.14 * out["crouch"] * (1.0 + 0.4 * f)) * noise(0.05)
    out["m_land"] = m_land
    out["vx_max"] = ((out["standoff"] + far) / max(1e-3, fall_time(out["vy"], dy) or 1e-3)
                     if math.isfinite(far) else math.inf)
    return out


def takeoff_vx(p: dict, v_carried: float) -> float:
    """Horizontal launch speed: carry styles push off the speed they arrive with, bounded by what lands safely."""
    if not p.get("carry"):
        return float(p["vx"])
    vx = max(float(p["vx"]), float(v_carried) * float(p.get("boost", 1.0)))
    return min(vx, max(float(p["vx"]), float(p.get("vx_max", math.inf))))


def flight_shape(p: dict, drop: float, h: float) -> dict:
    """The air pose for the frontend flight layer, from the launch: time in the air (to the planned floor, `drop`
    px below the launch bottom), the base crossfade spread over most of it (the stride or the seat unfolds instead
    of a cut) and the tuck from the apex height (a hop draws the knees up, a step off barely tucks; sliding off a
    seat keeps the legs forward). -> {t_air, fade, tuck}"""
    h = max(1.0, float(h))
    vy = float(p.get("vy", 0.0))
    t = fall_time(vy, float(drop)) or 0.0
    apex = vy * vy / (2.0 * GRAVITY) if vy < 0 else 0.0
    tuck = 0.15 + 2.2 * apex / h + 0.4 * float(p.get("crouch", 0.0))
    fade = min(0.45, max(0.12, 0.7 * t))
    if p.get("style") == "edge_sit":
        tuck = max(tuck, 0.35)
        # The seat unfolds over the whole fall (a short seat-to-standing fade read as a cut on the desktop).
        fade = min(1.0, max(0.12, 0.95 * t))
    return {"t_air": t, "fade": fade, "tuck": min(0.9, max(0.1, tuck))}


def unseat_fade(u: float, h: float, dy: float) -> float:
    """edge_sit (X1 r4): the seat unfolds from the start of the scoot over the edge (centre at `u`, scooting at
    SCOOT_RATE) through the fall of `dy` px, on the shell's clock: scoot time + most of the fall, bounded."""
    h = max(1.0, float(h))
    scoot = max(0.0, 1.0 - float(u)) / (SCOOT_RATE * h)
    fall = fall_time(0.0, max(0.0, float(dy))) or 0.0
    return min(1.4, max(0.3, scoot + 0.95 * fall))


def predict_landing(c: dict, u0: float, vx: float, b0: float, vy: float, t_max: float = 4.0,
                    dt: float = 1.0 / 240.0) -> dict | None:
    """The touchdown the shell's flight tick will find (same rule: descending, crossing the planned floor from
    above), solved ahead at takeoff so the frontend starts the landing at the touchdown. -> {t, u, floor, vy} or None."""
    b_prev, t = float(b0), 0.0
    while t < t_max:
        t += dt
        u = u0 + vx * t
        b = b0 + vy * t + 0.5 * GRAVITY * t * t
        vy_t = vy + GRAVITY * t
        floor = floor_under(c, u)
        if floor is not None and vy_t > 0 and b_prev < floor <= b:
            th = fall_time(vy, floor - b0)
            if th is not None and 0 <= th <= t:
                t, u, vy_t = th, u0 + vx * th, vy + GRAVITY * th
            return {"t": t, "u": u, "floor": float(floor), "vy": vy_t}
        b_prev = b
    return None


def effort(p: dict, h: float) -> dict:
    """Body effort of the maneuver for core/mind/motion: jumps by launch height, drops by fall height."""
    h = max(1.0, float(h))
    out = {}
    vy = float(p.get("vy", 0.0))
    if vy < 0:
        out["jump"] = 0.5 + (vy * vy / (2.0 * GRAVITY)) / h
    return out


def landing(vy_land: float, h: float, p: dict, state: dict) -> dict:
    """Landing squash from the real impact speed: deeper when tired, softer when careful. -> {crouch, impact, recover}"""
    f, a, _p, c = _feat(state)
    v_ref = math.sqrt(2.0 * GRAVITY * 0.8 * max(1.0, float(h)))
    soft = float(p.get("soft", 0.5))
    crouch = min(1.1, max(0.15, max(0.0, vy_land) / v_ref * (0.55 + 0.35 * soft + 0.25 * f - 0.1 * a)))
    return {"crouch": crouch, "impact": crouch * 5000.0, "recover": 0.2 + 0.35 * crouch}
