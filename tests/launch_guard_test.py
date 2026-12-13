"""Launcher guard (tools/launch_guard.py, slice 6a): what `jarvisModel.bat` does after Lucy's process ends.

Pins: Eray's deliberate quit (exit 0, Ctrl+C status) stays quit; an admin restart flag restarts at once; anything else
(a traceback exit, a native crash code, the brain giving up) restarts with a growing back-off that a healthy long run
resets; "already running" (exit 3) ends the loop unless the launcher itself had just restarted her; every decision leaves
one readable trace line; the bat's first 27 lines are byte-identical to the version a running console already holds.
No process is started; the back-off sleep is a fake."""
import json
import os
import sys
import tempfile
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="launch_guard_logs_"))

from tools import launch_guard as lg  # noqa: E402

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


class Env:
    def __init__(self):
        self.root = Path(tempfile.mkdtemp(prefix="lg_root_"))
        (self.root / "logs").mkdir()
        self.slept = []
        self.said = []

    def run(self, code, now, started=None, quit_reason=None):
        if started is not None:
            lg.write_run_marker(self.root, now=started)
        if quit_reason:
            lg.write_quit_marker(quit_reason, self.root, now=now - 1)
        return lg.after(code, self.root, now=now, sleep=self.slept.append, out=self.said.append)

    def trace(self):
        p = self.root / "logs" / lg.LAUNCH_LOG
        return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()] if p.exists() else []


def test_classify():
    check(lg.classify(0, False) == "quit", "exit 0 = deliberate quit")
    check(lg.classify(-1073741510, False) == "quit", "signed Ctrl+C status (cmd's %ERRORLEVEL%) = quit")
    check(lg.classify(0xC000013A, False) == "quit", "unsigned Ctrl+C status = quit")
    check(lg.classify(3, False) == "already_running", "exit 3")
    check(lg.classify(1, False) == "crash", "traceback exit = crash")
    check(lg.classify(-1073741819, False) == "crash", "access violation = crash")
    check(lg.classify(4, False) == "crash", "brain gave up = crash")
    check(lg.classify("abc", False) == "crash", "unreadable code is never a quit")
    check(lg.classify(0, True) == "restart_flag" and lg.classify(1, True) == "restart_flag", "the flag wins")


def test_quit_stays_quit():
    e = Env()
    r = e.run(0, 1000.0, started=900.0, quit_reason="Ctrl+C (iki kez)")
    check(r == lg.GUARD_STOP and e.slept == [], "a deliberate quit is not restarted and does not wait")
    t = e.trace()
    check(len(t) == 1 and t[0]["verdict"] == "quit" and t[0]["quit_reason"] == "Ctrl+C (iki kez)", f"trace: {t}")


def test_admin_restart_flag():
    e = Env()
    flag = e.root / "logs" / "restart.flag"
    flag.write_text("admin", encoding="utf-8")
    r = e.run(0, 2000.0, started=1900.0)
    check(r == lg.GUARD_RESTART, "the restart flag restarts (even with exit 0)")
    check(not flag.exists(), "the flag is consumed")
    check(e.slept == [1.0], f"a short pause only: {e.slept}")
    check(e.trace()[0]["verdict"] == "restart_flag", "traced")


def test_crash_restarts_with_backoff_and_trace():
    e = Env()
    (e.root / "logs" / "jarvis.log").write_text("\n".join(f"line {i}" for i in range(30)) + "\nTraceback boom\n",
                                                 encoding="utf-8")
    now = 5000.0
    delays = []
    for n in range(14):   # crashes within a minute of the start, over and over
        e.slept.clear()
        r = e.run(1, now, started=now - 20)
        check(r == lg.GUARD_RESTART, f"crash {n}: restarts")
        delays.append(e.slept[0])
        now += 100
    check(delays[:4] == [5.0, 10.0, 20.0, 40.0], f"back-off grows: {delays}")
    check(lg.BACKOFF_MAX == 3600.0 and max(delays) == lg.BACKOFF_MAX and delays[-1] == lg.BACKOFF_MAX,
          f"a crash loop settles at one try an hour (was 12 an hour): {delays}")
    check(delays[9] == 2560.0 and delays[10] == 3600.0, f"it doubles until the hour: {delays}")
    tr = e.trace()
    check(len(tr) == 14 and all(x["verdict"] == "crash" and x["hex"] == "0x00000001" for x in tr), "every crash is traced")
    check(any("Traceback boom" in ln for ln in tr[-1]["log_tail"]), "the trace carries the last log lines")
    check(any("beklenmedik" in s for s in e.said), "a console line says so")
    # a long healthy run resets the back-off
    e.slept.clear()
    e.run(1, now + 7200, started=now)
    check(e.slept == [5.0], f"after a healthy run the back-off starts over: {e.slept}")


