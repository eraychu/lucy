"""Focus-safe continuous MotorArbiter & dual-mode mouse detector (CURSOR vs CAMERA_3D).

Design:
- Reuses `tools/input_hands.py` Win32 `SendInput` (hardware scan codes + raw relative mouse + virtual-desktop
  absolute mouse) so there is ONE OS injection path in Lucy.
- Tracks every currently held key and mouse button in an explicit set and GUARANTEES release on:
  Esc / kill switch / focus loss to a non-owned window / stop() / exception / `atexit`.
- Auto-detects `ControlMode` every tick via `GetCursorInfo()` + `GetClipCursor()` (zero game memory reads):
  * CURSOR: visible, unclipped cursor (desktop apps, browsers, game inventory/menus).
  * CAMERA_3D: hidden cursor OR tightly clipped inside target client rect (Minecraft / 3D FPS gameplay).
- Uses a floating-point remainder accumulator for relative 3D camera mouse moves so sub-pixel PID outputs
  remain smooth instead of truncating to zero.
"""
from __future__ import annotations

import atexit
import ctypes
from ctypes import wintypes
import sys
import threading
import time
from typing import Any

from core.jarvis_log import swallowed as _swallowed
from core.spine.state import ControlMode

_WIN32 = sys.platform == "win32"
_CURSOR_SHOWING = 0x00000001
_GW_OWNER = 4
_GA_ROOT = 2
_MAX_REL_TICK = 45.0  # safety clamp per 60 Hz tick so camera never teleports wildly

_ACTIVE_ARBITERS: set["MotorArbiter"] = set()
_ARB_LOCK = threading.Lock()


class _CURSORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("hCursor", wintypes.HANDLE),
        ("ptScreenPos", wintypes.POINT),
    ]


class _Win32Query:
    """Isolated WinDLL handle for cursor, clip-rect, focus, and process checks."""

    def __init__(self) -> None:
        self.u = ctypes.WinDLL("user32", use_last_error=True)
        self.u.GetForegroundWindow.restype = wintypes.HWND
        self.u.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
        self.u.GetWindow.restype = wintypes.HWND
        self.u.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
        self.u.GetAncestor.restype = wintypes.HWND
        self.u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        self.u.GetWindowThreadProcessId.restype = wintypes.DWORD
        self.u.IsWindow.argtypes = [wintypes.HWND]
        self.u.IsWindow.restype = wintypes.BOOL
        self.u.GetCursorInfo.argtypes = [ctypes.POINTER(_CURSORINFO)]
        self.u.GetCursorInfo.restype = wintypes.BOOL
        self.u.GetClipCursor.argtypes = [ctypes.POINTER(wintypes.RECT)]
        self.u.GetClipCursor.restype = wintypes.BOOL
        self.u.GetAsyncKeyState.argtypes = [ctypes.c_int]
        self.u.GetAsyncKeyState.restype = ctypes.c_short
        self.u.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
        self.u.GetCursorPos.restype = wintypes.BOOL

    def cursor_pos(self) -> tuple[int, int] | None:
        pt = wintypes.POINT()
        if self.u.GetCursorPos(ctypes.byref(pt)):
            return (int(pt.x), int(pt.y))
        return None

    def foreground(self) -> int:
        return int(self.u.GetForegroundWindow() or 0)

    def window_alive(self, hwnd: int) -> bool:
        return bool(hwnd and self.u.IsWindow(wintypes.HWND(int(hwnd))))

    def pid_of(self, hwnd: int) -> int:
        if not hwnd:
            return 0
        pid = wintypes.DWORD(0)
        self.u.GetWindowThreadProcessId(wintypes.HWND(int(hwnd)), ctypes.byref(pid))
        return int(pid.value)

    def same_or_owned(self, fg: int, target: int) -> bool:
        """True when `fg` is `target`, an owned child/popup of `target`, or a popup of the same process."""
        if not fg or not target:
            return False
        if fg == target:
            return True
        try:
            root = int(self.u.GetAncestor(wintypes.HWND(fg), _GA_ROOT) or 0)
            if root == target:
                return True
            return False  # A sibling window or a modal is a distinct target.
        except (AttributeError, OSError, ValueError, TypeError):
            return False

    def detect_control_mode(self, target_rect: tuple[int, int, int, int] | None) -> ControlMode:
        """Detect CURSOR vs CAMERA_3D without reading any game memory."""
        ci = _CURSORINFO()
        ci.cbSize = ctypes.sizeof(_CURSORINFO)
        flags = _CURSOR_SHOWING
        if self.u.GetCursorInfo(ctypes.byref(ci)):
            flags = int(ci.flags)
        # 0x01 = CURSOR_SHOWING, 0x02 = CURSOR_SUPPRESSED (touch/pen); hidden cursor has both bits clear
        if (flags & 0x03) == 0:
            return ControlMode.CAMERA_3D
        if target_rect is not None:
            cr = wintypes.RECT()
            if self.u.GetClipCursor(ctypes.byref(cr)):
                cl, ct, crx, cb = int(cr.left), int(cr.top), int(cr.right), int(cr.bottom)
                tl, tt, tr, tb = target_rect
                cw, ch = max(1, crx - cl), max(1, cb - ct)
                tw, th = max(1, tr - tl), max(1, tb - tt)
                # Tightly confined inside target window client rect (3D mouse grab)
                if cl >= tl - 2 and ct >= tt - 2 and crx <= tr + 2 and cb <= tb + 2 and (cw * ch) <= (tw * th * 0.98):
                    return ControlMode.CAMERA_3D
        return ControlMode.CURSOR

    def esc_or_pause_pressed(self) -> bool:
        """Check hardware Emergency Stop (Pause/Break or Escape)."""
        # VK_PAUSE = 0x13, VK_ESCAPE = 0x1B
        return bool(self.u.GetAsyncKeyState(0x13) & 0x8000) or bool(self.u.GetAsyncKeyState(0x1B) & 0x8000)


