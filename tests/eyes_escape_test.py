"""Live review 2026-12-08 (FINDINGS C1/C2): the chat lane reaches her hands by itself, and a screen look is her own eyes.

1. Chat lane: the stream carries ONE tiny tool (`need_hands`); when she calls it the SAME turn continues on the tool lane
   once (full tool list, tool prompt), what she already said aloud is kept as a fact (no repeat) and saved, the lane
   listener hears "tool", nothing is spoken twice. No word of hers decides it.
2. Eyes: for a brain that takes images `see_screen` puts the picture itself into the tool result (image block, sized for
   the model's tier, grid kept); text description is only the fallback (no image-capable brain, nobody collecting).
3. A picture lives only in its turn; older ones inside a turn become a one-line note; other providers never see one.
Fakes only: no network, no real screen.
"""
import base64
import importlib.util
import io
import json
import os
import sys
import time
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="eyes_escape_logs_"))
os.environ.setdefault("JARVIS_TURN_LOOK_TREE_FACT", "0")   # these tests do not read the real desktop's control tree (tests/look_ahead_test.py covers the fact)

_spec = importlib.util.spec_from_file_location("_eyes_hints", ROOT / "tests" / "tool_hints_test.py")
H = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(H)
Call, Msg, fake_jarvis, patched = H.Call, H.Msg, H.fake_jarvis, H.patched

from PIL import Image  # noqa: E402

from core.llm.providers import anthropic_provider as AP  # noqa: E402
from core.turn import chat_escape, eyes  # noqa: E402

ASK = "Bak buldum Reflection Quality bak hangisini seçiyim"
FINAL = "Reflection Quality için Yüksek seçili görünüyor, onu Orta yap."


def _chat_lane_tools():
    """The chat-lane request's tool names: the one escape; under `prompt.lean` her read-only pull hands ride beside it (intentional,
    core/turn/pull.py). The off pass keeps today's exact list."""
    from core.turn import lean_context, pull
    return ["need_hands"] + ([d["function"]["name"] for d in pull.definitions()] if lean_context.enabled() else [])


def _chunk(content=None, calls=None):
    delta = SimpleNamespace(content=content, tool_calls=calls)
    return SimpleNamespace(choices=[SimpleNamespace(delta=delta)])


def _escape_call():
    return [SimpleNamespace(id="toolu_esc", function=SimpleNamespace(name="need_hands", arguments="{}"))]


def _chat_route():
    from core.router import IntentType

    return {"intent": IntentType.CHAT, "needs_tools": False, "query": ASK}


def _escalating_jarvis(stream_chunks, tool_script=None):
    """Real `_ask_impl` + the real chat-lane stream; the chat stream yields `stream_chunks`, later requests are the tool lane."""
    from core.brain import Jarvis

    j, reqs, ran = fake_jarvis(tool_script or (lambda kw, n: Msg(FINAL)))
    tool_create = j.client.chat.completions.create

    def create(**kw):
        if kw.get("stream"):
            reqs.append(kw)
            return iter(stream_chunks)
        return tool_create(**kw)

    j.client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    j._stream_completion = lambda *a, **k: Jarvis._stream_completion(j, *a, **k)
    return j, reqs, ran


def _ask(j, spoken, lanes, **kw):
    return patched(lambda: j._ask_impl(ASK, route_info=_chat_route(), on_sentence=spoken.append, skip_critic=True,
                                       on_lane=lambda lane: lanes.append(lane) or True, **kw))


def _system_text(req):
    return " ".join(str(m.get("content")) for m in req["messages"] if m.get("role") == "system")


def test_chat_lane_carries_the_one_escape_and_the_true_fact():
    j, reqs, _ran = _escalating_jarvis([_chunk("Tamam. "), _chunk("Şunu söyleyeyim.")])
    spoken, lanes = [], []
    out, _ = _ask(j, spoken, lanes)
    assert len(reqs) == 1 and reqs[0].get("stream"), reqs
    assert [t["function"]["name"] for t in reqs[0]["tools"]] == _chat_lane_tools() and reqs[0]["tool_choice"] == "auto"
    assert spoken == ["Tamam.", "Şunu söyleyeyim."] and out == "Tamam. Şunu söyleyeyim." and not lanes, (spoken, lanes)
    system = _system_text(reqs[0])
    assert "need_hands" in system and "araç kullanamazsın" not in system


def test_escape_without_words_continues_on_the_tool_lane_once():
    j, reqs, ran = _escalating_jarvis([_chunk(None, _escape_call())])
    spoken, lanes = [], []
    out, save = _ask(j, spoken, lanes)
    chat_reqs = [r for r in reqs if r.get("stream")]
    tool_reqs = [r for r in reqs if not r.get("stream")]
    assert len(chat_reqs) == 1 and len(tool_reqs) == 1, (len(chat_reqs), len(tool_reqs))
    names = {t["function"]["name"] for t in tool_reqs[0]["tools"]}
    assert "need_hands" not in names and len(names) == len(j.tool_definitions), "full list, no escape"
    system = _system_text(tool_reqs[0])
    assert "need_hands" not in system, "the tool prompt replaces the chat-lane line"
    assert lanes == ["tool"], lanes
    assert spoken == [FINAL] and out == FINAL, (spoken, out)
    assert "BU TURDA ZATEN" not in system, "nothing was said aloud, so no note"
    assert tool_reqs[0]["messages"][0]["role"] == "system"


def test_escape_after_words_keeps_them_as_a_fact_and_does_not_repeat():
    j, reqs, _ran = _escalating_jarvis([_chunk("Bir bakayım. "), _chunk(None, _escape_call())])
    spoken, lanes = [], []
    out, _ = _ask(j, spoken, lanes)
    tool_reqs = [r for r in reqs if not r.get("stream")]
    assert len(tool_reqs) == 1 and lanes == ["tool"], (len(tool_reqs), lanes)
    system = _system_text(tool_reqs[0])
    assert "[BU TURDA ZATEN SÖYLEDİN]" in system and "Bir bakayım." in system, system[-600:]
    assert spoken == ["Bir bakayım.", FINAL], spoken   # her words once, then the tool lane's answer; never twice
    assert out == FINAL, out


def test_a_tool_call_written_as_text_reaches_for_her_hands():
    """2026-12-15 (Eray: DeepSeek's tool text showed in her replies and nothing was done): a call written as text in
    the chat stream (DSML, a tag named after a tool, any angle tag) is never said; her words before it stand and the
    turn goes on in the tool lane once, like a real `need_hands` call."""
    for leak in ("<｜DSML｜ calls>\n<｜DSML｜ invoke name=\"list_dir\">", "<list_dir>\n<path>C:\\x</path>\n</list_dir>",
                 "<need_hands/>", "<windows></windows>", "<tool_call>need_hands</tool_call>"):
        j, reqs, _ran = _escalating_jarvis([_chunk("Bir bakayım. "), _chunk(leak[:7]), _chunk(leak[7:])])
        spoken, lanes = [], []
        out, _ = _ask(j, spoken, lanes)
        tool_reqs = [r for r in reqs if not r.get("stream")]
        assert len(tool_reqs) == 1 and lanes == ["tool"], (leak, len(tool_reqs), lanes)
        assert spoken == ["Bir bakayım.", FINAL] and out == FINAL, (leak, spoken, out)
        assert not any("<" in s for s in spoken), (leak, spoken)


