"""Prompt-cache cost (cachecost slice, 2026-12-05): the request layout of every lane, with fakes only (no network).

1. Two consecutive tool-lane turns with different volatile context share a byte-identical cached prefix
   (tools, system, history up to the user turn) and the same top-level thinking/effort/betas.
2. At most 4 cache breakpoints in any lane (a fifth is a 400 that fails the turn), and the TTL order is valid
   (no 1 h breakpoint after a 5 m one: docs, prompt-caching "Automatic vs explicit breakpoints").
3. A tool turn's first request puts a breakpoint after its volatile block (round 2 reads it); the plain chat lane,
   later rounds, a closed round and the switched-off flag do not.
4. The TTL history stays per purpose (both lanes feed it): measured better than one per cache line.
5. The cost line prices 5 m and 1 h writes correctly (1.25x / 2x).
6. A stream closed early (the discarded speculative chat stream) still lands in the token ledger, exactly once.
7. Two consecutive SPOKEN chat turns built like `brain._ask_impl` keep turn 1's prefix (up to its last breakpoint)
   byte-identical in turn 2, also after a reply longer than HISTORY_MSG_CAP (CACHE_RC 2026-12-13).
"""
import copy
import json
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="cache_cost_"))
os.environ["JARVIS_LOG_DIR"] = str(TMP / "logs")
os.environ["JARVIS_USAGE_FILE"] = str(TMP / "usage.json")
os.environ.setdefault("JARVIS_DB_PATH", str(TMP / "jarvis.db"))   # core.brain (spoken-turn test) never touches a real store

import anthropic  # noqa: E402
import httpx2  # noqa: E402

from core import llm_gateway as gw  # noqa: E402
from core.llm.providers import anthropic_provider as AP  # noqa: E402

PASS = 0
SONNET = "claude-sonnet-5-5"
TOOLS = [{"type": "function", "function": {
    "name": n, "description": f"{n} aracı", "parameters": {"type": "object", "properties": {"x": {"type": "string"}}}}}
    for n in ("open_app", "read_file", "write_file", "list_dir")]
STATIC = "KIM: Lucy. " * 40
MARKS = "[ISARETLER] ornek isaret " * 5


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def strip_cc(obj):
    """The same structure without `cache_control` keys: the moving marker is not part of the cached bytes."""
    if isinstance(obj, dict):
        return {k: strip_cc(v) for k, v in obj.items() if k != "cache_control"}
    if isinstance(obj, list):
        return [strip_cc(v) for v in obj]
    return obj


def system_msg(marks: bool = False):
    if not marks:
        return {"role": "system", "content": STATIC}
    return {"role": "system", "content": [{"type": "text", "text": STATIC},
                                          {"type": "text", "text": MARKS, "_lucy_cache": "1h"},
                                          {"type": "text", "text": "serbest bolum"}]}


def dyn_msg(text, level="medium"):
    return {"role": "system", "content": text, "_lucy_effort": level}


HIST = [{"role": "user", "content": "selam"}, {"role": "assistant", "content": "merhaba Eray"}]


def tool_exchange(i=1):
    return [{"role": "assistant", "content": None, "tool_calls": [
                {"id": f"toolu_{i}", "type": "function", "function": {"name": "read_file", "arguments": "{}"}}]},
            {"role": "tool", "tool_call_id": f"toolu_{i}", "content": "yarin sut al"}]


def build(messages, tools=True, purpose="chat", tool_choice="auto", no_dyn_cache=False):
    kw = {"messages": copy.deepcopy(messages), "model": SONNET, "_lucy_purpose": purpose, "max_tokens": 3072}
    if tools:
        kw["tools"] = TOOLS
        kw["tool_choice"] = tool_choice
    if no_dyn_cache:
        kw["_lucy_no_dyn_cache"] = True
    req, _json, _ctx = AP._build_request(kw, False)
    return req


def breakpoints(req):
    return AP._breakpoints(req)


def ttl_of(block):
    return (block.get("cache_control") or {}).get("ttl", "5m")


