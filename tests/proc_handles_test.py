"""Step 5 T5 - long commands as tracked jobs (`core/proc_handles.py`), run_powershell handoff, kill switch, and the
process tools (`core/arac/surec.py`).

Covered: a PowerShell command whose 60 s child keeps running returns a live handle within the wait (no wedge, no
false failure) and `stop_all` kills both; a quick command finishes with its exit code and output; an app the root
launched and left (Start-Process) survives the root's exit (released, not killed); run_powershell result texts
(finished / handed off); kill switch -> every job tree killed; task_engine `proc.run` stops on the kill switch;
pid-reuse safety of tracked trees; log retention under the disk cap (live logs kept) and the per-stream cap;
process tool declarations (okuma / komut, no pid argument) and executors (own ids only).

Real processes: powershell + this Python interpreter sleeping. No network, no winget/pip, no real input.
"""
from __future__ import annotations

import os
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import config.settings  # noqa: E402,F401 — env overrides go after this import (data isolation rule)

os.environ["JARVIS_PROC_LOGS_DIR"] = tempfile.mkdtemp(prefix="lucy_proc_logs_")

import psutil  # noqa: E402

from core import proc_handles as PH  # noqa: E402
from soul import safety_shield  # noqa: E402

RESULTS: list[str] = []
FAILS: list[str] = []
PY = sys.executable.replace("'", "''")


def check(name: str, ok: bool, detail: str = "") -> None:
    RESULTS.append(("OK   " if ok else "FAIL ") + name + ("" if ok else f" -- {detail}"))
    if not ok:
        FAILS.append(name)


def ps(command: str) -> list[str]:
    return ["powershell", "-NoProfile", "-Command", command]


def _sleeper(sec: int) -> str:
    return f"& '{PY}' -c 'import time; time.sleep({sec})'"


def _alive(pid: int) -> bool:
    try:
        p = psutil.Process(pid)
        return p.is_running() and p.status() != psutil.STATUS_ZOMBIE
    except psutil.Error:
        return False


def _gone(pids, within: float = 8.0) -> bool:
    t_end = time.monotonic() + within
    while time.monotonic() < t_end:
        if not any(_alive(p) for p in pids):
            return True
        time.sleep(0.1)
    return False


def _children(pid: int, within: float = 15.0) -> list[int]:
    t_end = time.monotonic() + within
    while time.monotonic() < t_end:
        try:
            kids = [c.pid for c in psutil.Process(pid).children(recursive=True)
                    if "python" in (c.name() or "").lower()]
        except psutil.Error:
            kids = []
        if kids:
            return kids
        time.sleep(0.2)
    return []


def test_handoff_and_stop_all() -> None:
    t0 = time.monotonic()
    job = PH.run_handoff(ps(_sleeper(60)), cwd=ROOT, wait_sec=3.0, label="uzun")
    took = time.monotonic() - t0
    check("60 s child: returns within the wait (not wedged)", took < 8.0, f"{took:.1f}s")
    check("60 s child: handed back as RUNNING, not killed", job.state == PH.RUNNING, job.state)
    kids = _children(job.pid)
    check("child process exists under the root", bool(kids), str(kids))
    tree = job.tree_pids()
    check("job tree holds root + child", job.pid in tree and all(k in tree for k in kids), f"{tree} {kids}")
    n = PH.stop_all("test")
    check("stop_all stopped the job", n >= 1 and job.state == PH.KILLED, f"{n} {job.state}")
    check("stop_all killed root AND child", _gone([job.pid, *kids]), f"{job.pid} {kids}")


def test_quick_finish() -> None:
    job = PH.run_handoff(ps("[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; Write-Output 'merhaba-çğş'; "
                            "Write-Error 'hata-x'; exit 3"), cwd=ROOT, wait_sec=30)
    check("quick command finishes", job.state == PH.FINISHED, job.state)
    check("exit code kept (not proof of success)", job.code == 3, str(job.code))
    check("stdout read from log (utf-8)", "merhaba-çğş" in job.head("out"), job.head("out"))
    check("stderr captured", "hata-x" in job.head("err"), job.head("err")[:200])
    check("logs written under data/proc_logs override",
          job.out_path is not None and job.out_path.parent == PH.log_dir() and job.out_path.is_file(),
          str(job.out_path))


