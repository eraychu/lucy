"""Screen-side walk sampler: how often does Lucy's body WINDOW actually move on screen?

Independent of Lucy's own logs. Polls GetWindowRect of her frameless Qt window at ~1 kHz (timeBeginPeriod(1)),
records every position change and prints a JSON summary: moves/s while moving, inter-move interval percentiles,
interval histogram, px-step distribution, jitter. Purpose: confirm/deny Windows coarse-timer quantization (~15.6 ms)
in `body/locomotion.py::_gait_tick` (QTimer, WALK_TICK_MS=16).

Usage (run alongside a PERF slot; the sampler needs no Lucy code and never touches her data):
  1. Start the slot (in the background, it holds the suite lock):
       python C:/Users/Eraychu/Jarvis-wt/live/c5_slot.py --slot PERF --branch <b>
  2. While it runs, start the sampler in another shell (~5 min covers idle 60 s + cross + walk-stop):
       python tools/walk_sampler.py --secs 300 --out walk_samples.jsonl > walk_summary.json
     or only the scenario window (the slot report notes carry "window HH:MM:SS-HH:MM:SS" per scenario, e.g. cross):
       python tools/walk_sampler.py --secs 600 --window 14:03:10-14:03:40
  Window lookup: visible, layered, Qt-class top-level window of the process running run_jarvis3d.py (largest one);
  fallback any such Qt window; `--pid N` forces a process, `--title SUBSTR` matches the window title instead.
  Lucy's walk is a window MOVE, so run from a standalone shell; the sampler itself only reads the rect.
Output JSON keys: samples, moving_s, moves_per_s, interval_ms{p50,p95,p99,max,mean}, jitter_ms (stdev),
  hist_ms{<12,12-20,20-28,28-36,>36}, step_px_x{|dx|:count}, step_px_y{|dy|:count}.
"""
from __future__ import annotations

import argparse
import ctypes
import json
import math
import subprocess
import sys
import time
from collections import Counter
from ctypes import wintypes

GAP_MS = 100.0  # an interval longer than this ends a "moving" segment (pause), it is not walking cadence
BUCKETS = (("<12", 0.0, 12.0), ("12-20", 12.0, 20.0), ("20-28", 20.0, 28.0), ("28-36", 28.0, 36.0),
           (">36", 36.0, math.inf))


def _pct(sorted_vals: list[float], q: float) -> float:
    if not sorted_vals:
        return 0.0
    k = (len(sorted_vals) - 1) * q
    lo, hi = math.floor(k), math.ceil(k)
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (k - lo)


def summarize(samples: list[tuple[float, int, int]], gap_ms: float = GAP_MS) -> dict:
    """samples: [(t_ms, x, y)] each one a position CHANGE (first may be the initial position).
    Intervals are gaps between consecutive changes that are <= gap_ms (pauses are not cadence)."""
    ivals: list[float] = []
    sx: Counter = Counter()
    sy: Counter = Counter()
    for (t0, x0, y0), (t1, x1, y1) in zip(samples, samples[1:]):
        dt = t1 - t0
        if (x1, y1) == (x0, y0) or dt > gap_ms:
            continue
        ivals.append(dt)
        if x1 != x0:
            sx[abs(x1 - x0)] += 1
        if y1 != y0:
            sy[abs(y1 - y0)] += 1
    moving_ms = sum(ivals)
    s = sorted(ivals)
    n = len(s)
    mean = moving_ms / n if n else 0.0
    jitter = math.sqrt(sum((v - mean) ** 2 for v in s) / n) if n else 0.0
    hist = {name: sum(1 for v in s if lo <= v < hi) for name, lo, hi in BUCKETS}
    return {
        "samples": len(samples),
        "moves": n,
        "moving_s": round(moving_ms / 1000.0, 3),
        "moves_per_s": round(n / (moving_ms / 1000.0), 2) if moving_ms > 0 else 0.0,
        "interval_ms": {"p50": round(_pct(s, 0.5), 2), "p95": round(_pct(s, 0.95), 2),
                        "p99": round(_pct(s, 0.99), 2), "max": round(s[-1], 2) if s else 0.0,
                        "mean": round(mean, 2)},
        "jitter_ms": round(jitter, 2),
        "hist_ms": hist,
        "step_px_x": {str(k): v for k, v in sorted(sx.items())},
        "step_px_y": {str(k): v for k, v in sorted(sy.items())},
    }