def ttl_order_ok(req):
    """No 1 h breakpoint after a 5 m one, in prefix order (tools -> system -> messages)."""
    seen_5m = False
    for _kind, holder, i in breakpoints(req):
        if ttl_of(holder[i]) == "1h":
            if seen_5m:
                return False
        else:
            seen_5m = True
    return True


def test_prefix_identical_across_turns():
    u1 = {"role": "user", "content": "Masaüstündeki not.txt dosyasını oku"}
    t1 = [system_msg()] + HIST + [u1, dyn_msg("[dinamik] saat 14:37 | ruh hali sakin | " + "a" * 400)]
    hist2 = HIST + [u1, {"role": "assistant", "content": "yarin sut al yaziyor"}]
    t2 = [system_msg()] + hist2 + [{"role": "user", "content": "baska dosya var mi"},
                                   dyn_msg("[dinamik] saat 14:41 | ruh hali merakli | " + "b" * 500, "low")]
    r1, r2 = build(t1), build(t2)
    check(strip_cc(r1["tools"]) == strip_cc(r2["tools"]), "the tool list is byte-identical between turns")
    check(r1["system"] == r2["system"], "the static system blocks (and their markers) are identical")
    for k in ("thinking", "model", "betas", "tool_choice"):
        check(r1[k] == r2[k], f"top-level {k} is the same on both turns")
    check(r1["output_config"] == r2["output_config"], "top-level effort is pinned; the turn's level rides in the volatile block")
    # everything up to and including the first turn's user message is the previous request's prefix
    k = max(i for i, m in enumerate(r1["messages"]) if m["role"] == "user")

    def norm(msgs):   # a plain string and a one-block text list render to the same prompt text
        return [{**m, "content": [{"type": "text", "text": m["content"]}] if isinstance(m["content"], str) else m["content"]}
                for m in strip_cc(msgs)]
    check(norm(r1["messages"][:k + 1]) == norm(r2["messages"][:k + 1]),
          "the history up to the user turn is byte-identical between turns")
    # and the volatile block of turn 1 is NOT part of turn 2's prefix (it sits after the cached history)
    check(r2["messages"][k + 1]["role"] == "assistant", "turn 2: the old volatile block is gone, history continues")
    check(r1["messages"][-1]["role"] == "system" and r2["messages"][-1]["role"] == "system", "volatile block last")


def test_breakpoint_count_and_ttl_order():
    for ttl in ("1h", "5m", ""):
        for marks in (False, True):
            with patch.object(AP, "purpose_ttl", lambda p, ttl=ttl: ttl):
                msgs = [system_msg(marks)] + HIST + [{"role": "user", "content": "x"}, dyn_msg("dyn " * 30)]
                for label, req in (("tool r1", build(msgs)),
                                   ("tool r2", build(msgs + tool_exchange())),
                                   ("tool closed", build(msgs + tool_exchange(), tool_choice="none")),
                                   ("chat", build(msgs, tools=False)),
                                   ("single", build([system_msg(marks), {"role": "user", "content": "x"}], tools=False))):
                    n = len(breakpoints(req))
                    check(n <= AP.MAX_BREAKPOINTS, f"{label} ttl={ttl!r} marks={marks}: {n} breakpoints")
                    check(ttl_order_ok(req), f"{label} ttl={ttl!r} marks={marks}: TTL order invalid")


def test_limit_breakpoints_drops_cheapest_first():
    cc5, cc1 = {"type": "ephemeral"}, {"type": "ephemeral", "ttl": "1h"}
    req = {"tools": [{"name": "a"}, {"name": "b", "cache_control": cc1}],
           "system": [{"type": "text", "text": "i", "cache_control": cc1}, {"type": "text", "text": "m", "cache_control": cc1}],
           "messages": [{"role": "user", "content": [{"type": "text", "text": "u", "cache_control": cc5}]},
                        {"role": "system", "content": [{"type": "text", "text": "d", "cache_control": cc5}]}]}
    AP._limit_breakpoints(req)
    kinds = [(k, i) for k, _h, i in breakpoints(req)]
    check(len(kinds) == 4, f"five become four: {kinds}")
    check(("tool", 1) in kinds and ("system", 1) in kinds, "the tools and the LAST system breakpoint stay")
    check("cache_control" not in req["system"][0], "the identity breakpoint goes first (marks keep their own)")
    check(len([k for k in kinds if k[0] == "message"]) == 2, "the history and volatile-block breakpoints stay")
    one = {"tools": [], "system": [], "messages": [{"role": "user", "content": [{"type": "text", "text": "u", "cache_control": cc5}]}]}
    AP._limit_breakpoints(one)
    check(len(breakpoints(one)) == 1, "under the limit nothing changes")