def test_brain_gave_up_and_native_crash():
    e = Env()
    r = e.run(lg.EXIT_BRAIN_GAVE_UP, 100.0, started=50.0)
    check(r == lg.GUARD_RESTART and e.trace()[0]["verdict"] == "crash" and e.trace()[0]["code"] == 4, "gave_up restarts her")
    r = e.run(-1073741819, 9000.0, started=8000.0)
    check(r == lg.GUARD_RESTART and e.trace()[-1]["hex"] == "0xC0000005", f"native crash code kept readable: {e.trace()[-1]}")


def test_already_running():
    e = Env()
    r = e.run(lg.EXIT_ALREADY_RUNNING, 100.0, started=99.0)
    check(r == lg.GUARD_STOP and e.slept == [], "a second launcher does not loop")
    check(e.trace()[0]["verdict"] == "already_running", "traced")
    # our own restart raced the dead process's port: retry, do not give up
    e2 = Env()
    e2.run(1, 100.0, started=50.0)
    e2.slept.clear()
    r = e2.run(lg.EXIT_ALREADY_RUNNING, 130.0, started=129.0)
    check(r == lg.GUARD_RESTART and e2.trace()[-1]["verdict"] == "already_running_retry", "retry after our own restart")
    check(e2.slept and e2.slept[0] >= 5.0, "with back-off")


def test_unknown_uptime_is_not_a_quick_crash():
    e = Env()   # no marker (the run that just ended is an old build that wrote none)
    e.run(1, 100.0)
    e.slept.clear()
    e.run(1, 200.0)
    check(e.slept == [5.0], f"unknown uptime never grows the back-off: {e.slept}")


def test_hung_exit_is_a_crash():
    """Slice 6h: the liveness watchdog ends a frozen process with EXIT_HUNG; the launcher treats it as a crash."""
    check(lg.EXIT_HUNG == 5 and lg.classify(lg.EXIT_HUNG, False) == "crash", "a hung-then-ended process restarts")
    e = Env()
    r = e.run(lg.EXIT_HUNG, 5000.0, started=100.0)   # it had run for a long time: the streak is not a quick one
    check(r == lg.GUARD_RESTART and e.slept == [5.0], f"restarts after the first back-off: {e.slept}")


def test_quiet_start_after_a_crash_only():
    """Slice 6h: a start that follows a crash makes no paid model call just for starting; any other start is ordinary."""
    e = Env()
    lg._QUIET[0] = False
    check(lg.quiet_start() is False, "default: not quiet (tests, tools)")
    e.run(1, 1000.0, started=900.0)   # crash: the guard releases the restart after 5 s
    st = json.loads((e.root / "logs" / lg.STATE_FILE).read_text(encoding="utf-8"))
    check(st["due"] == 1005.0 and st["restart"] and st["verdict"] == "crash", f"the state says when the restart is due: {st}")
    check(lg.note_start(e.root, now=1007.0) is True and lg.quiet_start() is True, "started right after the crash: quiet")
    check(lg.note_start(e.root, now=1005.0 + lg.QUIET_WINDOW_SEC + 60) is False and lg.quiet_start() is False,
          "Eray starting her by hand much later: an ordinary start")
    # a long crash-loop wait (an hour) still counts: the due time, not the decision time, is what matters
    e2 = Env()
    for n in range(12):
        e2.run(1, 2000.0 + n * 100, started=2000.0 + n * 100 - 20)
    st2 = json.loads((e2.root / "logs" / lg.STATE_FILE).read_text(encoding="utf-8"))
    check(st2["delay_sec"] == 3600.0, "the loop has settled at an hour")
    check(lg.note_start(e2.root, now=st2["due"] + 3) is True, "the start after the hour's wait is still a post-crash start")
    # an admin restart (restart flag) and a deliberate quit are not crashes
    e3 = Env()
    (e3.root / "logs" / "restart.flag").write_text("1", encoding="utf-8")
    e3.run(0, 3000.0, started=2900.0)
    check(lg.note_start(e3.root, now=3002.0) is False, "an admin restart is an ordinary start")
    lg._QUIET[0] = False


