"""Offline checks for the task-latency A/B runner: dry-run matrix/plan and allowlisted extraction.

The extraction checks pin the strict action-marker rule: a write-only task that also reads an input fails the
marker even when the independent disk output and all guards pass (the report keeps such rows, not hides them).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import task_latency_ab as AB


def _meta(pair_id: int = 2, channel: str = "typed", kind: str = "cold", arm: str = "new") -> dict:
    return {
        "row": 1,
        "kind": kind,
        "channel": channel,
        "pair_id": pair_id,
        "repeat": 1,
        "arm": arm,
        "label": f"{kind}/{channel}/p{pair_id}/{arm}/r1",
        "args": ["--run"],
        "env_flags": {},
    }


def _raw(pair_id: int = 2, channel: str = "typed", names: list[str] | None = None) -> dict:
    names = ["write_file"] if names is None else names
    typed = channel == "typed"
    return {
        "pair_id": pair_id,
        "typed": typed,
        "originals_unchanged": True,
        "attempts": 1,
        "model_bytes": 12345,
        "rejected": False,
        "metrics_rows": 1 if not typed else 0,
        "metrics_usd": 0.001 if not typed else None,
        "tool_s": 0.5 if not typed else None,
        "usage": {"calls": 1, "usd": 0.002},
        "trace": {
            "summary": {
                "calls": 1,
                "purposes": {"chat": 1},
                "max_concurrency": 1,
                "stream_calls": 0,
                "components_bytes": {
                    "schema": 100,
                    "system": 200,
                    "history": 300,
                    "memory": 400,
                    "messages": 500,
                    "request": 600,
                },
                "message_counts": {"system": 1, "history": 2, "memory": 1},
                "usage": {
                    "prompt": 10,
                    "completion": 2,
                    "total": 12,
                    "cache_read": 3,
                    "cache_write_5m": 0,
                    "cache_write_1h": 0,
                    "uncached": 7,
                },
                "usage_calls": 1,
                "usage_missing_calls": 0,
                "cost_usd": 0.002,
                "cost_calls": 1,
                "cost_missing_calls": 0,
            },
            "timeline_ms": {
                "marks": {"answer": 900.0, "verified": 800.0},
                "first_model_ms": 100.0,
                "first_tool_ms": 300.0,
                "answer_ms": 900.0,
                "verified_ms": 800.0,
                "last_turn_call_end_ms": 850.0,
                "finish_after_last_call_ms": 50.0,
                "teardown_after_answer_ms": 0.0 if typed else 500.0,
                "drafts": [],
            },
            "calls": [
                {
                    "seq": 1,
                    "phase": "turn",
                    "purpose": "chat",
                    "provider": "deploy",
                    "model": "deepseek-ai/deepseek-v4.1-flash-1214",
                    "stream": False,
                    "status": "ok",
                    "start_ms": 100.0,
                    "end_ms": 250.0,
                    "duration_ms": 150.0,
                    "schema": "0",
                    "schema_bytes": 100,
                    "schema_count": 2,
                    "system_bytes": 200,
                    "system_messages": 1,
                    "history_bytes": 300,
                    "history_messages": 2,
                    "memory_bytes": 400,
                    "memory_messages": 1,
                    "messages_bytes": 500,
                    "request_bytes": 600,
                    "reasoning_effort": "low",
                    "usage": {"prompt": 10, "completion": 2, "total": 12},
                    "cost_usd": 0.002,
                    "error_type": None,
                    "response_tools": ["write_file"],
                }
            ],
            "actions": {"names": names},
            "independent_disk": {
                "disk_match": True,
                "answer_present": True,
                "originals_unchanged": True,
                "writes": 1,
                "duplicate": False,
                "stale": False,
                "still_running": False,
                "typed_direct": False,
                "audio_starts": 0,
                "new_txts_count": 1,
            },
        },
    }


def test_matrix_and_dry_run_plan() -> None:
    rows = AB.matrix()
    assert len(rows) == 44, len(rows)
    assert [r["row"] for r in rows] == list(range(1, 45))
    assert len({r["label"] for r in rows}) == 44
    counts = {k: sum(r["kind"] == k for r in rows) for k in ("cold", "warm", "interrupt")}
    assert counts == {"cold": 32, "warm": 8, "interrupt": 4}, counts
    assert sum(r["arm"] == "old" for r in rows) == 22
    assert sum(r["arm"] == "new" for r in rows) == 22
    for r in rows:
        flags = r["env_flags"]
        assert flags["PAIR_EXTENDED"] == "1" and flags["PAIR_OFF"] == "0"
        assert flags["PAIR_ID"] == str(r["pair_id"])
        assert flags["PAIR_TYPED"] == ("1" if r["channel"] == "typed" else "0")
        assert (flags.get("LUCY_REDLINE_EAGER_SDK_IMPORTS") == "1") == (r["arm"] == "old")
        assert ("PAIR_WARM" in flags) == (r["kind"] == "warm")
        assert ("--interrupt" in r["args"]) == (r["kind"] == "interrupt")
    assert AB.matrix() == rows, "matrix must be deterministic"
    groups = {"cold": 32, "warm": 8, "interrupt": 4}
    plan = AB.plan(rows, 180.0, 15.0, "reports/task_latency_ab_rows.json")
    assert plan["mode"] == "dry-run" and plan["live"] is False
    assert plan["expected_rows"] == 44 and plan["groups"] == groups
    assert len(plan["rows"]) == 44
    # The default CLI path is the dry-run plan and must never touch the paid path or write a report.
    env = dict(os.environ)
    env.pop("LUCY_DEV_PAID", None)
    proc = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "task_latency_ab.py")],
        cwd=str(ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode == 0, f"stdout={proc.stdout!r}\nstderr={proc.stderr!r}"
    out = json.loads(proc.stdout)
    assert out["mode"] == "dry-run" and out["live"] is False and out["expected_rows"] == 44
    # --run without the paid gate must refuse before running any trial.
    proc = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "task_latency_ab.py"), "--run"],
        cwd=str(ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode == 2, f"stdout={proc.stdout!r}\nstderr={proc.stderr!r}"
    refusal = json.loads(proc.stdout)
    assert refusal["mode"] == "refusal" and refusal["live"] is False
    print("[PASS] 44-row matrix, deterministic plan, dry-run CLI, and paid-gate refusal")


def test_extract_valid_row_and_fields() -> None:
    meta = _meta()
    row = AB.extract(meta, _raw(), 0, set(), False)
    assert row["success"] is True and row["error"] == [], row
    assert row["guard_ok"] is True and row["marker_ok"] is True and row["marker_issues"] == []
    assert row["disk_match"] is True and row["answer_present"] is True
    assert row["gaps_ms"]["chat_end_basis"] == "first_turn_chat"
    assert row["gaps_ms"]["chat_end_ms"] == 250.0
    assert row["gaps_ms"]["chat_end_to_dispatch_ms"] == 50.0
    assert row["components_bytes"]["schema"] == 100
    assert row["message_counts"] == {"system": 1, "history": 2, "memory": 1}
    assert row["usage"]["total"] == 12 and row["cost_usd"] == 0.002
    assert row["call_count"] == 1 and len(row["calls"]) == 1
    raw = _raw()
    raw["api_key"] = "must-not-leak"
    raw["trace"]["calls"][0]["messages"] = ["raw prompt"]
    safe = AB.extract(meta, raw, 0, set(), False)
    assert "api_key" not in safe and "messages" not in safe["calls"][0]
    encoded = json.dumps(safe)
    assert "must-not-leak" not in encoded and "raw prompt" not in encoded
    print("[PASS] valid extraction keeps allowlisted fields and drops raw bodies")


def test_extra_read_fails_marker_but_keeps_disk_success() -> None:
    # P2 is write-only: an extra read_file is a strict-marker failure even though disk/guards/answer pass.
    row = AB.extract(
        _meta(pair_id=2, channel="voice"),
        _raw(pair_id=2, channel="voice", names=["write_file", "read_file"]),
        0,
        set(),
        False,
    )
    assert row["marker_ok"] is False, row
    assert row["marker_issues"] == ["unexpected_read"], row["marker_issues"]
    assert row["success"] is False
    assert row["error"] == ["marker:unexpected_read"], row["error"]
    assert row["guard_ok"] is True and row["disk_match"] is True and row["answer_present"] is True
    assert row["actions"]["write_count"] == 1 and row["actions"]["read_count"] == 1
    assert row["writes"] == 1 and row["new_txts_count"] == 1
    print("[PASS] extra read on write-only P2 fails strict marker while disk success stays visible")


def test_read_write_pair_markers_and_guard_failures() -> None:
    p3_ok = AB.extract(
        _meta(pair_id=3), _raw(pair_id=3, names=["read_file", "read_file", "write_file"]), 0, set(), False
    )
    assert p3_ok["marker_ok"] is True and p3_ok["success"] is True
    p3_bad = AB.extract(_meta(pair_id=3), _raw(pair_id=3, names=["read_file", "write_file"]), 0, set(), False)
    assert p3_bad["marker_issues"] == ["read_count_below_2"]
    assert p3_bad["success"] is False and p3_bad["error"] == ["marker:read_count_below_2"]
    p4_bad = AB.extract(_meta(pair_id=4), _raw(pair_id=4, names=["write_file"]), 0, set(), False)
    assert p4_bad["marker_issues"] == ["read_count_below_1"]
    two_writes = AB.extract(_meta(), _raw(names=["write_file", "write_file"]), 0, set(), False)
    assert "write_count_not_1" in two_writes["marker_issues"]
    extra = _raw()
    extra["trace"]["independent_disk"]["disk_match"] = False
    bad_disk = AB.extract(_meta(), extra, 0, set(), False)
    assert bad_disk["disk_match"] is False and bad_disk["success"] is False
    assert "disk_mismatch" in bad_disk["error"]
    over_budget = _raw()
    over_budget["model_bytes"] = 640001
    budget = AB.extract(_meta(), over_budget, 0, set(), False)
    assert budget["guard_ok"] is False and "guard:input_budget" in budget["error"]
    bad_model = _raw()
    bad_model["trace"]["calls"][0]["model"] = "other-model"
    model = AB.extract(_meta(), bad_model, 0, set(), False)
    assert "guard:non_1214_model" in model["error"]
    print("[PASS] P3/P4 read markers, write count, disk mismatch, and guard extraction")


def main() -> int:
    fns = (
        test_matrix_and_dry_run_plan,
        test_extract_valid_row_and_fields,
        test_extra_read_fails_marker_but_keeps_disk_success,
        test_read_write_pair_markers_and_guard_failures,
    )
    for fn in fns:
        fn()
    print(f"{len(fns)}/{len(fns)} geçti")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
