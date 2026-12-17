"""Paired latency experiment for hands preread (Deploy 1214 only by default).

  python tools/latency_pair.py                         # print the dry-run plan (no processes, no writes)
  python tools/latency_pair.py --live --repeat 2       # explicit live paired ON/OFF trials (never run in tests)

Each live trial starts an isolated --dev --fakemic copy under a workspace-local temp root, sets
JARVIS_HANDS_PREREAD=1 (ON) or 0 (OFF), and runs the Calculator voice outcome. Order alternates per
repetition (repetition 0: ON then OFF; repetition 1: OFF then ON). A trial's isolated data, slots, logs and
state are removed after its logs are summarized; the report contains statuses, counts and timing numbers only.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import statistics
import sys
import tempfile
import time
from collections.abc import Mapping
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tools import voice_harness as vh  # noqa: E402

OUT = ROOT / "logs" / "latency_pair"

PROVIDERS_ENV = "JARVIS_ALLOWED_PROVIDERS"
BRAIN_ENV = "LUCY_BRAIN"
CHEAP_ENV = "LUCY_CHEAP"
PREREAD_ENV = "JARVIS_HANDS_PREREAD"
TRACE_ENV = "LUCY_HANDS_TRACE"
HANDS_LEAN_ENV = "JARVIS_HANDS_LEAN"
HANDS_LEAN_MODEL_ENV = "JARVIS_HANDS_LEAN_MODEL"
HANDS_EXECUTOR_MODEL_ENV = "JARVIS_HANDS_EXECUTOR_MODEL"

DEPLOY_MODEL = "deepseek-ai/deepseek-v4.1-flash-1214"
DEPLOY_BRAIN = f"deploy:{DEPLOY_MODEL}"
MODEL_ENVS = (BRAIN_ENV, CHEAP_ENV, HANDS_LEAN_MODEL_ENV, HANDS_EXECUTOR_MODEL_ENV)

ENV_KEYS = (
    PROVIDERS_ENV, BRAIN_ENV, CHEAP_ENV, PREREAD_ENV, TRACE_ENV, HANDS_LEAN_ENV,
    HANDS_LEAN_MODEL_ENV, HANDS_EXECUTOR_MODEL_ENV, "JARVIS_LOG_DIR", "JARVIS_DATA_ROOT",
    "LUCY_DRIVE_STATE", "LUCY_SLOTS_DIR",
)

LATENCY_KEYS = (
    "stt_done_at_ms", "anlam_done_at_ms", "first_audio_at_ms", "answer_audio_at_ms",
    "verified_outcome_at_ms",
)
LOG_KEYS = ("model_rounds", "executor_steps", "model_sec", "tool_sec", "driver_sec", "actions")


def _tokens(value: str | None) -> list[str]:
    return [part.strip() for part in (value or "").split(",") if part.strip()]


def deploy_refusal(env: Mapping[str, str] | None = None) -> str | None:
    """Return why the environment is not Deploy-1214-only, or None when it is safe for a live trial."""
    source = os.environ if env is None else env
    raw_providers = source.get(PROVIDERS_ENV, "")
    providers = {part.strip().lower() for part in raw_providers.split(",") if part.strip()}
    if providers != {"deploy"}:
        return (f"{PROVIDERS_ENV} must be exactly 'deploy' (got {raw_providers!r}); "
                f"live trials require {BRAIN_ENV}={DEPLOY_BRAIN}")
    brain = _tokens(source.get(BRAIN_ENV))
    if not brain or any(token != DEPLOY_BRAIN for token in brain):
        return (f"{BRAIN_ENV} must contain only {DEPLOY_BRAIN} (got {source.get(BRAIN_ENV)!r}); "
                "mock, other models and mixed provider lists are refused")
    for name in MODEL_ENVS[1:]:
        raw = source.get(name)
        if raw is None or not raw.strip():
            continue
        tokens = _tokens(raw)
        if not tokens or any(token != DEPLOY_BRAIN for token in tokens):
            return (f"{name} must be unset or contain only {DEPLOY_BRAIN} (got {raw!r}); "
                    "live trials are Deploy-1214-only")
    return None


def _plan_env() -> dict[str, str]:
    return {
        PROVIDERS_ENV: "deploy",
        BRAIN_ENV: DEPLOY_BRAIN,
        CHEAP_ENV: DEPLOY_BRAIN,
        HANDS_LEAN_MODEL_ENV: DEPLOY_BRAIN,
        HANDS_EXECUTOR_MODEL_ENV: DEPLOY_BRAIN,
        HANDS_LEAN_ENV: "1",
        PREREAD_ENV: "1 for ON; 0 for OFF (set per trial)",
        TRACE_ENV: "1",
    }


def plan(repeat: int = 1, timeout: float = 90.0, case: str = "calculator",
         env: dict[str, str] | None = None) -> dict:
    """Pure dry-run plan; never starts a process or writes a file."""
    refusal = deploy_refusal(env)
    return {
        "mode": "dry-run",
        "live": False,
        "case": case,
        "repeat": repeat,
        "timeout_sec": timeout,
        "conditions": ["on", "off"],
        "order": "alternates per repetition: even repetition ON then OFF, odd repetition OFF then ON",
        "required_env": _plan_env(),
        "deploy_check": {"ready": refusal is None, "refusal": refusal},
        "isolation": {
            "root": "workspace-local <OUT>/tmp trial directories (removed after each trial)",
            "tool": "lucy_drive.start(dev=True, fakemic=True), fresh private data root, fresh log dir",
            "state": "patched LUCY_DRIVE_STATE, LUCY_SLOTS_DIR, JARVIS_LOG_DIR; JARVIS_DATA_ROOT unset",
            "slot_marker": "read via lucy_drive._slot_guard() only; never modified",
            "cleanup": "stop only the trial pid, close only calculator windows created by the trial",
        },
        "preflight": [
            "JARVIS_ALLOWED_PROVIDERS=deploy, LUCY_BRAIN=deploy:deepseek-ai/deepseek-v4.1-flash-1214",
            "no mock/other provider or model in LUCY_CHEAP/JARVIS_HANDS_*_MODEL",
            "python tools/voice_harness.py check passes (no game, no test suite, no running Lucy, idle >= 120s)",
            "Calculator and Notepad are closed",
            "python tools/voice_harness.py make generated logs/voice_harness/wavs/calculator.wav",
            "lucy_drive._slot_guard() allows a live slot",
        ],
        "baseline_command": "python tools/voice_harness.py outcomes --repeat 1 --timeout 90",
        "live_command": f"python tools/latency_pair.py --live --repeat {repeat} --timeout {timeout:g} --case {case}",
    }


@contextmanager
def _trial_env(condition: str, log_dir: Path, slots_dir: Path, state_file: Path):
    """Patch os.environ plus lucy_drive's process globals and restore both on exit."""
    from tools import lucy_drive

    if condition not in ("on", "off"):
        raise ValueError(f"unknown condition: {condition}")
    saved = {key: os.environ.get(key) for key in ENV_KEYS}
    old_state, old_log = lucy_drive.STATE, lucy_drive.LOG
    old_seen = lucy_drive._SEEN_INO[0]
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
        slots_dir.mkdir(parents=True, exist_ok=True)
        state_file.parent.mkdir(parents=True, exist_ok=True)
        os.environ[PROVIDERS_ENV] = "deploy"
        os.environ[BRAIN_ENV] = DEPLOY_BRAIN
        os.environ[CHEAP_ENV] = DEPLOY_BRAIN
        os.environ[HANDS_LEAN_MODEL_ENV] = DEPLOY_BRAIN
        os.environ[HANDS_EXECUTOR_MODEL_ENV] = DEPLOY_BRAIN
        os.environ[HANDS_LEAN_ENV] = "1"
        os.environ[PREREAD_ENV] = "1" if condition == "on" else "0"
        os.environ[TRACE_ENV] = "1"
        os.environ["JARVIS_LOG_DIR"] = str(log_dir)
        os.environ["LUCY_DRIVE_STATE"] = str(state_file)
        os.environ["LUCY_SLOTS_DIR"] = str(slots_dir)
        os.environ.pop("JARVIS_DATA_ROOT", None)
        lucy_drive.STATE = state_file
        lucy_drive._use_log_dir(log_dir)
        yield
    finally:
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        lucy_drive.STATE = old_state
        lucy_drive.LOG = old_log
        lucy_drive._SEEN_INO[0] = old_seen


