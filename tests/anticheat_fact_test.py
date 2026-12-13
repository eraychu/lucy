"""Kernel anti-cheat sense + the HARD LIMIT on injected input (`perception/anticheat.py`, `tools/input_hands.py` `_session`,
`tools/hands.py` `run`; PLAY_LOOP_DESIGN AM-1).

Fakes only: a fake Service Control Manager and a fake process snapshot are injected into the sensor, a fake backend takes
the place of SendInput. Nothing here reads the real machine's anti-cheat state and no input reaches the desktop.

Checked: an on-demand service running -> blocked; `vgc` alone -> NOT blocked; `vgc` + a guarded process -> blocked (any
case, any prefix); a stopped `vgc` + the process -> not blocked; nothing readable -> not blocked (and reported unknown);
the readings are cached for CACHE_SEC and `fresh` / a clock jump re-read; config can only ADD to the built-in tables (an
empty list, bad JSON, an environment value never switch the limit off); every `_session` input hand (press_keys,
type_text, mouse incl. up/scroll/move, input_sequence, screen_click) refuses with the fact line, sends nothing and fronts
nothing; a protected game that starts MID-call stops it between events and what the call pressed is still released;
held keys can still be released (`release_all_held`, the watchdog); the helper MCP's input tools (click, move, drag,
scroll, tap, type, press, focus) refuse as the tool result while read tools pass; a refused SendInput (error 87) stays a
fact with its number in the result.
"""
from __future__ import annotations

import contextlib
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ["JARVIS_LOG_DIR"] = os.environ.get("JARVIS_LOG_DIR") or tempfile.mkdtemp(prefix="jarvis_test_logs_")

from core import config  # noqa: E402
from perception import anticheat as ac  # noqa: E402
from tools import hands  # noqa: E402
from tools import input_hands as ih  # noqa: E402

FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    print(f"  {'ok ' if cond else 'FAIL'} {name} {'' if cond else detail}".rstrip())
    if not cond:
        FAILS.append(name)


# ----------------------------------------------------------------------------- fakes
class World:
    """The fake machine: service states, process names, and a clock for the sensor's cache."""

    def __init__(self, services=None, procs=(), scm_raises=False, procs_none=False):
        self.services = dict(services or {})
        self.procs = list(procs)
        self.scm_raises = scm_raises
        self.procs_none = procs_none
        self.scm_calls = 0
        self.proc_calls = 0
        self.t = 1000.0
        self._saved = None

    def scm(self, names):
        self.scm_calls += 1
        if self.scm_raises:
            raise OSError("scm yok")
        return {n: self.services.get(n, ac.ABSENT) for n in names}

    def snapshot(self):
        self.proc_calls += 1
        return None if self.procs_none else list(self.procs)

    def __enter__(self):
        self._saved = (ac._scm_reader, ac._proc_reader, ac._clock)
        ac._scm_reader, ac._proc_reader, ac._clock = self.scm, self.snapshot, lambda: self.t
        ac.reset()
        return self

    def __exit__(self, *exc):
        ac._scm_reader, ac._proc_reader, ac._clock = self._saved
        ac.reset()
        return False


class FakeBackend:
    """Records every injected event; `hook` runs after each one (a game starting mid-call)."""

    def __init__(self, hook=None, fail_with=None):
        self.ev: list = []
        self.hook = hook
        self.fail_with = fail_with
        self.pos = (100, 100)

    def _rec(self, item) -> None:
        if self.fail_with:
            raise OSError(self.fail_with)
        self.ev.append(item)
        if self.hook:
            self.hook(self)

    def key(self, vk, down, ext=False):
        self._rec(("key", vk, down))

    def unit(self, code, down):
        self._rec(("unit", code, down))

    def move_rel(self, dx, dy):
        self._rec(("rel", dx, dy))

    def move_abs(self, x, y):
        self.pos = (x, y)
        self._rec(("abs", x, y))
        return self.pos

    def button(self, name, down):
        self._rec(("btn", name, down))

    def click_at_down(self, x, y, name):
        self._rec(("click_at", x, y, name))

    def click_at_up(self, x, y, name):
        self._rec(("up_at", x, y, name))

    def wheel(self, notches, horizontal=False):
        self._rec(("wheel", notches, horizontal))

    def cursor(self):
        return self.pos


