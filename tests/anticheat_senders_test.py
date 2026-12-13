"""The anti-cheat HARD LIMIT at every remaining sender of real input (PLAY_LOOP_DESIGN AM-1; `tests/anticheat_fact_test.py`
covers `tools/input_hands.py` `_session` and `tools/hands.py` `run`).

Guarded here: `tools/hands.py` `Win32Backend` (`activate`, `set_cursor`, `mouse`; `focus_resolved` and `pointer_local` on
top), `tools/ui_tree.py` (`click_ui_element`, `type_into_ui_element`, `smooth_drag`), `core/physical_tasks.py`
(`walk_and_click`), `tools/browser_tabs.py` (`RealOS.focus / hotkey / write / press`, `_send_unicode`, `ac` same-tab, `kapat`)
`tools/local.py` `media_control`, `tools/uia_hands.py` (every focus-free way) and the headed actions of
`tools/browser.py`.

Fakes only: a fake Service Control Manager / process snapshot drive the real sensor (`perception/anticheat.py`); a fake
`user32`, a fake `pyautogui`, a fake backend and fake audio take the place of the desktop. Nothing here reads the real
machine's anti-cheat state and no input reaches the desktop.

Per entry point: with a protected game running nothing reaches the fake injector and the result is the refusal line; with the
sensor clear the old behaviour is unchanged. Releasing (mouse button UP) is never blocked.
"""
from __future__ import annotations

import contextlib
import ctypes
import os
import sys
import tempfile
import types
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ["JARVIS_LOG_DIR"] = os.environ.get("JARVIS_LOG_DIR") or tempfile.mkdtemp(prefix="jarvis_test_logs_")

from perception import anticheat as ac  # noqa: E402
from tools import browser_tabs as BT  # noqa: E402
from tools import hands  # noqa: E402
from tools import local  # noqa: E402
from tools import ui_tree  # noqa: E402

FAILS: list[str] = []
GAME = "EasyAntiCheat"
LINE = ac.refusal_line(GAME)


def check(name: str, cond: bool, detail: str = "") -> None:
    print(f"  {'ok ' if cond else 'FAIL'} {name} {'' if cond else detail}".rstrip())
    if not cond:
        FAILS.append(name)


# ----------------------------------------------------------------------------- the fake machine (sensor side)
class World:
    """Drives the real sensor: `protected = True` -> an on-demand anti-cheat service is running."""

    def __init__(self, protected: bool):
        self.protected = protected
        self.t = 1000.0

    def scm(self, names):
        return {n: (ac.RUNNING if (self.protected and n == GAME) else ac.ABSENT) for n in names}

    def snapshot(self):
        return []

    def __enter__(self):
        self._saved = (ac._scm_reader, ac._proc_reader, ac._clock)
        ac._scm_reader, ac._proc_reader, ac._clock = self.scm, self.snapshot, lambda: self.t
        ac.reset()
        return self

    def __exit__(self, *exc):
        ac._scm_reader, ac._proc_reader, ac._clock = self._saved
        ac.reset()
        return False

    def start_game(self) -> None:
        """A protected game starts MID-call (and the sensor's cache has expired)."""
        self.protected = True
        self.t += 5.0


# ----------------------------------------------------------------------------- fake injectors
class FakeU:
    """user32 as seen by `Win32Backend`: records every call that would reach the desktop."""

    def __init__(self):
        self.log: list = []
        self.fg = 0

    def _rec(self, name, *a):
        self.log.append((name,) + tuple(a))
        return 0

    def IsIconic(self, h):
        return 0

    def IsWindow(self, h):
        return 1

    def ShowWindow(self, h, c):
        return self._rec("ShowWindow", h, c)

    def GetForegroundWindow(self):
        return self.fg

    def GetWindowThreadProcessId(self, h, p):
        return 0

    def keybd_event(self, *a):
        return self._rec("keybd_event", *a)

    def AttachThreadInput(self, *a):
        return self._rec("AttachThreadInput", *a)

    def BringWindowToTop(self, h):
        return self._rec("BringWindowToTop", h)

    def SetForegroundWindow(self, h):
        self.fg = h
        return self._rec("SetForegroundWindow", h)

    def SwitchToThisWindow(self, h, f):
        return self._rec("SwitchToThisWindow", h)

    def SetCursorPos(self, x, y):
        return self._rec("SetCursorPos", x, y)

    def GetCursorPos(self, p):
        return 1

    def mouse_event(self, *a):
        return self._rec("mouse_event", *a)

    def SetThreadDpiAwarenessContext(self, c):
        return 0

    def GetAncestor(self, h, f):
        return h


