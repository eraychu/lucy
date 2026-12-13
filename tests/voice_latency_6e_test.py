"""Slice 6e (voice latency): the new latency marks / usage fields, the stepped chat-history window, the embed
connection reuse + stale-connection retry, and the `tur` label path of send_chat -> memory_gist."""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import httpx  # noqa: E402

from core import latency as L  # noqa: E402

L.LOGS_DIR = Path(tempfile.mkdtemp(prefix="lucy_6e_test_"))

RESULTS: list[str] = []
FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name} {detail}".rstrip()
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


def test_note_usage() -> None:
    L._reset_for_tests()
    L.turn_start(src="voice")
    usage = SimpleNamespace(prompt_tokens=20000, prompt_cache_hit_tokens=15000, cache_write_5m_tokens=1000,
                            cache_write_1h_tokens=500, completion_tokens=240, thinking_tokens=170)
    L.note_usage(usage)
    L.mark_once("llm_first_chunk")
    L.finish(expect_audio=False)
    rec = list(L._RECENT)[-1]
    check("usage fields on the record",
          (rec.get("tok_in"), rec.get("tok_cache_read"), rec.get("tok_cache_write"), rec.get("tok_out"),
           rec.get("tok_think")) == (20000, 15000, 1500, 240, 170), str(rec))
    check("first_chunk mark present", "llm_first_chunk_at_ms" in rec, str(rec))
    L._reset_for_tests()
    L.note_usage({"prompt_tokens": 5})   # no open turn / dict form: never raises
    check("note_usage without a turn does not raise", True)


def test_provider_usage_thinking() -> None:
    from core.llm.providers import anthropic_provider as AP
    u = SimpleNamespace(input_tokens=15, cache_read_input_tokens=100, cache_creation_input_tokens=50, output_tokens=237,
                        cache_creation=None, output_tokens_details=SimpleNamespace(thinking_tokens=172))
    d = AP._usage(u)
    check("provider usage carries thinking_tokens", d["thinking_tokens"] == 172 and d["completion_tokens"] == 237, str(d))
    u2 = SimpleNamespace(input_tokens=1, cache_read_input_tokens=0, cache_creation_input_tokens=0, output_tokens=3,
                         cache_creation=None)
    check("usage without details -> 0 thinking", AP._usage(u2)["thinking_tokens"] == 0)


def test_stepped_history_window() -> None:
    from core import brain as B
    ids = {"latest": 100}

    def fake_latest():
        return ids["latest"]

    def fake_history(limit=20, min_id=0):
        rows = [i for i in range(min_id + 1, ids["latest"] + 1)][-limit:]
        return [{"role": "user", "content": f"m{i}"} for i in rows]

    j = B.Jarvis.__new__(B.Jarvis)
    j._session_min_id = 0
    with patch.object(B, "get_latest_message_id", fake_latest), patch.object(B, "get_history", fake_history):
        first = j._history_window()
        check("first window is the last HISTORY_MIN messages", len(first) == B.HISTORY_MIN, str(len(first)))
        start = first[0]["content"]
        stable = True
        prev = first
        sizes = [len(first)]
        for _ in range(B.HISTORY_MAX - B.HISTORY_MIN):   # messages arrive; the window start must not move
            ids["latest"] += 1
            w = j._history_window()
            stable = stable and w[0]["content"] == start and w[:len(prev)] == prev
            prev = w
            sizes.append(len(w))
        check("start fixed while the window grows (prefix byte-identical)", stable, str(sizes[-3:]))
        check("window grows to HISTORY_MAX", sizes[-1] == B.HISTORY_MAX, str(sizes[-1]))
        ids["latest"] += 1
        w = j._history_window()
        check("past HISTORY_MAX it drops back to HISTORY_MIN", len(w) == B.HISTORY_MIN, str(len(w)))
        j._session_min_id = ids["latest"] - 2   # a new session: older messages never come back
        w = j._history_window()
        check("session boundary respected", len(w) == 2, str(len(w)))


class _Resp:
    status_code = 200

    def json(self):
        return {"embedding": {"values": [3.0, 4.0]}}


