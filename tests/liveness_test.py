"""Liveness watchdog (core/liveness.py, slice 6h): "frozen but alive" vs "busy with something long".

Pins: a loop that keeps stamping is never judged; a frozen loop (no stamp, same stack) is stuck only past its limit and
the report names it; a long operation that moves through code, one that declared itself (`busy`), a request of Eray's in
flight (limit doubles), a thread parked on its own idle wait, and a whole-process freeze (Windows sleep / lock / resume:
the watchdog itself was not scheduled) are all NOT hangs; the trace is written with the reason and every thread's stack;
`run_jarvis3d` leaves the trace BEFORE it quits, uses the crash code, and ends the process outright if a frozen window
thread never runs the polite quit. No process is ended; clocks and stacks are injected."""
import os
import sys
import tempfile
import threading
import time
import traceback
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="liveness_logs_"))

from core import liveness as lv  # noqa: E402

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def fr(*lines):
    """A fake stack, leaf first: fr(("a.py", 1), ("b.py", 2))."""
    f = None
    for fn, ln in reversed(lines):
        f = SimpleNamespace(f_code=SimpleNamespace(co_filename=fn), f_lineno=ln, f_back=f)
    return f


def fresh():
    lv.reset_for_tests()


def advance(t, seconds, frames=None, request=False, threads=None):
    """Step the watchdog every CHECK_SEC from `t` for `seconds` (like the housekeeping thread does); -> (first report, t)."""
    end = t + seconds
    while t < end:
        t += lv.CHECK_SEC
        rep = lv.step(mono=t, wall=t, frames=frames if frames is not None else {}, threads=threads if threads is not None else [],
                      request=request)
        if rep:
            return rep, t
    return None, t


def me():
    return threading.get_ident()


def test_healthy_loops_are_never_judged():
    fresh()
    lv.beat("voice")
    lv.beat("server")
    check(lv.step(mono=1000.0, wall=1000.0, frames={me(): fr(("x.py", 1))}, threads=[], request=False) is None, "baseline")
    lv.beat("voice")
    check(lv.step(mono=1030.0, wall=1030.0, frames={me(): fr(("x.py", 1))}, threads=[], request=False) is None,
          "a loop that keeps stamping is fine")
    check(lv.status()["loops"]["voice"]["quiet_sec"] < 5, "and its quiet time is short")


def test_frozen_loop_is_stuck_only_past_its_limit_and_named():
    fresh()
    lv.beat("server")
    lv.beat("voice")
    m0 = time.monotonic()
    frames = {me(): fr(("x.py", 1))}
    check(lv.step(mono=m0, wall=m0, frames=frames, threads=[], request=False) is None, "baseline")
    # server/qt limits are short (a blocked event loop is not a long model call); voice/life are long
    rep, t = advance(m0, lv.LIMITS["server"] - 40, frames)
    check(rep is None, "just under the limit: not stuck")
    rep, t = advance(t, 120, frames)
    names = sorted(s["loop"] for s in (rep or {"stuck": []})["stuck"])
    check(names == ["server"], f"the frozen server loop is named, voice (limit {lv.DEFAULT_LIMIT_SEC}s) is not: {rep}")
    check("server" in lv.reason(rep) and "sessiz" in lv.reason(rep), f"readable reason: {lv.reason(rep)}")
    lv._E["server"]["beat"] = t   # the server recovers by itself (a beat at the test clock): nothing is ended
    rep, t = advance(t, 120, frames)
    check(rep is None or all(s["loop"] != "server" for s in rep["stuck"]), "a loop that turns again is no longer stuck")
    lv.retire("server")
    rep, t = advance(t, lv.DEFAULT_LIMIT_SEC, frames)
    check(rep and any(s["loop"] == "voice" for s in rep["stuck"]), f"voice once its own long limit passed: {rep}")


def test_a_thread_that_moves_through_code_is_progress():
    fresh()
    lv.beat("voice")
    m0 = time.monotonic()
    t = m0
    stuck = None
    for i in range(80):   # a long turn: no stamp for 40 minutes, but every check finds the thread somewhere else
        t += 30
        stuck = lv.step(mono=t, wall=t, frames={me(): fr(("brain.py", 100 + i), ("dialog.py", 5))}, threads=[], request=False)
        if stuck:
            break
    check(stuck is None, f"a long model/tool turn that keeps moving is never killed: {stuck}")