class FakeK:
    def GetCurrentThreadId(self):
        return 1


def win32_backend(u: FakeU):
    from ctypes import wintypes

    be = object.__new__(hands.Win32Backend)
    be.u, be.k, be.w = u, FakeK(), wintypes
    return be


def injected(u: FakeU) -> list:
    return [c for c in u.log if c[0] in ("keybd_event", "SetForegroundWindow", "SwitchToThisWindow", "SetCursorPos",
                                         "mouse_event", "BringWindowToTop", "ShowWindow", "AttachThreadInput")]


class FakePyAutoGUI:
    """Records every call; `on_call(name, args)` lets a test flip the world mid-call."""

    FAILSAFE = True
    easeOutQuad = easeInOutQuad = staticmethod(lambda t: t)

    def __init__(self, on_call=None):
        self.calls: list = []
        self.on_call = on_call

    def _rec(self, name):
        def f(*a, **k):
            self.calls.append((name,) + a)
            if self.on_call:
                self.on_call(name, a)
        return f

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return self._rec(name)


# ----------------------------------------------------------------------------- 1. tools/hands.py Win32Backend
def backend_checks() -> None:
    print("tools/hands.py Win32Backend")
    with World(True):
        u = FakeU()
        be = win32_backend(u)
        for aggressive in (False, True):
            try:
                be.activate(0x55, aggressive=aggressive)
                raised = ""
            except hands.InputRefused as exc:
                raised = str(exc)
            check(f"protected: activate(aggressive={aggressive}) refuses with the fact line", raised == LINE, raised)
        for what, fn in (("set_cursor", lambda: be.set_cursor(10, 10)), ("mouse DOWN", lambda: be.mouse(0x0002)),
                         ("mouse MOVE", lambda: be.mouse(0x0001)), ("mouse WHEEL", lambda: be.mouse(0x0800, 120)),
                         ("mouse DOWN|ABSOLUTE", lambda: be.mouse(0x8002))):
            try:
                fn()
                raised = ""
            except hands.InputRefused as exc:
                raised = str(exc)
            check(f"protected: {what} refuses", raised == LINE, raised)
        check("protected: nothing reached user32 (no F24, no SetForegroundWindow, no ShowWindow, no cursor, no button)",
              u.log == [], str(u.log))
        for flags in (0x0004, 0x0010, 0x0040, 0x0100, 0x0004 | 0x0010):
            be.mouse(flags)
        check("protected: releasing (every button-UP flag) still goes through",
              [c[1] for c in u.log if c[0] == "mouse_event"] == [0x0004, 0x0010, 0x0040, 0x0100, 0x0014], str(u.log))

        # focus_resolved on top: the detail carries the real reason, not "Windows odağı vermedi"
        saved = hands.BACKEND
        hands.BACKEND = be
        u.log.clear()
        try:
            win = hands.Win(hwnd=0x55, title="Notepad", pid=1, proc="notepad.exe")
            got, ok, detail = hands.focus_resolved(win)
            check("protected: focus_resolved -> (win, False, the refusal)", (not ok) and detail == LINE, detail)
            check("protected: focus_resolved detail is not the generic 'Windows odağı vermedi'", "odağı vermedi" not in detail)
            check("protected: focus_resolved sent nothing", u.log == [], str(u.log))
            with patch.object(hands, "focus_window", lambda spec, *a, **k: hands.focus_resolved(win)), \
                    patch.object(hands.BACKEND, "title", lambda h: "", create=True):
                text = hands.bring_to_front(0x55, "")
            check("protected: bring_to_front (apps.py) reports ÖNE GETİRİLEMEDİ with the real reason",
                  "ÖNE GETİRİLEMEDİ" in text and LINE in text, text)
        finally:
            hands.BACKEND = saved

    with World(False):
        u = FakeU()
        be = win32_backend(u)
        be.activate(0x55)
        check("clear: activate(plain) fronts the window (SetForegroundWindow)", ("SetForegroundWindow", 0x55) in u.log, str(u.log))
        u.log.clear()
        be.activate(0x56, aggressive=True)
        check("clear: activate(aggressive) still sends F24 and fronts",
              [c for c in u.log if c[0] == "keybd_event"] and ("SetForegroundWindow", 0x56) in u.log, str(u.log))
        u.log.clear()
        be.set_cursor(7, 8)
        be.mouse(0x0002)
        be.mouse(0x0800, 120)
        check("clear: set_cursor / mouse DOWN / WHEEL reach user32 as before",
              ("SetCursorPos", 7, 8) in u.log and [c[1] for c in u.log if c[0] == "mouse_event"] == [0x0002, 0x0800], str(u.log))

        class B:   # pointer_local on a fake backend
            ev: list = []

            def monitors(self):
                return [(0, 0, 100, 100, True)]

            def set_cursor(self, x, y):
                B.ev.append(("cur", x, y))
                return (x, y)

            def mouse(self, f, d=0):
                B.ev.append(("mouse", f))

            def sleep(self, s):
                pass

        saved = hands.BACKEND
        hands.BACKEND = B()
        try:
            text, err = hands.pointer_local("click", {"x": 5, "y": 5})
            check("clear: pointer_local click works as before", (not err) and text.startswith("CLICKED")
                  and ("mouse", 2) in B.ev, f"{text} {B.ev}")
        finally:
            hands.BACKEND = saved

    with World(True):
        B.ev = []
        saved = hands.BACKEND
        hands.BACKEND = B()
        try:
            text, err = hands.pointer_local("click", {"x": 5, "y": 5})
            check("protected: pointer_local (called outside `run`) refuses, error=True", err and text == LINE, text)
            check("protected: pointer_local moved / clicked nothing", B.ev == [], str(B.ev))
        finally:
            hands.BACKEND = saved


