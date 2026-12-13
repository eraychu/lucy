"""Eray's standing request `desk.home_monitor` (tools/desk_home.py): windows Lucy opens herself land on that monitor.

Fakes only (the window world of desk_control_test): no real window is moved.
1. no wish (0) / no such monitor / already there: nothing moves, empty line;
2. wish = monitor 2: a NEW window moves there, size kept, a maximized one is maximized again; the line says so as a fact;
3. Lucy's own windows are refused by the hand and the line says it was not moved;
4. browser launch args carry the home monitor's work-area origin; none without a wish;
5. `apps.launch_verified` appends the line for a new window and never moves an existing one.
"""
from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# the real anti-cheat sensor must not leak into this test (a game running on the machine would change the paths under test)
from perception import anticheat as _ac  # noqa: E402

_ac._scm_reader = lambda names: {n: _ac.ABSENT for n in names}
_ac._proc_reader = lambda: []
_ac.reset()

import config.settings  # noqa: E402,F401

from core import config  # noqa: E402
from tests import desk_control_test as T  # noqa: E402
from tools import apps, desk_home  # noqa: E402
from tools import desk_control as dc  # noqa: E402
from tools import hands  # noqa: E402

check = T.check
FAILS = T.FAILS


def _run(world, wish, fn):
    with patch.object(hands, "BACKEND", T.FakeBackend(world)), patch.object(dc, "OPS", T.FakeOps(world)), \
            patch.object(dc, "VERIFY_SEC", 0.15), \
            patch.object(config, "get", lambda k, d=None: wish if k == "desk.home_monitor" else d):
        return fn()


def test_placed_line() -> None:
    print("placed_line")
    w = T.make_world()
    check("no wish: empty, nothing moved", _run(w, 0, lambda: desk_home.placed_line(0x10)) == "" and not w.calls)
    w = T.make_world()
    check("monitor that does not exist: empty, nothing moved",
          _run(w, 5, lambda: desk_home.placed_line(0x10)) == "" and not w.calls)
    w = T.make_world({0x50: T.W("Yeni", 500, rect=(-1000, 0, -300, 600))})
    check("already on the home monitor: empty, nothing moved",
          _run(w, 2, lambda: desk_home.placed_line(0x50)) == "" and not w.calls)
    w = T.make_world()
    line = _run(w, 2, lambda: desk_home.placed_line(0x10))
    r = w.wins[0x10]["rect"]
    check("new window moved to monitor 2, size kept", r[0] >= -1080 and r[2] <= 0 and (r[2] - r[0], r[3] - r[1]) == (800, 600), str(r))
    check("line says it as a fact", "MON 2 monitörüne kondu" in line, line)
    w = T.make_world({0x60: T.W("Max", 600, rect=(0, 0, 1920, 1040), state="maximized")})
    _run(w, 2, lambda: desk_home.placed_line(0x60))
    check("maximized window: moved and maximized again", w.wins[0x60]["state"] == "maximized"
          and ("show", 0x60, 3) in w.calls and w.wins[0x60]["rect"][2] <= 0 + 5000, str(w.calls))
    w = T.make_world()
    line = _run(w, 2, lambda: desk_home.placed_line(0x30))
    check("Lucy's own window is not moved; the line says so", w.wins[0x30]["rect"] == (1500, 700, 1900, 1000)
          and "taşınamadı" in line, line)


def test_browser_args() -> None:
    print("browser launch args")
    w = T.make_world()
    check("no wish: no args", _run(w, 0, desk_home.browser_launch_args) == [])
    check("monitor 2: work-area origin", _run(w, 2, desk_home.browser_launch_args) == ["--window-position=-1080,-545"])
    check("missing monitor: no args", _run(w, 7, desk_home.browser_launch_args) == [])


def test_launch_verified() -> None:
    print("apps.launch_verified")
    w = T.make_world()
    before = dict(w.wins)
    state = {"n": 0}

    def starter(_a):
        state["n"] += 1
        w.wins[0x70] = T.W("Hesap Makinesi", 700, "calc.exe", rect=(200, 200, 600, 600))

    a = apps.Aday("Hesap Makinesi", "path", "calc.exe")
    with patch.object(apps, "_windows", lambda: {h: x["title"] for h, x in w.wins.items()}
                      if state["n"] else {h: x["title"] for h, x in before.items()}), \
            patch.object(apps, "_pids", lambda: set()), patch.object(apps, "_foreground", lambda: "Not Defteri"), \
            patch.object(apps, "_front", lambda h, t: ""):
        out = _run(w, 2, lambda: apps.launch_verified(a, starter))
    check("new window is placed and the result says so", "MON 2 monitörüne kondu" in out and w.wins[0x70]["rect"][2] <= 0, out)
    check("an existing window was not moved", w.wins[0x10]["rect"] == (100, 100, 900, 700))
    w2 = T.make_world()
    with patch.object(apps, "_windows", lambda: {h: x["title"] for h, x in w2.wins.items()}), \
            patch.object(apps, "_pids", lambda: set()), patch.object(apps, "_foreground", lambda: "Not Defteri"):
        a2 = apps.Aday("Not Defteri", "path", "notepad.exe")
        out2 = _run(w2, 2, lambda: apps.launch_verified(a2, lambda _a: None))
    check("app already open: not moved, no placement line", "MON 2" not in out2 and w2.wins[0x10]["rect"] == (100, 100, 900, 700), out2)


def main() -> int:
    for t in (test_placed_line, test_browser_args, test_launch_verified):
        t()
    if FAILS:
        print("FAILED:", FAILS)
        return 1
    print("ALL PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
