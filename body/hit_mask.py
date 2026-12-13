"""Click-through for her desktop window (vision section 14): mouse input passes through wherever she is NOT drawn.

How it works (one authority per piece):
- `frontend/js/hitmask.js` (the page) downsamples the ALPHA of her WebGL canvas right after a render, a few times a
  second, into a coarse occupancy grid (40 x 60 cells, 1 bit per cell). The page is not trusted: this module pulls the
  grid with `runJavaScript` and validates it strictly (`Mask.decode`); anything malformed is ignored.
- This module keeps the grid and a 60 Hz poll of the global cursor. Over (or within a cell or two of) a drawn cell the
  window is input-opaque as before; elsewhere it gets `WS_EX_TRANSPARENT` and the OS hands the click to whatever is
  behind. The flag is toggled with SetWindowLong on the existing HWND: no window recreation (so no flicker), no
  SetWindowPos (z-order / always-on-top untouched) and no display-affinity call (capture exclusion untouched).
- Fail-open everywhere: no mask, stale mask (older than `MASK_STALE_S`), empty mask, the page is not the pet page,
  kill switch off (`ui.click_through`), any error -> the window stays opaque exactly as it was before this feature.
- A grab / drag / poke starts with a press on her, which only happens while the window is opaque; while the pet's press
  or drag is in progress, a popup menu is open, or a mouse button is held, the state is frozen opaque (or, if a button
  was pressed elsewhere, frozen as it was) so a drag can never lose its window.

Pure logic (`Mask`, `ClickThrough`, `window_fraction`) is separate from Win32 (`Win32Style`) and Qt (`install`), so
`tests/hit_mask_test.py` runs without a display. The poll is an engineering timer: it decides no behaviour of hers."""
from __future__ import annotations

import base64
import binascii
import json
import math
import sys
import time

_IS_WIN = sys.platform == "win32"

GW_MIN, GW_MAX = 8, 96          # accepted grid size (cells); the page sends 40 x 60
MAX_B64 = 2048                  # the largest legal payload (96 x 96 bits = 1152 bytes = 1536 chars) plus slack
POLL_MS = 16                    # cursor poll (engineering): a click must find the window already opaque
PAD_IN = 1                      # cells around her that count as "on her" while the window is pass-through
PAD_OUT = 2                     # wider ring that keeps the window opaque once it is (spatial hysteresis)
LEAVE_DWELL_S = 0.12            # the cursor must stay out of the wide ring this long before pass-through (edge jitter)
MASK_STALE_S = 3.0              # an older sample is not trusted: the window goes back to opaque
PULL_HOT_S = 0.12               # mask pull gap while the cursor is near her window
PULL_IDLE_S = 1.0               # ... and while it is far away
HOT_MARGIN_PX = 80              # "near her window" (logical px around the rectangle)
HEAL_S = 1.0                    # how often the believed flag is checked against the real one
DEV_CURSOR_MAX_S = 20.0

GWL_EXSTYLE = -20
WS_EX_TRANSPARENT = 0x00000020
WS_EX_LAYERED = 0x00080000

CURRENT: "Driver | None" = None  # the installed driver (read by the dev probe and her fact line)


# --------------------------------------------------------------------------- the mask


def _as_int(v) -> int | None:
    """An int, or a float that is a whole number (the page's JS numbers may arrive either way); else None."""
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return v
    if isinstance(v, float) and math.isfinite(v) and v.is_integer():
        return int(v)
    return None


