"""C5 W1 walk gait (fake pet, no Qt window): turn-length ramp, ease-out, sub-pixel accumulator, seatbelt, idle early
return, braking stop, retargets, speed push rate, state cadence, shared JS constants, removed 140 px walk_dir path.

Run: python tests/walk_gait_test.py
"""
from __future__ import annotations

import math
import os
import queue
import re
import sys
import types
from pathlib import Path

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


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name} {detail}".rstrip()
    print(line)
    if not cond:
        FAILS.append(line)


class _Clock:
    def __init__(self) -> None:
        self.t = 5000.0

    def time(self) -> float:
        return self.t


class Pet:
    def __init__(self, x=600, h=450):
        self._cmd_q: queue.Queue = queue.Queue()
        self._x, self._h = x, h
        self._y = 1032 - h
        self._walk_target = None
        self._walk_dir = None
        self._dropping = self._dragging = False
        self._depth = self._depth_target = 1.0
        self._sitting = None
        self._last_tick = 0.0
        self._last_pos = None
        self._last_move_t = 0.0
        self._hold_vx = self._hold_vy = 0.0
        self.loco: list[str] = []
        self.loco_t: list[tuple[float, str, int]] = []
        self.js: list[str] = []
        self.moves: list[tuple[float, int]] = []

    def x(self): return self._x
    def y(self): return self._y
    def width(self): return 300
    def height(self): return self._h
    def move(self, x, y):
        self._x, self._y = int(x), int(y)
        self.moves.append((CLOCK.t, self._x))
    def _bottom_y(self): return 1032 - self._h
    def _clamp_pos(self, x, y): return max(-1080, min(int(x), 1920 - 300)), max(-545, min(int(y), 1032 - self._h))
    def _set_locomotion(self, d):
        self._walk_dir = d
        self.loco.append(d)
        self.loco_t.append((CLOCK.t, d, self._x))
    def _js(self, code): self.js.append(code)
    def _report_screen(self, force=False): pass
    def _log_depth(self, now): pass
    def _apply_depth(self, force=False): pass
    def _apply_pose_js(self, pose, tag): pass


CLOCK = _Clock()


def bind(pet, name):
    return types.MethodType(getattr(rj.DesktopPetWindow, name), pet)


def run(pet, sec, until=None):
    pump = bind(pet, "_pump_moves")
    for _ in range(int(sec * FPS)):
        pet._last_tick = CLOCK.t
        CLOCK.t += 1 / FPS
        pump()
        if until and until(pet):
            break


def speeds(moves):
    """Per-move px/s from the integer move log (sub-pixel moves come at irregular ticks)."""
    out = []
    for (t0, x0), (t1, x1) in zip(moves, moves[1:]):
        if t1 > t0:
            out.append((t1, abs(x1 - x0) / (t1 - t0)))
    return out


