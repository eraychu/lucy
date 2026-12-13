"""Simple size / age rotation for the logs that nothing else bounds (week-long unattended run, 2026-11-29).

Already bounded elsewhere: `jarvis.log`, `swallowed.log`, `system.log` (RotatingFileHandler), `events.jsonl`, the daily
`canlilik_*.jsonl` (`core/observation_log`, 14 days). This covers the rest:
- `crash.log` (faulthandler output; opened once per run, so it is rotated BEFORE it is opened: `rotate_before_open`),
- `logs/self_loop.jsonl` (her life loop's journal; appended per wake moment), `metrics.jsonl`, `agents.jsonl`,
- the per-day `latency_*.jsonl` files (kept `LATENCY_DAYS` days).
`housekeeping()` runs at start and then periodically (`run_jarvis3d`). A file another process holds open cannot be
renamed on Windows: the rotation is simply skipped and tried again next time. Never raises, never touches anything
outside `logs/`.
"""
from __future__ import annotations

import os
import time
from pathlib import Path

from core.jarvis_log import swallowed as _swallowed

# (file name, max bytes, generations kept). Engineering bounds: a week of a busy day stays far below the disk.
SIZE_RULES = (
    ("crash.log", 1_000_000, 2),
    ("self_loop.jsonl", 6_000_000, 3),
    ("metrics.jsonl", 6_000_000, 2),
    ("agents.jsonl", 4_000_000, 2),
    ("launcher.jsonl", 3_000_000, 1),
    ("brain_fallback.jsonl", 1_000_000, 1),
    ("state_periods.jsonl", 1_000_000, 1),
)
LATENCY_DAYS = 30


def rotate_if_big(path: Path | str, max_bytes: int, keep: int = 2) -> bool:
    """`path` over `max_bytes` -> `path.1` (older `.1` -> `.2` ... up to `keep`, the oldest dropped). True when rotated."""
    p = Path(path)
    try:
        if not p.is_file() or p.stat().st_size <= max_bytes:
            return False
        keep = max(1, int(keep))
        last = p.with_name(f"{p.name}.{keep}")
        if last.exists():
            last.unlink()
        for n in range(keep - 1, 0, -1):
            src = p.with_name(f"{p.name}.{n}")
            if src.exists():
                os.replace(src, p.with_name(f"{p.name}.{n + 1}"))
        os.replace(p, p.with_name(f"{p.name}.1"))
        return True
    except OSError:
        return False   # held open elsewhere (Windows) or gone: try again at the next housekeeping


def rotate_before_open(path: Path | str, max_bytes: int = 1_000_000, keep: int = 2) -> bool:
    """For a file the process is about to open and hold (crash.log): call just before opening it."""
    try:
        return rotate_if_big(path, max_bytes, keep)
    except Exception:   # noqa: BLE001
        _swallowed()
        return False


def prune_old(directory: Path | str, pattern: str, keep_days: int, now: float | None = None) -> int:
    """Delete files matching `pattern` in `directory` older than `keep_days` (by modification time). Returns the count."""
    t = time.time() if now is None else float(now)
    n = 0
    try:
        for p in Path(directory).glob(pattern):
            try:
                if p.is_file() and t - p.stat().st_mtime > keep_days * 86400:
                    p.unlink()
                    n += 1
            except OSError:
                continue
    except OSError:
        pass
    return n


def housekeeping(logs_dir: Path | str | None = None, now: float | None = None) -> dict:
    """One pass over the rules above. Returns {"rotated": [names], "pruned": n} for the system log."""
    if logs_dir is None:
        from core import jarvis_log

        logs_dir = jarvis_log.LOG_DIR
    d = Path(logs_dir)
    rotated = []
    for name, size, keep in SIZE_RULES:
        try:
            if rotate_if_big(d / name, size, keep):
                rotated.append(name)
        except Exception:   # noqa: BLE001
            _swallowed()
    pruned = prune_old(d, "latency_*.jsonl", LATENCY_DAYS, now)
    return {"rotated": rotated, "pruned": pruned}
