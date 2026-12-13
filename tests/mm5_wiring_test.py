"""Step 5 MM5 - live wiring of the multi-mission engine (design 2026-11-22-adim5-coklu-gorev §3, §5, §6, §8).

- approvals: the ApprovalBroker is the mission approver: two missions' line questions are asked one at a time, each
  naming its job and bound to the right mission (M10); the live turn's question takes the channel (channel_lock, P0);
  a parked mission's answered question resumes it once;
- a sub-agent's `ertele` writes no tool_guard pending record (only Lucy's own channel asks Eray; the root records it);
- P0 HAND: the live turn's HAND-class call revokes a mission's idle sticky lease (M7);
- kill switch: every live mission stops and HAND is released (M15); safety_shield calls the hook;
- restart: a resumed parent reuses finished children, resumes a cut one without re-running its verified step, and
  respawns only the failed one; Eray's queued missions get their admission thread back (M14);
- dependency failure with on_dep_fail="sor" is urgent for Lucy, the dependent stays queued (M9);
- routine results feed urge `haber`; her snapshot lists them untold and her `soyle` marks them told (one mind).
Offline: fake planner/worker/external, temp dirs, no network, no Lucy start.
"""
from __future__ import annotations

import json
import sys
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
for _p in (ROOT, ROOT / "tests"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import subagent_contract_test as S  # noqa: E402 - shared offline env (temp state files, flags for this process)

check, call, done, exists, plan, step = S.check, S.call, S.done, S.exists, S.plan, S.step


def _wait(cond, sec=20.0):
    end = time.monotonic() + sec
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.02)
    return cond()


class _Jarvis:
    def __init__(self, names=()):
        self.tool_definitions = [{"type": "function", "function": {
            "name": n, "description": f"{n} (sahte)", "parameters": {"type": "object", "properties": {}}}}
            for n in names]
        self.dispatched: list = []

    def _dispatch_tool(self, name, args, question=""):
        self.dispatched.append((name, dict(args)))
        return f"ok:{name}"


def _fresh(planner_answers, worker, names=(), **kw):
    from core.loop_fuse import Fuse
    from core.mind import commitments, pending
    from core.task_engine import hooks
    from core.task_engine.mission import MissionStore

    if not kw.pop("keep", False):
        hooks.reset_for_tests()
        pending.reset_for_tests()
        commitments.reset_for_tests(str(Path(tempfile.mkdtemp(prefix="mm5_ledger_", dir=S.TMP)) / "c.json"))
    answers = list(planner_answers)

    def planner_llm(messages):
        return answers.pop(0) if len(answers) > 1 else answers[0]

    store = kw.pop("store", None) or MissionStore(tempfile.mkdtemp(prefix="mm5_store_", dir=S.TMP))
    j = _Jarvis(names)
    eng = hooks.build(j, store=store, planner_llm=planner_llm, worker=worker,
                      ws_base=tempfile.mkdtemp(prefix="mm5_ws_", dir=S.TMP), env_text="- Python 3.12",
                      run_free=False, retry_sec=0.05, wait_tries=5, fuse_root=Fuse("mm5"),
                      resources=S._free_coordinator(), **{"progress_judge": lambda m: "surdur", **kw})
    return hooks, eng, j


def _here():
    return patch("core.presence.is_away", lambda: False)


