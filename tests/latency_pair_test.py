"""Offline checks for the paired latency harness, exact file check, calculator parser and Deploy gates."""
from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import sys
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

TEST_ROOT = ROOT / "logs" / "_worker_tmp" / f"latency_pair_test_{os.getpid()}"

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def _fresh(name: str) -> Path:
    path = TEST_ROOT / name
    shutil.rmtree(path, ignore_errors=True)
    path.mkdir(parents=True, exist_ok=True)
    return path


def _write_bytes(folder: Path, files: dict) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for name, body in files.items():
        raw = body if isinstance(body, bytes) else body.encode("utf-8")
        (folder / name).write_bytes(raw)


FIVE = {"bir.txt": "bir", "iki.txt": "iki", "uc.txt": "üç", "dort.txt": "dört", "bes.txt": "beş"}


def _five_folder(name: str) -> Path:
    folder = _fresh(f"files_exact/{name}")
    _write_bytes(folder, FIVE)
    return folder


def test_files_exact() -> None:
    from tools import computer_eval as E

    check(E.CHECKS.get("files_exact") is E.c_files_exact, "files_exact is registered")
    check("files_exact" in E.POLLED, "files_exact is polled")

    folder = _five_folder("ok")
    check(E.files_exact(folder, FIVE) == (True, ""), "exact five files and exact bytes pass")
    with patch.object(E, "_path", lambda loc, name: folder):
        check(E.c_files_exact(None, "desktop", "lucy_eval_bes", FIVE) == (True, ""), "wrapper delegates")

    absent = TEST_ROOT / "files_exact" / "absent"
    ok, detail = E.files_exact(absent, FIVE)
    check(ok is False and "yok" in detail, f"missing folder refused: {detail}")

    folder = _five_folder("missing")
    (folder / "bes.txt").unlink()
    ok, detail = E.files_exact(folder, FIVE)
    check(ok is False and "eksik" in detail and "bes.txt" in detail, f"missing file refused: {detail}")

    folder = _five_folder("extra")
    (folder / "fazla.txt").write_bytes(b"x")
    ok, detail = E.files_exact(folder, FIVE)
    check(ok is False and "fazla" in detail and "fazla.txt" in detail, f"extra file refused: {detail}")

    folder = _five_folder("wrong")
    (folder / "bes.txt").write_bytes("bes".encode("utf-8"))
    ok, detail = E.files_exact(folder, FIVE)
    check(ok is False and "içerik" in detail and "bes.txt" in detail, f"wrong content refused: {detail}")

    folder = _five_folder("newline")
    (folder / "bes.txt").write_bytes("beş\n".encode("utf-8"))
    ok, detail = E.files_exact(folder, FIVE)
    check(ok is False and "içerik" in detail, f"extra trailing newline refused: {detail}")

    folder = _five_folder("substring")
    (folder / "bir.txt").write_bytes("birbir".encode("utf-8"))
    check(E.files_exact(folder, FIVE)[0] is False, "substring content refused")

    folder = _fresh("files_exact/casefold")
    _write_bytes(folder, {"Bir.txt": "x"})
    ok, detail = E.files_exact(folder, {"bir.txt": "x"})
    check(ok is False and "bir.txt" in detail, f"filename case difference refused: {detail}")

    folder = _fresh("files_exact/dirfile")
    _write_bytes(folder, {"a.txt": "x"})
    (folder / "a.txt").unlink()
    (folder / "a.txt").mkdir()
    ok, detail = E.files_exact(folder, {"a.txt": "x"})
    check(ok is False and "dosya değil" in detail, f"subdirectory in place of file refused: {detail}")

    folder = _fresh("files_exact/nested")
    (folder / "sub").mkdir()
    _write_bytes(folder / "sub", {"inner.txt": "x"})
    ok, detail = E.files_exact(folder, {"a.txt": "x"})
    check(ok is False and "sub" in detail, f"nested folder refused as extra entry: {detail}")

    folder = _fresh("files_exact/badbytes")
    _write_bytes(folder, {"a.txt": b"\xff\xfe"})
    ok, detail = E.files_exact(folder, {"a.txt": "x"})
    check(ok is False and "içerik" in detail, f"invalid UTF-8 refused: {detail}")

    folder = _fresh("files_exact/dotline")
    _write_bytes(folder, {"a.txt": "line1\nline2\n"})
    check(E.files_exact(folder, {"a.txt": "line1\nline2\n"}) == (True, ""), "LF exact bytes pass")
    (folder / "a.txt").write_bytes(b"line1\r\nline2\r\n")
    check(E.files_exact(folder, {"a.txt": "line1\nline2\n"})[0] is False, "CRLF differs from LF expected")
    (folder / "a.txt").write_bytes(b"line1\nline2")
    check(E.files_exact(folder, {"a.txt": "line1\nline2\n"})[0] is False, "missing final newline refused")
    (folder / "a.txt").write_bytes(b"line1\nline2\n\n")
    check(E.files_exact(folder, {"a.txt": "line1\nline2\n"})[0] is False, "double final newline refused")
    _write_bytes(folder, {"a.txt": "line1\nline2"})
    check(E.files_exact(folder, {"a.txt": "line1\nline2"}) == (True, ""), "LF no-newline exact bytes pass")

    folder = _fresh("files_exact/empty")
    _write_bytes(folder, {"a.txt": ""})
    check(E.files_exact(folder, {"a.txt": ""}) == (True, ""), "empty file exact bytes pass")


