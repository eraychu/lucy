"""memory/db.py: one path rule (env / real for Lucy + tools CLI / temp otherwise), foreign_keys on every
connection, `with` commits + closes, initialize_knowledge DDL once per DB file, all openers go through it."""
import os
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

os.environ.pop("JARVIS_REAL_DATA", None)
os.environ.pop("JARVIS_DB_PATH", None)

from memory import db  # noqa: E402

FAILS: list[str] = []


def check(ok, msg):
    print(("PASS " if ok else "FAIL ") + msg)
    if not ok:
        FAILS.append(msg)


def _resolve_in_child(env_extra: dict, argv0: str | None = None) -> str:
    """Resolve default_path() in a fresh process (optionally with a fake argv[0]); never connects."""
    env = {k: v for k, v in os.environ.items() if k not in ("JARVIS_REAL_DATA", "JARVIS_DB_PATH")}
    env.update(env_extra)
    code = ("import sys; sys.path.insert(0, %r); " % str(ROOT)
            + ("sys.argv[0] = %r; " % argv0 if argv0 else "")
            + "from memory import db; print(db.default_path())")
    out = subprocess.run([sys.executable, "-c", code], cwd=str(ROOT), env=env, capture_output=True,
                         text=True, timeout=60)
    return out.stdout.strip() or out.stderr.strip()


# ---------------------------------------------------------------- path rule
real = str(db.REAL_DB)
p = db.default_path()
check(Path(p) != db.REAL_DB and str(os.getpid()) in str(p), f"test process -> per-process temp DB: {p}")
check(os.environ.get("JARVIS_DB_PATH") == str(p), "test process exports its temp DB to child processes")
os.environ.pop("JARVIS_DB_PATH", None)

c = _resolve_in_child({})
check(c != real and "lucy_test_data" in c, f"python -c -> temp DB, never the real one: {c}")
c = _resolve_in_child({"JARVIS_DB_PATH": "C:/x/explicit.db"})
check(Path(c) == Path("C:/x/explicit.db"), f"JARVIS_DB_PATH wins: {c}")
c = _resolve_in_child({"JARVIS_REAL_DATA": "1"})
check(Path(c) == db.REAL_DB, f"Lucy's process (JARVIS_REAL_DATA=1) -> real DB: {c}")
c = _resolve_in_child({}, argv0=str(ROOT / "run_jarvis3d.py"))
check(Path(c) == db.REAL_DB, f"Lucy entrypoint -> real DB: {c}")
c = _resolve_in_child({}, argv0=str(ROOT / "tools" / "memory_measure.py"))
check(Path(c) == db.REAL_DB, f"tools/ CLI script -> real DB: {c}")
c = _resolve_in_child({}, argv0=str(ROOT / "galaxy.py"))
check(Path(c) == db.REAL_DB, f"root galaxy.py CLI -> real DB: {c}")
c = _resolve_in_child({}, argv0=str(ROOT / "scratch.py"))
check(c != real, f"other root script -> temp DB: {c}")
c = _resolve_in_child({}, argv0=str(ROOT / "tests" / "x_test.py"))
check(c != real, f"test script -> temp DB: {c}")

# every migrated opener defaults to the shared rule (no private path to the real DB left)
from core import scheduler, task_planner, worker_agent  # noqa: E402
from memory import database, knowledge, retention  # noqa: E402

check(database.DB_PATH is None and knowledge.DB_PATH is None and retention._DB_DEFAULT is None
      and task_planner._DB_PATH is None and worker_agent._JARVIS_DB is None,
      "database/knowledge/retention/task_planner/worker_agent default to memory.db's rule")
for mod in (database, knowledge, retention, scheduler, task_planner, worker_agent):
    src = Path(mod.__file__).read_text(encoding="utf-8-sig")
    check("sqlite3.connect(" not in src and '"jarvis.db"' not in src, f"{mod.__name__}: no private sqlite3 opener")

# ---------------------------------------------------------------- connection rules
tmp = Path(tempfile.mkdtemp(prefix="memdb_test_"))
f = tmp / "a.db"
with db.connect(f) as con:
    check(con.execute("PRAGMA foreign_keys").fetchone()[0] == 1, "foreign_keys=ON on every connection")
    check(con.execute("PRAGMA journal_mode").fetchone()[0].lower() == "delete", "default journal mode (no WAL)")
    con.execute("CREATE TABLE t (x INTEGER)")
    con.execute("INSERT INTO t VALUES (1)")
try:
    con.execute("SELECT 1")
    check(False, "connection is closed after the with block")
except sqlite3.ProgrammingError:
    check(True, "connection is closed after the with block")
with db.connect(f) as con:
    check(con.execute("SELECT COUNT(*) FROM t").fetchone()[0] == 1, "with block commits")
try:
    with db.connect(f) as con:
        con.execute("INSERT INTO t VALUES (2)")
        raise RuntimeError("boom")
except RuntimeError:
    pass
with db.connect(f, rows=True) as con:
    r = con.execute("SELECT COUNT(*) AS n FROM t").fetchone()
    check(r["n"] == 1, "exception rolls back; rows=True gives sqlite3.Row")

