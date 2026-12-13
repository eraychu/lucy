"""Console writer (core/console_out.py, first-minute S3 / R2a): a console that stops reading must not block her.

Pins: with a stream whose `write` blocks forever, `print()` through `_Tee`, a logger call and `system_log()` all return
in well under 100 ms and the line is in the log FILE; a full queue drops the OLDEST lines and counts them; when the
console reads again it gets one note with the count and then the newest lines in order; `drain` is bounded; a console
that raises is skipped. No real console is touched: the streams are fakes.
"""
from __future__ import annotations

import io
import os
import sys
import tempfile
import threading
import time
import traceback
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="console_echo_test_"))
os.environ["JARVIS_LOG_DIR"] = str(TMP / "logs")
import config.settings  # noqa: E402,F401  (.env loads first)

from core import console_out, system_log as SL  # noqa: E402

PASS = 0
FAST = 0.1   # seconds: a stuck console must cost a caller less than this


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


class StuckStream:
    """A console that stopped reading: `write` blocks until `release()`."""

    encoding = "utf-8"

    def __init__(self):
        self.gate = threading.Event()
        self.got: list[str] = []

    def write(self, text):
        self.gate.wait()
        self.got.append(text)
        return len(text)

    def flush(self):
        pass

    def release(self):
        self.gate.set()


def timed(fn, *a, **k):
    t = time.perf_counter()
    fn(*a, **k)
    return time.perf_counter() - t


def test_a_stuck_console_blocks_nobody():
    stuck = StuckStream()
    w = console_out.ConsoleWriter(max_lines=50)
    try:
        worst = max(timed(w.put, stuck, f"line {i}\n", True) for i in range(300))
        check(worst < FAST, f"300 puts into a stuck console: slowest {worst * 1000:.1f} ms")
        check(w.pending() <= 50, f"the queue is bounded: {w.pending()}")
        check(w.dropped_total >= 249, f"the oldest lines were dropped and counted: {w.dropped_total}")
        check(w.drain(0.2) is False, "drain is bounded and says the console is not reading")
    finally:
        stuck.release()
    check(w.drain(3.0) is True, "once the console reads, everything queued is written")
    text = "".join(stuck.got)
    check("[konsol:" in text and "satır atlandı" in text, f"one note says lines were skipped: {text[:120]!r}")
    check("line 299\n" in text and "line 298\n" in text, "the newest lines survive")
    check("line 5\n" not in text, "the oldest were the ones dropped")
    order = [int(x.split()[1]) for x in text.splitlines() if x.startswith("line ")]
    check(order == sorted(order), "the survivors stay in order")


def test_print_and_logger_return_fast_and_the_file_has_the_line():
    from core import jarvis_log

    stuck = StuckStream()
    w = console_out.ConsoleWriter(max_lines=100)
    logfile = TMP / "tee.log"
    import logging

    lg = logging.getLogger("jarvis.test.console_echo")
    lg.setLevel(logging.INFO)
    lg.propagate = False
    fh = logging.FileHandler(logfile, encoding="utf-8")
    lg.addHandler(fh)
    try:
        with patch.object(console_out, "DEFAULT", w):
            tee = jarvis_log._Tee(stuck, lg, logging.INFO)
            first = timed(tee.write, "birinci satır\n")   # starts the writer thread, which blocks inside stuck.write
            time.sleep(0.05)
            took = max(timed(tee.write, f"satır {i}\n") for i in range(20))
            took = max(took, timed(tee.flush), first)
        check(took < FAST, f"print through the tee: slowest {took * 1000:.1f} ms")
        fh.flush()
        txt = logfile.read_text(encoding="utf-8")
        check("birinci satır" in txt and "satır 19" in txt, f"every line is in the log file: {txt[:80]!r}")
    finally:
        stuck.release()
        lg.removeHandler(fh)
        fh.close()


def test_system_log_returns_fast_and_the_file_has_the_line():
    stuck = StuckStream()
    w = console_out.ConsoleWriter(max_lines=100)
    try:
        with patch.object(console_out, "DEFAULT", w), patch.object(sys, "__stdout__", stuck):
            first = timed(SL.system_log, "info", "echotest", "ilk satir")
            time.sleep(0.05)
            took = max(timed(SL.system_log, "warning", "echotest", f"satir {i}") for i in range(20))
            took = max(took, first)
        check(took < FAST, f"system_log with a stuck console: slowest {took * 1000:.1f} ms")
        txt = SL.SYSLOG_FILE.read_text(encoding="utf-8")
        check("[echotest] ilk satir" in txt and "[echotest] satir 19" in txt, "system.log has every line")
        check(any("satir 19" in x for x in SL.recent(5)), "the ring has the newest line")
    finally:
        stuck.release()


def test_a_normal_console_gets_everything_in_order():
    buf = io.StringIO()
    w = console_out.ConsoleWriter(max_lines=100)
    for i in range(30):
        w.put(buf, f"{i}\n")
    check(w.drain(2.0) is True and buf.getvalue() == "".join(f"{i}\n" for i in range(30)), "all lines, in order")
    check(w.dropped_total == 0, "nothing dropped when the console keeps up")


def test_a_console_that_raises_is_skipped():
    class Bad:
        def write(self, text):
            raise OSError("handle closed")

    buf = io.StringIO()
    w = console_out.ConsoleWriter()
    w.put(Bad(), "x\n")
    w.put(buf, "y\n")
    check(w.drain(2.0) is True and buf.getvalue() == "y\n", "the writer thread survives a failing console")


def test_an_unencodable_line_is_replaced_not_lost():
    raw = io.BytesIO()
    cp = io.TextIOWrapper(raw, encoding="cp1252", errors="strict", newline="")
    w = console_out.ConsoleWriter()
    w.put(cp, "Lucy ✨ çıktı\n", True)
    check(w.drain(2.0) is True, "drained")
    check(b"Lucy" in raw.getvalue() and b"\n" in raw.getvalue(), f"written with replacements: {raw.getvalue()!r}")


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
        print(f"CONSOLE ECHO TEST FAILED: {', '.join(failed)} ({PASS} checks passed)")
        return 1
    print(f"CONSOLE ECHO TEST PASSED ({PASS} checks)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
