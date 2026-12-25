"""12-16 long jobs: Lucy carries a long GUI job through a crash to the end, and a model outage waits instead of failing.

- E2E: a 6-step fake window job (each step's hands add one part to a fake "Blender" window; each step is checked by the
  `ekranda` screen judge on that window's tree) is started in a CHILD process through the real brain tool dispatch chain
  (`ToolExecutorMixin._dispatch_tool("start_background_task", ...)` -> `core.arac` registry -> `_dispatch_legacy` ->
  `hooks.start`) and runs through the real hooks/engine/step loop. The child is hard-killed (TerminateProcess, like a
  crash) while step 4's hands are mid-way. A fresh process (this one) starts as "right after a crash" (quiet start): no
  review at the greeting, then the stable-process review resumes the job; step 4 is judged on the screen (not done) and
  re-run, steps 1-3 are never re-run, the job finishes verified.
- A transient model outage (network, then credit) parks the worker's call and retries it; the job finishes. Eray is
  reached once for the credit block: away -> absence record + his phone (in her words, fake), the record shows the wait.
- Units: outage classification, the scope's stop, executor long mode, `liveness.busy_here`, the screen judge (tree first,
  her eyes on the picture only when the tree cannot tell), the desk's `blocked` route, the GUI step routing (no outer gate).
Fakes only: temp store / ledger / workspace, scripted planner / worker / hands / judge model, no network, no Lucy start.
"""
import json
import os
import re
import subprocess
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
os.environ["JARVIS_TASK_ENGINE_ENABLED"] = "1"

PASS = 0
STEPS = 6
CUT_AT = 4


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def _wait(cond, sec=20.0):
    end = time.monotonic() + sec
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.05)
    return cond()


# ---------------------------------------------------------------- the fake window job (shared by child and parent)
def _plan_json() -> str:
    steps = [{"title": f"Parça {k}", "intent": f"Model penceresine parça {k} ekle", "tool_hints": ["ekranda_yap"],
              "checks": [{"kind": "ekranda", "params": {"durum": f"parça {k} sahnede", "pencere": "Model"}}]}
             for k in range(1, STEPS + 1)]
    hepsi = " ".join(f"parça {k}" for k in range(1, STEPS + 1))
    return json.dumps({"difficulty": "hard", "understanding": "Blender'da model", "assumptions": [],
                       "blocking_questions": [], "methods": [{"name": "ekranda", "pro": "-", "con": "-"}],
                       "chosen": {"name": "ekranda", "why": "pencere işi"},
                       "success_criteria": [{"kind": "ekranda", "params": {"durum": hepsi + " sahnede", "pencere": "Model"}}],
                       "steps": steps}, ensure_ascii=False)


def _worker(seen: list | None = None):
    def worker(messages, tools):
        user = messages[1]["content"]
        k = int(re.search(r"ŞU ANKİ ADIM \((\d+)\)", user).group(1))
        if seen is not None:
            seen.append((k, any(((d.get("function") or {}).get("name") == "ekranda_yap") for d in tools)))
        if not any(m["role"] == "assistant" for m in messages):
            return {"content": "", "tool_calls": [{"id": f"c{k}-{time.monotonic_ns()}", "name": "ekranda_yap",
                                                   "arguments": {"gorev": f"parça {k} ekle", "pencere": "Model"}}]}
        return {"content": f"parça {k} eklendi", "tool_calls": []}
    return worker


def _parts(screen: Path) -> list:
    try:
        return json.loads(screen.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def _hands(screen: Path, marker: Path, calls: list, die_at: int = 0):
    def hands(ctx, args, fuse):
        k = int(re.search(r"parça (\d+)", args["gorev"]).group(1))
        calls.append(k)
        marker.write_text(str(k), encoding="utf-8")
        if k == die_at:
            time.sleep(300)   # the parent kills this process here: step k's hands are mid-way, nothing added yet
        parts = _parts(screen)
        if k not in parts:
            parts.append(k)
            screen.write_text(json.dumps(parts), encoding="utf-8")
        return f"[ekranda_yap] parça {k} sahneye eklendi"
    return hands


def _judge_model(screen: Path):
    """Stands in for the judge model: reads the request the screen judge built (durum + tree) and answers its JSON."""
    def create(purpose, **kw):
        user = kw["messages"][1]["content"]
        text = user if isinstance(user, str) else user[0]["text"]
        durum = text.split("ADIMIN VAAT ETTİĞİ DURUM:", 1)[1].split("\n", 1)[0]
        tree = text.split("ÖĞE AĞACI:", 1)[1]
        want = re.findall(r"parça \d+", durum)
        ok = all(w in tree for w in want)
        body = json.dumps({"karar": "evet" if ok else "hayir", "neden": "ağaçta görünüyor" if ok else "eksik parça"})
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=body))])
    return create


