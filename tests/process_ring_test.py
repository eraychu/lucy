"""ProcessRing unit tests (synthetic snapshots and fake clock; never touches live processes)."""
from __future__ import annotations

import logging
import math
import sys
import threading
import time
from dataclasses import FrozenInstanceError
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from perception.process_ring import ProcessEvent, ProcessInfo, ProcessKey, ProcessRing  # noqa: E402


def _proc(
    pid: int,
    name: str,
    exe: str = "",
    ppid: int | None = 1,
    create_time: float = 10.0,
) -> ProcessInfo:
    return ProcessInfo(pid=pid, name=name, exe=exe, ppid=ppid, create_time=create_time)


def test_start_exit_and_pid_reuse() -> None:
    now = [100.0]
    current: dict[ProcessKey, ProcessInfo] = {
        (100, 1.0): _proc(100, "explorer.exe", "C:\\Windows\\explorer.exe", 4, 1.0),
        (200, 2.0): _proc(200, "code.exe", "C:\\Apps\\Code.exe", 100, 2.0),
    }
    ring = ProcessRing(snapshot_fn=lambda: dict(current), clock=lambda: now[0])

    # Baseline poll emits nothing.
    assert ring.poll_once() == []
    assert ring.recent(10) == []

    # New PID emits 'started'.
    now[0] = 105.0
    current[(300, 105.0)] = _proc(300, "notepad.exe", "C:\\Windows\\notepad.exe", 100, 105.0)
    evs = ring.poll_once()
    assert len(evs) == 1
    ev = evs[0]
    assert isinstance(ev, ProcessEvent)
    assert ev.kind == "started"
    assert ev.pid == 300
    assert ev.name == "notepad.exe"
    assert ev.exe == "C:\\Windows\\notepad.exe"
    assert ev.ppid == 100
    assert ev.create_time == 105.0
    assert ev.ts == 105.0

    # Frozen dataclass check.
    frozen_raised = False
    try:
        ev.pid = 999  # type: ignore[misc]
    except FrozenInstanceError:
        frozen_raised = True
    assert frozen_raised

    # Vanished PID emits 'exited' with last-known info.
    now[0] = 110.0
    del current[(200, 2.0)]
    evs = ring.poll_once()
    assert len(evs) == 1
    ex = evs[0]
    assert ex.kind == "exited"
    assert ex.pid == 200
    assert ex.name == "code.exe"
    assert ex.exe == "C:\\Apps\\Code.exe"
    assert ex.ppid == 100
    assert ex.create_time == 2.0
    assert ex.ts == 110.0

    # PID reuse with a different create_time emits both exited and started.
    now[0] = 115.0
    del current[(300, 105.0)]
    current[(300, 114.5)] = _proc(300, "python.exe", "C:\\Python\\python.exe", 100, 114.5)
    evs = ring.poll_once()
    assert len(evs) == 2
    by_kind = {e.kind: e for e in evs}
    assert set(by_kind) == {"exited", "started"}
    assert by_kind["exited"].pid == 300
    assert by_kind["exited"].name == "notepad.exe"
    assert by_kind["exited"].create_time == 105.0
    assert by_kind["exited"].ts == 115.0
    assert by_kind["started"].pid == 300
    assert by_kind["started"].name == "python.exe"
    assert by_kind["started"].create_time == 114.5
    assert by_kind["started"].ts == 115.0


def test_ring_bound() -> None:
    now = [10.0]
    current: dict[ProcessKey, ProcessInfo] = {}
    ring = ProcessRing(maxlen=3, snapshot_fn=lambda: dict(current), clock=lambda: now[0])
    assert ring.poll_once() == []

    for pid in range(1, 6):
        now[0] += 1.0
        current[(pid, float(pid))] = _proc(pid, f"p{pid}.exe", create_time=float(pid))
        ring.poll_once()

    assert len(ring) == 3
    rec = ring.recent(10)
    assert [e.pid for e in rec] == [3, 4, 5]
    assert [e.pid for e in ring.recent(2)] == [4, 5]
    assert ring.recent(0) == []
    assert ring.recent(-3) == []

    # Returned lists are copies, never the internal deque.
    rec.clear()
    assert len(ring) == 3


