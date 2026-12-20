"""Persistent play & task memory for `LiveSpine` (survives 120s motor slices & restarts).

Stores compact per-window `{working_memory, spatial, last_goal, last_summary, verified_steps,
mission_id, updated_at}` via `core.data_paths.data_file("JARVIS_SPINE_MEMORY_FILE", ...)` so
tests and isolated runs NEVER pollute real `data/`.

Optionally syncs verified progress into `core/task_engine/mission.py` (`Mission.oyun_hafiza`
+ `Mission.add_evidence("live_control", ...)`) without lifting the 120s motor safety cap.
"""
from __future__ import annotations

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


def load_play_context(
    window_key: str,
    *,
    max_age_s: float = 86400.0,
    store_path: Path | None = None,
) -> dict[str, Any] | None:
    """Return persisted play context for `window_key` if fresh, else None."""
    key = normalize_window_key(window_key)
    data = _read_all(_store_path(store_path))
    entry = data.get(key)
    if not isinstance(entry, dict):
        return None
    updated_at = float(entry.get("updated_at") or 0.0)
    if max_age_s > 0 and updated_at > 0 and (time.time() - updated_at) > max_age_s:
        return None
    return dict(entry)


def save_play_context(
    window_key: str,
    *,
    window_label: str,
    goal: str,
    snapshot: dict[str, Any],
    mission_id: str = "",
    store_path: Path | None = None,
) -> dict[str, Any]:
    """Persist working memory, spatial object memory, and progress summary atomically."""
    key = normalize_window_key(window_key)
    path = _store_path(store_path)
    data = _read_all(path)
    prev = data.get(key) if isinstance(data.get(key), dict) else {}

    eff = int(snapshot.get("effective_interactions") or 0)
    verified_steps = int(prev.get("verified_steps") or 0) + (1 if eff > 0 or snapshot.get("done") else 0)
    wm = snapshot.get("working_memory")
    working_mem = dict(wm) if isinstance(wm, dict) else {}
    spatial = snapshot.get("spatial")
    spatial_dict = dict(spatial) if isinstance(spatial, dict) else {"seq": 0, "objects": []}

    entry: dict[str, Any] = {
        "window_label": str(window_label or key)[:120],
        "last_goal": str(goal or "")[:240],
        "last_summary": str(snapshot.get("summary") or "")[:300],
        "stop_reason": str(snapshot.get("stop_reason") or "")[:40],
        "done": bool(snapshot.get("done")),
        "verified_steps": verified_steps,
        "effective_interactions": eff,
        "mission_id": str(mission_id or prev.get("mission_id") or "")[:32],
        "working_memory": working_mem,
        "spatial": spatial_dict,
        "compass": list(snapshot.get("compass") or [0.0, 0.0])[:2],
        "updated_at": round(time.time(), 3),
    }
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

        store = MissionStore(root=store_root)
        target = None
        if mission_id:
            target = store.load(mission_id)
        if target is None and store_root is not None:
            goal_cf = str(goal or "").strip().casefold()
            for m in store.active():
                if goal_cf and (goal_cf in m.goal.casefold() or m.goal.casefold() in goal_cf):
                    target = m
                    break
        if target is None:
            return ""
        eff = int(snapshot.get("effective_interactions") or 0)
        done = bool(snapshot.get("done"))
        ok = done or eff > 0
        summary = str(snapshot.get("summary") or snapshot.get("stop_reason") or "").strip()
        detail = f"{window_label}: done={done}, etkili={eff}, ozet={summary[:160]}"
        target.oyun_hafiza = {
            "window_label": str(window_label or "")[:120],
            "working_memory": dict(snapshot.get("working_memory") or {}),
            "spatial": dict(snapshot.get("spatial") or {}),
            "effective_interactions": eff,
            "stop_reason": str(snapshot.get("stop_reason") or "")[:40],
            "updated_at": round(time.time(), 3),
        }
        target.add_evidence("live_control", ok=ok, detail=detail)
        store.save(target)
        return str(target.id)
    except (ImportError, OSError, ValueError, TypeError, AttributeError):
        _swallowed()
        return ""
