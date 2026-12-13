"""Lucy's console window opens on the left monitor (Eray 2026-11-29: "panel ve Lucy sol monitörde açılsın").

The launcher (`jarvisModel.bat`, `title Lucy`) runs in a console that Windows puts wherever it likes. At start Lucy
finds that one window (classic console or Windows Terminal, title "Lucy") and moves it to the leftmost monitor's
work area, shrinking it only if it does not fit. Pure Win32 (physical pixels), no Qt; a failure is silent — the
console staying where it was is harmless.
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import sys

_CLASSES = ("CASCADIA_HOSTING_WINDOW_CLASS", "ConsoleWindowClass")
_TITLE = "Lucy"
_MARGIN = 20
SWP_NOZORDER, SWP_NOACTIVATE = 0x0004, 0x0010


class _MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", wt.RECT), ("rcWork", wt.RECT), ("dwFlags", wt.DWORD)]


def _work_areas(u) -> list[tuple[int, int, int, int]]:
    out: list[tuple[int, int, int, int]] = []
    proc = ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HMONITOR, wt.HDC, ctypes.POINTER(wt.RECT), wt.LPARAM)

    def cb(hmon, _hdc, _rc, _lp):
        mi = _MONITORINFO()
        mi.cbSize = ctypes.sizeof(_MONITORINFO)
        if u.GetMonitorInfoW(hmon, ctypes.byref(mi)):
            w = mi.rcWork
            out.append((w.left, w.top, w.right, w.bottom))
        return True

    u.EnumDisplayMonitors(None, None, proc(cb), 0)
    return out


def _console_windows(u) -> list[int]:
    found: list[int] = []
    proc = ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)

    def cb(hwnd, _lp):
        if u.IsWindowVisible(hwnd) and not u.IsIconic(hwnd):
            cls = ctypes.create_unicode_buffer(80)
            u.GetClassNameW(hwnd, cls, 80)
            if cls.value in _CLASSES:
                title = ctypes.create_unicode_buffer(120)
                u.GetWindowTextW(hwnd, title, 120)
                if title.value.strip() == _TITLE:
                    found.append(hwnd)
        return True

    u.EnumWindows(proc(cb), 0)
    return found


def target_rect(win: tuple[int, int, int, int], works: list[tuple[int, int, int, int]]) -> tuple[int, int, int, int] | None:
    """(x, y, w, h) for the window on the leftmost work area, or None when it is already there / nothing to do."""
    if len(works) < 2:
        return None
    left, top, right, bottom = min(works, key=lambda r: r[0])
    wl, wt_, wr, wb = win
    w = min(wr - wl, max(200, right - left - 2 * _MARGIN))
    h = min(wb - wt_, max(150, bottom - top - 2 * _MARGIN))
    x, y = left + _MARGIN, top + _MARGIN
    if (wl, wt_, wr - wl, wb - wt_) == (x, y, w, h) or (left <= wl and wr <= right and top <= wt_ and wb <= bottom):
        return None
    return x, y, w, h


def move_console_left() -> bool:
    """Move Lucy's console to the leftmost monitor. True when a window was moved."""
    if sys.platform != "win32":
        return False
    try:
        # Our own handle to user32: `ctypes.windll.user32` is shared process-wide and other modules set argtypes on
        # it (a different callback type for EnumWindows made this fail inside Lucy while it worked standalone).
        u = ctypes.WinDLL("user32")
        works = _work_areas(u)
        moved = False
        for hwnd in _console_windows(u):
            r = wt.RECT()
            if not u.GetWindowRect(hwnd, ctypes.byref(r)):
                continue
            t = target_rect((r.left, r.top, r.right, r.bottom), works)
            if t is None:
                continue
            moved = bool(u.SetWindowPos(hwnd, None, t[0], t[1], t[2], t[3], SWP_NOZORDER | SWP_NOACTIVATE)) or moved
        return moved
    except (OSError, AttributeError, ValueError, ctypes.ArgumentError):
        return False
