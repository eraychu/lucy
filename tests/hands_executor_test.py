"""The hands executor (core/hands/executor.py) with a fake model and a fake desktop: no model call, no input, no screen.

Pins: Lucy's tool list in executor mode, the lean request (system, tools, purpose, parallel calls), batches (in order, one
picture, stop on a surprise), effort escalation, the mouse going back to Eray, the report + evidence picture, thinking kept
across a display switch, and an offline per-step timing budget of the executor machinery.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import config.settings  # noqa: E402,F401

os.environ["JARVIS_LOG_DIR"] = os.environ.get("JARVIS_LOG_DIR") or tempfile.mkdtemp(prefix="jarvis_test_logs_")
# This file pins the PIXEL executor (the screenshot loop, the Claude native computer tool); the Cua Driver executor has
# its own test (tests/hands_cua_test.py).
os.environ["JARVIS_HANDS_BACKEND"] = "pixel"

from core.hands import computer_tool as CT  # noqa: E402
from core.hands import executor as EX  # noqa: E402
from core.hands import screen as S  # noqa: E402
from core.turn import eyes  # noqa: E402
from tests.hands_v2_test import MODEL, PAINT, VIDEO, FakeBrain, FakeEnv, _fn  # noqa: E402

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


# ---------------------------------------------------------------- fake model
def _call(i, name, args):
    return types.SimpleNamespace(id=f"tc{i}", type="function",
                                 function=types.SimpleNamespace(name=name, arguments=json.dumps(args)))


class _Msg:
    def __init__(self, content="", calls=()):
        self.content = content
        self.tool_calls = list(calls) or None

    def model_dump(self, exclude_none=True):
        d = {"role": "assistant", "content": self.content}
        if self.tool_calls:
            d["tool_calls"] = [{"id": c.id, "type": "function",
                                "function": {"name": c.function.name, "arguments": c.function.arguments}}
                               for c in self.tool_calls]
        return d


class FakeModel:
    def __init__(self, script):
        self.script = list(script)
        self.requests = []

    def __call__(self, **kw):
        self.requests.append(kw)
        msg = self.script.pop(0) if self.script else _Msg("bitti")
        return types.SimpleNamespace(choices=[types.SimpleNamespace(message=msg)])


def _setup(executor=True):
    env = FakeEnv()
    env.cur = (1200, 700)
    env.wins = [VIDEO, PAINT]
    env.marks = 0
    env.hand_mark = lambda: "m"
    brain = FakeBrain(env)
    old = CT._executor_on
    CT._executor_on = lambda: executor
    try:
        t = CT.Turn(brain, MODEL, env=env)
    finally:
        CT._executor_on = old
    return t, brain, env


def _job(t, model, args=None):
    ex = EX.Executor(t, create=model)
    with eyes.collecting() as lucy_pics:
        res = ex.run(args or {"gorev": "Paint'te ortaya daire çiz ve kaydet"}, None)
    return ex, res, lucy_pics


# ---------------------------------------------------------------- tests
def test_lucy_sees_one_gui_tool():
    t, _b, _e = _setup()
    names = [CT._tool_name(x) for x in t.tools([_fn(n) for n in ("see_screen", "mouse", "click_ui_element",
                                                                  "run_powershell")])]
    check(EX.NAME in names and "computer" not in names and "switch_display" not in names, f"executor mode {names}")
    check("see_screen" in names and "mouse" not in names and "click_ui_element" not in names, "eyes kept, hands hidden")
    sysmsg = [{"role": "system", "content": "x\n" + CT._ANCHOR}]
    t.rewrite(sysmsg)
    check(EX.LUCY_PARAGRAPH in sysmsg[0]["content"] and CT.HANDS_PARAGRAPH not in sysmsg[0]["content"],
          "her hands paragraph names ekranda_yap")
    t2, _b2, _e2 = _setup(executor=False)
    names2 = [CT._tool_name(x) for x in t2.tools([_fn("see_screen"), _fn("mouse")])]
    check("computer" in names2 and EX.NAME not in names2, "rollback: the direct computer tool")


def test_job_runs_a_batch_with_one_picture():
    t, brain, env = _setup()
    model = FakeModel([
        _Msg("Yapıldı: -; Sıradaki: elips + sürükle + kaydet", [
            _call(1, "computer", {"action": "left_click", "coordinate": [100, 100]}),
            _call(2, "computer", {"action": "left_click_drag", "start_coordinate": [300, 400],
                                  "coordinate": [500, 600]}),
            _call(3, "computer", {"action": "key", "text": "ctrl+s"})]),
        _Msg("Daire çizildi ve kaydedildi; tuvalin ortasında siyah bir daire görünüyor."),
    ])
    ex, res, lucy_pics = _job(t, model)
    check([c[0] for c in brain.calls] == ["mouse", "input_sequence", "press_keys"], f"in order {brain.calls}")
    req = model.requests[0]
    check(req["purpose"] == EX.PURPOSE and req["parallel_tool_calls"] is True, "lean purpose, parallel calls")
    check(req["messages"][0]["content"] == EX.SYSTEM and len(EX.SYSTEM) < 2500, "short system prompt, no persona")
    names = [CT._tool_name(x) for x in req["tools"]]
    check(names == ["switch_display", "computer"], f"two tools {names}")
    decl = req["tools"][-1]
    m = t.mapping
    check((decl["display_width_px"], decl["display_height_px"]) == (m.canvas_w, m.canvas_h), "declared = picture")
    tool_msgs = [x for x in model.requests[1]["messages"] if x.get("role") == "tool"]
    with_pic = [x for x in tool_msgs if isinstance(x["content"], list)]
    check(len(tool_msgs) == 3 and len(with_pic) == 1 and with_pic[0] is tool_msgs[-1], "one picture, after the batch")
    check(res.startswith("[ekranda_yap] Daire çizildi") and lucy_pics, f"report + evidence picture {res}")
    check(len(ex.steps) == 2 and ex.steps[0]["actions"] == 3, f"steps {ex.steps}")


def test_surprise_stops_the_batch():
    t, brain, env = _setup()
    real = brain._execute_tool

    def popup(name, args, question="", on_approval=None):
        out = real(name, args, question=question, on_approval=on_approval)
        env.wins = [S.Win(33, "Kaydet", PAINT.rect, True)] + [S.Win(w.hwnd, w.title, w.rect, False) for w in env.wins]
        return out

    brain._execute_tool = popup
    model = FakeModel([_Msg("", [_call(1, "computer", {"action": "left_click", "coordinate": [100, 100]}),
                                 _call(2, "computer", {"action": "left_click", "coordinate": [200, 200]})]),
                       _Msg("tamam")])
    _job(t, model)
    check(len(brain.calls) == 1, "the second action is not sent after the front window changed")
    tool_msgs = [x for x in model.requests[1]["messages"] if x.get("role") == "tool"]
    check("ATLANDI" in str(tool_msgs[1]["content"]), "the skipped action says so")
    check(isinstance(tool_msgs[0]["content"], list), "the picture rides on the last executed action")


def test_failed_check_escalates_effort():
    t, brain, env = _setup()
    brain.result = "YAPILMADI — hedef yok"
    model = FakeModel([_Msg("", [_call(1, "computer", {"action": "left_click", "coordinate": [100, 100]})]),
                       _Msg("olmadı")])
    _job(t, model)
    check(model.requests[1]["purpose"] == EX.PURPOSE_DEEP, "a failed action -> medium effort for the rest")


def test_stall_stops_the_job():
    t, brain, env = _setup()
    brain.result = "YAPILMADI — hedef yok"
    model = FakeModel([_Msg("", [_call(i, "computer", {"action": "left_click", "coordinate": [100, 100 + i]})])
                       for i in range(10)])
    ex, res, _p = _job(t, model)
    check(res.startswith("YAPILMADI — ekranda_yap ilerlemedi") and len(ex.steps) == EX.STALL_MAX, f"stall {res}")


def test_mouse_goes_back_to_eray():
    t, brain, env = _setup()
    restored = []
    env.restore_cursor = lambda x, y: restored.append((x, y))
    env.untouched = True
    model = FakeModel([_Msg("", [_call(1, "computer", {"action": "left_click", "coordinate": [100, 100]})]),
                       _Msg("tamam")])
    _job(t, model)
    check(restored and restored[0] == (1200, 700), f"after the batch the pointer is back at Eray's spot {restored}")
    t, brain, env = _setup()
    restored = []
    env.restore_cursor = lambda x, y: restored.append((x, y))
    env.untouched = False
    _job(t, FakeModel([_Msg("", [_call(1, "computer", {"action": "left_click", "coordinate": [100, 100]})]),
                       _Msg("tamam")]))
    check(not restored, "his own hand moved: left alone")
    t, brain, env = _setup()
    restored = []
    env.restore_cursor = lambda x, y: restored.append((x, y))
    env.untouched = True
    _job(t, FakeModel([_Msg("", [_call(1, "computer", {"action": "left_mouse_down", "coordinate": [100, 100]})]),
                       _Msg("tamam")]))
    check(not restored, "mid-drag (button held): not moved")


def test_window_is_fronted_first():
    t, brain, env = _setup()
    _job(t, FakeModel([_Msg("tamam")]), {"gorev": "kaydet", "pencere": "Paint"})
    check(brain.calls and brain.calls[0] == ("focus", {"window": "Paint"}), f"focus first {brain.calls}")


def test_thinking_survives_a_display_switch():
    from core.llm.providers import anthropic_provider as AP

    blocks = [{"type": "thinking", "thinking": "elipsi seçtim", "signature": "sig"},
              {"type": "tool_use", "id": "tq1", "name": "computer", "input": {"action": "screenshot"}}]
    AP.remember_assistant_blocks(["tq1"], blocks, [], "eski-parmak-izi")
    decl = {"type": CT.TOOL_TYPE, "name": "computer", "display_width_px": 804, "display_height_px": 1429}
    kw = {"model": MODEL, "_lucy_purpose": EX.PURPOSE, "tools": [decl],
          "messages": [{"role": "system", "content": EX.SYSTEM}, {"role": "user", "content": "iş"},
                       {"role": "assistant", "content": "", "tool_calls": [
                           {"id": "tq1", "type": "function", "function": {"name": "computer", "arguments": "{}"}}]},
                       {"role": "tool", "tool_call_id": "tq1", "content": "ok"}]}
    req, _j, _c = AP._build_request(kw, False)
    kept = [b for m in req["messages"] if m["role"] == "assistant" and isinstance(m["content"], list)
            for b in m["content"] if b.get("type") == "thinking"]
    check(kept, "adaptive thinking is kept although the tool prefix (declared size) changed")


def test_offline_step_budget():
    """The executor's own machinery per model step, fakes everywhere (real grab/encode excluded: measured live)."""
    t, brain, env = _setup()
    script = [_Msg("", [_call(i, "computer", {"action": "left_click", "coordinate": [100, 100 + i]})]) for i in range(8)]
    script.append(_Msg("tamam"))
    t0 = time.perf_counter()
    ex, _res, _p = _job(t, FakeModel(script))
    per = (time.perf_counter() - t0) / max(1, len(ex.steps))
    print(f"  executor machinery per step (fake model + fake desktop): {per * 1000:.1f} ms")
    check(per < 0.25, f"per-step machinery {per * 1000:.0f} ms")


