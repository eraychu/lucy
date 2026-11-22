"""Step 5 final-review fixes (S5-final-fix).

- a resumed mission (Q2 / devam_et) goes through scheduler admission: the cap holds, Lucy-own needs G-SEC;
- a resumed mission keeps its steps (no re-plan, a verified step never re-runs);
- restart: a Q1 / K17 wait is cut (not "Eray bekletti"); Eray's real pause is restarted by devam_et, never "zaten
  sürüyor";
- the kill switch also closes thread-less missions (parked / paused): nothing is re-asked afterwards;
- an untold finished result survives a restart and is offered once;
- the brain's start_background_task carries the understood order (sonra_is_id / hemen) into the mission;
- a mixed turn's job-control hint tells the real hooks.kontrol outcome.
Offline: fake planner/worker, temp dirs, no network, no Lucy start.
"""
from __future__ import annotations

import json
import sys
import tempfile
import threading
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
for _p in (ROOT, ROOT / "tests"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import mm5_wiring_test as W  # noqa: E402 - shared offline rig (temp state files, flags for this process)

S = W.S
check, call, done, exists, plan, step = S.check, S.call, S.done, S.exists, S.plan, S.step
ERAY = {"kaynak": "eray_istegi", "istek": "x"}


def _cut(store, goal, *, phase="yarıda_kaldı", reason="yeniden başlatma", yetki=None, fname="a.txt"):
    """A root mission with a verified first step and a pending second one, left in `phase`."""
    from core.task_engine.mission import Check, Step

    m = store.create(goal, yetki=dict(yetki or ERAY))
    ws = Path(tempfile.mkdtemp(prefix="s5fix_ws_", dir=S.TMP))
    m.workspace = str(ws)
    (ws / "once.txt").write_text("x", encoding="utf-8")
    m.steps = [Step(0, "Önce", "önce", checks=[Check("file_exists", {"path": "once.txt"})], status="doğrulandı"),
               Step(1, "Yaz", "yaz", checks=[Check("file_exists", {"path": fname})])]
    m.success_criteria = [Check("file_exists", {"path": fname})]
    m.cursor = 1
    m.phase = "yürütülüyor"
    m.set_phase(phase if phase != "yarıda_kaldı" else "duraklatıldı", reason)
    if phase == "yarıda_kaldı":
        m.set_phase("yarıda_kaldı", reason)
    store.save(m)
    return m


def _writer(gate=None, fname="a.txt"):
    def script(rnd, _m):
        if gate is not None:
            gate.wait(10)
        return ({"content": "", "tool_calls": [call("proje_yaz", path=fname, content="x")]} if rnd == 0
                else done("yazıldı"))
    return script


def _store():
    from core.task_engine.mission import MissionStore

    return MissionStore(tempfile.mkdtemp(prefix="s5fix_store_", dir=S.TMP))


# ---------------------------------------------------------------- 1. resume through admission
def test_resume_admission() -> None:
    from core.task_engine import planner

    gate = threading.Event()
    w = S.Worker({"Yaz": _writer(gate)})
    store = _store()
    a, b = _cut(store, "birinci uzun iş"), _cut(store, "ikinci uzun iş")
    made: list = []
    real = planner.make_plan
    with S.olgular(), W._here(), patch.object(planner, "make_plan", lambda *x, **k: made.append(1) or real(*x, **k)):
        sched = S._sched(store, max_concurrent=1)
        hooks, eng, j = W._fresh([plan([], [])], w, store=store, sched=sched)
        check(hooks._resume(eng.store.load(a.id)) and hooks._resume(eng.store.load(b.id)), "both resume")
        check(W._wait(lambda: sum(sched.holds(x) for x in (a.id, b.id)) == 1), "one holds the slot")
        lst = {x["mid"]: x for x in sched.list()}
        check(a.id in lst and b.id in lst, f"both are in the scheduler's index: {list(lst)}")
        check(sum(sched.holds(x) for x in (a.id, b.id)) == 1 and any(lst[x]["bekliyor"] for x in (a.id, b.id)),
              f"max_concurrent=1: the other waits for admission: {lst}")
        waiting = next(x for x in (a.id, b.id) if not sched.holds(x))
        check(hooks.kontrol(waiting, "oncele").endswith("öne alındı."), "a resumed job can be raised (oncele)")
        gate.set()
        check(W._wait(lambda: all(eng.get(x).phase == "tamamlandı" for x in (a.id, b.id)), 60),
              f"both finish: {[eng.get(x).phase for x in (a.id, b.id)]}")
        check(not made, f"a resumed mission is not re-planned: {len(made)} plan calls")
        check("Önce" not in [x[0] for x in w.seen], f"the verified step never re-runs: {[x[0] for x in w.seen]}")
        check(W._wait(lambda: not sched.holds(a.id) and not sched.holds(b.id) and not sched.list()),
              "_kos freed the slots and dropped them from the index")
        hooks.reset_for_tests()


def test_resume_lucy_gsec() -> None:
    w = S.Worker({"Yaz": _writer()})
    store = _store()
    lucy = {"kaynak": "lucy_hedefi", "istek": "kendi"}
    m1, m2 = _cut(store, "kendi işim", yetki=lucy), _cut(store, "kendi başka işim", yetki=lucy)
    with S.olgular(), W._here():
        sched = S._sched(store, lucy_ok=lambda: False)
        hooks, eng, j = W._fresh([plan([], [])], w, store=store, sched=sched)
        out = hooks.kontrol(m1.id, "devam_et")
        check(out.startswith("YAPILMADI") and "özerklik" in out, f"Eray's devam_et never skips G-SEC: {out}")
        check(eng.get(m1.id).phase == "yarıda_kaldı" and not hooks._thread_alive(eng, m1.id), "nothing started")
        hooks._resume(eng.store.load(m2.id))
        check(W._wait(lambda: sched.why(m2.id) == "gsec"), f"admission refuses a Lucy-own resume: {sched.why(m2.id)}")
        check(W._wait(lambda: not eng.get(m2.id).active), "it ends honestly")
        check("Yaz" not in [x[0] for x in w.seen], "no step ran")
        hooks.reset_for_tests()


def test_resume_kill_switch() -> None:
    store = _store()
    m = _cut(store, "acil durdurmada iş")
    with S.olgular(), W._here():
        hooks, eng, j = W._fresh([plan([], [])], S.Worker({"Yaz": _writer()}), store=store)
        with patch("core.task_engine.hooks._killed", lambda: True):
            out = hooks.kontrol(m.id, "devam_et")
            check(out.startswith("YAPILMADI") and not hooks._resume(eng.get(m.id)), f"kill switch: no resume: {out}")
        hooks.reset_for_tests()


# ---------------------------------------------------------------- 2. restart: pauses
def test_restart_pauses() -> None:
    from core.task_engine.scheduler import ERAY_BEKLETTI

    store = _store()
    p = _cut(store, "Eray'ın beklettiği iş", phase="duraklatıldı", reason=ERAY_BEKLETTI)
    q1 = _cut(store, "oyun sırasında ekran işi", phase="duraklatıldı",
              reason="Eray oyunda / görüşmede; ekran işi bekliyor (Q1)", fname="b.txt")
    w = S.Worker({"Yaz": _writer()})
    with S.olgular(), W._here():
        hooks, eng, j = W._fresh([plan([], [])], w, store=store)
        check(eng.get(q1.id).phase == "yarıda_kaldı", f"a Q1 wait was cut by the restart: {eng.get(q1.id).phase}")
        check(eng.get(p.id).phase == "duraklatıldı", "Eray's real pause stays paused")
        out = hooks.kontrol(p.id, "devam_et")
        check("zaten sürüyor" not in out and "yeniden başlatıldı" in out, f"devam_et restarts it for real: {out}")
        check(W._wait(lambda: eng.get(p.id).phase == "tamamlandı", 60),
              f"the paused job really runs to the end: {eng.get(p.id).phase} {eng.get(p.id).failure_reason}")
        check("Önce" not in [x[0] for x in w.seen], "its verified step is kept")
        hooks.reset_for_tests()


# ---------------------------------------------------------------- 3. kill switch closes thread-less missions
def test_kill_switch_parked() -> None:
    from core.task_engine.scheduler import ERAY_BEKLETTI

    store = _store()
    with S.olgular(), W._here():
        hooks, eng, j = W._fresh([plan([], [])], S.Worker({}), store=store)
        park = W._parked(eng, "e-posta gönder", "e-posta göndereceğim")
        paused = _cut(store, "bekletilen iş", phase="duraklatıldı", reason=ERAY_BEKLETTI)
        check(hooks.open_approval("ses") is not None, "the parked question is open before")
        n = hooks.on_kill_switch("test")
        check(n >= 2, f"thread-less missions count as stopped: {n}")
        check(eng.get(park.id).phase == "vazgeçildi" and eng.get(paused.id).phase == "vazgeçildi",
              f"closed on record: {eng.get(park.id).phase} {eng.get(paused.id).phase}")
        hooks._S["broker_dirty"] = True
        check(hooks.open_approval("ses") is None, "after the kill switch is cleared nothing is re-asked (K18)")
        hooks.reset_for_tests()


# ---------------------------------------------------------------- 4. untold result survives a restart
def test_untold_after_restart() -> None:
    from core.task_engine import hooks

    store = _store()
    m = store.create("rapor çıkar", yetki=dict(ERAY))
    m.phase = "tamamlandı"
    m.summary = "rapor hazır"
    store.save(m)
    told = store.create("eski iş", yetki=dict(ERAY))
    told.phase, told.anlatildi = "tamamlandı", True
    store.save(told)
    with S.olgular(), W._here(), patch("core.task_engine.report._default_feed", lambda s, r: False):
        hooks, eng, j = W._fresh([plan([], [])], S.Worker({}), store=store)
        notes = [n for n in hooks.pop_notes() if n["mid"] in (m.id, told.id)]
        check([n["mid"] for n in notes] == [m.id] and notes[0]["final"] and not notes[0]["urgent"],
              f"the untold result is offered once after the restart: {notes}")
        check(hooks.mark_told(m.id) and eng.store.load(m.id).anlatildi, "told -> persisted")
        hooks2, eng2, j2 = W._fresh([plan([], [])], S.Worker({}), store=store)
        check(not [n for n in hooks2.pop_notes() if n["mid"] == m.id], "a told result is not offered again")
        hooks2.reset_for_tests()
    with S.olgular(), W._here(), patch("core.task_engine.report._default_feed", lambda s, r: True):
        m3 = store.create("haber işi", yetki=dict(ERAY))
        m3.phase = "tamamlandı"
        store.save(m3)
        hooks3, eng3, j3 = W._fresh([plan([], [])], S.Worker({}), store=store)
        check([x["mid"] for x in hooks3._haber_bekleyenler()] == [m3.id], "with haber: the advertiser offers it")
        hooks3.reset_for_tests()


# ---------------------------------------------------------------- 5. brain tool call -> depends_on / hemen
def test_brain_order() -> None:
    from core.brain_exec import ToolExecutorMixin
    from core.understanding.capabilities import Plan

    gate = threading.Event()
    w = S.Worker({"Yaz": _writer(gate)})
    with S.olgular(), W._here(), patch("core.task_engine.enabled", lambda: True):
        hooks, eng, j = W._fresh([plan([step("Yaz", [exists("a.txt")])], [exists("a.txt")])], w)

        class _Beyin(ToolExecutorMixin):
            tool_definitions: list = []

            def __init__(self, order):
                cap = Plan(lane="tool", families=("arka_plan",), tools=None, hint="", prefetch=None, query="q",
                           order=order)
                self._turn_plan = SimpleNamespace(capability=cap)

        with S.eray_turu("veriyi çek"):
            out = hooks.start("veriyi çek", None)
        a = out.split("ID: ")[1].split()[0]
        is_a = out.split("(iş: ")[1].split(")")[0]
        with S.eray_turu("bunu bitirince özet çıkar"):
            b_ = _Beyin(((is_a, ""),))
            out_b = b_._dispatch_tool("start_background_task", {"task_prompt": "özet çıkar", "title": "özet"})
            out_c = b_._dispatch_tool("start_background_task", {"task_prompt": "başka iş", "title": "başka"})
        check("sıraya alındı" in out_b, f"the understood order chains the start: {out_b}")
        b = out_b.split("ID: ")[1].split()[0]
        check(eng.get(b).depends_on == [a], f"brain tool call -> Mission.depends_on: {eng.get(b).depends_on}")
        c = out_c.split("ID: ")[1].split()[0]
        check(eng.get(c).depends_on == [], "the order is used by the turn's first start only")
        with S.eray_turu("hemen kuru bul"):
            out_h = _Beyin((("", "hemen"),))._dispatch_tool("start_background_task", {"task_prompt": "kur bul"})
        h = out_h.split("ID: ")[1].split()[0]
        check(eng.get(h).oncelik == "hemen", f"'hemen' reaches the mission: {eng.get(h).oncelik}")
        gate.set()
        for mid in (a, b, c, h):
            hooks.kontrol(mid, "vazgec")
        hooks.reset_for_tests()


def test_order_hint() -> None:
    from core.understanding.capabilities import plan_for
    from core.understanding.schema import parse

    d = {"kime": "lucy", "anlam": "özet", "guven": 0.9,
         "hedefler": [{"eylem": "özet çıkar", "yetenek": "dosya", "sonra_is_id": "is3"}]}
    a = parse(json.dumps(d, ensure_ascii=False), is_ids={"is3"})
    with patch("core.task_engine.enabled", lambda: True):
        p = plan_for(a)
    check(p.order == (("is3", ""),), f"the plan carries the understood order: {p.order}")
    check("söz verme" not in p.hint and "kanıtla bitince başlatır" in p.hint, f"no stale 'not wired' hint: {p.hint}")
    with patch("core.task_engine.enabled", lambda: False):
        check("söz verme" in plan_for(a).hint, "engine off: no chaining promise")


# ---------------------------------------------------------------- 6. mixed turn: real job-control result
def test_mixed_control_hint() -> None:
    from core.turn import interruption as I
    from core.understanding.capabilities import plan_for
    from core.understanding.schema import parse

    d = {"kime": "lucy", "anlam": "beklet ve araştır", "guven": 0.9,
         "durum_degisikligi": [{"tur": "beklet", "is_id": "is4"}],
         "hedefler": [{"eylem": "dolar kurunu araştır", "yetenek": "web"}]}
    a = parse(json.dumps(d, ensure_ascii=False), is_ids={"is4"})
    I.APPLIED.update(text="", at=0.0, done=[], keys=[], controls={})
    with patch("core.task_engine.hooks.kontrol", lambda i, e: "«rapor» bekletiliyor: süren adım bitince duraklar."):
        got = I.apply_changes(a, "ikinciyi beklet, bir de şunu araştır", running=None)
    h = plan_for(a).hint
    check(got and got[0].startswith("beklet"), f"the pause was applied: {got}")
    check("uyguladı" in h and "bekletiliyor" in h and "yaptım deme" not in h, f"Lucy is told it was done: {h}")
    a2 = parse(json.dumps(d, ensure_ascii=False), is_ids={"is4"})
    I.APPLIED.update(text="", at=0.0, done=[], keys=[], controls={})
    with patch("core.task_engine.hooks.kontrol", lambda i, e: "YAPILMADI — «rapor» şu an çalışmıyor (sırada)."):
        I.apply_changes(a2, "ikinciyi beklet, bir de şunu araştır", running=None)
    h2 = plan_for(a2).hint
    check("yaptım deme" in h2 and "çalışmıyor" in h2, f"not done: the honest text is quoted: {h2}")
    a3 = parse(json.dumps(d, ensure_ascii=False), is_ids={"is4"})
    check("yaptım deme" in plan_for(a3).hint, "never applied for this Anlam -> not claimed")
    I.APPLIED.update(text="", at=0.0, done=[], keys=[], controls={})


def test_gsec_defaults() -> None:
    from core import config

    check(config.SETTINGS["task_engine.enabled"].default is False, "G-SEC: task_engine.enabled stays off in code")
    check(config.SETTINGS["ozerklik.enabled"].default is False, "G-SEC: ozerklik.enabled stays off in code")


def main() -> int:
    tests = [test_gsec_defaults, test_resume_admission, test_resume_lucy_gsec, test_resume_kill_switch,
             test_restart_pauses, test_kill_switch_parked, test_untold_after_restart, test_brain_order,
             test_order_hint, test_mixed_control_hint]
    for t in tests:
        t()
        print(f"ok   {t.__name__}")
    print(f"S5 FINAL FIX TEST PASSED ({len(S.RESULTS)} checks)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
