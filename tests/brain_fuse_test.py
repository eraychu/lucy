"""Step 5 T3: the brain turn and the background agent stop on the loop fuse, not on a 36-round / 55-call cap (ADR-044);
T14-lite: a skill is saved only from a turn verified as successful.

- A long turn with new information on every call (80+ calls) runs to the model's answer.
- The same call returning the same result with no progress: 2nd run gets the fuse note, the 3rd does not run; the
  next request closes tools (same list, tool_choice none) and carries the fuse note.
- Click/media repeats are the fuse's job now (`_gerekce` does not make a new call); a new turn is a fresh fuse (the
  old executor-level counter blocked Eray's own repeat across turns). The quarantine backstop stays in
  `_execute_tool_inner` (tests/loop_fuse_test.py).
"""
import importlib.util
import sys
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

_spec = importlib.util.spec_from_file_location("_t8_hints", ROOT / "tests" / "tool_hints_test.py")
H = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(H)
Call, Msg, fake_jarvis, patched, tool_route = H.Call, H.Msg, H.fake_jarvis, H.patched, H.tool_route


def _turn(j, msg, **kw):
    return patched(lambda: j._ask_impl(msg, route_info=tool_route(msg), **kw))


# ---------------------------------------------------------------------------------------------------- caps gone
def test_no_caps_left_in_brain_sources():
    from core import brain, brain_agent, brain_policy

    for mod in (brain, brain_agent, brain_policy):
        for name in ("MAX_AGENT_ROUNDS", "MAX_TOOL_CALLS"):
            assert not hasattr(mod, name), (mod.__name__, name)
    for f in ("core/brain.py", "core/brain_agent.py", "core/brain_exec.py", "core/brain_util.py"):
        src = (ROOT / f).read_text(encoding="utf-8")
        for banned in ("MAX_AGENT_ROUNDS", "MAX_TOOL_CALLS", "_REPEAT_GUARD_TOOLS", "_recent_tool_sigs",
                       "def _repeat_guard", "range(MAX_", "Araç sınırı doldu", "adım sınırına ulaştı"):
            assert banned not in src, (f, banned)


def test_long_turn_runs_past_old_caps():
    n_calls = 80

    def script(kw, n):
        if n <= n_calls:
            return Msg("", [Call(f"c{n}", "read_file", {"path": f"C:/x/{n}.txt"})])
        return Msg("Hepsini okudum.")

    j, reqs, ran = fake_jarvis(script)
    out, _skill = _turn(j, "x klasöründeki her dosyayı tek tek oku", skip_critic=True)
    assert out == "Hepsini okudum.", out
    assert len(ran) == n_calls and len(reqs) == n_calls + 1, (len(ran), len(reqs))
    assert all(r["tool_choice"] == "auto" for r in reqs)


def test_same_call_same_result_is_fused():
    def script(kw, n):
        if kw.get("tool_choice") == "none":
            return Msg("Dosya hep aynı hatayı veriyor, açamadım.")
        return Msg("", [Call(f"c{n}", "read_file", {"path": "C:/x/a.txt"})])

    j, reqs, ran = fake_jarvis(script, tool_fn=lambda n, a: "HATA: C:/x/a.txt okunamadı (kilitli)")
    out, _skill = _turn(j, "a.txt'yi oku", skip_critic=True)
    assert out == "Dosya hep aynı hatayı veriyor, açamadım.", out
    assert len(ran) == 2, ran
    tools = [m for m in reqs[-1]["messages"] if m.get("role") == "tool"]
    assert "[SİGORTA]" in tools[1]["content"] and tools[2]["content"].startswith("YAPILMADI"), tools
    last = reqs[-1]
    assert last["tool_choice"] == "none" and H._bytes(last["tools"]) == H._bytes(j.tool_definitions)
    assert "[SİGORTA]" in str(last["messages"][-1]["content"]) and last["messages"][-1]["role"] == "system"


def test_stray_call_after_fuse_is_not_run():
    def script(kw, n):   # the model keeps calling even with tool_choice none
        return Msg("Takıldım, aynı yer.", [Call(f"c{n}", "read_file", {"path": "C:/x/a.txt"})])

    j, reqs, ran = fake_jarvis(script, tool_fn=lambda n, a: "HATA: kilitli")
    out, _skill = _turn(j, "a.txt'yi oku", skip_critic=True)
    assert out == "Takıldım, aynı yer." and len(ran) == 2 and reqs[-1]["tool_choice"] == "none", (out, ran)


def test_progress_resets_the_fuse():
    """The same call with a NEW result each time is progress, not a loop (e.g. polling a job that moves on)."""
    k = {"n": 0}

    def tool(n, a):
        k["n"] += 1
        return f"Durum: %{k['n'] * 10}"

    def script(kw, n):
        return Msg("", [Call(f"c{n}", "read_file", {"path": "C:/x/log.txt"})]) if n <= 6 else Msg("Bitti.")

    j, _reqs, ran = fake_jarvis(script, tool_fn=tool)
    out, _skill = _turn(j, "log'u izle", skip_critic=True)
    assert out == "Bitti." and len(ran) == 6, (out, ran)


