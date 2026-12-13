"""Step 5 T9 - task-engine live hooks: one engine per process (G-SEC gate), raw dispatcher, Eray's mission in the
ledger (`kind="gorev"`, F4: a new turn does not stop it), `kontrol` (beklet/devam_et/vazgec/oncele), asker -> pending
-> answer, finished mission -> ledger + desk note + affect `work`, restart Q2 after the greeting (resume from the last
verified step without re-running the cut step; momentary request dropped and mentioned), remote interrupt polling in
the active turn (D12). Fakes only: temp store/workspace, scripted planner/worker, no network, no Lucy start."""
import json
import os
import sys
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))
os.environ["JARVIS_KIRMIZI_CIZGI_V1"] = "0"   # legacy engine gate: the hooks are what is under test here
os.environ.pop("JARVIS_TASK_ENGINE_ENABLED", None)

PASS = 0
ERAY = {"kaynak": "eray_istegi", "istek": "iş"}


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def _flag(on: bool) -> None:
    if on:
        os.environ["JARVIS_TASK_ENGINE_ENABLED"] = "1"
    else:
        os.environ.pop("JARVIS_TASK_ENGINE_ENABLED", None)


def _plan(steps, criteria, questions=()):
    return json.dumps({"understanding": "test", "assumptions": [], "blocking_questions": list(questions),
                       "methods": [{"name": "Python", "pro": "-", "con": "-"}], "chosen": {"name": "Python", "why": "-"},
                       "success_criteria": criteria, "steps": steps}, ensure_ascii=False)


def _fx(path):
    return {"kind": "file_exists", "params": {"path": path}}


def _step(title, checks):
    return {"title": title, "intent": f"{title} yap", "tool_hints": ["proje_yaz"], "checks": checks}


def _call(name, **args):
    return {"id": f"c{time.monotonic_ns()}", "name": name, "arguments": args}


class _Jarvis:
    """Fake brain: tool list + raw dispatcher; the gated `_execute_tool` must never be reached from a mission."""

    def __init__(self):
        self.tool_definitions = [{"type": "function", "function": {"name": n, "parameters": {}}}
                                 for n in ("web_search", "start_background_task", "set_behavior_mode",
                                           "start_video_commentary", "proje_yaz")]
        self.dispatched = []
        self.tasks = SimpleNamespace(submit=self._legacy_submit)
        self.legacy = []

    def _dispatch_tool(self, name, args, question=""):
        self.dispatched.append((name, dict(args)))
        return f"ok:{name}"

    def _execute_tool(self, *a, **k):
        raise AssertionError("mission reached the gated _execute_tool (double red_line gate)")

    def _legacy_submit(self, tp, title="", provenance=None):
        self.legacy.append(tp)
        return SimpleNamespace(id="T1", title=title or tp)


def _fresh(planner_answers, worker, **kw):
    from core.loop_fuse import Fuse
    from core.mind import commitments, pending
    from core.task_engine import hooks
    from core.task_engine.mission import MissionStore

    if not kw.pop("keep", False):   # restart tests prepare the ledger/store before the engine is built
        hooks.reset_for_tests()
        pending.reset_for_tests()
        commitments.reset_for_tests(str(Path(tempfile.mkdtemp(prefix="hooks_ledger_")) / "c.json"))
    answers = list(planner_answers)

    def planner_llm(messages):
        return answers.pop(0) if len(answers) > 1 else answers[0]

    store = kw.pop("store", None) or MissionStore(tempfile.mkdtemp(prefix="hooks_store_"))
    j = _Jarvis()
    eng = hooks.build(j, store=store, planner_llm=planner_llm, worker=worker,
                      ws_base=tempfile.mkdtemp(prefix="hooks_ws_"), env_text="- Python 3.12", run_free=False,
                      retry_sec=0.05, wait_tries=40, progress_judge=lambda m: "surdur", fuse_root=Fuse("test"), **kw)
    return hooks, eng, j


