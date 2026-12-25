"""lucy_drive state file lives outside %TEMP% (A8) and stop() finds Lucy by cmdline when the state is lost."""
from __future__ import annotations

import contextlib
import ctypes
import http.client
import io
import os
import sys
import tempfile
from ctypes import wintypes
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="lucy_drive_state_"))
os.environ["LUCY_DRIVE_STATE"] = str(TMP / "state.json")
sys.path.insert(0, str(ROOT / "tools"))

import lucy_drive as drive  # noqa: E402

FAILS: list[str] = []


def check(name: str, cond: bool) -> None:
    print(f"[{'PASS' if cond else 'FAIL'}] {name}")
    if not cond:
        FAILS.append(name)


drive._save({"pid": 4242, "off": 7})
check("save/load roundtrip", drive._load() == {"pid": 4242, "off": 7})
os.environ.pop("LUCY_DRIVE_STATE")
import importlib  # noqa: E402

default = importlib.reload(drive).STATE
check("default state path is under repo logs/, not temp", Path(default) == ROOT / "logs" / "lucy_drive_state.json")
os.environ["LUCY_DRIVE_STATE"] = str(TMP / "state.json")
importlib.reload(drive)


class _Cp1254Console:
    encoding = "cp1254"

    def write(self, text: str) -> int:
        text.encode(self.encoding)
        return len(text)

    def flush(self) -> None:
        pass


try:
    with contextlib.redirect_stdout(_Cp1254Console()):
        drive._show(["[WARNING] simulated Unicode arrow →"])
    _console_safe = True
except UnicodeEncodeError:
    _console_safe = False
check("driver log output replaces characters unsupported by Windows console encoding", _console_safe)

with patch.object(drive, "_http", side_effect=http.client.IncompleteRead(b"partial")):
    check("incomplete health responses are not readiness", not drive._health_ok())


def _owner(hwnd, owner):
    if hwnd == 1:
        raise OSError("window disappeared")
    ctypes.cast(owner, ctypes.POINTER(wintypes.DWORD)).contents.value = 4242 if hwnd in (3, 4) else 999
    return 10


def _enum_windows(callback, lparam):
    return all(callback(hwnd, lparam) for hwnd in range(1, 5))


_user32 = Mock(EnumWindows=Mock(side_effect=_enum_windows), GetWindowThreadProcessId=Mock(side_effect=_owner),
               IsWindowVisible=Mock(side_effect=lambda hwnd: hwnd != 3))
with patch.object(drive.sys, "platform", "win32"), \
        patch.object(ctypes, "WinDLL", return_value=_user32, create=True) as _dll, \
        patch.object(ctypes, "WINFUNCTYPE", return_value=lambda callback: callback, create=True):
    check("visible window probe skips inaccessible and hidden windows and matches the PID", drive._window_ok(4242))
    _dll.assert_called_once_with("user32", use_last_error=True)
    check("visible windows of other processes are not readiness", not drive._window_ok(7777))
    _dll.side_effect = OSError("private DLL unavailable")
    check("DLL load errors are not readiness", not drive._window_ok(4242))

killed: list[str] = []


class _R:
    pass


drive.subprocess.run = lambda cmd, **kw: killed.append(cmd[2]) or _R()
drive._find_lucy_pids = lambda: [999]

drive._pid_alive = lambda pid: True
drive.stop()
check("live state pid is stopped", killed == ["4242"])
killed.clear()
drive._pid_alive = lambda pid: False
drive.stop()
check("dead state pid -> cmdline fallback", killed == ["999"])
killed.clear()
os.remove(TMP / "state.json")
drive.stop()
check("missing state -> cmdline fallback", killed == ["999"])

# Slot tool bug (2026-11-23): system.log rotating mid-window emptied the reader's copy.
drive.LOG = str(TMP / "system.log")
Path(drive.LOG).write_text("[2026-11-23 10:00:00.000] [INFO] [x] old\n", encoding="utf-8")
off = drive._size()
with open(drive.LOG, "a", encoding="utf-8") as f:
    f.write("[2026-11-23 10:00:01.000] [INFO] [x] before-rotate\n  cont\n")
