"""core/state_backup: snapshot contents, secret exclusion, sqlite copy, retention, real_data gate, never raises."""
import os
import shutil
import sqlite3
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import data_paths, state_backup as sb  # noqa: E402

tmp = Path(tempfile.mkdtemp(prefix="sb_test_"))
(tmp / "data" / "browser_profile").mkdir(parents=True)
(tmp / "memory").mkdir()
for n in ("mood.json", "will.json", "api_token.json", "my_secret.json", "apikey.json", ".env"):
    (tmp / "data" / n).write_text("{}", encoding="utf-8")
(tmp / "data" / "api_token.txt").write_text("x")
(tmp / "data" / "browser_profile" / "c.json").write_text("{}")
con = sqlite3.connect(tmp / "memory" / "jarvis.db")
con.execute("create table t(a)")
con.executemany("insert into t values(?)", [(i,) for i in range(7)])
con.commit()
con.close()

sb.data_paths.BASE_DIR = tmp
real = [True]
data_paths.real_data = lambda: real[0]

d = sb.snapshot("start")
assert d and d.parent == tmp / "backups" / "state" and d.name.endswith("-start"), d
names = sorted(p.name for p in d.iterdir())
assert names == ["jarvis.db", "mood.json", "will.json"], names
c = sqlite3.connect(d / "jarvis.db")
assert c.execute("select count(*) from t").fetchone()[0] == 7
c.close()
assert sb.restore(d) == names                      # dry run lists only
assert sb.snapshot("a/b ..") is not None            # reason sanitised

# retention: 30 fake snapshots, 3 per day over 10 days, plus old ones
root = tmp / "backups" / "state"
for p in list(root.iterdir()):
    shutil.rmtree(p)
now = datetime.now()
for i in range(40):
    t = now - timedelta(hours=i * 8)
    (root / f"{t.strftime('%Y%m%d-%H%M%S')}-x").mkdir()
old = now - timedelta(days=40)
(root / f"{old.strftime('%Y%m%d-%H%M%S')}-x").mkdir()
sb._prune(root)
left = sorted(p.name for p in root.iterdir())
assert not any(n.startswith(old.strftime("%Y%m%d")) for n in left), "old one kept"
assert 10 <= len(left) <= 10 + 15, len(left)
assert len({n[:8] for n in left}) >= 10                # one per day survives

# gate: not Lucy's process -> nothing
before = len(list(root.iterdir()))
real[0] = False
assert sb.snapshot("stop") is None
assert len(list(root.iterdir())) == before

# never raises (broken paths)
real[0] = True
sb.data_paths.BASE_DIR = Path(os.devnull) / "nope"
assert sb.snapshot("x") is None
sb.snapshot_async("x").join(5)
print("state_backup_test OK")
