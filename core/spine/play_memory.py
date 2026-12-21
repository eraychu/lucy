"""Persist only task-scoped, independently checked outcomes. No window-title replay."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import time
from typing import Any

from core import data_paths
from core.jarvis_log import swallowed as _swallowed

_KEY_RE = re.compile(r"[^a-z0-9._-]+")
_MAX_WINDOWS = 30


def normalize_window_key(window_label: str) -> str:
    raw = str(window_label or "default").strip().lower()
    # Keep concise stable stem (strip PID/HWND noise if present)
    stem = _KEY_RE.sub("_", raw).strip("_")[:64]
    return stem or "default"


def _store_path(store_path: Path | None = None) -> Path:
    if store_path is not None:
        return Path(store_path)
    return data_paths.data_file("JARVIS_SPINE_MEMORY_FILE", "spine_play_memory.json")


def _read_all(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError, TypeError):
        _swallowed()
        return {}


def _entry_key(window_key, task_id, revision):
    return hashlib.sha256(f"{window_key}\0{task_id}\0{revision}".encode()).hexdigest()


def load_play_context(
    window_key: str,
    *,
    task_id: str = "",
    revision: int = 0,
    max_age_s: float = 86400.0,
    store_path: Path | None = None,
) -> dict[str, Any] | None:
    """Return persisted play context for `window_key` if fresh, else None."""
    if not task_id:
        return None
    key = _entry_key(window_key, task_id, revision)
    data = _read_all(_store_path(store_path))
    entry = data.get(key)
    if not isinstance(entry, dict):
        return None
    if (entry.get("version") != 2 or not _verified(entry) or entry["task_id"] != task_id
            or entry["revision"] != revision):
        return None
    try:
        age = time.time() - float(entry.get("updated_at"))
    except (TypeError, ValueError):
        return None
    return dict(entry) if 0 <= age <= max_age_s else None


def _verified(snapshot):
    return (snapshot.get("proof") == "field_readback" and snapshot.get("done") is True
            and bool(snapshot.get("task_id")) and type(snapshot.get("revision")) is int
            and snapshot.get("stop_reason") in ("verified", "already_satisfied"))


def field_reader(hwnd: int, field: str, expected: str):
    """Resolve the same named control in the pinned window on each independent read."""
    from tools import uia_hands
    be = uia_hands.BACKEND
    identity = None

    def read():
        tgt, _ = be.resolve(field, hex(hwnd), True)
        if (not tgt or tgt.password or tgt.name != field or tgt.root_hwnd != hwnd
                or not tgt.runtime_id or tgt.ctype not in uia_hands.EDIT_TYPES):
            return None
        state = be.read_state(tgt, be.patterns(tgt.elem))
        return (tgt.pid, tgt.runtime_id), state.get("value") == expected

    def check():
        nonlocal identity
        done, result, exc = be.call(read, 0.6)
        if not done or exc or not result:
            return False
        if identity is None:
            identity = result[0]
        return identity == result[0] and result[1]
    return check


def save_play_context(
    window_key: str,
    *,
    window_label: str,
    goal: str,
    snapshot: dict[str, Any],
    mission_id: str = "",
    store_path: Path | None = None,
) -> dict[str, Any]:
    if not _verified(snapshot):
        return {"verified_steps": 0, "done": False}
    key = _entry_key(window_key, snapshot["task_id"], snapshot["revision"])
    path = _store_path(store_path)
    data = _read_all(path)
    entry = {k: snapshot[k] for k in ("task_id", "revision", "proof", "done", "stop_reason")}
    entry.update(version=2, verified_steps=int(snapshot["stop_reason"] == "verified"),
                 mission_id=mission_id, updated_at=time.time())
    data[key] = entry

    # Bound total stored windows
    if len(data) > _MAX_WINDOWS:
        ranked = sorted(
            data.items(),
            key=lambda kv: float(kv[1].get("updated_at") or 0.0) if isinstance(kv[1], dict) else 0.0,
            reverse=True,
        )
        data = dict(ranked[:_MAX_WINDOWS])

    try:
        data_paths.atomic_write_json(path, data, indent=2)
    except (OSError, ValueError, TypeError):
        _swallowed()
    return entry


def sync_mission_progress(
    mission_id: str,
    window_label: str,
    goal: str,
    snapshot: dict[str, Any],
    *,
    store_root: Path | None = None,
) -> str:
    """Update a matching active `Mission` with verified play memory and evidence."""
    try:
        from core.task_engine.mission import MissionStore

        if not mission_id or not _verified(snapshot):
            return ""
        store = MissionStore(root=store_root)
        applied = store.record_field_readback(mission_id, snapshot["task_id"], snapshot.get("mission_revision"))
        return mission_id if applied else ""
    except (ImportError, OSError, ValueError, TypeError, AttributeError):
        _swallowed()
        return ""