def _reader(screen: Path):
    def read(pencere):
        if "model" not in pencere.casefold():
            return "", "", None
        rows = "\n".join(f'- [{i}] TreeItem "parça {k}"' for i, k in enumerate(_parts(screen), 1))
        return "Model — Blender", f"Sahne:\n{rows}", None
    return read


from core.brain_exec import ToolExecutorMixin   # noqa: E402 - project root/env flags are set above


class _Jarvis(ToolExecutorMixin):
    def __init__(self):
        self.tool_definitions = [{"type": "function", "function": {"name": n, "parameters": {}}}
                                 for n in ("web_search", "start_background_task", "run_powershell")]
        self._agent_task_id = ""
        self._turn_plan = None
        self._turn_cancel = None

    def _execute_tool(self, *a, **k):
        raise AssertionError("a mission reached the live turn's gated _execute_tool")


def _start_via_dispatch(jarvis, goal: str, title: str = "") -> tuple[str, str]:
    """Start a mission through the real brain tool path and return its tool result and mission id."""
    out = jarvis._dispatch_tool("start_background_task", {"task_prompt": goal, "title": title})
    if not str(out).startswith("Arka plan görevi başlatıldı -> ID: "):
        raise AssertionError(f"the engine did not start the mission through dispatch: {out!r}")
    match = re.search(r"ID: (\S+)", str(out))
    if not match:
        raise AssertionError(f"start response carries no mission id: {out!r}")
    return out, match.group(1)


def _paths(d: Path) -> dict:
    return {"store": d / "store", "ws": d / "ws", "ledger": d / "ledger.json", "screen": d / "screen.json",
            "marker": d / "elde.txt", "mid": d / "mid.txt"}


# ---------------------------------------------------------------- child process (phase 1: runs until killed)
def _child(base: str) -> None:
    from core.arac import kayit
    from core.loop_fuse import Fuse
    from core.mind import commitments, pending
    from core.task_engine import hooks, model_wait, screen_judge
    from core.task_engine.mission import MissionStore

    p = _paths(Path(base))
    pending.reset_for_tests()
    commitments.reset_for_tests(str(p["ledger"]))
    screen_judge.read = _reader(p["screen"])
    model_wait.create = _judge_model(p["screen"])
    calls: list = []
    arac = kayit.get("start_background_task")
    if (arac is None or not (arac.kanallar & kayit.BEYIN_KANALLARI)
            or kayit.modul("start_background_task") != "gorev"):
        raise AssertionError("start_background_task is not the real core/arac brain tool")
    jarvis = _Jarvis()
    hooks.build(jarvis, store=MissionStore(str(p["store"])), planner_llm=lambda msgs: _plan_json(),
                worker=_worker(), hands=_hands(p["screen"], p["marker"], calls, die_at=CUT_AT),
                ws_base=str(p["ws"]), env_text="- Windows", progress_judge=lambda m: "surdur", fuse_root=Fuse("test"))
    _out, mid = _start_via_dispatch(jarvis, "Blender'da modeli bitir, ben gelene kadar", "Blender modeli")
    p["mid"].write_text(mid, encoding="utf-8")
    time.sleep(600)   # killed long before this


