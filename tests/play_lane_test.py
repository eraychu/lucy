"""The play lane (PLAY_NO_JUDGE_DESIGN, Eray 2026-12-13: "Oyunda tuş başına kırmızı çizgi oylaması ... bunuda kaldır ... gecikme
olmamalı oyun oynarken zaten kendi aklı yeter"): inside a play session the four input hands aimed at EXACTLY the session's
window skip the per-call red-line judge (`core/brain_exec._oyun_seridi`), and the input pin (`tools/input_hands.pinned`)
holds every DOWN event to that window. Checked:
- the judge is skipped only through the keyword-only `oyun_penceresi` (never from model arguments, never for another hwnd, a
  missing `window`, a non-input tool, or a normal turn); the one call site that passes it is `core/play/session.real_deps`;
- in the lane `red_line` is not called, the dispatch gets the arguments without `_gerekce`, the pin is set inside and cleared
  after (also after an exception); K17, the kill switch, ESC and the repeat guard still refuse first;
- the pin: foreground not the session window, a click point on another window, Win, Alt+Tab / Alt+Esc (also with Alt held
  by an earlier `down`), Ctrl+Esc / Ctrl+Shift+Esc stop the call before the first down; releases pass; a foreground that
  changes mid-hold stops it; without a pin nothing is read and the Win key goes as before;
- a real call through the registry in the lane stops at the pin, the same call outside the lane is judged and goes.

Fakes only: the input backend, the hands layer's window facts, the clock. No key or mouse event reaches the desktop.
"""
from __future__ import annotations

