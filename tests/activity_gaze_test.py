"""Activity gaze (body/activity_gaze): her eyes follow the screen work she is really doing, through the one gaze authority
(body/gaze.py). Fake probes (no Win32), fake clock-free: the target exists only between a tool's real start and its end
evidence, resolves from the same facts the tool uses, never outranks her own look choice, and never leaks."""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))   # agent_events writes a jsonl

from body import activity_gaze as AG  # noqa: E402
from body import gaze  # noqa: E402
from core import agent_events, config  # noqa: E402
from core.nervous_system import event_bus as bus  # noqa: E402

PASS = 0
NOTEPAD = (100, 100, 700, 500)
FRONT = (0, 0, 800, 600)
MONITOR = (0, 0, 1920, 1080)
UNDER_POINT = (300, 300, 900, 700)


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


class FakeProbes:
    """Read-only facts the tool would use: windows by name / pid, the window under a point, the front window, monitors."""

    def foreground_rect(self):
        return FRONT

    def window_rect(self, spec=None, pid=None):
        if spec == "Notepad" or pid == 42:
            return NOTEPAD
        return None   # a window that does not exist

    def window_at(self, x, y):
        return UNDER_POINT if (x, y) == (400, 400) else None

    def monitor_rect(self, index=0):
        return MONITOR if int(index or 0) in (0, 1) else None


STATE = {"on": True}


def fresh():
    gaze._reset_for_tests()
    AG.reset_for_tests()
    AG.set_probes(FakeProbes())
    STATE["on"] = True


def start(name, args, task="t1"):
    import json

    agent_events.emit("tool_started", task_id=task, name=name, args=json.dumps(args))


def finish(name, task="t1"):
    agent_events.emit("tool_finished", task_id=task, name=name, ok=True)


def now():
    a = gaze.active()
    return (a["why"], a["rect_phys"]) if a else None


def tool_start_end():
    fresh()
    check(now() is None, "nothing before any tool")
    start("screen_click", {"window": "Notepad", "x": 1, "y": 2})
    check(now() == (AG.WHY_HAND, NOTEPAD), f"a hand on a named window looks at that window: {now()}")
    finish("screen_click")
    check(now() is None, "the end evidence releases the target (cursor follow comes back)")
    start("type_text", {"x": 400, "y": 400})
    check(now() == (AG.WHY_HAND, UNDER_POINT), f"a point looks at the window under it: {now()}")
    finish("type_text")
    start("type_text", {"x": 9, "y": 9})
    r = now()
    check(r and r[0] == AG.WHY_HAND and r[1][0] < 9 < r[1][2], f"a point on no window: a small box around it: {r}")
    finish("type_text")
    start("press_keys", {})
    check(now() == (AG.WHY_HAND, FRONT), "a hand with no window / point works on the front window")
    finish("press_keys")
    start("click_ui_element", {"pid": 42})
    check(now() == (AG.WHY_HAND, NOTEPAD), "a pid resolves the window too")
    finish("click_ui_element")
    start("see_screen", {"monitor": 1})
    check(now() == (AG.WHY_LOOK, MONITOR), f"a screen look looks at the monitor it shows: {now()}")
    finish("see_screen")
    start("inspect_ui_tree", {"window": "Notepad"})
    check(now() == (AG.WHY_LOOK, NOTEPAD), "a window read looks at that window")
    finish("inspect_ui_tree")
    check(now() is None, "all released")


def why_and_rect_slots():
    fresh()
    start("screen_click", {"window": "Notepad"})
    s = gaze.snapshot()
    check(s["slots"] == [AG.WHY_HAND] and s["active"]["rect_phys"] == NOTEPAD, f"hand slot: {s}")
    start("see_screen", {"monitor": 1}, task="t2")
    check(gaze.snapshot()["slots"] == sorted([AG.WHY_HAND, AG.WHY_LOOK]), "hand and look are two slots")
    check(now()[0] == AG.WHY_LOOK, "the newest of the two is the active target")
    finish("see_screen", task="t2")
    check(now() == (AG.WHY_HAND, NOTEPAD), "the look ends: the hand's target is back")
    finish("screen_click")
    check(now() is None, "both ended")


def cancel_clears():
    fresh()
    start("screen_click", {"window": "Notepad"}, task="turn9")
    start("see_screen", {"monitor": 1}, task="turn9")
    check(now() is not None, "running")
    agent_events.emit("task_finished", task_id="turn9")   # the turn ended / was cancelled with no tool_finished
    check(now() is None and not AG.snapshot()["calls"], "a cancelled turn drops what it still held")
    # another turn's call stays
    start("screen_click", {"window": "Notepad"}, task="a")
    start("screen_click", {"window": "Notepad"}, task="b")
    agent_events.emit("task_finished", task_id="a")
    check(now() == (AG.WHY_HAND, NOTEPAD), "only that turn's calls are dropped")
    agent_events.emit("task_finished", task_id="b")
    check(now() is None, "then the rest")


