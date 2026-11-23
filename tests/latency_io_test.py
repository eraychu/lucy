"""Perf slice Track C: latency record I/O happens outside `_LOCK`; records are never lost or reordered; spans land
in the turn record (audio_started spans, anlam_wait)."""
from __future__ import annotations

import json
import sys
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import latency as L  # noqa: E402

L.LOGS_DIR = Path(tempfile.mkdtemp(prefix="lucy_latio_test_"))

RESULTS: list[str] = []
FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name} {detail}".rstrip()
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


def _lines() -> list[dict]:
    p = L.log_path()
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()] if p.exists() else []


def test_io_outside_lock() -> None:
    L._reset_for_tests()
    real = L._write_out
    gate = threading.Event()

    def slow(rec, path):
        gate.wait(2.0)   # a stalled disk
        real(rec, path)

    L.turn_start(at=time.monotonic(), src="voice")
    L.mark_once("stt_done")
    L.mark_once("first_sentence")
    with patch.object(L, "_write_out", slow):
        t = threading.Thread(target=L.finish, kwargs={"expect_audio": False}, daemon=True)
        t.start()
        time.sleep(0.2)   # finish() is now inside the slow write
        t0 = time.monotonic()
        L.turn_start(src="voice")      # needs _LOCK: must not wait for the stalled write
        L.mark_once("stt_done")
        L.annotate(model="x")
        waited = time.monotonic() - t0
        check("a stalled disk does not hold _LOCK (other threads proceed)", waited < 0.15, f"{waited:.3f}s")
        check("record is in RAM (summary) before the disk write ends", len(L._RECENT) == 1)
        gate.set()
        t.join(3)
    check("record written after the stall", len(_lines()) == 1, str(_lines()))


def test_no_loss_order() -> None:
    L._reset_for_tests()
    before = len(_lines())
    n = 30

    def one(i):
        L.turn_start(at=time.monotonic(), src=f"t{i}")
        L.mark_once("stt_done")
        L.finish(expect_audio=False)

    for i in range(n):
        one(i)
    rows = _lines()[before:]
    check("every record written", len(rows) == n, str(len(rows)))
    check("file order equals record order", [r["turn"] for r in rows] == sorted(r["turn"] for r in rows))
    # async audio_started: the record still reaches the file, spans included
    L._reset_for_tests()
    before = len(_lines())
    L.turn_start(at=time.monotonic(), src="a")
    L.mark_once("stt_done")
    L.finish(expect_audio=True)   # awaiting
    done = []

    def audio():
        L.audio_started(async_io=True, tts_synth=312.4, play_prep=7.2)
        done.append(1)

    th = threading.Thread(target=audio)
    th.start()
    th.join(3)
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline and len(_lines()) < before + 1:
        time.sleep(0.02)
    rows = _lines()[before:]
    check("async audio_started record reaches the file", len(rows) == 1, str(rows))
    r = rows[0] if rows else {}
    check("audio_started spans land in the turn record", r.get("tts_synth_ms") == 312 and r.get("play_prep_ms") == 7, str(r))
    check("first_audio mark present", "first_audio_at_ms" in r)


def test_spans_in_active_turn() -> None:
    L._reset_for_tests()
    L.turn_start(at=time.monotonic(), src="voice")
    with L.span("turn_plan"):
        time.sleep(0.02)
    L.record("anlam_wait", 12.4)
    L.audio_started(tts_synth=5.0)   # no awaiting item: goes to the active turn
    L.finish(expect_audio=True)
    rec = L._RECENT[-1] if L._RECENT else {}
    check("span + record + audio spans in one record",
          rec.get("turn_plan_ms", 0) >= 15 and rec.get("anlam_wait_ms") == 12 and rec.get("tts_synth_ms") == 5, str(rec))


def test_plan_turn_anlam_wait_span() -> None:
    from core.turn import plan_turn
    warm = {"ev": threading.Event(), "anlam": None}
    warm["ev"].set()
    plan_turn("merhaba", memory_fn=lambda m: "", anlam_box=warm)   # lazy imports out of the timed window
    L._reset_for_tests()
    L.turn_start(at=time.monotonic(), src="voice")
    box = {"ev": threading.Event(), "anlam": None}
    threading.Timer(0.12, box["ev"].set).start()
    plan_turn("merhaba", memory_fn=lambda m: "", anlam_box=box, anlam_wait=2.0)
    check("plan_turn records anlam_wait when it waited", L._marks.get("anlam_wait_ms", 0) >= 80, str(L._marks))


def main() -> int:
    test_io_outside_lock()
    test_no_loss_order()
    test_spans_in_active_turn()
    test_plan_turn_anlam_wait_span()
    print("\n".join(RESULTS))
    if FAILS:
        print(f"\n{len(FAILS)} TEST FAILED.")
        return 1
    print(f"\nLATENCY IO TEST PASSED ({len(RESULTS)}/{len(RESULTS)}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
