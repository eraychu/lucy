"""Liveness watchdog: tells "frozen but alive" from "busy with something long" (2026-11-29, slice 6h).

Why: `lifecycle.supervise` only catches a brain thread that CRASHES; the launcher only sees a process that ENDED. A process
that hangs (an audio call that never returns, a deadlock, a blocked event loop) stays "alive" and deaf/blind for the whole
untouched week. This module lets the loops that must keep turning stamp a heartbeat; the housekeeping thread
(`run_jarvis3d._housekeeping_loop`) asks `step()` every `CHECK_SEC`, and when a loop is stuck it leaves a readable trace
and the caller ends the process with the crash code (`launch_guard.EXIT_HUNG`) so the launcher starts her again.

The rule is evidence of progress, never a bare short timeout. A loop counts as STUCK only when ALL of these hold:
  1. its last heartbeat is older than its limit (`LIMITS`: 5 min for the server/window; 30 min for the voice loop, longer
     than any single bounded wait: model calls time out within 3 min, a tool round moves the stack; 3 h for the life loop,
     which stamps nothing and may legitimately poll one job from one place for a long time);
  2. the thread that last beat has shown NO movement (same stack, line by line) since that heartbeat;
  3. no long operation declared itself (`busy(...)`: a context that extends the limit by its own bound, capped at
     `BUSY_MAX_SEC`);
  4. for the voice/life loops, while one of Eray's requests is being processed (`core.latency.active()`) the limit doubles.
A thread that is only parked on its own idle wait (the life loop waiting for the next wake) is not stuck however long it
waits. A system sleep / lock / resume is not a hang: when the watchdog itself was not scheduled for several of its own
periods (the whole process was frozen), every baseline restarts from "now".

Nothing here decides anything about Lucy's behaviour; it only ends a process nothing else can end. The caller is told why
(`report()` names the loop, how long it was quiet, the stack, whether a request was in flight) and the trace (`write_trace`)
is written BEFORE the process ends, always.

    liveness.beat("voice")                   # a loop's pass; cheap, any thread
    with liveness.busy("voice", "uzun iş", max_sec=900): ...   # a declared long single wait
    liveness.watch_thread("life", "tek-zihin")   # a loop without stamps: judged by its thread's stack
    rep = liveness.step()                    # -> None, or a report dict when something is stuck
"""
from __future__ import annotations

import contextlib
import json
import os
import sys
import threading
import time
from pathlib import Path

from core.jarvis_log import swallowed as _swallowed

CHECK_SEC = 30.0            # engineering: how often the housekeeping thread asks
RESUME_GAP_SEC = 4 * CHECK_SEC   # the watchdog was not scheduled this long: the whole process was frozen (sleep/lock)
LIMITS: dict[str, float] = {"server": 300.0, "qt": 300.0, "life": 3 * 3600.0}   # seconds quiet (no beat, no stack movement) before "stuck"
DEFAULT_LIMIT_SEC = 1800.0
REQUEST_FACTOR = 2.0        # a request of Eray's is being processed: be twice as patient (and the trace says so)
REQUEST_LOOPS = frozenset({"voice", "life"})
BUSY_MAX_SEC = 3 * 3600.0   # no declaration extends the limit past this

_LOCK = threading.RLock()
_E: dict[str, dict] = {}     # name -> {beat, ident, sig, sig_since, busy_until, busy_why}
_W: dict[str, dict] = {}     # name -> {prefix, sig, sig_since}   thread-watched loops (no stamps)
_S: dict = {"last_mono": None, "last_wall": None, "resumed_at": 0.0, "resumes": 0, "tripped": False}


# ---------------------------------------------------------------- stamping (called from the loops)
def beat(name: str) -> None:
    """The loop named `name` is turning (cheap; any thread). The calling thread is the one judged by its stack."""
    now = time.monotonic()
    ident = threading.get_ident()
    e = _E.get(name)
    if e is None:
        with _LOCK:
            e = _E.setdefault(name, {"beat": now, "ident": ident, "sig": None, "sig_since": now, "busy_until": 0.0,
                                     "busy_why": ""})
    e["beat"] = now
    e["ident"] = ident


def retire(name: str) -> None:
    """The loop ended on purpose (a deliberate stop): it is no longer judged."""
    with _LOCK:
        _E.pop(name, None)
        _W.pop(name, None)


@contextlib.contextmanager
def busy(name: str, why: str = "", max_sec: float = 600.0):
    """A long single wait the loop declares (it will beat again when done): the limit is extended by `max_sec`, capped."""
    now = time.monotonic()
    beat(name)
    e = _E[name]
    prev = (e["busy_until"], e["busy_why"])
    e["busy_until"] = max(prev[0], now + min(float(max_sec), BUSY_MAX_SEC))
    e["busy_why"] = str(why)[:80]
    try:
        yield
    finally:
        e["busy_until"], e["busy_why"] = (prev if prev[0] > time.monotonic() else (0.0, ""))
        beat(name)


