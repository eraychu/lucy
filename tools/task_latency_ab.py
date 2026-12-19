"""Reproducible 44-row Task latency A/B runner for tools.voice_thin_bench.
Dry-run by default (plan only, no subprocess/writes). Live needs --run AND LUCY_DEV_PAID=1.
Fresh serial subprocess per trial; isolated synthetic fixtures; Deploy 1214 only; no bodies/env/logs stored.
"""

import argparse
import json
import math
import os
import re
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODEL = "deploy:deepseek-ai/deepseek-v4.1-flash-1214"
MODEL_ENVS = ("LUCY_BRAIN", "LUCY_CHEAP", "JARVIS_HANDS_LEAN_MODEL", "JARVIS_HANDS_EXECUTOR_MODEL")
TOOLS = ("write_file", "read_file", "list_dir")
MARKS = (
    "audio",
    "stt",
    "extra_stt",
    "first_model",
    "first_tool",
    "answer",
    "verified",
    "barge",
    "cut",
    "extra",
    "extra_end",
    "voice_draft_start",
    "voice_draft_used",
    "voice_draft_discarded",
    "done",
)
USAGE = ("prompt", "completion", "total", "cache_read", "cache_write_5m", "cache_write_1h", "uncached")
TL = (
    "stt_ms",
    "context_build_ms",
    "mcp_wait_ms",
    "draft_start_ms",
    "draft_wait_ms",
    "draft_decision_ms",
    "draft_decision_mark_ms",
    "draft_reused",
    "draft_reason",
    "drafts",
    "first_model_ms",
    "first_tool_ms",
    "last_turn_call_end_ms",
    "answer_ms",
    "verified_ms",
    "finish_after_last_call_ms",
    "done_ms",
    "teardown_after_answer_ms",
    "warm_overhead_ms",
)
ERRS = (
    ("model_request_limit", "model request limit exceeded"),
    ("input_budget_exceeded", "cumulative input budget exceeded"),
    ("model_request_rejected", "model request rejected"),
    ("provider_guard", "allows only deploy"),
    ("deploy_unavailable", "Deploy unavailable"),
    ("blockers", "game, test suite or live Lucy running"),
)


def matrix():
    rows = []

    def group(kind, channel, pid, args, extra):
        for repeat in (1, 2):
            for arm in ("old", "new") if repeat == 1 else ("new", "old"):
                flags = {
                    "PAIR_EXTENDED": "1",
                    "PAIR_OFF": "0",
                    "PAIR_ID": str(pid),
                    "PAIR_TYPED": "1" if channel == "typed" else "0",
                    **extra,
                }
                if arm == "old":
                    flags["LUCY_REDLINE_EAGER_SDK_IMPORTS"] = "1"
                rows.append(
                    {
                        "row": len(rows) + 1,
                        "kind": kind,
                        "channel": channel,
                        "pair_id": pid,
                        "repeat": repeat,
                        "arm": arm,
                        "label": f"{kind}/{channel}/p{pid}/{arm}/r{repeat}",
                        "args": args,
                        "env_flags": flags,
                    }
                )

    for pid in range(1, 5):
        for channel in ("typed", "voice"):
            group("cold", channel, pid, ["--run"], {})
    for channel in ("typed", "voice"):
        group("warm", channel, 1, ["--run"], {"PAIR_WARM": "1"})
    group("interrupt", "voice", 1, ["--run", "--interrupt"], {})
    return rows


def plan(rows, timeout, progress, out):
    return {
        "mode": "dry-run",
        "live": False,
        "requires": ["--run", "LUCY_DEV_PAID=1"],
        "live_command": "python tools/task_latency_ab.py --run --out reports/task_latency_ab_rows.json",
        "expected_rows": len(rows),
        "groups": {"cold": 32, "warm": 8, "interrupt": 4},
        "order": "serial; cell repeat 1 old->new (AB), repeat 2 new->old (BA)",
        "timeout_s": timeout,
        "progress_s": progress,
        "output": out,
        "conditions": [
            "Deploy 1214 only",
            "fresh isolated temp root per trial",
            "synthetic fixtures; no mic/GUI/real desktop/Unity",
            "no bodies/STT text/logs/env/keys stored",
        ],
        "preflight": ["parent LUCY_DEV_PAID=1", "no game/test suite/live Lucy blockers"],
        "rows": [{"row": r["row"], "label": r["label"], "args": r["args"], "flags": r["env_flags"]} for r in rows],
    }