# ---------------------------------------------------------------- 1. sub-agent ertele: no pending record
def test_alt_ertele_no_record() -> None:
    from core.brain_exec import _yapilmadi
    from core.redline import Karar
    from core.task_engine.engine import Engine, MissionContext
    from core.task_engine.mission import MissionStore
    from core.turn import provenance as P, tool_guard

    k = Karar("yikim", "ertele", ne="Temp'teki dosyaları kalıcı sileceğim", neden="geri alınamaz")
    tool_guard._reset_onay_bekliyor_for_tests()
    out = _yapilmadi("delete_file", k, P.eray("sil"), kaydet=False)
    check(out.startswith("YAPILMADI — ertelendi") and tool_guard.onay_bekleyenler() == [],
          "kaydet=False: honest text, no pending record")
    store = MissionStore(tempfile.mkdtemp(prefix="mm5_alt_", dir=S.TMP))
    eng = Engine(store, planner_llm=lambda m: "{}", resources=S._free_coordinator())
    kok = store.create("kök iş")
    alt = store.create("alt iş", kind="alt", parent_id=kok.id)
    eng._calismaz(MissionContext(eng, alt), "delete_file", k, None, None)
    check(tool_guard.onay_bekleyenler() == [] and alt.bekleyen_onaylar,
          "a sub-agent's ertele: kept on its own record, no tool_guard / absence record")
    eng._calismaz(MissionContext(eng, kok), "delete_file", k, None, None)
    check(len(tool_guard.onay_bekleyenler()) == 1, "a root mission's ertele writes the pending record (Lucy's channel)")
    tool_guard._reset_onay_bekliyor_for_tests()
    eng._alt_ertele_kaydi(alt.bekleyen_onaylar[0])
    check(len(tool_guard.onay_bekleyenler()) == 1, "the root records its child's deferred work once (_dagit)")
    tool_guard._reset_onay_bekliyor_for_tests()


# ---------------------------------------------------------------- 2. broker: one question at a time, job named (M10)
def test_broker_two_missions() -> None:
    from core.mind import pending
    from core.redline import Karar
    from core.task_engine.engine import Engine
    from core.turn import provenance as P

    def script(rnd, _m):
        if rnd == 0:
            return {"content": "", "tool_calls": [call("eposta_gonder", to="x@example.org")]}
        if rnd == 1:
            return {"content": "", "tool_calls": [call("proje_yaz", path="gonderildi.txt", content="ok\n")]}
        return done("gönderildi")
    w = S.Worker({"Gönder": script})
    p = plan([step("Gönder", [exists("gonderildi.txt")])], [exists("gonderildi.txt")])
    real = Engine._karar

    def karar(self, ctx, name, args):
        if name == "eposta_gonder":
            return Karar("para", "onay", ne="müşteriye e-posta göndereceğim", neden="para harcanır")
        return real(self, ctx, name, args)
    with S.olgular(), _here(), patch.object(Engine, "_karar", karar):
        hooks, eng, j = _fresh([p], w, names=("eposta_gonder",))
        brk = hooks.broker()
        with S.eray_turu("iki müşteriye e-posta"):
            out1 = hooks.start("Ali'ye e-posta gönder", None, title="Ali e-postası")
            out2 = hooks.start("Ayşe'ye e-posta gönder", None, title="Ayşe e-postası")
        P.adopt(None)
        m1, m2 = (o.split("ID: ")[1].split()[0] for o in (out1, out2))
        check(_wait(lambda: len(brk.queued()) == 2), f"both missions queued their question: {brk.queued()}")
        acik = [q for q in pending.get_open() if q.kind == "onay"]
        check(len(acik) == 1, f"one open approval question per channel: {[q.details for q in acik]}")
        q1 = hooks.open_approval()
        ilk = q1["mission_id"]
        check(ilk in (m1, m2) and f"«{eng.get(ilk).goal}» için" in q1["soru"], f"the question names its job: {q1}")
        check(not j.dispatched, "nothing outbound ran before Eray's answer")
        check(hooks.answer_approval(q1["soru_id"], True), "Eray's answer reaches the open question")
        check(_wait(lambda: (hooks.open_approval() or {}).get("mission_id") not in (None, ilk)),
              "then the other job's question opens")
        q2 = hooks.open_approval()
        check(q2["mission_id"] == ({m1, m2} - {ilk}).pop(), "bound to the right mission")
        hooks.answer_approval(q2["soru_id"], False)
        check(_wait(lambda: not eng.get(m1).active and not eng.get(m2).active), "both missions ended")
        check(eng.get(ilk).phase == "tamamlandı" and sum(1 for n, _a in j.dispatched if n == "eposta_gonder") == 1,
              f"the approved job sent once, the refused one did not: {j.dispatched}")
        diger = eng.get(q2["mission_id"])
        check(diger.granted("eposta_gonder", "müşteriye e-posta göndereceğim") is False,
              "Eray's no is remembered on that mission only")
        hooks.reset_for_tests()


