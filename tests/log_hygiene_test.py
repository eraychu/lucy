"""Log hygiene for the unattended week (slice 6a): tests can never write to Lucy's real logs, the unbounded logs get
simple size/age rotation, a locked screen no longer floods the log, and her quiet states leave period lines.

No network, no model."""
import json
import os
import subprocess
import sys
import tempfile
import time
import traceback
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="log_hygiene_"))

from core import log_rotate  # noqa: E402

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def tmp():
    return Path(tempfile.mkdtemp(prefix="lh_"))


def test_log_dir_is_never_the_real_one_for_tests():
    """A test run ALONE (no JARVIS_LOG_DIR) used to write into the real logs/. A subprocess started like a test must land
    in a scratch dir and must not leave its marker in the real logs."""
    marker = f"LOGHYG-{uuid.uuid4().hex}"
    code = (
        "import os, sys; sys.path.insert(0, %r)\n"
        "os.environ.pop('JARVIS_LOG_DIR', None); os.environ.pop('JARVIS_REAL_DATA', None)\n"
        "from core import jarvis_log, system_log\n"
        "jarvis_log.setup_logging('t')\n"
        "jarvis_log.get_logger().error(%r)\n"
        "system_log.system_log('error', 't', %r)\n"
        "print('LOGDIR=' + str(jarvis_log.LOG_DIR)); print('SYS=' + str(system_log.LOG_DIR))\n" % (str(ROOT), marker, marker))
    script = Path(tempfile.mkdtemp(prefix="lh_script_")) / "log_probe_test.py"
    script.write_text(code, encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k not in ("JARVIS_LOG_DIR", "JARVIS_REAL_DATA", "JARVIS_DATA_ROOT")}
    env["PYTHONIOENCODING"] = "utf-8"
    r = subprocess.run([sys.executable, str(script)], capture_output=True, text=True, encoding="utf-8", env=env,
                       cwd=str(ROOT), timeout=60)
    out = dict(x.split("=", 1) for x in r.stdout.splitlines() if x.startswith(("LOGDIR=", "SYS=")))
    real = (ROOT / "logs").resolve()
    check(out.get("LOGDIR") and Path(out["LOGDIR"]).resolve() != real and real not in Path(out["LOGDIR"]).resolve().parents,
          f"jarvis_log goes to a scratch dir: {out} {r.stderr[-300:]}")
    check(out.get("SYS") and Path(out["SYS"]).resolve() != real, f"system_log too: {out}")
    for name in ("jarvis.log", "system.log", "swallowed.log"):
        p = real / name
        if p.exists():
            tail = p.read_bytes()[-400_000:].decode("utf-8", "replace")
            check(marker not in tail, f"the marker is not in the real {name}")


def test_data_paths_log_dir_rules():
    from core import data_paths

    old = os.environ.pop("JARVIS_LOG_DIR", None)
    try:
        d = data_paths.log_dir()
        check(Path(d).resolve() != (ROOT / "logs").resolve(), f"a test process gets a scratch dir: {d}")
        os.environ["JARVIS_LOG_DIR"] = str(tmp())
        check(data_paths.log_dir() == Path(os.environ["JARVIS_LOG_DIR"]), "an explicit dir wins")
        os.environ.pop("JARVIS_LOG_DIR")
        os.environ["JARVIS_REAL_DATA"] = "1"
        check(data_paths.log_dir() == ROOT / "logs", "Lucy's own process uses the real logs")
    finally:
        os.environ.pop("JARVIS_REAL_DATA", None)
        if old is not None:
            os.environ["JARVIS_LOG_DIR"] = old


def test_rotate_if_big():
    d = tmp()
    f = d / "x.log"
    f.write_text("a" * 100, encoding="utf-8")
    check(log_rotate.rotate_if_big(f, 1000, 2) is False and f.exists(), "small file untouched")
    for gen in range(4):
        f.write_text(f"gen{gen}" + "b" * 2000, encoding="utf-8")
        check(log_rotate.rotate_if_big(f, 1000, 2) is True and not f.exists(), f"rotated {gen}")
    check((d / "x.log.1").read_text(encoding="utf-8").startswith("gen3"), "newest generation is .1")
    check((d / "x.log.2").read_text(encoding="utf-8").startswith("gen2"), "older is .2")
    check(not (d / "x.log.3").exists(), "only `keep` generations remain")
    check(log_rotate.rotate_if_big(d / "none.log", 10) is False, "a missing file is fine")


