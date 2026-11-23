"""ActionLedger — Lucy "yaptım" diyebileceği eylemleri yalnız DOĞRULANINCA kaydeder.

Eskiden `send_action` aksiyonu gönderir göndermez `self_state`'e "yapıldı"
yazıyordu; frontend klibi oynatamasa bile Lucy "el salladım" diyebiliyordu.
Şimdi:
  pending(id)  -> gönderildi, henüz yapılmadı
  confirm(id)  -> frontend `action_done` gönderdi -> self_state.record_action
  süresi dolan bekleyenler "doğrulanmadı" olarak düşer, kaydedilmez.
"""
from __future__ import annotations
from core.jarvis_log import swallowed as _swallowed

import threading
import time
from collections import deque

PENDING_TTL_SEC = 20.0

_LOCK = threading.Lock()
_pending: dict[str, deque] = {}
_done: deque[dict] = deque(maxlen=30)
_expired: deque[dict] = deque(maxlen=30)
_failed: deque[dict] = deque(maxlen=20)


def pending(action_id: str, params: dict | None = None) -> None:
    aid = str(action_id or "").strip()
    if not aid:
        return
    with _LOCK:
        _expire()
        _pending.setdefault(aid, deque()).append({"id": aid, "params": params or {}, "ts": time.time()})


def extend(action_id: str, ttl_sec: float) -> bool:
    """A long action (a route) keeps its newest pending item (the one just started) alive longer: a per-item
    TTL (engineering expiry), no global timer."""
    aid = str(action_id or "").strip()
    with _LOCK:
        _expire()
        q = _pending.get(aid)
        if not q:
            return False
        q[-1]["ttl"] = float(ttl_sec)
        q[-1]["ts"] = time.time()
        return True


def confirm(action_id: str) -> bool:
    """Frontend aksiyonu bitirdi. Bekleyen varsa kaydet ve True döndür."""
    aid = str(action_id or "").strip()
    with _LOCK:
        _expire()
        q = _pending.get(aid)
        if not q:
            return False
        item = q.popleft()
        if not q:
            _pending.pop(aid, None)
        item["done_at"] = time.time()
        _done.append(item)
    try:
        from core import self_state

        self_state.record_action(aid, item.get("params") or {})
    except Exception:
        _swallowed()
    return True


def fail(action_id: str, reason: str = "") -> None:
    """Eylem denendi ama YAPILAMADI (ör. oturacak pencere yok): bekleyenden düş, nedenle kaydet."""
    aid = str(action_id or "").strip()
    with _LOCK:
        q = _pending.get(aid)
        if q:
            q.popleft()
            if not q:
                _pending.pop(aid, None)
        _failed.append({"id": aid, "reason": str(reason or "")[:120], "ts": time.time()})


def recent_failures(within_sec: float = 300.0) -> list[dict]:
    now = time.time()
    with _LOCK:
        return [f for f in _failed if now - f["ts"] <= within_sec]


def _expire() -> None:
    now = time.time()
    for aid in list(_pending):
        q = _pending[aid]
        while q and now - q[0]["ts"] > q[0].get("ttl", PENDING_TTL_SEC):
            _expired.append(q.popleft())
        if not q:
            _pending.pop(aid, None)


def snapshot() -> dict:
    with _LOCK:
        _expire()
        return {"pending": [i["id"] for q in _pending.values() for i in q],
                "done": [i["id"] for i in list(_done)[-8:]],
                "unconfirmed": [i["id"] for i in list(_expired)[-8:]],
                "failed": [f"{f['id']}: {f['reason']}" for f in list(_failed)[-5:]]}


def reset() -> None:
    with _LOCK:
        _pending.clear()
        _done.clear()
        _expired.clear()
        _failed.clear()
