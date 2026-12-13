"""General input hands: keyboard and mouse at the level a person has (shortcuts, held keys, text, relative mouse,
scroll, a bounded timed sequence), so Lucy can use any program including games.

Design
- One injection path: `SendInput` (scan-code keys, raw relative mouse, Unicode text). Games ignore absolute cursor warps
  and read scan codes, so keys carry both; relative moves are raw `MOUSEEVENTF_MOVE`; absolute moves reuse the hands
  layer's per-monitor-DPI `set_cursor` (the unit of `see_screen` / `windows`).
- Lucy's own synthetic input is discounted twice, like every other GUI hand: the task-engine input ledger
  (`resources.own_input`) and presence (`presence.own_input`), around each injected event.
- Every result says which window had the foreground when the input went (a fact, never a verdict) and, when it changed
  while the call ran, which window held it afterwards. `window=` fronts a named window first (hands layer, verified) and
  refuses with the hands layer's own fact when Windows does not hand over the foreground.
- A key or button Lucy presses is released on every exit path: normal end, cancel (turn cancel event / kill switch /
  Eray touching the keyboard or mouse), and any exception. The only keys left down are those she explicitly asked to keep
  down (`action=down`), and those are released by a watchdog after `MAX_HOLD_SEC`.
- Eray's hands (7a): read from the physical Raw Input sense (`perception.hand_sense`), not the one-timestamp input tick.
  In the live turn (his own request) his hands never stop a call; the result carries what they did (kinds only) and she
  decides. In a background mission only DELIBERATE physical input (key, button, wheel, a real move) stops it between
  events; mouse drift never does. Sense unavailable -> the old ledger tick, and the result says so. Cancel and the kill
  switch stop every call, as before.
- A click with a position (`mouse click|double x,y`, a sequence step `click` + `at`) is ONE `SendInput` batch (absolute move
  over the virtual desktop + button down), then the tap hold, then the up: his hand cannot move the pointer in between. A plain
  `to` / `move` step is unchanged.
- An `input_sequence` also says what the target window did after EACH key (`_KeyTrack`: one frame inside each wait that
  follows key presses, one at the end; a fact per key, so a key that changed nothing is visible), still no verdict.
- An `input_sequence` may carry HER stop condition `dur` (`degismezse` / `degisim_ustu`): judged on the per-key reading after
  each key (taken inside a wait); when it holds the remaining steps are not sent and the result says where and why. No
  default condition; without `dur` nothing changes.
- Every result ends with what the screen did (`perception.screen_delta`: small greyscale frames before / after the input,
  `hands.screen_fact` flag): a fact for Lucy, never a verdict, no retry logic.
- The play lane's pin (`pinned(hwnd)`, set only by `core/brain_exec._redline_execute` for a play session's own window, where
  the per-call judge is skipped): every DOWN event checks that the foreground root and a click point's root window are the
  session's window and refuses Win, Alt+Tab / Alt+Esc, Ctrl+Esc; a breach stops the call with a fact. Releases pass.
- Nothing is sent when a call cannot be run whole: names, numbers and the total duration are validated up front.

Engineering bounds (ADR-044: sensing/safety numbers, not behaviour): `MAX_HOLD_SEC` per hold / wait / persisted down,
`MAX_SEQUENCE_SEC` planned duration of one call, `MAX_STEPS`, `MAX_TEXT_CHARS`, `MAX_SCROLL`, `MAX_REL_MOVE`.

All OS access goes through `BACKEND` (tests swap in a fake); the module never raises into the turn.
"""
from __future__ import annotations

import contextlib
import contextvars
import ctypes
import re
import struct
import sys
import threading
import time
from dataclasses import dataclass

from core.jarvis_log import swallowed as _swallowed

_OK = sys.platform == "win32"

# ----------------------------------------------------------------------------- engineering bounds
MAX_HOLD_SEC = 20.0        # one hold / wait / smooth move; also the watchdog for a key or button left down on purpose
MAX_SEQUENCE_SEC = 30.0    # planned duration of one call (a model call must not block a turn for minutes)
MAX_STEPS = 64             # steps in one input_sequence
SAMPLE_COST_GUESS = 0.05   # seconds one window grab takes before it was measured (the per-key frame is taken inside a wait)
KEYS_LINE_MAX = 420        # characters of the per-key line (the result stays one short line however many keys she sends)
# Her stop condition `degismezse` (input_sequence `dur`): a key whose window change reading is at or below this fraction
# counts as "did not change the window". Engineering only (the frame diff already has a per-pixel threshold,
# `hands.screen_pixel_diff`): this is the residue of capture / animation noise, 0.5% of the grid. The condition itself,
# and whether to use one at all, is hers (ADR-073); there is no default condition.
KEY_STILL_FRAC = 0.005
MAX_TEXT_CHARS = 1500      # characters typed by one call (~20 s at CHAR_GAP_SEC)
MAX_SCROLL = 100           # wheel notches per scroll
MAX_REL_MOVE = 30000       # raw mouse counts per axis per move
TAP_SEC = 0.04             # a tap holds the key one game frame or two (60 fps = 16 ms; a shorter tap can be missed)
KEY_GAP_SEC = 0.03         # between two keys of a sequence
CLICK_GAP_SEC = 0.08       # between the two clicks of a double click
RETURN_DWELL_SEC = 0.03    # a positioned click: the pointer stays this long on the point before it goes back
TEXT_CHUNK = 32            # characters between two checks (cancel / Eray touching the input devices)
CHAR_GAP_SEC = 0.012       # between typed characters: measured live, Win11 Notepad garbles/drops Unicode events at 2 ms, exact at 10 ms+
STEP_OVERHEAD_SEC = 0.05   # planning allowance per step
TICK_SEC = 0.02            # cancel-check granularity while waiting
MOVE_TICK_SEC = 0.01       # cadence of a smooth mouse move
WHEEL_DELTA = 120

# ----------------------------------------------------------------------------- keys
_EXT_VKS = frozenset({0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2C, 0x2D, 0x2E, 0x5B, 0x5C, 0x5D, 0x6F, 0x90,
                      0xA3, 0xA5})   # keys whose scan code needs the 0xE0 prefix (KEYEVENTF_EXTENDEDKEY)
_MODS = {"ctrl": 0xA2, "shift": 0xA0, "alt": 0xA4, "win": 0x5B}   # the four modifiers a combo can lead with
_NAMED = {
    "backspace": 0x08, "tab": 0x09, "enter": 0x0D, "pause": 0x13, "capslock": 0x14, "escape": 0x1B, "space": 0x20,
    "pageup": 0x21, "pagedown": 0x22, "end": 0x23, "home": 0x24, "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28,
    "printscreen": 0x2C, "insert": 0x2D, "delete": 0x2E, "menu": 0x5D, "numlock": 0x90, "scrolllock": 0x91,
    "nummul": 0x6A, "numadd": 0x6B, "numsub": 0x6D, "numdot": 0x6E, "numdiv": 0x6F,
    "minus": 0xBD, "equals": 0xBB, "plus": 0xBB, "comma": 0xBC, "period": 0xBE, "slash": 0xBF, "backslash": 0xDC,
    "semicolon": 0xBA, "quote": 0xDE, "grave": 0xC0, "lbracket": 0xDB, "rbracket": 0xDD,
}
_PUNCT = {"-": 0xBD, "=": 0xBB, ",": 0xBC, ".": 0xBE, "/": 0xBF, "\\": 0xDC, ";": 0xBA, "'": 0xDE, "`": 0xC0,
          "[": 0xDB, "]": 0xDD}
_ALIASES = {"del": "delete", "return": "enter", "esc": "escape", "control": "ctrl", "ctl": "ctrl", "cmd": "win",
            "meta": "win", "super": "win", "windows": "win", "spacebar": "space", "pgdn": "pagedown",
            "pgup": "pageup", "option": "alt", "ins": "insert", "apps": "menu", "backtick": "grave", "bksp": "backspace",
            "caps": "capslock", "prtsc": "printscreen", "scroll": "scrolllock", "lwin": "win"}
_BUTTONS = ("left", "right", "middle", "x1", "x2")


@dataclass(frozen=True)
class Key:
    name: str
    vk: int

    @property
    def ext(self) -> bool:
        return self.vk in _EXT_VKS


def resolve_key(raw) -> Key | None:
    """One key name (`w`, `ctrl`, `f11`, `escape`, `numpad5`, `minus` ...) -> `Key`, None when unknown."""
    name = str(raw or "").strip().strip("{}").casefold()
    name = _ALIASES.get(name, name)
    if not name:
        return None
    if name in _MODS:
        return Key(name, _MODS[name])
    if name in _NAMED:
        return Key(name, _NAMED[name])
    if len(name) == 1:
        if "a" <= name <= "z" or "0" <= name <= "9":
            return Key(name, ord(name.upper()))
        if name in _PUNCT:
            return Key(name, _PUNCT[name])
        return None
    m = re.fullmatch(r"f(\d{1,2})", name)
    if m and 1 <= int(m.group(1)) <= 24:
        return Key(name, 0x70 + int(m.group(1)) - 1)
    m = re.fullmatch(r"(?:numpad|num)(\d)", name)
    if m:
        return Key(f"numpad{m.group(1)}", 0x60 + int(m.group(1)))
    return None