def test_the_tool_lane_gives_a_text_call_one_real_round():
    """In the tool lane a call written as text ran nothing: one more round with that fact, then the real call runs."""
    def script(kw, n):
        if n == 2:   # request 1 is the chat stream
            return Msg("Klasöre bakıyorum.\n<｜DSML｜ calls>\n<｜DSML｜ invoke name=\"read_file\">")
        if n == 3:
            return Msg("", [Call("c2", "read_file", {"path": "C:/x/a.txt"})])
        return Msg(FINAL)

    j, reqs, ran = _escalating_jarvis([_chunk(None, _escape_call())], tool_script=script)
    spoken, lanes = [], []
    out, _ = _ask(j, spoken, lanes)
    tool_reqs = [r for r in reqs if not r.get("stream")]
    assert [n for n, _a in ran] == ["read_file"], ran
    second = " ".join(str(m.get("content")) for m in tool_reqs[1]["messages"])
    assert "metin olarak yazdın" in second and "DSML" not in second, second[-400:]
    assert out == FINAL and not any("DSML" in s for s in spoken), (out, spoken)


def test_escape_saves_what_was_said_and_the_user_word_once():
    j, _reqs, _ran = _escalating_jarvis([_chunk("Bir bakayım. "), _chunk(None, _escape_call())])
    spoken, lanes = [], []
    from core import brain as B

    def run():
        with patch.object(B, "_after_lucy_reply"), patch.object(B, "remember_reply"),                 patch.object(B, "save_message") as sm:
            j._ask_impl(ASK, route_info=_chat_route(), on_sentence=spoken.append,
                        on_lane=lambda lane: lanes.append(lane) or True)
        return sm

    sm, _ = patched(run)
    calls = [c.args[:2] for c in sm.call_args_list if len(c.args) > 1]
    assert [c for c in calls if c[0] == "user"] == [("user", ASK)], calls
    assert calls.index(("assistant", "Bir bakayım.")) < calls.index(("assistant", FINAL)), calls


def test_said_note_is_a_fact_not_an_instruction():
    """live review 2026-12-08 (note): the note states what she said aloud, word for word, and when; it tells her nothing to do."""
    from datetime import datetime

    note = chat_escape.said_note("Bir bakayım,   Eray.", now=datetime(2026, 12, 8, 11, 32))
    assert note.startswith("[BU TURDA ZATEN SÖYLEDİN]") and "«Bir bakayım, Eray.»" in note and "saat 11:32" in note, note
    assert "o duydu" in note, note
    for order in ("tekrar etme", "devam et", "işi yap", "etme;"):
        assert order not in note, f"an instruction crept back into the fact: {order!r}"
    assert chat_escape.said_note("") == "" and chat_escape.said_note("   ") == ""
    unseen = chat_escape.unshown_note("Bir  bakayım.")
    assert unseen.startswith("[BU TURDA YAZDIN AMA GÖSTERİLMEDİ]") and "«Bir bakayım.»" in unseen and chat_escape.unshown_note(" ") == ""


def test_escape_remembers_the_spoken_line_with_its_tags_once():
    """live review 2026-12-08 (note): the line she spoke before the escape is a spoken reply like any other: `remember_reply`
    gets it once (raw, with its `[tavir:]` stance), the final answer's own call is separate."""
    j, _reqs, _ran = _escalating_jarvis([_chunk("Bir bakayım. [tavir: merakli] "), _chunk(None, _escape_call())])
    spoken, lanes = [], []
    from core import brain as B

    def run():
        with patch.object(B, "_after_lucy_reply"), patch.object(B, "remember_reply") as rr, \
                patch.object(B, "save_message"):
            j._ask_impl(ASK, route_info=_chat_route(), on_sentence=spoken.append,
                        on_lane=lambda lane: lanes.append(lane) or True)
        return rr

    rr, _ = patched(run)
    pre = [c for c in rr.call_args_list if c.args and c.args[0] == "Bir bakayım."]
    assert len(pre) == 1, rr.call_args_list
    assert "[tavir: merakli]" in str(pre[0].kwargs.get("raw")), pre[0]
    tagged = [c for c in rr.call_args_list if "[tavir: merakli]" in str(c.kwargs.get("raw"))]
    assert len(tagged) == 1, f"her stance tag reaches its owner once, not again with the final answer: {rr.call_args_list}"
    assert any(c.args and c.args[0] == FINAL for c in rr.call_args_list), "the final answer is remembered on its own"


def test_the_typed_chat_call_carries_the_same_escape_and_the_promise_is_true():
    """A9 (live review 2026-12-08): the typed / API chat call (no sentence stream) carries the same one `need_hands` tool as the
    spoken stream, so its prompt keeps the promise (CHAT_LANE_LINE); no chat request promises hands without carrying the tool."""
    from core.brain_context import CHAT_LANE_LINE, CHAT_LANE_LINE_NO_ESCAPE
    from core.turn import lean_context
    if lean_context.enabled():   # lean: the same promise, plus her pull hands as a fact (intentional; core/turn/lean_context)
        CHAT_LANE_LINE = lean_context.chat_lane_line(True)

    j, reqs, _ran = fake_jarvis(lambda kw, n: Msg("Merhaba."))
    out, _ = patched(lambda: j._ask_impl(ASK, route_info=_chat_route(), skip_critic=True))
    system = _system_text(reqs[0])
    assert len(reqs) == 1 and out == "Merhaba.", (len(reqs), out)
    assert [t["function"]["name"] for t in reqs[0]["tools"]] == _chat_lane_tools() and reqs[0]["tool_choice"] == "auto"
    assert chat_escape.is_escape_only(reqs[0]["tools"]), "the provider takes the escape-only (cached chat) branch"
    from core import model_policy

    assert model_policy.pure_conversation(reqs[0]), "still the plain conversation lane for the model policy"
    assert CHAT_LANE_LINE in system and CHAT_LANE_LINE_NO_ESCAPE not in system
    # the streaming chat call: the same promise + the same tool
    js, sreqs, _ = _escalating_jarvis([_chunk("Tamam.")])
    _ask(js, [], [])
    assert sreqs[0]["tools"] == reqs[0]["tools"] and sreqs[0]["tool_choice"] == reqs[0]["tool_choice"]
    ssystem = _system_text(sreqs[0])
    assert CHAT_LANE_LINE in ssystem and CHAT_LANE_LINE_NO_ESCAPE not in ssystem


def _typed_jarvis(first, answer=FINAL):
    """Typed / API turn: request 1 is the chat call (answers `first`); later requests are the tool lane's (answer `answer`)."""
    return fake_jarvis(lambda kw, n: first if n == 1 else Msg(answer))


def _typed_ask(j, lanes, **kw):
    from core import brain as B

    def run():
        with patch.object(B, "_after_lucy_reply"), patch.object(B, "remember_reply") as rr, \
                patch.object(B, "save_message") as sm:
            out = j._ask_impl(ASK, route_info=_chat_route(), on_lane=lambda lane: lanes.append(lane) or True, **kw)
        return out, sm, rr

    return patched(run)[0]


def test_typed_escape_continues_on_the_tool_lane_once_and_keeps_her_words_as_a_fact():
    """A9: typed "ekrana bak" on a chat-routed turn: `need_hands` -> the same turn goes on in the tool lane (full list, tool
    prompt, "tool" heard once). Her words beside the call were never shown: a fact for the tool lane, not saved, not shown."""
    j, reqs, _ran = _typed_jarvis(Msg("Bir bakayım.", [Call("e1", "need_hands", {})]))
    lanes = []
    out, sm, rr = _typed_ask(j, lanes)
    assert len(reqs) == 2, len(reqs)
    assert [t["function"]["name"] for t in reqs[0]["tools"]] == _chat_lane_tools()
    names = {t["function"]["name"] for t in reqs[1]["tools"]}
    assert "need_hands" not in names and len(names) == len(j.tool_definitions), "full list, no escape"
    system = _system_text(reqs[1])
    assert "need_hands" not in system, "the tool prompt replaces the chat-lane line"
    assert "[BU TURDA YAZDIN AMA GÖSTERİLMEDİ]" in system and "Bir bakayım." in system and "ZATEN SÖYLEDİN" not in system
    assert lanes == ["tool"] and out == FINAL, (lanes, out)
    calls = [c.args[:2] for c in sm.call_args_list if len(c.args) > 1]
    assert calls.count(("user", ASK)) == 1, calls
    assert [c for c in calls if c[0] == "assistant"] == [("assistant", FINAL)], "no double save; the unseen words are not saved"
    assert [c.args[0] for c in rr.call_args_list if c.args] == [FINAL], rr.call_args_list


