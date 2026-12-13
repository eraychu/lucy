"""Where the stage's two desktop windows go (pure functions, no Qt: tested without a display).

All rectangles are (x, y, w, h) in the same logical pixels Qt reports. `pet` is her window, `avail` the work area of the
monitor she is on (a window never leaves that monitor)."""
from __future__ import annotations

Rect = tuple[int, int, int, int]

PANEL_W = 440          # engineering: a comfortable reading column; shrinks to the free room beside her
PANEL_H = 600
PANEL_GAP = 12
PANEL_MIN_W = 240
SUB_W = 640
SUB_H = 100
SUB_GAP = 4


def place_panel(pet: Rect, avail: Rect, want_w: int = PANEL_W, want_h: int = PANEL_H, gap: int = PANEL_GAP,
                min_w: int = PANEL_MIN_W) -> tuple[Rect, str, bool]:
    """The surface goes on the side of her with more free screen, on the same monitor, and does not cover her.
    Returns (rect, side, covers): `covers` is True only when neither side has `min_w` of room (a very narrow work area)."""
    px, py, pw, ph = pet
    ax, ay, aw, ah = avail
    left_free = px - ax - gap
    right_free = (ax + aw) - (px + pw) - gap
    side = "right" if right_free >= left_free else "left"
    free = right_free if side == "right" else left_free
    covers = free < min_w
    w = int(min(want_w, free)) if not covers else int(min(min_w, aw))
    h = int(max(120, min(want_h, ah)))
    x = px + pw + gap if side == "right" else px - gap - w
    x = max(ax, min(x, ax + aw - w))
    y = py + ph - h                      # her feet and the card's bottom edge share a line
    y = max(ay, min(y, ay + ah - h))
    return (x, y, w, h), side, covers


def place_subtitle(pet: Rect, avail: Rect, want_w: int = SUB_W, want_h: int = SUB_H, gap: int = SUB_GAP) -> Rect:
    """The subtitle line sits centered just above her window (below it when there is no room above, else at its top)."""
    px, py, pw, ph = pet
    ax, ay, aw, ah = avail
    w = int(min(want_w, aw))
    h = int(want_h)
    x = max(ax, min(px + pw // 2 - w // 2, ax + aw - w))
    y = py - h - gap
    if y < ay:
        y = py + ph + gap
        if y + h > ay + ah:
            y = max(ay, py)
    return (x, y, w, h)