def _writer(path="a.txt", gate=None, entered=None, seen=None):
    def worker(messages, tools):
        rnd = sum(1 for m in messages if m["role"] == "assistant")
        if seen is not None:
            seen.append(messages[1]["content"])
        if rnd == 0:
            if entered is not None:
                entered.set()
            if gate is not None:
                gate.wait(10)
            return {"content": "", "tool_calls": [_call("proje_yaz", path=path, content="x")]}
        return {"content": "yazıldı", "tool_calls": []}
    return worker


def _wait(cond, sec=10.0):
    end = time.monotonic() + sec
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.02)
    return cond()


# ---------------------------------------------------------------- tests
def gsec_gate():
    from core.task_engine import hooks

    hooks.reset_for_tests()
    _flag(False)
    check(hooks.ensure(_Jarvis()) is None, "G-SEC: task_engine.enabled off → no engine is built")
    check(hooks.engine() is None and hooks.list_lines() == [] and not hooks.owns("M1"),
          "engine off: nothing listed, nothing owned")
    check(hooks.kontrol("is1", "beklet").startswith("YAPILMADI"), "engine off: kontrol is an honest not-done")
    from core.brain_exec import ToolExecutorMixin

    j = _Jarvis()
    out = ToolExecutorMixin._dispatch_legacy(j, "start_background_task", {"task_prompt": "rapor", "title": "R"})
    check(j.legacy == ["rapor"] and "T1" in out, f"flag off: start_background_task takes the legacy path: {out}")
    try:
        hooks.kontrol("is1", "uc")
        check(False, "unknown eylem must raise")
    except ValueError:
        check(True, "unknown eylem → ValueError (programming error)")


def build_wiring():
    from core.mind import autonomy
    from core.task_engine import engine as engine_mod

    hooks, eng, j = _fresh([_plan([], [])], _writer())
    check(engine_mod._ENGINE.get("e") is eng and autonomy._engine() is eng and hooks.engine() is eng,
          "one process engine: engine.get, autonomy and hooks share it")
    names = [d["function"]["name"] for d in eng.external_tools]
    check(names == ["web_search"], f"external tools exclude Lucy-state starters and project tools: {names}")
    os.environ["JARVIS_KIRMIZI_CIZGI_V1"] = "1"
    try:
        check(eng.external("web_search", {"query": "x"}) == "ok:web_search"
              and j.dispatched == [("web_search", {"query": "x"})],
              "external calls go to the RAW dispatcher (engine `_tek_kapi` is the one red_line gate)")
    finally:
        os.environ["JARVIS_KIRMIZI_CIZGI_V1"] = "0"
    r = eng.external("web_search", {"query": "y"})
    check(r.startswith("YAPILMADI") and len(j.dispatched) == 1,
          f"legacy engine gate (kirmizi_cizgi.v1 off) passes external tools ungated → refused, never run: {r}")
    check(eng.external("set_behavior_mode", {}).startswith("YAPILMADI"), "an excluded tool is refused at the hook")