import ast
import inspect
import os
import sys
import tempfile
import threading
from collections import deque
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
for _p in (str(ROOT), str(ROOT / "tests")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

_TMP = tempfile.mkdtemp(prefix="play_lane_test_")
os.environ["JARVIS_LOG_DIR"] = os.environ.get("JARVIS_LOG_DIR") or str(Path(_TMP) / "logs")
os.environ["JARVIS_TOOL_EFFECTS_FILE"] = str(Path(_TMP) / "tool_effects.json")
os.environ["JARVIS_MOVED_PATHS_FILE"] = str(Path(_TMP) / "moved_paths.json")
os.environ["JARVIS_DB_PATH"] = str(Path(_TMP) / "t.db")
for _k in [k for k in os.environ if "_API_KEY" in k or k.startswith("AWS_")]:   # numbered Deploy keys, AWS too
    os.environ.pop(_k, None)
os.environ.pop("JARVIS_KIRMIZI_CIZGI_V1", None)

import input_hands_test as iht  # noqa: E402  (its fakes: Env swaps the input backend / clock / sense; Fake records events)
from core import brain_exec as be  # noqa: E402
from core.play import session as ps  # noqa: E402
from core.redline import Karar  # noqa: E402
from core.turn import provenance as P  # noqa: E402
from tools import hands  # noqa: E402
from tools import input_hands as ih  # noqa: E402

GAME = 0x1234
OTHER = 0x9999
SERBEST = Karar(cizgi=None, eylem="serbest", ne="iş", neden="test")


# ------------------------------------------------------------------------------------------------ brain side
def _ex(dispatch=True):
    class Ex(be.ToolExecutorMixin):
        mcp_tool_names: set = set()

        def __init__(self):
            self._tool_guard_lock = threading.Lock()
            self._recent_tool_sigs = deque(maxlen=50)
            self._agent_task_id = "t-play-lane"
            self.dispatched: list = []

        def _dispatch_legacy(self, name, arguments, question=""):
            return f"ESKI: {name}"

    ex = Ex()
    if dispatch:
        def fake(name, arguments, question=""):
            ex.dispatched.append((name, dict(arguments), ih._PIN.get()))
            return "TAMAM"

        ex._dispatch_tool = fake
    return ex


class Judge:
    """`core.redline.red_line` spy."""

    def __init__(self):
        self.calls: list = []

    def __call__(self, tool, args, yetki, ctx=None):
        self.calls.append((tool, dict(args)))
        return SERBEST


def _run(ex, name, args, judge, **kw):
    P.begin_turn(P.eray("dene"))
    with patch("core.redline.red_line", judge), patch.object(be, "STATE_CHANGING_TOOLS", frozenset()):
        return ex._execute_tool(name, args, question="q", on_approval=lambda *_: False, **kw)


def test_normal_turn_is_judged():
    ex, j = _ex(), Judge()
    out = _run(ex, "press_keys", {"keys": "w", "window": "0x1234"}, j)
    assert "TAMAM" in out and len(j.calls) == 1 and ex.dispatched == [("press_keys", {"keys": "w", "window": "0x1234"}, 0)]
    assert ih._PIN.get() == 0


def test_model_arguments_cannot_request_the_skip():
    ex, j = _ex(), Judge()
    args = {"keys": "w", "window": "0x1234", "oyun_penceresi": GAME, "_oyun": GAME, "pin": GAME, "_gerekce": "oyun",
            "kwargs": {"oyun_penceresi": GAME}}
    _run(ex, "press_keys", args, j)
    assert len(j.calls) == 1 and ex.dispatched[0][2] == 0
    for fn in (be.ToolExecutorMixin._execute_tool, be.ToolExecutorMixin._execute_tool_inner,
               be.ToolExecutorMixin._execute_tool_gated, be.ToolExecutorMixin._redline_execute):
        prm = inspect.signature(fn).parameters["oyun_penceresi"]
        assert prm.kind is inspect.Parameter.KEYWORD_ONLY and prm.default == 0, fn.__name__
    assert not any(p.kind is inspect.Parameter.VAR_KEYWORD for p in inspect.signature(be.ToolExecutorMixin._execute_tool).parameters.values())


def test_exactly_one_call_site_passes_the_keyword_and_no_double_star_reaches_the_executor():
    names = {"_execute_tool", "_execute_tool_inner", "_execute_tool_gated", "_redline_execute"}
    named: list = []
    starred: list = []
    roots = [ROOT / d for d in ("core", "tools", "mind", "body", "soul", "memory", "perception", "agents", "skills")]
    files = [f for r in roots if r.is_dir() for f in r.rglob("*.py")] + [ROOT / "main.py", ROOT / "run_jarvis3d.py"]
    for f in files:
        if not f.is_file():
            continue
        try:
            tree = ast.parse(f.read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError, OSError):
            continue
        rel = f.relative_to(ROOT).as_posix()
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            for kw in node.keywords:
                if kw.arg == "oyun_penceresi":
                    named.append((rel, ast.unparse(kw.value)))
                if kw.arg is None and getattr(node.func, "attr", getattr(node.func, "id", "")) in names:
                    starred.append(rel)
    outside = [x for x in named if x[0] != "core/brain_exec.py"]
    assert outside == [("core/play/session.py", "lane")], outside
    assert all(v == "oyun_penceresi" for f, v in named if f == "core/brain_exec.py"), named      # pass-through only
    assert not starred, starred


def test_other_window_missing_window_or_non_input_tool_is_judged():
    for args in ({"keys": "w", "window": "0x9999"}, {"keys": "w"}, {"keys": "w", "window": ""}, {"keys": "w", "window": 4660},
                 {"keys": "w", "window": "Oyun"}):
        ex, j = _ex(), Judge()
        _run(ex, "press_keys", args, j, oyun_penceresi=GAME)
        assert len(j.calls) == 1 and ex.dispatched[0][2] == 0, args
    ex, j = _ex(), Judge()
    _run(ex, "read_file", {"path": "a.txt", "window": "0x1234"}, j, oyun_penceresi=GAME)
    assert len(j.calls) == 1 and ex.dispatched[0][2] == 0
    for bad in (0, -1, None, "x"):
        assert be._oyun_seridi("press_keys", {"window": "0x1234"}, bad) == 0
    assert be._oyun_seridi("press_keys", {"window": " 0X1234 "}, GAME) == GAME          # the session writes 0x{hwnd:X}
    assert be._oyun_seridi("press_keys", {"window": "0x1234"}, GAME + 1) == 0
    assert be._oyun_seridi("play_session", {"window": "0x1234"}, GAME) == 0
    assert be._oyun_seridi("press_keys", None, GAME) == 0


def test_lane_skips_the_judge_pins_the_dispatch_and_strips_the_intent_line():
    for name in ("press_keys", "type_text", "mouse", "input_sequence"):
        ex, j = _ex(), Judge()
        out = _run(ex, name, {"window": "0x1234", "_gerekce": "sağa"}, j, oyun_penceresi=GAME)
        assert "TAMAM" in out and j.calls == [], name                      # not even asked: no votes, no UIA reads
        assert ex.dispatched == [(name, {"window": "0x1234"}, GAME)], (name, ex.dispatched)   # no `_gerekce`; pin set inside
        assert ih._PIN.get() == 0                                          # and cleared after


def test_pin_is_cleared_when_the_tool_raises():
    ex, j = _ex(), Judge()

    def boom(name, arguments, question=""):
        assert ih._PIN.get() == GAME
        raise RuntimeError("araç patladı")

    ex._dispatch_tool = boom
    try:
        _run(ex, "press_keys", {"keys": "w", "window": "0x1234"}, j, oyun_penceresi=GAME)
    except RuntimeError:
        pass
    assert ih._PIN.get() == 0 and j.calls == []


def test_k17_kill_switch_esc_and_repeat_guard_still_refuse_in_the_lane():
    args = {"keys": "w", "window": "0x1234"}
    with patch.object(be, "_k17_bekler", lambda *a, **k: True):
        ex, j = _ex(), Judge()
        out = _run(ex, "press_keys", args, j, oyun_penceresi=GAME)
        assert "K17" in out and ex.dispatched == [] and j.calls == []
    with patch("soul.safety_shield.is_killed", return_value=True):
        ex, j = _ex(), Judge()
        out = _run(ex, "press_keys", args, j, oyun_penceresi=GAME)
        assert "KILL-SWITCH" in out and ex.dispatched == []
    with patch.object(be, "_is_esc_pressed", lambda: True):
        ex, j = _ex(), Judge()
        out = _run(ex, "press_keys", args, j, oyun_penceresi=GAME)
        assert "ESC" in out and ex.dispatched == []
    ex, j = _ex(), Judge()
    ex._karantina_tekrari = lambda n, a: "repeat_loop: test"
    assert _run(ex, "press_keys", args, j, oyun_penceresi=GAME) == "repeat_loop: test" and ex.dispatched == []


# ------------------------------------------------------------------------------------------------ the pin
class FakeHands:
    """`tools.hands.BACKEND` window facts for the pin. `flip_at`: the clock time from which the foreground is OTHER."""

    def __init__(self, clock=None, fg=GAME, at=GAME):
        self.fg, self.at, self.clock, self.flip_at, self.calls = fg, at, clock, None, 0
        self.roots: dict = {}

    def foreground(self):
        self.calls += 1
        if self.flip_at is not None and self.clock is not None and self.clock.t >= self.flip_at:
            return OTHER
        return self.fg

    def root_of(self, h):
        self.calls += 1
        return self.roots.get(h, h)

    def window_at(self, x, y):
        self.calls += 1
        return self.at


class PinEnv(iht.Env):
    """The input fakes plus fake window facts for the pin."""

    def __enter__(self):
        super().__enter__()
        self.hands = FakeHands(self.clock)
        self.p = [patch.object(hands, "BACKEND", self.hands),
                  patch.object(hands, "win_of", lambda h: SimpleNamespace(label=lambda: f"«pencere 0x{h:X}»")),
                  patch.object(ih, "_front", lambda spec: "")]
        for p in self.p:
            p.start()
        return self

    def __exit__(self, *exc):
        for p in reversed(self.p):
            p.stop()
        return super().__exit__(*exc)

    @property
    def keys(self):
        return iht.keys_of(self.fake.ev)

    def downs(self):
        return [e for e in self.fake.ev if (e[0] in ("key", "unit", "btn") and e[2] is True) or e[0] == "click_at"]


def test_pin_stops_a_foreground_that_is_not_the_session_window():
    with PinEnv() as env:
        env.hands.fg = OTHER
        with ih.pinned(GAME):
            out = ih.press_keys("w")
        assert "DURDURULDU: ön pencere oyun penceresi değil («pencere 0x9999»)" in out, out
        assert env.fake.ev == []                                              # before the first down
        with ih.pinned(GAME):
            out = ih.mouse("click", x=10, y=10)
        assert "ön pencere oyun penceresi değil" in out and env.downs() == []
        with ih.pinned(GAME):
            ih.type_text("abc")
        assert env.downs() == []


def test_pin_refuses_the_os_combos_that_leave_the_window():
    with PinEnv() as env:
        for combo in ("win", "win+d", "alt+tab", "alt+escape", "ctrl+escape", "ctrl+shift+esc", "ctrl+shift+escape", "lwin+r"):
            env.fake.ev.clear()
            with ih.pinned(GAME):
                out = ih.press_keys(combo)
            assert "DURDURULDU: işletim sistemi kısayolu oyun oturumunda gönderilmez" in out, (combo, out)
            vks = [vk for vk, down in env.keys if down]
            assert iht.VK["win"] not in vks and iht.VK["tab"] not in vks and 0x1B not in vks, (combo, env.fake.ev)
            assert all(any(k == vk and not d for k, d in env.keys) for vk in set(vks)), (combo, "released", env.keys)
        env.fake.ev.clear()
        with ih.pinned(GAME):
            out = ih.press_keys("escape")
        assert out.startswith("GİRDİ GÖNDERİLDİ") and (0x1B, True) in env.keys   # Esc alone, arrows, letters go
        for ok in ("up", "w", "ctrl+s", "alt+f4", "shift+tab", "f11"):
            with ih.pinned(GAME):
                assert ih.press_keys(ok).startswith("GİRDİ GÖNDERİLDİ"), ok


def test_pin_reads_alt_or_ctrl_left_down_by_an_earlier_call():
    with PinEnv() as env:
        with ih.pinned(GAME):
            assert ih.press_keys("alt", action="down").startswith("GİRDİ GÖNDERİLDİ")
            env.fake.ev.clear()
            out = ih.press_keys("tab")
            assert "işletim sistemi kısayolu" in out and (iht.VK["tab"], True) not in env.keys, out
            assert ih.press_keys("alt", action="up").startswith("GİRDİ GÖNDERİLDİ")
            assert ih.press_keys("ctrl", action="down").startswith("GİRDİ GÖNDERİLDİ")
            env.fake.ev.clear()
            assert "işletim sistemi kısayolu" in ih.press_keys("escape") and (0x1B, True) not in env.keys
        ih.release_all_held()


def test_pin_checks_the_click_point_and_the_cursor_for_a_positionless_press():
    with PinEnv() as env:
        env.hands.at = OTHER
        with ih.pinned(GAME):
            out = ih.mouse("click", x=10, y=10)
            assert "DURDURULDU: tıklanan nokta oyun penceresinin dışında" in out and env.downs() == [], out
            out = ih.mouse("double", x=10, y=10)
            assert env.downs() == []
            out = ih.mouse("down")
            assert "tıklanan nokta oyun penceresinin dışında" in out and env.downs() == []
            out = ih.input_sequence([{"to": [20, 20]}, {"click": "left"}])
            assert "tıklanan nokta" in out and env.downs() == []
        env.hands.at = GAME
        env.hands.roots[0x777] = GAME                                          # a child window of the game: its root is the game
        with ih.pinned(GAME):
            assert ih.mouse("click", x=10, y=10).startswith("GİRDİ GÖNDERİLDİ") and env.downs()
            env.fake.ev.clear()
            env.hands.at = 0x777
            assert ih.mouse("click", x=10, y=10).startswith("GİRDİ GÖNDERİLDİ") and env.downs()


def test_pin_never_holds_back_a_release():
    with PinEnv() as env:
        with ih.pinned(GAME):
            assert ih.press_keys("w", action="down").startswith("GİRDİ GÖNDERİLDİ")
            assert ih.mouse("down").startswith("GİRDİ GÖNDERİLDİ")
            env.hands.fg = OTHER                                                # the foreground left: the releases still go
            env.fake.ev.clear()
            ih.press_keys("w", action="up")
            ih.mouse("up")
            assert (iht.VK["w"], False) in env.keys and ("btn", "left", False) in env.fake.ev, env.fake.ev
            ih.release_all_held()


def test_a_foreground_that_changes_mid_call_stops_it_and_releases():
    with PinEnv() as env:
        env.hands.flip_at = env.clock.t + 0.5
        with ih.pinned(GAME):
            out = ih.press_keys("w", hold_sec=3)
        assert "DURDURULDU: ön pencere oyun penceresi değil" in out and env.keys == [(iht.VK["w"], True), (iht.VK["w"], False)], out
        assert env.clock.t < 101.0
    with PinEnv() as env:
        env.hands.flip_at = env.clock.t + 0.5
        with ih.pinned(GAME):
            out = ih.input_sequence([{"key": "w"}, {"wait": 1}, {"key": "a"}])
        assert "DURDURULDU" in out and (iht.VK["a"], True) not in env.keys and (iht.VK["w"], True) in env.keys, out
    with PinEnv() as env:
        env.hands.flip_at = env.clock.t + 0.5
        with ih.pinned(GAME):
            out = ih.type_text("x" * 70)
        units = [e for e in env.fake.ev if e[0] == "unit" and e[2]]
        assert "DURDURULDU" in out and 0 < len(units) < 70, (out, len(units))


def test_a_normal_input_sequence_runs_whole_under_the_pin():
    with PinEnv() as env:
        with ih.pinned(GAME):
            out = ih.input_sequence([{"hold": "w", "sec": 0.2}, {"wait": 0.1}, {"key": "a"}, {"click": "left"}])
        assert out.startswith("GİRDİ GÖNDERİLDİ") and (iht.VK["a"], True) in env.keys and ("btn", "left", True) in env.fake.ev, out


def test_without_a_pin_nothing_is_read_and_the_win_key_goes_as_before():
    with PinEnv() as env:
        env.hands.fg = OTHER
        out = ih.press_keys("win+d")
        assert out.startswith("GİRDİ GÖNDERİLDİ") and (iht.VK["win"], True) in env.keys
        assert env.hands.calls == 0 and ih._PIN.get() == 0
    with ih.pinned(GAME):
        assert ih._PIN.get() == GAME
        with ih.pinned(0):
            assert ih._PIN.get() == 0
        assert ih._PIN.get() == GAME
    assert ih._PIN.get() == 0


def test_unreadable_window_facts_fail_closed():
    with PinEnv() as env:
        def boom():
            raise OSError("pencere okunamadı")

        env.hands.foreground = boom
        with ih.pinned(GAME):
            out = ih.press_keys("w")
        assert "ön pencere okunamadı" in out and env.downs() == []


# ------------------------------------------------------------------------------------------------ through the registry
def test_lane_call_through_the_registry_stops_at_the_pin_and_the_same_call_outside_the_lane_is_judged():
    args = {"keys": "win+d", "window": "0x1234"}
    with PinEnv() as env:
        env.hands.fg = GAME
        ex, j = _ex(dispatch=False), Judge()
        out = _run(ex, "press_keys", dict(args), j, oyun_penceresi=GAME)
        assert j.calls == [] and "DURDURULDU: işletim sistemi kısayolu" in str(out) and iht.VK["win"] not in [v for v, d in env.keys if d], out
        env.fake.ev.clear()
        out = _run(ex, "press_keys", {"keys": "w", "window": "0x1234", "_gerekce": "sağa"}, j, oyun_penceresi=GAME)
        assert j.calls == [] and "GİRDİ GÖNDERİLDİ" in str(out) and (iht.VK["w"], True) in env.keys
        env.fake.ev.clear()
        j2 = Judge()
        out = _run(_ex(dispatch=False), "press_keys", dict(args), j2)                # a normal turn: judged, then it goes
        assert len(j2.calls) == 1 and (iht.VK["win"], True) in env.keys, out


# ------------------------------------------------------------------------------------------------ the money fact helper
def test_confirming_reads_key_names_with_the_hands_own_parser():
    from core.play import tools as pt

    yes = [("press_keys", {"keys": "enter"}), ("press_keys", {"keys": "RETURN"}), ("press_keys", {"keys": "ctrl+space"}),
           ("press_keys", {"keys": "w   enter"}), ("press_keys", {"keys": "{space}"}), ("press_keys", {"keys": ["a", "enter"]}),
           ("mouse", {}), ("mouse", {"action": "CLICK"}), ("mouse", {"action": "double"}), ("mouse", {"action": "down"}),
           ("type_text", {"text": ""}), ("input_sequence", {"steps": []})]
    no = [("press_keys", {"keys": "escape"}), ("press_keys", {"keys": "up"}), ("press_keys", {"keys": "enter", "action": "up"}),
          ("press_keys", {"keys": "blorp"}), ("press_keys", {}), ("mouse", {"action": "move", "x": 1, "y": 2}),
          ("mouse", {"action": "scroll", "amount": 2}), ("mouse", {"action": "up"}), ("bak", {}), ("bekle", {"sn": 1})]
    for n, a in yes:
        assert pt.confirming(n, a), (n, a)
    for n, a in no:
        assert not pt.confirming(n, a), (n, a)
    assert pt.confirming("mouse", None)                                        # a bare mouse call defaults to a click


def test_play_lane_window_helper():
    assert ps.play_lane(GAME, "oyun.exe") == GAME and ps.play_lane(GAME, "chrome.exe") == 0 and ps.play_lane(GAME, "Steam.exe") == 0


def main() -> int:
    import traceback

    fails = 0
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_") and callable(f)]
    for name, fn in tests:
        try:
            fn()
            print(f"[PASS] {name}")
        except Exception as exc:  # noqa: BLE001
            fails += 1
            traceback.print_exc()
            print(f"[FAIL] {name}: {type(exc).__name__}: {exc}")
        finally:
            ih.release_all_held()
    print(f"\n{len(tests) - fails}/{len(tests)} passed")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