def test_click_media_repeat_is_the_fuse_and_per_turn():
    from core import loop_fuse as LF
    from core.brain_util import fused_call

    runs = []

    def run():
        runs.append(1)
        return "Medya: oynat/duraklat gönderildi."

    f = LF.Fuse("tur")
    outs = [fused_call(f, "media_control", {"action": "play_pause", "_gerekce": f"deneme {i}"}, run) for i in range(3)]
    assert len(runs) == 2 and "[SİGORTA]" in outs[1] and outs[2].startswith("YAPILMADI"), outs
    from core import tool_result

    assert tool_result.classify(outs[2], "media_control").status == "blocked"
    g = LF.Fuse("tur")   # next turn: Eray asks again, it runs
    assert fused_call(g, "media_control", {"action": "play_pause"}, run) == "Medya: oynat/duraklat gönderildi."
    assert fused_call(None, "x", {}, lambda: "düz") == "düz"


def test_executor_has_no_cross_turn_counter():
    """`_execute_tool_inner` no longer counts plain repeats (it blocked Eray's 3rd "oynat" across turns)."""
    import threading

    from core.brain_exec import ToolExecutorMixin
    from core.turn import provenance as P

    class Ex(ToolExecutorMixin):
        mcp_tool_names: set = set()

        def __init__(self):
            self._tool_guard_lock = threading.Lock()
            self._agent_task_id = "t-fuse"
            self.ran = []

        def _dispatch_tool(self, name, arguments, question=""):
            self.ran.append(name)
            return "Medya: gönderildi."

        def _needs_approval(self, name, arguments):
            return False

    ex = Ex()
    for _ in range(3):
        P.begin_turn(P.eray("oynat"))
        r = ex._execute_tool_inner("media_control", {"action": "play_pause"})
        assert "repeat_loop" not in str(r), r
    assert ex.ran == ["media_control"] * 3


def test_background_agent_is_fused():
    def script(kw, n):
        if kw.get("tool_choice") == "none":
            return Msg("Klasör erişilemiyor; durdum.")
        return Msg("", [Call(f"c{n}", "list_dir", {"path": "C:/x"})])

    j, reqs, ran = fake_jarvis(script, tool_fn=lambda n, a: "HATA: erişim reddedildi")
    out, _skill = patched(lambda: j.run_background_task("C:/x klasörünü listele"))
    assert out == "Klasör erişilemiyor; durdum." and len(ran) == 2, (out, ran)
    assert reqs[-1]["tool_choice"] == "none" and H._bytes(reqs[-1]["tools"]) == H._bytes(j.tool_definitions)


def test_runaway_is_still_the_gateway_fuse():
    from core import llm_gateway

    assert hasattr(llm_gateway, "RunawayLoop") and llm_gateway.RUNAWAY_PER_MIN > 0


# ---------------------------------------------------------------------------------------------------- T14-lite
def _two_reads(kw, n):
    if n <= 2:
        return Msg("", [Call(f"c{n}", "read_file", {"path": f"C:/x/{n}.txt"})])
    return Msg("İkisini de okudum.")


def test_read_only_success_is_not_a_verified_write_recipe():
    j, _r, _ran = fake_jarvis(_two_reads)
    _out, skill = _turn(j, "x'teki iki dosyayı oku")
    assert skill.call_count == 0


def test_skill_not_saved_when_a_result_failed():
    j, _r, _ran = fake_jarvis(_two_reads, tool_fn=lambda n, a: "HATA: yok" if a["path"].endswith("2.txt") else "a")
    _out, skill = _turn(j, "x'teki iki dosyayı oku")
    assert skill.call_count == 0


def test_skill_not_saved_from_inner_recovery_turn():
    j, _r, _ran = fake_jarvis(_two_reads)
    _out, skill = _turn(j, "x'teki iki dosyayı oku", skip_critic=True)
    assert skill.call_count == 0


def _two_writes(kw, n):
    if n <= 2:
        return Msg("", [Call(f"c{n}", "write_file", {"path": f"C:/x/{n}.txt", "content": "a"})])
    return Msg("Yazdım.")


