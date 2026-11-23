"""Idle Qt timer traffic + dev monitor cache (health slice CL3; critic C4/C9). No real window.

- _pump_moves: the timer never stops (it drains the cross-thread _cmd_q); an idle tick returns early
  with no JS / move, but queued commands are still handled.
- ledge sit tick: setMotion(0,0) once while still, not on every poll.
- touch: cursor pushed to JS only when (nx, ny, pressed, inside) changes.
- server._dev_monitors: reads a snapshot taken on the Qt thread; refresh on screen signals.

Run: python tests/idle_timers_test.py
"""
from __future__ import annotations

import queue
import sys
import time
import types
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import run_jarvis3d as rj  # noqa: E402
import body.ledge  # noqa: E402
import body.touch  # noqa: E402
from body import pet_windows as _real_pw  # noqa: E402
from core import self_state  # noqa: E402

FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name} {detail}".rstrip()
    print(line)
    if not cond:
        FAILS.append(line)


def bind(obj, name):
    return types.MethodType(getattr(rj.DesktopPetWindow, name), obj)


ZERO = "setMotion(0,0)"


class Pet:
    def __init__(self):
        self._x, self._y, self._w, self._h = 600, 500, 300, 450
        self.js: list[str] = []
        self.moves: list[tuple[int, int]] = []
        self.handled: list[dict] = []
        self._cmd_q: queue.Queue = queue.Queue()
        self._last_tick = time.time()
        self._walk_target = None
        self._walk_dir = None
        self._dropping = False
        self._dragging = False
        self._depth = 1.0
        self._depth_target = 1.0
        self._sitting = None
        self._ledge_drop = 0
        self._ledge_log_t = 0.0
        self._ledge_last_poll = 0.0
        self._hold_vx = self._hold_vy = 0.0
        self._last_pos = None
        self._last_move_t = 0.0

    def x(self): return self._x
    def y(self): return self._y
    def width(self): return self._w
    def height(self): return self._h
    def move(self, x, y):
        self._x, self._y = int(x), int(y)
        self.moves.append((self._x, self._y))
    def _js(self, code): self.js.append(code)
    def _handle_cmd(self, cmd): self.handled.append(cmd)
    def _bottom_y(self): return 1032 - self._h
    def _clamp_pos(self, x, y): return int(x), int(y)
    def _report_screen(self, force=False): pass
    def _set_locomotion(self, d): pass
    def _log_depth(self, now): self.js.append("LOG_DEPTH")   # must not run on an idle tick
    def _ledge_logical(self, r): return r
    def _screen_bounds_logical(self): return (-1080, -545, 3000, 1920)
    def _fall_from_ledge(self, reason): self._sitting = None


def test_pump_idle() -> None:
    pet = Pet()
    pump = bind(pet, "_pump_moves")
    pump()
    check("idle tick: no JS / log / move", pet.js == [] and pet.moves == [], f"{pet.js} {pet.moves}")
    pet._cmd_q.put({"op": "walk_to", "x": 900})
    pump()
    check("idle tick still drains the command queue", pet.handled == [{"op": "walk_to", "x": 900}])
    pet._walk_target = (900, pet._bottom_y())
    pet._walk_dir = "right"
    pump()
    check("walking tick still moves", pet.moves != [], str(pet.moves))


def test_ledge_zero_once() -> None:
    pet = Pet()
    rect = _real_pw.WindowRect(42, "VS Code", 400, 220, 1200, 900)
    fake = types.SimpleNamespace(get_window_rect=lambda h: rect, follow_ledge=_real_pw.follow_ledge)
    tick = bind(pet, "_tick_sitting")
    pet._zero_motion_once = bind(pet, "_zero_motion_once")
    pet._sitting = {"hwnd": 42, "title": "VS Code", "top": 220, "left": 400, "right": 1200, "bottom": 900}
    pet._motion_zeroed = True            # as _sit_on_ledge leaves it after its own zero send
    with patch.object(body.ledge, "pet_windows", fake):
        t = time.time()
        for i in range(5):               # window still -> hysteresis branch
            pet._ledge_last_poll = 0.0
            tick(t + i)
        check("still sit ticks send no setMotion", not any(ZERO in j for j in pet.js), str(pet.js))
        pet._motion_zeroed = False       # e.g. after a follow step
        for i in range(5):
            pet._ledge_last_poll = 0.0
            tick(t + 10 + i)
        n = sum(ZERO in j for j in pet.js)
        check("after motion: exactly one setMotion(0,0)", n == 1, str(n))
        # A real follow step sends a velocity and re-arms the single zero.
        rect = _real_pw.WindowRect(42, "VS Code", 400, 260, 1200, 900)
        pet.js.clear()
        pet._ledge_last_poll = 0.0
        tick(t + 30)
        check("follow step sends a velocity", any("setMotion(" in j and ZERO not in j for j in pet.js), str(pet.js))
        check("follow step re-arms the zero", pet._motion_zeroed is False)
        pet.js.clear()
        for i in range(6):
            pet._ledge_last_poll = 0.0
            tick(t + 40 + i)
        n = sum(ZERO in j for j in pet.js)
        check("settled again: one zero, then silence", n == 1, f"{n} {pet.js}")
    leave = bind(pet, "_leave_ledge")
    pet._restore_ledge_drop = lambda: None
    with patch.object(self_state, "clear_ledge", lambda *a, **k: None):
        pet._motion_zeroed = True
        leave("test")
    check("leaving the ledge clears the flag", pet._motion_zeroed is False)


