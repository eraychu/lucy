"""Yürüme/bırakma fiziği ve inisiyatif gezinmesi (run_jarvis3d.DesktopPetWindow'dan birebir taşındı; Phase C)."""
import math
import os
import random
import time
from PySide6.QtCore import QTimer
from body.pet_config import (  # noqa: F401
    DEPTH_RATE, DRAG_LOG_HZ, DROP_FRICTION, DROP_GRAVITY, LEDGE_DROP_BELOW_RATIO, LEDGE_MIN_OVERLAP, LEDGE_RESIT_COOLDOWN_SEC, LEDGE_TOL, WALK_STEP_PX, _hold_log, _walk_log,
)
from body import crossing as cx
from body import pet_physics as pp
from body import pet_windows
from core.jarvis_log import swallowed as _swallowed

# --- C5 W1 gait: clip-led cruise, turn-length ramp, ease-out, sub-pixel position -------------------------------
# Shared with frontend/js/avatar.js (same names; tests/walk_gait_test.py checks they match).
YAW_DAMP = 8.0                 # facing damp rate (1/s) of the body turn toward the walk direction
WALK_NATURAL_H_PER_S = 0.81    # walk clip at timeScale 1: zero-slip speed in window heights/s (probe stride
                               # 364.5 px/s at h=450, probe-main 2026-11-22)
WALK_CADENCE_MIN = 0.8         # clip timeScale bounds: no slow-motion shuffle, no scurry
WALK_CADENCE_MAX = 1.25
# Python only.
TURN_DONE = 0.02               # the turn counts as finished with 2 % of its angle left
WALK_RAMP_S = math.log(1.0 / TURN_DONE) / YAW_DAMP   # ~0.49 s: cruise only once the turn is done
WALK_BRAKE_S = WALK_RAMP_S     # the stop turns back to the viewer with the same damp
WALK_FLOOR_PX_S = 8.0          # minimum speed while a gait runs: an integer pixel within 125 ms (300 ms seatbelt)
SPEED_PUSH_MIN_S = 1.0 / 30.0  # speed reaches JS at <= 30 Hz ...
SPEED_PUSH_REL = 0.05          # ... and only on a >= 5 % change
# X1 r3 (L-X1 rect stalls): the GUI thread sometimes does not tick for 0.1-0.15 s (window rect AND its content both
# frozen in the capture, so not a sampler artefact); the next tick then moved the whole missed distance at once
# (a 44-48 px jump). The body resumes from where it stood instead: one tick moves at most this much time's worth.
GAIT_DT_MAX = 0.05
TICK_GAP_LOG_S = 0.1           # GUI tick gap while she moves, logged as body telemetry (JARVIS_BODY_TELEMETRY=1)
TICK_FREEZE_LOG_S = 0.3        # a visible freeze while she moves is always a warning
_BODY_TELEMETRY = os.environ.get("JARVIS_BODY_TELEMETRY") == "1"


def _smoothstep(u: float) -> float:
    u = min(1.0, max(0.0, u))
    return u * u * (3.0 - 2.0 * u)


def body_state() -> dict:
    """The single walk/crossing state assembly (C5): body fatigue (core/mind/motion), arousal (mood energy). Dev
    overrides (`core/dev_overrides`, JARVIS_DEV_API=1 only) are read here and nowhere else. X1 adds playfulness and
    caution (hurt / sulking: she climbs down carefully) for the crossing planner."""
    st = {"fatigue": 0.0, "arousal": 0.5, "playful": 0.0, "caution": 0.0}
    try:
        from core.mind import motion
        st["fatigue"] = float(motion.level())
    except (ImportError, AttributeError, TypeError, ValueError, RuntimeError):
        _swallowed()
    try:
        from soul import mood
        ax = mood.emotion_axes() or {}
        st["arousal"] = float(ax.get("energy", 0.5))
        st["playful"] = float(ax.get("playful", 0.0))
        # Hurt feelings make her only somewhat careful (X1 r4: the full emotional `hurt` as physical caution made a
        # hurt-but-unhurt body sit down at ~95 % of crossings); sulking stays a careful climb-down.
        st["caution"] = max(0.5 * float(ax.get("hurt", 0.0)), 0.5 if ax.get("sulking") else 0.0)
    except (ImportError, AttributeError, KeyError, TypeError, ValueError, OSError, RuntimeError):
        _swallowed()
    try:
        from core import dev_overrides
        ov = dev_overrides.get_body_state()
        if ov:
            st.update(ov)
    except (ImportError, AttributeError, TypeError, ValueError):
        _swallowed()
    return st


def cadence_factor(state: dict, urgent: bool = False) -> float:
    """State -> walk cadence (1 = the clip's natural pace): tired slower, aroused / asked by Eray faster. Physics of
    the body, not temperament; bounded by the clip's cadence range."""
    def unit(k, d):
        try:
            v = float(state.get(k, d))
        except (TypeError, ValueError):
            return d
        return min(1.0, max(0.0, v)) if math.isfinite(v) else d
    k = 1.0 - 0.25 * unit("fatigue", 0.0) + 0.3 * (unit("arousal", 0.5) - 0.5) + (0.12 if urgent else 0.0)
    return min(WALK_CADENCE_MAX, max(WALK_CADENCE_MIN, k))


def cruise_speed(height: float, factor: float) -> float:
    """Cruise px/s = natural stride speed at this window height x cadence (the character's pixel size scales with
    the window height, avatar.js placeCamera)."""
    return WALK_NATURAL_H_PER_S * max(1.0, float(height)) * min(WALK_CADENCE_MAX, max(WALK_CADENCE_MIN, factor))


def stop_distance(v: float, cruise: float) -> float:
    """Distance to brake from `v` with the constant deceleration that stops cruise in WALK_BRAKE_S."""
    a = max(1e-6, cruise / WALK_BRAKE_S)
    return v * v / (2.0 * a)


def _ramp_time_for(v: float, cruise: float) -> float:
    """Ramp time at which the eased start reaches speed `v` (inverse of the smoothstep ramp, by bisection)."""
    u = max(0.0, min(1.0, v / max(cruise, 1e-6)))
    lo, hi = 0.0, 1.0
    for _ in range(30):
        mid = 0.5 * (lo + hi)
        if _smoothstep(mid) < u:
            lo = mid
        else:
            hi = mid
    return hi * WALK_RAMP_S


def gait_speed(elapsed: float, remaining: float, cruise: float, carry: bool = False) -> float:
    """Speed now: eased start over the turn (WALK_RAMP_S), constant-deceleration ease-out toward the target. A
    `carry` leg (run-up to a crossing launched in stride, X1) does not brake at its end."""
    v_acc = cruise * _smoothstep(elapsed / WALK_RAMP_S)
    v_brk = math.inf if carry else math.sqrt(max(0.0, 2.0 * (cruise / WALK_BRAKE_S) * max(0.0, remaining)))
    return max(WALK_FLOOR_PX_S, min(cruise, v_acc, v_brk))


