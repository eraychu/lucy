"""Did the screen change materially since a line was composed? A sense (ADR-073): 0 tokens, a fact, never a verdict.

Living speech (`core/living_speech`, `voice/speaker`) keeps a `Basis` (the frame she composed against) and asks `changed`
every poll while she speaks. The answer is a `Change` (what differs, with both frames) or None. What the change means,
and whether her words change, is hers (one model call, `core/living_speech.decide`); nothing here talks.

Material means one of two things:
- the page / window title moved (`screen_state.stale` on the stamp taken with the basis), or
- the picture moved: the 8x8 dHash distance between the basis frame and the newest frames is at least `hamming_min` AND
  beyond the screen's own usual movement at the same time gap (90th percentile of ring pairs that far apart in the
  `pace_window_sec` before the basis, plus `hamming_margin`; with fewer than 5 such pairs `hamming_min` alone), on
  `persist_frames` consecutive frames (a one-frame flash is not a change). A video that cuts all the time raises its own
  baseline; a jolt above it still shows.
Black frames (exclusive-fullscreen games are captured black) give no visual reading: the title is all that is known.

Every number is a sensing / engineering number in `core/config.py` (`canli_soz.*`, ADR-044). The ring is injected for
tests (`ring=`); the live one is `perception.frame_ring.RING`, filled by Omni-Watch (off / paused -> empty -> None).
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

from core import config
from core.jarvis_log import swallowed as _swallowed
from perception import screen_delta, screen_state
from perception import frame_ring as _fr
from perception.frame_ring import Frame, hamming

# Engineering defaults (the design's numbers); the live value is `config.get("canli_soz.<key>")` once Worker A's keys exist.
_DEFAULTS = {
    "canli_soz.hamming_min": 12,
    "canli_soz.hamming_margin": 6,
    "canli_soz.persist_frames": 2,
    "canli_soz.pace_window_sec": 30.0,
}
_MIN_PAIRS = 5        # fewer same-gap ring pairs than this: no baseline, `hamming_min` alone
_GAP_TOL_SEC = 1.0    # a ring pair counts as "the same gap" within this much


def _cfg(key: str):
    return config.get(key, _DEFAULTS[key])


@dataclass(frozen=True)
class Basis:
    ts: float                 # when the line was composed
    frame: Frame              # the ring frame she composed against
    stamp: object             # `screen_state.frame_stamp()[0]` taken with the basis (page / view version)


@dataclass(frozen=True)
class Change:
    ham: int                  # dHash distance, newest frame vs basis frame (of 64)
    frac: float | None        # fraction of pixels that differ (`screen_delta.delta`); None when not readable (black)
    title_then: str
    title_now: str
    basis_jpeg: bytes = field(repr=False)
    now_jpeg: bytes = field(repr=False)
    age_s: float              # seconds since the line was composed
    visual: bool              # the picture moved beyond the screen's own usual movement, persistently
    title_changed: bool       # the page / window version moved (`screen_state.stale`)
    black: bool               # basis or newest frame is black: no visual reading
    threshold: int            # the hamming distance the picture had to reach (for the log line)
    now_frame: Frame = field(repr=False)
    stamp_now: object         # the stamp at this reading (the next basis carries it)


@dataclass(frozen=True)
class Pace:
    window_sec: float
    n: int                    # clear changes (consecutive frames at least `hamming_min` apart) in the window
    last_sec_ago: float | None   # seconds since the latest one (None when n == 0)


def _ring(ring):
    return ring if ring is not None else _fr.RING


def _frames(ring) -> list[Frame]:
    return _ring(ring).since(0.0)


def _stamp():
    try:
        return screen_state.frame_stamp()[0]
    except Exception:  # noqa: BLE001 — a missing stamp only turns the title check off
        _swallowed()
        return None


def basis_at(ts: float, ring=None, nearest: bool = False) -> Basis | None:
    """The newest ring frame with `ts' <= ts` (else the oldest one after it), with the stamp now. None while the ring is
    empty (Omni off / paused: nothing to compare with). `nearest` (for a picture she LOOKED at at `ts`, e.g. the
    instant-spectator "after" grab): the ring frame closest to `ts` on either side, since the 1 Hz frame just before it can
    be the pre-flip one she did not see (a tie goes to the earlier frame)."""
    frames = _frames(ring)
    if not frames:
        return None
    if nearest:
        frame = min(frames, key=lambda f: (abs(f.ts - ts), f.ts))
        return Basis(ts=float(ts), frame=frame, stamp=_stamp())
    before = [f for f in frames if f.ts <= ts]
    frame = before[-1] if before else frames[0]
    return Basis(ts=float(ts), frame=frame, stamp=_stamp())


def advance(basis: Basis, change: Change) -> Basis:
    """The basis after she has seen `change`: the frame she saw and its stamp (what she decided is measured from here)."""
    return Basis(ts=change.now_frame.ts, frame=change.now_frame, stamp=change.stamp_now)


def _usual_ham(frames: list[Frame], basis: Basis, gap: float) -> int | None:
    """The screen's own usual movement over `gap` seconds: the 90th percentile hamming distance of ring pairs that far
    apart in the window before the basis. None with fewer than `_MIN_PAIRS` pairs."""
    win = float(_cfg("canli_soz.pace_window_sec"))
    t1 = basis.frame.ts
    base = [f for f in frames if t1 - win <= f.ts <= t1]
    ds: list[int] = []
    for i, a in enumerate(base):
        for b in base[i + 1:]:
            if abs((b.ts - a.ts) - gap) < _GAP_TOL_SEC and not (screen_delta.is_black(a.thumb) or screen_delta.is_black(b.thumb)):
                ds.append(hamming(a.dhash, b.dhash))
    if len(ds) < _MIN_PAIRS:
        return None
    ds.sort()
    return ds[max(0, -(-9 * len(ds) // 10) - 1)]   # nearest-rank 90th percentile


def changed(basis: Basis | None, now: float | None = None, ring=None, miss: list | None = None) -> Change | None:
    """The latest ring frame against the basis; a `Change` when the screen moved materially (see the module doc), else
    None. Never raises. `miss` (a list, optional): when the picture moved past `hamming_min` persistently but stayed under
    the screen's own usual movement, `(ham, threshold, usual)` is appended (a log fact for the caller, not a verdict)."""
    if basis is None:
        return None
    try:
        return _changed(basis, float(now if now is not None else time.time()), ring, miss)
    except Exception:  # noqa: BLE001 — a sense that fails senses nothing
        _swallowed()
        return None