def test_cases_wiring() -> None:
    from tools import computer_eval_cases as C

    cases = {case["id"]: case for case in C.CASES}
    b26 = cases["B26"]
    check(b26["sets"] == ("gunluk",), "B26 is in gunluk set")
    check(b26["needs"] == ("closed:calc",), "B26 requires calculator closed before setup")
    check(b26["setup"] == (("launch", "calc"),), "B26 launches calculator in setup")
    check(b26["close"] == ("calc",), "B26 closes calculator")
    check(b26["steps"][0][1] == [("calc_has", {"text": "444"})], "B26 checks 37x12 result")

    c99 = cases["C99"]
    check(c99["needs"] == ("absent:desktop:lucy_eval_bes",), "C99 starts from absent folder")
    check(c99["fixtures"] == (("dir", "desktop", "lucy_eval_bes", {}),), "C99 fixture is an empty folder")
    check(c99["steps"][0][1][0][0] == "files_exact", "C99 uses exact file checker")
    check(c99["steps"][0][1][0][1]["files"] == FIVE, "C99 expects the exact five files")
    check(c99["steps"][0][1][0][1]["loc"] == "desktop" and c99["steps"][0][1][0][1]["name"] == "lucy_eval_bes",
          "C99 targets desktop lucy_eval_bes")


def test_calc_has() -> None:
    from tools import computer_eval as E

    check(E.calc_has(None, "444") == (None, "hesap makinesi okunamadı"), "None display is unknown")
    check(E.calc_has("", "444") == (False, ""), "empty display is false")
    check(E.calc_has("444", "444") == (True, "444"), "plain display match")

    for disp, text, want in [
        ("444,00", "444", False),
        ("444.5", "444", False),
        ("444.", "444", False),
        ("-444", "444", False),
        ("+444", "444", False),
        ("-444", "-444", True),
        ("1.444,5", "444", False),
        ("1.444,5", "1444", False),
        ("1.444", "444", False),
        ("1.444", "1444", True),
        ("-1.444", "1444", False),
        ("-1.444", "-1444", True),
        ("65.536", "65536", True),
        ("65.536", "536", False),
        ("65.536", "65", False),
        ("44.444", "444", False),
        ("44.444", "44444", True),
        ("1.444.444", "444", False),
        ("1.444.444", "1444444", True),
        ("4444", "444", False),
        ("44", "444", False),
        ("1.2345.678", "678", False),
        ("1.2345.678", "12345678", False),
        ("65 536", "65536", True),
        ("65\u00a0536", "65536", True),
        ("65\u202f536", "65536", True),
        ("Sonuç: 444", "444", True),
        ("Görüntü: 65.536", "65536", True),
        ("444 TL", "444", True),
        ("84", "84", True),
        ("84,00", "84", False),
        ("84.5", "84", False),
    ]:
        ok, detail = E.calc_has(disp, text)
        check(ok is want and detail == disp[:60], f"calc_has({disp!r}, {text!r}) == {want}, got {ok}")

    long_disp = "x" * 100
    check(E.calc_has(long_disp, "444") == (False, long_disp[:60]), "detail is truncated to 60 chars")