# ----------------------------------------------------------------------------- 2. tools/ui_tree.py
class Rect:
    left, right, top, bottom = 10, 30, 20, 40


class Ctrl:
    Name = "Tamam"
    ControlTypeName = "ButtonControl"
    BoundingRectangle = Rect()

    def __init__(self):
        self.sent: list = []

    def Click(self, **k):
        self.sent.append("Click")

    def SendKeys(self, t):
        self.sent.append(("SendKeys", t))


class QuietGuard:
    def check(self):
        return ""

    @contextlib.contextmanager
    def inject(self):
        yield


def ui_tree_checks() -> None:
    print("tools/ui_tree.py")
    resolved: list = []

    def fake_root(window="", need_front=False):
        resolved.append((window, need_front))
        return object(), ""

    def run_all(pg: FakePyAutoGUI):
        ctrl = Ctrl()
        pc = types.SimpleNamespace(paste=lambda: "OLD", copy=lambda t: None)
        with patch.object(ui_tree, "pyautogui", pg), patch.object(ui_tree, "auto", object()), \
                patch.object(ui_tree, "_root_control", fake_root), \
                patch.object(ui_tree, "_find_control_by_name", lambda *a, **k: ctrl), \
                patch.object(ui_tree, "InputGuard", QuietGuard), patch.dict(sys.modules, {"pyperclip": pc}), \
                patch("time.sleep"):
            return (ui_tree.click_ui_element("Tamam", window="Notepad"),
                    ui_tree.click_ui_element("Tamam", double_click=True),
                    ui_tree.click_ui_element("Tamam", right_click=True),
                    ui_tree.type_into_ui_element("Ad", "merhaba", press_enter=True, window="Notepad"),
                    ui_tree.smooth_drag(1, 2, 3, 4)), ctrl

    with World(True):
        pg = FakePyAutoGUI()
        resolved.clear()
        res, ctrl = run_all(pg)
        check("protected: click / double / right / type / drag all return the refusal line", all(r == LINE for r in res), str(res))
        check("protected: no pointer move, click, hotkey, key or drag reached pyautogui", pg.calls == [], str(pg.calls))
        check("protected: no window was resolved or fronted", resolved == [], str(resolved))
        check("protected: the control fallbacks (Click / SendKeys) were not used either", ctrl.sent == [], str(ctrl.sent))
        # the no-pyautogui fallback (uiautomation's own Click / SendKeys) is refused too
        c2 = Ctrl()
        with patch.object(ui_tree, "pyautogui", None), patch.object(ui_tree, "auto", object()), \
                patch.object(ui_tree, "_root_control", fake_root), patch.object(ui_tree, "_find_control_by_name", lambda *a, **k: c2):
            r1 = ui_tree.click_ui_element("Tamam")
            r2 = ui_tree.type_into_ui_element("Ad", "x")
        check("protected: fallback click / type (ctrl.Click, ctrl.SendKeys) refuse and send nothing",
              r1 == LINE and r2 == LINE and c2.sent == [], f"{r1!r} {r2!r} {c2.sent}")
        with patch.object(ui_tree, "auto", None):
            check("protected: read-only context snapshot still works", "cursor" in ui_tree.get_context_snapshot())

    with World(False):
        pg = FakePyAutoGUI()
        resolved.clear()
        res, ctrl = run_all(pg)
        check("clear: click / type / drag behave as before",
              res[0].startswith("TIKLANDI") and res[3].startswith("YAZILDI") and res[4].startswith("SÜRÜKLENDİ"), str(res))
        names = [c[0] for c in pg.calls]
        check("clear: pyautogui got move+click, rightClick, doubleClick, hotkeys, press, dragTo",
              {"moveTo", "click", "rightClick", "doubleClick", "hotkey", "press", "dragTo"} <= set(names), str(names))
        check("clear: the target window was fronted as before", ("Notepad", True) in resolved, str(resolved))

    # a game that starts MID-type: the next chunk is not sent
    with World(False) as w:
        def flip(name, args):
            if name == "hotkey" and args[:2] == ("ctrl", "a"):
                w.start_game()

        pg = FakePyAutoGUI(on_call=flip)
        ctrl = Ctrl()
        pc = types.SimpleNamespace(paste=lambda: "OLD", copy=lambda t: None)
        with patch.object(ui_tree, "pyautogui", pg), patch.object(ui_tree, "auto", object()), \
                patch.object(ui_tree, "_root_control", fake_root), patch.object(ui_tree, "_find_control_by_name", lambda *a, **k: ctrl), \
                patch.object(ui_tree, "InputGuard", QuietGuard), patch.dict(sys.modules, {"pyperclip": pc}), patch("time.sleep"):
            r = ui_tree.type_into_ui_element("Ad", "merhaba")
        sent_after = [c for c in pg.calls if c[0] in ("press", "write") or (c[0] == "hotkey" and c[1:] != ("ctrl", "a"))]
        check("mid-call: a game starting during typing stops the next chunk (DURDU + the refusal)",
              r.startswith("DURDU") and LINE in r and sent_after == [], f"{r!r} {pg.calls}")