class Mask:
    """Coarse occupancy grid of what is drawn: `w` x `h` cells, row 0 = top of the window, one byte (0/1) per cell."""

    __slots__ = ("w", "h", "cells", "n", "seq")

    def __init__(self, w: int, h: int, cells: bytes, seq: int = 0):
        self.w, self.h, self.cells, self.seq = w, h, cells, seq
        self.n = sum(cells)

    @classmethod
    def decode(cls, payload) -> "tuple[Mask, float] | None":
        """The page's reply -> (Mask, sample age in seconds), or None if anything is off. Never raises."""
        return cls.parse(payload)[0]

    @classmethod
    def parse(cls, payload) -> "tuple[tuple[Mask, float] | None, str]":
        """Like `decode` but also says WHY a payload was refused (empty reason when accepted). Accepts the JSON string
        the page sends (`takeJson`; Qt hands a JS object back as '' so the page serialises it) or a dict (tolerant:
        QVariantMap with float numbers). Never raises."""
        try:
            if isinstance(payload, (bytes, bytearray, memoryview)):
                payload = bytes(payload).decode("utf-8")
            if isinstance(payload, str):
                if len(payload) > MAX_B64 + 256:
                    return None, "json too long"
                payload = json.loads(payload)
            if not isinstance(payload, dict):
                return None, f"not an object ({type(payload).__name__})"
            if _as_int(payload.get("v")) != 1:
                return None, f"bad version {payload.get('v')!r}"
            w, h, seq = _as_int(payload.get("w")), _as_int(payload.get("h")), _as_int(payload.get("seq", 0))
            if w is None or h is None or not (GW_MIN <= w <= GW_MAX and GW_MIN <= h <= GW_MAX):
                return None, f"bad grid {payload.get('w')!r}x{payload.get('h')!r}"
            b64 = payload.get("b")
            if not isinstance(b64, str) or not b64 or len(b64) > MAX_B64:
                return None, "bad bits field"
            raw = base64.b64decode(b64, validate=True)
            if len(raw) != (w * h + 7) // 8:
                return None, f"bits length {len(raw)} != {(w * h + 7) // 8}"
            cells = bytearray(w * h)
            for i in range(w * h):
                if raw[i >> 3] & (1 << (i & 7)):
                    cells[i] = 1
            age = payload.get("age", 0)
            if isinstance(age, bool) or not isinstance(age, (int, float)) or not math.isfinite(age):
                age = 0
            age_s = min(max(float(age), 0.0), 60000.0) / 1000.0
            seq = seq or 0
            m = cls(w, h, bytes(cells), seq)
            return ((m, age_s), "") if m.n > 0 else (None, "empty mask")   # an empty mask carries no information
        except (ValueError, TypeError, binascii.Error, OverflowError, RecursionError):
            return None, "undecodable"

    def drawn(self, nx: float, ny: float) -> bool:
        """Is the cell under the window fraction (nx, ny) (0..1, y down) drawn?"""
        return self.near(nx, ny, 0)

    def near(self, nx: float, ny: float, r: int) -> bool:
        """Is any drawn cell within `r` cells (Chebyshev) of the cell under (nx, ny)? Outside the grid -> only the
        part of the ring that overlaps it counts; non-finite input -> False."""
        try:
            if not (math.isfinite(nx) and math.isfinite(ny)):
                return False
            if nx < -1.0 or nx > 2.0 or ny < -1.0 or ny > 2.0:
                return False
            cx, cy = math.floor(nx * self.w), math.floor(ny * self.h)
        except (TypeError, ValueError, OverflowError):
            return False
        w, h, cells = self.w, self.h, self.cells
        for y in range(max(0, cy - r), min(h - 1, cy + r) + 1):
            row = y * w
            for x in range(max(0, cx - r), min(w - 1, cx + r) + 1):
                if cells[row + x]:
                    return True
        return False

    def rows(self) -> list[str]:
        return ["".join("#" if self.cells[y * self.w + x] else "." for x in range(self.w)) for y in range(self.h)]


def window_fraction(cursor, rect, scale: float = 1.0):
    """Cursor -> fraction of the window (0..1, y down). `cursor` is in the unit of `scale` x logical px (scale 1.0 =
    logical px, what Qt's QCursor and the window rectangle both use; pass the screen's device-pixel ratio if the cursor
    comes from a physical-pixel API); `rect` = (x, y, w, h) in logical px. None if the rectangle is degenerate."""
    try:
        cx, cy = float(cursor[0]), float(cursor[1])
        x, y, w, h = (float(v) for v in rect)
        s = float(scale)
    except (TypeError, ValueError, IndexError):
        return None
    if w <= 0 or h <= 0 or s <= 0 or not all(math.isfinite(v) for v in (cx, cy, x, y, w, h, s)):
        return None
    return (cx / s - x) / w, (cy / s - y) / h


