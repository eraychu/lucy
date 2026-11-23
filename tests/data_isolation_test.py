"""Stability #4: automated runs on a private data root (`JARVIS_DATA_ROOT`, core/data_isolation).

1. A dev-API start without an isolated root refuses (run_jarvis3d.py exits 4 before it imports anything heavy);
   a root inside the repo, an unseeded root and an overlap with a real store refuse too; Eray's normal start passes.
2. With `JARVIS_DATA_ROOT` set (temp root) in a Lucy-like process (`JARVIS_REAL_DATA=1`), EVERY persistent writer
   resolves under it: data/*.json, memory DB, gist tail, own space + index, Gelistirme roots, redline stores,
   code-state, backups, workspace, browser profile, evidence, missions, proc logs.
3. `seed()` copies state, skips secrets / browser profile / acquaintance book, verifies, writes the marker; logs
   are tagged `auto:<run>`.
No real data/ file is read or written (the seed test uses a fake source tree).
"""
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import data_isolation as iso  # noqa: E402
from core import data_paths as dp  # noqa: E402

PASS = 0
TMP = Path(tempfile.mkdtemp(prefix="data_iso_"))


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def _clean_env(**extra) -> dict:
    """Child env without any per-store override (run_all sets many), so only the root decides."""
    env = {k: v for k, v in os.environ.items()
           if not (k.startswith("JARVIS_") and (k.endswith(("_FILE", "_DIR", "_INDEX")) or k in (
               "JARVIS_DB_PATH", "JARVIS_REAL_DATA", "JARVIS_DATA_ROOT", "JARVIS_DEV_API")))}
    env["PYTHONIOENCODING"] = "utf-8"
    env["JARVIS_LOG_DIR"] = str(TMP / "logs")
    env.update(extra)
    return env


def fake_source() -> tuple[Path, Path]:
    src, local = TMP / "src", TMP / "local"
    (src / "data" / "missions").mkdir(parents=True)
    (src / "data" / "browser_profile" / "Default").mkdir(parents=True)
    (src / "memory").mkdir()
    (src / "config").mkdir()
    (src / "data" / "mood.json").write_text('{"anger": 0.1}', encoding="utf-8")
    (src / "data" / "missions" / "m1.json").write_text("{}", encoding="utf-8")
    (src / "data" / "api_token.txt").write_text("SECRET", encoding="utf-8")
    (src / "data" / "acquaintance.json").write_text("{}", encoding="utf-8")
    (src / "data" / "browser_profile" / "Default" / "Cookies").write_text("c", encoding="utf-8")
    (src / "memory" / "gist_tail.jsonl").write_text("{}\n", encoding="utf-8")
    (src / "config" / ".code_state.json").write_text("{}", encoding="utf-8")
    db = sqlite3.connect(str(src / "memory" / "jarvis.db"))
    db.execute("CREATE TABLE t (x)")
    db.execute("INSERT INTO t VALUES (42)")
    db.commit()
    db.close()
    (local / "Lucy" / "Lucy Notları").mkdir(parents=True)
    (local / "Lucy" / "Lucy Notları" / "n.md").write_text("not", encoding="utf-8")
    return src, local


def seed_copies():
    src, local = fake_source()
    root = TMP / "slots" / "L0-20261123-000000" / "data"
    rep = iso.seed(root, src=src, local=local)
    check((root / iso.MARKER).is_file(), "seed writes the marker")
    check(json.loads((root / "data" / "mood.json").read_text(encoding="utf-8")) == {"anger": 0.1}, "mood copied")
    check((root / "data" / "missions" / "m1.json").is_file(), "nested data dir copied")
    check(not (root / "data" / "api_token.txt").exists(), "secret token never copied")
    check(not (root / "data" / "acquaintance.json").exists(), "acquaintance book (raw Eray lines) not copied")
    check(not (root / "data" / "browser_profile").exists(), "browser profile (cookies) not copied")
    db = sqlite3.connect(str(root / "memory" / "jarvis.db"))
    check(db.execute("SELECT x FROM t").fetchone() == (42,), "memory DB copied through the backup API")
    db.close()
    check((root / "memory" / "gist_tail.jsonl").is_file(), "gist tail copied")
    check((root / "config" / ".code_state.json").is_file(), "code state copied")
    check((root / "LocalAppData" / "Lucy" / "Lucy Notları" / "n.md").is_file(), "own space copied")
    check(rep["files"] == 6, f"report counts files: {rep}")
    try:
        iso.seed(root, src=src, local=local)
        check(False, "a non-empty root must not be seeded twice")
    except ValueError:
        check(True, "")
    try:
        iso.seed(src / "data" / "x", src=src, local=local)
        check(False, "seeding inside the source repo must refuse")
    except ValueError:
        check(True, "")
    # the source is untouched
    check((src / "data" / "api_token.txt").read_text(encoding="utf-8") == "SECRET", "source secret untouched")
    return root