# retention used to open without foreign_keys
with retention._connect(f) as con:
    check(con.execute("PRAGMA foreign_keys").fetchone()[0] == 1, "retention connection has foreign_keys=ON")

# explicit missing directory is not created (callers rely on the open failing)
try:
    db.connect(tmp / "yok" / "olmayan.db")
    check(False, "missing parent dir -> OperationalError")
except sqlite3.OperationalError:
    check(True, "missing parent dir -> OperationalError")

# ---------------------------------------------------------------- initialize_knowledge once-guard
calls = []
orig = knowledge._create_knowledge_schema


def counting():
    calls.append(1)
    orig()


k1 = tmp / "k1.db"
with patch.object(knowledge, "DB_PATH", k1), patch.object(knowledge, "_create_knowledge_schema", counting):
    for _ in range(5):
        knowledge.initialize_knowledge()
    check(len(calls) == 1, f"DDL runs once per DB file, not per call: {len(calls)}")
    with knowledge.connect() as con:
        names = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    check({"entities", "relations", "entity_embeddings"} <= names, f"schema created: {names}")
    k1.unlink()
    knowledge.initialize_knowledge()
    check(len(calls) == 2, "deleted DB file -> DDL runs again")
k2 = tmp / "k2.db"
with patch.object(knowledge, "DB_PATH", k2), patch.object(knowledge, "_create_knowledge_schema", counting):
    knowledge.initialize_knowledge()
    check(len(calls) == 3, "a new DB path gets its own DDL run")
    eid = knowledge.upsert_entity("Deneme", "test", "x")
    check(isinstance(eid, int) or eid is not None, "knowledge writes work through memory.db")

# in-place restore (state_backup.restore uses the backup API on the same inode) with an older schema, and a
# truncated file, must re-run the DDL instead of trusting the once-guard
k3 = tmp / "k3.db"
with patch.object(knowledge, "DB_PATH", k3), patch.object(knowledge, "_create_knowledge_schema", counting):
    n0 = len(calls)
    knowledge.initialize_knowledge()
    knowledge.initialize_knowledge()
    check(len(calls) == n0 + 1, "guarded before restore")
    old = tmp / "old_schema.db"
    with db.connect(old) as con:
        con.execute("CREATE TABLE messages (id INTEGER PRIMARY KEY)")
    ino = k3.stat().st_ino
    src, dst = sqlite3.connect(old), sqlite3.connect(k3)
    src.backup(dst)
    src.close()
    dst.close()
    check(k3.stat().st_ino == ino, "restore kept the same file (inode)")
    knowledge.initialize_knowledge()
    check(len(calls) == n0 + 2, "in-place restore of an older schema -> DDL runs again")
    with knowledge.connect() as con:
        names = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    check("entities" in names and "messages" in names, f"restored DB got the knowledge schema back: {names}")
    knowledge.initialize_knowledge()
    check(len(calls) == n0 + 2, "guarded again after the re-run")
    k3.write_bytes(b"")
    knowledge.initialize_knowledge()
    check(len(calls) == n0 + 3, "truncated (0-byte) DB file -> DDL runs again")

# a dead process with the same PID (Windows reuses PIDs) must not hand us its scratch rows
db._fresh_done = False
stale = Path(tempfile.gettempdir()) / "lucy_test_data" / str(os.getpid()) / "jarvis.db"
stale.parent.mkdir(parents=True, exist_ok=True)
stale.write_bytes(b"old scratch")
got = db._temp_path()
check(got == stale and not stale.exists(), "stale per-PID temp DB is removed on first use")
stale.write_bytes(b"ours now")
db._temp_path()
check(stale.exists(), "only the first use in a process clears it (our own temp DB survives)")
stale.unlink()

# a test process exports its temp DB at import, before any DB use (tool subprocesses inherit it)
env = {k: v for k, v in os.environ.items() if k not in ("JARVIS_REAL_DATA", "JARVIS_DB_PATH")}
code = ("import sys, os; sys.path.insert(0, %r); sys.argv[0] = %r; from memory import db; "
        "print(os.environ.get('JARVIS_DB_PATH', ''))" % (str(ROOT), str(ROOT / "tests" / "x_test.py")))
out = subprocess.run([sys.executable, "-c", code], cwd=str(ROOT), env=env, capture_output=True, text=True,
                     timeout=60).stdout.strip()
check(bool(out) and Path(out) != db.REAL_DB and "lucy_test_data" in out, f"test import exports a temp DB: {out}")

# scheduler binds through its module-level connect (tests patch core.scheduler.connect)
with patch.object(knowledge, "DB_PATH", tmp / "s.db"):
    scheduler.initialize_scheduler()
    with scheduler.connect() as con:
        check(con.execute("SELECT name FROM sqlite_master WHERE name='scheduled_jobs'").fetchone() is not None,
              "scheduler follows knowledge.DB_PATH through memory.db")

if FAILS:
    print(f"{len(FAILS)} FAIL")
    sys.exit(1)
print("memory_db_test: all passed")
