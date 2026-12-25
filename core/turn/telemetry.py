"""Unified, local-only turn telemetry.

Every record belongs to one root turn and one per-attempt id. Records carry only
allowlisted scalar fields (measurements, enum-like labels, tool names and hashes);
raw prompts, tool arguments, results, paths, external content and secrets are
never accepted by this module. Telemetry measures what happened; it never decides
Lucy's behaviour (ADR-043/044/073).
"""
from __future__ import annotations

import contextlib
import contextvars
import hashlib
import json
import math
import os
import re
import threading
import time
import uuid
from pathlib import Path

from core.turn.request_trace import RequestAttempt

_ROOT: contextvars.ContextVar[str | None] = contextvars.ContextVar("lucy_telemetry_root", default=None)
_ATTEMPT: contextvars.ContextVar[str | None] = contextvars.ContextVar("lucy_telemetry_attempt", default=None)
_COUNTERS: contextvars.ContextVar[ToolCounters | None] = contextvars.ContextVar(
    "lucy_telemetry_counters", default=None)
_REQUESTS: contextvars.ContextVar[RequestAttempt | None] = contextvars.ContextVar(
    "lucy_telemetry_requests", default=None)
_LOCK = threading.Lock()
_EVIDENCE_LOCK = threading.Lock()
_EVIDENCE_SEEN: dict[str, set[str]] = {}
_EVIDENCE_MAX_ROOTS = 256
_EVIDENCE_MAX_PER_ROOT = 4096

_SAFE_STR = re.compile(r"^[A-Za-z0-9_.:/-]{1,80}$")
_STAGES = frozenset({
    "root_start", "root_finish",
    "attempt_start", "attempt_finish",
    "console", "lane_turn", "background_turn",
    "plan", "wait", "mcp_wait", "context_build", "history_build",
    "voice_draft", "voice_draft_decision", "turn_context", "draft_resolution", "sentence_handoff",
    "chat_request",
    "batch_admitted", "batch_intent", "tool_dispatch", "tool_result", "tool_skipped",
    "critic", "recovery", "effect_summary", "journal", "evidence_probe",
})
_FIELDS = frozenset({
    "phase", "kind", "subsystem", "mode", "lane", "route", "outcome", "status",
    "reason", "reason_code", "tool", "tool_hash", "call_hash", "task_id",
    "parent_attempt", "effect_status", "effect_reason", "critic_outcome",
    "recovery_outcome", "actual_ms", "ceiling_ms", "duration_ms", "budget_ms",
    "remaining_ms", "wait_ms", "batch_size", "admitted", "attempted", "returned",
    "skipped", "unattempted", "intent", "effect_verified", "effect_unverified",
    "effect_failed", "not_applicable", "verified", "unverified", "failed",
    "count", "index", "limit", "attempts", "used_router", "speculative",
    "voice_mode", "enabled", "reused", "draft_ready", "tools_ready", "cold",
    "settled", "timed_out", "cancelled", "interrupted", "stale", "nested",
    "ok", "accepted", "rollback", "journal_ok", "task_linked",
    "added", "repeated", "evidence_hash", "source",
    "provider", "provider_index", "previous_index", "body_observed", "same_body", "changed_parts",
    "effort", "thinking", "first_chunk_ms", "prepare_ms", "request_offset_ms",
    "input_source", "with_expectation", "with_reading", "with_hearing", "with_source", "with_summary", "with_job_update",
    "understanding_ms", "feelings_checked_ms", "settled_ms", "context_ms", "handoff_ms", "late_expectation",
})
_MAX_BYTES = 5 * 1024 * 1024


def new_turn_id() -> str:
    return f"turn-{uuid.uuid4().hex[:16]}"


def new_attempt_id() -> str:
    return f"att-{uuid.uuid4().hex[:12]}"


def current_root() -> str | None:
    return _ROOT.get()


def current_attempt() -> str | None:
    return _ATTEMPT.get()


def capture_context():
    """Capture ids and per-attempt state for worker threads (`lane.pooled`)."""
    return _ROOT.get(), _ATTEMPT.get(), _COUNTERS.get(), _REQUESTS.get()


@contextlib.contextmanager
def bind_context(context):
    """Runtime only: restore a captured telemetry context in a worker."""
    root, attempt, counters, requests = context
    tr, ta, tc = _ROOT.set(root), _ATTEMPT.set(attempt), _COUNTERS.set(counters)
    tq = _REQUESTS.set(requests)
    try:
        yield
    finally:
        _ROOT.reset(tr)
        _ATTEMPT.reset(ta)
        _COUNTERS.reset(tc)
        _REQUESTS.reset(tq)


@contextlib.contextmanager
def bind_root(root_id: str | None = None):
    """Bind a root turn; a new root starts with no active attempt."""
    root = str(root_id or new_turn_id())
    _reset_evidence_root(root)
    tr, ta = _ROOT.set(root), _ATTEMPT.set(None)
    tq = _REQUESTS.set(None)
    try:
        yield root
    finally:
        _ROOT.reset(tr)
        _ATTEMPT.reset(ta)
        _REQUESTS.reset(tq)


