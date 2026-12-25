"""ADR-041 S4 — Görev Motoru uçtan uca (senaryolu sahte planlayıcı/işçi; dosyalar ve süreçler GERÇEK, geçici klasörde).

Senaryolar: düzeltmeli mutlu yol (çalıştırma onayı görev başına BİR kez) · imkânsız adım → sigorta: bir yöntem
değişikliği, sonra dürüst başarısızlık (T4b) · sonuçsuz denemeler → ilerleme yargıcı vazgeçer · 30 adımlı
plan · adımda tur sınırı yok · K17/duraklatma bekleyişi yield_slot içinde, süresiz · görev maliyet defteri ·
iptal → alt süreç ölür · görev ortasında "şunu da ekle" · Eray yokken onay bekleme · onay kanalı yok → ret · engelleyici soru → cevapla yeniden plan · konuşma seyrekleştirme.
"""
import json
import os
import re
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))
os.environ["JARVIS_KIRMIZI_CIZGI_V1"] = "0"   # final wave I1: legacy (flag-off) expectations; the new path has its own tests


PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def plan(steps, criteria, questions=()):
    return json.dumps({"understanding": "test", "assumptions": ["varsayım"], "blocking_questions": list(questions),
                       "methods": [{"name": "Python", "pro": "kurulu", "con": "-"},
                                   {"name": "HTML", "pro": "tarayıcı", "con": "-"}],
                       "chosen": {"name": "Python", "why": "kurulu"},
                       "success_criteria": criteria, "steps": steps}, ensure_ascii=False)


def step(title, checks):
    return {"title": title, "intent": f"{title} yap", "tool_hints": ["proje_yaz"], "checks": checks}


def call(name, **args):
    return {"id": f"c{time.monotonic_ns()}", "name": name, "arguments": args}


class Worker:
    """Adım başlığına göre senaryo: script[başlık](deneme, tur) -> yanıt."""

    def __init__(self, script, hook=None):
        self.script, self.hook, self.calls = script, hook, []

    def __call__(self, messages, tools):
        user = messages[1]["content"]
        title = re.search(r"ŞU ANKİ ADIM \(\d+\): (.+)", user).group(1).strip()
        attempt = 2 if "ÖNCEKİ DENEME BAŞARISIZ" in user else 1
        rnd = sum(1 for m in messages if m["role"] == "assistant")
        self.calls.append((title, attempt, rnd))
        if self.hook:
            self.hook(title, attempt, rnd)
        return self.script[title](attempt, rnd)


def done(text="tamam"):
    return {"content": text, "tool_calls": []}


def _judge_kw():
    """T4b: tests never reach the default (network) progress judge; a fresh fuse root per engine."""
    from core.loop_fuse import Fuse

    return {"progress_judge": lambda m: "surdur", "fuse_root": Fuse("test")}


def engine(planner_answers, worker, **kw):
    from core.task_engine.engine import Engine
    from core.task_engine.mission import MissionStore
    from core.task_engine.voice import VoicePolicy

    seen = []
    answers = list(planner_answers)

    def planner_llm(messages):
        seen.append(messages)
        return answers.pop(0) if len(answers) > 1 else answers[0]

    notes = []
    eng = Engine(MissionStore(tempfile.mkdtemp(prefix="te_store_")), planner_llm=planner_llm, worker=worker,
                 notifier=notes.append, env_text="- Python 3.12; pygame var", ws_base=tempfile.mkdtemp(prefix="te_ws_"),
                 run_free=False, retry_sec=0.05, wait_tries=40,
                 voice_policy=VoicePolicy(), **{**_judge_kw(), **kw})
    return eng, seen, notes