class _NoGuard:
    def check(self):
        return ""


class SessionEnv:
    """The seams of `input_hands` swapped for fakes (clock, screen fact, foreground, guard, window fronting); the
    anti-cheat sense stays the REAL module over a `World`."""

    def __init__(self, backend):
        self.backend = backend
        self.fronted: list = []
        self.t = 100.0

    def __enter__(self):
        @contextlib.contextmanager
        def noop():
            yield

        names = ("BACKEND", "_now", "_sleep", "_ledger_span", "_presence_span", "make_guard", "_fg", "_kill_reason",
                 "_sense", "_live_turn", "_eray_active", "_at_win", "_screen_begin", "_front")
        self.old = {n: getattr(ih, n) for n in names}

        def sleep(s):
            self.t += s

        ih.BACKEND, ih._now, ih._sleep = self.backend, lambda: self.t, sleep
        ih._ledger_span = ih._presence_span = noop
        ih.make_guard = lambda ev: _NoGuard()
        ih._fg = lambda: (0x1A2B, "«Not Defteri» (notepad.exe, 0x1A2B, monitör 0)")
        ih._kill_reason = lambda: ""
        ih._sense = lambda: None
        ih._live_turn = lambda: False
        ih._eray_active = lambda: False
        ih._at_win = lambda at: (0, "")
        ih._screen_begin = lambda at, rect=None: None
        ih._front = lambda spec: self.fronted.append(spec) or ""
        return self

    def __exit__(self, *exc):
        for n, v in self.old.items():
            setattr(ih, n, v)
        ih.release_all_held()
        return False


VALORANT = "VALORANT-Win64-Shipping.exe"


# ----------------------------------------------------------------------------- the sense
def test_sense_rules() -> None:
    with World({"EasyAntiCheat": ac.RUNNING}):
        f = ac.facts()
        check("on-demand service running -> protected game", ac.protected_game() == "EasyAntiCheat"
              and f["on_demand_running"] == ["EasyAntiCheat"], str(f))
        check("the refusal line names it and states what is not sent",
              ac.refusal() == "YAPILMADI — çekirdek hile korumalı bir oyun açık (EasyAntiCheat); fare ve klavye girdisi "
                              "gönderilmez.", ac.refusal())
    with World({"BEService": ac.RUNNING}):
        check("BattlEye service running -> protected", ac.protected_game() == "BEService")
    with World({"vgc": ac.RUNNING}, procs=["explorer.exe", "chrome.exe"]) as w:
        f = ac.facts()
        check("vgc running alone is NOT a game", ac.protected_game() == "" and ac.refusal() == ""
              and f["always_on_running"] == ["vgc"] and f["guarded_processes"] == [], str(f))
        check("no unknown reported when everything was readable", f["unknown"] == [], str(f))
        check("input is not refused by vgc alone", w.proc_calls == 1)
    with World({"vgc": ac.RUNNING}, procs=["explorer.exe", VALORANT]):
        check("vgc + VALORANT-Win64-Shipping.exe -> protected game, named by the process",
              ac.protected_game() == VALORANT, ac.protected_game())
    for exe in ("VALORANT.exe", "valorant-win64-shipping.exe", "League of Legends.exe", "LeagueClientUx.exe"):
        with World({"vgc": ac.RUNNING}, procs=[exe]):
            check(f"guarded prefix matches {exe} (case-insensitive)", ac.protected_game() == exe, ac.protected_game())
    with World({"vgc": ac.RUNNING}, procs=["notvalorant.exe", "RiotClientServices.exe"]):
        check("a prefix is a PREFIX: a name merely containing it, or the Riot client, is not the game",
              ac.protected_game() == "")
    with World({"vgc": ac.STOPPED}, procs=[VALORANT]) as w:
        check("vgc stopped + the process name -> not protected (the service is the known answer)",
              ac.protected_game() == "", ac.protected_game())
        check("no process snapshot is taken when no always-on service is up", w.proc_calls == 0)
    with World({"vgc": ac.UNKNOWN}, procs=[VALORANT]):
        check("vgc unreadable but its game process is running -> protected (the process was read)",
              ac.protected_game() == VALORANT)
    with World({"vgc": ac.UNKNOWN}, procs=["chrome.exe"]):
        check("vgc unreadable, no game process -> not protected", ac.protected_game() == "")
    with World(scm_raises=True, procs_none=True):
        f = ac.facts()
        check("nothing readable -> NOT blocking, reported unknown",
              ac.protected_game() == "" and f["unknown"] and not f["on_demand_running"], str(f))
    with World({"vgc": ac.RUNNING}, procs_none=True):
        f = ac.facts()
        check("service up but the snapshot unreadable -> not blocking, 'süreçler' unknown",
              ac.protected_game() == "" and "süreçler" in f["unknown"], str(f))
    with World({"EasyAntiCheat": ac.RUNNING}, procs=[VALORANT], scm_raises=False):
        check("on-demand wins the name over a guarded process", ac.protected_game() == "EasyAntiCheat")


