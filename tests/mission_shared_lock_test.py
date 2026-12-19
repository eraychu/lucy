"""Offline regression: MissionStore instances for one canonical root share one RLock.

Covers same-root blocking read during save, independent distinct roots, and unchanged missing/corrupt behavior.
"""
import json
import os
import sys
import tempfile
import threading
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core.task_engine import mission as mission_mod
from core.task_engine.mission import MissionStore


def check(cond, msg):
    if not cond:
        raise AssertionError(msg)


def run():
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        root = td / "missions"
        root.mkdir()
        alias = Path(str(root) + os.sep + ".")
        other_root = td / "other_missions"

        first = MissionStore(root)
        second = MissionStore(alias)
        other = MissionStore(other_root)

        check(first._lock is second._lock, "same canonical root did not share one RLock")
        check(first._lock is not other._lock, "distinct roots must not share a lock")

        m = first.create("shared lock mission")
        check(m.id == "M1", f"unexpected mission id: {m.id}")

        entered, release, read_done = threading.Event(), threading.Event(), threading.Event()
        read_result = {}
        orig_write = mission_mod.data_paths.atomic_write_json

        def blocking_write(path, data, **kwargs):
            if Path(path) == root / "M1.json":
                entered.set()
                release.wait(5.0)
            return orig_write(path, data, **kwargs)

        def save_worker():
            first.save(m)

        def read_worker():
            read_result["mission"] = second.load(m.id)
            read_done.set()

        save_t = threading.Thread(target=save_worker, daemon=True)
        read_t = threading.Thread(target=read_worker, daemon=True)
        try:
            with patch.object(mission_mod.data_paths, "atomic_write_json", blocking_write):
                save_t.start()
                check(entered.wait(5.0), "save did not enter write under lock")
                read_t.start()
                check(not read_done.wait(0.3), "same-root read did not block during save")

                other_done = threading.Event()
                other_seen = {}

                def other_worker():
                    other_seen["m"] = other.load("M-absent")
                    other_seen["created"] = other.create("other root mission").id
                    other_done.set()

                other_t = threading.Thread(target=other_worker, daemon=True)
                other_t.start()
                check(other_done.wait(1.0), "distinct root operation blocked behind same-root save")
                other_t.join(timeout=1.0)
                check(other_seen.get("m") is None, "missing mission did not return None")
                check(other_seen.get("created") == "M1", f"unexpected other-root id: {other_seen}")
                release.set()
                save_t.join(timeout=5.0)
                read_t.join(timeout=5.0)
        finally:
            release.set()
            save_t.join(timeout=5.0)
            read_t.join(timeout=5.0)

        check(read_done.is_set(), "same-root read never completed after save")
        loaded = read_result.get("mission")
        check(loaded is not None and loaded.id == m.id and loaded.goal == m.goal,
              f"same-root read returned wrong mission: {loaded!r}")

        # Missing mission remains None.
        check(second.load("M999") is None, "missing mission must return None")

        # Corrupt mission is still moved aside and returns None.
        corrupt = root / "M2.json"
        corrupt.write_text("{not json", encoding="utf-8")
        check(second.load("M2") is None, "corrupt mission must return None")
        check(not corrupt.exists(), "corrupt file was not moved aside")
        bak = root / "M2.corrupt.bak"
        check(bak.exists() and bak.read_text(encoding="utf-8") == "{not json",
              "corrupt backup content/behavior changed")

        check(json.loads((root / "M1.json").read_text(encoding="utf-8"))["id"] == "M1",
              "saved mission JSON is unreadable")
    print("PASS: shared canonical-root lock, blocking read, independent roots, missing/corrupt unchanged")


if __name__ == "__main__":
    run()