def happy_path():
    p = plan([step("İskelet", [{"kind": "file_exists", "params": {"path": "main.py"}}]),
              step("Kurallar", [{"kind": "py_compiles", "params": {}}]),
              step("Dene", [{"kind": "process_survives", "params": {"cmd": ["python", "main.py"], "secs": 1}}])],
             [{"kind": "py_compiles", "params": {}},
              {"kind": "cmd_exit0", "params": {"cmd": ["python", "-m", "py_compile", "main.py"]}}])
    main = "import time\nimport kurallar\nprint(kurallar.ok())\ntime.sleep(4)\n"
    holder, marks = [], []

    def on_disk(title, attempt, rnd):   # T4a: the in-flight marker is on disk before the worker acts
        if rnd == 0 and holder:
            mm = holder[0].store.load(holder[1])
            st = next(x for x in mm.steps if x.title == title)
            marks.append((title, (st.inflight or {}).get("deneme"), st.status))

    w = Worker({
        "İskelet": lambda a, r: {"content": "", "tool_calls": [call("proje_yaz", path="main.py", content=main)]}
        if r == 0 else done("main.py yazıldı"),
        "Kurallar": lambda a, r: {"content": "", "tool_calls": [call(
            "proje_yaz", path="kurallar.py", content="def ok(:\n" if a == 1 else "def ok():\n    return True\n")]}
        if r == 0 else done("kurallar yazıldı"),
        "Dene": lambda a, r: {"content": "", "tool_calls": [call("proje_calistir", file="main.py", detached=True,
                                                                  check_secs=1)]} if r == 0 else done("çalıştı"),
    }, hook=on_disk)
    asked = []
    eng, seen, notes = engine([p], w, approver=lambda q, m: asked.append(q) or True)
    m = eng.start("basit bir satranç oyunu yap", background=False)
    holder[:] = [eng, m.id]
    m = eng.run(m.id)
    check(("Kurallar", 1, "çalışıyor") in marks and ("Kurallar", 2, "çalışıyor") in marks
          and all(d is not None for _t, d, _s in marks), f"her çalıştırmadan önce yarım-adım işareti diskte: {marks}")
    check(all(s.inflight is None for s in m.steps), "bitmiş adımlarda işaret kalmaz")
    check(m.phase == "tamamlandı", f"mutlu yol tamamlandı: {m.phase} {m.failure_reason}")
    check([s.status for s in m.steps] == ["doğrulandı"] * 3, "her adım kanıtla doğrulandı")
    check(len(m.steps[1].attempts) == 2 and not m.steps[1].attempts[0]["ok"], "bozuk kod 2. denemede düzeltildi")
    check(("Kurallar", 2, 0) in w.calls, "işçi 2. denemede başarısızlık nedenini gördü")
    check(len(asked) == 1 and "bir kez" in asked[0], f"çalıştırma onayı görev başına BİR kez: {len(asked)}")
    check(any(e["check"] == "process_survives" and e["ok"] for e in m.evidence), "çalışma kanıtı kayıtlı")
    kinds = [n["kind"] for n in notes]
    check(kinds[0] == "plan" and kinds[-1] == "done" and notes[-1]["final"], f"kilometre taşları: {kinds}")
    check("Python" in notes[0]["text"] and "HTML" in notes[0]["text"], "seçilen yöntem ve alternatif söylenir")
    check(eng.store.load(m.id).phase == "tamamlandı" and "tamamlandı" in eng.status(m.id), "durum diskte")
    from core.task_engine.proc import kill_tree
    for pid in m.processes:
        kill_tree(pid)


def impossible():
    """T4b: same call, same result, same failure — the loop fuse changes method once (replan), then stops honestly.
    No attempt/replan ceiling decides it."""
    p = plan([step("İmkânsız", [{"kind": "file_contains", "params": {"path": "x.txt", "text": "olmaz"}}])],
             [{"kind": "file_exists", "params": {"path": "x.txt"}}])
    w = Worker({"İmkânsız": lambda a, r: {"content": "", "tool_calls": [call("proje_yaz", path="x.txt", content="başka")]}
                if r == 0 else done("yazdım, oldu")})
    judged = []
    eng, seen, notes = engine([p], w, approver=lambda q, m: True,
                              progress_judge=lambda m: judged.append(m.id) or "surdur")
    m = eng.run(eng.start("imkânsız iş", background=False).id)
    check(m.phase == "başarısız" and "İmkânsız" in m.failure_reason, f"dürüst başarısızlık: {m.failure_reason}")
    check("aynı yerde dönüyorum" in m.failure_reason and m.sigorta == "dur", f"sigorta döngüyü durdurdu: {m.failure_reason}")
    check(len(seen) == 2 and m.replans == 1, f"sigorta bir kez yöntem değiştirtti (planlayıcı 2 kez): {len(seen)}")
    check(len(judged) == 1 and m.elestiri and m.elestiri[-1]["tur"] == "ilerleme", f"ilerleme yargıcı: {judged}")
    check(len(m.denenen_yontemler) == 1 and m.denenen_yontemler[0]["ad"] == "Python", str(m.denenen_yontemler))
    check("Denenen yöntem" in seen[1][-1]["content"] and "YENİDEN PLAN" in seen[1][-1]["content"],
          "yeniden plan neyin başarısız olduğunu bilir")
    check(notes[-1]["kind"] == "failed" and "tamamlanamadı" in notes[-1]["text"], "başarısızlık söylenir")
    check(not any(e["ok"] for e in m.evidence if e["check"] == "file_contains"), "işçinin 'oldu' demesi kanıt değil")
    disk = eng.store.load(m.id)
    check(disk.sigorta == "dur" and disk.fuse.get("tripped", {}).get("karar") == "dur", "sigorta durumu görev kaydında")


def fuse_survives_restart():
    """T4b (Q2): the mission fuse is restored from `Mission.fuse`; a loop stopped before a restart stays stopped and
    the worker is never called again. A fresh record starts with a fresh fuse (a restart never invents a loop)."""
    from core import loop_fuse

    p = plan([step("Tek", [{"kind": "file_exists", "params": {"path": "a.txt"}}])],
             [{"kind": "file_exists", "params": {"path": "a.txt"}}])
    ran = []
    w = Worker({"Tek": lambda a, r: ran.append(r) or done("yok")})
    eng, _seen, _notes = engine([p], w)
    m0 = eng.start("yeniden açılan iş", background=False)
    old = loop_fuse.Fuse(f"gorev:{m0.id}")
    old.trip("önceki oturumda aynı yerde döndü")
    m0.fuse = old.state()
    eng.store.save(m0)
    eng2, _s2, _n2 = engine([p], w)
    eng2.store = eng.store
    m = eng2.run(m0.id)
    check(m.phase == "başarısız" and "aynı yerde dönüyorum" in m.failure_reason and not ran,
          f"durmuş sigorta yeniden başlatmada geri yüklenir: {m.phase} {m.failure_reason} {ran}")
    fresh = loop_fuse.Fuse.restore({}, parent=loop_fuse.Fuse("t"), scope="gorev:x")
    check(not fresh.check().dur and fresh.state()["mark"] == 0, "boş kayıt = taze sigorta")