def _trial_windows(ce) -> set[int]:
    return {int(row[0]) for row in ce._windows("calc")}


def _close_calc_windows(ce, owned: set[int], timeout: float = 5.0) -> list[int]:
    """Close only the calculator windows in `owned`; return the hwnds still present afterwards."""
    if not owned:
        return []
    try:
        user32 = ce._user32()
        for hwnd in owned:
            user32.PostMessageW(hwnd, 0x0010, 0, 0)
    except (AttributeError, OSError):
        return sorted(_trial_windows(ce) & owned)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        remaining = sorted(_trial_windows(ce) & owned)
        if not remaining:
            return []
        time.sleep(0.2)
    return sorted(_trial_windows(ce) & owned)


def _finite_number(value) -> float | int | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return value


def _compact_metrics(trial: dict) -> dict:
    """Keep only numeric metric/status fields from a measure_outcome trial (never message text)."""
    out: dict = {}
    for key in ("timed_out", "empty_stt"):
        if key in trial:
            out[key] = bool(trial[key])
    for key, value in trial.items():
        if key in ("timed_out", "empty_stt"):
            continue
        if key.endswith("_at_ms") or key.endswith("_ms"):
            if _finite_number(value) is not None:
                out[key] = value
    out["verified"] = out.get("verified_outcome_at_ms") is not None
    return out