def test_declared_long_work_and_requests_extend_the_limit():
    fresh()
    frames = {me(): fr(("x.py", 1))}
    with lv.busy("voice", "uzun iş", max_sec=3600):
        m0 = time.monotonic()
        lv.step(mono=m0, wall=m0, frames=frames, threads=[], request=False)
        rep, t = advance(m0, lv.DEFAULT_LIMIT_SEC + 300, frames)
        check(rep is None, "a declared long operation is not a hang")
        check("ilan edilmiş" in " | ".join(lv.status_lines(m0)), "and the declaration is visible")
    fresh()
    lv.beat("voice")
    m0 = time.monotonic()
    lv.step(mono=m0, wall=m0, frames=frames, threads=[], request=True)
    rep, t = advance(m0, lv.DEFAULT_LIMIT_SEC + 200, frames, request=True)
    check(rep is None, "while Eray's request is being processed the voice loop gets twice the patience")
    rep, t = advance(t, lv.DEFAULT_LIMIT_SEC + 200, frames, request=True)
    check(rep and rep["request_in_flight"] and "isteği" in lv.reason(rep),
          f"even then it is traced as 'a request was in flight': {rep}")
    # busy() never extends past its cap
    fresh()
    with lv.busy("voice", "x", max_sec=10 ** 9):
        until = lv._E["voice"]["busy_until"] - time.monotonic()
        check(until <= lv.BUSY_MAX_SEC + 1, f"a declaration is capped: {until}")


def test_sleep_lock_resume_is_not_a_hang():
    fresh()
    lv.beat("server")
    m0 = time.monotonic()
    frames = {me(): fr(("x.py", 1))}
    lv.step(mono=m0, wall=m0, frames=frames, threads=[], request=False)
    # the whole process was frozen for 3 hours (sleep): every loop looks stale, the watchdog itself was not scheduled
    t = m0 + 3 * 3600
    check(lv.step(mono=t, wall=t, frames=frames, threads=[], request=False) is None, "resume: nobody is judged on the gap")
    check(lv.status()["resumes"] == 1, "the resume is recorded (and logged by the housekeeping loop)")
    # after the re-baseline the normal rules apply again from NOW
    rep, t2 = advance(t, lv.LIMITS["server"] + 120, frames)
    check(rep and rep["stuck"][0]["loop"] == "server", "a loop still frozen after the resume is caught on its own clock")
    # a wall-clock-only jump (the monotonic clock excludes sleep) counts too
    fresh()
    lv.beat("server")
    lv.step(mono=100.0, wall=1000.0, frames=frames, threads=[], request=False)
    check(lv.step(mono=130.0, wall=1000.0 + 7200, frames=frames, threads=[], request=False) is None and lv.status()["resumes"] == 1,
          "wall-clock jump alone is a resume as well")


def test_watched_thread_parked_is_fine_working_and_stuck_is_not():
    """The life loop stamps nothing (event driven; idle for hours is normal): judged by its thread's stack."""
    fresh()
    gate = threading.Event()
    parked_ev = threading.Event()
    lock = threading.Lock()
    lock.acquire()

    def idle_loop():   # parks directly on its own wait
        parked_ev.set()
        gate.wait()

    def stuck_inner():
        lock.acquire()   # never released: a deadlock

    def working_loop():
        stuck_inner()

    th1 = threading.Thread(target=idle_loop, name="tek-zihin-idle", daemon=True)
    th1.start()
    parked_ev.wait(2)
    time.sleep(0.2)
    lv.watch_thread("life", "tek-zihin-idle")
    m0 = time.monotonic()
    lv.step(mono=m0, wall=m0, request=False)
    t = m0 + 30
    for _ in range(700):   # five hours idle
        t += 30
        rep = lv.step(mono=t, wall=t, request=False)
        if rep:
            break
    check(rep is None, f"parked on its own idle wait for hours: not stuck: {rep}")
    gate.set()
    fresh()
    th2 = threading.Thread(target=working_loop, name="tek-zihin-work", daemon=True)
    th2.start()
    time.sleep(0.2)
    lv.watch_thread("life", "tek-zihin-work")
    m0 = time.monotonic()
    lv.step(mono=m0, wall=m0, request=False)
    t = m0 + 30
    rep = lv.step(mono=t, wall=t, request=False)
    check(rep is None, "a worker that has only just been seen in a wait is not judged yet")
    t = m0 + 100
    got = None
    while t < m0 + lv.LIMITS["life"] + 200:
        t += 30
        got = lv.step(mono=t, wall=t, request=False)
        if got:
            break
    check(got and got["stuck"][0]["loop"] == "life" and got["stuck"][0]["kind"] == "thread",
          f"a worker deadlocked in the middle of work with an unchanged stack is stuck: {got}")
    check(got["stuck"][0]["quiet_sec"] > lv.LIMITS["life"], "only after its long limit (3 h: it stamps nothing)")
    lock.release()
    # nothing running (the thread ends and restarts on demand): nothing to judge
    fresh()
    lv.watch_thread("life", "tek-zihin-nobody")
    m0 = time.monotonic()
    lv.step(mono=m0, wall=m0, request=False)
    check(lv.step(mono=m0 + 30, wall=m0 + 30, request=False) is None, "no such thread: no verdict")


