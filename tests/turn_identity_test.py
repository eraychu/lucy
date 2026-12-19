"""Offline root identity/rollback regression: recovery retry keeps the thread-local task id,
nested telemetry links to the same root, and a rejected retry rolls back a temp journal."""
import sys
import tempfile
import threading
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core import brain_agent as ba
from core.brain import Jarvis
from core.turn import telemetry as tel
from memory import agent_journal


def check(cond, msg):
    if not cond:
        raise AssertionError(msg)


class Verdict:
    def __init__(self, accepted):
        self.accepted = accepted
        self.skipped = False
        self.unverified = False
        self.fix_hint = "missing evidence"

    def as_dict(self):
        return {"accepted": self.accepted}


class StubJarvis(Jarvis):
    def __init__(self):
        self._agent_local = threading.local()
        self.retry_seen_tid = self.retry_kept = self.retry_attempt = None
        self.retry_prompt = None
        self.retry_target = None

    def _ask_impl(self, prompt, **kwargs):
        self.retry_prompt = prompt
        self.retry_seen_tid = self._agent_task_id
        self.retry_kept = ba._recovery_keep_task_id(self._agent_task_id)
        self.retry_attempt = tel.current_attempt()
        if self.retry_target is not None:
            agent_journal.snapshot(str(self.retry_target), self._agent_task_id)
            Path(self.retry_target).write_text("changed", encoding="utf-8")
        self._agent_task_id = "poison-nested"
        return "recovered answer"