def walk(pet, x, **kw):
    cmd = {"op": "walk_to", "x": x + pet.width() // 2, "source": "auto"}
    cmd.update(kw)
    bind(pet, "_handle_cmd")(cmd)


def test_ramp_and_ease_out() -> None:
    pet = Pet(x=0)
    t_start = CLOCK.t
    walk(pet, 1200)
    g = pet._gait
    cruise = g["cruise"]
    check("walk_to starts a gait from rest", g["v"] == 0.0 and pet.loco == ["right"], str(pet.loco))
    run(pet, 8, until=lambda p: p._walk_target is None)
    check("arrives exactly at the target", pet.x() == 1200 and pet._walk_target is None and pet.loco[-1] == "stop",
          f"x={pet.x()} loco={pet.loco[-3:]}")
    sp = speeds(pet.moves)
    early = [v for t, v in sp if t - t_start <= 0.1]
    check("first 0.1 s: under 15 % of cruise (turn first)", early and max(early) < 0.15 * cruise,
          f"{max(early) if early else None:.0f} vs {cruise:.0f}")
    reach = next(t for t, v in sp if v >= 0.95 * cruise) - t_start
    turn_left = math.exp(-loco.YAW_DAMP * reach)
    check("cruise reached only once the turn is done (<= 5 % of the angle left)", turn_left <= 0.05,
          f"t={reach:.2f}s left={turn_left:.3f}")
    t_end = pet.moves[-1][0]
    tail = [v for t, v in sp if t >= t_end - 0.3]
    head = [v for t, v in sp if t - t_start <= 0.3]
    check("first and last 0.3 s average < 40 % of cruise",
          sum(head) / len(head) < 0.4 * cruise and sum(tail) / len(tail) < 0.4 * cruise,
          f"head={sum(head) / len(head):.0f} tail={sum(tail) / len(tail):.0f} cruise={cruise:.0f}")
    mid = [v for t, v in sp if t_start + 1.0 <= t <= t_end - 1.0]
    check("cruise holds the commanded speed", mid and abs(sum(mid) / len(mid) - cruise) < 0.03 * cruise,
          f"avg={sum(mid) / len(mid):.1f} cruise={cruise:.1f}")
    t_settle, _d, x_settle = pet.loco_t[-1]
    glide = 1200 - x_settle
    settle_v = loco.WALK_CADENCE_MIN * loco.WALK_NATURAL_H_PER_S * 450
    check("settle: one stop, sent before arrival at the cadence floor (clip fades while she glides)",
          pet.loco == ["right", "stop"] and 0.15 <= t_end - t_settle <= 0.5 and 0 < glide <= settle_v * 0.5,
          f"{t_end - t_settle:.2f}s {glide}px")
    pushes_after = [c for c in pet.js if "setLocomotion('right'," in c][-1:]
    check("no speed push after the settle", pushes_after and float(re.search(r",([\d.]+)\)", pushes_after[0])
                                                                     .group(1)) >= settle_v * 0.9, str(pushes_after))
    check("walk effort noted on arrival", motion.level(CLOCK.t) > 0.0, f"{motion.level(CLOCK.t):.3f}")


def test_subpixel_seatbelt() -> None:
    os.environ["JARVIS_DEV_API"] = "1"
    from core import dev_overrides
    dev_overrides.set_body_state({"fatigue": 1.0, "arousal": 0.0}, 60)
    try:
        pet = Pet(x=0, h=387)
        t0 = CLOCK.t
        walk(pet, 900)
        g = pet._gait
        check("tired: slowest cadence", abs(g["factor"] - loco.WALK_CADENCE_MIN) < 1e-9, f"{g['factor']:.3f}")
        run(pet, 0.3, until=lambda p: bool(p.moves))
        check("first integer-pixel move within 300 ms", bool(pet.moves) and pet.moves[0][0] - t0 <= 0.3,
              f"{(pet.moves[0][0] - t0) if pet.moves else None}")
        pet._last_pos = (pet.x(), pet.y(), pet.height())
        pet._last_move_t = CLOCK.t
        run(pet, 10, until=lambda p: p._walk_target is None)
        check("seatbelt never fires on the slowest walk", pet.loco == ["right", "stop"] and pet.x() == 900,
              f"loco={pet.loco} x={pet.x()}")
    finally:
        dev_overrides.set_body_state({"fatigue": 0.0}, 1)
        dev_overrides._active.clear()
        os.environ.pop("JARVIS_DEV_API", None)


def test_idle_early_return_and_brake() -> None:
    pet = Pet(x=0)
    walk(pet, 1500)
    run(pet, 1.5)
    check("cruising", pet._gait["v"] >= 0.95 * pet._gait["cruise"], f"{pet._gait['v']:.0f}")
    x_stop = pet.x()
    cruise = pet._gait["cruise"]
    bind(pet, "_handle_cmd")({"op": "stop"})
    check("stop mid-walk brakes (target kept, no freeze)", pet._walk_target is not None and pet.loco[-1] == "right",
          f"{pet._walk_target} {pet.loco}")
    n = len(pet.moves)
    run(pet, 0.05)
    check("braking ticks are not idle early returns", len(pet.moves) > n)
    run(pet, 3, until=lambda p: p._walk_target is None)
    slid = pet.x() - x_stop
    check("brake distance: physical (0 < d <= cruise * brake / 2 + rounding)",
          0 < slid <= cruise * loco.WALK_BRAKE_S / 2 + 3, f"{slid} px")
    check("stopped after braking", pet._walk_target is None and pet.loco[-1] == "stop" and pet._gait is None)
    pet.js.clear()
    n = len(pet.moves)
    run(pet, 0.2)
    check("idle tick: no JS, no move", pet.js == [] and len(pet.moves) == n, str(pet.js[:2]))
    walk(pet, pet.x() + 400)
    pet._walk_target = None             # grab / ledge / pose clear the walk elsewhere
    run(pet, 0.05)
    check("stale gait ended when the walk is cleared elsewhere", pet._gait is None)


def test_retargets() -> None:
    pet = Pet(x=0)
    walk(pet, 1500)
    run(pet, 1.2)
    v0 = pet._gait["v"]
    walk(pet, 1400)                     # same direction, room to brake
    run(pet, 1 / FPS)
    check("same-direction retarget keeps the speed (no restart)", pet._gait["v"] >= 0.95 * v0 and
          pet.loco == ["right"], f"{v0:.0f}->{pet._gait['v']:.0f} {pet.loco}")
    walk(pet, 100)                      # reverse: brake first, then turn and walk back
    check("reverse retarget brakes first", pet._gait["then"] == 100 and pet._walk_dir == "right")
    run(pet, 10, until=lambda p: p._walk_target is None)
    check("then walks back to the new target", pet.x() == 100 and pet.loco[-2:] == ["left", "stop"], str(pet.loco))
    walk(pet, 1500)
    run(pet, 1.2)
    walk(pet, pet.x() + 5)              # stop mid-walk as the harness does (target at her position)
    run(pet, 4, until=lambda p: p._walk_target is None)
    check("too-close retarget: brakes past it, then steps back", pet.loco[-2:] == ["left", "stop"], str(pet.loco))
    # Braking, then asked to go further the same way: speed stays continuous (no one-tick jump back to cruise).
    pet = Pet(x=0)
    walk(pet, 1500)
    run(pet, 1.2)
    bind(pet, "_handle_cmd")({"op": "stop"})
    run(pet, 0.2)
    v_brk, cruise = pet._gait["v"], pet._gait["cruise"]
    walk(pet, 1600)
    run(pet, 1 / FPS)
    check("same-direction retarget while braking: continuous speed", pet._gait["v"] <= v_brk + 0.1 * cruise,
          f"{v_brk:.0f}->{pet._gait['v']:.0f} cruise={cruise:.0f}")
    run(pet, 10, until=lambda p: p._walk_target is None)
    check("... and reaches the new target", pet.x() == 1600 and pet.loco[-1] == "stop", f"{pet.x()} {pet.loco}")
    # Settling (clip already fading to idle) and a target the other way: no walk clip restart in the old direction.
    pet = Pet(x=0)
    walk(pet, 600)
    run(pet, 10, until=lambda p: p._gait is not None and p._gait.get("settled"))
    n = len(pet.loco)
    walk(pet, 50)
    check("reverse retarget while settling: clip stays stopped", pet.loco[n:] == [] and pet._walk_dir == "stop",
          str(pet.loco[n:]))
    run(pet, 10, until=lambda p: p._walk_target is None)
    check("... then turns and walks back", pet.x() == 50 and pet.loco[n:] == ["left", "stop"], str(pet.loco[n:]))


def test_speed_push_rate() -> None:
    pet = Pet(x=0)
    walk(pet, 1800)
    times, vals = [], []
    pump = bind(pet, "_pump_moves")
    for _ in range(int(3 * FPS)):
        pet._last_tick = CLOCK.t
        CLOCK.t += 1 / FPS
        n = len(pet.js)
        pump()
        for c in pet.js[n:]:
            m = re.search(r"setLocomotion\('right',([\d.]+)\)", c)
            if m:
                times.append(CLOCK.t)
                vals.append(float(m.group(1)))
    gaps = [b - a for a, b in zip(times, times[1:])]
    check("speed pushes at <= 30 Hz", gaps and min(gaps) >= 1 / 30 - 1e-9, f"min gap {min(gaps) if gaps else None}")
    rel = [abs(b - a) / max(a, 1.0) for a, b in zip(vals, vals[1:])]
    check("each push is a >= 5 % change", rel and min(rel) >= 0.05 - 1e-6, f"{min(rel) if rel else None}")
    late = [t for t in times if t > times[0] + 1.5]
    check("no pushes at steady cruise", not late, str(late[:3]))


def test_state_cadence() -> None:
    base = loco.cadence_factor({"fatigue": 0.0, "arousal": 0.5})
    check("rested + neutral = natural cadence", abs(base - 1.0) < 1e-9, str(base))
    check("tired walks slower", loco.cadence_factor({"fatigue": 0.8, "arousal": 0.5}) < base)
    check("Eray's request walks faster", loco.cadence_factor({"fatigue": 0.0, "arousal": 0.5}, urgent=True) > base)
    lo = loco.cadence_factor({"fatigue": 1.0, "arousal": 0.0})
    hi = loco.cadence_factor({"fatigue": 0.0, "arousal": 1.0}, urgent=True)
    check("cadence stays within the clip range", lo >= loco.WALK_CADENCE_MIN and hi <= loco.WALK_CADENCE_MAX,
          f"{lo:.2f}..{hi:.2f}")
    check("cruise scales with the window height", abs(loco.cruise_speed(549, 1.0) / loco.cruise_speed(450, 1.0)
                                                      - 549 / 450) < 1e-9)
    check("natural stride matches probe-main (364.5 px/s at h=450)", abs(loco.cruise_speed(450, 1.0) - 364.5) < 1.0)
    pet = Pet(x=0)
    walk(pet, 900, source="user")
    check("user walk_to is urgent", pet._gait["urgent"] is True)
    pet = Pet(x=0)
    walk(pet, 900, istek="w1")
    check("istek walk is urgent", pet._gait["urgent"] is True)


def test_shared_js_constants() -> None:
    src = (ROOT / "frontend" / "js" / "avatar.js").read_text(encoding="utf-8")
    for name in ("YAW_DAMP", "WALK_NATURAL_H_PER_S", "WALK_CADENCE_MIN", "WALK_CADENCE_MAX"):
        m = re.search(rf"const {name} = ([\d.]+);", src)
        check(f"avatar.js {name} == locomotion.{name}", bool(m) and abs(float(m.group(1)) - getattr(loco, name)) < 1e-9,
              m.group(1) if m else "missing")
    check("facing turn uses YAW_DAMP", "damp(facing, facingTgt, YAW_DAMP, dt)" in src)


def test_walk_dir_side_removed() -> None:
    pet = Pet(x=600)
    handle = bind(pet, "_handle_cmd")
    handle({"op": "walk_dir", "dir": "right"})
    check("walk_dir right: no fixed 140 px step", pet._walk_target is None and pet.loco == [], str(pet.loco))
    handle({"op": "walk_dir", "dir": "forward"})
    check("walk_dir forward still works", pet._depth_target == rj.DEPTH_MAX and pet.loco == ["forward"])
    pet = Pet()
    pet.cmds = []
    pet.enqueue = lambda c: pet.cmds.append(c) or True
    ok = types.MethodType(loco.LocomotionMixin._initiative_roam, pet)()
    check("roam without a place -> kesif intent (no random walk_dir)",
          ok and pet.cmds == [{"op": "roam", "niyet": "kesif", "source": "auto"}], str(pet.cmds))
    src = (ROOT / "body" / "locomotion.py").read_text(encoding="utf-8")
    check("no fixed direction weights left", "34, 34, 16, 16" not in src)


def test_ledge_seat_mid_walk_effort() -> None:
    """R1: a ledge seat mid-walk ends the gait at once; effort = walked seconds, never the seat."""
    billed: list[float] = []
    real = motion.note_effort
    motion.note_effort = lambda kind, amount=1.0, now=None: billed.append(float(amount)) if kind == "walk" else None
    try:
        pet = Pet(x=0)
        walk(pet, 1500)
        t0 = CLOCK.t
        run(pet, 2.0)
        walked = CLOCK.t - t0
        check("walking before the seat", pet._gait is not None and pet._walk_target is not None)
        pet._walk_target = None            # _sit_on_window / _sit_on_ledge clear the walk
        pet._tick_sitting = lambda now: True
        run(pet, 0.05)
        check("ledge seat ends the stale gait", pet._gait is None)
        run(pet, 600.0)                     # ten minutes on the ledge
        del pet._tick_sitting               # she leaves the ledge
        run(pet, 0.5)
        total = sum(billed)
        check("effort = walked seconds, not the seat", len(billed) == 1 and abs(total - walked) < 0.1,
              f"billed={billed} walked={walked:.2f}")
        pet2 = Pet(x=0)
        walk(pet2, 1500)
        run(pet2, 1.0)
        billed.clear()
        loco._end_gait(pet2, CLOCK.t + 300.0)   # a late cleanup bills up to the last gait tick only
        check("late cleanup: no idle gap billed", len(billed) == 1 and billed[0] < 1.1, str(billed))
    finally:
        motion.note_effort = real


def main() -> int:
    real = loco.time
    for mod in (loco, body.bridge):
        if hasattr(mod, "time"):
            setattr(mod, "time", CLOCK)
    posture.reset_machine()
    motion.reset()
    try:
        test_ramp_and_ease_out()
        test_subpixel_seatbelt()
        test_idle_early_return_and_brake()
        test_retargets()
        test_speed_push_rate()
        test_state_cadence()
        test_shared_js_constants()
        test_walk_dir_side_removed()
        test_ledge_seat_mid_walk_effort()
    finally:
        loco.time = real
        body.bridge.time = real
        motion.reset()
    if FAILS:
        print(f"\n{len(FAILS)} FAILED")
        return 1
    print("\nALL WALK GAIT TESTS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
