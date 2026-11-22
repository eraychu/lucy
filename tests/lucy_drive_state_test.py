"""lucy_drive state file lives outside %TEMP% (A8) and stop() finds Lucy by cmdline when the state is lost."""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="lucy_drive_state_"))
os.environ["LUCY_DRIVE_STATE"] = str(TMP / "state.json")
sys.path.insert(0, str(ROOT / "tools"))

import lucy_drive as drive  # noqa: E402

FAILS: list[str] = []


def check(name: str, cond: bool) -> None:
    print(f"[{'PASS' if cond else 'FAIL'}] {name}")
    if not cond:
        FAILS.append(name)


drive._save({"pid": 4242, "off": 7})
check("save/load roundtrip", drive._load() == {"pid": 4242, "off": 7})
os.environ.pop("LUCY_DRIVE_STATE")
import importlib  # noqa: E402

default = importlib.reload(drive).STATE
check("default state path is under repo logs/, not temp", Path(default) == ROOT / "logs" / "lucy_drive_state.json")
os.environ["LUCY_DRIVE_STATE"] = str(TMP / "state.json")
importlib.reload(drive)

killed: list[str] = []


class _R:
    pass


drive.subprocess.run = lambda cmd, **kw: killed.append(cmd[2]) or _R()
drive._find_lucy_pids = lambda: [999]

drive._pid_alive = lambda pid: True
drive.stop()
check("live state pid is stopped", killed == ["4242"])
killed.clear()
drive._pid_alive = lambda pid: False
drive.stop()
check("dead state pid -> cmdline fallback", killed == ["999"])
killed.clear()
os.remove(TMP / "state.json")
drive.stop()
check("missing state -> cmdline fallback", killed == ["999"])

if FAILS:
    sys.exit(1)
print("OK")
