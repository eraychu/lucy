"""Hand sense: what Eray's physical hands are doing, as facts (7a, 2026-12-12).

`GetLastInputInfo` is one timestamp for any input from any device, so a pixel of mouse drift looked like "Eray touched
the PC" and cancelled her hands. This module reads Windows Raw Input instead: a message-only window on its own daemon
thread, `RegisterRawInputDevices` with `RIDEV_INPUTSINK` for the generic mouse and keyboard. It is NOT a low-level hook:
it sits beside the input chain and can never delay or block his input or his game.

- Physical vs injected: `RAWINPUTHEADER.hDevice` is NULL for input synthesised with `SendInput` (hers and any other
  program's). Injected events are dropped (only a per-kind count is kept, for the probe); physical events are counted.
- PRIVACY (hard rule): never store, log or return which key or what text. A record is `(time, kind, travel)` with kind in
  `key | button | wheel | move`; `travel` is raw mouse counts (`|dx| + |dy|`) for `move` only. The raw keyboard struct below
  has no field for the key code or scan code (padding only), so the identity is never even read.
- State: RAM only, bounded (a deque of coarse records: moves coalesce per 0.25 s bucket, old records age out). Nothing
  is persisted.
- Sensing, not deciding (ADR-073): `since()` reports facts, `deliberate()` applies one sensor-noise floor
  (`hands.drift_counts`, per 0.25 s bucket, never summed over a window: slow drift never adds up to a "touch").
  What to do about a touch is the caller's (or Lucy's) business.

A failure anywhere becomes "unavailable" (`ensure()` False, `Hands.available` False); nothing raises into a caller.
"""
from __future__ import annotations

import atexit
import ctypes
import sys
import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Callable

from core import config
from core.jarvis_log import swallowed as _swallowed

BUCKET_SEC = 0.25      # engineering: move records coalesce per bucket; the noise floor is judged per bucket
KEEP_SEC = 300.0       # engineering: how far back the ring remembers (memory bound, a few minutes)
MAX_RECORDS = 4096     # engineering: hard memory bound of the ring

_WM_INPUT = 0x00FF
_WM_QUIT = 0x0012
_RID_INPUT = 0x10000003
_RIDEV_INPUTSINK = 0x00000100
_RIDEV_REMOVE = 0x00000001
_RIM_TYPEMOUSE, _RIM_TYPEKEYBOARD = 0, 1
_MOUSE_MOVE_ABSOLUTE = 0x0001
_RI_KEY_BREAK = 0x0001
_BTN_DOWN_MASK = 0x0001 | 0x0004 | 0x0010 | 0x0040 | 0x0100   # left, right, middle, x1, x2 DOWN
_WHEEL_MASK = 0x0400 | 0x0800                                  # RI_MOUSE_WHEEL | RI_MOUSE_HWHEEL
_HWND_MESSAGE = -3


@dataclass(frozen=True, slots=True)
class _Rec:
    """One sensed event. No key identity field exists, by design."""
    t: float
    kind: str          # "key" | "button" | "wheel" | "move"
    travel: int = 0    # raw mouse counts, `move` only


@dataclass(frozen=True)
class Hands:
    keys: int = 0
    buttons: int = 0
    wheel: int = 0
    travel: int = 0
    peak_travel: int = 0
    last: float = 0.0       # time of the last physical event in the window (0 = none)
    available: bool = False