# ---------------------------------------------------------------- tests
def long_gui_job_via_real_dispatch_survives_crash():
    """A long GUI job started in the child through the real brain dispatch -> registry -> hooks chain survives a crash."""
    from core.loop_fuse import Fuse
    from core.mind import commitments, pending
    from core.task_engine import hooks, model_wait, screen_judge
    from core.task_engine.mission import MissionStore
    from tools import launch_guard

    base = Path(tempfile.mkdtemp(prefix="long_job_"))
    p = _paths(base)
    p["screen"].write_text("[]", encoding="utf-8")
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    child = subprocess.Popen([sys.executable, __file__, "--child", str(base)], cwd=str(ROOT), env=env,
                             stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    try:
        reached = _wait(lambda: p["marker"].exists() and p["marker"].read_text(encoding="utf-8") == str(CUT_AT), 90)
        if not reached:
            child.kill()
            err = child.stderr.read().decode("utf-8", "replace")[-1500:] if child.stderr else ""
            raise AssertionError(f"child never reached step {CUT_AT}: {err}")
        mid = p["mid"].read_text(encoding="utf-8").strip()
        rec = MissionStore(str(p["store"])).load(mid)
        check(rec is not None and rec.steps[CUT_AT - 1].inflight is not None and rec.cursor == CUT_AT - 1,
              f"before the crash: step {CUT_AT} is in flight on disk")
        check(_parts(p["screen"]) == [1, 2, 3], f"steps 1-3 were done before the crash: {_parts(p['screen'])}")
    finally:
        child.kill()   # TerminateProcess: no cleanup runs, like a crash
        child.wait(30)
    if child.stderr:
        child.stderr.close()

    # ---- a fresh Lucy process, started right after a crash (quiet start)
    hooks.reset_for_tests()
    pending.reset_for_tests()
    commitments.reset_for_tests(str(p["ledger"]))
    commitments._LOADED["v"] = False   # read the dead process's ledger from disk, like a real start
    calls: list = []
    planned: list = []
    reviewed: list = []

    def review(items):
        reviewed.append([it["id"] for it in items])
        return {"kararlar": [{"id": mid, "karar": "surdur", "neden": "Eray'ın uzun işi, kaldığı yerden"}],
                "soz": "Blender modeline kaldığım yerden devam ediyorum."}

    with patch.object(screen_judge, "read", _reader(p["screen"])), \
            patch.object(model_wait, "create", _judge_model(p["screen"])), \
            patch.object(hooks, "_stable_sec", lambda: 0.3):
        hooks.build(_Jarvis(), store=MissionStore(str(p["store"])),
                    planner_llm=lambda msgs: planned.append(1) or _plan_json(), worker=_worker(),
                    hands=_hands(p["screen"], p["marker"], calls), ws_base=str(p["ws"]), env_text="- Windows",
                    progress_judge=lambda m: "surdur", fuse_root=Fuse("test"))
        store = MissionStore(str(p["store"]))
        check(store.load(mid).phase == "yarıda_kaldı", "recover: the crashed job is cut (no model call)")
        launch_guard._QUIET[0] = True
        try:
            th = hooks.after_greeting(judge=review)
            check(th is None and reviewed == [], "right after a crash: no review call at the greeting")
            done = _wait(lambda: store.load(mid).phase == "tamamlandı", 30)
        finally:
            launch_guard._QUIET[0] = False
    m = store.load(mid)
    check(done, f"the job finished after the crash: {m.phase} {m.failure_reason}")
    check(reviewed == [[mid]], f"the stable-process review judged the cut job once: {reviewed}")
    check(calls == [CUT_AT, *range(CUT_AT + 1, STEPS + 1)], f"only the cut step and the rest ran again: {calls}")
    check(_parts(p["screen"]) == list(range(1, STEPS + 1)), f"every part exactly once: {_parts(p['screen'])}")
    check(all(len(m.steps[i].attempts) == 1 for i in range(CUT_AT - 1)), "steps 1-3 were never re-run")
    cut = m.steps[CUT_AT - 1]
    check(cut.attempts[0].get("kesildi") and cut.attempts[0]["ok"] is False and cut.attempts[-1]["ok"] is True
          and cut.status == "doğrulandı", f"the cut step was judged on the screen, re-run, verified: {cut.attempts}")
    check(not planned, "the resume kept the plan (no new planner call)")
    check(any(e["check"] == "ekranda" and e["ok"] for e in m.evidence), "success came from the screen judge")
    _wait(lambda: (commitments.mission_item(m.task_id) or {}).get("status") == "yapıldı", 10)   # on_finished runs after
    item = commitments.mission_item(m.task_id)
    check(item is not None and item["status"] == "yapıldı", f"the ledger shows the job done: {item}")


def model_outage_waits_and_reaches_eray():
    from core.loop_fuse import Fuse
    from core.mind import commitments, pending
    from core.task_engine import hooks, model_wait, screen_judge
    from core.task_engine.mission import MissionStore
    from core.task_engine.report import ResultDesk

    hooks.reset_for_tests()
    pending.reset_for_tests()
    commitments.reset_for_tests(str(Path(tempfile.mkdtemp(prefix="lj_ledger_")) / "c.json"))
    base = Path(tempfile.mkdtemp(prefix="long_job_wait_"))
    p = _paths(base)
    p["screen"].write_text("[]", encoding="utf-8")

    class APIConnectionError(Exception):
        pass

    class Billing(Exception):
        status_code = 402

    errors = [APIConnectionError("connection reset"), Billing("Insufficient Balance")]
    inner = _worker()
    lines: list = []

    def worker(messages, tools):
        if errors:
            raise errors.pop(0)
        return inner(messages, tools)

    records, phoned = [], []

    def absence(tur, ozet, kanit=None, ref="", basarili=None):
        records.append((tur, ozet))
        return f"a{len(records)}"

    desk = ResultDesk(notifier=lambda payload: None, away=lambda: True, absence_record=absence,
                      phone=lambda m, kind, text: phoned.append((kind, text)), save=lambda m: None)
    with patch.object(screen_judge, "read", _reader(p["screen"])), \
            patch.object(model_wait, "create", _judge_model(p["screen"])), \
            patch.object(model_wait, "BACKOFF_SN", (0.05,)):
        eng = hooks.build(_Jarvis(), store=MissionStore(str(p["store"])), desk=desk,
                          planner_llm=lambda msgs: _plan_json(), worker=worker,
                          hands=_hands(p["screen"], p["marker"], []), ws_base=str(p["ws"]), env_text="- Windows",
                          progress_judge=lambda m: "surdur", fuse_root=Fuse("test"))
        eng.on_progress = lambda m, line: lines.append(line)
        out = hooks.start("Modeli bitir", None)
        mid = re.search(r"ID: (\S+)", out).group(1)
        done = _wait(lambda: eng.get(mid).phase in ("tamamlandı", "başarısız", "vazgeçildi"), 30)
    m = eng.get(mid)
    check(done and m.phase == "tamamlandı", f"an outage did not end the job: {m.phase} {m.failure_reason}")
    check(not errors, "both failed calls were retried")
    check(any("model bekleniyor" in ln for ln in lines), f"the record showed the wait: {lines[:6]}")
    check(not m.model_bekleme, "the wait is cleared once the model answered")
    blocked = [r for r in records if r[0] == "olay"]
    check(len(blocked) == 1 and "kredi" in blocked[0][1], f"credit: ONE absence record for Eray: {records}")
    _wait(lambda: any(k == "done" for k, _t in phoned), 10)   # the finish milestone lands after the phase
    kinds = [k for k, _t in phoned]
    check(kinds.count("blocked") == 1 and "done" in kinds, f"his phone heard the block once and the finish: {kinds}")
    check(any(r[0] == "is_sonucu" for r in records), "the verified finish is in the absence record too")


def classify_and_scope():
    from core.budget_pause import BudgetPaused
    from core.llm_gateway import Offline, RunawayLoop
    from core.task_engine import model_wait as W

    class APITimeoutError(Exception):
        pass

    class Status(Exception):
        def __init__(self, code, text=""):
            super().__init__(text)
            self.status_code = code

    check(W.of(Offline("yok")).tur == W.AG, "offline is a network outage")
    check(W.of(APITimeoutError("t")).tur == W.ZAMAN, "a timeout waits")
    check(W.of(Status(429, "rate limit")).tur == W.YOGUN and W.of(Status(503)).tur == W.YOGUN, "429 / 5xx wait")
    check(W.of(Status(402)).eray_gerek and W.of(RuntimeError("Insufficient credits")).tur == W.KREDI,
          "no credit needs Eray")
    check(W.of(Status(401)).tur == W.ANAHTAR and W.of(RuntimeError(
        "Kullanılabilir LLM sağlayıcısı/anahtarı yok (.env anahtarlarını kontrol et)")).eray_gerek, "no key needs Eray")
    try:
        raise ValueError("bad json") from ConnectionResetError("reset")
    except ValueError as exc:
        chained = exc
    check(W.of(chained).tur == W.AG, "the chain is read (a wrapped connection error)")
    check(W.of(ValueError("x")) is None and W.of(RunawayLoop("loop")) is None
          and W.of(BudgetPaused("p", 1.0, 1.0)) is None, "ordinary errors / our own fuses are not outages")
    try:
        W.call(lambda: (_ for _ in ()).throw(Offline("yok")))
        raised = False
    except Offline:
        raised = True
    check(raised, "outside a scope nothing waits (a live turn answers now)")
    stop = threading.Event()
    seen = []
    with patch.object(W, "BACKOFF_SN", (0.01,)), \
            W.scope(stop_wait=lambda s: stop.wait(s), cancelled=stop.is_set,
                    on_down=lambda d, sn, n: (seen.append(n), stop.set() if n == 3 else None)):
        r = W.call(lambda: (_ for _ in ()).throw(Offline("yok")), stopped="durdu")
    check(r == "durdu" and seen == [1, 2, 3], f"a stop during the wait ends it with the stop value: {seen}")

    # critic 12-16: only explicit causes; no hint false positives; a moderation 403 is no outage
    try:
        try:
            raise ConnectionResetError("reset")
        except ConnectionResetError:
            raise KeyError("tool_calls")   # a bug raised while handling an outage
    except KeyError as exc:
        implicit = exc
    check(W.of(implicit) is None, "an implicit __context__ is not read (a bug is not an outage)")
    check(W.of(KeyError("billing")) is None and W.of(ValueError("authentication failed in parser")) is None,
          "a stray word is not an outage")
    check(W.of(Status(403, "content blocked by moderation")) is None
          and W.of(Status(403, "Invalid API key provided")).tur == W.ANAHTAR, "a 403 is no key only when it says so")

    # an overload of the SAME request ends after TEKRAR_SINIRI tries (the caller's honest error path)
    n = [0]

    def busy():
        n[0] += 1
        raise Status(503, "overloaded")

    stop.clear()
    with patch.object(W, "BACKOFF_SN", (0.0,)), patch.object(W, "TEKRAR_SINIRI", 4), \
            W.scope(stop_wait=lambda s: False, cancelled=lambda: False):
        try:
            W.call(busy)
            ended = False
        except Status:
            ended = True
    check(ended and n[0] == 4, f"overload is retried a bounded number of times: {n[0]}")

    # a credit wait asks the provider again (re-opens the keys closed for no balance) from YENIDEN_SOR_DENEME on
    from core import llm_gateway

    probes, left = [], [6]

    def no_credit():
        left[0] -= 1
        if left[0] > 0:
            raise Status(402, "Insufficient Balance")
        return "ok"

    with patch.object(W, "BACKOFF_SN", (0.0,)), patch.object(llm_gateway, "billing_retry", lambda: probes.append(1)), \
            W.scope(stop_wait=lambda s: False, cancelled=lambda: False):
        r = W.call(no_credit)
    check(r == "ok" and len(probes) == 5 - W.YENIDEN_SOR_DENEME + 1, f"credit re-probes from try 4: {len(probes)}")

    # the hands' retry after a long wait carries a note that the screen may have changed (once)
    sent, fails = [], [2]

    def fake_create(purpose, timeout=None, **kw):
        sent.append([dict(m) for m in kw["messages"]])
        if fails[0]:
            fails[0] -= 1
            raise Offline("yok")
        return "ok"

    msgs = [{"role": "user", "content": "iş"}]
    with patch.object(W, "BACKOFF_SN", (0.0,)), patch.object(W, "EKRAN_ESKIDI_SN", 0.0), \
            patch.object(llm_gateway, "create", fake_create), \
            W.scope(stop_wait=lambda s: False, cancelled=lambda: False):
        r = W.create_eller("eller", messages=msgs)
    notes = [m for m in msgs if "ekran değişmiş olabilir" in str(m.get("content"))]
    check(r == "ok" and len(notes) == 1 and len(sent[-1]) == 2 and len(sent[0]) == 1,
          f"one stale-screen note before the retry: {msgs}")


def llm_gateway_billing_retry():
    from core import llm_gateway as G

    s = SimpleNamespace(disabled=True, errors=3)
    with patch.dict(G._slots, {"test_prov": [s]}), patch.object(G, "billing_forget", lambda: None):
        n = G.billing_retry()
    check(n == 1 and s.disabled is False and s.errors == 0, "a key closed for no balance is opened to ask again")


def phone_only_on_the_real_lucy():
    from core.task_engine import hooks, reach
    from core.task_engine.report import ResultDesk

    m = SimpleNamespace(id="m1", goal="x", task_id="", kind="gorev", yetki=None, oncelik="normal", anlatildi=False)
    desk = ResultDesk(notifier=lambda p: None, away=lambda: True, absence_record=lambda *a, **k: "a1")
    check(desk._phone is None, "a desk built without a phone never reaches Eray's phone (tests, copies)")
    check(desk.on_milestone(m, "blocked", "kredi") == "yokluk", "the absence record still holds the report")
    from core.kanal import telegram

    with patch.dict(os.environ, {"JARVIS_DATA_ROOT": tempfile.mkdtemp(prefix="lj_iso_")}), \
            patch.object(telegram, "status", lambda: {"eslesmis": True}):
        check(reach.paired() is False and reach.telefon(m, "blocked", "x") is None,
              "an isolated copy is never paired with Eray's phone")
    seen = {}

    def fake_build(jarvis, **kw):
        seen.update(kw)
        return "eng"

    hooks.reset_for_tests()
    with patch.object(hooks, "build", fake_build):
        check(hooks.ensure(object()) == "eng" and seen.get("phone") is reach.telefon,
              "the production entry passes reach.telefon")
    hooks.reset_for_tests()


def planner_reasks_with_low_thinking():
    """12-16 live: a reasoning model that spends the whole budget thinking (empty content, finish=length) is asked the
    same request once more with little thinking; an ordinary empty reply is not re-asked."""
    from core import llm_gateway
    from core.task_engine import planner

    calls = []

    def reply(content, finish, thought):
        msg = SimpleNamespace(content=content, reasoning_content="uzun düşünce" if thought else None)
        return SimpleNamespace(model="m", choices=[SimpleNamespace(message=msg, finish_reason=finish)])

    answers = [reply("", "length", True), reply('{"plan": 1}', "stop", True)]

    def fake(purpose, **kw):
        calls.append(kw.get("reasoning_effort"))
        return answers.pop(0)

    with patch.object(llm_gateway, "create", fake):
        out = planner._default_llm([{"role": "user", "content": "x"}])
    check(out == '{"plan": 1}' and calls == [None, "low"], f"one re-ask with low thinking: {calls}")
    calls.clear()
    answers[:] = [reply("", "stop", False)]
    with patch.object(llm_gateway, "create", fake):
        out = planner._default_llm([{"role": "user", "content": "x"}])
    check(out == "" and calls == [None], "an ordinary empty reply is not re-asked here")


def hands_crash_is_a_result():
    from core.budget_pause import BudgetPaused
    from core.task_engine import model_wait, step_runner

    ctx = SimpleNamespace(cancel_event=threading.Event(), mission=SimpleNamespace(id="h1"))
    with patch.object(step_runner, "_arac_yayin", lambda *a, **k: ""):
        r = step_runner._ekranda(lambda a, f: 1 / 0, {"gorev": "x"}, None, ctx)
        check(r.startswith("YAPILMADI") and "ZeroDivisionError" in r, f"a hands crash is a result she reads: {r}")
        for exc in (model_wait.Cancelled("dur"), BudgetPaused("p", 1.0, 1.0)):
            try:
                step_runner._ekranda(lambda a, f, e=exc: (_ for _ in ()).throw(e), {}, None, ctx)
                went = False
            except type(exc):
                went = True
            check(went, f"{type(exc).__name__} still stops the step")


def executor_long_mode():
    import itertools

    from core.hands import executor as X

    turn = SimpleNamespace(env=None, model="")
    live, long_ = X.Executor(turn), X.Executor(turn, uzun=True)
    check(len(list(live._rounds())) == X.MAX_CALLS and live.max_sec == X.MAX_SEC, "the live turn keeps its caps")
    check(len(list(itertools.islice(long_._rounds(), X.MAX_CALLS * 3))) == X.DILIM_CAGRI > X.MAX_CALLS
          and long_.max_sec == X.DILIM_SN > X.MAX_SEC, "a mission step works in slices, wider than the live caps")
    live.now = lambda: 1e6
    check(live._out_of_time(0.0), "the live turn still stops at MAX_SEC")
    long_._trace = lambda status, final: None
    long_.messages = [{"role": "assistant", "content": "2. katmanı ekledim, sırada 3. var", "tool_calls": [1]},
                      {"role": "tool", "content": "ok"}]
    long_.now = lambda: 100.0
    r = long_._report("adım sınırı", "", 0.0)
    check(r.startswith("[ekranda_yap] SÜRÜYOR") and "sırada 3. var" in r and "YAPILMADI" not in r,
          f"a full slice is no failure: SÜRÜYOR with her last note: {r}")
    r = long_._report("ilerlemedi", "", 0.0)
    check(r.startswith("YAPILMADI"), "a stuck slice is still 'not done'")
    live._trace = lambda status, final: None
    live.messages = long_.messages
    check(live._report("adım sınırı", "", 0.0).startswith("YAPILMADI"), "the live turn's cap is still 'not done'")


def busy_here_marks_own_loop():
    from core import liveness as L

    L.reset_for_tests()
    L.beat("voice")
    with L.busy_here("eller", max_sec=900) as names:
        e = L._E["voice"]
        check(names == ["voice"] and e["busy_until"] > time.monotonic() + 800 and e["busy_why"] == "eller",
              f"the loop on this thread is declared busy: {names}")
    check(L._E["voice"]["busy_until"] == 0.0, "the declaration ends with the work")
    got = []
    t = threading.Thread(target=lambda: got.append(L.busy_here("x").__enter__()))
    t.start()
    t.join()
    check(got == [[]] and L._E["voice"]["ident"] == threading.get_ident(),
          "a thread no loop owns declares nothing and never steals the loop")
    L.reset_for_tests()


def screen_judge_unit():
    from core.task_engine import screen_judge as J

    asked = []

    def model(answers):
        def create(purpose, **kw):
            asked.append((purpose, isinstance(kw["messages"][1]["content"], list)))
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=answers.pop(0)))])
        return create

    tree = lambda p: ("Model — Blender", "- [1] Viewport", {"b64": "AAAA", "mime": "image/jpeg"})   # noqa: E731
    ok, d = J.judge("küp sahnede", "Model", reader=tree, create=model(['{"karar": "evet", "neden": "küp var"}']))
    check(ok is True and "küp var" in d and asked == [(J.PURPOSE, True)] and "görüntü" in d,
          f"ONE cheap call sees the tree and the picture (never the Bedrock vision purpose): {asked} {d}")
    check(J.PURPOSE != "vision", "the screen judge is not billed as vision (Bedrock Sonnet)")
    asked.clear()
    notree = lambda p: ("Model — Blender", "- [1] Viewport", None)   # noqa: E731
    ok, d = J.judge("küp sahnede", "Model", reader=notree, create=model(['{"karar": "hayir", "neden": "sahne boş"}']))
    check(ok is False and asked == [(J.PURPOSE, False)] and "ağaç" in d, f"no picture: the tree alone: {asked} {d}")
    asked.clear()
    ok, d = J.judge("küp sahnede", "Model", reader=tree,
                    create=model(['{"karar": "belirsiz", "neden": "3B görünüm seçilemiyor"}']))
    check(ok is None and len(asked) == 1, f"'cannot tell' is no evidence (the step re-runs): {d}")
    check(J.judge("x", "Yok", reader=lambda p: ("", "", None))[0] is None, "no such window: no evidence")
    check(J.judge("x", "Model", reader=lambda p: 1 / 0)[0] is None, "a failed read: no evidence")
    ok, d = J.judge("x", "Model", reader=tree, create=model(["bozuk"]))
    check(ok is None, f"an unreadable answer is not evidence: {d}")
    check(J._pick([{"title": "Adsız - Not Defteri", "app_name": "notepad", "window_id": 1},
                   {"title": "Model — Blender", "app_name": "blender", "window_id": 2}], "blender")["window_id"] == 2,
          "the window is found by its app name")