def test_dynamic_block_breakpoint():
    base = [system_msg()] + HIST + [{"role": "user", "content": "x"}, dyn_msg("dyn " * 200)]
    r1 = build(base)
    last = r1["messages"][-1]
    check(last["role"] == "system" and isinstance(last["content"], list)
          and last["content"][-1].get("cache_control") == {"type": "ephemeral"}, f"round 1: volatile block ends a breakpoint: {last}")
    check(last.get("output_config") == {"effort": "medium"}, "the per-message effort stays on the block")
    user = r1["messages"][-2]
    check(user["role"] == "user" and user["content"][-1].get("cache_control") == {"type": "ephemeral"},
          "and the history breakpoint stays on the user turn (the NEXT turn reads up to there)")
    r2 = build(base + tool_exchange())
    dyn2 = [m for m in r2["messages"] if m["role"] == "system"][0]
    check(not any("cache_control" in b for b in (dyn2["content"] if isinstance(dyn2["content"], list) else [])),
          "round 2: the volatile block is read from round 1, not marked again")
    last_user = r2["messages"][-1]
    check(last_user["role"] == "user" and last_user["content"][-1].get("cache_control") == {"type": "ephemeral"},
          "round 2: the history breakpoint moves to the newest tool result")
    chat = build(base, tools=False)
    check(all("cache_control" not in b for m in chat["messages"] if m["role"] == "system"
              for b in (m["content"] if isinstance(m["content"], list) else [])),
          "the plain chat lane (a single answer) does not pay 0.25x for a read that never comes")
    closed = build(base, tool_choice="none")
    check(not any(isinstance(m["content"], list) and any("cache_control" in b for b in m["content"])
                  for m in closed["messages"] if m["role"] == "system"), "a closed round is a single answer too")
    with patch.object(AP, "DYN_BREAKPOINT", False):
        off = build(base)
    check(isinstance(off["messages"][-1]["content"], str), "the flag switches it off: the old layout, byte for byte")
    # a fuse / addendum system message after tool results is not a volatile block worth caching
    r3 = build(base + tool_exchange() + [{"role": "system", "content": "dur"}])
    check(r3["messages"][-1].get("content") == "dur" or r3["messages"][-1]["content"][0].get("cache_control") is None,
          "a late system note after a tool round is never marked")


def test_no_dyn_cache_steering_is_claude_only():
    AP._CALL_T.clear()
    base = [system_msg()] + HIST + [{"role": "user", "content": "x"}, dyn_msg("dyn " * 200)]
    default = build(base)
    check(isinstance(default["messages"][-1]["content"], list)
          and default["messages"][-1]["content"][-1].get("cache_control") == {"type": "ephemeral"},
          "default: the volatile block ends a breakpoint")
    steered = build(base, no_dyn_cache=True)
    last = steered["messages"][-1]
    check(last["role"] == "system" and isinstance(last["content"], str)
          and last.get("output_config") == {"effort": "medium"},
          f"no-dyn-cache: the volatile block stays a plain system message with effort: {last}")
    user = steered["messages"][-2]
    check(user["role"] == "user" and isinstance(user["content"], list)
          and user["content"][-1].get("cache_control") == {"type": "ephemeral"},
          "no-dyn-cache: the history breakpoint on the user turn stays")
    kinds = {kind for kind, _holder, _i in breakpoints(steered)}
    check(kinds == {"tool", "system", "message"}, f"no-dyn-cache: same three prefix breakpoints: {kinds}")
    for provider in ("anthropic", "bedrock"):
        out = gw._prepare(provider, "chat", {"messages": [], "_lucy_no_dyn_cache": True})
        check(out.get("_lucy_no_dyn_cache") is True, f"{provider}: the steering marker reaches the provider")
    for provider in ("deploy", "deepseek", "openrouter", "groq", "gemini"):
        out = gw._prepare(provider, "chat", {"messages": [], "_lucy_no_dyn_cache": True})
        check("_lucy_no_dyn_cache" not in out, f"{provider}: the steering marker is stripped")