def test_embed_stale_connection_retry() -> None:
    from memory import embeddings as E
    E.reset_backoff()
    E._QUERY_CACHE.clear()
    calls = []

    def post(url, **kw):
        calls.append(1)
        if len(calls) == 1:
            raise httpx.RemoteProtocolError("server disconnected")
        return _Resp()

    with patch.object(E, "GEMINI_API_KEY", "k"), patch.object(E._HTTP, "post", post):
        v = E.embed_query("stale conn query")
    check("stale kept-alive connection retried once", len(calls) == 2 and v is not None, str(calls))
    check("a stale connection is not a backoff failure", E.embed_status()["fails"] == 0, str(E.embed_status()))
    pool = getattr(E._HTTP._transport, "_pool", None)
    check("embed client keeps connections for voice-turn gaps",
          pool is None or getattr(pool, "_keepalive_expiry", 120) >= 60, str(getattr(pool, "_keepalive_expiry", None)))

    E._QUERY_CACHE.clear()
    calls.clear()

    def post_timeout(url, **kw):
        calls.append(1)
        raise httpx.ReadTimeout("slow")

    with patch.object(E, "GEMINI_API_KEY", "k"), patch.object(E._HTTP, "post", post_timeout):
        v = E.embed_query("timeout query")
    check("a timeout is NOT retried and does back off", len(calls) == 1 and v is None and E.embed_status()["fails"] == 1)
    E.reset_backoff()


def test_send_chat_tur_label() -> None:
    from core.nervous_system import frontend_bridge as F
    import jarvis_bridge as JB
    seen = []

    class Gist:
        @staticmethod
        def append_turn(role, text, tur=None):
            seen.append((role, text, tur))

    import core
    with patch.object(JB, "_send", lambda payload: None), patch.dict(sys.modules, {"core.memory_gist": Gist}), \
            patch.object(core, "memory_gist", Gist, create=True):
        F.send_chat("assistant", "kaldığım yerden", tur="devam")
        F.send_chat("assistant", "normal satır")
    check("tur label reaches memory_gist.append_turn", ("assistant", "kaldığım yerden", "devam") in seen, str(seen))
    check("no label -> unchanged two-argument call", ("assistant", "normal satır", None) in seen, str(seen))

    from core import memory_gist as MG
    recs = []
    with patch.object(MG, "_append_rec", recs.append), patch.object(MG, "_speech_meta", lambda: {"tur": "cevap", "kanal": "ses"}):
        MG.append_turn("assistant", "kaldığım yerden", tur="devam")
        MG.append_turn("assistant", "normal")
        MG.append_turn("user", "söz", tur="devam")
    check("explicit tur overrides _speech_meta", recs[0].get("tur") == "devam" and recs[0].get("kanal") == "ses", str(recs[0]))
    check("no tur -> _speech_meta's kind", recs[1].get("tur") == "cevap", str(recs[1]))
    check("Eray's lines never carry a tur", "tur" not in recs[2], str(recs[2]))


def _chat_kw(effort=None, think="off", tools=None, extra_msgs=()):
    dyn = {"role": "system", "content": "Simdi: 21:14."}
    if effort:
        dyn["_lucy_effort"] = effort
    if think:
        dyn["_lucy_think"] = think
    kw = {"model": "claude-sonnet-5-5", "max_tokens": 3072, "stream": True,
          "messages": [{"role": "system", "content": "S" * 50}, {"role": "user", "content": "selam"},
                       {"role": "assistant", "content": "selam Eray"}, {"role": "user", "content": "nasilsin"},
                       *extra_msgs, dyn]}
    if tools:
        kw["tools"] = tools
    return kw


def test_first_stream_no_think_request_shape() -> None:
    from core.llm.providers import anthropic_provider as AP
    req, _jm, _ctx = AP._build_request({**_chat_kw("low"), "_lucy_purpose": "chat"}, True)
    check("chat first stream: thinking between_tools", req["thinking"] == {"type": "between_tools"}, str(req["thinking"]))
    check("effort low, no per-message effort beta", req["output_config"] == {"effort": "low"}
          and "mid-conversation-output-config-2026-07-01" not in req["betas"], str(req["output_config"]))
    # D1 (audit 2026-12-13): only `low` (az / no understanding yet) runs thinking-off; `orta` thinks (adaptive medium)
    req, _, _ = AP._build_request({**_chat_kw(None), "_lucy_purpose": "chat"}, True)
    check("no level yet (speculative stream) = low, no thinking", req["thinking"] == {"type": "between_tools"}
          and req["output_config"] == {"effort": "low"}, str(req["thinking"]))
    req, _, _ = AP._build_request({**_chat_kw("medium"), "_lucy_purpose": "chat"}, True)
    check("medium (orta) keeps adaptive thinking", req["thinking"]["type"] == "adaptive"
          and any((m.get("output_config") or {}).get("effort") == "medium" for m in req["messages"]),
          str(req["thinking"]))
    for lvl in ("high", "xhigh"):   # the redo for a deep turn / understanding already deep: adaptive thinking
        req, _, _ = AP._build_request({**_chat_kw(lvl), "_lucy_purpose": "chat"}, True)
        check(f"effort {lvl} keeps adaptive thinking", req["thinking"]["type"] == "adaptive", str(req["thinking"]))
    base, _, _ = AP._build_request({**_chat_kw("low", think=None), "_lucy_purpose": "chat"}, True)
    check("no mark (flag off) = the unchanged adaptive request", base["thinking"]["type"] == "adaptive"
          and base["output_config"]["effort"] == "medium", str(base["thinking"]))
    other, _, _ = AP._build_request({**_chat_kw("low"), "_lucy_purpose": "critic"}, True)
    check("other purposes are untouched", other["thinking"] != {"type": "between_tools"} or
          AP.profile_for("critic", "claude-sonnet-5-5")["thinking"]["type"] == "between_tools")
    opus, _, _ = AP._build_request({**_chat_kw("low"), "model": "claude-opus-5-5", "_lucy_purpose": "chat"}, True)
    check("Opus is never switched", opus["thinking"]["type"] == "adaptive", str(opus["thinking"]))


