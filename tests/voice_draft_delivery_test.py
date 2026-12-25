"""Exercise the draft and the normal tool stream with a fake completion client."""

import sys
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.turn import answer_stream, lane, voice_draft  # noqa: E402


def chunk(text=None, *, finish=None, calls=None):
    delta = SimpleNamespace(content=text, tool_calls=calls)
    return SimpleNamespace(choices=[SimpleNamespace(delta=delta, finish_reason=finish)])


def tool_call(name):
    function = SimpleNamespace(name=name, arguments="{}")
    return SimpleNamespace(index=0, id="call-1", function=function)


def whole(text, *, finish="stop", calls=None):
    message = SimpleNamespace(content=text, tool_calls=calls)
    return SimpleNamespace(choices=[SimpleNamespace(finish_reason=finish, message=message)])


class Client:
    def __init__(self, streaming, retry=None):
        self.reqs = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))
        self.streaming = streaming
        self.retry = retry

    def create(self, **request):
        self.reqs.append(request)
        if request.get("stream"):
            return iter(self.streaming)
        assert self.retry is not None, "unexpected plain retry"
        return self.retry() if callable(self.retry) else self.retry


class DraftDeliveryTest(unittest.TestCase):
    def setUp(self):
        self.heard = []
        self.cancel = threading.Event()
        self.gate = lane.OpenGate(self.heard.append)
        self.messages = [{"role": "user", "content": "Sorumu cevapla."}]
        hands = SimpleNamespace(rewrite=lambda _: None, tools=lambda definitions: definitions, close=lambda: None)
        self.enterContext(patch("core.hands.computer_tool.start_turn", return_value=hands))
        self.enterContext(patch("core.brain_prompt._lat_mark"))
        self.enterContext(patch.object(answer_stream, "_note"))

    def draft(self, client):
        brain = SimpleNamespace(client=client, tool_definitions=[])
        return voice_draft.stream(brain, self.messages, self.gate, self.cancel)

    def speculative(self, outcome, plan="chat"):
        reading = SimpleNamespace(kime="lucy", anlam="Kimin?", guven=.95, derinlik="az", ham={"dayanak": []})
        box = {"ev": threading.Event(), "anlam": reading}
        if outcome == "source":
            reading.ham["dayanak"] = [{"alinti": "Kitabı Ada'ya bıraktım.", "kim": "Eray"}]
        elif outcome == "correction":
            box["hearing_line"] = "Kitabı Ada'ya bıraktım."
        self.gate = lane.LaneGate(lane.OpenGate(self.heard.append), box, deadline=0,
                                  plan_fn=lambda _: SimpleNamespace(lane=plan, families=()))
        self.gate.source_context = "Henüz yalnız ilk bağlam var."
        self.gate.stop_event = self.cancel
        return box["ev"]

    def test_broken_draft_retries_entire_answer_without_prefix(self):
        client = Client([chunk("Eski aday. Yarım")], whole("Yeni cevap. Ayrı cümle."))
        text, _ = self.draft(client)
        self.assertEqual(text, "Yeni cevap. Ayrı cümle.")
        self.assertEqual(self.heard, ["Yeni cevap.", "Ayrı cümle."])
        self.assertEqual(len(client.reqs), 2)
        self.assertEqual(client.reqs[1], {k: v for k, v in client.reqs[0].items() if k != "stream"})

    def test_completed_draft_waits_for_final_chunk(self):
        def stream():
            yield chunk("İlk cümle. ")
            self.assertEqual(self.heard, [])
            yield chunk("Son cümle.", finish="stop")

        text, _ = self.draft(Client(stream()))
        self.assertEqual(text, "İlk cümle. Son cümle.")
        self.assertEqual(self.heard, ["İlk cümle.", "Son cümle."])

    def test_refusal_and_cancel_drop_buffered_prefix(self):
        def cancel_stream():
            yield chunk("Aday cümle. Yarım")
            self.cancel.set()

        for name, stream in (
            ("refusal", [chunk("Aday cümle. Yarım"), chunk(finish="content_filter")]),
            ("cancel_at_eof", cancel_stream()),
        ):
            with self.subTest(name=name):
                client = Client(stream)
                text, _ = self.draft(client)
                self.assertEqual(text, "")
                self.assertEqual(self.heard, [])
                self.assertEqual(len(client.reqs), 1)

    def test_late_tool_call_keeps_preamble_silent(self):
        for name in ("need_hands", "read_file"):
            with self.subTest(name=name):
                self.gate.hands_requested = False
                client = Client([chunk("Aday cümle. "), chunk(calls=[tool_call(name)]), chunk(finish="tool_calls")])
                text, response = self.draft(client)
                self.assertEqual(text, "")
                self.assertEqual(response.choices[0].message.tool_calls[0].function.name, name)
                self.assertTrue(self.gate.hands_requested)
                self.assertEqual(self.heard, [])

    def test_broken_obsolete_draft_has_no_plain_retry(self):
        for outcome, plan in (("source", "chat"), ("correction", "chat"), ("work", "tool")):
            with self.subTest(outcome=outcome):
                settled = self.speculative(outcome, plan)

                def stream():
                    yield chunk("Aday cümle. Yarım")
                    settled.set()

                client = Client(stream())
                self.assertEqual(self.draft(client), ("", None))
                self.assertTrue(self.gate.tripped)
                self.assertEqual(self.heard, [])
                self.assertEqual(len(client.reqs), 1)

    def test_late_verdict_keeps_valid_tool_and_escape(self):
        for outcome, plan, name in (("work", "tool", "read_file"), ("source", "chat", "need_hands")):
            with self.subTest(outcome=outcome):
                settled = self.speculative(outcome, plan)

                def stream():
                    yield chunk("Aday cümle. " if outcome == "source" else None)
                    settled.set()
                    yield chunk(calls=[tool_call(name)])
                    yield chunk(finish="tool_calls")

                client = Client(stream())
                text, response = self.draft(client)
                self.assertTrue(self.gate.tripped)
                self.assertTrue(self.gate.hands_requested)
                self.assertEqual(text, "")
                self.assertEqual(self.heard, [])
                self.assertEqual(response.choices[0].message.tool_calls[0].function.name, name)
                self.assertEqual(len(client.reqs), 1)

    def test_plain_retry_refusal_keeps_its_content_local(self):
        client = Client([chunk("Aday cümle. Yarım")], whole("Gizlenen aday.", finish="content_filter"))
        text, response = self.draft(client)
        self.assertEqual(response.choices[0].finish_reason, "content_filter")
        self.assertEqual(text, "")
        self.assertEqual(self.heard, [])
        self.assertEqual(len(client.reqs), 2)

    def test_cancel_during_plain_retry_keeps_its_proposal_local(self):
        def retry():
            self.cancel.set()
            return whole("Gecikmiş aday.", finish="tool_calls", calls=[tool_call("read_file")])

        client = Client([chunk("Aday cümle. Yarım")], retry)
        self.assertEqual(self.draft(client), ("", None))
        self.assertEqual(self.heard, [])
        self.assertFalse(self.gate.hands_requested)
        self.assertEqual(len(client.reqs), 2)

    def test_normal_round_continues_after_delivered_prefix(self):
        client = Client([chunk("Duyulan cümle. Yarım")], whole("Duyulan cümle. Yeni cümle."))
        response, heard = answer_stream.create(client, {"messages": self.messages}, self.heard.append)
        self.assertEqual(heard, ["Duyulan cümle.", "Yeni cümle."])
        self.assertEqual(self.heard, heard)
        self.assertEqual(response.choices[0].message.content, "Duyulan cümle. Yeni cümle.")
        self.assertIn("Eray zaten duydu: «Duyulan cümle.»", client.reqs[1]["messages"][-1]["content"])

    def test_normal_round_keeps_delivered_prefix_on_refusal(self):
        client = Client([chunk("Duyulan cümle. Yarım"), chunk(finish="content_filter")])
        response, heard = answer_stream.create(client, {"messages": self.messages}, self.heard.append)
        self.assertEqual(heard, ["Duyulan cümle."])
        self.assertEqual(self.heard, heard)
        self.assertEqual(response.choices[0].message.content, "")
        self.assertEqual(len(client.reqs), 1)

    def test_normal_round_does_not_credit_sink_rejection_as_delivery(self):
        client = Client([chunk("Reddedilen cümle. Yarım")], whole("Yeni cevap."))
        response, heard = answer_stream.create(client, {"messages": self.messages}, lambda _: False)
        self.assertEqual(heard, [])
        self.assertEqual(response.choices[0].message.content, "Yeni cevap.")
        self.assertEqual(client.reqs[1]["messages"], self.messages)


if __name__ == "__main__":
    unittest.main()