def fruitless_judge():
    """T4b: different attempts, never verified — the fuse sees new information each time; the progress judge says
    vazgeç. A first failure never reaches the judge."""
    import itertools

    n = itertools.count(1)
    p = plan([step("Sonuçsuz", [{"kind": "file_contains", "params": {"path": "hedef.txt", "text": "asla"}}])],
             [{"kind": "file_exists", "params": {"path": "hedef.txt"}}])
    w = Worker({"Sonuçsuz": lambda a, r: {"content": "", "tool_calls": [
        call("proje_yaz", path=f"deneme_{next(n)}.txt", content="x")]} if r == 0 else done("yeni bir şey denedim")})
    verdicts = iter(["surdur", "vazgec"])
    judged = []
    eng, seen, notes = engine([p], w, progress_judge=lambda m: judged.append(len(m.steps[0].attempts)) or next(verdicts))
    m = eng.run(eng.start("sonuçsuz iş", background=False).id)
    check(m.phase == "başarısız" and "ilerlemiyorum" in m.failure_reason, f"yargıç vazgeçti: {m.failure_reason}")
    check(judged == [2, 3], f"ilk başarısızlık yargıca gitmez; sonrakiler gider: {judged}")
    check(m.sigorta == "dur" and len(seen) == 1, f"vazgeç görev sigortasını durdurur; yeniden plan yok: {len(seen)}")
    check([e["karar"] for e in m.elestiri] == ["surdur", "vazgec"], str(m.elestiri))


def long_plan():
    """T4b: no MAX_STEPS — a 30-step plan is accepted and completed."""
    k = 30
    p = plan([step(f"Parça {i:02d}", [{"kind": "file_exists", "params": {"path": f"p{i:02d}.txt"}}])
              for i in range(1, k + 1)],
             [{"kind": "file_exists", "params": {"path": f"p{k:02d}.txt"}}])

    def writer(i):
        return lambda a, r: ({"content": "", "tool_calls": [call("proje_yaz", path=f"p{i:02d}.txt", content=f"{i}\n")]}
                             if r == 0 else done("yazdım"))
    w = Worker({f"Parça {i:02d}": writer(i) for i in range(1, k + 1)})
    eng, seen, _notes = engine([p], w)
    m = eng.run(eng.start("uzun iş", background=False).id)
    check(m.phase == "tamamlandı" and len(m.steps) == k and all(s.status == "doğrulandı" for s in m.steps),
          f"30 adım: {m.phase} {m.failure_reason}")


def many_rounds_step():
    """T4b: no round/call ceiling inside a step — 40 distinct calls in one step run; the step ends when the worker is
    done. A repeated identical call with the same result gets a method-change note, then is not run again."""
    from core.loop_fuse import Fuse
    from core.task_engine import step_runner as SR
    from core.task_engine.mission import Mission, Step

    class Ctx:
        tek_karar = False

        @staticmethod
        def cancelled():
            return False

        @staticmethod
        def paused():
            return False

    ran = []

    def ext(name, args):
        ran.append(args["i"])
        return f"sonuç {args['i']}"
    k = 40

    def worker(messages, tools):
        r = sum(1 for x in messages if x["role"] == "assistant")
        return {"content": "", "tool_calls": [call("dis_arac", i=r)]} if r < k else done("bitti")
    m, st = Mission(id="M1", goal="g"), Step(idx=0, title="t", intent="i")
    out = SR.run_step(m, st, Ctx(), worker, external=ext, fuse=Fuse("adim:test"))
    check(out.stopped == "" and out.calls == k and ran == list(range(k)), f"tur sınırı yok: {out.stopped} {out.calls}")

    seen_msgs = []

    def looper(messages, tools):
        seen_msgs.append(messages[-1]["content"] if messages[-1]["role"] == "tool" else "")
        return {"content": "", "tool_calls": [call("dis_arac", i=7)]}
    ran.clear()
    out = SR.run_step(m, st, Ctx(), looper, external=ext, fuse=Fuse("adim:test2"))
    check(out.stopped == "sigorta" and out.sigorta == "dur" and ran == [7, 7], f"döngü: {out.stopped} {ran}")
    check(any("[SİGORTA]" in x and "yöntemi değiştir" in x for x in seen_msgs), "ikinci aynı sonuçta yöntem notu")