@dataclass(frozen=True)
class Combo:
    """Keys pressed together (modifiers first), released in reverse order: `ctrl+shift+s`, `w+shift`."""
    label: str
    keys: tuple


def parse_combos(text) -> tuple:
    """`"ctrl+s"` / `"alt+tab"` / `"w a s d"` -> ((Combo, ...), error). The split is the one the red-line gate reads
    (`core.redline.gui.normalize_keys`: whitespace separates combos, `+` joins keys), so the gate and the hands agree on
    what is pressed."""
    if isinstance(text, (list, tuple)):
        text = " ".join(str(t) for t in text)
    raw = str(text if text is not None else "")
    if raw == " ":
        raw = "space"
    out = []
    for token in raw.split():
        parts = [p for p in token.split("+") if p.strip()]
        keys = []
        for p in parts:
            k = resolve_key(p)
            if k is None:
                return (), f"tanınmayan tuş adı: «{p[:20]}» (örnek adlar: ctrl, alt, shift, win, enter, escape, tab, space, f1-f24, a-z, 0-9, up/down/left/right, numpad0-9)"
            keys.append(k)
        if not keys:
            return (), f"tuş adı okunamadı: «{token[:20]}»"
        mods = [k for k in keys if k.name in _MODS]
        rest = [k for k in keys if k.name not in _MODS]
        order = [m for n in _MODS for m in mods if m.name == n] + rest
        out.append(Combo("+".join(k.name for k in order), tuple(order)))
    if not out:
        return (), "tuş verilmedi"
    return tuple(out), ""


# ----------------------------------------------------------------------------- Win32 backend
_BTN_DOWN = {"left": (0x0002, 0), "right": (0x0008, 0), "middle": (0x0020, 0), "x1": (0x0080, 1), "x2": (0x0080, 2)}
_MOVE_ABS_DESK = 0x0001 | 0x8000 | 0x4000   # MOUSEEVENTF_MOVE | ABSOLUTE | VIRTUALDESK
_SM_XVIRTUALSCREEN, _SM_YVIRTUALSCREEN, _SM_CXVIRTUALSCREEN, _SM_CYVIRTUALSCREEN = 76, 77, 78, 79


def abs_normalize(x: int, y: int, vx: int, vy: int, vw: int, vh: int) -> tuple:
    """Desktop pixel -> the 0..65535 absolute range SendInput wants over the virtual desktop (origin (vx, vy), size vw x vh;
    a monitor left of / above the primary one makes the origin negative)."""
    nx = round((x - vx) * 65535 / max(1, vw - 1))
    ny = round((y - vy) * 65535 / max(1, vh - 1))
    return max(0, min(65535, nx)), max(0, min(65535, ny))


