"""Empty provider output recovery in the chat lane's pull path (`core/turn/pull.py`)."""
import json
import os
import sys
import tempfile
import threading
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="pull_empty_logs_"))
os.environ["JARVIS_TURN_LOOK_TREE_FACT"] = "0"

from core.turn import chat_escape, pull  # noqa: E402


class Gate:
    def __init__(self):
        self.said = []
        self.passed = 0
        self.tripped = False
        self.cancelled = False
        self.hands_requested = False
        self.pull_calls = None
        self.pulled = 0

    def __call__(self, sentence):
        if self.tripped or self.cancelled:
            return
        self.said.append(sentence)
        self.passed += 1


class StreamJarvis:
    def __init__(self, script):
        self.script = list(script)
        self.requests = []
        self.ran = 0

    def _stream_completion(self, messages, gate, cancel_event, pull=None):
        self.requests.append({"messages": [dict(m) for m in messages],
                              "closed": None if pull is None else pull.closed, "pull": pull})
        action = self.script.pop(0)
        if callable(action):
            return action(messages, gate, cancel_event, pull)
        return action

    def _execute_tool(self, name, args, question=None):
        self.ran += 1
        return "lookup-result"


def call_action(name, args=None, cid="c1", text=""):
    def run(messages, gate, cancel_event, calls):
        tc = SimpleNamespace(index=0, id=cid, type="function",
                             function=SimpleNamespace(name=name,
                                                      arguments=json.dumps(args or {}, ensure_ascii=False)))
        calls.feed(SimpleNamespace(tool_calls=[tc]))
        return text
    return run


def escape_action():
    def run(messages, gate, cancel_event, calls):
        chat_escape.mark(gate)
        return ""
    return run


def need_hands_action():
    def run(messages, gate, cancel_event, calls):
        tc = SimpleNamespace(index=0, id="h1", type="function",
                             function=SimpleNamespace(name=chat_escape.NAME, arguments="{}"))
        calls.feed(SimpleNamespace(tool_calls=[tc]))
        chat_escape.mark(gate)
        return ""
    return run


def typed_resp(content="", calls=None, raw_calls=None, finish_reason=None, refusal=None):
    if raw_calls is None:
        raw_calls = []
        for i, item in enumerate(calls or []):
            name, args = item if isinstance(item, tuple) else (item, {})
            raw_calls.append(SimpleNamespace(
                id=f"call_{i}", type="function",
                function=SimpleNamespace(name=name, arguments=json.dumps(args, ensure_ascii=False))))
    msg = SimpleNamespace(role="assistant", content=content, tool_calls=raw_calls or None)
    if refusal is not None:
        msg.refusal = refusal
    choice = SimpleNamespace(message=msg)
    if finish_reason is not None:
        choice.finish_reason = finish_reason
    return SimpleNamespace(choices=[choice])


class TypedJarvis:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []
        outer = self

        class Completions:
            def create(self, **kwargs):
                outer.calls.append(kwargs)
                return outer.responses.pop(0)

        self.client = SimpleNamespace(chat=SimpleNamespace(completions=Completions()))
        self.ran = 0

    def _execute_tool(self, name, args, question=None):
        self.ran += 1
        return "lookup-result"


def counted_run(jarvis, call, question, view=None):
    jarvis.ran += 1
    return "lookup-result"


def stream_chunk(content=None, refusal=None, finish_reason=None):
    delta = SimpleNamespace(content=content, refusal=refusal)
    return SimpleNamespace(choices=[SimpleNamespace(delta=delta, finish_reason=finish_reason)])


class RealStreamJarvis:
    """Real `Jarvis._stream_completion`, one mocked provider stream per round, driven through `pull.stream`."""
    def __init__(self, streams):
        self.streams = [list(chunks) for chunks in streams]
        self.requests = []
        self.ran = 0
        self.executed = []
        outer = self

        class Completions:
            def create(self, **kwargs):
                outer.requests.append(kwargs)
                if not outer.streams:
                    raise AssertionError("unexpected extra provider call")
                return iter(outer.streams.pop(0))

        self.client = SimpleNamespace(chat=SimpleNamespace(completions=Completions()))
        from core.brain import Jarvis
        self._stream_completion = lambda *args, **kwargs: Jarvis._stream_completion(self, *args, **kwargs)

    def _execute_tool(self, name, args, question=None):
        self.ran += 1
        self.executed.append(name)
        return "lookup-result"