def test_detached_app_survives() -> None:
    script = Path(tempfile.mkdtemp(prefix="lucy_proc_app_")) / "sleep30.py"
    script.write_text("import time\ntime.sleep(30)\n", encoding="utf-8")
    cmd = (f"$p = Start-Process -FilePath '{PY}' -ArgumentList '{script}' "
           f"-WindowStyle Hidden -PassThru; Write-Output $p.Id")
    job = PH.run_handoff(ps(cmd), cwd=ROOT, wait_sec=30)
    out = job.head("out").strip()
    pid = int(out.splitlines()[-1]) if out and out.splitlines()[-1].strip().isdigit() else 0
    try:
        check("root finished", job.state == PH.FINISHED, job.state)
        time.sleep(0.5)
        check("app launched by the root survives the root's exit (released, not killed)", pid and _alive(pid),
              f"{pid} {out!r}")
        check("finished job is not killed by stop_all", PH.stop_all("t") == 0 and _alive(pid), str(pid))
    finally:
        if pid:
            PH.kill_tree(pid)


def test_run_powershell_texts() -> None:
    from tools import local

    r = local.run_powershell("Write-Output 'selam'", timeout=30)
    check("run_powershell finished format kept", r.startswith("[ÇIKIŞ KODU: 0 |") and "selam" in r, r[:200])
    r = local.run_powershell(_sleeper(60), timeout=2)
    check("run_powershell long command -> handed off with job id", r.startswith("[SÜRÜYOR: iş P"), r[:200])
    jid = r.split("iş ", 1)[1].split(" ", 1)[0]
    job = PH.get(jid)
    check("handed-off job is live in the registry", job is not None and job.state == PH.RUNNING, jid)
    if job is not None:
        job.stop("test")
        check("stopped job reports STOPPED", job.state == PH.STOPPED, job.state)


def test_kill_switch() -> None:
    job = PH.start(ps(_sleeper(60)), cwd=ROOT, label="ks")
    kids = _children(job.pid)
    safety_shield.reset_kill_switch()
    try:
        safety_shield.trigger_kill_switch("test")
        check("kill switch kills the job tree", _gone([job.pid, *kids], within=10.0), f"{job.pid} {kids}")
        job.poll()
        check("job marked emergency-stopped", job.state == PH.KILLED, job.state)
        j2 = PH.run_handoff(ps(_sleeper(60)), cwd=ROOT, wait_sec=20)
        check("while the kill switch is set a new run is not started", j2.state == PH.FAILED and not j2.pid,
              j2.state)
    finally:
        safety_shield.reset_kill_switch()
        PH.stop_all("cleanup")


def test_stop_vs_concurrent_poll() -> None:
    """The kill switch stops trees on its own thread; a poll that sees the root exit mid-stop must not record a
    natural finish (FLAKE: "job marked emergency-stopped -- bitti" under suite load). Deterministic: the concurrent
    poll is injected right after the tree dies, before `stop` records its state."""
    job = PH.start(ps(_sleeper(60)), cwd=ROOT, label="yaris")
    real_wait = job._popen.wait

    def wait_then_poll(*a, **k):
        r = real_wait(*a, **k)
        job.poll()                      # the "other thread" polls the exited root first
        return r

    job._popen.wait = wait_then_poll
    try:
        check("stop during a concurrent poll returns True", job.stop("acil durdurma (test)", state=PH.KILLED),
              job.state)
        check("concurrent poll keeps the stop's state (not 'bitti')", job.state == PH.KILLED, job.state)
        check("concurrent poll keeps the stop's reason", "acil" in job.reason, job.reason)
    finally:
        PH.stop_all("cleanup")


def test_task_engine_proc_kill_switch() -> None:
    from core.task_engine import proc

    safety_shield.reset_kill_switch()
    box: dict = {}

    def go():
        box["r"] = proc.run(["{python}", "-c", "import time; time.sleep(60)"], cwd=ROOT, timeout=50)

    th = threading.Thread(target=go, daemon=True)
    th.start()
    t_end = time.monotonic() + 20.0   # engineering timeout: wait on the registration, not a fixed sleep (suite load)
    tracked: list = []
    while time.monotonic() < t_end and not tracked:
        with PH._LOCK:
            tracked = list(PH._TRACKED)
        time.sleep(0.05)
    check("proc.run registers its tree for the kill switch", bool(tracked), str(tracked))
    try:
        safety_shield.trigger_kill_switch("test")
        th.join(15)
        r = box.get("r")
        check("proc.run stops on the kill switch", r is not None and r.cancelled, str(r))
        check("proc.run untracks when done", not any(p in PH._TRACKED for p in tracked), str(PH._TRACKED))
    finally:
        safety_shield.reset_kill_switch()