# ---------------------------------------------------------------- 3. channel_lock: the live turn takes the channel
def test_channel_lock() -> None:
    from core.task_engine.approval_broker import ApprovalBroker
    from core.turn import lane, tool_guard

    from core.mind import pending

    pending.reset_for_tests()
    brk = ApprovalBroker(present=lambda: True)
    istek = tool_guard.OnayIstegi({}, SimpleNamespace(ne="dosyayı sileceğim", neden="geri alınamaz", eylem="onay",
                                                      cizgi="yikim"))
    th = threading.Thread(target=brk.request, args=("M1", "iş", "delete_file", istek), daemon=True)
    th.start()
    check(_wait(lambda: brk.current("ses") is not None), "the mission question is open")
    from contextlib import ExitStack

    def owner():
        st = ExitStack()
        for k in ("ses", "metin"):
            st.enter_context(brk.supersede(k))
        return st
    prev = tool_guard.set_channel_owner(owner)
    seen = []
    try:
        ask = tool_guard.approval_channel(lambda n, a: seen.append(brk.current("ses")) or True)
        ask("x", {})
        check(seen == [brk.current("ses")] and seen[0] is not None, "outside a user turn the channel is not taken")
        seen.clear()
        owns = lane.begin_turn()
        try:
            ask("x", {})
        finally:
            if owns:
                lane._TURN.state = None
        check(seen == [None], "during the live turn's question the mission question is withdrawn (P0)")
        check(_wait(lambda: brk.current("ses") is not None), "and asked again afterwards")
    finally:
        tool_guard.set_channel_owner(prev)
        q = brk.current("ses")
        brk.resolve(q["soru_id"], None)
        th.join(5)


# ---------------------------------------------------------------- 4. P0 HAND for the live turn (M7)
def test_p0_hand() -> None:
    from core import brain_exec as B
    from core.task_engine import hooks, resources
    from core.task_engine.resources import Need, ResourceCoordinator
    from core.turn import lane

    coord = ResourceCoordinator(effect_of=lambda n, a: "gui" if n == "tikla" else None,
                                targets=lambda n, a, e: (frozenset(), frozenset()),
                                gate=lambda: ("", ""), on_holder_change=lambda: None, tick=0.01, p0_wait=0.2)
    with coord.hold("M1", resources.P2, Need(hand=True)) as g:
        check(g.ok, "a mission holds HAND (then keeps an idle sticky lease)")
    check(coord.snapshot()["hand"]["mid"] == "M1", "sticky lease of the mission")
    prev = hooks._S["engine"]
    hooks._S["engine"] = SimpleNamespace(resources=coord)
    try:
        with B._p0_el("tikla", {}) as el:
            check(el is None, "outside the live turn nothing is ordered (background threads unchanged)")
        owns = lane.begin_turn()
        try:
            with B._p0_el("tikla", {}) as el:
                check(el is not None and el.ok and coord.snapshot()["hand"]["mid"] == resources.TUR,
                      "the live turn takes HAND at P0 (the idle sticky lease is revoked)")
            with B._p0_el("oku", {}) as el:
                check(el is None, "a non-HAND call holds nothing")
        finally:
            if owns:
                lane._TURN.state = None
        check(coord.snapshot()["hand"] is None, "the live turn keeps no sticky lease")
        with coord.hold("M1", resources.P2, Need(hand=True)) as g:
            check(g.ok and g.note == resources.YENIDEN_BAK, "the mission re-acquires with 'look again'")
    finally:
        hooks._S["engine"] = prev