def _read_jsonl(path: Path) -> tuple[list[dict], int]:
    events: list[dict] = []
    malformed = 0
    if not path.is_file():
        return events, malformed
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return events, malformed
    for line in lines:
        if not line.strip():
            continue
        try:
            item = json.loads(line)
        except ValueError:
            malformed += 1
            continue
        if isinstance(item, dict):
            events.append(item)
        else:
            malformed += 1
    return events, malformed


def _trace_summary(path: Path) -> dict:
    row: dict = {
        "status": None,
        "steps": None,
        "model": None,
        "message_count": None,
        "malformed": False,
    }
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        row["malformed"] = True
        return row
    if not isinstance(data, dict):
        row["malformed"] = True
        return row
    status = data.get("status")
    row["status"] = status if isinstance(status, str) else None
    steps = data.get("steps")
    if isinstance(steps, list):
        row["steps"] = len(steps)
    elif isinstance(steps, int) and not isinstance(steps, bool):
        row["steps"] = steps
    elif isinstance(steps, float) and steps.is_integer():
        row["steps"] = int(steps)
    model = data.get("model")
    if isinstance(model, str):
        row["model"] = model
    elif isinstance(model, (int, float, bool)):
        row["model"] = str(model)
    messages = data.get("messages")
    if isinstance(messages, list):
        row["message_count"] = len(messages)
    return row


