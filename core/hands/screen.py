"""Hands v2 capture core: the picture the native `computer` tool sees and the mapping its coordinates go through.

Canvas: ONE fixed picture size for the whole run (16:9, long edge <= 1568, <= 1.15 MP, inside the model tier's visual
token budget: 1429x804 for Sonnet 4.6). Every monitor is letterboxed into it (never upscaled), so switching monitors
changes only the mapping, never the declared display size (a new size would rewrite the whole cached prefix).

Mapping: canvas pixel -> desktop pixel through `core/play/frame.py` (`to_desktop` / `to_frame`) on the content area;
desktop pixels may be negative (a monitor left of / above the primary). A point in the black letterbox margin maps to
nothing (None), never to a clamped edge.

Capture: her own windows are painted black only where they are NOT already excluded from capture (an excluded window
is invisible to the grab: the app behind it shows). Settle = two equal fingerprints in a row (cap `SETTLE_CAP_SEC`), not
a fixed sleep; a screen still equal to the one before the action is watched a little longer (`SETTLE_CHANGE_SEC`: the app
may not have repainted yet). No grid on the picture.

Per-step cost (2026-12-15, Eray: speed is a big factor): OCR for the red-line provenance runs in the background and is
noted before her next tool runs (`finish(wait_ocr=False)`); the focused-element read runs beside compose + encode.

Every real read (monitors, grab, window rectangles, cursor) runs in the per-monitor-v2 DPI context of
`tools/hands.BACKEND.dpi()`. The real world sits behind `Env`; tests inject a fake one.
"""
from __future__ import annotations

import base64
import hashlib
import io
import math
import os
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable

from core.jarvis_log import swallowed as _swallowed
from core.play import frame as _frame

ASPECT = (16, 9)
MAX_EDGE = 1568            # px: long edge the model takes without a server-side downscale (standard tier)
MAX_PIXELS = 1_150_000     # px: computer-use guidance for the 4.x tool (about 1.15 MP)
PATCH = 28                 # one visual token = a 28x28 patch (core/turn/eyes.py)
SETTLE_CAP_SEC = 1.0       # engineering: longest wait for the screen to stop changing (a game / video never settles)
SETTLE_GAP_SEC = 0.08      # engineering: between two settle grabs
SETTLE_CHANGE_SEC = 0.3    # engineering: how long an unchanged screen is watched for the action's first repaint
JPEG_QUALITY = 85
MAX_B64 = 3_500_000        # chars: encoded size cap of one picture (same cap as `tools/vision._EYES_MAX_B64`)
ZOOM_MAX_UPSCALE = 2.0     # a small zoom region is enlarged at most this much (more only blurs)
WDA_EXCLUDEFROMCAPTURE = 0x11
UIA_FACT_SEC = 0.5         # engineering: longest wait for the focused-element read of one step


def _tier(model: str) -> tuple[int, int]:
    try:
        from core.turn import eyes

        return eyes.tier_for(model) if model else eyes.STANDARD_TIER
    except Exception:  # noqa: BLE001 — the standard tier is the safe floor
        _swallowed()
        return MAX_EDGE, MAX_EDGE