def test_tool_turns_unchanged() -> None:
    from core.llm.providers import anthropic_provider as AP
    tools = [{"type": "function", "function": {"name": "t", "description": "d", "parameters": {"type": "object", "properties": {}}}}]
    with_mark, _, _ = AP._build_request({**_chat_kw("medium", tools=tools), "_lucy_purpose": "chat"}, False)
    without, _, _ = AP._build_request({**_chat_kw("medium", think=None, tools=tools), "_lucy_purpose": "chat"}, False)
    check("tool request is byte-identical with and without the mark", with_mark == without)
    tool_round = [{"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "type": "function",
                   "function": {"name": "t", "arguments": "{}"}}]}, {"role": "tool", "tool_call_id": "c1", "content": "ok"}]
    a, _, _ = AP._build_request({**_chat_kw("medium", extra_msgs=tool_round), "_lucy_purpose": "chat"}, True)
    b, _, _ = AP._build_request({**_chat_kw("medium", think=None, extra_msgs=tool_round), "_lucy_purpose": "chat"}, True)
    check("a request with a tool round in history is unchanged by the mark", a["thinking"] == b["thinking"]
          and a["thinking"]["type"] == "adaptive")


def test_flag_and_gateway_strip() -> None:
    from core import config, llm_gateway as G
    # eval 2026-12-13 a4: a trap question rated `az` was answered by the thinking-off stream ("On iki" vs 7)
    check("flag default is OFF (first stream thinks adaptively at low)", config.get("llm.chat_first_stream_no_think") is False)
    from core.llm.providers import anthropic_provider as AP
    req, _, _ = AP._build_request({**_chat_kw("low", think=None), "_lucy_purpose": "chat"}, True)
    check("default first stream: adaptive thinking, per-message effort low",
          req["thinking"]["type"] == "adaptive"
          and any((m.get("output_config") or {}).get("effort") == "low" for m in req["messages"]),
          str(req["thinking"]) + str([m.get("output_config") for m in req["messages"]]))
    check("…and the thinking is never displayed (display omitted: nothing to speak)",
          "display" not in req["thinking"] or req["thinking"]["display"] == "omitted", str(req["thinking"]))
    msgs = [{"role": "system", "content": "x"}, {"role": "system", "content": "d", "_lucy_effort": "low", "_lucy_think": "off"}]
    out = G._strip_effort_marks(msgs)
    check("other providers never see the think mark", all("_lucy_think" not in m and "_lucy_effort" not in m for m in out))
    from core import brain as B
    with patch.dict("os.environ", {"JARVIS_LLM_CHAT_FIRST_NO_THINK": "true"}):
        d = {"role": "system", "content": "d"}
        B._first_stream_no_think(d)
    check("flag on (opt-in) -> brain marks the dynamic block", d.get("_lucy_think") == "off")
    d2 = {"role": "system", "content": "d"}
    B._first_stream_no_think(d2)
    check("default -> no mark", "_lucy_think" not in d2)



