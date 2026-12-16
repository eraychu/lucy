"""A tool-lane round heard while it is written (core/turn/answer_stream.py, 2026-12-16).

Voice turns heard the tool lane's answer only after the whole reply and the whole turn's wrap-up, as one clip. Now a round
that nothing has to read whole first (a tool already ran: no claim review; the critic would not hold it) streams, and each
sentence reaches the speaker the moment it is complete. Every other round keeps the plain call, and the response a voiced
round gives the loop has the plain call's shape.
"""
import importlib.util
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
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_astream_logs_"))

_spec = importlib.util.spec_from_file_location("_astream_hints", ROOT / "tests" / "tool_hints_test.py")
H = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(H)
Call, Msg, fake_jarvis, patched, tool_route = H.Call, H.Msg, H.fake_jarvis, H.patched, H.tool_route

from core import brain as B  # noqa: E402
from core.turn import answer_stream as AS  # noqa: E402

PASS = 0


def check(cond, msg=""):
    global PASS
    assert cond, msg
    PASS += 1


# ---------------------------------------------------------------- a fake streaming provider
def _chunk(content=None, calls=None, finish=None, reasoning=None):
    delta = SimpleNamespace(content=content, tool_calls=calls, reasoning_content=reasoning)
    return SimpleNamespace(id="c1", model="fake", created=1, choices=[SimpleNamespace(delta=delta, finish_reason=finish)])


def _claude_call(n, cid, name, args):
    return SimpleNamespace(index=n, id=cid, type="function", function=SimpleNamespace(name=name, arguments=args))


def chunks_of(msg, step=6, finish=True):
    """Chunks the way the Claude adapter streams: text at once, the calls whole at the end, then the finish."""
    text = msg.content or ""
    out = [_chunk(content=text[i:i + step]) for i in range(0, len(text), step)]
    for n, c in enumerate(msg.tool_calls or ()):
        out.append(_chunk(calls=[_claude_call(n, c.id, c.function.name, c.function.arguments)]))
    if finish:
        out.append(_chunk(finish="tool_calls" if msg.tool_calls else "stop"))
    return out


class Streamer:
    """`client.chat.completions.create`: whole answers without `stream`, chunk iterators with it. `log` records the
    order of what happened: ("chunk", request no) as each chunk is handed out, ("end", n) after the last one."""

    def __init__(self, script, log=None, finish=True):
        self.script, self.log, self.finish, self.reqs = script, log if log is not None else [], finish, []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    def create(self, **kw):
        self.reqs.append(kw)
        n = len(self.reqs)
        msg = self.script(kw, n)
        if not kw.get("stream"):
            return SimpleNamespace(choices=[SimpleNamespace(message=msg)])
        return self._gen(chunks_of(msg, finish=self.finish), n)

    def _gen(self, chunks, n):
        for c in chunks:
            self.log.append(("chunk", n))
            yield c
        self.log.append(("end", n))


# ---------------------------------------------------------------- the module
def test_no_sink_is_the_plain_call():
    s = Streamer(lambda kw, n: Msg("Tamam."))
    resp, heard = AS.create(s, {"messages": []})
    check(heard == [] and resp.choices[0].message.content == "Tamam.", (heard, resp))
    check("stream" not in s.reqs[0], s.reqs)


def test_sentences_are_heard_before_the_reply_ends():
    log = []
    s = Streamer(lambda kw, n: Msg("65536 çıktı. Ekranda duruyor, bakabilirsin."), log)
    sink = []
    resp, heard = AS.create(s, {"messages": []}, lambda t: (sink.append(t), log.append(("say", t))))
    check(heard == ["65536 çıktı.", "Ekranda duruyor, bakabilirsin."], heard)
    check(sink == heard, sink)
    first_say = log.index(("say", "65536 çıktı."))
    check(first_say < log.index(("end", 1)) and ("chunk", 1) in log[first_say + 1:], f"the first sentence came mid-stream: {log}")
    msg = resp.choices[0].message
    check(msg.content == "65536 çıktı. Ekranda duruyor, bakabilirsin." and msg.tool_calls is None, msg)
    check(msg.model_dump(exclude_none=True) == {"role": "assistant", "content": msg.content}, msg.model_dump(exclude_none=True))
    check(s.reqs[0].get("stream") is True, s.reqs)


