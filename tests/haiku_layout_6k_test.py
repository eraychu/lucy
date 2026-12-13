"""Slice 6k - Haiku 5.5 request layout and the spoken-path tail (core/llm/providers/anthropic_provider, core/prompt_tail).

Same fake HTTP transport as anthropic_provider_test (no network). Pinned:
- Haiku keeps the dynamic block as an in-place `role: system` message after the last user turn (the history cache
  prefix stays byte-identical turn to turn) and renders the per-message effort; before 6k it was folded into the top
  level `system`, which re-wrote the whole history on every turn.
- The tail is the LAST thing a Haiku spoken request carries (chat / live), absent for Sonnet, for tool turns, for the
  life loop and after a tool_result; it never enters the cached history.
- `HAIKU_THINK[...] == "off"` sends `thinking: disabled` at effort low..high with no per-message effort, never
  `between_tools`; the default stays adaptive.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import anthropic_provider_test as T  # noqa: E402  (fake transport + helpers; importing it runs nothing)
from core.llm.providers import anthropic_provider as AP  # noqa: E402
from core import prompt_tail  # noqa: E402

HAIKU = "claude-haiku-5-5"
SONNET = "claude-sonnet-5-5"
check = T.check

CHAT_MSGS = [
    {"role": "system", "content": "Sen Lucy'sin."},
    {"role": "user", "content": "merhaba"},
    {"role": "assistant", "content": "Selam."},
    {"role": "user", "content": "naber"},
    {"role": "system", "content": "[BAĞLAM] saat 10:00", "_lucy_effort": "low"},
]


def send(model, messages, purpose="chat", **kw):
    f = T.Fake(T.message([{"type": "text", "text": "x"}]))
    f.adapter().chat.completions.create(model=model, _lucy_purpose=purpose, messages=[dict(m) for m in messages], **kw)
    return f


def test_haiku_dynamic_block_in_place():
    saved = AP.HAIKU_TAIL
    AP.HAIKU_TAIL = False
    try:
        f = send(HAIKU, CHAT_MSGS)
    finally:
        AP.HAIKU_TAIL = saved
    b = f.body
    check([blk["text"] for blk in b["system"]] == ["Sen Lucy'sin."], f"only the static prompt is top level: {b['system']}")
    roles = [m["role"] for m in b["messages"]]
    check(roles == ["user", "assistant", "user", "system"], f"dynamic block rides after the last user turn: {roles}")
    check(b["messages"][-1]["content"] == "[BAĞLAM] saat 10:00", "its text is unchanged")
    check(b["messages"][-1].get("output_config") == {"effort": "low"}, f"per-message effort rendered: {b['messages'][-1]}")
    check(any("mid-conversation-output-config" in x for x in [f.requests[-1]["headers"].get("anthropic-beta", "")]),
          "the per-message effort beta header is sent")
    check(b["thinking"]["type"] == "adaptive", "chat stays adaptive on Haiku by default")
    hist = b["messages"][2]["content"]
    check(isinstance(hist, list) and hist[-1].get("cache_control") == {"type": "ephemeral"},
          "history breakpoint sits on the last user turn, before the dynamic block")


def test_two_turns_share_the_history_prefix():
    """The bytes the cache sees (tools, system, messages up to the dynamic block) do not change when only that block does."""
    def prefix(dyn_text):
        msgs = CHAT_MSGS[:-1] + [{"role": "system", "content": dyn_text}]
        b = send(HAIKU, msgs).body
        return b["system"], b["messages"][:-1]
    a, b = prefix("[BAĞLAM] saat 10:00"), prefix("[BAĞLAM] saat 10:01 başka bir şey")
    check(a == b, "system + history are identical between two turns that differ only in the dynamic block")


def test_tail_is_last_for_spoken_haiku():
    f = send(HAIKU, CHAT_MSGS)
    last = f.body["messages"][-1]
    text = last["content"] if isinstance(last["content"], str) else "".join(p.get("text", "") for p in last["content"])
    check(last["role"] == "system" and text.rstrip().endswith(prompt_tail.tail_for("chat").strip()),
          f"the tail ends the dynamic block: {text[-120:]!r}")
    check(text.startswith("[BAĞLAM] saat 10:00"), "the real dynamic text stays first")
    # live shape: system blocks then a single user turn -> the tail follows the user turn as a system message
    live = [{"role": "system", "content": "kim"}, {"role": "system", "content": "mood"},
            {"role": "user", "content": "Olay: x"}]
    b = send(HAIKU, live, purpose="live").body
    check([m["role"] for m in b["messages"]] == ["user", "system"], f"live: tail after the user turn: {b['messages']}")
    check(b["messages"][-1]["content"] == prompt_tail.tail_for("live"), "live tail text")
    check(all("[ŞU AN]" not in blk["text"] for blk in b["system"]), "never inside the cached system prompt")


def test_no_tail_where_it_does_not_belong():
    check("[ŞU AN]" not in str(send(SONNET, CHAT_MSGS).body["messages"]), "Sonnet's request has no tail")
    b = send(HAIKU, CHAT_MSGS, tools=T.TOOLS).body
    check("[ŞU AN]" not in str(b["messages"]), "tool turn: no tail")
    life = [{"role": "system", "content": "sabit"}, {"role": "user", "content": "Ne yapıyorsun?"},
            {"role": "system", "content": "durum"}]
    check("[ŞU AN]" not in str(send(HAIKU, life, purpose="yasam").body["messages"]), "life loop: no tail")
    after_tool = [{"role": "system", "content": "s"}, {"role": "user", "content": "a"},
                  {"role": "assistant", "content": "", "tool_calls": [{"id": "t1", "type": "function",
                   "function": {"name": "open_app", "arguments": "{}"}}]},
                  {"role": "tool", "tool_call_id": "t1", "content": "tamam"}]
    check("[ŞU AN]" not in str(send(HAIKU, after_tool, tools=T.TOOLS).body["messages"]), "tool round: no tail")
    check(prompt_tail.tail_for("summarize") == "" and prompt_tail.tail_for("yasam") == "", "tail only for chat/live")


def test_haiku_thinking_off_is_disabled_not_between_tools():
    saved = dict(AP.HAIKU_THINK)
    try:
        AP.HAIKU_THINK["live"] = "off"
        b = send(HAIKU, [{"role": "system", "content": "kim"}, {"role": "user", "content": "x"}], purpose="live").body
        check(b["thinking"] == {"type": "disabled"}, f"live off -> disabled: {b['thinking']}")
        check(b["output_config"]["effort"] in ("low", "medium", "high"), "disabled only at effort <= high")
        check("between_tools" not in str(b), "between_tools never reaches Haiku")
        AP.HAIKU_THINK["chat"] = "off"
        msgs = [CHAT_MSGS[0], CHAT_MSGS[1], dict(CHAT_MSGS[4], _lucy_think="off")]
        b = send(HAIKU, msgs).body
        check(b["thinking"] == {"type": "disabled"} and b["output_config"] == {"effort": "low"},
              f"chat stream with the off mark: {b['thinking']} {b['output_config']}")
        check(all("output_config" not in m for m in b["messages"]), "no per-message effort while thinking is disabled")
        deep = [CHAT_MSGS[0], CHAT_MSGS[1], dict(CHAT_MSGS[4], _lucy_think="off", _lucy_effort="high")]
        check(send(HAIKU, deep).body["thinking"]["type"] == "adaptive", "a deep turn keeps adaptive thinking")
    finally:
        AP.HAIKU_THINK.clear()
        AP.HAIKU_THINK.update(saved)
    check(send(HAIKU, CHAT_MSGS).body["thinking"]["type"] == "adaptive", "default restored: adaptive")


def test_effort_override_is_haiku_only():
    saved = dict(AP.HAIKU_EFFORT)
    try:
        AP.HAIKU_EFFORT["live"] = "medium"
        live = [{"role": "system", "content": "kim"}, {"role": "user", "content": "x"}]
        check(send(HAIKU, live, purpose="live").body["output_config"]["effort"] == "medium", "Haiku override applies")
        check(send(SONNET, live, purpose="live").body["output_config"]["effort"] != "medium", "Sonnet is untouched")
    finally:
        AP.HAIKU_EFFORT.clear()
        AP.HAIKU_EFFORT.update(saved)


def main():
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"  ok  {name}")
    print(f"HAIKU 6K TESTI GECTI ({T.PASS} kontrol)")


if __name__ == "__main__":
    main()
