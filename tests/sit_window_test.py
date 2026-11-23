"""C5 S1 sit_on_window as a physical route (fake pet, no Qt): success confirms only on the real seat; grab mid-route,
a vanished window, a posture refusal and a blocked route fail; a long route keeps its pending action (per-id TTL);
a user-sourced seat never leads to a self stand.

Run: python tests/sit_window_test.py
"""
from __future__ import annotations

import os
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
from body import pet_windows  # noqa: E402
from core import posture, self_state  # noqa: E402
from core.mind import action_ledger as ledger, motion  # noqa: E402

check, CLOCK = rt.check, rt.CLOCK


class FakeWindows:
    def __init__(self):
        self.rects = [pet_windows.WindowRect(42, "Belge", 900, 400, 1600, 900)]

    def list_windows(self, _own): return list(self.rects)
    def choose_seat_window(self, rects, *_a, **_k): return rects[0] if rects else None
    def follow_ledge(self, ledge, x, w, h, **_k): return {"ok": True, "x": x, "y": int(ledge.top) - h, "drop": 0}


class SitPet(rt.Pet):
    def __init__(self, cx=300):
        super().__init__(cx=cx)
        self._ledge_drop = 0
        self._drop_vx = self._drop_vy = 0.0
        self._ledge_dpr = 1.0
        for n in ("_sit_on_window", "_sit_on_ledge", "_seat_on", "_seat_arrive", "_route_then", "_route_then_fail"):
            setattr(self, n, rt.bind(self, n))

    def _own_hwnds(self): return set()
    def _ledge_logical(self, r): return r
    def _screen_bounds_logical(self): return (-1080, -545, 1920, 1920)
    def _ledge_seat_drop_px(self): return 0
    def _leave_ledge(self, reason, restore=False): self._sitting = None
    def _restore_ledge_drop(self): pass


def fresh(source="user", **kw):
    rt.setup()
    ledger.reset()
    posture.register_applier(None)
    ledge_mod.pet_windows = FakeWindows()
    pet = SitPet(**kw)
    ledger.pending("sit_on_window")
    pet._handle_cmd({"op": "sit_on_window", "source": source})
    return pet


def status():
    s = ledger.snapshot()
    return ("sit_on_window" in s["done"], any(f.startswith("sit_on_window") for f in s["failed"]),
            "sit_on_window" in s["pending"])


def test_success() -> None:
    pet = fresh()
    check("route started, nothing confirmed yet", pet._route is not None and status() == (False, False, True))
    rt.run(pet, 30, until=lambda p: p._sitting is not None)
    done, failed, pend = status()
    check("success: seated on the window, posture seat, confirm only now",
          pet._sitting and pet._sitting["hwnd"] == 42 and posture.current() == "ledge_sitting"
          and done and not failed and not pend, str(ledger.snapshot()))
    check("user-sourced seat never leads to a self stand", not posture.gate("standing", "self", "x").accepted
          and posture.current() == "ledge_sitting")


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
    check("vanished window -> fail", failed and not done and pet._sitting is None, str(ledger.snapshot()))


def test_posture_refusal() -> None:
    pet = fresh(source="self")
    posture.gate("grabbed", "user", "test")        # Eray holds her: a self seat is refused on arrival
    rt.run(pet, 30, until=lambda p: rt.done(p))
    done, failed, pend = status()
    check("posture refusal on arrival -> fail", failed and not done and pet._sitting is None, str(ledger.snapshot()))
    rt.setup()
    ledger.reset()
    posture.gate("grabbed", "user", "test")
    p2 = SitPet()
    ledger.pending("sit_on_window")
    p2._handle_cmd({"op": "sit_on_window", "source": "self"})
    check("posture refusal before moving -> fail, no route", getattr(p2, "_route", None) is None and status()[1])


def test_blocked() -> None:
    pet = fresh()
    loco.abort_route(pet, "ekranın kenarına takıldın")
    done, failed, pend = status()
    check("blocked route -> fail", failed and not done and not pend)
    pet = fresh()
    pet._handle_cmd({"op": "stop"})
    rt.run(pet, 5, until=lambda p: rt.done(p))
    done, failed, pend = status()
    check("stop mid-route -> fail", failed and not done and pet._sitting is None, str(ledger.snapshot()))


def test_long_route_pending() -> None:
    pet = fresh(cx=-500)
    check("cross-monitor route is a crossing route", pet._route is not None and len(pet._route["cross"]) >= 1)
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
        test_success()
        test_grab()
        test_vanished()
        test_posture_refusal()
        test_blocked()
        test_long_route_pending()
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