def _num(v, nd=1):
    return (
        round(float(v), nd)
        if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v))
        else None
    )


def _int(v):
    return int(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v)) else None


def _label(v, n=32):
    s = str(v) if isinstance(v, (str, int)) and not isinstance(v, bool) else ""
    return s if re.fullmatch(r"[A-Za-z0-9_.:-]{1,%d}" % n, s) else "other"


def _tools(v):
    arr = v if isinstance(v, list) else ([] if v is None else [v])
    return [x if isinstance(x, str) and x in TOOLS else "other_tool" for x in arr[:16]], len(arr)


def extract(meta, raw, exit_code, errs, timed_out):
    orig = raw
    present = isinstance(raw, dict) and bool(raw)
    raw = raw if isinstance(raw, dict) else {}
    tr = raw.get("trace") if isinstance(raw.get("trace"), dict) else {}
    sm = tr.get("summary") if isinstance(tr.get("summary"), dict) else {}
    tl = tr.get("timeline_ms") if isinstance(tr.get("timeline_ms"), dict) else {}
    mr = tl.get("marks") if isinstance(tl.get("marks"), dict) else {}
    marks = {k: _num(mr.get(k)) for k in MARKS if k in mr}
    calls = []
    for i, c in enumerate((tr.get("calls") if isinstance(tr.get("calls"), list) else [])[:20]):
        if not isinstance(c, dict):
            continue
        u = c.get("usage") if isinstance(c.get("usage"), dict) else {}
        rt, rtc = _tools(c.get("response_tools"))
        calls.append(
            {
                "seq": _int(c.get("seq")) or i + 1,
                "phase": _label(c.get("phase"), 8),
                "purpose": _label(c.get("purpose"), 32),
                "provider": "deploy" if c.get("provider") == "deploy" else "other",
                "model": "deepseek-ai/deepseek-v4.1-flash-1214"
                if c.get("model") == "deepseek-ai/deepseek-v4.1-flash-1214"
                else "other",
                "stream": c.get("stream") is True,
                "status": _label(c.get("status"), 16),
                "start_ms": _num(c.get("start_ms")),
                "end_ms": _num(c.get("end_ms")),
                "duration_ms": _num(c.get("duration_ms")),
                "schema": None if c.get("schema") is None else _label(c.get("schema"), 40),
                "schema_bytes": _int(c.get("schema_bytes")),
                "schema_count": _int(c.get("schema_count")),
                "system_bytes": _int(c.get("system_bytes")),
                "system_messages": _int(c.get("system_messages")),
                "history_bytes": _int(c.get("history_bytes")),
                "history_messages": _int(c.get("history_messages")),
                "memory_bytes": _int(c.get("memory_bytes")),
                "memory_messages": _int(c.get("memory_messages")),
                "messages_bytes": _int(c.get("messages_bytes")),
                "request_bytes": _int(c.get("request_bytes")),
                "reasoning_effort": _label(c.get("reasoning_effort"), 16),
                "usage": {k: _int(u.get(k)) for k in USAGE},
                "cost_usd": _num(c.get("cost_usd"), 8),
                "error_type": None if c.get("error_type") in (None, "") else _label(c.get("error_type"), 40),
                "response_tools": rt,
                "response_tool_count": rtc,
            }
        )
    ar = tr.get("actions") if isinstance(tr.get("actions"), dict) else {}
    names = [
        n if isinstance(n, str) and n in TOOLS else "other_tool"
        for n in (ar.get("names") if isinstance(ar.get("names"), list) else [])[:64]
    ]
    actions = {
        "names": names,
        "count": len(names),
        "unique": sorted(set(names)),
        "write_count": names.count("write_file"),
        "read_count": names.count("read_file"),
        "list_count": names.count("list_dir"),
        "unexpected_count": names.count("other_tool"),
    }
    pid, issues = meta["pair_id"], []
    if not names:
        issues.append("no_actions")
    if actions["unexpected_count"]:
        issues.append("unexpected_tool")
    if actions["write_count"] != 1:
        issues.append("write_count_not_1")
    if pid in (1, 2) and actions["read_count"]:
        issues.append("unexpected_read")
    if pid == 3 and actions["read_count"] < 2:
        issues.append("read_count_below_2")
    if pid == 4 and actions["read_count"] < 1:
        issues.append("read_count_below_1")
    marker_ok = not issues
    ind = tr.get("independent_disk") if isinstance(tr.get("independent_disk"), dict) else {}
    ov = ind if ind else raw
    disk = (
        ind.get("disk_match")
        if isinstance(ind.get("disk_match"), bool)
        else (raw.get("disk_match") if isinstance(raw.get("disk_match"), bool) else None)
    )
    answer = ind.get("answer_present") if isinstance(ind.get("answer_present"), bool) else ("answer" in marks)
    comp = sm.get("components_bytes") if isinstance(sm.get("components_bytes"), dict) else {}
    mc = sm.get("message_counts") if isinstance(sm.get("message_counts"), dict) else {}
    us = sm.get("usage") if isinstance(sm.get("usage"), dict) else {}
    ru = raw.get("usage") if isinstance(raw.get("usage"), dict) else {}
    attempts, model_bytes, rejected = (
        _int(raw.get("attempts")),
        _int(raw.get("model_bytes")),
        raw.get("rejected") if isinstance(raw.get("rejected"), bool) else None,
    )
    count = max(
        _int(sm.get("calls")) or 0, len(tr.get("calls") if isinstance(tr.get("calls"), list) else []), attempts or 0
    )
    g = []
    if rejected is not False:
        g.append("rejected")
    if attempts is None or attempts > 10 or count > 10:
        g.append("attempt_limit")
    if model_bytes is None or model_bytes > 640000:
        g.append("input_budget")
    if (
        _int(raw.get("pair_id")) != meta["pair_id"]
        or (raw.get("typed") is True) != (meta["channel"] == "typed")
        or raw.get("originals_unchanged") is not True
    ):
        g.append("run_identity")
    if any(c["provider"] != "deploy" for c in calls):
        g.append("non_deploy_provider")
    if any(c["model"] != "deepseek-ai/deepseek-v4.1-flash-1214" for c in calls):
        g.append("non_1214_model")
    warm_calls = [c for c in calls if c["phase"] == "warm"]
    wt = sorted({t for c in warm_calls for t in c["response_tools"]})
    warm = (
        {
            "observed_calls": len(warm_calls),
            "response_tools": wt,
            "requested_tool_count": sum(c["response_tool_count"] for c in warm_calls),
            "ok": bool(warm_calls) and not wt and _num(tl.get("warm_overhead_ms")) is not None,
            "overhead_ms": _num(tl.get("warm_overhead_ms")),
        }
        if meta["kind"] == "warm"
        else None
    )
    need = ("barge", "cut", "extra_stt", "stt", "audio", "answer", "verified")
    intr = (
        {
            "ok": all(k in marks for k in need),
            "missing": [k for k in need if k not in marks],
            "marks": {k: marks.get(k) for k in need},
        }
        if meta["kind"] == "interrupt"
        else None
    )
    turn = [c for c in calls if c["phase"] == "turn"]
    pick, basis = next((c for c in turn if c["purpose"] == "chat"), None), "first_turn_chat"
    if pick is None:
        pick, basis = next((c for c in turn if c["response_tool_count"] > 0), None), "first_turn_tool_request"
    if pick is None:
        pick, basis = (turn[0] if turn else None), ("first_turn_call" if turn else "unavailable")
    ft, fm, ans, ver = (
        _num(tl.get("first_tool_ms")),
        _num(tl.get("first_model_ms")),
        _num(tl.get("answer_ms")),
        _num(tl.get("verified_ms")),
    )
    last = _num(tl.get("last_turn_call_end_ms"))
    gaps = {
        "chat_end_basis": basis,
        "chat_end_ms": pick["end_ms"] if pick else None,
        "chat_end_to_dispatch_ms": _num(ft - pick["end_ms"])
        if pick and pick["end_ms"] is not None and ft is not None
        else None,
        "first_model_to_first_tool_ms": _num(ft - fm) if ft is not None and fm is not None else None,
        "answer_minus_last_call_ms": _num(ans - last) if ans is not None and last is not None else None,
        "finish_after_last_call_ms": _num(tl.get("finish_after_last_call_ms")),
        "verified_minus_answer_ms": _num(ver - ans) if ver is not None and ans is not None else None,
        "teardown_after_answer_ms": _num(tl.get("teardown_after_answer_ms")),
    }
    drafts = tl.get("drafts") if isinstance(tl.get("drafts"), list) else []
    timings = {k: _num(tl.get(k)) for k in TL if k not in ("drafts",)} | {
        "marks": marks,
        "draft_reason": None if tl.get("draft_reason") is None else _label(tl.get("draft_reason"), 32),
        "draft_reused": tl.get("draft_reused") is True,
        "drafts": [
            {
                "start_ms": _num(d.get("start_ms")),
                "end_ms": _num(d.get("end_ms")),
                "duration_ms": _num(d.get("duration_ms")),
                "reused": d.get("reused") is True,
                "reason": _label(d.get("reason"), 32),
            }
            for d in drafts[:10]
            if isinstance(d, dict)
        ],
    }
    fail = list(errs)
    if timed_out:
        fail.append("timeout")
    if not present:
        fail.append("missing_result" if orig is None else "invalid_json")
    if exit_code != 0:
        fail.append("exit_nonzero")
    if disk is not True:
        fail.append("disk_mismatch")
    if not answer:
        fail.append("answer_missing")
    fail += ["marker:" + x for x in issues] + ["guard:" + x for x in g]
    if warm is not None and not warm["ok"]:
        fail.append("warm:prime_tools_or_unobserved")
    if intr is not None and not intr["ok"]:
        fail += ["interrupt:" + x for x in intr["missing"]]
    ok = bool(
        exit_code == 0
        and not timed_out
        and present
        and disk is True
        and answer
        and marker_ok
        and not g
        and (intr is None or intr["ok"])
        and (warm is None or warm["ok"])
    )
    return {
        **meta,
        "exit_code": exit_code,
        "result_present": present,
        "error": sorted(set(fail)) if not ok else [],
        "success": ok,
        "guard_ok": not g,
        "marker_ok": marker_ok,
        "marker_issues": issues,
        "disk_match": disk,
        "originals_unchanged": ov.get("originals_unchanged")
        if isinstance(ov.get("originals_unchanged"), bool)
        else None,
        "answer_present": answer,
        "actions": actions,
        "writes": _int(ov.get("writes")),
        "duplicate": ov.get("duplicate") is True,
        "stale": ov.get("stale") is True,
        "still_running": ov.get("still_running") is True,
        "typed_direct": ov.get("typed_direct") is True,
        "audio_starts": _int(ov.get("audio_starts")),
        "new_txts_count": _int(ind.get("new_txts_count"))
        if ind
        else (len(raw.get("new_txts")) if isinstance(raw.get("new_txts"), list) else None),
        "attempts": attempts,
        "model_bytes": model_bytes,
        "budget_bytes": 640000,
        "tools_bytes": _int(raw.get("tools_bytes")),
        "rejected": rejected,
        "calls": calls,
        "call_count": count,
        "timings_ms": timings,
        "gaps_ms": gaps,
        "components_bytes": {
            k: _int(comp.get(k)) for k in ("schema", "system", "history", "memory", "messages", "request")
        },
        "message_counts": {k: _int(mc.get(k)) for k in ("system", "history", "memory")},
        "purposes": {_label(k): _int(v) for k, v in (sm.get("purposes") or {}).items()}
        if isinstance(sm.get("purposes"), dict)
        else {},
        "max_concurrency": _int(sm.get("max_concurrency")),
        "stream_calls": _int(sm.get("stream_calls")),
        "usage": {k: _int(us.get(k)) for k in USAGE},
        "usage_calls": _int(sm.get("usage_calls")),
        "usage_missing_calls": _int(sm.get("usage_missing_calls")),
        "cost_usd": _num(sm.get("cost_usd"), 8),
        "cost_calls": _int(sm.get("cost_calls")),
        "cost_missing_calls": _int(sm.get("cost_missing_calls")),
        "result_usage": {"calls": _int(ru.get("calls")), "usd": _num(ru.get("usd"), 8)},
        "metrics_rows": _int(raw.get("metrics_rows")),
        "metrics_usd": _num(raw.get("metrics_usd"), 8),
        "tool_s": _num(raw.get("tool_s"), 2),
        "warm": warm,
        "interrupt": intr,
    }