def test_typed_escape_without_words_makes_no_note():
    j, reqs, _ran = _typed_jarvis(Msg("", [Call("e1", "need_hands", {})]))
    lanes = []
    out, _sm, _rr = _typed_ask(j, lanes)
    assert len(reqs) == 2 and lanes == ["tool"] and out == FINAL
    assert "BU TURDA" not in _system_text(reqs[1])


def test_typed_escape_with_understanding_ok_runs_with_an_unknown_scope():
    """The same safety path as the stream: an addressed understanding lets the escape through, the scope is marked unknown."""
    from core.turn import provenance

    M = H.M
    j, reqs, _ran = _typed_jarvis(Msg("", [Call("e1", "need_hands", {})]))
    lanes = []
    with patch.object(provenance, "mark_scope_unknown") as unknown:
        out, _sm, _rr = _typed_ask(j, lanes, anlam_box=M.box(M.A(), ready=True))
    assert len(reqs) == 2 and lanes[-1] == "tool" and out == FINAL, (len(reqs), lanes, out)
    assert unknown.called, "no decided scope: marked unknown for the red-line gate"


def test_typed_escape_is_ignored_when_the_understanding_says_not_for_her_or_has_not_come():
    from core.turn import lane

    M = H.M
    # not for her: nothing said, no assistant line saved, no tool lane
    j, reqs, _ran = _typed_jarvis(Msg("Bir bakayım.", [Call("e1", "need_hands", {})]))
    lanes = []
    out, sm, _rr = _typed_ask(j, lanes, anlam_box=M.box(M.A(kime="baska"), ready=True))
    assert out == "" and len(reqs) == 1 and "tool" not in lanes, (out, len(reqs), lanes)
    assert not [c for c in sm.call_args_list if c.args and c.args[0] == "assistant"], sm.call_args_list   # (his typed word is saved at plan time, as before)
    # understanding failed / never arrives: her words stand as a chat answer, hands stay shut
    for box in (M.box(None, ready=True), M.box(ready=False)):
        j, reqs, _ran = _typed_jarvis(Msg("Şunu söyleyeyim.", [Call("e1", "need_hands", {})]))
        lanes = []
        with patch.object(lane, "SETTLE_WAIT_SEC", 0.05), patch.object(lane, "TEXT_WAIT_SEC", 0.05):
            out, sm, _rr = _typed_ask(j, lanes, anlam_box=box)
        assert out == "Şunu söyleyeyim." and len(reqs) == 1 and "tool" not in lanes, (out, len(reqs), lanes)
        saved = [c.args[:2] for c in sm.call_args_list if len(c.args) > 1]
        assert saved.count(("user", ASK)) == 1 and saved.count(("assistant", "Şunu söyleyeyim.")) == 1, saved
    # no words and no hands: she still answers (the closed retry), no tool list on it, never a silent tool turn
    j, reqs, _ran = fake_jarvis(lambda kw, n: Msg("", [Call("e1", "need_hands", {})]) if n == 1 else Msg("Anlayamadım."))
    lanes = []
    with patch.object(lane, "SETTLE_WAIT_SEC", 0.05), patch.object(lane, "TEXT_WAIT_SEC", 0.05):
        out, _sm, _rr = _typed_ask(j, lanes, anlam_box=M.box(None, ready=True))
    assert out == "Anlayamadım." and len(reqs) == 2 and "tool" not in lanes and not reqs[1].get("tools"), (out, lanes)


def test_typed_chat_without_a_call_is_one_request_and_a_refused_lane_ends_the_turn():
    j, reqs, _ran = _typed_jarvis(Msg("Merhaba."))
    out, sm, _rr = _typed_ask(j, [])
    assert out == "Merhaba." and len(reqs) == 1
    calls = [c.args[:2] for c in sm.call_args_list if len(c.args) > 1]
    assert calls.count(("assistant", "Merhaba.")) == 1, calls
    j, reqs, _ran = _typed_jarvis(Msg("Bir bakayım.", [Call("e1", "need_hands", {})]))
    out, _ = patched(lambda: j._ask_impl(ASK, route_info=_chat_route(), skip_critic=True, on_lane=lambda lane: False))
    assert out == "" and len(reqs) == 1, "no tool-lane request after a refused lane"


def test_speculative_stream_then_escape_speaks_once_and_goes_to_the_tool_lane():
    """The voice path: understanding is not ready when the chat stream starts (LaneGate), says "chat" later; she reaches
    for her hands anyway. Her first words are spoken once, the tool lane answers, the lane listener hears "tool"."""
    from core.brain import Jarvis

    M = H.M
    b = M.box(ready=False)
    j, reqs, _ran = fake_jarvis(lambda kw, n: Msg(FINAL))
    tool_create = j.client.chat.completions.create

    def chunks():
        b["anlam"] = M.A()   # understanding lands during the stream: a chat turn
        b["ev"].set()
        yield _chunk("Bir bakayım. ")
        yield _chunk(None, _escape_call())

    def create(**kw):
        if kw.get("stream"):
            reqs.append(kw)
            return chunks()
        return tool_create(**kw)

    j.client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    j._stream_completion = lambda *a, **k: Jarvis._stream_completion(j, *a, **k)
    spoken, lanes = [], []
    out, _ = patched(lambda: j._ask_impl(ASK, on_sentence=spoken.append, voice_mode=True, anlam_box=b, skip_critic=True,
                                         on_lane=lambda lane: lanes.append(lane) or True))
    tool_reqs = [r for r in reqs if not r.get("stream")]
    assert len([r for r in reqs if r.get("stream")]) == 1 and len(tool_reqs) == 1, len(reqs)
    assert spoken == ["Bir bakayım.", FINAL] and out == FINAL, (spoken, out)
    assert lanes[-1] == "tool" and "chat" in lanes, lanes
    assert "[BU TURDA ZATEN SÖYLEDİN]" in _system_text(tool_reqs[0])


def _late_voice_turn(then, land, spoken_text="Tamam, gizleniyorum.", probe=None, accept=True):
    """The voice path where the understanding misses its wait: the first sentence times out in `LaneGate` (provisional chat,
    spoken), she calls `need_hands` (`then`), and only AFTER the stream the understanding lands (`land` fills the box)."""
    from core import brain as B
    from core.brain import Jarvis
    from core.turn import lane

    M = H.M
    b = M.box(ready=False)
    j, reqs, _ran = fake_jarvis(lambda kw, n: Msg(FINAL))
    tool_create = j.client.chat.completions.create

    def chunks():
        yield _chunk(spoken_text + " ")
        if then:
            yield _chunk(None, _escape_call())
        b["anlam"] = land()   # the understanding lands after the stream (took 3-4 s on 2026-12-08; the wait is 3 s)
        b["ev"].set()

    def create(**kw):
        if kw.get("stream"):
            reqs.append(kw)
            return chunks()
        return tool_create(**kw)

    j.client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    j._stream_completion = lambda *a, **k: Jarvis._stream_completion(j, *a, **k)
    spoken, lanes = [], []
    if probe is not None:
        probe["j"] = j   # for tests that look at the learn queue

    def run():
        with patch.object(lane, "SPEAK_WAIT_SEC", 0.05), patch.object(B, "_after_lucy_reply"), \
                patch.object(B, "remember_reply") as rr, patch.object(B, "save_message") as sm:
            out = j._ask_impl(ASK, on_sentence=spoken.append, voice_mode=True, anlam_box=b,
                              on_lane=lambda ln: lanes.append(ln) or (accept(ln) if callable(accept) else accept))
        return out, rr, sm

    (out, rr, sm), _ = patched(run)
    saved = [c.args[:2] for c in sm.call_args_list if len(c.args) > 1]
    return out, spoken, lanes, reqs, saved, rr


