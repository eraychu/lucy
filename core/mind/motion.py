"""C5 M1: body fatigue (physical effort), distinct from speech fatigue. Single writer of the level the arbiter reads.

Effort (walk/jump/fall) adds fatigue that decays exponentially; decay is faster while seated. Parameters live in
`config/persona.yaml` -> `ic_dunya.hareket_yorgunluk` (natural flow of the inner world, not temperament tuning).
No clocks or quotas: the level is a continuous state, never a gate.

Effort uses up the REMAINING capacity (level = 1 - (1 - level) * exp(-weight * amount)): a rested body absorbs an
effort almost linearly, a tired one nears exhaustion ever more slowly (port of X1 r3; the linear sum with walking at
0.03/s pinned the level at 0.9-1.0 after a few walks).
"""
from __future__ import annotations

import math
import threading
import time

from core.jarvis_log import swallowed as _swallowed

# Engineering fallbacks (persona unreadable); carry no personality.
_DEFAULTS = {"tau_sn": 240.0, "oturma_tau_sn": 60.0, "yurume": 0.004, "ziplama": 0.05, "dusme": 0.12}
_KIND_KEY = {"walk": "yurume", "jump": "ziplama", "fall": "dusme"}
_SEATED = frozenset({"sitting", "ledge_sitting", "lying_side", "sleeping", "sulking"})

_lock = threading.Lock()
_S: dict = {"level": 0.0, "t": None, "seated": False}


def _params() -> dict:
    out = dict(_DEFAULTS)
    try:
        from soul import persona

        raw = (persona.ic_dunya() or {}).get("hareket_yorgunluk") or {}
        for k in _DEFAULTS:
            try:
                v = float(raw.get(k, out[k]))
            except (TypeError, ValueError):
                continue
            if math.isfinite(v) and v > 0:
                out[k] = v
    except ImportError:
        _swallowed()
    return out


def _advance(now: float) -> None:
    """Decay the stored level to `now` (caller holds the lock)."""
    t0 = _S["t"]
    if t0 is not None and now > t0:
        p = _params()
        tau = p["oturma_tau_sn"] if _S["seated"] else p["tau_sn"]
        _S["level"] = float(_S["level"]) * math.exp(-(now - t0) / tau)
    if t0 is None or now > t0:
        _S["t"] = now


def level(now: float | None = None) -> float:
    """Current body fatigue 0..1."""
    now = time.time() if now is None else float(now)
    with _lock:
        _advance(now)
        return max(0.0, min(1.0, float(_S["level"])))


def note_effort(kind: str, amount: float = 1.0, now: float | None = None) -> None:
    """Add effort: kind walk (amount = seconds), jump / fall (amount = count)."""
    key = _KIND_KEY.get(kind)
    try:
        amt = float(amount)
    except (TypeError, ValueError):
        return
    if key is None or not math.isfinite(amt) or amt <= 0:
        return
    now = time.time() if now is None else float(now)
    with _lock:
        _advance(now)
        add = _params()[key] * amt
        before = min(1.0, max(0.0, float(_S["level"])))
        _S["level"] = 1.0 - (1.0 - before) * math.exp(-add)
        lvl = float(_S["level"])
        add = lvl - before   # the fatigue actually added (the breath pulse scales with it)
    _push_body(lvl, add)


def _push_body(level_now: float, effort: float) -> None:
    """Tell the frontend BodyLayer (breath) about an effort pulse; no-op when the bridge is not loaded."""
    import sys

    bridge = sys.modules.get("jarvis_bridge")
    fn = getattr(bridge, "send_beden_durum", None)
    if callable(fn):
        try:
            fn(level_now, effort)
        except (TypeError, ValueError, RuntimeError):
            _swallowed()


def note_posture(base: str, now: float | None = None) -> None:
    """POSTURE_CHANGED base: decay up to the change at the old rate, then switch rate."""
    now = time.time() if now is None else float(now)
    with _lock:
        _advance(now)
        _S["seated"] = str(base) in _SEATED


def on_posture_event(old=None, new=None, source=None, **_kw) -> None:
    """Event-bus handler for POSTURE_CHANGED."""
    note_posture(str(new or ""))


def reset() -> None:
    with _lock:
        _S.update(level=0.0, t=None, seated=False)


# Seated decay (`oturma_tau_sn`) follows the posture authority's events; deduplicated by the bus.
try:
    from core import bus as _bus

    _bus.subscribe(_bus.POSTURE_CHANGED, on_posture_event, module="motion")
except (ImportError, AttributeError, ValueError):
    _swallowed()