def test_stream_empty_retry_uses_same_chain_and_closed_tools():
    gate = Gate()
    jarvis = StreamJarvis(["", "Doğal cevap."])
    original = [{"role": "user", "content": "Merhaba"}]
    out = pull.stream(jarvis, original, gate)
    assert out == "Doğal cevap.", out
    assert len(jarvis.requests) == 2
    assert original == [{"role": "user", "content": "Merhaba"}]
    first, retry = jarvis.requests
    assert first["closed"] is False
    assert retry["closed"] is True
    assert retry["messages"][:-1] == first["messages"]
    assert retry["messages"][-1] == {"role": "system", "content": pull._EMPTY_RETRY}
    assert "araç" in pull._EMPTY_RETRY.lower() and "doğal" in pull._EMPTY_RETRY.lower()
    assert jarvis.ran == 0


def test_stream_two_empty_outputs_return_honest_turkish_unable():
    gate = Gate()
    jarvis = StreamJarvis(["  \n", "   "])
    out = pull.stream(jarvis, [{"role": "user", "content": "Ne oldu?"}], gate)
    assert out == pull._UNABLE == "Bu sefer yanıt oluşturamadım."
    assert "bilgi" not in out.lower()
    assert gate.said == [pull._UNABLE]
    assert len(jarvis.requests) == 2
    assert jarvis.requests[1]["closed"] is True
    assert not gate.hands_requested
    assert jarvis.ran == 0


def test_stream_empty_after_pull_retries_without_replaying_lookup():
    gate = Gate()
    jarvis = StreamJarvis([call_action("memory_lookup"), "  ", "Son cevap."])
    with patch.object(pull, "_run_one", counted_run):
        out = pull.stream(jarvis, [{"role": "user", "content": "Hatırla"}], gate, question="Hatırla")
    assert out == "Son cevap.", out
    assert jarvis.ran == 1
    assert len(jarvis.requests) == 3
    retry = jarvis.requests[2]
    assert retry["closed"] is True
    assert retry["messages"][:-1] == jarvis.requests[1]["messages"]
    assert retry["messages"][-1] == {"role": "system", "content": pull._EMPTY_RETRY}
    assert any(m.get("role") == "tool" and m.get("content") == "lookup-result" for m in retry["messages"])
    assert gate.pulled == 1


def test_stream_still_empty_after_pull_returns_unable_once_without_replay():
    gate = Gate()
    jarvis = StreamJarvis([call_action("memory_lookup"), " ", "\t"])
    with patch.object(pull, "_run_one", counted_run):
        out = pull.stream(jarvis, [{"role": "user", "content": "Hatırla"}], gate, question="Hatırla")
    assert out == pull._UNABLE
    assert gate.said == [pull._UNABLE]
    assert jarvis.ran == 1
    assert len(jarvis.requests) == 3
    assert jarvis.requests[2]["closed"] is True
    assert not gate.hands_requested


def test_stream_cancellation_and_trip_do_not_retry_or_say_unable():
    for setup in ("cancel", "cancelled", "tripped"):
        gate = Gate()
        event = threading.Event()
        if setup == "cancel":
            event.set()
        elif setup == "cancelled":
            gate.cancelled = True
        else:
            gate.tripped = True
        jarvis = StreamJarvis([""])
        out = pull.stream(jarvis, [{"role": "user", "content": "Merhaba"}], gate, cancel_event=event)
        assert out == "", (setup, out)
        assert len(jarvis.requests) == 1, setup
        assert gate.said == [], setup


def test_stream_tags_only_silence_is_preserved():
    for answer in ("[SESSIZ]", "[ifade: gülümsedi]"):
        gate = Gate()
        jarvis = StreamJarvis([answer])
        out = pull.stream(jarvis, [{"role": "user", "content": "Merhaba"}], gate)
        assert out == answer, (answer, out)
        assert len(jarvis.requests) == 1
        assert gate.said == []


def test_stream_tags_only_after_empty_retry_is_preserved():
    gate = Gate()
    jarvis = StreamJarvis(["", "[SESSIZ]"])
    out = pull.stream(jarvis, [{"role": "user", "content": "Merhaba"}], gate)
    assert out == "[SESSIZ]"
    assert len(jarvis.requests) == 2
    assert gate.said == []


def test_stream_gate_exception_is_not_swallowed():
    class RaisingGate(Gate):
        def __call__(self, sentence):
            raise RuntimeError("gate failed")

    gate = RaisingGate()
    jarvis = StreamJarvis(["", ""])
    try:
        pull.stream(jarvis, [{"role": "user", "content": "Merhaba"}], gate)
    except RuntimeError as exc:
        assert str(exc) == "gate failed"
    else:
        raise AssertionError("gate exception was swallowed")
    assert len(jarvis.requests) == 2