def begin_walk(pet, tx: int, ty: int, urgent: bool = False, now: float | None = None, carry: bool = False,
               hold: bool = False) -> str:
    """Start or retarget a walk to window x `tx` (GUI thread; a route leg). Returns the locomotion direction
    to show now ("left"/"right"). A retarget keeps the gait going: same direction with room to brake -> only the
    target moves; otherwise she brakes first (a stop point she can reach) and walks on to `tx` afterwards.
    `carry`: no brake at the end (run-up); `hold`: the settle keeps facing the walk direction (a jump follows)."""
    now = time.time() if now is None else now
    g = getattr(pet, "_gait", None)
    if g is not None and pet._walk_target is not None and g["v"] > WALK_FLOOR_PX_S:
        s = 1 if tx > g["fx"] else -1
        brake = stop_distance(g["v"], g["cruise"])
        if s == g["dir"] and abs(tx - g["fx"]) >= brake:
            # Speed stays continuous: while braking/settling she re-accelerates along the ramp from her current
            # speed (no jump back to cruise in one tick).
            g.update(tx=float(tx), then=None, settled=False, sent_v=None, carry=carry, hold=hold,
                     t0=now - _ramp_time_for(g["v"], g["cruise"]))
        else:
            bx, _by = pet._clamp_pos(int(round(g["fx"] + g["dir"] * brake)), ty)
            g.update(tx=float(bx), then=int(tx), carry=False, hold=False, then_carry=carry, then_hold=hold)
            if g.get("settled"):
                # Already fading to idle: keep the clip stopped; the walk on starts from rest at the stop point.
                g["urgent"] = bool(g.get("urgent") or urgent)
                pet._walk_target = (int(round(g["tx"])), ty)
                return "stop"
        g["urgent"] = bool(g.get("urgent") or urgent)
        pet._walk_target = (int(round(g["tx"])), ty)
        return "right" if g["dir"] > 0 else "left"
    if g is not None:
        _end_gait(pet, now)
    d = 1 if tx > pet.x() else -1
    factor = cadence_factor(body_state(), urgent)
    pet._gait = {"fx": float(pet.x()), "tx": float(tx), "dir": d, "v": 0.0, "t0": now, "start": now,
                 "factor": factor, "cruise": cruise_speed(pet.height(), factor), "then": None, "urgent": urgent,
                 "sent_v": None, "sent_t": -1e9, "carry": carry, "hold": hold}
    pet._walk_target = (int(tx), ty)
    return "right" if d > 0 else "left"


def brake_walk(pet) -> bool:
    """`stop` while walking: brake to the reachable stop point instead of freezing. False = nothing to brake."""
    g = getattr(pet, "_gait", None)
    if g is None or pet._walk_target is None or g["v"] <= WALK_FLOOR_PX_S:
        return False
    ty = pet._walk_target[1]
    bx, _by = pet._clamp_pos(int(round(g["fx"] + g["dir"] * stop_distance(g["v"], g["cruise"]))), ty)
    g.update(tx=float(bx), then=None)
    pet._walk_target = (bx, ty)
    return True


def _end_gait(pet, now: float) -> None:
    """Gait over (arrived, stopped, grabbed): the walked seconds become body effort (core/mind/motion). Billed from
    the last gait tick, never `now`, so an idle gap (seat, stall) before the cleanup is not counted as walking."""
    g, pet._gait = getattr(pet, "_gait", None), None
    if not g:
        return
    try:
        from core.mind import motion
        walked = max(0.0, float(g.get("last", g["start"])) - g["start"])
        motion.note_effort("walk", walked, now=now)
    except (ImportError, AttributeError, TypeError, ValueError):
        _swallowed()


def _push_speed(pet, g: dict, now: float) -> None:
    """Walk speed to JS (clip cadence): <= 30 Hz and only on a >= 5 % change."""
    sent = g["sent_v"]
    if g.get("settled") or now - g["sent_t"] < SPEED_PUSH_MIN_S:   # settled: JS already fades to idle
        return
    if sent is not None and abs(g["v"] - sent) < SPEED_PUSH_REL * max(sent, 1.0):
        return
    g["sent_v"], g["sent_t"] = g["v"], now
    d = "right" if g["dir"] > 0 else "left"
    pet._js(f"window.__lucy && window.__lucy.setLocomotion && window.__lucy.setLocomotion('{d}',{g['v']:.1f})")


def _gait_tick(pet, now: float, dt: float) -> None:
    """One walk tick: speed from the profile, float x accumulator, integer window move."""
    tx_i, _ty = pet._walk_target
    ty = pet._bottom_y()           # derinlik değişirse hedef y bayatlamasın
    g = getattr(pet, "_gait", None)
    if g is None or int(round(g["tx"])) != int(tx_i):
        # Target set without begin_walk (legacy callers, tests): a fresh gait from rest toward it.
        _end_gait(pet, now)
        begin_walk(pet, int(tx_i), ty, now=now)
        g = pet._gait
    g["last"] = now
    pet._walk_target = (int(round(g["tx"])), ty)
    cx, cy = pet.x(), pet.y()
    if abs(cx - round(g["fx"])) > 1:   # moved by someone else (clamp, screen change): resync
        g["fx"] = float(cx)
    remaining = (g["tx"] - g["fx"]) * g["dir"]
    v = gait_speed(now - g["t0"], remaining, g["cruise"], carry=bool(g.get("carry")))
    slowing = v < g["v"]
    g["v"] = v
    if slowing and not g.get("settled") and v < WALK_CADENCE_MIN * WALK_NATURAL_H_PER_S * pet.height():
        # Braked to the clip's slowest cadence: the last stretch is the settle. The clip fades to idle now (JS stop
        # fade) while the window glides to the stop point, so the feet do not skate at the cadence floor.
        g["settled"] = True
        if g.get("hold") and g.get("then") is None:
            g["braced"] = True
            _brace(pet, g["dir"], 0.0)    # a jump follows (X1): stop the clip but keep facing the edge
        else:
            pet._set_locomotion("stop")
    step = v * dt
    if remaining <= step:
        pet.move(int(round(g["tx"])), ty)
        nxt = g.get("then")
        settled = bool(g.get("settled"))
        if nxt is not None and abs(nxt - pet.x()) > 1:
            # Braked for a retarget the other way (or too close to brake): walk on from rest, the turn first.
            urgent, carry, hold = bool(g.get("urgent")), bool(g.get("then_carry")), bool(g.get("then_hold"))
            _end_gait(pet, now)
            pet._set_locomotion(begin_walk(pet, int(nxt), ty, urgent=urgent, now=now, carry=carry, hold=hold))
        else:
            v_end, braced = g["v"], bool(g.get("braced"))
            _end_gait(pet, now)
            pet._walk_target = None
            need_stop = not settled or braced
            if getattr(pet, "_route", None) is not None:
                _leg_done(pet, now, v_end, stop_js=need_stop)   # the stop goes out before the route's `then` hook
            elif need_stop:
                pet._set_locomotion("stop")
        pet._report_screen(force=True)   # arrival: the place line must not lag behind her
        return
    g["fx"] += g["dir"] * step
    want_x = int(round(g["fx"]))
    dy = ty - cy
    lim = max(1.0, step)
    ny = cy + (dy if abs(dy) <= lim else int(math.copysign(lim, dy)))
    nx, ny = pet._clamp_pos(want_x, ny)
    if nx != want_x and nx == cx and ny == cy:
        # Blocked at the screen edge: stop where she stands.
        _end_gait(pet, now)
        pet._walk_target = None
        pet._set_locomotion("stop")
        abort_route(pet, "ekranın kenarına takıldın")
        pet._report_screen(force=True)
        return
    if nx != want_x:
        g["fx"] = float(nx)
    if (nx, ny) != (cx, cy):
        pet.move(nx, ny)
    _push_speed(pet, g, now)
    pet._report_screen()