def test_ttl_history_is_per_purpose():
    # Both lanes of a purpose share one call history (measured better than one per lane on real call times).
    AP._CALL_T.clear()
    msgs = [system_msg()] + HIST + [{"role": "user", "content": "x"}, dyn_msg("d")]
    kw = {"messages": msgs, "model": SONNET, "_lucy_purpose": "chat"}
    AP._build_request({**kw, "tools": TOOLS, "tool_choice": "auto"}, False)
    AP._build_request(dict(kw), False)
    check(len(AP._CALL_T.get("chat", [])) == 2 and set(AP._CALL_T) == {"chat"},
          f"chat and tool lane requests are noted under the purpose: {({k: len(v) for k, v in AP._CALL_T.items()})}")
    t0 = 1_800_000_000.0
    AP._CALL_T.clear()
    AP._CALL_T["chat"] = [t0 + 20 * i for i in range(12)]
    check(AP.purpose_ttl("chat") == "5m", "a burst keeps the cheap 5 m write")
    AP._CALL_T["chat"] = [t0 + 1500 * i for i in range(10)]
    check(AP.purpose_ttl("chat") == "1h", "a call every ~25 min: 1 h")
    AP._CALL_T.clear()


def test_cost_prices_1h_writes():
    got = {}
    with patch.object(gw.metrics, "record_cost", lambda model, usd, own_work=False, tokens=None: got.update(usd=usd, tok=tokens)):
        usage = {"prompt_tokens": 1000 + 10000 + 2000 + 30000, "completion_tokens": 100, "prompt_cache_hit_tokens": 10000,
                 "cache_write_5m_tokens": 2000, "cache_write_1h_tokens": 30000}
        gw._record_cost("anthropic", SONNET, usage, "chat")
    # $2/M in, $0.10/M read, 5 m write 1.25x = $2.50/M, 1 h write 2x = $4/M, $10/M out (docs: models + prompt caching)
    want = (1000 * 2.0 + 10000 * 0.10 + 2000 * 2.5 + 30000 * 4.0 + 100 * 10.0) / 1e6
    check(abs(got["usd"] - want) < 1e-9, f"1 h and 5 m writes priced at 2x / 1.25x: {got['usd']} vs {want}")
    check(got["tok"] == {"uncached": 1000, "cache_write_5m": 2000, "cache_write_1h": 30000, "cache_read": 10000, "out": 100},
          f"token columns keep both TTLs apart: {got['tok']}")
    # the provider turns the API's per-TTL breakdown into those two fields
    u = SimpleNamespace(input_tokens=5, cache_read_input_tokens=7, cache_creation_input_tokens=100, output_tokens=3,
                        cache_creation=SimpleNamespace(ephemeral_1h_input_tokens=60, ephemeral_5m_input_tokens=40),
                        output_tokens_details=None)
    d = AP._usage(u)
    check(d["cache_write_1h_tokens"] == 60 and d["cache_write_5m_tokens"] == 40 and d["prompt_tokens"] == 112,
          f"usage split by TTL: {d}")


def test_openai_shaped_cached_tokens_are_priced_as_cache_reads():
    """Deploy (OpenAI-compatible) reports cache hits as `prompt_tokens_details.cached_tokens`; they were booked at the
    full input price (12-14 night: ledger showed $3.79 of backup-brain spend while the keys still answered)."""
    got = {}
    model = "deepseek-ai/deepseek-v4.1-flash-1017"
    with patch.object(gw.metrics, "record_cost", lambda model, usd, own_work=False, tokens=None: got.update(usd=usd, tok=tokens)):
        for usage in ({"prompt_tokens": 40000, "completion_tokens": 200, "prompt_tokens_details": {"cached_tokens": 32000}},
                      SimpleNamespace(prompt_tokens=40000, completion_tokens=200,
                                      prompt_tokens_details=SimpleNamespace(cached_tokens=32000))):
            gw._record_cost("deploy", model, usage, "chat")
            want = (8000 * 0.10 + 32000 * 0.003 + 200 * 0.35) / 1e6
            check(abs(got["usd"] - want) < 1e-12, f"cached part at the cache price: {got['usd']} vs {want}")
            check(got["tok"]["cache_read"] == 32000 and got["tok"]["uncached"] == 8000, f"columns: {got['tok']}")
    check(gw.metrics.cached_input({"prompt_cache_hit_tokens": 5, "prompt_tokens_details": {"cached_tokens": 9}}) == 5,
          "DeepSeek's native field wins when present")
    check(gw.metrics.cached_input({"prompt_tokens_details": None}) == 0 and gw.metrics.cached_input(None) == 0, "absent = 0")


