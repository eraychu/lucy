"""lucy_drive start guard (C5 LS): refuse while a live-slot marker exists that this process did not create."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="lucy_drive_guard_"))
MARKER = TMP / ".slot_active"
os.environ["LUCY_SLOT_MARKER"] = str(MARKER)
os.environ["LUCY_MAIN_CHECKOUT"] = str(ROOT)   # this checkout plays "main": it is on a branch, so not detached
os.environ.pop("LUCY_SLOT_TOKEN", None)
sys.path.insert(0, str(ROOT / "tools"))

import lucy_drive as drive  # noqa: E402

FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    print(f"[{'PASS' if cond else 'FAIL'}] {name}" + (f" - {detail}" if detail and not cond else ""))
    if not cond:
        FAILS.append(name)


check("no marker, attached checkout -> allowed", drive._slot_guard() is None, str(drive._slot_guard()))

MARKER.write_text(json.dumps({"slot": "L0", "branch": "none", "pid": 1, "token": "abc"}), encoding="utf-8")
why = drive._slot_guard()
check("marker without token -> refuse", bool(why) and "L0" in why, str(why))
os.environ["LUCY_SLOT_TOKEN"] = "other"
check("marker with a foreign token -> refuse", bool(drive._slot_guard()))
os.environ["LUCY_SLOT_TOKEN"] = "abc"
check("marker with the slot's own token -> allowed", drive._slot_guard() is None)
MARKER.write_text("{not json", encoding="utf-8")
check("unreadable marker -> refuse even with a token", bool(drive._slot_guard()))

# start() must refuse before spawning anything (exit 3); run in a child so sys.exit is observable.
MARKER.write_text(json.dumps({"slot": "L0", "token": "abc"}), encoding="utf-8")
env = dict(os.environ, LUCY_SLOT_TOKEN="", PYTHONIOENCODING="utf-8")
r = subprocess.run([sys.executable, str(ROOT / "tools" / "lucy_drive.py"), "start"], env=env, capture_output=True,
                   text=True, encoding="utf-8", errors="replace", timeout=30)
check("start exits 3 with a refusal while a slot is active", r.returncode == 3 and "refuse" in r.stdout,
      f"rc={r.returncode} out={r.stdout[-200:]} err={r.stderr[-200:]}")
MARKER.unlink()

print(f"\n{'OK' if not FAILS else 'FAIL'}: {len(FAILS)} failures")
sys.exit(1 if FAILS else 0)
