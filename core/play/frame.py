"""Frame capture for the play session (design s.2 "Look"): window crop of one monitor grab, scale, JPEG, and the
frame-to-desktop mapping so the hand adapter can turn the coordinates she read off the picture into desktop pixels.

Pure apart from the injectable `grab` / `rect_of` / `monitors_of`; defaults use `tools.vision` (GDI then mss) and Win32.
Coordinates: desktop pixels may be negative (a monitor left of / above the primary, e.g. origin (-1080, -545)).
A black frame (windowed capture of an exclusive-fullscreen game) is a fact, never a picture.
"""
from __future__ import annotations

import io
from dataclasses import dataclass, field
from typing import Callable

FACT_BLACK = "Kare siyah: bu pencere yakalanamıyor; resim gönderilmedi."
FACT_NO_RECT = "Pencerenin konumu okunamadı; kare alınmadı."
FACT_OFF_SCREEN = "Pencere hiçbir monitörde görünmüyor; kare alınmadı."
FACT_EMPTY = "Pencere alanı boş (genişlik ya da yükseklik yok); kare alınmadı."
MAX_NATIVE_EDGE = 1568   # a `bak` crop is kept at native size up to this long edge (the API downscales above it anyway)


@dataclass(frozen=True)
class Frame:
    """A frame she sees. `left`/`top`: desktop position of the picture's top-left; `crop_w`/`crop_h`: the desktop
    pixels it covers; `width`/`height`: the sent picture size. `image` (PIL) is kept for native-resolution crops."""
    jpeg: bytes
    width: int
    height: int
    left: int
    top: int
    crop_w: int
    crop_h: int
    monitor: int = 0
    image: object = field(default=None, repr=False, compare=False)

    @property
    def sx(self) -> float:
        return self.width / self.crop_w

    @property
    def sy(self) -> float:
        return self.height / self.crop_h


# ------------------------------------------------------------------ defaults (real world; replaced in tests)
def _default_grab(monitor: int = 0):
    from tools import vision

    return vision._grab_screen("", monitor)


def _default_rect_of(hwnd: int):
    import ctypes
    from ctypes import wintypes

    r = wintypes.RECT()
    ok = ctypes.windll.dwmapi.DwmGetWindowAttribute(wintypes.HWND(hwnd), 9, ctypes.byref(r), ctypes.sizeof(r)) == 0
    if not ok and not ctypes.windll.user32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(r)):
        return None
    return (int(r.left), int(r.top), int(r.right), int(r.bottom))


def _default_monitors_of():
    from tools import vision

    return vision.get_monitors()


def _cfg(key: str, fallback: int) -> int:
    try:
        from core import config

        return int(config.get(key))
    except Exception:  # noqa: BLE001 (engineering default when config is unavailable)
        return fallback


# ------------------------------------------------------------------ pure helpers
def monitor_for(rect: tuple, monitors: list) -> int:
    """Index (m['index']) of the monitor the rectangle overlaps most; 0 when it overlaps none."""
    best, best_area = 0, 0
    for m in monitors:
        w = min(rect[2], m["right"]) - max(rect[0], m["left"])
        h = min(rect[3], m["bottom"]) - max(rect[1], m["top"])
        if w > 0 and h > 0 and w * h > best_area:
            best, best_area = m["index"], w * h
    return best


def clip_to_monitor(rect: tuple, mon: dict) -> tuple:
    """The part of a desktop rectangle that lies on the monitor (desktop coordinates)."""
    return (max(rect[0], mon["left"]), max(rect[1], mon["top"]), min(rect[2], mon["right"]), min(rect[3], mon["bottom"]))


def fit_size(w: int, h: int, long_edge: int) -> tuple[int, int]:
    """Scale (w, h) so the long edge is `long_edge`; never scales up."""
    m = max(w, h)
    if m <= long_edge:
        return w, h
    k = long_edge / m
    return max(1, round(w * k)), max(1, round(h * k))


def is_black_image(img, black_max: int | None = None) -> bool:
    """True when the brightest pixel of a small sample is at or under the sensor threshold (hands.screen_black_max)."""
    if black_max is None:
        black_max = _cfg("hands.screen_black_max", 8)
    small = img.convert("L").resize((32, 32))
    return max(small.getdata()) <= black_max


def encode(img, long_edge: int | None = None, quality: int | None = None) -> tuple[bytes, int, int]:
    """Scale to `long_edge` (never up) and encode JPEG. Returns (bytes, width, height) of the sent picture."""
    from PIL import Image

    le = long_edge if long_edge is not None else _cfg("play.frame_long_edge", 1568)
    q = quality if quality is not None else _cfg("play.jpeg_quality", 80)
    w, h = fit_size(img.width, img.height, le)
    out = img.convert("RGB")
    if (w, h) != (img.width, img.height):
        out = out.resize((w, h), Image.LANCZOS)
    buf = io.BytesIO()
    out.save(buf, format="JPEG", quality=max(1, min(95, int(q))))
    return buf.getvalue(), w, h