def test_real_file_readback_through_turn():
    import tempfile
    from core import brain as B
    from core.turn import effect_verify as ev
    from tools import local

    with tempfile.TemporaryDirectory() as folder:
        def script(kw, n):
            if n <= 2:
                args = {"path": str(Path(folder) / f"{n}.txt"), "content": f"not {n}"}
                return Msg("", [Call(f"c{n}", "write_file", args)])
            return Msg("Yazdım.")

        def run(dispatch):
            j, _, ran = fake_jarvis(script, tool_fn=lambda n, a: ev.dispatch(dispatch, n, a))
            def verify(goal, answer, **kw):
                kw["outcome"]["accepted"] = True
                return answer
            j._verify_and_recover = verify
            out, skill = patched(lambda: j._ask_impl("iki not yaz", route_info=tool_route("iki not yaz")),
                                 extra=(patch.object(B, "_critic_needless", return_value=False),
                                        patch.object(B, "request_vector", return_value=None)))
            return out, skill, ran

        out, skill, ran = run(lambda n, a, q: "TAMAM: yazıldı")
        assert len(ran) == 1 and not skill.called and "doğrulayamadım" in str(out), (out, ran)
        assert not list(Path(folder).iterdir())
        out, skill, ran = run(lambda n, a, q: local.write_file(**a))
        assert skill.call_count == 1 and skill.call_args.args == (["write_file", "write_file"], True), (out, ran)
        assert [(Path(folder) / f"{i}.txt").read_text() for i in (1, 2)] == ["not 1", "not 2"]


def test_correction_while_waiting_for_write():
    import tempfile
    import threading
    from core import brain as B
    from core.turn import addenda, lane, voice_draft, effect_verify as ev
    from tools import local

    with tempfile.TemporaryDirectory() as folder:
        old, new = Path(folder) / "a.txt", Path(folder) / "b.txt"
        old.write_bytes(b"keep")
        request = "A dosyasına Z45 yaz, başka dosyaya dokunma."
        change = "Onu bırak, yalnız B olsun."
        hold = voice_draft.SpeechHold()
        key = "test-correction-write"
        def script(kw, n):
            if n == 1:
                addenda.push(key, change, steering=True)
                hold.revise()
            if n == 2:
                assert change in str(kw["messages"]) and request in str(kw["messages"])
            if n <= 2:
                args = {"path": str(old if n == 1 else new), "content": "Z45"}
                return Msg("", [Call(f"c{n}", "write_file", args)])
            return Msg("B dosyasına yazdım.")

        j, _, ran = fake_jarvis(script, tool_fn=lambda n, a: ev.dispatch(lambda n, a, q: local.write_file(**a), n, a))
        j._history_window = lambda: [{"role": "user", "content": request}]
        j._chat_history = lambda msg: j._history_window()
        goals = []
        def verify(goal, answer, **kw):
            goals.append(goal)
            kw["outcome"]["accepted"] = True
            return answer
        j._verify_and_recover = verify
        box = {"ev": threading.Event(), "dispatch_hold": hold}
        box["ev"].set()
        try:
            out, skill = patched(lambda: j._ask_impl(request, route_info=tool_route(request), anlam_box=box),
                                 extra=(patch.object(B, "_critic_needless", return_value=False),
                                        patch.object(lane, "turn_task", return_value=key)))
            assert old.read_bytes() == b"keep" and new.read_bytes() == b"Z45" and len(ran) == 1, (out, ran)
            assert goals and change in goals[0] and request in goals[0] and not skill.called
        finally:
            addenda.drain(key)


def test_skill_follows_the_critic_verdict():
    from core import brain as B

    for accepted, want in ((False, 0), (True, 1)):
        j, _r, _ran = fake_jarvis(_two_writes)

        def verify(goal, answer, ok=accepted, **kw):
            kw["outcome"]["accepted"] = ok
            return answer

        j._verify_and_recover = verify
        _out, skill = patched(lambda: j._ask_impl("iki not yaz", route_info=tool_route("iki not yaz")),
                              extra=(patch.object(B, "_critic_needless", return_value=False),
                                     patch("core.turn.effect_verify.verified_for", return_value=True),
                                     patch.object(B, "request_vector", return_value=None)))
        assert skill.call_count == want, (accepted, skill.call_count)


def test_no_learning_from_unbacked_success_even_if_critic_skipped():
    from core import brain as B

    j, _r, _ran = fake_jarvis(_two_writes)
    j._verify_and_recover = lambda *a, **k: (_ for _ in ()).throw(AssertionError("critic must not run"))
    _out, skill = patched(lambda: j._ask_impl("iki not yaz", route_info=tool_route("iki not yaz")),
                          extra=(patch.object(B, "_critic_needless", return_value=True),))
    assert skill.call_count == 0


def test_verify_outcome_contract():
    """`_verify_and_recover(outcome=)` reports a real acceptance only (a skipped verdict is not verification)."""
    from core.agents import critic

    j, _r, _ran = fake_jarvis(_two_reads)
    j._agent_task_id = ""
    for verdict, want in ((critic.Verdict(accepted=True), True),
                          (critic.Verdict(accepted=True, skipped="economy_mode"), False)):
        out = {}
        with patch("core.agents.critic.evaluate", return_value=verdict), \
                patch("core.agents.critic.reconcile", side_effect=lambda v, *a: v), \
                patch("core.agent_events.emit"), patch("core.agent_events.recent", return_value=[]), \
                patch("core.agents.observer.summary", return_value={}):
            j._verify_and_recover("g", "cevap", outcome=out)
        assert out.get("accepted") is want, (verdict, out)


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
