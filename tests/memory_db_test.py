"""memory/db.py: one path rule (env / real for Lucy or a DB-only opt-in / temp otherwise), foreign_keys on every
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

# tools/ and galaxy.py get the temp DB by default; the real DB only by positive opt-in (DB only, never data/*)
def _child(env_extra: dict, argv0: str, body: str) -> tuple[str, str]:
    env = {k: v for k, v in os.environ.items() if k not in ("JARVIS_REAL_DATA", "JARVIS_DB_PATH")}
    env.update(env_extra, PYTHONIOENCODING="utf-8")
    code = "import sys; sys.path.insert(0, %r); sys.argv[0] = %r; from memory import db; " % (str(ROOT), argv0) + body
    out = subprocess.run([sys.executable, "-c", code], cwd=str(ROOT), env=env, capture_output=True,
                         encoding="utf-8", errors="replace", timeout=60)
    return out.stdout.strip(), out.stderr.strip()


tool0 = str(ROOT / "tools" / "memory_measure.py")
o, e = _child({}, tool0, "print(db.default_path()); print(db.default_path())")
lines = o.splitlines()
check(len(lines) == 2 and all(Path(x) != db.REAL_DB and "lucy_test_data" in x for x in lines),
      f"tools/ script without opt-in -> temp DB: {o!r}")
notes = [x for x in e.splitlines() if "geçici DB" in x]
check(len(notes) == 1 and len(e.splitlines()) == 1, f"tools/ temp fallback prints exactly one stderr line: {e.encode('ascii', 'replace')!r}")
o, e = _child({}, str(ROOT / "galaxy.py"), "print(db.default_path())")
check(Path(o) != db.REAL_DB and not e, f"root galaxy.py without opt-in -> temp DB, no tools note: {o} {e!r}")
body = ("db.opt_in_real_db(); from core import data_paths; "
        "print(db.default_path()); print(data_paths.real_data()); print(db._temp_path() != db.REAL_DB)")
for argv0 in (tool0, str(ROOT / "tools" / "liveliness.py"), str(ROOT / "galaxy.py")):
    o, e = _child({}, argv0, body)
    got = o.splitlines()
    check(len(got) == 3 and Path(got[0]) == db.REAL_DB and got[1] == "False" and not e,
          f"opt-in ({Path(argv0).name}) -> real DB, data/* stays off real (no JARVIS_REAL_DATA): {o!r} {e!r}")
o, _ = _child({"JARVIS_DB_PATH": "C:/x/explicit.db"}, tool0, "db.opt_in_real_db(); print(db.default_path())")
check(Path(o) == Path("C:/x/explicit.db"), f"explicit JARVIS_DB_PATH (test/harness) beats the opt-in: {o}")

# every script's __main__ wires its rule before main() (opt-in CLIs / scratch-DB harnesses)
def _main_block(rel: str) -> str:
    src = (ROOT / rel).read_text(encoding="utf-8")
    i = src.rfind('if __name__ == "__main__":')
    return src[i:] if i >= 0 else ""


for rel in ("galaxy.py", "tools/memory_measure.py", "tools/liveliness.py"):
    blk = _main_block(rel)
    check("opt_in_real_db()" in blk and blk.index("opt_in_real_db()") < blk.index("main()")
          and "JARVIS_REAL_DATA" not in (ROOT / rel).read_text(encoding="utf-8"),
          f"{rel}: __main__ opts in to the real DB (DB only) before main()")
for rel in ("tools/eval.py", "tools/computer_eval.py"):
    blk = _main_block(rel)
    check('os.environ["JARVIS_DB_PATH"]' in blk and "mkdtemp" in blk
          and blk.index("JARVIS_DB_PATH") < blk.index("main()"), f"{rel}: __main__ sets a mkdtemp DB before main()")
for rel in ("tools/memory_measure.py", "tools/liveliness.py"):
    check('"memory" / "jarvis.db"' not in (ROOT / rel).read_text(encoding="utf-8"),
          f"{rel}: no hard-coded DB path (memory.db's rule; --db stays)")

# running the opted-in read-only tools leaves the real DB untouched (mtime / existence)
def _stamp():
    try:
        return db.REAL_DB.stat().st_mtime_ns
    except OSError:
        return None


before = _stamp()
env = {k: v for k, v in os.environ.items() if k not in ("JARVIS_REAL_DATA", "JARVIS_DB_PATH")}
env["PYTHONIOENCODING"] = "utf-8"
runs = [[sys.executable, str(ROOT / "tools" / "memory_measure.py"), "--no-save"]]
if before is not None:   # liveliness needs an existing DB (a missing one raises on the read-only open)
    runs.append([sys.executable, str(ROOT / "tools" / "liveliness.py"), "--no-save", "--last", "5"])
for cmd in runs:
    r = subprocess.run(cmd, cwd=str(ROOT), env=env, capture_output=True, encoding="utf-8", errors="replace",
                       timeout=120)
    check(r.returncode == 0 and "geçici DB" not in r.stderr,
          f"{Path(cmd[1]).name} runs on the real DB path: rc={r.returncode} {r.stderr[-300:]!r}")
check(_stamp() == before and not db.REAL_DB.with_name("jarvis.db-journal").exists(),
      f"real DB mtime unchanged by the read-only tools: {before} -> {_stamp()}")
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