def summarize_trial_logs(log_dir: Path) -> dict:
    """Summarize one isolated trial's agent events and hands traces without copying message text."""
    log_dir = Path(log_dir)
    events, malformed = _read_jsonl(log_dir / "agents.jsonl")
    kinds: dict[str, int] = {}
    task_ids: set[str] = set()
    steps: list[dict] = []
    done: list[dict] = []
    for event in events:
        kind = event.get("kind")
        if isinstance(kind, str):
            kinds[kind] = kinds.get(kind, 0) + 1
        if kind == "task_started":
            task_id = event.get("task_id")
            if isinstance(task_id, str) and task_id:
                task_ids.add(task_id)
        elif kind == "executor_step":
            steps.append(event)
        elif kind == "executor_done":
            done.append(event)

    traces = [_trace_summary(path) for path in sorted(log_dir.glob("hands_trace_*.json"))]

    def sum_field(rows: list[dict], key: str) -> float | int | None:
        values = [number for row in rows if (number := _finite_number(row.get(key))) is not None]
        if not values:
            return None
        total = sum(values)
        return round(total, 2) if isinstance(total, float) else total

    step_count = len(steps)
    if step_count:
        model_rounds: int | None = step_count
        rounds_source = "executor_step"
    else:
        calls = sum_field(done, "calls") if done else None
        if calls is not None:
            model_rounds = int(calls)
            rounds_source = "executor_done.calls"
        else:
            trace_steps = [row["steps"] for row in traces if row["steps"] is not None]
            if trace_steps:
                model_rounds = int(sum(trace_steps))
                rounds_source = "hands_trace.steps"
            else:
                model_rounds = None
                rounds_source = "unavailable"

    model_sec = sum_field(steps, "model_sec") if steps else sum_field(done, "model_sec")
    tool_sec = sum_field(steps, "tool_sec") if steps else None
    driver_sec = sum_field(steps, "driver_sec") if steps else sum_field(done, "driver_sec")
    actions = sum_field(steps, "actions") if steps else sum_field(done, "actions")
    done_summary = None
    if done:
        statuses: dict[str, int] = {}
        for event in done:
            status = event.get("status")
            if isinstance(status, str) and status:
                statuses[status] = statuses.get(status, 0) + 1
        done_summary = {
            "events": len(done),
            "statuses": statuses,
            "calls": sum_field(done, "calls"),
            "actions": sum_field(done, "actions"),
            "sec": sum_field(done, "sec"),
            "model_sec": sum_field(done, "model_sec"),
            "driver_sec": sum_field(done, "driver_sec"),
        }
    return {
        "available": bool(events or traces or (log_dir / "agents.jsonl").is_file()),
        "agents_present": (log_dir / "agents.jsonl").is_file(),
        "malformed_lines": malformed,
        "events": len(events),
        "event_kinds": kinds,
        "task_starts": len(task_ids),
        "executor_steps": step_count,
        "model_rounds": model_rounds,
        "model_rounds_source": rounds_source,
        "model_sec": model_sec,
        "tool_sec": tool_sec,
        "driver_sec": driver_sec,
        "actions": actions,
        "executor_done": done_summary,
        "traces": traces,
    }


def _median(values: list[float | int]) -> float | int | None:
    if not values:
        return None
    value = statistics.median(values)
    return round(value, 2) if isinstance(value, float) else value


def _values(rows: list[dict], key: str) -> list[float | int]:
    out: list[float | int] = []
    for row in rows:
        metrics = row.get("metrics") or {}
        logs = row.get("logs") or {}
        value = metrics.get(key) if key in metrics else logs.get(key)
        number = _finite_number(value)
        if number is not None:
            out.append(number)
    return out


def summarize_states(trials: list[dict]) -> dict:
    states: dict[str, dict] = {}
    for condition in ("on", "off"):
        rows = [row for row in trials if row.get("condition") == condition]
        metrics: dict[str, dict] = {}
        for key in (*LATENCY_KEYS, *LOG_KEYS):
            values = _values(rows, key)
            if values:
                metrics[key] = {"n": len(values), "median": _median(values), "min": min(values), "max": max(values)}
        states[condition] = {
            "n": len(rows),
            "completed": sum(not row.get("aborted") and bool(row.get("metrics")) for row in rows),
            "verified": sum(bool((row.get("metrics") or {}).get("verified")) for row in rows),
            "timed_out": sum(bool((row.get("metrics") or {}).get("timed_out")) for row in rows),
            "empty_stt": sum(bool((row.get("metrics") or {}).get("empty_stt")) for row in rows),
            "metrics": metrics,
        }
    return states


