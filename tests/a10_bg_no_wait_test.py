"""live-2 A10: a chat turn never waits synchronously on a background job.

Live: after `start_background_task` the model called the MCP `wait` tool twice (55 s) inside Eray's turn; the whole
turn took 102 s and Eray's next messages were merged into it. Now:
- in Eray's turn that handed work to the background (a real start, or a status read that shows an open job), a pure
  delay tool does not sleep: it returns at once and tells the model to answer now (the result comes later through the
  result desk); nothing reaches the MCP server;
- a failed start does not count; a background thread (not Eray's turn) and a later turn wait normally;
- the start result itself tells the model not to wait (engine and legacy paths).
Offline: fake MCP client, temp ledger/store (mm5 rig), no network, no Lucy start.
"""
from __future__ import annotations

import sys
import threading
from pathlib import Path
from unittest.mock import call, patch

ROOT = Path(__file__).resolve().parent.parent
for _p in (ROOT, ROOT / "tests"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import mm5_wiring_test as W  # noqa: E402 - shared offline rig (temp state files, flags for this process)

S = W.S
check, plan, step, exists = S.check, S.plan, S.step, S.exists


class _Mcp:
    def __init__(self):
        self.calls = []

    def call_tool(self, name, arguments, timeout=60):
        self.calls.append((name, dict(arguments or {})))
        return "beklendi"


class _Rec:
    def __init__(self, status="running"):
        self.id, self.title, self.status, self.progress = "T1", "iş", status, ""


class _Tasks:
    def __init__(self, status="running"):
        self.status, self.submitted = status, []

    def submit(self, tp, title="", provenance=None):
        self.submitted.append(tp)
        return _Rec(self.status)

    def list_tasks(self):
        return [_Rec(self.status)] if self.submitted else []


def _beyin(status="running"):
    from core.brain_exec import ToolExecutorMixin

    class _B(ToolExecutorMixin):
        tool_definitions: list = []

        def __init__(self):
            self.mcp_tool_names = {"wait"}
            self.computer = _Mcp()
            self._mcp_lock = threading.Lock()
            self.tasks = _Tasks(status)
            self._agent_task_id = ""

        def _format_tool_result(self, result, question=""):
            return str(result)

    return _B()


class _Tur:
    """Eray's chat turn as the brain opens it: lane turn + the audit id the tool pool carries."""
    n = 0

    def __init__(self, b):
        self.b = b

    def __enter__(self):
        from core.turn import lane

        _Tur.n += 1
        self.own = lane.begin_turn()
        self.b._agent_task_id = f"turn_a10_{_Tur.n}"
        return self

    def __exit__(self, *exc):
        from core.turn import lane

        self.b._agent_task_id = ""
        lane.end_turn("", True, owner=self.own)


def _legacy():
    """The legacy `core.tasks` path (this rig's process turns the engine on)."""
    return patch("core.task_engine.enabled", lambda: False)


# ---------------------------------------------------------------- 0. start route: flag off -> legacy, flag on -> engine
def test_start_background_routes() -> None:
    with patch("core.task_engine.enabled", lambda: False), \
            patch("core.task_engine.hooks.start") as start:
        b = _beyin()
        out = b._dispatch_tool("start_background_task", {"task_prompt": "görev", "title": "Başlık"})
    check(b.tasks.submitted == ["görev"], f"flag off: legacy submit got the prompt: {b.tasks.submitted}")
    check("ID: T1" in out, f"flag off: legacy start returned T1: {out[:80]}")
    check(not start.called, f"flag off: hooks.start was not called: {start.call_args_list}")
    low = out.casefold().replace("i\u0307", "i")
    check("T1 [running]" in out and "güncel kayıt" in low and "ilerleme veya sonuç uydurma" in low,
          f"flag off: report the actual running record without inventing progress: {out}")
    check("uygulama/jarvis kapanırsa" in low and "kendiliğinden devam etmez" in low,
          f"flag off: legacy start states tasks cannot auto-resume after app/Jarvis closes: {out}")

    with patch("core.task_engine.enabled", lambda: True), \
            patch("core.task_engine.hooks.start",
                  return_value="Arka plan görevi başlatıldı -> ID: M1") as start:
        b2 = _beyin()
        out2 = b2._dispatch_tool("start_background_task", {"task_prompt": "görev", "title": "Başlık"})
    check(start.call_count == 1, f"flag on: hooks.start called exactly once: {start.call_count}")
    check(start.call_args == call("görev", None, title="Başlık", jarvis=b2, after="", oncelik=""),
          f"flag on: hooks.start arguments: {start.call_args}")
    check(b2.tasks.submitted == [], f"flag on: legacy tasks untouched: {b2.tasks.submitted}")
    check(out2 == "Arka plan görevi başlatıldı -> ID: M1", f"flag on: start result carries M1: {out2}")


def test_engine_start_long_prompt_intact() -> None:
    prompt = "Ayrıntılı uzun istek: " + ("mavi-tekne " * 60) + "SON-İŞARET"
    with patch("core.task_engine.enabled", lambda: True), \
            patch("core.task_engine.hooks.start",
                  return_value="Arka plan görevi başlatıldı -> ID: M7") as start:
        b = _beyin()
        out = b._dispatch_tool("start_background_task", {"task_prompt": prompt, "title": "Uzun"})
    check(len(prompt) > 500, f"test istemi 500 karakterden uzun: {len(prompt)}")
    check(start.call_count == 1, f"uzun istemde hooks.start bir kez çağrıldı: {start.call_count}")
    check(start.call_args == call(prompt, None, title="Uzun", jarvis=b, after="", oncelik=""),
          f"uzun istem eksiksiz iletildi: {start.call_args}")
    check(out == "Arka plan görevi başlatıldı -> ID: M7", f"uzun istem sonucu: {out}")


# ---------------------------------------------------------------- 1. legacy path: start -> wait returns at once
def test_legacy_start_then_wait() -> None:
    with _legacy():
        _test_legacy_start_then_wait()


def _test_legacy_start_then_wait() -> None:
    b = _beyin()
    with _Tur(b):
        out = b._dispatch_tool("start_background_task", {"task_prompt": "güneş panelleri araştır"})
        check("Arka plan görevi başlatıldı" in out, f"legacy start ran: {out[:80]}")
        check("bekleme" in out.casefold(), f"the start result says not to wait: {out}")
        res = b._dispatch_tool("wait", {"duration": 30})
    check(not b.computer.calls, f"wait after a start in the same turn never reaches MCP: {b.computer.calls}")
    check(res.startswith("BEKLENMEDİ"), f"honest immediate result: {res[:80]}")
    from core import tool_result

    check(tool_result.classify(res, "wait").status == "ok", "the skipped wait does not fail Eray's turn job")


# ---------------------------------------------------------------- 2. no job in the turn -> wait is a real wait
def test_plain_wait_runs() -> None:
    with _legacy():
        _test_plain_wait_runs()


def _test_plain_wait_runs() -> None:
    b = _beyin()
    with _Tur(b):
        b._dispatch_tool("wait", {"duration": 2})
    check(b.computer.calls == [("wait", {"duration": 2})], f"a UI wait with no job runs normally: {b.computer.calls}")


# ---------------------------------------------------------------- 3. the next turn is not affected
def test_next_turn_waits() -> None:
    with _legacy():
        _test_next_turn_waits()


def _test_next_turn_waits() -> None:
    b = _beyin(status="completed")
    with _Tur(b):
        b._dispatch_tool("start_background_task", {"task_prompt": "x"})
    with _Tur(b):
        b._dispatch_tool("wait", {"duration": 1})
    check(len(b.computer.calls) == 1, f"a later turn's wait (job not touched there) runs: {b.computer.calls}")


# ---------------------------------------------------------------- 4. status read with an open job -> no wait
def test_list_open_job_then_wait() -> None:
    with _legacy():
        _test_list_open_job_then_wait()


def _test_list_open_job_then_wait() -> None:
    b = _beyin(status="running")
    b.tasks.submitted.append("eski iş")   # started in an earlier turn, still running
    with _Tur(b):
        b._dispatch_tool("list_background_tasks", {})
        res = b._dispatch_tool("wait", {"duration": 20})
    check(not b.computer.calls and res.startswith("BEKLENMEDİ"),
          f"waiting on a listed open job in the chat turn does not sleep: {b.computer.calls}")
    b2 = _beyin(status="completed")
    b2.tasks.submitted.append("bitmiş iş")
    with _Tur(b2):
        b2._dispatch_tool("list_background_tasks", {})
        b2._dispatch_tool("wait", {"duration": 1})
    check(len(b2.computer.calls) == 1, "a list with only finished jobs does not block a real wait")


# ---------------------------------------------------------------- 5. not Eray's turn -> untouched
def test_background_thread_waits() -> None:
    with _legacy():
        _test_background_thread_waits()


def _test_background_thread_waits() -> None:
    b = _beyin()
    b._agent_task_id = "bg_x"
    b._dispatch_tool("start_background_task", {"task_prompt": "x"})
    b._dispatch_tool("wait", {"duration": 1})
    check(len(b.computer.calls) == 1, "outside Eray's turn (background agent) wait is a real wait")


# ---------------------------------------------------------------- 6. engine path: real mission, failed start
def test_engine_start_then_wait() -> None:
    gate = threading.Event()

    def script(rnd, _m):
        gate.wait(10)
        return S.done("bitti")

    w = S.Worker({"Yaz": script})
    with S.olgular(), W._here(), patch("core.task_engine.enabled", lambda: True):
        hooks, eng, _j = W._fresh([plan([step("Yaz", [exists("a.txt")])], [exists("a.txt")])], w)
        b = _beyin()
        with S.eray_turu("arka planda araştır"), _Tur(b):
            out = b._dispatch_tool("start_background_task", {"task_prompt": "güneş panelleri", "title": "güneş"})
            res = b._dispatch_tool("wait", {"duration": 30})
        check("başlatıldı" in out and "bekleme" in out.casefold(), f"engine start result says not to wait: {out}")
        check(not b.computer.calls and res.startswith("BEKLENMEDİ"), f"engine job: no in-turn wait: {res[:60]}")
        mid = out.split("ID: ")[1].split()[0]
        check(hooks.has_active(), "hooks.has_active sees the open mission")
        b3 = _beyin()
        with S.eray_turu("durum ne"), _Tur(b3):
            b3._dispatch_tool("list_background_tasks", {})
            b3._dispatch_tool("wait", {"duration": 5})
        check(not b3.computer.calls, "a status read showing the open engine mission blocks the wait")
        gate.set()
        hooks.kontrol(mid, "vazgec")
        hooks.reset_for_tests()
    with patch("core.task_engine.enabled", lambda: True), \
            patch("core.task_engine.hooks.start", lambda *a, **k: "YAPILMADI — görev motoru kapalı."):
        b2 = _beyin()
        with _Tur(b2):
            b2._dispatch_tool("start_background_task", {"task_prompt": "x"})
            b2._dispatch_tool("wait", {"duration": 1})
        check(len(b2.computer.calls) == 1, "a failed start does not turn the next wait off")
    with patch("core.task_engine.enabled", lambda: True), \
            patch("core.task_engine.hooks.start", lambda *a, **k: "Reddedildi: izin yok."):
        b4 = _beyin()
        with _Tur(b4):
            b4._dispatch_tool("start_background_task", {"task_prompt": "x"})
            b4._dispatch_tool("wait", {"duration": 1})
        check(len(b4.computer.calls) == 1, "fail-closed: an unknown refusal text does not count as a started job")


def test_gsec_defaults() -> None:
    from core import config

    check(config.SETTINGS["task_engine.enabled"].default is False, "G-SEC: task_engine.enabled stays off in code")
    check(config.SETTINGS["ozerklik.enabled"].default is False, "G-SEC: ozerklik.enabled stays off in code")


def main() -> int:
    tests = [test_gsec_defaults, test_start_background_routes, test_engine_start_long_prompt_intact,
             test_legacy_start_then_wait, test_plain_wait_runs,
             test_next_turn_waits, test_list_open_job_then_wait, test_background_thread_waits,
             test_engine_start_then_wait]
    for t in tests:
        t()
        print(f"ok   {t.__name__}")
    print(f"A10 BG NO WAIT TEST PASSED ({len(S.RESULTS)} checks)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