def never_outranks_her_own_look():
    fresh()
    gaze.set_gaze_target("izle", rect_phys=(5, 5, 50, 50))
    start("screen_click", {"window": "Notepad"})
    check(now() == ("izle", (5, 5, 50, 50)), f"her own look (older) stays above the automatic gaze: {now()}")
    gaze.clear_gaze_target("izle")
    check(now() == (AG.WHY_HAND, NOTEPAD), "her own look ends: the activity gaze shows")
    gaze.set_gaze_target("izle", rect_phys=(5, 5, 50, 50))
    check(now()[0] == "izle", "her look set after the activity started also wins")
    gaze.set_gaze_target("look_at", point_logical=(1, 1))
    check(now()[0] == "look_at", "among her own looks the most recent wins")
    gaze.clear_gaze_target("izle")
    gaze.clear_gaze_target("look_at")
    gaze.set_gaze_target("dev", point_logical=(1, 1), ttl=30)
    check(now()[0] == "dev", "the dev probe is a deliberate look: it also stays above")
    gaze.clear_gaze_target("dev")
    # a reflex is briefly on top of everything
    gaze.set_gaze_target("refleks", rect_phys=(7, 7, 20, 20), ttl=1.0)
    check(now()[0] == "refleks", "a reflex glance is on top")
    gaze.clear_gaze_target("refleks")
    finish("screen_click")
    check(now() is None, "released")


def no_start_no_target():
    fresh()
    finish("screen_click")
    check(now() is None and not AG.snapshot()["calls"], "a finish with no start does nothing")
    agent_events.emit("tool_finished", task_id="", name="see_screen")
    check(now() is None, "...also with an empty task id")
    # a finish of ANOTHER tool does not release this one
    start("screen_click", {"window": "Notepad"})
    finish("see_screen")
    check(now() == (AG.WHY_HAND, NOTEPAD), "a different tool's end does not release it")
    finish("screen_click")
    check(now() is None, "its own end does")
    # a start that is not a screen tool, an unresolvable one, a background agent
    start("web_search", {"x": 1, "y": 2})
    start("read_file", {"window": "Notepad"})
    check(now() is None, "tools with no place on the screen set nothing")
    start("screen_click", {"window": "yok_boyle_pencere"})
    check(now() is None and len(AG.snapshot()["calls"]) == 1, "an unresolvable target sets nothing (the call is still tracked)")
    finish("screen_click")
    check(not AG.snapshot()["calls"], "...and its end clears the record")
    agent_events.emit("tool_started", task_id="bg", name="screen_click", args='{"window": "Notepad"}', background=True)
    check(now() is None, "a background agent's tool is not her screen work")


def cut_args():
    """`agent_events` keeps the args cut at 140 characters: the whole fields that are still readable are used."""
    fresh()
    agent_events.emit("tool_started", task_id="t", name="screen_click",
                      args='{"window": "Notepad", "text": "' + "x" * 200)   # broken JSON
    check(now() == (AG.WHY_HAND, NOTEPAD), f"readable fields of a cut call still resolve: {now()}")
    finish("screen_click", task="t")
    check(now() is None, "released")
    check(AG.arguments_of({"window": "W", "evil": 1, "x": 3}) == {"window": "W", "x": 3}, "only target fields are read")


def flag_off():
    fresh()
    STATE["on"] = False
    with patch.object(AG, "enabled", lambda: STATE["on"]):
        start("screen_click", {"window": "Notepad"})
        check(now() is None and not AG.snapshot()["calls"], "flag off: no target and nothing tracked")
        bus.publish(bus.ARAC_CALISIYOR, v=1, durum="basladi", kimlik="k1", arac="screen_click",
                    hedef={"window": "Notepad"}, gorev="m1")
        check(now() is None, "flag off: the task engine's start does nothing either")
        # switched off while a target is held: the next event clears it (live switch)
        STATE["on"] = True
        start("screen_click", {"window": "Notepad"})
        check(now() is not None, "flag on: target")
        STATE["on"] = False
        finish("screen_click")
        check(now() is None, "switched off live: nothing stays held")
    check(config.SETTINGS[AG.SETTING].default is True, "the setting `beden.etkinlik_bakisi` is ON by default")


