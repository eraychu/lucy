"""core/data_paths: env override, temp isolation off Lucy's process, atomic writes (no stray tmp, concurrent writers)."""
import json
import os
import shutil
import sys
import tempfile
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import data_paths as dp  # noqa: E402

# a test process never resolves to the real data/ folder
os.environ.pop("JARVIS_REAL_DATA", None)
p = dp.data_file("JARVIS_DP_TEST_FILE", "x.json")
assert dp.BASE_DIR / "data" not in p.parents, p
assert str(os.getpid()) in str(p), p
os.environ["JARVIS_DP_TEST_FILE"] = "/somewhere/y.json"
assert dp.data_file("JARVIS_DP_TEST_FILE", "x.json") == Path("/somewhere/y.json")
del os.environ["JARVIS_DP_TEST_FILE"]
assert dp.under_tests()

tmp = Path(tempfile.mkdtemp(prefix="dp_test_"))
try:
    f = tmp / "sub" / "s.json"
    dp.atomic_write_json(f, {"a": "ğüş", "n": 1}, indent=1)
    assert json.loads(f.read_text(encoding="utf-8")) == {"a": "ğüş", "n": 1}
    assert "ğüş" in f.read_text(encoding="utf-8")          # ensure_ascii=False by default
    dp.atomic_write_text(f, "plain")
    assert f.read_text(encoding="utf-8") == "plain"
    assert [x.name for x in f.parent.iterdir()] == ["s.json"]   # no leftover tmp files

    # concurrent writers: every final state is one complete document, never a torn one
    errs: list = []

    def w(i: int) -> None:
        try:
            for k in range(20):
                dp.atomic_write_json(f, {"writer": i, "k": k, "pad": "x" * 2000})
        except OSError as e:
            errs.append(e)

    ts = [threading.Thread(target=w, args=(i,)) for i in range(6)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(30)
    d = json.loads(f.read_text(encoding="utf-8"))
    assert set(d) == {"writer", "k", "pad"} and len(d["pad"]) == 2000, d.keys()
    assert not [x for x in f.parent.iterdir() if x.suffix == ".tmp"], list(f.parent.iterdir())
    # PermissionError under heavy contention is allowed to surface (caller decides), anything else is a bug
    assert all(isinstance(e, PermissionError) for e in errs), errs

    # unserialisable object: raises, target untouched, no tmp left
    before = f.read_text(encoding="utf-8")
    try:
        dp.atomic_write_json(f, {"bad": object()})
        raise AssertionError("expected TypeError")
    except TypeError:
        pass
    assert f.read_text(encoding="utf-8") == before
    assert not [x for x in f.parent.iterdir() if x.suffix == ".tmp"]
finally:
    shutil.rmtree(tmp, ignore_errors=True)

# --- scratch pid dir is removed at exit (non-real-data only) ---
import subprocess
_code = ("import sys; sys.path.insert(0, r'%s'); from core import data_paths as d; import os; "
         "p = d.data_file('NOPE_ENV_X', 'x.json'); p.write_text('1'); print(p.parent)")
_root = str(Path(__file__).resolve().parent.parent)
_env = {k: v for k, v in os.environ.items() if k != "JARVIS_REAL_DATA"}
_out = subprocess.run([sys.executable, "-c", _code % _root], capture_output=True, text=True, env=_env, cwd=tempfile.gettempdir())
_d = Path(_out.stdout.strip().splitlines()[-1])
assert "lucy_test_data" in str(_d) and not _d.exists(), (_d, _out.stderr)
_env["JARVIS_REAL_DATA"] = "1"   # real-data process: the exit hook must leave the dir alone
_code2 = ("import sys; sys.path.insert(0, r'%s'); from core import data_paths as d; "
          "p = d._pid_dir(); p.mkdir(parents=True, exist_ok=True); (p / 'k.txt').write_text('1'); print(p)")
_out = subprocess.run([sys.executable, "-c", _code2 % _root], capture_output=True, text=True, env=_env, cwd=tempfile.gettempdir())
_d2 = Path(_out.stdout.strip().splitlines()[-1])
try:
    assert (_d2 / "k.txt").exists(), "real-data process dir must be kept"
finally:
    shutil.rmtree(_d2, ignore_errors=True)
# run_all: one scratch root per test, removed afterwards
_ra = (Path(_root) / "tests" / "run_all.py").read_text(encoding="utf-8")
assert _ra.count("mkdtemp") == 1 and "rmtree(tmp_root" in _ra
print("data_paths_test OK")