# --- C5 X1 route + crossing maneuver ---------------------------------------------------------------------------
# `pet._route` is the only "still walking" signal: {x (final window x), istek, then, urgent, cross (body/crossing
# edges), i (next crossing), leg ("edge"/"final"/None), plan, state, stop, retarget, exclude}. `pet._maneuver` is the
# crossing's own airborne state (prep -> [sit] -> flight -> land); it never uses `_start_drop` (no `drop`
# interaction, no `release` log, no `_bump`). Floors come from the plan, never from `_screen_avail` mid-flight.
MANEUVER_MAX_S = 4.0          # safety: a flight that has not landed by then becomes a normal drop
HUNCH_RATE = 10.0             # 1/s: the new monitor's window height is applied damped after the landing
CLOTH_KICK_S = 0.16           # landing cloth push lasts as long as the drop's (setMotion(0, v) then (0, 0))


def walking(pet) -> bool:
    """Still walking: a route (legs + maneuvers) is under way, or a bare walk target (legacy callers)."""
    return getattr(pet, "_route", None) is not None or bool(getattr(pet, "_walk_target", None))


def airborne(pet) -> bool:
    m = getattr(pet, "_maneuver", None)
    return m is not None and m.get("phase") == "flight"


def _brace(pet, d: int, crouch: float) -> None:
    """Stop the walk clip, keep facing `d` (and dip `crouch` for a launch). JS hook `__lucy.brace`."""
    pet._walk_dir = "stop"
    side = "right" if d > 0 else "left"
    pet._js(f"window.__lucy && window.__lucy.brace && window.__lucy.brace('{side}',{max(0.0, crouch):.2f})")


def _flight(pet, d: int, shape: dict | None, land: dict | None = None) -> None:
    """Takeoff (shape) / landing (None) for the frontend flight layer, JS hook `__lucy.flight`: at takeoff the walk
    or seat base crossfades to idle over most of the time in the air and the tuck eases in (no one-frame cut to an
    upright pose); at the landing the tuck eases out under the crouch. Sent before the `falling` pose / after the
    `landing` pose, so the frontend draws this fall as a flight. `land` = the predicted touchdown {at (epoch s),
    impact (0..1.2)}: the frontend starts the landing crouch then, even if the `landing` message arrives late."""
    if shape is None:
        pet._js("window.__lucy && window.__lucy.flight && window.__lucy.flight(null)")
        return
    pet._walk_dir = "stop"
    side = "right" if d > 0 else "left"
    tail = f",{land['at'] * 1000.0:.0f},{land['impact']:.2f}" if land else ""
    pet._js(f"window.__lucy && window.__lucy.flight && window.__lucy.flight('{side}',{shape['tuck']:.2f},"
            f"{shape['fade']:.2f}{tail})")


def _unseat(pet, d: int, fade: float) -> None:
    """edge_sit scoot: the frontend starts unfolding the seat over `fade` s (scoot + fall), JS hook `__lucy.unseat`.
    The posture stays 'sitting' until the takeoff's 'falling' (the authority decides; this only starts the render)."""
    side = "right" if d > 0 else "left"
    pet._js(f"window.__lucy && window.__lucy.unseat && window.__lucy.unseat('{side}',{fade:.2f})")


def _route_geoms(pet) -> list:
    try:
        return [tuple(m["geom"]) for m in pet._roam_screens()]
    except (RuntimeError, OSError, AttributeError, TypeError, ValueError, KeyError):
        return []


def _note(kind: str, amount: float, now: float) -> None:
    if amount <= 0:
        return
    try:
        from core.mind import motion
        motion.note_effort(kind, amount, now=now)
    except (ImportError, AttributeError, TypeError, ValueError):
        _swallowed()


def _watch_screens(pet) -> None:
    """screenAdded/Removed abort a route (the planned floors are stale). Connected once, GUI thread."""
    if getattr(pet, "_route_screen_hook", False):
        return
    try:
        from PySide6.QtGui import QGuiApplication
        app = QGuiApplication.instance()
        if app is None:
            return
        app.screenAdded.connect(lambda *_a: on_screens_changed(pet))
        app.screenRemoved.connect(lambda *_a: on_screens_changed(pet))
        pet._route_screen_hook = True
    except (ImportError, RuntimeError, AttributeError, TypeError):
        _swallowed()


def on_screens_changed(pet) -> None:
    abort_route(pet, "ekranlar değişti", drop=True)


def _left_spot() -> None:
    """Every walk starts here: a watch seat she had arrived at is no longer where she is (C5 V1 evidence; the shell
    never sets a `walking` posture, so POSTURE_CHANGED cannot tell it)."""
    try:
        from body import watch_seat
        watch_seat.left_spot()
    except (ImportError, AttributeError, TypeError, ValueError, RuntimeError):
        _swallowed()


def start_route(pet, tx: int, cmd: dict | None = None, now: float | None = None) -> None:
    """`walk_to` (GUI thread): a route to window x `tx`. Edges with a floor change become crossing maneuvers;
    a plain walk is a one-leg route. In the air the new target waits for the landing."""
    now = time.time() if now is None else now
    cmd = dict(cmd or {})
    _left_spot()
    r, m = getattr(pet, "_route", None), getattr(pet, "_maneuver", None)
    if m is not None and m.get("phase") in ("flight", "land") and r is not None:
        r["retarget"] = (int(tx), cmd)
        _walk_log(f"route: new target x={tx} after the landing")
        return
    if m is not None:
        _cancel_maneuver(pet)
    if r is not None:
        _then_failed(pet, r, "yeni hedef")    # a replaced route's follow-up (S1 seat) fails, never lingers
    w, h = pet.width(), pet.height()
    ledge = cmd.get("ledge")
    # S1: a window top (body/crossing.ledge_crossing) is the last crossing; the floor crossings lead to its side.
    end_cx = (ledge["edge"] - ledge["dir"]) if ledge else tx + w / 2.0
    xs = cx.crossings(pet.x() + w / 2.0, end_cx, pet.y() + h, _route_geoms(pet), h)
    if ledge:
        xs = xs + [dict(ledge)]
    pet._route = {"x": int(tx), "istek": str(cmd.get("istek") or ""), "then": cmd.get("then"),
                  "urgent": str(cmd.get("source") or "user") == "user" or bool(cmd.get("istek")),
                  "cross": xs, "i": 0, "leg": None, "plan": None, "state": {}, "stop": False, "retarget": None,
                  "exclude": (), "ledge": dict(ledge) if ledge else None}
    if xs:
        _watch_screens(pet)
        _walk_log("route x=%d crossings=%s" % (tx, [(c["edge"], c["from_floor"], c["to_floor"]) for c in xs]))
    _next_leg(pet, now)