def test_late_unclear_understanding_after_speech_records_what_she_said_once():
    """2026-12-08 22:17, "Yayında gizlen.": the understanding came after the 3 s wait and read the words as unclear. She had
    already spoken and called `need_hands`; the turn used to end as `""`: nothing recorded, nothing asked. Now her spoken
    words are the turn's recorded chat answer (once, history + memory), the hands stay shut, the tool lane never starts."""
    M = H.M
    out, spoken, lanes, reqs, saved, rr = _late_voice_turn(
        True, lambda: M.A(guven=0.6, netlestir="Hangi yayın?", hedefler=[M.H("diger", "gizlen", "yayın")]))
    assert spoken == ["Tamam, gizleniyorum."], spoken   # spoken once
    assert out == "Tamam, gizleniyorum.", out           # the loop prints it / sends it to the phone; never voices it twice
    assert not [r for r in reqs if not r.get("stream")] and "tool" not in lanes, (lanes, len(reqs))
    assert saved.count(("user", ASK)) == 1 and saved.count(("assistant", "Tamam, gizleniyorum.")) == 1, saved
    assert rr.call_count == 1 and rr.call_args.args[0] == "Tamam, gizleniyorum.", rr.call_args_list


def test_late_unclear_without_hands_is_a_normal_recorded_answer():
    M = H.M
    out, spoken, lanes, reqs, saved, rr = _late_voice_turn(
        False, lambda: M.A(guven=0.6, netlestir="Hangi yayın?", hedefler=[M.H("diger", "gizlen", "yayın")]))
    assert out == "Tamam, gizleniyorum." and spoken == ["Tamam, gizleniyorum."], (out, spoken)
    assert saved.count(("user", ASK)) == 1 and saved.count(("assistant", "Tamam, gizleniyorum.")) == 1, saved


def test_late_not_for_her_after_speech_records_what_was_said_but_opens_no_hands():
    """What she really said aloud is never dropped, but a late "not for her" verdict never opens her hands."""
    M = H.M
    for then in (True, False):   # with `need_hands` (verdict "ignore") and without (the plain late chat path)
        probe = {}
        out, spoken, lanes, reqs, saved, rr = _late_voice_turn(then, lambda: M.A(kime="baska", guven=0.9), probe=probe)
        assert out == "Tamam, gizleniyorum." and spoken == ["Tamam, gizleniyorum."], (then, out, spoken)
        assert not [r for r in reqs if not r.get("stream")] and "tool" not in lanes, (lanes, len(reqs))
        assert saved.count(("assistant", "Tamam, gizleniyorum.")) == 1, saved
        # security review 2026-12-12: words that were not said to her are not Eray's `user` row and are never learned from
        assert not [s for s in saved if s[0] == "user"], (then, saved)
        assert probe["j"]._learn_queue.empty(), "overheard words must not reach the learn step"
        assert rr.call_count == 1 and rr.call_args.args[0] == "Tamam, gizleniyorum.", rr.call_args_list   # her own line is remembered


def test_late_escalating_verdict_with_need_hands_keeps_what_she_said_and_goes_on():
    """Review T6 M1: the late understanding is a quick action (media: its plan IS the tool lane) while she had called
    `need_hands`: the verdict is "ignore", but the understanding's own escalation wins. The turn goes on in the tool lane,
    what she said stays recorded once and a fact for the tool lane; it never ends as `""` (the 2026-12-08 incident again)."""
    from core.understanding.turn import decide_turn

    M = H.M
    land = lambda: M.A(hizli_eylem=[{"ad": "ses_kis"}])   # noqa: E731
    assert decide_turn(land()) == "hizli"
    for then in (True, False):   # with and without her own escape: the same turn
        out, spoken, lanes, reqs, saved, rr = _late_voice_turn(then, land)
        tool_reqs = [r for r in reqs if not r.get("stream")]
        assert len(tool_reqs) == 1 and lanes[-1] == "tool", (then, len(tool_reqs), lanes)
        assert out == FINAL and spoken == ["Tamam, gizleniyorum.", FINAL], (then, out, spoken)
        assert saved.count(("assistant", "Tamam, gizleniyorum.")) == 1 and saved.count(("user", ASK)) == 1, (then, saved)
        assert "[BU TURDA ZATEN SÖYLEDİN]" in _system_text(tool_reqs[0]), then
        assert any(c.args[0] == "Tamam, gizleniyorum." for c in rr.call_args_list), (then, rr.call_args_list)


def test_empty_chat_stream_opens_hands_only_on_the_understandings_word():
    """Review T6 M2: an empty chat stream (nothing said, no escape, no escalation) used to fall into the tool lane with no
    verdict at all: overheard words got hands and became Eray's row + learning. Now it is like every other tool entry."""
    M = H.M
    # not for her: nothing happens, nothing is saved, nothing learned
    probe = {}
    out, spoken, lanes, reqs, saved, rr = _late_voice_turn(False, lambda: M.A(kime="baska", guven=0.9), spoken_text="", probe=probe)
    assert out == "" and not [r for r in reqs if not r.get("stream")] and "tool" not in lanes, (out, lanes, len(reqs))
    assert saved == [] and probe["j"]._learn_queue.empty(), saved
    # words for her but unclear: no hands, only his row (the loop asks the question afterwards)
    out, spoken, lanes, reqs, saved, rr = _late_voice_turn(
        False, lambda: M.A(guven=0.6, netlestir="Hangi yayın?", hedefler=[M.H("diger", "gizlen", "yayın")]), spoken_text="")
    assert out == "" and not [r for r in reqs if not r.get("stream")] and "tool" not in lanes, (out, lanes, len(reqs))
    assert saved == [("user", ASK)], saved
    # Only an answerable turn may recover. Lean retries with tools closed.
    from core.turn import lean_context, pull
    out, spoken, lanes, reqs, saved, rr = _late_voice_turn(False, lambda: M.A(), spoken_text="")
    if lean_context.enabled():
        assert out == pull._UNABLE and spoken == [out] and saved.count(("user", ASK)) == 1, (out, spoken, saved)
        assert len(reqs) == 2 and all(r.get("stream") for r in reqs) and reqs[-1]["tool_choice"] == "none"
        assert "tool" not in lanes
        return
    assert len([r for r in reqs if not r.get("stream")]) == 1 and lanes[-1] == "tool", (lanes, len(reqs))
    assert out == FINAL and saved.count(("user", ASK)) == 1, (out, saved)


def test_unclear_addressee_words_are_never_his_row_in_either_path():
    """Review T6 other 2: one rule for "not his to record" (`chat_escape.foreign_words`, the overheard rule): spoken words the
    understanding did not read as hers (`kime` not "lucy", confident or not) are never HIS `user` row and never learned; her own
    spoken line is recorded. (T6b SF1: when she answered words of UNCLEAR addressee, the row IS saved, but marked with the
    addressee fact: `test_answering_words_of_unclear_addressee_...`.) The error path (`_addressed_to_lucy`) answers the same.
    Typed / phone text is always hers."""
    from core.turn import lane

    M = H.M
    unclear = lambda: M.A(kime="belirsiz", guven=0.8)   # noqa: E731 — decide_turn says "cevap": a full turn
    probe = {}
    out, spoken, lanes, reqs, saved, rr = _late_voice_turn(False, unclear, probe=probe)
    marked = [r for r in saved if r[0] == "user"]
    assert out == "Tamam, gizleniyorum." and ("assistant", "Tamam, gizleniyorum.") in saved, (out, saved)
    assert ("user", ASK) not in saved and len(marked) == 1 and marked[0][1].endswith(ASK) and "emin değildi" in marked[0][1], saved
    assert probe["j"]._learn_queue.empty(), "unclear-addressee words are not learned from"
    assert rr.call_count == 1, rr.call_args_list   # her own line is remembered
    # the pure predicate and the error path agree
    assert chat_escape.foreign_words(unclear()) and chat_escape.foreign_words(M.A(kime="baska", guven=0.9))
    assert chat_escape.foreign_words(M.A(kime="baska", guven=0.3)), "low-confidence 'other' is still not clearly his"
    assert not chat_escape.foreign_words(M.A()) and not chat_escape.foreign_words(None)
    from perception import remote_input

    remote_input.reset_channels_for_tests()
    remote_input._note_channel("yazdığım söz", "qt")
    assert not chat_escape.foreign_words(unclear(), "yazdığım söz"), "typed text is always hers"
    remote_input.note_voice_input()   # the latest input is his voice again
    assert chat_escape.foreign_words(unclear(), "konuştuğum söz")
    remote_input.reset_channels_for_tests()
    for anlam, hers in ((unclear(), False), (M.A(kime="baska", guven=0.3), False), (M.A(), True)):
        g = lane.LaneGate(lane.OpenGate(lambda s: None), M.box(anlam, ready=True), deadline=0.0, plan_fn=lambda a: None)
        assert lane._addressed_to_lucy(g) is hers, (anlam.kime, hers)


