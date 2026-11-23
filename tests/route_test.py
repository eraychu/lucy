"""C5 X1 route + crossing maneuver (fake pet on the live two-monitor layout, no Qt window): up-gap lands on the
upper floor, the launch tick does not land, no `drop`, an `istek` crossing gives exactly one `vardi`, grab / reload /
screen change abort with `yarida`, stop, mid-air retarget, the seatbelt and the idle return leave a maneuver alone.

Run: python tests/route_test.py
"""
from __future__ import annotations

import os
import queue
import random
import sys
import types
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import run_jarvis3d as rj  # noqa: E402
import body.bridge  # noqa: E402
import body.locomotion as loco  # noqa: E402
from core import posture  # noqa: E402
from core.mind import motion  # noqa: E402

FAILS: list[str] = []
FPS = 60.0
W = 300
# Live layout (Qt logical work areas): left portrait floor 1374, primary floor 1031.
SCREENS = [{"ad": "monitör 1", "geom": (-1080, -545, 1080, 1920)}, {"ad": "ana monitör", "geom": (0, 0, 1920, 1032)}]


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name} {detail}".rstrip()
    print(line)
    if not cond:
        FAILS.append(line)


class _Clock:
    def __init__(self) -> None:
        self.t = 9000.0

    def time(self) -> float:
        return self.t


CLOCK = _Clock()


def bind(pet, name):
    return types.MethodType(getattr(rj.DesktopPetWindow, name), pet)


