"""Unified low-latency per-window & foreground screen capture (WGC -> DXGI -> mss fallback).

Design:
- Primary (per-window isolation, works on OpenGL/Vulkan/DirectX games like Minecraft + desktop windows):
  `windows-capture` (Rust/DX11 Windows Graphics Capture) via `window_hwnd`, `draw_border=False`,
  `start_free_threaded()`.
- Optional foreground monitor mode (captures child Win32 dropdown menus/tooltips too):
  `windows-capture` via `monitor_index` cropped to `DWMWA_EXTENDED_FRAME_BOUNDS` (or `dxcam` DXGI).
- Safe fallback: `mss` cropped to the window rect (always works in headless/test/virtual environments).
- Maintains a 4-slot ring buffer of `FramePacket`s (BGR uint8) so Loop 0 reads the newest frame in <0.1 ms
  with zero blocking and zero PIL/PNG churn on the hot path.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import sys
import threading
import time
from typing import Any, Callable

import numpy as np

from core.jarvis_log import swallowed as _swallowed
from core.spine.state import FramePacket

_WIN32 = sys.platform == "win32"
_RING_SLOTS = 4
_BLACK_MAX = 8


def ensure_dpi_aware() -> None:
    """Enable per-monitor-v2 DPI awareness once (safe no-op if already set)."""
    if not _WIN32:
        return
    try:
        # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except (AttributeError, OSError):
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except (AttributeError, OSError):
            _swallowed()


def window_rect(hwnd: int) -> tuple[int, int, int, int] | None:
    """Return DWM extended frame bounds (physical desktop pixels) for `hwnd`, or None."""
    if not _WIN32 or int(hwnd or 0) <= 0:
        return None
    ensure_dpi_aware()
    r = wintypes.RECT()
    try:
        # DWMWA_EXTENDED_FRAME_BOUNDS = 9
        ok = ctypes.windll.dwmapi.DwmGetWindowAttribute(
            wintypes.HWND(int(hwnd)), 9, ctypes.byref(r), ctypes.sizeof(r)
        ) == 0
        if not ok:
            ok = bool(ctypes.windll.user32.GetWindowRect(wintypes.HWND(int(hwnd)), ctypes.byref(r)))
        if not ok or r.right <= r.left or r.bottom <= r.top:
            return None
        return (int(r.left), int(r.top), int(r.right), int(r.bottom))
    except (AttributeError, OSError, ValueError, TypeError):
        _swallowed()
        return None


def is_black_frame(bgr: np.ndarray, threshold: int = _BLACK_MAX) -> bool:
    """Fast subsampled black-frame check (<0.05 ms)."""
    if bgr is None or bgr.size == 0:
        return True
    h, w = bgr.shape[:2]
    sy = max(1, h // 16)
    sx = max(1, w // 16)
    return int(bgr[::sy, ::sx].max()) <= threshold


def _bgra_to_bgr(buf: np.ndarray) -> np.ndarray:
    arr = np.asarray(buf)
    if arr.ndim == 3 and arr.shape[2] == 4:
        return np.ascontiguousarray(arr[:, :, :3])
    if arr.ndim == 3 and arr.shape[2] == 3:
        return np.ascontiguousarray(arr)
    raise ValueError(f"Unsupported frame shape: {arr.shape}")


class WindowStream:
    """Asynchronous low-latency frame stream for a single target window HWND (or synthetic source in tests)."""

    def __init__(
        self,
        hwnd: int,
        *,
        prefer: str = "wgc",
        include_popups: bool = False,
        target_fps: int = 60,
        cursor_capture: bool = False,
        synthetic_grab: Callable[[], FramePacket | None] | None = None,
    ) -> None:
        self.hwnd = int(hwnd)
        self.prefer = str(prefer or "wgc").lower()
        self.include_popups = bool(include_popups)
        self.target_fps = max(1, min(120, int(target_fps)))
        self.cursor_capture = bool(cursor_capture)
        self._synthetic_grab = synthetic_grab

        self._ring: list[FramePacket | None] = [None] * _RING_SLOTS
        self._idx = 0
        self._seq = 0
        self._latest: FramePacket | None = None
        self._lock = threading.Lock()
        self._ready = threading.Event()
        self._stop = threading.Event()
        self._closed = threading.Event()
        self._wgc_ctrl: Any = None
        self._thread: threading.Thread | None = None
        self.backend = "synthetic" if synthetic_grab is not None else "unstarted"
        self.last_error = ""

    @property
    def is_closed(self) -> bool:
        return self._closed.is_set()

    def _push(self, bgr: np.ndarray, rect: tuple[int, int, int, int], backend: str) -> FramePacket:
        with self._lock:
            self._seq += 1
            pkt = FramePacket(frame_id=self._seq, ts=time.monotonic(), bgr=bgr, rect=rect, backend=backend)
            self._ring[self._idx] = pkt
            self._idx = (self._idx + 1) % _RING_SLOTS
            self._latest = pkt
            self.backend = backend
        self._ready.set()
        return pkt

    def latest(self) -> FramePacket | None:
        """Non-blocking latest frame packet (or None before first frame)."""
        return self._latest

    def wait_frame(self, timeout: float = 1.0) -> FramePacket | None:
        if self._latest is not None:
            return self._latest
        self._ready.wait(max(0.0, float(timeout)))
        return self._latest

    def start(self) -> str:
        """Start streaming frames in the background. Returns the active backend name."""
        ensure_dpi_aware()
        self._stop.clear()
        self._closed.clear()
        if self._synthetic_grab is not None:
            self.backend = "synthetic"
            self._thread = threading.Thread(target=self._poll_synthetic, name="spine-cap-synth", daemon=True)
            self._thread.start()
            return self.backend

        if self.prefer == "wgc" and self._try_start_wgc():
            return self.backend

        # Fallback: threaded mss crop (works everywhere, captures popups too)
        self.backend = "mss"
        self._thread = threading.Thread(target=self._poll_mss, name="spine-cap-mss", daemon=True)
        self._thread.start()
        return self.backend

    def _try_start_wgc(self) -> bool:
        if not _WIN32 or self.hwnd <= 0:
            return False
        try:
            from windows_capture import WindowsCapture
        except ImportError:
            return False
        rect = window_rect(self.hwnd)
        if rect is None:
            return False

        min_ms = max(1, int(1000 // self.target_fps))
        kwargs: dict[str, Any] = {
            "cursor_capture": self.cursor_capture,
            "draw_border": False,
            "minimum_update_interval": min_ms,
        }
        mon_rect: tuple[int, int, int, int] | None = None
        if self.include_popups:
            try:
                from tools import vision
                mons = vision.get_monitors()
                from core.play.frame import monitor_for
                midx = monitor_for(rect, mons)
                if midx:
                    mon = next(m for m in mons if m["index"] == midx)
                    kwargs["monitor_index"] = midx
                    mon_rect = (mon["left"], mon["top"], mon["right"], mon["bottom"])
                else:
                    kwargs["window_hwnd"] = self.hwnd
            except (ImportError, OSError, RuntimeError, ValueError, StopIteration):
                kwargs["window_hwnd"] = self.hwnd
        else:
            kwargs["window_hwnd"] = self.hwnd

        try:
            cap = WindowsCapture(**kwargs)
        except (OSError, RuntimeError, ValueError, TypeError) as exc:
            self.last_error = f"wgc init: {exc}"
            return False

        backend_name = "wgc_mon" if mon_rect is not None else "wgc"

        @cap.event
        def on_frame_arrived(frame, capture_control):
            if self._stop.is_set():
                try:
                    capture_control.stop()
                except (OSError, RuntimeError):
                    _swallowed()
                return
            try:
                bgr = _bgra_to_bgr(frame.frame_buffer)
                cur_rect = window_rect(self.hwnd) or rect
                if mon_rect is not None:
                    ml, mt, mr, mb = mon_rect
                    bh, bw = bgr.shape[:2]
                    cl = max(0, min(bw, max(cur_rect[0], ml) - ml))
                    ct = max(0, min(bh, max(cur_rect[1], mt) - mt))
                    cr = max(0, min(bw, min(cur_rect[2], mr) - ml))
                    cb = max(0, min(bh, min(cur_rect[3], mb) - mt))
                    if cr <= cl or cb <= ct:
                        return
                    bgr = np.ascontiguousarray(bgr[ct:cb, cl:cr])
                    cur_rect = (cl + ml, ct + mt, cr + ml, cb + mt)
                self._push(bgr, cur_rect, backend_name)
            except (OSError, RuntimeError, ValueError, TypeError) as exc:
                self.last_error = f"wgc frame: {exc}"

        @cap.event
        def on_closed():
            self._closed.set()

        try:
            self._wgc_ctrl = cap.start_free_threaded()
            self.backend = backend_name
            return True
        except (OSError, RuntimeError, ValueError) as exc:
            self.last_error = f"wgc start: {exc}"
            return False

    def _poll_synthetic(self) -> None:
        dt = 1.0 / self.target_fps
        while not self._stop.is_set():
            t0 = time.monotonic()
            try:
                pkt = self._synthetic_grab() if self._synthetic_grab else None
                if pkt is None:
                    self._closed.set()
                    break
                self._push(pkt.bgr, pkt.rect, pkt.backend or "synthetic")
            except (OSError, RuntimeError, ValueError, TypeError) as exc:
                self.last_error = str(exc)
            rem = dt - (time.monotonic() - t0)
            if rem > 0:
                self._stop.wait(rem)

    def _poll_mss(self) -> None:
        import mss

        dt = 1.0 / self.target_fps
        with mss.mss() as sct:
            while not self._stop.is_set():
                t0 = time.monotonic()
                rect = window_rect(self.hwnd)
                if rect is None:
                    self._closed.set()
                    break
                l, t, r, b = rect
                try:
                    raw = sct.grab({"left": l, "top": t, "width": max(1, r - l), "height": max(1, b - t)})
                    arr = np.asarray(raw)
                    bgr = np.ascontiguousarray(arr[:, :, :3])
                    self._push(bgr, rect, "mss")
                except (OSError, RuntimeError, ValueError) as exc:
                    self.last_error = f"mss: {exc}"
                rem = dt - (time.monotonic() - t0)
                if rem > 0:
                    self._stop.wait(rem)

    def stop(self) -> None:
        self._stop.set()
        ctrl, self._wgc_ctrl = self._wgc_ctrl, None
        if ctrl is not None:
            try:
                ctrl.stop()
            except (OSError, RuntimeError):
                _swallowed()
        th, self._thread = self._thread, None
        if th is not None and th.is_alive() and th is not threading.current_thread():
            th.join(timeout=1.5)


def grab_window_once(hwnd: int, *, timeout: float = 1.2) -> FramePacket | None:
    """One-shot low-latency WGC grab of a single window HWND (falls back to mss if WGC yields no frame in time)."""
    stream = WindowStream(hwnd, prefer="wgc", target_fps=60)
    stream.start()
    try:
        pkt = stream.wait_frame(timeout=timeout)
        if pkt is not None and not is_black_frame(pkt.bgr):
            return pkt
    finally:
        stream.stop()
    # Static windows may not emit a WGC dirty frame immediately -> instant mss fallback
    if not _WIN32:
        return None
    rect = window_rect(hwnd)
    if rect is None:
        return None
    try:
        import mss
        l, t, r, b = rect
        with mss.mss() as sct:
            raw = sct.grab({"left": l, "top": t, "width": max(1, r - l), "height": max(1, b - t)})
            bgr = np.ascontiguousarray(np.asarray(raw)[:, :, :3])
        return FramePacket(frame_id=1, ts=time.monotonic(), bgr=bgr, rect=rect, backend="mss")
    except (ImportError, OSError, RuntimeError, ValueError):
        _swallowed()
        return None
