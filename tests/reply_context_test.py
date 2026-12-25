"""Controlled timing through Jarvis.ask, the real chat gateway and an offline SDK transport."""
from __future__ import annotations

import json
import shutil
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import thin_core_test as rig  # noqa: E402 - isolated application state
import httpx2  # noqa: E402
import openai  # noqa: E402
from core import llm_gateway as gateway  # noqa: E402
from core.turn import telemetry, voice_draft  # noqa: E402
from core.understanding import turn_facts  # noqa: E402
from mind import turn_control  # noqa: E402

TEXT = "Üçüncü sayfayı sonunda bitirdim."
EXPECTATION = "Uğraştığı şeyi paylaşmak istiyor."
MODEL = "deepseek-ai/deepseek-v4.1-flash-1214"


class ReplyTest(unittest.TestCase):
    def setUp(self):
        from core.turn import lane

        # The fallback fixtures deliver understanding from the HTTP callback itself. Age just
        # their preparation window. Intake and cancellation use fresh timestamps below.
        self.box = dict(ev=threading.Event(), anlam=None, applied=[], input_source="yazi",
                        started_at=time.monotonic() - lane.SETTLE_WAIT_SEC)
        turn_control._attach_verdict(self.box)
        self.reading = rig.A(anlam="Bittiğini söylüyor.", beklenti=EXPECTATION, derinlik="az")
        self.requests, self.sentences, self.executed = [], [], []
        self.when = "request"
        self.cancel = threading.Event()
        self.response = lambda n: "İlk cevap." if n == 1 else "Yeni cevap."
        self.path = Path(rig._TMP) / (self._testMethodName + ".jsonl")
        self.j = rig._fake_jarvis(None, [])
        del self.j._stream_completion
        self.j._history_window = self.history
        self.j._chat_history = lambda _: self.history()
        self.j._execute_tool = self.execute
        self.j.client = gateway.make_client()
        self.p(telemetry, "_path", return_value=self.path)
        self.p(rig.B, "_is_esc_pressed", return_value=False)
        self.p(rig.B, "remember_reply")
        self.p(rig.B, "_after_lucy_reply")
        self.p(rig.mind_commitments, "begin", return_value="")
        self.p(rig.lean_context, "_screen_section", return_value="")
        self.p(rig.lean_context, "_presence_section", return_value="")
        self.p(rig.BC, "watch_context", return_value="")
        self.p(rig.BC, "watch_audio", return_value="")
        self.p(rig.BC, "_now_context", return_value="Saat 14.00")
        self.enterContext(patch("core.understanding.overheard.overhearing", return_value=False))
        self.enterContext(patch("core.consciousness.lean_lines", side_effect=lambda: [
            "YENİ-HİS" if self.box["ev"].is_set() else "ESKİ-HİS"]))
        client = openai.OpenAI(api_key="offline", base_url="https://invalid.test/v1", max_retries=0,
                               http_client=httpx2.Client(transport=httpx2.MockTransport(self.http)))
        self.addCleanup(client.close)
        with patch.object(gateway, "_billing_recent", return_value=False), patch.object(gateway, "OpenAI", return_value=client):
            slot = gateway._Slot("deploy", "offline", "unused", None)
        self.p(gateway, "build_chain", return_value=[("deploy", MODEL)])
        self.p(gateway, "allowed_providers", return_value=None)
        self.p(gateway, "_healthy_first", side_effect=lambda chain: chain)
        self.p(gateway, "_pick", return_value=slot)
        for name in ("_offline_gate", "budget_gate", "fuse_check", "_record", "_record_partial", "_note_served"):
            self.p(gateway, name)

    def p(self, target, name, **kw):
        return self.enterContext(patch.object(target, name, **kw))

    def history(self):
        if self.when == "history":
            self.publish()
        return [dict(role="user", content=TEXT)] if self.when in ("early", "intake") else []

    def publish(self):
        self.box.update(anlam=self.reading, settled_at=time.monotonic())
        self.box["ev"].set()

    def http(self, request):
        body = json.loads(request.content)
        self.requests.append(body)
        if self.when == "request":
            self.publish()
        n = len(self.requests)
        if n > 3:
            raise AssertionError("too many calls")
        value = self.response(n)
        delta = value if isinstance(value, dict) else {"content": value}
        finish = "tool_calls" if "tool_calls" in delta else "stop"
        if delta.get("refusal"):
            finish = "content_filter"
        base = dict(id=f"r{n}", model=MODEL, created=0)
        if body.get("stream"):
            choice = dict(index=0, delta=delta, finish_reason=finish)
            row = dict(base, object="chat.completion.chunk", choices=[choice])
            return httpx2.Response(200, headers={"content-type": "text/event-stream"},
                                   content=f"data: {json.dumps(row)}\n\ndata: [DONE]\n\n")
        choice = dict(index=0, message=dict(role="assistant", **delta), finish_reason=finish)
        return httpx2.Response(200, json=dict(base, object="chat.completion", choices=[choice]))

    def execute(self, name, args, **kw):
        self.executed.append(name)
        if name == "durumum":
            self.publish()
            return "Deneme gözlemi"
        self.assertEqual(name, "write_file")
        self.assertEqual(args["path"], str(self.note))
        self.assertEqual(args["mode"], "append")
        return self.j._dispatch_tool(name, args, question=TEXT)

    def ask(self, *, draft=False, text=TEXT, accept=True, stream=True):
        if draft:
            self.box.update(voice_hold=voice_draft.SpeechHold(), input_source="voice")
        if self.when == "early":
            self.publish()
        answer, save = rig._patched(lambda: self.j.ask(text, anlam_box=self.box, voice_mode=True,
                                      on_lane=lambda _: accept, cancel_event=self.cancel,
                                      on_sentence=self.sentences.append if stream else None))
        self.events = telemetry.read_events(self.path)
        self.assertNotIn(EXPECTATION, self.path.read_text(encoding="utf-8"))
        self.assertEqual(len({r["root_turn_id"] for r in self.events}), 1)
        self.assertEqual(len(self.stages("chat_request")), len(self.requests))
        self.assertEqual(len(self.stages("sentence_handoff")), len(self.sentences))
        return answer, save

    def stages(self, kind):
        return [r for r in self.events if r["stage"] == kind]

    def context(self, n=-1):
        return [m["content"] for m in self.requests[n]["messages"] if m["role"] == "system"][-1]

    def test_normal_window_first_request_waits_for_reading(self):
        self.when = "intake"
        self.reading = rig.A(anlam="Şakayla takılıyor.", beklenti=EXPECTATION, derinlik="az")
        self.reading.ham.update(dayanak=[dict(kim="Lucy", alinti="Üç saniye düşündüm.")], _written_input=True)
        # Release the understanding worker only once the planner really waits. A timer alone can
        # publish before planning on a busy host and allow a zero-wait regression to pass.
        release, done = threading.Event(), threading.Event()
        self.p(rig.understanding, "understand", side_effect=lambda *a, **kw: release.wait(5) and self.reading)
        for name in ("_apply_changes", "_answer_missions", "_apply_feelings", "_apply_will", "_note_acquaintance"):
            self.p(turn_control, name, return_value=[])
        self.p(turn_control, "_note_company", side_effect=lambda *_: done.set())
        self.enterContext(patch("core.understanding.overheard.remember"))
        self.enterContext(patch("core.mind.gesture.note_body_request"))
        self.enterContext(patch("core.mind.gesture.begin_exchange"))
        self.box = turn_control._take_understanding({}, TEXT, typed=True)
        wait = self.box["ev"].wait

        def waiting(timeout=None):
            release.set()
            return wait(timeout)

        self.p(self.box["ev"], "wait", side_effect=waiting)
        try:
            self.ask()
        finally:
            release.set()
            self.assertTrue(done.wait(3))
        rig.understanding.understand.assert_called_once_with(TEXT, source="yazi", hints=None)
        self.assertTrue(any(e["kind"] == "meaning" for e in self.stages("wait")))
        self.assertEqual(len(self.requests), 1)
        self.assertEqual(self.requests[0]["reasoning_effort"], "high")
        self.assertIn("Üç saniye düşündüm.", self.context(0))
        self.assertIn("Şakayla takılıyor.", self.context(0))
        self.assertIn(EXPECTATION, self.context(0))
        self.assertTrue(self.stages("turn_context")[0]["with_summary"])
        self.assertTrue(self.stages("turn_context")[0]["settled"])

    def test_slow_written_reading_reaches_first_request_inside_source_deadline(self):
        from core.turn import verdict

        self.when = "intake"
        self.box["started_at"] = time.monotonic() - 4.8
        self.box["verdict"] = verdict.TurnVerdict(self.box, t0=self.box["started_at"])
        self.reading.ham.update(dayanak=[dict(kim="Lucy", alinti="İlk söz.")], _written_input=True)
        wait = self.box["ev"].wait

        def waiting(timeout):
            self.publish()
            return wait(timeout)

        with patch.object(self.box["ev"], "wait", side_effect=waiting):
            self.ask()
        self.assertEqual(len(self.requests), 1)
        self.assertIn("İlk söz.", self.context(0))
        self.assertTrue(self.stages("turn_context")[0]["with_summary"])

    def test_cancel_before_reading_makes_no_request(self):
        self.box["started_at"] = time.monotonic()
        timer = threading.Timer(.05, self.cancel.set)
        timer.start()
        _, save = self.ask()
        timer.join()
        self.assertFalse(self.requests or self.sentences or save.called)

    def test_late_correction_receipt_replaces_pending_draft(self):
        receipt = "is7 düzeltmeyi aldı."
        self.box["job_update"] = receipt
        self.ask()
        self.assertEqual(len(self.requests), 2)
        self.assertNotIn(receipt, self.context(0))
        self.assertIn(receipt, self.context())
        self.assertEqual(self.sentences, ["Yeni cevap."])

    def test_typed_with_audio_output(self):
        self.when = "early"
        self.box.update(ses_duzeyi="YANLIŞ-DÜZEY", hearing_line="YANLIŞ-DUYMA")
        with patch.object(turn_facts, "reading_for", return_value="ESKİ-DUYMA"):
            self.ask()
        self.assertIn("Girdi: yazılı mesaj.", self.context())
        self.assertNotIn("Eray sesli konuşuyor", self.context())
        self.assertNotIn("YANLIŞ", self.context())
        self.assertNotIn("ESKİ-DUYMA", self.context())
        self.assertEqual(self.context().count(EXPECTATION), 1)
        self.assertTrue(self.stages("turn_context")[0]["with_expectation"])

    def test_callback_and_later_audio_notification_join_on_same_turn(self):
        from core import latency

        latency.turn_start(src="voice", turn_id="simulated", persist=False)
        self.addCleanup(latency._reset_for_tests)
        self.when = "early"
        self.ask()
        event = self.stages("sentence_handoff")[0]
        self.assertTrue(event["accepted"])
        first = latency.turn_snapshot("simulated")
        self.assertEqual(first["reply_root"], event["root_turn_id"])
        self.assertIn("reply_start_at_ms", first)
        self.assertNotIn("answer_audio_at_ms", first)
        ctx = latency.audio_context("simulated")
        latency.turn_start(src="voice", turn_id="subsequent", persist=False)
        latency.audio_started(context=ctx)
        self.assertIn("answer_audio_at_ms", latency.turn_snapshot("simulated"))
        self.assertNotIn("answer_audio_at_ms", latency.turn_snapshot("subsequent"))

    def test_declined_callback_is_not_an_accepted_handoff(self):
        from core.turn.reply_context import sentence_sink

        def reject(_):
            return False

        reject.gate_probe = lambda: False
        with telemetry.bind_root_and_attempt():
            wrapped = sentence_sink(reject, self.box, lambda _: None)
            self.assertFalse(wrapped.gate_probe())
            self.assertFalse(wrapped("Yerel örnek."))
        self.assertFalse(telemetry.read_events(self.path)[0]["accepted"])

    def test_typed_from_intake_with_conflicting_expectation(self):
        self.when = "intake"
        self.reading = rig.A(derinlik="az", beklenti="Kalıcı kayda izin veriyor.")
        done = threading.Event()
        self.p(rig.understanding, "understand", return_value=self.reading)
        self.p(turn_facts, "_spoken", return_value=True)
        for name in ("_apply_changes", "_answer_missions", "_apply_feelings", "_apply_will", "_note_acquaintance"):
            self.p(turn_control, name, return_value=[])
        self.p(turn_control, "_note_company", side_effect=lambda *_: done.set())
        self.enterContext(patch("core.understanding.overheard.remember"))
        self.enterContext(patch("core.mind.gesture.note_body_request"))
        self.enterContext(patch("core.mind.gesture.begin_exchange"))
        self.box = turn_control._take_understanding({}, TEXT, typed=True)
        self.assertTrue(done.wait(3))
        rig.understanding.understand.assert_called_once_with(TEXT, source="yazi", hints=None)
        with patch("perception.remote_input.channel_of", return_value="ses"):
            self.ask()
        self.assertEqual([m["content"] for m in self.requests[0]["messages"] if m["role"] == "user"], [TEXT])
        self.assertEqual(self.j._turn_plan.lane, "chat")
        self.assertIn("Girdi: yazılı mesaj.", self.context())
        self.assertIn("Kalıcı kayda izin veriyor.", self.context())
        self.assertIn("onayı sayılmaz", self.context())
        self.assertEqual(self.executed, [])
        self.assertFalse(self.box["applied"])
        self.assertNotIn("write_file", [x["function"]["name"] for x in self.requests[0]["tools"]])
        event = self.stages("turn_context")[0]
        self.assertLessEqual(event["understanding_ms"], event["feelings_checked_ms"])
        self.assertLessEqual(event["feelings_checked_ms"], event["settled_ms"])

    def test_ready_during_history_is_bound_before_send(self):
        self.when = "history"
        self.ask()
        self.assertEqual(len(self.requests), 1)
        self.assertIn(EXPECTATION, self.context())
        self.assertIn("YENİ-HİS", self.context())
        self.assertNotIn("ESKİ-HİS", self.context())

    def test_late_expectation_alone_does_not_repeat(self):
        self.ask()
        self.assertEqual(len(self.requests), 1)
        self.assertNotIn(EXPECTATION, self.context())
        self.assertTrue(self.stages("draft_resolution")[0]["late_expectation"])

    def test_same_deploy_effort_keeps_first_draft(self):
        self.reading = rig.A(derinlik="orta")
        self.ask(draft=True)
        self.assertEqual([r["reasoning_effort"] for r in self.requests], ["none"])
        self.assertEqual(self.sentences, ["İlk cevap."])
        self.assertEqual(self.stages("draft_resolution")[0]["reason"], "same_effort")

    def test_deep_chat_and_source_refresh_are_one_replacement(self):
        self.reading = rig.A(derinlik="derin", beklenti=EXPECTATION)
        self.reading.ham["dayanak"] = [dict(kim="Eray", alinti="İlk iki sayfa hazırdı.")]
        answer, save = self.ask()
        self.assertEqual(answer, "Yeni cevap.")
        self.assertEqual(self.sentences, [answer])
        self.assertNotIn("İlk cevap.", str(save.call_args_list))
        self.assertEqual([r["reasoning_effort"] for r in self.requests], ["none", "high"])
        self.assertEqual(self.context().count("İlk iki sayfa hazırdı."), 1)
        self.assertIn("YENİ-HİS", self.context())
        self.assertNotIn("ESKİ-HİS", self.context())
        self.assertIn(EXPECTATION, self.context())
        self.assertFalse(self.stages("chat_request")[-1]["same_body"])

    def test_deep_lean_without_quote(self):
        self.reading = rig.A(derinlik="derin", beklenti=EXPECTATION)
        self.ask()
        self.assertEqual([r["reasoning_effort"] for r in self.requests], ["none", "high"])
        self.assertEqual(self.sentences, ["Yeni cevap."])
        self.assertIn(EXPECTATION, self.context())

    def test_hearing_beats_equivalent_effort(self):
        self.reading = rig.A(derinlik="orta", beklenti=EXPECTATION)
        self.box["hearing_line"] = "Duyma düzeltmesi"
        self.ask(draft=True)
        self.assertEqual(self.sentences, ["Yeni cevap."])
        self.assertIn("Eray sesli konuşuyor", self.context())
        self.assertEqual(self.context().count("Duyma düzeltmesi"), 1)
        self.assertNotIn("ESKİ-HİS", self.context())
        self.assertIn(EXPECTATION, self.context())

    def test_no_delivery_for_other_addressee(self):
        self.reading = rig.A(kime="baska", beklenti=EXPECTATION)
        _, save = self.ask(accept=False)
        self.assertFalse(self.sentences or self.executed or save.called)
        self.assertEqual(len(self.requests), 1)

    def test_lookup_continuation_sees_new_reading(self):
        from core.turn import trail

        self.when = "lookup"
        self.reading = rig.A(derinlik="derin", beklenti=EXPECTATION)
        self.response = lambda n: call("durumum", {}) if n == 1 else "Yeni cevap."
        with (patch.object(trail, "record", wraps=trail.record) as record,
              patch("core.mind.private_voice.prompt_lines", return_value=["İçimden bir resim geçti."])):
            self.ask()
        self.assertIn("İçimden bir resim geçti.", self.context(0))
        self.assertEqual(record.call_args.kwargs["lookups"], [("durumum", "ok")])
        self.assertEqual(self.executed, ["durumum"])
        self.assertEqual(len(self.requests), 2)
        self.assertIn("Deneme gözlemi", str(self.requests[1]))
        self.assertEqual([r["reasoning_effort"] for r in self.requests], ["none", "high"])
        self.assertNotIn("ESKİ-HİS", self.context())
        self.assertIn(EXPECTATION, self.context())

    def test_escalation_keeps_late_will_and_reading_once(self):
        self.reading = rig.A(hedefler=[rig.H("dosya", "oku", "sayfa")], beklenti=EXPECTATION)
        self.p(rig.B, "_critic_needless", return_value=True)
        with patch("soul.veto_gate.prompt_line", return_value="SON-İRADE"):
            self.ask()
        self.assertEqual(self.context().count("SON-İRADE"), 1)
        self.assertEqual(self.context().count(EXPECTATION), 1)
        self.assertNotIn("ESKİ-HİS", self.context())
        self.assertIn("Girdi: yazılı mesaj.", self.context())

    def test_nonstream_lookup_after_initial_timeout(self):
        from core.turn import trail

        self.when = "lookup"
        self.reading = rig.A(derinlik="derin", beklenti=EXPECTATION)
        self.response = lambda n: call("durumum", {}) if n == 1 else "Yeni cevap."
        with patch("core.turn.lane.TEXT_WAIT_SEC", 0), patch.object(trail, "record", wraps=trail.record) as record:
            self.ask(stream=False)
        self.assertEqual(record.call_args.kwargs["lookups"], [("durumum", "ok")])
        self.assertEqual(self.executed, ["durumum"])
        self.assertEqual([r["reasoning_effort"] for r in self.requests], ["none", "high"])
        self.assertIn(EXPECTATION, self.context())
        self.assertIn("Deneme gözlemi", str(self.requests[-1]))

    def test_refusal_coinciding_with_deeper_reading_is_final(self):
        self.reading = rig.A(derinlik="derin")
        self.response = lambda n: {"refusal": "Filtrelendi."} if n == 1 else "Yeni cevap."
        self.ask()
        self.assertEqual(len(self.requests), 1)
        self.assertFalse(self.executed or self.sentences)

    def test_cancel_while_write_proposal_in_flight_preserves_file(self):
        self.note = Path(rig._TMP) / "iptal.txt"
        self.note.write_text("Korunan satır.", encoding="utf-8")
        self.reading = rig.A(hedefler=[rig.H("dosya", "yaz", "iptal")])

        def proposal(n):
            self.cancel.set()
            return call("write_file", dict(path=str(self.note), mode="append", content="Eski hedef."))

        self.response = proposal
        self.ask(draft=True, text="Nota bir satır ekle.")
        self.assertEqual(self.note.read_text(encoding="utf-8"), "Korunan satır.")
        self.assertFalse(self.executed or self.sentences)
        self.assertEqual(len(self.requests), 1)

    def test_reused_tool_uses_latest_evidence_and_preserves_file(self):
        self.note = Path(rig._TMP) / "sayfa.txt"
        self.note.write_text("Önceki bilgi.\n", encoding="utf-8")
        args = dict(path=str(self.note), mode="append", content="Üçüncü sayfa hazır.")
        self.reading = rig.A(hedefler=[rig.H("dosya", "yaz", "sayfa")], beklenti="Yeni satırı doğrula.")
        self.response = lambda n: call("write_file", args) if n == 1 else "Satır eklendi."
        self.p(rig.B, "_critic_needless", return_value=True)
        self.ask(draft=True, text="Notun sonuna üçüncü sayfanın hazır olduğunu ekle.")
        self.assertEqual(self.note.read_text(encoding="utf-8"), "Önceki bilgi.\nÜçüncü sayfa hazır.")
        self.assertEqual(self.executed, ["write_file"])
        self.assertTrue(self.stages("voice_draft_decision")[0]["reused"])
        self.assertEqual(len(self.requests), 2)
        self.assertIn("Yeni satırı doğrula.", self.context())
        self.assertNotIn("ESKİ-HİS", self.context())
        self.assertEqual(self.sentences, ["Satır eklendi."])


def call(name, args):
    return {"tool_calls": [dict(index=0, id="c1", type="function",
                                function=dict(name=name, arguments=json.dumps(args)))]}


if __name__ == "__main__":
    try:
        unittest.main()
    finally:
        shutil.rmtree(rig._TMP, ignore_errors=True)