def test_a_preamble_is_heard_and_its_calls_come_whole():
    s = Streamer(lambda kw, n: Msg("Dosyalara bakıyorum, biraz sürebilir.", [Call("t1", "list_dir", {"path": "C:/x"}),
                                                                           Call("t2", "read_file", {"path": "C:/x/a"})]))
    heard_lines = []
    resp, heard = AS.create(s, {"messages": []}, heard_lines.append)
    check(heard == ["Dosyalara bakıyorum, biraz sürebilir."], heard)
    msg = resp.choices[0].message
    check([(c.id, c.function.name) for c in msg.tool_calls] == [("t1", "list_dir"), ("t2", "read_file")], msg.tool_calls)
    check(msg.tool_calls[0].function.arguments == '{"path": "C:/x"}', msg.tool_calls[0].function.arguments)
    check(resp.choices[0].finish_reason == "tool_calls", resp.choices[0].finish_reason)
    dumped = msg.model_dump(exclude_none=True)
    check(dumped["tool_calls"][1]["function"]["name"] == "read_file" and dumped["content"], dumped)


def test_openai_style_call_pieces_are_joined():
    pieces = [_chunk(content="Bakıyorum."),
              _chunk(calls=[SimpleNamespace(index=0, id="x1", type="function", function=SimpleNamespace(name="web_search", arguments=""))]),
              _chunk(calls=[SimpleNamespace(index=0, id=None, type=None, function=SimpleNamespace(name=None, arguments='{"q": '))]),
              _chunk(calls=[SimpleNamespace(index=0, id=None, type=None, function=SimpleNamespace(name=None, arguments='"kur"}'))]),
              _chunk(reasoning="önce arayayım"), _chunk(finish="tool_calls")]
    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=lambda **kw: iter(pieces))))
    resp, heard = AS.create(client, {"messages": []}, lambda t: None)
    msg = resp.choices[0].message
    check(msg.tool_calls[0].id == "x1" and msg.tool_calls[0].function.arguments == '{"q": "kur"}', msg.tool_calls)
    check(msg.model_dump(exclude_none=True).get("reasoning_content") == "önce arayayım", "thinking text goes back with the calls")


def test_a_call_written_as_text_is_not_said():
    s = Streamer(lambda kw, n: Msg("Hemen bakayım. <list_dir path=\"C:/x\"/> sonra da açarım."))
    resp, heard = AS.create(s, {"messages": []}, lambda t: None)
    check(heard == ["Hemen bakayım."], heard)
    check("<list_dir" in resp.choices[0].message.content, "the loop still sees the markup (one real-call round)")


def test_a_broken_stream_says_no_half_sentence_and_is_asked_again():
    s = Streamer(lambda kw, n: Msg("Bitti ama şu da var"), finish=False)
    said = []
    resp, heard = AS.create(s, {"messages": []}, said.append)
    check(said == [] and heard == [], (said, heard))
    check(len(s.reqs) == 2 and not s.reqs[1].get("stream"), "the round is asked again whole")
    check(resp.choices[0].message.content == "Bitti ama şu da var", resp)


def test_a_stop_ends_the_stream_without_a_retry():
    cancel = threading.Event()
    said = []

    def sink(t):
        said.append(t)
        cancel.set()   # Eray: "dur" while she speaks

    s = Streamer(lambda kw, n: Msg("Bir. İki. Üç."))
    resp, heard = AS.create(s, {"messages": []}, sink, cancel)
    check(said == ["Bir."] and heard == ["Bir."], said)
    check(len(s.reqs) == 1, "no second request after a stop")


def test_the_runaway_fuse_stops_the_voice_not_the_text():
    long_text = " ".join(f"Cümle numarası {i} burada." for i in range(400))
    s = Streamer(lambda kw, n: Msg(long_text), finish=True)
    resp, heard = AS.create(s, {"messages": []}, lambda t: None)
    check(sum(len(h) for h in heard) <= B._SES_KACAK_SINIRI and heard, sum(len(h) for h in heard))
    check(resp.choices[0].message.content == long_text, "the text stays whole for the loop")


def test_a_refusal_has_no_words():
    pieces = [_chunk(content="Bunu"), _chunk(finish="content_filter")]
    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=lambda **kw: iter(pieces))))
    resp, _heard = AS.create(client, {"messages": []}, lambda t: None)
    check(resp.choices[0].message.content == "", resp)


def test_a_whole_answer_client_is_taken_as_is():
    s = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(
        create=lambda **kw: SimpleNamespace(choices=[SimpleNamespace(message=Msg("Tamam."))]))))
    resp, heard = AS.create(s, {"messages": []}, lambda t: None)
    check(heard == [] and resp.choices[0].message.content == "Tamam.", heard)