def test_stream_text_call_and_need_hands_escape_are_preserved():
    for action in (escape_action(), need_hands_action()):
        gate = Gate()
        jarvis = StreamJarvis([action])
        out = pull.stream(jarvis, [{"role": "user", "content": "Ekranıma bak"}], gate)
        assert out == ""
        assert len(jarvis.requests) == 1
        assert gate.hands_requested is True
        assert gate.said == []


def test_typed_empty_retry_then_answer_and_closed_tool_choice():
    first_resp = typed_resp("  ")
    jarvis = TypedJarvis([first_resp, typed_resp("Doğal cevap.")])
    original = [{"role": "user", "content": "Merhaba"}]
    first_resp = jarvis.client.chat.completions.create(
        messages=original, temperature=0.75, **chat_escape.request_kwargs(lean=True, closed=False))
    out = pull.typed(jarvis, original, first_resp)
    assert out.choices[0].message.content == "Doğal cevap."
    assert len(jarvis.calls) == 2
    first, retry = jarvis.calls
    assert first["tool_choice"] == "auto"
    assert retry["tool_choice"] == "none"
    assert retry["tools"] and retry["tools"] == first["tools"]
    assert retry["messages"][:-1] == first["messages"]
    assert retry["messages"][-1] == {"role": "system", "content": pull._EMPTY_RETRY}
    assert original == [{"role": "user", "content": "Merhaba"}]


def test_typed_two_empty_outputs_return_synthetic_unable_without_call():
    first = typed_resp("")
    jarvis = TypedJarvis([typed_resp("  ")])
    out = pull.typed(jarvis, [{"role": "user", "content": "Ne oldu?"}], first)
    msg = out.choices[0].message
    assert msg.content == pull._UNABLE
    assert not chat_escape.has_call(msg)
    assert not pull.message_calls(msg)
    assert getattr(msg, "tool_calls", None) in (None, [])
    assert len(jarvis.calls) == 1
    assert jarvis.calls[0]["tool_choice"] == "none"

    first2 = typed_resp("")
    jarvis2 = TypedJarvis([typed_resp("", calls=[("memory_lookup", {})])])
    out2 = pull.typed(jarvis2, [{"role": "user", "content": "Ne oldu?"}], first2)
    assert out2.choices[0].message.content == pull._UNABLE
    assert out2.choices[0].message.tool_calls is None
    assert jarvis2.ran == 0


def test_typed_empty_after_pull_retries_without_replay_and_returns_unable_if_still_empty():
    first = typed_resp("", calls=[("memory_lookup", {})])
    jarvis = TypedJarvis([typed_resp(" "), typed_resp("  ")])
    with patch.object(pull, "_run_one", counted_run):
        out = pull.typed(jarvis, [{"role": "user", "content": "Hatırla"}], first, question="Hatırla")
    assert out.choices[0].message.content == pull._UNABLE
    assert jarvis.ran == 1
    assert len(jarvis.calls) == 2
    assert jarvis.calls[0]["tool_choice"] == "auto"
    assert jarvis.calls[1]["tool_choice"] == "none"
    assert jarvis.calls[1]["messages"][:-1] == jarvis.calls[0]["messages"]
    assert jarvis.calls[1]["messages"][-1] == {"role": "system", "content": pull._EMPTY_RETRY}
    assert any(m.get("role") == "tool" and m.get("content") == "lookup-result"
               for m in jarvis.calls[1]["messages"])

    first2 = typed_resp("", calls=[("memory_lookup", {})])
    jarvis2 = TypedJarvis([typed_resp(""), typed_resp("Cevap.")])
    with patch.object(pull, "_run_one", counted_run):
        out2 = pull.typed(jarvis2, [{"role": "user", "content": "Hatırla"}], first2, question="Hatırla")
    assert out2.choices[0].message.content == "Cevap."
    assert jarvis2.ran == 1
    assert len(jarvis2.calls) == 2
    assert jarvis2.calls[1]["tool_choice"] == "none"


def test_typed_cancellation_does_not_retry():
    first = typed_resp("")
    jarvis = TypedJarvis([first])
    out = pull.typed(jarvis, [{"role": "user", "content": "Merhaba"}], first, cancelled=lambda: True)
    assert out is first
    assert out.choices[0].message.content == ""
    assert len(jarvis.calls) == 0