def _cat(line):
    low = line.casefold()
    hit = next((n for n, m in ERRS if m.casefold() in low), None)
    if hit:
        return hit
    m = re.match(r"^([A-Za-z_][A-Za-z_0-9.]*(?:Error|Exception|Exit|Interrupt)):", line.strip())
    return _label(m.group(1), 40) if m else "other"


def trial(meta, timeout, progress):
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.upper().startswith("PAIR_") and k.upper() != "LUCY_REDLINE_EAGER_SDK_IMPORTS"
    }
    env.update(
        {
            "LUCY_DEV_PAID": "1",
            "JARVIS_ALLOWED_PROVIDERS": "deploy",
            **{k: MODEL for k in MODEL_ENVS},
            "PYTHONIOENCODING": "utf-8",
            "PYTHONUTF8": "1",
            "JARVIS_FAKE_MIC": "1",
            "JARVIS_SILENT_OUTPUT": "1",
            "HF_HUB_OFFLINE": "1",
            "SDL_AUDIODRIVER": "dummy",
            **meta["env_flags"],
        }
    )
    state, proc = (
        {"line": None, "err": set(), "timeout": False},
        subprocess.Popen(
            [sys.executable, "-m", "tools.voice_thin_bench", *meta["args"]],
            cwd=str(ROOT),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
        ),
    )

    def read(stream, out):
        try:
            for line in stream:
                s = line.strip()
                if out and s.startswith("VOICE_RESULT "):
                    state["line"] = s[13:]
                elif not out and s:
                    state["err"].add(_cat(s))
        finally:
            stream.close()

    threads = [
        threading.Thread(target=read, args=(proc.stdout, True), daemon=True),
        threading.Thread(target=read, args=(proc.stderr, False), daemon=True),
    ]
    [t.start() for t in threads]
    start = time.monotonic()
    nxt = start + progress
    while proc.poll() is None:
        now = time.monotonic()
        if now - start >= timeout:
            state["timeout"] = True
            try:
                subprocess.run(
                    ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=10,
                    check=False,
                )
            except (OSError, subprocess.SubprocessError):
                state["kill_failed"] = True
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
            break
        if now >= nxt:
            print(f"PROGRESS row {meta['row']}/44 {meta['label']} elapsed={now - start:.0f}s", flush=True)
            nxt = now + progress
        time.sleep(0.2)
    try:
        code = proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
        code = proc.wait()
    [t.join(5) for t in threads]
    raw = None
    if state["line"]:
        try:
            obj = json.loads(state["line"])
            raw = obj if isinstance(obj, dict) else {}
        except (ValueError, TypeError):
            raw = {}
    return extract(meta, raw, code, state["err"], state["timeout"])


