"""C7 (health slice CL4): MCP connects in the background and background speech is rendered off the voice loop.

Bugs covered:
- On an MCP failure `tool_definitions` kept only the builtin tools: see_screen and the extra tools vanished.
- `Jarvis.__init__` blocked on the node MCP connect; a tool turn right after a background connect must still get the
  computer tools (bounded wait on `mcp_ready`), and the list changes exactly once (append-only, prefix kept).
- `_drain_bg_events` called the LLM (`summarize_for_speech` with an instruction) on the voice loop: the loop stopped
  listening for the whole render. With `async_render` the render runs on a worker and a later drain speaks it, with
  the floor and the watch-comment freshness re-checked at speak time.
"""
import os
import sys
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))
os.environ["JARVIS_ABSENCE_FILE"] = os.path.join(tempfile.mkdtemp(prefix="lucy_bg_render_"), "absence.json")

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def _fn(name):
    return {"type": "function", "function": {"name": name, "description": name, "parameters": {"type": "object"}}}


_OWN = ([_fn("read_file"), _fn("schedule_task")], _fn("see_screen"), [_fn("x_extra")])


def _names(defs):
    return [(d.get("function") or {}).get("name") for d in defs]


class _Computer:
    def __init__(self, tools=None, error=None, gate=None):
        self.tools, self.error, self.gate, self.closed = tools or [], error, gate, 0

    def connect(self):
        if self.gate is not None:
            self.gate.wait(5)
        if self.error:
            raise self.error
        return list(self.tools)

    def close(self):
        self.closed += 1


def _bare_jarvis(computer):
    from core import brain as B

    j = object.__new__(B.Jarvis)
    j._mcp_lock = threading.Lock()
    j.computer = computer
    return j


def mcp_failure_keeps_own_tools():
    from core import brain as B

    j = _bare_jarvis(_Computer(error=FileNotFoundError("MCP bulunamadı")))
    with patch.object(B, "kur_arac_tanimlari", return_value=_OWN):
        j._init_tools()
        check(j._await_mcp(timeout=2), "MCP failure settles mcp_ready")
    names = _names(j.tool_definitions)
    check(names == ["read_file", "schedule_task", "see_screen", "x_extra"],
          f"MCP failure keeps builtin + see_screen + extra (regression): {names}")
    check(j.mcp_tool_names == set() and j.available_tools == [], "no MCP tools after a failure")


def mcp_background_append_once():
    from core import brain as B

    gate = threading.Event()
    mcp = [{"name": "click", "description": "c", "inputSchema": {"type": "object"}},
           {"name": "screenshot", "description": "s"}]
    comp = _Computer(tools=mcp, gate=gate)
    j = _bare_jarvis(comp)
    with patch.object(B, "kur_arac_tanimlari", return_value=_OWN):
        t0 = time.monotonic()
        j._init_tools()
        check(time.monotonic() - t0 < 1.0, "boot does not wait on the MCP connect")
        before = j.tool_definitions
        check(_names(before) == ["read_file", "schedule_task", "see_screen", "x_extra"],
              "own tools are offered while MCP is connecting")
        check(j._await_mcp(timeout=0.05) is False, "bounded wait: a tool turn goes on with what it has")
        gate.set()
        check(j._await_mcp(timeout=3) is True, "mcp_ready is set once the connect lands")
    after = j.tool_definitions
    check(_names(after) == _names(before) + ["click"], f"MCP tools appended once after the frozen prefix: {_names(after)}")
    check(after[:len(before)] == before and _names(before) == ["read_file", "schedule_task", "see_screen", "x_extra"],
          "append-only: the earlier list (a reader's snapshot) is not mutated")
    check(j.mcp_tool_names == {"click", "screenshot"}, "executor knows the MCP tool names")
    check(comp.closed == 0, "a live connect is not closed")


def mcp_close_during_connect():
    from core import brain as B

    gate = threading.Event()
    comp = _Computer(tools=[{"name": "click"}], gate=gate)
    j = _bare_jarvis(comp)
    with patch.object(B, "kur_arac_tanimlari", return_value=_OWN):
        j._init_tools()
        j._closed = True   # Lucy closed while node was starting
        gate.set()
        check(j._await_mcp(timeout=3), "mcp_ready settles after a close")
    check(comp.closed == 1, "a connect that lands after close closes its own MCP process")
    check("click" not in _names(j.tool_definitions), "no MCP tools appended after close")


