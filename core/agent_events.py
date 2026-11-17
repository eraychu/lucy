"""Ajan olay veriyolu.

Araç çağrıları, adımlar, anomaliler ve kararlar buradan geçer.
- Süreç içi abonelere yayın (Observer, canlı ses, arayüz).
- `logs/agents.jsonl` dosyasına yazılır (denetim izi).
"""
import json
import os
import threading
import time
import uuid
from collections import deque
from pathlib import Path

from core.jarvis_log import swallowed as _swallowed

LOG_DIR = Path(os.environ.get("JARVIS_LOG_DIR") or (Path(__file__).resolve().parent.parent / "logs"))
AGENT_LOG = LOG_DIR / "agents.jsonl"

_lock = threading.Lock()
_jsonl_lock = threading.Lock()
_subscribers: list = []
_recent: deque = deque(maxlen=800)


def new_task_id(prefix: str = "t") -> str:
    return f"{prefix}{uuid.uuid4().hex[:8]}"


def subscribe(fn) -> None:
    """Olay dinleyicisi ekle (imza: fn(event: dict)). Aynı fonksiyon iki kez eklenmez."""
    with _lock:
        if fn not in _subscribers:
            _subscribers.append(fn)


def unsubscribe(fn) -> None:
    with _lock:
        if fn in _subscribers:
            _subscribers.remove(fn)


def emit(kind: str, task_id: str = "", **fields) -> dict:
    """Olayı yayınlar ve diske yazar. Asla hata fırlatmaz."""
    ev = {"ts": round(time.time(), 3), "kind": kind, "task_id": task_id or ""}
    ev.update({k: v for k, v in fields.items() if v is not None})
    with _lock:
        _recent.append(ev)
        subs = list(_subscribers)
    for fn in subs:
        try:
            fn(ev)
        except Exception:
            _swallowed()
    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        line = json.dumps(ev, ensure_ascii=False, default=str)
        with _jsonl_lock:
            try:
                if AGENT_LOG.exists() and AGENT_LOG.stat().st_size > 5_000_000:
                    bak = AGENT_LOG.with_suffix(".jsonl.bak")
                    if bak.exists():
                        bak.unlink()
                    AGENT_LOG.rename(bak)
            except Exception:
                _swallowed()
            with open(AGENT_LOG, "a", encoding="utf-8") as fh:
                fh.write(line + "\n")
    except Exception:
        _swallowed()
    return ev


def recent(n: int = 50, task_id: str | None = None, kind: str | None = None) -> list[dict]:
    with _lock:
        items = list(_recent)
    if task_id:
        items = [e for e in items if e.get("task_id") == task_id]
    if kind:
        items = [e for e in items if e.get("kind") == kind]
    return items[-n:]