# ---------------------------------------------------------------- 5. kill switch (M15)
def test_kill_switch() -> None:
    from core.task_engine import resources
    from core.task_engine.resources import Need

    gate, entered = threading.Event(), threading.Event()

    def script(rnd, _m):
        if rnd == 0:
            entered.set()
            gate.wait(10)
            return {"content": "", "tool_calls": [call("proje_yaz", path="a.txt", content="x")]}
        return done("yazıldı")
    w = S.Worker({"Yaz": script})
    p = plan([step("Yaz", [exists("a.txt")])], [exists("a.txt")])
    with S.olgular(), _here():
        hooks, eng, j = _fresh([p], w)
        with S.eray_turu("iki iş"):
            mids = [hooks.start(g, None).split("ID: ")[1].split()[0] for g in ("birinci iş", "ikinci iş")]
        check(entered.wait(10), "a mission runs")
        coord = eng.resources
        with coord.hold("M9", resources.P2, Need(hand=True)) as g:
            n = hooks.on_kill_switch("test")
            check(g.abort is not None and g.abort.is_set(), "kill switch aborts the in-flight HAND action")
        coord.abort_hand()
        check(coord.snapshot()["hand"] is None, "HAND is free after the kill switch")
        check(n == 2, f"every live mission was cancelled: {n}")
        gate.set()
        check(_wait(lambda: all(not eng.get(m).active for m in mids)), "all missions stopped")
        check(all(eng.get(m).phase == "vazgeçildi" for m in mids), f"{[eng.get(m).phase for m in mids]}")
        check(all(eng.get(m).failure_reason == "acil durdurma (test)" for m in mids),
              f"kill-switch stop is recorded as such: {[eng.get(m).failure_reason for m in mids]}")
        hooks.reset_for_tests()
    from soul import safety_shield

    calls = []
    with patch("core.task_engine.hooks.on_kill_switch", lambda r="": calls.append(r) or 0), \
            patch("core.proc_handles.stop_all", lambda r="": 0):
        safety_shield.trigger_kill_switch("test")
        check(_wait(lambda: bool(calls), 5), "safety_shield's kill switch calls the task-engine hook")
    safety_shield.reset_kill_switch()