def test_deploy_refusal() -> None:
    from tools import latency_pair as P

    good = {P.PROVIDERS_ENV: "deploy", P.BRAIN_ENV: P.DEPLOY_BRAIN}
    check(P.deploy_refusal(good) is None, "minimal Deploy env is accepted")

    prefixed = {
        P.PROVIDERS_ENV: " Deploy ",
        P.BRAIN_ENV: f" {P.DEPLOY_BRAIN} ",
        P.CHEAP_ENV: f" {P.DEPLOY_BRAIN} ",
        P.HANDS_LEAN_MODEL_ENV: P.DEPLOY_BRAIN,
        P.HANDS_EXECUTOR_MODEL_ENV: f"{P.DEPLOY_BRAIN}, {P.DEPLOY_BRAIN}",
    }
    check(P.deploy_refusal(prefixed) is None, "case, whitespace, duplicates of same model accepted")
    check(P.deploy_refusal({**good, P.CHEAP_ENV: " , "}) is not None, "separator-only model list refused")
    check(P.deploy_refusal({**good, P.CHEAP_ENV: ""}) is None, "blank cheap model accepted")
    check(P.deploy_refusal({**good, P.CHEAP_ENV: "   "}) is None, "whitespace cheap model accepted")

    bad_envs = [
        ("missing providers", {P.BRAIN_ENV: P.DEPLOY_BRAIN}),
        ("blank providers", {P.PROVIDERS_ENV: "", P.BRAIN_ENV: P.DEPLOY_BRAIN}),
        ("mock provider", {P.PROVIDERS_ENV: "mock", P.BRAIN_ENV: P.DEPLOY_BRAIN}),
        ("mixed providers", {P.PROVIDERS_ENV: "deploy,mock", P.BRAIN_ENV: P.DEPLOY_BRAIN}),
        ("other provider", {P.PROVIDERS_ENV: "openrouter", P.BRAIN_ENV: P.DEPLOY_BRAIN}),
        ("missing brain", {P.PROVIDERS_ENV: "deploy"}),
        ("blank brain", {P.PROVIDERS_ENV: "deploy", P.BRAIN_ENV: "  "}),
        ("mock brain", {P.PROVIDERS_ENV: "deploy", P.BRAIN_ENV: "mock"}),
        ("wrong deploy model", {P.PROVIDERS_ENV: "deploy", P.BRAIN_ENV: "deploy:deepseek-ai/other"}),
        ("mixed brain", {P.PROVIDERS_ENV: "deploy", P.BRAIN_ENV: f"{P.DEPLOY_BRAIN},mock"}),
        ("brain comma only", {P.PROVIDERS_ENV: "deploy", P.BRAIN_ENV: ", "}),
        ("case-changed model differs", {P.PROVIDERS_ENV: "deploy", P.BRAIN_ENV: P.DEPLOY_BRAIN.upper()}),
        ("mock cheap", {**good, P.CHEAP_ENV: "mock"}),
        ("mixed cheap", {**good, P.CHEAP_ENV: f"{P.DEPLOY_BRAIN},mock"}),
        ("wrong lean model", {**good, P.HANDS_LEAN_MODEL_ENV: "deploy:deepseek-ai/other"}),
        ("wrong executor model", {**good, P.HANDS_EXECUTOR_MODEL_ENV: "openrouter:free"}),
    ]
    for label, env in bad_envs:
        refusal = P.deploy_refusal(env)
        check(isinstance(refusal, str) and bool(refusal), f"{label} refused: {refusal}")


def test_plan_and_cli() -> None:
    from tools import latency_pair as P

    good = {P.PROVIDERS_ENV: "deploy", P.BRAIN_ENV: P.DEPLOY_BRAIN}
    env_copy = dict(good)
    with patch.object(P.tempfile, "mkdtemp", side_effect=AssertionError("dry-run must not create dirs")):
        plan = P.plan(repeat=2, timeout=45, case="calculator", env=good)
    check(env_copy == good, "plan leaves mapping untouched")
    check(plan["mode"] == "dry-run" and plan["live"] is False, "plan is dry-run")
    check(plan["case"] == "calculator" and plan["repeat"] == 2 and plan["timeout_sec"] == 45.0, "plan echoes inputs")
    check(plan["conditions"] == ["on", "off"], "plan conditions")
    check(plan["order"].startswith("alternates per repetition"), "plan documents alternating order")
    check(plan["required_env"] == P._plan_env(), "plan publishes required env")
    check(plan["required_env"][P.PROVIDERS_ENV] == "deploy", "plan requires deploy provider")
    check(plan["required_env"][P.BRAIN_ENV] == P.DEPLOY_BRAIN, "plan requires Deploy brain")
    check(plan["required_env"][P.HANDS_LEAN_ENV] == "1", "plan requires lean hands")
    check(plan["deploy_check"] == {"ready": True, "refusal": None}, f"plan deploy check ready: {plan['deploy_check']}")
    check(isinstance(plan["isolation"], dict) and "cleanup" in plan["isolation"], "plan isolation fields")
    check(isinstance(plan["preflight"], list) and plan["preflight"], "plan preflight steps")
    check(plan["live_command"] == "python tools/latency_pair.py --live --repeat 2 --timeout 45 --case calculator",
          f"live command: {plan['live_command']}")
    check("outcomes" in plan["baseline_command"], "baseline command present")

    bad_plan = P.plan(repeat=1, timeout=90, case="calculator", env={"JARVIS_ALLOWED_PROVIDERS": "mock", "LUCY_BRAIN": "mock"})
    check(bad_plan["deploy_check"]["ready"] is False and bad_plan["deploy_check"]["refusal"], "plan reports refusal")
    with patch.dict(os.environ, {P.PROVIDERS_ENV: "mock", P.BRAIN_ENV: "mock"}, clear=False):
        check(P.plan(env=good)["deploy_check"]["ready"] is True, "plan uses explicit env, not os.environ")

    out = io.StringIO()
    with patch.dict(os.environ, good, clear=True):
        with patch.object(P, "run_live", side_effect=AssertionError("dry-run called live")), contextlib.redirect_stdout(out):
            rc = P.main(["--repeat", "2", "--timeout", "45", "--case", "calculator"])
    check(rc == 0, f"dry-run main returns 0: {rc}")
    data = json.loads(out.getvalue())
    check(data["mode"] == "dry-run" and data["repeat"] == 2 and data["timeout_sec"] == 45.0, "CLI prints plan JSON")
    check(data["deploy_check"]["ready"] is True, "CLI plan sees patched Deploy env")

    for argv, fragment in [
        (["--repeat", "0"], "positive repeat and timeout required"),
        (["--repeat", "-1"], "positive repeat and timeout required"),
        (["--timeout", "0"], "positive repeat and timeout required"),
        (["--timeout", "-2.5"], "positive repeat and timeout required"),
        (["--case", "notepad"], "invalid choice"),
    ]:
        err = io.StringIO()
        with patch.object(P, "run_live", side_effect=AssertionError("bad args called live")), \
                contextlib.redirect_stderr(err):
            try:
                P.main(argv)
            except SystemExit as exc:
                check(exc.code == 2, f"argparse exits 2 for {argv}: {exc.code}")
            else:
                check(False, f"argparse should reject {argv}")
        check(fragment in err.getvalue(), f"CLI error text for {argv}: {err.getvalue()!r}")