def summarize_pairs(trials: list[dict]) -> list[dict]:
    pairs: list[dict] = []
    repetition_set: set[int] = set()
    for row in trials:
        repetition = row.get("repetition")
        if isinstance(repetition, int) and not isinstance(repetition, bool):
            repetition_set.add(repetition)
    repetitions = sorted(repetition_set)
    for repetition in repetitions:
        rows = [row for row in trials if row.get("repetition") == repetition]
        on_row = next((row for row in rows if row.get("condition") == "on"), None)
        off_row = next((row for row in rows if row.get("condition") == "off"), None)
        on_metrics = (on_row or {}).get("metrics") or {}
        off_metrics = (off_row or {}).get("metrics") or {}
        deltas: dict[str, float | int | None] = {}
        for key in (*LATENCY_KEYS, "model_rounds", "model_sec", "executor_steps"):
            on_value = _finite_number(on_metrics.get(key) if key in on_metrics
                                     else ((on_row or {}).get("logs") or {}).get(key))
            off_value = _finite_number(off_metrics.get(key) if key in off_metrics
                                       else ((off_row or {}).get("logs") or {}).get(key))
            if on_value is None or off_value is None:
                deltas[f"{key}_on_minus_off"] = None
            else:
                delta = on_value - off_value
                deltas[f"{key}_on_minus_off"] = round(delta, 2) if isinstance(delta, float) else delta
        pairs.append({
            "repetition": repetition,
            "order": [row.get("condition") for row in sorted(rows, key=lambda r: r.get("order_index", 0))],
            "on_verified": bool(on_metrics.get("verified")) if on_row else None,
            "off_verified": bool(off_metrics.get("verified")) if off_row else None,
            "deltas": deltas,
        })
    return pairs


def run_trial(condition: str, repetition: int, order_index: int, timeout: float, case: str = "calculator") -> dict:
    """Run one isolated trial. Requires Deploy-only env; callers in tests mock start/stop/measure."""
    if condition not in ("on", "off"):
        raise ValueError(f"unknown condition: {condition}")
    refusal = deploy_refusal(os.environ)
    if refusal:
        raise vh.Abort(f"Deploy-only refusal: {refusal}")
    from tools import computer_eval as ce, lucy_drive

    wav = vh.WAVS / f"{case}.wav"
    if not wav.is_file():
        raise vh.Abort(f"missing WAV {wav}; run python tools/voice_harness.py make")
    OUT.mkdir(parents=True, exist_ok=True)
    tmp_root = OUT / "tmp"
    tmp_root.mkdir(parents=True, exist_ok=True)
    trial_dir = Path(tempfile.mkdtemp(prefix=f"trial-{condition}-{repetition}-", dir=tmp_root))
    log_dir = trial_dir / "logs"
    slots_dir = trial_dir / "slots"
    state_file = trial_dir / "lucy_drive_state.json"
    log_dir.mkdir(parents=True, exist_ok=True)
    slots_dir.mkdir(parents=True, exist_ok=True)
    result: dict = {
        "condition": condition,
        "preread": condition == "on",
        "repetition": repetition,
        "order_index": order_index,
        "case": case,
        "aborted": None,
        "cleanup_error": None,
        "metrics": None,
        "logs": summarize_trial_logs(log_dir),
    }
    runner = vh.Runner(computer_use=True)
    before = _trial_windows(ce)
    if before:
        shutil.rmtree(trial_dir, ignore_errors=True)
        raise vh.Abort("Hesap Makinesi yeni ölçüm için boş değil.")
    try:
        with _trial_env(condition, log_dir, slots_dir, state_file):
            try:
                try:
                    runner.pid = lucy_drive.start(dev=True, fakemic=True)
                except BaseException:
                    load = getattr(lucy_drive, "_load", None)
                    saved_state = load() if callable(load) else {}
                    pid = saved_state.get("pid") if isinstance(saved_state, dict) else None
                    if isinstance(pid, int) and not isinstance(pid, bool):
                        runner.pid = pid
                    raise
                mic_state = runner.act("mic_state")
                installed = (mic_state.get("detail") or {}).get("installed") or mic_state.get("installed")
                if not installed:
                    raise vh.Abort("Sahte mikrofon açık değil.")
                calculator = vh.CalculatorCheck()

                def read_state(turn_id: str) -> dict:
                    runner.guard("sonuç kontrolü")
                    return runner.act("mic_state", {"turn_id": turn_id}).get("detail") or {}

                def record_verified(turn_id: str, at: float) -> bool:
                    return bool(runner.act("mic_verified", {"turn_id": turn_id, "at_mono": at}).get("ok"))

                runner.guard(condition)
                runner.act("presence_hold", {"ttl": 120})
                pushed = runner.act("mic_wav", {"path": str(wav)})
                if not pushed.get("ok"):
                    raise vh.Abort(f"mic_wav: {pushed.get('detail')}")
                trial = vh.measure_outcome(case, pushed["detail"], read_state, calculator,
                                           record_verified, timeout)
                result["metrics"] = _compact_metrics(trial)
                if not trial.get("timed_out"):
                    runner.settle(quiet_sec=1.0)
            except vh.Abort as exc:
                result["aborted"] = str(exc)
            finally:
                after = _trial_windows(ce)
                owned = after - before
                remaining = _close_calc_windows(ce, owned)
                if remaining:
                    result["cleanup_error"] = f"calculator window did not close: {remaining}"
                if runner.pid is not None:
                    try:
                        lucy_drive.stop(runner.pid)
                    finally:
                        runner.pid = None
                result["logs"] = summarize_trial_logs(log_dir)
    finally:
        shutil.rmtree(trial_dir, ignore_errors=True)
    return result


