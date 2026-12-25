"""Every remaining sender of real input still works while a protected game is REPORTED running (Eray 2026-12-15 lifted the
anti-cheat input limit; the sensor `perception/anticheat.py` only senses; `tests/anticheat_fact_test.py` covers
`tools/input_hands.py` `_session` and `tools/hands.py` `run`).

Covered here: `tools/hands.py` `Win32Backend` (`activate`, `set_cursor`, `mouse`; `focus_resolved` and `pointer_local` on
top), `tools/ui_tree.py` (`click_ui_element`, `type_into_ui_element`, `smooth_drag`), `core/physical_tasks.py`
(`walk_and_click`), `tools/browser_tabs.py` (`RealOS.focus / hotkey / write / press`, `_send_unicode`, `ac` same-tab, `kapat`),
`tools/local.py` `media_control`, `tools/uia_hands.py` (every focus-free way) and the headed actions of `tools/browser.py`.

Fakes only: a fake Service Control Manager / process snapshot drive the real sensor; a fake `user32`, a fake `pyautogui`, a
fake backend and fake audio take the place of the desktop. No input reaches the desktop.

Per entry point, with a protected game reported AND with a clear sensor: the call reaches the fake injector and the result
carries no game refusal text.
"""
from __future__ import annotations

import contextlib
import ctypes
import os
os.environ["JARVIS_HANDS_FOCUS_FREE"] = "0"   # this test measures the plain (pointer) path; focus-free is on by default since 2026-12-15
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
MARK = "çekirdek hile korumalı"   # the old refusal text: must never appear again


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
    for protected in (True, False):
        with World(protected):
            check("precondition", bool(ac.protected_game(fresh=True)) is protected)
            u = FakeU()
            be = win32_backend(u)
            be.activate(0x55)
            check(f"protected={protected}: activate(plain) fronts the window (SetForegroundWindow)",
                  ("SetForegroundWindow", 0x55) in u.log, str(u.log))
            u.log.clear()
            be.activate(0x56, aggressive=True)
            check(f"protected={protected}: activate(aggressive) sends F24 and fronts",
                  [c for c in u.log if c[0] == "keybd_event"] and ("SetForegroundWindow", 0x56) in u.log, str(u.log))
            u.log.clear()
            be.set_cursor(7, 8)
            be.mouse(0x0002)
            be.mouse(0x0800, 120)
            be.mouse(0x0004)
            check(f"protected={protected}: set_cursor / mouse DOWN / WHEEL / UP reach user32",
                  ("SetCursorPos", 7, 8) in u.log
                  and [c[1] for c in u.log if c[0] == "mouse_event"] == [0x0002, 0x0800, 0x0004], str(u.log))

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
                check(f"protected={protected}: pointer_local click works", (not err) and text.startswith("CLICKED")
                      and ("mouse", 2) in B.ev, f"{text} {B.ev}")
            finally:
                hands.BACKEND = saved
            hands.BACKEND = be
            try:
                win = hands.Win(hwnd=0x55, title="Notepad", pid=1, proc="notepad.exe")
                u.log.clear()
                _got, ok, detail = hands.focus_resolved(win)
                check(f"protected={protected}: focus_resolved tries to front the window, no game refusal",
                      MARK not in detail and ("SetForegroundWindow", 0x55) in u.log, f"{ok} {detail} {u.log}")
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

    for protected in (True, False):
        with World(protected):
            pg = FakePyAutoGUI()
            resolved.clear()
            res, ctrl = run_all(pg)
            check(f"protected={protected}: click / type / drag behave as designed",
                  res[0].startswith("TIKLANDI") and res[3].startswith("YAZILDI") and res[4].startswith("SÜRÜKLENDİ"), str(res))
            names = [c[0] for c in pg.calls]
            check(f"protected={protected}: pyautogui got move+click, rightClick, doubleClick, hotkeys, press, dragTo",
                  {"moveTo", "click", "rightClick", "doubleClick", "hotkey", "press", "dragTo"} <= set(names), str(names))
            check(f"protected={protected}: the target window was fronted", ("Notepad", True) in resolved, str(resolved))

    # a game that starts MID-type: the call is not stopped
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
        check("mid-call: a game starting during typing does not stop it", r.startswith("YAZILDI") and MARK not in r,
              f"{r!r} {pg.calls}")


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

    for protected in (True, False):
        with World(protected):
            res, pg, moved = run()
            check(f"protected={protected}: walk_and_click walks, moves and clicks",
                  res.get("ok") is True and res.get("clicked") is True and [c[0] for c in pg.calls] == ["moveTo", "click"]
                  and len(moved) == 1, f"{res} {pg.calls}")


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
        for protected in (True, False):
            with World(protected):
                log.clear()
                check(f"protected={protected}: RealOS.focus fronts", real_os.focus(0x66) is True and ("SetForegroundWindow", 0x66) in log, str(log))
                real_os.hotkey("ctrl", "w")
                real_os.press("enter")
                ok = real_os.write("ab")
                check(f"protected={protected}: hotkey / press / SendInput reach the fakes",
                      ("hotkey", ("ctrl", "w")) in log and ("press", "enter") in log and ("SendInput", 4) in log and ok is True, str(log))
                check(f"protected={protected}: _send_unicode sends", BT._send_unicode("ab") == (4, 0) or BT._send_unicode("ab")[0] > 0)

    # --- ac / kapat on a fake OS
    def setup():
        os_ = FakeOS()
        BT.reset_for_tests(os_)
        return os_

    A = "https://www.youtube.com/watch?v=AAA"
    B = "https://www.youtube.com/watch?v=BBB"
    for protected in (True, False):
        with World(False):
            os_ = setup()
            BT.ac(A, nerede="yeni", baslik="Fragman Tepki")
            os_.win[2][0] = "Fragman Tepki - Opera"
            os_.fg = 1
            os_.keys.clear()
            os_.focused.clear()
        with World(protected):
            r = BT.ac(B, nerede="ayni", baslik="Video B")
            check(f"protected={protected}: ac(same tab) sends Ctrl+L / address / Enter into the browser, no refusal",
                  ("ctrl+l",) in os_.keys and ("yaz", B) in os_.keys and ("enter",) in os_.keys and os_.focused == [2]
                  and MARK not in r, f"{os_.keys} {r}")
            os_.win[2][0] = "Video B - Opera"
            os_.fg = 1
            os_.keys.clear()
            r = BT.kapat()
            check(f"protected={protected}: kapat closes the tab with Ctrl+W, no refusal",
                  os_.keys == [("ctrl+w",)] and "KAPATILDI" in r and MARK not in r, f"{os_.keys} {r}")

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

    from tools import desk_system

    check("the key-free media route is gone", not hasattr(local, "_media_session_call")
          and not hasattr(local, "_media_without_input"))
    with patch.object(user32, "keybd_event", lambda *a: keys.append(a)), patch.object(desk_system, "AUDIO", Audio()), \
            patch("time.sleep"):
        for protected in (True, False):
            keys.clear()
            with World(protected):
                for act in ("volume_up", "play_pause", "next"):
                    r = local.media_control(act)
                    check(f"protected={protected}: media_control({act}) sends the key, no refusal",
                          MARK not in r and "tuş gönderilmedi" not in r, r)
                check(f"protected={protected}: three keys went down and up", len(keys) == 6, str(keys))