os.replace(drive.LOG, drive.LOG + ".1")
Path(drive.LOG).write_text("[2026-11-23 10:00:02.000] [INFO] [x] after-rotate\n", encoding="utf-8")
lines, new_off = drive._read_from(off)
check("rotation: tail of .1 then current file", lines == ["[2026-11-23 10:00:01.000] [INFO] [x] before-rotate", "  cont",
                   "[2026-11-23 10:00:02.000] [INFO] [x] after-rotate"])
check("rotation: offset is the current file's size", new_off == drive._size())
os.replace(drive.LOG + ".1", drive.LOG + ".2")
Path(drive.LOG + ".1").write_text("[2026-11-23 10:00:01.500] [INFO] [x] mid\n", encoding="utf-8")
since = drive._read_since("2026-11-23 10:00:01")
check("read_since spans several rotations, by time", [ln.split("] ")[-1] for ln in since]
      == ["before-rotate", "  cont", "mid", "after-rotate"])

# 2026-12-12: a driven copy writes (and the driver reads) its logs under its own root, never the repo's logs/.
_keep = (drive.LOG, drive.STATE, drive._slot_guard, drive._isolated_root, drive._start_deaf, drive._read_from,
         drive.subprocess.Popen, drive.time, drive._health_ok, drive._window_ok)
_real_health_ok = drive._health_ok
_seen: dict = {}
_clock = {"now": 0.0, "sleeps": []}


class _FakeClock:
    @staticmethod
    def time() -> float:
        return _clock["now"]

    @staticmethod
    def sleep(sec: float) -> None:
        _clock["sleeps"].append(sec)
        _clock["now"] += sec


class _FakeProc:
    def __init__(self, pid: int = 4243, die_at: float | None = None, exit_code: int = 0) -> None:
        self.pid = pid
        self.die_at = die_at
        self.exit_code = exit_code
        self.polls = 0
        self.terminated = 0
        self.killed = 0
        self._stopped = False

    def poll(self):
        self.polls += 1
        if self._stopped:
            return self.exit_code
        if self.die_at is not None and _clock["now"] >= self.die_at:
            return self.exit_code
        return None

    def terminate(self):
        self.terminated += 1
        self._stopped = True

    def kill(self):
        self.killed += 1
        self._stopped = True

    def wait(self, timeout=None):
        rc = self.poll()
        if rc is not None:
            return rc
        raise drive.subprocess.TimeoutExpired("fake child", timeout)


_procs: list[_FakeProc] = []
_spawns: list[dict] = []
_ready_line = ["[2026-12-12 10:00:00.000] [INFO] Sesli mod aktif"]


def _fake_popen(cmd, **kw):
    _seen["env"] = kw["env"]
    proc = _procs.pop(0) if _procs else _FakeProc()
    _spawns.append({"cmd": cmd, "pid": proc.pid})
    return proc


def _reset(procs: list[_FakeProc] | None = None, lines=None) -> None:
    _clock["now"] = 0.0
    _clock["sleeps"].clear()
    _spawns.clear()
    _procs[:] = list(procs or [])
    _seen.clear()
    drive._read_from = lines or (lambda off: (_ready_line, off))


def _run_start(**kw):
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out):
            pid = drive.start(**kw)
        return pid, None, out.getvalue()
    except SystemExit as exc:
        return None, exc.code, out.getvalue()


drive.STATE = str(TMP / "state_start.json")
drive._slot_guard = lambda: None
drive._start_deaf = lambda root: None
drive.subprocess.Popen = _fake_popen
drive.time = _FakeClock
drive._health_ok = lambda: True
drive._window_ok = lambda pid: True
_own_root = str(TMP / "own" / "data")
drive._isolated_root = lambda: _own_root
os.environ.pop("JARVIS_DATA_ROOT", None)
os.environ.pop("JARVIS_LOG_DIR", None)
_reset()
pid, err, _out = _run_start(dev=True)
check("healthy startup: readiness + alive through 8 s greeting returns the pid",
      err is None and pid == 4243 and _clock["now"] >= 8 and len(_spawns) == 1)