def desk_blocked_route():
    from core.task_engine.report import ResultDesk

    m = SimpleNamespace(id="m1", goal="Modeli bitir", task_id="", kind="gorev", yetki=None, oncelik="normal",
                        anlatildi=False)
    rec, ph, said = [], [], []
    away = [True]
    desk = ResultDesk(notifier=said.append, away=lambda: away[0], phone=lambda mm, k, t: ph.append(k),
                      absence_record=lambda tur, ozet, kanit=None, ref="", basarili=None: rec.append(tur) or "a1")
    check(desk.on_milestone(m, "blocked", "kredi bitti") == "yokluk" and rec == ["olay"] and ph == ["blocked"],
          f"away: a block is an absence record + his phone: {rec} {ph}")
    check(desk.on_milestone(m, "need_input", "onay") == "baglam" and ph == ["blocked", "need_input"] and rec == ["olay"],
          "away: an approval wait goes to his phone (its record is tool_guard's)")
    away[0] = False
    check(desk.on_milestone(m, "blocked", "kredi bitti") == "acil" and said and said[-1]["urgent"]
          and ph == ["blocked", "need_input"], "present: a block is told now, no phone")


def gui_step_has_no_outer_gate():
    """The worker's `ekranda_yap` runs the hands directly (a container); every driver call inside goes through the
    engine's `step_runner.execute_tool` (the gate) with the mission context, never the live turn's gate."""
    from core.task_engine import gui, step_runner

    ctx = SimpleNamespace(cancel_event=threading.Event(), mission=SimpleNamespace(id="g1"), tek_karar=False,
                          izinli_araclar=None)
    seen = []
    with patch.object(step_runner, "execute_tool", lambda n, a, c, e: seen.append((n, a, c, e)) or "ok"):
        b = gui._Beyin(ctx, "EXT", [])
        b._execute_tool("cua", {"tool": "run_steps"})
    check(seen == [("cua", {"tool": "run_steps"}, ctx, "EXT")] and b._turn_cancel is ctx.cancel_event
          and b._agent_task_id == "g1", f"driver calls pass the engine's gate with the mission context: {seen}")
    with patch.object(gui, "enabled", lambda: True), patch.object(gui, "_driver_ready", lambda: False):
        check(gui.run(ctx, {"gorev": "x"}).startswith("YAPILMADI"), "no driver: an honest 'not done'")