def to_desktop(frame: Frame, x: float, y: float) -> tuple[int, int]:
    """Frame (picture) pixel -> desktop pixel, clamped inside the window area she saw."""
    dx = frame.left + float(x) / frame.sx
    dy = frame.top + float(y) / frame.sy
    dx = min(max(dx, frame.left), frame.left + frame.crop_w - 1)
    dy = min(max(dy, frame.top), frame.top + frame.crop_h - 1)
    return int(round(dx)), int(round(dy))


def to_frame(frame: Frame, dx: float, dy: float) -> tuple[float, float]:
    """Desktop pixel -> frame pixel (inverse of `to_desktop`, unclamped)."""
    return (float(dx) - frame.left) * frame.sx, (float(dy) - frame.top) * frame.sy


# ------------------------------------------------------------------ capture / crop
def capture(hwnd: int, *, grab: Callable | None = None, rect_of: Callable | None = None,
            monitors_of: Callable | None = None, long_edge: int | None = None,
            quality: int | None = None) -> Frame | str:
    """Look at a window: prefer per-window WGC when using real defaults, else grab its monitor, crop, scale, JPEG.
    Returns a `Frame`, or a Turkish FACT string (black frame, no rectangle, off screen, grab error)."""
    rect = (rect_of or _default_rect_of)(hwnd)
    if not rect:
        return FACT_NO_RECT
    monitors = (monitors_of or _default_monitors_of)()
    idx = monitor_for(rect, monitors)
    if not idx:
        return FACT_OFF_SCREEN
    mon = next(m for m in monitors if m["index"] == idx)
    l, t, r, b = clip_to_monitor(rect, mon)
    if r - l <= 0 or b - t <= 0:
        return FACT_EMPTY
    if grab is None and rect_of is None and monitors_of is None:
        try:
            from PIL import Image
            from core.spine.capture import grab_window_once, is_black_frame

            pkt = grab_window_once(hwnd, timeout=0.35)
            if pkt is not None and not is_black_frame(pkt.bgr):
                rgb = pkt.bgr[:, :, ::-1]
                native = Image.fromarray(rgb)
                pl, pt, pr, pb = pkt.rect
                jpeg, w, h = encode(native, long_edge, quality)
                return Frame(jpeg=jpeg, width=w, height=h, left=pl, top=pt,
                             crop_w=max(1, pr - pl), crop_h=max(1, pb - pt), monitor=idx, image=native)
        except (ImportError, OSError, RuntimeError, ValueError, TypeError):
            from core.jarvis_log import swallowed as _swallowed

            _swallowed()
    got = (grab or _default_grab)(idx)
    if isinstance(got, str):
        return got
    shot, ox, oy = got[0], int(got[1]), int(got[2])
    span_w, span_h = (int(got[3]), int(got[4])) if len(got) > 4 else (shot.width, shot.height)
    if (shot.width, shot.height) != (span_w, span_h):
        from PIL import Image

        shot = shot.resize((span_w, span_h), Image.LANCZOS)
    native = shot.crop((l - ox, t - oy, r - ox, b - oy))
    if is_black_image(native):
        return FACT_BLACK
    jpeg, w, h = encode(native, long_edge, quality)
    return Frame(jpeg=jpeg, width=w, height=h, left=l, top=t, crop_w=r - l, crop_h=b - t, monitor=idx, image=native)


def crop(frame: Frame, box: tuple | list, *, quality: int | None = None) -> Frame | str:
    """Her `bak(bolge=[x,y,w,h])`: a region of the frame she saw (frame pixels) at native resolution. The result maps back
    to the desktop like any frame. Returns a fact string when the region is empty or lies outside the frame."""
    if frame.image is None:
        return FACT_NO_RECT
    try:
        bx, by, bw, bh = (float(v) for v in box)
    except (TypeError, ValueError):
        return "Bölge [x, y, genişlik, yükseklik] olarak okunamadı; kare alınmadı."
    x0, y0 = max(0.0, bx), max(0.0, by)
    x1, y1 = min(float(frame.width), bx + bw), min(float(frame.height), by + bh)
    if x1 - x0 < 1 or y1 - y0 < 1:
        return "Bölge karenin dışında ya da boş; kare alınmadı."
    # frame pixel -> native pixel (native is the window crop at desktop resolution)
    nx0, ny0 = int(round(x0 / frame.sx)), int(round(y0 / frame.sy))
    nx1, ny1 = int(round(x1 / frame.sx)), int(round(y1 / frame.sy))
    nx1, ny1 = max(nx1, nx0 + 1), max(ny1, ny0 + 1)
    native = frame.image.crop((nx0, ny0, nx1, ny1))
    jpeg, w, h = encode(native, MAX_NATIVE_EDGE, quality)
    return Frame(jpeg=jpeg, width=w, height=h, left=frame.left + nx0, top=frame.top + ny0,
                 crop_w=nx1 - nx0, crop_h=ny1 - ny0, monitor=frame.monitor, image=native)
