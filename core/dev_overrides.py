"""Dev-only body-state overrides for live harness runs (JARVIS_DEV_API=1 only).

Set through the dev act `body_state {fatigue, arousal, caution, ttl}`. Read at ONE point only: the walk/crossing
state assembly. Never read by the arbiter, speech or mood. Every use is logged; entries expire (TTL <= 120 s).
"""
from __future__ import annotations

import os
import threading
import time

from core.jarvis_log import get_logger

MAX_TTL = 120.0
DEFAULT_TTL = 60.0
KEYS = ("fatigue", "arousal", "caution")
_log = get_logger("devoverride")
_lock = threading.Lock()
_active: dict = {}  # {"values": {key: float}, "until": monotonic seconds}


def enabled() -> bool:
    return os.environ.get("JARVIS_DEV_API") == "1"


def set_body_state(values: dict, ttl=None, now: float | None = None) -> dict:
    """Store clamped [0,1] values for known keys. Returns {"ok", "detail"}."""
    if not enabled():
        return {"ok": False, "detail": "dev overrides need JARVIS_DEV_API=1"}
    vals = {}
    for k in KEYS:
        if k in values and values[k] is not None:
            try:
                vals[k] = min(1.0, max(0.0, float(values[k])))
            except (TypeError, ValueError):
                return {"ok": False, "detail": f"{k} must be a number"}
    if not vals:
        return {"ok": False, "detail": f"body_state needs one of {KEYS}"}
    try:
        t = DEFAULT_TTL if ttl is None else float(ttl)
    except (TypeError, ValueError):
        return {"ok": False, "detail": "ttl must be a number"}
    t = min(MAX_TTL, max(1.0, t))
    with _lock:
        _active.clear()
        _active.update(values=vals, until=(time.monotonic() if now is None else now) + t)
    _log.info(f"[devoverride] set {vals} ttl={t:.0f}s")
    return {"ok": True, "detail": {"values": vals, "ttl": t}}


def get_body_state(now: float | None = None) -> dict | None:
    """The single read point (walk/crossing state assembly). None when off, unset or expired. Logs on use."""
    if not enabled():
        return None
    with _lock:
        if not _active:
            return None
        if (time.monotonic() if now is None else now) >= _active["until"]:
            _active.clear()
            return None
        vals = dict(_active["values"])
    _log.info(f"[devoverride] used {vals}")
    return vals


def clear() -> None:
    with _lock:
        _active.clear()
