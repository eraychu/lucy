"""Long-running commands as tracked jobs (Step 5 T5; critic finding on `run_powershell`).

Problem fixed: `subprocess.run(capture_output=True, timeout=45)` killed only powershell.exe; a grandchild
(winget/msbuild) kept the stdout pipe, so the caller blocked until it exited, reported a false failure, and the
orphan was out of the kill switch's reach.

Here a command runs as a `Job`:
- Windows Job Object holds the whole process tree (grandchildren join automatically); `stop()` terminates the
  job (fallback: `taskkill /T`). KILL_ON_JOB_CLOSE is deliberately NOT set: once the root exits, apps it launched
  (`Start-Process notepad`) must survive, and a Lucy crash must not abort an install half-way. Release = close the
  job handle after the root exits. The kill switch (`stop_all`) terminates every live job tree.
- Reader threads copy stdout/stderr into `data/proc_logs/<id>.{out,err}.log` (never block the caller); retention
  keeps the folder under `proc_logs.disk_tavani_mb` (oldest finished logs go first).
- `run_handoff()` waits an engineering wait; a command still running then is NOT killed: the caller gets the
  handle (`id`) and Lucy follows it with process_status / process_output / process_stop (core/arac/surec.py).

External trees (task_engine `proc.run` / `proc.launch`) register with `track()` so the kill switch reaches them.
"""
from __future__ import annotations

import itertools
import re
import os
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from core.jarvis_log import swallowed as _swallowed

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
TAIL_BYTES = 64 * 1024        # engineering limit (ADR-044): in-memory output tail per stream (memory bound)
DRAIN_SEC = 2.0               # engineering limit (ADR-044): wait for pipe readers after the root exits
FINISHED_KEEP = 128           # engineering limit (ADR-044): finished jobs remembered for status (memory bound)
_PID_LIST_MAX = 512           # engineering limit (ADR-044): job pid-list buffer size

RUNNING, FINISHED, STOPPED, KILLED, FAILED = "calisiyor", "bitti", "durduruldu", "acil_durduruldu", "baslamadi"


# ---------------------------------------------------------------- Windows Job Object (ctypes)
_K32 = None   # private kernel32 (created once): restype must never be set on the process-wide `windll.kernel32`


def _kernel32():
    global _K32
    if _K32 is None:
        import ctypes

        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.CreateJobObjectW.restype = ctypes.c_void_p
        k.OpenProcess.restype = ctypes.c_void_p
        _K32 = k
    return _K32


class _WinJob:
    """Thin Job Object wrapper. Any failure leaves `h = 0` and callers fall back to `kill_tree`."""

    def __init__(self) -> None:
        self.h = 0
        if sys.platform != "win32":
            return
        try:
            k = _kernel32()
            self.h = int(k.CreateJobObjectW(None, None) or 0)
        except (OSError, AttributeError):
            self.h = 0

    def assign(self, pid: int) -> bool:
        if not self.h:
            return False
        try:
            import ctypes

            k = _kernel32()
            hp = k.OpenProcess(0x0100 | 0x0001, False, int(pid))   # PROCESS_SET_QUOTA | PROCESS_TERMINATE
            if not hp:
                return False
            try:
                return bool(k.AssignProcessToJobObject(ctypes.c_void_p(self.h), ctypes.c_void_p(hp)))
            finally:
                k.CloseHandle(ctypes.c_void_p(hp))
        except (OSError, AttributeError):
            return False

    def pids(self) -> list[int] | None:
        if not self.h:
            return None
        try:
            import ctypes
            from ctypes import wintypes

            class _List(ctypes.Structure):
                _fields_ = [("assigned", wintypes.DWORD), ("listed", wintypes.DWORD),
                            ("ids", ctypes.c_size_t * _PID_LIST_MAX)]

            buf = _List()
            ok = _kernel32().QueryInformationJobObject(ctypes.c_void_p(self.h), 3,   # BasicProcessIdList
                                                                  ctypes.byref(buf), ctypes.sizeof(buf), None)
            if not ok:
                return None
            return [int(buf.ids[i]) for i in range(min(int(buf.listed), _PID_LIST_MAX))]
        except (OSError, AttributeError):
            return None

    def terminate(self) -> bool:
        if not self.h:
            return False
        try:
            import ctypes

            return bool(_kernel32().TerminateJobObject(ctypes.c_void_p(self.h), 1))
        except (OSError, AttributeError):
            return False

    def close(self) -> None:
        h, self.h = self.h, 0
        if not h:
            return
        try:
            import ctypes

            _kernel32().CloseHandle(ctypes.c_void_p(h))
        except (OSError, AttributeError):
            _swallowed()