def test_markers_follow_the_isolated_log_dir():
    """A driven rehearsal copy (`JARVIS_LOG_DIR` set) keeps its run marker, quit marker and launcher state in its own log
    folder; the real launcher's `<repo>/logs` is not touched. No env = the old repo path, byte for byte."""
    saved_env, saved_base = os.environ.get("JARVIS_LOG_DIR"), lg.BASE_DIR
    fake_repo = Path(tempfile.mkdtemp(prefix="lg_repo_"))
    own = Path(tempfile.mkdtemp(prefix="lg_copy_")) / "logs"
    try:
        lg.BASE_DIR = fake_repo
        os.environ["JARVIS_LOG_DIR"] = str(own)
        check(lg.logs_dir() == own, "env set: the copy's own folder")
        lg.write_run_marker(now=100.0)
        lg.write_quit_marker("test", now=101.0)
        check(json.loads((own / "run_started.json").read_text(encoding="utf-8"))["t"] == 100.0, "run marker in the copy's folder")
        check((own / "last_quit.json").exists(), "quit marker in the copy's folder")
        check(not (fake_repo / "logs").exists(), "nothing created in the repo logs/")
        # a copy must not read the real launcher's state (a stale `restart` there would make it a quiet start)
        (fake_repo / "logs").mkdir()
        (fake_repo / "logs" / "launcher_state.json").write_text(
            json.dumps({"t": 1.0, "restart": True, "verdict": "crash", "due": 100.0}), encoding="utf-8")
        check(lg.note_start(now=101.0) is False, "the real launcher's state is not read by a copy")
        lg._QUIET[0] = False
        (own / "launcher_state.json").write_text(
            json.dumps({"t": 1.0, "restart": True, "verdict": "crash", "due": 100.0}), encoding="utf-8")
        check(lg.note_start(now=101.0) is True, "the copy's own state is read")
        lg._QUIET[0] = False
        from core import body_views
        check(body_views._launcher_state_path() == own / "launcher_state.json", "body_views reads the same folder")
        # no env: exactly the old default
        del os.environ["JARVIS_LOG_DIR"]
        check(lg.logs_dir() == fake_repo / "logs", "no env: <repo>/logs")
        lg.write_run_marker(now=200.0)
        check(json.loads((fake_repo / "logs" / "run_started.json").read_text(encoding="utf-8"))["t"] == 200.0,
              "no env: the marker goes to <repo>/logs as before")
        os.environ["JARVIS_LOG_DIR"] = ""
        check(lg.logs_dir() == fake_repo / "logs", "an empty env counts as unset (same as data_paths.log_dir)")
        check(saved_base == ROOT, "the real default root is the repo")
        # first-minute R6: a copy on a private data root WITHOUT its own log dir (a c5 slot) must not use the real run marker
        del os.environ["JARVIS_LOG_DIR"]
        saved_root = os.environ.get("JARVIS_DATA_ROOT")
        os.environ["JARVIS_DATA_ROOT"] = str(fake_repo / "private_root")
        try:
            check(lg.logs_dir() == fake_repo / "private_root" / "logs", "private data root, no log dir: <root>/logs, not the repo's")
            lg.write_run_marker(now=300.0)
            check(json.loads((fake_repo / "logs" / "run_started.json").read_text(encoding="utf-8"))["t"] == 200.0,
                  "the real run marker is not overwritten by a copy")
        finally:
            if saved_root is None:
                os.environ.pop("JARVIS_DATA_ROOT", None)
            else:
                os.environ["JARVIS_DATA_ROOT"] = saved_root
    finally:
        lg.BASE_DIR = saved_base
        lg._QUIET[0] = False
        if saved_env is None:
            os.environ.pop("JARVIS_LOG_DIR", None)
        else:
            os.environ["JARVIS_LOG_DIR"] = saved_env


