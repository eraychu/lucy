"""Capture-cost probe for the instant spectator sense (perception/fast_sense): grab milliseconds per method.

Measures, for each method (`dxgi` desktop duplication via dxcam, `gdi` StretchBlt, `mss` strided), how long ONE tiny
grab (96x54) of the foreground window's monitor takes at the sampler's pace, plus the feature step, and prints only
numbers (JSON lines). It decides which method `seyirci.grab_method` should be (the cheaper one) and whether 8 Hz fits
the `seyirci.grab_ms_max` budget. `dxgi` answers "no new frame" while the screen is static: `new_frames` / `no_frame`
count those, and the milliseconds are those of the grabs that DID return a frame (what the sampler's throttle sees).

NEVER RUN IT WHILE A GAME IS RUNNING: a capture loop must not compete with a match (Eray plays VALORANT). The probe
refuses when a kernel-anti-cheat-guarded game is running or the foreground window looks like a game, unless `--force`.
It sends no input and opens no handle to any other process; it only reads the desktop picture like Omni does.

    python tools/fast_sense_probe.py                 # 90 s total: 30 s per method at 8 Hz (dxgi, gdi, mss)
    python tools/fast_sense_probe.py --seconds 20 --hz 8 --methods dxgi,gdi
    python tools/fast_sense_probe.py --primary       # measure the primary monitor, not the foreground window's
    python tools/fast_sense_probe.py --game-check    # only say whether it would refuse (no capture at all)
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def game_reason() -> str:
    """"" when no game seems to run, else why the probe refuses."""
    try:
        from perception import anticheat

        name = anticheat.protected_game(fresh=True)
        if name:
            return f"korumali oyun acik: {name}"
    except Exception as exc:  # noqa: BLE001 — unreadable = refuse (safe side)
        return f"oyun denetimi okunamadi: {type(exc).__name__}"
    try:
        from core.mind import initiative
        from tools.window_state import foreground_title

        title = foreground_title() or ""
        if initiative.GAME_RE.search(title):
            return f"on plan bir oyuna benziyor: {title[:40]}"
    except Exception as exc:  # noqa: BLE001
        return f"on plan okunamadi: {type(exc).__name__}"
    return ""


def pct(xs: list, q: float) -> float:
    xs = sorted(xs)
    return round(xs[min(len(xs) - 1, int(q * len(xs)))], 3) if xs else 0.0


def run_method(method: str, seconds: float, hz: float, primary: bool = False) -> dict:
    from perception import fast_sense as FS

    rect = (FS._real_primary() if primary else None) or FS._real_rect()
    grab = {"dxgi": FS.grab_dxgi, "gdi": FS.grab_gdi}.get(method, FS.grab_mss)
    ms, feat_ms, fail, black, no_frame = [], [], 0, 0, 0
    cpu0, t_end, period = time.process_time(), time.perf_counter() + seconds, 1.0 / hz
    n = 0
    while time.perf_counter() < t_end:
        t0 = time.perf_counter()
        failed = False
        try:
            arr = grab(rect, FS.SAMPLE_W, FS.SAMPLE_H)
        except Exception:  # noqa: BLE001 — a failing method is a result
            arr, failed = None, True
        t1 = time.perf_counter()
        if arr is None and method == "dxgi" and not failed:
            no_frame += 1                      # DXGI: nothing changed since the last grab
        elif arr is None:
            fail += 1
        else:
            ms.append((t1 - t0) * 1000.0)
            f = FS.features(arr)
            feat_ms.append((time.perf_counter() - t1) * 1000.0)
            black += 1 if f.black else 0
        n += 1
        time.sleep(max(0.0, period - (time.perf_counter() - t0)))
    cpu = time.process_time() - cpu0
    if method == "dxgi":
        FS.release_dxgi()
    return {"method": method, "hz": hz, "samples": n, "new_frames": len(ms), "no_frame": no_frame, "fail": fail,
            "black": black, "rect": list(rect) if rect else None,
            "grab_ms_p50": pct(ms, 0.5), "grab_ms_p90": pct(ms, 0.9), "grab_ms_p99": pct(ms, 0.99),
            "grab_ms_max": round(max(ms), 3) if ms else 0.0, "feature_ms_p50": pct(feat_ms, 0.5),
            "cpu_pct_of_one_core": round(100.0 * cpu / max(1e-9, seconds), 2)}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--seconds", type=float, default=90.0, help="total, split between the methods")
    ap.add_argument("--methods", default="dxgi,gdi,mss", help="comma list of dxgi, gdi, mss")
    ap.add_argument("--primary", action="store_true", help="the primary monitor instead of the foreground window's")
    ap.add_argument("--hz", type=float, default=8.0)
    ap.add_argument("--force", action="store_true", help="run although a game seems to run (do not)")
    ap.add_argument("--game-check", action="store_true", help="only print whether it would refuse")
    a = ap.parse_args()
    why = game_reason()
    if a.game_check:
        print(json.dumps({"refuse": bool(why), "neden": why}, ensure_ascii=False))
        return 0
    if why and not a.force:
        print(json.dumps({"refuse": True, "neden": why}, ensure_ascii=False))
        return 2
    methods = [m for m in (x.strip() for x in a.methods.split(",")) if m in ("dxgi", "gdi", "mss")]
    each = max(1.0, a.seconds / max(1, len(methods)))
    for method in methods:
        print(json.dumps(run_method(method, each, a.hz, a.primary)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
