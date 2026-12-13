"""Activity gaze (vision gap #5, no new clips): her eyes follow the work she is really doing.

When a screen tool runs, the window / monitor it works on becomes a gaze target in the one gaze authority
(`body/gaze.py`, slots `etkinlik_el` / `etkinlik_goz`), held while the tool runs and released on its end evidence. Nothing
is faked ("a command is not proof of success"): the target exists only between a tool's start and its finish event, and
only when the target could be resolved from the same facts the tool uses.

- **Sources (verified facts, no timers):** the chat tool loop's `agent_events` `tool_started` / `tool_finished`
  (`core/brain.py`), and the task engine's steps (`ARAC_CALISIYOR`, published by `step_runner._tek_karar_yurut` after the
  gate passed and the resources were held). `task_finished` (a turn ended / was cancelled) and a mission going inactive
  (`GOREV`) drop whatever that turn / mission still held. A finish with no start does nothing.
- **Hands** (`etkinlik_el`): a tool that acts on a window or a point looks at that window (named `window`/`pid`, else the
  window under `x,y`, else the front one). **Looks** (`etkinlik_goz`): a screen look / page read looks at the monitor
  it shows or the window it reads. A tool that cannot be resolved to a rect (browser tools: no window handle yet, file
  or web tools) sets nothing.
- **Priority** is the one table in `body/gaze.py` (`PRIORITY`): reflex (brief) > her own look choice (`izle`, `look_at`,
  the dev probe) > this automatic activity gaze > idle. The automatic gaze never outranks a look she chose. Idle = no slot =
  the frontend follows the cursor, which is how she already "looks toward Eray" while he talks; this module adds nothing
  for that and nothing for "thinking" (no scripted look-away).
- **Engineering only:** `MAX_HOLD_S` is the slot's safety ttl if an end event never comes; no counters or quotas. The
  setting `beden.etkinlik_bakisi` (core/config.py; env override) switches the whole thing off live.
"""
from __future__ import annotations

import itertools
import json
import re
import threading
import time

from core.jarvis_log import swallowed as _swallowed
from core.nervous_system import event_bus as _bus

WHY_HAND = "etkinlik_el"
WHY_LOOK = "etkinlik_goz"
MAX_HOLD_S = 300.0          # safety net only: a call whose end never came is dropped / its slot expires
POINT_BOX = 80              # px: the box around a click point that lands on no window
SETTING = "beden.etkinlik_bakisi"

# Tool names are structure (the registry's names), not Eray's words: which tools act with their hands on a window / a
# point, and which only look. Anything else (files, web, memory, ...) has no place on the screen: no target.
HAND_TOOLS = frozenset({"screen_click", "click_ui_element", "type_into_ui_element", "smooth_drag", "press_keys",
                        "type_text", "mouse", "input_sequence", "window_control"})
LOOK_TOOLS = frozenset({"see_screen", "see", "screenshot", "read_text", "inspect_ui_tree", "get_active_context",
                        "get_context_snapshot"})
_MONITOR_LOOKS = frozenset({"see_screen", "see", "screenshot", "read_text"})   # these show a whole monitor
_ARG_KEYS = ("window", "pid", "x", "y", "monitor")

_LOCK = threading.RLock()
_ids = itertools.count(1)
_calls: dict[int, dict] = {}        # live calls (resolved or not): id -> {src, key, task, mid, kid, tur, rect, why, t}
_held: dict[str, tuple | None] = {WHY_HAND: None, WHY_LOOK: None}   # the rect each slot was last set to
_probes = None                      # tests inject fakes; None = the real Win32 / vision probes


def enabled() -> bool:
    try:
        from core import config

        return bool(config.get(SETTING))
    except (ImportError, KeyError):
        return True


def _log(msg: str) -> None:
    try:
        from core.system_log import system_log

        system_log("info", "gaze", msg, echo_console=False)
    except (ImportError, OSError, ValueError, TypeError):
        _swallowed()