def test_late_follow_up_answer_closes_its_question_only_when_the_turn_proceeds():
    """Review T6 other 1: the late understanding's plan only LOOKS at a pending clarification (`peek`); the question closes
    when the lane listener accepted the turn that continues the job. A refused / dropped turn leaves it open."""
    from core.mind import commitments as C, pending as PE

    M = H.M
    for accept_tool in (False, True):
        C.reset_for_tests(str(Path(tempfile.mkdtemp(prefix="late_followup_")) / "c.json"))
        PE.reset_for_tests()
        item = C.on_turn_done("raporu sil", "Hangisini sileyim?", [], lane="tool")
        qid = item["soru_id"]
        land = lambda: M.A(anlam="ilkini", bekleyen_sorular=[{"soru_id": qid, "ilgili": True, "eray_ne_diyor": "ilkini"}])  # noqa: E731
        out, spoken, lanes, reqs, saved, rr = _late_voice_turn(False, land, accept=lambda ln: ln != "tool" or accept_tool)
        tool_reqs = [r for r in reqs if not r.get("stream")]
        status = PE.get(qid).status
        assert (status != "acik") == accept_tool, (accept_tool, status, lanes)
        assert len(tool_reqs) == (1 if accept_tool else 0), (accept_tool, len(tool_reqs))
        # what she said aloud is recorded once either way (a refused tool lane no longer drops it)
        assert saved.count(("assistant", "Tamam, gizleniyorum.")) == 1, (accept_tool, saved)


def test_cancelled_plain_chat_saves_exactly_what_was_said():
    """Review T6 S2: a barge-in / stop mid-stream: the record is what passed the gate, not the whole generated stream."""
    import threading

    from core import brain as B
    from core.brain import Jarvis
    from core.turn import lane

    M = H.M
    for spoken_before_cancel in (True, False):
        b = M.box(M.A(), ready=True)
        cancel = threading.Event()
        j, reqs, _ran = fake_jarvis(lambda kw, n: Msg(FINAL))

        def chunks():
            # the first sentence (if any) is handed to the speaker; the rest of it is still a half sentence in the buffer
            yield _chunk("Bir. Hiç duyulmayan" if spoken_before_cancel else "Hiç duyulmayan")
            cancel.set()   # the stop arrives: the half sentence is never voiced, but it is in the model's stream text
            yield _chunk(" cümle. ")

        def create(**kw):
            if kw.get("stream"):
                reqs.append(kw)
                return chunks()
            return None

        j.client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
        j._stream_completion = lambda *a, **k: Jarvis._stream_completion(j, *a, **k)
        spoken = []

        def run():
            with patch.object(lane, "SPEAK_WAIT_SEC", 0.05), patch.object(B, "_after_lucy_reply"), \
                    patch.object(B, "remember_reply") as rr, patch.object(B, "save_message") as sm:
                j._ask_impl(ASK, on_sentence=lambda s: spoken.append(s) if not cancel.is_set() else None, voice_mode=True,
                            anlam_box=b, cancel_event=cancel, on_lane=lambda ln: True)
            return rr, sm

        (rr, sm), _ = patched(run)
        saved = [c.args[:2] for c in sm.call_args_list if len(c.args) > 1]
        assistant = [s[1] for s in saved if s[0] == "assistant"]
        assert "Hiç duyulmayan" not in " ".join(assistant), (spoken_before_cancel, saved)
        assert assistant == (["Bir."] if spoken_before_cancel else []), (spoken_before_cancel, saved)
        assert saved.count(("user", ASK)) == 1, (spoken_before_cancel, saved)


def test_cancel_before_a_late_not_for_her_understanding_saves_no_user_row():
    """T6b SF4: a barge-in / stop that cancels the stream BEFORE the understanding landed used to commit the words as Eray's
    `user` row at once (and queue them for learning): `not_for_her` does not wait. When the understanding then read them as
    said to someone else, a guest's sentence was in his history. The cancelled branch now waits (bounded) for the
    understanding before it commits."""
    import threading

    from core import brain as B
    from core.brain import Jarvis
    from core.turn import lane

    M = H.M
    for kime, row in (("baska", False), ("lucy", True)):
        b = M.box(ready=False)
        cancel = threading.Event()
        j, reqs, _ran = fake_jarvis(lambda kw, n: Msg(FINAL))
        learned = []
        j._learn_queue = SimpleNamespace(put=learned.append)

        def land(kime=kime):
            time.sleep(0.4)   # the understanding lands after the stop, while the turn is closing
            b["anlam"] = M.A(kime=kime, guven=0.95)
            b["ev"].set()

        def chunks(land=land):
            yield _chunk("Hiç duyulmayan")
            cancel.set()   # the stop arrives before any sentence was voiced and before the understanding
            threading.Thread(target=land, daemon=True).start()
            yield _chunk(" cümle. ")

        def create(**kw):
            if kw.get("stream"):
                reqs.append(kw)
                return chunks()
            return None

        j.client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
        j._stream_completion = lambda *a, **k: Jarvis._stream_completion(j, *a, **k)

        def run():
            with patch.object(lane, "SPEAK_WAIT_SEC", 0.05), patch.object(B, "_after_lucy_reply"), \
                    patch.object(B, "remember_reply"), patch.object(B, "save_message") as sm:
                j._ask_impl(ASK, on_sentence=lambda s: None, voice_mode=True, anlam_box=b, cancel_event=cancel,
                            on_lane=lambda ln: True)
            return sm

        sm, _ = patched(run)
        saved = [c.args[:2] for c in sm.call_args_list if len(c.args) > 1]
        assert (("user", ASK) in saved) is row, (kime, saved)
        assert bool(learned) is row, (kime, learned)   # a guest's words are never learned from either