def task_engine_path():
    fresh()
    check(AG.on_arac in [s.handler for s in bus._S.subs.get(bus.ARAC_CALISIYOR, [])], "bound to ARAC_CALISIYOR")
    bus.publish(bus.ARAC_CALISIYOR, v=1, durum="basladi", kimlik="k1", arac="screen_click",
                hedef={"window": "Notepad"}, gorev="m1")
    check(now() == (AG.WHY_HAND, NOTEPAD), f"a task-engine step start sets the target: {now()}")
    bus.publish(bus.ARAC_CALISIYOR, v=1, durum="bitti", kimlik="k1", arac="screen_click", hedef={}, gorev="m1")
    check(now() is None, "its end releases it")
    # a step that raised: the runner publishes `bitti` from a finally (source check) -> nothing leaks
    src = (ROOT / "core" / "task_engine" / "step_runner.py").read_text(encoding="utf-8")
    i = src.index('_arac_yayin("basladi"')
    j = src.index('_arac_yayin("bitti"')
    check(i < j and "finally:" in src[i:j], "step_runner publishes `bitti` from a finally (also on an exception)")
    # a bitti with a kimlik nobody started does nothing
    bus.publish(bus.ARAC_CALISIYOR, v=1, durum="bitti", kimlik="zzz", arac="screen_click", hedef={}, gorev="m1")
    check(now() is None, "an end with no start does nothing")
    # mission ends while a step's end never came
    bus.publish(bus.ARAC_CALISIYOR, v=1, durum="basladi", kimlik="k2", arac="see_screen",
                hedef={"monitor": 1}, gorev="m7")
    check(now() == (AG.WHY_LOOK, MONITOR), "a look from a step")
    bus.publish(bus.GOREV, mid="m7", durum="yürütülüyor")
    check(now() is not None, "a running mission keeps it")
    bus.publish(bus.GOREV, mid="m7", durum="yarıda_kaldı")
    check(now() is None, "a mission that stopped holds nothing")
    bus.publish(bus.GOREV, mid="", durum="tamamlandı")
    check(now() is None, "a mission event with no id is ignored")


def no_leak_after_tool_exception():
    """The chat loop's `finally` calls `_record_tool_finish` (core/brain.py), whose extracted body emits `tool_finished`
    (core/brain_exec.py), so a tool that raises still releases; and the
    safety net drops a call whose end never came."""
    fresh()
    src = (ROOT / "core" / "brain.py").read_text(encoding="utf-8")
    i = src.index("def _run_one_tc(")
    j = src.index("finally:", i)
    k = src.index("return tc.id", j)
    check("self._record_tool_finish(" in src[j:k], "_run_one_tc calls `_record_tool_finish` from a finally")
    ex_src = (ROOT / "core" / "brain_exec.py").read_text(encoding="utf-8")
    a = ex_src.index("class ToolExecutorMixin:")
    b = ex_src.index("def _record_tool_finish(", a)
    c = ex_src.index("\n    def ", b + 1)
    body = ex_src[b:c]
    check('agent_events.emit("tool_finished"' in body and "task_id=tid" in body,
          "ToolExecutorMixin._record_tool_finish emits `tool_finished` for the task")
    # the call that never ends: the safety net (MAX_HOLD_S) removes it and clears the slot
    start("screen_click", {"window": "Notepad"})
    with AG._LOCK:
        for v in AG._calls.values():
            v["t"] -= AG.MAX_HOLD_S + 1
    start("see_screen", {"monitor": 1}, task="other")   # any later event re-applies
    check(AG.snapshot()["held"][AG.WHY_HAND] is None and gaze.snapshot()["slots"] == [AG.WHY_LOOK],
          f"a call whose end never came does not hold her eyes forever: {gaze.snapshot()} {AG.snapshot()}")
    finish("see_screen", task="other")
    check(now() is None, "released")
    # and the slot itself has a ttl: a dead process cannot leave her staring
    fresh()
    start("screen_click", {"window": "Notepad"})
    with gaze._lock:
        slot = gaze._slots[AG.WHY_HAND]
    check(slot["exp"] is not None, "the gaze slot carries the safety ttl")


def parallel_same_kind():
    fresh()
    start("screen_click", {"window": "Notepad"}, task="a")
    start("screen_click", {"x": 400, "y": 400}, task="b")
    check(now() == (AG.WHY_HAND, UNDER_POINT), "two hands: the newest call's target")
    finish("screen_click", task="b")
    check(now() == (AG.WHY_HAND, NOTEPAD), "the newer ends: the older one's target is back")
    finish("screen_click", task="a")
    check(now() is None, "all ended")


def module_registered():
    from core import modules

    check("body.activity_gaze" in modules.BUILTIN, "listed in core/modules.BUILTIN")
    src = (ROOT / "body" / "activity_gaze.py").read_text(encoding="utf-8")
    check("dev probe > reflex" not in src, "the docstring states the real priority order")


def main():
    tool_start_end()
    why_and_rect_slots()
    cancel_clears()
    never_outranks_her_own_look()
    no_start_no_target()
    cut_args()
    flag_off()
    task_engine_path()
    no_leak_after_tool_exception()
    parallel_same_kind()
    module_registered()
    AG.reset_for_tests()
    gaze._reset_for_tests()
    print(f"ACTIVITY GAZE TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
