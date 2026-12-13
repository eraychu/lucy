"""C5 S1 sit_on_window as a physical route (fake pet, no Qt): she walks to the window's side and up-jumps onto its
top edge with the X1 maneuver (takeoff, flight, landing on the window floor), then sits; confirm only after the
seat. Out of reach -> fail with a reason (no teleport). Grab, a closed/moved window, a posture refusal, a blocked
route, stop and a new walk fail honestly; a long route keeps its pending action (per-id TTL); a user-sourced seat
is recorded as his (her own decision may still leave it); no position jump outside the air.

Run: python tests/sit_window_test.py
"""
from __future__ import annotations

import os
import random
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for p in (str(ROOT), str(ROOT / "tests")):
    if p not in sys.path:
        sys.path.insert(0, p)

import route_test as rt  # noqa: E402
import run_jarvis3d as rj  # noqa: E402
import body.bridge  # noqa: E402
import body.ledge as ledge_mod  # noqa: E402
import body.locomotion as loco  # noqa: E402
from body import crossing as cx  # noqa: E402
from body import pet_windows  # noqa: E402
from core import posture, self_state  # noqa: E402
from core.mind import action_ledger as ledger, motion  # noqa: E402

check, CLOCK = rt.check, rt.CLOCK
TOP = 700            # reachable: 331 px above the primary floor 1031 (an up-jump reaches ~ her window height, 450)
HIGH = 400           # 631 px above the floor: out of reach


class FakeWindows:
    def __init__(self, top=TOP):
        self.rects = [pet_windows.WindowRect(42, "Belge", 900, top, 1600, top + 300)]

    def list_windows(self, _own): return list(self.rects)
    def choose_seat_window(self, rects, *_a, **_k): return rects[0] if rects else None
    def follow_ledge(self, ledge, x, w, h, **_k): return {"ok": True, "x": x, "y": int(ledge.top) - h, "drop": 0}


class SitPet(rt.Pet):
    def __init__(self, cx=300):
        super().__init__(cx=cx)
        self._ledge_drop = 0
        self._drop_vx = self._drop_vy = 0.0
        self._ledge_dpr = 1.0
        for n in ("_sit_on_window", "_sit_on_ledge", "_seat_arrive", "_route_then", "_route_then_fail",
                  "_fall_off_top", "_ledge_refresh"):
            setattr(self, n, rt.bind(self, n))

    def _own_hwnds(self): return set()
    def _ledge_logical(self, r): return r
    def _screen_bounds_logical(self): return (-1080, -545, 3000, 1920)
    def _ledge_seat_drop_px(self): return 0
    def _leave_ledge(self, reason, restore=False): self._sitting = None
    def _restore_ledge_drop(self): pass


def fresh(source="user", top=TOP, seed=0, **kw):
    rt.setup()
    random.seed(seed)
    ledger.reset()
    posture.register_applier(None)
    ledge_mod.pet_windows = FakeWindows(top)
    pet = SitPet(**kw)
    ledger.pending("sit_on_window")
    pet._handle_cmd({"op": "sit_on_window", "source": source})
    return pet


def status():
    s = ledger.snapshot()
    return ("sit_on_window" in s["done"], any(f.startswith("sit_on_window") for f in s["failed"]),
            "sit_on_window" in s["pending"])


def fail_reason() -> str:
    return " ".join(f for f in ledger.snapshot()["failed"] if f.startswith("sit_on_window"))


def jump_run(pet, sec=30):
    """Tick until seated or done; -> phases seen, the bottom at the landing tick, confirmed-before-seat flag."""
    phases, landed, early = set(), None, False
    for _ in range(int(sec * rt.FPS)):
        pet._last_tick = CLOCK.t
        CLOCK.t += 1 / rt.FPS
        before = getattr(pet, "_maneuver", None) and pet._maneuver["phase"]
        pet._pump_moves()
        after = getattr(pet, "_maneuver", None) and pet._maneuver["phase"]
        phases.add(after)
        if before == "flight" and after == "land":
            landed = pet.y() + pet.height()
        if status()[0] and pet._sitting is None:
            early = True
        if pet._sitting is not None or rt.done(pet):
            break
    return phases, landed, early