def kill_tree(pid: int) -> None:
    """Kill a process and all its descendants (single implementation; `core.task_engine.proc.kill_tree` aliases it)."""
    if not pid:
        return
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/PID", str(int(pid)), "/T", "/F"], capture_output=True,  # noqa: S603,S607
                       creationflags=_NO_WINDOW)
        return
    try:
        os.kill(int(pid), 9)
    except OSError:
        return


def _alive(pid: int) -> bool:
    try:
        import psutil

        p = psutil.Process(int(pid))
        return p.is_running() and p.status() != psutil.STATUS_ZOMBIE
    except Exception:  # noqa: BLE001 — psutil.NoSuchProcess/AccessDenied/ImportError: treat as not alive
        return False


# ---------------------------------------------------------------- logs + retention
def log_dir() -> Path:
    from core.data_paths import data_dir

    return data_dir("JARVIS_PROC_LOGS_DIR", "proc_logs")


def _cap_bytes() -> int:
    try:
        from core import config

        return max(1, int(config.get("proc_logs.disk_tavani_mb"))) * 1024 * 1024
    except (ImportError, KeyError, ValueError, TypeError):
        return 256 * 1024 * 1024


def prune_logs(cap_bytes: int | None = None, keep: set | None = None) -> int:
    """Delete the oldest logs until the folder fits under the disk cap. Logs of live jobs are never removed.
    Returns the number of files removed."""
    cap = _cap_bytes() if cap_bytes is None else int(cap_bytes)
    with _LOCK:
        live = {j.id for j in _JOBS.values() if j.state == RUNNING}
    live |= set(keep or ())
    try:
        files = [p for p in log_dir().glob("*.log") if p.is_file()]
    except OSError:
        return 0
    stats = []
    for p in files:
        try:
            st = p.stat()
        except OSError:
            continue
        stats.append((st.st_mtime, st.st_size, p))
    total = sum(s for _, s, _ in stats)
    removed = 0
    for _, size, p in sorted(stats, key=lambda t: t[0]):
        if total <= cap:
            break
        if p.name.split(".", 1)[0] in live:
            continue
        try:
            p.unlink()
            total -= size
            removed += 1
        except OSError:
            _swallowed()
    return removed


