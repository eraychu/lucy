"""Budget pause for missions: Lucy's own mission pauses (`yarıda_kaldı`, resumable) once her monthly own-work pool is spent
(2026-11-29 budget shape; the daily budget is economy mode, not a pause);
a mission Eray asked for is not paused; after the reset the same mission continues from its last verified step.

Fakes only: real gateway budget logic (`budget_gate`) with a scripted worker, temp store + workspace, no network."""
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))
os.environ["JARVIS_KIRMIZI_CIZGI_V1"] = "0"
os.environ["JARVIS_LLM_PERIOD_BUDGET_USD"] = "0"   # these tests pin the MONTHLY logic; the period has its own test (wake_cost_6d_test)

PASS = 0
_SAVED = {k: os.environ.get(k) for k in ("JARVIS_LLM_DAILY_BUDGET_USD", "ANTHROPIC_API_KEY", "DEEPSEEK_API_KEY",
                                         "JARVIS_LLM_OWN_WORK_MONTHLY_USD")}


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def _plan():
    return json.dumps({
        "understanding": "not yaz", "assumptions": [], "blocking_questions": [],
        "methods": [{"name": "dosya", "pro": "basit", "con": "-"}], "chosen": {"name": "dosya", "why": "basit"},
        "success_criteria": [{"kind": "file_exists", "params": {"path": "not.md"}}],
        "steps": [{"title": "Yaz", "intent": "not.md yaz", "tool_hints": ["proje_yaz"],
                   "checks": [{"kind": "file_exists", "params": {"path": "not.md"}}]}]}, ensure_ascii=False)


def _setup_budget(spent):
    from core import llm_gateway as gw, metrics

    os.environ.update({"JARVIS_LLM_DAILY_BUDGET_USD": "3.0", "ANTHROPIC_API_KEY": "k", "DEEPSEEK_API_KEY": "k",
                       "JARVIS_LLM_OWN_WORK_MONTHLY_USD": "3.0"})
    gw.reset_for_tests()
    gw._budget.update({"day": None, "tripped": False, "month": None, "own_tripped": False, "ceiling_tripped": False})
    # `spent` = her own work this month (the pool is $3 here)
    metrics._usage = {"days": {"2026-11-29": {"maliyet": {"toplam_usd": spent, "kendi_is_usd": spent, "model": {}}}}}
    metrics._today = lambda: "2026-11-29"
    return gw


def _engine(worker):
    from core.loop_fuse import Fuse
    from core.task_engine.engine import Engine
    from core.task_engine.mission import MissionStore
    from core.task_engine.voice import VoicePolicy

    return Engine(MissionStore(tempfile.mkdtemp(prefix="bp_store_")), planner_llm=lambda msgs: _plan(), worker=worker,
                  notifier=lambda p: None, env_text="-", ws_base=tempfile.mkdtemp(prefix="bp_ws_"), run_free=False,
                  retry_sec=0.05, wait_tries=5, voice_policy=VoicePolicy(),
                  progress_judge=lambda m: "surdur", fuse_root=Fuse("bp"))


def _worker_through_gateway(gw, log):
    """Like `step_runner.default_worker`: every round first passes the gateway's budget gate."""
    def worker(messages, tools):
        log.append(1)
        gw.budget_gate("mission_worker")
        rnd = sum(1 for m in messages if m["role"] == "assistant")
        if rnd == 0:
            return {"content": "", "tool_calls": [{"id": "c1", "name": "proje_yaz",
                                                   "arguments": {"path": "not.md", "content": "merhaba"}}]}
        return {"content": "yazıldı", "tool_calls": []}
    return worker


def test_lucy_own_mission_pauses_and_resumes():
    from core.budget_pause import PAUSE_PREFIX
    from core.turn import provenance

    gw = _setup_budget(spent=3.5)
    calls = []
    eng = _engine(_worker_through_gateway(gw, calls))
    m = eng.start("kendi arşivimi düzenle", background=False, yetki=provenance.lucy("arşiv"))
    m = eng.run(m.id)
    check(m.phase == "yarıda_kaldı", f"paused, not failed: {m.phase} / {m.failure_reason}")
    check(m.failure_reason.startswith(PAUSE_PREFIX) and "bütçe şimdilik bitti" in m.failure_reason
          and "kaldığım yerden" in m.failure_reason and "$3.50" in m.failure_reason, m.failure_reason)
    check(len(calls) == 1, f"no retry loop on a paused budget: {len(calls)} worker calls")
    check(not any(st.status == "başarısız" for st in m.steps), "the step is not marked failed")
    # the backlog review sees it as a deliberate stop
    from core.task_engine import hooks

    d = hooks._item(m, "kesik", "", None, "x", [m], 0.0)
    check("bütçesi bitti" in d["durum"] and "sürdürülebilir" in d["durum"], f"review text: {d['durum']}")
    # next day: budget reset, the same record runs again from its state and finishes
    gw = _setup_budget(spent=0.0)
    eng2 = _engine(_worker_through_gateway(gw, calls))
    eng2.store = eng.store
    eng2.ws_base = eng.ws_base
    m2 = eng2.run(m.id)
    check(m2.phase == "tamamlandı", f"resumed after the reset: {m2.phase} / {m2.failure_reason}")


def test_eray_requested_mission_is_not_paused():
    from core.turn import provenance

    gw = _setup_budget(spent=9.0)
    calls = []
    eng = _engine(_worker_through_gateway(gw, calls))
    m = eng.start("not yaz", background=False, yetki=provenance.eray("not yaz"))
    m = eng.run(m.id)
    check(m.phase == "tamamlandı", f"Eray's mission runs past the background budget: {m.phase} {m.failure_reason}")


def test_planner_and_critic_pause_too():
    from core.budget_pause import BudgetPaused
    from core.turn import provenance

    gw = _setup_budget(spent=3.5)

    def planner_llm(msgs):
        gw.budget_gate("mission_planner")
        return _plan()

    from core.loop_fuse import Fuse
    from core.task_engine.engine import Engine
    from core.task_engine.mission import MissionStore

    eng = Engine(MissionStore(tempfile.mkdtemp(prefix="bp_store_")), planner_llm=planner_llm,
                 worker=lambda m, t: {"content": "x", "tool_calls": []}, notifier=lambda p: None, env_text="-",
                 ws_base=tempfile.mkdtemp(prefix="bp_ws_"), run_free=False, progress_judge=lambda m: "surdur",
                 fuse_root=Fuse("bp2"))
    m = eng.start("planlama", background=False, yetki=provenance.lucy("x"))
    m = eng.run(m.id)
    check(m.phase == "yarıda_kaldı" and "bütçe" in m.failure_reason, f"planning pauses too: {m.phase} {m.failure_reason}")
    check(issubclass(BudgetPaused, RuntimeError), "typed condition")


def main():
    failed = []
    try:
        for name, fn in list(globals().items()):
            if name.startswith("test_") and callable(fn):
                try:
                    fn()
                    print(f"  ok  {name}")
                except Exception as exc:  # noqa: BLE001 - report every failing case
                    import traceback

                    failed.append(name)
                    print(f"  FAIL {name}: {type(exc).__name__}: {exc}")
                    traceback.print_exc(limit=4)
    finally:
        for k, v in _SAVED.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    if failed:
        print(f"BUTCE DURAKLATMA TESTI BASARISIZ: {', '.join(failed)} ({PASS} kontrol gecti)")
        sys.exit(1)
    print(f"BUTCE DURAKLATMA TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