def _changed(basis: Basis, now: float, ring, miss: list | None = None) -> Change | None:
    frames = _frames(ring)
    newer = [f for f in frames if f.ts > basis.frame.ts]
    latest = newer[-1] if newer else (frames[-1] if frames else basis.frame)
    stale = bool(basis.stamp is not None and screen_state.stale(basis.stamp))
    black = screen_delta.is_black(basis.frame.thumb) or screen_delta.is_black(latest.thumb)
    ham = hamming(basis.frame.dhash, latest.dhash)
    gap = max(0.0, latest.ts - basis.frame.ts)
    usual = None if black else _usual_ham(frames, basis, gap)
    floor = int(_cfg("canli_soz.hamming_min"))
    threshold = floor if usual is None else max(floor, usual + int(_cfg("canli_soz.hamming_margin")))
    visual = past_floor = False
    if not black and newer:
        need = max(1, int(_cfg("canli_soz.persist_frames")))
        tail = newer[-need:]
        lit = len(tail) >= need and not any(screen_delta.is_black(f.thumb) for f in tail)
        least = min((hamming(basis.frame.dhash, f.dhash) for f in tail), default=0)
        visual = lit and least >= threshold
        past_floor = lit and least >= floor
    if not (stale or visual):
        if miss is not None and past_floor:   # moved, but no more than the screen usually does over this gap
            miss.append((ham, threshold, usual))
        return None
    return Change(ham=ham, frac=None if black else screen_delta.delta(basis.frame.thumb, latest.thumb),
                  title_then=basis.frame.title, title_now=latest.title, basis_jpeg=basis.frame.jpeg,
                  now_jpeg=latest.jpeg, age_s=max(0.0, now - basis.ts), visual=visual, title_changed=stale,
                  black=black, threshold=threshold, now_frame=latest, stamp_now=_stamp())


def pace(now: float | None = None, ring=None) -> Pace:
    """How much the screen has been moving: the number of clear changes (consecutive frames at least `hamming_min`
    apart) in the last `pace_window_sec`, and how long ago the latest was. A pure function over the ring."""
    win = float(_cfg("canli_soz.pace_window_sec"))
    t = float(now if now is not None else time.time())
    floor = int(_cfg("canli_soz.hamming_min"))
    frames = [f for f in _frames(ring) if t - win <= f.ts <= t]
    n, last = 0, None
    for a, b in zip(frames, frames[1:]):
        if hamming(a.dhash, b.dhash) >= floor and not (screen_delta.is_black(a.thumb) or screen_delta.is_black(b.thumb)):
            n += 1
            last = b.ts
    return Pace(window_sec=win, n=n, last_sec_ago=None if last is None else max(0.0, t - last))
