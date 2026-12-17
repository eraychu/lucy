"""Offline contracts for matching speech, audio and independent outcomes to one voice turn."""
from __future__ import annotations

import struct
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import latency  # noqa: E402
from tools import voice_harness  # noqa: E402
from voice import fake_mic  # noqa: E402


class VoiceOutcomeTest(unittest.TestCase):
    def setUp(self) -> None:
        temp = self.enterContext(tempfile.TemporaryDirectory(prefix="lucy_voice_outcome_"))
        self.temp = Path(temp)
        self.enterContext(patch.dict("os.environ", {"JARVIS_LOG_DIR": temp}))
        self.enterContext(patch("core.system_log.system_log"))
        self.enterContext(patch.object(latency, "LOGS_DIR", self.temp))
        latency._reset_for_tests()
        self.addCleanup(latency._reset_for_tests)

    def test_fake_feed_matches_clip_and_marks_speech_before_tail(self) -> None:
        feed = fake_mic._Feed()
        frame = fake_mic.FRAME_SAMPLES
        clip = np.concatenate((np.full(frame, 0.3, dtype=np.float32), np.zeros(2 * frame, dtype=np.float32)))
        queued = feed.push(clip, "fixture", turn_id="voice-one")
        feed.next_frame()
        feed.next_frame()
        feed.next_frame()
        item = feed.snapshot()["history"][0]

        self.assertEqual(item["id"], queued["id"])
        self.assertEqual(item["turn_id"], "voice-one")
        self.assertEqual(item["speech_end_offset_sec"], frame / fake_mic.SAMPLE_RATE)
        self.assertIsNotNone(item["speech_end_mono"])
        self.assertLess(item["speech_end_mono"], item["end_mono"])

    def test_audio_and_verification_follow_the_explicit_turn(self) -> None:
        with patch.object(latency, "_now", return_value=11.0):
            latency.turn_start(at=10.0, src="voice", turn_id="voice-one")
            latency.audio_started(turn_id="voice-one", kind="status")
            latency.finish(expect_audio=True)
        with patch.object(latency, "_now", return_value=12.0):
            latency.turn_start(at=11.0, src="voice", turn_id="voice-two")
            latency.audio_started(turn_id="voice-two", kind="status")
        with patch.object(latency, "_now", return_value=13.0):
            latency.audio_started(turn_id="voice-one", kind="answer")
            self.assertFalse(latency.verified_outcome("voice-one", at=9.0))
            self.assertFalse(latency.verified_outcome("unknown-turn", at=13.5))
            self.assertTrue(latency.verified_outcome("voice-one", at=13.5))
            self.assertTrue(latency.verified_outcome("voice-one", at=14.0))

        first = latency.turn_snapshot("voice-one")
        second = latency.turn_snapshot("voice-two")
        self.assertEqual(first["first_audio_kind"], "status")
        self.assertEqual(first["first_audio_at_ms"], 1000)
        self.assertEqual(first["answer_audio_at_ms"], 3000)
        self.assertEqual(first["verified_outcome_at_ms"], 3500)
        self.assertEqual(len([row for row in latency._RECENT if row.get("voice_turn_id") == "voice-one"]), 1)
        self.assertEqual(second["first_audio_at_ms"], 1000)
        self.assertIsNone(second.get("answer_audio_at_ms"))
        self.assertIsNone(second.get("verified_outcome_at_ms"))

    def test_computer_mode_allows_its_own_input_but_retains_blockers(self) -> None:
        runner = voice_harness.Runner(computer_use=True)
        runner.t_start -= 10
        with patch.object(voice_harness, "blockers", return_value=[]), \
             patch.object(voice_harness, "idle_sec", return_value=0.0):
            runner.guard("computer fixture")
            legacy = voice_harness.Runner()
            legacy.t_start -= 10
            with self.assertRaises(voice_harness.Abort):
                legacy.guard("legacy fixture")
        with patch.object(voice_harness, "blockers", return_value=["game: fixture"]):
            with self.assertRaisesRegex(voice_harness.Abort, "game: fixture"):
                runner.guard("computer fixture")

    def test_offline_harness_reports_separate_audio_and_outcome(self) -> None:
        wav_path = self.temp / "fixture.wav"
        with wave.open(str(wav_path), "wb") as sample:
            sample.setparams((1, 2, fake_mic.SAMPLE_RATE, 0, "NONE", "not compressed"))
            voiced = struct.pack("<hh", 8000, -8000) * (fake_mic.SAMPLE_RATE // 5)
            sample.writeframes(voiced + b"\0\0" * (fake_mic.SAMPLE_RATE // 10))

        report = voice_harness.run_offline(wav_path)

        self.assertTrue(report["summary"])
        self.assertTrue(report["rows"])
        measured = next(row for row in report["rows"] if row.get("verified_outcome_at_ms") is not None)
        self.assertGreaterEqual(measured["first_audio_at_ms"], 0)
        self.assertGreaterEqual(measured["verified_outcome_at_ms"], measured["first_audio_at_ms"])

    def test_failed_check_and_empty_stt_never_record_an_outcome(self) -> None:
        clip = {"turn_id": "voice-one", "speech_end_mono": 10.0, "stt_done_mono": 10.25}
        state = {"history": [clip], "turn": {"first_audio_at_ms": 0}, "tools": ["write_file"]}
        verify = Mock(return_value=(False, "expected text missing"))
        record = Mock()
        with patch.object(voice_harness.time, "monotonic", side_effect=[11.0, 11.1, 12.0, 12.0]), \
             patch.object(voice_harness.time, "sleep"):
            failed = voice_harness.measure_outcome("notepad", clip, lambda _: state, verify, record, timeout=1.0)
        verify.assert_called_once_with(state)
        record.assert_not_called()
        self.assertTrue(failed["timed_out"])
        self.assertEqual(failed["check_detail"], "expected text missing")
        self.assertIsNone(failed.get("verified_outcome_at_ms"))
        self.assertEqual(voice_harness.outcome_summary([failed])["latency"]["first_audio"]["p50_ms"], 0)

        clip["stt_empty"] = True
        verify.reset_mock()
        empty = voice_harness.measure_outcome("notepad", clip, lambda _: state, verify, record, timeout=1.0)
        self.assertTrue(empty["empty_stt"])
        self.assertEqual(empty["stt_done_at_ms"], 250)
        self.assertFalse(empty["timed_out"])
        self.assertIsNone(empty.get("verified_outcome_at_ms"))
        verify.assert_not_called()
        record.assert_not_called()


class ProviderIsolationTest(unittest.TestCase):
    def test_missing_allowed_provider_blocks_both_call_paths(self) -> None:
        from core import llm_gateway

        mixed_chain = [("deploy", "allowed-model"), ("gemini", "blocked-model")]
        with patch.dict("os.environ", {"JARVIS_ALLOWED_PROVIDERS": " Deploy "}), \
             patch.multiple(llm_gateway, _offline_gate=Mock(), fuse_check=Mock(), budget_gate=Mock(),
                            build_chain=Mock(return_value=mixed_chain), _healthy_first=lambda chain: chain), \
             patch.object(llm_gateway, "has_keys", side_effect=lambda provider: provider == "gemini"), \
             patch.object(llm_gateway, "_pick") as pick:
            for stream in (False, True):
                with self.subTest(stream=stream), self.assertRaises(llm_gateway.ProviderIsolationError):
                    llm_gateway.create(model="fixture", messages=[], stream=stream)
            pick.assert_not_called()

    def test_provider_error_cannot_fall_back_to_a_blocked_route(self) -> None:
        from core import llm_gateway

        mixed_chain = [("deploy", "allowed-model"), ("gemini", "blocked-model")]
        provider_error = RuntimeError("isolated provider failed")
        create = Mock(side_effect=provider_error)
        slot = SimpleNamespace(client=SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create))))
        with patch.dict("os.environ", {"JARVIS_ALLOWED_PROVIDERS": "deploy"}), \
             patch.multiple(llm_gateway, _offline_gate=Mock(), fuse_check=Mock(), budget_gate=Mock(),
                            build_chain=Mock(return_value=mixed_chain), _healthy_first=lambda chain: chain,
                            _prepare=lambda _provider, _purpose, kwargs: kwargs, _record=Mock(),
                            _stream_timeout=lambda timeout: timeout, has_keys=Mock(return_value=True)), \
             patch.object(llm_gateway, "_pick", return_value=slot) as pick:
            with self.assertRaisesRegex(RuntimeError, "isolated provider failed"):
                llm_gateway.create(model="fixture", messages=[])
            pick.assert_called_once_with("deploy")
            pick.reset_mock()
            with self.assertRaisesRegex(RuntimeError, "isolated provider failed"):
                list(llm_gateway.create(model="fixture", messages=[], stream=True))
            pick.assert_called_once_with("deploy")


if __name__ == "__main__":
    unittest.main()
