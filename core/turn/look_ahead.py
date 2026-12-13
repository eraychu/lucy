"""The look rides with the turn: when the understanding says the request is about the screen, a fresh look is taken
beside the rest of the turn's preparation and is already in the tool lane's FIRST model call.

Why: "3 seçenek var, birini seç" used to cost a whole model call just to ask for `see_screen` (1.3 s), then the capture,
then a second call that names the click. With the look in the first call she can name the click at once.

Who decides: the understanding's own structured result — a goal whose capability family is `ekran`
(`Plan.families`, `core/understanding/capabilities.py`); never a word in Eray's sentence (ADR-043). Nothing is added to the
understanding prompt. The capture is started only after that result exists (cost when unused: none); it runs in a
thread while the context is built and is taken right before the first request, bounded (`turn.look_ahead_wait_sec`). A
failed, slow or refused capture (sensitive window, no image-taking brain, no keys) = the turn runs as before and she
calls `see_screen` herself.

What this module does NOT do: capture, header text, provenance notes — those are the executor's (`core/brain_exec.py`
`look_ahead_capture` / `look_ahead_message`), the same code `see_screen` uses, so the picture is the same external
data with the same quarantine tags and the same trace for the red-line derivation check.
"""
from __future__ import annotations

import threading
from typing import Any, Callable

from core.jarvis_log import swallowed as _swallowed

FAMILY = "ekran"


def enabled() -> bool:
    try:
        from core import config

        return bool(config.get("turn.look_ahead"))
    except Exception:  # noqa: BLE001 — a settings fault never costs a turn its tools
        return False


def wanted(plan: Any) -> bool:
    """The understanding's capability plan names the screen as (one of) the targets and the lane is the tool lane."""
    if plan is None or getattr(plan, "lane", "") != "tool":
        return False
    return FAMILY in (getattr(plan, "families", ()) or ())


class Job:
    """One look being taken in a thread; `take` hands the result over once (None when it failed or is not ready)."""

    def __init__(self, fn: Callable[[], Any]):
        self._box: list = []
        self._done = threading.Event()
        self._thread = threading.Thread(target=self._run, args=(fn,), daemon=True, name="turn_look_ahead")
        self._thread.start()

    def _run(self, fn: Callable[[], Any]) -> None:
        try:
            got = fn()
            if got:
                self._box.append(got)
        except Exception:  # noqa: BLE001 — a failed capture is "no look ahead", never a failed turn
            _swallowed()
        finally:
            self._done.set()

    def take(self, timeout: float) -> Any:
        self._done.wait(max(0.0, float(timeout)))
        return self._box[0] if self._box else None


def start(fn: Callable[[], Any], plan: Any) -> Job | None:
    """Start the look when the flag is on and the understanding's plan wants the screen; else None."""
    if not enabled() or not wanted(plan):
        return None
    try:
        return Job(fn)
    except Exception:  # noqa: BLE001 — no thread, no look ahead
        _swallowed()
        return None


def wait_sec() -> float:
    try:
        from core import config

        return float(config.get("turn.look_ahead_wait_sec"))
    except Exception:  # noqa: BLE001
        return 1.5