@contextlib.contextmanager
def bind_root_and_attempt(root_id: str | None = None, attempt_id: str | None = None):
    """Bind both ids directly (background tasks, tests, explicit scopes)."""
    root = str(root_id or new_turn_id())
    _reset_evidence_root(root)
    tr = _ROOT.set(root)
    ta = _ATTEMPT.set(str(attempt_id or new_attempt_id()))
    requests = RequestAttempt()
    tq = _REQUESTS.set(requests)
    try:
        yield _ROOT.get(), _ATTEMPT.get()
    finally:
        requests.close()
        _ROOT.reset(tr)
        _ATTEMPT.reset(ta)
        _REQUESTS.reset(tq)


def current_requests() -> RequestAttempt | None:
    return _REQUESTS.get()


def tool_hash(name, arguments=None) -> str:
    """Stable non-reversible call identifier; never exposes arguments."""
    try:
        payload = json.dumps(
            {"tool": str(name or ""), "args": arguments},
            ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str,
        )
    except (TypeError, ValueError):
        payload = f"{name!s}:{arguments!r}"
    return hashlib.sha256(payload.encode("utf-8", "replace")).hexdigest()[:16]


def _reset_evidence_root(root: str) -> None:
    """Start a fresh evidence-seen set for a root turn (bounded module-level state)."""
    with _EVIDENCE_LOCK:
        _EVIDENCE_SEEN.pop(root, None)
        _EVIDENCE_SEEN[root] = set()
        while len(_EVIDENCE_SEEN) > _EVIDENCE_MAX_ROOTS:
            _EVIDENCE_SEEN.pop(next(iter(_EVIDENCE_SEEN)), None)


def _evidence_text(value: str) -> str:
    return " ".join(str(value).replace("\r\n", "\n").replace("\r", "\n").split())