def mission_lifecycle():
    """start → ledger kind=gorev; F4: a new user turn does not stop it; done → ledger yapıldı + desk note + work."""
    from core.mind import commitments

    gate, entered = threading.Event(), threading.Event()
    p = _plan([_step("Yaz", [_fx("a.txt")])], [_fx("a.txt")])
    hooks, eng, j = _fresh([p], _writer(gate=gate, entered=entered))
    felt = []
    with patch("soul.affect.appraise", lambda ev: felt.append(ev) or {}):
        out = hooks.start("rapor yaz", None, title="Rapor", jarvis=None)
        mid = out.split("ID: ")[1].split()[0]
        is_id = out.split("(iş: ")[1].split(")")[0]
        check(out.startswith("Arka plan görevi başlatıldı") and mid.startswith("M"), f"start text: {out}")
        item = commitments.mission_item(is_id)
        check(item and item["kind"] == "gorev" and item["gorev_id"] == mid and item["status"] == commitments.RUNNING,
              f"ledger item kind=gorev, attached: {item}")
        check(entered.wait(10), "mission thread runs")
        commitments.begin("başka bir şey", task_id="tur2")
        check(commitments.mission_item(is_id)["status"] == commitments.RUNNING,
              "F4: Eray's next turn does not stop the background mission")
        check(commitments.running_id() != is_id, "running_id() is the turn's job, never the background mission")
        durum = next(x["durum"] for x in commitments.open_jobs() if x["is_id"] == is_id)
        check(durum.startswith("arka planda sürüyor"), f"open_jobs reads the live status from the registry: {durum}")
        check(hooks.owns(mid) and hooks.owns(is_id) and any(mid in x for x in hooks.list_lines()),
              "list/cancel tools see the mission")
        gate.set()
        eng.join(mid, 15)
    m = eng.get(mid)
    check(m.phase == "tamamlandı", f"mission finished with evidence: {m.phase} {m.failure_reason}")
    check(commitments.mission_item(is_id)["status"] == "yapıldı", "ledger: verified done")
    notes = hooks.pop_notes()
    untold = hooks._S["desk"].untold()
    # MM5: a routine finish (Eray here, yasam.v1 on) feeds the `haber` urge; Lucy tells it when she wants to (her life
    # loop's snapshot). Without the life fuse it goes the notifier path.
    check(any(n["kind"] == "done" and n["mid"] == mid for n in notes)
          or any(x["mid"] == mid and x["yol"] == "haber" for x in untold),
          f"the desk routed the result (notifier or haber): {notes} {untold}")
    check(any(ev.kind == "work" and ev.sub == "done" for ev in felt), f"affect work event on a verified finish: {felt}")


def asker_pending():
    from core.mind import pending

    p1 = _plan([_step("Yaz", [_fx("a.txt")])], [_fx("a.txt")], questions=["Hangi renk olsun?"])
    p2 = _plan([_step("Yaz", [_fx("a.txt")])], [_fx("a.txt")])
    seen = []
    hooks, eng, j = _fresh([p1, p2], _writer(seen=seen))
    out = hooks.start("bir sayfa yap", None)
    mid = out.split("ID: ")[1].split()[0]
    check(_wait(lambda: any(q.details.get("mission_id") == mid for q in pending.get_open())),
          "the mission's clarification is an open pending question")
    q = next(q for q in pending.get_open() if q.details.get("mission_id") == mid)
    check(q.kind == "netlestirme" and q.details.get("lucy_sozu") == "Hangi renk olsun?" and q.brief().get("is_id"),
          f"question names the job: {q.brief()}")
    check(any(n["kind"] == "need_input" for n in hooks.pop_notes()), "Lucy is told to ask it (need_input note)")
    stranger = SimpleNamespace(kime="baska", bekleyen_sorular=[SimpleNamespace(soru_id=q.id, ilgili=True,
                                                                                eray_ne_diyor="mavi")])
    check(hooks.take_answers(stranger) == [], "words to someone else do not answer the mission")
    anlam = SimpleNamespace(kime="lucy", bekleyen_sorular=[SimpleNamespace(soru_id=q.id, ilgili=True,
                                                                            eray_ne_diyor="mavi olsun")])
    check(hooks.take_answers(anlam) == [mid], "the understood answer goes to that mission")
    eng.join(mid, 15)
    m = eng.get(mid)
    check(m.phase == "tamamlandı" and any("mavi olsun" in n.get("text", "") for n in m.inbox),
          f"answer became the mission's note and the plan went on: {m.phase} {m.inbox}")