def alt_path_reported_and_planner_rule():
    """Bug 1: planner knows children write under `alt/<alt_is>/` and `_dagit` reports forward-slash `alt/...` paths."""
    from core.task_engine import engine, mission, planner

    check("alt/<alt_is>/" in planner._DAGIT_KURALI and "basari_olcutleri" in planner._DAGIT_KURALI,
          "planner rule documents alt/<alt_is>/ path and child checks")
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        store = mission.MissionStore(root / "missions")
        eng = engine.Engine(store=store, planner_llm=lambda *a, **k: {}, worker=lambda *a, **k: {})
        parent = store.create("ana iş", workspace=str(root / "ws"))
        (root / "ws").mkdir(parents=True, exist_ok=True)
        child = store.create("alt iş", kind="alt", parent_id=parent.id, phase="tamamlandı")
        child.workspace = str(root / "ws" / "alt" / "ankara")
        Path(child.workspace).mkdir(parents=True, exist_ok=True)
        store.save(child)
        step = mission.Step(idx=0, title="dağıt", intent="dağıt",
                            alt_isler=[{"baslik": "Ankara", "hedef": "araştır", "mid": child.id}])
        ctx = engine.MissionContext(eng, parent)
        out, results = eng._dagit(ctx, step)
        check(len(results) == 1 and results[0][1] is True, f"child reused as ok: {results}")
        check("alt/ankara" in out.summary and "\\" not in out.summary, f"summary carries alt/ankara: {out.summary}")