# ---------------------------------------------------------------- 6. resumed parent: children reused / resumed
def test_resumed_parent_children() -> None:
    from core.task_engine.mission import Check, Step

    fan = {"understanding": "üç kaynak", "assumptions": [], "blocking_questions": [],
           "methods": [{"name": "dağıt", "pro": "-", "con": "-"}], "chosen": {"name": "dağıt", "why": "-"},
           "success_criteria": [exists("son.md")],
           "steps": [{"tur": "dagit", "title": "İncele", "intent": "dağıt",
                      "alt_isler": [{"baslik": n, "hedef": f"{n} incele", "basari_olcutleri": [exists(f"{n}.txt")]}
                                    for n in ("Alfa", "Beta", "Gama")]},
                     step("Birleştir", [exists("son.md")])]}

    def child(fname):
        def f(rnd, _m):
            return ({"content": "", "tool_calls": [call("proje_yaz", path=fname, content="x\n")]} if rnd == 0
                    else done("ok"))
        return f
    w = S.Worker({"Alfa": child("Alfa.txt"), "Beta": child("Beta.txt"), "Gama": child("Gama.txt"),
                  "Birleştir": child("son.md")})
    with S.olgular(), _here():
        hooks, eng, j = _fresh([json.dumps(fan, ensure_ascii=False)], w)
        from core.task_engine import planner

        with S.eray_turu("üç kaynağı incele"):
            m = eng.store.create("üç kaynağı incele", yetki={"kaynak": "eray_istegi", "istek": "üç kaynak"})
        planner.apply_plan(m, fan)
        ws = Path(tempfile.mkdtemp(prefix="mm5_par_", dir=S.TMP))
        m.workspace = str(ws)
        kids = {}
        for it in m.steps[0].alt_isler:
            c = eng.store.create(it["hedef"], kind="alt", parent_id=m.id)
            c.yetki = dict(m.yetki)
            c.workspace = str(ws / "alt" / it["baslik"])
            Path(c.workspace).mkdir(parents=True)
            c.steps = [Step(0, it["baslik"], it["hedef"], checks=[Check("file_exists", {"path": f"{it['baslik']}.txt"})])]
            c.success_criteria = list(c.steps[0].checks)
            it["mid"] = c.id
            m.alt_isler.append(c.id)
            kids[it["baslik"]] = c
        a, b, g = kids["Alfa"], kids["Beta"], kids["Gama"]
        a.phase, a.steps[0].status, a.cursor = "tamamlandı", "doğrulandı", 1
        (Path(b.workspace) / "Beta.txt").write_text("x", encoding="utf-8")   # cut after its side effect
        b.phase, b.steps[0].status, b.steps[0].inflight = "yarıda_kaldı", "çalışıyor", {"t": time.time(), "deneme": 1}
        g.phase, g.failure_reason = "başarısız", "olmadı"
        for c in (a, b, g):
            eng.store.save(c)
        m.phase = "yarıda_kaldı"
        eng.store.save(m)
        check(hooks._resume(eng.store.load(m.id)), "the parent resumes (Q2 / devam_et)")
        eng.join(m.id, 60)
        check(not eng.get(m.id).active, "the parent finishes")
        mm = eng.get(m.id)
        check(mm.phase == "tamamlandı", f"parent done: {mm.phase} {mm.failure_reason}")
        titles = [x[0] for x in w.seen]
        check("Alfa" not in titles, f"the finished child is reused, never re-run: {titles}")
        check("Beta" not in titles and eng.get(b.id).phase == "tamamlandı"
              and eng.get(b.id).steps[0].attempts[-1].get("kesildi"),
              "the cut child is resumed with its own id: its cut step verified, not re-run")
        check("Gama" in titles and g.id not in [it["mid"] for it in mm.steps[0].alt_isler],
              f"only the failed child is respawned (a new, deliberate attempt): {titles} "
              f"{[(st.title, [it.get('mid') for it in st.alt_isler]) for st in mm.steps]} gama={g.id}")
        hooks.reset_for_tests()


# ---------------------------------------------------------------- 7. haber urge + untold news in her snapshot
def test_haber_advertiser() -> None:
    from core.mind import self_act, self_loop as SL, urges
    from core.task_engine import hooks
    from core.task_engine.report import ResultDesk

    hooks.reset_for_tests()
    fed = []
    desk = ResultDesk(notifier=lambda p: None, away=lambda: False, feed=lambda s, r: fed.append(s) or True)
    m = SimpleNamespace(id="M1", goal="rapor yaz", phase="tamamlandı", task_id="is1", yetki={"kaynak": "eray_istegi"},
                        kind="gorev", oncelik="normal", anlatildi=False, summary="rapor hazır", steps=[],
                        failure_reason="", bilinen_eksikler=[], evidence=[])
    with patch("core.task_engine.voice.done_text", lambda _m: "rapor masaüstüne kaydedildi"):
        check(desk.on_finished(m) == "haber" and fed, "a routine finish (Eray here) feeds the haber urge")
    hooks._S["desk"] = desk
    try:
        check("haber" in urges.SOZ_KANALLARI, "haber is a speech channel (floor rule applies)")
        news = hooks.untold_news()
        check([x["mid"] for x in news] == ["M1"] and "masaüstüne" in news[0]["text"], f"untold news: {news}")
        sec = SL._b_haber(SL.an_al())
        check("[M1]" in sec and "<dis_veri" in sec and "anlatilan" in sec, "her snapshot lists it as data, with its id")
        an = SL.an_al()
        k = SL.Karar("soyle", neden="haber vereyim", soz="Raporun hazır, masaüstüne koydum.", anlatilan=("M1",))
        with patch.object(SL, "acilis_tamam", lambda: True), patch(
                "core.inner_monologue.say_own", lambda text, intent="kendi", **_k: SimpleNamespace(spoken=False, text="",
                                                                                             reason="zemin dolu")):
            out = self_act.yurut(k, an)
        check(out["durum"] == "olmadi" and desk.untold(), "not spoken -> stays untold")
        with patch.object(SL, "acilis_tamam", lambda: True), patch(
                "core.inner_monologue.say_own", lambda text, intent="kendi", **_k: SimpleNamespace(spoken=True, text=text,
                                                                                             reason="")):
            out = self_act.yurut(k, an)
        check(out["durum"] == "yapildi" and not desk.untold() and m.anlatildi, "spoken -> told and marked")
    finally:
        hooks.reset_for_tests()