def tool_lane_waits_source():
    src = (ROOT / "core" / "brain.py").read_text(encoding="utf-8")
    i_wait, i_defs = src.find("self._await_mcp()"), src.find("tool_defs = self.tool_definitions")
    check(0 < i_wait < i_defs, "the tool lane waits on mcp_ready before it reads tool_definitions")
    agent = (ROOT / "core" / "brain_agent.py").read_text(encoding="utf-8")
    check(0 < agent.find("_await()") < agent.find("bg_tools = self.tool_definitions"),
          "a background job waits on mcp_ready before it reads tool_definitions")
    loop = (ROOT / "mind" / "dialog_loop.py").read_text(encoding="utf-8")
    check("_drain_bg_events(jarvis, speaker=speaker, listener=listener, async_render=True)" in loop,
          "the voice loop renders background speech off the loop")


class _Sched:
    def __init__(self):
        self.alerts, self.acked, self.released = [], [], []

    def pop_alerts(self):
        out, self.alerts = self.alerts, []
        return out

    def ack_alerts(self, ids):
        self.acked.extend(ids)

    def release_alerts(self, ids):
        self.released.extend(ids)


class _Tasks:
    def __init__(self):
        self.notes = []

    def pop_notifications(self):
        out, self.notes = self.notes, []
        return out

    def pop_approval(self):
        return None

    def cancel(self, tid):
        return True


class _Speaker:
    def __init__(self):
        self.said = []

    def is_speaking(self):
        return False

    def speak(self, text, block=False, interrupt=False):
        self.said.append(text)
        return True


class _Listener:
    def is_user_speaking(self):
        return False


def _setup():
    from core import presence
    from core.mind import urges
    from mind import bg_events as BG

    presence.reset_for_tests()
    presence.observe(0.0)
    urges.reset_for_tests()
    BG._READY.clear()
    BG._DEFERRED_SPEECH.clear()
    return BG


def async_render_does_not_stall():
    BG = _setup()
    gate, calls = threading.Event(), []

    def summarize(content, instruction=None, fallback=None):
        calls.append(threading.current_thread().name)
        gate.wait(5)
        return f"söz: {content}"

    j = SimpleNamespace(scheduler=_Sched(), tasks=_Tasks(), summarize_for_speech=summarize)
    j.scheduler.alerts = [{"id": 7, "message": "su iç", "late": False}]
    j.tasks.notes = [{"id": "T1", "title": "İndirme", "status": "completed", "result": "dosya indi", "error": ""}]
    sp, li = _Speaker(), _Listener()
    t0 = time.monotonic()
    BG._drain_bg_events(j, speaker=sp, listener=li, async_render=True)
    check(time.monotonic() - t0 < 1.0, "the voice loop does not wait on the LLM render")
    check(sp.said == [] and j.scheduler.acked == [] and j.scheduler.released == [],
          "nothing spoken yet; the reminder is neither acked nor released while it renders")
    gate.set()
    check(BG.wait_rendered(5), "the render worker finishes")
    check(calls and all(n == "bg-speech-render" for n in calls), f"rendered on the bg worker: {calls}")
    BG._drain_bg_events(j, speaker=sp, listener=li, async_render=True)
    check(sp.said == ["söz: su iç söz: dosya indi"], f"the next drain speaks the ready text in one utterance: {sp.said}")
    check(j.scheduler.acked == [7], f"the reminder is acked once spoken: {j.scheduler.acked}")


