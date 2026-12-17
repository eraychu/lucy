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

from core.jarvis_log import swallowed as _swallowed

from core.data_paths import log_dir as _log_dir

LOG_DIR = _log_dir()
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
    if os.getenv("JARVIS_FAKE_MIC") == "1" and kind in ("task_started", "tool_started"):
        from core import latency
        voice_turn = latency.current_voice_turn_id()
        if voice_turn:
            ev["voice_turn_id"] = voice_turn
    with _lock:
        if os.getenv("JARVIS_FAKE_MIC") == "1" and kind == "tool_started" and task_id:
            # A parallel tool worker does not own the dialog's thread-local measurement.
            for started in reversed(_recent):
                if started["task_id"] == task_id and started["kind"] == "task_started":
                    if started.get("voice_turn_id"):
                        ev["voice_turn_id"] = started["voice_turn_id"]
                    break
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
