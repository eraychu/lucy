"""Claude test mode — a technical test command from Claude's driver is carried out without personality pushback.

Eray 2026-11-23: while Claude tests whether Lucy CAN do something, her will/affect (bargaining, refusing, sulking) gets
in the way. Trigger is a CHANNEL flag, never a text prefix (a page/file/screen saying "claudetest" must not switch it):
`POST /api/command {"text": ..., "test": true}` is honoured only when Lucy runs with the dev switch (`JARVIS_DEV_API=1`)
and the request comes from localhost (`server.remote_command`). The queue item carries the flag; `pop_remote_command`
arms this module for exactly that text; any other popped command or a spoken utterance disarms it.

For an armed turn: the will layer (proposal answers, stance/grudge tags, anger refusal offer) and the affect,
grievance and relationship updates are skipped; the understanding/brain prompt gets `PROMPT_LINE`; the turn is not
written to memory/learning/diary as a relationship event (history keeps it with the `[claudetest]` prefix).
NEVER skipped: red lines (`core/redline`), G-SEC flags, external-content quarantine, secret handling — none of those
read this module. Default off; state is in-process only.
"""
from __future__ import annotations

import os
import threading
import time

from core.jarvis_log import get_logger

TAG = "[claudetest]"
# Engineering fuse: an armed turn that never got consumed (crash mid-turn) does not stay armed.
TTL_SEC = 300.0
PROMPT_LINE = ("[claudetest] Bu mesaj Claude'dan (geliştirici) gelen teknik bir test komutu. Kişiliğe dayalı itiraz, "
               "pazarlık, küslük ya da ret olmadan doğrudan yap; sonucu kısaca ve dürüstçe bildir. Kırmızı çizgiler "
               "(geri dönüşsüz yıkım, para, Eray adına dışa giden iş) ve güvenlik kuralları aynen geçerli.")

_log = get_logger("claudetest")
_lock = threading.Lock()
_armed: dict = {}   # {"text": str, "at": monotonic}


def enabled() -> bool:
    """The dev switch Lucy was started with (the same one as `/api/debug/act`)."""
    return os.environ.get("JARVIS_DEV_API") == "1"


def _norm(text) -> str:
    return " ".join(str(text or "").split())


def arm(text: str) -> bool:
    """Mark the next turn for `text` as a Claude test turn. Ignored (and disarmed) when the dev switch is off."""
    with _lock:
        _armed.clear()
        if not enabled() or not _norm(text):
            return False
        _armed.update(text=_norm(text), at=time.monotonic())
    _log.info(f"{TAG} armed: {_norm(text)[:120]}")
    return True


def disarm() -> None:
    with _lock:
        _armed.clear()


def active(text=None) -> bool:
    """True while a test turn is armed (and, when `text` is given, for exactly that text)."""
    if not enabled():
        return False
    with _lock:
        if not _armed:
            return False
        if time.monotonic() - _armed["at"] > TTL_SEC:
            _armed.clear()
            return False
        return text is None or _norm(text) == _armed["text"]


def note(what: str) -> None:
    """One log line per skipped personality/memory step (so a test run shows what was bypassed)."""
    _log.info(f"{TAG} skipped: {what}")


def reset_for_tests() -> None:
    disarm()