def _canonical_evidence(value, depth: int = 0):
    if depth > 64:
        return "<max-depth>"
    if value is None or isinstance(value, (bool, int)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else {"$float": repr(value)}
    if isinstance(value, str):
        return _evidence_text(value)
    if isinstance(value, (bytes, bytearray, memoryview)):
        return {"$bytes": hashlib.sha256(bytes(value)).hexdigest()}
    if isinstance(value, dict):
        items = []
        for key, item in value.items():
            canonical_key = _evidence_text(key) if isinstance(key, str) else str(key)
            items.append((canonical_key, _canonical_evidence(item, depth + 1)))
        items.sort(key=lambda pair: pair[0])
        return {key: item for key, item in items}
    if isinstance(value, (list, tuple)):
        return [_canonical_evidence(item, depth + 1) for item in value]
    if isinstance(value, (set, frozenset)):
        parts = [_canonical_evidence(item, depth + 1) for item in value]
        try:
            parts.sort(key=lambda item: json.dumps(
                item, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str))
        except (TypeError, ValueError, OverflowError):
            parts.sort(key=repr)
        return {"$set": parts}
    try:
        return {"$repr": _evidence_text(repr(value))}
    except (TypeError, ValueError, RuntimeError, AttributeError):
        return {"$type": type(value).__name__}


def evidence_hash(value) -> str:
    """Stable, non-reversible fingerprint of one evidence payload (never emits the raw value)."""
    try:
        canonical = _canonical_evidence(value)
        payload = json.dumps(
            canonical, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
            default=str, allow_nan=False,
        )
    except (TypeError, ValueError, OverflowError, RuntimeError, AttributeError):
        try:
            payload = _evidence_text(value)
        except (TypeError, ValueError, RuntimeError, AttributeError):
            payload = f"<{type(value).__name__}>"
    return hashlib.sha256(payload.encode("utf-8", "replace")).hexdigest()[:16]


def _clean_value(key: str, value):
    if key not in _FIELDS:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return round(value, 2) if math.isfinite(value) else None
    if isinstance(value, str):
        text = value.strip()
        if not text or len(text) > 80 or not _SAFE_STR.fullmatch(text):
            return None
        return text
    return None


def _path() -> Path:
    from core import data_paths

    return Path(data_paths.log_dir()) / "turn_telemetry.jsonl"


def _append(record: dict) -> None:
    try:
        path = _path()
        path.parent.mkdir(parents=True, exist_ok=True)
        line = json.dumps(record, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n"
        with _LOCK:
            try:
                if path.exists() and path.stat().st_size + len(line.encode("utf-8")) > _MAX_BYTES:
                    os.replace(path, path.with_suffix(path.suffix + ".1"))
            except OSError:
                pass
            with open(path, "a", encoding="utf-8", newline="\n") as fh:
                fh.write(line)
    except (OSError, TypeError, ValueError, UnicodeError):
        # Telemetry must never break a turn or leak a logging error into the runtime.
        pass


def emit(stage: str, **fields) -> bool:
    """Write one allowlisted event. Returns False when skipped (not an error)."""
    try:
        if stage not in _STAGES:
            return False
        root, attempt = _ROOT.get(), _ATTEMPT.get()
        if not root:
            return False
        record = {"ts": round(time.time(), 3), "root_turn_id": root, "attempt_id": attempt, "stage": stage}
        for key, value in fields.items():
            cleaned = _clean_value(key, value)
            if cleaned is not None:
                record[key] = cleaned
        _append(record)
        return True
    except (OSError, TypeError, ValueError, UnicodeError):
        return False


def record_evidence_probe(kind: str, value, source: str = "") -> bool:
    """Record whether an evidence observation is new within the current root turn (fail-open)."""
    try:
        root = _ROOT.get()
        if not root:
            return False
        digest = evidence_hash(value)
        with _EVIDENCE_LOCK:
            seen = _EVIDENCE_SEEN.get(root)
            if seen is None:
                while len(_EVIDENCE_SEEN) >= _EVIDENCE_MAX_ROOTS:
                    _EVIDENCE_SEEN.pop(next(iter(_EVIDENCE_SEEN)), None)
                seen = set()
                _EVIDENCE_SEEN[root] = seen
            repeated = digest in seen
            if not repeated and len(seen) < _EVIDENCE_MAX_PER_ROOT:
                seen.add(digest)
        return emit(
            "evidence_probe",
            kind=kind, added=not repeated, repeated=repeated,
            evidence_hash=digest, source=source or "unknown",
        )
    except Exception:
        return False


@contextlib.contextmanager
def span(stage: str, **fields):
    """Emit a duration record (`duration_ms`) even when the guarded body raises."""
    t0 = time.monotonic()
    ok = False
    try:
        yield
        ok = True
    finally:
        emit(stage, duration_ms=(time.monotonic() - t0) * 1000.0, ok=ok, **fields)


def record_wait(kind: str, actual_ms: float, ceiling_ms: float | None = None, **fields) -> bool:
    """Record wait actual and ceiling as separate fields."""
    data = {"kind": kind, "actual_ms": max(0.0, float(actual_ms))}
    if ceiling_ms is not None:
        data["ceiling_ms"] = max(0.0, float(ceiling_ms))
    data.update(fields)
    return emit("wait", **data)


class ToolCounters:
    """Per-attempt tool/effect facts. Counters observe only; they never gate behaviour."""

    def __init__(self):
        self._lock = threading.Lock()
        self._data = {
            "intent": 0, "admitted": 0, "attempted": 0, "returned": 0,
            "effect_verified": 0, "effect_unverified": 0, "effect_failed": 0,
            "not_applicable": 0, "skipped": 0, "interrupted": 0, "failed": 0,
        }

    def add(self, key: str, n: int = 1) -> None:
        with self._lock:
            if key in self._data:
                self._data[key] += max(0, int(n))

    def snapshot(self) -> dict:
        with self._lock:
            return dict(self._data)


@contextlib.contextmanager
def attempt_scope():
    """Fresh attempt id + counters; root id stays inherited (nested recovery links to it)."""
    parent = _ATTEMPT.get()
    attempt = new_attempt_id()
    counters = ToolCounters()
    ta = _ATTEMPT.set(attempt)
    tc = _COUNTERS.set(counters)
    requests = RequestAttempt()
    tq = _REQUESTS.set(requests)
    t0 = time.monotonic()
    outcome = "ok"
    emit("attempt_start", nested=bool(parent), **({"parent_attempt": parent} if parent else {}))
    try:
        yield attempt
    except Exception:
        outcome = "error"
        raise
    finally:
        snap = counters.snapshot()
        # Completing the Python call is independent of observing the requested effect.
        effect = ("failed" if snap["effect_failed"] else "unverified" if snap["effect_unverified"]
                  else "interrupted" if snap["interrupted"] or snap["skipped"]
                  else "failed" if snap["failed"] else "verified" if snap["effect_verified"]
                  else "not_applicable")
        emit("effect_summary", **snap, outcome=outcome, effect_status=effect)
        emit("attempt_finish", outcome=outcome, effect_status=effect,
             duration_ms=(time.monotonic() - t0) * 1000.0)
        requests.close()
        _ATTEMPT.reset(ta)
        _COUNTERS.reset(tc)
        _REQUESTS.reset(tq)


def current_counters() -> ToolCounters | None:
    return _COUNTERS.get()


def count(key: str, n: int = 1) -> None:
    counters = _COUNTERS.get()
    if counters is not None:
        counters.add(key, n)


def read_events(path: str | Path | None = None, root_turn_id: str | None = None) -> list[dict]:
    """Local helper for verification benches/tests (never called on the live path)."""
    target = Path(path) if path is not None else _path()
    out: list[dict] = []
    try:
        with open(target, "r", encoding="utf-8") as fh:
            for line in fh:
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if root_turn_id is None or row.get("root_turn_id") == root_turn_id:
                    out.append(row)
    except OSError:
        pass
    return out