def yield_slot_and_k17():
    """T4b: the K17 wait has no timer and runs inside the scheduler's yield_slot(mid); it ends when Eray leaves."""
    import inspect
    from contextlib import contextmanager
    from types import SimpleNamespace
    from unittest.mock import patch

    from core.loop_fuse import Fuse
    from core.task_engine import engine as TE

    class Sched:
        def __init__(self):
            self.log = []

        @contextmanager
        def yield_slot(self, mid):
            self.log.append(("ver", mid))
            try:
                yield
            finally:
                self.log.append(("al", mid))

    eng, _seen, _notes = engine([plan([step("a", [])], [])], lambda *_: done())
    eng.scheduler = Sched()
    m = eng.store.create("k17")
    ctx = TE.MissionContext(eng, m)
    ctx.fuse = Fuse("gorev:k17")
    m.phase = "yürütülüyor"
    polls = {"n": 0}

    def bekler(_y, _f):
        polls["n"] += 1
        return polls["n"] < 4   # Eray leaves after a few presence reads; no deadline ends it
    fake = SimpleNamespace(gorsel_bekliyor="Eray burada; görsel adım bekliyor", k17_bekler=bekler)
    with patch.object(TE, "_beyin_eslemesi", lambda: fake), patch.object(TE, "_GORSEL_YOKLAMA_SN", 0.01):
        sonuc = eng._gorsel_bekle(ctx)
    check(sonuc == "devam" and eng.scheduler.log == [("ver", m.id), ("al", m.id)], f"{sonuc} {eng.scheduler.log}")
    check(m.phase == "yürütülüyor" and ctx.fuse.state()["mark"] >= 1, "bekleyiş bitti, Eray'ın gidişi ilerleme")
    check(list(inspect.signature(TE.Engine._gorsel_bekle).parameters) == ["self", "ctx"], "K17 bekleyişinde süre yok")
    ctx.cancel_event.set()
    polls["n"] = -1000
    with patch.object(TE, "_beyin_eslemesi", lambda: fake), patch.object(TE, "_GORSEL_YOKLAMA_SN", 0.01):
        check(eng._gorsel_bekle(ctx) == "iptal", "iptal bekleyişi keser")
    check(eng.scheduler.log[-2:] == [("ver", m.id), ("al", m.id)], "iptalde de yuva geri alınır")
    # pause waits yield the slot too
    ctx2 = TE.MissionContext(eng, eng.store.create("bekle"))
    ctx2.mission.phase = "yürütülüyor"
    ctx2.pause_event.set()
    import threading

    threading.Timer(0.3, ctx2.pause_event.clear).start()
    check(eng._wait_pause(ctx2) and eng.scheduler.log[-2:] == [("ver", ctx2.mission.id), ("al", ctx2.mission.id)],
          f"duraklatma yuvayı bırakır: {eng.scheduler.log}")


def caps_gone_and_contract():
    """T4b: X8 engine caps are gone from the source; Engine takes the frozen T4b kwargs."""
    import inspect

    from core import config, loop_fuse
    from core.task_engine import contracts
    from core.task_engine import engine as TE

    src = "".join(Path(ROOT, "core", "task_engine", f).read_text(encoding="utf-8")
                  for f in ("engine.py", "planner.py", "step_runner.py", "mission.py"))
    for banned in ("MAX_REPLANS", "MAX_STEP_ATTEMPTS", "MAX_STEPS", "MAX_METHODS", "MAX_ROUNDS", "MAX_CALLS",
                   "max_minutes", "deadline", "monotonic() >"):
        check(banned not in src, f"kaldırıldı: {banned}")
    params = inspect.signature(TE.Engine.__init__).parameters
    check("max_minutes" not in params and {"fuse_root", "progress_judge"} <= set(params), str(list(params)))
    check(contracts.ENGINE_KWARGS["fuse_root"][0] == "T4b" and contracts.ENGINE_KWARGS["progress_judge"][0] == "T4b",
          "sözleşme sahibi")
    check("task_engine.max_minutes" not in config.SETTINGS, "config: task_engine.max_minutes yok")
    e = TE.Engine(env_text="-")
    check(e.fuse_root is loop_fuse.ROOT and e.progress_judge is None, "varsayılan: ROOT + mission_critic yargıcı")


def default_judge_parses():
    """T4b: the default judge runs on the `mission_critic` role and only reads the JSON field (ADR-043); errors →
    sürdür (fail open; the fuse still stops real loops)."""
    from types import SimpleNamespace as NS
    from unittest.mock import patch

    from core import llm_gateway
    from core import model_policy as mp
    from core.task_engine import engine as TE
    from core.task_engine.mission import Mission

    calls = []

    def fake_create(purpose, **kw):
        calls.append(purpose)
        return NS(choices=[NS(message=NS(content='{"karar": "vazgec", "neden": "aynı engel"}'))])
    m = Mission(id="M9", goal="iş")
    with patch.object(llm_gateway, "create", fake_create):
        check(TE.judge_llm(m, "adım", "x yok") == ("vazgec", "aynı engel") and calls == ["mission_critic"], str(calls))
        check(TE.judge_progress(m) == "vazgec", "sözleşme biçimi")

    def broken(purpose, **kw):
        raise RuntimeError("ağ yok")
    with patch.object(llm_gateway, "create", broken):
        check(TE.judge_llm(m) == ("surdur", ""), "hata → sürdür")
    msgs = TE.judge_messages(m, "adım 1", "x.txt yok")
    check(msgs[0]["role"] == "system" and "x.txt yok" in msgs[1]["content"], "yargıç görünümü")
    # 6i: difficulty is stated by the planner; a `hard` mission's `*_deep` purposes think deeper (the model is the setting's)
    check(mp.anthropic_profile("mission_critic_deep")["effort"] == "high"
          and mp.anthropic_profile("mission_planner_deep")["effort"] == "high"
          and mp.anthropic_profile("mission_planner")["thinking"]["type"] == "adaptive", "rol profilleri")
    raw = json.loads(mp.CONFIG_PATH.read_text(encoding="utf-8"))
    roles = {"mission_critic", "mission_critic_deep", "mission_planner_deep", "mission_recover"}
    check(roles <= set(raw["anthropic_profiles"]) and all(mp.chain_for(r) for r in roles), "agents.json girdileri")


