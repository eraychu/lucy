"""Dev-only body-state overrides for live harness runs (JARVIS_DEV_API=1 only).

Set through the dev act `body_state {fatigue, arousal, caution, ttl}`. Read at ONE point only: the walk/crossing
state assembly. Never read by the life loop, speech or mood. Every use is logged; entries expire (TTL <= 120 s).

`presence_hold {ttl}` (rehearsal seam, 2026-12-13): a driven copy has nobody at its keyboard, so presence reads away /
idle and her own speech urge is zeroed (`receptivity`). While held, the keyboard/mouse reading that FEEDS presence
(`initiative._idle_seconds`, the one place) is "input just now" (a moving 0.5 s stamp; after ~15 s of it presence leaves
`away` through its own machine, as for a person sitting down), so
everything downstream (receptivity, floor, voice) runs its real code. Same bounds: dev flag only, logged, TTL <= 120 s,
renewed by calling the act again. Without `JARVIS_DEV_API=1` the hold cannot be set or read.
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
_hold: dict = {}    # {"until": monotonic seconds, "used": bool}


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


def set_presence_hold(ttl=None, now: float | None = None) -> dict:
    """Hold presence at "he is at the PC" for `ttl` s (<= 120, default 60); calling again renews it."""
    if not enabled():
        return {"ok": False, "detail": "dev overrides need JARVIS_DEV_API=1"}
    try:
        t = DEFAULT_TTL if ttl is None else float(ttl)
    except (TypeError, ValueError):
        return {"ok": False, "detail": "ttl must be a number"}
    t = min(MAX_TTL, max(1.0, t))
    with _lock:
        _hold.clear()
        _hold.update(until=(time.monotonic() if now is None else now) + t, used=False)
    _log.info(f"[devoverride] presence_hold set ttl={t:.0f}s")
    return {"ok": True, "detail": {"presence_hold_ttl": t}}


def presence_held(now: float | None = None) -> bool:
    """The single read point of the hold (`initiative._idle_seconds`). False when off, unset or expired; the first read
    after each set is logged."""
    if not enabled():
        return False
    with _lock:
        if not _hold:
            return False
        if (time.monotonic() if now is None else now) >= _hold["until"]:
            _hold.clear()
            _log.info("[devoverride] presence_hold expired")
            return False
        first, _hold["used"] = not _hold["used"], True
    if first:
        _log.info("[devoverride] presence_hold used: presence reads input-now")
    return True


def clear() -> None:
    with _lock:
        _active.clear()
        _hold.clear()