def test_the_claude_adapter_stream_gives_the_plain_calls_shape():
    """The real Claude adapter conversion (`anthropic_provider._iter_stream`): thinking heartbeats, text at once, the calls
    whole from the final message (its thinking blocks remembered for the next request, as on the plain call)."""
    from core.llm.providers import anthropic_provider as AP

    class Block(SimpleNamespace):
        def to_dict(self, mode="json"):
            return {k: v for k, v in vars(self).items()}

    ev = lambda **k: SimpleNamespace(**k)   # noqa: E731
    text = "Tamam, ikinci dosyaya bakıyorum. Biraz sürebilir."
    events = [ev(type="message_start", message=SimpleNamespace(id="m1", model="claude-x")),
              ev(type="content_block_start", content_block=SimpleNamespace(type="thinking")),
              ev(type="content_block_delta", delta=SimpleNamespace(type="thinking_delta", text="")),
              *[ev(type="content_block_delta", delta=SimpleNamespace(type="text_delta", text=text[i:i + 7]))
                for i in range(0, len(text), 7)]]
    final = SimpleNamespace(stop_reason="tool_use", usage=SimpleNamespace(input_tokens=10, output_tokens=5),
                            content=[Block(type="thinking", thinking="…", signature="sig"), Block(type="text", text=text),
                                     Block(type="tool_use", id="tu1", name="read_file", input={"path": "C:/x/2.txt"})])
    sdk_stream = type("S", (), {"__iter__": lambda self: iter(events), "get_final_message": lambda self: final})()
    chunks = AP._iter_stream(sdk_stream, "claude-x", {"tools": [], "fp": "f"})
    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=lambda **kw: chunks)))
    said = []
    resp, heard = AS.create(client, {"messages": []}, said.append)
    msg = resp.choices[0].message
    check(said == ["Tamam, ikinci dosyaya bakıyorum.", "Biraz sürebilir."] == heard, said)
    check(msg.content == text and resp.choices[0].finish_reason == "tool_calls", msg)
    check([(c.id, c.function.name, c.function.arguments) for c in msg.tool_calls]
          == [("tu1", "read_file", '{"path": "C:/x/2.txt"}')], msg.tool_calls)
    recalled = AP._recall_assistant_entry(["tu1"])
    check(recalled is not None and recalled["blocks"][0]["type"] == "thinking", "thinking blocks kept for the next request")


# ---------------------------------------------------------------- the brain's tool loop
def turn(script, needless=False, **kw):
    """Real `_ask_impl` with a streaming provider; `log` = chunks, ("say", s), ("progress", s), ("tool", name)."""
    log = []
    j, _reqs, ran = fake_jarvis(script)
    s = Streamer(script, log)
    j.client = s
    out, _skill = patched(
        lambda: j._ask_impl("bak", route_info=tool_route("bak"), on_sentence=lambda t: log.append(("say", t)),
                            on_progress=lambda t: log.append(("progress", t)),
                            on_tool_start=lambda n: log.append(("tool", n)), **kw),
        extra=(patch.object(B, "_critic_needless", return_value=needless),))
    return out, log, s.reqs


def _read(kw, n):
    if n == 1:
        return Msg("", [Call("c1", "read_file", {"path": "C:/x/1.txt"})])
    return Msg("Okudum. İçinde bir şey yok.")


def _write(kw, n):
    if n == 1:
        return Msg("", [Call("c1", "write_file", {"path": "C:/x/1.txt", "content": "a"})])
    return Msg("Yazdım. Dosya yerinde.")


def test_brain_the_closing_answer_is_heard_as_it_is_written():
    out, log, reqs = turn(_read)
    check(not reqs[0].get("stream") and reqs[1].get("stream") is True, "first round plain (no tool yet), closing round streamed")
    says = [e[1] for e in log if e[0] == "say"]
    check(says == ["Okudum.", "İçinde bir şey yok."], f"each sentence once: {says}")
    check(log.index(("say", "Okudum.")) < log.index(("end", 2)), f"heard before the reply ended: {log}")
    check(out == "Okudum. İçinde bir şey yok.", out)


def test_brain_a_turn_the_critic_will_judge_is_not_streamed():
    out, log, reqs = turn(_write, needless=False)
    check(not any(r.get("stream") for r in reqs), "the critic needs the whole answer first: plain rounds")
    check([e for e in log if e[0] == "say"] == [("say", "Yazdım."), ("say", "Dosya yerinde.")], log)