# ----------------------------------------------------------------------------- 3. core/physical_tasks.py
def physical_checks() -> None:
    print("core/physical_tasks.py")
    from core import physical_tasks as PT
    from core import self_state

    def run(dry=False):
        pg = FakePyAutoGUI()
        moved: list = []
        bridge = types.SimpleNamespace(window_command=lambda c: moved.append(c) or True)
        with patch.dict(sys.modules, {"pyautogui": pg, "jarvis_bridge": bridge}), \
                patch.object(PT, "find_icon", lambda t: {"x": 10, "y": 20, "name": "Chrome"}), \
                patch.object(self_state, "record_task", lambda *a, **k: None):
            return PT.walk_and_click("Chrome", dry_run=dry), pg, moved

    with World(True):
        res, pg, moved = run()
        check("protected: walk_and_click returns ok=False with the refusal line", res.get("ok") is False and res.get("error") == LINE
              and res.get("clicked") is False, str(res))
        check("protected: no pointer move / click, and she did not walk", pg.calls == [] and moved == [], f"{pg.calls} {moved}")
        res, pg, moved = run(dry=True)
        check("protected: a dry run (no click) is unchanged", res.get("ok") is True and res.get("dry_run") is True and pg.calls == [], str(res))
    with World(False):
        res, pg, moved = run()
        check("clear: walk_and_click walks, moves and clicks as before",
              res.get("ok") is True and res.get("clicked") is True and [c[0] for c in pg.calls] == ["moveTo", "click"] and len(moved) == 1,
              f"{res} {pg.calls}")


