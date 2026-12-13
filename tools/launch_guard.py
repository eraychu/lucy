"""Launcher guard: decides what `jarvisModel.bat` does after Lucy's process ends (2026-11-29, slice 6a).

Why: the launcher used to loop only on `logs/restart.flag` (admin restart). Any crash left her dead until Eray came
back; for an untouched week that is not acceptable. The bat now calls

    python tools/launch_guard.py after <exit code of run_jarvis3d.py>

and obeys the answer: exit 10 = start her again, exit 0 = stay quit. The guard itself sleeps the back-off.

Decision (engineering, not behaviour):
- `logs/restart.flag` (admin restart from the phone/PC page)  -> restart now.
- exit 0, or the Windows Ctrl+C status                          -> Eray quit her on purpose (farewell, window closed,
                                                                   Ctrl+C twice): stay quit.
- exit 3 (`EXIT_ALREADY_RUNNING`)                               -> another Lucy owns the port/mutex: stay quit (looping
                                                                   would only spin) - unless this launcher itself had just
                                                                   restarted her (the dead process may still hold the port
                                                                   for a moment): then retry with the back-off.
- anything else (traceback, native crash, killed, brain gave up, `EXIT_BRAIN_GAVE_UP`)
                                                                -> crash: leave a trace, back off, restart. A crash that
                                                                   recurs within `QUICK_SEC` of the start extends the
                                                                   back-off 5, 10, 20 ... doubling up to an hour (slice 6h:
                                                                   a bug that crashes every start must not mean 12 starts,
                                                                   12 model loads and 12 start-up calls an hour); a long
                                                                   healthy run resets it. She is never given up on: one
                                                                   try an hour is enough to come back by herself when the
                                                                   cause (network, a full disk) passes.
- `EXIT_HUNG` (5): the liveness watchdog (`core/liveness`) ended a process that was frozen but alive; same crash path.

A start that follows a crash is a QUIET start (`quiet_start()`): the guard records when it released the restart
(`due` in `launcher_state.json`) and the new process notes it in `note_start()`. Such a start must not spend a paid model
call just for starting (her opening look, the judgement of cut jobs): a crash loop would pay for every try.

Every decision is one JSON line in `logs/launcher.jsonl` (+ one console line): time, exit code (also hex), uptime,
verdict, streak, delay, why she was asked to quit (`logs/last_quit.json`), whether `crash.log` grew, and the last log
lines. `tools/day_digest.py` reads that file for the daily record. Deliberately no model call.
"""
from __future__ import annotations

import contextlib
import json
import os
import sys
import time
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

EXIT_QUIT = 0
EXIT_ALREADY_RUNNING = 3
EXIT_BRAIN_GAVE_UP = 4
EXIT_HUNG = 5               # the liveness watchdog ended a frozen process (core/liveness)
GUARD_RESTART = 10          # guard's own answer to the bat
GUARD_STOP = 0
CTRL_C_STATUS = 0xC000013A  # STATUS_CONTROL_C_EXIT: the console was interrupted by Eray

QUICK_SEC = 600             # a run shorter than this that crashed counts toward the back-off streak
BACKOFF_BASE = 5.0
BACKOFF_MAX = 3600.0        # slice 6h: was 300 s (12 restarts an hour); a crash loop settles at one try an hour
QUIET_WINDOW_SEC = 900.0    # a start within this long after the guard released a crash restart counts as "after a crash"

LAUNCH_LOG = "launcher.jsonl"
STATE_FILE = "launcher_state.json"
RUN_MARKER = "run_started.json"
QUIT_MARKER = "last_quit.json"
_LOG_KEEP_LINES = 3000
_TAIL_LINES = 12


def logs_dir() -> Path:
    """Where this process's launch-guard files live: the isolated log folder when `JARVIS_LOG_DIR` is set (a driven
    rehearsal copy, `tools/lucy_drive.py`: same rule as `core.data_paths.log_dir`, read straight from the env because
    this module is imported before `core.*` and `data_paths.log_dir()` answers with a scratch dir for the launcher's own
    `tools/launch_guard.py after` process), else the repo `logs/` that the real launcher (`jarvisModel.bat`) owns."""
    v = os.getenv("JARVIS_LOG_DIR")
    if v:
        return Path(v)
    root = os.getenv("JARVIS_DATA_ROOT")   # an automated copy on a private data root (c5 slot / driver) without its own log dir:
    return Path(root) / "logs" if root else BASE_DIR / "logs"   # its run marker must not overwrite the real run's (first-minute R6)