def test_answering_words_of_unclear_addressee_leaves_a_marked_row_and_no_learning():
    """T6b SF1: she ACTS on spoken words whose addressee the understanding left unclear (kime=belirsiz + a goal -> a work turn).
    Her history used to keep only her own rows (no trace of what she was asked), while the `overheard` record told her they were
    "not a request to you". Now: ONE user row, marked with the addressee fact, never sent to learning; the overheard note is
    settled (she acted on them). Words said to someone else keep the old rule (no row); typed words are his plainly."""
    from core import brain as B
    from core.understanding import overheard
    from perception import remote_input

    M = H.M
    for kime, typed in (("belirsiz", False), ("baska", False), ("belirsiz", True)):
        remote_input.reset_channels_for_tests()
        overheard.reset_for_tests()
        anlam = M.A(kime=kime, guven=0.6 if kime == "belirsiz" else 0.9, hedefler=[M.H("silme", "sil", "x.txt")])
        if typed:
            remote_input._note_channel(ASK, "qt")
        overheard.note(ASK, anlam, spoken=not typed)   # what `_start_understanding` does when the reading lands
        b = M.box(anlam, ready=True)
        j, reqs, _ran = fake_jarvis(lambda kw, n: Msg(FINAL))
        learned = []
        j._learn_queue = SimpleNamespace(put=learned.append)

        def run():
            with patch.object(B, "_after_lucy_reply"), patch.object(B, "remember_reply"), patch.object(B, "save_message") as sm:
                out = j._ask_impl(ASK, on_sentence=lambda s: None, voice_mode=True, anlam_box=b, on_lane=lambda ln: True)
            return out, sm

        (out, sm), _ = patched(run)
        users = [c.args[1] for c in sm.call_args_list if len(c.args) > 1 and c.args[0] == "user"]
        who = (kime, typed)
        if kime == "belirsiz" and not typed:
            assert out == FINAL and len(users) == 1 and users[0].endswith(ASK) and users[0] != ASK, (who, out, users)
            assert "emin değildi" in users[0] and "belirsiz" in users[0], (who, users)   # the addressee fact, for her prompt
            assert learned == [], (who, learned)                                          # never learned from
            assert overheard.recent() == [], (who, overheard.recent())                    # no longer "not a request to you"
        elif typed:
            assert users == [ASK] and len(learned) == 1, (who, users, learned)             # typed: his words, as always
        else:
            assert out == "" and users == [] and learned == [], (who, out, users, learned)  # said to someone else: nothing
            assert [e["soz"] for e in overheard.recent()] == [ASK], who
    remote_input.reset_channels_for_tests()
    overheard.reset_for_tests()


def test_nothing_said_and_not_for_her_or_unclear_records_nothing():
    """The `need_hands` call alone (no words) on a turn the understanding did not read as hers / as clear: no record, no
    reply, no tool lane (the clarifying question, if any, is the loop's)."""
    M = H.M
    # T6b SF6: no reply either way; his words are a history row only when they were hers (the unclear one is: she is about to
    # ask about them, and the empty-stream branch records the same)
    for anlam, user_row in ((M.A(kime="baska", guven=0.9), False),
                            (M.A(guven=0.6, netlestir="Hangi yayın?", hedefler=[M.H("diger", "gizlen", "yayın")]), True)):
        b = M.box(anlam, ready=True)
        j, reqs, _ran = _escalating_jarvis([_chunk(None, _escape_call())])
        from core import brain as B

        def run():
            with patch.object(B, "_after_lucy_reply"), patch.object(B, "remember_reply") as rr, \
                    patch.object(B, "save_message") as sm:
                out = j._ask_impl(ASK, on_sentence=lambda s: None, voice_mode=True, anlam_box=b, skip_critic=False,
                                  on_lane=lambda ln: True)
            return out, rr, sm

        (out, rr, sm), _ = patched(run)
        assert out == "" and not [r for r in reqs if not r.get("stream")], (out, len(reqs))
        assert not [c for c in sm.call_args_list if c.args and c.args[0] == "assistant"] and not rr.called
        users = [c for c in sm.call_args_list if c.args and c.args[0] == "user"]
        assert bool(users) is user_row, (user_row, sm.call_args_list)


def test_late_understanding_escalation_keeps_what_she_already_said():
    """Adjacent problem 1: she spoke on the provisional chat lane, the understanding then says "tool": the words she said
    were blanked (never saved, the tool lane could repeat or contradict them). Now: saved once, and a fact for the tool lane."""
    M = H.M
    out, spoken, lanes, reqs, saved, rr = _late_voice_turn(
        False, lambda: M.A(hedefler=[M.H("silme", "sil", "x.txt")]), spoken_text="Bir bakayım.")
    tool_reqs = [r for r in reqs if not r.get("stream")]
    assert len(tool_reqs) == 1 and lanes[-1] == "tool", (len(tool_reqs), lanes)
    assert spoken == ["Bir bakayım.", FINAL] and out == FINAL, (spoken, out)
    system = _system_text(tool_reqs[0])
    assert "[BU TURDA ZATEN SÖYLEDİN]" in system and "Bir bakayım." in system, system[-600:]
    assert saved.count(("assistant", "Bir bakayım.")) == 1 and saved.count(("user", ASK)) == 1, saved
    assert saved.index(("assistant", "Bir bakayım.")) < saved.index(("assistant", FINAL)), saved
    assert any(c.args[0] == "Bir bakayım." for c in rr.call_args_list), rr.call_args_list


def test_the_gates_record_every_sentence_they_pass():
    from core.turn import lane

    got = []
    og = lane.OpenGate(got.append)
    og("Bir."), og("İki.")
    assert og.said == ["Bir.", "İki."] and og.passed == 2 and lane.said_text(og) == "Bir. İki.", (og.said, og.passed)
    assert lane.said_text(object()) == "", "a gate without a record says nothing"
    M = H.M
    lg = lane.LaneGate(lane.OpenGate(got.append), M.box(M.A(), ready=True), deadline=0.0, plan_fn=lambda a: None)
    lg("Üç.")
    assert lg.said == ["Üç."] and lg.passed == 1 and lane.said_text(lg) == "Üç.", lg.said
    ng = lane.LaneGate(lane.OpenGate(got.append), M.box(M.A(kime="baska"), ready=True), deadline=0.0,
                       plan_fn=lambda a: None, on_final=lambda lane_: False)
    ng("Dört.")
    assert ng.said == [] and lane.said_text(ng) == "", "a cancelled turn passes (records) nothing"


def test_understanding_escalation_still_wins_over_the_escape():
    """Understanding already said TOOL (nothing was spoken): the existing escalation path runs, the escape adds no note."""
    from core.brain import Jarvis

    M = H.M
    b = M.box(M.A(hedefler=[M.H("silme", "sil", "x.txt")]), ready=True)
    j, reqs, _ran = _escalating_jarvis([_chunk(None, _escape_call())])
    spoken, lanes = [], []
    out, _ = patched(lambda: j._ask_impl(ASK, on_sentence=spoken.append, voice_mode=True, anlam_box=b, skip_critic=True,
                                         on_lane=lambda lane: lanes.append(lane) or True))
    assert not [r for r in reqs if r.get("stream")], "a tool-lane plan never starts the chat stream"
    assert lanes == ["tool"] and spoken == [FINAL], (lanes, spoken)


def test_listener_that_refuses_the_tool_lane_ends_the_turn():
    j, reqs, _ran = _escalating_jarvis([_chunk(None, _escape_call())])
    out, _ = patched(lambda: j._ask_impl(ASK, route_info=_chat_route(), on_sentence=lambda s: None, skip_critic=True,
                                         on_lane=lambda lane: False))
    assert out == "" and not [r for r in reqs if not r.get("stream")], "no tool-lane request after a refused lane"