# ----------------------------------------------------------------------------- 4. tools/browser_tabs.py
class FakeOS:
    """Same shape as tests/browser_tabs_test.py: records every key / focus; the browser window shows the active tab."""

    def __init__(self):
        self.win = {1: ["Visual Studio Code", "code.exe"], 2: ["YouTube - Opera", "opera.exe"]}
        self.fg = 1
        self.keys: list = []
        self.opened: list = []
        self.t = 0.0
        self.focused: list = []

    def windows(self):
        return [(h, t, p) for h, (t, p) in self.win.items()]

    def foreground(self):
        return self.fg

    def focus(self, hwnd):
        self.focused.append(hwnd)
        self.fg = hwnd
        return True

    def hotkey(self, *keys):
        self.keys.append(("+".join(keys),))
        if keys == ("ctrl", "w"):
            self.win[self.fg][0] = "Başka sekme - Opera"

    def write(self, text):
        self.keys.append(("yaz", text))

    def press(self, key):
        self.keys.append((key,))

    def open_url(self, url):
        self.opened.append(url)
        return f"Açıldı: {url}"

    def sleep(self, sec):
        self.t += sec

    def now(self):
        return self.t


def browser_checks() -> None:
    print("tools/browser_tabs.py")
    from tools import page_check

    page_check.check = lambda *a, **k: page_check.PageState(None, "", "", "", "bilinmiyor", False)
    real_os = BT.RealOS()

    # --- RealOS (the lowest layer) against a fake user32 / pyautogui
    user32 = ctypes.windll.user32
    log: list = []
    pg = types.SimpleNamespace(hotkey=lambda *k: log.append(("hotkey", k)), press=lambda k: log.append(("press", k)),
                               write=lambda *a, **k: log.append(("write", a)))
    state = {"fg": 0}

    def fake_set_fg(h):
        state["fg"] = h
        log.append(("SetForegroundWindow", h))
        return 1

    patches = (patch.object(user32, "SendInput", lambda n, arr, size: log.append(("SendInput", n)) or n),
               patch.object(user32, "keybd_event", lambda *a: log.append(("keybd_event", a))),
               patch.object(user32, "SetForegroundWindow", fake_set_fg),
               patch.object(user32, "ShowWindow", lambda h, c: log.append(("ShowWindow", h))),
               patch.object(user32, "IsIconic", lambda h: 0),
               patch.object(user32, "GetForegroundWindow", lambda: state["fg"]),
               patch.dict(sys.modules, {"pyautogui": pg}), patch("time.sleep"))
    with contextlib.ExitStack() as st:
        for p in patches:
            st.enter_context(p)
        with World(True):
            for what, fn in (("focus", lambda: real_os.focus(0x66)), ("hotkey", lambda: real_os.hotkey("ctrl", "w")),
                             ("write", lambda: real_os.write("https://x.y")), ("press", lambda: real_os.press("enter"))):
                try:
                    fn()
                    raised = ""
                except hands.InputRefused as exc:
                    raised = str(exc)
                check(f"protected: RealOS.{what} refuses with the fact line", raised == LINE, raised)
            check("protected: _send_unicode itself sends nothing (reports 0 sent)", BT._send_unicode("ab") == (0, 4))
            check("protected: nothing reached the fake user32 / pyautogui", log == [], str(log))
            check("protected: reading windows is not blocked", isinstance(real_os.foreground(), int))
        with World(False):
            check("clear: RealOS.focus fronts as before", real_os.focus(0x66) is True and ("SetForegroundWindow", 0x66) in log, str(log))
            real_os.hotkey("ctrl", "w")
            real_os.press("enter")
            ok = real_os.write("ab")
            check("clear: hotkey / press / SendInput reach the fakes as before",
                  ("hotkey", ("ctrl", "w")) in log and ("press", "enter") in log and ("SendInput", 4) in log and ok is True, str(log))

    # --- ac / kapat on a fake OS
    def setup():
        os_ = FakeOS()
        BT.reset_for_tests(os_)
        return os_

    A = "https://www.youtube.com/watch?v=AAA"
    B = "https://www.youtube.com/watch?v=BBB"
    with World(False):
        os_ = setup()
        BT.ac(A, nerede="yeni", baslik="Fragman Tepki")
        os_.win[2][0] = "Fragman Tepki - Opera"
        os_.fg = 1
        os_.keys.clear()
    with World(True):
        r = BT.ac(B, nerede="ayni", baslik="Video B")
        check("protected: ac(same tab) returns the refusal line", r == LINE, r)
        check("protected: ac(same tab) sent no key, fronted nothing, opened nothing else",
              os_.keys == [] and os_.focused == [] and os_.opened == [A], f"{os_.keys} {os_.focused} {os_.opened}")
        r = BT.kapat()
        check("protected: kapat returns the refusal line", r == LINE, r)
        check("protected: kapat sent no Ctrl+W, fronted nothing, the tab stays recorded",
              os_.keys == [] and os_.focused == [] and BT.son_sekme()[0] == A, f"{os_.keys} {os_.focused}")
        check("protected: read-only tab state is unchanged", "Fragman" in BT.durum() and BT.tarayici_basliklari() != [])
    with World(False):
        r = BT.ac(B, nerede="ayni", baslik="Video B")
        check("clear: same-tab open still sends Ctrl+L / address / Enter into the browser",
              ("ctrl+l",) in os_.keys and ("yaz", B) in os_.keys and ("enter",) in os_.keys and os_.focused == [2], f"{os_.keys} {r}")
        os_.win[2][0] = "Video B - Opera"
        os_.fg = 1
        os_.keys.clear()
        r = BT.kapat()
        check("clear: kapat still closes the tab with Ctrl+W", os_.keys == [("ctrl+w",)] and "KAPATILDI" in r, f"{os_.keys} {r}")

    # --- a game that starts between the check and the key: the OS layer raises, the tool turns it into the result
    class RaceOS(FakeOS):
        def hotkey(self, *keys):
            raise hands.InputRefused(LINE)

    with World(False):
        race = RaceOS()
        BT.reset_for_tests(race)
        BT.ac(A, nerede="yeni", baslik="Fragman Tepki")
        race.win[2][0] = "Fragman Tepki - Opera"
        race.fg = 1
        r1 = BT.kapat()
        r2 = BT.ac(B, nerede="ayni", baslik="Video B")
        check("race: an InputRefused from the OS layer is the tool result (kapat and ac)", r1 == LINE and r2 == LINE, f"{r1!r} {r2!r}")
    BT.reset_for_tests()