def test_brain_a_self_verified_action_streams_and_the_peek_has_no_side_effect():
    seen = []

    def needless(*a, **k):
        seen.append(k.get("peek", False))
        return True

    log = []
    j, _reqs, _ran = fake_jarvis(_write)
    s = Streamer(_write, log)
    j.client = s
    patched(lambda: j._ask_impl("yaz", route_info=tool_route("yaz"), on_sentence=lambda t: log.append(("say", t))),
            extra=(patch.object(B, "_critic_needless", side_effect=needless),))
    check(s.reqs[1].get("stream") is True, "verified actions: the answer is heard as it is written")
    check(seen and seen[0] is True and seen[-1] is False, f"peek before the round, the real ask once at the exit: {seen}")
    check(log.index(("say", "Yazdım.")) < log.index(("end", 2)), log)


def test_brain_a_streamed_preamble_is_its_status_line():
    def script(kw, n):
        if n == 1:
            return Msg("", [Call("c1", "read_file", {"path": "C:/x/1.txt"})])
        if n == 2:
            return Msg("İkinciye de bakıyorum.", [Call("c2", "read_file", {"path": "C:/x/2.txt"})])
        return Msg("İkisi de boş.")

    out, log, reqs = turn(script)
    check(("progress", "İkinciye de bakıyorum.") not in log, f"heard once, not again as a status line: {log}")
    i_pre, i_tool = log.index(("say", "İkinciye de bakıyorum.")), [k for k, e in enumerate(log) if e == ("tool", "read_file")]
    check(len(i_tool) == 2 and i_tool[0] < i_pre < i_tool[1], f"preamble said, then its tool started: {log}")
    check([e[1] for e in log if e[0] == "say"][-1] == "İkisi de boş." and out == "İkisi de boş.", (log, out))


def test_brain_a_turn_with_no_tool_keeps_the_claim_review():
    out, log, reqs = turn(lambda kw, n: Msg("Merhaba, buradayım."))
    check(not any(r.get("stream") for r in reqs), "no tool ran: the claim guard reads the whole answer first")
    check(("say", "Merhaba, buradayım.") in log and out == "Merhaba, buradayım.", log)


# ---------------------------------------------------------------- measurement: what sounded first, what was the answer
def test_latency_an_answer_heard_inside_the_turn_after_a_status_line():
    from core import latency as L

    L.turn_start(src="voice")
    L.status_line()
    L.audio_started()                      # "Bakıyorum." (on_progress status line)
    L.mark_once("first_sentence")          # the answer, streamed while the turn still runs
    L.audio_started()
    marks = dict(L._marks)
    check(L._meta.get("first_audio_kind") == "status" and "answer_audio_at_ms" in marks, (L._meta, marks))
    L.finish()
    check(not L._awaiting, "its answer already sounded: the record is written, not left waiting for the next turn's sound")


def test_latency_a_streamed_status_line_is_relabelled():
    from core import latency as L

    L.turn_start(src="voice")
    L.mark_once("first_sentence")          # a streamed round's sentence...
    L.audio_started()                      # ...sounded, labelled "answer"
    L.streamed_status()                    # ...its round went on to call tools: it was a status line
    check(L._meta.get("first_audio_kind") == "status" and "first_sentence_at_ms" not in L._marks, (L._meta, L._marks))
    L.mark_once("first_sentence")          # the real answer
    L.audio_started()
    check("answer_audio_at_ms" in L._marks, L._marks)
    L.finish()
    check(not L._awaiting, "written at once")


# ---------------------------------------------------------------- the dialog loop speaks a work turn's answer
def test_loop_speaks_tool_answers_and_closes_a_status_stream():
    src = (ROOT / "mind" / "dialog_loop.py").read_text(encoding="utf-8")
    body = src[src.index("        def on_sentence(sentence):"):src.index("        def _turn_is_hers():")]
    check('if mode["tool"]:\n                return' not in body, "tool-lane sentences are spoken, not dropped")
    at = src.index("        def on_tool_start(tool_name):")
    tool = src[at:src.index("        on_approval = _queued_approval(", at)]
    check('state["streamed"] = False' in tool and "speaker.end_stream()" in tool, "a streamed status line ends when a tool starts")
    check('if heard and mode["tool"] and not state["streamed"]:' in src, "a cut answer stream is decided on like a chat answer")


def main():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
    print(f"ANSWER STREAM TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