def test_cache() -> None:
    with World({"EasyAntiCheat": ac.STOPPED}) as w:
        ac.facts()
        ac.facts()
        check("two reads inside CACHE_SEC share one reading", w.scm_calls == 1, str(w.scm_calls))
        w.services["EasyAntiCheat"] = ac.RUNNING
        check("the cached reading is still the old answer inside the interval", ac.protected_game() == "")
        check("fresh=True re-reads at once", ac.protected_game(fresh=True) == "EasyAntiCheat" and w.scm_calls == 2)
        w.services["EasyAntiCheat"] = ac.STOPPED
        w.t += ac.CACHE_SEC + 0.01
        check("after CACHE_SEC the next read is fresh", ac.protected_game() == "" and w.scm_calls == 3)
        w.t -= 500
        ac.facts()
        check("a clock that went backwards re-reads", w.scm_calls == 4)
    with World({"EasyAntiCheat": ac.RUNNING}):
        f = ac.facts()
        f["on_demand_running"].append("x")
        check("facts() returns a copy", ac.facts()["on_demand_running"] == ["EasyAntiCheat"])


def test_config_only_adds() -> None:
    d = config.SETTINGS["play.kernel_ac_on_demand"].default
    g = config.SETTINGS["play.kernel_ac_guarded"].default
    import json

    check("config defaults equal the built-in floor", tuple(json.loads(d)) == ac.DEFAULT_ON_DEMAND
          and {k: tuple(v) for k, v in json.loads(g).items()} == ac.DEFAULT_GUARDED, f"{d} {g}")
    check("the keys are not preferences (no preferences.json override)",
          not config.SETTINGS["play.kernel_ac_on_demand"].prefs and not config.SETTINGS["play.kernel_ac_guarded"].prefs)
    env_od = config.env_name("play.kernel_ac_on_demand")
    env_g = config.env_name("play.kernel_ac_guarded")
    saved = {k: os.environ.get(k) for k in (env_od, env_g)}
    try:
        os.environ[env_od] = '["MyAntiCheat"]'
        od, gd = ac.tables()
        check("a config addition is added", "MyAntiCheat" in od and "EasyAntiCheat" in od, str(od))
        os.environ[env_od] = "[]"
        od, gd = ac.tables()
        check("an empty list does NOT remove the floor", set(ac.DEFAULT_ON_DEMAND) <= set(od), str(od))
        os.environ[env_od] = "not json {"
        os.environ[env_g] = "42"
        od, gd = ac.tables()
        check("bad JSON leaves the floor in force", set(ac.DEFAULT_ON_DEMAND) <= set(od)
              and "vgc" in gd and "VALORANT" in gd["vgc"], f"{od} {gd}")
        os.environ[env_g] = '{"vgc": [], "OtherSvc": ["game"]}'
        od, gd = ac.tables()
        check("guarded: an empty prefix list does not remove 'VALORANT'; a new service is added",
              "VALORANT" in gd["vgc"] and gd["OtherSvc"] == ("game",), str(gd))
        os.environ[env_od] = '["MyAntiCheat"]'
        with World({"MyAntiCheat": ac.RUNNING}):
            check("an added service blocks", ac.protected_game() == "MyAntiCheat")
        os.environ[env_od] = "[]"
        with World({"EasyAntiCheat": ac.RUNNING}):
            check("no environment value switches the limit off", ac.protected_game() == "EasyAntiCheat")
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def test_real_sensor_is_read_only_and_safe() -> None:
    f = ac._real_scm_reader(["vgc", "ZzNoSuchService_xx"])
    check("real SCM reader answers per name (no raise)", set(f) == {"vgc", "ZzNoSuchService_xx"}
          and f["ZzNoSuchService_xx"] == ac.ABSENT and f["vgc"] in (ac.RUNNING, ac.STOPPED, ac.UNKNOWN, ac.ABSENT), str(f))
    names = ac._real_proc_reader()
    check("real snapshot lists process names", isinstance(names, list) and len(names) > 5)
    src = Path(ac.__file__).read_text(encoding="utf-8")
    check("the sensor never opens a process handle", "OpenProcess" not in src)