def test_bench_step_timing():
    from tools.computer_eval import step_timing

    ev = [{"kind": "executor_step", "model_sec": 1.2, "tool_sec": 0.3}, {"kind": "executor_step", "model_sec": 1.6,
                                                                          "tool_sec": 0.2}]
    tm = step_timing(ev, 4.0)
    check(tm["executor"] and tm["model_steps"] == 2 and tm["model_sec_sum"] == 2.8, f"executor timing {tm}")
    tm = step_timing([{"kind": "tool_finished", "sec": 0.5}, {"kind": "tool_finished", "sec": 0.5}], 10.0)
    check(not tm["executor"] and tm["model_steps"] == 3 and tm["tool_sec_sum"] == 1.0, f"direct timing {tm}")


def test_brain_loop_integration():
    """Real `Jarvis._ask_impl` (tool_hints_test harness): Lucy calls `ekranda_yap`, the executor runs with a fake model and
    the result + evidence picture come back into her loop; she then speaks."""
    import importlib.util
    from unittest.mock import patch

    spec = importlib.util.spec_from_file_location("_hex_harness", ROOT / "tests" / "tool_hints_test.py")
    H = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(H)
    ask = "Paint'te tuvale bir daire çiz"

    def script(kw, k):
        if k == 1:
            return H.Msg("", [H.Call("c1", EX.NAME, {"gorev": "Paint'te ortaya büyük bir daire çiz, Ctrl+S"})])
        return H.Msg("Çizdim, kaydettim.")

    j, reqs, ran = H.fake_jarvis(script)
    j.tool_definitions = list(j.tool_definitions) + [_fn("see_screen"), _fn("mouse")]
    model = FakeModel([_Msg("", [_call(1, "computer", {"action": "left_click_drag", "start_coordinate": [300, 300],
                                                       "coordinate": [500, 500]})]),
                       _Msg("Daire çizildi.")])
    extra = (patch("core.hands.computer_tool.brain_model", return_value=MODEL), patch.object(S, "Env", FakeEnv),
             patch("core.hands.computer_tool._executor_on", return_value=True),
             patch("core.hands.executor._gateway_create", model))
    H.patched(lambda: j._ask_impl(ask, route_info=H.tool_route(ask), skip_critic=True), extra=extra)
    names = [CT._tool_name(t) for t in reqs[0]["tools"]]
    check(EX.NAME in names and "computer" not in names and "see_screen" in names and "mouse" not in names,
          f"Lucy's request: ekranda_yap, her eyes, no pixel tools {names[-4:]}")
    check(ran and ran[0][0] == "input_sequence", f"the executor's drag ran as the existing tool {ran}")
    tool_msgs = [m for m in reqs[1]["messages"] if m.get("role") == "tool"]
    check(tool_msgs and "[ekranda_yap] Daire çizildi" in json.dumps(tool_msgs[0]["content"], ensure_ascii=False)
          and eyes._has_picture(tool_msgs[0]), "her loop gets the result line and the evidence picture")
    sys_text = json.dumps([m.get("content") for m in reqs[0]["messages"] if m.get("role") == "system"], ensure_ascii=False)
    check("ekranda_yap" in sys_text, "her prompt names her hands")
    check(model.requests and model.requests[0]["messages"][0]["content"] == EX.SYSTEM, "the executor ran its own prompt")


def main():
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"  ok  {name}")
    print(f"HANDS EXECUTOR TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
