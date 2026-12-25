"""Hands that report what they did (step 1 of "one set of hands").

A GUI action is not proof of success (CLAUDE.md): after every input tool the result says, from Win32 / UIA facts and no
vision call, which window was in front, which element had focus and (for typing) what the element now holds. A tool may
name a target `window` (title substring or 0x handle): it is focused and verified first. The off-primary-monitor click
that the external computer-use MCP refuses is done here with the virtual desktop and per-monitor DPI handled.

All OS access goes through `BACKEND` (tests swap in a fake); the module never raises into the turn.
"""
from __future__ import annotations

import ctypes
import re
import sys
import threading
import time
from dataclasses import dataclass, field

from core.jarvis_log import swallowed as _swallowed

_OK = sys.platform == "win32"
_HEX_RE = re.compile(r"^\s*(?:0x([0-9a-fA-F]+)|(\d{4,}))\s*$")   # a window handle: 0x1A2B or a long decimal

# Tool families: what each address style reaches. Used only to list the OTHER families that exist as tools when one
# fails (generated from the connected tool list, not per-scenario advice).
FAMILIES = (
    ("pointer", ("click", "move", "drag", "scroll"), "ekran noktası (x, y; ana monitörün solundaki/üstündeki monitörde negatif olur)"),
    ("named-control", ("tap", "find", "ui_tree"), "arayüz öğesi adıyla"),
    ("keyboard", ("type", "press"), "odaktaki öğe (window alanı önce hangi pencereye odak verileceğini seçer)"),
    ("window", ("focus", "windows"), "pencere başlığı / pid ile"),
)
POINTER_TOOLS = ("click", "move", "drag", "scroll")
WINDOW_FIELD_TOOLS = ("click", "move", "drag", "scroll", "type", "press")   # accept the optional `window` field
KEYBOARD_TOOLS = ("type", "press")   # without an explicit window they must not land in a foreign foreground window
REPORTED_TOOLS = WINDOW_FIELD_TOOLS + ("tap", "focus")
# Every helper-MCP tool that injects input or takes the foreground (the MCP's full list is click, drag, find, focus,
# indicator, move, press, read_text, screenshot, scroll, see, tap, type, ui_tree, wait, windows; the rest only read).
INPUT_TOOLS = POINTER_TOOLS + KEYBOARD_TOOLS + ("tap", "focus")
TARGET_TOOLS = ("ui_tree", "find", "tap", "wait")   # the MCP addresses these by title substring or pid, never by handle
_SETTLE_SEC = 0.6   # engineering: how long a restoring editor gets to load its session before the readback
CAPTURE_TOOLS = ("read_text", "screenshot", "see")   # the MCP captures only the primary screen: routed here


_MOUSE_UP_FLAGS = 0x0004 | 0x0010 | 0x0040 | 0x0100   # MOUSEEVENTF_LEFTUP | RIGHTUP | MIDDLEUP | XUP


@dataclass(frozen=True)
class Win:
    hwnd: int
    title: str
    pid: int = 0
    proc: str = ""
    rect: tuple = (0, 0, 0, 0)
    monitor: int = -1

    def label(self) -> str:
        where = f", monitör {self.monitor}" if self.monitor >= 0 else ""
        return f"«{self.title[:60]}» ({self.proc or '?'}, 0x{self.hwnd:X}{where})"