def test_pid_reuse_safe() -> None:
    PH.track(os.getpid(), "self")
    with PH._LOCK:
        ct, label = PH._TRACKED[os.getpid()]
        PH._TRACKED[os.getpid()] = (ct - 1000.0, label)   # identity of an older process with the same pid
    PH.stop_all("t")
    check("tracked pid with another create_time is never killed", _alive(os.getpid()))


def test_retention() -> None:
    d = Path(tempfile.mkdtemp(prefix="lucy_proc_ret_"))
    old = os.environ["JARVIS_PROC_LOGS_DIR"]
    os.environ["JARVIS_PROC_LOGS_DIR"] = str(d)
    try:
        now = time.time()
        for i in range(6):
            p = d / f"P90{i}.out.log"
            p.write_bytes(b"x" * 1000)
            os.utime(p, (now - 100 + i, now - 100 + i))
        live = PH.Job(id="P900", argv=[], cwd=".")
        with PH._LOCK:
            PH._JOBS["P900"] = live
        removed = PH.prune_logs(cap_bytes=2500)
        left = sorted(p.name for p in d.glob("*.log"))
        check("retention trims under the cap", sum((d / n).stat().st_size for n in left) <= 3500, str(left))
        check("live job's log is kept even if oldest", "P900.out.log" in left, str(left))
        check("oldest finished logs go first", "P901.out.log" not in left and "P905.out.log" in left,
              f"{removed} {left}")
    finally:
        with PH._LOCK:
            PH._JOBS.pop("P900", None)
        os.environ["JARVIS_PROC_LOGS_DIR"] = old

    import io

    job = PH.Job(id="P999", argv=[], cwd=".")
    job._tails = {"out": bytearray(), "err": bytearray()}
    path = d / "cap.log"
    PH._reader(job, "out", io.BytesIO(b"a" * 50), path, 10)
    data = path.read_bytes()
    check("per-stream disk cap truncates with a marker", data.startswith(b"a" * 10) and b"disk tavani" in data
          and len(data) < 50 + 60, repr(data[:80]))
    check("tail still holds the latest output", job.tail("out", 100).endswith("a"), job.tail("out", 5))


def test_tools() -> None:
    from core.arac import surec

    by = {a.ad: a for a in surec.ARACLAR}
    check("process tools declared", set(by) == {"process_status", "process_output", "process_stop", "recent_processes"},
          str(set(by)))
    check("status/output/recent are okuma, stop is komut",
          by["process_status"].etki == by["process_output"].etki == by["recent_processes"].etki == "okuma"
          and by["process_stop"].etki == "komut", str({k: v.etki for k, v in by.items()}))
    check("process_stop takes only an id (no pid)", set(by["process_stop"].sema["properties"]) == {"id"},
          str(by["process_stop"].sema))
    check("sira in the T5 range", all(1400 <= a.sira < 1500 for a in surec.ARACLAR))
    r = by["process_stop"].yurut({"id": "P123456"}, None)
    check("process_stop refuses unknown ids", r.startswith("BULUNAMADI"), r)
    r = by["process_stop"].yurut({"id": str(os.getpid())}, None)
    check("process_stop never stops a raw pid", r.startswith("BULUNAMADI") and _alive(os.getpid()), r)
    job = PH.start(ps("Write-Output 'izlenen'"), cwd=ROOT)
    job.wait(30)
    r = by["process_status"].yurut({"id": job.id}, None)
    check("process_status reports finish + exit code", "BİTTİ" in r and "çıkış kodu 0" in r, r)
    r = by["process_output"].yurut({"id": job.id.lower()}, None)
    check("process_output returns the tail", "izlenen" in r, r)
    r = by["process_stop"].yurut({"id": job.id}, None)
    check("process_stop on a finished job says so", r.startswith("ZATEN BİTMİŞ"), r)
    live = PH.start(ps(_sleeper(60)), cwd=ROOT)
    kids = _children(live.pid)
    r = by["process_stop"].yurut({"id": live.id}, None)
    check("process_stop stops own job tree", r.startswith("DURDURULDU") and _gone([live.pid, *kids]), r)
    r = by["process_status"].yurut({}, None)
    check("process_status lists own jobs", job.id in r and live.id in r, r[:300])

    from perception import process_ring

    ev = process_ring.ProcessEvent(kind="started", pid=4242, name="notepad.exe", exe="C:/x/notepad.exe", ppid=1,
                                   create_time=time.time(), ts=time.time() - 5)
    orig = process_ring.recent_events
    process_ring.recent_events = lambda n=20: [ev]
    try:
        r = by["recent_processes"].yurut({"n": 5}, None)
    finally:
        process_ring.recent_events = orig
    check("recent_processes reads the ring", "notepad.exe" in r and "açıldı" in r and "4242" in r, r)