def _next_leg(pet, now: float) -> None:
    r = getattr(pet, "_route", None)
    if r is None:
        return
    if r["stop"]:
        _finish_route(pet, now, stop_js=True)
        return
    w, h = pet.width(), pet.height()
    if r["i"] < len(r["cross"]):
        c = r["cross"][r["i"]]
        if c.get("ledge"):
            # S1: the window is read again before the leg to its side (it may have moved or closed meanwhile).
            refresh = getattr(pet, "_ledge_refresh", None)
            if callable(refresh):
                fresh, why = refresh(c)
                if fresh is None:
                    abort_route(pet, why)
                    return
                r["cross"][r["i"]] = c = fresh
                r["ledge"] = dict(fresh)
        d, edge = c["dir"], c["edge"]
        st = body_state()
        gap = {"dy": c["to_floor"] - c["from_floor"], "dx": c["gap"], "h": h,
               "reach": d * (r["x"] + w / 2.0 - edge),
               "runway": ((edge - c["from_lo"]) if d > 0 else (c["from_hi"] - edge)) - 0.1 * h,
               "span": (c["to_hi"] - edge) if d > 0 else (edge - c["to_lo"])}
        p = cx.plan(gap, cruise_speed(h, cadence_factor(st, r["urgent"])), st, random, exclude=r["exclude"])
        r.update(plan=p, state=st, exclude=())
        _walk_log(f"[walk] crossing plan style={p['style']} dy={gap['dy']} gap={c['gap']} standoff={p['standoff']:.0f}"
                  f" probs={p['probs']} state={ {k: round(float(v), 2) for k, v in st.items()} }")
        _start_leg(pet, int(round(edge - d * p["standoff"] - w / 2.0)), "edge", now,
                   carry=p["carry"], hold=not p["carry"])
    else:
        _start_leg(pet, r["x"], "final", now)


def _start_leg(pet, tx: int, kind: str, now: float, carry: bool = False, hold: bool = False) -> None:
    r = pet._route
    tx, ty = pet._clamp_pos(int(tx), pet._bottom_y())
    r["leg"] = kind
    if abs(tx - pet.x()) <= 1 and getattr(pet, "_gait", None) is None:
        if tx != pet.x():
            pet.move(tx, pet.y())
        # Already there (e.g. landed on the target): face the viewer again, unless a crossing maneuver begins.
        _leg_done(pet, now, 0.0, stop_js=True)
        return
    was = pet._walk_dir if pet._walk_target else None
    d = begin_walk(pet, tx, ty, urgent=r["urgent"], now=now, carry=carry, hold=hold)
    if d != was:
        pet._set_locomotion(d)


def _leg_done(pet, now: float, v_end: float, stop_js: bool = False) -> bool:
    """A route leg arrived. True = a crossing maneuver begins now (the caller keeps the clip for it). `stop_js`: the
    walk clip still has to stop when no maneuver begins; it is sent BEFORE the route's `then` hook (R1b: a seat the
    hook makes, e.g. C5 V1 `otur`, would otherwise be overridden by a later `stop` -> idle base)."""
    r = getattr(pet, "_route", None)
    if r is None:
        if stop_js:
            pet._set_locomotion("stop")
        return False
    kind, r["leg"] = r["leg"], None
    if r["stop"] or kind != "edge" or r["i"] >= len(r["cross"]):
        _finish_route(pet, now, stop_js=stop_js)
        return False
    _begin_maneuver(pet, now, v_end)
    if getattr(pet, "_route", None) is None:     # the launch was called off (S1 window closed)
        if stop_js:
            pet._set_locomotion("stop")
        return False
    return True


def _finish_route(pet, now: float, stop_js: bool = False) -> None:
    """The route is over (arrived or stopped). The arrival itself is judged from the body's place by
    `_report_roam_end` (no assumed success). `then` (S1 seat etc.) goes to the shell's `_route_then` hook."""
    r, pet._route = getattr(pet, "_route", None), None
    if r is None:
        return
    if stop_js:
        pet._set_locomotion("stop")
    _walk_log(f"route done x={pet.x()} target={r['x']}{' (stopped)' if r['stop'] else ''}")
    hook = getattr(pet, "_route_then", None)
    if r.get("then") and callable(hook):
        try:
            hook(r["then"], r)        # arrived, or stopped (`r["stop"]`): the hook judges, nothing is assumed
        except (RuntimeError, AttributeError, TypeError, ValueError, KeyError):
            _swallowed()


def _then_failed(pet, r: dict | None, reason: str) -> None:
    """A route with a `then` ended without arriving: the follow-up action fails (no assumed success)."""
    hook = getattr(pet, "_route_then_fail", None)
    if r and r.get("then") and callable(hook):
        try:
            hook(r["then"], reason)
        except (RuntimeError, AttributeError, TypeError, ValueError, KeyError):
            _swallowed()


def _cancel_maneuver(pet) -> None:
    """Drop a maneuver that has not left the ground (prep / sit): the depth target comes back."""
    m, pet._maneuver = getattr(pet, "_maneuver", None), None
    if m is not None:
        pet._depth_target = m["depth_target"]


def stop_route(pet, now: float | None = None) -> None:
    """`stop`: no further legs. Grounded maneuvers end where she is (seated stays seated); in the air she lands
    first and the route ends there."""
    now = time.time() if now is None else now
    r, m = getattr(pet, "_route", None), getattr(pet, "_maneuver", None)
    if r is None:
        return
    r["stop"], r["retarget"] = True, None
    if m is not None:
        m["depth_target"] = pet._depth
        if m["phase"] in ("prep", "sit"):
            _cancel_maneuver(pet)
            _finish_route(pet, now, stop_js=m["phase"] == "prep")


def end_route(pet, now: float | None = None) -> None:
    """Stopped where she stands (no brake possible): end a grounded route now."""
    if getattr(pet, "_route", None) is not None and getattr(pet, "_maneuver", None) is None:
        _finish_route(pet, time.time() if now is None else now)


def abort_route(pet, reason: str, drop: bool = False) -> bool:
    """Grab, drag, reload, screen change, blocked path: the route ends half-way (`yarida` + reason). In the air,
    `drop=True` hands her to a normal drop (the planned floor is no longer trusted)."""
    r, m = getattr(pet, "_route", None), getattr(pet, "_maneuver", None)
    if r is None and m is None:
        return False
    pet._route, pet._maneuver = None, None
    was_air = m is not None and m.get("phase") == "flight"
    if was_air:
        _flight(pet, 0, None)                 # the air pose ends; a drop (if any) draws a normal fall
    if m is not None:
        pet._depth_target = pet._depth if getattr(pet, "_dragging", False) else m["depth_target"]
        if m.get("phase") in ("flight", "land"):
            _walk_log(f"[walk] maneuver end aborted style={m['p']['style']} why={reason}")
    _walk_log(f"route aborted: {reason}")
    req = getattr(pet, "_roam_req", None)
    if req:
        pet._roam_req = None
        pet._report_walk(str(req.get("istek") or ""), "yarida", neden=reason)
    if was_air and drop and not getattr(pet, "_dragging", False):
        pet._start_drop(allow_ledge=False, quiet=True)   # she was jumping by herself: not "Eray dropped me"
    _then_failed(pet, r, reason)
    return True


def _route_interrupted(pet) -> str:
    """Why an active route can no longer go on (someone else took the body), or ""."""
    r, m = getattr(pet, "_route", None), getattr(pet, "_maneuver", None)
    if getattr(pet, "_dragging", False):
        return "yolda tutuldun"
    if getattr(pet, "_dropping", False):
        return "yolda düştün"
    if getattr(pet, "_sitting", None) is not None:
        return "bir pencereye oturdun"
    if m is None and r is not None and r.get("leg") and not pet._walk_target:
        return "yürüyüşün yarıda kesildi"
    if m is not None and m.get("phase") == "sit":
        try:
            from core import posture
            if posture.current() != "sitting":
                return "kenardaki oturuşun bozuldu"
        except (ImportError, AttributeError, RuntimeError):
            _swallowed()
    return ""