def floor_rechecked_at_speak_time():
    BG = _setup()
    from core.mind import urges

    j = SimpleNamespace(scheduler=_Sched(), tasks=_Tasks(),
                        summarize_for_speech=lambda c, instruction=None, fallback=None: f"söz: {c}")
    j.scheduler.alerts = [{"id": 9, "message": "toplantı", "late": False}]
    sp, li = _Speaker(), _Listener()
    BG._drain_bg_events(j, speaker=sp, listener=li, async_render=True)
    check(BG.wait_rendered(5), "rendered")
    token = urges.try_claim(urges.SOZ_KANALLARI[0])
    check(bool(token), "test setup: a spontaneous line claims the floor")
    BG._drain_bg_events(j, speaker=sp, listener=li, async_render=True)
    check(sp.said == [] and j.scheduler.acked == [], "a claimed floor holds the ready text (not spoken, not lost)")
    urges.release_claim(token, spoke=True)
    BG._drain_bg_events(j, speaker=sp, listener=li, async_render=True)
    check(sp.said == ["söz: toplantı"] and j.scheduler.acked == [9], f"spoken once the floor is free: {sp.said}")


def watch_comment_rechecked_at_speak_time():
    BG = _setup()
    from core import narration

    narration._STATE["stopped_at"] = 0.0
    gate, recorded = threading.Event(), []

    def summarize(content, instruction=None, fallback=None):
        gate.wait(5)
        return content

    j = SimpleNamespace(scheduler=_Sched(), tasks=_Tasks(), summarize_for_speech=summarize)
    j.tasks.notes = [{"id": "T9", "title": "Video yorumu", "status": "completed", "result": "Bu sahne çok iyi.",
                      "error": "", "created_at": time.time()}]
    sp, li = _Speaker(), _Listener()
    with patch("tools.video.record_comment", side_effect=recorded.append), patch.object(BG, "WATCH_NOTE_MAX_AGE_SEC", 0.2):
        BG._drain_bg_events(j, speaker=sp, listener=li, async_render=True)
        time.sleep(0.3)   # the screen moved on while the comment rendered
        gate.set()
        check(BG.wait_rendered(5), "rendered")
        BG._drain_bg_events(j, speaker=sp, listener=li, async_render=True)
    check(sp.said == [] and recorded == [], f"a comment gone stale while rendering is dropped, not recorded: {sp.said}")

    j.tasks.notes = [{"id": "T10", "title": "Video yorumu", "status": "completed", "result": "Şuna bak!",
                      "error": "", "created_at": time.time()}]
    with patch("tools.video.record_comment", side_effect=recorded.append):
        BG._drain_bg_events(j, speaker=sp, listener=li, async_render=True)
        check(BG.wait_rendered(5), "rendered")
        BG._drain_bg_events(j, speaker=sp, listener=li, async_render=True)
    check(sp.said == ["Şuna bak!"] and recorded == ["Şuna bak!"], f"a fresh comment is spoken and recorded: {sp.said}")


def sync_path_unchanged():
    BG = _setup()
    seen = []
    j = SimpleNamespace(scheduler=_Sched(), tasks=_Tasks(),
                        summarize_for_speech=lambda c, instruction=None, fallback=None: seen.append(c) or f"söz: {c}")
    j.scheduler.alerts = [{"id": 3, "message": "ilaç", "late": False}]
    sp, li = _Speaker(), _Listener()
    BG._drain_bg_events(j, speaker=sp, listener=li)
    check(sp.said == ["söz: ilaç"] and j.scheduler.acked == [3], f"default path renders and speaks in place: {sp.said}")

    def boom(c, instruction=None, fallback=None):
        raise RuntimeError("llm down")

    j2 = SimpleNamespace(scheduler=_Sched(), tasks=_Tasks(), summarize_for_speech=boom)
    j2.scheduler.alerts = [{"id": 4, "message": "su iç", "late": False}]
    sp2 = _Speaker()
    BG._drain_bg_events(j2, speaker=sp2, listener=li, async_render=True)
    check(BG.wait_rendered(5), "rendered")
    BG._drain_bg_events(j2, speaker=sp2, listener=li, async_render=True)
    check(sp2.said == ["Eray, hatırlatma zamanı: su iç"] and j2.scheduler.acked == [4],
          f"a render failure on the worker speaks the plain fallback, the reminder is not lost: {sp2.said}")


def main():
    mcp_failure_keeps_own_tools()
    mcp_background_append_once()
    mcp_close_during_connect()
    tool_lane_waits_source()
    async_render_does_not_stall()
    floor_rechecked_at_speak_time()
    watch_comment_rechecked_at_speak_time()
    sync_path_unchanged()
    print(f"BG RENDER TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