@contextlib.contextmanager
def busy_here(why: str = "", max_sec: float = 600.0):
    """`busy` for every stamped loop the CALLING thread is (12-16: the hands run on the voice loop in a live turn and on
    a mission thread in a long job). A thread no loop owns declares nothing (a mission is judged by its own progress).
    Never re-binds a loop to another thread. Yields the loop names it covered."""
    ident = threading.get_ident()
    with _LOCK:
        names = [n for n, e in _E.items() if e.get("ident") == ident]
    with contextlib.ExitStack() as stack:
        for n in names:
            stack.enter_context(busy(n, why, max_sec))
        yield names


def watch_thread(name: str, thread_name_prefix: str) -> None:
    """A loop that cannot stamp (event-driven; idle for hours is normal): judged by its thread's stack. Parked on its own
    idle wait = fine; working with an unchanged stack beyond the limit = stuck."""
    with _LOCK:
        _W.setdefault(name, {"prefix": thread_name_prefix, "sig": None, "sig_since": time.monotonic()})


# ---------------------------------------------------------------- evidence
def _sig(frame) -> tuple | None:
    """The full stack of a thread as (file, line) pairs; None when the thread does not exist."""
    if frame is None:
        return None
    out = []
    f = frame
    while f is not None and len(out) < 80:
        out.append((f.f_code.co_filename, f.f_lineno))
        f = f.f_back
    return tuple(out)


def _is_threading_file(path: str) -> bool:
    return os.path.basename(path) in ("threading.py", "queue.py") or path.endswith("threading.py")


def _parked(frame) -> bool:
    """True when the thread sits directly on a wait below its OWN loop function: after dropping the library frames at
    both ends (threading/queue waits at the leaf, the thread bootstrap at the root) exactly one frame is left."""
    if frame is None:
        return False
    frames = []
    f = frame
    while f is not None:
        frames.append(f)
        f = f.f_back
    # leaf -> root; drop the leading library frames
    while frames and _is_threading_file(frames[0].f_code.co_filename):
        frames.pop(0)
    while frames and _is_threading_file(frames[-1].f_code.co_filename):
        frames.pop()
    return len(frames) == 1


def _turn_active() -> bool:
    try:
        from core import latency

        return bool(latency.active())
    except Exception:  # noqa: BLE001 - no evidence either way: do not stretch the limit
        _swallowed()
        return False


def _limit(name: str, request: bool) -> float:
    base = LIMITS.get(name, DEFAULT_LIMIT_SEC)
    return base * (REQUEST_FACTOR if (request and name in REQUEST_LOOPS) else 1.0)


# ---------------------------------------------------------------- the check
def rebaseline(mono: float | None = None) -> None:
    """Everything starts counting from now (after a sleep/resume the whole process was frozen, not hung)."""
    m = time.monotonic() if mono is None else float(mono)
    with _LOCK:
        for e in _E.values():
            e["beat"], e["sig"], e["sig_since"] = m, None, m
        for w in _W.values():
            w["sig"], w["sig_since"] = None, m


def step(mono: float | None = None, wall: float | None = None, frames: dict | None = None, threads: list | None = None,
         request: bool | None = None) -> dict | None:
    """One check. Returns None when everything is turning (or was just re-baselined), else a report naming the stuck loop.
    Arguments exist for tests; the housekeeping thread calls it bare."""
    m = time.monotonic() if mono is None else float(mono)
    w = time.time() if wall is None else float(wall)
    with _LOCK:
        lm, lw = _S["last_mono"], _S["last_wall"]
        _S["last_mono"], _S["last_wall"] = m, w
        gap = max((m - lm) if lm is not None else 0.0, (w - lw) if lw is not None else 0.0)
        if gap > RESUME_GAP_SEC:
            _S["resumed_at"], _S["resumes"] = w, _S["resumes"] + 1
            resumed = True
        else:
            resumed = False
    if resumed:
        rebaseline(m)
        return None
    fr = sys._current_frames() if frames is None else frames
    th = threading.enumerate() if threads is None else threads
    req = _turn_active() if request is None else bool(request)
    stuck: list[dict] = []
    with _LOCK:
        for name, e in _E.items():
            sig = _sig(fr.get(e["ident"]))
            if sig != e["sig"]:
                e["sig"], e["sig_since"] = sig, m
            if e["busy_until"] > m:
                continue   # a declared long wait
            quiet = m - max(e["beat"], e["sig_since"])
            lim = _limit(name, req)
            if quiet > lim:
                stuck.append({"loop": name, "quiet_sec": round(quiet), "limit_sec": round(lim), "kind": "heartbeat",
                              "request_in_flight": req, "ident": e["ident"]})
        for name, wd in _W.items():
            t = next((x for x in th if str(getattr(x, "name", "")).startswith(wd["prefix"]) and x.is_alive()), None)
            if t is None:
                wd["sig"], wd["sig_since"] = None, m   # nothing running: nothing to judge (it starts on demand)
                continue
            frame = fr.get(t.ident)
            sig = _sig(frame)
            if sig != wd["sig"] or _parked(frame):
                wd["sig"], wd["sig_since"] = sig, m
                continue
            quiet = m - wd["sig_since"]
            lim = _limit(name, req)
            if quiet > lim:
                stuck.append({"loop": name, "quiet_sec": round(quiet), "limit_sec": round(lim), "kind": "thread",
                              "request_in_flight": req, "ident": t.ident})
    if not stuck:
        return None
    return {"t": w, "ts": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(w)), "stuck": stuck,
            "request_in_flight": req}


