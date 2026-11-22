"""In-memory ring of recent OS process start/exit events (RAM-only, psutil-backed).

Polls process snapshots on a background daemon thread (or explicitly via ``poll_once``),
diffs ``(pid, create_time)`` keys against the previous snapshot, keeps a bounded ring of
``ProcessEvent`` records, and tracks an exponentially decaying familiarity weight per
executable (never raw counts).
Event timestamps use wall-clock time so they line up with FrameRing frames.
"""
from __future__ import annotations

import logging
import math
import threading
import time
from collections import deque
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Literal
from core import config

MAX_EVENTS = config.get("process_ring.max_events")  # engineering limit (ADR-044)
MAX_FAMILIAR = config.get("process_ring.max_familiar")  # engineering limit (ADR-044)
DEFAULT_POLL_S = config.get("process_ring.poll_sec")  # engineering limit (ADR-044)
FAMILIARITY_HALF_LIFE_S = config.get("process_ring.familiarity_half_life_sec")  # engineering limit (ADR-044)

LOG_MIN_GAP_S = 60.0              # engineering limit: log-spam guard, not behaviour (ADR-044)

_ONE_MINUS_EPS = math.nextafter(1.0, 0.0)
_LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class ProcessInfo:
    pid: int
    name: str
    exe: str
    ppid: int | None
    create_time: float


@dataclass(frozen=True)
class ProcessEvent:
    kind: Literal["started", "exited"]
    pid: int
    name: str
    exe: str
    ppid: int | None
    create_time: float
    ts: float


ProcessKey = tuple[int, float]


def _default_snapshot() -> dict[ProcessKey, ProcessInfo]:
    """Capture current processes via psutil, tolerating transient per-process errors."""
    import psutil

    snap: dict[ProcessKey, ProcessInfo] = {}
    for proc in psutil.process_iter(["pid", "name", "exe", "ppid", "create_time"]):
        try:
            info = getattr(proc, "info", None)
            if not isinstance(info, Mapping):
                continue
            pid = info.get("pid")
            create_time = info.get("create_time")
            if pid is None or create_time is None:
                continue
            pid_int = int(pid)
            ct_float = float(create_time)
            raw_ppid = info.get("ppid")
            ppid = int(raw_ppid) if raw_ppid is not None else None
            snap[(pid_int, ct_float)] = ProcessInfo(
                pid=pid_int,
                name=str(info.get("name") or ""),
                exe=str(info.get("exe") or ""),
                ppid=ppid,
                create_time=ct_float,
            )
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            continue
    return snap


class _PidDiffSnapshot:
    """Default snapshot: ``psutil.pids()`` each poll, details only for new PIDs (P2)."""

    def __init__(self) -> None:
        self._known: dict[int, ProcessInfo] = {}

    @staticmethod
    def _describe(pid: int) -> ProcessInfo | None:
        import psutil

        try:
            proc = psutil.Process(pid)
            with proc.oneshot():
                create_time = float(proc.create_time())
                try:
                    name = proc.name()
                except (psutil.AccessDenied, psutil.ZombieProcess):
                    name = ""
                try:
                    exe = proc.exe()
                except (psutil.AccessDenied, psutil.ZombieProcess):
                    exe = ""
                try:
                    ppid: int | None = proc.ppid()
                except (psutil.AccessDenied, psutil.ZombieProcess):
                    ppid = None
            return ProcessInfo(pid=pid, name=name or "", exe=exe or "", ppid=ppid, create_time=create_time)
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            return None

    def __call__(self) -> dict[ProcessKey, ProcessInfo]:
        import psutil

        pids = set(psutil.pids())
        for pid in [p for p in self._known if p not in pids]:
            del self._known[pid]
        for pid in pids:
            if pid not in self._known:
                info = self._describe(pid)
                if info is not None:
                    self._known[pid] = info
        return {(i.pid, i.create_time): i for i in self._known.values()}


