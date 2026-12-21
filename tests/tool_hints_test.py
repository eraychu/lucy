"""Step 5 T8: one stable fixed-order FULL tool list in every lane (prompt-prefix cache, vision §19A; ADR-043).

Tools are the first block of a model request. The brain used to replace the list per turn (word-rule allowlist,
"tool RAG" top-4, understanding families, the manage-lane subset, the background-agent filter), so the cache missed
the whole system prompt every turn and words could hide the tool Eray needed. Now every request carries the same list
bytes; the family / word-rule output is only a late hint message after the cached prefix.
"""
import importlib.util
import json
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_t8_logs_"))

import config.settings  # noqa: E402,F401 — loads .env; keys are dropped below (no real provider call)

for _k in [k for k in os.environ if "_API_KEY" in k or k.startswith("AWS_")]:   # numbered Deploy keys, AWS too
    os.environ.pop(_k, None)


def _lane_module():
    spec = importlib.util.spec_from_file_location("_lane_t8", ROOT / "tests" / "understanding_lane_test.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


M = _lane_module()


class Call:
    def __init__(self, cid, name, args):
        self.id = cid
        self.function = SimpleNamespace(name=name, arguments=json.dumps(args, ensure_ascii=False))


class Msg:
    def __init__(self, content="", calls=None):
        self.content = content
        self.tool_calls = calls or None

    def model_dump(self, exclude_none=True):
        out = {"role": "assistant", "content": self.content}
        if self.tool_calls:
            out["tool_calls"] = [{"id": c.id, "type": "function",
                                  "function": {"name": c.function.name, "arguments": c.function.arguments}}
                                 for c in self.tool_calls]
        return out


def fake_jarvis(script, tool_fn=None):
    """Real `Jarvis._ask_impl` / `run_background_task`; `script(kw, n)` gives the model's message for request n."""
    j = M._fake_jarvis(lambda *a, **k: "", [])
    reqs, ran = [], []

    def create(**kw):
        reqs.append(kw)
        return SimpleNamespace(choices=[SimpleNamespace(message=script(kw, len(reqs)))])

    def execute(name, args, question="", on_approval=None):
        ran.append((name, dict(args)))
        return tool_fn(name, args) if tool_fn is not None else f"TAMAM: {name} {json.dumps(args, sort_keys=True)}"

    j.client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    j._execute_tool = execute
    j._needs_approval = lambda name, args: False
    return j, reqs, ran


def patched(fn, extra=()):
    """`understanding_lane_test._patched` without its "no word rule" guard (the word path is tested here)."""
    from contextlib import ExitStack

    from core import brain as B
    from core import brain_agent as BA, brain_context as BC

    with ExitStack() as st:
        for p in (patch.object(B, "route_request", side_effect=AssertionError("router çağrılmamalı")),
                  patch.object(B, "get_history", return_value=[]),
                  patch.object(B, "format_memory_context", return_value=""),
                  patch.object(BC, "format_self_awareness_context", return_value=""),
                  patch.object(BC, "get_runtime_summary", return_value=""),
                  patch.object(B._mood, "tick_turn"), patch.object(B._mood, "on_user_message", return_value={}),
                  patch.object(B._mood, "emotion_axes", return_value={}), patch.object(B._mood, "on_lucy_reply"),
                  patch("core.emotion_sync.push"), patch("core.agents.observer.attach"),
                  patch("core.agent_events.emit"),
                  # the general tool-loop invariants run the screen-tools path; Hands v2 has its own (hands_v2_test)
                  patch("core.hands.computer_tool.brain_model", return_value=""),
                  patch("core.hands.computer_tool.enabled", return_value=False), *extra):
            st.enter_context(p)
        save = st.enter_context(patch.object(B, "save_message"))
        st.enter_context(patch.object(BA, "save_message", save))
        skill = st.enter_context(patch.object(B, "save_skill"))
        return fn(), skill


def tool_route(msg):
    from core.router import IntentType

    return {"intent": IntentType.COMPUTER_TASK, "needs_tools": True, "query": msg}


def _bytes(tools):
    return json.dumps(tools, ensure_ascii=False, sort_keys=False)


def _answer(kw, n):
    return Msg("Tamam, baktım.")


# ---------------------------------------------------------------------------------------------------- tests
def test_tool_array_byte_identical_across_messages_and_lanes():
    """Word-rule message, rule-less message, understanding plan: the same tool bytes, in the catalog's order."""
    from soul import mood as _mood

    j, reqs, _ran = fake_jarvis(_answer)
    full = _bytes(j.tool_definitions)
    with patch.object(_mood, "on_user_message", return_value={}):
        for msg in ("masaüstündeki rapor.txt dosyasını sil", "dün akşam ne izlemiştik, bir bakar mısın?"):
            patched(lambda m=msg: j._ask_impl(m, route_info=tool_route(m), skip_critic=True))
        an = M.A(hedefler=[M.H("silme", "sil", "x.txt")])
        patched(lambda: j._ask_impl("x.txt'yi sil", anlam_box=M.box(an), skip_critic=True))
    seen = [r for r in reqs if "messages" in r]
    assert len(seen) == 3, len(seen)
    assert all(_bytes(r.get("tools")) == full for r in seen), [len(r.get("tools") or []) for r in seen]
    assert all(r.get("tool_choice") == "auto" for r in seen)


def test_hint_is_late_and_not_a_filter():
    j, reqs, _ran = fake_jarvis(_answer)
    msg = "masaüstündeki rapor.txt dosyasını sil"
    patched(lambda: j._ask_impl(msg, route_info=tool_route(msg), skip_critic=True))
    r = reqs[0]
    ms = r["messages"]
    assert "[ARAÇ İPUCU]" not in str(ms[0].get("content")), "hint stays out of the cached static prefix"
    users = [i for i, m in enumerate(ms) if m.get("role") == "user"]
    hints = [i for i, m in enumerate(ms) if m.get("role") == "system" and "[ARAÇ İPUCU]" in str(m.get("content"))]
    assert hints and users and hints[0] > users[-1], (users, hints)
    assert "delete_file" in ms[hints[0]]["content"]
    assert len(r["tools"]) == len(j.tool_definitions)


def test_word_rules_never_run_a_tool():
    """The old YouTube word-rule prefetch ran `youtube_find` before the model; the word path only hints now."""
    j, reqs, ran = fake_jarvis(_answer)
    msg = "Elraenn kanalının son videosunu aç"
    patched(lambda: j._ask_impl(msg, route_info=tool_route(msg), skip_critic=True))
    assert ran == [], ran
    assert len(reqs[0]["tools"]) == len(j.tool_definitions)


def test_understanding_prefetch_keeps_the_list():
    """Understanding may still prefetch candidates (R0); the list stays whole, tools stay open."""
    j, reqs, ran = fake_jarvis(_answer)
    an = M.A(hedefler=[M.H("video", "aç", "Elraenn GTA 6 oynanış", guncel=True)])
    patched(lambda: j._ask_impl("Elraenn GTA 6 videosu aç", anlam_box=M.box(an), skip_critic=True))
    assert [n for n, _a in ran] == ["youtube_find"], ran
    assert _bytes(reqs[0]["tools"]) == _bytes(j.tool_definitions) and reqs[0]["tool_choice"] == "auto"


def test_manage_lane_sends_full_list():
    from core.turn import pipeline

    j, reqs, _ran = fake_jarvis(_answer)
    real = pipeline.plan_turn

    def manage_plan(*a, **k):
        import dataclasses

        p = real(*a, **k)
        return dataclasses.replace(p, lane="manage", route_info={**p.route_info, "needs_tools": True})

    msg = "hatırlatmaları göster"
    patched(lambda: j._ask_impl(msg, route_info=tool_route(msg), skip_critic=True),
            extra=(patch("core.turn.plan_turn", manage_plan),))
    assert reqs and _bytes(reqs[0]["tools"]) == _bytes(j.tool_definitions)
    assert "[GÖREV YÖNETİMİ MODU]" in reqs[0]["messages"][0]["content"]


def test_background_task_full_list_and_chain_refused():
    from core import brain_agent as BA

    def script(kw, n):
        if n == 1:
            return Msg("", [Call("c1", "start_background_task", {"task": "başka iş"})])
        if n == 2:
            return Msg("", [Call("c2", "read_file", {"path": "C:/x/a.txt"})])
        return Msg("Okudum, özet: a.")

    j, reqs, ran = fake_jarvis(script)
    out, _skill = patched(lambda: j.run_background_task("C:/x/a.txt dosyasını oku ve özetle"))
    assert out == "Okudum, özet: a.", out
    assert [n for n, _a in ran] == ["read_file"], ran
    assert all(_bytes(r["tools"]) == _bytes(j.tool_definitions) for r in reqs)
    tool_msgs = [m for m in reqs[1]["messages"] if m.get("role") == "tool"]
    assert tool_msgs and tool_msgs[0]["content"] == BA._BG_ZINCIR_RET
    ms = reqs[0]["messages"]
    assert "[ARKA PLAN MODU]" in ms[0]["content"] and ms[1]["role"] == "user" and ms[2]["role"] == "system"


def test_tool_policy_is_hint_only():
    from core import tool_policy as T

    for gone in ("filter_definitions", "rank_definitions", "youtube_query"):
        assert not hasattr(T, gone), gone
    a = T.advice("masaüstündeki rapor.txt dosyasını sil")
    assert a["rule"] == "delete_file" and "prefetch" not in a
    h = T.hint_block(a)
    assert h.startswith("[ARAÇ İPUCU]") and "delete_file" in h and "tüm araçlar açık" not in h
    plan = {"hint": "`missing`", "tools": {"missing", "active", "blocked"}}
    defs = [{"function": {"name": name}} for name in ("active", "blocked")]
    live = T.hint_block(plan, defs, {"blocked"})
    assert "Önerilen araçlar: active." in live and "deneme: missing." in live and "blocked" not in live
    assert len(defs) == 2 and len(plan["tools"]) == 3
    extra = sorted(set(a["tools"]) - T.ALWAYS)
    assert h.index(extra[0]) < h.index(extra[-1]) or len(extra) == 1   # sorted: deterministic text
    assert T.hint_block(None) == "" and T.hint_block({"rule": "", "tools": None, "hint": ""}) == ""


def test_lane_tool_policy_word_flag():
    from core.turn import lane

    plan, words = lane.tool_policy("masaüstündeki rapor.txt dosyasını sil", None, None)
    assert words is True and plan and plan["rule"] == "delete_file"
    assert lane.tool_policy("x", None, {}) == (None, False)
    cap = MagicMock()
    cap.as_policy.return_value = {"rule": "anlam:silme", "tools": None, "hint": "h", "prefetch": None}
    cap.query, cap.families = "x", ("silme",)
    assert lane.tool_policy("x", cap, {})[1] is False


def test_no_filter_left_in_brain_sources():
    for f in ("core/brain.py", "core/brain_agent.py", "core/turn/lane.py", "core/tool_policy.py"):
        src = (ROOT / f).read_text(encoding="utf-8")
        for banned in ("filter_definitions", "rank_definitions", "MANAGE_TOOL_NAMES]"):
            assert banned not in src, (f, banned)


def test_direct_tool_directives_follow_availability_and_excluded():
    from core import tool_policy as T

    plan = {"hint": "Görev notu."}
    names = ("write_file", "type_into_ui_element", "browser_workspace_tabs", "browser_state", "browser_type")
    defs = [{"function": {"name": name}} for name in names]
    full = T.hint_block(plan, defs)
    assert all(f"`{name}`" in full for name in names)
    assert "expected_title" in full
    assert "inspect_ui_tree" not in full
    inspect = [{"function": {"name": "inspect_ui_tree"}}]
    assert "`inspect_ui_tree`" in T.hint_block(plan, inspect)
    assert "inspect_ui_tree" not in T.hint_block(plan, inspect, {"inspect_ui_tree"})
    click = [{"function": {"name": "click_ui_element"}}]
    click_only = T.hint_block(plan, click)
    assert "`click_ui_element`" in click_only and "target_name" in click_only
    assert "inspect_ui_tree" not in click_only
    both = T.hint_block(plan, click + inspect)
    assert "`click_ui_element`" in both and "`inspect_ui_tree`" in both and "tahmin etme" in both
    assert "`click_ui_element`" not in T.hint_block(plan, inspect)
    no_click = T.hint_block(plan, click + inspect, {"click_ui_element"})
    assert "click_ui_element" not in no_click and "`inspect_ui_tree`" in no_click
    no_inspect = T.hint_block(plan, click + inspect, {"inspect_ui_tree"})
    assert no_inspect == click_only and "inspect_ui_tree" not in no_inspect
    assert "Aynı isimli iki adayın sıra numarası" in full
    assert T.hint_block({}, defs) == ""
    assert "write_file" not in T.hint_block(plan)
    for i, name in enumerate(names):
        missing = T.hint_block(plan, defs[:i] + defs[i + 1:])
        assert missing == T.hint_block(plan, defs, {name})
        for j, tool in enumerate(names):
            expected = i != j and not (i >= 2 and j >= 2)
            assert (f"`{tool}`" in missing) == expected, (name, tool)


def test_window_hint_direct_tool_first_and_keeps_rules():
    from core.hands import computer_tool as CT

    h = CT._WINDOW_HINT
    assert h.index("Doğrudan araç yetiyorsa önce onu kullan.") < h.index("`ekranda_yap`")
    assert "çok adımlı görsel iş" in h
    assert "Açık belgeyi diskte değiştirme." in h
    assert "Ellerin olgularına ve ekli son görüntüye bak." in h and "Eksik kanıt varsa" in h
    assert "Açık belgenin yolunu kabukta aramadan" in h
    out = CT.hands_text("[ARAÇ İPUCU] x\n" + CT._ANCHOR, executor=True)
    assert out.count(CT._WINDOW_HINT) == 1


if __name__ == "__main__":
    fails = 0
    for n, f in sorted(globals().items()):
        if n.startswith("test_") and callable(f):
            try:
                f()
                print("ok  ", n)
            except Exception as e:  # noqa: BLE001
                import traceback

                traceback.print_exc()
                fails += 1
                print("FAIL", n, repr(e))
    sys.exit(1 if fails else 0)