_Q: _Win32Query | None = None


def _query() -> _Win32Query | None:
    global _Q
    if not _WIN32:
        return None
    if _Q is None:
        _Q = _Win32Query()
    return _Q


def detect_control_mode(target_rect: tuple[int, int, int, int] | None = None) -> ControlMode:
    q = _query()
    if q is None:
        return ControlMode.CURSOR
    return q.detect_control_mode(target_rect)


def get_cursor_pos() -> tuple[int, int] | None:
    q = _query()
    if q is None:
        return None
    return q.cursor_pos()


class MotorArbiter:
    """Single safe gateway for all continuous Loop 0 keyboard & mouse outputs."""

    def __init__(
        self,
        target_hwnd: int,
        *,
        backend: Any = None,
        query: Any = None,
        dry_run: bool = False,
        allow_esc_in_game: bool = False,
    ) -> None:
        self.target_hwnd = int(target_hwnd)
        self.dry_run = bool(dry_run)
        self.allow_esc_in_game = bool(allow_esc_in_game)
        self._backend = backend
        self._query = query
        self._physical = None
        if backend is None and not dry_run and _WIN32:
            from perception import hand_sense
            if hand_sense.ensure():
                self._physical = (hand_sense, hand_sense.now())
        self._lock = threading.RLock()
        self.permitted = lambda: True
        self._held_keys: dict[str, Any] = {}     # key_name -> input_hands.Key
        self._held_buttons: set[str] = set()     # "left" | "right" | "middle"
        self._rem_dx = 0.0
        self._rem_dy = 0.0
        self.total_rel_dx = 0
        self.total_rel_dy = 0
        self.stopped = False
        self.stop_reason = ""
        self.events_sent = 0
        self.first_input_ts = 0.0
        with _ARB_LOCK:
            _ACTIVE_ARBITERS.add(self)

    def _io(self):
        if self._backend is not None:
            return self._backend
        from tools import input_hands
        self._backend = input_hands.BACKEND
        return self._backend

    def _q(self):
        return self._query if self._query is not None else _query()

    def _note_own_input(self) -> None:
        if not self.first_input_ts:
            self.first_input_ts = time.monotonic()
        if self.dry_run or self._backend is not None:
            return
        try:
            from core import presence
            from core.task_engine import resources
            resources.own_input()
            presence.own_input()
        except (ImportError, AttributeError, OSError, RuntimeError):
            _swallowed()

    def check_safety(self) -> str:
        """Return empty string when safe to emit input, else a hard-stop reason (and release all held keys)."""
        if self.stopped:
            return self.stop_reason or "stopped"
        try:
            from soul import safety_shield
            if safety_shield.is_killed():
                self.emergency_stop("kill_switch")
                return "kill_switch"
        except (ImportError, AttributeError, RuntimeError):
            _swallowed()
        if self._physical:
            sense, start = self._physical
            if sense.deliberate(sense.since(start)):
                self.emergency_stop("user_takeover")
                return "user_takeover"
        q = self._q()
        if q is not None:
            if not self.allow_esc_in_game and q.esc_or_pause_pressed():
                self.emergency_stop("esc_pressed")
                return "esc_pressed"
            if self.target_hwnd > 0:
                if not q.window_alive(self.target_hwnd):
                    self.emergency_stop("window_closed")
                    return "window_closed"
                fg = q.foreground()
                if not q.same_or_owned(fg, self.target_hwnd):
                    self.release_all()
                    return "focus_lost"
        if not self.permitted():
            self.release_all()
            return "interrupted"
        return ""

    def is_focused(self) -> bool:
        q = self._q()
        if q is None or self.target_hwnd <= 0:
            return True
        return q.same_or_owned(q.foreground(), self.target_hwnd)

    def held_state(self) -> tuple[tuple[str, ...], tuple[str, ...]]:
        with self._lock:
            return tuple(sorted(self._held_keys.keys())), tuple(sorted(self._held_buttons))

    def set_held_keys(self, desired: set[str] | tuple[str, ...] | list[str]) -> bool:
        """Synchronize currently held keys with `desired` (idempotent; releases keys no longer desired)."""
        reason = self.check_safety()
        if reason:
            return False
        from tools.input_hands import resolve_key

        want: dict[str, Any] = {}
        for raw in desired:
            k = resolve_key(raw)
            if k is not None and k.name not in ("win", "escape"):
                want[k.name] = k

        with self._lock:
            if self.check_safety():
                return False
            to_up = [k for name, k in self._held_keys.items() if name not in want]
            to_down = [k for name, k in want.items() if name not in self._held_keys]
            for k in to_up:
                self._send_key(k, down=False)
                self._held_keys.pop(k.name, None)
            for k in to_down:
                self._send_key(k, down=True)
                self._held_keys[k.name] = k
        return True

    def set_held_buttons(self, desired: set[str] | tuple[str, ...] | list[str]) -> bool:
        reason = self.check_safety()
        if reason:
            return False
        want = {str(b).lower() for b in desired if str(b).lower() in ("left", "right", "middle")}
        with self._lock:
            if self.check_safety():
                return False
            for b in list(self._held_buttons - want):
                self._send_button(b, down=False)
                self._held_buttons.discard(b)
            for b in list(want - self._held_buttons):
                self._send_button(b, down=True)
                self._held_buttons.add(b)
        return True

    def tap_key(self, key_name: str, hold_sec: float = 0.04) -> bool:
        reason = self.check_safety()
        if reason:
            return False
        raw = str(key_name or "").strip()
        if "+" in raw:
            from tools.input_hands import parse_combos
            combos, err = parse_combos(raw)
            if err or not combos:
                return False
            keys = [k for k in combos[0].keys if k.name != "win" and (k.name != "escape" or self.allow_esc_in_game)]
            if not keys:
                return False
            pressed = []
            try:
                with self._lock:
                    if self.check_safety():
                        return False
                    for k in keys:
                        self._send_key(k, down=True)
                        self._held_keys[k.name] = k
                        pressed.append(k)
                time.sleep(max(0.01, min(0.5, float(hold_sec))))
            finally:
                with self._lock:
                    for k in reversed(pressed):
                        if k.name in self._held_keys:
                            try:
                                self._send_key(k, down=False)
                            except (OSError, RuntimeError, AttributeError):
                                _swallowed()
                            self._held_keys.pop(k.name, None)
            return True

        from tools.input_hands import resolve_key
        k = resolve_key(raw)
        if k is None or k.name == "win" or (k.name == "escape" and not self.allow_esc_in_game):
            return False
        with self._lock:
            if self.check_safety():
                return False
            self._send_key(k, down=True)
            self._held_keys[k.name] = k
        try:
            time.sleep(max(0.01, min(0.5, float(hold_sec))))
        finally:
            with self._lock:
                if k.name in self._held_keys:
                    try:
                        self._send_key(k, down=False)
                    except (OSError, RuntimeError, AttributeError):
                        _swallowed()
                    self._held_keys.pop(k.name, None)
        return True

    def move_relative(self, dx: float, dy: float, *, max_step: float = _MAX_REL_TICK) -> bool:
        """Send clamped relative 3D camera mouse delta with floating-point remainder accumulation."""
        reason = self.check_safety()
        if reason:
            return False
        cap = max(1.0, min(160.0, float(max_step)))
        dx = max(-cap, min(cap, float(dx)))
        dy = max(-cap, min(cap, float(dy)))
        with self._lock:
            if self.check_safety():
                return False
            self._rem_dx += dx
            self._rem_dy += dy
            ix = int(round(self._rem_dx))
            iy = int(round(self._rem_dy))
            if ix == 0 and iy == 0:
                return True
            self._rem_dx -= ix
            self._rem_dy -= iy
            self.total_rel_dx += ix
            self.total_rel_dy += iy
            if not self.dry_run:
                self._note_own_input()
                self._io().move_rel(ix, iy)
            self.events_sent += 1
        return True

    def rel_totals(self) -> tuple[int, int]:
        """Cumulative relative mouse pixels emitted since init (thread-safe)."""
        with self._lock:
            return int(self.total_rel_dx), int(self.total_rel_dy)

    def move_desktop(self, x: int, y: int) -> bool:
        """Move desktop cursor to physical coordinates `(x, y)` in CURSOR mode."""
        reason = self.check_safety()
        if reason:
            return False
        with self._lock:
            if self.check_safety():
                return False
            if not self.dry_run:
                self._note_own_input()
                io = self._io()
                if hasattr(io, "move_abs"):
                    io.move_abs(int(x), int(y))
                elif _WIN32 and self._backend is None:
                    ctypes.windll.user32.SetCursorPos(int(x), int(y))
            self.events_sent += 1
        return True

    def click_desktop(
        self,
        x: int,
        y: int,
        *,
        button: str = "left",
        mods: tuple[str, ...] = (),
        double: bool = False,
        focus_settle_s: float = 0.08,
    ) -> bool:
        """Click at physical desktop coordinates (CURSOR mode only).

        Uses explicit settle sequence (`move_abs` -> 25 ms settle -> `mods down` -> `button down` ->
        35 ms hold -> `button up` -> `mods up`) to prevent OpenGL/GLFW ghost clicks.
        """
        reason = self.check_safety()
        if reason:
            return False
        btn = str(button or "left").lower()
        if btn not in ("left", "right", "middle"):
            btn = "left"
        from tools.input_hands import resolve_key

        mod_keys = []
        for raw_m in mods or ():
            m = str(raw_m or "").strip().lower()
            if m in ("shift", "ctrl", "alt"):
                k = resolve_key(m)
                if k is not None and all(ek.name != k.name for ek in mod_keys):
                    mod_keys.append(k)

        with self._lock:
            if self.check_safety():
                return False
            if not self.dry_run:
                self._note_own_input()
                io = self._io()
                if hasattr(io, "move_abs"):
                    io.move_abs(int(x), int(y))
                elif _WIN32 and self._backend is None:
                    ctypes.windll.user32.SetCursorPos(int(x), int(y))
                time.sleep(0.025)
                if self.check_safety():
                    return False
                pressed_mods = []
                try:
                    for mk in mod_keys:
                        io.key(mk.vk, True, mk.ext)
                        self._held_keys[mk.name] = mk
                        pressed_mods.append(mk)
                    clicks = 2 if double else 1
                    for ci in range(clicks):
                        if ci > 0:
                            time.sleep(0.06)
                        if self.check_safety():
                            return False
                        if hasattr(io, "button"):
                            io.button(btn, True)
                        else:
                            io.click_at_down(int(x), int(y), btn)
                        self._held_buttons.add(btn)
                        try:
                            time.sleep(0.035)
                        finally:
                            if hasattr(io, "button"):
                                io.button(btn, False)
                            else:
                                io.click_at_up(int(x), int(y), btn)
                            self._held_buttons.discard(btn)
                finally:
                    for mk in reversed(pressed_mods):
                        try:
                            io.key(mk.vk, False, mk.ext)
                        except (OSError, RuntimeError, AttributeError):
                            _swallowed()
                        self._held_keys.pop(mk.name, None)
            self.events_sent += 1
        if not self.dry_run and focus_settle_s > 0:
            end_t = time.monotonic() + min(0.5, float(focus_settle_s))
            while time.monotonic() < end_t and not self.stopped:
                time.sleep(min(0.02, max(0.0, end_t - time.monotonic())))
        return True

    def drag_desktop(
        self,
        x1: int,
        y1: int,
        x2: int,
        y2: int,
        *,
        button: str = "left",
        duration_s: float = 0.16,
    ) -> bool:
        """Drag smoothly from `(x1, y1)` to `(x2, y2)` in CURSOR mode; release guaranteed in `finally`."""
        reason = self.check_safety()
        if reason:
            return False
        btn = str(button or "left").lower()
        if btn not in ("left", "right", "middle"):
            btn = "left"
        with self._lock:
            if self.check_safety():
                return False
            if not self.dry_run:
                self._note_own_input()
                io = self._io()
                io.click_at_down(int(x1), int(y1), btn)
                try:
                    steps = 4
                    dur = max(0.04, min(0.8, float(duration_s)))
                    use_cursor_pos = _WIN32 and self._backend is None
                    for i in range(1, steps + 1):
                        if self.check_safety():
                            break
                        nx = int(round(x1 + (x2 - x1) * (i / steps)))
                        ny = int(round(y1 + (y2 - y1) * (i / steps)))
                        if use_cursor_pos:
                            try:
                                ctypes.windll.user32.SetCursorPos(nx, ny)
                            except (AttributeError, OSError):
                                _swallowed()
                        time.sleep(dur / steps)
                finally:
                    io.click_at_up(int(x2), int(y2), btn)
            self.events_sent += 1
        return True

    def type_unicode(self, text: str, *, press_enter: bool = False) -> bool:
        reason = self.check_safety()
        if reason:
            return False
        if not text:
            return True
        for ch in str(text)[:400]:
            if self.check_safety():
                return False
            with self._lock:
                if self.check_safety():
                    return False
                if not self.dry_run:
                    io = self._io()
                    self._note_own_input()
                    if ch == "\n":
                        from tools.input_hands import resolve_key
                        ek = resolve_key("enter")
                        if ek:
                            io.key(ek.vk, True, ek.ext)
                            try:
                                time.sleep(0.02)
                            finally:
                                io.key(ek.vk, False, ek.ext)
                    else:
                        io.unit(ord(ch), True)
                        io.unit(ord(ch), False)
                self.events_sent += 1
            time.sleep(0.018)
        if press_enter and not self.check_safety():
            self.tap_key("enter", 0.02)
        # Re-show cursor if Windows "hide pointer while typing" hid it (prevents false CAMERA_3D flip)
        if not self.dry_run and not self.check_safety():
            q = self._q()
            pos = q.cursor_pos() if q is not None and hasattr(q, "cursor_pos") else None
            if pos is not None:
                io = self._io()
                if hasattr(io, "move_abs"):
                    try:
                        io.move_abs(pos[0], pos[1])
                    except (OSError, RuntimeError, AttributeError):
                        _swallowed()
        return True

    def _send_key(self, k: Any, *, down: bool) -> None:
        if not self.dry_run:
            self._note_own_input()
            self._io().key(k.vk, down, k.ext)
        self.events_sent += 1

    def _send_button(self, button: str, *, down: bool) -> None:
        if not self.dry_run:
            self._note_own_input()
            self._io().button(button, down)
        self.events_sent += 1

    def release_all(self) -> list[str]:
        """Release every key and mouse button currently held by this arbiter."""
        released: list[str] = []
        with self._lock:
            for name, k in list(self._held_keys.items()):
                try:
                    self._send_key(k, down=False)
                except (OSError, RuntimeError, AttributeError):
                    _swallowed()
                released.append(name)
            self._held_keys.clear()
            for btn in list(self._held_buttons):
                try:
                    self._send_button(btn, down=False)
                except (OSError, RuntimeError, AttributeError):
                    _swallowed()
                released.append(f"mouse:{btn}")
            self._held_buttons.clear()
            self._rem_dx = 0.0
            self._rem_dy = 0.0
        return released

    def emergency_stop(self, reason: str = "stopped") -> list[str]:
        self.stopped = True
        if not self.stop_reason:
            self.stop_reason = reason
        return self.release_all()

    def close(self) -> list[str]:
        released = self.emergency_stop("closed")
        with _ARB_LOCK:
            _ACTIVE_ARBITERS.discard(self)
        return released


def _release_all_active() -> None:
    with _ARB_LOCK:
        arbs = list(_ACTIVE_ARBITERS)
        _ACTIVE_ARBITERS.clear()
    for a in arbs:
        try:
            a.emergency_stop("atexit")
        except (OSError, RuntimeError, AttributeError):
            _swallowed()


atexit.register(_release_all_active)
