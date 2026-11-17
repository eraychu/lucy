"""Poz izi (Faz 0): her poz değişimini `kaynak | eski -> yeni | neden` olarak kaydeder.

Davranış değiştirmez; yalnız gözlemler. system.log'a `pose_trace` kategorisiyle yazar
ve son 200 kaydı RAM'de tutar (`recent()`), böylece oturma bozulmasının yolu görülür.
"""
from __future__ import annotations
from core.jarvis_log import swallowed as _swallowed

import threading
import time
from collections import deque

_LOCK = threading.Lock()
_RING: deque[dict] = deque(maxlen=200)


def trace(source: str, old, new, reason: str = "", *, ignored: bool = False) -> None:
    old_s = str(old or "-")
    new_s = str(new or "-")
    if old_s == new_s and not ignored:
        return
    entry = {
        "ts": time.time(),
        "source": str(source or "?")[:48],
        "old": old_s,
        "new": new_s,
        "reason": str(reason or "")[:160],
        "ignored": bool(ignored),
    }
    with _LOCK:
        _RING.append(entry)
    arrow = "-x>" if ignored else "->"
    msg = f"{entry['source']} | {old_s} {arrow} {new_s} | {entry['reason'] or '-'}"
    try:
        from core.system_log import system_log

        system_log("info", "pose_trace", msg, echo_console=False)
    except Exception:
        _swallowed()


def recent(n: int = 50) -> list[dict]:
    with _LOCK:
        return list(_RING)[-max(1, int(n)):]