def mission_cost_scope():
    """T4b: a mission's LLM cost lands in its own `maliyet` ledger (thread-scoped, visibility only)."""
    import threading

    from core import metrics
    from core.task_engine.mission import Mission

    eng, _s, _n = engine([plan([step("a", [])], [])], lambda *_: done())
    m = Mission(id="M7", goal="g")
    other = []
    with metrics.cost_scope(eng._maliyet_kaydi(m)):
        metrics.record_cost("claude-opus-5-5", 0.5)
        t = threading.Thread(target=lambda: metrics.record_cost("x", 9.0) or other.append(1))
        t.start()
        t.join()
        metrics.record_cost("claude-opus-5-5", 0.25)
    metrics.record_cost("claude-opus-5-5", 1.0)
    check(m.maliyet == {"toplam_usd": 0.75, "model": {"claude-opus-5-5": 0.75}} and other, str(m.maliyet))


def cancel_kills_children():
    from core.task_engine.proc import alive

    holder = {}
    p = plan([step("Uzun iş", [{"kind": "file_exists", "params": {"path": "bitti.txt"}}])],
             [{"kind": "file_exists", "params": {"path": "bitti.txt"}}])

    def script(a, r):
        if r == 0:
            return {"content": "", "tool_calls": [
                call("proje_yaz", path="uzun.py", content="import time\ntime.sleep(60)\n"),
                call("proje_calistir", file="uzun.py", detached=True, check_secs=0.5)]}
        return {"content": "", "tool_calls": [call("proje_listele")]}

    def hook(title, attempt, rnd):
        if rnd == 1:
            holder["eng"].cancel(holder["mid"])

    w = Worker({"Uzun iş": script}, hook=hook)
    eng, _seen, notes = engine([p], w, approver=lambda q, m: True)
    holder["eng"] = eng
    m = eng.start("uzun iş", background=False)
    holder["mid"] = m.id
    m = eng.run(m.id)
    t_end = time.monotonic() + 10.0  # engineering bound: poll until the started processes are gone
    while time.monotonic() < t_end and m.processes and any(alive(pid) for pid in m.processes):
        time.sleep(0.05)
    check(m.phase == "vazgeçildi" and notes[-1]["kind"] == "cancelled", f"iptal: {m.phase}")
    check(m.processes and not any(alive(pid) for pid in m.processes), "iptalde başlatılan süreçler öldü")


def note_midway():
    p1 = plan([step("Tahta", [{"kind": "file_exists", "params": {"path": "tahta.py"}}]),
               step("Taşlar", [{"kind": "file_exists", "params": {"path": "taslar.py"}}])],
              [{"kind": "py_compiles", "params": {}}])
    p2 = plan([step("Harfler", [{"kind": "file_contains", "params": {"path": "tahta.py", "text": "abcdefgh"}}])],
              [{"kind": "py_compiles", "params": {}}])
    holder = {}

    def hook(title, attempt, rnd):
        if title == "Tahta" and rnd == 1:
            holder["eng"].add_note(holder["mid"], "tahta kenarında harfler olsun")

    w = Worker({
        "Tahta": lambda a, r: {"content": "", "tool_calls": [call("proje_yaz", path="tahta.py", content="T = 8\n")]}
        if r == 0 else done(),
        "Harfler": lambda a, r: {"content": "", "tool_calls": [call("proje_yaz", path="tahta.py",
                                                                     content="T = 8\nH = 'abcdefgh'\n")]}
        if r == 0 else done(),
    }, hook=hook)
    eng, seen, _notes = engine([p1, p2], w, approver=lambda q, m: True)
    holder["eng"] = eng
    m = eng.start("satranç", background=False)
    holder["mid"] = m.id
    m = eng.run(m.id)
    check(m.phase == "tamamlandı", f"notla tamamlandı: {m.phase} {m.failure_reason}")
    check("tahta kenarında harfler" in seen[1][-1]["content"], "not adım sınırında plana katıldı")
    check([s.title for s in m.steps] == ["Tahta", "Harfler"] and m.replans == 0,
          "biten adım korundu, not yeniden plan hakkı yemedi")
    check(not m.pending_notes(), "not uygulandı")