def _sse_stream(n_deltas=6):
    ev = [{"type": "message_start", "message": {
        "id": "msg_s", "type": "message", "role": "assistant", "model": SONNET, "content": [], "stop_reason": None,
        "stop_sequence": None, "usage": {"input_tokens": 12, "output_tokens": 1, "cache_read_input_tokens": 40,
                                         "cache_creation_input_tokens": 8}}},
          {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}}]
    ev += [{"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": f"kelime{i} "}}
           for i in range(n_deltas)]
    ev += [{"type": "content_block_stop", "index": 0},
           {"type": "message_delta", "delta": {"type": "message_delta", "stop_reason": "end_turn", "stop_sequence": None},
            "usage": {"output_tokens": 9}}, {"type": "message_stop"}]
    body = "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in ev)
    return httpx2.Response(200, headers={"content-type": "text/event-stream"}, content=body.encode("utf-8"))


def test_partial_usage_of_a_closed_stream():
    r = _sse_stream()
    client = anthropic.Anthropic(api_key="test-key", max_retries=0, http_client=anthropic.DefaultHttpxClient(
        transport=httpx2.MockTransport(lambda req: httpx2.Response(r.status_code, headers=r.headers, content=r.content))))
    ad = AP.AnthropicChatAdapter(api_key="test-key", client=client)
    s = ad.chat.completions.create(model=SONNET, messages=[{"role": "user", "content": "x"}], stream=True)
    got = 0
    for ch in s:
        got += 1
        if got >= 3:
            break
    pu = s.partial_usage()
    check(pu is not None and pu["prompt_cache_hit_tokens"] == 40 and pu["cache_write_5m_tokens"] == 8
          and pu["prompt_tokens"] == 60, f"the prompt side of an unfinished stream comes from message_start: {pu}")
    s.close()

    # the gateway books it once, only when the reader closes early
    class Stream:
        def __init__(self, full):
            self.full = full
            self.chunks = [SimpleNamespace(choices=[1], usage=None), SimpleNamespace(choices=[1], usage=None)]
            if full:
                self.chunks.append(SimpleNamespace(choices=[], usage={"prompt_tokens": 100, "completion_tokens": 5}))

        def __iter__(self):
            return iter(self.chunks)

        def partial_usage(self):
            return {"prompt_tokens": 77, "completion_tokens": 2, "prompt_cache_hit_tokens": 70}

    def run(full, close_after):
        stream = Stream(full)
        slot = SimpleNamespace(provider="anthropic", key_id="t", calls=0, errors=0, cooldown=0.0, disabled=False,
                               client=SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(
                                   create=lambda **kw: stream))))
        llm, cost = [], []
        with patch.object(gw, "_pick", lambda p: slot), \
                patch.object(gw.metrics, "record_llm", lambda prov, purpose, usage: llm.append(usage)), \
                patch.object(gw.metrics, "record_call", lambda *a, **k: None), \
                patch.object(gw, "_record_cost", lambda prov, model, usage, purpose="": cost.append(usage)):
            g = gw._stream_iter("chat", 0, {"messages": []}, 40.0, [("anthropic", SONNET)])
            for n, _c in enumerate(g, 1):
                if close_after and n >= close_after:
                    g.close()
                    break
            else:
                pass
        return llm, cost

    llm, cost = run(full=False, close_after=1)
    check(len(llm) == 1 and llm[0]["prompt_tokens"] == 77 and len(cost) == 1,
          f"an early-closed stream is booked once from its partial usage: {llm} {cost}")
    llm, cost = run(full=True, close_after=0)
    check(len(llm) == 1 and llm[0]["prompt_tokens"] == 100 and len(cost) == 1, f"a finished stream is booked once: {llm}")
    llm, cost = run(full=False, close_after=0)
    check(llm == [], "a stream that ends without any usage books nothing (no crash)")


