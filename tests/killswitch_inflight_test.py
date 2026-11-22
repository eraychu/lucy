"""live-2 A5 - the kill switch ends missions' in-flight model calls and every PowerShell job tree.

Live: Ctrl+Alt+Space logged "1 görev durduruldu", but the mission's planner call ran on for 37 s and the record ended
`başarısız (JSON nesnesi yok)`; whether the 120 s PowerShell job died was never checked. Here (offline, fake models):
- a mission blocked inside its planner call stops at once on the kill switch: the thread does not wait for the model,
  the record is `vazgeçildi` with "acil durdurma (...)", the ledger item too, and the late reply is discarded;
- the same for a mission blocked inside a worker (step) call: its late tool call never runs;
- a cancel (Eray's "dur") abandons an in-flight call the same way; a normal call still returns its reply/exception;
- a `Start-Sleep 120` PowerShell job with a python grandchild: after the kill switch no powershell/python process of
  that tree is left (counted with psutil under this test process).
"""
from __future__ import annotations

import os
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for _p in (ROOT, ROOT / "tests"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import mm5_wiring_test as W  # noqa: E402 - shared offline rig (temp state files, flags for this process)

os.environ.setdefault("JARVIS_PROC_LOGS_DIR", tempfile.mkdtemp(prefix="lucy_ks_proc_logs_", dir=W.S.TMP))

import psutil  # noqa: E402

S = W.S
check, call, done, exists, plan, step = S.check, S.call, S.done, S.exists, S.plan, S.step
_HIZLI = 5.0   # engineering bound: a stop must not wait for the model (the fake model blocks for 30 s)


def _build(planner_llm, worker):
    from core.loop_fuse import Fuse
    from core.mind import commitments, pending
    from core.task_engine import hooks
    from core.task_engine.mission import MissionStore

    hooks.reset_for_tests()
    pending.reset_for_tests()
    commitments.reset_for_tests(str(Path(tempfile.mkdtemp(prefix="ks_ledger_", dir=S.TMP)) / "c.json"))
    store = MissionStore(tempfile.mkdtemp(prefix="ks_store_", dir=S.TMP))
    eng = hooks.build(W._Jarvis(), store=store, planner_llm=planner_llm, worker=worker,
                      ws_base=tempfile.mkdtemp(prefix="ks_ws_", dir=S.TMP), env_text="- Python 3.12",
                      run_free=False, retry_sec=0.05, wait_tries=5, fuse_root=Fuse("ks"),
                      resources=S._free_coordinator(), progress_judge=lambda m: "surdur")
    return hooks, eng


def _start(hooks, goal):
    with S.eray_turu(goal):
        return hooks.start(goal, None).split("ID: ")[1].split()[0]


def _thread_gone(eng, mid, sec=_HIZLI):
    return W._wait(lambda: not (eng._threads.get(mid) and eng._threads[mid].is_alive()), sec)


def _kill():
    from soul import safety_shield

    safety_shield.reset_kill_switch()
    safety_shield.trigger_kill_switch("test")


def _reset_kill():
    from soul import safety_shield

    safety_shield.reset_kill_switch()


# ---------------------------------------------------------------- 1. planner call in flight
def test_planner_inflight() -> None:
    from core.mind import commitments

    gate, entered, calls = threading.Event(), threading.Event(), []
    p = plan([step("Yaz", [exists("a.txt")])], [exists("a.txt")])

    def planner_llm(messages):
        calls.append(1)
        entered.set()
        gate.wait(30)
        return p

    w = S.Worker({"Yaz": lambda rnd, _m: done("yazıldı")})
    try:
        with S.olgular(), W._here():
            hooks, eng = _build(planner_llm, w)
            mid = _start(hooks, "göç yollarını araştır")
            check(entered.wait(10), "the planner call is in flight")
            t0 = time.monotonic()
            _kill()
            check(_thread_gone(eng, mid), "the mission thread ends without waiting for the planner reply")
            took = time.monotonic() - t0
            m = eng.get(mid)
            check(m.phase == "vazgeçildi", f"kill switch during planning -> vazgeçildi, not başarısız: {m.phase}")
            check(m.failure_reason == "acil durdurma (test)", f"the record says who stopped it: {m.failure_reason}")
            check(took < _HIZLI, f"stopped in {took:.1f}s")
            item = commitments.mission_item(mid) or {}
            check(item.get("status") == "vazgeçildi", f"ledger item closed as stopped: {item.get('status')}")
            gate.set()   # the late reply arrives after the stop
            time.sleep(0.3)
            m = eng.get(mid)
            check(m.phase == "vazgeçildi" and not m.steps and len(calls) == 1,
                  f"late planner reply discarded, no second call: {m.phase} steps={len(m.steps)} calls={len(calls)}")
            check(not w.seen, "no step ran after the stop")
    finally:
        gate.set()
        _reset_kill()
        from core.task_engine import hooks as H

        H.reset_for_tests()


# ---------------------------------------------------------------- 2. worker call in flight
def test_worker_inflight() -> None:
    gate, entered = threading.Event(), threading.Event()
    p = plan([step("Yaz", [exists("a.txt")])], [exists("a.txt")])

    def script(rnd, _m):
        if rnd == 0:
            entered.set()
            gate.wait(30)
            return {"content": "", "tool_calls": [call("proje_yaz", path="a.txt", content="x")]}
        return done("yazıldı")
    w = S.Worker({"Yaz": script})
    try:
        with S.olgular(), W._here():
            hooks, eng = _build(lambda messages: p, w)
            mid = _start(hooks, "bir dosya yaz")
            check(entered.wait(10), "the worker call is in flight")
            t0 = time.monotonic()
            _kill()
            check(_thread_gone(eng, mid), "the mission thread ends without waiting for the worker reply")
            m = eng.get(mid)
            check(m.phase == "vazgeçildi" and m.failure_reason == "acil durdurma (test)",
                  f"worker in flight -> vazgeçildi (acil durdurma): {m.phase} / {m.failure_reason}")
            check(time.monotonic() - t0 < _HIZLI, "stopped without waiting for the model")
            ws = Path(m.workspace) if getattr(m, "workspace", "") else None
            gate.set()
            time.sleep(0.3)
            check(ws is None or not (ws / "a.txt").exists(), "the late tool call never ran")
    finally:
        gate.set()
        _reset_kill()
        from core.task_engine import hooks as H

        H.reset_for_tests()


# ---------------------------------------------------------------- 3. Eray's cancel + normal calls
def test_cancel_and_passthrough() -> None:
    from core.task_engine import hooks

    gate, entered = threading.Event(), threading.Event()

    def planner_llm(messages):
        entered.set()
        gate.wait(30)
        return "{}"

    try:
        with S.olgular(), W._here():
            hooks_, eng = _build(planner_llm, S.Worker({}))
            mid = _start(hooks_, "uzun bir araştırma")
            check(entered.wait(10), "planner in flight")
            check(eng.cancel(mid), "Eray's cancel reaches the mission")
            check(_thread_gone(eng, mid), "a cancel also abandons the in-flight call")
            check(eng.get(mid).phase == "vazgeçildi", f"cancelled while planning: {eng.get(mid).phase}")
    finally:
        gate.set()
        hooks.reset_for_tests()

    class _Boom(RuntimeError):
        pass

    def boom(_messages):
        raise _Boom("sağlayıcı hatası")

    fake_eng = type("E", (), {"_threads": {}, "_ctx": {}})()
    wrapped = hooks._abandonable(fake_eng, lambda msgs: "yanıt", "")
    check(wrapped([]) == "yanıt", "outside a mission thread the call is direct")
    me = threading.current_thread()
    ctx = type("C", (), {"cancel_event": threading.Event()})()
    fake_eng._threads, fake_eng._ctx = {"M1": me}, {"M1": ctx}
    check(hooks._abandonable(fake_eng, lambda msgs: "yanıt", "")([]) == "yanıt", "a normal reply passes through")
    try:
        hooks._abandonable(fake_eng, boom, "")([])
        raised = False
    except _Boom:
        raised = True
    check(raised, "a model error reaches the engine unchanged (visible, not papered over)")
    once = hooks._abandonable(fake_eng, boom, "")
    check(hooks._abandonable(fake_eng, once, "") is once, "wrapping is idempotent (no nested helper threads)")
    ctx.cancel_event.set()
    check(hooks._abandonable(fake_eng, lambda msgs: "yanıt", "")([]) == "",
          "a call started after the cancel is not made (stopped value at once)")
    fresh = {"content": "", "tool_calls": []}
    got = hooks._abandonable(fake_eng, lambda m, t: {}, fresh)([], [])
    check(got == fresh and got is not fresh, "the stopped value is a fresh copy (callers may mutate it)")


# ---------------------------------------------------------------- 4. PowerShell job tree
def _tree(root_pid: int) -> list[psutil.Process]:
    try:
        return [psutil.Process(root_pid), *psutil.Process(root_pid).children(recursive=True)]
    except psutil.Error:
        return []


def _alive(procs) -> list[int]:
    out = []
    for p in procs:
        try:
            if p.is_running() and p.status() != psutil.STATUS_ZOMBIE:
                out.append(p.pid)
        except psutil.Error:
            continue
    return out


def _named(pids, word) -> int:
    n = 0
    for pid in pids:
        try:
            n += word in (psutil.Process(pid).name() or "").lower()
        except psutil.Error:
            continue
    return n


def test_powershell_tree() -> None:
    from core import proc_handles as PH

    py = sys.executable.replace("'", "''")
    cmd = f"& '{py}' -c 'import time; time.sleep(120)'; Start-Sleep -Seconds 120"
    _reset_kill()
    job = PH.run_handoff(["powershell", "-NoProfile", "-Command", cmd], cwd=ROOT, wait_sec=2.0, label="P8 uyku")
    try:
        check(job.state == PH.RUNNING, f"the 120 s job is handed back running: {job.state}")
        procs: list = []
        end = time.monotonic() + 15
        while time.monotonic() < end:
            procs = _tree(job.pid)
            if _named([p.pid for p in procs], "python"):
                break
            time.sleep(0.2)
        before = [p.pid for p in procs]
        check(_named(before, "powershell") >= 1 and _named(before, "python") >= 1,
              f"tree has powershell + python child: {before}")
        _kill()
        left: list = before
        end = time.monotonic() + 10
        while time.monotonic() < end and left:
            left = _alive(procs)
            time.sleep(0.1)
        check(not left, f"no process of the job tree is left after the kill switch: {left}")
        check(_named(left, "powershell") == 0, "powershell.exe of the job is gone (child count 0)")
        check(job.poll() == PH.KILLED, f"job state says killed by the kill switch: {job.state}")
    finally:
        _reset_kill()
        for pid in _alive(_tree(job.pid)):
            PH.kill_tree(pid)


def main() -> int:
    tests = [test_planner_inflight, test_worker_inflight, test_cancel_and_passthrough, test_powershell_tree]
    for t in tests:
        t()
    print(f"KILLSWITCH INFLIGHT TEST PASSED ({len(S.RESULTS)} checks)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