def _ledge_moved(pet, c: dict, now: float) -> bool:
    """S1, at the window's side before the launch: read the window again. Closed -> the route aborts; moved (a side
    or the top by more than 2 px) -> plan again from here (`_next_leg`). True = the launch does not happen now."""
    refresh = getattr(pet, "_ledge_refresh", None)
    if not callable(refresh):
        return False
    fresh, why = refresh(c)
    if fresh is None:
        abort_route(pet, why)
        return True
    if fresh["dir"] == c["dir"] and all(abs(fresh[k] - c[k]) <= 2 for k in ("edge", "to_floor", "to_lo", "to_hi")):
        return False
    _walk_log(f"[walk] window moved before the jump: top {c['to_floor']:.0f}->{fresh['to_floor']:.0f}, plan again")
    _next_leg(pet, now)
    return True


def _begin_maneuver(pet, now: float, v_in: float) -> None:
    r = pet._route
    c, p = r["cross"][r["i"]], r["plan"]
    if c.get("ledge") and _ledge_moved(pet, c, now):
        return
    m = {"phase": None, "c": c, "p": p, "v_in": float(v_in), "depth_target": pet._depth_target, "t0": now}
    pet._depth_target = pet._depth            # depth / height frozen until the landing settles
    pet._maneuver = m
    if p["style"] == "edge_sit":
        if pet._set_pose("sitting", reason="crossing", source="self"):
            pet._record_pose_safe("sitting")
            m["phase"] = "sit"
            _walk_log(f"[walk] crossing prep style=edge_sit dwell={p['dwell']:.2f}s")
            return
        # The seat was refused (Eray's pose rule, a stronger seat): choose again without it.
        _cancel_maneuver(pet)
        r["exclude"] = ("edge_sit",)
        _next_leg(pet, now)
        return
    if p["prep"] > 0:
        m["phase"] = "prep"
        _brace(pet, c["dir"], p["crouch"])
        _walk_log(f"[walk] crossing prep style={p['style']} crouch={p['crouch']:.2f} prep={p['prep']:.2f}s")
        return
    _takeoff(pet, m, now)


def _takeoff(pet, m: dict, now: float) -> None:
    c, p = m["c"], m["p"]
    d = c["dir"]
    w, h = pet.width(), pet.height()
    vx = cx.takeoff_vx(p, m["v_in"])
    b0 = float(pet.y() + h)
    u0 = d * (pet.x() + w / 2.0 - c["edge"])
    # The touchdown the flight tick will find, solved now: the frontend lands on time (wall clock) even when the
    # shell's `landing` message reaches it late.
    land = None
    pl = cx.predict_landing(c, u0, vx, b0, float(p["vy"]))
    if pl is not None:
        lp = cx.landing(pl["vy"], h, p, (getattr(pet, "_route", None) or {}).get("state") or {})
        land = {"at": now + pl["t"], "impact": min(1.2, max(0.25, lp["impact"] / 5000.0))}   # as setLandingImpact
    # In stride / from the seat / after the crouch: the frontend blends into the air pose (no clip cut).
    _flight(pet, d, cx.flight_shape(p, c["to_floor"] - b0, h), land)
    m.update(phase="flight", t0=now, u0=u0, b0=b0, b_prev=b0, vx=vx,
             vy=float(p["vy"]), floor_max=float(max(c["from_floor"], c["to_floor"])))
    pet._set_pose("falling", reason="crossing")    # physical flow (posture authority), not a drop
    pet._record_pose_safe("falling")
    for kind, amt in cx.effort(p, h).items():
        _note(kind, amt, now)
    _walk_log(f"[walk] maneuver takeoff style={p['style']} vx={vx:.0f} vy={p['vy']:.0f} "
              f"dy={c['to_floor'] - c['from_floor']} u0={m['u0']:.0f}")


def _flight_tick(pet, m: dict, now: float) -> None:
    c = m["c"]
    d, w, h = c["dir"], pet.width(), pet.height()
    t = now - m["t0"]
    u = m["u0"] + m["vx"] * t
    b = m["b0"] + m["vy"] * t + 0.5 * cx.GRAVITY * t * t
    vy_t = m["vy"] + cx.GRAVITY * t
    floor = cx.floor_under(c, u)
    if floor is not None and vy_t > 0 and m["b_prev"] < floor <= b:
        # Descending and crossing the planned floor from above: land exactly where the parabola meets it.
        th = cx.fall_time(m["vy"], floor - m["b0"])
        if th is not None and 0 <= th <= t:
            u, vy_t = m["u0"] + m["vx"] * th, m["vy"] + cx.GRAVITY * th
        _land(pet, m, u, floor, vy_t, now)
        return
    if t > MANEUVER_MAX_S or b > m["floor_max"] + h:
        abort_route(pet, "inecek yer bulamadın", drop=True)
        return
    m["b_prev"] = b
    nx, ny = pet._clamp_pos(int(round(c["edge"] + d * u - w / 2.0)), int(round(b - h)))
    if (nx, ny) != (pet.x(), pet.y()):
        pet.move(nx, ny)
    pet._hold_vx, pet._hold_vy = d * m["vx"], -vy_t     # cloth / hair: same as a fall (+y up)
    pet._send_motion()
    pet._report_screen()


def _land(pet, m: dict, u: float, floor: float, vy_land: float, now: float) -> None:
    r, c, p = pet._route, m["c"], m["p"]
    d, w, h = c["dir"], pet.width(), pet.height()
    nx, ny = pet._clamp_pos(int(round(c["edge"] + d * u - w / 2.0)), int(round(floor - h)))
    pet.move(nx, ny)
    lp = cx.landing(vy_land, h, p, (r or {}).get("state") or {})
    pet._hold_vx = pet._hold_vy = 0.0
    pet._js(f"window.__lucy && window.__lucy.setLanding && window.__lucy.setLanding({lp['impact']:.0f})")
    pet._set_pose("landing", reason="crossing")
    pet._record_pose_safe("landing")
    _flight(pet, d, None)                     # after `landing`: the crouch starts from the air pose
    pet._js(f"window.__lucy && window.__lucy.setMotion && window.__lucy.setMotion(0,{min(1500.0, vy_land * 0.35):.0f})")
    drop = floor - m["b0"]
    _note("fall", 0.5 * drop / h if drop > 0 else 0.0, now)
    back = u <= 0 and floor == c["from_floor"]
    m.update(phase="land", t0=now, recover=lp["recover"], back=back, cloth=True, t_last=now)
    _walk_log(f"[walk] maneuver landed style={p['style']} at=({nx},{ny}) vy={vy_land:.0f} "
              f"crouch={lp['crouch']:.2f}{' back on the start floor' if back else ''}")
    pet._report_screen()


def _settle_height(pet, dt: float) -> None:
    """The entry hunch: the new monitor's window height (depth clamp) is reached damped, bottom fixed."""
    if not (hasattr(pet, "_max_window_height") and hasattr(pet, "resize")):
        return
    try:
        if hasattr(pet, "_depth_enabled") and not pet._depth_enabled():
            return
        from body.pet_config import DEPTH_MAX, DEPTH_MODE, GENISLIK, YUKSEKLIK
        depth = DEPTH_MAX if DEPTH_MODE == "headroom" else pet._depth
        want = pp.window_height(depth, YUKSEKLIK, max_h=pet._max_window_height())
        h = pet.height()
        if want == h:
            return
        nh = h + (want - h) * (1.0 - math.exp(-HUNCH_RATE * dt))
        nh = int(round(nh)) if abs(want - nh) >= 1 else want
        if nh == h:
            nh = want
        bottom = pet.y() + h
        pet.resize(GENISLIK, nh)
        pet.move(pet.x(), bottom - nh)
    except (ImportError, AttributeError, TypeError, ValueError, RuntimeError):
        _swallowed()