def hooks_start_and_review_deduplicated():
    """Bug 2: foreground `hooks.start()` and `review_backlog()` never launch a duplicate of an active job."""
    from core.task_engine import hooks, mission

    with tempfile.TemporaryDirectory() as td:
        store = mission.MissionStore(Path(td) / "missions")
        active = store.create("81 il araştırması", task_id="T_81", phase="yürütülüyor")
        store.save(active)
        eng = SimpleNamespace(
            store=store,
            external_tools=[],
            start=lambda *a, **k: (_ for _ in ()).throw(AssertionError("must not start duplicate")),
            get=lambda mid: store.load(mid),
        )
        old_eng = hooks._S["engine"]
        hooks._S["engine"] = eng
        try:
            with patch.object(hooks, "ensure", lambda j=None: eng):
                r1 = hooks.start("81 il   araştırması", task_id="T_81")
                r2 = hooks.start("81 il araştırması")
            check(active.id in r1 and "ikinci kez başlatılmadı" in r1, f"same task_id deduplicated: {r1}")
            check(active.id in r2 and "ikinci kez başlatılmadı" in r2, f"same normalized goal deduplicated: {r2}")
            cut = store.create("81 il araştırması", task_id="T_81", phase="yarıda_kaldı")
            store.save(cut)
            resumed = hooks._uygula(eng, SimpleNamespace(), {"mid": cut.id, "pid": "", "tur": "kesik", "imza": ""},
                                    {"karar": "surdur", "neden": "", "yaklasim": "", "soru": ""}, "")
            check(resumed == "", f"_uygula skips cut job when active copy exists: {resumed!r}")
        finally:
            hooks._S["engine"] = old_eng