def main():
    ap = argparse.ArgumentParser(description="44-row Task latency A/B runner (dry-run by default)")
    for a, kw in (
        ("--run", {"action": "store_true"}),
        ("--out", {"default": "reports/task_latency_ab_rows.json"}),
        ("--timeout", {"type": float, "default": 180.0}),
        ("--progress", {"type": float, "default": 15.0}),
    ):
        ap.add_argument(a, **kw)
    ns = ap.parse_args()
    rows = matrix()
    assert len(rows) == 44
    if not ns.run:
        print(json.dumps(plan(rows, ns.timeout, ns.progress, ns.out), indent=2))
        return 0
    if os.getenv("LUCY_DEV_PAID") != "1":
        print(json.dumps({"mode": "refusal", "live": False, "reason": "requires --run and LUCY_DEV_PAID=1"}))
        return 2
    sys.path.insert(0, str(ROOT))
    try:
        from tools import voice_harness

        blockers = voice_harness.blockers()
    except (AttributeError, ImportError, OSError, RuntimeError, TypeError, ValueError):
        blockers = ["guard import failed"]
    if blockers:
        print(
            json.dumps(
                {
                    "mode": "refusal",
                    "live": False,
                    "reason": "blockers active",
                    "categories": sorted({str(b).split(":", 1)[0] for b in blockers}),
                }
            )
        )
        return 2
    out, safe, started = Path(ns.out), [], datetime.now(timezone.utc).isoformat()
    for meta in rows:
        r = trial(meta, ns.timeout, ns.progress)
        safe.append(r)
        print(
            "TRIAL "
            + json.dumps(
                {k: r[k] for k in ("row", "label", "exit_code", "success", "marker_ok", "error")}, sort_keys=True
            ),
            flush=True,
        )
    result = {
        "meta": {
            "live": True,
            "started_utc": started,
            "finished_utc": datetime.now(timezone.utc).isoformat(),
            "rows": len(safe),
            "model": MODEL,
            "timeout_s": ns.timeout,
            "method": "fresh serial isolated synthetic subprocess per row; safe allowlist only; no bodies",
        },
        "rows": safe,
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2, ensure_ascii=True), encoding="utf-8")
    okn = sum(r["success"] for r in safe)
    print(f"AB_DONE rows={len(safe)} ok={okn} out={out}", flush=True)
    return 0 if okn == len(safe) else 1


if __name__ == "__main__":
    raise SystemExit(main())