# --------------------------------------------------------------------------- Win32 flag


class Win32Style:
    """Reads / sets WS_EX_TRANSPARENT on one HWND. A private WinDLL handle: other modules set their own argtypes on the
    shared `ctypes.windll.user32`, so ours cannot clash with them."""

    def __init__(self, hwnd_getter):
        self._hwnd_getter = hwnd_getter
        self._u = None
        if _IS_WIN:
            import ctypes
            from ctypes import wintypes

            u = ctypes.WinDLL("user32")
            u.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
            u.GetWindowLongW.restype = ctypes.c_long
            u.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
            u.SetWindowLongW.restype = ctypes.c_long
            u.IsWindow.argtypes = [wintypes.HWND]
            u.GetAsyncKeyState.argtypes = [ctypes.c_int]
            u.GetAsyncKeyState.restype = ctypes.c_short
            self._u = u

    def _hwnd(self) -> int:
        try:
            return int(self._hwnd_getter() or 0)
        except (TypeError, ValueError, RuntimeError, AttributeError):
            return 0

    def ex_style(self) -> int | None:
        h = self._hwnd()
        if self._u is None or not h:
            return None
        try:
            if not self._u.IsWindow(h):
                return None
            return int(self._u.GetWindowLongW(h, GWL_EXSTYLE)) & 0xFFFFFFFF
        except (OSError, ValueError, TypeError):
            return None

    def get(self) -> bool | None:
        ex = self.ex_style()
        return None if ex is None else bool(ex & WS_EX_TRANSPARENT)

    def set(self, on: bool) -> bool:
        """Set the flag and read it back (evidence, not the call's return value). True when the window now shows `on`."""
        import ctypes

        ex = self.ex_style()
        h = self._hwnd()
        if ex is None or not h:
            return False
        new = (ex | WS_EX_TRANSPARENT) if on else (ex & ~WS_EX_TRANSPARENT)
        if new != ex:
            try:
                self._u.SetWindowLongW(h, GWL_EXSTYLE, ctypes.c_long(new & 0xFFFFFFFF).value)
            except (OSError, ValueError, TypeError):
                return False
        return self.get() == bool(on)

    def buttons_down(self) -> bool:
        """Is any mouse button (left / right / middle) held right now, in any window?"""
        if self._u is None:
            return False
        try:
            return any(self._u.GetAsyncKeyState(vk) & 0x8000 for vk in (0x01, 0x02, 0x04))
        except (OSError, ValueError, TypeError):
            return False


# --------------------------------------------------------------------------- the decision