# ---------------------------------------------------------------- job
@dataclass
class Job:
    id: str
    argv: list
    cwd: str
    label: str = ""
    owner: str = "lucy"
    started: float = field(default_factory=time.time)
    ended: float | None = None
    pid: int = 0
    code: int | None = None
    state: str = RUNNING
    reason: str = ""
    out_path: Path | None = None
    err_path: Path | None = None
    _popen: subprocess.Popen | None = field(default=None, repr=False)
    _win: _WinJob | None = field(default=None, repr=False)
    _readers: list = field(default_factory=list, repr=False)
    _tails: dict = field(default_factory=dict, repr=False)
    _done: threading.Event = field(default_factory=threading.Event, repr=False)
    _stopping: tuple | None = field(default=None, repr=False)   # (state, reason) set before a stop terminates

    # -- lifecycle
    def poll(self) -> str:
        p = self._popen
        if self.state == RUNNING and p is not None and p.poll() is not None:
            # A tree a stopper is terminating must not read as a natural finish: the kill switch stops trees on its
            # own thread, so a concurrent poll (status tool, a waiter) can see the exit before `stop` records it.
            with _LOCK:
                stopping = self._stopping
            if stopping is not None:
                self._finish(stopping[0], p.returncode, stopping[1])
            else:
                self._finish(FINISHED, p.returncode)
        return self.state

    def _finish(self, state: str, code: int | None, reason: str = "") -> None:
        with _LOCK:
            if self.state != RUNNING:
                return
            self.state, self.code, self.ended = state, code, time.time()
            self.reason = reason or self.reason
        for th in self._readers:
            th.join(DRAIN_SEC)
        if self._win is not None:
            self._win.close()          # releases (does not kill) anything the root launched and left running
        self._done.set()
        _trim_finished()

    def wait(self, timeout: float | None = None, cancel: threading.Event | None = None) -> bool:
        """Wait until the root process exits (True) or `timeout`/`cancel`/kill switch (False)."""
        t_end = None if timeout is None else time.monotonic() + max(0.0, float(timeout))
        while True:
            if self.poll() != RUNNING:
                self._done.wait(DRAIN_SEC + 1.0)   # another thread may still be draining the readers
                return True
            if cancel is not None and cancel.is_set():
                return False
            if _killed():
                return False
            left = None if t_end is None else t_end - time.monotonic()
            if left is not None and left <= 0:
                return False
            try:
                self._popen.wait(0.1 if left is None else min(0.1, left))
            except subprocess.TimeoutExpired:
                continue
            except (OSError, AttributeError):
                return self.poll() != RUNNING

    def tree_pids(self) -> list[int]:
        """PIDs currently in the job (root + descendants); empty once finished."""
        if self.poll() != RUNNING:
            return []
        pids = self._win.pids() if self._win is not None else None
        if pids is None:
            pids = [self.pid] if _alive(self.pid) else []
            try:
                import psutil

                pids += [c.pid for c in psutil.Process(self.pid).children(recursive=True)]
            except Exception:  # noqa: BLE001 — psutil missing / root gone: root pid only
                _swallowed()
        return sorted(set(pids))

    def stop(self, reason: str = "durduruldu", state: str = STOPPED) -> bool:
        """Terminate the whole tree. True if it was running."""
        if self.poll() != RUNNING:
            return False
        with _LOCK:
            if self._stopping is None:
                self._stopping = (state, reason)
        pids = self.tree_pids()
        if not (self._win is not None and self._win.terminate()):
            kill_tree(self.pid)
        for pid in pids:               # anything that escaped the job (spawned before assignment)
            if pid != self.pid and _alive(pid):
                kill_tree(pid)
        try:
            self._popen.wait(5)
        except (subprocess.TimeoutExpired, OSError, AttributeError):
            _swallowed()
        code = self._popen.returncode if self._popen is not None else None
        self._finish(state, code, reason)
        return True

    # -- output
    def tail(self, stream: str = "out", max_chars: int = 4000) -> str:
        buf = self._tails.get(stream)
        if buf is None:
            return ""
        with _LOCK:
            data = bytes(buf)
        return data.decode("utf-8", "replace")[-max(0, int(max_chars)):] if max_chars else ""

    def head(self, stream: str = "out", max_chars: int = 10000) -> str:
        """First `max_chars` of the stream (from the log file; the tail buffer if the file is gone)."""
        path = self.out_path if stream == "out" else self.err_path
        try:
            if path is not None and path.is_file():
                with open(path, "rb") as fh:
                    return fh.read(max(0, int(max_chars)) * 4).decode("utf-8", "replace")[:max_chars]
        except OSError:
            _swallowed()
        return self.tail(stream, max_chars)

    def summary(self) -> dict:
        st = self.poll()
        end = self.ended or time.time()
        return {"id": self.id, "durum": st, "pid": self.pid, "cikis": self.code, "etiket": self.label,
                "sahip": self.owner, "sure_sn": round(end - self.started, 1), "neden": self.reason,
                "agac": self.tree_pids() if st == RUNNING else []}


def _reader(job: Job, stream: str, pipe, path: Path, cap: int) -> None:
    tail = job._tails[stream]
    written = 0
    truncated = False
    try:
        with open(path, "wb") as fh:
            while True:
                try:
                    chunk = pipe.read(65536)
                except (OSError, ValueError):
                    break
                if not chunk:
                    break
                with _LOCK:
                    tail.extend(chunk)
                    if len(tail) > TAIL_BYTES:
                        del tail[:len(tail) - TAIL_BYTES]
                room = cap - written
                if room > 0:
                    fh.write(chunk[:room])
                    fh.flush()
                    written += min(room, len(chunk))
                if len(chunk) > room and not truncated:
                    fh.write(b"\n[proc_logs: disk tavani asildi, kayit kesildi]\n")
                    fh.flush()
                    truncated = True
    except OSError:
        _swallowed()
    finally:
        try:
            pipe.close()
        except OSError:
            _swallowed()