def test_chat_lane_escape_keeps_the_chat_layout():
    """The chat lane now carries ONE tiny tool (`need_hands`, core/turn/chat_escape.py). Its cache layout and thinking are
    the plain chat stream's: no tool breakpoint (the system breakpoint covers the one static tool), no volatile-block
    breakpoint (a single answer), same system/message breakpoints, `between_tools` thinking when the stream is marked
    "off", a byte-stable prefix across turns."""
    from core.turn import chat_escape

    esc = [chat_escape.DEFINITION]

    def chat(messages, tools):
        kw = {"messages": copy.deepcopy(messages), "model": SONNET, "_lucy_purpose": "chat", "max_tokens": 3072}
        if tools:
            kw["tools"], kw["tool_choice"] = tools, "auto"
        return AP._build_request(kw, True)[0]

    u1 = {"role": "user", "content": "selam nasilsin"}
    off = {"role": "system", "content": "[dinamik] saat 14:37 " + "a" * 400, "_lucy_effort": "low", "_lucy_think": "off"}
    t1 = [system_msg(True)] + HIST + [u1, off]
    plain, with_esc = chat(t1, None), chat(t1, esc)
    check([t["name"] for t in with_esc["tools"]] == ["need_hands"] and with_esc["tool_choice"] == {"type": "auto"},
          "the request carries the one escape tool, auto choice")
    check(all("cache_control" not in t for t in with_esc["tools"]), "the escape tool takes no breakpoint of its own")
    layout = lambda r: [(k, i, ttl_of(h[i])) for k, h, i in breakpoints(r)]   # noqa: E731
    check(layout(with_esc) == layout(plain), f"same breakpoints as the plain chat lane: {layout(with_esc)} vs {layout(plain)}")
    check(with_esc["thinking"] == plain["thinking"] == {"type": "between_tools"},
          "the first chat stream still runs without up-front thinking")
    check(with_esc["system"] == plain["system"] and with_esc["output_config"] == plain["output_config"],
          "system blocks and top-level effort are the plain lane's")
    check(not any(isinstance(m["content"], list) and any("cache_control" in b for b in m["content"])
                  for m in with_esc["messages"] if m["role"] == "system"), "no volatile-block breakpoint on a single answer")
    t2 = [system_msg(True)] + HIST + [u1, {"role": "assistant", "content": "iyiyim"},
                                      {"role": "user", "content": "ya sen"}, {**off, "content": "[dinamik] saat 14:41 " + "b" * 300}]
    r2 = chat(t2, esc)
    check(strip_cc(with_esc["tools"]) == strip_cc(r2["tools"]) and with_esc["system"] == r2["system"],
          "the escape tool and the system prompt are byte-stable across turns (chat-lane cache reads keep hitting)")
    check(len(breakpoints(r2)) <= AP.MAX_BREAKPOINTS and ttl_order_ok(r2) and ttl_order_ok(with_esc), "limits hold")
    # the tool lane is untouched by all of this
    tool_lane = build([system_msg(True)] + HIST + [u1, dyn_msg("dyn " * 30)])
    check(len(tool_lane["tools"]) == len(TOOLS) and "cache_control" in tool_lane["tools"][-1],
          "the tool lane keeps its full list and its own tool breakpoint")


def _norm(msgs):
    """A plain string and a one-block text list render to the same prompt text; markers are not cached bytes."""
    return [{**m, "content": [{"type": "text", "text": m["content"]}] if isinstance(m["content"], str) else m["content"]}
            for m in strip_cc(msgs)]