# ----------------------------------------------------------------------------- the hard limit in input_hands
def test_session_refuses() -> None:
    line = ac.refusal_line(VALORANT)
    with World({"vgc": ac.RUNNING}, procs=[VALORANT]):
        be = FakeBackend()
        with SessionEnv(be) as env:
            outs = {
                "press_keys": ih.press_keys("ctrl+s"),
                "press_keys window": ih.press_keys("w", window="Notepad"),
                "press_keys down": ih.press_keys("w", action="down"),
                "press_keys up": ih.press_keys("w", action="up"),
                "type_text": ih.type_text("merhaba"),
                "mouse click": ih.mouse("click", x=10, y=20),
                "mouse move rel": ih.mouse("move", dx=5, dy=5),
                "mouse scroll": ih.mouse("scroll", amount=2),
                "mouse up": ih.mouse("up"),
                "mouse down": ih.mouse("down"),
                "input_sequence": ih.input_sequence([{"key": "w"}, {"wait": 0.1}, {"click": "left"}]),
            }
        for name, out in outs.items():
            check(f"{name}: refused with the fact line", out == line, out)
        check("nothing at all reached the backend", be.ev == [], str(be.ev))
        check("no window was fronted either", env.fronted == [], str(env.fronted))
        check("the line is a fact, not an order", "YAPILMADI" in line and "gönderilmez" in line and "bak" not in line)
    # the same call goes through when no protected game runs (vgc alone)
    with World({"vgc": ac.RUNNING}, procs=["chrome.exe"]):
        be = FakeBackend()
        with SessionEnv(be):
            out = ih.press_keys("w")
        check("vgc alone: the key is sent", out.startswith("GİRDİ GÖNDERİLDİ") and be.ev, out)
    # screen_click delegates to mouse
    with World({"EasyAntiCheat": ac.RUNNING}):
        be = FakeBackend()
        with SessionEnv(be):
            try:
                from tools import local

                out = local.screen_click(10, 20)
            except Exception as exc:  # noqa: BLE001 — a heavy import must not hide the rest
                out = f"import/call failed: {type(exc).__name__}: {exc}"
        check("screen_click (delegates to mouse) is refused and sends nothing",
              "çekirdek hile korumalı" in str(out) and be.ev == [], f"{out} {be.ev}")