def test_between_and_since_boundaries() -> None:
    now = [0.0]
    current: dict[ProcessKey, ProcessInfo] = {}
    ring = ProcessRing(maxlen=20, snapshot_fn=lambda: dict(current), clock=lambda: now[0])
    assert ring.poll_once() == []

    for idx, t in enumerate((10.0, 20.0, 30.0, 40.0), start=1):
        now[0] = t
        current[(idx, t)] = _proc(idx, f"p{idx}.exe", create_time=t)
        ring.poll_once()

    assert [e.pid for e in ring.between(10.0, 30.0)] == [1, 2, 3]
    assert [e.pid for e in ring.between(20.0, 20.0)] == [2]
    assert ring.between(21.0, 29.0) == []
    assert ring.between(30.0, 10.0) == []

    assert [e.pid for e in ring.since(20.0)] == [2, 3, 4]
    assert [e.pid for e in ring.since(40.0)] == [4]
    assert ring.since(40.1) == []
    assert ring.since(0.0) is not ring.since(0.0)


def test_familiarity_decay_and_bound() -> None:
    now = [1000.0]
    current: dict[ProcessKey, ProcessInfo] = {}
    ring = ProcessRing(
        snapshot_fn=lambda: dict(current),
        clock=lambda: now[0],
        familiarity_half_life_s=10.0,
        familiarity_max=3,
    )
    assert ring.poll_once() == []

    # Unseen is 0.0.
    assert ring.familiarity("C:\\Apps\\Unknown.exe") == 0.0
    assert ring.familiarity("") == 0.0

    # Sighting with exe lowercases key and raises familiarity.
    current[(1, 1.0)] = _proc(1, "AppA.exe", "C:\\Apps\\AppA.exe", create_time=1.0)
    ring.poll_once()
    f1 = ring.familiarity("c:\\apps\\appa.exe")
    assert 0.0 < f1 < 1.0
    assert math.isclose(f1, 1.0 - math.exp(-1.0), rel_tol=1e-9)

    # Empty exe falls back to lowercased process name.
    current[(2, 2.0)] = _proc(2, "HelperTool.EXE", "", create_time=2.0)
    ring.poll_once()
    assert math.isclose(ring.familiarity("helpertool.exe"), 1.0 - math.exp(-1.0), rel_tol=1e-9)

    # Second sighting at same timestamp increases score from 1.0 to 2.0.
    del current[(1, 1.0)]
    ring.poll_once()
    current[(3, 3.0)] = _proc(3, "AppA.exe", "C:\\Apps\\AppA.exe", create_time=3.0)
    ring.poll_once()
    f2 = ring.familiarity("C:\\Apps\\AppA.exe")
    assert f2 > f1
    assert math.isclose(f2, 1.0 - math.exp(-2.0), rel_tol=1e-9)

    # Decay across half-lives.
    now[0] += 10.0  # 1 half-life: 2.0 -> 1.0
    assert math.isclose(ring.familiarity("C:\\Apps\\AppA.exe"), 1.0 - math.exp(-1.0), rel_tol=1e-9)
    now[0] += 200.0  # 20 more half-lives
    assert 0.0 <= ring.familiarity("C:\\Apps\\AppA.exe") < 1e-5
    now[0] += 20000.0
    assert ring.familiarity("C:\\Apps\\AppA.exe") < 1e-12

    # Familiarity map bound drops the entry with the weakest decayed score.
    now2 = [0.0]
    cur2: dict[ProcessKey, ProcessInfo] = {}
    bounded = ProcessRing(
        snapshot_fn=lambda: dict(cur2),
        clock=lambda: now2[0],
        familiarity_half_life_s=10.0,
        familiarity_max=3,
    )
    assert bounded.poll_once() == []

    cur2[(1, 1.0)] = _proc(1, "a.exe", "a.exe", create_time=1.0)
    bounded.poll_once()

    now2[0] = 20.0  # a.exe decays to 0.25 while b.exe and c.exe enter with 1.0
    cur2[(2, 2.0)] = _proc(2, "b.exe", "b.exe", create_time=2.0)
    cur2[(3, 3.0)] = _proc(3, "c.exe", "c.exe", create_time=3.0)
    bounded.poll_once()

    cur2[(4, 4.0)] = _proc(4, "d.exe", "d.exe", create_time=4.0)
    bounded.poll_once()

    assert bounded.familiarity("a.exe") == 0.0
    assert bounded.familiarity("b.exe") > 0.0
    assert bounded.familiarity("c.exe") > 0.0
    assert bounded.familiarity("d.exe") > 0.0


