"""Zero-VRAM CPU visual closed-loop rendering & diff/flow metrics (<5 ms/frame).

Produces:
- `CURSOR` frame (`>= 1280 px` wide): 20x20 coordinate grid (`0.10` major lines + edge labels, `0.05` minor lines)
  plus a live cursor ring from Win32 `GetCursorPos`.
- `CAMERA_3D` frame (`960x540`): clean edge rulers (`0.1..0.9`) + center crosshair (no bottom strip; 100% pure coords).
- Visual closed-loop panel (`Action-Echo` + `1:1 Native Crop`): previous frame with a bold red dot/cross at the last
  action target, paired with an uncompressed 256x256 native crop around the active point.
- Cheap CPU pixel diff (`global_pct`, `center_pct`) and 160x90 Farneback optical flow magnitude for stuck detection.
"""
from __future__ import annotations

import base64
import cv2
import numpy as np

from core.spine.state import ControlMode

_FLOW_W, _FLOW_H = 160, 90
_FLOW_MASK = np.ones((_FLOW_H, _FLOW_W), dtype=bool)
_FLOW_MASK[int(_FLOW_H * 0.78):, :] = False                # Exclude bottom 22% HUD/hotbar
_FLOW_MASK[int(_FLOW_H * 0.55):, int(_FLOW_W * 0.65):] = False  # Exclude bottom-right hand/item corner


def encode_jpeg(bgr: np.ndarray, *, quality: int = 80) -> bytes:
    ok, buf = cv2.imencode(".jpg", bgr, [int(cv2.IMWRITE_JPEG_QUALITY), int(quality)])
    return bytes(buf) if ok else b""