def test_prune_and_housekeeping():
    d = tmp()
    now = time.time()
    old = d / "latency_2026-01-01.jsonl"
    new = d / "latency_2026-11-28.jsonl"
    old.write_text("x", encoding="utf-8")
    new.write_text("x", encoding="utf-8")
    os.utime(old, (now - 40 * 86400, now - 40 * 86400))
    (d / "self_loop.jsonl").write_text("s" * 6_100_000, encoding="utf-8")
    (d / "crash.log").write_text("c" * 10, encoding="utf-8")
    res = log_rotate.housekeeping(d, now)
    check(res["pruned"] == 1 and not old.exists() and new.exists(), f"old latency day pruned only: {res}")
    check("self_loop.jsonl" in res["rotated"] and (d / "self_loop.jsonl.1").exists(), f"journal rotated: {res}")
    check((d / "crash.log").exists(), "a small crash.log stays")
    check(log_rotate.housekeeping(d, now) == {"rotated": [], "pruned": 0}, "idempotent")


def test_crash_log_rotates_before_open():
    d = tmp()
    c = d / "crash.log"
    c.write_text("z" * 1_200_000, encoding="utf-8")
    check(log_rotate.rotate_before_open(c) is True and (d / "crash.log.1").exists() and not c.exists(),
          "an oversized crash.log is moved away before it is opened")


def test_omni_capture_error_flood():
    from perception import omni_watch as ow

    lines = []
    ow._log = lambda lvl, msg: lines.append((lvl, msg))
    ow._cap_err.update(key="", n=0, since=0.0, last_log=0.0, suppressed=0)
    exc = OSError("screen grab failed: locked")
    t = 1000.0
    for i in range(200):   # 200 seconds of a locked screen
        ow._capture_failed(exc, now=t + i)
    warns = [m for lvl, m in lines if lvl == "warning"]
    check(len(warns) <= 4, f"200 identical failures log {len(warns)} lines, not 200")
    check(warns[0].startswith("yakalama hatası") and "locked" in warns[0], f"first failure logged at once: {warns[0]}")
    check(any("daha" in w for w in warns[1:]), "later lines carry the suppressed count")
    check(ow._cap_err["n"] >= ow._ERR_BACKOFF_AFTER, "the loop knows to slow down")
    ow._capture_ok(now=t + 200)
    check(lines[-1][0] == "info" and "düzeldi" in lines[-1][1] and ow._cap_err["n"] == 0, f"recovery logged once: {lines[-1]}")
    ow._capture_failed(OSError("other"), now=t + 300)
    check(lines[-1][1].startswith("yakalama hatası") and "other" in lines[-1][1], "a different error is logged at once")
    ow._capture_ok(now=t + 301)


def test_state_periods_and_record():
    from core import listening, mic_switch, state_periods

    log = Path(os.environ["JARVIS_LOG_DIR"]) / "state_periods.jsonl"
    if log.exists():
        log.unlink()
    mic_switch.reset_for_tests() if hasattr(mic_switch, "reset_for_tests") else None
    mic_switch.set_off(True, "sayfa", now=100.0)
    mic_switch.set_off(True, "sayfa", now=105.0)   # no change, no line
    mic_switch.set_off(False, "sayfa", now=160.0)
    listening.reset_for_tests()
    listening.note(False, now=200.0)   # the first report is not a change
    listening.note(True, now=300.0)
    listening.note(False, now=360.0)
    rows = [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()]
    check([(r["kind"], r["on"]) for r in rows] == [("mic", True), ("mic", False), ("sleep", True), ("sleep", False)],
          f"one line per change: {rows}")
    state_periods.note("mic", True, now=400.0)
    check(len(log.read_text(encoding="utf-8").splitlines()) == 5, "note appends")


def test_closing_trace_marker_is_not_written_by_tests():
    from core import lifecycle

    marker = ROOT / "logs" / "last_quit.json"
    before = marker.stat().st_mtime if marker.exists() else None
    lifecycle._reset_for_tests()
    lifecycle.set_quit_callback(lambda: None)
    lifecycle.request_quit("test: must not touch Lucy's real logs")
    lifecycle._reset_for_tests()
    after = marker.stat().st_mtime if marker.exists() else None
    check(before == after, "a test's quit request leaves no marker in the real logs")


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
        print(f"LOG HIJYENI TESTI BASARISIZ: {', '.join(failed)} ({PASS} kontrol gecti)")
        return 1
    print(f"LOG HIJYENI TESTI GECTI ({PASS} kontrol)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