def _write_report(run_dir: Path, report: dict) -> Path:
    path = run_dir / "report.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def run_live(repeat: int = 1, timeout: float = 90.0, case: str = "calculator") -> int:
    """Explicit live entry point. Refuses anything except Deploy 1214 and a clean desktop gate."""
    refusal = deploy_refusal(os.environ)
    if refusal:
        print(f"Deploy-only refusal: {refusal}")
        return 3
    from tools import computer_eval as ce, lucy_drive

    if not vh._live_lock() or not vh.check():
        return 3
    if ce._windows("calc") or ce._windows("notepad"):
        print("Ölçüm için Hesap Makinesi ve Not Defteri kapalı olmalı.")
        return 3
    slot_reason = lucy_drive._slot_guard()
    if slot_reason:
        print(f"Slot guard refusal: {slot_reason}")
        return 3
    wav = vh.WAVS / f"{case}.wav"
    if not wav.is_file():
        print(f"Missing WAV: {wav}; run python tools/voice_harness.py make")
        return 3
    OUT.mkdir(parents=True, exist_ok=True)
    run_dir = Path(tempfile.mkdtemp(prefix="run-", dir=OUT))
    report: dict = {
        "mode": "live",
        "case": case,
        "repeat": repeat,
        "timeout_sec": timeout,
        "order": "alternates per repetition: even repetition ON then OFF, odd repetition OFF then ON",
        "required_env": _plan_env(),
        "preflight": {
            "deploy_only": True,
            "slot_guard": None,
            "harness_check": True,
            "desktop_clean": True,
        },
        "trials": [],
        "pairs": [],
        "states": {},
    }
    aborted = False
    try:
        for repetition in range(repeat):
            order = ("on", "off") if repetition % 2 == 0 else ("off", "on")
            for order_index, condition in enumerate(order):
                trial = run_trial(condition, repetition, order_index, timeout, case)
                report["trials"].append(trial)
                if trial.get("aborted"):
                    aborted = True
                    break
            if aborted:
                break
    finally:
        report["pairs"] = summarize_pairs(report["trials"])
        report["states"] = summarize_states(report["trials"])
        report["aborted"] = aborted
        path = _write_report(run_dir, report)
        print(path)
        print(json.dumps(report["states"], ensure_ascii=False, indent=2))
    failures = sum(
        1 for row in report["trials"]
        if row.get("aborted") or not (row.get("metrics") or {}).get("verified")
        or (row.get("metrics") or {}).get("timed_out")
    )
    return 3 if aborted else int(bool(failures))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Paired hands-preread latency experiment (Deploy 1214 only).")
    parser.add_argument("--live", action="store_true", help="run the live paired trials (default is dry-run)")
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--timeout", type=float, default=90.0)
    parser.add_argument("--case", choices=("calculator",), default="calculator")
    args = parser.parse_args(argv)
    if args.repeat < 1 or args.timeout <= 0:
        parser.error("positive repeat and timeout required")
    if not args.live:
        print(json.dumps(plan(args.repeat, args.timeout, args.case), ensure_ascii=False, indent=2))
        return 0
    return run_live(args.repeat, args.timeout, args.case)


if __name__ == "__main__":
    sys.exit(main())