# ---------------- Windows side (not covered by the unit test) ----------------
def _api():
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.GetWindowLongW.restype = ctypes.c_long
    return user32


def _lucy_pids() -> set[int]:
    cmd = ("Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*run_jarvis3d*' "
           "-and $_.Name -like 'python*' } | ForEach-Object { $_.ProcessId }")
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True, text=True,
                             timeout=20).stdout
    except (OSError, subprocess.SubprocessError):
        return set()
    return {int(x) for x in out.split() if x.isdigit()}


def find_window(user32, pid: int | None, title: str | None):
    """Visible layered Qt top-level windows; prefer the run_jarvis3d process (or --pid); largest wins."""
    wnd_proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    found = []

    def cb(hwnd, _):
        if not user32.IsWindowVisible(hwnd):
            return True
        cls = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, cls, 256)
        ttl = ctypes.create_unicode_buffer(256)
        user32.GetWindowTextW(hwnd, ttl, 256)
        if title:
            if title.lower() not in ttl.value.lower():
                return True
        else:
            if "Qt" not in cls.value or not user32.GetWindowLongW(hwnd, -20) & 0x00080000:  # WS_EX_LAYERED
                return True
        r = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(r))
        if r.right - r.left < 20 or r.bottom - r.top < 20:
            return True
        p = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(p))
        found.append((hwnd, p.value, (r.right - r.left) * (r.bottom - r.top)))
        return True

    user32.EnumWindows(wnd_proc(cb), 0)
    if not found:
        return None
    pids = {pid} if pid else (_lucy_pids() if not title else set())
    mine = [w for w in found if w[1] in pids]
    return max(mine or found, key=lambda w: w[2])[0]


def _parse_window(spec: str) -> tuple[float, float]:
    a, b = spec.split("-")
    today = time.strftime("%Y-%m-%d ")

    def ep(hms: str) -> float:
        return time.mktime(time.strptime(today + hms, "%Y-%m-%d %H:%M:%S"))
    return ep(a), ep(b)


def sample(hwnd, user32, secs: float, window: tuple[float, float] | None) -> list[tuple[float, int, int]]:
    out: list[tuple[float, int, int]] = []
    r = wintypes.RECT()
    last = None
    t_start = time.perf_counter()
    end_wall = (window[1] if window else None)
    while time.perf_counter() - t_start < secs:
        now = time.time()
        if end_wall and now > end_wall:
            break
        if window and now < window[0]:
            time.sleep(0.05)
            continue
        if not user32.GetWindowRect(hwnd, ctypes.byref(r)):
            break  # window gone
        pos = (r.left, r.top)
        if pos != last:
            out.append(((time.perf_counter() - t_start) * 1000.0, pos[0], pos[1]))
            last = pos
        time.sleep(0.0005)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--secs", type=float, default=60.0)
    ap.add_argument("--window", help="HH:MM:SS-HH:MM:SS local wall-clock range to record")
    ap.add_argument("--pid", type=int)
    ap.add_argument("--title")
    ap.add_argument("--out", help="dump raw samples (t_ms,x,y) as jsonl")
    ap.add_argument("--wait", type=float, default=30.0, help="seconds to wait for the window to appear")
    a = ap.parse_args()
    if sys.platform != "win32":
        print("walk_sampler needs Windows", file=sys.stderr)
        return 2
    user32 = _api()
    hwnd = None
    t0 = time.time()
    while hwnd is None and time.time() - t0 <= a.wait:
        hwnd = find_window(user32, a.pid, a.title)
        if hwnd is None:
            time.sleep(1.0)
    if hwnd is None:
        print("walk window not found", file=sys.stderr)
        return 3
    winmm = ctypes.WinDLL("winmm")
    winmm.timeBeginPeriod(1)
    try:
        samples = sample(hwnd, user32, a.secs, _parse_window(a.window) if a.window else None)
    finally:
        winmm.timeEndPeriod(1)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            for t, x, y in samples:
                f.write(json.dumps({"t_ms": round(t, 3), "x": x, "y": y}) + "\n")
    print(json.dumps(summarize(samples), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
