"""Retired background worker (Step 6 S2, ADR-056).

The unapproved LLM code-synthesis worker (regex trigger, reflex, codegen, completion queue) is deleted. Lucy's own
tools now come through the sandboxed `eklenti` line. Two no-op stubs stay only because the locked `dialog_loop`
(`bind_worker_speaker`) and `bg_events` (`pop_completed_notifications`) still call them; there is no queue behind them.
"""

_JARVIS_DB = None   # None -> memory.db path rule (kept: memory_db_test pins every opener to the shared rule)


def bind_worker_speaker(speaker) -> None:
    """No-op stub (locked dialog_loop still calls it)."""
    return None


def pop_completed_notifications() -> list[dict]:
    """No-op stub: nothing is ever enqueued; always empty."""
    return []