def test_unseen_end_is_reconciled_once():
    """First-minute R4: a run whose end the launcher never heard (console closed: the bat died with it) leaves ONE line at
    the next start; a run the launcher did see, or one already reconciled, leaves none."""
    e = Env()
    logs = e.root / "logs"
    (logs / "crash.log").write_text("old crash\n", encoding="utf-8")
    other = os.getpid() + 1
    (logs / lg.RUN_MARKER).write_text(json.dumps({"pid": other, "t": 1000.0}), encoding="utf-8")
    lg.write_quit_marker("konsol kapatıldı", e.root, now=1004.0)
    lg._write_json(logs / lg.STATE_FILE, {"t": 500.0, "crash_size": 0, "verdict": "quit", "restart": False})
    lg.note_start(e.root, now=1100.0)
    tr = e.trace()
    check(len(tr) == 1 and tr[0]["verdict"] == "unseen_end", f"one unseen_end line: {tr}")
    r = tr[0]
    check(r["prev_pid"] == other and r["prev_start"] == 1000.0 and r["t"] == 1100.0, f"names the run: {r}")
    check(r["quit_reason"] == "konsol kapatıldı" and r["crash_log_grew"] is True, f"why she was asked, crash.log grew: {r}")
    st = json.loads((logs / lg.STATE_FILE).read_text(encoding="utf-8"))
    check(st["crash_size"] == (logs / "crash.log").stat().st_size and st["verdict"] == "quit",
          "the next `after` does not blame this run for the old crash.log growth; the state is otherwise untouched")
    lg.note_start(e.root, now=1200.0)
    check(len(e.trace()) == 1, "already reconciled: no duplicate")
    # an older quit marker (before the run started) is not this run's reason
    e2 = Env()
    (e2.root / "logs" / lg.RUN_MARKER).write_text(json.dumps({"pid": other, "t": 1000.0}), encoding="utf-8")
    lg.write_quit_marker("eski", e2.root, now=900.0)
    lg.note_start(e2.root, now=1100.0)
    check("quit_reason" not in e2.trace()[0] and e2.trace()[0]["crash_log_grew"] is False, "a stale quit marker is ignored")
    # a run the launcher saw (its `after` line is newer than the run's start): nothing
    e3 = Env()
    e3.run(0, 2000.0, started=1900.0)
    (e3.root / "logs" / lg.RUN_MARKER).write_text(json.dumps({"pid": other, "t": 1900.0}), encoding="utf-8")
    lg.note_start(e3.root, now=2100.0)
    check(len(e3.trace()) == 1 and e3.trace()[0]["verdict"] == "quit", "the launcher saw it end: no unseen_end")
    # the same process's own marker, no marker at all, an unreadable trace: nothing invented
    e4 = Env()
    lg.note_start(e4.root, now=10.0)
    (e4.root / "logs" / lg.RUN_MARKER).write_text(json.dumps({"pid": os.getpid(), "t": 5.0}), encoding="utf-8")
    lg.note_start(e4.root, now=11.0)
    (e4.root / "logs" / lg.RUN_MARKER).write_text(json.dumps({"pid": other, "t": 5.0}), encoding="utf-8")
    (e4.root / "logs" / lg.LAUNCH_LOG).write_text("not json\n", encoding="utf-8")
    lg.note_start(e4.root, now=12.0)
    check((e4.root / "logs" / lg.LAUNCH_LOG).read_text(encoding="utf-8") == "not json\n", "no marker / own pid / unreadable trace: nothing written")
    # a long crash line (log tail) at the end of the trace is read whole, not truncated into "unseen"
    e5 = Env()
    big = {"t": 3000.0, "verdict": "crash", "log_tail": ["x" * 300] * 12}
    (e5.root / "logs" / lg.LAUNCH_LOG).write_text(json.dumps({"t": 100.0}) + "\n" + json.dumps(big) + "\n", encoding="utf-8")
    (e5.root / "logs" / lg.RUN_MARKER).write_text(json.dumps({"pid": other, "t": 2900.0}), encoding="utf-8")
    lg.note_start(e5.root, now=3100.0)
    check(len(e5.trace()) == 2, "a long last line still counts as the launcher's line")


