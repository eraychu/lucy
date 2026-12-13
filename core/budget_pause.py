"""Typed "daily budget used up" condition (no heavy imports: the task engine catches it without loading the gateway).

Raised by `core.llm_gateway.create` for Lucy's OWN work purposes (missions, research, learning) once her monthly pool
(`llm.own_work_monthly_usd`) is spent, and for any background purpose past the monthly safety ceiling (2026-11-29
budget shape). It is a pause, not a failure: the mission stays resumable (`yarıda_kaldı`). Eray's own requests never
raise it.
"""
from __future__ import annotations

import threading

# Prefix of `Mission.failure_reason` for a budget pause: the backlog review reads it as "stopped on purpose, not cut".
PAUSE_PREFIX = "bütçe doldu"
SAY = "kendi işlerime ayırdığım bütçe şimdilik bitti, sonra kaldığım yerden devam ederim"


class BudgetPaused(RuntimeError):
    """Today's soft budget is spent; Lucy's own work pauses until the daily reset."""

    def __init__(self, purpose: str = "", spent: float = 0.0, limit: float = 0.0):
        self.purpose, self.spent, self.limit = purpose, float(spent), float(limit)
        super().__init__(f"{PAUSE_PREFIX}: {purpose} (${self.spent:.2f} / ${self.limit:.2f}); sonra kaldığım yerden "
                         "devam ederim")


_SCOPE = threading.local()


class work_scope:
    """Mark this thread's gateway calls as Lucy's own work (`lucy_own=True`) or work Eray asked for (`False`). The
    task engine sets it per mission, so a mission Eray asked for is never paused by the background budget."""

    def __init__(self, lucy_own: bool):
        self.lucy_own = bool(lucy_own)

    def __enter__(self):
        self._prev = getattr(_SCOPE, "own", None)
        _SCOPE.own = self.lucy_own
        return self

    def __exit__(self, *_exc):
        _SCOPE.own = self._prev


def scoped_own() -> bool | None:
    """The thread's `work_scope` value, or None when no scope is set."""
    return getattr(_SCOPE, "own", None)