# ----------------------------------------------------------------------------- 6. tools/uia_hands.py + tools/browser.py (focus-free hands)
def focus_free_checks() -> None:
    """The focus-free hands (every UIA way) and the headed browser actions run while a protected game is reported; fake
    backend, fake sensor."""
    print("tools/uia_hands.py, tools/browser.py (headed actions)")
    sys.path.insert(0, str(ROOT / "tests"))
    import focus_free_hands_test as FF
    from tools import browser as BR
    from tools import uia_hands as UH

    els = {"Tamam": FF.btn(), "Liste": FF.btn("ListItemControl", ("invoke",)),
           "Ad": FF.btn("EditControl", ("value",), state={"value": "", "read_only": False})}
    for protected in (True, False):
        with World(protected):
            from copy import deepcopy
            be = FF.FakeBackend(deepcopy(els))
            with FF.Run(be):
                res = [UH.click("Tamam"), UH.click("Liste"), UH.type_text("Ad", "x"), UH.act_click("Tamam").line]
            check(f"protected={protected}: uia_hands acts as designed",
                  all(r.startswith("DOĞRULANAMADI —") and "ÇAĞRILDI: 'Tamam' (ButtonControl)" in r
                      and UH.UNCHANGED_LINE in r for r in (res[0], res[3]))
                  and res[2].startswith("DEĞER AYARLANDI") and all(MARK not in r for r in res), str(res))
            ran: list = []
            actor = BR._BrowserActor()
            actor._handle = lambda action, kw: ran.append(action) or "ok"
            out = [actor.call(a, _timeout=3, **kw) for a, kw in (("open", {"url": "x"}), ("click", {"element_id": 1}),
                                                              ("type", {"text": "a"}), ("state", {}))]
            actor.close()
            check(f"protected={protected}: headed browser actions run", ran == ["open", "click", "type", "state"]
                  and all(o == "ok" for o in out), f"{out} {ran}")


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