def test_unseen_end_reads_her_own_run_record():
    """The line carries her run record's last heartbeat / stage / how it ended (read-only, from `core/self_knowledge`)."""
    from core import self_knowledge as SK

    e = Env()
    other = os.getpid() + 7
    (e.root / "logs" / lg.RUN_MARKER).write_text(json.dumps({"pid": other, "t": 1000.0}), encoding="utf-8")
    fake = [{"pid": other, "baslangic": 1001.0, "nabiz": 1005.0, "asama": "pencere", "nasil": "konsol_kapatildi"},
            {"pid": other + 1, "baslangic": 1001.0, "nabiz": 9999.0, "asama": "ses"}]
    saved = SK._kosular
    SK._kosular = lambda: fake
    try:
        lg.note_start(e.root, now=1100.0)
    finally:
        SK._kosular = saved
    r = e.trace()[0]
    check(r["last_beat"] == 1005.0 and r["phase"] == "pencere" and r["end"] == "konsol_kapatildi"
          and r["uptime_sec"] == 5.0, f"her record: {r}")


def test_a_copy_reconciles_only_its_own_folder():
    saved_env, saved_base = os.environ.get("JARVIS_LOG_DIR"), lg.BASE_DIR
    fake_repo = Path(tempfile.mkdtemp(prefix="lg_repo2_"))
    own = Path(tempfile.mkdtemp(prefix="lg_copy2_")) / "logs"
    other = os.getpid() + 3
    try:
        lg.BASE_DIR = fake_repo
        (fake_repo / "logs").mkdir()
        (fake_repo / "logs" / lg.RUN_MARKER).write_text(json.dumps({"pid": other, "t": 1.0}), encoding="utf-8")
        os.environ["JARVIS_LOG_DIR"] = str(own)
        own.mkdir(parents=True)
        (own / lg.RUN_MARKER).write_text(json.dumps({"pid": other, "t": 50.0}), encoding="utf-8")
        lg.note_start(now=60.0)
        check((own / lg.LAUNCH_LOG).exists() and not (fake_repo / "logs" / lg.LAUNCH_LOG).exists(),
              "the copy's line is in the copy's folder; the real launcher's trace is untouched")
    finally:
        lg.BASE_DIR = saved_base
        lg._QUIET[0] = False
        if saved_env is None:
            os.environ.pop("JARVIS_LOG_DIR", None)
        else:
            os.environ["JARVIS_LOG_DIR"] = saved_env


def test_bat_prefix_is_unchanged():
    """A running cmd keeps reading the file by byte offset: the part it already passed must stay identical."""
    bat = (ROOT / "jarvisModel.bat").read_bytes()
    marker = b":run\n%PY% run_jarvis3d.py\n"
    check(marker in bat, "the run line is where the old console expects it")
    head = bat[: bat.index(marker) + len(marker)]
    check(head.count(b"\r") == 0 and head.startswith(b"@echo off\ncd /d"), "the head keeps its original bytes (LF)")
    tail = bat[len(head):].decode("utf-8", "replace")
    check("launch_guard.py after %LUCY_EXIT%" in tail and 'if "%GUARD%"=="10" goto run' in tail, "the loop asks the guard")
    check(tail.index("set \"LUCY_EXIT=%ERRORLEVEL%\"") == 0, "the exit code is read on the very next line")
    # first-minute S6: the dependency check asks `find_spec` (no import of six heavy packages), for the same six names, and a
    # missing one still lands on the same message + pause + exit 1
    lines = head.decode("utf-8", "replace").split("\n")
    chk = next(ln for ln in lines if ln.startswith("%PY% -c") and "find_spec" in ln)
    check(all(f"'{n}'" in chk for n in ("PySide6", "fastapi", "uvicorn", "pyaudiowpatch", "faster_whisper", "openai")),
          "the same six packages are checked")
    i = lines.index(chk)
    check(lines[i + 1] == "if errorlevel 1 (" and "Eksik paket var" in lines[i + 2] and lines[i + 3].strip() == "pause"
          and lines[i + 4].strip() == "exit /b 1", "a missing package: same message, pause, exit 1")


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
        print(f"BASLATICI BEKCI TESTI BASARISIZ: {', '.join(failed)} ({PASS} kontrol gecti)")
        return 1
    print(f"BASLATICI BEKCI TESTI GECTI ({PASS} kontrol)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