def canvas_for(model: str, width: int, height: int) -> tuple[int, int]:
    """The canvas of one monitor (2026-12-15, live: a 16:9 canvas shrank a portrait monitor to 0.42 scale and Paint's
    icons to ~10 px): the monitor's own aspect, one uniform scale, the largest size within the long edge, the pixel cap
    and the tier's token budget, never upscaled. 1920x1080 -> 1429x804, 1080x1920 -> 804x1429."""
    w, h = max(1, int(width)), max(1, int(height))
    max_edge, max_tokens = _tier(model)
    k = min(1.0, min(max_edge, MAX_EDGE) / max(w, h), math.sqrt(MAX_PIXELS / (w * h)))
    while k > 0.05:
        cw, ch = max(1, int(w * k)), max(1, int(h * k))
        if -(-cw // PATCH) * -(-ch // PATCH) <= max_tokens:
            return cw, ch
        k *= 0.99
    return max(1, int(w * k)), max(1, int(h * k))


def canvas_size(model: str = "") -> tuple[int, int]:
    """A 16:9 reference canvas (the landscape size; tests and callers without a monitor)."""
    max_edge, max_tokens = _tier(model)
    aw, ah = ASPECT
    k = min(min(max_edge, MAX_EDGE) / aw, math.sqrt(MAX_PIXELS / (aw * ah)))
    while k > 1:
        w, h = int(aw * k), int(ah * k)
        if -(-w // PATCH) * -(-h // PATCH) <= max_tokens:
            return w, h
        k -= 0.25
    return aw, ah


# ------------------------------------------------------------------ displays and the mapping
@dataclass(frozen=True)
class Display:
    """One monitor in desktop pixels (physical, per-monitor DPI). `index` = `tools/vision.get_monitors` numbering (1 = primary)."""
    index: int
    left: int
    top: int
    width: int
    height: int
    primary: bool = False

    @classmethod
    def of(cls, m: dict) -> Display:
        return cls(int(m["index"]), int(m["left"]), int(m["top"]), int(m["width"]), int(m["height"]),
                   bool(m.get("primary")))

    def contains(self, x: float, y: float) -> bool:
        return self.left <= x < self.left + self.width and self.top <= y < self.top + self.height

    def label(self) -> str:
        kind = "ana" if self.primary else ("dikey" if self.height > self.width else "yan")
        return f"MON {self.index} ({kind}, {self.width}x{self.height}, ({self.left},{self.top}))"


@dataclass(frozen=True)
class Mapping:
    """Canvas (picture) pixels <-> desktop pixels of one display, letterboxed (centred, never upscaled)."""
    canvas_w: int
    canvas_h: int
    display: Display

    @property
    def scale(self) -> float:
        d = self.display
        return min(1.0, self.canvas_w / max(1, d.width), self.canvas_h / max(1, d.height))

    @property
    def content(self) -> tuple[int, int]:
        s, d = self.scale, self.display
        return (max(1, min(self.canvas_w, round(d.width * s))), max(1, min(self.canvas_h, round(d.height * s))))

    @property
    def offset(self) -> tuple[int, int]:
        cw, ch = self.content
        return (self.canvas_w - cw) // 2, (self.canvas_h - ch) // 2

    def frame(self) -> _frame.Frame:
        cw, ch = self.content
        d = self.display
        return _frame.Frame(jpeg=b"", width=cw, height=ch, left=d.left, top=d.top, crop_w=d.width, crop_h=d.height,
                            monitor=d.index)

    def to_desktop(self, x: Any, y: Any) -> tuple[int, int] | None:
        """Canvas point -> desktop point; None when it lies outside the monitor's picture (letterbox margin, off canvas)."""
        try:
            fx, fy = float(x) - self.offset[0], float(y) - self.offset[1]
        except (TypeError, ValueError):
            return None
        cw, ch = self.content
        if not (-1.0 <= fx <= cw and -1.0 <= fy <= ch):
            return None
        return _frame.to_desktop(self.frame(), max(0.0, fx), max(0.0, fy))

    def to_canvas(self, dx: float, dy: float) -> tuple[int, int] | None:
        """Desktop point -> canvas point; None when the point is not on this display."""
        if not self.display.contains(dx, dy):
            return None
        fx, fy = _frame.to_frame(self.frame(), dx, dy)
        ox, oy = self.offset
        return (min(self.canvas_w - 1, max(0, int(round(fx + ox)))), min(self.canvas_h - 1, max(0, int(round(fy + oy)))))

    def region_to_desktop(self, x1: Any, y1: Any, x2: Any, y2: Any) -> tuple[int, int, int, int] | None:
        """Canvas rectangle -> desktop rectangle (l, t, r, b), clipped to the monitor's picture; None when empty."""
        try:
            xs = sorted((float(x1), float(x2)))
            ys = sorted((float(y1), float(y2)))
        except (TypeError, ValueError):
            return None
        ox, oy = self.offset
        cw, ch = self.content
        fx0, fx1 = max(0.0, xs[0] - ox), min(float(cw), xs[1] - ox)
        fy0, fy1 = max(0.0, ys[0] - oy), min(float(ch), ys[1] - oy)
        if fx1 - fx0 < 1 or fy1 - fy0 < 1:
            return None
        f, d = self.frame(), self.display
        left, top = d.left + int(fx0 / f.sx), d.top + int(fy0 / f.sy)
        right = min(d.left + d.width, d.left + int(math.ceil(fx1 / f.sx)))
        bottom = min(d.top + d.height, d.top + int(math.ceil(fy1 / f.sy)))
        return left, top, max(right, left + 1), max(bottom, top + 1)


# ------------------------------------------------------------------ the real world (tests replace it)
class Env:
    """Windows. Every method is safe: a failure is a fact (None / "" / an error text), never an exception."""

    def dpi(self):
        try:
            from tools import hands

            return hands.BACKEND.dpi()
        except Exception:  # noqa: BLE001 — no backend (not Windows): no context to enter
            _swallowed()
            import contextlib

            return contextlib.nullcontext()

    def now(self) -> float:
        return time.monotonic()

    def sleep(self, sec: float) -> None:
        time.sleep(max(0.0, float(sec)))

    def monitors(self) -> list[dict]:
        from tools import vision

        with self.dpi():
            return vision.get_monitors()

    def grab(self, display: Display):
        """PIL image of the whole display at desktop resolution, or an error text."""
        from tools import vision

        with self.dpi():
            got = vision._grab_screen("", display.index)
        if isinstance(got, str):
            return got
        shot, span_w, span_h = got[0], int(got[3]), int(got[4])
        if shot.size != (span_w, span_h):
            from PIL import Image

            shot = shot.resize((span_w, span_h), Image.LANCZOS)
        return shot

    def own_windows(self) -> list[tuple[tuple[int, int, int, int], bool]]:
        """[(desktop rect, excluded from capture)] of her own windows."""
        out = []
        try:
            from body import pet_windows

            with self.dpi():
                for hwnd in pet_windows.get_own_hwnds():
                    r = pet_windows.get_window_rect(int(hwnd))
                    if r is None:
                        continue
                    excluded = pet_windows._affinity(int(hwnd)) == WDA_EXCLUDEFROMCAPTURE
                    out.append(((int(r.left), int(r.top), int(r.right), int(r.bottom)), excluded))
        except Exception:  # noqa: BLE001
            _swallowed()
        return out

    def own_window_at(self, x: int, y: int) -> bool:
        """Does a click at this desktop point land on one of her own windows (hit test: a transparent pixel of a layered
        window passes through, as for a real click)?"""
        try:
            import ctypes
            from ctypes import wintypes

            from body import pet_windows

            own = {int(h) for h in pet_windows.get_own_hwnds()}
            if not own:
                return False
            u = ctypes.WinDLL("user32")
            u.WindowFromPoint.argtypes = [wintypes.POINT]
            u.WindowFromPoint.restype = wintypes.HWND
            u.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
            u.GetAncestor.restype = wintypes.HWND
            with self.dpi():
                hwnd = u.WindowFromPoint(wintypes.POINT(int(x), int(y)))
                root = u.GetAncestor(hwnd, 2) if hwnd else None   # GA_ROOT
            return bool(hwnd) and (int(hwnd) in own or int(root or 0) in own)
        except Exception:  # noqa: BLE001 — unknown: the click is not refused on a guess
            _swallowed()
            return False

    def foreground_capture_exclusion(self) -> bool | None:
        """Is the foreground window one of her own capture-excluded windows (WDA_EXCLUDEFROMCAPTURE)?
        True = front is hers and hidden from capture; False = front is not hers (or is hers but capture-visible);
        None = own window list or affinity unreadable (uncertain, screen evidence cannot be trusted)."""
        try:
            import ctypes
            from ctypes import wintypes

            from body import pet_windows

            with self.dpi():
                u = ctypes.WinDLL("user32")
                u.GetForegroundWindow.argtypes = []
                u.GetForegroundWindow.restype = wintypes.HWND
                fg = int(u.GetForegroundWindow() or 0)
                own = {int(h) for h in pet_windows.get_own_hwnds()}
                if not fg or fg not in own:
                    return False
                affinity = pet_windows._affinity(fg)
            if affinity is None:
                return None
            return affinity == WDA_EXCLUDEFROMCAPTURE
        except Exception:  # noqa: BLE001 — unreadable: uncertain, not "safe"
            _swallowed()
            return None

    def windows(self) -> list[Win]:
        """Visible, titled top-level windows that are not hers, z-order (top first); `active` = the foreground one.
        About 0.2 ms (one EnumWindows)."""
        try:
            from body import pet_windows

            with self.dpi():
                got = pet_windows.list_windows(exclude_hwnds=pet_windows.get_own_hwnds())
            return [Win(int(w.hwnd), str(w.title or ""), (int(w.left), int(w.top), int(w.right), int(w.bottom)),
                        bool(w.active)) for w in got]
        except Exception:  # noqa: BLE001
            _swallowed()
            return []

    def his_window_rect(self) -> tuple[int, int, int, int] | None:
        """Rectangle of the front window when it is not hers, else of the topmost window that is not hers (z-order: the
        last one he had in front)."""
        try:
            from body import pet_windows
            from tools import vision

            with self.dpi():
                rect = vision._foreground_rect()
                if rect:
                    return rect
                wins = pet_windows.list_windows(exclude_hwnds=pet_windows.get_own_hwnds())
            if wins:
                w = wins[0]
                return int(w.left), int(w.top), int(w.right), int(w.bottom)
        except Exception:  # noqa: BLE001
            _swallowed()
        return None

    def front_title(self) -> str:
        try:
            from tools.ui_tree import get_context_snapshot

            return str(get_context_snapshot().get("active_window") or "")
        except Exception:  # noqa: BLE001
            _swallowed()
            return ""

    def focus_line(self) -> str:
        """The focused element as "role «name»" (UI Automation, bounded); "" when it cannot be read quickly."""
        return self.focus_start()()

    def focus_start(self) -> Callable[[], str]:
        """Start the focused-element read in the background; the callable waits for it (at most `UIA_FACT_SEC` from the
        start) and returns the line ("" = not read in time)."""
        box: dict = {}
        t0 = time.monotonic()

        def work() -> None:
            try:
                from core.redline import gui

                oge = gui.UiaOkuyucu().odak()
                if oge is not None:
                    box["v"] = f"{oge.rol or 'öğe'} «{(oge.ad or '').strip()[:80]}»"
            except Exception:  # noqa: BLE001
                _swallowed()

        th = threading.Thread(target=work, daemon=True, name="hands-odak")
        th.start()

        def result() -> str:
            th.join(max(0.0, UIA_FACT_SEC - (time.monotonic() - t0)))
            return box.get("v", "")

        return result

    def ocr_start(self, img) -> Callable[[], str | None]:
        """Local OCR of the shot (no model, no network) beside the encoding; the callable returns its text (None = unread)."""
        try:
            from tools import vision

            job = vision._ScreenOcr(img)
            return job.result
        except Exception:  # noqa: BLE001
            _swallowed()
            return lambda: None

    def cursor(self) -> tuple[int, int] | None:
        try:
            from tools import input_hands

            return tuple(input_hands.BACKEND.cursor())
        except Exception:  # noqa: BLE001
            _swallowed()
            return None

    def hand_mark(self) -> Any:
        """A hand-sense reading to compare with later (None = the sense is not up)."""
        try:
            from perception import hand_sense

            return hand_sense.now() if hand_sense.ensure() else None
        except Exception:  # noqa: BLE001
            _swallowed()
            return None

    def hand_untouched(self, mark: Any) -> bool:
        """True only when the hand sense listened since `mark` and saw no deliberate physical input (unknown = False)."""
        if mark is None:
            return False
        try:
            from perception import hand_sense

            h = hand_sense.since(mark)
            return bool(h.available) and not hand_sense.deliberate(h)
        except Exception:  # noqa: BLE001
            _swallowed()
            return False

    def restore_cursor(self, x: int, y: int) -> None:
        try:
            from tools import input_hands

            with input_hands._own():   # her own input span: not read as Eray's hand
                input_hands.BACKEND.move_abs(int(x), int(y))
        except Exception:  # noqa: BLE001
            _swallowed()


@dataclass(frozen=True)
class Win:
    hwnd: int
    title: str
    rect: tuple
    active: bool = False


# ------------------------------------------------------------------ shots
@dataclass
class Shot:
    mapping: Mapping
    native: Any                 # PIL image of the display at desktop resolution, her visible windows masked
    fp: str
    b64: str = ""
    mime: str = "image/jpeg"
    size: tuple = (0, 0)
    ocr: str | None = None
    ocr_job: Callable[[], str | None] | None = None   # OCR still running (`finish(wait_ocr=False)`); None = done
    detail: str = ""            # fine signature for settle (`detail`): a 10 px icon's highlight changes it


def displays(env: Env) -> list[Display]:
    try:
        return [Display.of(m) for m in env.monitors()]
    except Exception:  # noqa: BLE001
        _swallowed()
        return []


def capture_monitor() -> int | None:
    """Optional process bound for desktop automation that may only expose one display."""
    setting = os.getenv("JARVIS_HANDS_CAPTURE_MONITOR")
    if setting is None:
        return None
    try:
        return max(0, int(setting))
    except ValueError:
        return 0


def window_on_monitor(hwnd, monitor: int) -> bool:
    from body import pet_windows

    try:
        hwnd = int(hwnd)
    except (TypeError, ValueError):
        return False
    rect = pet_windows.get_window_rect(hwnd)
    display = next((d for d in displays(Env()) if d.index == monitor), None)
    return bool(rect and display and rect.right > rect.left and rect.bottom > rect.top
                and display.left <= rect.left < rect.right <= display.left + display.width
                and display.top <= rect.top < rect.bottom <= display.top + display.height)


def display_of(rect: tuple, disp: list[Display]) -> Display | None:
    """The display a desktop rectangle overlaps most (None = none)."""
    idx = _frame.monitor_for(rect, [{"index": d.index, "left": d.left, "top": d.top,
                                     "right": d.left + d.width, "bottom": d.top + d.height} for d in disp])
    return next((d for d in disp if d.index == idx), None)


def default_display(env: Env, disp: list[Display], wins: list[Win] | None = None) -> Display | None:
    """Where her pixel work starts. The shared desk: the monitor holding Eray's cursor AND his front window is his (he is
    using it, e.g. a video); then her work is on the monitor of the top-most window that is not on his. Ambiguous (one
    monitor, cursor and front window apart, nothing elsewhere): the monitor of the last front window that is not hers;
    else the primary one."""
    if not disp:
        return None
    if len(disp) > 1:
        wins = env.windows() if wins is None else wins
        cur = env.cursor()
        his = next((d for d in disp if cur is not None and d.contains(*cur)), None)
        front = next((w for w in wins if w.active), None)
        if his is not None and front is not None and display_of(front.rect, disp) == his:
            for w in wins:
                d = display_of(w.rect, disp)
                if d is not None and d != his:
                    return d
        rect = env.his_window_rect()
        if rect:
            idx = _frame.monitor_for(rect, [{"index": d.index, "left": d.left, "top": d.top,
                                             "right": d.left + d.width, "bottom": d.top + d.height} for d in disp])
            hit = next((d for d in disp if d.index == idx), None)
            if hit is not None:
                return hit
    return next((d for d in disp if d.primary), disp[0])


def mask_own(img, display: Display, own: list) -> int:
    """Paint her own windows black where they are visible to the grab (not excluded from capture). Returns how many."""
    from PIL import ImageDraw

    n = 0
    draw = None
    for rect, excluded in own or ():
        if excluded:
            continue
        box = (rect[0] - display.left, rect[1] - display.top, rect[2] - display.left, rect[3] - display.top)
        if box[2] <= 0 or box[3] <= 0 or box[0] >= img.width or box[1] >= img.height:
            continue
        draw = draw or ImageDraw.Draw(img)
        draw.rectangle([max(0, box[0]), max(0, box[1]), min(img.width, box[2]) - 1, min(img.height, box[3]) - 1],
                       fill=(0, 0, 0))
        n += 1
    return n


def fingerprint(img) -> str:
    """Fingerprint of a shot: a 48x27 greyscale thumbnail in 8 levels, hashed and spelled in letters a-p (digits / hex runs
    would be masked by `core/loop_fuse.mask`). Same screen -> same text; a changed control or a typed word -> another."""
    f = max(1, min(img.width // 240, img.height // 135))   # a cheap box pre-shrink of a full display (same thumbnail)
    small = (img.reduce(f) if f > 1 else img).convert("L").resize((48, 27))
    data = bytes(p // 32 for p in small.getdata())
    h = hashlib.sha1(data).hexdigest()[:16]
    letters = "".join(chr(97 + int(c, 16)) for c in h)
    return "-".join(letters[i:i + 4] for i in range(0, 16, 4))


def detail(img) -> str:
    """Exact signature of a quarter-size greyscale copy (about 3 ms): the coarse fingerprint (48x27, 8 levels) cannot see a
    toolbar icon's selected state on a large monitor; settle must, or the picture can predate Paint's highlight."""
    f = max(1, min(4, img.width // 320))
    return hashlib.sha1((img.reduce(f) if f > 1 else img).convert("L").tobytes()).hexdigest()[:20]


def grab(env: Env, mapping: Mapping) -> Shot | str:
    """One grab of the mapped display, her visible windows masked, fingerprinted (no encoding yet)."""
    monitor = capture_monitor()
    if monitor is not None and mapping.display.index != monitor:
        return "EKRAN YAKALAMA HATASI: bu monitör için izin yok."
    excluded = env.foreground_capture_exclusion()
    if excluded is True:
        return ("EKRAN YAKALAMA HATASI: öndeki Lucy penceresi yakalamadan gizli olduğu için arkadaki uygulama "
                "pikselleri hedef görüntüsü sayılamaz; UIA yerel ağaçla devam edilebilir.")
    if excluded is None:
        return ("EKRAN YAKALAMA HATASI: öndeki pencerenin yakalama durumu doğrulanamadığı için ekran kanıtı "
                "reddedildi.")
    img = env.grab(mapping.display)
    if isinstance(img, str):
        return img
    if img is None:
        return "EKRAN YAKALAMA HATASI: görüntü alınamadı"
    img = img.convert("RGB") if getattr(img, "mode", "RGB") != "RGB" else img
    mask_own(img, mapping.display, env.own_windows())
    return Shot(mapping=mapping, native=img, fp=fingerprint(img), detail=detail(img))


def compose(shot: Shot):
    """The canvas picture: the display scaled into its content box, black letterbox around it."""
    from PIL import Image

    m = shot.mapping
    canvas = Image.new("RGB", (m.canvas_w, m.canvas_h), (0, 0, 0))
    content = shot.native if shot.native.size == m.content else shot.native.resize(m.content, Image.LANCZOS)
    canvas.paste(content, m.offset)
    return canvas


def encode(img, quality: int = JPEG_QUALITY) -> str:
    q = int(quality)
    while True:
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=q)
        b64 = base64.b64encode(buf.getvalue()).decode("ascii")
        if len(b64) <= MAX_B64 or q <= 40:
            return b64
        q -= 15


def finish(env: Env, shot: Shot, img=None, wait_ocr: bool = True) -> Shot:
    """OCR the native shot (provenance) beside composing + encoding the picture that is sent. `wait_ocr=False`: the OCR
    keeps running; `shot.ocr_job` returns its text later (the caller notes it before the next tool runs)."""
    read = env.ocr_start(shot.native if img is None else img)
    pic = compose(shot) if img is None else img
    shot.b64, shot.size = encode(pic), pic.size
    if not wait_ocr:
        shot.ocr_job = read
        return shot
    try:
        shot.ocr = read()
    except Exception:  # noqa: BLE001 — unread = opaque (fail closed)
        _swallowed()
        shot.ocr = None
    return shot


def settle(env: Env, mapping: Mapping, cap: float = SETTLE_CAP_SEC, gap: float = SETTLE_GAP_SEC,
           before: str | None = None, change: float = SETTLE_CHANGE_SEC) -> Shot | str:
    """Grab until two grabs in a row have the same fingerprint (the screen stopped changing), at most `cap` seconds.
    `before` = the `detail` signature from before the action: a pair still equal to it returns only after `change`
    seconds (the app may not have repainted yet); any other equal pair returns at once. Pairs compare `detail` (a
    highlight fading in on a small icon is still changing), not the coarse fingerprint."""
    prev = grab(env, mapping)
    if isinstance(prev, str):
        return prev
    t0 = env.now()
    while env.now() - t0 < cap:
        env.sleep(gap)
        cur = grab(env, mapping)
        if isinstance(cur, str):
            return prev
        if cur.detail == prev.detail and (before is None or cur.detail != before or env.now() - t0 >= change):
            return cur
        prev = cur
    return prev


def zoom(env: Env, mapping: Mapping, region: Any) -> Shot | str:
    """A canvas region at native resolution (enlarged at most `ZOOM_MAX_UPSCALE`), fitted into the canvas size."""
    from PIL import Image

    try:
        x1, y1, x2, y2 = (float(v) for v in region)
    except (TypeError, ValueError):
        return "region [x1, y1, x2, y2] olarak okunamadı"
    rect = mapping.region_to_desktop(x1, y1, x2, y2)
    if rect is None:
        return "bölge monitörün görüntüsünün dışında ya da boş"
    shot = grab(env, mapping)
    if isinstance(shot, str):
        return shot
    d = mapping.display
    crop = shot.native.crop((rect[0] - d.left, rect[1] - d.top, rect[2] - d.left, rect[3] - d.top))
    k = min(ZOOM_MAX_UPSCALE, mapping.canvas_w / crop.width, mapping.canvas_h / crop.height)
    size = (max(1, int(crop.width * k)), max(1, int(crop.height * k)))
    pic = crop if size == crop.size else crop.resize(size, Image.LANCZOS)
    out = Shot(mapping=mapping, native=crop, fp=shot.fp)
    return finish(env, out, img=pic)
