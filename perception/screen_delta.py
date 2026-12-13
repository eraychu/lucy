"""What the screen did around one input call: a small, general sense (ADR-073: it states a fact, never a verdict).

The input hands take a small greyscale frame before the input (P0), a second one a moment later (P1: was the screen
already moving?), and one after the input has settled (A). `fact_line` turns the three into Turkish facts for Lucy; she
decides what they mean ("başarılı" / "başarısız" are never written here) and there is no retry logic.

- `snap` goes through `_snap` (a module attribute): tests replace it, so no test grabs the real screen. The real one
  reuses the capture helper behind `see_screen` (`tools.vision._grab_screen`), no new capture library.
- A frame whose brightest pixel is at most `hands.screen_black_max` is "not capturable" (exclusive-fullscreen games are
  captured black): `delta` returns None for it, never "unchanged".
- With a click position a second, finer reading covers a box around that point (a hover highlight is far below the
  whole-screen threshold).

- With a `rect` (the target window's desktop rectangle) the thumbnails cover that window only: a 1-cell move in a small
  game window is far above the threshold there and far below it on the whole monitor, and whatever else moves on the
  monitor stays out of the reading. No rect (the target is unknown) = the whole monitor, as before.
- `changed_boxes` says WHERE two thumbnails differ (boxes in the frame's own pixels): a fact, never a meaning.

Every number (gap, settle, thumbnail size, thresholds) is a sensing / engineering number in `core/config.py`.
"""
from __future__ import annotations

from dataclasses import dataclass

from core import config
from core.jarvis_log import swallowed as _swallowed

BLACK_LINE = "Ekran görüntüsü alınamadı (siyah); etkisini göremedim."


@dataclass(frozen=True)
class Frame:
    whole: bytes                 # greyscale thumbnail of the monitor
    box: bytes | None = None     # greyscale thumbnail of a box around the click point (None: no point / outside the monitor)
    monitor: int = 0             # the monitor it came from; later frames of the same call use the same one
    scoped: bool = False         # True: the thumbnail covers the target window only (a `rect` was given and usable)


def _monitor_of(vision, region) -> int:
    """Index of the monitor that holds the desktop point, 0 when none does or the list cannot be read (then the grab's own
    default applies)."""
    try:
        x, y = int(region[0]), int(region[1])
        for m in vision.get_monitors():
            if m["left"] <= x < m["left"] + m["width"] and m["top"] <= y < m["top"] + m["height"]:
                return int(m.get("index", 0))
    except Exception:  # noqa: BLE001
        _swallowed()
    return 0


def _clip_rect(rect, ox: int, oy: int, width: int, height: int):
    """The window rectangle (desktop px) as a crop box inside the grabbed monitor image, or None when it leaves less than
    `_MIN_RECT` pixels either way (minimised / off screen / sliver: then the whole monitor is read)."""
    try:
        l, t, r, b = (int(v) for v in rect)
    except (TypeError, ValueError):
        return None
    l, t, r, b = max(0, l - int(ox)), max(0, t - int(oy)), min(width, r - int(ox)), min(height, b - int(oy))
    return (l, t, r, b) if r - l >= _MIN_RECT and b - t >= _MIN_RECT else None


_MIN_RECT = 16   # engineering: a window narrower than this is not a reading surface


