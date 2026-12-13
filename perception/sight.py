"""Sight authority: can Lucy see the screen right now? (single writer: the capture loops)

Capture failure is state, not log spam. A locked session or a dark display makes every grab fail (2026-11-27: 24,515
`BitBlt` errors, once a second, for 7 hours, and Lucy never knew she was blind). Here:

- `before_capture()` asks the OS whether the input desktop is reachable (a locked session has none) and backs off
  instead of hammering; `note_fail` / `note_ok` record the outcome.
- Loss and recovery are each logged ONCE; recovery resumes on the very next tick.
- `prompt_line()` is the line the consciousness block shows while blind ("" when she can see).

The numbers below are engineering (probe interval, back-off cap, flicker filter), not behaviour.
"""
from __future__ import annotations

import threading
import time

from core.jarvis_log import swallowed as _swallowed

LOST_AFTER_FAILS = 3        # engineering: one-off grab hiccups are not blindness
LOCKED_POLL_SEC = 2.0       # engineering: cheap OS probe while locked (no grab), so recovery is near-instant
BACKOFF_MAX_SEC = 30.0      # engineering: cap of the exponential back-off for unexplained failures

_LOCK = threading.Lock()
_S: dict = {"fails": 0, "blind_since": 0.0, "reason": "", "last_ok": 0.0, "next_try": 0.0, "skipped": 0,
            "last_error": ""}


def _log(level: str, msg: str) -> None:
    try:
        from core.system_log import system_log

        system_log(level, "gorus", msg, echo_console=False)
    except (ImportError, OSError, TypeError, ValueError):
        _swallowed()


_U32 = None   # private user32 (created once): restype must never be set on the process-wide `windll.user32`


def session_locked() -> bool | None:
    """True when the interactive desktop is not reachable (locked session / secure desktop), False when it is, None
    when the OS cannot tell (non-Windows, API error)."""
    try:
        import ctypes

        global _U32
        if _U32 is None:
            _U32 = ctypes.WinDLL("user32", use_last_error=True)
            _U32.OpenInputDesktop.restype = ctypes.c_void_p
        u = _U32
        h = u.OpenInputDesktop(0, False, 0x0100)   # DESKTOP_SWITCHDESKTOP
        if not h:
            return True
        u.CloseDesktop(ctypes.c_void_p(h))
        return False
    except (AttributeError, OSError, ValueError):
        return None


def _reason(locked: bool | None) -> str:
    if locked:
        return "ekran kilitli"
    return "ekran yakalanamıyor (ekran kapalı olabilir)"


def _clock(ts: float) -> str:
    return time.strftime("%H:%M", time.localtime(ts))


def _span(sec: float) -> str:
    mins = int(max(0.0, sec) // 60)
    if mins < 1:
        return "az önce"
    return f"{mins // 60} sa {mins % 60} dk" if mins >= 60 else f"{mins} dk"


def blind() -> bool:
    with _LOCK:
        return bool(_S["blind_since"])


def _go_blind(now: float, reason: str, why: str = "") -> None:
    """Caller holds no lock. Marks the loss once; returns after logging."""
    with _LOCK:
        if _S["blind_since"]:
            _S["reason"] = reason
            return
        _S.update(blind_since=now, reason=reason, skipped=0)
    _log("warning", f"görüş yitti: {reason}" + (f" ({why})" if why else "") + "; yakalama beklemede")
    try:
        from perception import omni_watch

        omni_watch._clear_rings()   # stale frames must not feed a collage after she is blind
    except (ImportError, AttributeError):
        _swallowed()


def before_capture(now: float | None = None) -> bool:
    """True when a grab should be attempted now. While locked: no grab (cheap OS probe only); while failing for an
    unexplained reason: exponential back-off. Recovery from a lock is detected on the next probe."""
    now = time.time() if now is None else now
    locked = session_locked()
    if locked:
        _go_blind(now, _reason(True))
        with _LOCK:
            _S["skipped"] += 1
            _S["next_try"] = 0.0   # the lock ending is detected by the probe itself: try the very next tick
        return False
    with _LOCK:
        wait = _S["blind_since"] and now < _S["next_try"]
        if wait:
            _S["skipped"] += 1
    return not wait


def note_fail(exc: BaseException | str, now: float | None = None) -> None:
    now = time.time() if now is None else now
    err = (f"{type(exc).__name__}: {exc}" if isinstance(exc, BaseException) else str(exc))[:140]
    with _LOCK:
        _S["fails"] += 1
        n = int(_S["fails"])
        _S["last_error"] = err
        _S["next_try"] = now + min(BACKOFF_MAX_SEC, 2.0 ** min(n, 6))
        lost = n >= LOST_AFTER_FAILS
    if lost:
        _go_blind(now, _reason(session_locked()), err)


def note_ok(now: float | None = None) -> None:
    now = time.time() if now is None else now
    with _LOCK:
        since, skipped = float(_S["blind_since"]), int(_S["skipped"])
        _S.update(fails=0, blind_since=0.0, reason="", next_try=0.0, skipped=0, last_ok=now, last_error="")
    if since:
        _log("info", f"görüş geri geldi: {_span(now - since)} sonra ({skipped} deneme atlandı)")


def wait_sec(tick: float) -> float:
    """How long the capture loop should sleep: the normal tick, the cheap lock probe interval, or the back-off."""
    with _LOCK:
        if not _S["blind_since"]:
            return tick
        left = float(_S["next_try"]) - time.time()
    return max(tick, LOCKED_POLL_SEC) if left <= 0 else max(LOCKED_POLL_SEC, min(left, BACKOFF_MAX_SEC))


def status() -> dict:
    with _LOCK:
        return {"blind": bool(_S["blind_since"]), "since": float(_S["blind_since"]), "reason": str(_S["reason"]),
                "fails": int(_S["fails"]), "last_ok": float(_S["last_ok"]), "error": str(_S["last_error"])}


def prompt_line(now: float | None = None) -> str:
    """Consciousness-block line; "" while she can see."""
    now = time.time() if now is None else now
    with _LOCK:
        since, reason = float(_S["blind_since"]), str(_S["reason"])
    if not since:
        return ""
    return (f"- Görüş: YOK — {reason}, saat {_clock(since)}'den beri ({_span(now - since)}). Şu an ekranda ne "
            "olduğunu bilmiyorsun; eski ekran bilgisi bayat, ondan sahne uydurma. Eray'a sorarsan söyle.")


def reset_for_tests() -> None:
    with _LOCK:
        _S.update(fails=0, blind_since=0.0, reason="", last_ok=0.0, next_try=0.0, skipped=0, last_error="")
