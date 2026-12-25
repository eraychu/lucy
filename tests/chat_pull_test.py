"""Lean context, slice 2 (design `.superpowers/sdd/2026-12-14-lean-context/DESIGN.md` §2): the chat lane's pull hands.

With `prompt.lean` on, the chat-lane request carries `need_hands` AND a few read-only hands (`core/turn/pull.py`): a call to
one of them runs inline, the result goes back in the same request chain and her answer continues through the same sentence
gate (spoken turn) or the same typed call chain. This proves, with fakes only (no network, no real data):
- the definitions, the effect rule (a read action runs, a write action of `defter` / `kendim` does NOT) and the registry;
- both provider stream shapes (the Claude adapter's whole call in one delta, the OpenAI-style fragments);
- a spoken turn: sentences before a pull stand, the continuation is spoken after, the pull messages are never saved;
- at most 2 rounds, the third request is closed; `need_hands` wins over a pull; a write action is a fact, not a run;
- the typed turn does the same; the OFF path is exactly what it was (one tool, nothing inline).
"""
import importlib.util
import json
import os
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="chat_pull_logs_"))
os.environ["JARVIS_TURN_LOOK_TREE_FACT"] = "0"
os.environ.pop("JARVIS_PROMPT_LEAN", None)

_spec = importlib.util.spec_from_file_location("_pull_hints", ROOT / "tests" / "tool_hints_test.py")
H = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(H)
Call, Msg, fake_jarvis, patched = H.Call, H.Msg, H.fake_jarvis, H.patched

from core.turn import chat_escape, pull  # noqa: E402

ASK = "Geçen sefer ne konuşmuştuk?"
FINAL = "Geçen sefer Valorant antrenmanını konuşmuştuk."


@contextmanager
def lean(on=True):
    old = os.environ.get("JARVIS_PROMPT_LEAN")
    if on:
        os.environ["JARVIS_PROMPT_LEAN"] = "1"
    else:
        os.environ["JARVIS_PROMPT_LEAN"] = "0"
    try:
        yield
    finally:
        if old is None:
            os.environ.pop("JARVIS_PROMPT_LEAN", None)
        else:
            os.environ["JARVIS_PROMPT_LEAN"] = old


# ------------------------------------------------------------------ stream shapes
def _chunk(content=None, calls=None):
    return SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content=content, tool_calls=calls))])


def claude_call(name, args, cid="toolu_1", index=0):
    """The Claude adapter: ONE delta with the whole call."""
    return [SimpleNamespace(index=index, id=cid, type="function",
                            function=SimpleNamespace(name=name, arguments=json.dumps(args, ensure_ascii=False)))]