check("start (driver seeds the root): the copy gets its own JARVIS_LOG_DIR", _seen["env"].get("JARVIS_LOG_DIR") == os.path.join(_own_root, "logs"))
check("start (driver seeds the root): the driver reads that log", drive.LOG == os.path.join(_own_root, "logs", "system.log"))
check("start: log_dir is kept in the state file", drive._load().get("log_dir") == os.path.join(_own_root, "logs"))
drive._use_log_dir(drive._load().get("log_dir"))
check("say/tail/stop pick the copy's log from the state", drive.LOG.startswith(_own_root))
os.environ["JARVIS_DATA_ROOT"] = str(TMP / "slot" / "data")   # c5_slot style: root only, no log dir -> repo logs/
_reset()
pid, err, _out = _run_start()
check("start (root passed, no log dir): the copy keeps the repo logs/", "JARVIS_LOG_DIR" not in _seen["env"]
      and drive.LOG == drive._DEFAULT_LOG and "log_dir" not in drive._load())
os.environ["JARVIS_LOG_DIR"] = str(TMP / "mine" / "logs")      # the rehearsal script: both given
_reset()
pid, err, _out = _run_start()
check("start (root + log dir given): that log dir is used", _seen["env"]["JARVIS_LOG_DIR"] == str(TMP / "mine" / "logs")
      and drive.LOG == os.path.join(str(TMP / "mine" / "logs"), "system.log"))
os.environ.pop("JARVIS_DATA_ROOT", None)
os.environ.pop("JARVIS_LOG_DIR", None)

# A child that dies before readiness must fail immediately with a nonzero exit, not wait 90 s.
_reset(procs=[_FakeProc(pid=5001, die_at=2.0, exit_code=3221225477)], lines=lambda off: ([], off))
pid, err, out = _run_start()
check("early crash: nonzero exit and no pid", err not in (None, 0) and pid is None)
check("early crash: returns early instead of waiting 90 s", _clock["now"] < 90 and _clock["now"] <= 3)
check("early crash: diagnostic has pid and exit code",
      "5001" in out and "3221225477" in out and "exit" in out.lower())
check("early crash: the child is spawned once (no retry)", len(_spawns) == 1)

# Timeout without readiness is a failure even though the child is still alive.
_proc_5002 = _FakeProc(pid=5002)
_reset(procs=[_proc_5002], lines=lambda off: (["[2026-12-12 10:00:00.000] [INFO] starting"], off))
pid, err, out = _run_start()
check("timeout without readiness: nonzero exit and no success pid", err not in (None, 0) and pid is None)
check("timeout without readiness: waited the 90 s readiness window once",
      _clock["now"] == 90 and len(_spawns) == 1)
check("timeout diagnostic has pid and timeout", "5002" in out and "timeout" in out.lower())
check("timeout: child terminated and state pid cleared",
      _proc_5002.terminated + _proc_5002.killed >= 1 and "pid" not in drive._load())

# A child that dies inside the 8 s opening greeting window is not a successful start.
_reset(procs=[_FakeProc(pid=5003, die_at=2.0, exit_code=9)])
pid, err, out = _run_start()
check("greeting-window crash: no success given", err not in (None, 0) and pid is None)
check("greeting-window crash: detected during the greeting window",
      _clock["now"] < 8 and len(_spawns) == 1)
check("greeting-window crash diagnostic has pid and exit code", "5003" in out and "exit code 9" in out)