# ---------------------------------------------------------------- registry
_LOCK = threading.RLock()
_JOBS: dict[str, Job] = {}
_IDS: list = []                    # lazily seeded counter (see `_next_id`)
_TRACKED: dict[int, tuple] = {}    # external trees (task_engine proc.run/launch): pid -> (create_time, label)


def _killed() -> bool:
    try:
        from soul import safety_shield

        return safety_shield.is_killed()
    except ImportError:
        return False


def _next_id() -> str:
    """Job ids stay unique across restarts (Q2): the counter starts after the highest id left in the log folder, so
    an id Lucy remembers from before a restart never names a new, unrelated job. Call with `_LOCK` held."""
    if not _IDS:
        top = 0
        try:
            for p in log_dir().glob("P*.log"):
                m = re.match(r"P(\d+)\.", p.name)   # format parsing of our own file names, not a decision
                if m:
                    top = max(top, int(m.group(1)))
        except OSError:
            _swallowed()
        _IDS.append(itertools.count(top + 1))
    return f"P{next(_IDS[0])}"


def previous_log(job_id: str) -> dict | None:
    """Logs of a job from before a restart (no live handle any more): {'out', 'err', 'mtime'} or None."""
    jid = str(job_id or "").strip().upper()
    if not re.fullmatch(r"P\d+", jid):
        return None
    d = log_dir()
    paths = {s: d / f"{jid}.{s}.log" for s in ("out", "err")}
    if not any(p.is_file() for p in paths.values()):
        return None
    res: dict = {"mtime": 0.0}
    for s, p in paths.items():
        try:
            data = p.read_bytes()[-TAIL_BYTES:] if p.is_file() else b""
            res["mtime"] = max(res["mtime"], p.stat().st_mtime if p.is_file() else 0.0)
        except OSError:
            data = b""
        res[s] = data.decode("utf-8", "replace")
    return res


def _trim_finished() -> None:
    with _LOCK:
        done = [j for j in _JOBS.values() if j.state != RUNNING]
        for j in sorted(done, key=lambda j: j.ended or 0)[:max(0, len(done) - FINISHED_KEEP)]:
            _JOBS.pop(j.id, None)


def start(argv, *, cwd: str | Path, env: dict | None = None, label: str = "", owner: str = "lucy",
          creationflags: int = 0) -> Job:
    """Start `argv` (a list; no shell) as a tracked job. Never raises for a failed start: state FAILED + reason."""
    argv = [str(a) for a in argv]
    with _LOCK:
        jid = _next_id()
    d = log_dir()
    job = Job(id=jid, argv=argv, cwd=str(cwd), label=label or " ".join(argv)[:120], owner=owner,
              out_path=d / f"{jid}.out.log", err_path=d / f"{jid}.err.log")
    job._tails = {"out": bytearray(), "err": bytearray()}
    prune_logs(keep={jid})
    try:   # HARD LIMIT (PLAY_LOOP_DESIGN AM-1): a command whose text sends input / moves the cursor / grabs the foreground
        from perception import anticheat   # is not started while a protected game runs (the text is scanned first, cheap)

        block = anticheat.script_refusal(" ".join(argv), fresh=True)
    except Exception:  # noqa: BLE001 — an unreadable sensor never blocks (the sensor itself never raises)
        block = ""
    if block:
        job.state, job.reason, job.ended = FAILED, block, time.time()
        job._done.set()
        with _LOCK:
            _JOBS[jid] = job
        return job
    # 6l: a tool process never inherits Lucy's API token (nor the pointer to its file) through the environment.
    env = {k: v for k, v in (os.environ if env is None else env).items()
           if k.upper() not in ("JARVIS_API_TOKEN", "JARVIS_API_TOKEN_FILE")}
    try:
        p = subprocess.Popen(argv, cwd=str(cwd), env=env, stdout=subprocess.PIPE,  # noqa: S603 — list, no shell
                             stderr=subprocess.PIPE, stdin=subprocess.DEVNULL, bufsize=0,
                             creationflags=creationflags)
    except (OSError, ValueError) as exc:
        job.state, job.reason, job.ended = FAILED, f"{type(exc).__name__}: {exc}", time.time()
        job._done.set()
        with _LOCK:
            _JOBS[jid] = job
        return job
    job._popen, job.pid = p, p.pid
    win = _WinJob()
    if win.assign(p.pid):
        job._win = win
    else:
        win.close()
    cap = _cap_bytes()
    for stream, pipe, path in (("out", p.stdout, job.out_path), ("err", p.stderr, job.err_path)):
        th = threading.Thread(target=_reader, args=(job, stream, pipe, path, cap), daemon=True,
                              name=f"proc-{jid}-{stream}")
        th.start()
        job._readers.append(th)
    with _LOCK:
        _JOBS[jid] = job
    return job