def test_trial_env() -> None:
    from tools import latency_pair as P

    lucy_drive = sys.modules.get("tools.lucy_drive")
    if lucy_drive is None:
        from tools import lucy_drive
    baseline_env = {key: os.environ.get(key) for key in P.ENV_KEYS}
    only_before = {
        P.PROVIDERS_ENV: "mock", P.BRAIN_ENV: "mock", P.CHEAP_ENV: "old", P.PREREAD_ENV: "old",
        P.TRACE_ENV: "old", P.HANDS_LEAN_ENV: "0", P.HANDS_LEAN_MODEL_ENV: "old-lean",
        P.HANDS_EXECUTOR_MODEL_ENV: "old-exec", "JARVIS_LOG_DIR": "old-log", "JARVIS_DATA_ROOT": "old-data",
        "LUCY_DRIVE_STATE": "old-state", "LUCY_SLOTS_DIR": "old-slots",
    }
    old_state, old_log, old_seen = lucy_drive.STATE, lucy_drive.LOG, lucy_drive._SEEN_INO[0]
    base = TEST_ROOT / "trial_env"
    shutil.rmtree(base, ignore_errors=True)
    try:
        os.environ.update(only_before)
        lucy_drive.STATE = Path("sentinel_state.json")
        lucy_drive.LOG = "sentinel.log"
        lucy_drive._SEEN_INO[0] = 4242
        log_dir, slots_dir, state_file = base / "logs", base / "slots", base / "state" / "drive.json"

        with P._trial_env("on", log_dir, slots_dir, state_file):
            check(log_dir.is_dir() and slots_dir.is_dir() and state_file.parent.is_dir(), "trial dirs created")
            check(os.environ[P.PROVIDERS_ENV] == "deploy", "providers forced to deploy")
            check(os.environ[P.BRAIN_ENV] == P.DEPLOY_BRAIN, "brain forced to Deploy")
            check(os.environ[P.CHEAP_ENV] == P.DEPLOY_BRAIN, "cheap forced to Deploy")
            check(os.environ[P.HANDS_LEAN_MODEL_ENV] == P.DEPLOY_BRAIN, "lean model forced to Deploy")
            check(os.environ[P.HANDS_EXECUTOR_MODEL_ENV] == P.DEPLOY_BRAIN, "executor model forced to Deploy")
            check(os.environ[P.HANDS_LEAN_ENV] == "1", "lean hands enabled")
            check(os.environ[P.PREREAD_ENV] == "1", "preread on for ON")
            check(os.environ[P.TRACE_ENV] == "1", "hands trace enabled")
            check(os.environ["JARVIS_LOG_DIR"] == str(log_dir), "log dir patched")
            check(os.environ["LUCY_DRIVE_STATE"] == str(state_file), "drive state patched")
            check(os.environ["LUCY_SLOTS_DIR"] == str(slots_dir), "slots dir patched")
            check("JARVIS_DATA_ROOT" not in os.environ, "data root unset")
            check(lucy_drive.STATE == state_file, "drive STATE patched")
            check(lucy_drive.LOG == os.path.join(str(log_dir), "system.log"), "drive LOG patched")
            check(lucy_drive._SEEN_INO[0] is None, "drive seen inode reset")
        check({key: os.environ.get(key) for key in P.ENV_KEYS} == only_before, "env restored after normal exit")
        check((lucy_drive.STATE, lucy_drive.LOG, lucy_drive._SEEN_INO[0]) ==
              (Path("sentinel_state.json"), "sentinel.log", 4242), "drive globals restored after normal exit")

        log2, slots2, state2 = base / "logs2", base / "slots2", base / "state2.json"
        try:
            with P._trial_env("off", log2, slots2, state2):
                check(os.environ[P.PREREAD_ENV] == "0", "preread off for OFF")
                raise RuntimeError("boom")
        except RuntimeError as exc:
            check(str(exc) == "boom", "trial env propagates exception")
        check({key: os.environ.get(key) for key in P.ENV_KEYS} == only_before, "env restored after exception")
        check((lucy_drive.STATE, lucy_drive.LOG, lucy_drive._SEEN_INO[0]) ==
              (Path("sentinel_state.json"), "sentinel.log", 4242), "drive globals restored after exception")

        bad_base = base / "invalid"
        before_invalid = {key: os.environ.get(key) for key in P.ENV_KEYS}
        try:
            with P._trial_env("maybe", bad_base / "logs", bad_base / "slots", bad_base / "state.json"):
                check(False, "invalid condition should not enter")
        except ValueError:
            pass
        check({key: os.environ.get(key) for key in P.ENV_KEYS} == before_invalid, "invalid condition leaves env unchanged")
        check(not bad_base.exists(), "invalid condition creates no dirs")
        check((lucy_drive.STATE, lucy_drive.LOG, lucy_drive._SEEN_INO[0]) ==
              (Path("sentinel_state.json"), "sentinel.log", 4242), "invalid condition leaves globals unchanged")
    finally:
        for key, value in baseline_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        lucy_drive.STATE, lucy_drive.LOG, lucy_drive._SEEN_INO[0] = old_state, old_log, old_seen