def test_escape_signal_shapes():
    from core.llm.providers import anthropic_provider as P

    mk = P._ChunkMaker("claude-sonnet-5-5")
    call = {"index": 0, "id": "t1", "type": "function", "function": {"name": "need_hands", "arguments": "{}"}}
    assert chat_escape.has_call(mk.make({"tool_calls": [call]}).choices[0].delta)
    other = {**call, "function": {"name": "see_screen", "arguments": "{}"}}
    assert not chat_escape.has_call(mk.make({"tool_calls": [other]}).choices[0].delta)
    assert not chat_escape.has_call(mk.make({"content": "merhaba"}).choices[0].delta)
    assert not chat_escape.has_call(SimpleNamespace(content="x"))
    # a backup brain's own shapes (dicts, the name beside / without `function`, a qualified name) still count as the call
    for shape in ([{"function": {"name": "need_hands"}}], [{"name": "need_hands"}], [{"function": {"name": "functions.need_hands"}}],
                  [SimpleNamespace(function=None, name="need_hands:0")], {"function": {"name": "need_hands"}}):
        assert chat_escape.has_call(SimpleNamespace(tool_calls=shape)) and chat_escape.has_call({"tool_calls": shape}), shape
    assert not chat_escape.has_call({"tool_calls": [{"function": {"name": "see_screen"}}]})
    assert not chat_escape.has_call({"tool_calls": [{"function": None}]}) and not chat_escape.has_call(None)
    assert chat_escape.is_escape_only([chat_escape.DEFINITION]) and not chat_escape.is_escape_only([])
    assert not chat_escape.is_escape_only([chat_escape.DEFINITION, {"type": "function", "function": {"name": "x"}}])
    g = SimpleNamespace()
    assert not chat_escape.requested(g)
    chat_escape.mark(g)
    assert chat_escape.requested(g)
    chat_escape.mark(lambda s: None)   # a gate that carries attributes: fine; no crash either way
    from core.turn.lane import LaneGate, OpenGate

    assert OpenGate(print).hands_requested is False
    assert LaneGate(print, {"ev": SimpleNamespace(is_set=lambda: True)}, deadline=0, plan_fn=lambda a: None).hands_requested is False


def test_the_escape_is_not_a_tool_of_the_tool_lane():
    from core.brain_tools import BUILTIN_TOOL_DEFINITIONS, EXTRA_AUTONOMOUS_DEFS

    names = {d["function"]["name"] for d in [*BUILTIN_TOOL_DEFINITIONS, *EXTRA_AUTONOMOUS_DEFS]}
    assert "need_hands" not in names
    assert chat_escape.DEFINITION["function"]["name"] == "need_hands"
    assert len(json.dumps(chat_escape.DEFINITION, ensure_ascii=False)) < 520, "a few dozen tokens, not a manual"


# ---------------------------------------------------------------------------------------------------- eyes

def _picture(w=1920, h=1080):
    img = Image.new("RGB", (w, h), (30, 30, 40))
    return img


def test_fit_size_follows_the_models_tier():
    assert eyes.fit_size(1920, 1080, "claude-sonnet-5-5") == (1920, 1080), "high tier: 1080p is sent as it is"
    w, h = eyes.fit_size(1920, 1080, "claude-sonnet-4-5")
    assert abs(w - 1456) <= 24 and eyes.tokens_for(w, h) <= 1568, (w, h)
    w, h = eyes.fit_size(5120, 1440, "claude-opus-5-5")
    assert max(w, h) <= 2576 and eyes.tokens_for(w, h) <= 4784, (w, h)
    assert eyes.fit_size(800, 600, "claude-sonnet-5-5") == (800, 600), "never upscaled"
    assert eyes.fit_size(1080, 1920, "claude-haiku-5-5")[1] <= 2576


def test_who_can_look_is_decided_from_the_policy():
    from core import brain_fallback, config, llm_gateway

    real = config.get

    def settings(brain):
        return patch.object(config, "get", lambda k, *a: brain if k == "llm.brain_model" else real(k, *a))

    with settings("anthropic:claude-sonnet-5-5"), patch.object(llm_gateway, "has_keys", lambda p: True), \
            patch.object(brain_fallback, "state", lambda *a, **k: {"active": False}):
        assert eyes.brain_vision_model() == "claude-sonnet-5-5"
        with patch.object(brain_fallback, "state", lambda *a, **k: {"active": True}):
            assert eyes.brain_vision_model() == "", "a free backup brain is thinking: describe with text"
        with patch.object(llm_gateway, "has_keys", lambda p: False):
            assert eyes.brain_vision_model() == ""
    with settings("deploy:deepseek-ai/deepseek-v4.1-flash-1214"), patch.object(llm_gateway, "has_keys", lambda p: True), \
            patch.object(brain_fallback, "state", lambda *a, **k: {"active": False}):
        assert eyes.brain_vision_model() == "deepseek-ai/deepseek-v4.1-flash-1214", "Deploy 1214 natively sees images"
    with settings("deepseek:deepseek-chat"), patch.object(llm_gateway, "has_keys", lambda p: True), \
            patch.object(brain_fallback, "state", lambda *a, **k: {"active": False}):
        assert eyes.brain_vision_model() == "", "a non-seeing brain cannot take images"


def _jarvis():
    from core.brain import Jarvis

    return object.__new__(Jarvis)


def _fake_look(**over):
    buf = io.BytesIO()
    _picture(640, 360).save(buf, format="JPEG")
    look = {"error": "", "monitors": "MON 1 (ANA/SAĞ): (0,0)..(1920,1080)", "mime": "image/jpeg", "size": (640, 360),
            "b64": base64.b64encode(buf.getvalue()).decode()}
    look.update(over)
    return look


def test_see_screen_gives_the_picture_to_a_collecting_loop():
    import core.brain_exec as BE

    j = _jarvis()
    with patch.object(eyes, "brain_vision_model", lambda: "claude-sonnet-5-5"), \
            patch.object(BE, "capture_for_eyes", lambda **kw: _fake_look()), \
            patch.object(BE, "capture_and_analyze_screen", side_effect=AssertionError("no second model")):
        with eyes.collecting() as pics:
            text = j._look_with_own_eyes("ayarlar", 0, "Marvel Rivals")
        assert text.startswith("[GÜNCEL EKRAN GÖRÜŞÜ — görüntü bu sonuca ekli")
        assert "MON 1" in text and "Öndeki pencere: Marvel Rivals" in text and "X:/Y:" in text
        assert len(pics) == 1 and pics[0]["mime"] == "image/jpeg" and base64.b64decode(pics[0]["b64"])[:2] == b"\xff\xd8"
        # the same look with nobody collecting (a background agent, the task engine): text path, not ours
        assert j._look_with_own_eyes("ayarlar", 0, "x") is None
    with patch.object(eyes, "brain_vision_model", lambda: ""):
        with eyes.collecting() as pics:
            assert j._look_with_own_eyes("ayarlar", 0, "x") is None and not pics, "a brain without eyes: text description"
    with patch.object(eyes, "brain_vision_model", lambda: "claude-sonnet-5-5"), \
            patch.object(BE, "capture_for_eyes", lambda **kw: _fake_look(error="EKRAN YAKALAMA HATASI: x", b64="")):
        with eyes.collecting() as pics:
            assert "EKRAN YAKALAMA HATASI" in j._look_with_own_eyes("a", 0, "") and not pics


def test_the_look_header_says_which_monitor_is_shown_and_how_to_see_another():
    """rehearsal R1 (2026-12-08): the result states all monitors, which one the picture shows and the `monitor=` call."""
    import core.brain_exec as BE

    j = _jarvis()
    look = _fake_look(monitors="MON 1 (ana, yatay, 1920x1080): (0,0)..(1920,1080) [BU GÖRÜNTÜDE] | "
                               "MON 2 (yan, dikey, 1080x1920): (-1080,-545)..(0,1375)",
                      shown=[1], others=[2], monitor_given=False)
    with patch.object(eyes, "brain_vision_model", lambda: "claude-sonnet-5-5"), \
            patch.object(BE, "capture_for_eyes", lambda **kw: look):
        with eyes.collecting():
            text = j._look_with_own_eyes("ayarlar", 0, "")
    assert "MON 2" in text and "[BU GÖRÜNTÜDE]" in text and "monitor=2" in text and "yalnız MON 1" in text, text


def test_dispatch_falls_back_to_the_description_for_a_blind_brain():
    import core.brain_exec as BE

    j = _jarvis()
    with patch.object(eyes, "brain_vision_model", lambda: ""), \
            patch.object(BE, "capture_and_analyze_screen", lambda question="", monitor=0: "[MONİTÖRLER: x]\nMasaüstü"), \
            patch("tools.ui_tree.get_context_snapshot", lambda: {"active_window": "Not Defteri"}):
        with eyes.collecting() as pics:
            out = j._dispatch_legacy("see_screen", {"question": "ne var"}, "")
    assert out == "[GÜNCEL EKRAN GÖRÜŞÜ]\n[MONİTÖRLER: x]\nMasaüstü" and not pics, out


