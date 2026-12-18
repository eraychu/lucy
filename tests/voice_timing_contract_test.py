"""Permanent contract for voice timing: duplicate audio callbacks stay idempotent per tagged turn and signed STT
offsets survive the latency record -> system log -> voice timeline path."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import latency  # noqa: E402
from tools import voice_timeline  # noqa: E402


class VoiceTimingContractTest(unittest.TestCase):
    def setUp(self) -> None:
        temp = self.enterContext(tempfile.TemporaryDirectory(prefix="lucy_voice_timing_"))
        self.temp = Path(temp)
        self.enterContext(patch.object(latency, "LOGS_DIR", self.temp))
        self.enterContext(patch("core.system_log.system_log"))
        latency._reset_for_tests()
        self.addCleanup(latency._reset_for_tests)

    def test_duplicate_answer_callback_is_ignored_per_turn(self) -> None:
        with patch.object(latency, "_now", return_value=10.0):
            latency.turn_start(at=10.0, src="voice", turn_id="dup-answer", observe_answer=True)
            lat_ctx = latency.audio_context("dup-answer")
            self.assertEqual(lat_ctx["kind"], "answer")
            latency.audio_failed(turn_id="dup-answer")
            latency.audio_started(context=lat_ctx, at=10.25, tts_synth=120.4, play_prep=8.2, text="first")
            latency.audio_started(context=lat_ctx, at=11.25, tts_synth=999.0, play_prep=999.0, text="second")
            latency.finish(expect_audio=False)

        rows = [r for r in latency._RECENT if r.get("voice_turn_id") == "dup-answer"]
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row["first_audio_at_ms"], 250)
        self.assertEqual(row["answer_audio_at_ms"], 250)
        self.assertEqual(row["first_audio_kind"], "answer")
        self.assertEqual(row["tts_synth_ms"], 120)
        self.assertEqual(row["play_prep_ms"], 8)
        self.assertNotIn("note", row)
        self.assertEqual(lat_ctx["audio_at_ms"], 250)
        self.assertEqual(latency.observed_answer("dup-answer"), "first")
        snap = latency.turn_snapshot("dup-answer")
        self.assertEqual(snap["first_audio_at_ms"], 250)
        self.assertEqual(snap["answer_audio_at_ms"], 250)
        self.assertEqual(snap["tts_synth_ms"], 120)

    def test_duplicate_status_callback_and_separate_turns(self) -> None:
        with patch.object(latency, "_now", return_value=20.0):
            latency.turn_start(at=20.0, src="voice", turn_id="dup-status")
            latency.status_line()
            status_ctx = latency.audio_context("dup-status")
            self.assertEqual(status_ctx["kind"], "status")
            latency.audio_started(context=status_ctx, at=20.3, tts_synth=80.4, play_prep=4.0)
            latency.audio_started(context=status_ctx, at=21.3, tts_synth=888.0, play_prep=888.0)
            latency.finish(expect_audio=False)
            latency.audio_started(context=status_ctx, at=22.3, tts_synth=777.0, play_prep=777.0)

            latency.turn_start(at=30.0, src="voice", turn_id="separate-turn")
            other_ctx = latency.audio_context("separate-turn")
            latency.audio_started(context=other_ctx, at=30.4, tts_synth=55.0, play_prep=3.0)
            latency.finish(expect_audio=False)

        status_rows = [r for r in latency._RECENT if r.get("voice_turn_id") == "dup-status"]
        self.assertEqual(len(status_rows), 1)
        status = status_rows[0]
        self.assertEqual(status["first_audio_kind"], "status")
        self.assertEqual(status["first_audio_at_ms"], 300)
        self.assertIsNone(status.get("answer_audio_at_ms"))
        self.assertEqual(status["tts_synth_ms"], 80)
        self.assertEqual(status["play_prep_ms"], 4)
        self.assertEqual(status_ctx["audio_at_ms"], 300)
        snap = latency.turn_snapshot("dup-status")
        self.assertEqual(snap["first_audio_at_ms"], 300)
        self.assertIsNone(snap.get("answer_audio_at_ms"))

        other_rows = [r for r in latency._RECENT if r.get("voice_turn_id") == "separate-turn"]
        self.assertEqual(len(other_rows), 1)
        self.assertNotEqual(other_rows[0]["turn"], status["turn"])
        self.assertEqual(other_rows[0]["first_audio_at_ms"], 400)
        self.assertEqual(other_rows[0]["answer_audio_at_ms"], 400)

    def test_signed_stt_offsets_survive_record_and_timeline(self) -> None:
        with patch.object(latency, "_now", return_value=40.0):
            latency.turn_start(at=40.0, src="voice", turn_id="signed-stt")
            latency.mark_once("stt_done")
            latency.record("stt_transcribe", 900.0)
            latency.record("stt_preview_start", -120.4)
            latency.record("stt_start", -80.6)
            latency.record("stt_end", -15.2)
            latency.finish(expect_audio=False)

        row = next(r for r in latency._RECENT if r.get("voice_turn_id") == "signed-stt")
        self.assertEqual(row["stt_preview_start_ms"], -120)
        self.assertEqual(row["stt_start_ms"], -81)
        self.assertEqual(row["stt_end_ms"], -15)

        messages: list[str] = []
        with patch("core.system_log.system_log", side_effect=lambda level, module, msg: messages.append(msg)):
            latency._write_out(row, self.temp / "latency.jsonl")
        self.assertEqual(len(messages), 1)
        self.assertTrue(messages[0].startswith("[voice] "))
        self.assertIn("stt_start_ms=-81", messages[0])
        self.assertIn("stt_end_ms=-15", messages[0])

        line = f"[2026-12-18 02:30:00] [INFO] [latency] {messages[0]}"
        start = voice_timeline.parse_bound("2026-12-18 02:29", False)
        end = voice_timeline.parse_bound("2026-12-18 02:31", True)
        diags = {s: voice_timeline.new_diag() for s in voice_timeline.SOURCES}
        diag = diags["system"]
        status, dt, event, data = voice_timeline.parse_system_line(line, start, end, diag)
        self.assertEqual(status, "ok")
        self.assertEqual(event, "latency_turn")
        self.assertEqual(data["marks"]["stt_preview_start_ms"], -120)
        self.assertEqual(data["marks"]["stt_start_ms"], -81)
        self.assertEqual(data["marks"]["stt_end_ms"], -15)
        self.assertEqual(diag["unknown_fields"], 0)

        ev = {"ts": voice_timeline.fmt_ts(dt), "source": "system", "line": 1,
              "event": event, "category": voice_timeline.category(event), "data": data, "_dt": dt}
        report = voice_timeline.build_report(
            start, end, [ev], diags, {s: "present" for s in voice_timeline.SOURCES})
        stt_marks = report["latency"]["stt_marks"]
        self.assertEqual(stt_marks["stt_preview_start_ms"],
                         {"n": 1, "min": -120, "p50": -120, "p95": -120, "max": -120})
        self.assertEqual(stt_marks["stt_start_ms"]["min"], -81)
        self.assertEqual(stt_marks["stt_end_ms"]["max"], -15)
        rendered = voice_timeline.render_human(report)
        self.assertIn("stt_start_ms: n=1 min=-81 p50=-81 p95=-81 max=-81", rendered)
        self.assertIn("stt_end_ms: n=1 min=-15 p50=-15 p95=-15 max=-15", rendered)
        self.assertNotIn("stt_start_ms=0", rendered)

    def test_latency_record_file_is_valid_jsonl(self) -> None:
        with patch.object(latency, "_now", return_value=50.0):
            latency.turn_start(at=50.0, src="voice", turn_id="file-row")
            latency.record("stt_start", -42.0)
            latency.finish(expect_audio=False)
        lines = latency.log_path().read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 1)
        parsed = json.loads(lines[0])
        self.assertEqual(parsed["stt_start_ms"], -42)


if __name__ == "__main__":
    unittest.main()