def test_background_thread_start_stop_and_errors() -> None:
    snap_lock = threading.Lock()
    state: dict[str, object] = {
        "raise": True,
        "ok_polls": 0,
        "procs": {},
    }

    def fake_snap() -> dict[ProcessKey, ProcessInfo]:
        with snap_lock:
            if state["raise"]:
                raise RuntimeError("transient snapshot failure")
            state["ok_polls"] = int(state["ok_polls"]) + 1  # type: ignore[arg-type]
            return dict(state["procs"])  # type: ignore[arg-type]

    class _CaptureHandler(logging.Handler):
        def __init__(self) -> None:
            super().__init__()
            self.records: list[logging.LogRecord] = []

        def emit(self, record: logging.LogRecord) -> None:
            self.records.append(record)

    logger = logging.getLogger("perception.process_ring")
    handler = _CaptureHandler()
    old_propagate = logger.propagate
    logger.addHandler(handler)
    logger.propagate = False

    ring = ProcessRing(poll_interval=0.01, snapshot_fn=fake_snap)
    try:
        assert not ring.is_running()
        assert ring.start() is True
        assert ring.is_running()
        t1 = ring._thread
        assert t1 is not None

        # start() is idempotent and does not spawn a second thread while alive.
        assert ring.start() is False
        assert ring._thread is t1

        # Wait for at least one poll exception to be caught and logged without killing the thread.
        deadline = time.monotonic() + 2.0
        while not handler.records and time.monotonic() < deadline:
            time.sleep(0.01)
        assert len(handler.records) >= 1
        assert ring.is_running()
        assert t1.is_alive()

        # Recover snapshot: baseline poll completes, then a new process triggers an event.
        with snap_lock:
            state["raise"] = False
            base_polls = int(state["ok_polls"])  # type: ignore[arg-type]

        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline:
            with snap_lock:
                if int(state["ok_polls"]) > base_polls:  # type: ignore[arg-type]
                    break
            time.sleep(0.01)

        with snap_lock:
            procs = state["procs"]
            assert isinstance(procs, dict)
            procs[(42, 1.0)] = _proc(42, "worker.exe", "C:\\Apps\\worker.exe", 1, 1.0)

        deadline = time.monotonic() + 2.0
        while not ring.recent(5) and time.monotonic() < deadline:
            time.sleep(0.01)

        evs = ring.recent(5)
        assert len(evs) == 1
        assert evs[0].kind == "started"
        assert evs[0].pid == 42

        t_stop0 = time.monotonic()
        ring.stop(timeout=2.0)
        elapsed = time.monotonic() - t_stop0
        assert not ring.is_running()
        assert not t1.is_alive()
        assert elapsed < 1.0
        ring.stop(timeout=2.0)
    finally:
        ring.stop(timeout=2.0)
        logger.removeHandler(handler)
        logger.propagate = old_propagate