# ----------------------------------------------------------------------------- 5. tools/local.py media_control
def media_checks() -> None:
    print("tools/local.py media_control")
    user32 = ctypes.windll.user32
    keys: list = []
    audio_log: list = []

    class Audio:
        level, muted = 50.0, False

        def get(self):
            return {"level": Audio.level, "muted": Audio.muted}

        def set_level(self, p):
            audio_log.append(("level", p))

        def set_mute(self, m):
            audio_log.append(("mute", m))

    session: list = []

    def fake_session(method):
        session.append(method)
        return "OK:True"

    from tools import desk_system

    with patch.object(user32, "keybd_event", lambda *a: keys.append(a)), patch.object(desk_system, "AUDIO", Audio()), \
            patch.object(local, "_media_session_call", fake_session), patch("time.sleep"):
        with World(True):
            for act in ("volume_up", "volume_down", "mute", "play_pause", "play", "pause", "next", "prev", "stop"):
                r = local.media_control(act)
                check(f"protected: media_control({act}) sends no key and says what happened",
                      keys == [] and "tuş gönderilmedi" in r and "uygulandı" in r, f"{r!r} {keys}")
            check("protected: volume_up / volume_down / mute were served through the audio device (Core Audio)",
                  audio_log == [("level", 52.0), ("level", 48.0), ("mute", True)], str(audio_log))
            check("protected: transport commands were served through the media session, play != toggle",
                  session == ["TryTogglePlayPauseAsync", "TryPlayAsync", "TryPauseAsync", "TrySkipNextAsync",
                              "TrySkipPreviousAsync", "TryStopAsync"], str(session))
            with patch.object(local, "_get_now_playing", lambda: "NOW"):
                check("protected: reading what plays is not blocked and not refused", local.media_control("now_playing") == "NOW")
            session.clear()
            with patch.object(local, "_media_session_call", lambda m: "NO_SESSION"):
                r = local.media_control("next")
            check("protected: a failing key-free route returns the refusal (and why), still no key",
                  r.startswith(LINE) and "aktif medya oturumu yok" in r and keys == [], f"{r!r}")
            with patch.object(desk_system, "AUDIO", types.SimpleNamespace(get=lambda: (_ for _ in ()).throw(OSError("yok")))):
                r = local.media_control("volume_up")
            check("protected: a failing audio route returns the refusal, still no key", r.startswith(LINE) and keys == [], r)
        with World(False):
            r = local.media_control("volume_up")
            check("clear: volume_up still sends the key (old behaviour), audio untouched",
                  keys == [(0xAF, 0, 0, 0), (0xAF, 0, 2, 0)] and "Medya komutu gönderildi: volume_up" in r and len(audio_log) == 3,
                  f"{keys} {r}")

    # the PowerShell script of the key-free route: fixed method name filled in, never left as a placeholder
    seen: list = []

    def fake_run(cmd, **k):
        seen.append(cmd[-1])
        return types.SimpleNamespace(stdout="OK:True\n", stderr="")

    with patch.object(local.subprocess, "run", fake_run):
        out = local._media_session_call("TryStopAsync")
    check("the session call builds its script with the fixed method name", out == "OK:True" and "$session.TryStopAsync()" in seen[0]
          and "__METHOD__" not in seen[0], out)