def run():
    check(getattr(Jarvis.ask, "__wrapped__", None) is None, "Jarvis.ask must not carry a telemetry decorator")
    check(getattr(Jarvis._ask_impl, "__wrapped__", None) is None,
          "Jarvis._ask_impl must not carry a telemetry decorator")
    check(not ba._recovery_keep_task_id("task-A"), "non-recovery call must not keep outer task id")
    check(not ba._recovery_keep_task_id(""), "empty task id is never kept")
    with ba._recovery_scope("task-A"):
        check(ba._recovery_keep_task_id("task-A"), "recovery scope must keep nonempty task id")
        check(not ba._recovery_keep_task_id(""), "recovery scope must not invent task id")

    import core
    import core.agents as agents_pkg
    import core.model_policy as mp
    from memory import agent_journal as aj

    saved = {}
    def patch(obj, name, value):
        saved[(obj, name)] = getattr(obj, name, None)
        setattr(obj, name, value)

    emitted, summary_calls = [], []
    fake_events = types.SimpleNamespace(emit=lambda *a, **k: emitted.append((a, k)), recent=lambda *a, **k: [])
    fake_critic = types.SimpleNamespace(
        evaluate=lambda **k: Verdict(False),
        reconcile=lambda v, lv, tools: v,
        action_ok=lambda *a: True,
        last_action=lambda tools: None,
    )
    fake_recovery = types.SimpleNamespace(
        is_wording=lambda v: False,
        should_retry=lambda v, attempts, scope: attempts == 0,
        build_prompt=lambda goal, answer, verdict: "retry prompt",
    )
    fake_observer = types.SimpleNamespace(
        summary=lambda tid: summary_calls.append(tid) or {}, second_opinion=lambda *a: None)
    orig_path, orig_base, orig_recompose = tel._path, aj.BASE, ba._recompose_after_rejection
    try:
        patch(core, "agent_events", fake_events)
        patch(agents_pkg, "critic", fake_critic)
        patch(agents_pkg, "recovery", fake_recovery)
        patch(agents_pkg, "observer", fake_observer)
        patch(mp, "scope_settings", lambda: {"critic_enabled": True, "standard_deadline_sec": 120,
                                             "standard_token_budget": 0})
        ba._recompose_after_rejection = lambda **k: "düzeltilmiş ret cevabı"
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            target = td / "work.txt"
            target.write_text("original", encoding="utf-8")
            retry_target = td / "retry.txt"
            retry_target.write_text("original", encoding="utf-8")
            aj.BASE = td / "agent_undo"
            aj.snapshot(str(target), "task-A")
            target.write_text("changed", encoding="utf-8")
            log = td / "telemetry.jsonl"
            tel._path = lambda: log

            with tel.bind_root("turn-identity-test") as root, tel.attempt_scope() as outer:
                sv = StubJarvis()
                sv._agent_task_id = "task-A"
                sv.retry_target = retry_target
                answer = sv._verify_and_recover("goal", "draft answer")
                check(sv.retry_prompt == "retry prompt", f"retry did not run: {sv.retry_prompt!r}")
                check(sv.retry_seen_tid == "task-A", f"retry lost task id: {sv.retry_seen_tid!r}")
                check(sv.retry_kept, "actual recovery contextvar not visible during retry")
                check(sv._agent_task_id == "task-A", "finally did not restore thread-local task id")
                check(sv.retry_attempt and sv.retry_attempt != outer, "retry did not open a nested attempt")

            check(target.read_text(encoding="utf-8") == "original", "rejected retry did not restore temp file")
            check(retry_target.read_text(encoding="utf-8") == "original",
                  "rejected retry did not restore nested temp file")
            check((aj.BASE / "task-A" / "_map_done.json").exists(), "journal rollback marker missing")
            check(answer == "düzeltilmiş ret cevabı", f"unexpected answer: {answer!r}")

            events = tel.read_events(log, root)
            check(events and all(e.get("root_turn_id") == root for e in events), "events do not share root")
            starts = [e for e in events if e["stage"] == "attempt_start"]
            check(any(e.get("nested") is True and e.get("parent_attempt") == outer
                      and e.get("attempt_id") == sv.retry_attempt for e in starts),
                  f"nested attempt link missing: {starts}")
            critic = [e for e in events if e["stage"] == "critic"]
            check(len(critic) == 2 and all(e.get("task_id") == "task-A" and e.get("ok") is True
                                           and "duration_ms" in e for e in critic),
                  f"critic spans wrong: {critic}")
            rec = [e for e in events if e["stage"] == "recovery"]
            check(len(rec) == 1 and rec[0].get("task_id") == "task-A" and rec[0].get("ok") is True
                  and "duration_ms" in rec[0], f"recovery span wrong: {rec}")
            journal = [e for e in events if e["stage"] == "journal"]
            check(len(journal) == 1 and journal[0].get("task_id") == "task-A"
                  and journal[0].get("rollback") is True and journal[0].get("count") == 2
                  and journal[0].get("journal_ok") is True, f"journal event wrong: {journal}")
            print("PASS A: identity preserved across real recovery retry; nested attempt linked")
            print("PASS B: temp journal rollback restored file and telemetry nested under one root")

            from core.brain import _emit_task_done
            emitted.clear()
            summary_calls.clear()
            sv._agent_task_id = "task-A"
            with tel.bind_root("task-done-emit-test") as done_root:
                _emit_task_done(sv, "outer answer", tools=3)
                nested_emitted, nested_summary = len(emitted), list(summary_calls)
                with ba._recovery_scope("task-A"):
                    _emit_task_done(sv, "nested answer", tools=1)
                check(len(emitted) == nested_emitted == 1, f"nested recovery emitted task_finished: {emitted}")
                check(summary_calls == nested_summary == ["task-A"],
                      f"nested recovery called observer summary: {summary_calls}")
                check(nested_emitted == 1 and emitted[0][0][0] == "task_finished"
                      and emitted[0][1].get("task_id") == "task-A"
                      and emitted[0][1].get("tools") == 3,
                      f"outer task_finished wrong: {emitted}")
            done_events = tel.read_events(log, done_root)
            lane = [e for e in done_events if e["stage"] == "lane_turn"]
            check(len(lane) == 1 and lane[0].get("task_id") == "task-A"
                  and lane[0].get("phase") == "finished" and lane[0].get("admitted") == 3,
                  f"outer lane_turn telemetry wrong: {lane}")
            print("PASS C: outer emits task_finished + lane_turn once; nested recovery emits neither")
    finally:
        tel._path, aj.BASE, ba._recompose_after_rejection = orig_path, orig_base, orig_recompose
        for (obj, name), value in saved.items():
            setattr(obj, name, value)


if __name__ == "__main__":
    run()