def late_note_after_plan_snapshot():
    p1 = plan([step("İlk", [{"kind": "file_exists", "params": {"path": "ilk.txt"}}])],
              [{"kind": "file_exists", "params": {"path": "ilk.txt"}}])
    p2 = plan([step("Yeni", [{"kind": "file_exists", "params": {"path": "yeni.txt"}}])],
              [{"kind": "file_exists", "params": {"path": "yeni.txt"}}])
    w = Worker({
        "Yeni": lambda a, r: {"content": "", "tool_calls": [call("proje_yaz", path="yeni.txt", content="x")]}
        if r == 0 else done(),
    })
    eng, seen, _notes = engine([p1, p2], w, approver=lambda q, m: True)
    entered, release = threading.Event(), threading.Event()
    orig = eng.planner_llm
    calls = {"n": 0}
    mid_box = {}
    at_second = {}

    def planner_llm(messages):
        calls["n"] += 1
        if calls["n"] == 1:
            entered.set()
            assert release.wait(5), "ilk planlama serbest bırakılmadı"
        elif calls["n"] == 2:
            cur = eng.get(mid_box["id"])
            at_second["pending"] = cur.pending_notes()
            at_second["applied"] = [n.get("applied") for n in cur.inbox]
        return orig(messages)

    eng.planner_llm = planner_llm
    m0 = eng.start("uzun plan", background=False)
    mid_box["id"] = m0.id
    first_note = "ilk not: tahta kenarına harfler yaz"
    late_note = "sonradan gelen not: saat yönünde oyna"
    check(eng.add_note(m0.id, first_note), "ilk not kuyruğa eklendi")

    def add_late():
        if entered.wait(5):
            eng.add_note(mid_box["id"], late_note)
            release.set()

    t = threading.Thread(target=add_late)
    t.start()
    m = eng.run(m0.id)
    t.join(10)
    check(not t.is_alive(), "geç not ekleyen iş parçacığı bitti")
    check(m.phase == "tamamlandı", f"geç notla tamamlandı: {m.phase} {m.failure_reason}")
    check(len(seen) >= 2, f"ikinci planlama yapıldı: {len(seen)}")
    check(first_note in seen[0][-1]["content"] and late_note not in seen[0][-1]["content"],
          "ilk plan yalnız yakalanan notu gördü")
    check(late_note in seen[1][-1]["content"], "geç not adım sınırındaki yeniden plana katıldı")
    check(at_second.get("pending") == [first_note, late_note] and at_second.get("applied") == [False, False],
          f"kabul edilmemiş plan hiçbir notu uygulanmış saymaz: {at_second}")
    check(not m.pending_notes(), "notların ikisi de uygulandı")