def _land_tick(pet, m: dict, now: float) -> None:
    dt = max(0.0, now - m.get("t_last", now))
    m["t_last"] = now
    if m.get("cloth") and now - m["t0"] >= CLOTH_KICK_S:
        m["cloth"] = False
        pet._js("window.__lucy && window.__lucy.setMotion && window.__lucy.setMotion(0,0)")
    _settle_height(pet, dt)
    if now - m["t0"] < m["recover"]:
        return
    r = pet._route
    pet._maneuver = None
    pet._depth_target = m["depth_target"]
    pet._set_pose("standing", reason="crossing")
    pet._record_pose_safe("standing")
    if r is None:
        return
    if not m.get("back"):
        r["i"] += 1
        if m["c"].get("ledge"):
            # S1: on the window's top edge — the route ends here (no walk on a window top); `then` judges the seat
            # (a stop or a new target given in the air fails it, and the shell lets her fall off).
            _finish_route(pet, now)
            return
    if r.get("retarget") and not r["stop"]:
        tx, cmd = r["retarget"]
        _then_failed(pet, r, "yeni hedef")
        pet._route = None
        start_route(pet, tx, cmd, now=now)
        return
    _next_leg(pet, now)


def _maneuver_tick(pet, now: float) -> None:
    m = pet._maneuver
    ph = m["phase"]
    if ph == "prep":
        if now - m["t0"] >= m["p"]["prep"]:
            _takeoff(pet, m, now)
    elif ph == "sit":
        c, p = m["c"], m["p"]
        if now - m["t0"] < p["dwell"]:
            return
        # Scoot over the edge, then slide down (a physical fall from the seat).
        d, w = c["dir"], pet.width()
        u = d * (pet.x() + w / 2.0 - c["edge"])
        if not m.get("unseat"):
            # The seat starts unfolding with the scoot, on this clock (X1 r4: the `flight` message reached the
            # frontend up to 0.6 s after the takeoff, so an unfold started there snapped at the landing).
            m["unseat"] = True
            _unseat(pet, d, cx.unseat_fade(u, pet.height(), c["to_floor"] - c["from_floor"]))
        if u >= 1.0:
            _takeoff(pet, m, now)
            return
        m["scoot"] = m.get("scoot", 0.0) + cx.SCOOT_RATE * pet.height() * min(0.1, max(0.0, now - m.get("t_last", now)))
        m["t_last"] = now
        step = min(int(m["scoot"]), int(math.ceil(1.0 - u)))
        if step > 0:
            m["scoot"] -= step
            pet.move(pet.x() + d * step, pet.y())
    elif ph == "flight":
        _flight_tick(pet, m, now)
    elif ph == "land":
        _land_tick(pet, m, now)