# ----------------------------------------------------------------------------- 6. tools/uia_hands.py + tools/browser.py (focus-free hands)
def focus_free_checks() -> None:
    """The new senders: every UIA way (pattern, MSAA, pointer, keys) and the headed browser actions refuse on a protected game
    BEFORE anything is resolved, called, fronted or injected; a clear machine is unchanged. Fake backend, fake sensor."""
    print("tools/uia_hands.py, tools/browser.py (headed actions)")
    sys.path.insert(0, str(ROOT / "tests"))
    import focus_free_hands_test as FF
    from tools import browser as BR
    from tools import uia_hands as UH

    els = {"Tamam": FF.btn(), "Liste": FF.btn("ListItemControl", ("invoke",)),
           "Ad": FF.btn("EditControl", ("value",), state={"value": "", "read_only": False})}
    for protected in (True, False):
        with World(protected):
            be = FF.FakeBackend(dict(els))
            with FF.Run(be), patch.object(hands, "_anticheat_refusal", FF._REAL_REFUSAL):
                res = [UH.click("Tamam"), UH.click("Tamam", double=True), UH.click("Liste"), UH.click("Tamam", right=True),
                       UH.type_text("Ad", "x"), UH.type_text("Ad", "x" * 50, press_enter=True), UH.act_click("Tamam").line,
                       UH.act_type("Ad", "x").line]
            if protected:
                check("protected: uia_hands click / double / right / type (pattern, pointer and keys ways) return the refusal",
                      all(r == LINE for r in res), str(res))
                check("protected: nothing resolved, called, fronted, clicked or typed", be.log == [] and be.injected == [],
                      f"{be.log} {be.injected}")
            else:
                check("clear: the hand acts as designed", res[0].startswith("ÇAĞRILDI") and res[4].startswith("DEĞER AYARLANDI"),
                      str(res))
            ran: list = []
            actor = BR._BrowserActor()
            actor._handle = lambda action, kw: ran.append(action) or "ok"
            out = [actor.call(a, _timeout=3, **kw) for a, kw in (("open", {"url": "x"}), ("click", {"element_id": 1}),
                                                              ("type", {"text": "a"}), ("state", {}))]
            actor.close()
            if protected:
                check("protected: headed browser actions refuse and reach no worker", all(o == LINE or LINE[:40] in o for o in out)
                      and ran == [], f"{out} {ran}")
            else:
                check("clear: headed browser actions run", ran == ["open", "click", "type", "state"], str(ran))
    # a game that starts while a command waits in the queue is refused when the worker takes it
    import threading

    with World(False) as w:
        gate, ran = threading.Event(), []
        actor = BR._BrowserActor()

        def handle(action, kw):
            if action == "state":
                gate.wait(3)
            ran.append(action)
            return "ok"
        actor._handle = handle
        t = threading.Thread(target=lambda: actor.call("state", _timeout=5))
        t.start()
        import time as _t
        _t.sleep(0.15)
        box: list = []
        t2 = threading.Thread(target=lambda: box.append(actor.call("click", _timeout=6, element_id=1)))
        t2.start()
        _t.sleep(0.15)
        w.start_game()
        gate.set()
        t.join(5)
        t2.join(8)
        actor.close()
        check("a game started while the command was queued: it is refused, not run late",
              box and LINE[:40] in box[0] and "click" not in ran, f"{box} {ran}")


def main() -> int:
    backend_checks()
    ui_tree_checks()
    physical_checks()
    browser_checks()
    media_checks()
    focus_free_checks()
    print(f"\n{len(FAILS)} FAIL" if FAILS else "\nall ok")
    for f in FAILS:
        print("  FAIL:", f)
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
