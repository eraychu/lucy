"""C5 T1 gaze target: body/gaze.py owner (per-why slots, ttl), shell push (normalised, on change, DPI) and look_at."""
from __future__ import annotations

import sys
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from body import gaze  # noqa: E402
import body.touch  # noqa: E402

RESULTS: list[str] = []
FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name} {detail}".rstrip()
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


def test_owner_slots() -> None:
    gaze._reset_for_tests()
    check("empty -> no target (cursor follow)", gaze.active() is None)
    check("set point", gaze.set_gaze_target("watch", point_logical=(100, 200)) is True)
    check("active is the point", gaze.active()["point_logical"] == (100.0, 200.0))
    gaze.set_gaze_target("dev", rect_phys=(0, 0, 400, 300))
    check("latest writer wins", gaze.active()["why"] == "dev")
    gaze.set_gaze_target("watch")          # nothing given = clear own slot
    check("a writer clears only its own why", gaze.active()["why"] == "dev", str(gaze.snapshot()))
    check("clear of an absent why is a no-op", gaze.clear_gaze_target("watch") is False)
    gaze.set_gaze_target("watch", point_logical=(1, 2))
    gaze.clear_gaze_target("dev")
    check("other slot survives the clear", gaze.active()["why"] == "watch")
    check("bad rect rejected (= clear)", gaze.set_gaze_target("watch", rect_phys=(10, 10, 5, 5)) is False
          and gaze.active() is None)
    gaze.set_gaze_target("dev", point_logical=(5, 5), ttl=0.5)
    real = time.monotonic
    with patch.object(gaze.time, "monotonic", lambda: real() + 1.0):
        check("ttl expiry drops the slot", gaze.active() is None)
    gaze._reset_for_tests()


class Pet:
    def __init__(self, dpr=1.0):
        self._x, self._y, self._w, self._h = 600, 500, 300, 450
        self.js: list[str] = []
        self._ledge_dpr = 1.0
        self.dpr = dpr

    def x(self): return self._x
    def y(self): return self._y
    def width(self): return self._w
    def height(self): return self._h
    def _js(self, code): self.js.append(code)

    def _ledge_logical(self, r):
        from body import pet_windows
        d = self.dpr
        return pet_windows.WindowRect(r.hwnd, r.title, round(r.left / d), round(r.top / d),
                                      round(r.right / d), round(r.bottom / d))


def _gaze_js(pet):
    return [c for c in pet.js if "__setGazeTarget" in c]


def test_shell_push() -> None:
    gaze._reset_for_tests()
    pet = Pet()
    pet._cursor_sent = ("x",)
    push = body.touch._push_gaze_target
    push(pet)
    check("no target, never sent: silent", _gaze_js(pet) == [])
    gaze.set_gaze_target("dev", point_logical=(750, 725))   # window centre
    push(pet)
    check("target pushed in cursor space (centre = 0,0)", _gaze_js(pet) == [
        "window.__setGazeTarget && window.__setGazeTarget(0.0000,-0.0000);"] or
        _gaze_js(pet) == ["window.__setGazeTarget && window.__setGazeTarget(0.0000,0.0000);"], str(pet.js))
    push(pet)
    check("unchanged: not re-sent", len(_gaze_js(pet)) == 1)
    pet._x += 60                                            # Lucy walks; target is fixed on screen
    push(pet)
    check("she moved: re-sent", len(_gaze_js(pet)) == 2 and "(-0.4000," in _gaze_js(pet)[-1], pet.js[-1])
    pet._cursor_sent = None                                 # page reload hook (run_jarvis3d loadFinished)
    push(pet)
    check("after reload: re-sent", len(_gaze_js(pet)) == 3)
    pet._cursor_sent = ("x",)
    gaze.clear_gaze_target("dev")
    push(pet)
    check("clear sent once", _gaze_js(pet)[-1].endswith("(null);") and len(_gaze_js(pet)) == 4)
    push(pet)
    check("then quiet", len(_gaze_js(pet)) == 4)

    hi = Pet(dpr=1.5)
    hi._cursor_sent = ("x",)
    # physical rect centred on (1125, 1087.5) phys = (750, 725) logical at 150 %
    gaze.set_gaze_target("watch", rect_phys=(975, 975, 1275, 1200))
    push(hi)
    got = _gaze_js(hi)
    check("physical rect -> logical (DPI) -> centre", len(got) == 1 and "(0.0000," in got[0], str(got))
    gaze._reset_for_tests()