# ----------------------------------------------------------------------------- Win32 backend
class Win32Backend:
    """Thin ctypes layer. Own `WinDLL` copies: argtypes set here never leak to other modules using `windll.user32`."""

    def __init__(self):
        from ctypes import wintypes as w

        self.w = w
        self.u = ctypes.WinDLL("user32", use_last_error=True)
        self.k = ctypes.WinDLL("kernel32", use_last_error=True)
        u, k = self.u, self.k
        u.GetForegroundWindow.restype = w.HWND
        for fn in ("IsWindow", "IsIconic", "IsWindowVisible", "SetForegroundWindow", "BringWindowToTop"):
            getattr(u, fn).argtypes = [w.HWND]
        u.ShowWindow.argtypes = [w.HWND, ctypes.c_int]
        u.GetWindowRect.argtypes = [w.HWND, ctypes.POINTER(w.RECT)]
        u.GetWindowThreadProcessId.argtypes = [w.HWND, ctypes.POINTER(w.DWORD)]
        u.GetWindowThreadProcessId.restype = w.DWORD
        u.GetWindowTextLengthW.argtypes = [w.HWND]
        u.GetWindowTextW.argtypes = [w.HWND, w.LPWSTR, ctypes.c_int]
        u.GetAncestor.argtypes = [w.HWND, w.UINT]
        u.GetAncestor.restype = w.HWND
        u.WindowFromPoint.argtypes = [w.POINT]
        u.WindowFromPoint.restype = w.HWND
        u.AttachThreadInput.argtypes = [w.DWORD, w.DWORD, w.BOOL]
        u.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
        u.GetCursorPos.argtypes = [ctypes.POINTER(w.POINT)]
        u.mouse_event.argtypes = [w.DWORD, w.DWORD, w.DWORD, ctypes.c_int, ctypes.c_size_t]
        u.keybd_event.argtypes = [ctypes.c_ubyte, ctypes.c_ubyte, w.DWORD, ctypes.c_size_t]
        u.GetSystemMetrics.argtypes = [ctypes.c_int]
        try:
            u.SetThreadDpiAwarenessContext.argtypes = [ctypes.c_void_p]
            u.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
        except AttributeError:
            pass
        u.GetWindow.argtypes = [w.HWND, w.UINT]
        u.GetWindow.restype = w.HWND
        u.GetClassNameW.argtypes = [w.HWND, w.LPWSTR, ctypes.c_int]
        u.GetWindowLongW.argtypes = [w.HWND, ctypes.c_int]
        u.GetWindowLongW.restype = ctypes.c_long
        self.dwm = ctypes.WinDLL("dwmapi")
        self.dwm.DwmGetWindowAttribute.argtypes = [w.HWND, w.DWORD, ctypes.c_void_p, w.DWORD]
        try:
            u.SwitchToThisWindow.argtypes = [w.HWND, w.BOOL]
        except AttributeError:
            pass
        k.GetCurrentThreadId.restype = w.DWORD
        k.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
        k.OpenProcess.restype = w.HANDLE
        k.QueryFullProcessImageNameW.argtypes = [w.HANDLE, w.DWORD, w.LPWSTR, ctypes.POINTER(w.DWORD)]
        k.CloseHandle.argtypes = [w.HANDLE]

    # per-monitor-v2 DPI for this thread: every coordinate below is a physical virtual-desktop pixel, the unit of
    # `windows` / `ui_tree` (the MCP reports physical pixels) whatever the process's own awareness is.
    def dpi(self):
        outer = self

        class _Ctx:
            def __enter__(self_):
                self_.old = None
                try:
                    self_.old = outer.u.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
                except (AttributeError, OSError):
                    pass

            def __exit__(self_, *exc):
                if self_.old:
                    try:
                        outer.u.SetThreadDpiAwarenessContext(ctypes.c_void_p(self_.old))
                    except (AttributeError, OSError):
                        pass

        return _Ctx()

    def foreground(self) -> int:
        return int(self.u.GetForegroundWindow() or 0)

    def is_window(self, h) -> bool:
        return bool(h) and bool(self.u.IsWindow(h))

    def title(self, h) -> str:
        n = self.u.GetWindowTextLengthW(h)
        if n <= 0:
            return ""
        buf = ctypes.create_unicode_buffer(n + 1)
        self.u.GetWindowTextW(h, buf, n + 1)
        return buf.value.strip()

    def pid(self, h) -> int:
        p = self.w.DWORD(0)
        self.u.GetWindowThreadProcessId(h, ctypes.byref(p))
        return int(p.value)

    def proc(self, pid) -> str:
        hp = self.k.OpenProcess(0x1000, False, pid)   # PROCESS_QUERY_LIMITED_INFORMATION
        if not hp:
            return ""
        try:
            buf = ctypes.create_unicode_buffer(520)
            n = self.w.DWORD(520)
            if self.k.QueryFullProcessImageNameW(hp, 0, buf, ctypes.byref(n)):
                return buf.value.replace("/", "\\").rsplit("\\", 1)[-1]
        finally:
            self.k.CloseHandle(hp)
        return ""

    def rect(self, h) -> tuple:
        with self.dpi():
            r = self.w.RECT()
            if self.u.GetWindowRect(h, ctypes.byref(r)):
                return (r.left, r.top, r.right, r.bottom)
        return (0, 0, 0, 0)

    def iconic(self, h) -> bool:
        return bool(self.u.IsIconic(h))

    def top_windows(self) -> list:
        """Visible, titled, real top-level windows, z-order (topmost first); reuses the app-wide window filter."""
        from tools.window_state import list_windows

        return list(list_windows().keys())

    def facts(self, h) -> dict:
        """Win32 facts that tell a real main window from a frame: class, visible, DWM-cloaked, owner, extended style."""
        buf = ctypes.create_unicode_buffer(256)
        self.u.GetClassNameW(h, buf, 256)
        cloaked = self.w.DWORD(0)
        try:
            self.dwm.DwmGetWindowAttribute(h, 14, ctypes.byref(cloaked), 4)   # DWMWA_CLOAKED
        except OSError:
            pass
        return {"cls": buf.value, "visible": bool(self.u.IsWindowVisible(h)), "cloaked": bool(cloaked.value),
                "owner": int(self.u.GetWindow(h, 4) or 0),   # GW_OWNER
                "exstyle": int(self.u.GetWindowLongW(h, -20)) & 0xFFFFFFFF}   # GWL_EXSTYLE

    def pid_windows(self, pid) -> list:
        """Visible top-level windows of one process in z-order (titled or not): the set a by-pid lookup chooses from."""
        w = self.w
        out: list = []
        cb_t = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)

        def _cb(h, _lp):
            if self.u.IsWindowVisible(h) and self.pid(h) == pid:
                out.append(int(h))
            return True

        self.u.EnumWindows.argtypes = [cb_t, w.LPARAM]
        self.u.EnumWindows(cb_t(_cb), 0)
        return out

    def content(self, h, timeout=1.5) -> tuple:
        """(descendant count capped at 60, control type of the window) from UIA; (-1, "") when unreadable. Runs in a
        worker so a hung target app cannot stall the turn."""
        box: list = []

        def _work():
            try:
                import uiautomation as auto

                with auto.UIAutomationInitializerInThread():
                    root = auto.ControlFromHandle(int(h))
                    if root is None:
                        return
                    n, stack = 0, [(root, 0)]
                    while stack and n < 60:
                        node, depth = stack.pop()
                        if depth >= 3:
                            continue
                        kids = node.GetChildren()
                        n += len(kids)
                        stack.extend((k, depth + 1) for k in kids)
                    box.append((n, str(root.ControlTypeName or "")))
            except Exception:  # noqa: BLE001 — UIA is best effort
                _swallowed()

        t = threading.Thread(target=_work, daemon=True)
        t.start()
        t.join(timeout)
        return box[0] if box else (-1, "")

    def monitors(self) -> list:
        """[(left, top, right, bottom, primary)] physical px; primary first, the others by position."""
        w = self.w
        out = []

        class _MI(ctypes.Structure):
            _fields_ = [("cbSize", w.DWORD), ("rcMonitor", w.RECT), ("rcWork", w.RECT), ("dwFlags", w.DWORD)]

        cb_t = ctypes.WINFUNCTYPE(w.BOOL, w.HANDLE, w.HDC, ctypes.POINTER(w.RECT), w.LPARAM)

        def _cb(hmon, _dc, _rc, _lp):
            mi = _MI()
            mi.cbSize = ctypes.sizeof(_MI)
            if self.u.GetMonitorInfoW(hmon, ctypes.byref(mi)):
                r = mi.rcMonitor
                out.append((r.left, r.top, r.right, r.bottom, bool(mi.dwFlags & 1)))
            return True

        self.u.GetMonitorInfoW.argtypes = [w.HANDLE, ctypes.POINTER(_MI)]
        self.u.EnumDisplayMonitors.argtypes = [w.HDC, ctypes.POINTER(w.RECT), cb_t, w.LPARAM]
        with self.dpi():
            self.u.EnumDisplayMonitors(None, None, cb_t(_cb), 0)
        out.sort(key=lambda m: (not m[4], m[0], m[1]))
        return out

    def activate(self, h, aggressive=False) -> None:
        u = self.u
        if u.IsIconic(h):
            u.ShowWindow(h, 9)   # SW_RESTORE
        if aggressive:
            # Windows grants foreground only to the input owner: an injected key (F24: no menu side effect, unlike
            # Alt) plus attaching to the foreground thread's input queue lets the call through.
            from core.task_engine.resources import own_input

            fg = u.GetForegroundWindow()
            cur = self.k.GetCurrentThreadId()
            fgt = u.GetWindowThreadProcessId(fg, None) if fg else 0
            with own_input():
                u.keybd_event(0x87, 0, 0, 0)
                u.keybd_event(0x87, 0, 2, 0)
            attached = bool(fgt) and fgt != cur and u.AttachThreadInput(cur, fgt, True)
            try:
                u.BringWindowToTop(h)
                if not u.SetForegroundWindow(h) and u.GetForegroundWindow() != h:
                    try:
                        u.SwitchToThisWindow(h, True)   # the shell's own fallback; sends no input
                    except AttributeError:
                        pass
            finally:
                if attached:
                    u.AttachThreadInput(cur, fgt, False)
        else:
            u.SetForegroundWindow(h)

    def root_of(self, h) -> int:
        return int(self.u.GetAncestor(h, 2) or 0) if h else 0   # GA_ROOT

    def window_at(self, x, y) -> int:
        with self.dpi():
            return self.root_of(self.u.WindowFromPoint(self.w.POINT(int(x), int(y))))

    def focused(self, timeout=2.0) -> tuple:
        """(name, role, value) of the focused UI element via UIA; ("", "", "") when unreadable. Password values stay
        hidden. Runs in a worker so a hung target app cannot stall the turn."""
        box: list = []

        def _work():
            try:
                import uiautomation as auto

                with auto.UIAutomationInitializerInThread():
                    c = auto.GetFocusedControl()
                    if c is None:
                        return
                    name, role, value = (c.Name or "").strip(), str(c.ControlTypeName or ""), ""
                    if not getattr(c, "IsPassword", False):
                        try:
                            vp = c.GetValuePattern()
                            value = str(vp.Value or "") if vp is not None else ""
                        except Exception:  # noqa: BLE001 — pattern absent on this element
                            value = ""
                        if not value:
                            try:
                                tp = c.GetTextPattern()
                                value = str(tp.DocumentRange.GetText(4000) or "") if tp is not None else ""
                            except Exception:  # noqa: BLE001
                                value = ""
                    box.append((name, role, value))
            except Exception:  # noqa: BLE001 — UIA is best effort
                _swallowed()

        t = threading.Thread(target=_work, daemon=True)
        t.start()
        t.join(timeout)
        return box[0] if box else ("", "", "")

    def snapshot(self, hwnd) -> dict:
        """UIA facts of one window (document values, tab names, text labels); {} when unreadable."""
        from tools import screen_text

        return screen_text.uia_snapshot(hwnd)

    # --- pointer
    def set_cursor(self, x, y) -> tuple:
        with self.dpi():
            self.u.SetCursorPos(int(x), int(y))
            p = self.w.POINT()
            self.u.GetCursorPos(ctypes.byref(p))
            return (int(p.x), int(p.y))

    def mouse(self, flags, data=0) -> None:
        self.u.mouse_event(flags, 0, 0, data, 0)

    def sleep(self, s) -> None:
        time.sleep(s)


