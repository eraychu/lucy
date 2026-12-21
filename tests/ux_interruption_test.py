"""Regression tests for interruption checks in live status, telemetry and voice draft."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import live_voice
from core.turn import answer_stream, look_ahead, telemetry, voice_draft


class LiveVoicePausedTest(unittest.TestCase):
    def test_paused_claim_cannot_cancel_a_job(self):
        with patch.object(live_voice, "_call", return_value="İptal ettim.") as call, \
                patch.object(live_voice, "hands_now", return_value={}):
            line = live_voice.status_reply("Ne oldu?", "Okuyorum", anlam_box={"paused": True}, commit=False)
        self.assertIn("duraklatıldı", line)
        self.assertNotIn("Şu an yaptığın", call.call_args.args[1])

    def test_click_requires_evidence(self):
        from core.turn.claim_check import ToolLaneClaims
        for answer in ("Tıklıyorum.", "Tıkladım.", "Tıklandı.", "Düğmeye basıyorum.", "Tuşuna bastım.", "Basıyorum."):
            review = ToolLaneClaims().review(answer, acted=False, can_use_tools=True, uncertain=True)
            self.assertIsNotNone(review.message, answer)
            self.assertTrue(review.close_tools)
        for answer in ("Tıklamadım.", "Düğmeye basamıyorum.", "Üstüne basıyorum derken?"):
            self.assertIsNone(ToolLaneClaims().review(answer, acted=False, can_use_tools=True).message)

    def test_paused_fallback_when_call_is_empty(self):
        with patch.object(live_voice, "_call", return_value=""), \
                patch.object(live_voice, "hands_now", return_value={}):
            line = live_voice.status_reply(
                "...", "", anlam_box={"paused": True}, commit=False
            )
        self.assertEqual(line, "İşlem duraklatıldı. Devam komutunu bekliyorum.")


class AttemptScopeTest(unittest.TestCase):
    def test_unverified_effect_keeps_ok_outcome(self):
        events = []

        def fake_emit(stage, **fields):
            events.append((stage, fields))
            return True

        with patch.object(telemetry, "emit", side_effect=fake_emit):
            with telemetry.attempt_scope():
                telemetry.count("effect_unverified")

        finishes = [fields for stage, fields in events if stage == "attempt_finish"]
        self.assertEqual(len(finishes), 1)
        self.assertEqual(finishes[0].get("effect_status"), "unverified")
        self.assertEqual(finishes[0].get("outcome"), "ok")


class VoiceDraftInterruptionTest(unittest.TestCase):
    def test_partial_response_is_dropped_when_obsolete(self):
        brain = SimpleNamespace(client=object(), tool_definitions=[])
        hands = SimpleNamespace(
            rewrite=lambda sent: None,
            tools=lambda defs: defs,
            close=lambda: None,
        )
        gate = SimpleNamespace(
            tripped=True, escalate=True, cancelled=False, plan=object()
        )
        partial = SimpleNamespace(
            choices=[SimpleNamespace(
                message=SimpleNamespace(content="Yarım cevap", tool_calls=[])
            )]
        )
        seen = {}

        def fake_create(client, request, sink, cancel_event, stop=None):
            sink("Yarım cevap")
            seen["stop"] = stop
            seen["stop_result"] = stop()
            return partial, ["Yarım cevap"]

        with patch("core.hands.computer_tool.start_turn", return_value=hands), \
                patch.object(answer_stream, "create", side_effect=fake_create), \
                patch.object(look_ahead, "enabled", return_value=True), \
                patch.object(look_ahead, "wanted", return_value=True):
            result = voice_draft.stream(
                brain, [{"role": "user", "content": "..."}], gate, cancel_event=None
            )
            self.assertTrue(seen["stop"]())

        self.assertTrue(seen["stop_result"])
        self.assertEqual(result, ("", None))


if __name__ == "__main__":
    unittest.main()