def test_cursor_change_only() -> None:
    pet = Pet()
    push = bind(pet, "_push_cursor")
    pos = {"x": 700, "y": 600}
    btn = {"down": False}
    fake_cursor = types.SimpleNamespace(pos=lambda: types.SimpleNamespace(x=lambda: pos["x"], y=lambda: pos["y"]))
    user32 = types.SimpleNamespace(GetAsyncKeyState=lambda k: 0x8000 if btn["down"] else 0)
    fake_ctypes = types.SimpleNamespace(windll=types.SimpleNamespace(user32=user32))
    with patch.object(body.touch, "QCursor", fake_cursor), patch.object(body.touch, "ctypes", fake_ctypes):
        for _ in range(5):
            push()
        check("static cursor: one push", len(pet.js) == 1, str(len(pet.js)))
        check("push carries the value", "__setCursor(" in pet.js[0] and "true);" in pet.js[0], pet.js[0])
        pos["x"] = 710
        push()
        check("cursor move: pushed", len(pet.js) == 2)
        btn["down"] = True
        push()
        check("press change: pushed", len(pet.js) == 3)
        pet._x += 40                     # Lucy walks; cursor still -> relative position changed
        push()
        check("window move: pushed", len(pet.js) == 4)
        push()
        check("then quiet", len(pet.js) == 4)
        pet._cursor_sent = None          # page reload hook
        push()
        check("after reload reset: re-sent", len(pet.js) == 5)
    src = (ROOT / "run_jarvis3d.py").read_text(encoding="utf-8")
    check("loadFinished resets the cursor cache", '"_cursor_sent", None' in src)


class Sig:
    def __init__(self): self.slots = []
    def connect(self, fn): self.slots.append(fn)
    def emit(self, *a):
        for fn in list(self.slots):
            fn(*a)


class Geom:
    def __init__(self, x, y, w, h): self._g = (x, y, w, h)
    def x(self): return self._g[0]
    def y(self): return self._g[1]
    def width(self): return self._g[2]
    def height(self): return self._g[3]


class Screen:
    def __init__(self, *g):
        self.g = Geom(*g)
        self.availableGeometryChanged = Sig()
    def availableGeometry(self): return self.g


def test_monitor_cache() -> None:
    import server

    screens = [Screen(1920, 0, 1536, 824), Screen(0, 0, 1920, 1032)]   # DPI-scaled right monitor
    app = types.SimpleNamespace(screenAdded=Sig(), screenRemoved=Sig())
    fake_qga = types.SimpleNamespace(instance=lambda: app, screens=lambda: list(screens))
    deferred: list = []
    fake_timer = types.SimpleNamespace(singleShot=lambda ms, fn: deferred.append(fn))
    saved = server._MONITORS
    try:
        server._MONITORS = None
        check("not installed -> empty list (no Qt off-thread)", server._dev_monitors() == [])
        with patch("PySide6.QtGui.QGuiApplication", fake_qga), patch("PySide6.QtCore.QTimer", fake_timer):
            server.install_monitor_cache(app)
            m = server._dev_monitors()
            check("snapshot sorted left->right, logical geometry",
                  [(d["x"], d["w"]) for d in m] == [(0, 1920), (1920, 1536)], str(m))
            m[0]["x"] = 999
            check("callers get copies", server._dev_monitors()[0]["x"] == 0)
            screens[0].g = Geom(1920, 0, 1536, 780)       # taskbar moved
            screens[0].availableGeometryChanged.emit(screens[0].g)
            check("availableGeometryChanged refreshes", server._dev_monitors()[1]["h"] == 780)
            new = Screen(-1080, -545, 1080, 1920)
            screens.append(new)
            app.screenAdded.emit(new)
            check("screenAdded refreshes", len(server._dev_monitors()) == 3)
            new.g = Geom(-1080, -545, 1080, 1880)
            new.availableGeometryChanged.emit(new.g)
            check("added screen is watched", server._dev_monitors()[0]["h"] == 1880)
            app.screenRemoved.emit(new)                    # still listed during the signal
            check("screenRemoved excludes the screen", len(server._dev_monitors()) == 2)
            screens.remove(new)
            for fn in deferred:
                fn()
            check("deferred refresh settles", len(server._dev_monitors()) == 2)
    finally:
        server._MONITORS = saved


def test_walk_to_without_monitors() -> None:
    import server
    with patch.object(server, "_dev_monitors", lambda: []):
        r = server._dev_act({"action": "walk_to", "monitor": "left"})
    check("walk_to monitor with no cache -> clear not-ok", r["ok"] is False and "monitor" in r["detail"], str(r))


def main() -> int:
    test_pump_idle()
    test_ledge_zero_once()
    test_cursor_change_only()
    test_monitor_cache()
    test_walk_to_without_monitors()
    print(f"\n{'FAIL' if FAILS else 'OK'}: {len(FAILS)} failure(s)")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