class _NoBackend:
    """Non-Windows / failed init: every query is empty, so every report degrades to nothing."""

    def __getattr__(self, name):
        def _f(*a, **k):
            return {"foreground": 0, "title": "", "pid": 0, "proc": "", "iconic": False, "top_windows": [],
                    "monitors": [], "focused": ("", "", ""), "is_window": False, "root_of": 0, "window_at": 0,
                    "rect": (0, 0, 0, 0), "set_cursor": (0, 0)}.get(name)

        return _f


def _make_backend():
    if not _OK:
        return _NoBackend()
    try:
        return Win32Backend()
    except Exception:  # noqa: BLE001
        _swallowed()
        return _NoBackend()


BACKEND = _make_backend()


# ----------------------------------------------------------------------------- facts
_last_lock = threading.Lock()
_last: dict = {"hwnd": 0, "title": ""}   # the window the previous step opened / focused


def remember(win) -> None:
    with _last_lock:
        _last["hwnd"], _last["title"] = (win.hwnd, win.title) if win else (0, "")


def monitor_index(rect) -> int:
    try:
        mons = BACKEND.monitors()
        if not mons:
            return -1
        cx, cy = (rect[0] + rect[2]) // 2, (rect[1] + rect[3]) // 2
        for i, m in enumerate(mons):
            if m[0] <= cx < m[2] and m[1] <= cy < m[3]:
                return i
        return min(range(len(mons)), key=lambda i: abs((mons[i][0] + mons[i][2]) // 2 - cx)
                   + abs((mons[i][1] + mons[i][3]) // 2 - cy))
    except Exception:  # noqa: BLE001
        _swallowed()
        return -1


def win_of(hwnd) -> Win | None:
    """Facts about one window; None when it is gone."""
    try:
        if not BACKEND.is_window(hwnd):
            return None
        pid = BACKEND.pid(hwnd)
        rect = BACKEND.rect(hwnd)
        return Win(int(hwnd), BACKEND.title(hwnd), pid, BACKEND.proc(pid), rect, monitor_index(rect))
    except Exception:  # noqa: BLE001
        _swallowed()
        return None


def foreground_win() -> Win | None:
    try:
        h = BACKEND.foreground()
        return win_of(h) if h else None
    except Exception:  # noqa: BLE001
        _swallowed()
        return None


# ----------------------------------------------------------------------------- window resolution
# A title (or an app's name) can match several top-level windows: an app's real window plus an empty frame, a hidden
# helper, a minimised copy. The helper MCP refuses such a title ("multiple windows match"), and a first-match guess can
# land on the empty frame. The hands resolve it from Win32 / UIA facts (never app names): the on-screen window with
# content wins; when two equally real windows remain nothing is guessed, they are listed with their handles.
_EX_TOOLWINDOW = 0x80
_EX_APPWINDOW = 0x40000
_EX_NOACTIVATE = 0x08000000


@dataclass(frozen=True)
class Facts:
    win: Win
    cls: str = ""
    visible: bool = True
    cloaked: bool = False
    iconic: bool = False
    owner: int = 0
    exstyle: int = 0
    content: int = -2      # UIA descendants (capped); -1 = unreadable, -2 = not probed
    ctype: str = ""        # UIA control type of the window itself

    def frame_like(self) -> bool:
        """Owned window, tool window or one that never takes activation: a frame, not an app's main window."""
        tool = bool(self.exstyle & _EX_TOOLWINDOW) and not (self.exstyle & _EX_APPWINDOW)
        return bool(self.owner) or tool or bool(self.exstyle & _EX_NOACTIVATE)

    def key(self) -> tuple:
        """Lower is better, compared left to right; equal keys are equally real (no further guess)."""
        r = self.win.rect
        no_area = (r[2] - r[0] <= 1 or r[3] - r[1] <= 1) and not self.iconic
        return (not self.visible or self.cloaked, no_area, self.content == 0, self.iconic, self.frame_like(),
                self.ctype not in ("", "WindowControl"))

    def hint(self, fg=0) -> str:
        r = self.win.rect
        parts = [f"{r[2] - r[0]}x{r[3] - r[1]}"]
        if self.content != -2:   # -2 = not probed
            parts.append("içerik okunamadı" if self.content < 0 else "ağaç boş" if self.content == 0
                         else f"{self.content}{'+' if self.content >= 60 else ''} öğe")
        if self.cls:
            parts.append(f"sınıf {self.cls}")
        if self.iconic:
            parts.append("simge durumunda")
        if not self.visible or self.cloaked:
            parts.append("görünmüyor")
        if self.frame_like():
            parts.append("çerçeve/araç penceresi")
        if fg and self.win.hwnd == fg:
            parts.append("önde")
        return ", ".join(parts)

    def line(self, fg=0) -> str:
        w = self.win
        return f"0x{w.hwnd:X} «{w.title[:50]}» pid {w.pid} {w.proc or '?'} | {self.hint(fg)}"


@dataclass
class Resolution:
    win: Win | None = None                       # the one chosen window
    cands: list = field(default_factory=list)    # every Facts that matched
    tied: list = field(default_factory=list)     # >1: equally real windows, nothing chosen
    spec: str = ""

    @property
    def ambiguous(self) -> bool:
        return self.win is None and len(self.tied) > 1


def facts_of(win, probe=False) -> Facts:
    """Facts of one window; `probe` adds the UIA content count (a tree walk: only for windows that compete)."""
    extra, content, iconic = {}, (-2, ""), False
    try:
        fn = getattr(BACKEND, "facts", None)
        got = fn(win.hwnd) if callable(fn) else None
        extra = got if isinstance(got, dict) else {}
        if probe:
            cfn = getattr(BACKEND, "content", None)
            c = cfn(win.hwnd) if callable(cfn) else None
            content = c if isinstance(c, tuple) and len(c) == 2 else (-1, "")
        iconic = bool(BACKEND.iconic(win.hwnd))
    except Exception:  # noqa: BLE001
        _swallowed()
    return Facts(win, str(extra.get("cls", "")), bool(extra.get("visible", True)), bool(extra.get("cloaked", False)),
                 iconic, int(extra.get("owner", 0) or 0), int(extra.get("exstyle", 0) or 0), content[0], content[1])


def _decide(res: Resolution, wins) -> Resolution:
    if len(wins) == 1:
        res.cands = [facts_of(wins[0])]
        res.win = wins[0]
        return res
    res.cands = [facts_of(w, probe=True) for w in wins]
    best = min(f.key() for f in res.cands)
    top = [f for f in res.cands if f.key() == best]
    if len(top) == 1:
        res.win = top[0].win
    else:
        res.tied = top
    return res


def resolve_window(spec=None, pid=None) -> Resolution:
    """One real window from a handle (int / 0x... / long decimal), a title substring or a process id. Several matches
    are narrowed by exact title, then by facts; equally real ones stay `tied` and nothing is chosen."""
    res = Resolution(spec=str(spec) if spec not in (None, "") else (f"pid {pid}" if pid not in (None, "") else ""))
    try:
        if pid not in (None, "") and spec in (None, ""):
            want = int(pid)
            wins = [w for w in (win_of(h) for h in BACKEND.top_windows()) if w is not None and w.pid == want]
            return _decide(res, wins) if wins else res
        if isinstance(spec, int) and not isinstance(spec, bool):
            res.win = win_of(spec)
            return res
        s = str(spec or "").strip()
        m = _HEX_RE.match(s)
        if m:
            res.win = win_of(int(m.group(1), 16) if m.group(1) else int(m.group(2)))
            if res.win is not None:
                return res
        if not s:
            return res
        low = s.casefold()
        fg = BACKEND.foreground()
        order = ([fg] if fg else []) + [h for h in BACKEND.top_windows() if h != fg]
        wins = [w for w in (win_of(h) for h in order if low in BACKEND.title(h).casefold()) if w is not None]
        exact = [w for w in wins if w.title.casefold() == low]
        wins = exact or wins   # an exact title beats substring matches
        return _decide(res, wins) if wins else res
    except Exception:  # noqa: BLE001
        _swallowed()
    return res


def find_window(spec) -> Win | None:
    """Legacy single-window lookup: the resolved window; when equally real ones tie, the first of them (foreground,
    then z-order). Tool paths use `resolve_window` so a tie is reported instead of guessed."""
    res = resolve_window(spec)
    return res.win or (res.tied[0].win if res.tied else None)


def ambiguity_text(res: Resolution) -> str:
    """The tool-result text for a tie: every equally real window with the ids that address it."""
    fg = 0
    try:
        fg = BACKEND.foreground()
    except Exception:  # noqa: BLE001
        _swallowed()
    rows = "\n".join("  - " + f.line(fg) for f in res.tied)
    return (f"«{res.spec[:50]}» {len(res.tied)} eşit gerçeklikte pencereyle eşleşiyor, tahmin etmedim. "
            f"Birini `window=0x<tutamaç>` ile seç:\n{rows}")


def windows_block(spec="", limit=12) -> str:
    """Handles of the open windows (those matching `spec` when given) for a follow-up call and for failures."""
    try:
        fg = BACKEND.foreground()
        wins = [w for w in (win_of(h) for h in BACKEND.top_windows()) if w is not None]
        if spec:
            low = str(spec).casefold()
            wins = [w for w in wins if low in w.title.casefold()] or wins
        if not wins:
            return ""
        count: dict = {}
        for w in wins:
            count[w.title.casefold()] = count.get(w.title.casefold(), 0) + 1
        rows = []
        for w in wins[:limit]:
            dup = f"; aynı başlıkta {count[w.title.casefold()]} pencere" if count[w.title.casefold()] > 1 else ""
            rows.append("  - " + facts_of(w).line(fg) + dup)
        more = f"\n  (+{len(wins) - limit} pencere daha)" if len(wins) > limit else ""
        return "[pencereler] hedef için `window=0x<tutamaç>`:\n" + "\n".join(rows) + more
    except Exception:  # noqa: BLE001
        _swallowed()
        return ""


_NET_WRAP = re.compile(r'Exception calling "[^"]*" with "\d+" argument\(s\):\s*')


def clean_error(text) -> str:
    """The helper's message without the PowerShell method-call wrapper and the quotes around it (format only)."""
    t = _NET_WRAP.sub("", str(text or ""))
    return re.sub(r'^(ERROR\s+)"(.*)"\s*$', r"\1\2", t, flags=re.S)


def blocker_text(target=None) -> str:
    """Who holds the foreground (title, process, pid, class) so a refused focus can be acted on."""
    fg = foreground_win()
    if fg is None:
        return "önde okunabilir pencere yok (kilit ekranı, masaüstü ya da yükseltilmiş bir uygulama olabilir)"
    f = facts_of(fg)
    text = f"önde hâlâ {fg.label()} (pid {fg.pid}" + (f", sınıf {f.cls}" if f.cls else "") + ")"
    if target is not None:
        t = facts_of(target)
        if t.frame_like():
            text += (f"; hedef {target.label()} bir çerçeve/araç penceresi, etkinleştirilemez: ana pencereyi "
                     f"`windows` listesinden seç")
        elif t.iconic:
            text += "; hedef simge durumunda"
    return text


def focus_resolved(win, settle=0.9) -> tuple:
    """Bring an already resolved window to the front and VERIFY it. -> (Win, ok, detail). On success the window is
    remembered as the previous step's window; on refusal the detail names who kept the foreground."""
    deadline = time.monotonic() + settle
    attempt = 0
    while True:
        try:
            BACKEND.activate(win.hwnd, aggressive=attempt > 0)
        except Exception:  # noqa: BLE001
            _swallowed()
        attempt += 1
        end = time.monotonic() + (0.2 if attempt == 1 else 0.35)
        while time.monotonic() < end:
            if _is_front(win.hwnd):
                now = win_of(win.hwnd) or win
                remember(now)
                return now, True, ""
            BACKEND.sleep(0.03)
        if time.monotonic() >= deadline or attempt >= 3:
            break
    return win, False, "Windows odağı vermedi; " + blocker_text(win)


def focus_window(spec, settle=0.9, pid=None) -> tuple:
    """Resolve a window (handle / title / pid) and bring it to the front, VERIFIED. -> (Win|None, ok, detail). None =
    nothing matched, or equally real windows tied (the detail then lists them)."""
    res = resolve_window(spec, pid)
    if res.ambiguous:
        return None, False, ambiguity_text(res)
    if res.win is None:
        return None, False, f"pencere bulunamadı: {res.spec[:60]}"
    return focus_resolved(res.win, settle)


def _is_front(hwnd) -> bool:
    fg = BACKEND.foreground()
    return bool(fg) and (fg == hwnd or BACKEND.root_of(fg) == hwnd)


def bring_to_front(hwnd, title="") -> str:
    """For `open_target`: front the window it just verified, say where it is. "" when the handle is not that window
    (e.g. an unverifiable fake) so the caller's text is unchanged."""
    try:
        if not BACKEND.is_window(hwnd) or (title and BACKEND.title(hwnd) != title):
            return ""
        win, ok, detail = focus_window(int(hwnd))
        if ok:
            return f" | önde: {win.label()}{content_note(win)}"
        return f" | ÖNE GETİRİLEMEDİ: {win.label() if win else title} — {detail}"
    except Exception:  # noqa: BLE001
        _swallowed()
        return ""


def _view(value: str, edge: int = 60) -> str:
    """A field value for one report line: whole when short, else head ... tail with the length (a line break shows as a
    return arrow)."""
    v = value.replace("\r", "").replace("\n", "⏎")
    return v if len(v) <= 2 * edge else f"{v[:edge]}…{v[-edge:]} ({len(v)} kar.)"


def content_note(win) -> str:
    """What the window already holds, from UIA (no capture, any monitor): tabs and the text of its document / edit
    field. Tells Lucy that an app which restored a session is NOT empty. "" when nothing is readable."""
    try:
        snap = BACKEND.snapshot(win.hwnd) or {}
        late = ""
        if snap.get("docs") and not any(d[2].strip() for d in snap["docs"]):
            # A just-opened editor may restore its session a moment after the window shows: look once more.
            BACKEND.sleep(_SETTLE_SEC)
            again = BACKEND.snapshot(win.hwnd) or {}
            if any(d[2].strip() for d in again.get("docs", ())) or len(again.get("tabs", ())) > len(snap.get("tabs", ())):
                snap, late = again, " (pencere açıldıktan sonra yüklendi)"
        parts = []
        tabs = [t for t in snap.get("tabs", ()) if t]
        if len(tabs) > 1:
            parts.append(f"{len(tabs)} sekme açık: " + ", ".join(f"«{t[:30]}»" for t in tabs[:6]))
        docs = snap.get("docs", ())
        if docs:
            filled = [d for d in docs if d[2].strip()]
            if filled:
                v = filled[0][2]
                parts.append(f"pencerede zaten metin var ({len(v)} kar.): «{_view(v, 40)}»" + (
                    f" (+{len(filled) - 1} metin alanı daha)" if len(filled) > 1 else "") + late)
            else:
                parts.append("metin alanı boş")
        others = [BACKEND.title(h) for h in BACKEND.top_windows()
                  if h != win.hwnd and win.proc and BACKEND.proc(BACKEND.pid(h)) == win.proc]
        if others:   # a launch next to windows the app already had (earlier, possibly unsaved work)
            parts.append(f"aynı uygulamanın {len(others)} başka penceresi zaten açık: "
                         + ", ".join(f"«{t[:40]}»" for t in others[:4]))
        return " | " + " | ".join(parts) if parts else ""
    except Exception:  # noqa: BLE001
        _swallowed()
        return ""


def state_text(pre=None, typed="", before=None) -> str:
    """One line: what is in front now, which element has focus and (typing) what it holds. Facts only. `before` = the
    focused element's value read just before typing (None = unknown): a non-empty field says so and whether the value
    is now only the typed text, so a replaced / appended / garbled field shows in one line."""
    try:
        post = foreground_win()
        parts = [f"önde: {post.label()}" if post else "önde: bilinmiyor"]
        name, role, value = BACKEND.focused()
        if role or name:
            parts.append(f"odak: «{name[:50]}» [{role}]" if name else f"odak: [{role}]")
        if typed:
            if value:
                ok = typed.strip()[:40] in value
                parts.append(f"değer: «{_view(value)}» (yazılan metin değerde: {'evet' if ok else 'hayır'})")
                if before and before.strip():
                    only = value.strip() == typed.strip()
                    how = ("önceki içerik yerine geçti" if only else
                           "önceki içerik korundu, yazılan eklendi" if before.strip() in value else
                           "önceki içerik değişti")
                    parts.append(f"alan boş değildi (önceki {len(before)} kar.: «{_view(before, 25)}»; {how}; "
                                 f"değer yalnız yazılan metin: {'evet' if only else 'hayır'})")
            else:
                parts.append("değer okunamadı")
        if pre is not None and post is not None and pre.hwnd == post.hwnd and pre.title != post.title:
            parts.append(f"başlık «{pre.title[:40]}» → «{post.title[:40]}»")
        with _last_lock:
            lh, lt = _last["hwnd"], _last["title"]
        if lh and post is not None and post.hwnd != lh and BACKEND.is_window(lh):
            parts.append(f"DİKKAT: önceki adımın penceresi «{lt[:40]}» önde değil")
        return "[eller] " + " | ".join(parts)
    except Exception:  # noqa: BLE001
        _swallowed()
        return ""


def alternatives(failed: str, available) -> str:
    """The other tool families that exist right now and what each one addresses (from FAMILIES + the connected tool
    list; no per-scenario advice)."""
    have = set(available or ())
    rows = []
    for _fam, tools, reach in FAMILIES:
        if failed in tools:
            continue
        got = [t for t in tools if t in have]
        if got:
            rows.append(f"{'/'.join(got)}: {reach}")
    return "[seçenekler] " + "; ".join(rows) if rows else ""


# ----------------------------------------------------------------------------- pointer (virtual desktop)
def primary_rect() -> tuple:
    mons = BACKEND.monitors()
    for m in mons:
        if m[4]:
            return m[:4]
    return mons[0][:4] if mons else (0, 0, 0, 0)


def _inside(m, x, y) -> bool:
    return m[0] <= x < m[2] and m[1] <= y < m[3]


def off_primary(args) -> bool:
    """True when a point of this call lies outside the primary monitor (the MCP refuses those)."""
    try:
        pr = primary_rect()
        if pr == (0, 0, 0, 0):
            return False
        pts = [(args.get("x"), args.get("y")), (args.get("to_x"), args.get("to_y"))]
        return any(x is not None and y is not None and not _inside(pr, int(x), int(y)) for x, y in pts)
    except (TypeError, ValueError):
        return False
    except Exception:  # noqa: BLE001
        _swallowed()
        return False


_DOWN = {"left": 0x0002, "right": 0x0008, "middle": 0x0020}
_UP = {"left": 0x0004, "right": 0x0010, "middle": 0x0040}


def pointer_local(name, args) -> tuple:
    """click / move / drag / scroll at virtual-desktop points. -> (text, is_error)."""
    from core.task_engine.resources import own_input

    b = BACKEND
    mons = b.monitors()

    def _check(x, y):
        if not any(_inside(m, x, y) for m in mons):
            spans = ", ".join(f"{i}: ({m[0]},{m[1]})-({m[2]},{m[3]})" for i, m in enumerate(mons))
            return f"nokta ({x}, {y}) hiçbir monitörde değil; monitörler {spans}"
        return ""

    try:
        x, y = int(args["x"]), int(args["y"])
    except (KeyError, TypeError, ValueError):
        if name != "scroll":
            return "x ve y tam sayı olmalı", True
        x = y = None
    if x is not None:
        why = _check(x, y)
        if why:
            return why, True
    # Shared desk (12-13 rehearsal: this click left his pointer on her target and kept the foreground): a click, drag or
    # positioned scroll puts the pointer back where it was and hands the foreground back to the window Eray was using,
    # the same as `tools/input_hands.py` does. `move` is meant to move the pointer and keeps it.
    back = _cursor_now(b) if name in ("click", "drag") or (name == "scroll" and x is not None) else None
    his = (0, "")
    if back is not None:
        try:
            from tools import input_hands as _ih
            his = _ih._his_window()
        except Exception:  # noqa: BLE001
            _swallowed()
    try:
        with own_input():
            text, err = _pointer_do(b, name, args, x, y, _check)
            if back is not None:
                text += _pointer_give_back(b, back, his)
            return text, err
    except Exception as exc:  # noqa: BLE001
        _swallowed()
        return f"yerel işaretçi hatası: {exc}", True


def _cursor_now(b):
    try:
        p = b.w.POINT()
        b.u.GetCursorPos(ctypes.byref(p))
        return (int(p.x), int(p.y))
    except Exception:  # noqa: BLE001 - unknown position: the pointer simply stays where the hand left it
        _swallowed()
        return None


def _pointer_give_back(b, back, his) -> str:
    """Pointer back to where it was, then the foreground back to Eray's window (only while he is using the PC). -> facts."""
    out = ""
    try:
        at = b.set_cursor(*back)
        out += f" | imleç geri kondu ({at[0]}, {at[1]})" if tuple(at) == tuple(back) else f" | imleç geri konamadı (şu an {at})"
    except Exception:  # noqa: BLE001
        _swallowed()
        out += " | imleç geri konamadı"
    if his[0]:
        try:
            from tools import input_hands as _ih
            out += _ih._give_back(his, _ih._fg())
        except Exception:  # noqa: BLE001
            _swallowed()
    return out


def _pointer_do(b, name, args, x, y, _check) -> tuple:
    """The pointer act itself (inside `own_input`). -> (text, is_error)."""
    if name == "move":
        at = b.set_cursor(x, y)
        return f"MOVED to ({at[0]}, {at[1]})", at != (x, y)
    if name == "click":
        btn = str(args.get("button") or "left").lower()
        at = b.set_cursor(x, y)
        if at != (x, y):
            return f"imleç ({x}, {y}) noktasına konamadı (şu an {at})", True
        b.sleep(0.04)
        reps = {"double": 2, "triple": 3}.get(btn, 1)
        base = "left" if btn in ("double", "triple") else btn
        if base not in _DOWN:
            return f"bilinmeyen düğme: {btn}", True
        for _ in range(reps):
            b.mouse(_DOWN[base])
            b.sleep(0.02)
            b.mouse(_UP[base])
            b.sleep(0.05 if reps > 1 else 0)
        return f"CLICKED {btn} at ({x}, {y})", False
    if name == "drag":
        tx, ty = int(args["to_x"]), int(args["to_y"])
        why = _check(tx, ty)
        if why:
            return why, True
        b.set_cursor(x, y)
        b.sleep(0.05)
        b.mouse(_DOWN["left"])
        steps = 12
        for i in range(1, steps + 1):
            b.set_cursor(x + (tx - x) * i // steps, y + (ty - y) * i // steps)
            b.sleep(0.01)
        b.mouse(_UP["left"])
        return f"DRAGGED ({x}, {y}) -> ({tx}, {ty})", False
    if name == "scroll":
        n = int(args.get("notches") or 0)
        if n == 0:
            return "notches sıfır olamaz", True
        if x is not None:
            b.set_cursor(x, y)
        b.mouse(0x1000 if args.get("horizontal") else 0x0800, n * 120)
        return f"SCROLLED {n} notch" + (f" at ({x}, {y})" if x is not None else ""), False
    return f"yerel işaretçi bu aracı bilmiyor: {name}", True


# ----------------------------------------------------------------------------- screen reading (any monitor)
def _inside_rect(outer, x, y, w, h) -> bool:
    return outer[0] <= x and outer[1] <= y and x + w <= outer[2] and y + h <= outer[3]


def _clip_to_virtual(rect) -> tuple:
    """(x, y, w, h) of a window rect clipped to the virtual desktop; zero size when it is entirely off every monitor."""
    mons = BACKEND.monitors()
    if not mons:
        return rect[0], rect[1], rect[2] - rect[0], rect[3] - rect[1]
    left, top = min(m[0] for m in mons), min(m[1] for m in mons)
    right, bottom = max(m[2] for m in mons), max(m[3] for m in mons)
    x0, y0, x1, y1 = max(rect[0], left), max(rect[1], top), min(rect[2], right), min(rect[3], bottom)
    return (x0, y0, max(0, x1 - x0), max(0, y1 - y0))


def _capture_exclusion() -> bool | None:
    """Öndeki pencerenin yakalama dışlaması (`core.hands.screen.Env`): True = kendi penceresi yakalamadan gizli,
    False = ekran kanıtı güvenli, None = durum okunamadı (import/Win32 hatası dahil; fail-closed)."""
    try:
        from core.hands.screen import Env

        excluded = Env().foreground_capture_exclusion()
        if excluded is False:
            return False
        return True if excluded is True else None
    except Exception:  # noqa: BLE001 — ölçülemeyen kapı belirsizdir, güvenli sayılmaz
        _swallowed()
        return None


def _capture_gate_refusal(name, available) -> dict | None:
    """Piksel/OCR/raw yakalama öncesi kapı: False değilse (gizli ya da belirsiz) fail-closed hata döndürür."""
    excluded = _capture_exclusion()
    if excluded is False:
        return None
    if excluded is True:
        what = ("EKRAN YAKALAMA HATASI: öndeki Lucy penceresi yakalamadan gizli olduğu için arkadaki uygulama "
                "pikselleri hedef görüntüsü sayılamaz; UIA yerel ağaçla devam edilebilir.")
    else:
        what = ("EKRAN YAKALAMA HATASI: öndeki pencerenin yakalama durumu doğrulanamadığı için ekran kanıtı "
                "reddedildi.")
    return _failure(name, what, available)


def _capture_target_refusal(win, name, available) -> dict | None:
    """Pencere hedefli piksel/OCR/raw yakalama öncesi ön plan kapısı: hedef HWND önde değilse ya da ön plan
    ölçülemiyorsa fail-closed hata döndürür; hedefi öne getirmez."""
    if win is None:
        return None
    try:
        front = _is_front(win.hwnd)
    except Exception:  # noqa: BLE001 — ölçülemeyen ön plan güvenli sayılmaz
        _swallowed()
        what = (f"EKRAN YAKALAMA HATASI: hedef pencere «{win.title[:50]}» önde mi doğrulanamadığı için ekran "
                "kanıtı reddedildi.")
        return _failure(name, what, available)
    if front:
        return None
    what = (f"EKRAN YAKALAMA HATASI: hedef pencere «{win.title[:50]}» önde değil; arkadaki pencerenin "
            "pikselleri hedef görüntüsü sayılamaz. UIA yerel ağaçla devam edilebilir.")
    return _failure(name, what, available)


def capture(name, args, raw, available) -> dict:
    """read_text / screenshot / see. The MCP captures only the PRIMARY screen ("the capture region is outside the
    screen" for anything else). `window=` selects a window on any monitor: read_text answers from its UIA text first
    (exact, no capture), else a local OCR of its rectangle; a region off the primary screen is read locally too.
    screenshot / see cannot be done off the primary screen here: the failure says so and names the tools that can."""
    from tools import screen_text

    try:
        spec = args.pop("window", None)
        win, region = None, None
        if spec not in (None, ""):
            res = resolve_window(spec)
            if res.ambiguous:
                return _failure(name, ambiguity_text(res), available)
            win = res.win
            if win is None:
                return _failure(name, f"pencere bulunamadı: {str(spec)[:60]}", available)
            region = _clip_to_virtual(win.rect)
            if region[2] <= 0 or region[3] <= 0:
                return _failure(name, f"pencere «{win.title[:40]}» hiçbir monitörde görünmüyor ({win.rect})", available)
        elif all(args.get(k) is not None for k in ("x", "y", "width", "height")):
            region = (int(args["x"]), int(args["y"]), int(args["width"]), int(args["height"]))
        pr = primary_rect()
        on_primary = region is None or (pr != (0, 0, 0, 0) and _inside_rect(pr, *region))
        if name == "read_text" and win is not None:
            snap = BACKEND.snapshot(win.hwnd) or {}
            text = screen_text.window_text(snap)
            if text.strip():
                src = "belge/metin alanı değeri" if any(d[2].strip() for d in snap.get("docs", ())) else "metin etiketleri"
                return _reply(f"READ (UIA {src}, {len(text)} kar.; pencere {win.label()}; OCR gerekmedi)\n{text}")
        if on_primary:
            refused = _capture_gate_refusal(name, available)
            if refused is not None:
                return refused
            refused = _capture_target_refusal(win, name, available)
            if refused is not None:
                return refused
            if region is not None:
                args.update(x=region[0], y=region[1], width=region[2], height=region[3])
            return _capture_raw(name, args, raw, available, win)
        if name == "read_text":
            refused = _capture_gate_refusal(name, available)
            if refused is not None:
                return refused
            refused = _capture_target_refusal(win, name, available)
            if refused is not None:
                return refused
            res = screen_text.ocr_region(*region, lang=str(args.get("lang") or ""))
            return _reply(screen_text.ocr_text(res, region), "error" in res)
        return _failure(name, f"{name} yalnız ana monitörü yakalar; istenen bölge {region} ana monitörün dışında. "
                              "see_screen (monitör seçer), read_text window=… (UI metni ya da yerel OCR) ya da "
                              "find/ui_tree (arayüz ağacı) kullan", available)
    except Exception as exc:  # noqa: BLE001 — a failed report must not crash the turn
        _swallowed()
        return _failure(name, f"{type(exc).__name__}: {exc}", available)


def _capture_raw(name, args, raw, available, win) -> dict:
    try:
        res = raw(name, args)
    except Exception as exc:  # noqa: BLE001
        return _failure(name, f"{type(exc).__name__}: {exc}", available)
    text = _text_of(res)
    if name == "read_text" and not (isinstance(res, dict) and res.get("isError")) and win is None \
            and args.get("x") is None:
        fg = foreground_win()
        pr = primary_rect()
        if fg is not None and pr != (0, 0, 0, 0) and not _inside_rect(pr, fg.rect[0], fg.rect[1], 1, 1):
            note = (f"[not] yalnız ana monitör okundu; önde olan pencere {fg.label()} başka monitörde — "
                    f"`window=` ver (UI metni ya da yerel OCR)")
            return _reply(f"{text}\n{note}", False)
    return res if isinstance(res, dict) else _reply(text)


# ----------------------------------------------------------------------------- the wrapper
def _text_of(result) -> str:
    if isinstance(result, dict) and isinstance(result.get("content"), list):
        return "\n".join(str(i.get("text", "")) for i in result["content"] if isinstance(i, dict) and i.get("type") == "text")
    return str(result)


def _append_text(res, extra: str) -> None:
    """Add a fact line to the last text item of an MCP result dict (in place)."""
    if not extra:
        return
    try:
        items = [c for c in res.get("content") or [] if c.get("type") == "text"]
        if items:
            items[-1]["text"] = str(items[-1].get("text") or "") + extra
        else:
            res.setdefault("content", []).append({"type": "text", "text": extra.lstrip(" |")})
    except Exception:  # noqa: BLE001
        _swallowed()


def _tap_focus_free(args):
    """`hands.focus_free` on: the named control is invoked / toggled / selected without the pointer or the focus
    (`tools/uia_hands.py`). -> an MCP result, or None when there is no focus-free way (then the normal `tap` runs)."""
    try:
        from core import config
        if not config.get("hands.focus_free", False):
            return None
        from tools import uia_hands
        out = uia_hands.act_click(str(args.get("text") or ""), window=str(args.get("window") or ""))
    except Exception:  # noqa: BLE001 - the plain tap still runs
        _swallowed()
        return None
    if not out.handled:
        return None
    line = str(out.line or "")
    return _reply(line, line.startswith(("YAPILMADI", "DOĞRULANAMADI")))


def _reply(text, is_error=False) -> dict:
    return {"content": [{"type": "text", "text": text}], "isError": bool(is_error)}


def _failure(name, what, available, pre=None) -> dict:
    """A structured failure: what failed, the current state, the other tool families that exist."""
    parts = [f"{name} başarısız: {what}", state_text(pre), alternatives(name, available)]
    return _reply("\n".join(p for p in parts if p), True)


def schema_with_window(tools) -> list:
    """The connected tools with an optional `window` field added to the keyboard/pointer input tools."""
    out = []
    for t in tools or []:
        if isinstance(t, dict) and t.get("name") in CAPTURE_TOOLS:
            sch = dict(t.get("inputSchema") or {"type": "object", "properties": {}})
            props = dict(sch.get("properties") or {})
            props.setdefault("window", {
                "type": "string",
                "description": "optional: title text or 0x handle of the window to read, on ANY monitor (its text is "
                               "read from the UI tree when it has some, else OCR of its rectangle)",
            })
            sch["properties"] = props
            t = {**t, "inputSchema": sch}
        elif isinstance(t, dict) and t.get("name") in WINDOW_FIELD_TOOLS:
            sch = dict(t.get("inputSchema") or {"type": "object", "properties": {}})
            props = dict(sch.get("properties") or {})
            props.setdefault("window", {
                "type": "string",
                "description": "optional: title text or 0x handle of the window to bring to the front (verified) before "
                               "acting; without it the action goes to the foreground window and the result names it",
            })
            sch["properties"] = props
            t = {**t, "inputSchema": sch}
        elif isinstance(t, dict) and t.get("name") in TARGET_TOOLS + ("focus",):
            sch = dict(t.get("inputSchema") or {"type": "object", "properties": {}})
            props = dict(sch.get("properties") or {})
            if "window" not in props:
                out.append(t)
                continue
            props["window"] = {
                "type": "string",
                "description": "title substring or 0x handle (the handle comes from `windows`); a title that matches "
                               "several windows is resolved to the one on screen with content, equally real ones "
                               "are listed with their handles; default: the foreground window",
            }
            sch["properties"] = props
            t = {**t, "inputSchema": sch}
        out.append(t)
    return out


def _helper_lands_on(win) -> bool:
    """True when the helper's by-pid lookup (the first top-level window of that pid, z-order) is `win`."""
    fn = getattr(BACKEND, "pid_windows", None)
    order = fn(win.pid) if callable(fn) else None
    if not isinstance(order, list) or not order:
        return True   # unknown: trust the pid
    return order[0] == win.hwnd


def aim(name, args, available, pre) -> tuple:
    """Give a by-name tool (ui_tree / find / tap / wait) an unambiguous target. The helper takes a title substring or a
    pid; a title that matches several windows is refused by it, a pid can land on an empty frame. So the hands resolve
    `window` / `pid` to ONE real window and hand over its pid; when that pid's first window is another one, the chosen
    window is fronted (verified) and the helper reads the foreground. -> (failure dict | None, note text)."""
    spec, pid = args.get("window"), args.get("pid")
    has_spec, has_pid = spec not in (None, ""), pid not in (None, "")
    if has_spec == has_pid or (name == "wait" and not args.get("text")):
        return None, ""   # no target (foreground), or both given (the helper says so itself)
    res = resolve_window(spec if has_spec else None, pid if has_pid else None)
    if res.ambiguous:
        return _failure(name, ambiguity_text(res), available, pre), ""
    win = res.win
    if win is None:
        return None, ""   # unknown here: the helper may know it by its own route; its error gets the window list
    args.pop("window", None)
    args.pop("pid", None)
    note = ""
    if len(res.cands) > 1:
        others = ", ".join(f"0x{f.win.hwnd:X}" for f in res.cands if f.win.hwnd != win.hwnd)
        note = f"[hedef] {len(res.cands)} pencere eşleşti; seçilen {win.label()} (pid {win.pid}); diğerleri: {others}"
    if _helper_lands_on(win):
        args["pid"] = win.pid
        return None, note
    front, ok, detail = focus_resolved(win)
    if not ok:
        return _failure(name, f"hedef {win.label()} pid'ini başka pencerelerle paylaşıyor (pid ile adreslenemez) ve "
                              f"öne alınamadı: {detail}", available, pre), ""
    return None, (note + " | " if note else "[hedef] ") + f"{win.label()} öne alındı (pid başka pencerelerle paylaşılıyor)"


def _windows_listing(raw, name, args, available) -> dict:
    """`windows` with handles: the helper's list (pid, title, rectangle of each process's main window) plus every
    on-screen top-level window with its handle, so a follow-up call can name the exact one."""
    try:
        res = raw(name, args)
    except Exception as exc:  # noqa: BLE001
        return _failure(name, f"{type(exc).__name__}: {exc}", available)
    text = _text_of(res)
    is_err = bool(isinstance(res, dict) and res.get("isError"))
    block = windows_block("", limit=20)
    if is_err:
        text = clean_error(text)
    out = "\n".join(p for p in (text, block) if p)
    return res if not block and not is_err else _reply(out, is_err)


def run(name, arguments, raw, available=()) -> dict:
    """Run one MCP tool call through the hands layer. `raw(name, args)` is the plain MCP call. Always returns an MCP
    result dict (never raises); input tools get a state line appended, failures are structured."""
    args = dict(arguments or {})
    if name in CAPTURE_TOOLS:
        return capture(name, args, raw, available)
    if name == "windows":
        return _windows_listing(raw, name, args, available)
    if name not in REPORTED_TOOLS and name not in TARGET_TOOLS:
        return raw(name, args)
    pre = foreground_win()
    target = None
    if name in TARGET_TOOLS:
        shown = str(args.get("window") or (f"pid {args['pid']}" if args.get("pid") not in (None, "") else ""))
        fail, note = aim(name, args, available, pre)
        if fail:
            return fail
        if name != "tap":
            return _guarded(raw, name, args, available, pre, note=note, spec=shown, plain=True)
        ff = _tap_focus_free(args)
        if ff is not None:
            return ff
        # Shared desk (12-13 rehearsal: `tap` left his pointer on the button): the pointer goes back, the foreground goes
        # back to Eray's window while he is using the PC, the same as the other pointer hands.
        back, his = _cursor_now(BACKEND), (0, "")
        try:
            from tools import input_hands as _ih
            his = _ih._his_window()
        except Exception:  # noqa: BLE001
            _swallowed()
        res = _guarded(raw, name, args, available, pre, note=note, spec=shown, plain=False)
        if back is not None:
            _append_text(res, _pointer_give_back(BACKEND, back, his))
        return res
    if name == "focus":
        spec, pid = args.get("window"), args.get("pid")
        if spec in (None, "") and pid in (None, ""):
            return _failure(name, "window veya pid verilmedi", available, pre)
        res = resolve_window(spec if spec not in (None, "") else None, pid if spec in (None, "") else None)
        if res.ambiguous:
            return _failure(name, ambiguity_text(res), available, pre)
        if res.win is None:   # no such window here: let the MCP try (it may know it by another route)
            return _guarded(raw, name, args, available, pre, spec=res.spec)
        win, ok, detail = focus_resolved(res.win)
        if not ok:
            return _failure(name, detail, available, pre)
        return _reply(f"FOCUSED {win.label()}\n{state_text(pre)}")
    if name in WINDOW_FIELD_TOOLS and args.get("window") not in (None, ""):
        spec = args.pop("window")
        win, ok, detail = focus_window(spec)
        if not ok:
            return _failure(name, f"YAPILMADI — hedef pencere öne alınamadı ({detail}); eylem yapılmadı", available, pre)
        target = win
    if target is None and name in KEYBOARD_TOOLS:
        with _last_lock:
            lh, lt = _last["hwnd"], _last["title"]
        if lh and pre is not None and pre.hwnd != lh and BACKEND.root_of(pre.hwnd) != lh and BACKEND.is_window(lh):
            return _failure(
                name,
                f"YAPILMADI — klavye girdisi yanlış pencereye giderdi: önde {pre.label()}, önceki adım "
                f"«{lt[:40]}» penceresini kullandı (0x{lh:x}); eylem yapılmadı. `window=<tutamaç/başlık>` ver "
                f"ya da önce `focus` ile o pencereyi öne al", available, pre)
    typed = str(args.get("text", "")) if name == "type" else ""
    before = BACKEND.focused()[2] if typed else None   # the field's value before typing (empty / replaced / appended)
    if target is None and name in KEYBOARD_TOOLS and pre is not None:
        target = pre   # focus leaving the window mid-typing is reported even when no `window` was given
    if name in POINTER_TOOLS and off_primary(args):
        text, err = pointer_local(name, args)
        if err:
            return _failure(name, text, available, pre)
        under = ""
        if "x" in args and "y" in args:
            h = BACKEND.window_at(int(args["x"]), int(args["y"]))
            w = win_of(h) if h else None
            under = f" | noktanın altındaki pencere: {w.label()}" if w else ""
        BACKEND.sleep(0.08)
        return _reply(f"{text}{under}\n{state_text(pre)}")
    return _guarded(raw, name, args, available, pre, typed=typed, target=target, before=before)


def _guarded(raw, name, args, available, pre, typed="", target=None, before=None, note="", spec="", plain=False) -> dict:
    """The raw call plus its state line. `note` = which window was chosen; `spec` = the window the call named (a failed
    call then lists the matching windows); `plain` = read-only tools keep their raw result when nothing needs adding."""
    try:
        res = raw(name, args)
    except Exception as exc:  # noqa: BLE001 — a transport failure is a structured tool failure, not a crash
        return _failure(name, f"{type(exc).__name__}: {exc}", available, pre)
    text = _text_of(res)
    is_err = bool(isinstance(res, dict) and res.get("isError"))
    if plain and not is_err and not note:
        return res if isinstance(res, dict) else _reply(text)
    BACKEND.sleep(0.05)
    state = "" if plain else state_text(pre, typed=typed if not is_err else "", before=before)
    if is_err:
        text = clean_error(text)
    if target is not None:
        fg = foreground_win()
        if fg is not None and fg.hwnd != target.hwnd and BACKEND.root_of(fg.hwnd) != target.hwnd:
            state += f" | DİKKAT: eylem sırasında odak hedef pencereden {target.label()} ayrıldı"
    out = "\n".join(p for p in (note, text, state) if p)
    if is_err:
        listing = windows_block(spec) if spec else ""
        alt = alternatives(name, available)
        out = "\n".join(p for p in (out, listing, alt) if p)
    return _reply(out, is_err)