def test_restart_ids_and_previous_logs() -> None:
    """Q2: ids never repeat after a restart; an old id reads its logs, never a new unrelated job."""
    from core.arac import surec

    by = {a.ad: a for a in surec.ARACLAR}
    d = PH.log_dir()
    (d / "P9000.out.log").write_bytes("eski kurulum bitti\n".encode("utf-8"))
    (d / "P9000.err.log").write_bytes(b"")
    with PH._LOCK:
        PH._IDS.clear()          # simulate a fresh process: the counter is re-seeded from the log folder
    job = PH.start(ps("Write-Output 'yeni'"), cwd=ROOT)
    job.wait(30)
    check("ids continue after the highest logged id", int(job.id[1:]) > 9000, job.id)
    r = by["process_output"].yurut({"id": "P9000"}, None)
    check("old id reads its pre-restart log", r.startswith("ÖNCEKİ OTURUM") and "eski kurulum" in r, r)
    r = by["process_status"].yurut({"id": "p9000"}, None)
    check("old id status says not tracked", r.startswith("ÖNCEKİ OTURUM"), r)
    r = by["process_stop"].yurut({"id": "P9000"}, None)
    check("old id cannot be stopped by handle", r.startswith("İZLENMİYOR"), r)
    check("previous_log rejects non-ids", PH.previous_log("../x") is None and PH.previous_log("P9000") is not None)


def test_killed_not_started() -> None:
    safety_shield.trigger_kill_switch("test-onceden")
    try:
        me = psutil.Process(os.getpid())
        before = {c.pid for c in me.children(recursive=True)}
        job = PH.run_handoff(ps(_sleeper(30)), cwd=ROOT, wait_sec=5)
        check("kill switch active -> command not started", job.state == PH.FAILED and job.pid == 0
              and "acil" in job.reason, f"{job.state} {job.reason}")
        # only this process's own children: parallel suite tests spawn powershell of their own
        names = []
        for c in me.children(recursive=True):
            if c.pid in before:
                continue
            try:
                names.append(c.name().lower())
            except psutil.Error:
                continue
        check("no powershell spawned while killed", "powershell.exe" not in names, str(names))
    finally:
        safety_shield.reset_kill_switch()


def main() -> int:
    if sys.platform != "win32":
        print("SKIP: Windows only")
        return 0
    for fn in (test_handoff_and_stop_all, test_quick_finish, test_detached_app_survives, test_run_powershell_texts,
               test_kill_switch, test_stop_vs_concurrent_poll, test_task_engine_proc_kill_switch, test_pid_reuse_safe,
               test_retention, test_tools,
               test_restart_ids_and_previous_logs, test_killed_not_started):
        try:
            fn()
        except (ImportError, AttributeError, KeyError, TypeError, ValueError, OSError, IndexError, RuntimeError,
                AssertionError) as exc:
            import traceback

            traceback.print_exc()
            check(f"{fn.__name__} crashed", False, f"{type(exc).__name__}: {exc}")
        finally:
            PH.stop_all("cleanup")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    for line in RESULTS:
        print(line)
    print(f"\n{len(RESULTS) - len(FAILS)}/{len(RESULTS)} passed")
    return 1 if FAILS else 0


if __name__ == "__main__":
    raise SystemExit(main())