# ----------------------------------------------------------------------------- probes (what is where)
class Probes:
    """Read-only Win32 / vision facts; physical px rects (l, t, r, b), None when unknown. Lucy's own windows never count."""

    @staticmethod
    def _own() -> set:
        try:
            from body import pet_windows

            return {int(h) for h in (pet_windows.get_own_hwnds() or ())}
        except (ImportError, AttributeError, OSError, ValueError, TypeError):
            _swallowed()
            return set()

    def foreground_rect(self):
        from tools import vision

        return vision._foreground_rect()

    def window_rect(self, spec=None, pid=None):
        from tools import hands

        res = hands.resolve_window(spec if spec not in (None, "") else None, pid if spec in (None, "") else None)
        win = res.win
        if win is None or int(win.hwnd) in self._own():
            return None
        return tuple(win.rect)

    def window_at(self, x, y):
        from tools import hands

        h = hands.BACKEND.window_at(int(x), int(y))
        win = hands.win_of(h) if h else None
        if win is None or int(win.hwnd) in self._own():
            return None
        return tuple(win.rect)

    def monitor_rect(self, index=0):
        from tools import vision

        mons = vision.get_monitors()
        idx = int(index or 0) or vision.default_monitor(mons)
        for m in mons:
            if m["index"] == idx:
                return (m["left"], m["top"], m["right"], m["bottom"])
        return None


def set_probes(p) -> None:
    global _probes
    _probes = p


def _pr():
    return _probes if _probes is not None else Probes()


def _num(v):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None


def arguments_of(raw) -> dict:
    """The target fields of a tool call's arguments (a dict, or the JSON text of `agent_events` that may be cut at 140
    characters: then the whole fields that are still readable). Format work on our own call JSON, never on Eray's words."""
    if isinstance(raw, dict):
        return {k: raw[k] for k in _ARG_KEYS if k in raw}
    text = str(raw or "")
    try:
        d = json.loads(text)
        if isinstance(d, dict):
            return {k: d[k] for k in _ARG_KEYS if k in d}
    except ValueError:
        pass
    out: dict = {}
    for k in ("pid", "x", "y", "monitor"):
        m = re.search(r'"%s"\s*:\s*(-?\d+)' % k, text)
        if m:
            out[k] = int(m.group(1))
    m = re.search(r'"window"\s*:\s*"((?:[^"\\]|\\.)*)"', text)
    if m:
        out["window"] = m.group(1)
    return out


