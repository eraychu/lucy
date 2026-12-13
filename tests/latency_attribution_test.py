"""Latency attribution (slice `lat`, 2026-12-08): what the first audio was, and whose it was.

Live 2026-12-08, turn 26: its answer was superseded (never sounded); the next turn (tool lane) spoke its status line
"Bakıyorum."; the FIFO of waiting turns booked that sound on turn 26 (26 s), and tool-lane values mixed status lines with
answers. Measurement only: a status line belongs to the turn that speaks it and is labelled; a tool answer that sounds
after its status line gets its own `answer_audio_at_ms`; an answer that never sounded does not take the next sound.
"""
from __future__ import annotations

import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import latency as L  # noqa: E402

L.LOGS_DIR = Path(tempfile.mkdtemp(prefix="lucy_latattr_test_"))

FAILS: list[str] = []
N = 0


def check(name: str, cond: bool, detail: str = "") -> None:
    global N
    N += 1
    if not cond:
        FAILS.append(f"{name} {detail}".rstrip())
        print(f"[FAIL] {name} {detail}")


def rec(turn: int) -> dict:
    return next((r for r in L._RECENT if r.get("turn") == turn), {})


def fresh() -> None:
    L._reset_for_tests()


def test_chat_answer_kind() -> None:
    fresh()
    L.turn_start(at=time.monotonic(), src="voice")
    L.mark_once("stt_done")
    L.mark_once("first_sentence")
    L.finish(expect_audio=True)            # ask is done, the sound is still to come
    L.audio_started()
    r = rec(1)
    check("chat answer: first audio is booked and labelled 'answer'",
          r.get("first_audio_kind") == "answer" and "first_audio_at_ms" in r and "answer_audio_at_ms" not in r, str(r))

    fresh()
    L.turn_start(at=time.monotonic(), src="voice")
    L.mark_once("first_sentence")
    L.audio_started()                       # the sound starts while the turn still runs
    L.finish(expect_audio=True)
    check("running turn, sentence already given: 'answer'", rec(1).get("first_audio_kind") == "answer", str(rec(1)))

    fresh()
    L.turn_start(at=time.monotonic(), src="voice")
    L.audio_started()                       # before any sentence, no marker: not known what it was -> unlabelled, as before
    L.mark_once("first_sentence")
    L.finish(expect_audio=True)
    r = rec(1)
    check("a sound of unknown kind stays unlabelled and the record is written at once",
          "first_audio_kind" not in r and "first_audio_at_ms" in r, str(r))


def test_status_line_goes_to_its_own_turn() -> None:
    fresh()
    L.turn_start(at=time.monotonic(), src="voice")             # turn 1: chat, its answer never sounds (superseded)
    L.mark_once("stt_done")
    L.mark_once("first_sentence")
    L.finish(expect_audio=True)
    check("turn 1 waits for its sound", len(L._awaiting) == 1)
    L.turn_start(at=time.monotonic(), src="voice")             # turn 2: tool lane
    L.mark_once("stt_done")
    L.status_line()                                            # "Bakıyorum." is about to be spoken
    L.audio_started()
    r1, r2 = rec(1), rec(2)
    check("the status line did NOT take the superseded turn's slot", "first_audio_at_ms" not in r1, str(r1))
    check("the superseded turn is written with a note, not a 26 s first audio",
          r1.get("note") == "yerini yeni tur aldı", str(r1))
    check("the status line is on its own turn, labelled", L._marks.get("first_audio_at_ms") is not None
          and L._meta.get("first_audio_kind") == "status")
    L.mark_once("first_sentence")                              # the tool answer arrives
    L.finish(expect_audio=True)
    check("tool turn waits for the answer's own sound", len(L._awaiting) == 1 and L._awaiting[0].get("status_first"))
    L.audio_started()
    r2 = rec(2)
    check("the answer's sound lands in answer_audio_at_ms; first_audio stays the status line",
          r2.get("first_audio_kind") == "status" and "answer_audio_at_ms" in r2
          and r2["answer_audio_at_ms"] >= r2["first_audio_at_ms"], str(r2))
    check("nothing is left waiting", not L._awaiting)


def test_no_poisoning_of_the_next_turn() -> None:
    fresh()
    L.turn_start(at=time.monotonic(), src="voice")
    L.mark_once("first_sentence")
    L.status_line()
    L.audio_started()
    L.finish(expect_audio=True)            # tool answer expected after its status line
    check("tool turn is waiting for its answer sound", len(L._awaiting) == 1)
    L.turn_start(at=time.monotonic(), src="voice")             # Eray speaks again: that answer sound never came
    check("a status-first turn is closed when Eray speaks again, with a note",
          not L._awaiting and rec(1).get("note") == "cevap sesi gelmedi", str(rec(1)))
    L.mark_once("first_sentence")
    L.audio_started()
    L.finish(expect_audio=True)
    r2 = rec(2)
    check("the next turn's sound is its own", r2.get("first_audio_kind") == "answer" and "first_audio_at_ms" in r2, str(r2))
    check("the turn that never sounded has no first audio", "first_audio_at_ms" not in rec(1) or rec(1).get("note"))

    # an internal ask() (src='ask') must not close the status-first wait of the turn that just finished
    fresh()
    L.turn_start(at=time.monotonic(), src="voice")
    L.mark_once("first_sentence")
    L.status_line()
    L.audio_started()
    L.finish(expect_audio=True)
    L.turn_start(src="ask")
    check("an internal turn does not close it", len(L._awaiting) == 1)


def test_unchanged_paths() -> None:
    fresh()
    L.turn_start(at=time.monotonic(), src="voice")
    L.finish(expect_audio=False, note="sessiz tur")
    check("a silent turn is still written at once", rec(1).get("note") == "sessiz tur")

    fresh()
    L.turn_start(at=time.monotonic(), src="voice")
    L.mark_once("first_sentence")
    L.finish(expect_audio=True)
    L.audio_cut()
    check("a cut stream is still 'ses kesildi'", rec(1).get("note") == "ses kesildi", str(rec(1)))

    fresh()
    L.turn_start(at=time.monotonic(), src="voice")
    L.mark_once("first_sentence")
    L.status_line()
    L.mark_once("first_sentence")          # answer stamped: a status line that never sounded is no longer pending
    L.finish(expect_audio=True)
    L.audio_started()
    check("a status marker that never sounded does not label the answer", rec(1).get("first_audio_kind") == "answer",
          str(rec(1)))

    fresh()
    L.audio_started()                      # no turn at all: ignored, as before
    check("a sound with no turn is ignored", not L._RECENT)

    S = L.summary()
    check("summary still works", isinstance(S, dict))


def main() -> int:
    test_chat_answer_kind()
    test_status_line_goes_to_its_own_turn()
    test_no_poisoning_of_the_next_turn()
    test_unchanged_paths()
    if FAILS:
        print(f"LATENCY ATTRIBUTION TEST FAILED ({len(FAILS)} of {N})")
        return 1
    print(f"LATENCY ATTRIBUTION TEST GECTI ({N} kontrol)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