class Pet:
    def __init__(self, cx=-500, h=450):
        self._cmd_q: queue.Queue = queue.Queue()
        self._h = h
        self._x = int(cx - W / 2)
        self._y = self._floor_at(cx) - h
        self._walk_target = None
        self._walk_dir = None
        self._dropping = self._dragging = False
        self._depth = self._depth_target = 1.0
        self._sitting = None
        self._last_tick = CLOCK.t
        self._last_pos = None
        self._last_move_t = 0.0
        self._hold_vx = self._hold_vy = 0.0
        self._last_motion_t = 0.0
        self._prev_motion_v = (0.0, 0.0)
        self._last_report = 0.0
        self._load_tries = 0
        self._roam_req = None
        self._last_drag_t = self._last_drag_log_t = CLOCK.t
        self._drag_ax = self._drag_ay = 0.0
        self._hold_region = "?"
        self.loco: list[str] = []
        self.js: list[str] = []
        self.poses: list[str] = []
        self.drops: list[bool] = []
        self.trace: list[tuple] = []
        for name in ("_pump_moves", "_handle_cmd", "_set_pose", "_send_motion", "_report_walk", "_report_roam_end",
                     "_on_load_finished"):
            setattr(self, name, bind(self, name))

    @staticmethod
    def _floor_at(cx):
        for s in SCREENS:
            x, y, w, h = s["geom"]
            if x <= cx < x + w:
                return y + h - 1
        return 1031

    def x(self): return self._x
    def y(self): return self._y
    def width(self): return W
    def height(self): return self._h
    def move(self, x, y):
        self._x, self._y = int(x), int(y)
        self.trace.append((CLOCK.t, self._x, self._y, getattr(self, "_maneuver", None) and self._maneuver["phase"]))
    def _bottom_y(self): return self._floor_at(self._x + W // 2) - self._h
    def _clamp_pos(self, x, y): return max(-1080, min(int(x), 1920 - W)), max(-545, min(int(y), 1375 - self._h))
    def _roam_screens(self): return [dict(s) for s in SCREENS]
    def _set_locomotion(self, d):
        self._walk_dir = d
        self.loco.append(d)
    def _js(self, code): self.js.append(code)
    def _report_screen(self, force=False): pass
    def _log_depth(self, now): pass
    def _apply_depth(self, force=False): pass
    def _apply_pose_js(self, pose, tag): self.poses.append(str(pose))
    def _record_pose_safe(self, pose): pass
    def _start_drop(self, allow_ledge=True, quiet=False):
        self.drops.append(allow_ledge)
        self.quiet_drops = getattr(self, "quiet_drops", []) + [quiet]
        self._dropping = True
        self._drop_vy = self._drop_vx = 0.0


def run(pet, sec, until=None):
    for _ in range(int(sec * FPS)):
        pet._last_tick = CLOCK.t
        CLOCK.t += 1 / FPS
        pet._pump_moves()
        if until and until(pet):
            return True
    return False


def done(p):
    return getattr(p, "_route", None) is None and getattr(p, "_maneuver", None) is None and not p._walk_target


def ground_jumps(trace) -> list:
    """Moves outside the flight that jump (a teleport / drag-slide): y must not change on the ground, x only by
    a walk step."""
    out = []
    for (_t0, x0, y0, _p0), (t1, x1, y1, p1) in zip(trace, trace[1:]):
        if p1 == "flight":
            continue
        if y1 != y0 or abs(x1 - x0) > 12:
            out.append((round(t1, 3), x0, y0, x1, y1, p1))
    return out


def walk(pet, cx, **kw):
    cmd = {"op": "walk_to", "x": int(cx), "source": "auto"}
    cmd.update(kw)
    pet._handle_cmd(cmd)


LOGS: list[str] = []
STATE = {"fatigue": 0.0, "arousal": 0.5, "playful": 0.0, "caution": 0.0}


def setup() -> None:
    LOGS.clear()
    posture.reset_machine()
    motion.reset()


def test_up_gap() -> None:
    ok, n, styles = 0, 0, set()
    for seed in range(12):
        setup()
        random.seed(seed)
        STATE.update(fatigue=(seed % 3) / 2, arousal=((seed // 3) % 3) / 2)
        pet = Pet(cx=-500)
        walk(pet, 900)
        check_route = pet._route is not None and len(pet._route["cross"]) == 1
        void, land_ticks, takeoff_tick_landed = 0, 0, False
        landed_floor = None
        for _ in range(int(15 * FPS)):
            pet._last_tick = CLOCK.t
            CLOCK.t += 1 / FPS
            before = getattr(pet, "_maneuver", None) and pet._maneuver["phase"]
            pet._pump_moves()
            after = getattr(pet, "_maneuver", None) and pet._maneuver["phase"]
            if before in (None, "prep", "sit") and after == "land":
                takeoff_tick_landed = True       # launched and landed in one tick
            if after == "land" and before == "flight":
                land_ticks += 1
                landed_floor = pet.y() + pet.height()
            front = pet.x() + W / 2 + 0.08 * pet.height()
            if front > 0 and pet.y() + pet.height() > 1031 + 1:
                void += 1
            if done(pet):
                break
        n += 1
        styles.add(next((s.split("style=")[1].split()[0] for s in LOGS if "takeoff" in s), ""))
        good = (check_route and done(pet) and pet.x() + W // 2 == 900 and pet.y() + pet.height() == 1031
                and void == 0 and land_ticks == 1 and not takeoff_tick_landed and landed_floor == 1031
                and not pet.drops and not ground_jumps(pet.trace))
        ok += good
        if not good:
            print("   seed", seed, check_route, done(pet), pet.x() + W // 2, pet.y() + pet.height(), void, land_ticks,
                  takeoff_tick_landed, landed_floor, pet.drops)
    check("up-gap (left floor 1374 -> primary 1031): lands on the upper floor every time, no void, no drop, "
          "no position jump on the ground", ok == n, f"{ok}/{n} styles={styles}")
    check("maneuver logged for the airborne mask", any("[walk] maneuver takeoff" in s for s in LOGS)
          and any("[walk] maneuver landed" in s for s in LOGS))


def test_launch_no_land_no_drop() -> None:
    setup()
    random.seed(3)
    STATE.update(fatigue=0.0, arousal=0.5)
    pet = Pet(cx=-500)
    with patch("server.emit_interaction_threadsafe", lambda *a, **k: FAILS.append("drop emitted"), create=True):
        walk(pet, 900)
        run(pet, 15, until=lambda p: getattr(p, "_maneuver", None) is not None and p._maneuver["phase"] == "flight")
        b0 = pet._maneuver["b0"]
        run(pet, 1 / FPS)
        m = getattr(pet, "_maneuver", None)
        check("launch tick does not land (bottom below the upper floor, rising)",
              m is not None and m["phase"] == "flight" and pet.y() + pet.height() < b0, str(m and m["phase"]))
        run(pet, 15, until=done)
    check("no `_start_drop`, no `drop` interaction, no bump", not pet.drops and not any("bump" in c for c in pet.js))
    check("posture went through the physical flow (falling -> landing -> standing)",
          [p for p in pet.poses if p in ("falling", "landing", "standing")][-3:] == ["falling", "landing", "standing"],
          str(pet.poses))
    check("brace with a crouch before the up-jump, landing squash sent",
          any("brace('right'," in c and not c.endswith(",0.00)") for c in pet.js)
          and any("setLanding(" in c for c in pet.js))
    check("jump effort noted (core/mind/motion)", motion.level(CLOCK.t) > 0.05, f"{motion.level(CLOCK.t):.3f}")


def test_down_gap_styles() -> None:
    seen, bad = {}, []
    for seed in range(40):
        setup()
        random.seed(seed)
        STATE.update(fatigue=random.random(), arousal=random.random(), playful=random.random(),
                     caution=random.random())
        pet = Pet(cx=900)
        walk(pet, -500)
        style = pet._route["plan"]["style"] if pet._route and pet._route.get("plan") else None
        seen[style] = seen.get(style, 0) + 1
        sat = []
        orig = pet._set_pose

        def spy(pose, reason="", source=None, _o=orig, _s=sat):
            ok = _o(pose, reason, source=source)
            if pose == "sitting" and ok:
                _s.append(posture.get_machine().entered_source)
            return ok
        pet._set_pose = spy
        run(pet, 20, until=done)
        if not (done(pet) and pet.x() + W // 2 == -500 and pet.y() + pet.height() == 1374 and not pet.drops):
            bad.append((seed, style, pet.x() + W // 2, pet.y() + pet.height()))
        if ground_jumps(pet.trace):
            bad.append((seed, style, "ground jump", ground_jumps(pet.trace)[:2]))
        if style == "edge_sit" and sat != ["self"]:
            bad.append((seed, "edge_sit seat source", sat))
    check("down-gap (primary -> left): several styles, each lands on the lower floor and arrives",
          not bad and len([k for k in seen if k]) >= 3, f"{seen} bad={bad[:3]}")
    STATE.update(fatigue=1.0, arousal=0.0, playful=0.0, caution=1.0)
    setup()
    random.seed(1)
    pet = Pet(cx=900)
    walk(pet, -500)
    check("tired + careful: the edge seat is planned", pet._route["plan"]["style"] == "edge_sit",
          pet._route["plan"]["style"])
    run(pet, 20, until=lambda p: getattr(p, "_maneuver", None) is not None and p._maneuver["phase"] == "sit")
    snap = posture.snapshot()
    check("edge seat = floor `sitting` by her own choice (no fake ledge)",
          snap["base"] == "sitting" and snap["entered_source"] == "self" and pet._sitting is None, str(snap))
    run(pet, 20, until=done)
    check("... then she slides down and walks on", done(pet) and pet.y() + pet.height() == 1374
          and posture.current() == "standing")


def test_istek_one_vardi() -> None:
    from core.mind import initiative
    setup()
    random.seed(5)
    STATE.update(fatigue=0.2, arousal=0.6, playful=0.2, caution=0.1)
    seen = []
    with patch.object(initiative, "note_walk", lambda istek, durum, neden="": seen.append((istek, durum, neden))):
        pet = Pet(cx=900)
        walk(pet, -500, istek="r1")
        pet._roam_req = {"istek": "r1", "x": -500, "geom": SCREENS[0]["geom"]}
        run(pet, 20, until=done)
        run(pet, 1)
    check("istek crossing -> exactly one report, `vardi`", seen == [("r1", "vardi", "")], str(seen))


def _airborne(p):
    return getattr(p, "_maneuver", None) is not None and p._maneuver["phase"] == "flight"


def test_aborts() -> None:
    from core.mind import initiative
    seen = []
    with patch.object(initiative, "note_walk", lambda istek, durum, neden="": seen.append((istek, durum, neden))):
        # grab mid-flight
        setup()
        random.seed(2)
        pet = Pet(cx=-500)
        walk(pet, 900, istek="g1")
        pet._roam_req = {"istek": "g1", "x": 900, "geom": SCREENS[1]["geom"]}
        run(pet, 15, until=_airborne)
        pet._dragging = True
        run(pet, 1 / FPS)
        check("grab mid-flight -> route and maneuver gone, `yarida` with a reason",
              done(pet) and seen[-1][:2] == ("g1", "yarida") and "tutuldun" in seen[-1][2], str(seen[-1:]))
        check("grab: no extra drop (the hand holds her; release drops her normally)", not pet.drops)
        # page reload mid-flight -> normal drop
        setup()
        random.seed(2)
        pet = Pet(cx=-500)
        walk(pet, 900, istek="l1")
        pet._roam_req = {"istek": "l1", "x": 900, "geom": SCREENS[1]["geom"]}
        run(pet, 15, until=_airborne)
        pet._on_load_finished(True)
        check("reload mid-flight aborts (`yarida`) and hands her to a normal drop",
              getattr(pet, "_route", None) is None and getattr(pet, "_maneuver", None) is None
              and pet.drops == [False] and seen[-1][:2] == ("l1", "yarida"), f"{pet.drops} {seen[-1:]}")
        check("... a quiet fall (no `drop` interaction: nobody let go of her)",
              getattr(pet, "quiet_drops", []) == [True])
        # screen added / removed mid-flight
        setup()
        random.seed(2)
        pet = Pet(cx=-500)
        walk(pet, 900)
        run(pet, 15, until=_airborne)
        loco.on_screens_changed(pet)
        check("screen change mid-flight aborts and drops", done(pet) and pet.drops == [False])
        # cleared walk on a leg (pose command) -> yarida
        setup()
        random.seed(2)
        pet = Pet(cx=900)
        walk(pet, -500, istek="p1")
        pet._roam_req = {"istek": "p1", "x": -500, "geom": SCREENS[0]["geom"]}
        run(pet, 0.5)
        pet._handle_cmd({"op": "pose", "pose": "sitting", "source": "user"})
        run(pet, 1 / FPS)
        check("pose command mid-route -> `yarida`", done(pet) and seen[-1][:2] == ("p1", "yarida"), str(seen[-1:]))
        posture.reset_machine()


def test_stop_and_retarget() -> None:
    setup()
    random.seed(4)
    STATE.update(fatigue=0.0, arousal=0.5, playful=0.0, caution=0.0)
    pet = Pet(cx=900)
    walk(pet, -500)
    run(pet, 1.0)
    pet._handle_cmd({"op": "stop"})
    run(pet, 5, until=done)
    check("stop on the way to the edge: brakes, no maneuver, stays on the primary floor",
          done(pet) and pet.y() + pet.height() == 1031 and not any("takeoff" in s for s in LOGS))
    setup()
    random.seed(2)
    pet = Pet(cx=-500)
    walk(pet, 900)
    run(pet, 15, until=_airborne)
    pet._handle_cmd({"op": "stop"})
    check("stop in the air: still flying (no freeze mid-air)", _airborne(pet))
    run(pet, 5, until=done)
    check("... lands on the upper floor and the route ends there", done(pet) and pet.y() + pet.height() == 1031
          and pet.x() + W // 2 != 900, f"{pet.x() + W // 2}")
    setup()
    random.seed(2)
    pet = Pet(cx=-500)
    walk(pet, 900)
    run(pet, 15, until=_airborne)
    walk(pet, 400)
    check("walk_to mid-air waits for the landing", _airborne(pet) and pet._route["retarget"][0] == 400 - W // 2)
    run(pet, 15, until=done)
    check("... then walks to the new target", done(pet) and pet.x() + W // 2 == 400 and pet.y() + pet.height() == 1031)


def test_seatbelt_and_idle() -> None:
    setup()
    random.seed(2)
    STATE.update(fatigue=0.0, arousal=0.5)
    pet = Pet(cx=-500)
    walk(pet, 900)
    run(pet, 15, until=lambda p: getattr(p, "_maneuver", None) is not None and p._maneuver["phase"] == "prep")
    prep = pet._maneuver["p"]["prep"]
    pet._walk_dir = "right"        # even with a stale walk direction the seatbelt stays off in a maneuver
    pet._last_move_t = CLOCK.t - 1.0
    run(pet, prep + 0.05, until=_airborne)
    check("prep (static crouch) is not killed by the 300 ms seatbelt nor the idle return",
          _airborne(pet) and not any("watchdog" in s for s in LOGS), f"prep={prep:.2f}")
    run(pet, 15, until=done)
    check("... and the crossing completes", done(pet) and pet.x() + W // 2 == 900)
    pet.js.clear()
    run(pet, 0.3)
    check("idle afterwards: no JS, no moves", pet.js == [])


def _ordered(pet) -> list:
    """One ordered list of frontend calls and drawn poses (the order matters for the flight hook)."""
    ev = []
    pet._js = lambda code: (pet.js.append(code), ev.append(("js", code)))
    pet._apply_pose_js = lambda pose, tag: (pet.poses.append(str(pose)), ev.append(("pose", str(pose))))
    return ev


def test_flight_hooks() -> None:
    """L-X1 live fix: the takeoff blends into the air pose (`flight(dir, tuck, fade)` BEFORE the `falling` pose, no
    in-stride `brace(dir, 0)` cut), the landing ends it AFTER the `landing` pose; a mid-air abort ends it before the
    drop. Every style, down and up."""
    import re
    bad, styles, bad_un = [], set(), []
    for seed in range(30):
        setup()
        random.seed(seed)
        STATE.update(fatigue=random.random(), arousal=random.random(), playful=random.random(),
                     caution=random.random())
        up = seed % 3 == 0
        pet = Pet(cx=-500 if up else 900)
        ev = _ordered(pet)
        walk(pet, 900 if up else -500)
        style = pet._route["plan"]["style"]
        styles.add(style)
        run(pet, 20, until=done)
        i_fl = next((i for i, e in enumerate(ev) if e[0] == "js" and ".flight('" in e[1]), None)
        i_fa = next((i for i, e in enumerate(ev) if e == ("pose", "falling")), None)
        i_la = next((i for i, e in enumerate(ev) if e == ("pose", "landing")), None)
        i_end = next((i for i, e in enumerate(ev) if e[0] == "js" and ".flight(null)" in e[1]), None)
        # The old cut: `_takeoff` sent `brace(dir, 0)` (clip stop) right before `falling`.
        stride_cut = i_fl is not None and i_fl > 0 and ev[i_fl - 1][0] == "js" and "brace(" in ev[i_fl - 1][1]             and ev[i_fl - 1][1].endswith(",0.00)")
        if None in (i_fl, i_fa, i_la, i_end) or not (i_fl < i_fa < i_la < i_end) or stride_cut:
            bad.append((seed, style, i_fl, i_fa, i_la, i_end, stride_cut))
        # X1 r4: edge_sit starts the seat unfold with the scoot (shell clock), once, after the seat and before the
        # takeoff; no other style sends it.
        i_un = [i for i, e in enumerate(ev) if e[0] == "js" and ".unseat('" in e[1]]
        i_si = next((i for i, e in enumerate(ev) if e == ("pose", "sitting")), None)
        if style == "edge_sit":
            m = re.search(r"unseat\('(left|right)',([0-9.]+)\)", ev[i_un[0]][1]) if len(i_un) == 1 else None
            if m is None or i_si is None or not (i_si < i_un[0] < i_fl) or not 0.3 <= float(m.group(2)) <= 1.4:
                bad_un.append((seed, i_si, i_un, i_fl))
        elif i_un:
            bad_un.append((seed, style, i_un))
    check("flight hook: takeoff before `falling`, end after `landing`, no in-stride brace cut",
          not bad and len(styles) >= 3, f"styles={sorted(styles)} bad={bad[:3]}")
    check("edge_sit: one `unseat` after the seat, before the takeoff (bounded fade); other styles none",
          not bad_un and "edge_sit" in styles, f"bad={bad_un[:3]}")
    setup()
    random.seed(2)
    STATE.update(fatigue=0.0, arousal=0.5, playful=0.0, caution=0.0)
    pet = Pet(cx=-500)
    ev = _ordered(pet)
    walk(pet, 900)
    run(pet, 15, until=_airborne)
    with patch("server.emit_interaction_threadsafe", lambda *a, **k: None, create=True):
        loco.abort_route(pet, "sayfa yenilendi", drop=True)
    i_end = next((i for i, e in enumerate(ev) if e[0] == "js" and ".flight(null)" in e[1]), None)
    check("mid-air abort: the air pose ends, then a normal drop", i_end is not None and pet.drops == [False],
          f"{i_end} {pet.drops}")


def test_predicted_touchdown() -> None:
    """X1 r3: the takeoff carries the ballistic touchdown (wall clock ms + impact) so the frontend crouches at the
    touchdown even when the `landing` message reaches it late; it matches the flight tick's real landing."""
    import re
    bad = []
    for seed in range(18):
        setup()
        random.seed(seed)
        STATE.update(fatigue=random.random(), arousal=random.random(), playful=random.random(),
                     caution=random.random())
        up = seed % 3 == 0
        pet = Pet(cx=-500 if up else 900)
        walk(pet, 900 if up else -500)
        land_t = []
        run(pet, 20, until=lambda p: (getattr(p, "_maneuver", None) or {}).get("phase") == "land"
            and (land_t.append(CLOCK.t) or True))
        fl = next((j for j in pet.js if ".flight('" in j), "")
        m = re.search(r"flight\('\w+',[\d.]+,[\d.]+,(\d+),([\d.]+)\)", fl)
        sl = next((j for j in pet.js if ".setLanding(" in j), "")
        m2 = re.search(r"setLanding\((\d+)\)", sl)
        if not (m and m2 and land_t):
            bad.append((seed, fl[-60:], sl[-30:], land_t))
            continue
        at, imp = int(m.group(1)) / 1000.0, float(m.group(2))
        real_imp = min(1.2, max(0.25, int(m2.group(1)) / 5000.0))
        if abs(at - land_t[0]) > 1.5 / FPS or abs(imp - real_imp) > 0.02:
            bad.append((seed, round(at - land_t[0], 4), imp, real_imp))
    check("takeoff carries the touchdown time + impact the flight tick then lands with", not bad, str(bad[:3]))


def test_gui_stall_no_teleport() -> None:
    """X1 r3: a 130 ms GUI tick gap mid-walk resumes from where she stood (one tick moves <= GAIT_DT_MAX worth)
    instead of moving the whole missed distance at once (the live 44-48 px rect jumps)."""
    setup()
    random.seed(1)
    pet = Pet(cx=900)
    walk(pet, 1500)
    run(pet, 1.2)
    x0 = pet.x()
    v = pet._gait["v"]
    pet._last_tick = CLOCK.t
    CLOCK.t += 0.13
    pet._pump_moves()
    step = abs(pet.x() - x0)
    check("GUI stall: no catch-up jump", 0 < step <= v * loco.GAIT_DT_MAX + 1.5, f"step={step} v={v:.0f}")
    check("short stall not logged outside body telemetry", not any("gui tick gap" in s for s in LOGS))
    saved = loco._BODY_TELEMETRY
    loco._BODY_TELEMETRY = True
    try:
        pet._last_tick = CLOCK.t
        CLOCK.t += 0.13
        pet._pump_moves()
        check("short stall logged as body telemetry", any("gui tick gap" in s for s in LOGS))
    finally:
        loco._BODY_TELEMETRY = saved
    LOGS.clear()
    pet._last_tick = CLOCK.t
    CLOCK.t += 0.35
    pet._pump_moves()
    check("visible freeze always logged", any("gui tick gap" in s for s in LOGS))


def test_plain_walk_is_a_route() -> None:
    setup()
    pet = Pet(cx=300)
    walk(pet, 1200)
    check("same-monitor walk: a one-leg route", pet._route is not None and pet._route["cross"] == []
          and pet._route["leg"] == "final")
    run(pet, 10, until=done)
    check("... arrives, route cleared", done(pet) and pet.x() + W // 2 == 1200 and pet.loco[-1] == "stop")


def test_stop_before_then_hook() -> None:
    """R1b: the walk clip's `stop` goes out BEFORE the route's `then` hook (a seat the hook makes, C5 V1 `otur`, must
    not be overridden by a later stop -> idle base). Already-there leg, and a short walk that ends unsettled."""
    for name, start in (("already there", lambda p: loco.start_route(p, p.x(), {"then": "izle:otur:x"})),
                        ("short walk", lambda p: (loco.start_route(p, p.x() + 3, {"then": "izle:otur:x"}),
                                                  run(p, 3, until=done)))):
        setup()
        pet = Pet(cx=300)
        ev = []
        pet._set_locomotion = lambda d, p=pet, ev=ev: (p.loco.append(d), ev.append(("loco", d)))
        pet._route_then = lambda then, r, ev=ev: ev.append(("hook", then))
        start(pet)
        hook = [i for i, e in enumerate(ev) if e[0] == "hook"]
        stops = [i for i, e in enumerate(ev) if e == ("loco", "stop")]
        check(f"{name}: stop before the then hook, none after", len(hook) == 1 and bool(stops)
              and max(stops) < hook[0], str(ev))


def main() -> int:
    real = loco.time
    real_state = loco.body_state
    real_log, real_blog = loco._walk_log, body.bridge._walk_log
    for mod in (loco, body.bridge):
        setattr(mod, "time", CLOCK)
    loco.body_state = lambda: dict(STATE)
    loco._walk_log = lambda msg, level="info": LOGS.append(str(msg))
    body.bridge._walk_log = lambda msg, level="info": LOGS.append(str(msg))   # no writes to the real system log
    os.environ.pop("JARVIS_DEV_API", None)
    try:
        test_up_gap()
        test_launch_no_land_no_drop()
        test_down_gap_styles()
        test_istek_one_vardi()
        test_aborts()
        test_stop_and_retarget()
        test_seatbelt_and_idle()
        test_flight_hooks()
        test_predicted_touchdown()
        test_gui_stall_no_teleport()
        test_plain_walk_is_a_route()
        test_stop_before_then_hook()
    finally:
        loco.time = real
        body.bridge.time = real
        loco.body_state = real_state
        loco._walk_log = real_log
        body.bridge._walk_log = real_blog
        posture.reset_machine()
        motion.reset()
    if FAILS:
        print(f"\n{len(FAILS)} FAILED")
        return 1
    print("\nALL ROUTE TESTS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