class ClickThrough:
    """Pure state machine: mask + cursor + pet state -> should the window pass input through? `style` is any object with
    `get() -> bool | None` and `set(bool) -> bool` (the real one is `Win32Style`; the tests use a fake)."""

    def __init__(self, style, clock=time.monotonic):
        self.style = style
        self.clock = clock
        self.mask: Mask | None = None
        self.mask_at = 0.0           # when the sample was TAKEN by the page (monotonic seconds)
        self.transparent = False     # what we believe the window is
        self.last_near = -1e9
        self.last_heal = 0.0
        self.style_errors = 0
        self.disabled = ""           # non-empty = gave up (we only ever leave the window opaque then)
        self.rejected = 0            # malformed masks from the page
        self.last_reject = ""        # why the last one was refused (dev probe)
        self.last_reject_raw = ""    # short repr of that payload
        self.accepted = 0
        self.ticks = 0
        self.flips = 0
        self.heals = 0

    # ---- mask intake
    def set_mask(self, payload, now: float | None = None) -> bool:
        """Page reply. None = the page has no mask (not the pet page / not drawn yet / reloaded): forget ours.
        Malformed -> ignored (the older mask simply ages out). True when a mask was accepted."""
        now = self.clock() if now is None else now
        if payload is None or (isinstance(payload, str) and not payload):   # Qt may deliver JS null as ''
            self.mask = None
            return False
        got, why = Mask.parse(payload)
        if got is None:
            self.rejected += 1
            self.last_reject = why
            return False
        self.mask, age = got
        self.mask_at = now - age
        self.accepted += 1
        return True

    def clear_mask(self) -> None:
        self.mask = None

    def mask_age(self, now: float | None = None) -> float | None:
        if self.mask is None:
            return None
        return max(0.0, (self.clock() if now is None else now) - self.mask_at)

    def usable(self, now: float | None = None) -> bool:
        age = self.mask_age(now)
        return age is not None and age <= MASK_STALE_S and not self.disabled

    # ---- the rule
    def want_transparent(self, nx: float, ny: float, *, now: float, grabbing: bool = False, popup: bool = False,
                         button_down: bool = False, enabled: bool = True, update: bool = True) -> bool:
        """Should the window pass input through with the cursor at window fraction (nx, ny)? `update=False` leaves the
        dwell timer alone (a dev preview)."""
        if not enabled or not self.usable(now):
            return False
        if grabbing or popup:
            return False
        if button_down:
            return self.transparent   # a button is held: never change who gets the rest of that click / drag
        m = self.mask
        if self.transparent:
            if m.near(nx, ny, PAD_IN):
                if update:
                    self.last_near = now
                return False
            return True
        if m.near(nx, ny, PAD_OUT):
            if update:
                self.last_near = now
            return False
        return (now - self.last_near) >= LEAVE_DWELL_S

    def apply(self, want: bool, now: float) -> None:
        """Make the window match `want`; check the believed flag against the real one about once a second."""
        if self.disabled:
            want = False
        if now - self.last_heal >= HEAL_S:
            self.last_heal = now
            actual = self.style.get()
            if actual is not None and actual != self.transparent:
                self.transparent = actual
                self.heals += 1
        if want == self.transparent:
            return
        if self.style.set(want):
            self.transparent = want
            self.flips += 1
            self.style_errors = 0
        else:
            self.style_errors += 1
            if self.style_errors >= 5:
                self.disabled = "the window flag cannot be set"

    def step(self, cursor, rect, *, grabbing=False, popup=False, button_down=False, enabled=True, visible=True,
             scale: float = 1.0, now: float | None = None) -> bool:
        """One poll. Returns the state the window is in afterwards (True = pass-through)."""
        now = self.clock() if now is None else now
        self.ticks += 1
        frac = window_fraction(cursor, rect, scale)
        if frac is None or not visible:
            want = False
        else:
            want = self.want_transparent(frac[0], frac[1], now=now, grabbing=grabbing, popup=popup,
                                         button_down=button_down, enabled=enabled)
        self.apply(want, now)
        return self.transparent

    def release(self) -> None:
        """Back to the old behaviour right now (kill switch, shutdown)."""
        self.apply(False, self.clock())


def is_hot(cursor, rect, scale: float = 1.0) -> bool:
    """Is the cursor on or near her window (the mask is worth pulling often)?"""
    try:
        cx, cy = float(cursor[0]) / scale, float(cursor[1]) / scale
        x, y, w, h = (float(v) for v in rect)
    except (TypeError, ValueError, IndexError, ZeroDivisionError):
        return False
    return (x - HOT_MARGIN_PX) <= cx <= (x + w + HOT_MARGIN_PX) and (y - HOT_MARGIN_PX) <= cy <= (y + h + HOT_MARGIN_PX)


# --------------------------------------------------------------------------- Qt wiring


def _enabled() -> bool:
    """`ui.click_through` (default ON; env JARVIS_UI_CLICK_THROUGH=0 or the preference switches it off)."""
    try:
        from core import config

        return bool(config.get("ui.click_through"))
    except (ImportError, KeyError):
        return True


