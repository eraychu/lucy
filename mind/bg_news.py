"""Finished background results held as news for Lucy (2026-12-05, "background/repeating jobs always speak").

A background / scheduled task that finishes used to be spoken at once (`mind/bg_events`), mid-conversation or for a
trivial repeat. Now the routine result of HER OWN job (task record provenance `lucy_hedefi`) that is a clear success
(`core/tool_result.classify` ok) is a FACT she holds; Eray's one-offs, cancels, failures and anything not clearly
successful are still spoken at once (security review 1, MUST 8: `core/tasks` marks a refused red line / approval
timeout / "YAPILMADI" as `completed`, so they must never go untold). It sits here as untold news, the urge channel `haber` rises and
her life loop is woken (the same road a finished mission of Eray's takes, `core/task_engine/report.ResultDesk`);
whether and when she tells it is her decision (`soyle` with `"anlatilan"`, which marks it told). The chat context
already lists the live tasks with their results (`[CANLI ARKA PLAN GÖREVLERİ]`), so asking "ne çıktı?" never depends
on this list.

`core/task_engine/hooks.untold_news()` merges `untold()` into the one list her snapshot reads and
`hooks.mark_told()` falls through to `mark_told()` here, so the life loop needs no new code.

Not here: reminders Eray asked to be told at a time (they stay on the alert path), failures and cancels (spoken now), the
video-watch commentary (a time-bound reaction, not news). In memory only; a restart drops what she had not told (the
task records themselves are not affected).
"""
from __future__ import annotations

import threading
import time
from collections import OrderedDict

from core.jarvis_log import swallowed as _swallowed

_MAX_ITEMS = 12      # engineering bound (ADR-044): untold results kept (prompt size); the oldest is dropped
_TEXT_MAX = 600      # engineering bound: one result's text as it reaches her snapshot
_STRENGTH = 0.6      # the same routine-news urge strength the mission desk uses for a routine result

_LOCK = threading.Lock()
_ITEMS: "OrderedDict[str, dict]" = OrderedDict()


def _life_ready() -> bool:
    """Her life loop is live in this process (`yasam.v1` on, real data). Otherwise nothing could tell it later."""
    try:
        from core.mind import self_loop

        return bool(self_loop.etkin())
    except (ImportError, AttributeError):
        _swallowed()
        return False


def _feed(title: str) -> bool:
    try:
        from core.mind import self_loop, urges

        if "haber" not in urges.CHANNELS:
            return False
        urges.feed("haber", _STRENGTH, f"arka plan işi bitti: {title[:60]}")
        self_loop.uyandir("is_haber", f"Bir arka plan işi bitti: {title[:120]}")
        return True
    except (ImportError, AttributeError, KeyError, ValueError, TypeError):
        _swallowed()
        return False


def note(task_id: str, title: str, text: str, kind: str = "done") -> bool:
    """Hold a finished background job's result as untold news and let the `haber` urge rise. True = her life loop owns
    the telling now (the caller must not speak it); False = nothing took it (the caller tells it as before, nothing is
    lost). Never raises."""
    try:
        tid = str(task_id or "").strip()
        if not tid or not _life_ready():
            return False
        item = {"mid": tid, "is_adi": str(title or "arka plan işi")[:120], "text": str(text or "").strip()[:_TEXT_MAX],
                "kind": str(kind or "done"), "t": time.time()}
        with _LOCK:
            _ITEMS[tid] = item
            while len(_ITEMS) > _MAX_ITEMS:
                _ITEMS.popitem(last=False)
        if _feed(item["is_adi"]):
            return True
        with _LOCK:
            _ITEMS.pop(tid, None)
        return False
    except Exception:  # noqa: BLE001 — the caller falls back to speaking; a result is never lost here
        _swallowed()
        return False


def untold() -> list[dict]:
    """Untold background results, oldest first: [{mid, is_adi, text, kind, t}] (data, not her words)."""
    with _LOCK:
        return [dict(x) for x in _ITEMS.values()]


def mark_told(mid: str) -> bool:
    """She told it (her `soyle` decision named it in `anlatilan`): it leaves the list."""
    with _LOCK:
        return _ITEMS.pop(str(mid), None) is not None


def reset_for_tests() -> None:
    with _LOCK:
        _ITEMS.clear()