def _logs(root: Path | str | None) -> Path:
    """An explicit `root` (tests) -> `<root>/logs`; none -> `logs_dir()`."""
    return logs_dir() if root is None else Path(root) / "logs"


def _read_json(p: Path) -> dict:
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_json(p: Path, obj: dict) -> None:
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, p)
    except OSError:
        pass


# ---------------------------------------------------------------- run-side helpers (called from Lucy's own process)
def write_run_marker(root: Path | str | None = None, now: float | None = None) -> None:
    """Lucy's process, right after the single-instance check: the guard computes uptime from this."""
    _write_json(_logs(root) / RUN_MARKER, {"pid": os.getpid(), "t": round(time.time() if now is None else now, 1)})


def write_quit_marker(reason: str, root: Path | str | None = None, now: float | None = None) -> None:
    """`lifecycle.request_quit` leaves who asked her to quit, so the trace says why she ended."""
    _write_json(_logs(root) / QUIT_MARKER,
                {"t": round(time.time() if now is None else now, 1), "reason": str(reason or "")[:160]})


_QUIET = [False]


def note_start(root: Path | str | None = None, now: float | None = None) -> bool:
    """Lucy's process, once, right at its start (before `write_run_marker`): did the launcher just restart her after a
    crash / hang? Remembered for this process (`quiet_start()`)."""
    t = time.time() if now is None else float(now)
    st = _read_json(_logs(root) / STATE_FILE)
    due = st.get("due")
    _QUIET[0] = bool(st.get("restart") and st.get("verdict") in ("crash", "already_running_retry")
                     and isinstance(due, (int, float)) and -5.0 <= t - float(due) <= QUIET_WINDOW_SEC)
    with contextlib.suppress(Exception):   # a reconciliation never stops a start
        reconcile_unseen_end(root, t)
    return _QUIET[0]


def _last_trace_t(lp: Path) -> float:
    """`t` of the last readable line in launcher.jsonl (0.0 when there is none): the file is appended in time order. Lines
    are read whole (a crash line carries a long log tail). A non-empty file with no readable line counts as "seen" (inf):
    never invent an unseen end out of a file this code cannot read."""
    try:
        with open(lp, "rb") as fh:
            fh.seek(0, os.SEEK_END)
            size = fh.tell()
            fh.seek(max(0, size - 256_000))
            data = fh.read().decode("utf-8", errors="replace")
    except OSError:
        return 0.0
    if not data.strip():
        return 0.0
    for ln in reversed(data.splitlines()):
        try:
            j = json.loads(ln)
        except ValueError:
            continue
        if isinstance(j, dict) and isinstance(j.get("t"), (int, float)):
            return float(j["t"])
    return float("inf")


def _run_record(prev_pid, prev_start: float) -> dict:
    """Her own record of that run (`core/self_knowledge`: last heartbeat, last start-up stage, how it ended); {} when
    unreadable. Read-only; this process has not opened its own record yet when `note_start` runs."""
    try:
        from core import self_knowledge

        for k in reversed(self_knowledge._kosular()):
            if k.get("pid") == prev_pid and abs(float(k.get("baslangic") or 0.0) - prev_start) < 300.0:
                return k
    except Exception as e:  # noqa: BLE001 - the record is a bonus to the trace line
        print(f"launch_guard: run record unreadable ({type(e).__name__})", file=sys.stderr)
    return {}