class Driver:
    """Owns the timer on the Qt thread; reads the pet window, never decides anything about her behaviour."""

    def __init__(self, pet):
        from PySide6.QtCore import QTimer

        self.pet = pet
        self.style = Win32Style(lambda: int(pet.winId()))
        self.ctl = ClickThrough(self.style)
        self.dev_cursor: tuple[float, float, float] | None = None   # (x, y, expires monotonic): dev probe only
        self._enabled = True
        self._enabled_at = 0.0
        self._pull_at = 0.0
        self._inflight = False
        self._failed = ""
        self.last_rect = (0, 0, 0, 0)
        self.last_hot = False
        try:
            ex = self.style.ex_style()
            if ex is not None and not ex & WS_EX_LAYERED:
                self._note("window is not layered: WS_EX_TRANSPARENT may not pass clicks through")
        except (OSError, ValueError, TypeError):
            pass
        pet.view.loadFinished.connect(lambda _ok: self.ctl.clear_mask())   # a (re)loaded page starts without a mask
        self.timer = QTimer(pet)
        self.timer.timeout.connect(self._tick)
        self.timer.start(POLL_MS)

    @staticmethod
    def _note(msg: str) -> None:
        try:
            from core.system_log import system_log

            system_log("info", "click_through", msg)
        except (ImportError, OSError, ValueError, TypeError, RuntimeError):
            pass

    def _cursor(self, now: float):
        dc = self.dev_cursor
        if dc is not None:
            if now < dc[2]:
                return dc[0], dc[1]
            self.dev_cursor = None
        from PySide6.QtGui import QCursor

        p = QCursor.pos()
        return p.x(), p.y()

    def _tick(self) -> None:
        if self._failed:
            return
        now = time.monotonic()
        try:
            if now - self._enabled_at >= 1.0:   # kill switch, re-read about once a second
                self._enabled_at = now
                self._enabled = _enabled()
            pet = self.pet
            from PySide6.QtWidgets import QApplication

            rect = (pet.x(), pet.y(), pet.width(), pet.height())
            cursor = self._cursor(now)
            on_pet_page = self._on_pet_page()
            if not on_pet_page:
                self.ctl.clear_mask()
            hot = is_hot(cursor, rect)
            self.last_rect, self.last_hot = rect, hot
            self.ctl.step(
                cursor, rect,
                grabbing=bool(getattr(pet, "_pressed", False) or getattr(pet, "_dragging", False)),
                popup=QApplication.activePopupWidget() is not None,
                button_down=self.style.buttons_down(),
                enabled=self._enabled and on_pet_page,
                visible=pet.isVisible() and not getattr(pet, "_gorunmez", False),
                now=now)
            if self._enabled and on_pet_page:
                self._maybe_pull(now, hot)
        except (RuntimeError, AttributeError, TypeError, ValueError, OSError) as exc:
            self._failed = repr(exc)   # whatever it was: stop touching the window, leave it opaque
            self._note(f"click-through stopped: {exc!r}")
            try:
                self.ctl.release()
            except (RuntimeError, AttributeError, TypeError, ValueError, OSError):
                pass

    def _on_pet_page(self) -> bool:
        """Only the pet page ("/") produces a mask; the panel page (/desktop) and anything else stay opaque."""
        try:
            return (self.pet.view.url().path() or "/") == "/"
        except (RuntimeError, AttributeError, TypeError):
            return False

    def _maybe_pull(self, now: float, hot: bool) -> None:
        if self._inflight and now - self._pull_at < 2.0:
            return
        if now - self._pull_at < (PULL_HOT_S if hot else PULL_IDLE_S):
            return
        self._pull_at, self._inflight = now, True
        self.pet.view.page().runJavaScript(
            f"window.__hitMask ? window.__hitMask.takeJson({'true' if hot else 'false'}) : ''", self._on_mask)

    def _on_mask(self, res) -> None:
        self._inflight = False
        if not self.ctl.set_mask(res) and self.ctl.rejected == 1 and self.ctl.last_reject:
            self._note(f"first page reply refused: {self.ctl.last_reject}; got {type(res).__name__} {repr(res)[:120]}")
        if self.ctl.last_reject and not self.ctl.last_reject_raw:
            self.ctl.last_reject_raw = f"{type(res).__name__} {repr(res)[:120]}"

    def snapshot(self) -> dict:
        """Plain data for the dev probe / her fact (read from another thread: only immutable values)."""
        c = self.ctl
        age = c.mask_age()
        return {"enabled": self._enabled, "failed": self._failed, "disabled": c.disabled,
                "input_transparent": self.style.get(), "believed": c.transparent, "usable": c.usable(),
                "mask_age_s": None if age is None else round(age, 3), "rect": list(self.last_rect),
                "ticks": c.ticks, "flips": c.flips, "heals": c.heals, "accepted": c.accepted, "rejected": c.rejected,
                "last_reject": c.last_reject, "last_reject_raw": c.last_reject_raw,
                "grid": None if c.mask is None else [c.mask.w, c.mask.h], "cells": None if c.mask is None else c.mask.n}