class Win32Input:
    """Thin ctypes layer over SendInput. Own `WinDLL` copy: argtypes set here never leak to other modules."""

    def __init__(self):
        from ctypes import wintypes as w

        self.w = w
        ulong_ptr = ctypes.c_size_t

        class MOUSEINPUT(ctypes.Structure):
            _fields_ = [("dx", w.LONG), ("dy", w.LONG), ("mouseData", w.DWORD), ("dwFlags", w.DWORD),
                        ("time", w.DWORD), ("dwExtraInfo", ulong_ptr)]

        class KEYBDINPUT(ctypes.Structure):
            _fields_ = [("wVk", w.WORD), ("wScan", w.WORD), ("dwFlags", w.DWORD), ("time", w.DWORD),
                        ("dwExtraInfo", ulong_ptr)]

        class HARDWAREINPUT(ctypes.Structure):
            _fields_ = [("uMsg", w.DWORD), ("wParamL", w.WORD), ("wParamH", w.WORD)]

        class _U(ctypes.Union):
            _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]

        class INPUT(ctypes.Structure):
            _anonymous_ = ("u",)
            _fields_ = [("type", w.DWORD), ("u", _U)]

        self._MI, self._KI, self._INPUT = MOUSEINPUT, KEYBDINPUT, INPUT
        self.u = ctypes.WinDLL("user32", use_last_error=True)
        self.u.SendInput.argtypes = [w.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
        self.u.SendInput.restype = w.UINT
        self.u.MapVirtualKeyW.argtypes = [w.UINT, w.UINT]
        self.u.MapVirtualKeyW.restype = w.UINT
        self.u.GetCursorPos.argtypes = [ctypes.POINTER(w.POINT)]
        self.u.GetForegroundWindow.restype = w.HWND

    def _send(self, inp) -> None:
        n = self.u.SendInput(1, ctypes.byref(inp), ctypes.sizeof(self._INPUT))
        if n != 1:
            raise OSError(f"SendInput reddedildi (hata {ctypes.get_last_error()}): başka bir iş girdiyi engelliyor ya da "
                          "hedef pencere daha yüksek yetkiyle çalışıyor olabilir")

    def key(self, vk: int, down: bool, ext: bool = False) -> None:
        scan = self.u.MapVirtualKeyW(vk, 0)   # MAPVK_VK_TO_VSC
        inp = self._INPUT(type=1)
        if 0x60 <= vk <= 0x6F or scan == 0:
            # The numpad keys share their scan codes with the navigation keys (numpad 0 and Insert are both 0x52, numpad dot
            # and Delete 0x53, ...) and the keyboard layer turns a scan-code numpad key into the navigation key while Shift is
            # down (`shift+numpad0` would arrive as Shift+Insert = paste). So these are sent as VIRTUAL keys, no scan-code
            # flag: what arrives is exactly the key the red-line gate read. A key with no scan code on this layout (`equals`
            # on some, `pause`) could not be sent by scan code at all; it goes the same way.
            flags = (0x0001 if ext else 0) | (0 if down else 0x0002)       # EXTENDEDKEY | KEYUP
            inp.ki = self._KI(wVk=vk, wScan=scan & 0xFF, dwFlags=flags, time=0, dwExtraInfo=0)
        else:
            flags = 0x0008 | (0x0001 if ext else 0) | (0 if down else 0x0002)   # SCANCODE | EXTENDEDKEY | KEYUP
            inp.ki = self._KI(wVk=0, wScan=scan & 0xFF, dwFlags=flags, time=0, dwExtraInfo=0)
        self._send(inp)

    def unit(self, code: int, down: bool) -> None:
        inp = self._INPUT(type=1)
        inp.ki = self._KI(wVk=0, wScan=code, dwFlags=0x0004 | (0 if down else 0x0002), time=0, dwExtraInfo=0)   # UNICODE
        self._send(inp)

    def _mouse(self, flags: int, dx: int = 0, dy: int = 0, data: int = 0) -> None:
        inp = self._INPUT(type=0)
        inp.mi = self._MI(dx=dx, dy=dy, mouseData=data & 0xFFFFFFFF, dwFlags=flags, time=0, dwExtraInfo=0)
        self._send(inp)

    def move_rel(self, dx: int, dy: int) -> None:
        self._mouse(0x0001, int(dx), int(dy))   # MOUSEEVENTF_MOVE, raw relative (what a game reads)

    def move_abs(self, x: int, y: int) -> tuple:
        from tools import hands

        return tuple(hands.BACKEND.set_cursor(int(x), int(y)))

    def button(self, name: str, down: bool) -> None:
        flags, data = _BTN_DOWN[name]
        if not down:
            flags <<= 1   # every UP flag is the DOWN flag shifted one bit (0x02->0x04, 0x08->0x10, 0x20->0x40, 0x80->0x100)
        self._mouse(flags, 0, 0, data)

    def _virtual_desk(self) -> tuple:
        """(left, top, width, height) of the virtual desktop in physical pixels (negative origin: a monitor left of / above
        the primary one). Read in the same per-monitor-DPI context `set_cursor` and `cursor` use."""
        from tools import hands

        with hands.BACKEND.dpi():
            g = self.u.GetSystemMetrics
            return (int(g(_SM_XVIRTUALSCREEN)), int(g(_SM_YVIRTUALSCREEN)), int(g(_SM_CXVIRTUALSCREEN)),
                    int(g(_SM_CYVIRTUALSCREEN)))

    def _send_many(self, inps: list) -> None:
        """Several records in ONE SendInput call: nothing from another source can land between them."""
        arr = (self._INPUT * len(inps))(*inps)
        n = self.u.SendInput(len(inps), arr, ctypes.sizeof(self._INPUT))
        if n != len(inps):
            raise OSError(f"SendInput reddedildi (hata {ctypes.get_last_error()}): başka bir iş girdiyi engelliyor ya da "
                          "hedef pencere daha yüksek yetkiyle çalışıyor olabilir")

    def click_at_down(self, x: int, y: int, button: str) -> None:
        """Absolute move to (x, y) + button down as ONE batch (his hand cannot move the pointer in between, and a game that
        ignores cursor warps still sees the move as input). The up follows as an ordinary `button(name, False)`."""
        self._at_batch(x, y, button, True)

    def click_at_up(self, x: int, y: int, button: str) -> None:
        """Absolute move to (x, y) + button up as ONE batch: the release lands on the point even when Eray's hand dragged
        the pointer away while the button was down (a control fires on a release inside it)."""
        self._at_batch(x, y, button, False)

    def _at_batch(self, x: int, y: int, button: str, down: bool) -> None:
        nx, ny = abs_normalize(int(x), int(y), *self._virtual_desk())
        flags, data = _BTN_DOWN[button]
        if not down:
            flags <<= 1   # every UP flag is the DOWN flag shifted one bit (see `button`)
        move, press = self._INPUT(type=0), self._INPUT(type=0)
        move.mi = self._MI(dx=nx, dy=ny, mouseData=0, dwFlags=_MOVE_ABS_DESK, time=0, dwExtraInfo=0)
        press.mi = self._MI(dx=0, dy=0, mouseData=data, dwFlags=flags, time=0, dwExtraInfo=0)
        self._send_many([move, press])

    def wheel(self, notches: int, horizontal: bool = False) -> None:
        self._mouse(0x1000 if horizontal else 0x0800, 0, 0, int(notches) * WHEEL_DELTA)

    def cursor(self) -> tuple:
        from tools import hands

        with hands.BACKEND.dpi():
            p = self.w.POINT()
            self.u.GetCursorPos(ctypes.byref(p))
            return (int(p.x), int(p.y))

    def foreground(self) -> int:
        return int(self.u.GetForegroundWindow() or 0)


class _NoBackend:
    """Non-Windows / failed init: nothing can be injected, said honestly."""

    def __getattr__(self, name):
        def _f(*_a, **_k):
            raise OSError("bu makinede girdi gönderilemiyor (Windows SendInput yok)")

        return _f


def _make_backend():
    if not _OK:
        return _NoBackend()
    try:
        return Win32Input()
    except Exception:  # noqa: BLE001
        _swallowed()
        return _NoBackend()


BACKEND = _make_backend()

# ----------------------------------------------------------------------------- clock (tests swap in a fake)
_now = time.monotonic
_sleep = time.sleep


# ----------------------------------------------------------------------------- own-input discount
def _ledger_span():
    from core.task_engine.resources import own_input

    return own_input()


def _presence_span():
    from core import presence

    return presence.own_input()


@contextlib.contextmanager
def _own():
    """The input injected inside is Lucy's, not Eray's: discounted from the input ledger and from presence."""
    with contextlib.ExitStack() as st:
        for make in (_ledger_span, _presence_span):
            try:
                st.enter_context(make())
            except (ImportError, AttributeError, OSError):
                _swallowed()
        yield


# ----------------------------------------------------------------------------- stop conditions
class _Stopped(Exception):
    """The call was cut short (turn cancelled, kill switch, Eray touched the keyboard / mouse)."""


# ----------------------------------------------------------------------------- the play lane's pin (hard limit)
# While a play session's input runs without the per-call judge (`core/brain_exec._oyun_seridi`, Eray 2026-12-13) every DOWN
# event (key, button, click) is checked here against the session's window: the foreground root and a click point's root
# window must be that window, and the OS-level combos that leave it are never sent (Win, Alt+Tab / Alt+Esc, Ctrl+Esc incl.
# Ctrl+Shift+Esc). Microseconds, no model. Restrict-only: a set pin can only stop input, so ambient scope is safe. Up /
# release events and mouse moves are never blocked (they remove input or cannot leave the window).
_PIN: contextvars.ContextVar = contextvars.ContextVar("girdi_pimi", default=0)


@contextlib.contextmanager
def pinned(hwnd: int):
    """Inside the block every down event is held to the window `hwnd` (0 = no pin)."""
    token = _PIN.set(int(hwnd or 0))
    try:
        yield
    finally:
        _PIN.reset(token)


def _pin_refusal(pin: int, k=None, pos=None, down_names=(), fg_only: bool = False) -> str:
    """"" when the pinned window may receive this event, else the fact text. `k` = the key being pressed, `pos` = the
    desktop point of a click (None = the cursor, for `fg_only` False and a button), `down_names` = key names held down."""
    from tools import hands

    try:
        fg = int(hands.BACKEND.foreground() or 0)
        root = int(hands.BACKEND.root_of(fg) or 0) if fg else 0
    except Exception:  # noqa: BLE001 — a hard limit that cannot read the world stops (fail closed)
        _swallowed()
        return "ön pencere okunamadı; oyun penceresine bağlı girdi gönderilmedi"
    if root != pin:
        label = "?"
        try:
            win = hands.win_of(root) if root else None
            label = win.label() if win is not None else "önde okunabilir pencere yok"
        except Exception:  # noqa: BLE001
            _swallowed()
        return f"ön pencere oyun penceresi değil ({label})"
    if fg_only:
        return ""
    if pos is not None:
        try:
            at = int(hands.BACKEND.window_at(int(pos[0]), int(pos[1])) or 0)
            at = int(hands.BACKEND.root_of(at) or 0) if at else 0
        except Exception:  # noqa: BLE001
            _swallowed()
            return "tıklanan noktadaki pencere okunamadı; oyun penceresine bağlı girdi gönderilmedi"
        if at != pin:
            return "tıklanan nokta oyun penceresinin dışında; tık gönderilmedi"
    if k is not None:
        names = {str(n) for n in down_names} | {k.name}
        combo = ("win" if "win" in names else "alt+tab" if {"alt", "tab"} <= names
                 else "alt+escape" if {"alt", "escape"} <= names else "ctrl+escape" if {"ctrl", "escape"} <= names else "")
        if combo:
            return f"işletim sistemi kısayolu oyun oturumunda gönderilmez ({combo})"
    return ""


def make_guard(cancel_event):
    """Eray touching the keyboard / mouse or a cancel stops the call between events. The foreground window is NOT part
    of the guard: a shortcut such as Alt+Tab changes it on purpose (the result reports it as a fact instead)."""
    from core.task_engine.resources import InputGuard

    return InputGuard(cancel_event=cancel_event, foreground=lambda: 0)


def _live_turn() -> bool:
    """True when this call runs inside Eray's own turn (his request or the conversation): the turn lane's thread state,
    the same fact the executor reads to hold HAND at P0 (`core/brain_exec.py` `_p0_el_ihtiyaci`). A background mission or
    Lucy's own-time thread is False: there his standing "Eray first" setting applies."""
    try:
        from core.turn import lane

        return bool(lane.in_user_turn())
    except Exception:  # noqa: BLE001 — unknown = not the live turn = the stricter old behaviour
        _swallowed()
        return False


def _sense():
    """The process-wide hand sense (`perception.hand_sense.SENSE`) when it is up, else None (flag off / not Windows /
    failed)."""
    try:
        from perception import hand_sense

        return hand_sense.SENSE if hand_sense.ensure() else None
    except Exception:  # noqa: BLE001
        _swallowed()
        return None


def _kill_reason() -> str:
    try:
        from soul.safety_shield import is_killed

        return "acil durdurma basıldı" if is_killed() else ""
    except ImportError:
        return ""


def _protected_game(fresh: bool = False) -> str:
    """HARD LIMIT (PLAY_LOOP_DESIGN AM-1): the name of the running kernel-anti-cheat-protected game, "" when none or when it
    could not be read. While it is non-empty no input is injected into ANY window; there is no override. Tests swap this."""
    try:
        from perception import anticheat

        return anticheat.protected_game(fresh)
    except Exception:  # noqa: BLE001 — unreadable = not blocking (the SendInput error-87 fact covers the rest)
        _swallowed()
        return ""


def _stopper(cancel_event, hands_free: bool = False):
    """`hands_free`: the live turn with a working hand sense. Eray's hands do not stop the call (the result reports what
    they did instead, ADR-073); only the cancel event, the kill switch and the anti-cheat limit do (a protected game that
    starts while a call runs stops it between two events; what the call pressed is still released)."""
    guard = None
    if not hands_free:
        try:
            guard = make_guard(cancel_event)
        except Exception:  # noqa: BLE001 — a guard that cannot be built must not block the input; cancel still works
            _swallowed()

    def why() -> str:
        if cancel_event is not None and cancel_event.is_set():
            return "iş durduruldu"
        k = _kill_reason()
        if k:
            return k
        game = _protected_game()
        if game:
            return f"çekirdek hile korumalı bir oyun açık ({game}); girdi durduruldu"
        return guard.check() if guard is not None else ""

    return why


# ----------------------------------------------------------------------------- watchdog for keys left down on purpose
_PERSIST_LOCK = threading.Lock()
_PERSIST_KEYS: dict = {}     # vk -> (Key, Timer)
_PERSIST_BTNS: dict = {}     # button -> Timer


def _drop_key(vk: int) -> bool:
    with _PERSIST_LOCK:
        item = _PERSIST_KEYS.pop(vk, None)
    if item is None:
        return False
    key, timer = item
    timer.cancel()
    try:
        BACKEND.key(key.vk, False, key.ext)
    except Exception:  # noqa: BLE001
        _swallowed()
    return True


def _drop_button(name: str) -> bool:
    with _PERSIST_LOCK:
        timer = _PERSIST_BTNS.pop(name, None)
    if timer is None:
        return False
    timer.cancel()
    try:
        BACKEND.button(name, False)
    except Exception:  # noqa: BLE001
        _swallowed()
    return True


def held_modifiers() -> frozenset:
    """Names (`ctrl`, `shift`, `alt`, `win`) of the modifier keys an earlier `press_keys(action="down")` left down and
    that the watchdog has not released yet. The red-line gate reads this (read-only): a Delete pressed while Shift is
    held is Shift+Delete, whatever the call itself says."""
    with _PERSIST_LOCK:
        return frozenset(k.name for k, _t in _PERSIST_KEYS.values() if k.name in _MODS)


def held_buttons() -> frozenset:
    """Mouse buttons (`left`, `right`, ...) an earlier `mouse(action="down")` left down and the watchdog has not released
    yet. The red-line gate reads this (read-only): a `mouse up` then completes a click wherever the cursor is."""
    with _PERSIST_LOCK:
        return frozenset(_PERSIST_BTNS)


def release_all_held() -> list:
    """Release every key / button left down on purpose (`action=down`). Safe to call any time (stop button, shutdown)."""
    out = []
    with _PERSIST_LOCK:
        vks = list(_PERSIST_KEYS)
        btns = list(_PERSIST_BTNS)
    for vk in vks:
        name = _PERSIST_KEYS.get(vk, (None,))[0]
        if _drop_key(vk) and name is not None:
            out.append(name.name)
    for b in btns:
        if _drop_button(b):
            out.append(f"fare {b}")
    return out


# ----------------------------------------------------------------------------- runner
@dataclass
class Step:
    kind: str
    keys: tuple = ()
    sec: float = 0.0
    a: float = 0.0
    b: float = 0.0
    text: str = ""
    button: str = "left"
    amount: int = 0
    horizontal: bool = False
    idx: int = 0
    flag: bool = False      # click: double click; text: press Enter afterwards
    pos: tuple | None = None


class Runner:
    """Executes steps against the backend; remembers what is down so `release_all` can always undo it."""

    def __init__(self, stop):
        self.stop = stop
        self.log: list = []
        self.held: list = []           # Key objects pressed by this call, in press order
        self.held_btns: list = []
        self.persisted: list = []      # names left down on purpose
        self.steps_done = 0
        self.track = None              # `_KeyTrack` of an `input_sequence`: what the window did after each key (a sense)
        self.cond: dict = {}           # her stop condition for an `input_sequence` (`dur`, validated); {} = none
        self.cond_reads = 0            # readings the condition could look at (a failed grab is not one)
        self.halt = ""                 # why the sequence stopped early, as a fact; "" = it ran on
        self.facts: list = []          # extra fact pieces for the result line (halt, an ignored condition)

    # --- checks / waiting
    def check(self, release: bool = False) -> None:
        why = self.stop()
        if why:
            raise _Stopped(why)
        pin = _PIN.get()
        if pin and not release:   # the play lane: the foreground left the session's window (release steps are never held back)
            why = _pin_refusal(pin, fg_only=True)
            if why:
                raise _Stopped(why)

    def pin_down(self, k=None, pos=None) -> None:
        """The play lane's pin for one DOWN event (`_PIN`): a key (`k`), or a button at `pos` (None = at the cursor).
        No pin = nothing is read. A breach stops the call (`_Stopped`); what the call pressed is released by the caller."""
        pin = _PIN.get()
        if not pin:
            return
        if k is None and pos is None:
            try:
                pos = tuple(BACKEND.cursor())
            except Exception:  # noqa: BLE001
                _swallowed()
                raise _Stopped("imleç konumu okunamadı; oyun penceresine bağlı tık gönderilmedi") from None
        names = {x.name for x in self.held}
        with _PERSIST_LOCK:
            names |= {x.name for x, _t in _PERSIST_KEYS.values()}
        why = _pin_refusal(pin, k, pos, names)
        if why:
            raise _Stopped(why)

    def wait(self, sec: float) -> None:
        end = _now() + sec
        while True:
            self.check()
            rem = end - _now()
            if rem <= 0:
                return
            _sleep(min(TICK_SEC, rem))

    # --- keys
    def key_down(self, k: Key) -> None:
        self.pin_down(k)
        if k not in self.held:
            self.held.append(k)   # recorded BEFORE sending: a failure half way still gets a release attempt
        with _own():
            BACKEND.key(k.vk, True, k.ext)

    def key_up(self, k: Key) -> None:
        with _own():
            BACKEND.key(k.vk, False, k.ext)
        if k in self.held:
            self.held.remove(k)

    def combo(self, c: Combo, hold: float = 0.0) -> None:
        for k in c.keys:
            self.key_down(k)
        try:
            self.wait(hold if hold > 0 else TAP_SEC)
        finally:
            for k in reversed(c.keys):
                if k in self.held:
                    self.key_up(k)

    def persist_down(self, c: Combo) -> None:
        for k in c.keys:
            self.key_down(k)
            self.held.remove(k)
            with _PERSIST_LOCK:
                old = _PERSIST_KEYS.get(k.vk)
                if old is not None:
                    old[1].cancel()
                timer = threading.Timer(MAX_HOLD_SEC, _drop_key, args=(k.vk,))
                timer.daemon = True
                _PERSIST_KEYS[k.vk] = (k, timer)
                timer.start()
            self.persisted.append(k.name)

    def up(self, c: Combo) -> None:
        for k in reversed(c.keys):
            _drop_key(k.vk)
            if k in self.held:
                self.key_up(k)
            else:
                with _own():
                    BACKEND.key(k.vk, False, k.ext)   # an up for a key this call did not press: harmless, always sent

    # --- text
    def type_text(self, text: str, enter: bool = False) -> None:
        i = 0
        t = text.replace("\r\n", "\n").replace("\r", "\n")
        for ch in t:
            if i % TEXT_CHUNK == 0:
                self.check()
            i += 1
            if ch == "\n":
                self.combo(Combo("enter", (Key("enter", 0x0D),)))
            elif ch == "\t":
                self.combo(Combo("tab", (Key("tab", 0x09),)))
            else:
                units = struct.unpack(f"<{len(ch.encode('utf-16-le')) // 2}H", ch.encode("utf-16-le"))
                with _own():
                    for u in units:
                        BACKEND.unit(u, True)
                        BACKEND.unit(u, False)
            _sleep(CHAR_GAP_SEC)
        if enter:
            self.combo(Combo("enter", (Key("enter", 0x0D),)))

    # --- mouse
    def move_rel(self, dx: float, dy: float, sec: float = 0.0) -> None:
        dx, dy = int(round(dx)), int(round(dy))
        if sec <= 0:
            with _own():
                BACKEND.move_rel(dx, dy)
            return
        n = max(1, int(sec / MOVE_TICK_SEC))
        sx = sy = 0
        with _own():
            for i in range(1, n + 1):
                self.check()
                tx, ty = round(dx * i / n), round(dy * i / n)
                if tx - sx or ty - sy:
                    BACKEND.move_rel(tx - sx, ty - sy)
                    sx, sy = tx, ty
                _sleep(sec / n)

    def move_abs(self, x: int, y: int, sec: float = 0.0) -> tuple:
        if sec > 0:
            x0, y0 = BACKEND.cursor()
            n = max(1, int(sec / MOVE_TICK_SEC))
            for i in range(1, n):
                self.check()
                with _own():
                    BACKEND.move_abs(round(x0 + (x - x0) * i / n), round(y0 + (y - y0) * i / n))
                _sleep(sec / n)
        with _own():
            return tuple(BACKEND.move_abs(x, y))

    def button_down(self, name: str) -> None:
        self.pin_down()
        if name not in self.held_btns:
            self.held_btns.append(name)
        with _own():
            BACKEND.button(name, True)

    def button_up(self, name: str) -> None:
        with _own():
            BACKEND.button(name, False)
        if name in self.held_btns:
            self.held_btns.remove(name)

    def button_down_at(self, name: str, pos: tuple) -> None:
        """Move to `pos` and press as one batch (see `Win32Input.click_at_down`)."""
        self.pin_down(pos=pos)
        if name not in self.held_btns:
            self.held_btns.append(name)
        with _own():
            BACKEND.click_at_down(int(pos[0]), int(pos[1]), name)

    def button_up_at(self, name: str, pos: tuple) -> None:
        """Move to `pos` and release as one batch (see `Win32Input.click_at_up`)."""
        with _own():
            BACKEND.click_at_up(int(pos[0]), int(pos[1]), name)
        if name in self.held_btns:
            self.held_btns.remove(name)

    def click(self, name: str, hold: float = 0.0, double: bool = False, pos: tuple | None = None) -> None:
        """A click; with `pos` every press of it is the atomic move + down (a double click repeats it at the same point)."""
        for n in range(2 if double else 1):
            if n:
                self.wait(CLICK_GAP_SEC)
            if pos is None:
                self.button_down(name)
            else:
                self.button_down_at(name, pos)
            try:
                self.wait(hold if hold > 0 else TAP_SEC)
            finally:
                if pos is None:
                    self.button_up(name)
                else:
                    try:
                        self.button_up_at(name, pos)
                    except Exception:  # noqa: BLE001 — the batch was refused: a plain release must still happen
                        _swallowed()
                        self.button_up(name)

    def cursor_back(self, back: tuple) -> None:
        """The pointer is shared with Eray: after a positioned click it goes back where it was, a moment later (an app
        that reads the pointer while it handles the click still finds it on the clicked point)."""
        game = _protected_game()
        if game:   # anti-cheat limit: a pointer warp is input too (key / button releases are not: they remove input)
            self.note(f"imleç eski yerine döndürülmedi: çekirdek hile korumalı bir oyun açık ({game})")
            return
        _sleep(RETURN_DWELL_SEC)
        with _own():
            BACKEND.move_abs(int(back[0]), int(back[1]))
        self.note(f"imleç eski yerine döndü ({int(back[0])},{int(back[1])})")

    def persist_button_down(self, name: str) -> None:
        self.button_down(name)
        self.held_btns.remove(name)
        with _PERSIST_LOCK:
            old = _PERSIST_BTNS.get(name)
            if old is not None:
                old.cancel()
            timer = threading.Timer(MAX_HOLD_SEC, _drop_button, args=(name,))
            timer.daemon = True
            _PERSIST_BTNS[name] = timer
            timer.start()
        self.persisted.append(f"fare {name}")

    def button_release(self, name: str) -> None:
        _drop_button(name)
        self.button_up(name)

    def scroll(self, notches: int, horizontal: bool = False) -> None:
        with _own():
            BACKEND.wheel(notches, horizontal)

    # --- cleanup
    def release_all(self) -> list:
        """Release everything this call pressed (idempotent; never raises). -> labels of what was still down."""
        out = []
        for b in reversed(list(self.held_btns)):
            try:
                self.button_up(b)
                out.append(f"fare {b}")
            except Exception:  # noqa: BLE001
                _swallowed()
        for k in reversed(list(self.held)):
            try:
                self.key_up(k)
                out.append(k.name)
            except Exception:  # noqa: BLE001
                _swallowed()
        self.held.clear()
        self.held_btns.clear()
        return out

    # --- one step
    @staticmethod
    def label(s: Step) -> str:
        k = s.kind
        names = " ".join(c.label for c in s.keys)
        if k == "key":
            return names + (f" ({_fmt(s.sec)} sn basılı)" if s.sec > 0 else "")
        if k == "down":
            return "basılı: " + names
        if k == "up":
            return "bırakıldı: " + names
        if k == "move":
            return f"fare göreli ({int(s.a):+d},{int(s.b):+d})" + (f" {_fmt(s.sec)} sn" if s.sec > 0 else "")
        if k == "to":
            return f"imleç ({int(s.a)},{int(s.b)})"
        if k == "click":
            return (("çift tık " if s.flag else "tık ") + s.button + (f" ({int(s.pos[0])},{int(s.pos[1])})" if s.pos else "")
                    + (f" ({_fmt(s.sec)} sn basılı)" if s.sec > 0 else ""))
        if k == "mouse_down":
            return f"fare {s.button} basılı"
        if k == "mouse_up":
            return f"fare {s.button} bırakıldı"
        if k == "scroll":
            return f"kaydırma {s.amount:+d}" + (" yatay" if s.horizontal else "")
        if k == "text":
            return f"yazı ({len(s.text)} karakter)"
        return f"{_fmt(s.sec)} sn bekleme"

    def do(self, s: Step) -> None:
        """One step. A step cut short (cancel, exception) is still in the log, marked as such: what was started is a fact."""
        self.check(release=s.kind in ("up", "mouse_up"))
        try:
            self._run(s)
        except BaseException:
            self.note(self.label(s) + " (yarıda kaldı)")
            raise
        self.note(self.label(s))
        self.steps_done += 1

    def _run(self, s: Step) -> None:
        k = s.kind
        if k == "key":
            for i, c in enumerate(s.keys):
                if i:
                    self.wait(KEY_GAP_SEC)
                self.combo(c, s.sec)
                if self.track is not None:
                    self.track.add(c.label)
        elif k == "down":
            for c in s.keys:
                for key in c.keys:
                    self.key_down(key)
        elif k == "up":
            for c in s.keys:
                self.up(c)
        elif k == "move":
            self.move_rel(s.a, s.b, s.sec)
        elif k == "to":
            self.move_abs(int(s.a), int(s.b), s.sec)
        elif k == "click":
            self.click(s.button, s.sec, s.flag, s.pos)   # with a position: ONE move + down batch, not "to" then press
        elif k == "mouse_down":
            self.button_down(s.button)
        elif k == "mouse_up":
            self.button_release(s.button)
        elif k == "scroll":
            self.scroll(s.amount, s.horizontal)
        elif k == "text":
            self.type_text(s.text, s.flag)
        elif k == "wait":
            tr = self.track
            if tr is not None and tr.fits(s.sec):
                self.wait(s.sec - tr.cost)    # the frame is taken INSIDE the wait she asked for: the call is not longer
                seg = tr.sample()
                if seg is not None and self.cond:
                    self._judge(tr, seg)
            else:
                self.wait(s.sec)

    def _judge(self, tr, seg) -> None:
        """Her stop condition against the reading just closed (labels of the keys it covers, window change fraction). Sets
        `halt` when it holds; the sequence then sends nothing more (`input_sequence` body). An unreadable frame (None) is
        no reading: never a stop."""
        labels, frac = seg
        if frac is None:
            return
        self.cond_reads += 1
        why = ""
        if self.cond.get("degismezse") and frac <= KEY_STILL_FRAC:
            why = "degismezse"
        elif "degisim_ustu" in self.cond and frac * 100 > self.cond["degisim_ustu"]:
            why = f"degisim_ustu %{_fmt(self.cond['degisim_ustu'])}"
        if not why:
            return
        n = tr.sent
        who = (f"{n}. tuştan sonra ({labels[0]})" if len(labels) == 1
               else f"{n - len(labels) + 1}-{n}. tuşlardan sonra ({' '.join(labels)})")
        self.halt = f"{who} {'pencere' if getattr(tr.prev, 'scoped', False) else 'ekran'} {_key_pct(frac)} ({why})"

    def note(self, text: str) -> None:
        self.log.append(text)


def _fmt(sec: float) -> str:
    return f"{sec:.2f}".rstrip("0").rstrip(".")


# ----------------------------------------------------------------------------- facts: foreground, window fronting
def _fg() -> tuple:
    """(handle, label) of the foreground window. The handle is what is compared (a title changes while typing: `*` on a
    modified document is the same window)."""
    try:
        from tools import hands

        win = hands.foreground_win()
        if win is None:
            return 0, "önde okunabilir pencere yok (kilit ekranı, masaüstü ya da yükseltilmiş bir uygulama olabilir)"
        return win.hwnd, win.label()
    except Exception:  # noqa: BLE001
        _swallowed()
        return -1, "ön pencere okunamadı"


def _eray_active() -> bool:
    """Were Eray's own hands on the keyboard / mouse just now (`hands.eray_active_sec`)? The hand sense when it is up
    (deliberate physical input only, drift is not use), else the input ledger's idle time. Unknown = no."""
    try:
        from core import config

        span = max(0.0, float(config.get("hands.eray_active_sec")))
        sense = _sense()
        if sense is not None:
            if sense.deliberate(sense.since(sense.now() - span)):
                return True
            if sense.up_for() >= span:
                return False          # it listened the whole span and saw no use
        from core.task_engine.resources import eray_input_idle   # no sense, or it came up a moment ago

        return float(eray_input_idle()) < span
    except Exception:  # noqa: BLE001
        _swallowed()
        return False


def _his_window() -> tuple:
    """(handle, label) of the foreground window while Eray is using the computer, else (0, "")."""
    if not _eray_active():
        return 0, ""
    fg = _fg()
    return fg if fg[0] and fg[0] > 0 else (0, "")


def _refront(hwnd: int) -> bool:
    """Hand the foreground back to a window, checked. No "previous step" bookkeeping: it is Eray's window, not hers."""
    from tools import hands

    for aggressive, wait in ((False, 0.15), (True, 0.3)):
        try:
            hands.BACKEND.activate(hwnd, aggressive=aggressive)
        except Exception:  # noqa: BLE001
            _swallowed()
        end = time.monotonic() + wait
        while time.monotonic() < end:
            if hands._is_front(hwnd):
                return True
            time.sleep(0.01)
    return False


def _give_back(his: tuple, post: tuple) -> str:
    """After the call: when it moved the foreground away from the window Eray was using, give it back. -> a fact line."""
    if not his[0] or post[0] == his[0]:
        return ""
    game = _protected_game()
    if game:   # anti-cheat limit: taking the foreground (a synthetic key + SetForegroundWindow) is input too
        return f" | ön pencere geri verilmedi: çekirdek hile korumalı bir oyun açık ({game})"
    try:
        ok = _refront(his[0])
    except Exception:  # noqa: BLE001
        _swallowed()
        ok = False
    return (f" | ön pencere Eray'ın kullandığına geri verildi: {his[1]}" if ok
            else f" | ön pencere Eray'ın kullandığına geri verilemedi: {his[1]}")


def _at_win(at) -> tuple:
    """(handle, label) of the top-level window under a desktop point; (0, "") when it cannot be read (then the result falls
    back to the foreground window, as for unpositioned input)."""
    try:
        from tools import hands

        h = hands.BACKEND.window_at(int(at[0]), int(at[1]))
        win = hands.win_of(h) if h else None
        return (win.hwnd, win.label()) if win is not None else (0, "")
    except Exception:  # noqa: BLE001
        _swallowed()
        return 0, ""


def _front(spec: str) -> str:
    """Bring the named window to the front, VERIFIED (hands layer). -> "" when it is in front, else the refusal fact."""
    from tools import hands

    res = hands.resolve_window(spec)
    if res.ambiguous:
        return hands.ambiguity_text(res)
    if res.win is None:
        return f"pencere bulunamadı: {str(spec)[:60]}"
    win, ok, detail = hands.focus_resolved(res.win)
    return "" if ok else f"hedef pencere öne alınamadı ({detail})"


# ----------------------------------------------------------------------------- one call
def _compose(runner: Runner, pre: tuple, post: tuple, stopped: str, error: str, released: list, what_if_nothing: str,
             target: tuple | None = None) -> str:
    """`target` = (handle, label) of the window under a positioned click. A click lands on the window under the point, not
    on the one in front, and that window coming to the front is what a click does: only a THIRD window in front after
    the call is the warning."""
    did = "; ".join(runner.log[:14]) + (f"; … (+{len(runner.log) - 14} adım)" if len(runner.log) > 14 else "")
    did = did or what_if_nothing
    parts = []
    if error:
        parts.append(f"HATA: {error}" + (f" | yapılan: {did}" if runner.log else ""))
    elif stopped:
        parts.append(f"DURDURULDU: {stopped} | yapılan: {did}")
    else:
        parts.append(f"GİRDİ GÖNDERİLDİ: {did}")   # sent is all the hand knows; the screen line after it is the evidence
    parts.extend(runner.facts)
    if target and target[0]:
        parts.append(f"tık şu pencerenin üstüne gitti: {target[1]}")
        if post[0] != target[0]:
            parts.append(f"DİKKAT: çağrı bitince önde: {post[1]}" if post[0] != pre[0]
                         else f"önde olan pencere değişmedi: {post[1]}")
    else:
        parts.append(f"girdi şu pencereye gitti: {pre[1]}")
        if post[0] != pre[0]:
            parts.append(f"DİKKAT: çağrı bitince önde: {post[1]}")
    if runner.persisted:
        parts.append(f"basılı bırakıldı (en çok {_fmt(MAX_HOLD_SEC)} sn sonra kendiliğinden bırakılır; `up` ile bırak): "
                     + ", ".join(runner.persisted))
    if released:
        parts.append("basılı kalanlar bırakıldı: " + ", ".join(released))
    return " | ".join(parts)


# No screen line (the fact is off or the capture failed): said as a fact. Whether to look is hers (ADR-073); the result
# never orders a look and never claims an effect.
UNSEEN_LINE = "Ekrana bakılmadı; girdinin etkisi bilinmiyor."


class _KeyTrack:
    """What the target window did after each key of an `input_sequence` (a sense, ADR-073: facts only, no verdict). One
    frame is taken at the end of a wait that follows key presses (inside that wait: the call is no longer for it; a wait
    shorter than a grab takes none), one at the end of the call (the frame the screen fact takes anyway). The change between
    two frames is the reading of the keys pressed in between (back-to-back keys share one reading). Whole monitor when the
    window is unknown, like the screen fact. Never raises."""

    def __init__(self, base, rect):
        self.prev = base            # the last frame taken (the one before the first key at the start)
        self.rect = rect
        self.cost = SAMPLE_COST_GUESS   # seconds one grab takes (measured after the first one)
        self.pending: list = []     # key labels pressed since the last frame
        self.segs: list = []        # (labels, fraction | None) per closed interval
        self.sent = 0               # keys pressed so far (the ordinal of the last key of a closed interval)

    def add(self, label: str) -> None:
        self.pending.append(label)
        self.sent += 1

    def fits(self, sec: float) -> bool:
        return bool(self.pending) and sec >= self.cost

    def sample(self):
        """Take one frame and close the interval. -> the closed interval (labels, fraction | None), or None when it failed."""
        try:
            from perception import screen_delta

            t = _now()
            cur = screen_delta.snap(None, self.prev.monitor, self.rect)
            self.cost = 0.5 * self.cost + 0.5 * max(0.0, _now() - t)
            self._close(cur)
            return self.segs[-1]
        except Exception:  # noqa: BLE001
            _swallowed()
            return None

    def _close(self, cur) -> None:
        from perception import screen_delta

        frac = screen_delta.delta(self.prev.whole, cur.whole) if cur is not None else None
        self.segs.append((self.pending, frac))
        self.pending = []
        if cur is not None:
            self.prev = cur

    def finish(self, last) -> str:
        """The fact line (" | tuşlar (pencere değişimi): up %4, up %0 ×2, right %4") once the call is over; "" when fewer than
        two readings exist (one reading is the screen fact itself)."""
        try:
            if self.pending:
                self._close(last)
            if len(self.segs) < 2:
                return ""
            ents = []
            for labels, frac in self.segs:
                name = labels[0] if len(labels) == 1 else "(" + " ".join(labels) + ")"
                ents.append(f"{name} {_key_pct(frac)}")
            runs: list = []
            for e in ents:
                if runs and runs[-1][0] == e:
                    runs[-1][1] += 1
                else:
                    runs.append([e, 1])
            parts = [e if n == 1 else f"{e} ×{n}" for e, n in runs]
            head = f"tuşlar ({'pencere' if getattr(self.prev, 'scoped', False) else 'ekran'} değişimi): "
            if len(head) + len(", ".join(parts)) > KEYS_LINE_MAX:   # the middle goes: where it started and how it ended stay
                short = parts
                for drop in range(1, len(parts) - 1):
                    cut = (len(parts) - drop) // 3
                    short = parts[:cut] + [f"… (+{drop} okuma)"] + parts[cut + drop:]
                    if len(head) + len(", ".join(short)) <= KEYS_LINE_MAX:
                        break
                parts = short
            return " | " + head + ", ".join(parts)
        except Exception:  # noqa: BLE001
            _swallowed()
            return ""


def _key_pct(frac) -> str:
    if frac is None:
        return "?"
    v = frac * 100
    if v >= 1:
        return f"%{round(v)}"
    return "%0" if v < 0.05 else "%" + f"{v:.1f}".replace(".", ",")


def _session(window: str, cancel_event, body, nothing: str, at: tuple | None = None, stay: bool = False,
             keytrack: bool = False) -> str:
    """Front the window (when named), run `body(runner)` and always release what it pressed. `at` = the desktop point of a
    positioned click (the screen fact then also reads a box around it). One keyboard focus is shared with Eray: when his
    own hands were on the keyboard / mouse just before the call and the call moved the foreground, it is handed back to
    his window at the end (`stay`: not handed back).

    HARD LIMIT first (PLAY_LOOP_DESIGN AM-1, Eray's account must never be put at risk): while a kernel-anti-cheat-protected
    game is running nothing is sent to ANY window and nothing is fronted. No key, no environment variable, no flag skips
    this. What is already held is still released: `release_all_held` and the watchdog remove input, they never add it."""
    game = _protected_game(fresh=True)
    if game:
        from perception import anticheat

        return anticheat.refusal_line(game)
    his = (0, "") if stay else _his_window()
    if window:
        try:
            why = _front(str(window))
        except Exception as exc:  # noqa: BLE001
            _swallowed()
            why = f"pencere hazırlanamadı: {type(exc).__name__}: {exc}"
        if why:
            return f"YAPILMADI — {why}; girdi gönderilmedi."
    pre = _fg()
    target = _at_win(at) if at is not None else None
    # The screen fact reads the NAMED target window when the caller named one (its rectangle, after the fronting verified it
    # is the foreground); no named window = the whole monitor, as before.
    rect = _win_rect(pre[0]) if window and pre[0] and pre[0] > 0 else None
    shots = (_screen_begin(at, rect) if rect is not None else _screen_begin(at))   # before the hand-sense window opens: its gap is not part of "what Eray's hands did"
    sense = _sense()
    live = _live_turn()
    t0 = sense.now() if sense is not None else 0.0
    runner = Runner(_stopper(cancel_event, hands_free=live and sense is not None))
    if keytrack and shots is not None:
        runner.track = _KeyTrack(shots[1] or shots[0], shots[3])
    stopped = error = ""
    released: list = []
    try:
        body(runner)
    except _Stopped as s:
        stopped = str(s)
    except Exception as exc:  # noqa: BLE001 — never raises into the turn
        _swallowed()
        error = f"{type(exc).__name__}: {exc}"
    finally:
        released = runner.release_all()
    screen = _screen_fact(shots, runner.track) or f" | {UNSEEN_LINE}"
    post = _fg()
    out = _compose(runner, pre, post, stopped, error, released, nothing, target)
    return out + _give_back(his, post) + _hand_fact(sense, t0) + screen


def _win_rect(hwnd) -> tuple | None:
    """Desktop rectangle (left, top, right, bottom) of a window, or None when it cannot be read / is empty."""
    try:
        from tools import hands

        win = hands.win_of(hwnd)
        r = tuple(win.rect) if win is not None else ()
        return r if len(r) == 4 and r[2] > r[0] and r[3] > r[1] else None
    except Exception:  # noqa: BLE001
        _swallowed()
        return None


def _screen_begin(at, rect=None):
    """Frame P0, a short gap, frame P1 (was the screen already moving?). -> state for `_screen_fact`, or None when the fact is
    off or nothing could be captured (then no line and no delay). `rect` = the named target window's rectangle (the frames
    then cover that window only); None = the whole monitor. Never raises."""
    try:
        from core import config
        from perception import screen_delta

        if not config.get("hands.screen_fact"):
            return None
        p0 = screen_delta.snap(at, 0, rect)
        if p0 is None:
            return None
        _sleep(max(0.0, float(config.get("hands.screen_pre_gap_sec"))))
        return p0, screen_delta.snap(at, p0.monitor, rect), at, rect
    except Exception:  # noqa: BLE001
        _swallowed()
        return None


def _screen_fact(state, track=None) -> str:
    """After the input: the configured settle, frame A, and what the three frames say (` | <line>`), once per call. A fact for
    Lucy, never a verdict (ADR-073). `track` (an `input_sequence`'s `_KeyTrack`) adds the per-key readings, closed with A."""
    if state is None:
        return ""
    try:
        from core import config
        from perception import screen_delta

        p0, p1, at, rect = state
        _sleep(max(0.0, float(config.get("hands.screen_settle_sec"))))
        a = screen_delta.snap(at, p0.monitor, rect)
        line = screen_delta.fact_line(p0, p1, a)
        keys = track.finish(a) if track is not None else ""
    except Exception:  # noqa: BLE001
        _swallowed()
        return ""
    return (f" | {line}" if line else "") + keys


def _hand_fact(sense, t0: float) -> str:
    """What Eray's physical hands did while the call ran (kinds only), or that the sense was not there. A fact for Lucy,
    never a verdict: she decides what it means (ADR-073)."""
    try:
        from perception import hand_sense

        if sense is None:
            return " | " + hand_sense.UNAVAILABLE_LINE
        line = hand_sense.fact_line(sense.since(t0))
    except Exception:  # noqa: BLE001
        _swallowed()
        return ""
    return f" | {line}" if line else ""


def _num(value, name: str, lo: float | None = None, hi: float | None = None) -> float:
    try:
        v = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{name} sayı olmalı (verilen: {str(value)[:20]!r})") from None
    if v != v or v in (float("inf"), float("-inf")):
        raise ValueError(f"{name} geçerli bir sayı değil")
    if lo is not None and v < lo or hi is not None and v > hi:
        raise ValueError(f"{name}={_fmt(v)} sınır dışı (izinli aralık {_fmt(lo) if lo is not None else '-∞'} … "
                         f"{_fmt(hi) if hi is not None else '∞'})")
    return v


def _refuse(why: str) -> str:
    return f"YAPILMADI — {why}; girdi gönderilmedi."


def _kontrol_karakteri(text) -> str | None:
    """The first control character (C0, DEL, C1) in `text` other than a line break or a tab, else None. Typed as Unicode
    input it would edit the line it is typed into (backspace, Esc ...), so what is on screen would not be the text the
    red-line gate read: the hands refuse it. Keys go through `press_keys`, not through text."""
    for ch in str(text if text is not None else ""):
        if (ord(ch) < 32 or 0x7F <= ord(ch) <= 0x9F) and ch not in (chr(10), chr(13), chr(9)):
            return ch
    return None


def _kontrol_reddi(text) -> str:
    ch = _kontrol_karakteri(text)
    return "" if ch is None else (f"metinde kontrol karakteri var (U+{ord(ch):04X}); tuş için press_keys kullan, "
                                  "yazıya kontrol karakteri koyma")


def _total_check(total: float) -> str:
    if total > MAX_SEQUENCE_SEC:
        return (f"planlanan süre {_fmt(total)} sn, tek çağrı sınırı {_fmt(MAX_SEQUENCE_SEC)} sn: işi birkaç çağrıya "
                "böl (sınır, modelin turunu dakikalarca kilitlememek için)")
    return ""


# ----------------------------------------------------------------------------- tools
def press_keys(keys, hold_sec=0, action="press", window="", cancel_event=None) -> str:
    """Press shortcuts / keys: `keys` = combos separated by spaces (`ctrl+s`, `alt+tab`, `w`). `hold_sec` holds each combo
    that long; `action` = press | down | up (down keeps it pressed until `up`, at most `MAX_HOLD_SEC`)."""
    combos, err = parse_combos(keys)
    if err:
        return _refuse(err)
    act = str(action or "press").casefold()
    if act not in ("press", "down", "up"):
        return _refuse(f"action press, down ya da up olmalı (verilen: {act[:20]!r})")
    try:
        hold = _num(hold_sec or 0, "hold_sec", 0, MAX_HOLD_SEC)
    except ValueError as e:
        return _refuse(str(e))
    total = len(combos) * ((hold or TAP_SEC) + KEY_GAP_SEC) if act == "press" else 0.0
    bad = _total_check(total)
    if bad:
        return _refuse(bad)

    def body(rn: Runner) -> None:
        if act == "press":
            rn.do(Step("key", keys=combos, sec=hold))
        elif act == "down":
            for c in combos:
                rn.persist_down(c)
            rn.note("basılı: " + " ".join(c.label for c in combos))
        else:
            rn.do(Step("up", keys=combos))

    return _session(window, cancel_event, body, "hiçbir tuş gönderilmedi")


def type_text(text, press_enter=False, window="", cancel_event=None) -> str:
    """Type text into whatever has the focus (Unicode, so Turkish characters are exact; a line break is Enter)."""
    t = str(text if text is not None else "")
    if not t and not press_enter:
        return _refuse("yazılacak metin boş")
    if len(t) > MAX_TEXT_CHARS:
        return _refuse(f"metin {len(t)} karakter, tek çağrı sınırı {MAX_TEXT_CHARS}: birkaç parçaya böl")
    if _kontrol_reddi(t):
        return _refuse(_kontrol_reddi(t))
    enter = press_enter is True or str(press_enter).casefold() in ("true", "1")

    def body(rn: Runner) -> None:
        rn.do(Step("text", text=t, flag=enter))

    return _session(window, cancel_event, body, "hiçbir şey yazılmadı")


def mouse(action="click", x=None, y=None, dx=None, dy=None, button="left", amount=None, sec=0, horizontal=False,
          window="", stay=False, cancel_event=None) -> str:
    """Mouse: move (absolute x,y or raw relative dx,dy), click, double, down, up, scroll. A positioned click / double
    click puts the pointer back where it was right after (the pointer is shared with Eray); `stay` leaves the pointer and
    the foreground on the clicked point."""
    act = str(action or "click").casefold()
    if act not in ("move", "click", "double", "down", "up", "scroll"):
        return _refuse(f"action move, click, double, down, up ya da scroll olmalı (verilen: {act[:20]!r})")
    btn = str(button or "left").casefold()
    if btn not in _BUTTONS:
        return _refuse(f"button {', '.join(_BUTTONS)} olmalı (verilen: {btn[:20]!r})")
    try:
        secs = _num(sec or 0, "sec", 0, MAX_HOLD_SEC)
        xs = None if x is None else int(_num(x, "x"))
        ys = None if y is None else int(_num(y, "y"))
        dxs = None if dx is None else _num(dx, "dx", -MAX_REL_MOVE, MAX_REL_MOVE)
        dys = None if dy is None else _num(dy, "dy", -MAX_REL_MOVE, MAX_REL_MOVE)
        notches = int(_num(amount, "amount", -MAX_SCROLL, MAX_SCROLL)) if amount is not None else None
    except ValueError as e:
        return _refuse(str(e))
    if (xs is None) != (ys is None):
        return _refuse("x ve y birlikte verilmeli")
    horiz = horizontal is True or str(horizontal).casefold() in ("true", "1")
    keep = stay is True or str(stay).casefold() in ("true", "1")
    rel = dxs is not None or dys is not None
    if act == "move" and not rel and xs is None:
        return _refuse("move için x,y (mutlak) ya da dx,dy (göreli) ver")
    if act == "scroll" and not notches:
        return _refuse("scroll için amount ver (yukarı +, aşağı −; tek çentik 1)")
    bad = _total_check(secs + 0.5)
    if bad:
        return _refuse(bad)
    pos = (xs, ys) if xs is not None else None

    def body(rn: Runner) -> None:
        if act == "move":
            if rel:
                rn.do(Step("move", a=dxs or 0, b=dys or 0, sec=secs))
            else:
                rn.do(Step("to", a=xs, b=ys, sec=secs))
        elif act in ("click", "double"):
            back = None
            if pos is not None and not keep:
                try:
                    back = tuple(BACKEND.cursor())
                except Exception:  # noqa: BLE001 — unknown position: the pointer simply stays on the clicked point
                    _swallowed()
            try:
                rn.do(Step("click", button=btn, sec=secs, flag=act == "double", pos=pos))   # position: ONE move + down batch
            finally:
                if back is not None:
                    rn.cursor_back(back)
            if back is not None:
                return   # the log already says where the pointer is
        else:
            if pos is not None:
                rn.do(Step("to", a=pos[0], b=pos[1]))
            if act == "down":
                rn.persist_button_down(btn)
                rn.note(f"fare {btn} basılı")
            elif act == "up":
                rn.do(Step("mouse_up", button=btn))
            else:
                rn.do(Step("scroll", amount=notches, horizontal=horiz))
        _cursor_fact(rn)

    return _session(window, cancel_event, body, "fare olayı gönderilmedi", at=pos if act in ("click", "double") else None,
                    stay=keep)


def _cursor_fact(rn: Runner) -> None:
    """Where the pointer is after the call (a relative move is raw counts: on the desktop the pointer speed setting
    changes how far that is, so the position is stated, not assumed)."""
    try:
        cx, cy = BACKEND.cursor()
        rn.note(f"imleç şimdi ({cx},{cy})")
    except Exception:  # noqa: BLE001
        _swallowed()


_STEP_KINDS = ("key", "hold", "down", "up", "move", "to", "click", "mouse_down", "mouse_up", "scroll", "text", "wait")


def _parse_step(i: int, raw) -> Step:
    if not isinstance(raw, dict):
        raise ValueError(f"adım {i}: nesne olmalı")
    kinds = [k for k in _STEP_KINDS if k in raw]
    if len(kinds) != 1:
        raise ValueError(f"adım {i}: tam olarak bir eylem olmalı ({', '.join(_STEP_KINDS)}); bulunan: {kinds or 'yok'}")
    kind = kinds[0]
    sec = _num(raw.get("sec") or 0, f"adım {i} sec", 0, MAX_HOLD_SEC)

    def pair(name):
        v = raw[name]
        if not isinstance(v, (list, tuple)) or len(v) != 2:
            raise ValueError(f"adım {i}: {name} [a, b] biçiminde iki sayı olmalı")
        return _num(v[0], f"adım {i} {name}[0]"), _num(v[1], f"adım {i} {name}[1]")

    def combos(name):
        cs, err = parse_combos(raw[name])
        if err:
            raise ValueError(f"adım {i}: {err}")
        return cs

    if kind == "key":
        return Step("key", keys=combos("key"), sec=sec, idx=i)
    if kind == "hold":
        if sec <= 0:
            raise ValueError(f"adım {i}: hold için sec ver (0 < sec ≤ {_fmt(MAX_HOLD_SEC)})")
        return Step("key", keys=combos("hold"), sec=sec, idx=i)
    if kind in ("down", "up"):
        return Step(kind, keys=combos(kind), idx=i)
    if kind == "move":
        a, b = pair("move")
        if abs(a) > MAX_REL_MOVE or abs(b) > MAX_REL_MOVE:
            raise ValueError(f"adım {i}: göreli hareket ±{MAX_REL_MOVE} sınırını aşıyor")
        return Step("move", a=a, b=b, sec=sec, idx=i)
    if kind == "to":
        a, b = pair("to")
        return Step("to", a=a, b=b, sec=sec, idx=i)
    if kind in ("click", "mouse_down", "mouse_up"):
        v = str(raw[kind]).casefold()
        double = kind == "click" and v == "double"
        btn = "left" if double else v
        if btn not in _BUTTONS:
            raise ValueError(f"adım {i}: {kind} için {', '.join(_BUTTONS)}" + (" ya da double" if kind == "click" else "")
                             + f" ver (verilen: {v[:20]!r})")
        pos = None
        if kind == "click" and isinstance(raw.get("at"), (list, tuple)) and len(raw["at"]) == 2:
            pos = (int(_num(raw["at"][0], f"adım {i} at[0]")), int(_num(raw["at"][1], f"adım {i} at[1]")))
        return Step(kind, button=btn, sec=sec if kind == "click" else 0.0, flag=double, idx=i, pos=pos)
    if kind == "scroll":
        n = int(_num(raw["scroll"], f"adım {i} scroll", -MAX_SCROLL, MAX_SCROLL))
        if not n:
            raise ValueError(f"adım {i}: scroll 0 olamaz")
        return Step("scroll", amount=n, horizontal=bool(raw.get("horizontal")), idx=i)
    if kind == "text":
        t = str(raw["text"])
        if len(t) > MAX_TEXT_CHARS:
            raise ValueError(f"adım {i}: metin {len(t)} karakter (sınır {MAX_TEXT_CHARS})")
        if _kontrol_reddi(t):
            raise ValueError(f"adım {i}: {_kontrol_reddi(t)}")
        return Step("text", text=t, flag=bool(raw.get("enter")), idx=i)
    w = _num(raw["wait"], f"adım {i} wait", 0, MAX_HOLD_SEC)
    return Step("wait", sec=w, idx=i)


def _plan_sec(steps) -> float:
    total = 0.0
    for s in steps:
        if s.kind == "key":
            total += sum((s.sec or TAP_SEC) + KEY_GAP_SEC for _ in s.keys)
        elif s.kind in ("move", "to", "wait"):
            total += s.sec
        elif s.kind == "click":
            total += (s.sec or TAP_SEC) * (2 if s.flag else 1) + (CLICK_GAP_SEC if s.flag else 0)
        elif s.kind == "text":
            total += len(s.text) * CHAR_GAP_SEC
        total += STEP_OVERHEAD_SEC
    return total


_DUR_KEYS = ("degismezse", "degisim_ustu")


def _parse_dur(raw) -> tuple:
    """Her optional stop condition of an `input_sequence` (`dur`: `{"degismezse": true}` and / or `{"degisim_ustu": percent}`).
    -> (condition dict, "") ; ({}, "") when none was given ; ({}, problem) when it cannot be read (then the call runs without
    one, and says so: the condition is all or nothing)."""
    if raw is None or raw == "" or raw == {}:
        return {}, ""
    if isinstance(raw, str):
        try:
            import json

            raw = json.loads(raw)
        except ValueError:
            return {}, "JSON değil"
    if not isinstance(raw, dict):
        return {}, "nesne olmalı"
    extra = [k for k in raw if k not in _DUR_KEYS]
    if extra:
        return {}, f"bilinmeyen alan: {', '.join(str(k)[:20] for k in extra)}"
    cond: dict = {}
    if "degismezse" in raw:
        if not isinstance(raw["degismezse"], bool):
            return {}, "degismezse true/false olmalı"
        if raw["degismezse"]:
            cond["degismezse"] = True
    if "degisim_ustu" in raw:
        v = raw["degisim_ustu"]
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= 100:
            return {}, "degisim_ustu 0-100 arası yüzde olmalı"
        cond["degisim_ustu"] = float(v)
    return cond, ""


def _remaining(rest) -> str:
    keys = sum(len(s.keys) for s in rest if s.kind == "key")
    other = sum(1 for s in rest if s.kind != "key")
    if keys and other:
        return f"kalan {keys} tuş ve {other} başka adım gönderilmedi"
    if keys:
        return f"kalan {keys} tuş gönderilmedi"
    return f"kalan {other} adım gönderilmedi" if other else ""


def input_sequence(steps, window="", dur=None, cancel_event=None) -> str:
    """A short timed run of key holds, mouse moves and waits in ONE call (play a few seconds of a game). Whole call is
    validated first; between steps (and inside every wait / hold) the cancel event is checked; keys are always released.
    `dur` (optional, hers): stop after a key whose window change reading meets her condition; the rest is not sent."""
    if isinstance(steps, str):
        try:
            import json

            steps = json.loads(steps)
        except ValueError:
            return _refuse("steps bir liste olmalı")
    if not isinstance(steps, (list, tuple)) or not steps:
        return _refuse("steps boş: [{\"hold\": \"w\", \"sec\": 3}, ...] gibi bir liste ver")
    if len(steps) > MAX_STEPS:
        return _refuse(f"{len(steps)} adım, sınır {MAX_STEPS}: birkaç çağrıya böl")
    try:
        parsed = [_parse_step(i, s) for i, s in enumerate(steps, 1)]
    except ValueError as e:
        return _refuse(str(e))
    total = _plan_sec(parsed)
    bad = _total_check(total)
    if bad:
        return _refuse(bad)

    cond, problem = _parse_dur(dur)

    def body(rn: Runner) -> None:
        rn.cond = cond
        if problem:
            rn.facts.append(f"dur yok sayıldı ({problem}); dizi koşulsuz çalıştı")
        elif cond and rn.track is None:
            rn.facts.append("dur: pencere okuması yok (ekran olgusu kapalı ya da kare alınamadı); koşula bakılamadı")
        for i, s in enumerate(parsed):
            rn.do(s)
            if rn.halt:
                left = _remaining(parsed[i + 1:])
                rn.facts.append(f"durdu: {rn.halt} — {left}" if left else f"dur koşulu sağlandı: {rn.halt} — gönderilmemiş adım kalmamıştı")
                break
        else:
            if cond and rn.track is not None:
                rn.facts.append(f"dur: koşul sağlanmadı ({rn.cond_reads} okuma)" if rn.cond_reads
                                else "dur: hiç okuma alınamadı (tuşlardan sonra yeterince uzun bir wait yok ya da kare alınamadı)")
        if any(s.kind in ("move", "to", "click", "mouse_down", "mouse_up", "scroll") for s in parsed):
            _cursor_fact(rn)

    clicks = [s.pos for s in parsed if s.kind == "click" and s.pos is not None]
    out = _session(window, cancel_event, body, "hiçbir adım yapılmadı", at=clicks[-1] if clicks else None, keytrack=True)
    return out.replace("yapılan:", f"yapılan (planlanan {_fmt(total)} sn, {len(parsed)} adım):", 1)