def test_midcall_stop_and_release() -> None:
    with World({"vgc": ac.RUNNING}, procs=["chrome.exe"]) as w:
        def start_game(be):
            if len(be.ev) == 1:                    # right after the first key goes down: the game starts
                w.procs.append(VALORANT)
                w.t += ac.CACHE_SEC + 0.1          # and the cached reading has aged out

        be = FakeBackend(hook=start_game)
        with SessionEnv(be):
            out = ih.press_keys("a", hold_sec=0.3)
        check("a game starting mid-call stops the call between events", out.startswith("DURDURULDU")
              and VALORANT in out, out)
        downs = [e for e in be.ev if e[2] is True]
        ups = [e for e in be.ev if e[2] is False]
        check("what the call pressed is still released (removing input stays allowed)", len(downs) == 1 and len(ups) == 1,
              str(be.ev))
    with World({"vgc": ac.RUNNING}, procs=["chrome.exe"]) as w:
        def start_game2(be):
            if be.ev and be.ev[-1][0] == "click_at":   # right after the positioned press: the game starts
                w.procs.append(VALORANT)
                w.t += ac.CACHE_SEC + 0.1

        be = FakeBackend(hook=start_game2)
        with SessionEnv(be):
            out = ih.mouse("click", x=50, y=60, sec=0.2)
        check("a positioned click cut short by a starting game: the pointer is NOT warped back",
              not any(e[0] == "abs" for e in be.ev) and "döndürülmedi" in out, f"{be.ev} {out}")
        check("...and the button the call pressed is still released", any(e[0] == "up_at" for e in be.ev), str(be.ev))
    with World({"EasyAntiCheat": ac.RUNNING}):
        refronts: list = []
        old = ih._refront
        ih._refront = lambda h: refronts.append(h) or True
        try:
            line = ih._give_back((7, "«Eray'ın penceresi»"), (9, "«oyun»"))
        finally:
            ih._refront = old
        check("the foreground is not taken back while a protected game runs", refronts == [] and "geri verilmedi" in line, line)
    with World():
        old_guard = ih.make_guard     # the real guard reads the real keyboard / mouse: Eray at the PC is not a game
        ih.make_guard = lambda _c: type("G", (), {"check": lambda self: ""})()
        try:
            check("the stopper is quiet when no game runs", ih._stopper(None)() == "")
        finally:
            ih.make_guard = old_guard
    with World({"EasyAntiCheat": ac.RUNNING}):
        check("the stopper reports the game when one runs", "çekirdek hile korumalı" in ih._stopper(None)())


def test_held_keys_still_released() -> None:
    with World() as w:
        be = FakeBackend()
        with SessionEnv(be):
            out = ih.press_keys("shift", action="down")
            check("a key left down on purpose is sent while no game runs", out.startswith("GİRDİ GÖNDERİLDİ")
                  and ih.held_modifiers() == frozenset({"shift"}), out)
            w.services["EasyAntiCheat"] = ac.RUNNING
            ac.reset()
            before = len(be.ev)
            released = ih.release_all_held()
            check("release_all_held still releases while a protected game runs", released == ["shift"]
                  and be.ev[before:] == [("key", 0xA0, False)], f"{released} {be.ev}")
            check("nothing is held afterwards", ih.held_modifiers() == frozenset())
            w.services["EasyAntiCheat"] = ac.STOPPED
            ac.reset()
            ih.press_keys("ctrl", action="down")
            w.services["EasyAntiCheat"] = ac.RUNNING
            ac.reset()
            before = len(be.ev)
            check("the watchdog's drop (key up) still works", ih._drop_key(0xA2) and be.ev[before:] == [("key", 0xA2, False)],
                  str(be.ev))
            w.services["EasyAntiCheat"] = ac.STOPPED
            ac.reset()
            ih.mouse("down", button="left")
            w.services["EasyAntiCheat"] = ac.RUNNING
            ac.reset()
            before = len(be.ev)
            check("a held mouse button is still released", ih._drop_button("left")
                  and be.ev[before:] == [("btn", "left", False)], str(be.ev))


def test_sendinput_error_87_is_a_fact() -> None:
    with World():
        be = FakeBackend(fail_with="SendInput reddedildi (hata 87): başka bir iş girdiyi engelliyor")
        with SessionEnv(be):
            out = ih.press_keys("a")
        check("a refused SendInput stays a fact with its error number", out.startswith("HATA:") and "hata 87" in out
              and "SendInput" in out, out)
    # the real backend's message carries get_last_error()
    if sys.platform == "win32":
        import ctypes

        w32 = ih.Win32Input()

        class _U:
            def SendInput(self, *_a):
                return 0

        w32.u = _U()
        real = ctypes.get_last_error
        ctypes.get_last_error = lambda: 87
        try:
            try:
                w32._send(w32._INPUT(type=1))
                msg = "no error"
            except OSError as exc:
                msg = str(exc)
            try:
                w32._send_many([w32._INPUT(type=1)])
                msg2 = "no error"
            except OSError as exc:
                msg2 = str(exc)
        finally:
            ctypes.get_last_error = real
        check("Win32Input._send names the error number", "hata 87" in msg, msg)
        check("Win32Input._send_many names the error number", "hata 87" in msg2, msg2)