class ProcessRing:
    """Thread-safe bounded ring of process start/exit events and decaying exe familiarity."""

    def __init__(
        self,
        maxlen: int = MAX_EVENTS,
        poll_interval: float = DEFAULT_POLL_S,
        snapshot_fn: Callable[[], Mapping[ProcessKey, ProcessInfo]] | None = None,
        clock: Callable[[], float] = time.time,
        familiarity_half_life_s: float = FAMILIARITY_HALF_LIFE_S,
        familiarity_max: int = MAX_FAMILIAR,
    ) -> None:
        half_life = float(familiarity_half_life_s)
        if half_life <= 0.0:
            raise ValueError("familiarity_half_life_s must be positive")
        self._events: deque[ProcessEvent] = deque(maxlen=max(0, int(maxlen)))
        self._poll_interval = max(0.0, float(poll_interval))
        self._snapshot_fn: Callable[[], Mapping[ProcessKey, ProcessInfo]] = (
            snapshot_fn if snapshot_fn is not None else _PidDiffSnapshot()
        )
        self._last_log_ts = float("-inf")
        self._clock = clock
        self._half_life_s = half_life
        self._familiarity_max = max(0, int(familiarity_max))

        self._lock = threading.Lock()
        self._prev: dict[ProcessKey, ProcessInfo] | None = None
        self._familiarity: dict[str, tuple[float, float]] = {}

        self._thread_lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    @staticmethod
    def _familiarity_key(exe: str, name: str = "") -> str:
        return (exe or name).lower()

    @staticmethod
    def _decayed_score_at(entry: tuple[float, float], now_ts: float, half_life_s: float) -> float:
        score, last_ts = entry
        dt = max(0.0, now_ts - last_ts)
        return score * (0.5 ** (dt / half_life_s))

    def _record_familiarity_locked(self, info: ProcessInfo, ts: float) -> None:
        if self._familiarity_max <= 0:
            return
        key = self._familiarity_key(info.exe, info.name)
        if not key:
            return
        entry = self._familiarity.get(key)
        if entry is None:
            if len(self._familiarity) >= self._familiarity_max:
                weakest_key = min(
                    self._familiarity,
                    key=lambda k: self._decayed_score_at(self._familiarity[k], ts, self._half_life_s),
                )
                del self._familiarity[weakest_key]
            old_score = 0.0
        else:
            old_score = self._decayed_score_at(entry, ts, self._half_life_s)
        self._familiarity[key] = (old_score + 1.0, ts)

    def poll_once(self) -> list[ProcessEvent]:
        """Take one snapshot outside the lock, diff against previous, and append events."""
        snap = dict(self._snapshot_fn())
        ts = float(self._clock())
        events: list[ProcessEvent] = []
        with self._lock:
            if self._prev is None:
                # Baseline poll only records currently running processes without emitting events.
                self._prev = snap
                return events
            prev = self._prev
            for key, info in prev.items():
                if key not in snap:
                    ev = ProcessEvent(
                        kind="exited",
                        pid=info.pid,
                        name=info.name,
                        exe=info.exe,
                        ppid=info.ppid,
                        create_time=info.create_time,
                        ts=ts,
                    )
                    events.append(ev)
                    self._events.append(ev)
            for key, info in snap.items():
                if key not in prev:
                    ev = ProcessEvent(
                        kind="started",
                        pid=info.pid,
                        name=info.name,
                        exe=info.exe,
                        ppid=info.ppid,
                        create_time=info.create_time,
                        ts=ts,
                    )
                    events.append(ev)
                    self._events.append(ev)
                    self._record_familiarity_locked(info, ts)
            self._prev = snap
        return events

    def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                self.poll_once()
            except Exception:  # noqa: BLE001
                now = time.monotonic()
                if now - self._last_log_ts >= LOG_MIN_GAP_S:
                    self._last_log_ts = now
                    _LOG.exception("ProcessRing poll failed")
            if self._stop_event.wait(self._poll_interval):
                break

    def start(self) -> bool:
        """Start the background polling daemon thread (idempotent)."""
        with self._thread_lock:
            if self._thread is not None and self._thread.is_alive():
                return False
            self._stop_event.clear()
            thread = threading.Thread(
                target=self._run_loop,
                name="process-ring",
                daemon=True,
            )
            self._thread = thread
            thread.start()
            return True

    def stop(self, timeout: float = 2.0) -> None:
        """Signal the background polling thread to stop and wait up to ``timeout`` seconds."""
        with self._thread_lock:
            thread = self._thread
            self._stop_event.set()
            if thread is None:
                return
        thread.join(timeout=timeout)
        with self._thread_lock:
            if self._thread is thread and not thread.is_alive():
                self._thread = None

    def is_running(self) -> bool:
        """Return True if the background polling thread is currently alive."""
        with self._thread_lock:
            thread = self._thread
        return thread is not None and thread.is_alive()

    def between(self, t0: float, t1: float) -> list[ProcessEvent]:
        """Return a new list of events with ``t0 <= ts <= t1``."""
        with self._lock:
            return [ev for ev in self._events if t0 <= ev.ts <= t1]

    def since(self, t0: float) -> list[ProcessEvent]:
        """Return a new list of events with ``ts >= t0``."""
        with self._lock:
            return [ev for ev in self._events if ev.ts >= t0]

    def recent(self, n: int = 20) -> list[ProcessEvent]:
        """Return a new list containing up to the ``n`` most recent events."""
        count = int(n)
        if count <= 0:
            return []
        with self._lock:
            items = list(self._events)
        return items[-count:]

    def familiarity(self, exe_or_name: str) -> float:
        """Return decaying familiarity in ``[0, 1)`` at the current clock time."""
        key = (exe_or_name or "").lower()
        if not key:
            return 0.0
        now_ts = float(self._clock())
        with self._lock:
            entry = self._familiarity.get(key)
            if entry is None:
                return 0.0
            decayed = self._decayed_score_at(entry, now_ts, self._half_life_s)
        if decayed <= 0.0:
            return 0.0
        return min(1.0 - math.exp(-decayed), _ONE_MINUS_EPS)

    def __len__(self) -> int:
        with self._lock:
            return len(self._events)


# --- process-wide instance (started at app startup, read via accessors; T5 exposes recent_events) ---
_RING: ProcessRing | None = None
_RING_LOCK = threading.Lock()


def get_ring() -> ProcessRing:
    """Return the shared ring, creating it (not started) on first use."""
    global _RING
    with _RING_LOCK:
        if _RING is None:
            _RING = ProcessRing()
        return _RING


def start_ring() -> bool:
    """Start the shared ring's polling thread (idempotent); independent of omni.enabled."""
    return get_ring().start()


def stop_ring(timeout: float = 2.0) -> None:
    """Stop the shared ring if it exists."""
    with _RING_LOCK:
        ring = _RING
    if ring is not None:
        ring.stop(timeout=timeout)


def recent_events(n: int = 20) -> list[ProcessEvent]:
    """Public read accessor: up to ``n`` most recent start/exit events (empty if never started)."""
    with _RING_LOCK:
        ring = _RING
    return ring.recent(n) if ring is not None else []