def resolve(name: str, args: dict, probes=None):
    """(tur, rect) for a screen tool, None when the tool has no place on the screen or its target is not known.
    tur: "el" (hands) | "goz" (look). A hand with no named window and no point works on the front window."""
    pr = probes if probes is not None else _pr()
    name = str(name or "")
    try:
        if name in HAND_TOOLS:
            tur, pid = "el", args.get("pid")
            if args.get("window") not in (None, "") or pid not in (None, ""):
                rect = pr.window_rect(args.get("window"), pid)
            elif _num(args.get("x")) is not None and _num(args.get("y")) is not None:
                x, y = _num(args["x"]), _num(args["y"])
                rect = pr.window_at(x, y) or (x - POINT_BOX // 2, y - POINT_BOX // 2, x + POINT_BOX // 2,
                                              y + POINT_BOX // 2)
            else:
                rect = pr.foreground_rect()
        elif name in LOOK_TOOLS:
            tur = "goz"
            if name in _MONITOR_LOOKS:
                rect = pr.monitor_rect(args.get("monitor"))
            elif args.get("window") not in (None, "") or args.get("pid") not in (None, ""):
                rect = pr.window_rect(args.get("window"), args.get("pid"))
            else:
                rect = pr.foreground_rect()
        else:
            return None
    except (ImportError, OSError, ValueError, TypeError, AttributeError, KeyError, RuntimeError):
        _swallowed()
        return None
    if not rect or len(rect) != 4 or rect[2] <= rect[0] or rect[3] <= rect[1]:
        return None
    return tur, tuple(int(v) for v in rect)


# ----------------------------------------------------------------------------- the held target
def _apply() -> None:
    """Make each slot match the live calls: the newest resolved call of its kind, or nothing (cleared at once)."""
    from body import gaze

    now = time.monotonic()
    with _LOCK:
        for cid in [c for c, v in _calls.items() if now - v["t"] > MAX_HOLD_S]:   # safety net: the end never came
            del _calls[cid]
        on = enabled()
        for tur, why in (("el", WHY_HAND), ("goz", WHY_LOOK)):
            live = [v for v in _calls.values() if v["tur"] == tur and v["rect"] is not None] if on else []
            if not live:
                if _held[why] is not None or why in gaze.snapshot().get("slots", ()):
                    gaze.clear_gaze_target(why)
                _held[why] = None
                continue
            rect = max(live, key=lambda v: v["n"])["rect"]
            if _held[why] != rect:
                gaze.set_gaze_target(why, rect_phys=rect, ttl=MAX_HOLD_S)
                _held[why] = rect


def _start(src: str, task: str, name: str, raw_args, mid: str = "", kid: str = "") -> None:
    if not enabled():
        return
    if name not in HAND_TOOLS and name not in LOOK_TOOLS:
        return
    tur_rect = resolve(name, arguments_of(raw_args))
    tur = "el" if name in HAND_TOOLS else "goz"
    with _LOCK:
        n = next(_ids)
        _calls[n] = {"src": src, "key": (task, name), "task": task, "mid": mid, "kid": kid, "tur": tur,
                     "rect": tur_rect[1] if tur_rect else None, "t": time.monotonic(), "n": n}
    _apply()


def _drop(match) -> bool:
    with _LOCK:
        gone = [c for c, v in _calls.items() if match(v)]
        for c in gone:
            del _calls[c]
    if gone:
        _apply()
    return bool(gone)


def _finish_chat(task: str, name: str) -> None:
    with _LOCK:
        olds = sorted((c for c, v in _calls.items() if v["src"] == "sohbet" and v["key"] == (task, name)))
        if olds:
            del _calls[olds[0]]       # oldest first, like the live hands view does
    if olds:
        _apply()


# ----------------------------------------------------------------------------- subscribers
def on_agent_event(ev: dict) -> None:
    """`core/agent_events` subscriber. Background-agent events (`background`) are not her screen work."""
    try:
        if ev.get("background"):
            return
        kind, task, name = ev.get("kind"), str(ev.get("task_id") or ""), str(ev.get("name") or "")
        if kind == "tool_started":
            _start("sohbet", task, name, ev.get("args"))
        elif kind == "tool_finished":
            _finish_chat(task, name)
        elif kind == "task_finished" and task:
            _drop(lambda v: v["src"] == "sohbet" and v["task"] == task)
    except (ImportError, OSError, ValueError, TypeError, AttributeError, KeyError):
        _swallowed()


def on_arac(**p) -> None:
    """`ARAC_CALISIYOR` (task engine step): basladi -> the target, bitti -> released (also after an exception)."""
    try:
        kid = str(p.get("kimlik") or "")
        if p.get("durum") == "basladi":
            _start("gorev", kid, str(p.get("arac") or ""), p.get("hedef") or {}, mid=str(p.get("gorev") or ""), kid=kid)
        elif p.get("durum") == "bitti" and kid:
            _drop(lambda v: v["src"] == "gorev" and v["kid"] == kid)
    except (ImportError, OSError, ValueError, TypeError, AttributeError, KeyError):
        _swallowed()


def on_gorev(**p) -> None:
    """A mission that is no longer running (done, failed, given up, cut) holds nothing."""
    try:
        mid = str(p.get("mid") or "")
        if not mid:
            return
        from core.task_engine import mission

        if str(p.get("durum") or "") in mission.INACTIVE:
            _drop(lambda v: v["src"] == "gorev" and v["mid"] == mid)
    except (ImportError, OSError, ValueError, TypeError, AttributeError, KeyError):
        _swallowed()


def snapshot() -> dict:
    with _LOCK:
        return {"calls": [{k: v[k] for k in ("src", "key", "tur", "rect")} for v in _calls.values()],
                "held": dict(_held)}


def reset_for_tests() -> None:
    global _probes
    with _LOCK:
        _calls.clear()
        _held.update({WHY_HAND: None, WHY_LOOK: None})
    _probes = None
    try:
        from body import gaze

        gaze.clear_gaze_target(WHY_HAND)
        gaze.clear_gaze_target(WHY_LOOK)
    except ImportError:
        _swallowed()


def _bind() -> None:
    try:
        from core import agent_events, modules

        modules.register(modules.Manifest(
            name="activity_gaze",
            summary="her eyes follow the screen work she is really doing (window / monitor of the running tool)",
            reads=("agent_events", "task_engine", "windows", "monitors"), writes=("gaze",),
            subscribes=(_bus.ARAC_CALISIYOR, _bus.GOREV), publishes=(),
            flag="",   # the one switch is the setting `beden.etkinlik_bakisi` (core/config.py)
        ))
        agent_events.subscribe(on_agent_event)
        _bus.subscribe(_bus.ARAC_CALISIYOR, on_arac, module="activity_gaze")
        _bus.subscribe(_bus.GOREV, on_gorev, module="activity_gaze")
    except (ImportError, AttributeError, ValueError):
        _swallowed()


_bind()
