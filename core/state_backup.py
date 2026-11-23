"""Local state snapshots: data/*.json + memory/jarvis.db -> backups/state/<stamp>-<reason>/.

Only Lucy's own process snapshots (data_paths.real_data()). Never raises into the caller.
Off-machine encrypted backup is a separate, later gap (ADR-026 B3) and is not built here.
"""
from __future__ import annotations

import shutil
import sqlite3
import threading
import time
from datetime import datetime
from pathlib import Path

from core import data_paths
from core.jarvis_log import swallowed as _swallowed

KEEP_LAST = 10          # engineering bound: newest snapshots always kept
KEEP_DAILY_DAYS = 14    # plus the newest snapshot of each of the last N days
_SECRET_PARTS = ("token", "secret", "key")
# Not snapshotted (privacy, C6): the acquaintance book holds raw Eray lines that are deleted once evaluated / on a
# forget; a 10 + 14 day copy would keep them.
_SKIP_PREFIXES = ("acquaintance.json",)
_LOCK = threading.Lock()


def _data_dir() -> Path:
    return data_paths.data_base()   # an isolated root (automated run) snapshots its own copy, never Eray's data/


def _db_path() -> Path:
    return data_paths.state_path("memory", "jarvis.db")


def _out_root() -> Path:
    return data_paths.state_path("backups", "state")


def _is_secret(name: str) -> bool:
    low = name.lower()
    return low == ".env" or any(p in low for p in _SECRET_PARTS)


def _skipped(name: str) -> bool:
    """Secret or privacy-excluded file: never copied into a snapshot, never restored from one."""
    return _is_secret(name) or name.lower().startswith(_SKIP_PREFIXES)


def _copy_db(src: Path, dst: Path) -> None:
    s = sqlite3.connect(f"file:{src.as_posix()}?mode=ro", uri=True, timeout=5)
    try:
        d = sqlite3.connect(str(dst))
        try:
            s.backup(d)
        finally:
            d.close()
    finally:
        s.close()


def _prune(root: Path, now: float | None = None) -> list[str]:
    """Keep newest KEEP_LAST + newest per day for KEEP_DAILY_DAYS days; delete the rest."""
    dirs = sorted((p for p in root.iterdir() if p.is_dir() and p.name[:15].replace("-", "").isdigit()),
                  key=lambda p: p.name, reverse=True)
    keep = {p.name for p in dirs[:KEEP_LAST]}
    cutoff = datetime.fromtimestamp((now or time.time()) - KEEP_DAILY_DAYS * 86400).strftime("%Y%m%d")
    seen_days: set[str] = set()
    for p in dirs:                                  # newest first -> first seen per day is that day's newest
        day = p.name[:8]
        if day >= cutoff and day not in seen_days:
            seen_days.add(day)
            keep.add(p.name)
    removed = []
    for p in dirs:
        if p.name not in keep:
            shutil.rmtree(p, ignore_errors=True)
            removed.append(p.name)
    return removed


def snapshot(reason: str = "manual") -> Path | None:
    """Create a snapshot; returns its folder or None (not Lucy's process / failure). Never raises."""
    try:
        if not data_paths.real_data():
            return None
        with _LOCK:
            safe = "".join(c for c in reason if c.isalnum() or c in "-_")[:24] or "manual"
            root = _out_root()
            dest = root / f"{datetime.now().strftime('%Y%m%d-%H%M%S')}-{safe}"
            n = 1
            while dest.exists():
                n += 1
                dest = root / f"{datetime.now().strftime('%Y%m%d-%H%M%S')}-{safe}-{n}"
            dest.mkdir(parents=True)
            data = _data_dir()
            if data.is_dir():
                for f in data.glob("*.json"):
                    if f.is_file() and not _skipped(f.name):
                        try:
                            shutil.copy2(f, dest / f.name)
                        except OSError:
                            _swallowed(f"state_backup copy {f.name}")
            db = _db_path()
            if db.is_file():
                try:
                    _copy_db(db, dest / db.name)
                except (OSError, sqlite3.Error):
                    _swallowed("state_backup db")
            try:
                _prune(root)
            except (OSError, ValueError):
                _swallowed("state_backup prune")
            return dest
    except Exception:  # noqa: BLE001 — yedek asla çağıranı (Lucy'nin açılış/kapanışı) düşürmemeli
        _swallowed("state_backup snapshot")
        return None


def snapshot_async(reason: str = "start") -> threading.Thread:
    """Run snapshot in a daemon thread so startup is not slowed."""
    th = threading.Thread(target=snapshot, args=(reason,), name="state-backup", daemon=True)
    th.start()
    return th


def restore(snapshot_dir, dry_run: bool = True) -> list[str]:
    """List what would be restored (relative file names). With dry_run=False, copies files back
    (db via sqlite backup). There is no automatic restore; this is a manual tool."""
    src = Path(snapshot_dir)
    items = sorted(p.name for p in src.iterdir() if p.is_file() and not _skipped(p.name)) if src.is_dir() else []
    if dry_run:
        return items
    for name in items:
        if name.endswith(".db"):
            _copy_db(src / name, _db_path())
        else:
            shutil.copy2(src / name, _data_dir() / name)
    return items
