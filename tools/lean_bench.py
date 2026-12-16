"""Time supplied adimlar in an otherwise unopened Windows Calculator, without a model.

Run `python -m tools.lean_bench --run` outside a game. This measures Lean.run on a pinned
window (fresh reads, parsing, one UIA batch and verification). App startup, window
selection, speech, planning, the brain's policy and the independent UIA check are outside
the timer. A local allowlist replaces the brain and accepts only the expected Calculator
button tokens. No keyboard, pointer, clipboard, foreground delivery or model fallback.
"""
from __future__ import annotations

import argparse
import ctypes
import json
import os
import re
import tempfile
import time
from contextlib import contextmanager
from unittest.mock import patch

AUMID = "Microsoft.WindowsCalculator_8wekyb3d8bbwe!App"
CASES = ((37, 12), (256, 256), (7, 3))


def _plan(a, b):
    keys = [*(f"num{x}" for x in str(a)), "multiply", *(f"num{x}" for x in str(b)), "equal"]
    steps = [f'click Button "{key}"' for key in keys] + [f'check "CalculatorResults" ~ {a * b}']
    return "\n".join(steps), [key + "Button" for key in keys]


def _check_desktop():
    state = ctypes.c_int()
    if ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(state)) or state.value in (1, 3, 4, 7):
        raise RuntimeError("Desktop unavailable, fullscreen or presentation active")


def _pid(hwnd):
    owner = ctypes.c_ulong()
    ctypes.windll.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
    return owner.value


def _owned(w):
    # Some Windows builds host Calculator's CoreWindow inside an ApplicationFrameHost top-level window.
    hwnd = w["window_id"]
    child = ctypes.windll.user32.FindWindowExW(hwnd, 0, "Windows.UI.Core.CoreWindow", None)
    return _pid(hwnd) == w["pid"] and w["calc_pid"] in (w["pid"], _pid(child))


def _calc_pids():
    import psutil

    return [p.pid for p in psutil.process_iter(["name"])
            if (p.info["name"] or "").lower() in ("calculatorapp.exe", "calculator.exe", "calc.exe")]


@contextmanager
def _calculator(drv):
    _check_desktop()
    if _calc_pids():
        raise RuntimeError("Calculator already running, left untouched")
    launch = drv.call("launch_app", {"aumid": AUMID})
    if launch.is_error:
        raise RuntimeError(f"Calculator launch failed: {launch.text[:150]}")
    until = time.monotonic() + 6
    while time.monotonic() < until:
        pids = _calc_pids()
        if len(pids) == 1:
            listing = drv.call("list_windows", {"on_screen_only": True})
            wins = [dict(w, calc_pid=pids[0]) for w in listing.data.get("windows", [])
                    if w.get("title") in ("Hesap Makinesi", "Calculator") and not w.get("minimized")]
            ours = [w for w in wins if _owned(w)]
            if len(ours) == 1:
                break
        time.sleep(0.1)
    else:
        raise RuntimeError(f"Expected a fresh Calculator window, no actions sent (pid={launch.data.get('pid')})")
    w = ours[0]
    hwnd = w["window_id"]
    try:
        yield w
    finally:
        if _owned(w):
            ctypes.windll.user32.PostMessageW(hwnd, 0x0010, 0, 0)  # WM_CLOSE, never terminate a process


def _display(hwnd):
    import uiautomation as auto

    result = auto.ControlFromHandle(hwnd).Control(AutomationId="CalculatorResults")
    if not result.Exists(3, 0.1):
        raise RuntimeError("Calculator display unavailable")
    number = re.fullmatch(r"[^\d+\-−]*?(\d+(?:[.,\s]\d{3})*)\s*", result.Name)
    return re.sub(r"\D", "", number[1]) if number else ""


def _no_model(**kwargs):
    raise RuntimeError("This benchmark cannot fall back to a model")


class _CalculatorTurn:
    env = brain = None
    model = "offline"
    batches = 0

    def __init__(self, w, ids):
        self.window, self.ids = w, ids

    def _cancelled(self):
        return not _owned(self.window)

    def run(self, name, call, *_):
        from core.hands import cua_input, cua_run

        _check_desktop()
        args = call["args"]
        if (self.batches or self._cancelled() or name != "cua" or call["tool"] != "run_steps"
                or any(args.get(k) != self.window[k] for k in ("pid", "window_id"))
                or cua_input.wants_foreground("run_steps", args)):
            raise RuntimeError("Unexpected delivery or target")
        allowed = [{"tool": "click", "args": {"element_token": f"{self.job.snap}:{n}"}}
                   for key in self.ids for n, row in self.job.first.items() if row["id"] == key]
        if len(allowed) != len(self.ids) or args["steps"] != allowed:
            raise RuntimeError("Unexpected Calculator button tokens")
        self.batches += 1
        return cua_run.execute(call)


def _trial(w, a, b):
    from core.hands import executor, lean

    steps, ids = _plan(a, b)
    turn = _CalculatorTurn(w, ids)
    turn.job = lean.Lean(executor.Executor(turn, create=_no_model))
    started = time.perf_counter()
    report = turn.job.run(f"{a} × {b}", w["title"], None, "", None, steps=steps)
    elapsed = time.perf_counter() - started
    if turn._cancelled():
        raise RuntimeError("Calculator window changed")
    actual = _display(w["window_id"])
    if (not str(report).startswith("[ekranda_yap] Yapıldı, doğrulandı")
            or actual != str(a * b) or turn.batches != 1):
        raise RuntimeError(f"{a} × {b} failed verification (batches={turn.batches}, notes={turn.job.notes[:2]})")
    print(json.dumps({"expression": f"{a} * {b}", "readback": actual, "lean_ms": round(elapsed * 1000, 1),
                      "batches": turn.batches, "clicks": len(ids), "model_calls": 0}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="store_true", help="Run on a fresh Windows Calculator")
    if not parser.parse_args().run:
        parser.print_help()
        return
    with tempfile.TemporaryDirectory(prefix="lucy_lean_bench_") as root:
        os.environ.update(JARVIS_DATA_ROOT=root, JARVIS_LOG_DIR=root, LUCY_DEV_PAID="0")
        from types import SimpleNamespace

        from core.hands import computer_tool, cua, lean

        lean._GALLERIES = {}
        drv = cua.get()
        try:
            if not cua.available():
                raise RuntimeError("Cua Driver unavailable")
            with _calculator(drv) as w, patch.object(lean, "pick_window", return_value=w):
                if _display(w["window_id"]) != "0":
                    raise RuntimeError("Expected a clean calculator")
                start = time.perf_counter()
                names = computer_tool._control_names(SimpleNamespace(hwnd=w["window_id"], title=w["title"]))
                print(json.dumps({"action_labels": names.count('Button "'),
                                  "hint_ms": round((time.perf_counter() - start) * 1000, 1)}))
                for case in CASES:
                    _trial(w, *case)
        finally:
            drv.close()


if __name__ == "__main__":
    main()