class HandSense:
    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self._clock = clock
        self._lock = threading.Lock()
        self._recs: deque = deque(maxlen=MAX_RECORDS)
        self._inj: dict[str, int] = {}
        self._prev_abs: tuple | None = None
        self._start_lock = threading.Lock()
        self._state = ""            # "" not started | "up" | "failed"
        self._up_at = 0.0           # clock reading when the sink came up (history before it is unknown)
        self._ready = threading.Event()
        self._thread: threading.Thread | None = None
        self._tid = 0
        self._post_quit: Callable[[int], None] | None = None
        self._errors = 0

    # ------------------------------------------------------------------ feed (OS thread or tests)
    def now(self) -> float:
        return self._clock()

    def _feed(self, kind: str, travel: int = 0, t: float | None = None, injected: bool = False) -> None:
        if kind not in ("key", "button", "wheel", "move"):
            return
        with self._lock:
            if injected:
                self._inj[kind] = self._inj.get(kind, 0) + 1
                return
            t = self._clock() if t is None else float(t)
            travel = max(0, int(travel)) if kind == "move" else 0
            recs = self._recs
            if kind == "move" and recs:
                last = recs[-1]
                if last.kind == "move" and int(last.t / BUCKET_SEC) == int(t / BUCKET_SEC):
                    recs[-1] = _Rec(last.t, "move", last.travel + travel)
                    return
            recs.append(_Rec(t, kind, travel))
            while recs and recs[0].t < t - KEEP_SEC:
                recs.popleft()

    # ------------------------------------------------------------------ facts
    def available(self) -> bool:
        return self._state == "up" and bool(config.get("hands.sense_enabled"))

    def up_for(self) -> float:
        """Seconds the sink has been listening; 0 when it is not up. What happened before that is not known to it."""
        return max(0.0, self._clock() - self._up_at) if self._state == "up" else 0.0

    def since(self, t0: float) -> Hands:
        """What the physical hands did at or after `t0` (a `now()` reading)."""
        keys = buttons = wheel = travel = peak = 0
        last = 0.0
        with self._lock:
            for r in reversed(self._recs):
                if r.t < t0:
                    break
                last = max(last, r.t)
                if r.kind == "key":
                    keys += 1
                elif r.kind == "button":
                    buttons += 1
                elif r.kind == "wheel":
                    wheel += 1
                else:
                    travel += r.travel
                    peak = max(peak, r.travel)
        return Hands(keys, buttons, wheel, travel, peak, last, self.available())

    def deliberate(self, h: Hands) -> bool:
        """A key, button, wheel, or a move at or above the sensor-noise floor inside one bucket."""
        if not h.available:
            return False
        return bool(h.keys or h.buttons or h.wheel or h.peak_travel >= _floor())

    def injected_counts(self) -> dict:
        with self._lock:
            return dict(self._inj)

    def physical_counts(self) -> dict:
        with self._lock:
            out: dict[str, int] = {}
            for r in self._recs:
                out[r.kind] = out.get(r.kind, 0) + 1
            return out

    def record_count(self) -> int:
        with self._lock:
            return len(self._recs)

    def _attach_for_tests(self) -> None:
        """Mark the sense as running without the OS thread (tests drive it with `_feed`)."""
        self._state = "up"
        self._up_at = self._clock()

    # ------------------------------------------------------------------ lifecycle
    def ensure(self) -> bool:
        """Start once (idempotent, thread-safe). False when unavailable: not Windows, flag off, registration failed."""
        try:
            if not config.get("hands.sense_enabled"):
                return False
            if self._state == "up":
                return True
            if self._state == "failed" or sys.platform != "win32":
                return False
            with self._start_lock:
                if self._state:
                    return self._state == "up"
                self._ready.clear()
                self._thread = threading.Thread(target=self._thread_main, name="hand-sense", daemon=True)
                self._thread.start()
                self._ready.wait(3.0)
                if self._state != "up":
                    self._state = "failed"
                return self._state == "up"
        except Exception:  # noqa: BLE001 — a failure is "unavailable", never an exception in a caller
            _swallowed()
            return False

    def stop(self) -> None:
        """Clean shutdown: post WM_QUIT to the sense's own thread and wait briefly."""
        try:
            th, tid, post = self._thread, self._tid, self._post_quit
            if th is not None and th.is_alive() and tid and post is not None:
                post(tid)
                th.join(2.0)
        except Exception:  # noqa: BLE001
            _swallowed()
        finally:
            with self._start_lock:
                self._state = ""
                self._thread = None
                self._tid = 0

    # ------------------------------------------------------------------ the Raw Input thread
    def _thread_main(self) -> None:
        from ctypes import wintypes as w

        u = k = hwnd = None
        registered = False
        try:
            u = ctypes.WinDLL("user32", use_last_error=True)   # own copy: argtypes never leak to other modules
            k = ctypes.WinDLL("kernel32", use_last_error=True)

            class RAWINPUTHEADER(ctypes.Structure):
                _fields_ = [("dwType", w.DWORD), ("dwSize", w.DWORD), ("hDevice", ctypes.c_void_p),
                            ("wParam", ctypes.c_size_t)]

            class _BTN(ctypes.Structure):
                _fields_ = [("usButtonFlags", w.WORD), ("usButtonData", w.WORD)]

            class _BU(ctypes.Union):
                _fields_ = [("ulButtons", w.DWORD), ("s", _BTN)]

            class RAWMOUSE(ctypes.Structure):
                _anonymous_ = ("u",)
                _fields_ = [("usFlags", w.WORD), ("u", _BU), ("ulRawButtons", w.DWORD), ("lLastX", w.LONG),
                            ("lLastY", w.LONG), ("ulExtraInformation", w.DWORD)]

            class RAWKEYBOARD(ctypes.Structure):
                # MakeCode and VKey are deliberately NOT named: this module never reads which key (privacy rule).
                _fields_ = [("_skip_a", w.WORD), ("Flags", w.WORD), ("_skip_b", ctypes.c_ubyte * 12)]

            class _DU(ctypes.Union):
                _fields_ = [("mouse", RAWMOUSE), ("keyboard", RAWKEYBOARD)]

            class RAWINPUT(ctypes.Structure):
                _fields_ = [("header", RAWINPUTHEADER), ("data", _DU)]

            class RAWINPUTDEVICE(ctypes.Structure):
                _fields_ = [("usUsagePage", w.USHORT), ("usUsage", w.USHORT), ("dwFlags", w.DWORD),
                            ("hwndTarget", ctypes.c_void_p)]

            u.CreateWindowExW.argtypes = [w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, ctypes.c_int, ctypes.c_int,
                                          ctypes.c_int, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p,
                                          ctypes.c_void_p, ctypes.c_void_p]
            u.CreateWindowExW.restype = ctypes.c_void_p
            u.DestroyWindow.argtypes = [ctypes.c_void_p]
            u.RegisterRawInputDevices.argtypes = [ctypes.POINTER(RAWINPUTDEVICE), w.UINT, w.UINT]
            u.RegisterRawInputDevices.restype = w.BOOL
            u.GetRawInputData.argtypes = [ctypes.c_void_p, w.UINT, ctypes.c_void_p, ctypes.POINTER(w.UINT), w.UINT]
            u.GetRawInputData.restype = w.UINT
            u.GetMessageW.argtypes = [ctypes.POINTER(w.MSG), ctypes.c_void_p, w.UINT, w.UINT]
            u.GetMessageW.restype = ctypes.c_int
            u.DispatchMessageW.argtypes = [ctypes.POINTER(w.MSG)]
            u.DispatchMessageW.restype = ctypes.c_ssize_t
            u.PostThreadMessageW.argtypes = [w.DWORD, w.UINT, ctypes.c_size_t, ctypes.c_ssize_t]
            u.PostThreadMessageW.restype = w.BOOL
            k.GetCurrentThreadId.restype = w.DWORD

            # A message-only window; the built-in STATIC class needs no window procedure of ours, because WM_INPUT is
            # read straight from this thread's message loop below.
            hwnd = u.CreateWindowExW(0, "STATIC", "lucy_hand_sense", 0, 0, 0, 0, 0, _HWND_MESSAGE, None, None, None)
            if not hwnd:
                raise OSError(f"CreateWindowExW {ctypes.get_last_error()}")
            devs = (RAWINPUTDEVICE * 2)(RAWINPUTDEVICE(1, 2, _RIDEV_INPUTSINK, hwnd),
                                        RAWINPUTDEVICE(1, 6, _RIDEV_INPUTSINK, hwnd))
            if not u.RegisterRawInputDevices(devs, 2, ctypes.sizeof(RAWINPUTDEVICE)):
                raise OSError(f"RegisterRawInputDevices {ctypes.get_last_error()}")
            registered = True
            self._tid = int(k.GetCurrentThreadId())
            self._post_quit = lambda tid: u.PostThreadMessageW(tid, _WM_QUIT, 0, 0)
            self._state = "up"
            self._up_at = self._clock()
        except Exception:  # noqa: BLE001
            _swallowed()
            self._state = "failed"
        finally:
            self._ready.set()
        if self._state != "up" or u is None:
            self._cleanup(u, hwnd, registered, None)
            return

        size_hdr = ctypes.sizeof(RAWINPUTHEADER)
        buf = RAWINPUT()
        msg = w.MSG()
        try:
            while True:
                r = u.GetMessageW(ctypes.byref(msg), None, 0, 0)
                if r <= 0:     # 0 = WM_QUIT, -1 = error
                    break
                if msg.message == _WM_INPUT:
                    try:
                        n = w.UINT(ctypes.sizeof(RAWINPUT))
                        if u.GetRawInputData(msg.lParam, _RID_INPUT, ctypes.byref(buf), ctypes.byref(n),
                                             size_hdr) not in (0xFFFFFFFF, 0):
                            self._on_raw(buf)
                    except Exception:  # noqa: BLE001 — one bad packet never ends the sense
                        self._errors += 1
                u.DispatchMessageW(ctypes.byref(msg))    # DefWindowProc frees the raw input handle
        except Exception:  # noqa: BLE001
            _swallowed()
        finally:
            self._cleanup(u, hwnd, registered, RAWINPUTDEVICE)
            self._state = "failed" if self._state == "up" else self._state

    def _cleanup(self, u, hwnd, registered, dev_type) -> None:
        try:
            if registered and dev_type is not None:
                devs = (dev_type * 2)(dev_type(1, 2, _RIDEV_REMOVE, None), dev_type(1, 6, _RIDEV_REMOVE, None))
                u.RegisterRawInputDevices(devs, 2, ctypes.sizeof(dev_type))
            if hwnd:
                u.DestroyWindow(hwnd)
        except Exception:  # noqa: BLE001
            _swallowed()

    def _on_raw(self, ri) -> None:
        injected = not ri.header.hDevice          # NULL device handle = SendInput (hers or another program's)
        typ = ri.header.dwType
        if typ == _RIM_TYPEKEYBOARD:
            if not (ri.data.keyboard.Flags & _RI_KEY_BREAK):    # key DOWN only (a held key repeats: still "his hand")
                self._feed("key", injected=injected)
        elif typ == _RIM_TYPEMOUSE:
            m = ri.data.mouse
            if m.usFlags & _MOUSE_MOVE_ABSOLUTE:      # absolute device (tablet / remote): travel from the last sample
                cur = (int(m.lLastX), int(m.lLastY))
                prev, self._prev_abs = self._prev_abs, cur
                travel = abs(cur[0] - prev[0]) + abs(cur[1] - prev[1]) if prev else 0
            else:
                travel = abs(int(m.lLastX)) + abs(int(m.lLastY))
            if travel:
                self._feed("move", travel, injected=injected)
            bf = int(m.u.s.usButtonFlags)
            for _ in range(bin(bf & _BTN_DOWN_MASK).count("1")):
                self._feed("button", injected=injected)
            if bf & _WHEEL_MASK:
                self._feed("wheel", injected=injected)