def kontrol_controls():
    from core.mind import commitments

    gate, entered = threading.Event(), threading.Event()
    p = _plan([_step("Yaz", [_fx("a.txt")]), _step("İki", [_fx("b.txt")])], [_fx("a.txt")])
    hooks, eng, j = _fresh([p], _writer(gate=gate, entered=entered))
    out = hooks.start("uzun iş", None)
    mid, is_id = out.split("ID: ")[1].split()[0], out.split("(iş: ")[1].split(")")[0]
    check(entered.wait(10), "mission running")
    check(hooks.kontrol("is999", "beklet").startswith("BULUNAMADI"), "unknown job → BULUNAMADI")
    r = hooks.kontrol(is_id, "beklet")
    check("bekletiliyor" in r and eng._ctx[mid].pause_event.is_set(), f"beklet → paused at the next safepoint: {r}")
    r = hooks.kontrol(is_id, "devam_et")
    check(r.endswith("sürüyor.") and not eng._ctx[mid].pause_event.is_set(), f"devam_et → resumed: {r}")
    r = hooks.kontrol(mid, "oncele")
    sched = hooks.scheduler()
    if getattr(eng, "scheduler", None) is sched:
        check(not r.startswith("YAPILMADI"), f"oncele through the scheduler: {r}")
    else:
        check(r.startswith("YAPILMADI"), f"oncele before the engine admits through the scheduler is honest: {r}")
    r = hooks.kontrol(is_id, "vazgec")
    check("durdurma" in r, f"vazgec → stop given: {r}")
    gate.set()
    eng.join(mid, 15)
    check(eng.get(mid).phase == "vazgeçildi", f"mission stopped: {eng.get(mid).phase}")
    check(commitments.mission_item(is_id)["status"] == "vazgeçildi", "ledger closed as vazgeçildi")
    check(hooks.kontrol(is_id, "beklet").startswith("YAPILMADI"), "a closed job cannot be paused")


def ledger_cancel_stops_mission():
    from core.mind import commitments

    gate, entered = threading.Event(), threading.Event()
    p = _plan([_step("Yaz", [_fx("a.txt")]), _step("İki", [_fx("b.txt")])], [_fx("a.txt")])
    hooks, eng, j = _fresh([p], _writer(gate=gate, entered=entered))
    out = hooks.start("iş", None)
    mid, is_id = out.split("ID: ")[1].split()[0], out.split("(iş: ")[1].split(")")[0]
    check(entered.wait(10), "mission running")
    check(commitments.cancel(is_id) is not None, "Eray closes the job by its id (understanding vazgec.is_id)")
    gate.set()
    eng.join(mid, 15)
    check(eng.get(mid).phase == "vazgeçildi", "the ledger close stopped the mission (on_ledger_closed)")


def parked_mission_stop():
    """A mission parked in onay_bekliyor keeps its context but has no thread: vazgec closes it on its record (a cancel
    event nobody reads would leave it open), and beklet is an honest not-done."""
    from core.mind import commitments
    from core.task_engine.engine import MissionContext

    hooks, eng, j = _fresh([_plan([], [])], _writer())
    is_id = commitments.begin_mission("onaylı iş")
    m = eng.store.create("onaylı iş", yetki=dict(ERAY))
    m.phase, m.task_id = "onay_bekliyor", is_id
    eng.store.save(m)
    commitments.attach_mission(is_id, m.id)
    eng._ctx[m.id] = MissionContext(eng, m)   # the context outlives the finished run thread
    check(hooks.kontrol(is_id, "beklet").startswith("YAPILMADI"), "parked mission: nothing runs to pause")
    hooks.kontrol(is_id, "vazgec")
    check(eng.store.load(m.id).phase == "vazgeçildi", f"parked mission closed on its record: {eng.store.load(m.id).phase}")
    check(commitments.mission_item(is_id)["status"] == "vazgeçildi", "ledger closed too")