def test_typed_lookup_draft_never_shown_and_does_not_suppress_retry():
    first = typed_resp("Taslak.", calls=[("memory_lookup", {})])
    jarvis = TypedJarvis([typed_resp(""), typed_resp("Son cevap.")])
    with patch.object(pull, "_run_one", counted_run):
        out = pull.typed(jarvis, [{"role": "user", "content": "Hatırla"}], first, question="Hatırla")
    assert out.choices[0].message.content == "Son cevap."
    assert out.choices[0].message.content != "Taslak."
    assert jarvis.ran == 1
    assert len(jarvis.calls) == 2
    first_req, retry_req = jarvis.calls
    assert retry_req["tool_choice"] == "none"
    assert retry_req["messages"][:-1] == first_req["messages"]
    assert retry_req["messages"][-1] == {"role": "system", "content": pull._EMPTY_RETRY}
    assert any(m.get("role") == "assistant" and m.get("content") == "Taslak."
               for m in retry_req["messages"][:-1])

    first2 = typed_resp("Taslak.", calls=[("memory_lookup", {})])
    jarvis2 = TypedJarvis([typed_resp("   "), typed_resp("")])
    with patch.object(pull, "_run_one", counted_run):
        out2 = pull.typed(jarvis2, [{"role": "user", "content": "Hatırla"}], first2, question="Hatırla")
    assert out2.choices[0].message.content == pull._UNABLE
    assert "Taslak." not in out2.choices[0].message.content
    assert jarvis2.ran == 1
    assert len(jarvis2.calls) == 2


def test_typed_content_filter_does_not_retry_or_fallback():
    first = typed_resp("", finish_reason="content_filter")
    jarvis = TypedJarvis([typed_resp("Retry must not run.")])
    out = pull.typed(jarvis, [{"role": "user", "content": "Merhaba"}], first)
    assert out is first
    assert out.choices[0].message.content == ""
    assert len(jarvis.calls) == 0

    first2 = typed_resp("")
    filtered = typed_resp("", finish_reason="content_filter")
    jarvis2 = TypedJarvis([filtered, typed_resp("Fallback must not run.")])
    out2 = pull.typed(jarvis2, [{"role": "user", "content": "Merhaba"}], first2)
    assert out2 is filtered
    assert out2.choices[0].message.content == ""
    assert len(jarvis2.calls) == 1
    assert jarvis2.calls[0]["tool_choice"] == "none"


def test_typed_refusal_field_does_not_retry_or_fallback():
    first = typed_resp("", refusal="I can't help with that.")
    jarvis = TypedJarvis([typed_resp("Retry must not run.")])
    out = pull.typed(jarvis, [{"role": "user", "content": "Merhaba"}], first)
    assert out is first
    assert out.choices[0].message.content == ""
    assert len(jarvis.calls) == 0

    first2 = typed_resp("")
    refused = typed_resp("", refusal="I can't help with that.")
    jarvis2 = TypedJarvis([refused, typed_resp("Fallback must not run.")])
    out2 = pull.typed(jarvis2, [{"role": "user", "content": "Merhaba"}], first2)
    assert out2 is refused
    assert out2.choices[0].message.content == ""
    assert len(jarvis2.calls) == 1
    assert jarvis2.calls[0]["tool_choice"] == "none"


def _assert_no_real_stream_side_effects(gate, jarvis):
    assert jarvis.ran == 0 and jarvis.executed == [], jarvis.executed
    assert gate.pulled == 0 and gate.hands_requested is False
    assert not chat_escape.requested(gate)


def _stream_without_lookups(jarvis, original, gate):
    with patch.object(pull, "_run_one", side_effect=AssertionError("pull lookup must not run")) as run_one:
        out = pull.stream(jarvis, original, gate)
    assert run_one.call_count == 0
    return out


def test_real_stream_no_delta_content_filter_does_not_retry_or_escalate():
    gate = Gate()
    original = [{"role": "user", "content": "Merhaba"}]
    jarvis = RealStreamJarvis([
        [stream_chunk(content=None, finish_reason="content_filter")],
        [stream_chunk(content="Fallback must not run.")],
    ])
    out = _stream_without_lookups(jarvis, original, gate)
    assert out == pull._UNABLE
    assert gate.said == [pull._UNABLE]
    assert len(jarvis.requests) == 1
    assert jarvis.requests[0]["messages"] == original
    _assert_no_real_stream_side_effects(gate, jarvis)


def test_real_stream_delta_refusal_does_not_retry_or_escalate():
    gate = Gate()
    original = [{"role": "user", "content": "Merhaba"}]
    jarvis = RealStreamJarvis([
        [stream_chunk(content=None, refusal="I can't help with that.")],
        [stream_chunk(content="Fallback must not run.")],
    ])
    out = _stream_without_lookups(jarvis, original, gate)
    assert out == pull._UNABLE
    assert gate.said == [pull._UNABLE]
    assert len(jarvis.requests) == 1
    assert jarvis.requests[0]["messages"] == original
    _assert_no_real_stream_side_effects(gate, jarvis)