def test_capture_for_eyes_sizes_for_the_model_and_keeps_the_grid():
    from tools import vision

    mons = [{"index": 1, "primary": True, "left": 0, "top": 0, "right": 1920, "bottom": 1080, "width": 1920, "height": 1080}]
    shot = _picture(1920, 1080)
    with patch.object(vision, "_grab_screen", lambda q, m: (shot, 0, 0, 1920, 1080, mons)), \
            patch.object(vision, "_mask_own_windows_on_shot", lambda *a: None), \
            patch.object(vision, "get_monitors", lambda: mons):
        hi = vision.capture_for_eyes("ayar", 1, "claude-sonnet-5-5")
        lo = vision.capture_for_eyes("ayar", 1, "claude-sonnet-4-5")
    assert hi["size"] == (1920, 1080) and lo["size"][0] < 1500 and eyes.tokens_for(*lo["size"]) <= 1568
    img = Image.open(io.BytesIO(base64.b64decode(lo["b64"])))
    assert img.size == lo["size"], "the encoded picture is the sized one (the API rejects oversize tool_result images)"
    px = Image.open(io.BytesIO(base64.b64decode(hi["b64"]))).convert("RGB").getpixel((int(200 * 1.0), 500))
    assert px != (30, 30, 40), "the cyan coordinate grid is drawn (clicks read their coordinates from it)"
    assert "MON 1" in hi["monitors"] and not hi["error"]
    with patch.object(vision, "_grab_screen", lambda q, m: "EKRAN YAKALAMA HATASI: x"):
        bad = vision.capture_for_eyes("a", 0, "claude-sonnet-5-5")
    assert bad["error"].startswith("EKRAN YAKALAMA") and not bad["b64"]


def test_the_picture_reaches_claude_as_an_image_block_in_the_tool_result():
    pic = _fake_look()
    msgs = [{"role": "system", "content": "KIM: Lucy. " * 30},
            {"role": "user", "content": "ekrana bak"},
            {"role": "assistant", "content": None, "tool_calls": [
                {"id": "toolu_1", "type": "function", "function": {"name": "see_screen", "arguments": "{}"}}]},
            eyes.tool_message("toolu_1", "[GÜNCEL EKRAN GÖRÜŞÜ]\nmon", [{"b64": pic["b64"], "mime": "image/jpeg"}]),
            {"role": "system", "content": "[dinamik]", "_lucy_effort": "low"}]
    req, _j, _c = AP._build_request({"messages": msgs, "model": "claude-sonnet-5-5", "_lucy_purpose": "chat",
                                     "tools": [{"type": "function", "function": {"name": "see_screen",
                                                                                 "parameters": {"type": "object"}}}],
                                     "tool_choice": "auto", "max_tokens": 3072}, True)
    results = [b for m in req["messages"] if m["role"] == "user" and isinstance(m["content"], list)
               for b in m["content"] if b.get("type") == "tool_result"]
    assert len(results) == 1 and results[0]["tool_use_id"] == "toolu_1"
    kinds = [b["type"] for b in results[0]["content"]]
    assert kinds == ["text", "image"], kinds
    img = results[0]["content"][1]["source"]
    assert img["type"] == "base64" and img["media_type"] == "image/jpeg" and img["data"] == pic["b64"]
    assert len(AP._breakpoints(req)) <= AP.MAX_BREAKPOINTS


def test_old_pictures_become_a_note_and_the_newest_stay():
    pics = [{"b64": "QUJD", "mime": "image/jpeg"}]
    msgs = [{"role": "user", "content": "x"}]
    for i in range(4):
        msgs.append(eyes.tool_message(f"t{i}", f"bakış {i}", pics))
        msgs.append(eyes.tool_message(f"u{i}", f"düz {i}", None))
    assert eyes.trim_old(msgs) == 2
    kept = [m for m in msgs if eyes._has_picture(m)]
    assert [m["tool_call_id"] for m in kept] == ["t2", "t3"], [m["tool_call_id"] for m in kept]
    old = [m for m in msgs if m.get("tool_call_id") == "t0"][0]["content"]
    assert isinstance(old, str) and old.startswith("bakış 0") and "görüntü artık eklenmiyor" in old, old
    assert [m for m in msgs if m.get("tool_call_id") == "u0"][0]["content"] == "düz 0"
    assert eyes.trim_old(msgs) == 0, "idempotent"


def test_the_tool_loop_attaches_the_picture_and_trims_across_rounds():
    """Real `_ask_impl` tool loop: a see_screen call whose tool hands a picture; three looks in one turn; the request of
    round 4 carries the newest two as images and the oldest as a note; nothing of it reaches the saved history."""
    n = {"i": 0}

    def tool_fn(name, args):
        n["i"] += 1
        eyes.give(_fake_look()["b64"], "image/jpeg")
        return f"[GÜNCEL EKRAN GÖRÜŞÜ]\nbakış {n['i']}"

    def script(kw, k):
        return Msg("", [Call(f"c{k}", "see_screen", {})]) if k <= 3 else Msg(FINAL)

    j, reqs, ran = fake_jarvis(script, tool_fn=tool_fn)
    spoken = []
    out, save = patched(lambda: j._ask_impl(ASK, route_info=H.tool_route(ASK), on_sentence=spoken.append, skip_critic=True))
    assert [r[0] for r in ran] == ["see_screen"] * 3 and out == FINAL, (ran, out)
    last = reqs[-1]["messages"]
    tool_msgs = [m for m in last if m.get("role") == "tool"]
    assert len(tool_msgs) == 3
    shapes = ["image" if eyes._has_picture(m) else "text" for m in tool_msgs]
    assert shapes == ["text", "image", "image"], shapes
    assert "görüntü artık eklenmiyor" in tool_msgs[0]["content"]
    saved = " ".join(str(c.args[1]) for c in save.call_args_list if len(c.args) > 1)
    assert "base64" not in saved and "image_url" not in saved, "a picture is never saved into the history"


def test_other_providers_never_see_a_picture():
    from core import llm_gateway as gw

    pics = [{"b64": "QUJD", "mime": "image/jpeg"}]
    msgs = [{"role": "user", "content": "x"}, eyes.tool_message("t0", "bakış", pics)]
    kw = {"messages": msgs}
    out = gw._prepare("deepseek", "chat", kw)["messages"]
    assert isinstance(out[1]["content"], str) and "bakış" in out[1]["content"] and "iletilemedi" in out[1]["content"], out[1]
    assert eyes._has_picture(msgs[1]), "the caller's message is untouched"
    assert gw._prepare("anthropic", "chat", kw)["messages"][1]["content"] == msgs[1]["content"]


def test_dead_groq_vision_is_gone_and_the_fallback_still_answers():
    from tools import vision

    assert not hasattr(vision, "_analyze_with_groq_vision")
    src = (ROOT / "tools" / "vision.py").read_text(encoding="utf-8")
    assert "llama-4-scout" not in src and "llama-3.2-11b" not in src and "api.groq.com" not in src


def test_see_screen_description_tells_her_to_look():
    from core.arac import ekran
    from core.brain_tools import SEE_SCREEN_DEF

    text = SEE_SCREEN_DEF["function"]["description"]
    reg = [a for a in ekran.ARACLAR if a.ad == "see_screen"][0].tarif
    assert text == reg, "legacy literal and registry say the same"
    assert "sormadan bak" in text and "hızlıdır" in text


if __name__ == "__main__":
    fails = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print("ok  ", name)
            except Exception as exc:  # noqa: BLE001
                import traceback

                traceback.print_exc()
                fails += 1
                print("FAIL", name, repr(exc))
    sys.exit(1 if fails else 0)