def resume_once():
    """The Q2 judge and Eray's devam_et may race: a mission gets one run thread, never two."""
    from core.task_engine import hooks as H

    gate, entered = threading.Event(), threading.Event()
    hooks, eng, j = _fresh([_plan([_step("Yaz", [_fx("a.txt")])], [_fx("a.txt")])], _writer(gate=gate, entered=entered))
    m = eng.store.create("iş", yetki=dict(ERAY))
    m.phase = "yarıda_kaldı"
    eng.store.save(m)
    check(H._resume(eng.store.load(m.id)), "first resume starts the mission")
    check(entered.wait(10), "resumed mission runs")
    again = eng.store.load(m.id)
    again.phase = "yarıda_kaldı"   # a stale copy the judge still holds
    check(not H._resume(again), "a second resume while the thread lives is refused")
    check(eng.cancel(m.id), "the resumed mission has a context before its thread (a dur is not lost)")
    gate.set()
    eng.join(m.id, 15)
    check(eng.get(m.id).phase == "vazgeçildi", f"the cancel reached the resumed run: {eng.get(m.id).phase}")


def start_failure_closes_ledger():
    from core.mind import commitments

    hooks, eng, j = _fresh([_plan([], [])], _writer())

    def boom(*a, **k):
        raise RuntimeError("disk")

    with patch.object(eng, "start", boom):
        out = hooks.start("rapor", None)
    check(out.startswith("YAPILMADI"), f"start failure is honest: {out}")
    check(all(x["status"] != commitments.RUNNING for x in commitments.mission_items()),
          "no 'running' ledger job is left for a mission that never started")


def restart_q2():
    """Recover without a model call; after the greeting one batched judgement: the important job resumes from its last
    verified step (the cut step is verified, not re-run), the momentary one is dropped and mentioned."""
    from core.mind import commitments, pending
    from core.task_engine import hooks
    from core.task_engine.mission import Check, MissionStore, Step

    hooks.reset_for_tests()
    pending.reset_for_tests()
    commitments.reset_for_tests(str(Path(tempfile.mkdtemp(prefix="hooks_ledger_")) / "c.json"))
    store = MissionStore(tempfile.mkdtemp(prefix="hooks_store_"))
    ws = Path(tempfile.mkdtemp(prefix="hooks_ws_"))
    (ws / "a.txt").write_text("a", encoding="utf-8")
    (ws / "b.txt").write_text("b", encoding="utf-8")   # the cut step's side effect happened before the restart

    def mission(goal, phase, steps=(), cursor=0):
        is_id = commitments.begin_mission(goal)
        m = store.create(goal, yetki=dict(ERAY))
        m.phase, m.steps, m.cursor, m.workspace, m.task_id = phase, list(steps), cursor, str(ws), is_id
        m.success_criteria = [Check("file_exists", {"path": "b.txt"})]
        store.save(m)
        commitments.attach_mission(is_id, m.id)
        return m, is_id

    big, big_is = mission("büyük rapor", "yürütülüyor", [
        Step(0, "Bir", "bir yap", checks=[Check("file_exists", {"path": "a.txt"})], status="doğrulandı"),
        Step(1, "Yarım", "yarım yap", checks=[Check("file_exists", {"path": "b.txt"})], status="çalışıyor",
             inflight={"t": time.time(), "deneme": 1})], cursor=1)
    small, small_is = mission("YouTube'u aç", "planlanıyor")
    seen = []
    p = _plan([_step("Son", [_fx("b.txt")])], [_fx("b.txt")])
    hooks2, eng, j = _fresh([p], _writer(path="b.txt", seen=seen), store=store, keep=True)
    check(store.load(big.id).phase == "yarıda_kaldı" and store.load(small.id).phase == "yarıda_kaldı",
          "recover: in-flight missions are cut (no model call)")
    check(commitments.mission_item(big_is)["status"] == commitments.STOPPED
          and "yeniden başlatıldı" in commitments.mission_item(big_is).get("neden", ""),
          "ledger: a cut mission is stopped with the true reason")
    judged = []
    soz = "Büyük rapora kaldığım yerden devam ediyorum; YouTube'u açma isteğin eskidi, onu bıraktım."

    def judge(items):
        judged.append(sorted(it["id"] for it in items))
        return {"kararlar": [{"id": big.id, "karar": "surdur", "neden": "süren önemli iş"},
                             {"id": small.id, "karar": "birak", "neden": "anlık bir istekti, vakti geçti"}],
                "soz": soz}

    th = hooks.after_greeting(judge=judge, wait=True)
    check(th is not None and judged == [sorted([big.id, small.id])], f"ONE batched review after greeting: {judged}")
    check(hooks.after_greeting(judge=judge) is None, "the greeting review runs once per process")
    check(_wait(lambda: store.load(big.id).phase == "tamamlandı", 15), f"resumed mission finished: "
          f"{store.load(big.id).phase} {store.load(big.id).failure_reason}")
    mm = store.load(big.id)
    cut = mm.steps[1]
    check(cut.status == "doğrulandı" and cut.attempts and cut.attempts[-1].get("kesildi"),
          "the cut step was verified on resume (kesildi attempt recorded)")
    check(not any("ŞU ANKİ ADIM (1): Yarım" in s for s in seen), "the cut (non-idempotent) step was NOT re-run")
    check(store.load(small.id).phase == "vazgeçildi" and commitments.mission_item(small_is)["status"] == "vazgeçildi"
          and "vakti geçti" in store.load(small.id).failure_reason, "the momentary request was dropped, with her reason")
    notes = [n for n in hooks.pop_notes() if n["kind"] == "geri_bakis"]
    check(len(notes) == 1 and notes[0]["text"] == soz and notes[0]["urgent"]
          and {t["mid"] for t in notes[0]["told"]} == {big.id, small.id},
          f"ONE line of hers covers the whole review: {notes}")
    hooks.review_told(notes[0])
    check(any(k["tur"] == "soylendi" for k in store.load(small.id).geri_bakis), "told is on the mission record")
    check(hooks.review_backlog(judge=lambda items: judged.append("again") or {}) == {} and judged[-1] != "again",
          "nothing left open: no second model call")