def mission_load_follows_a_concurrent_retirement():
    from core.task_engine.mission import MissionStore

    with tempfile.TemporaryDirectory() as td:
        reader, writer = MissionStore(td), MissionStore(td)
        job = writer.create("Complete a job", phase="doğrulanıyor")
        read = reader._read

        def finish_before_read(path):
            if path.parent == reader.root:
                job.set_phase("tamamlandı", "completed during read")
                writer.save(job)
            return read(path)

        with patch.object(reader, "_read", side_effect=finish_before_read):
            found = reader.load(job.id)
        check(found is not None and found.phase == "tamamlandı", "load follows a mission moved to done during its read")


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "--child":
        _child(sys.argv[2])
        sys.exit(0)
    tests = [classify_and_scope, llm_gateway_billing_retry, executor_long_mode, busy_here_marks_own_loop,
             screen_judge_unit, desk_blocked_route, phone_only_on_the_real_lucy, hands_crash_is_a_result,
             planner_reasks_with_low_thinking,
             gui_step_has_no_outer_gate, model_outage_waits_and_reaches_eray,
             long_gui_job_via_real_dispatch_survives_crash,
             alt_path_reported_and_planner_rule, hooks_start_and_review_deduplicated, mission_load_follows_a_concurrent_retirement]
    for fn in tests:
        fn()
        print(f"OK {fn.__name__}")
    print(f"task_engine_long_job_test: {PASS} checks passed")