class LocomotionMixin:
    """DesktopPetWindow karışımı: yürüme/bırakma fiziği ve inisiyatif gezinmesi."""

    def _start_drop(self, allow_ledge: bool = True, quiet: bool = False):
        """A physical fall. `quiet`: nobody let go of her (a crossing aborted mid-air by a reload / screen change,
        X1): no `drop` interaction, so it is not perceived as Eray dropping her."""
        self._walk_target = None
        self._set_locomotion("stop")
        # Pencere kenarına bırakıldı mı? (görev çubuğu yerine pencere üstü)
        if allow_ledge and getattr(self, "_sitting", None) is None:
            try:
                ledge = pet_windows.find_ledge(
                    self.x(), self.x() + self.width(), self.y() + self.height(),
                    exclude_hwnds=getattr(self, "_own_hwnds", lambda: set())(),
                    tol=LEDGE_TOL, min_overlap=LEDGE_MIN_OVERLAP,
                    tol_above=LEDGE_TOL,
                    tol_below=int(self.height() * LEDGE_DROP_BELOW_RATIO),
                )
            except Exception:
                ledge = None
            if ledge is not None:
                try:
                    recent = (time.time() - float(getattr(self, "_ledge_last_leave_at", 0.0) or 0.0)) < LEDGE_RESIT_COOLDOWN_SEC
                    same = int(ledge.hwnd) == int(getattr(self, "_ledge_last_hwnd", 0) or 0)
                    if recent and same:
                        ledge = None
                except Exception:
                    _swallowed()
            if ledge is not None and self._sit_on_ledge(ledge):
                return
        self._sitting = None
        self._dropping = True
        self._drop_vy = 0.0
        # Bırakma momentumu: sürükleme hızının yarısı yatayda devam eder.
        self._drop_vx = pp.clamp_velocity(self._hold_vx * 0.5, 2500.0)
        self._hold_vx = 0.0
        self._hold_vy = 0.0
        self._set_pose("falling")
        self._record_pose_safe("falling")
        _hold_log(f"{'fall' if quiet else 'release'} vx={self._drop_vx:.0f} depth={self._depth:.2f}")
        if quiet:
            return
        try:
            from server import emit_interaction_threadsafe
            emit_interaction_threadsafe("drop", "body", 0.5, "pet")
        except Exception:
            _swallowed()

    def _pump_moves(self):
        while not self._cmd_q.empty():
            try:
                self._handle_cmd(self._cmd_q.get_nowait())
            except Exception:
                _swallowed()
        if getattr(self, "_route", None) is not None or getattr(self, "_maneuver", None) is not None:
            why = _route_interrupted(self)
            if why:
                abort_route(self, why)
        if getattr(self, "_roam_req", None) and not walking(self):
            self._report_roam_end()   # istekli yürüyüş bitti (vardı / yolda durdu): sonuç gövdenin yerinden

        now = time.time()
        gap = now - self._last_tick
        dt = min(0.1, max(1e-4, gap))
        self._last_tick = now
        freeze = gap > TICK_FREEZE_LOG_S
        if ((freeze or (_BODY_TELEMETRY and gap > TICK_GAP_LOG_S))
                and (self._walk_target or getattr(self, "_maneuver", None) is not None)):
            m = getattr(self, "_maneuver", None)
            _walk_log(f"[walk] gui tick gap {gap * 1000:.0f}ms phase={(m or {}).get('phase') or 'walk'}",
                      level="warning" if freeze else "debug")

        # Walk cleared elsewhere (grab, ledge, pose, drop): end the gait before the ledge early return, or a ledge
        # seat keeps it alive until she leaves.
        if getattr(self, "_gait", None) is not None and not self._walk_target:
            _end_gait(self, now)
        # Pencere kenarında oturuyorsa: pencereyi takip et / kaybolursa düş.
        tick_sit = getattr(self, "_tick_sitting", None)
        if callable(tick_sit) and tick_sit(now):
            return
        # Idle tick: nothing below would run (each block is gated on one of these), so return before
        # any geometry/JS work. The timer itself never stops: it is the only drain of the cross-thread
        # _cmd_q above, and a QTimer cannot be restarted from a non-Qt thread.
        maneuver = getattr(self, "_maneuver", None)
        if (not self._walk_target and not self._dropping and not self._dragging
                and self._walk_dir not in ("left", "right", "forward", "back")
                and abs(self._depth_target - self._depth) <= 1e-4
                and maneuver is None and getattr(self, "_route", None) is None):
            note_rest = getattr(self, "_note_rest", None)   # (a bare test stub has none)
            if callable(note_rest):
                note_rest()   # she stands still: remember the place for the next start (body/geometry.py)
            return

        self._rest_armed = True   # she moved (or is moving): the next rest is worth remembering (`_note_rest`)
        # --- Derinlik geçişi: yaklaşma/uzaklaşma (pencere büyür/küçülür) ---
        if abs(self._depth_target - self._depth) > 1e-4 and not self._dragging and maneuver is None:
            self._depth, done = pp.depth_step(self._depth, self._depth_target, dt, DEPTH_RATE)
            self._apply_depth()
            if done:
                # Son 1 px'i garanti et: throttle yüzünden 388'de kalmasın.
                self._apply_depth(force=True)
                if self._walk_dir in ("forward", "back"):
                    self._walk_target = None
                    self._set_locomotion("stop")
                    _walk_log(f"[depth] hedefe ulaştı depth={self._depth:.3f} h={self.height()}")
        self._log_depth(now)

        # Emniyet kemeri: yürüme aktifken (x, y, YÜKSEKLİK) 300 ms değişmezse dur.
        if self._walk_dir in ("left", "right", "forward", "back") and not self._dropping and maneuver is None:
            pos = (self.x(), self.y(), self.height())
            if pos != self._last_pos:
                self._last_pos = pos
                self._last_move_t = now
            elif now - self._last_move_t > 0.3:
                self._walk_target = None
                self._depth_target = self._depth
                self._set_locomotion("stop")
                self._last_move_t = now
                try:
                    from core import self_state
                    self_state.record_state("idle")
                    _walk_log("watchdog: 300ms hareketsizlik -> stopWalk/idle", level="warning")
                except Exception:
                    _swallowed()

        # Sürüklerken imleç durursa hız sıfıra sönsün (yoksa hep yatar kalır).
        if self._dragging and (now - self._last_drag_t) > 0.05:
            decay = math.exp(-8.0 * dt)
            self._hold_vx *= decay
            self._hold_vy *= decay
            if abs(self._hold_vx) < 5.0:
                self._hold_vx = 0.0
            if abs(self._hold_vy) < 5.0:
                self._hold_vy = 0.0
            self._send_motion()

        # Sürükleme telemetrisi: hız + ivme (system.log'a kanıt).
        if self._dragging and (now - getattr(self, "_last_drag_log_t", 0.0)) > (1.0 / DRAG_LOG_HZ):
            self._last_drag_log_t = now
            speed = math.hypot(self._hold_vx, self._hold_vy)
            ax_now = getattr(self, "_drag_ax", 0.0)
            ay_now = getattr(self, "_drag_ay", 0.0)
            _hold_log(f"drag vx={self._hold_vx:.0f} vy={self._hold_vy:.0f} "
                      f"ax={ax_now:.0f} ay={ay_now:.0f} speed={speed:.0f} "
                      f"region={getattr(self, '_hold_region', '?')}")
            if speed > 1800:
                from core.system_log import system_log
                system_log("info", "mood", f"harsh drag speed={speed:.0f} ax={ax_now:.0f}")
            # Yön değişimi (sert sallama) anında ayrıca logla.
            cur_dir = 1 if self._hold_vx > 120 else (-1 if self._hold_vx < -120 else 0)
            last_dir = getattr(self, "_last_drag_dir", 0)
            if cur_dir and last_dir and cur_dir != last_dir:
                _hold_log(f"drag direction flip vx={self._hold_vx:.0f} ax={ax_now:.0f}", level="warning")
            if cur_dir:
                self._last_drag_dir = cur_dir

        if self._dropping and self._dragging:
            # Emniyet: elde tutulan Lucy'ye yerçekimi UYGULANMAZ (tutma düşüşü bitirir).
            self._dropping = False
            self._drop_vx = 0.0
            self._drop_vy = 0.0
        if self._dropping:
            self._drop_vy += DROP_GRAVITY * dt
            nx = self.x() + int(self._drop_vx * dt)
            ny = self.y() + int(self._drop_vy * dt)
            self._drop_vx *= math.exp(-DROP_FRICTION * dt)
            bx, by = self._clamp_pos(nx, ny)
            self.move(bx, by)
            # Düşerken pencere hızı: saç/etek yukarı savrulsun (+y yukarı → vy negatif).
            self._hold_vx = self._drop_vx
            self._hold_vy = -self._drop_vy
            self._send_motion()
            self._report_screen()
            if by >= self._bottom_y():
                impact = self._drop_vy
                self._dropping = False
                self._drop_vy = 0.0
                self._drop_vx = 0.0
                self._hold_vx = 0.0
                self._hold_vy = 0.0
                self._js("window.__lucy && window.__lucy.setLanding && "
                         f"window.__lucy.setLanding({impact:.0f})")
                self._set_pose("landing")
                self._report_screen(force=True)   # landed: the place line names the floor she is on
                from perception import touch_gate
                touch_gate.note_settle()
                self._bump()
                self._record_pose_safe("landing")
                # İniş darbesi: kumaş aşağı savrulur (vy pozitif → sözde kuvvet aşağı).
                self._js("window.__lucy && window.__lucy.setMotion && "
                         f"window.__lucy.setMotion(0,{min(1500.0, impact * 0.35):.0f})")
                QTimer.singleShot(160, lambda: self._js(
                    "window.__lucy && window.__lucy.setMotion && window.__lucy.setMotion(0,0)"))
                # Tek iniş saati PostureMachine.LANDING_SEC: kayıt ondan SONRA (eskiden 750 ms < 900 ms
                # → character_state "landing"de kalıyordu).
                from core.posture.machine import LANDING_SEC
                QTimer.singleShot(int(LANDING_SEC * 1000) + 60, self._record_pose_if_settled)
                _hold_log(f"landed impact={impact:.0f} at=({self.x()},{self.y()})")
            return
        if getattr(self, "_maneuver", None) is not None:
            _maneuver_tick(self, now)
            return
        if self._walk_target:
            _gait_tick(self, now, min(dt, GAIT_DT_MAX))

    def _initiative_roam(self, hedef: dict | None = None) -> bool:
        """İnisiyatif motoru 'gezin' dedi: uygunsa yürü (thread-safe kuyruk). Kuyruğa girdiyse True.

        `hedef` yoksa (doğrudan çağrı) `kesif` niyeti. İnisiyatif yolunda (CT1 B9) backend niyeti söyler
        (`{"niyet": "kesif"}`): inisiyatif iş parçacığından çağrıldığı için burada Qt'ye DOKUNULMAZ; niyet
        kuyruğa `roam` komutu olarak girer, yer GUI iş parçacığında (`_handle_cmd` → `_roam_to`) kabuğun geometrisiyle
        çözülür (K4). Hazır x'li hedef doğrudan `walk_to`. Dönüş "kuyruğa girdi"dir; varış doğrulaması C5'te."""
        try:
            from core import posture
            if posture.current() != "standing":
                return False
        except Exception:
            return False
        if self._dragging or self._dropping or walking(self):
            return False
        if getattr(self, "_sitting", None) is not None:
            return False
        if abs(self._depth_target - self._depth) > 1e-4:
            return False
        if hedef is None:
            hedef = {"niyet": "kesif"}   # no fixed 140 px step: the place comes from destinations (W1)
        if "x" in hedef:
            _walk_log(f"gezinme hedefi x={hedef['x']} ({hedef.get('monitor', '')})")
            return bool(self.enqueue({"op": "walk_to", "x": int(hedef["x"]), "source": "auto"}))
        niyet = str(hedef.get("niyet") or "")
        cmd = {"op": "roam", "niyet": niyet, "source": "auto"}
        for k in ("ekran", "istek"):   # Eray'ın istediği yön ve isteğin kimliği (sonuç `initiative.note_walk`'a)
            if hedef.get(k):
                cmd[k] = str(hedef[k])
        return bool(niyet) and bool(self.enqueue(cmd))

    def _roam_to(self, cmd: dict) -> bool:
        """GUI iş parçacığı (`_handle_cmd`): `roam` niyetinin yerini çöz ve oraya yürü. Kuyrukta beklerken Lucy
        tutulduysa/düştüyse/oturduysa yürümez. Yer yoksa False (yalnız günlük; dürtü backend'de zaten harcandı).
        CT1 final: kuyrukta beklerken başka bir yürüme (Eray'ın walk_to'su) başladıysa onu ezmez; ayakta değilken (iniş,
        yatma) yürümez."""
        cmd = cmd or {}
        istek, ekran = str(cmd.get("istek") or ""), str(cmd.get("ekran") or "")
        if self._dragging or self._dropping or walking(self) or getattr(self, "_sitting", None) is not None:
            self._report_walk(istek, "engellendi", neden="o an tutuluyordun, düşüyordun ya da zaten yürüyordun")
            return False
        try:
            from core import posture
            if posture.current() != "standing":
                self._report_walk(istek, "engellendi", neden="ayakta değildin")
                return False
        except (ImportError, AttributeError, RuntimeError):
            self._report_walk(istek, "engellendi", neden="duruşun okunamadı")
            return False
        hedef = self._roam_destination(str(cmd.get("niyet") or ""), ekran)
        if not hedef:
            _walk_log(f"gezinme: '{cmd.get('niyet')}' ({ekran or 'yön yok'}) için uygun yer yok")
            self._report_walk(istek, "yer_yok", neden=self._roam_no_place(ekran))
            return False
        _walk_log(f"gezinme hedefi x={hedef['x']} ({hedef.get('monitor', '')})")
        walk = {"op": "walk_to", "x": int(hedef["x"]), "source": str(cmd.get("source") or "auto")}
        if istek:
            walk["istek"] = istek   # Eray asked: she walks a little faster (W1 cadence)
        self._handle_cmd(walk)
        if istek:
            self._roam_req = {"istek": istek, "x": int(hedef["x"]), "geom": hedef.get("geom")}
            self._report_walk(istek, "yola_cikti")
        return True

    def _report_walk(self, istek: str, durum: str, neden: str = "") -> None:
        """İstekli yürüyüşün kabuktaki gerçek sonucu backend'e (`initiative.note_walk`; istek kimliği yoksa hiçbir
        şey). Bildirim düşerse yürüyüş yine sürer; istek tarafı "haber gelmedi" der (sahte başarı yok)."""
        if not istek:
            return
        try:
            from core.mind import initiative
            initiative.note_walk(istek, durum, neden=neden)
        except (ImportError, AttributeError, TypeError, ValueError, RuntimeError):
            _swallowed()

    def _roam_no_place(self, ekran: str) -> str:
        """Yer bulunamadıysa nedeni (geometriden): o yönde monitör yok mu, yoksa o ekranda boş yer mi yok."""
        if not ekran:
            return "gidecek boş bir yer yoktu"
        from body import destinations
        try:
            yan = destinations.yandaki(self._roam_screens(), {"x": self.x(), "w": self.width()}, ekran)
        except (RuntimeError, OSError, AttributeError, TypeError, ValueError):
            _swallowed()
            return "ekranlar okunamadı"
        if not yan:
            return {"sol": "solunda başka bir ekran yoktu", "sag": "sağında başka bir ekran yoktu"}.get(
                ekran, "başka bir ekran yoktu")
        return "o ekranda gidecek boş bir yer yoktu"

    def _report_roam_end(self) -> None:
        """İstekli yürüyüş durdu (`_walk_target` boşaldı: vardı, tutuldu, engele takıldı, durduruldu). Varış
        varsayılmaz: gövdenin ortası hedef monitörde ve hedefe bir adım mesafesindeyse `vardi`, değilse `yarida`."""
        req, self._roam_req = self._roam_req, None
        self._report_screen(force=True)   # the prompt block built for her 'vardım' must name the current monitor
        try:
            cx = self.x() + self.width() / 2.0
            geom = req.get("geom")
            ekranda = True
            if geom:
                gx, _gy, gw, _gh = geom
                ekranda = gx <= cx < gx + gw
            vardi = ekranda and abs(cx - float(req["x"])) <= 2 * WALK_STEP_PX
        except (RuntimeError, AttributeError, TypeError, ValueError, KeyError):
            _swallowed()
            vardi = False
        self._report_walk(str(req.get("istek") or ""), "vardi" if vardi else "yarida",
                          neden="" if vardi else "yolda durdun, hedefe varmadın")

    def _roam_screens(self) -> list[dict]:
        """Monitörlerin çalışma alanları (Qt mantıksal koordinat; yalnız GUI iş parçacığında)."""
        from PySide6.QtGui import QGuiApplication

        primary = QGuiApplication.primaryScreen()
        out = []
        for i, scr in enumerate(QGuiApplication.screens()):
            g = scr.availableGeometry()
            ad = "ana monitör" if scr is primary else f"monitör {i + 1}"
            out.append({"ad": ad, "geom": (g.x(), g.y(), g.width(), g.height()), "bos": False})
        return out

    def _roam_windows(self) -> list:
        """Görünür pencereler (Win32 FİZİKSEL koordinat), Lucy'nin kendi pencereleri hariç."""
        from tools.window_state import is_own_title

        return [w for w in pet_windows.list_windows(exclude_hwnds=self._own_hwnds()) if not is_own_title(w.title)]

    def _roam_destination(self, niyet: str, ekran: str = "") -> dict | None:
        """Niyetin yeri (K4: geometri kabukta; GUI iş parçacığı): monitörlerin çalışma alanları, Lucy'nin penceresi ve
        görünür pencereler `body/destinations.resolve`'a TEK koordinat uzayında (Qt mantıksal) verilir — Win32 pencere
        dikdörtgenleri kenar oturmanın dönüşümüyle (`_ledge_logical`) çevrilir (DPI %125/%150). Monitör boşluğu pencere
        geometrisinden (`destinations.mark_empty`)."""
        from body import destinations

        try:
            monitors = self._roam_screens()
            windows = [self._ledge_logical(w) for w in self._roam_windows()]
            pet = {"x": self.x(), "w": self.width()}
        except (RuntimeError, OSError, AttributeError, TypeError, ValueError):
            _swallowed()
            return None
        monitors = destinations.mark_empty(monitors, windows)
        hedef = destinations.resolve(niyet, pet, monitors, windows, random, ekran=ekran)
        if hedef:   # varış denetimi için hedef monitörün geometrisi (`_report_roam_end`)
            geom = next((m["geom"] for m in monitors if str(m.get("ad") or "") == hedef.get("monitor")), None)
            hedef = dict(hedef, geom=geom)
        return hedef