def run_handoff(argv, *, cwd: str | Path, wait_sec: float, env: dict | None = None, label: str = "",
                owner: str = "lucy", cancel_event: threading.Event | None = None) -> Job:
    """Start and wait up to `wait_sec` (engineering wait). Still running → returned as a live handle (not killed).
    Cancel or kill switch during the wait → the tree is stopped. Kill switch already active → not started."""
    if _killed():
        with _LOCK:
            jid = _next_id()
        job = Job(id=jid, argv=[str(a) for a in argv], cwd=str(cwd), label=label, owner=owner, state=FAILED,
                  reason="acil durdurma etkin; komut başlatılmadı", ended=time.time())
        job._done.set()
        return job
    job = start(argv, cwd=cwd, env=env, label=label, owner=owner)
    if job.state == FAILED:
        return job
    done = job.wait(wait_sec, cancel=cancel_event)
    if not done and ((cancel_event is not None and cancel_event.is_set()) or _killed()):
        job.stop("iptal" if not _killed() else "acil durdurma", state=KILLED if _killed() else STOPPED)
    return job


def get(job_id: str) -> Job | None:
    with _LOCK:
        job = _JOBS.get(str(job_id or "").strip().upper())
    if job is not None:
        job.poll()
    return job


def jobs(active_only: bool = False) -> list[Job]:
    with _LOCK:
        items = list(_JOBS.values())
    for j in items:
        j.poll()
    return [j for j in items if not active_only or j.state == RUNNING]


def stop(job_id: str, reason: str = "durduruldu") -> bool:
    job = get(job_id)
    return bool(job is not None and job.stop(reason))


def _create_time(pid: int) -> float | None:
    try:
        import psutil

        return float(psutil.Process(int(pid)).create_time())
    except Exception:  # noqa: BLE001 — gone / access denied / psutil missing
        return None


def track(pid: int, label: str = "") -> None:
    """Register an external tree for the kill switch. Identity = (pid, create_time): a reused pid is never killed."""
    if not pid:
        return
    ct = _create_time(pid)
    with _LOCK:
        for old in [k for k, (c, _) in _TRACKED.items() if _create_time(k) != c]:
            _TRACKED.pop(old, None)                    # drop exited entries (bounded by live trees)
        if ct is not None:
            _TRACKED[int(pid)] = (ct, label)


def untrack(pid: int) -> None:
    with _LOCK:
        _TRACKED.pop(int(pid or 0), None)


def stop_all(reason: str = "acil durdurma") -> int:
    """Kill switch: terminate every live job tree and every tracked external tree. Returns how many were stopped."""
    n = 0
    for job in jobs(active_only=True):
        try:
            if job.stop(reason, state=KILLED):
                n += 1
        except Exception:  # noqa: BLE001 — one stuck job must not stop the rest from being killed
            _swallowed()
    with _LOCK:
        tracked = list(_TRACKED.items())
        _TRACKED.clear()
    for pid, (ct, _label) in tracked:
        if _create_time(pid) == ct:
            try:
                kill_tree(pid)
                n += 1
            except OSError:
                _swallowed()
    return n


def reset_for_tests() -> None:
    stop_all("test")
    with _LOCK:
        _JOBS.clear()
        _TRACKED.clear()
        _IDS.clear()


__all__ = ["Job", "start", "run_handoff", "get", "jobs", "stop", "stop_all", "track", "untrack", "kill_tree",
           "prune_logs", "log_dir", "previous_log", "RUNNING", "FINISHED", "STOPPED", "KILLED", "FAILED"]