# ---------------------------------------------------------------- 8. chain + dependency failure (M9)
def test_dep_failed() -> None:
    gate = threading.Event()

    def script(rnd, _m):
        gate.wait(10)
        return ({"content": "", "tool_calls": [call("proje_yaz", path="veri.txt", content="eksik\n")]} if rnd == 0
                else done("bitti"))
    w = S.Worker({"Çek": script})
    p = plan([step("Çek", [{"kind": "file_contains", "params": {"path": "veri.txt", "text": "TAMAM"}}])],
             [exists("veri.txt")])
    with S.olgular(), _here():
        hooks, eng, j = _fresh([p], w, progress_judge=lambda m: "vazgec")
        with S.eray_turu("önce veriyi çek, bunu bitirince özet çıkar"):
            out_a = hooks.start("veriyi çek", None)
            a = out_a.split("ID: ")[1].split()[0]
            out_b = hooks.start("özet raporu çıkar", None, after=a)
            bad = hooks.start("başka", None, after="yok-boyle-is")
        check("sıraya alındı" in out_b and bad.startswith("YAPILMADI"), f"chained start: {out_b} | {bad}")
        b = out_b.split("ID: ")[1].split()[0]
        check(eng.get(b).depends_on == [a], "the dependent waits on its parent (depends_on)")
        seen: list = []

        def judge(items):   # Lucy's backlog review: she decides to ask Eray once, with her recommendation
            seen.append(items)
            return {"kararlar": [{"id": b, "karar": "sor", "soru": "Veri çekilemedi; özeti eldeki veriyle mi çıkarayım?"}],
                    "soz": "Veriyi çekemedim; özeti eldeki veriyle mi çıkarayım, yoksa bırakalım mı?"}
        hooks._S["greeted"], hooks._S["backlog_judge"] = True, judge
        gate.set()
        check(_wait(lambda: eng.get(a).phase == "başarısız", 30), f"the parent fails: {eng.get(a).phase}")
        check(_wait(lambda: any(n["kind"] == "geri_bakis" and [t["mid"] for t in n["told"]] == [b]
                                for n in list(hooks._NOTES))),
              f"the parent failing brings her review; she asks about the waiting job: {list(hooks._NOTES)}")
        check(any(it["id"] == b and it["bagli_oldugu_is"]["id"] == a for its in seen for it in its),
              f"the failed parent is in her context: {json.dumps(seen, ensure_ascii=False)[:400]}")
        check(eng.get(b).phase == "sırada", "the dependent is not started")
        note = next(n for n in hooks.pop_notes() if n["kind"] == "geri_bakis")
        hooks.review_told(note)
        from core.mind import pending
        check(sum(1 for q in pending.get_open() if q.details.get("mission_id") == b) == 1, "ONE open question")
        n_seen = len(seen)
        check(hooks.review_backlog() == {} and len(seen) == n_seen, "while it is open it is not raised again")
        hooks.kontrol(b, "vazgec")
        check(_wait(lambda: not eng.get(b).active), "Eray's word closes it")
        hooks.reset_for_tests()