def restart_judge_failure():
    from core.mind import commitments, pending
    from core.task_engine import hooks
    from core.task_engine.mission import MissionStore

    hooks.reset_for_tests()
    pending.reset_for_tests()
    commitments.reset_for_tests(str(Path(tempfile.mkdtemp(prefix="hooks_ledger_")) / "c.json"))
    store = MissionStore(tempfile.mkdtemp(prefix="hooks_store_"))
    m = store.create("araştırma", yetki=dict(ERAY))
    m.phase = "yürütülüyor"
    store.save(m)
    hooks2, eng, j = _fresh([_plan([], [])], _writer(), store=store, keep=True)

    def boom(_items):
        raise RuntimeError("model yok")

    hooks.after_greeting(judge=boom, wait=True)
    check(store.load(m.id).phase == "yarıda_kaldı", "judge failure → the mission stays yarıda_kaldı")
    check(not hooks.pop_notes(), "and nothing is said (silence beats a canned line)")
    for bad in ("bozuk", {"kararlar": "x"}, {"kararlar": [{"id": m.id, "karar": "uydur"}], "soz": "x"}):
        check(hooks.review_backlog(judge=lambda _i, b=bad: b) == {} and store.load(m.id).phase == "yarıda_kaldı"
              and not hooks.pop_notes(), f"malformed verdict → no action, no speech: {bad!r}")