def _real_snap(region, monitor: int = 0, rect=None):
    """Grab the foreground window's monitor (`monitor` > 0: that one) as small greyscale thumbnails. None on failure.
    `rect` = (left, top, right, bottom) desktop pixels of the target window: the thumbnails then cover that window only (its
    monitor is the one the rectangle's centre is on); an unusable rectangle falls back to the whole monitor."""
    from PIL import Image

    from tools import vision

    if not monitor:
        if region is not None:
            monitor = _monitor_of(vision, region)   # a positioned click is judged on ITS monitor, not the front window's
        elif rect is not None:
            monitor = _monitor_of(vision, ((int(rect[0]) + int(rect[2])) // 2, (int(rect[1]) + int(rect[3])) // 2))
    got = vision._grab_screen("", monitor)
    if isinstance(got, str):
        return None
    shot, ox, oy, _w, _h, mons = got
    width, height = shot.size
    scope = shot
    if rect is not None:
        crop_box = _clip_rect(rect, ox, oy, width, height)
        if crop_box is not None:
            scope = shot.crop(crop_box)
    sw, sh = scope.size
    tw = max(2, int(config.get("hands.screen_thumb_w")))
    th = max(2, round(tw * sh / max(1, sw)))
    whole = scope.convert("L").resize((tw, th), Image.Resampling.BOX).tobytes()
    box = None
    if region is not None:
        px, py = int(region[0]) - int(ox), int(region[1]) - int(oy)
        if 0 <= px < width and 0 <= py < height:
            half = max(1, int(config.get("hands.screen_box_px")) // 2)
            side = max(2, int(config.get("hands.screen_box_thumb")))
            crop = shot.crop((max(0, px - half), max(0, py - half), min(width, px + half), min(height, py + half)))
            box = crop.convert("L").resize((side, side), Image.Resampling.BOX).tobytes()
    return Frame(whole, box, int(mons[0].get("index", 0)) if mons else 0, scoped=scope is not shot)


_snap = _real_snap


def snap(region=None, monitor: int = 0, rect=None):
    """One frame (see `Frame`) or None when the screen could not be captured. `region` = (x, y) desktop pixel of a click;
    `rect` = the target window's desktop rectangle (None: the whole monitor). Never raises."""
    try:
        return _snap(region, monitor) if rect is None else _snap(region, monitor, rect)
    except Exception:  # noqa: BLE001
        _swallowed()
        return None


def is_black(thumb) -> bool:
    return not thumb or max(thumb) <= int(config.get("hands.screen_black_max"))


def delta(a, b) -> float | None:
    """Fraction (0..1) of pixels that differ between two thumbnails; None when either is black / empty or the sizes differ
    (not capturable is not the same as unchanged)."""
    if not a or not b or len(a) != len(b) or is_black(a) or is_black(b):
        return None
    thr = int(config.get("hands.screen_pixel_diff"))
    return sum(1 for p, q in zip(a, b) if abs(p - q) > thr) / len(a)


def _pct(frac: float) -> str:
    v = frac * 100
    return f"%{round(v)}" if v >= 1 else "%" + f"{v:.1f}".replace(".", ",")


pct = _pct   # the same percent wording for other readers of a delta (the play session)

CELL = 4   # engineering: thumbnail pixels per side of one cell when changes are grouped into regions


def changed_boxes(a, b, width: int, frame_wh: tuple, max_boxes: int = 4) -> list[list[int]]:
    """WHERE two same-size greyscale thumbnails (`width` px wide) differ, as at most `max_boxes` boxes [x, y, w, h] in the
    pixels of the frame the thumbnails were made from (`frame_wh` = (frame width, frame height)). Pixels that moved more
    than `hands.screen_pixel_diff` are grouped in `CELL`-sized cells; cells that touch (also diagonally) form one region;
    regions beyond the limit are merged into one box that covers them (nothing that changed is left out). Largest first.
    [] when nothing changed, a thumbnail is black / empty, the sizes differ or the width does not fit. A fact about where
    pixels differ, no meaning (ADR-073)."""
    if not a or not b or len(a) != len(b) or is_black(a) or is_black(b) or width < 2 or len(a) % width:
        return []
    height = len(a) // width
    thr = int(config.get("hands.screen_pixel_diff"))
    hot: set = set()
    for i, (p, q) in enumerate(zip(a, b)):
        if abs(p - q) > thr:
            hot.add(((i % width) // CELL, (i // width) // CELL))
    if not hot:
        return []
    regions: list[list[int]] = []   # [min cx, min cy, max cx, max cy, cells]
    seen: set = set()
    for start in sorted(hot):
        if start in seen:
            continue
        seen.add(start)
        stack, reg = [start], [start[0], start[1], start[0], start[1], 0]
        while stack:
            cx, cy = stack.pop()
            reg[0], reg[1], reg[2], reg[3], reg[4] = min(reg[0], cx), min(reg[1], cy), max(reg[2], cx), max(reg[3], cy), reg[4] + 1
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    nb = (cx + dx, cy + dy)
                    if nb in hot and nb not in seen:
                        seen.add(nb)
                        stack.append(nb)
        regions.append(reg)
    regions.sort(key=lambda r: -r[4])
    limit = max(1, int(max_boxes))
    if len(regions) > limit:
        rest = regions[limit - 1:]
        regions = regions[:limit - 1] + [[min(r[0] for r in rest), min(r[1] for r in rest),
                                          max(r[2] for r in rest), max(r[3] for r in rest), sum(r[4] for r in rest)]]
    fw, fh = int(frame_wh[0]), int(frame_wh[1])
    sx, sy = fw / width, fh / height
    out = []
    for x0, y0, x1, y1, _n in regions:
        bx, by = round(x0 * CELL * sx), round(y0 * CELL * sy)
        ex, ey = round(min(width, (x1 + 1) * CELL) * sx), round(min(height, (y1 + 1) * CELL) * sy)
        out.append([bx, by, ex - bx, ey - by])
    return out


def _reading(p0, p1, a):
    """(pre, post): how much moved between P0 and P1, and between the last frame before the input and A. None = unreadable."""
    pre = delta(p0, p1) if p1 else None
    return pre, delta(p1 if pre is not None else p0, a)


def fact_line(p0, p1, a) -> str:
    """The Turkish fact line for the three frames ("" when there is nothing to say: capture failed, sizes differ). Frames
    that cover the target window only (`Frame.scoped`) say "pencere" where the whole-monitor ones say "ekran"."""
    if p0 is None or a is None:
        return ""
    pre, post = _reading(p0.whole, p1.whole if p1 else None, a.whole)
    if post is None:
        return BLACK_LINE if is_black(p0.whole) or is_black(a.whole) else ""
    still = float(config.get("hands.screen_still_frac"))
    scoped = bool(getattr(p0, "scoped", False))
    if pre is not None and pre >= still:
        parts = [("Pencere" if scoped else "Ekran") + f" zaten hareketliydi ({_pct(pre)}); girdiden sonraki fark ({_pct(post)}) tek başına kanıt değil."]
    elif post >= still:
        parts = [f"Girdiden sonra {'pencerede' if scoped else 'ekranda'} değişen alan: {_pct(post)}"
                 + (f" (öncesinde {'pencere' if scoped else 'ekran'} durgundu)." if pre is not None else ".")]
    else:
        parts = [f"Girdiden sonra {'pencere' if scoped else 'ekran'} değişmedi."]
    if p0.box and a.box:
        rpre, rpost = _reading(p0.box, p1.box if p1 else None, a.box)
        rstill = float(config.get("hands.screen_box_still_frac"))
        if rpost is None:
            pass
        elif rpre is not None and rpre >= rstill:
            parts.append(f"Tıklanan bölge zaten hareketliydi ({_pct(rpre)}); girdiden sonraki fark ({_pct(rpost)}) tek başına "
                         "kanıt değil.")
        elif rpost >= rstill:
            parts.append(f"Tıklanan bölge değişti ({_pct(rpost)}).")
        else:
            parts.append("Tıklanan bölge değişmedi.")
    return " ".join(parts)