# Closing with exit code 0 before readiness is still not readiness evidence.
_reset(procs=[_FakeProc(pid=5004, die_at=0.0, exit_code=0)], lines=lambda off: ([], off))
pid, err, out = _run_start()
check("exit 0 before readiness: nonzero failure, not success", err not in (None, 0) and pid is None and len(_spawns) == 1)

# Readiness needs the log line plus health and a visible top-level window of the same pid.
_probe_calls: list[tuple] = []
drive._health_ok = lambda: _probe_calls.append(("health",)) or True
drive._window_ok = lambda pid: _probe_calls.append(("window", pid)) or True
_reset(procs=[_FakeProc(pid=6001)])
pid, err, out = _run_start()
check("healthy log+health+window startup returns the pid",
      err is None and pid == 6001 and ("health",) in _probe_calls and ("window", 6001) in _probe_calls)

# The log line alone is not readiness: missing health/window fails at 90 s and stops the child.
drive._health_ok = lambda: False
drive._window_ok = lambda pid: False
_proc_6002 = _FakeProc(pid=6002)
_reset(procs=[_proc_6002])
pid, err, out = _run_start()
check("log only without health/window: fails at 90 s and no pid",
      err not in (None, 0) and pid is None and _clock["now"] == 90 and "6002" in out)
check("log only without health/window: child terminated and state pid cleared",
      _proc_6002.terminated + _proc_6002.killed >= 1 and "pid" not in drive._load())

# Health without a visible top-level window is still not readiness.
drive._health_ok = lambda: True
drive._window_ok = lambda pid: False
_proc_6003 = _FakeProc(pid=6003)
_reset(procs=[_proc_6003])
pid, err, out = _run_start()
check("health without window: fails at 90 s and no pid",
      err not in (None, 0) and pid is None and _clock["now"] == 90 and "6003" in out)
check("health without window: child terminated and state pid cleared",
      _proc_6003.terminated + _proc_6003.killed >= 1 and "pid" not in drive._load())

# Probe errors never leak out of the readiness loop; the state pid is cleared on timeout.
_seen_pid_mid_wait: list = []


def _state_watching_lines(off):
    _seen_pid_mid_wait.append(drive._load().get("pid"))
    return (_ready_line, off)


drive._health_ok = _real_health_ok
_proc_6004 = _FakeProc(pid=6004)
_reset(procs=[_proc_6004], lines=_state_watching_lines)
with patch.object(drive, "_http", side_effect=ConnectionRefusedError("health server unavailable")):
    pid, err, out = _run_start()
check("probe errors: loop continues to 90 s timeout without leaking exception",
      err not in (None, 0) and pid is None and _clock["now"] == 90)
check("timeout state pid cleanup: pid was stored while waiting and removed after timeout",
      bool(_seen_pid_mid_wait) and _seen_pid_mid_wait[0] == 6004 and "pid" not in drive._load())


class _SlowProc(_FakeProc):
    def terminate(self):
        self.terminated += 1


class _UnstoppableProc(_SlowProc):
    def kill(self):
        self.killed += 1
        raise PermissionError("fake child cannot be killed")


drive._health_ok = lambda: False
_proc_6005 = _SlowProc(pid=6005)
_reset(procs=[_proc_6005])
pid, err, out = _run_start()
check("timeout: kill follows a grace timeout, and confirmed exit clears the PID",
      err == 1 and _proc_6005.terminated == _proc_6005.killed == 1 and "pid" not in drive._load())
_proc_6006 = _UnstoppableProc(pid=6006)
_reset(procs=[_proc_6006])
pid, err, out = _run_start()
check("timeout: a failed kill and final wait preserve the PID and the error types",
      err == 1 and drive._load().get("pid") == 6006 and "PermissionError" in out and "TimeoutExpired" in out
      and "exit unconfirmed" in out)

(drive.LOG, drive.STATE, drive._slot_guard, drive._isolated_root, drive._start_deaf, drive._read_from,
 drive.subprocess.Popen, drive.time, drive._health_ok, drive._window_ok) = _keep

if FAILS:
    sys.exit(1)
print("OK")
