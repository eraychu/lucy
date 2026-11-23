"""Single SQLite access point for Lucy's memory DB (`memory/jarvis.db`).

Path rule (`default_path`), in order:
1. `JARVIS_DB_PATH` env if set (tests, eval harnesses, subprocesses that must share a DB);
1b. `<JARVIS_DATA_ROOT>/memory/jarvis.db` for an automated run on an isolated root (`core.data_paths`);
2. the real `memory/jarvis.db` for Lucy's own process only (`core.data_paths.real_data()`: entrypoints and the
   children they spawn);
3. everything else (tests, `python -c`, ad-hoc and `tools/` scripts) -> a per-process temp DB, so nothing but Lucy
   can write Eray's real memory by default. A test process also exports its temp path in `JARVIS_DB_PATH`, so a tool
   subprocess it starts cannot fall through to the real DB. A `tools/` script that falls back says so on stderr once.
A hand-run CLI that must read Eray's real memory (`galaxy.py`, `tools/memory_measure.py`, `tools/liveliness.py`)
opts in with `opt_in_real_db()` in its `__main__` (DB only: `data/*` files stay on the temp rule).

Connection rules (`connect`): one busy timeout (Python's sqlite3 `timeout` IS the busy handler), `foreign_keys=ON`
on every connection, default journal mode (no WAL: no lock contention was ever observed and WAL breaks the
read-only backup opener), and `with connect() as db:` commits/rolls back AND closes the connection (hygiene; the
old code relied on refcounting to close, which worked but was implicit).
"""
from __future__ import annotations

import os
import sqlite3
import sys
import tempfile
import threading
from pathlib import Path
from typing import Callable

from core import data_paths

BASE_DIR = data_paths.BASE_DIR
REAL_DB = BASE_DIR / "memory" / "jarvis.db"
ENV = "JARVIS_DB_PATH"
BUSY_TIMEOUT_SEC = 15.0          # engineering: how long a writer waits for another writer's lock


def _argv0() -> Path | None:
    try:
        return Path(sys.argv[0]).resolve()
    except (OSError, ValueError, IndexError):
        return None


def opt_in_real_db() -> None:
    """Point this process (and its children) at the real DB; call at the top of a hand-run CLI's `__main__`, before
    the first connect. DB only (no `JARVIS_REAL_DATA`, so `data/*` writers stay on temp); an explicit
    `JARVIS_DB_PATH` (a test or harness) still wins."""
    os.environ.setdefault(ENV, str(REAL_DB))


_noted_lock = threading.Lock()
_noted = False


def _note_tool_temp(p: Path) -> None:
    """A hand-run `tools/` script on the temp DB says so once, so an empty result is not mistaken for real memory."""
    global _noted
    if _noted:
        return   # decided once per process (argv0 resolve is slow on Windows and this runs per default_path call)
    with _noted_lock:
        if _noted:
            return
        _noted = True
    a = _argv0()
    if a is None or a.parent != BASE_DIR / "tools":
        return
    print(f"[memory.db] geçici DB kullanılıyor (gerçek bellek değil): {p}", file=sys.stderr)


_fresh_lock = threading.Lock()
_fresh_done = False


def _temp_path() -> Path:
    """Per-process scratch DB. Windows reuses PIDs and nothing cleans `lucy_test_data/<pid>/`, so a file left by a
    dead process with the same PID is removed on this process's first use (no live process can share our PID)."""
    global _fresh_done
    d = Path(tempfile.gettempdir()) / "lucy_test_data" / str(os.getpid())
    d.mkdir(parents=True, exist_ok=True)
    p = d / "jarvis.db"
    with _fresh_lock:
        if not _fresh_done:
            _fresh_done = True
            for stale in (p, p.with_name(p.name + "-journal")):
                try:
                    stale.unlink(missing_ok=True)
                except OSError:
                    pass   # best effort: a leftover only means old scratch rows, never real data
    return p


def default_path() -> Path:
    val = os.getenv(ENV)
    if val:
        return Path(val)
    if data_paths.isolated_root() is not None:   # automated run: its seeded private copy, never Eray's DB
        return data_paths.state_path("memory", "jarvis.db")
    if data_paths.real_data():
        return REAL_DB
    p = _temp_path()
    if data_paths.under_tests():
        os.environ[ENV] = str(p)   # children of a test inherit the temp DB, never the real one
    else:
        _note_tool_temp(p)
    return p


class _Connection(sqlite3.Connection):
    """`with` = transaction (commit / rollback) + close."""

    def __exit__(self, exc_type, exc, tb):
        try:
            return super().__exit__(exc_type, exc, tb)
        finally:
            self.close()


def connect(path: Path | str | None = None, *, rows: bool = False) -> sqlite3.Connection:
    """Open the memory DB (`path` or `default_path()`); `rows=True` -> `sqlite3.Row` rows."""
    db = sqlite3.connect(str(path or default_path()), timeout=BUSY_TIMEOUT_SEC, factory=_Connection)
    if rows:
        db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


_once_lock = threading.RLock()   # re-entrant: DDL may call another once-guarded init
_once_done: set[tuple] = set()


def _file_key(path: Path | str | None) -> tuple | None:
    """Identity of the DB file + its schema cookie (header bytes 40..43). The cookie changes on any DDL and when a
    snapshot is restored in place (`state_backup.restore` uses the backup API on the same inode), so a dropped /
    restored-older / truncated schema re-runs the DDL instead of being trusted from memory."""
    p = Path(path or default_path())
    try:
        st = p.stat()
        with open(p, "rb") as f:
            header = f.read(100)
    except OSError:
        return None
    if len(header) < 44:
        return None   # empty / not yet a SQLite file: run the DDL
    birth = getattr(st, "st_birthtime_ns", st.st_ctime_ns)
    return (str(p.resolve()), st.st_ino, birth, header[40:44])


def run_once(tag: str, path: Path | str | None, fn: Callable[[], None]) -> None:
    """Run schema DDL `fn` once per (tag, DB file). A new / deleted-and-recreated file runs it again."""
    key = _file_key(path)
    if key is not None and (tag, *key) in _once_done:
        return
    with _once_lock:
        key = _file_key(path)
        if key is not None and (tag, *key) in _once_done:
            return
        fn()
        key = _file_key(path)   # the file exists now (fn created it)
        if key is not None:
            _once_done.add((tag, *key))


def reset_once_for_tests() -> None:
    with _once_lock:
        _once_done.clear()


if data_paths.under_tests() and not os.getenv(ENV):
    default_path()   # export the temp DB now, so even a tool subprocess started before any DB use stays off the real DB