def reason(rep: dict) -> str:
    """One readable line for logs / the quit marker."""
    parts = [f"{s['loop']} {s['quiet_sec']}s sessiz (sınır {s['limit_sec']}s)" for s in rep.get("stuck", [])]
    return "takıldı: " + "; ".join(parts) + (" [Eray'ın isteği sürüyordu]" if rep.get("request_in_flight") else "")


def write_trace(rep: dict, path: Path | str | None = None) -> Path | None:
    """The readable record, written BEFORE the process ends: why, which loop, how long, every thread's stack."""
    try:
        if path is None:
            from core import jarvis_log

            path = Path(jarvis_log.LOG_DIR) / "hang_trace.txt"
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        try:   # keep the file bounded: a hang every few hours for a week is a few hundred KB at most
            if p.exists() and p.stat().st_size > 1_500_000:
                p.write_text("", encoding="utf-8")
        except OSError:
            _swallowed()
        with open(p, "a", encoding="utf-8") as fh:
            fh.write(f"\n===== {rep.get('ts')}  {reason(rep)} =====\n")
            fh.write(json.dumps({k: v for k, v in rep.items() if k != "t"}, ensure_ascii=False) + "\n")
            fh.write("-- loops --\n")
            for line in status_lines():
                fh.write(line + "\n")
            fh.write("-- thread stacks --\n")
            fh.flush()
            import faulthandler

            faulthandler.dump_traceback(file=fh, all_threads=True)
        return p
    except Exception:  # noqa: BLE001 - a trace failure must not stop the restart
        _swallowed()
        return None


def status_lines(mono: float | None = None) -> list[str]:
    m = time.monotonic() if mono is None else float(mono)
    out = []
    with _LOCK:
        for n, e in _E.items():
            out.append(f"{n}: beat {round(m - e['beat'])}s önce, yığın {round(m - e['sig_since'])}s değişmedi"
                       + (f", ilan edilmiş uzun iş: {e['busy_why']}" if e["busy_until"] > m else ""))
        for n, wd in _W.items():
            out.append(f"{n}: (iş parçacığı izlemesi) yığın {round(m - wd['sig_since'])}s değişmedi")
    return out


def status() -> dict:
    """For /api/debug/health."""
    m = time.monotonic()
    with _LOCK:
        return {"loops": {n: {"quiet_sec": round(m - max(e["beat"], e["sig_since"]))} for n, e in _E.items()},
                "watched": sorted(_W), "resumes": _S["resumes"], "resumed_at": _S["resumed_at"]}


def frozen(mono: float | None = None) -> list[str]:
    """Names of the stamped loops that are quiet past their limit right now (a declared long wait excepted). Read-only:
    no check is run and nothing is reset, so a page can show it; ending a frozen process stays `step`'s job."""
    m = time.monotonic() if mono is None else float(mono)
    try:
        req = _turn_active()
    except Exception:  # noqa: BLE001 - a view never fails
        _swallowed()
        req = False
    with _LOCK:
        return sorted(n for n, e in _E.items()
                      if e["busy_until"] <= m and m - max(e["beat"], e["sig_since"]) > _limit(n, req))


_RESUME_HOOKS: list = []


def on_resume(fn) -> None:
    """Register something to re-open after the whole process was frozen (Windows sleep / lock / resume): the speaker's
    audio output, for one. Called on its own short-lived thread (a hook that hangs never blinds the watchdog)."""
    with _LOCK:
        if fn not in _RESUME_HOOKS:
            _RESUME_HOOKS.append(fn)


def run_resume_hooks() -> int:
    """Start every registered hook on its own daemon thread; returns how many. The housekeeping loop calls it when
    `status()["resumes"]` grew."""
    with _LOCK:
        hooks = list(_RESUME_HOOKS)

    def _go(fn):
        try:
            fn()
        except Exception:  # noqa: BLE001 - a hook failing is only a missed re-open
            _swallowed()

    for fn in hooks:
        threading.Thread(target=_go, args=(fn,), name="resume-hook", daemon=True).start()
    return len(hooks)


def reset_for_tests() -> None:
    with _LOCK:
        _E.clear()
        _W.clear()
        _S.update(last_mono=None, last_wall=None, resumed_at=0.0, resumes=0, tripped=False)
        _RESUME_HOOKS.clear()