def test_success() -> None:
    ok, n = 0, 0
    for seed, cx0 in ((0, 300), (1, 300), (2, 1750), (3, 1200), (4, 1000), (5, 300)):
        rt.STATE.update(fatigue=(seed % 3) / 2, arousal=((seed // 2) % 3) / 2)
        pet = fresh(seed=seed, cx=cx0)
        started = (pet._route is not None and status() == (False, False, True)
                   and bool(pet._route["cross"][-1].get("ledge")))
        phases, landed, early = jump_run(pet)
        done, failed, pend = status()
        takeoff = next((s for s in rt.LOGS if "takeoff" in s), "")
        cx_seat = pet.x() + rt.W / 2
        good = (started and "style=up_jump" in takeoff and "flight" in phases and landed == TOP and not early
                and bool(pet._sitting) and pet._sitting["hwnd"] == 42 and posture.current() == "ledge_sitting"
                and done and not failed and not pend and 900 <= cx_seat <= 1600 and not pet.drops
                and not rt.ground_jumps(pet.trace))
        ok += bool(good)
        n += 1
        if not good:
            print("   seed", seed, cx0, started, takeoff, phases, landed, early, pet._sitting, status(),
                  rt.ground_jumps(pet.trace)[:3], pet.drops)
    check(f"reachable window: walk, up_jump takeoff, airborne, lands on the window top {TOP}, then seat + confirm; "
          f"no position jump outside the air ({ok}/{n})", ok == n)
    check("user-sourced seat is recorded as his, and her own decision may still stand her up (E1 relaxed)",
          posture.get_machine().entered_source == "user" and posture.current() == "ledge_sitting"
          and posture.gate("standing", "self", "x").accepted and posture.current() == "standing")


def test_unreachable() -> None:
    rt.STATE.update(fatigue=0.0, arousal=0.5)
    pet = fresh(top=HIGH)
    before = (pet.x(), pet.y())
    done, failed, pend = status()
    check("too high a window top -> fail with a reason, no route, no move (no teleport)",
          failed and not done and getattr(pet, "_route", None) is None and (pet.x(), pet.y()) == before
          and "çok yüksek" in fail_reason(), fail_reason())
    rt.setup()
    ledger.reset()
    ledge_mod.pet_windows = FakeWindows(HIGH)
    ledge_mod.pet_windows.rects.append(pet_windows.WindowRect(43, "Alçak", 200, TOP + 50, 700, TOP + 300))
    p2 = SitPet(cx=300)
    ledger.pending("sit_on_window")
    p2._handle_cmd({"op": "sit_on_window", "source": "user"})
    check("a reachable window is chosen over an unreachable one",
          p2._route is not None and p2._route["ledge"]["hwnd"] == 43)


def test_grab() -> None:
    pet = fresh()
    rt.run(pet, 1)
    pet._handle_cmd({"op": "grab"})
    done, failed, pend = status()
    check("grab mid-route -> fail, no seat", failed and not done and not pend and pet._sitting is None)


def test_vanished() -> None:
    pet = fresh()
    ledge_mod.pet_windows.rects = []
    rt.run(pet, 30, until=lambda p: rt.done(p))
    done, failed, pend = status()
    check("window closed on the way -> fail before the jump, on the floor",
          failed and not done and pet._sitting is None and "kayboldu" in fail_reason()
          and pet.y() + pet.height() == 1031 and not any("takeoff" in s for s in rt.LOGS), fail_reason())
    pet = fresh()
    rt.run(pet, 30, until=lambda p: loco.airborne(p))
    ledge_mod.pet_windows.rects = []
    rt.run(pet, 30, until=lambda p: rt.done(p))
    done, failed, pend = status()
    check("window closed in the air -> fail after the landing, she falls (physical drop, quiet)",
          failed and not done and pet._sitting is None and pet.drops == [False]
          and getattr(pet, "quiet_drops", None) == [True], f"{fail_reason()} drops={pet.drops}")


def test_moved() -> None:
    pet = fresh(cx=300)
    rt.run(pet, 0.3)
    ledge_mod.pet_windows.rects = [pet_windows.WindowRect(42, "Belge", 1000, TOP + 40, 1700, TOP + 340)]
    phases, landed, early = jump_run(pet)
    check("window moved during the walk -> planned again at its side, lands on the new top, seated",
          landed == TOP + 40 and pet._sitting is not None and status()[0] and not rt.ground_jumps(pet.trace)
          and any("plan again" in s for s in rt.LOGS), f"landed={landed} {status()}")


def test_posture_refusal() -> None:
    pet = fresh(source="self")
    rt.run(pet, 30, until=lambda p: loco.airborne(p))
    m = posture.get_machine()
    real = m.decide
    # The authority refuses the seat at the landing (e.g. a stronger seat rule came in while she was in the air).
    m.decide = lambda new, src, *a, **k: (types.SimpleNamespace(accepted=False, reason="test")
                                          if new == "ledge_sitting" else real(new, src, *a, **k))
    rt.run(pet, 30, until=lambda p: rt.done(p))
    m.decide = real
    done, failed, pend = status()
    check("posture refusal on arrival -> fail, no seat, she falls off the top",
          failed and not done and pet._sitting is None and pet.drops == [False], str(ledger.snapshot()))
    rt.setup()
    ledger.reset()
    posture.gate("grabbed", "user", "test")
    p2 = SitPet()
    ledger.pending("sit_on_window")
    p2._handle_cmd({"op": "sit_on_window", "source": "self"})
    check("posture refusal before moving -> fail, no route", getattr(p2, "_route", None) is None and status()[1])


def test_blocked_and_stop() -> None:
    pet = fresh()
    loco.abort_route(pet, "ekranın kenarına takıldın")
    done, failed, pend = status()
    check("blocked route -> fail", failed and not done and not pend)
    pet = fresh()
    pet._handle_cmd({"op": "stop"})
    rt.run(pet, 5, until=lambda p: rt.done(p))
    done, failed, pend = status()
    check("stop mid-walk -> fail, on the floor", failed and not done and pet._sitting is None and not pet.drops,
          str(ledger.snapshot()))
    pet = fresh()
    rt.run(pet, 30, until=lambda p: loco.airborne(p))
    pet._handle_cmd({"op": "stop"})
    rt.run(pet, 10, until=lambda p: rt.done(p))
    done, failed, pend = status()
    check("stop in the air -> lands on the top, the seat fails, she falls off", failed and not done
          and pet._sitting is None and pet.drops == [False], f"{fail_reason()} drops={pet.drops}")
    pet = fresh()
    pet._handle_cmd({"op": "walk_to", "x": 200, "source": "user"})
    done, failed, pend = status()
    check("a new walk replaces the seat route -> the seat fails at once (no lingering pending)",
          failed and not done and not pend, str(ledger.snapshot()))


def test_long_route_pending() -> None:
    pet = fresh(cx=-500)
    check("cross-monitor route: the floor crossing, then the window top", pet._route is not None
          and len(pet._route["cross"]) >= 2 and bool(pet._route["cross"][-1].get("ledge")))
    real = ledger.time
    ledger.time = types.SimpleNamespace(time=lambda: real.time() + 60.0)
    try:
        snap = ledger.snapshot()
    finally:
        ledger.time = real
    check("long route keeps pending past the default TTL", "sit_on_window" in snap["pending"], str(snap))
    ledger.reset()
    ledger.pending("sit_on_window")
    ledger.time = types.SimpleNamespace(time=lambda: real.time() + 60.0)
    try:
        snap = ledger.snapshot()
    finally:
        ledger.time = real
    check("without the extension it expires (per-id TTL only)", "sit_on_window" not in snap["pending"])
    pet = fresh(cx=-500, seed=7)
    phases, landed, early = jump_run(pet, 40)
    check("cross-monitor seat: up-gap then the window jump, seated, no ground jump",
          pet._sitting is not None and landed == TOP and status()[0] and not rt.ground_jumps(pet.trace),
          f"landed={landed} {status()} {rt.ground_jumps(pet.trace)[:3]}")


def test_crossing_unit() -> None:
    geoms = [s["geom"] for s in rt.SCREENS]
    c, why = cx.ledge_crossing(900, 1600, TOP, 300, geoms, 450)
    check("ledge_crossing: left side, from the primary floor", bool(c) and c["dir"] == 1 and c["edge"] == 900
          and c["from_floor"] == 1031 and c["to_floor"] == TOP, str(c))
    c, why = cx.ledge_crossing(900, 1600, TOP, 1500, geoms, 450)
    check("ledge_crossing: under the window -> the nearer side", bool(c) and c["dir"] == -1 and c["edge"] == 1600)
    c, why = cx.ledge_crossing(900, 1600, HIGH, 300, geoms, 450)
    check("ledge_crossing: out of reach -> None + reason", c is None and "çok yüksek" in why, why)
    c, _ = cx.ledge_crossing(900, 1600, TOP, 300, geoms, 450)
    check("floor_under: a window top ends at its far side", cx.floor_under(c, 10) == TOP
          and cx.floor_under(c, 701) is None and cx.floor_under(c, -5) == 1031)


def test_seated_gets_up_first() -> None:
    """R1b: seated on the floor by Eray, then "pencereye otur": she stands up (posture authority, the command's
    source) before the walk, never walks there seated; the route ends in the ledge seat."""
    rt.setup()
    random.seed(0)
    ledger.reset()
    ledge_mod.pet_windows = FakeWindows(TOP)
    pet = SitPet(cx=300)
    posture.gate("sitting", "user", "test")
    ledger.pending("sit_on_window")
    pet._handle_cmd({"op": "sit_on_window", "source": "user"})
    check("seated -> standing before the route starts", posture.current() == "standing" and pet._route is not None
          and pet.poses[-1:] == ["standing"], f"{posture.current()} {pet.poses}")
    jump_run(pet)
    check("... and the route ends in the ledge seat", posture.current() == "ledge_sitting" and status()[0])


def main() -> int:
    real = loco.time
    saved = (loco.body_state, loco._walk_log, body.bridge._walk_log, self_state.record_ledge, self_state.record_contact,
             ledge_mod.pet_windows, ledge_mod._ledge_log)
    for mod in (loco, body.bridge):
        mod.time = CLOCK
    loco.body_state = lambda: dict(rt.STATE)
    loco._walk_log = body.bridge._walk_log = lambda msg, level="info": rt.LOGS.append(str(msg))
    ledge_mod._ledge_log = body.bridge._ledge_log = lambda *a, **k: None
    self_state.record_ledge = self_state.record_contact = lambda *a, **k: None
    os.environ.pop("JARVIS_DEV_API", None)
    try:
        test_crossing_unit()
        test_success()
        test_unreachable()
        test_grab()
        test_vanished()
        test_moved()
        test_posture_refusal()
        test_blocked_and_stop()
        test_long_route_pending()
        test_seated_gets_up_first()
    finally:
        loco.time = body.bridge.time = real
        (loco.body_state, loco._walk_log, body.bridge._walk_log, self_state.record_ledge, self_state.record_contact,
         ledge_mod.pet_windows, ledge_mod._ledge_log) = saved
        posture.reset_machine()
        motion.reset()
        ledger.reset()
    if rt.FAILS:
        print(f"\n{len(rt.FAILS)} FAILED")
        return 1
    print("\nALL SIT WINDOW TESTS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