def test_cursor_tick_calls_gaze() -> None:
    src = (ROOT / "body" / "touch.py").read_text(encoding="utf-8")
    i = src.index("def _push_cursor(self):")
    check("cursor tick pushes the gaze target first", "_push_gaze_target(self)" in src[i:i + 120])


def test_look_at_dev_act() -> None:
    from fastapi.testclient import TestClient

    import jarvis_bridge
    import server

    mons = [{"index": 1, "x": 0, "y": 0, "w": 1920, "h": 1040}, {"index": 0, "x": 1920, "y": 0, "w": 1920, "h": 1040}]
    c = TestClient(server.app)
    with patch.object(server, "DEV_API", True), patch.object(server, "_dev_monitors", lambda: mons), \
            patch.object(jarvis_bridge, "set_gaze_target", MagicMock(return_value=True)) as sg:
        r = c.post("/api/debug/act", json={"action": "look_at", "x": 10, "y": 20}).json()
        check("look_at x,y -> logical point, why=dev", r["ok"] and sg.call_args[0][0] == "dev"
              and sg.call_args[1]["point_logical"] == (10.0, 20.0), str(r))
        c.post("/api/debug/act", json={"action": "look_at", "monitor": "right", "fx": 0.25, "fy": 0.5})
        check("look_at monitor+fractions", sg.call_args[1]["point_logical"] == (1920 + 480.0, 520.0))
        c.post("/api/debug/act", json={"action": "look_at", "rect": [1, 2, 300, 400], "ttl": 999})
        check("look_at rect physical, ttl capped 120", sg.call_args[1]["rect_phys"] == [1, 2, 300, 400]
              and sg.call_args[1]["ttl"] == 120.0)
        r = c.post("/api/debug/act", json={"action": "look_at", "clear": True}).json()
        check("look_at clear", r["ok"] and sg.call_args[0] == ("dev",) and not sg.call_args[1])
        r = c.post("/api/debug/act", json={"action": "look_at"}).json()
        check("look_at without a target -> not ok", r["ok"] is False)
    gaze._reset_for_tests()
    with patch.object(server, "DEV_API", True), patch.object(server, "_dev_monitors", lambda: mons):
        c.post("/api/debug/act", json={"action": "look_at", "x": 10, "y": 20})
        check("real path reaches the owner", (gaze.active() or {}).get("why") == "dev")
    gaze._reset_for_tests()


def test_frontend_contract() -> None:
    js = (ROOT / "frontend" / "js" / "vrm" / "gazeController.js").read_text(encoding="utf-8")
    av = (ROOT / "frontend" / "js" / "avatar.js").read_text(encoding="utf-8")
    check("avatar exposes __setGazeTarget", "win.__setGazeTarget" in av and "gaze.setTarget(" in av)
    check("avatar gives gaze the walking/posture context", "gaze.setBodyContext(" in av)
    check("controller: target is pinned fresh", "hasTarget ||" in js)
    check("controller: no body yaw while walking", "!bctx.walking" in js)
    check("controller: pitch cap", "PITCH_MAX" in js and "PITCH_TGT_MAX" in js)
    check("controller: talking blends to camera", "TARGET_BLEND" in js)


def main() -> int:
    for fn in (test_owner_slots, test_shell_push, test_cursor_tick_calls_gaze, test_look_at_dev_act,
               test_frontend_contract):
        try:
            fn()
        except (AssertionError, AttributeError, KeyError, TypeError, ValueError, RuntimeError, ImportError) as exc:
            check(fn.__name__ + " crashed", False, repr(exc))
    print("\n".join(RESULTS))
    print(f"\n{len(RESULTS) - len(FAILS)}/{len(RESULTS)} PASS")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