def reconcile_unseen_end(root: Path | str | None = None, now: float | None = None) -> dict | None:
    """Lucy's process, once, at its start: did the PREVIOUS run end without the launcher hearing of it? `after` writes a
    line for every exit it sees; when the console is closed the bat dies with it and nobody does (first-minute R4: since
    11-30 every real session ended that way, and `launcher.jsonl` had one line in total). If the previous run marker
    (`run_started.json`) names another pid and no trace line is at or after its start, ONE `unseen_end` line is appended:
    previous pid / start, why she was asked to quit if that is newer than the start, whether `crash.log` grew, and her own
    record's last heartbeat / stage / end. A trace line only; it decides nothing. Returns the line, or None."""
    t = time.time() if now is None else float(now)
    logs = _logs(root)
    prev = _read_json(logs / RUN_MARKER)
    p_start, p_pid = prev.get("t"), prev.get("pid")
    if not isinstance(p_start, (int, float)) or p_pid is None or p_pid == os.getpid():
        return None
    lp = logs / LAUNCH_LOG
    if _last_trace_t(lp) >= float(p_start):
        return None   # the launcher saw it end (or an earlier start already reconciled it)
    rec = {"ts": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t)), "t": round(t, 1), "event": "unseen_end",
           "verdict": "unseen_end", "prev_pid": p_pid, "prev_start": float(p_start)}
    quit_m = _read_json(logs / QUIT_MARKER)
    if quit_m and isinstance(quit_m.get("t"), (int, float)) and quit_m["t"] >= float(p_start):
        rec["quit_reason"] = quit_m.get("reason", "")
        rec["quit_t"] = quit_m["t"]
    state = _read_json(logs / STATE_FILE)
    try:
        crash_size = (logs / "crash.log").stat().st_size
    except OSError:
        crash_size = 0
    rec["crash_log_grew"] = crash_size > int(state.get("crash_size") or 0) if state else False
    run = _run_record(p_pid, float(p_start))
    if run:
        for src, dst in (("nabiz", "last_beat"), ("asama", "phase"), ("nasil", "end")):
            if run.get(src) is not None:
                rec[dst] = run[src]
        if isinstance(run.get("nabiz"), (int, float)):
            rec["uptime_sec"] = round(max(0.0, float(run["nabiz"]) - float(p_start)), 1)
    try:
        logs.mkdir(parents=True, exist_ok=True)
        with open(lp, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except OSError:
        return None
    _trim_log(lp)
    if state:   # `after` compares crash.log with this size: what grew before now belongs to the run reported above
        state["crash_size"] = crash_size
        _write_json(logs / STATE_FILE, state)
    return rec


def quiet_start() -> bool:
    """True for this whole process when it was started right after a crash: no paid model call just for starting.
    False when `note_start` was never called (tests, tools)."""
    return bool(_QUIET[0])


# ---------------------------------------------------------------- decision
def normalize_code(code) -> int:
    """cmd's %ERRORLEVEL% may arrive signed (-1073741510) or unsigned; return the unsigned 32-bit value."""
    try:
        return int(str(code).strip()) & 0xFFFFFFFF
    except (TypeError, ValueError):
        return 1   # unreadable code: treat as a failure, never as a deliberate quit


def classify(code, restart_flag: bool) -> str:
    """-> 'restart_flag' | 'quit' | 'already_running' | 'crash'."""
    if restart_flag:
        return "restart_flag"
    c = normalize_code(code)
    if c in (EXIT_QUIT, CTRL_C_STATUS):
        return "quit"
    if c == EXIT_ALREADY_RUNNING:
        return "already_running"
    return "crash"


def backoff_seconds(streak: int) -> float:
    return float(min(BACKOFF_MAX, BACKOFF_BASE * (2 ** max(0, int(streak) - 1))))


def _tail(path: Path, n: int = _TAIL_LINES, max_bytes: int = 24000) -> list[str]:
    try:
        with open(path, "rb") as fh:
            fh.seek(0, os.SEEK_END)
            size = fh.tell()
            fh.seek(max(0, size - max_bytes))
            lines = fh.read().decode("utf-8", errors="replace").splitlines()
        return [ln[:300] for ln in lines[-n:]]
    except OSError:
        return []


def _trim_log(p: Path) -> None:
    try:
        if p.stat().st_size < 2_000_000:
            return
        lines = p.read_text(encoding="utf-8", errors="replace").splitlines()[-_LOG_KEEP_LINES:]
        p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    except OSError:
        pass


def after(code, root: Path | str | None = None, now: float | None = None, sleep=time.sleep, out=print) -> int:
    """Called by the bat after Lucy's process ended. Returns GUARD_RESTART or GUARD_STOP (after sleeping the back-off)."""
    logs = _logs(root)
    t = time.time() if now is None else float(now)
    flag = logs / "restart.flag"
    flag_on = flag.exists()
    verdict = classify(code, flag_on)
    state = _read_json(logs / STATE_FILE)
    marker = _read_json(logs / RUN_MARKER)
    quit_m = _read_json(logs / QUIT_MARKER)

    # Uptime: only trust a marker written after the previous guard decision (the run that just ended wrote it).
    started = marker.get("t") if isinstance(marker.get("t"), (int, float)) else None
    if started is not None and started < float(state.get("t") or 0):
        started = None
    uptime = round(t - started, 1) if started is not None else None

    crash_log = logs / "crash.log"
    try:
        crash_size = crash_log.stat().st_size
    except OSError:
        crash_size = 0
    crash_grew = crash_size > int(state.get("crash_size") or 0) if state else False

    if verdict == "already_running" and state.get("restart") and t - float(state.get("t") or 0) < 900:
        verdict = "already_running_retry"   # our own restart raced the dead process's port: not a deliberate quit
    streak = int(state.get("streak") or 0)
    delay = 0.0
    action = GUARD_STOP
    if verdict == "restart_flag":
        try:
            flag.unlink()
        except OSError:
            pass
        streak, action = 0, GUARD_RESTART
        delay = 1.0
    elif verdict in ("crash", "already_running_retry"):
        quick = verdict != "crash" or (uptime is not None and uptime < QUICK_SEC)
        streak = streak + 1 if quick else 1
        delay, action = backoff_seconds(streak), GUARD_RESTART
    else:
        streak = 0

    rec = {"ts": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t)), "t": round(t, 1), "event": "exit",
           "code": normalize_code(code), "hex": f"0x{normalize_code(code):08X}", "verdict": verdict,
           "uptime_sec": uptime, "streak": streak, "delay_sec": delay, "restart": action == GUARD_RESTART,
           "crash_log_grew": crash_grew}
    if quit_m and isinstance(quit_m.get("t"), (int, float)) and (started is None or quit_m["t"] >= started):
        rec["quit_reason"] = quit_m.get("reason", "")
    if verdict in ("crash", "already_running_retry"):
        rec["log_tail"] = _tail(logs / "jarvis.log")
        if crash_grew:
            rec["crash_log_tail"] = _tail(crash_log, 8)
    lp = logs / LAUNCH_LOG
    try:
        logs.mkdir(parents=True, exist_ok=True)
        with open(lp, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except OSError:
        pass
    _trim_log(lp)
    _write_json(logs / STATE_FILE, {"t": round(t, 1), "streak": streak, "crash_size": crash_size, "verdict": verdict,
                                     "restart": action == GUARD_RESTART, "delay_sec": delay, "due": round(t + delay, 1)})

    if verdict in ("crash", "already_running_retry"):
        out(f"[launcher] Lucy beklenmedik sekilde kapandi (kod {rec['hex']}, calisma {uptime} sn); "
            f"{delay:.0f} sn sonra yeniden aciliyor. Iz: logs\\{LAUNCH_LOG}")
    elif verdict == "restart_flag":
        out("[launcher] Yeniden baslatma istendi; Lucy yeniden aciliyor.")
    elif verdict == "already_running":
        out("[launcher] Lucy zaten acik (kod 3); tekrar acilmayacak.")
    if action == GUARD_RESTART and delay > 0:
        sleep(delay)
    return action


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) >= 2 and argv[0] == "after":
        try:
            return after(argv[1])
        except Exception as exc:   # noqa: BLE001 - a guard failure must not look like a decision; the bat handles it
            print(f"[launcher] guard hatasi: {type(exc).__name__}: {exc}")
            return 2
    print("usage: launch_guard.py after <exit code>")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