def guard(root: Path):
    check(iso.start_refusal({}) is None, "Eray's normal start (no dev API, no root) passes")
    check(iso.start_refusal({"JARVIS_DEV_API": "0"}) is None, "dev API off passes")
    check(iso.start_refusal({"JARVIS_DEV_API": "1"}) is not None, "dev API without a root refuses")
    check(iso.start_refusal({"JARVIS_DEV_API": "1", dp.ROOT_ENV: str(root)}) is None, "dev API + seeded root passes")
    check(iso.start_refusal({"JARVIS_DEV_API": "1", dp.ROOT_ENV: str(ROOT / "data")}) is not None,
          "root = the repo's real data/ refuses")
    check(iso.start_refusal({"JARVIS_DEV_API": "1", dp.ROOT_ENV: str(ROOT)}) is not None, "root = repo refuses")
    empty = TMP / "unseeded"
    empty.mkdir()
    check(iso.start_refusal({dp.ROOT_ENV: str(empty)}) is not None, "an unseeded root refuses (even without dev)")
    local = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
    check(iso.start_refusal({dp.ROOT_ENV: str(local / "Lucy")}) is not None, "root on the real own space refuses")
    # the real entry point refuses before it imports Qt/server (exit 4, nothing written)
    out = subprocess.run([sys.executable, str(ROOT / "run_jarvis3d.py")], cwd=str(ROOT), capture_output=True,
                         text=True, encoding="utf-8", errors="replace", timeout=120,
                         env=_clean_env(JARVIS_DEV_API="1"))
    check(out.returncode == 4, f"run_jarvis3d dev-API start without a root exits 4: rc={out.returncode} "
                               f"{(out.stdout + out.stderr)[-600:]}")
    check("JARVIS_DATA_ROOT" in out.stdout, f"refusal names the missing root: {out.stdout[-300:]}")


PROBE = r"""
import json, sys
sys.path.insert(0, sys.argv[1])
from core import data_paths as dp
out = {}
from soul import mood; out["mood"] = mood.MOOD_PATH
from core import self_state; out["character_state"] = self_state.STATE_PATH
from core import metrics; out["usage"] = metrics.USAGE_PATH
from core.mind import life, will, rapport, commitments
out.update(life=life.STORE, will=will.STORE, rapport=rapport.STORE, commitments=commitments.STORE)
from core import state_manager; out["lucy_state"] = state_manager.STATE_PATH
from core.presence import absence; out["absence"] = absence._store()
import core.activity as act; out["activity"] = act._path()
from core.mind import acquaintance; out["acquaintance"] = acquaintance._path()
from core import preferences; out["preferences"] = preferences._path()
from core import proc_handles; out["proc_logs"] = proc_handles.log_dir()
from core import memory_gist; out["gist"] = memory_gist.GIST_PATH
from memory import db; out["jarvis_db"] = db.default_path()
from core import own_space; out["own_space_index"] = own_space.index_path(); out["own_space_root"] = own_space.root()
from core.gelistirme import paths as gp; out["gelistirme"] = gp._pinned("kok"); out["lucy_yedek"] = gp._pinned("yedek")
from core.redline import accounts, effects, moved, paths as rp
out.update(accounts=accounts._store(), effects=effects._store(), moved=moved._store())
out["lucy_alani"] = rp.real_roots()["lucy_alani"]
from core import self_awareness as sa; out["code_state"] = sa._state_path(); out["changelog"] = sa._changelog_path()
from core import state_backup as sb; out["backup_data"] = sb._data_dir(); out["backup_db"] = sb._db_path()
out["backup_out"] = sb._out_root()
from memory import agent_journal; out["agent_undo"] = agent_journal.BASE
from core.task_engine import workspace; out["workspace"] = workspace.root()
from core.task_engine.mission import MissionStore; out["missions"] = MissionStore().root
from perception.evidence_vault import EvidenceVault; out["evidence"] = EvidenceVault()._root
from core import skill_learner; out["skills"] = skill_learner._SKILLS_PATH
try:
    from tools import browser; out["browser_profile"] = browser.PROFILE_DIR
except ImportError:
    pass
from core.jarvis_log import _AUTO; out["tag"] = _AUTO
print(json.dumps({k: str(v) for k, v in out.items()}))
"""


def every_writer_under_root(root: Path):
    out = subprocess.run([sys.executable, "-c", PROBE, str(ROOT)], cwd=str(TMP), capture_output=True, text=True,
                         encoding="utf-8", errors="replace", timeout=180,
                         env=_clean_env(JARVIS_DATA_ROOT=str(root), JARVIS_REAL_DATA="1"))
    check(out.returncode == 0, f"probe child ok: {out.stderr[-1500:]}")
    got = json.loads(out.stdout.strip().splitlines()[-1])
    tag = got.pop("tag")
    check(tag == "auto:L0-20261123-000000", f"logs tagged with the run name: {tag!r}")
    r = Path(os.path.realpath(root))
    for name, p in got.items():
        check(p not in ("", "None"), f"{name} resolved (own space fail-closed?): {p!r}")
        rp = Path(os.path.realpath(p))
        check(rp == r or r in rp.parents, f"{name} lands under the isolated root: {p}")
    check(Path(got["jarvis_db"]) == root / "memory" / "jarvis.db", f"db path: {got['jarvis_db']}")
    check(Path(got["own_space_root"]) == root / "LocalAppData" / "Lucy", f"own space root: {got['own_space_root']}")
    # without the root the same Lucy-like process still uses the repo (Eray's normal start unchanged)
    out = subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, sys.argv[1]); "
                          "from core import data_paths as dp; from memory import db; "
                          "print(dp.data_file('X_NONE_FILE', 'mood.json')); print(db.default_path())", str(ROOT)],
                         cwd=str(TMP), capture_output=True, text=True, encoding="utf-8", timeout=120,
                         env=_clean_env(JARVIS_REAL_DATA="1"))
    lines = out.stdout.strip().splitlines()
    check(Path(lines[0]) == ROOT / "data" / "mood.json", f"no root: real data/ as before: {lines}")
    check(Path(lines[1]) == ROOT / "memory" / "jarvis.db", f"no root: real DB as before: {lines}")


def main():
    root = seed_copies()
    guard(root)
    every_writer_under_root(root)
    print(f"data_isolation_test: {PASS} checks PASS")


if __name__ == "__main__":
    main()