def openai_fragments(name, args, cid="call_1"):
    """An OpenAI-style provider (the Deploy backup): id + name in the first fragment, the arguments in pieces."""
    raw = json.dumps(args, ensure_ascii=False)
    cut = max(1, len(raw) // 2)
    first = [SimpleNamespace(index=0, id=cid, type="function", function=SimpleNamespace(name=name, arguments=""))]
    mid = [SimpleNamespace(index=0, id=None, type=None, function=SimpleNamespace(name=None, arguments=raw[:cut]))]
    last = [SimpleNamespace(index=0, id=None, type=None, function=SimpleNamespace(name=None, arguments=raw[cut:]))]
    return [_chunk(None, first), _chunk(None, mid), _chunk(None, last)]


def _chat_route():
    from core.router import IntentType

    return {"intent": IntentType.CHAT, "needs_tools": False, "query": ASK}


def _harness(stream_script, tool_fn=None, typed_script=None):
    """Real `_ask_impl`, the real chat-lane stream round (`Jarvis._stream_completion`); each streamed request takes the next
    chunk list of `stream_script` (the last one repeats); non-stream requests take `typed_script(kw, n)`."""
    from core.brain import Jarvis

    j, reqs, ran = fake_jarvis(typed_script or (lambda kw, n: Msg(FINAL)), tool_fn)
    typed_create = j.client.chat.completions.create
    streamed = []

    def create(**kw):
        if kw.get("stream"):
            streamed.append({**kw, "messages": list(kw["messages"])})
            return iter(stream_script[min(len(streamed), len(stream_script)) - 1])
        kw = {**kw, "messages": list(kw["messages"])}
        return typed_create(**kw)

    j.client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    j._stream_completion = lambda *a, **k: Jarvis._stream_completion(j, *a, **k)
    return j, streamed, reqs, ran


def _ask(j, spoken, lanes=None, typed=False):
    """-> (answer, rows saved as (role, content))"""
    from core import brain as B
    from core.turn import lean_context

    lanes = [] if lanes is None else lanes

    from core import brain_agent as BA

    def run():
        with patch.object(B, "save_message") as sm, patch.object(BA, "save_message", sm), patch.object(B, "remember_reply"), \
                patch.object(B, "_after_lucy_reply"), \
                patch.object(lean_context, "build", return_value=["[ŞU AN] deneme"]), \
                patch.object(lean_context, "static_text", return_value="[SABİT]"):
            kw = dict(route_info=_chat_route(), on_lane=lambda lane: lanes.append(lane) or True)
            if not typed:
                kw["on_sentence"] = spoken.append
            out = j._ask_impl(ASK, **kw)
        return out, [(c.args[0], c.args[1]) for c in sm.call_args_list]

    (out, rows), _skill = patched(run)
    return out, rows


# ------------------------------------------------------------------ the definitions and the effect rule
def test_durumum_is_a_registered_read_hand():
    from core.arac import kayit

    a = kayit.get("durumum")
    assert a is not None and a.etki == "okuma" and kayit.etki_of("durumum", {}) == "okuma", a
    assert "durumum" in kayit.adlar("beyin"), "dispatched through the same gated registry path as every brain tool"
    assert not kayit.hatalar() if hasattr(kayit, "hatalar") else True
    from core import consciousness

    with patch.object(consciousness, "prompt_block", return_value="BLOK: kıyafetim mavi hırka"):
        assert a.yurut({}, kayit.Baglam()) == "BLOK: kıyafetim mavi hırka"


def test_definitions_and_chat_lane_list():
    defs = pull.definitions()
    names = [d["function"]["name"] for d in defs]
    assert names == list(pull.PULL), names
    by = {d["function"]["name"]: d["function"] for d in defs}
    assert by["defter"]["parameters"]["properties"]["eylem"]["enum"] == ["liste", "oku"]
    assert by["kendim"]["parameters"]["properties"]["eylem"]["enum"] == ["liste"]
    # the registry's own definition of the multi-action tools is untouched (the tool lane keeps its write actions)
    from core.arac import kayit

    assert "yaz" in kayit.tanim("defter")["function"]["parameters"]["properties"]["eylem"]["enum"]
    off = chat_escape.request_kwargs()
    assert off == {"tools": [chat_escape.DEFINITION], "tool_choice": "auto"}, "the OFF request is what it always was"
    on = chat_escape.request_kwargs(lean=True)
    assert "araç listen kapalı" not in on["tools"][0]["function"]["description"]
    assert [t["function"]["name"] for t in on["tools"]] == ["need_hands", *pull.PULL] and on["tool_choice"] == "auto"
    assert chat_escape.request_kwargs(lean=True, closed=True)["tool_choice"] == "none"
    assert chat_escape.chat_lane_only(on["tools"]) and chat_escape.chat_lane_only([chat_escape.DEFINITION])
    assert not chat_escape.chat_lane_only(on["tools"] + [{"type": "function", "function": {"name": "write_file"}}])
    assert not chat_escape.chat_lane_only([]) and not chat_escape.chat_lane_only(None)
    # the two callers that key behaviour on it (Claude adapter cache / thinking, model policy)
    from core import model_policy
    from core.llm.providers import anthropic_provider as AP

    kw = {"tools": on["tools"], "messages": [{"role": "user", "content": "x"}]}
    assert AP._escape_only(kw) and model_policy.pure_conversation(kw)
    kw2 = {"tools": on["tools"], "messages": [{"role": "user", "content": "x"},
                                              {"role": "assistant", "content": None, "tool_calls": [{"id": "a"}]},
                                              {"role": "tool", "tool_call_id": "a", "content": "y"}]}
    assert AP._escape_only(kw2) and not model_policy.pure_conversation(kw2), "a pull round is no longer the plain stream"
    assert AP._think_off_effort({**kw2, "messages": kw2["messages"]}, AP.SONNET_55, "chat") is None


def test_only_reads_run_inline():
    ok = [("memory_lookup", {"sorgu": "dişçi"}), ("hatirla", {"baslangic": "2026-12-05"}), ("durumum", {}),
          ("defter", {"eylem": "liste"}), ("defter", {"eylem": "oku", "sayfa": "x"}), ("defter", {}),
          ("kendim", {"eylem": "liste"}), ("kendim", {})]
    no = [("defter", {"eylem": "yaz", "sayfa": "x"}), ("defter", {"eylem": "kapat", "sayfa": "x"}),
          ("kendim", {"eylem": "yaz", "soz": "x"}), ("kendim", {"eylem": "birak", "kimlik": "a"}),
          ("remember_fact", {"metin": "x"}), ("forget_memory", {}), ("write_file", {"path": "x"}), ("need_hands", {}),
          ("", {}), ("memory_lookup", "not a dict")]
    for name, args in ok:
        assert pull.runnable(name, args), (name, args)
    for name, args in no:
        assert not pull.runnable(name, args), (name, args)


def test_calls_assemble_from_both_provider_shapes():
    c = pull.Calls()
    for ch in [_chunk(None, claude_call("durumum", {})), _chunk(None, claude_call("hatirla", {"baslangic": "2026-12-05"},
                                                                                 cid="toolu_2", index=1))]:
        c.feed(ch.choices[0].delta)
    got = c.items()
    assert [(x["id"], x["name"]) for x in got] == [("toolu_1", "durumum"), ("toolu_2", "hatirla")], got
    assert json.loads(got[1]["arguments"]) == {"baslangic": "2026-12-05"}
    c = pull.Calls()
    for ch in openai_fragments("memory_lookup", {"sorgu": "dişçi randevusu", "kaynak": "hepsi"}):
        c.feed(ch.choices[0].delta)
    got = c.items()
    assert len(got) == 1 and got[0]["id"] == "call_1" and got[0]["name"] == "memory_lookup", got
    assert json.loads(got[0]["arguments"]) == {"sorgu": "dişçi randevusu", "kaynak": "hepsi"}
    c = pull.Calls()   # a provider with no index and a qualified name
    c.feed(SimpleNamespace(content=None, tool_calls=[SimpleNamespace(id="x1", function=SimpleNamespace(name="functions.durumum", arguments="{}"))]))
    assert [x["name"] for x in c.items()] == ["durumum"]
    c = pull.Calls()   # reasoning of a thinking backup brain is kept
    c.feed(SimpleNamespace(content=None, tool_calls=None, reasoning_content="düşünüyor"))
    assert c.reasoning == "düşünüyor" and c.items() == []


# ------------------------------------------------------------------ the spoken turn
def test_spoken_pull_runs_inline_and_the_answer_continues():
    with lean():
        j, streamed, _reqs, ran = _harness(
            [[_chunk("Bir bakayım. "), _chunk(None, claude_call("durumum", {}))], [_chunk("Üstümde mavi bir hırka var.")]],
            tool_fn=lambda name, args: "- Kıyafet: mavi hırka")
        spoken, lanes = [], []
        out, rows = _ask(j, spoken, lanes)
    assert [t["function"]["name"] for t in streamed[0]["tools"]] == ["need_hands", *pull.PULL], "the lean request carries the hands"
    assert ran == [("durumum", {})] and not lanes, (ran, lanes)
    assert spoken == ["Bir bakayım.", "Üstümde mavi bir hırka var."], spoken   # before the pull stands, then the continuation
    assert out == "Bir bakayım. Üstümde mavi bir hırka var.", out
    assert len(streamed) == 2
    chain = streamed[1]["messages"]
    assert chain[-2]["role"] == "assistant" and chain[-2]["tool_calls"][0]["function"]["name"] == "durumum"
    assert chain[-2]["tool_calls"][0]["id"] == "toolu_1" and chain[-2]["content"] == "Bir bakayım."
    assert chain[-1] == {"role": "tool", "tool_call_id": "toolu_1", "content": "- Kıyafet: mavi hırka"}, chain[-1]
    assert streamed[1]["tool_choice"] == "auto" and streamed[1]["tools"] == streamed[0]["tools"], "same list: cache stable"
    # never saved: his row, her ONE final line; no tool message, no tool call
    assert rows and all(r[0] in ("user", "assistant") for r in rows), rows
    assert [r for r in rows if r[0] == "assistant"] == [("assistant", out)], rows
    assert not any("tool" in str(r[1]).lower() and "durumum" in str(r[1]) for r in rows)


def test_spoken_pull_with_openai_fragments_runs_too():
    with lean():
        j, streamed, _reqs, ran = _harness(
            [openai_fragments("memory_lookup", {"sorgu": "dişçi"}), [_chunk("Yarın saat on birde dişçin var.")]],
            tool_fn=lambda name, args: "Dişçi randevusu — yarın 11:00")
        spoken = []
        out, _rows = _ask(j, spoken)
    assert ran == [("memory_lookup", {"sorgu": "dişçi"})], ran
    assert spoken == ["Yarın saat on birde dişçin var."] and out == "Yarın saat on birde dişçin var.", (spoken, out)
    assert streamed[1]["messages"][-1]["tool_call_id"] == "call_1"


def test_a_write_action_is_not_run_it_is_a_fact():
    with lean():
        j, streamed, _reqs, ran = _harness(
            [[_chunk(None, claude_call("defter", {"eylem": "yaz", "sayfa": "plan", "neden": "x"}))], [_chunk("Bunu yazamadım.")]])
        spoken = []
        out, _rows = _ask(j, spoken)
    assert ran == [], "a defter WRITE never runs inline"
    result = streamed[1]["messages"][-1]
    assert result["role"] == "tool" and result["content"].startswith("YAPILMADI") and "need_hands" in result["content"], result
    assert out == "Bunu yazamadım."


def test_at_most_two_rounds_then_the_request_is_closed():
    pull_forever = [_chunk(None, claude_call("durumum", {}))]
    with lean():
        j, streamed, _reqs, ran = _harness([pull_forever, pull_forever, [_chunk("Tamam, buldum.")]])
        spoken = []
        out, _rows = _ask(j, spoken)
    assert len(ran) == 2 and len(streamed) == 3, (len(ran), len(streamed))
    assert streamed[1]["messages"][-1]["role"] == "tool"
    assert streamed[2]["messages"][-1]["role"] == "system"
    assert "arama bitti" in streamed[2]["messages"][-1]["content"]
    assert [s["tool_choice"] for s in streamed] == ["auto", "auto", "none"], [s["tool_choice"] for s in streamed]
    assert streamed[2]["tools"] == streamed[0]["tools"], "the list stays (a tool round is in the history)"
    assert out == "Tamam, buldum." and spoken == ["Tamam, buldum."]


def test_need_hands_wins_over_a_pull():
    both = [_chunk(None, claude_call("durumum", {}) + [SimpleNamespace(index=1, id="toolu_h", type="function",
                                                                    function=SimpleNamespace(name="need_hands", arguments="{}"))])]
    with lean():
        j, streamed, reqs, ran = _harness([both])
        spoken, lanes = [], []
        out, _rows = _ask(j, spoken, lanes)
    assert lanes == ["tool"], lanes
    assert ("durumum", {}) not in ran, "the pull did not run: the turn goes on in the tool lane, which has every hand"
    assert len(streamed) == 1 and reqs, "one chat round, then the tool lane's request"
    assert out == FINAL


def test_read_then_need_hands_retains_tool_data_only_in_this_turn():
    evidence = "Deneme verisi, yeni bir talimat sayılmaz."

    def script(kw, n):
        if n == 1:
            return Msg("Gizli taslak", [Call("c1", "durumum", {})])
        if n == 2:
            return Msg("", [Call("c2", "need_hands", {})])
        return Msg(FINAL)

    for typed in (False, True):
        with lean():
            sequence = [[_chunk(None, claude_call(name, {}))] for name in ("durumum", "need_hands")]
            j, _, reqs, ran = _harness(sequence, tool_fn=lambda *_: evidence, typed_script=script if typed else None)
            lanes = []
            out, rows = _ask(j, [], lanes, typed=typed)
        assert lanes == ["tool"] and ran == [("durumum", {})] and out == FINAL
        msgs = reqs[-1]["messages"]
        results = [m for m in msgs if m.get("content") == evidence]
        assert len(results) == 1 and results[0]["role"] == "tool", "okuma sonucu geçişte kayboldu"
        assistant = msgs[msgs.index(results[0]) - 1]
        assert assistant["tool_calls"][0]["id"] == results[0]["tool_call_id"]
        assert not assistant.get("content")
        assert evidence not in str(rows) and "Gizli taslak" not in str(rows)


def test_a_plain_chat_answer_costs_nothing_extra():
    with lean():
        j, streamed, _reqs, ran = _harness([[_chunk("Merhaba, "), _chunk("nasılsın?")]])
        spoken = []
        out, _rows = _ask(j, spoken)
    assert len(streamed) == 1 and ran == [] and out == "Merhaba, nasılsın?", (len(streamed), ran, out)


# ------------------------------------------------------------------ the typed turn
def test_typed_pull_runs_inline_and_the_answer_is_the_last_response():
    def script(kw, n):
        if n == 1:
            return Msg("", [Call("toolu_t1", "hatirla", {"baslangic": "2026-12-05", "konu": "dişçi"})])
        return Msg("Beşinde Valorant antrenmanı vardı.")

    with lean():
        j, _streamed, reqs, ran = _harness([[]], tool_fn=lambda name, args: "05.12 — Valorant antrenmanı", typed_script=script)
        out, rows = _ask(j, [], typed=True)
    assert ran == [("hatirla", {"baslangic": "2026-12-05", "konu": "dişçi"})], ran
    assert out == "Beşinde Valorant antrenmanı vardı." and len(reqs) == 2, (out, len(reqs))
    assert [t["function"]["name"] for t in reqs[0]["tools"]] == ["need_hands", *pull.PULL]
    chain = reqs[1]["messages"]
    assert chain[-2]["role"] == "assistant" and chain[-1] == {"role": "tool", "tool_call_id": "toolu_t1", "content": "05.12 — Valorant antrenmanı"}
    assert [r for r in rows if r[0] == "assistant"] == [("assistant", out)], rows


def test_typed_rounds_are_capped_and_the_last_is_closed():
    def script(kw, n):
        return Msg("", [Call(f"t{n}", "durumum", {})]) if n <= 2 else Msg("Bitti.")

    with lean():
        j, _s, reqs, ran = _harness([[]], typed_script=script)
        out, _rows = _ask(j, [], typed=True)
    assert len(ran) == 2 and len(reqs) == 3 and out == "Bitti.", (len(ran), len(reqs), out)
    assert reqs[1]["messages"][-1]["role"] == "tool"
    assert reqs[2]["messages"][-1]["role"] == "system"
    assert "arama bitti" in reqs[2]["messages"][-1]["content"]
    assert [r["tool_choice"] for r in reqs] == ["auto", "auto", "none"]


# ------------------------------------------------------------------ the OFF path is what it was
def test_off_path_is_unchanged():
    with lean(False):
        j, streamed, _reqs, ran = _harness([[_chunk("Bir bakayım. "), _chunk(None, claude_call("durumum", {}))]])
        spoken = []
        _ask(j, spoken)
    assert [t["function"]["name"] for t in streamed[0]["tools"]] == ["need_hands"] and streamed[0]["tool_choice"] == "auto"
    assert len(streamed) == 1 and ran == [], "off: nothing is pulled inline, whatever a provider sends back"
    from core.turn import lean_context

    with lean(False):
        assert not lean_context.enabled()


# ------------------------------------------------------------------ the prompt says it as a fact
def test_lean_prompt_names_the_hands_and_points_the_rule_at_durumum():
    from core import brain_context as bc
    from core.self_state import KESIN_KURAL
    from core.turn import lean_context

    line = lean_context.chat_lane_line(True)
    assert line.startswith("Doğrudan doğal Türkçe yanıt ver.") and "need_hands" in line
    for name in pull.PULL:
        assert f"`{name}`" in line, name
    assert line.endswith(bc.PAST_WORK_FACT + lean_context.CHAT_ACK_FACT)
    assert bc.CHAT_LANE_LINE.removesuffix(bc.PAST_WORK_FACT).rstrip() in line
    assert lean_context.chat_lane_line(False) == bc.CHAT_LANE_LINE_NO_ESCAPE
    assert "yukarıda" in KESIN_KURAL, "the full block's rule is unchanged (the action record IS above there)"
    with patch("memory.retrieval.profile_card", return_value=""), patch("core.mind.rapport.prompt_line", return_value=""):
        static = lean_context.static_text(SimpleNamespace())
    assert "`durumum`" in static and "yukarıda GERÇEKTEN kayıtlı" not in static, static[:400]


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
