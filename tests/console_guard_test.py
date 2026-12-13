"""Console guard (core/console_guard.py, first-minute S2): closing her console window ends her through her own path.

Pins: console close / logoff / shutdown (2 / 5 / 6) write the quit marker and the run record's end reason FIRST, run
`lifecycle.shutdown` once, and return True; Ctrl+C / Ctrl+Break (0 / 1) return False and write nothing (Python's SIGINT
path keeps its one-press-copies rule); a second close event is a no-op; the registered ctypes callback reaches the same
handler; with no console the install is a no-op. No real console handler, no real shutdown, no process is touched:
`lifecycle.shutdown` is a fake and `kernel32` is a recorder.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
import traceback
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="console_guard_test_"))
os.environ["JARVIS_LOG_DIR"] = str(TMP / "logs")
import config.settings  # noqa: E402,F401  (.env loads first; env below is written after it)

os.environ["JARVIS_SELF_RUNS_FILE"] = str(TMP / "runs.json")

from core import console_guard as cg  # noqa: E402
from core import lifecycle, self_knowledge as SK  # noqa: E402

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def _marker():
    p = TMP / "logs" / "last_quit.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def _runs():
    return json.loads(SK._path().read_text(encoding="utf-8"))["kosular"]


class Fake:
    """Replaces `lifecycle.shutdown`: records the call and what was already on disk when it ran."""

    def __init__(self):
        self.calls, self.seen = [], []

    def __call__(self, timeout=3.0):
        self.calls.append(timeout)
        self.seen.append((_marker(), _runs()[-1].get("nasil")))
        return []


def fresh():
    cg._reset_for_tests()
    SK.reset_for_tests()
    for p in ((TMP / "logs" / "last_quit.json"), SK._path()):
        if p.exists():
            p.unlink()
    SK.open_run(now=time.time())
    SK.phase("pencere")


def test_close_events_end_her_through_her_own_path():
    for ev, key, why in ((2, "konsol_kapatildi", "konsol kapatıldı"), (5, "oturum_kapandi", "oturum kapandı"),
                         (6, "windows_kapaniyor", "Windows kapanıyor")):
        fresh()
        fake = Fake()
        with patch.object(lifecycle, "shutdown", fake), patch("core.data_paths.real_data", lambda: True):
            check(cg.handle(ev) is True, f"event {ev} is handled")
        check(fake.calls == [cg.SHUTDOWN_SEC], f"event {ev}: the hooks run once, bounded: {fake.calls}")
        m, nasil = fake.seen[0]
        check(m is not None and m["reason"] == why, f"event {ev}: the quit marker was on disk BEFORE the hooks ran: {m}")
        check(nasil == key, f"event {ev}: the end reason was on disk BEFORE the hooks ran: {nasil}")
        last = _runs()[-1]
        check(last["nasil"] == key and last.get("bitis"), f"event {ev}: the run record ends with its reason: {last}")


def test_the_clean_end_hook_keeps_the_reason():
    fresh()
    with patch.object(lifecycle, "shutdown", lambda timeout=3.0: SK.end()), patch("core.data_paths.real_data", lambda: True):
        cg.handle(2)
    check(_runs()[-1]["nasil"] == "konsol_kapatildi", "self_knowledge.end (a shutdown hook) must not overwrite it")
    SK.reset_for_tests()
    SK.open_run(now=time.time() + 5)
    with patch.object(SK, "audio_output", lambda now=None: None):
        txt = "\n".join(SK.facts())
    check("konsol penceresi kapatılarak" in txt, f"the next run reads it: {txt}")


def test_ctrl_c_and_break_are_left_alone():
    fresh()
    fake = Fake()
    with patch.object(lifecycle, "shutdown", fake), patch("core.data_paths.real_data", lambda: True):
        check(cg.handle(0) is False and cg.handle(1) is False, "Ctrl+C / Ctrl+Break: not handled (Python's SIGINT path)")
        check(cg.handle(99) is False, "an unknown event is not handled")
    check(not fake.calls and _marker() is None, "nothing written, nothing shut down")
    check("nasil" not in _runs()[-1] and not _runs()[-1].get("bitis"), "the run record is untouched")


def test_a_second_close_event_is_a_noop():
    fresh()
    fake = Fake()
    with patch.object(lifecycle, "shutdown", fake), patch("core.data_paths.real_data", lambda: True):
        cg.handle(2)
        check(cg.handle(2) is True, "still reported as handled")
    check(len(fake.calls) == 1, "the hooks run once")


def test_no_marker_outside_lucys_own_process():
    fresh()
    fake = Fake()
    with patch.object(lifecycle, "shutdown", fake), patch("core.data_paths.real_data", lambda: False):
        cg.handle(2)
    check(_marker() is None, "a tool / test process leaves no marker in the logs (same rule as request_quit)")
    check(len(fake.calls) == 1, "the hooks still run")


def test_a_failing_marker_never_blocks_the_shutdown():
    fresh()
    fake = Fake()
    from tools import launch_guard

    def boom(*a, **k):
        raise OSError("disk")

    with patch.object(lifecycle, "shutdown", fake), patch("core.data_paths.real_data", lambda: True), \
            patch.object(launch_guard, "write_quit_marker", boom), patch.object(SK, "end_reason", boom):
        check(cg.handle(2) is True, "handled anyway")
    check(len(fake.calls) == 1, "the hooks ran although the marker and the reason failed")


class Kernel32:
    """A recorder in place of kernel32: a console exists (or not) and the registered callback is kept."""

    def __init__(self, console=True, accept=True):
        self.console, self.accept, self.cb, self.added = console, accept, None, None

    def GetConsoleWindow(self):  # noqa: N802
        return 1234 if self.console else 0

    def SetConsoleCtrlHandler(self, cb, add):  # noqa: N802
        self.cb, self.added = cb, add
        return self.accept


def test_install_registers_one_callback_that_reaches_the_handler():
    if sys.platform != "win32":
        return
    cg._reset_for_tests()
    k = Kernel32()
    check(cg.install(kernel32=k) is True and k.added is True, "installed")
    check(k.cb in cg._KEEP, "a module-level reference keeps the ctypes callback alive")
    fresh()
    fake = Fake()
    with patch.object(lifecycle, "shutdown", fake), patch("core.data_paths.real_data", lambda: True):
        check(bool(k.cb(0)) is False, "through the registered callback: Ctrl+C is not handled")
        check(bool(k.cb(2)) is True, "through the registered callback: a close is handled")
    check(len(fake.calls) == 1, "the callback ran the same handler")
    cg._reset_for_tests()
    check(cg.install(kernel32=Kernel32(console=False)) is False, "no console (pythonw, a test): a no-op")
    check(not cg._KEEP, "nothing registered without a console")
    check(cg.install(kernel32=Kernel32(accept=False)) is False and not cg._KEEP, "a refused registration is not kept")
    with patch.object(sys, "platform", "linux"):
        check(cg.install(kernel32=Kernel32()) is False, "off Windows: a no-op")


def test_quick_edit_stays_off_by_default():
    check(cg.QUICK_EDIT_OFF is False, "mouse-copy from her console is kept unless Eray asks otherwise")


def main() -> int:
    failed = []
    for name, fn in sorted((k, v) for k, v in globals().items() if k.startswith("test_") and callable(v)):
        try:
            fn()
            print(f"  ok  {name}")
        except Exception as exc:  # noqa: BLE001
            traceback.print_exc()
            print(f"  FAIL {name}: {type(exc).__name__}: {exc}")
            failed.append(name)
    import shutil

    shutil.rmtree(TMP, ignore_errors=True)
    if failed:
        print(f"CONSOLE GUARD TEST FAILED: {', '.join(failed)} ({PASS} checks passed)")
        return 1
    print(f"CONSOLE GUARD TEST PASSED ({PASS} checks)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