def _floor() -> int:
    return int(config.get("hands.drift_counts"))


# ---------------------------------------------------------------------- process-wide sense
SENSE = HandSense()


def ensure() -> bool:
    return SENSE.ensure()


def now() -> float:
    return SENSE.now()


def since(t0: float) -> Hands:
    return SENSE.since(t0)


def deliberate(h: Hands) -> bool:
    return SENSE.deliberate(h)


def fact_line(h: Hands) -> str:
    """Turkish runtime text for Lucy: which KINDS of input his hands made (never which key). "" when nothing."""
    if not h.available:
        return ""
    parts = []
    if h.keys:
        parts.append("tuşa bastı")
    if h.buttons:
        parts.append("fare tuşuna bastı")
    if h.wheel:
        parts.append("tekerleği çevirdi")
    if h.peak_travel >= _floor():
        parts.append("fareyi oynattı")
    if parts:
        return "Bu sırada Eray'ın eli: " + ", ".join(parts) + "."
    if h.travel:
        return "Bu sırada Eray'ın eli: fare yerinden hafifçe oynadı (dokunuş sayılmaz)."
    return ""


UNAVAILABLE_LINE = "El sensörü bu çağrıda yoktu; Eray'ın eli hakkında eski girdi tiki dışında bilgi yok."


atexit.register(lambda: SENSE.stop())