def test_a_dead_loop_thread_is_caught_too():
    fresh()
    lv.beat("voice")
    m0 = time.monotonic()
    frames = {}   # the thread that beat is gone
    lv.step(mono=m0, wall=m0, frames=frames, threads=[], request=False)
    rep, t = advance(m0, lv.DEFAULT_LIMIT_SEC + 100, frames)
    check(rep and rep["stuck"][0]["loop"] == "voice", "a loop whose thread vanished without retiring is reported")
    fresh()
    lv.beat("voice")
    lv.retire("voice")
    check(advance(m0, lv.DEFAULT_LIMIT_SEC + 100, frames)[0] is None, "a deliberate stop (retire) is not a hang")


def test_trace_is_readable_and_has_every_stack():
    fresh()
    lv.beat("server")
    rep = {"t": time.time(), "ts": "2026-11-29 12:00:00", "request_in_flight": True,
           "stuck": [{"loop": "server", "quiet_sec": 400, "limit_sec": 300, "kind": "heartbeat", "request_in_flight": True,
                      "ident": me()}]}
    p = Path(tempfile.mkdtemp(prefix="trace_")) / "hang_trace.txt"
    out = lv.write_trace(rep, p)
    txt = p.read_text(encoding="utf-8")
    check(out == p and "server 400s sessiz" in txt and "Eray'ın isteği sürüyordu" in txt, f"the why is written: {txt[:200]}")
    check("-- thread stacks --" in txt and "test_trace_is_readable_and_has_every_stack" in txt,
          "and every thread's stack (the current one is in it)")
    check("-- loops --" in txt and "server: beat" in txt, "and how long each loop was quiet")
    big = Path(tempfile.mkdtemp(prefix="trace_")) / "hang_trace.txt"
    big.write_text("x" * 1_600_000, encoding="utf-8")
    lv.write_trace(rep, big)
    check(big.stat().st_size < 400_000, "the trace file is bounded")
    lv.write_trace(rep, Path("Z:/no/such/drive/hang.txt"))   # a trace failure never raises
    check(True, "a trace failure never raises")


def test_run_jarvis3d_wiring():
    src = (ROOT / "run_jarvis3d.py").read_text(encoding="utf-8")
    fn = src[src.index("def _end_hung"):src.index("def _housekeeping_loop")]
    check(fn.index("liveness.write_trace") < fn.index("lifecycle.request_quit"),
          "the trace is written BEFORE the process is asked to end")
    check(fn.index("liveness.write_trace") < fn.index("write_quit_marker") < fn.index("log.critical"),
          "first-minute R2c: the trace file and the quit marker go to disk BEFORE the first log line")
    check("EXIT_HUNG" in fn and "_os._exit(_launch_guard.EXIT_HUNG)" in fn and "threading.Timer(HUNG_EXIT_GRACE_SEC" in fn,
          "crash code, and an outright end if a frozen window thread never runs the polite quit")
    check("lifecycle.shutdown(timeout=3.0)" in fn and fn.index("lifecycle.shutdown") < fn.index("_os._exit"),
          "the state hooks run (bounded) before the outright end")
    loop = src[src.index("def _housekeeping_loop"):src.index("def _single_instance")]
    check("liveness.step()" in loop and "lifecycle.stopping()" in loop and "_HUNG_HANDLED" in loop,
          "the housekeeping thread asks the watchdog, never during a deliberate shutdown, never twice")
    check("threading.Thread(target=_housekeeping_once" in loop, "the slow record jobs run on their own thread")
    for name in ('beat("server")', '_liveness.beat("qt")', 'watch_thread("life", "tek-zihin")'):
        check(name in src, f"{name} is wired")
    lis = (ROOT / "voice" / "listener.py").read_text(encoding="utf-8")
    check(lis.count('liveness.beat("voice")') >= 3, "the voice loop stamps in its capture loop, its mic-off wait and its entry")
    th = (ROOT / "core" / "mind" / "self_loop.py").read_text(encoding="utf-8")
    check('name="tek-zihin"' in th, "the life loop thread is still named as the watchdog expects")


def main():
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    failed = []
    for fn in tests:
        try:
            fn()
            print(f"  ok  {fn.__name__}")
        except Exception as exc:  # noqa: BLE001
            traceback.print_exc()
            print(f"  FAIL {fn.__name__}: {type(exc).__name__}: {exc}")
            failed.append(fn.__name__)
    if failed:
        print(f"CANLILIK BEKCISI TESTI BASARISIZ: {', '.join(failed)} ({PASS} kontrol gecti)")
        return 1
    print(f"CANLILIK BEKCISI TESTI GECTI ({PASS} kontrol)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