# ----------------------------------------------------------------------------- the helper MCP's hands layer
class _Recorder:
    """A hands-layer backend that records any use: a refused call must not touch it at all."""

    def __init__(self):
        self.used: list = []

    def __getattr__(self, name):
        def f(*a, **k):
            self.used.append(name)
            raise AssertionError(f"backend.{name} used")

        return f

    def sleep(self, s):
        pass


def test_hands_layer() -> None:
    from unittest.mock import patch

    line = ac.refusal_line("EasyAntiCheat")
    check("INPUT_TOOLS is the MCP's input set (read tools excluded)",
          set(hands.INPUT_TOOLS) == {"click", "move", "drag", "scroll", "type", "press", "tap", "focus"}, str(hands.INPUT_TOOLS))
    saved = hands._anticheat_refusal
    with World({"EasyAntiCheat": ac.RUNNING}):
        rec = _Recorder()
        calls: list = []

        def raw(name, args):
            calls.append(name)
            return {"content": [{"type": "text", "text": "ok"}], "isError": False}

        with patch.object(hands, "BACKEND", rec):
            for tool, args in (("click", {"x": 5, "y": 5}), ("click", {"x": -500, "y": 5}), ("move", {"x": 5, "y": 5}),
                               ("drag", {"x": 1, "y": 1}), ("scroll", {"notches": 2}), ("tap", {"window": "Calc", "name": "1"}),
                               ("type", {"text": "x"}), ("type", {"text": "x", "window": "Notepad"}),
                               ("press", {"keys": "ctrl+a"}), ("focus", {"window": "Notepad"}), ("focus", {"pid": 4})):
                r = hands.run(tool, args, raw, available={"click", "type", "focus", "tap"})
                txt = r["content"][0]["text"]
                check(f"{tool}{' ' + str(args) if len(str(args)) < 30 else ''}: refused as the tool result",
                      txt == line and r["isError"] is True, str(r))
            check("a refused input tool never reaches the MCP", calls == [], str(calls))
            check("a refused input tool never touched the hands backend (no resolve, no front)", rec.used == [], str(rec.used))
            for tool, args in (("wait", {"seconds": 1}), ("ui_tree", {}), ("find", {"text": "x"})):
                r = hands.run(tool, args, raw)
                check(f"read tool {tool} still runs", tool in calls and r["content"][0]["text"] != line, str(r))
    # not blocked: the same input tool goes through
    with World({"vgc": ac.RUNNING}, procs=["chrome.exe"]):
        calls = []
        rec = _Recorder()
        with patch.object(hands, "BACKEND", rec):
            try:
                hands.run("press", {"keys": "a"}, raw)
            except AssertionError:
                pass   # the fake backend is strict; only the raw call matters here
        check("vgc alone: an input tool reaches the MCP", "press" in calls, str(calls))
    check("the module's own refusal function was not replaced by this test", hands._anticheat_refusal is saved)


def main() -> int:
    for fn in (test_sense_rules, test_cache, test_config_only_adds, test_real_sensor_is_read_only_and_safe,
               test_session_refuses, test_midcall_stop_and_release, test_held_keys_still_released,
               test_sendinput_error_87_is_a_fact, test_hands_layer):
        print(fn.__name__)
        try:
            fn()
        except Exception as exc:  # noqa: BLE001
            import traceback

            traceback.print_exc()
            check(f"{fn.__name__} crashed", False, f"{type(exc).__name__}: {exc}")
    print(f"\n{'FAIL' if FAILS else 'ok'}: {len(FAILS)} failure(s)")
    return 1 if FAILS else 0


if __name__ == "__main__":
    raise SystemExit(main())
