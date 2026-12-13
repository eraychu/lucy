"""Gaze target owner (C5 T1): the one Python authority for "what Lucy is looking at".

Writers call `set_gaze_target(why, rect_phys=... | point_logical=... | None)` from any thread. Each writer owns
its own `why` slot and clears only that slot; the live slot of the highest tier (table below) is the active target. The Qt
thread reads `active()` in the shell's cursor tick (`body/touch.py:_push_gaze_target`), converts a physical
rect to logical px there (same helper as ledge sitting, `_ledge_logical`) and pushes the target to the
frontend in the cursor's normalised space, on change only. With no target the frontend follows the cursor.

Rects are Win32 physical px (l, t, r, b) as window enumeration reports them; points are Qt logical px.
An optional ttl (seconds) lets a writer that may die (dev harness) never leave her staring.

Who wins when several slots are live is ONE table (`PRIORITY`, higher first): a reflex (brief by its own ttl) on top,
then HER OWN look choice (`izle`, `look_at`, the dev harness probe: any writer not named below; the most recently set
wins among them), then the automatic activity gaze (`etkinlik_*`, `body/activity_gaze`), then idle = no slot = the
frontend follows the cursor.
"""
from __future__ import annotations

import threading
import time

from core.jarvis_log import swallowed as _swallowed

MAX_TTL_S = 600.0

# The gaze priority table (a slot's tier is read from its `why`; `x_...` matches the prefix `x`). Every writer not named
# here is her own look choice (`izle`, watching together, the dev probe): one tier, the most recent wins (as before the
# table). Idle is not a row: with no slot the frontend follows the cursor (listening to Eray included).
OWN_LOOK_PRIORITY = 40
PRIORITY = (
    ("refleks", 80),    # reflex layer: brief by its own ttl, whatever was held comes back
    ("etkinlik", 20),   # automatic activity gaze (body/activity_gaze): only while nothing she chose is live
)


def priority_of(why: str) -> int:
    for key, rank in PRIORITY:
        if why == key or why.startswith(key + "_"):
            return rank
    return OWN_LOOK_PRIORITY


_lock = threading.Lock()
_slots: dict[str, dict] = {}
_seq = 0


def _log(msg: str, level: str = "info") -> None:
    try:
        from core.system_log import system_log
        system_log(level, "gaze", msg)
    except (ImportError, OSError, ValueError, RuntimeError):
        _swallowed()


def _rect(v):
    try:
        l, t, r, b = (int(round(float(x))) for x in v)
    except (TypeError, ValueError):
        return None
    if r <= l or b <= t:
        return None
    return (l, t, r, b)


def _point(v):
    try:
        x, y = (float(c) for c in v)
    except (TypeError, ValueError):
        return None
    return (x, y)


def set_gaze_target(why: str, rect_phys=None, point_logical=None, ttl: float | None = None) -> bool:
    """Set (or with neither rect nor point: clear) this writer's gaze target. Returns True if a target is set."""
    global _seq
    why = str(why or "").strip() or "unknown"
    rect = _rect(rect_phys) if rect_phys is not None else None
    point = _point(point_logical) if point_logical is not None and rect is None else None
    if rect is None and point is None:
        clear_gaze_target(why)
        return False
    exp = None
    if ttl is not None:
        try:
            exp = time.monotonic() + max(0.5, min(MAX_TTL_S, float(ttl)))
        except (TypeError, ValueError):
            exp = None
    with _lock:
        _seq += 1
        fresh = why not in _slots
        _slots[why] = {"why": why, "rect_phys": rect, "point_logical": point, "exp": exp, "seq": _seq,
                       "prio": priority_of(why)}
    if fresh:
        _log(f"target on why={why} " + (f"rect={rect}" if rect else f"point={point}"))
    return True


def clear_gaze_target(why: str) -> bool:
    """Clear only this writer's slot. Returns True if it had one."""
    why = str(why or "").strip() or "unknown"
    with _lock:
        had = _slots.pop(why, None) is not None
    if had:
        _log(f"target off why={why}")
    return had


def active() -> dict | None:
    """The live slot of the highest tier, the most recently set within it (expired slots are dropped), or None
    (= cursor follow)."""
    now = time.monotonic()
    gone = []
    with _lock:
        for k, s in list(_slots.items()):
            if s["exp"] is not None and s["exp"] <= now:
                gone.append(k)
                del _slots[k]
        best = max(_slots.values(), key=lambda s: (s["prio"], s["seq"]), default=None)
        best = dict(best) if best else None
    for k in gone:
        _log(f"target expired why={k}")
    return best


def snapshot() -> dict:
    a = active()
    with _lock:
        whys = sorted(_slots)
    return {"active": ({k: a[k] for k in ("why", "rect_phys", "point_logical")} if a else None), "slots": whys}


def _reset_for_tests() -> None:
    global _seq
    with _lock:
        _slots.clear()
        _seq = 0