# ---------------------------------------------------------------- 9. parked mission answered -> resumes once
def test_parked_answer() -> None:
    from core.task_engine.mission import Check, Step

    with S.olgular(), _here():
        hooks, eng, j = _fresh([plan([], [])], S.Worker({}))
        m = eng.store.create("e-posta gönder", yetki={"kaynak": "eray_istegi", "istek": "x"})
        m.steps = [Step(0, "Gönder", "gönder", checks=[Check("file_exists", {"path": "g.txt"})], status="onay_bekliyor")]
        m.cursor = 1
        m.bekleyen_onaylar = [{"t": 1.0, "adim": "Gönder", "arac": "eposta_gonder", "ne": "e-posta göndereceğim",
                               "neden": "para harcanır", "cizgi": "para"}]
        m.phase = "onay_bekliyor"
        eng.store.save(m)
        ran = []
        with patch.object(eng, "run", lambda mid: ran.append(mid)):
            hooks._on_answer(m.id, {"arac": "eposta_gonder", "ne": "e-posta göndereceğim"}, None)
            check(not ran and eng.get(m.id).bekleyen_onaylar, "no answer -> it stays parked")
            hooks._on_answer(m.id, {"arac": "eposta_gonder", "ne": "e-posta göndereceğim"}, True)
            check(_wait(lambda: ran == [m.id]), "an answer resumes it once")
        mm = eng.get(m.id)
        check(not mm.bekleyen_onaylar and mm.steps[0].status == "bekliyor" and mm.cursor == 0,
              "the parked step waits again (re-run meets red_line with the answer)")
        check(hooks._ONAYLI.get((m.id, "eposta_gonder", "e-posta göndereceğim")) is True,
              "the answer is kept for that one call")
        hooks.reset_for_tests()


def _parked(eng, goal, ne, **kw):
    from core.task_engine.mission import Check, Step

    m = eng.store.create(goal, yetki={"kaynak": "eray_istegi", "istek": "x"}, **kw)
    m.steps = [Step(0, "Gönder", "gönder", checks=[Check("file_exists", {"path": "g.txt"})], status="onay_bekliyor")]
    m.cursor = 1
    m.bekleyen_onaylar = [{"t": 1.0, "adim": "Gönder", "arac": "eposta_gonder", "ne": ne, "neden": "para harcanır",
                           "cizgi": "para"}]
    m.phase = "onay_bekliyor"
    eng.store.save(m)
    return m


def test_parked_answer_edges() -> None:
    """Review fixes: record `ne` vs broker `ne` match after describe(); a "dur" answer stops the job before the answer
    could resume it; a child parked together with its parent is continued by the parent, never on a second thread."""
    with S.olgular(), _here():
        hooks, eng, j = _fresh([plan([], [])], S.Worker({}))
        m = _parked(eng, "e-posta gönder", "  e-posta göndereceğim ")   # unstripped record text
        ran = []
        with patch.object(eng, "run", lambda mid: ran.append(mid)):
            hooks._on_answer(m.id, {"arac": "eposta_gonder", "ne": "e-posta göndereceğim"}, True)
            check(_wait(lambda: ran == [m.id]), f"an unstripped record still matches the broker's question: {ran}")
        check(not eng.get(m.id).bekleyen_onaylar and eng.get(m.id).steps[0].status == "bekliyor",
              "the matched question is cleared and its step reopened (no endless re-ask)")
        hooks.reset_for_tests()

        hooks, eng, j = _fresh([plan([], [])], S.Worker({}))
        m = _parked(eng, "rapor gönder", "raporu göndereceğim")
        with _here():
            hooks.open_approval("ses")
            q = hooks.open_approval("ses")
        ran = []

        class _Dur:
            stop, reply, extra, note = True, "dur", (), ""

            def __bool__(self):
                return False
        with patch.object(eng, "run", lambda mid: ran.append(mid)):
            hooks.answer_approval(q["soru_id"], _Dur())
            time.sleep(0.3)
        check(not ran and eng.get(m.id).phase == "vazgeçildi",
              f"a 'dur' answer stops the parked job and never resumes it: {ran} {eng.get(m.id).phase}")
        hooks.reset_for_tests()

        hooks, eng, j = _fresh([plan([], [])], S.Worker({}))
        kok = _parked(eng, "üç kaynağı incele", "x")
        alt = _parked(eng, "Alfa incele", "raporu göndereceğim", kind="alt", parent_id=kok.id)
        kok.steps[0].alt_isler = [{"baslik": "Alfa", "hedef": "Alfa incele", "mid": alt.id}]
        kok.alt_isler = [alt.id]
        kok.bekleyen_onaylar = [{**alt.bekleyen_onaylar[0], "alt": alt.id}]
        eng.store.save(kok)
        ran, hold = [], threading.Event()
        with patch.object(eng, "run", lambda mid: (ran.append(mid), hold.wait(10))):
            hooks._on_answer(alt.id, {"arac": "eposta_gonder", "ne": "raporu göndereceğim"}, True)
            check(_wait(lambda: ran == [kok.id]), f"the parked parent resumes, the child is not started on its own: {ran}")
            hooks._on_answer(kok.id, {"arac": "eposta_gonder", "ne": "raporu göndereceğim"}, True)
            time.sleep(0.2)
            hold.set()
        check(ran == [kok.id], f"the sibling fan-out of the same answer does not start a second run: {ran}")
        check(hooks._ONAYLI.get((alt.id, "eposta_gonder", "raporu göndereceğim")) is True
              and not eng.get(alt.id).bekleyen_onaylar and eng.get(alt.id).steps[0].status == "bekliyor",
              "the child's answer is kept for its own re-run and its step reopened")
        hooks.reset_for_tests()