def encode_b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def compute_frame_diff(prev_bgr: np.ndarray | None, curr_bgr: np.ndarray) -> tuple[float, float]:
    """Return `(global_pct, center_pct)` in `[0.0, 100.0]` using cheap 160x90 grayscale diff."""
    if prev_bgr is None or prev_bgr.size == 0 or curr_bgr is None or curr_bgr.size == 0:
        return 0.0, 0.0
    a = cv2.cvtColor(cv2.resize(prev_bgr, (_FLOW_W, _FLOW_H), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
    b = cv2.cvtColor(cv2.resize(curr_bgr, (_FLOW_W, _FLOW_H), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
    diff = cv2.absdiff(a, b) > 18
    global_pct = float(diff.mean() * 100.0)
    y1, y2 = int(_FLOW_H * 0.35), int(_FLOW_H * 0.65)
    x1, x2 = int(_FLOW_W * 0.35), int(_FLOW_W * 0.65)
    center_pct = float(diff[y1:y2, x1:x2].mean() * 100.0)
    return round(global_pct, 2), round(center_pct, 2)


def compute_flow_mag(prev_bgr: np.ndarray | None, curr_bgr: np.ndarray) -> float:
    """Mean 160x90 Farneback optical-flow magnitude (excluding HUD/hand) for walking stuck checks."""
    if prev_bgr is None or prev_bgr.size == 0 or curr_bgr is None or curr_bgr.size == 0:
        return 0.0
    a = cv2.cvtColor(cv2.resize(prev_bgr, (_FLOW_W, _FLOW_H), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
    b = cv2.cvtColor(cv2.resize(curr_bgr, (_FLOW_W, _FLOW_H), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
    flow = cv2.calcOpticalFlowFarneback(
        a, b, None, pyr_scale=0.5, levels=2, winsize=7, iterations=1, poly_n=5, poly_sigma=1.1, flags=0
    )
    mag = np.hypot(flow[..., 0], flow[..., 1])
    return float(mag[_FLOW_MASK].mean())


def render_cursor_frame(
    bgr: np.ndarray,
    cursor_norm: tuple[float, float] | None = None,
    *,
    min_width: int = 1280,
    max_width: int = 1600,
    quality: int = 82,
) -> tuple[bytes, int, int]:
    """Render `CURSOR` frame (`>= 1280 px` wide) with 20x20 grid (`0.10` major + `0.05` minor) & live cursor ring."""
    h, w = bgr.shape[:2]
    if w < min_width:
        scale = min_width / max(1, w)
        nw, nh = int(round(w * scale)), max(1, int(round(h * scale)))
        canvas = cv2.resize(bgr, (nw, nh), interpolation=cv2.INTER_CUBIC)
    elif w > max_width:
        scale = max_width / max(1, w)
        nw, nh = int(round(w * scale)), max(1, int(round(h * scale)))
        canvas = cv2.resize(bgr, (nw, nh), interpolation=cv2.INTER_AREA)
    else:
        nw, nh = w, h
        canvas = bgr.copy()

    overlay = canvas.copy()
    minor_col = (190, 210, 190)
    major_col = (120, 255, 255)
    for i in range(1, 20):
        t = i * 0.05
        is_major = (i % 2 == 0)
        col = major_col if is_major else minor_col
        px = max(0, min(nw - 1, int(round(t * nw))))
        py = max(0, min(nh - 1, int(round(t * nh))))
        cv2.line(overlay, (px, 0), (px, nh - 1), col, 1)
        cv2.line(overlay, (0, py), (nw - 1, py), col, 1)
    cv2.addWeighted(overlay, 0.28, canvas, 0.72, 0, canvas)

    # Edge labels on 0.10 major lines
    for i in range(1, 10):
        t = i * 0.10
        lbl = f".{i}"
        px = max(4, min(nw - 24, int(round(t * nw)) - 8))
        py = max(14, min(nh - 6, int(round(t * nh)) + 4))
        cv2.rectangle(canvas, (px - 2, 1), (px + 22, 17), (15, 15, 20), -1)
        cv2.putText(canvas, lbl, (px, 13), cv2.FONT_HERSHEY_SIMPLEX, 0.42, major_col, 1, cv2.LINE_AA)
        cv2.rectangle(canvas, (1, py - 12), (24, py + 3), (15, 15, 20), -1)
        cv2.putText(canvas, lbl, (3, py), cv2.FONT_HERSHEY_SIMPLEX, 0.42, major_col, 1, cv2.LINE_AA)

    if cursor_norm is not None:
        cx = max(0, min(nw - 1, int(round(float(cursor_norm[0]) * nw))))
        cy = max(0, min(nh - 1, int(round(float(cursor_norm[1]) * nh))))
        cv2.circle(canvas, (cx, cy), 14, (0, 255, 255), 2, cv2.LINE_AA)
        cv2.circle(canvas, (cx, cy), 3, (0, 0, 255), -1, cv2.LINE_AA)

    return encode_jpeg(canvas, quality=quality), nw, nh


def render_camera_3d_frame(
    bgr: np.ndarray,
    *,
    width: int = 960,
    height: int = 540,
    quality: int = 78,
) -> tuple[bytes, int, int]:
    """Render clean `960x540` `CAMERA_3D` frame with edge rulers (`0.1..0.9`) and center crosshair."""
    canvas = cv2.resize(bgr, (width, height), interpolation=cv2.INTER_AREA)
    col = (140, 255, 180)
    for i in range(1, 10):
        t = i * 0.10
        lbl = f".{i}"
        px = int(round(t * width))
        py = int(round(t * height))
        cv2.line(canvas, (px, 0), (px, 10), col, 1)
        cv2.line(canvas, (px, height - 10), (px, height - 1), col, 1)
        cv2.rectangle(canvas, (px - 10, 11), (px + 12, 24), (15, 15, 20), -1)
        cv2.putText(canvas, lbl, (px - 8, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.38, col, 1, cv2.LINE_AA)
        cv2.line(canvas, (0, py), (10, py), col, 1)
        cv2.line(canvas, (width - 10, py), (width - 1, py), col, 1)
        cv2.rectangle(canvas, (11, py - 7), (32, py + 6), (15, 15, 20), -1)
        cv2.putText(canvas, lbl, (13, py + 4), cv2.FONT_HERSHEY_SIMPLEX, 0.38, col, 1, cv2.LINE_AA)

    cx, cy = width // 2, height // 2
    cv2.line(canvas, (cx - 12, cy), (cx + 12, cy), (0, 255, 255), 1, cv2.LINE_AA)
    cv2.line(canvas, (cx, cy - 12), (cx, cy + 12), (0, 255, 255), 1, cv2.LINE_AA)
    cv2.circle(canvas, (cx, cy), 4, (0, 255, 255), 1, cv2.LINE_AA)
    return encode_jpeg(canvas, quality=quality), width, height


def extract_native_crop(
    bgr: np.ndarray,
    center_norm: tuple[float, float],
    *,
    size: int = 256,
) -> np.ndarray:
    """Extract an uncompressed `size x size` 1:1 native pixel crop around `center_norm`."""
    h, w = bgr.shape[:2]
    cx = max(0, min(w - 1, int(round(float(center_norm[0]) * w))))
    cy = max(0, min(h - 1, int(round(float(center_norm[1]) * h))))
    half = size // 2
    x1, y1 = cx - half, cy - half
    x2, y2 = x1 + size, y1 + size
    out = np.zeros((size, size, 3), dtype=np.uint8)
    sx1, sy1 = max(0, x1), max(0, y1)
    sx2, sy2 = min(w, x2), min(h, y2)
    if sx2 > sx1 and sy2 > sy1:
        dx1, dy1 = sx1 - x1, sy1 - y1
        out[dy1:dy1 + (sy2 - sy1), dx1:dx1 + (sx2 - sx1)] = bgr[sy1:sy2, sx1:sx2]
    mid = size // 2
    cv2.line(out, (mid - 10, mid), (mid + 10, mid), (0, 255, 255), 1, cv2.LINE_AA)
    cv2.line(out, (mid, mid - 10), (mid, mid + 10), (0, 255, 255), 1, cv2.LINE_AA)
    return out


def render_closed_loop_aux(
    prev_bgr: np.ndarray | None,
    curr_bgr: np.ndarray,
    *,
    mode: ControlMode,
    last_xy: tuple[float, float] | None = None,
    cursor_norm: tuple[float, float] | None = None,
    quality: int = 84,
) -> bytes:
    """Render auxiliary closed-loop image: `[Prev Action-Echo (red +)] | [1:1 256x256 Native Crop]`."""
    crop_pt = (0.5, 0.5)
    if mode == ControlMode.CURSOR:
        if cursor_norm is not None:
            crop_pt = cursor_norm
        elif last_xy is not None:
            crop_pt = last_xy
    crop = extract_native_crop(curr_bgr, crop_pt, size=256)
    cv2.rectangle(crop, (0, 0), (145, 20), (15, 15, 20), -1)
    cv2.putText(crop, "1:1 ZOOM", (6, 15), cv2.FONT_HERSHEY_SIMPLEX, 0.48, (0, 255, 255), 1, cv2.LINE_AA)

    if prev_bgr is None or prev_bgr.size == 0:
        return encode_jpeg(crop, quality=quality)

    pw, ph = 455, 256
    prev_panel = cv2.resize(prev_bgr, (pw, ph), interpolation=cv2.INTER_AREA)
    if last_xy is not None:
        rx = max(0, min(pw - 1, int(round(float(last_xy[0]) * pw))))
        ry = max(0, min(ph - 1, int(round(float(last_xy[1]) * ph))))
        cv2.circle(prev_panel, (rx, ry), 11, (0, 0, 255), 2, cv2.LINE_AA)
        cv2.line(prev_panel, (rx - 14, ry), (rx + 14, ry), (0, 0, 255), 2, cv2.LINE_AA)
        cv2.line(prev_panel, (rx, ry - 14), (rx, ry + 14), (0, 0, 255), 2, cv2.LINE_AA)
        cv2.circle(prev_panel, (rx, ry), 3, (255, 255, 255), -1, cv2.LINE_AA)
    cv2.rectangle(prev_panel, (0, 0), (190, 20), (15, 15, 20), -1)
    cv2.putText(prev_panel, "PREV + LAST ACTION", (6, 15), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (120, 120, 255), 1, cv2.LINE_AA)

    sep = np.full((256, 4, 3), (40, 40, 45), dtype=np.uint8)
    combined = np.hstack([prev_panel, sep, crop])
    return encode_jpeg(combined, quality=quality)