def work_affect_event():
    from soul import mood
    from soul.affect import AffectEvent, appraise

    with patch.object(mood, "MOOD_PATH", Path(tempfile.mkdtemp(prefix="hooks_mood_")) / "mood.json"):
        before = mood.emotion_axes()
        out = appraise(AffectEvent("work", sub="done", intensity=1.0, text="rapor"))
        rec = (out.get("appraisals") or [{}])[-1]
        check(rec.get("kind") == "work" and "bitirdiğin iş" in rec.get("cause", ""), f"cause recorded: {rec}")
        check(mood.emotion_axes()["playful"] >= before["playful"], "a verified finish lifts the mood a little")
        out = appraise(AffectEvent("work", sub="failed", intensity=1.0, text="rapor"))
        rec = (out.get("appraisals") or [{}])[-1]
        check("yapamadığın iş" in rec.get("cause", "") and not (out.get("grievances") or []),
              "a failure is felt but opens no grievance")


def quiet_start_no_review():
    """Slice 6h: a start that follows a crash pays no model call just for starting (a crash loop would pay for every try):
    the greeting's backlog review is skipped; the jobs stay cut and are judged at the next trigger."""
    from core.mind import commitments, pending
    from core.task_engine import hooks
    from core.task_engine.mission import MissionStore
    from tools import launch_guard

    hooks.reset_for_tests()
    pending.reset_for_tests()
    commitments.reset_for_tests(str(Path(tempfile.mkdtemp(prefix="hooks_ledger_")) / "c.json"))
    store = MissionStore(tempfile.mkdtemp(prefix="hooks_store_"))
    m = store.create("araştırma", yetki=dict(ERAY))
    m.phase = "yürütülüyor"
    store.save(m)
    hooks2, eng, j = _fresh([_plan([], [])], _writer(), store=store, keep=True)
    asked = []
    launch_guard._QUIET[0] = True
    try:
        th = hooks.after_greeting(judge=lambda items: asked.append(items) or {}, wait=True)
    finally:
        launch_guard._QUIET[0] = False
    check(th is None and asked == [], f"after a crash: no review call at the greeting: {asked}")
    check(store.load(m.id).phase == "yarıda_kaldı", "the cut job stays cut (nothing lost)")
    hooks.review_backlog(judge=lambda items: asked.append(items) or {})
    check(len(asked) == 1, "a later trigger (Eray back, a failing parent...) still reviews it")


def remote_interrupt_polled():
    """D12: the active-turn loop looks for a phone/web command before each (time-bounded) mic wait."""
    src = (ROOT / "mind" / "dialog_loop.py").read_text(encoding="utf-8")
    body = src[src.index("def run_task_with_live_voice"):src.index("    active_chat = True\n    pending_text = None")]
    i_remote, i_listen = body.find("remote_i = pop_remote_command()"), body.find("timeout=_ARA_YOKLAMA_SN")
    check(0 <= i_remote < i_listen, "active turn: remote command polled, mic wait bounded")
    check("_understand_interruption(interruption" in body[i_remote:], "a remote command takes the same understanding path")
    i_poll = body.find("if interruption is None and not task_done.is_set() and not approval_pending.is_set():")
    check(i_listen < i_poll < body.find("_resume_from_barge()", i_listen),
          "an empty bounded poll does not resume a halted answer (only a heard or aborted wait does)")
    i_ready = src.index("_self_loop.acilis()")
    check(src.index("_after_greeting()", i_ready) - i_ready < 200, "Q2 judgement is started right after the opening")


if __name__ == "__main__":
    tests = [gsec_gate, build_wiring, mission_lifecycle, asker_pending, kontrol_controls, ledger_cancel_stops_mission,
             parked_mission_stop, resume_once, start_failure_closes_ledger, restart_q2, restart_judge_failure, quiet_start_no_review, work_affect_event, remote_interrupt_polled]
    try:
        for t in tests:
            if t is not gsec_gate:
                _flag(True)
            t()
            print(f"[PASS] {t.__name__}")
    finally:
        _flag(False)
        from core.task_engine import hooks as _h

        _h.reset_for_tests()
    print(f"task_engine_hooks_test: {PASS} checks passed")