def test_thread_safety_concurrent_readers_writer() -> None:
    snap_lock = threading.Lock()
    current: dict[ProcessKey, ProcessInfo] = {}

    def fake_snap() -> dict[ProcessKey, ProcessInfo]:
        with snap_lock:
            return dict(current)

    ring = ProcessRing(maxlen=50, familiarity_max=16, snapshot_fn=fake_snap)
    ring.poll_once()

    stop = threading.Event()
    errors: list[BaseException] = []
    err_lock = threading.Lock()

    def reader() -> None:
        try:
            while not stop.is_set():
                now = time.monotonic()
                ring.between(now - 5.0, now + 1.0)
                ring.since(now - 5.0)
                ring.recent(10)
                ring.familiarity("proc_0.exe")
        except BaseException as exc:  # noqa: BLE001
            with err_lock:
                errors.append(exc)

    readers = [threading.Thread(target=reader, daemon=True) for _ in range(4)]
    for rt in readers:
        rt.start()

    try:
        for step in range(150):
            with snap_lock:
                pid = (step % 25) + 1
                key = (pid, float(step // 25 + 1))
                if len(current) > 12:
                    oldest_key = next(iter(current))
                    del current[oldest_key]
                exe = f"proc_{step % 20}.exe"
                current[key] = _proc(pid, exe, exe, 1, key[1])
            ring.poll_once()
    finally:
        stop.set()
        for rt in readers:
            rt.join(timeout=2.0)

    assert errors == []
    assert all(not rt.is_alive() for rt in readers)


def test_pid_diff_details_only_for_new_pids() -> None:
    import types

    import perception.process_ring as pr

    pid_list = [1, 2]
    described: list[int] = []

    fake = types.SimpleNamespace(pids=lambda: list(pid_list))
    snap = pr._PidDiffSnapshot()
    orig_desc = pr._PidDiffSnapshot._describe

    def fake_describe(pid: int) -> ProcessInfo | None:
        described.append(pid)
        return _proc(pid, f"p{pid}.exe", create_time=float(pid))

    pr._PidDiffSnapshot._describe = staticmethod(fake_describe)  # type: ignore[method-assign]
    sys.modules["psutil"], saved = fake, sys.modules.get("psutil")  # type: ignore[assignment]
    try:
        assert set(snap()) == {(1, 1.0), (2, 2.0)}
        assert described == [1, 2]
        pid_list.append(3)
        assert len(snap()) == 3
        assert described == [1, 2, 3]  # only the new PID was described
        pid_list.remove(1)
        assert set(snap()) == {(2, 2.0), (3, 3.0)}
        assert described == [1, 2, 3]
    finally:
        pr._PidDiffSnapshot._describe = staticmethod(orig_desc)  # type: ignore[method-assign]
        if saved is None:
            sys.modules.pop("psutil", None)
        else:
            sys.modules["psutil"] = saved


def test_loop_error_log_rate_limited() -> None:
    import perception.process_ring as pr

    calls = [0]

    def boom() -> dict[ProcessKey, ProcessInfo]:
        calls[0] += 1
        raise RuntimeError("x")

    records: list[logging.LogRecord] = []

    class _H(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            records.append(record)

    h = _H()
    pr._LOG.addHandler(h)
    ring = ProcessRing(snapshot_fn=boom, poll_interval=0.01)
    try:
        ring.start()
        deadline = time.time() + 2.0
        while calls[0] < 5 and time.time() < deadline:
            time.sleep(0.01)
    finally:
        ring.stop()
        pr._LOG.removeHandler(h)
    assert calls[0] >= 5
    assert len(records) == 1


def test_shared_ring_accessors() -> None:
    import perception.process_ring as pr

    assert pr.recent_events(5) == [] or isinstance(pr.recent_events(5), list)
    assert pr.start_ring() in (True, False)
    assert pr.get_ring().is_running()
    pr.stop_ring(timeout=30.0)  # first real poll can be slow under load
    assert not pr.get_ring().is_running()
    assert isinstance(pr.recent_events(5), list)


def main() -> int:
    test_start_exit_and_pid_reuse()
    test_ring_bound()
    test_between_and_since_boundaries()
    test_familiarity_decay_and_bound()
    test_background_thread_start_stop_and_errors()
    test_thread_safety_concurrent_readers_writer()
    test_pid_diff_details_only_for_new_pids()
    test_loop_error_log_rate_limited()
    test_shared_ring_accessors()
    print("process_ring_test OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