def test_real_stream_partial_text_then_refusal_speaks_once_without_retry():
    for refusal_chunk in (
            stream_chunk(content=None, finish_reason="content_filter"),
            stream_chunk(content=None, refusal="I can't help with that.")):
        gate = Gate()
        original = [{"role": "user", "content": "Merhaba"}]
        jarvis = RealStreamJarvis([
            [stream_chunk(content="Yarım"), refusal_chunk],
            [stream_chunk(content="Fallback must not run.")],
        ])
        out = _stream_without_lookups(jarvis, original, gate)
        assert out == pull._UNABLE, out
        assert gate.said == [pull._UNABLE], gate.said
        assert len(jarvis.requests) == 1
        assert jarvis.requests[0]["messages"] == original
        _assert_no_real_stream_side_effects(gate, jarvis)


def test_filtered_tail_preserves_only_released_sentence():
    gate = Gate()
    jarvis = RealStreamJarvis([[stream_chunk(content="Buradayım. Yarım"),
                                stream_chunk(content=None, finish_reason="content_filter")]])
    out = _stream_without_lookups(jarvis, [], gate)
    assert out == "Buradayım." and gate.said == [out], (out, gate.said)


def test_real_stream_filtered_empty_retry_says_unable_once_without_extra_call():
    gate = Gate()
    original = [{"role": "user", "content": "Merhaba"}]
    jarvis = RealStreamJarvis([
        [stream_chunk(content="")],
        [stream_chunk(content=None, finish_reason="content_filter")],
        [stream_chunk(content="Fallback must not run.")],
    ])
    out = _stream_without_lookups(jarvis, original, gate)
    assert out == pull._UNABLE
    assert gate.said == [pull._UNABLE]
    assert len(jarvis.requests) == 2
    assert jarvis.requests[0]["messages"] == original
    assert jarvis.requests[1]["messages"] == [*original, {"role": "system", "content": pull._EMPTY_RETRY}]
    assert jarvis.requests[1].get("tool_choice") == "none"
    _assert_no_real_stream_side_effects(gate, jarvis)


def test_no_escape_from_closed_retry():
    j = TypedJarvis([typed_resp("", calls=[("need_hands", {})])])
    out = pull.typed(j, [], typed_resp(""))
    assert out.choices[0].message.content == pull._UNABLE
    assert not chat_escape.has_call(out.choices[0].message)


def test_no_filtered_text_or_tools_from_tool_stream():
    from core.turn import answer_stream as stream
    for reason in ("refusal", "content_filter"):
        said = []
        chunks = [stream_chunk("Yarım"), stream_chunk("Filtreli", finish_reason=reason)]
        resp, finished, _ = stream._consume(chunks, stream._Voice(said.append), lambda: False)
        assert finished and pull.refused(resp) and not said
        assert not resp.choices[0].message.tool_calls


def test_tool_lane_empty_cancel_and_refusal():
    import importlib.util
    spec = importlib.util.spec_from_file_location("_empty_hints", ROOT / "tests" / "tool_hints_test.py")
    h = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(h)
    from core import brain
    for mode in ("empty", "cancel", "refusal", "inner"):
        event = threading.Event()

        def reply(kw, n, case=mode, ev=event):
            msg = h.Msg("")
            if case == "cancel" and n == 2:
                ev.set()
            if case == "refusal":
                msg.refusal = "refused"
                msg.content = "Buna yardımcı olamam."
            return msg

        j, reqs, ran = h.fake_jarvis(reply)
        q = "Dosyayı kontrol et."
        def ask(bot=j, ev=event, inner=mode == "inner"):
            return bot._ask_impl(q, route_info=h.tool_route(q), cancel_event=ev, skip_critic=inner)
        out = h.patched(ask)[0]
        assert not ran and len(reqs) == (1 if mode == "refusal" else 2), (mode, out, len(reqs))
        assert out == {"empty": pull._UNABLE, "cancel": brain.CANCEL_LINE,
                       "refusal": "Buna yardımcı olamam.", "inner": ""}[mode], (mode, out)


def main():
    tests = [(name, fn) for name, fn in sorted(globals().items())
             if name.startswith("test_") and callable(fn)]
    failed = 0
    for name, fn in tests:
        try:
            fn()
            print(f"OK   {name}")
        except Exception as exc:  # noqa: BLE001 - report each failing test before exiting nonzero
            failed += 1
            import traceback
            print(f"FAIL {name}: {exc}")
            traceback.print_exc()
    print(f"{len(tests) - failed}/{len(tests)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