def note_during_final_verify():
    """Not, ilk adım doğrulandıktan SONRA ilk final doğrulama sürerken verify.run_all içinden eklenir: doğrulanmış adım
    korunur, ikinci plan yeni zorunlu adımı ekler; iki ayrı dosya da tam beklenen metinle kalır."""
    from core.task_engine import verify as te_verify

    ilk_metin = "İLK ÇIKTI: 741\nikinci satır\n"
    yeni_metin = "YENİ ÇIKTI: 852\n"
    not_metni = "ek istek: yeni.txt dosyasına YENİ ÇIKTI: 852 yaz"
    p1 = plan([step("İlk", [{"kind": "file_contains", "params": {"path": "ilk.txt", "text": ilk_metin}}])],
              [{"kind": "file_contains", "params": {"path": "ilk.txt", "text": ilk_metin}}])
    p2 = plan([step("Yeni", [{"kind": "file_exists", "params": {"path": "yeni.txt"}},
                             {"kind": "file_contains", "params": {"path": "yeni.txt", "text": yeni_metin}}])],
              [{"kind": "file_contains", "params": {"path": "ilk.txt", "text": ilk_metin}},
               {"kind": "file_contains", "params": {"path": "yeni.txt", "text": yeni_metin}}])
    writes = {"İlk": 0, "Yeni": 0}

    def ilk_worker(_attempt, rnd):
        if rnd == 0:
            writes["İlk"] += 1
            return {"content": "", "tool_calls": [call("proje_yaz", path="ilk.txt", content=ilk_metin)]}
        return done("ilk yazıldı")

    def yeni_worker(_attempt, rnd):
        if rnd == 0:
            writes["Yeni"] += 1
            return {"content": "", "tool_calls": [call("proje_yaz", path="yeni.txt", content=yeni_metin)]}
        return done("yeni yazıldı")

    w = Worker({"İlk": ilk_worker, "Yeni": yeni_worker})
    eng, seen, _notes = engine([p1, p2], w, approver=lambda q, m: True)
    marker = {"eng": eng, "mid": ""}
    state = {"final_calls": 0, "injections": 0, "added": None, "inject_points": [], "events": []}
    orig_run_all = te_verify.run_all

    def wrapped_run_all(checks, ws, ctx=None):
        cur = marker["eng"].get(marker["mid"]) if marker["mid"] else None
        is_final = cur is not None and checks is cur.success_criteria
        ev = {
            "final": bool(is_final),
            "phase": cur.phase if cur is not None else None,
            "statuses": [s.status for s in cur.steps] if cur is not None else [],
            "pending": cur.pending_notes() if cur is not None else [],
            "inbox": [(n.get("text"), bool(n.get("applied"))) for n in cur.inbox] if cur is not None else [],
        }
        if is_final:
            state["final_calls"] += 1
            if state["injections"] == 0:
                state["inject_points"].append({"phase": ev["phase"], "statuses": list(ev["statuses"]),
                                               "pending": list(ev["pending"]), "inbox": list(ev["inbox"])})
                state["added"] = marker["eng"].add_note(marker["mid"], not_metni)
                state["injections"] += 1
                ev["injected"] = state["added"]
        res = orig_run_all(checks, ws, ctx)
        ev["ok"] = [bool(r[1]) for r in res]
        state["events"].append(ev)
        return res

    m0 = eng.start("notlu iki dosya", background=False)
    marker["mid"] = m0.id
    te_verify.run_all = wrapped_run_all
    try:
        m = eng.run(m0.id)
    finally:
        te_verify.run_all = orig_run_all

    check(m.phase == "tamamlandı" and not m.failure_reason,
          f"not final doğrulamada eklendi ve görev tamamlandı: {m.phase} {m.failure_reason}")
    check(state["injections"] == 1 and state["added"] is True,
          f"not yalnız bir kez, verify.run_all içinden eklendi: {state['injections']} {state['added']}")
    check(state["final_calls"] == 2, f"iki final doğrulama yapıldı: {state['final_calls']}")
    inj = state["inject_points"][0] if state["inject_points"] else {}
    check(inj.get("phase") == "doğrulanıyor" and inj.get("statuses") == ["doğrulandı"]
          and inj.get("pending") == [] and inj.get("inbox") == [],
          f"not ancak ilk adım doğrulandıktan sonra, ilk final doğrulama sürerken eklendi: {inj}")
    first_event = state["events"][0] if state["events"] else {}
    check(first_event.get("final") is False and first_event.get("statuses") == ["çalışıyor"]
          and first_event.get("inbox") == [] and "injected" not in first_event,
          f"not adım doğrulaması sırasında eklenmedi: {first_event}")

    check([s.title for s in m.steps] == ["İlk", "Yeni"], f"doğrulanmış adım korundu: {[s.title for s in m.steps]}")
    check([s.status for s in m.steps] == ["doğrulandı", "doğrulandı"],
          f"iki adım da doğrulandı: {[s.status for s in m.steps]}")
    check(len(m.steps[0].attempts) == 1 and m.steps[0].attempts[0].get("ok") is True,
          f"ilk adım yeniden çalıştırılmadı: {m.steps[0].attempts}")
    check(writes == {"İlk": 1, "Yeni": 1}, f"yazma yönlendirmeleri birer kez: {writes} ({w.calls})")
    check(m.replans == 0, f"not yolu başarısız replan sayacına yazılmadı: {m.replans}")

    finals = [e for e in state["events"] if e["final"]]
    last_final = finals[-1] if finals else {}
    check(len(finals) == 2 and last_final.get("phase") == "doğrulanıyor"
          and last_final.get("statuses") == ["doğrulandı", "doğrulandı"]
          and last_final.get("pending") == [] and last_final.get("inbox") == [(not_metni, True)],
          f"görev ancak yeni adım doğrulandıktan sonra tamamlandı: {last_final}")

    check(not m.pending_notes(), f"bekleyen not kalmadı: {m.pending_notes()}")
    check(len(m.inbox) == 1 and m.inbox[0].get("text") == not_metni and m.inbox[0].get("applied") is True,
          f"not uygulandı olarak işaretlendi: {m.inbox}")
    check(len(seen) == 2, f"planlayıcı iki kez çağrıldı: {len(seen)}")
    check(not_metni in seen[1][-1]["content"] and "ERAY'IN EK İSTEKLERİ" in seen[1][-1]["content"],
          f"ikinci plan notu içeriyor: {seen[1][-1]['content'][-400:]}")
    check(not_metni not in seen[0][-1]["content"], "ilk plan notu içermiyor")
    check([c.params.get("path") for c in m.success_criteria] == ["ilk.txt", "yeni.txt"],
          f"son ölçütler iki artifact'ı kapsıyor: {m.success_criteria}")

    ws = Path(m.workspace)
    ilk_yol, yeni_yol = ws / "ilk.txt", ws / "yeni.txt"
    ilk_okunan = ilk_yol.read_text(encoding="utf-8")
    yeni_okunan = yeni_yol.read_text(encoding="utf-8")
    check(ilk_okunan == ilk_metin, f"ilk.txt tam beklenen metin: {ilk_okunan!r}")
    check(yeni_okunan == yeni_metin, f"yeni.txt tam beklenen metin: {yeni_okunan!r}")
    check(ilk_yol.resolve() != yeni_yol.resolve(), "iki artifact ayrı dosyalar")


def away_then_approve():
    answers = [None, None, True]
    p = plan([step("Çalıştır", [{"kind": "cmd_exit0", "params": {"cmd": ["python", "a.py"]}}])],
             [{"kind": "file_exists", "params": {"path": "a.py"}}])
    w = Worker({"Çalıştır": lambda a, r: {"content": "", "tool_calls": [call("proje_yaz", path="a.py", content="print(1)\n")]}
                if r == 0 else done()})
    eng, _seen, notes = engine([p], w, approver=lambda q, m: answers.pop(0))
    m = eng.run(eng.start("bir şey çalıştır", background=False).id)
    check(m.phase == "tamamlandı", f"Eray dönünce onayla devam: {m.phase} {m.failure_reason}")
    check(any(h["phase"] == "onay_bekliyor" for h in m.history), "cevap yokken görev bekledi (ret sayılmadı)")
    check(any(n["kind"] == "need_input" and n["urgent"] for n in notes), "girdi gereksinimi acil bildirildi")


def no_channel_denies():
    p = plan([step("Çalıştır", [{"kind": "cmd_exit0", "params": {"cmd": ["python", "a.py"]}}])],
             [{"kind": "file_exists", "params": {"path": "a.py"}}])
    w = Worker({"Çalıştır": lambda a, r: {"content": "", "tool_calls": [call("proje_yaz", path="a.py", content="print(1)\n")]}
                if r == 0 else done()})
    eng, _seen, _notes = engine([p], w, approver=None)
    m = eng.run(eng.start("çalıştır", background=False).id)
    check(m.phase == "başarısız" and "onay" in m.failure_reason, f"onay kanalı yoksa kod çalışmaz: {m.failure_reason}")
    check(m.granted("calistir", "*") is False, "ret görev boyunca hatırlanır")