def test_marks_own_cache_segment() -> None:
    import inspect
    from core import brain as B
    from core import brain_context as BC
    from core.llm.providers import anthropic_provider as AP
    SEP = chr(10) * 2
    parts = ["IDENTITY", "LANE LINE", "VOICE", "DIRECTIVE"]
    with patch("soul.persona.marks_section", lambda: ""):
        m = B._system_message(parts)
    check("no marks: the one plain system message it always was",
          m == {"role": "system", "content": SEP.join(parts)})
    with patch("soul.persona.marks_section", lambda: "[ISARETLER] x"):
        m = B._system_message(parts)
    c = m["content"]
    check("marks: identity / marks (1h segment) / rest",
          [b["text"] for b in c] == ["IDENTITY", "[ISARETLER] x", SEP.join(parts[1:])]
          and c[1].get("_lucy_cache") == "1h" and c[2].get("_lucy_cache") == "1h" and "_lucy_cache" not in c[0], str(c))
    kw = {"model": "claude-sonnet-5-5", "max_tokens": 100, "messages": [m, {"role": "user", "content": "selam"},
          {"role": "assistant", "content": "a"}, {"role": "user", "content": "b"}], "_lucy_purpose": "chat"}
    req, _, _ = AP._build_request(kw, True)
    sysb = req["system"]
    # CACHE_RC 2026-12-13: the rest ends its own breakpoint (a history-window reset no longer re-bills it)
    check("adapter: identity, marks and the rest each end a breakpoint; with the history one = the 4 allowed",
          [b["text"] for b in sysb][:2] == ["IDENTITY", "[ISARETLER] x"] and all("cache_control" in b for b in sysb)
          and len(AP._breakpoints(req)) == AP.MAX_BREAKPOINTS,
          str([(b["text"][:12], "cache_control" in b) for b in sysb]))
    from core import llm_gateway as G
    flat = G._strip_cache_marks([m])[0]["content"]
    check("other providers get plain text", isinstance(flat, str) and "[ISARETLER] x" in flat, str(flat)[:80])
    check("chat identity is built without marks", "identity(marks=False)" in inspect.getsource(BC.ContextMixin._build_context))


def test_voice_answers_are_spoken_form() -> None:
    """eval 2026-12-13 g2: a tool-lane web answer in voice mode was read aloud as «- **Flashbulb (Q, 250 kredi):** …»."""
    from core.turn import speech as SP
    check("list dash + bold removed", SP.speech_form("- **Flow (C, 200 kredi):** Bir çapa kurar.") == "Flow (C, 200 kredi): Bir çapa kurar.")
    check("header and backticks removed", SP.speech_form("## Özet `kod`") == "Özet kod")
    check("a minus glued to a number stays", SP.speech_form("Hava -5 derece - soğuk.") == "Hava -5 derece - soğuk.")
    got = []
    w = SP._wrap_directives(lambda x: got.append(x), spoken=True)
    w("- **Pasif, Telekinezi:** Silahları uzaktan alır.")
    check("voice mode: every lane's sentence reaches the sink spoken", got == ["Pasif, Telekinezi: Silahları uzaktan alır."], str(got))
    got2 = []
    SP._wrap_directives(lambda x: got2.append(x))("**kalın** yazı")
    check("typed mode keeps the text as written", got2 == ["**kalın** yazı"], str(got2))
    import inspect
    from core import brain as B
    from core import brain_context as BC
    src = inspect.getsource(BC.ContextMixin._build_context)
    check("VOICE_TOOL_ANSWER_NOTE" in src and "if needs_tools:" in src, "tool lane in voice mode: spoken-form note in dyn")
    check("liste" in BC.VOICE_TOOL_ANSWER_NOTE and "sesle" in BC.VOICE_TOOL_ANSWER_NOTE, BC.VOICE_TOOL_ANSWER_NOTE)
    ask = inspect.getsource(B.Jarvis._ask_impl) if hasattr(B.Jarvis, "_ask_impl") else inspect.getsource(B)
    check("spoken=voice_mode" in ask and "VOICE_TOOL_ANSWER_NOTE not in dyn" in ask,
          "the wrapper speaks spoken form; a chat->tool escalation adds the note too")


def main() -> int:
    for t in (test_note_usage, test_provider_usage_thinking, test_stepped_history_window,
              test_embed_stale_connection_retry, test_send_chat_tur_label,
              test_first_stream_no_think_request_shape, test_tool_turns_unchanged, test_flag_and_gateway_strip,
              test_marks_own_cache_segment, test_voice_answers_are_spoken_form):
        try:
            t()
        except Exception as exc:  # noqa: BLE001
            check(t.__name__, False, f"{type(exc).__name__}: {exc}")
    print("\n".join(RESULTS))
    print(f"\n{len(RESULTS) - len(FAILS)}/{len(RESULTS)} passed")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
