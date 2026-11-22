"""Y1 slice-end review — test runs must not write Lucy's real data/ state.

soul/mood.MOOD_PATH, core/self_state.STATE_PATH and core/metrics.USAGE_PATH honour env overrides
(JARVIS_MOOD_FILE, JARVIS_CHARACTER_STATE_FILE, JARVIS_USAGE_FILE), and tests/run_all.run_one sets a temp path for each.
No real data/ file is read or written (a child process only imports the modules and prints their paths).
"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

PASS = 0
VARS = {"JARVIS_MOOD_FILE": ("soul.mood", "MOOD_PATH"),
        "JARVIS_CHARACTER_STATE_FILE": ("core.self_state", "STATE_PATH"),
        "JARVIS_USAGE_FILE": ("core.metrics", "USAGE_PATH")}


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def env_override():
    tmp = Path(tempfile.mkdtemp(prefix="data_env_"))
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env.setdefault("JARVIS_LOG_DIR", str(tmp / "logs"))
    want = {}
    for var in VARS:
        want[var] = str(tmp / f"{var.lower()}.json")
        env[var] = want[var]
    code = ("import importlib, json, sys; sys.path.insert(0, sys.argv[1]); "
            f"spec = {json.dumps({k: list(v) for k, v in VARS.items()})}; "
            "print(json.dumps({k: str(getattr(importlib.import_module(m), a)) for k, (m, a) in spec.items()}))")
    out = subprocess.run([sys.executable, "-c", code, str(ROOT)], cwd=str(tmp), env=env, capture_output=True,
                         text=True, encoding="utf-8", timeout=120)
    check(out.returncode == 0, f"child import ok: {out.stderr[-800:]}")
    got = json.loads(out.stdout.strip().splitlines()[-1])
    for var, path in want.items():
        check(Path(got[var]) == Path(path), f"{var} redirects {VARS[var][1]}: {got[var]} != {path}")


NEW = {"core.mind.life": ("STORE", "life.json"), "core.mind.will": ("STORE", "will.json"),
       "core.mind.rapport": ("STORE", "rapport.json"), "core.mind.commitments": ("STORE", "commitments.json"),
       "core.state_manager": ("STATE_PATH", "lucy_state.json")}
NEW_ENV = ("JARVIS_LIFE_FILE", "JARVIS_WILL_FILE", "JARVIS_RAPPORT_FILE", "JARVIS_COMMITMENTS_FILE",
           "JARVIS_LUCY_STATE_FILE", "JARVIS_ABSENCE_FILE")


def _paths(extra_env):
    env = {k: v for k, v in os.environ.items() if k not in NEW_ENV and k != "JARVIS_REAL_DATA"}
    env["PYTHONIOENCODING"] = "utf-8"
    env.update(extra_env)
    code = ("import importlib, json, sys; sys.path.insert(0, sys.argv[1]); "
            f"spec = {json.dumps({k: v[0] for k, v in NEW.items()})}; "
            "from core.presence import absence; "
            "d = {m: str(getattr(importlib.import_module(m), a)) for m, a in spec.items()}; "
            "d['absence'] = str(absence._store()); print(json.dumps(d))")
    out = subprocess.run([sys.executable, "-c", code, str(ROOT)], cwd=tempfile.gettempdir(), env=env,
                         capture_output=True, text=True, encoding="utf-8", timeout=120)
    check(out.returncode == 0, f"child import ok: {out.stderr[-800:]}")
    return json.loads(out.stdout.strip().splitlines()[-1])


def new_modules_resolve():
    data = (ROOT / "data").resolve()
    names = {m: n for m, (_, n) in NEW.items()}
    names["absence"] = "absence.json"
    for m, p in _paths({}).items():
        check(data not in Path(p).resolve().parents, f"{m} uses temp path outside real data/: {p}")
        check(Path(p).name == names[m], f"{m} keeps file name {names[m]}")
    for m, p in _paths({"JARVIS_REAL_DATA": "1"}).items():
        check(Path(p).resolve() == data / names[m], f"{m} with JARVIS_REAL_DATA=1 -> data/: {p}")


def run_all_sets_temp():
    from tests import run_all

    seen = {}

    class FakePopen:   # run_one uses Popen + communicate (process-tree kill on timeout)
        returncode = 0
        pid = 0

        def __init__(self, *a, **kw):
            seen.update(kw.get("env") or {})

        def communicate(self, timeout=None):
            return "", ""

        def kill(self):
            pass

    clean = {k: v for k, v in os.environ.items() if k not in VARS}
    with patch.dict(os.environ, clean, clear=True), patch.object(run_all.subprocess, "Popen", FakePopen):
        run_all.run_one(ROOT / "tests" / "data_env_isolation_test.py", 5)
    data = (ROOT / "data").resolve()
    for var in VARS:
        p = seen.get(var)
        check(bool(p) and data not in Path(p).resolve().parents, f"run_one sets a temp {var}: {p}")


def main():
    env_override()
    new_modules_resolve()
    run_all_sets_temp()
    print(f"data_env_isolation_test: {PASS} checks PASS")


if __name__ == "__main__":
    main()