def blocking_question():
    p1 = plan([step("Yaz", [{"kind": "file_exists", "params": {"path": "a.txt"}}])],
              [{"kind": "file_exists", "params": {"path": "a.txt"}}], questions=["Hangi renk başlasın?"])
    p2 = plan([step("Yaz", [{"kind": "file_exists", "params": {"path": "a.txt"}}])],
              [{"kind": "file_exists", "params": {"path": "a.txt"}}])
    w = Worker({"Yaz": lambda a, r: {"content": "", "tool_calls": [call("proje_yaz", path="a.txt", content="beyaz")]}
                if r == 0 else done()})
    asked = []
    eng, seen, notes = engine([p1, p2], w, approver=lambda q, m: True, asker=lambda q, m: asked.append(q) or "beyaz")
    m = eng.run(eng.start("satranç", background=False).id)
    check(asked == ["Hangi renk başlasın?"] and m.phase == "tamamlandı", f"soru soruldu ve devam: {m.phase}")
    check("Eray'ın cevabı" in seen[1][-1]["content"] and "beyaz" in seen[1][-1]["content"], "cevap plana girdi")
    eng2, _s, _n = engine([p1], w, approver=lambda q, m: True, asker=lambda q, m: None)
    m2 = eng2.run(eng2.start("satranç", background=False).id)
    check(m2.phase == "başarısız" and "netleştirme" in m2.failure_reason, "cevapsız engelleyici soruda tahmin yok")


def background_cancel_early():
    p = plan([step("Yaz", [{"kind": "file_exists", "params": {"path": "a.txt"}}])],
             [{"kind": "file_exists", "params": {"path": "a.txt"}}])
    w = Worker({"Yaz": lambda a, r: {"content": "", "tool_calls": [call("proje_yaz", path="a.txt", content="x")]}
                if r == 0 else done()})
    eng, _s, _n = engine([p], w, approver=lambda q, m: True)
    m = eng.start("arka plan", background=True)
    check(eng.cancel(m.id), "iş parçacığı başlar başlamaz gelen 'dur' kaybolmaz")
    eng.join(m.id, 30)
    check(eng.get(m.id).phase == "vazgeçildi", f"arka plan görevi durdu: {eng.get(m.id).phase}")


def cancel_during_question():
    p = plan([step("Yaz", [{"kind": "file_exists", "params": {"path": "a.txt"}}])],
             [{"kind": "file_exists", "params": {"path": "a.txt"}}], questions=["Hangi renk başlasın?"])
    w = Worker({"Yaz": lambda a, r: {"content": "", "tool_calls": [call("proje_yaz", path="a.txt", content="beyaz")]}
                if r == 0 else done()})
    entered, release = threading.Event(), threading.Event()

    def asker(q, m):
        entered.set()
        assert release.wait(5), "asker serbest bırakılmadı"
        return None

    eng, _seen, notes = engine([p], w, approver=lambda q, m: True, asker=asker)
    m0 = eng.start("sorulu iş", background=False)
    result = {}

    def run_it():
        result["m"] = eng.run(m0.id)

    t = threading.Thread(target=run_it)
    t.start()
    check(entered.wait(5), "görev askere sordu")
    check(eng.cancel(m0.id, "Eray vazgeçti"), "asker beklerken iptal edildi")
    release.set()
    t.join(10)
    check(not t.is_alive(), "görev iş parçacığı bitti")
    m = eng.get(m0.id) or result["m"]
    check(m.phase == "vazgeçildi", f"iptal asker cevabı yokken de vazgeçildi: {m.phase} {m.failure_reason}")
    check(notes and notes[-1]["kind"] == "cancelled", f"cancelled bildirimi gönderildi: {notes}")
    check(not w.calls, f"işçi hiç çağrılmadı: {w.calls}")


def voice_policy():
    from core.task_engine.mission import Mission
    from core.task_engine.voice import VoicePolicy

    # Kilometre taşı bir olaydır: iki cümle arasında sabit en az ara yok (tests/consumers_urges_test.gorev_sesi).
    v = VoicePolicy()
    m = Mission(id="M9", goal="x")
    check(v.milestone(m, "plan", "a") is not None, "plan her zaman")
    check(v.milestone(m, "progress", "b") is not None, "ilerleme olaydır, sabit ara yok")
    check(v.milestone(m, "need_input", "c")["urgent"], "girdi gereksinimi beklemez")
    check(v.milestone(m, "visible", "d") is not None and v.milestone(m, "visible", "e") is None,
          "görünür sonuç bir kez")
    check(v.milestone(m, "done", "f")["final"], "bitiş her zaman")


def main():
    happy_path()
    impossible()
    fuse_survives_restart()
    fruitless_judge()
    long_plan()
    many_rounds_step()
    yield_slot_and_k17()
    caps_gone_and_contract()
    default_judge_parses()
    mission_cost_scope()
    cancel_kills_children()
    note_midway()
    late_note_after_plan_snapshot()
    note_during_final_verify()
    away_then_approve()
    no_channel_denies()
    blocking_question()
    background_cancel_early()
    cancel_during_question()
    voice_policy()
    print(f"GOREV MOTORU S4 TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