def _jsonl(path: Path, lines: list) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    rendered = [line if isinstance(line, str) else json.dumps(line, ensure_ascii=False) for line in lines]
    path.write_text("\n".join(rendered) + ("\n" if rendered else ""), encoding="utf-8")


def _trace(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")


def test_log_summaries() -> None:
    from tools import latency_pair as P

    missing = TEST_ROOT / "logs" / "missing"
    shutil.rmtree(missing, ignore_errors=True)
    empty = P.summarize_trial_logs(missing)
    check(empty["available"] is False and empty["agents_present"] is False, "missing logs unavailable")
    check(empty["events"] == 0 and empty["malformed_lines"] == 0 and empty["executor_steps"] == 0, "missing counts zero")
    check(empty["model_rounds"] is None and empty["model_rounds_source"] == "unavailable", "missing rounds unavailable")
    check(empty["executor_done"] is None and empty["traces"] == [], "missing done/traces")

    empty_dir = _fresh("logs/empty")
    check(P.summarize_trial_logs(empty_dir)["available"] is False, "empty existing log dir unavailable")

    full = _fresh("logs/full")
    agents_rows = [
        {"kind": "task_started", "task_id": "t1"},
        {"kind": "task_started", "task_id": "t1"},
        {"kind": "task_started", "task_id": "t2"},
        {"kind": "task_started", "task_id": 5},
        "not json",
        "[1, 2]",
        "",
        {"kind": "tool", "message": "SECRET_EVENT_TEXT"},
        {"kind": "executor_step", "model_sec": 1.25, "tool_sec": 0.5, "driver_sec": 0.25, "actions": 2,
         "note": "SECRET_STEP_NOTE"},
        {"kind": "executor_step", "model_sec": 0.75, "tool_sec": 1.0, "driver_sec": 0.5, "actions": 1,
         "note": "SECRET_STEP_NOTE_2"},
        {"kind": "executor_done", "status": "bitti", "calls": 2, "actions": 2, "sec": 4.0, "model_sec": 2.0,
         "driver_sec": 0.75, "message": "SECRET_DONE_TEXT"},
        {"kind": "executor_done", "status": "hata", "calls": 1, "actions": 1, "sec": 1.5, "model_sec": 0.5,
         "driver_sec": 0.25, "message": "SECRET_DONE_TEXT_2"},
    ]
    _jsonl(full / "agents.jsonl", agents_rows)
    _trace(full / "hands_trace_1.json", json.dumps({
        "status": "ok", "steps": [1, 2], "model": P.DEPLOY_BRAIN,
        "messages": [{"content": "SECRET_TRACE_TEXT"}, {"content": "SECRET_TRACE_TEXT_2"}],
        "final": "SECRET_FINAL_TEXT",
    }))
    _trace(full / "hands_trace_2.json", json.dumps({
        "status": "hata", "steps": 3, "model": 42, "messages": "not-a-list",
    }))
    _trace(full / "hands_trace_3.json", "{")
    _trace(full / "hands_trace_4.json", "[1, 2]")

    got = P.summarize_trial_logs(full)
    check(got["available"] is True and got["agents_present"] is True, "logs available")
    check(got["malformed_lines"] == 2, f"malformed jsonl lines counted: {got['malformed_lines']}")
    check(got["events"] == 9, f"valid jsonl events counted: {got['events']}")
    check(got["task_starts"] == 2, f"unique string task ids: {got['task_starts']}")
    check(got["event_kinds"] == {"task_started": 4, "tool": 1, "executor_step": 2, "executor_done": 2},
          f"event kinds: {got['event_kinds']}")
    check(got["executor_steps"] == 2, "executor steps counted")
    check(got["model_rounds"] == 2 and got["model_rounds_source"] == "executor_step",
          f"step precedence over done/trace: {got['model_rounds']} {got['model_rounds_source']}")
    check(got["model_sec"] == 2.0 and got["tool_sec"] == 1.5 and got["driver_sec"] == 0.75 and got["actions"] == 3,
          f"step sums: {got['model_sec']} {got['tool_sec']} {got['driver_sec']} {got['actions']}")
    done = got["executor_done"]
    check(done == {"events": 2, "statuses": {"bitti": 1, "hata": 1}, "calls": 3, "actions": 3, "sec": 5.5,
                   "model_sec": 2.5, "driver_sec": 1.0}, f"done summary: {done}")
    traces = got["traces"]
    check(len(traces) == 4, "trace files summarized in sorted order")
    check(traces[0] == {"status": "ok", "steps": 2, "model": P.DEPLOY_BRAIN, "message_count": 2, "malformed": False},
          f"trace 1 summary: {traces[0]}")
    check(traces[1] == {"status": "hata", "steps": 3, "model": "42", "message_count": None, "malformed": False},
          f"trace 2 summary: {traces[1]}")
    check(traces[2] == {"status": None, "steps": None, "model": None, "message_count": None, "malformed": True},
          f"trace 3 malformed: {traces[2]}")
    check(traces[3]["malformed"] is True, "non-dict trace marked malformed")
    rendered = json.dumps(got, ensure_ascii=False)
    for secret in ("SECRET_", "not json", "[1, 2]"):
        check(secret not in rendered, f"summary never copies private text: {secret}")

    edge_dir = _fresh("logs/edge")
    _jsonl(edge_dir / "agents.jsonl", [
        {"kind": "executor_step", "model_sec": True, "tool_sec": float("inf"), "driver_sec": "bad", "actions": False},
    ])
    edge = P.summarize_trial_logs(edge_dir)
    check(edge["available"] is True and edge["executor_steps"] == 1 and edge["model_rounds"] == 1,
          "non-finite/bool fields still count the step")
    check(all(edge[key] is None for key in ("model_sec", "tool_sec", "driver_sec", "actions")),
          f"bool/string/non-finite ignored: {edge}")
    check(edge["executor_done"] is None and edge["model_rounds_source"] == "executor_step", "edge summary extras")

    done_dir = _fresh("logs/done")
    _jsonl(done_dir / "agents.jsonl", [
        {"kind": "executor_done", "status": "bitti", "calls": 4, "actions": 2, "sec": 3.0, "model_sec": 2.5,
         "driver_sec": 1.0, "message": "SECRET"},
    ])
    _trace(done_dir / "hands_trace_1.json", json.dumps({"status": "ok", "steps": [1, 2, 3, 4, 5], "model": "m",
                                                        "messages": []}))
    done_only = P.summarize_trial_logs(done_dir)
    check(done_only["model_rounds"] == 4 and done_only["model_rounds_source"] == "executor_done.calls",
          "done calls precede trace steps")
    check(done_only["model_sec"] == 2.5 and done_only["tool_sec"] is None and done_only["driver_sec"] == 1.0
          and done_only["actions"] == 2, f"done sums fallback: {done_only}")
    check(done_only["executor_done"] == {"events": 1, "statuses": {"bitti": 1}, "calls": 4, "actions": 2,
                                         "sec": 3.0, "model_sec": 2.5, "driver_sec": 1.0},
          f"done summary details: {done_only['executor_done']}")

    trace_dir = _fresh("logs/trace")
    _trace(trace_dir / "hands_trace_1.json", json.dumps({
        "status": "ok", "steps": [1, 2, 3], "model": "m", "messages": [],
    }))
    trace_only = P.summarize_trial_logs(trace_dir)
    check(trace_only["available"] is True and trace_only["agents_present"] is False, "trace-only logs available")
    check(trace_only["model_rounds"] == 3 and trace_only["model_rounds_source"] == "hands_trace.steps",
          "trace steps fallback")
    check(all(trace_only[key] is None for key in ("model_sec", "tool_sec", "driver_sec", "actions")),
          "trace-only numeric fields absent")
    check(trace_only["traces"][0]["steps"] == 3 and trace_only["traces"][0]["message_count"] == 0,
          "trace step list and empty message count")

    present_dir = _fresh("logs/present")
    (present_dir / "agents.jsonl").write_text("", encoding="utf-8")
    present = P.summarize_trial_logs(present_dir)
    check(present["available"] is True and present["agents_present"] is True and present["events"] == 0,
          "present empty agents file marks logs available")
    check(present["model_rounds"] is None and present["model_rounds_source"] == "unavailable",
          "present empty agents has no rounds")


def test_states_and_pairs() -> None:
    from tools import latency_pair as P

    trials = [
        {"condition": "on", "repetition": 1, "order_index": 1,
         "metrics": {"verified": True, "timed_out": False, "empty_stt": False,
                     "first_audio_at_ms": 700, "verified_outcome_at_ms": 1200, "answer_audio_at_ms": 1150},
         "logs": {"model_rounds": 3, "executor_steps": 3, "model_sec": 2.0, "tool_sec": 0.4,
                  "driver_sec": 0.8, "actions": 3}},
        {"condition": "off", "repetition": 1, "order_index": 0, "aborted": "abort", "metrics": None,
         "logs": {"model_rounds": 4, "executor_steps": 4, "model_sec": 2.25}},
        {"condition": "off", "repetition": 0, "order_index": 1,
         "metrics": {"verified": True, "timed_out": False, "empty_stt": False,
                     "first_audio_at_ms": 550, "verified_outcome_at_ms": 1100, "answer_audio_at_ms": 1050},
         "logs": {"model_rounds": 4, "executor_steps": 4, "model_sec": 2.25, "tool_sec": 0.6,
                  "driver_sec": 0.9, "actions": 4}},
        {"condition": "on", "repetition": 0, "order_index": 0,
         "metrics": {"verified": True, "timed_out": False, "empty_stt": False,
                     "first_audio_at_ms": 500, "verified_outcome_at_ms": 1000, "answer_audio_at_ms": 950},
         "logs": {"model_rounds": 2, "executor_steps": 2, "model_sec": 1.5, "tool_sec": 0.4,
                  "driver_sec": 0.5, "actions": 2}},
        {"condition": "on", "repetition": 2, "order_index": 0,
         "metrics": {"verified": False, "timed_out": True, "empty_stt": True,
                     "first_audio_at_ms": 900, "verified_outcome_at_ms": None},
         "logs": {"model_rounds": 5, "executor_steps": 5, "model_sec": 3.0}},
    ]
    states = P.summarize_states(trials)
    on, off = states["on"], states["off"]
    check(on["n"] == 3 and on["completed"] == 3 and on["verified"] == 2 and on["timed_out"] == 1
          and on["empty_stt"] == 1, f"ON state counts: {on}")
    check(off["n"] == 2 and off["completed"] == 1 and off["verified"] == 1 and off["timed_out"] == 0
          and off["empty_stt"] == 0, f"OFF state counts: {off}")
    check(on["metrics"]["first_audio_at_ms"] == {"n": 3, "median": 700, "min": 500, "max": 900},
          f"ON first audio stats: {on['metrics']['first_audio_at_ms']}")
    check(on["metrics"]["verified_outcome_at_ms"] == {"n": 2, "median": 1100, "min": 1000, "max": 1200},
          f"ON outcome stats: {on['metrics']['verified_outcome_at_ms']}")
    check(off["metrics"]["first_audio_at_ms"] == {"n": 1, "median": 550, "min": 550, "max": 550},
          "OFF first audio stats")
    check(on["metrics"]["model_rounds"] == {"n": 3, "median": 3, "min": 2, "max": 5},
          f"ON model rounds fallback: {on['metrics']['model_rounds']}")
    check(off["metrics"]["model_rounds"] == {"n": 2, "median": 4, "min": 4, "max": 4},
          f"OFF model rounds fallback: {off['metrics']['model_rounds']}")
    check(on["metrics"]["model_sec"] == {"n": 3, "median": 2.0, "min": 1.5, "max": 3.0},
          f"ON model_sec stats: {on['metrics']['model_sec']}")
    check(off["metrics"]["model_sec"] == {"n": 2, "median": 2.25, "min": 2.25, "max": 2.25},
          "OFF model_sec stats")
    check(on["metrics"]["actions"] == {"n": 2, "median": 2.5, "min": 2, "max": 3},
          f"ON actions stats: {on['metrics']['actions']}")
    check(off["metrics"]["actions"] == {"n": 1, "median": 4, "min": 4, "max": 4}, "OFF actions stats")

    pairs = P.summarize_pairs(trials)
    check([pair["repetition"] for pair in pairs] == [0, 1, 2], "pairs sorted by repetition")
    rep0 = pairs[0]
    check(rep0["order"] == ["on", "off"] and rep0["on_verified"] is True and rep0["off_verified"] is True,
          f"rep0 flags/order: {rep0}")
    check(rep0["deltas"]["first_audio_at_ms_on_minus_off"] == -50, "rep0 first audio delta")
    check(rep0["deltas"]["verified_outcome_at_ms_on_minus_off"] == -100, "rep0 outcome delta")
    check(rep0["deltas"]["answer_audio_at_ms_on_minus_off"] == -100, "rep0 answer audio delta")
    check(rep0["deltas"]["stt_done_at_ms_on_minus_off"] is None, "missing latency delta None")
    check(rep0["deltas"]["model_rounds_on_minus_off"] == -2, "rep0 model rounds delta")
    check(rep0["deltas"]["model_sec_on_minus_off"] == -0.75, "rep0 model sec delta")
    check(rep0["deltas"]["executor_steps_on_minus_off"] == -2, "rep0 executor steps delta")
    rep1 = pairs[1]
    check(rep1["order"] == ["off", "on"] and rep1["on_verified"] is True and rep1["off_verified"] is False,
          f"rep1 flags/order: {rep1}")
    check(rep1["deltas"]["first_audio_at_ms_on_minus_off"] is None, "rep1 aborted side makes delta None")
    check(rep1["deltas"]["model_rounds_on_minus_off"] == -1, f"rep1 model rounds delta: {rep1['deltas']}")
    check(rep1["deltas"]["model_sec_on_minus_off"] == -0.25, "rep1 model sec delta")
    rep2 = pairs[2]
    check(rep2["order"] == ["on"] and rep2["on_verified"] is False and rep2["off_verified"] is None,
          f"rep2 missing side: {rep2}")
    check(all(value is None for value in rep2["deltas"].values()), "missing side deltas None")

    ignored = trials + [
        {"condition": "on", "repetition": True, "metrics": {"verified": True}},
        {"condition": "on", "repetition": "3", "metrics": {"verified": True}},
    ]
    check([pair["repetition"] for pair in P.summarize_pairs(ignored)] == [0, 1, 2],
          "bool and string repetitions are ignored")

    edge_states = P.summarize_states([
        {"condition": "on", "metrics": {"first_audio_at_ms": True, "model_sec": float("inf"), "verified": True},
         "logs": {"model_rounds": False, "actions": 2}},
    ])
    check(edge_states["on"]["metrics"] == {"actions": {"n": 1, "median": 2, "min": 2, "max": 2}},
          f"bool/inf values ignored in state stats: {edge_states['on']['metrics']}")
    check(edge_states["on"]["verified"] == 1 and edge_states["on"]["completed"] == 1, "edge state counts")

    check(P._finite_number(True) is None and P._finite_number(float("nan")) is None
          and P._finite_number(float("inf")) is None and P._finite_number("3") is None, "non-finite rejected")
    check(P._finite_number(3) == 3 and P._finite_number(2.5) == 2.5, "finite numbers accepted")

    compact = P._compact_metrics({
        "timed_out": 0, "empty_stt": 1, "stt_done_at_ms": 120, "verified_outcome_at_ms": 980,
        "first_audio_at_ms": 400, "bad_ms": True, "nan_ms": float("nan"), "message": "SECRET_USER_TEXT",
        "reply": "SECRET_REPLY", "verified": False,
    })
    check(compact == {"timed_out": False, "empty_stt": True, "stt_done_at_ms": 120,
                      "verified_outcome_at_ms": 980, "first_audio_at_ms": 400, "verified": True},
          f"compact metrics keep only numeric/status fields: {compact}")
    check("SECRET" not in json.dumps(compact), "compact metrics drop text")
    unverified = P._compact_metrics({"timed_out": False, "first_audio_at_ms": 100, "answer_text": "SECRET"})
    check(unverified == {"timed_out": False, "first_audio_at_ms": 100, "verified": False},
          f"compact metrics without outcome: {unverified}")


def main() -> None:
    shutil.rmtree(TEST_ROOT, ignore_errors=True)
    TEST_ROOT.mkdir(parents=True, exist_ok=True)
    try:
        for test in (test_files_exact, test_cases_wiring, test_calc_has, test_deploy_refusal, test_plan_and_cli,
                     test_trial_env, test_log_summaries, test_states_and_pairs):
            test()
            print(f"ok {test.__name__}")
        print(f"\n{PASS} checks passed")
    finally:
        shutil.rmtree(TEST_ROOT, ignore_errors=True)


if __name__ == "__main__":
    main()