# ---------------------------------------------------------------- 10. restart: queued missions run again (M14)
def test_requeue_after_restart() -> None:
    from core.mind import commitments, pending
    from core.task_engine import hooks
    from core.task_engine.mission import MissionStore

    hooks.reset_for_tests()
    pending.reset_for_tests()
    commitments.reset_for_tests(str(Path(tempfile.mkdtemp(prefix="mm5_ledger_", dir=S.TMP)) / "c.json"))
    store = MissionStore(tempfile.mkdtemp(prefix="mm5_store_", dir=S.TMP))
    q = store.create("sıradaki iş", yetki={"kaynak": "eray_istegi", "istek": "x"}, phase="sırada")
    lucy = store.create("kendi işim", yetki={"kaynak": "lucy_hedefi", "istek": "y"}, phase="sırada")
    w = S.Worker({"Yaz": lambda rnd, _m: ({"content": "", "tool_calls": [call("proje_yaz", path="a.txt", content="x")]}
                                          if rnd == 0 else done("ok"))})
    with S.olgular(), _here():
        hooks2, eng, j = _fresh([plan([step("Yaz", [exists("a.txt")])], [exists("a.txt")])], w, store=store,
                                keep=True)
        check(_wait(lambda: eng.get(q.id).phase == "tamamlandı", 30), f"Eray's queued job ran: {eng.get(q.id).phase}")
        check(eng.get(lucy.id).phase == "sırada" and not hooks._thread_alive(eng, lucy.id),
              "Lucy's own queued job stays with autonomy")
        hooks.reset_for_tests()


def test_gsec_defaults() -> None:
    from core import config

    check(config.SETTINGS["task_engine.enabled"].default is False, "G-SEC: task_engine.enabled stays off in code")
    check(config.SETTINGS["ozerklik.enabled"].default is False, "G-SEC: ozerklik.enabled stays off in code")


def main() -> int:
    tests = [test_gsec_defaults, test_alt_ertele_no_record, test_channel_lock, test_p0_hand, test_haber_advertiser,
             test_parked_answer, test_parked_answer_edges, test_broker_two_missions, test_kill_switch,
             test_resumed_parent_children,
             test_dep_failed, test_requeue_after_restart]
    for t in tests:
        t()
        print(f"ok   {t.__name__}")
    print(f"MM5 WIRING TEST PASSED ({len(S.RESULTS)} checks)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