def test_spoken_turns_keep_the_history_prefix():
    """CACHE_RC (2026-12-13): two consecutive SPOKEN chat turns as `brain._ask_impl` builds them (the stored rows through
    `_sanitize_history(with_trail=True)`, the user's words appended because a speculative turn saves them later, the
    volatile block last). Everything up to turn 1's last breakpoint must reappear byte-identical in turn 2. A spoken turn's
    window ends on her previous reply: a reply over HISTORY_MSG_CAP was whole in turn 1 and capped in turn 2, so the
    history after it was re-written to the cache instead of read."""
    from core import brain as B
    from core.turn import chat_escape

    sent = "Yildizlar dev gaz bulutlarinin kendi kutlecekimiyle cokmesiyle olusur. "
    long_reply = sent * (B.HISTORY_MSG_CAP // len(sent) + 10)   # > HISTORY_MSG_CAP
    assert len(long_reply) > B.HISTORY_MSG_CAP
    rows1 = [{"role": "user", "content": "naber"}, {"role": "assistant", "content": "[anim: gulumse] iyiyim sen"},
             {"role": "user", "content": "dosyayi ac"},
             {"role": "assistant", "content": "actim", "trail": "open_app: ok"},
             {"role": "user", "content": "yildizlar nasil olusur uzun anlat"},
             {"role": "assistant", "content": long_reply}]
    rows2 = rows1 + [{"role": "user", "content": "peki gunes?"}, {"role": "assistant", "content": "o da bir yildiz"}]

    def spoken(rows, said, clock):
        dyn = {"role": "system", "content": f"[dinamik] saat {clock} | ruh hali degisken " + "x" * 300,
               "_lucy_effort": "low", "_lucy_think": "off"}
        msgs = [system_msg(True)] + B._sanitize_history(rows, with_trail=True) + [{"role": "user", "content": said}, dyn]
        kw = {"messages": msgs, "model": SONNET, "_lucy_purpose": "chat", "max_tokens": 3072,
              "tools": [chat_escape.DEFINITION], "tool_choice": "auto"}
        return AP._build_request(kw, True)[0]

    r1, r2 = spoken(rows1, "peki gunes?", "14:27"), spoken(rows2, "ay?", "14:28")
    check(strip_cc(r1["tools"]) == strip_cc(r2["tools"]) and r1["system"] == r2["system"], "tools + system byte-stable")
    last = max(i for i, m in enumerate(r1["messages"])
               if isinstance(m["content"], list) and any("cache_control" in b for b in m["content"]))
    check(r1["messages"][last]["role"] == "user" and r1["messages"][last + 1]["role"] == "system",
          "turn 1's last breakpoint ends the history (the user turn); only the volatile block follows it")
    check(_norm(r1["messages"][:last + 1]) == _norm(r2["messages"][:last + 1]),
          "turn 1's prefix up to its last breakpoint is byte-identical in turn 2 (history read, not re-written)")
    capped = [m for m in r1["messages"] if m["role"] == "assistant" and "Yildizlar" in str(m["content"])]
    check(len(capped) == 1 and len(str(capped[0]["content"])) < len(long_reply), "her long reply is capped already in turn 1")
    # a typed turn (the user's own words are the last stored row) keeps those words whole, as before
    typed = B._sanitize_history(rows1 + [{"role": "user", "content": "u" * (B.HISTORY_MSG_CAP + 50)}])
    check(len(typed[-1]["content"]) == B.HISTORY_MSG_CAP + 50, "the words being answered are never cut")


TESTS = [test_prefix_identical_across_turns, test_breakpoint_count_and_ttl_order, test_limit_breakpoints_drops_cheapest_first,
         test_dynamic_block_breakpoint, test_no_dyn_cache_steering_is_claude_only, test_ttl_history_is_per_purpose, test_cost_prices_1h_writes,
         test_openai_shaped_cached_tokens_are_priced_as_cache_reads,
         test_partial_usage_of_a_closed_stream, test_chat_lane_escape_keeps_the_chat_layout,
         test_spoken_turns_keep_the_history_prefix]


def main():
    AP._CALL_T.clear()
    for fn in TESTS:
        fn()
        print(f"  ok  {fn.__name__}")
    print(f"CACHE COST TESTS PASSED ({PASS} checks)")


if __name__ == "__main__":
    main()