def install(pet) -> "Driver | None":
    """Called once from DesktopPetWindow.__init__ after the view exists. Returns None off Windows / on failure."""
    global CURRENT
    if not _IS_WIN:
        return None
    try:
        CURRENT = Driver(pet)
    except (ImportError, RuntimeError, AttributeError, TypeError, ValueError, OSError):
        CURRENT = None
    return CURRENT


# --------------------------------------------------------------------------- dev probe + her fact


def _num(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def dev_probe(body: dict) -> dict:
    """`/api/debug/act {"action":"hit_test", ...}` (dev copy only). Server thread: reads plain data, never touches Qt.

    x, y   : a point in Qt logical screen px (the `state().window` / monitors space); or nx, ny: a window fraction.
    apply  : true -> the driver uses (x, y) as the cursor for `ttl` s (<= 20) instead of the real mouse, waits for the
             poll to act and reads the REAL window flag back: the evidence that the style flips over / beside her.
    clear  : true -> give the cursor back to the real mouse.
    dump   : true -> the grid as rows of '#' (drawn) and '.'.
    Result detail: inside_window, drawn, near (within the pad ring), input_transparent (real read-back, null = not
    readable), would_pass (the rule's answer from the current state), mask_age_s, plus window / grid / counters."""
    d = CURRENT
    if d is None:
        return {"ok": False, "detail": "click-through is not installed (not Windows, or the window did not start it)"}
    if body.get("clear"):
        d.dev_cursor = None
    c = d.ctl
    x, y, nx, ny = _num(body.get("x")), _num(body.get("y")), _num(body.get("nx")), _num(body.get("ny"))
    out: dict = {"installed": True}
    if x is not None and y is not None:
        frac = window_fraction((x, y), d.last_rect)
        if body.get("apply"):
            ttl = min(max(_num(body.get("ttl")) or 5.0, 0.5), DEV_CURSOR_MAX_S)
            d.dev_cursor = (x, y, time.monotonic() + ttl)
            time.sleep(0.40)   # >= LEAVE_DWELL_S plus a few polls
    elif nx is not None and ny is not None:
        frac = (nx, ny)
    else:
        frac = None
    if frac is not None:
        m = c.mask
        out["inside_window"] = bool(0.0 <= frac[0] <= 1.0 and 0.0 <= frac[1] <= 1.0)
        out["drawn"] = bool(m.drawn(*frac)) if m is not None else None
        out["near"] = bool(m.near(frac[0], frac[1], PAD_IN)) if m is not None else None
        out["would_pass"] = c.want_transparent(frac[0], frac[1], now=time.monotonic(), update=False) if m is not None else False
        out["fraction"] = [round(frac[0], 4), round(frac[1], 4)]
    snap = d.snapshot()
    out["input_transparent"] = snap["input_transparent"]
    out["mask_age_s"] = snap["mask_age_s"]
    ex = d.style.ex_style()
    out["ex_style"] = None if ex is None else hex(ex)
    out["layered"] = None if ex is None else bool(ex & WS_EX_LAYERED)
    out["state"] = snap
    if body.get("dump") and c.mask is not None:
        out["rows"] = c.mask.rows()
    return {"ok": True, "detail": out}


def fact_line() -> str:
    """A fact for her (`core/self_knowledge.facts`): only while the feature is really running with a fresh mask."""
    d = CURRENT
    if d is None:
        return ""
    s = d.snapshot()
    if not s["enabled"] or s["failed"] or s["disabled"] or not s["usable"]:
        return ""
    return ("Pencerenin çizilmediğin boş yerleri fare tıklamasını tutmaz: Eray oralara tıklayınca tık arkandaki "
            "pencereye geçer. Tık yalnız bedenine geldiğinde (dürtme, okşama, tutup sürükleme) sana ulaşır.")
