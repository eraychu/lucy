"""Game-agnostic Temporal Variance HUD Detector & Single Composite Canvas (0 MB VRAM).

Discovers static UI/HUD strips automatically without any hardcoded game coordinates by
accumulating motion-diverse grayscale frames and intersecting persistent edges with low
pixel-wise temporal variance. Detects step-changes inside discovered HUD clusters (e.g.
counter increments `0 -> 1 -> 2` or new icons/bars) and packs:
  - Top main panel (768x432) with coordinate ruler & crosshair
  - Bottom-left 1:1 full-resolution crosshair center crop (224x150)
  - Bottom-right 2-3x zoomed HUD / step-change strip (544x150)
into ONE single JPEG so cloud token/call count stays flat and VRAM delta is 0 MB.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
import time

import cv2
import numpy as np


@dataclass(frozen=True)
class HudSnapshot:
    ready: bool
    primary_bbox_norm: tuple[float, float, float, float] | None
    step_changed: bool
    step_bbox_norm: tuple[float, float, float, float] | None
    step_mag: float
    clusters: tuple[tuple[float, float, float, float], ...]


class TemporalHudDetector:
    """Pre-allocated motion-gated temporal variance HUD detector (~1.9 MB fixed RAM)."""

    def __init__(
        self,
        *,
        ring_size: int = 24,
        width: int = 320,
        height: int = 180,
        recompute_every: int = 4,
    ) -> None:
        self.ring_size = max(6, int(ring_size))
        self.width = max(120, int(width))
        self.height = max(72, int(height))
        self.recompute_every = max(1, int(recompute_every))

        # Fixed pre-allocated buffers (~1.4 MB ring + ~0.2 MB accumulators)
        self._frames = np.empty((self.ring_size, self.height, self.width), dtype=np.uint8)
        self._scratch_gray = np.empty((self.height, self.width), dtype=np.uint8)
        self._hud_mask = np.zeros((self.height, self.width), dtype=bool)
        self._ref_gray: np.ndarray | None = None
        self._last_motion_gray: np.ndarray | None = None

        self._head = 0
        self._count = 0
        self._motion_since_recompute = 0
        self._clusters: tuple[tuple[float, float, float, float], ...] = ()
        self._primary_bbox: tuple[float, float, float, float] | None = None
        self._latched_step_bbox: tuple[float, float, float, float] | None = None
        self._latched_step_mag: float = 0.0
        self._latched_step_ts: float = 0.0
        self._kernel = np.ones((7, 7), np.uint8)
        self._last_snap = HudSnapshot(False, None, False, None, 0.0, ())

    def memory_bytes(self) -> int:
        return int(self._frames.nbytes + self._scratch_gray.nbytes + self._hud_mask.nbytes)

    def reset(self) -> None:
        self._head = 0
        self._count = 0
        self._motion_since_recompute = 0
        self._ref_gray = None
        self._last_motion_gray = None
        self._hud_mask.fill(False)
        self._clusters = ()
        self._primary_bbox = None
        self._latched_step_bbox = None
        self._latched_step_mag = 0.0
        self._latched_step_ts = 0.0
        self._last_snap = HudSnapshot(False, None, False, None, 0.0, ())

    def reset_reference(self, bgr: np.ndarray | None = None) -> None:
        if bgr is None or bgr.size == 0:
            self._ref_gray = None
        else:
            self._ref_gray = self._to_gray(bgr).copy()
        self._latched_step_bbox = None
        self._latched_step_mag = 0.0
        self._latched_step_ts = 0.0

    def _to_gray(self, bgr: np.ndarray) -> np.ndarray:
        if bgr.ndim == 2:
            if bgr.shape[1] == self.width and bgr.shape[0] == self.height:
                np.copyto(self._scratch_gray, bgr)
            else:
                cv2.resize(bgr, (self.width, self.height), dst=self._scratch_gray, interpolation=cv2.INTER_AREA)
            return self._scratch_gray
        small = cv2.resize(bgr, (self.width, self.height), interpolation=cv2.INTER_AREA) if (
            bgr.shape[1] != self.width or bgr.shape[0] != self.height
        ) else bgr
        cv2.cvtColor(small, cv2.COLOR_BGR2GRAY, dst=self._scratch_gray)
        return self._scratch_gray

    def _recompute_mask(self) -> None:
        valid = self._frames[:self._count].astype(np.float32)
        t_std = valid.std(axis=0)
        mean_u8 = valid.mean(axis=0).astype(np.uint8)
        edges = cv2.Canny(mean_u8, 45, 130) > 0
        # Require truly low temporal variance across motion frames so uniform sky/tree edges never leak in
        static_edges = (edges & (t_std < 9.0)).astype(np.uint8)
        dilated = cv2.dilate(static_edges, self._kernel, iterations=2)

        # Exclude tiny center reticle region so center crosshair is not treated as outer HUD strip
        cx, cy = self.width // 2, self.height // 2
        rx = max(6, int(self.width * 0.045))
        ry = max(5, int(self.height * 0.055))
        dilated[max(0, cy - ry):min(self.height, cy + ry), max(0, cx - rx):min(self.width, cx + rx)] = 0

        num, labels, stats, _ = cv2.connectedComponentsWithStats(dilated)
        found: list[tuple[int, tuple[float, float, float, float], int]] = []
        for k in range(1, num):
            x, y, w, h, area = (int(stats[k, i]) for i in range(5))
            if area < 60:
                continue
            # Reject huge world regions that aren't compact UI/HUD strips
            if (w * h) > int(self.width * self.height * 0.30) or h > int(self.height * 0.35):
                continue
            bbox = (
                max(0.0, x / self.width),
                max(0.0, y / self.height),
                min(1.0, (x + w) / self.width),
                min(1.0, (y + h) / self.height),
            )
            found.append((area, bbox, k))
        found.sort(key=lambda item: item[0], reverse=True)

        if not found:
            return
        self._hud_mask.fill(False)
        for _area, _bbox, lbl in found[:6]:
            self._hud_mask |= labels == lbl
        self._clusters = tuple(item[1] for item in found[:6])
        self._primary_bbox = self._clusters[0]

    def update(self, bgr: np.ndarray, ts: float | None = None) -> HudSnapshot:
        if bgr is None or bgr.size == 0:
            return self._last_snap
        now_ts = float(ts if ts is not None else time.monotonic())
        gray = self._to_gray(bgr)

        if self._ref_gray is None:
            self._ref_gray = gray.copy()

        # Sample ONLY motion-diverse frames so stationary 3D scenes never get labeled as static HUD
        is_diverse = False
        if self._last_motion_gray is None:
            is_diverse = True
        else:
            diff_last = float((cv2.absdiff(gray, self._last_motion_gray) > 14).mean())
            is_diverse = diff_last > 0.05

        if is_diverse:
            np.copyto(self._frames[self._head], gray)
            self._head = (self._head + 1) % self.ring_size
            if self._count < self.ring_size:
                self._count += 1
            self._last_motion_gray = gray.copy()
            self._motion_since_recompute += 1
            if self._count >= 6 and (self._primary_bbox is None or self._motion_since_recompute >= self.recompute_every):
                self._recompute_mask()
                self._motion_since_recompute = 0

        # Detect step-changes inside the discovered low-variance HUD mask
        step_changed = False
        step_bbox = self._latched_step_bbox if (now_ts - self._latched_step_ts <= 3.0) else None
        step_mag = self._latched_step_mag if step_bbox is not None else 0.0

        if self._primary_bbox is not None and self._hud_mask.any() and self._ref_gray is not None:
            # Restrict step-change detection to the primary tight HUD strip so stray world edges
            # never inflate the zoomed crop into the 3D scene.
            px1, py1, px2, py2 = self._primary_bbox
            if (py2 - py1) > 0.35 or (px2 - px1) > 0.65:
                # Re-select tightest cluster with HUD aspect/height if primary drifted
                tight = [c for c in self._clusters if (c[3] - c[1]) <= 0.32 and (c[2] - c[0]) <= 0.65]
                if tight:
                    px1, py1, px2, py2 = tight[0]
                    self._primary_bbox = tight[0]
            diff = cv2.absdiff(gray, self._ref_gray)
            chg = (diff > 22) & self._hud_mask
            n_chg = int(chg.sum())
            mask_area = max(1, int(self._hud_mask.sum()))
            frac = n_chg / mask_area
            if n_chg >= 6 and frac >= 0.008:
                ys, xs = np.where(chg)
                pad_x, pad_y = 14, 10
                x1 = max(px1, (int(xs.min()) - pad_x) / self.width)
                y1 = max(py1, (int(ys.min()) - pad_y) / self.height)
                x2 = min(px2, (int(xs.max()) + pad_x) / self.width)
                y2 = min(py2, (int(ys.max()) + pad_y) / self.height)
                if (x2 - x1) >= 0.04 and (y2 - y1) >= 0.03:
                    step_changed = True
                    step_bbox = (x1, y1, x2, y2)
                    step_mag = float(frac)
                    self._latched_step_bbox = step_bbox
                    self._latched_step_mag = step_mag
                    self._latched_step_ts = now_ts

        self._last_snap = HudSnapshot(
            ready=self._primary_bbox is not None,
            primary_bbox_norm=self._primary_bbox,
            step_changed=step_changed,
            step_bbox_norm=step_bbox,
            step_mag=step_mag,
            clusters=self._clusters,
        )
        return self._last_snap

    def best_hud_bbox_norm(self) -> tuple[float, float, float, float] | None:
        if self._latched_step_bbox is not None:
            return self._latched_step_bbox
        return self._primary_bbox


def _draw_ruler_and_crosshair(canvas: np.ndarray) -> None:
    nh, nw = canvas.shape[:2]
    overlay = canvas.copy()
    guide_col = (180, 255, 180)
    x_ticks = (0.2, 0.35, 0.5, 0.65, 0.8)
    y_ticks = (0.25, 0.5, 0.75)
    for tx in x_ticks:
        px = max(0, min(nw - 1, int(round(tx * nw))))
        cv2.line(overlay, (px, 0), (px, nh - 1), guide_col, 1)
    for ty in y_ticks:
        py = max(0, min(nh - 1, int(round(ty * nh))))
        cv2.line(overlay, (0, py), (nw - 1, py), guide_col, 1)
    cv2.addWeighted(overlay, 0.35, canvas, 0.65, 0, canvas)

    font = cv2.FONT_HERSHEY_SIMPLEX
    for tx in x_ticks:
        lbl = f"{tx:g}"
        (tw, th), _ = cv2.getTextSize(lbl, font, 0.36, 1)
        px = max(2, min(nw - tw - 4, int(round(tx * nw)) - tw // 2))
        cv2.rectangle(canvas, (px - 2, 2), (px + tw + 2, th + 6), (12, 18, 12), -1)
        cv2.putText(canvas, lbl, (px, th + 3), font, 0.36, guide_col, 1, cv2.LINE_AA)
    for ty in y_ticks:
        lbl = f"{ty:g}"
        (tw, th), _ = cv2.getTextSize(lbl, font, 0.36, 1)
        py = max(th + 4, min(nh - 4, int(round(ty * nh)) + th // 2))
        cv2.rectangle(canvas, (2, py - th - 2), (tw + 6, py + 3), (12, 18, 12), -1)
        cv2.putText(canvas, lbl, (4, py), font, 0.36, guide_col, 1, cv2.LINE_AA)

    cx, cy = nw // 2, nh // 2
    cv2.line(canvas, (cx - 12, cy), (cx + 12, cy), (0, 255, 120), 1)
    cv2.line(canvas, (cx, cy - 12), (cx, cy + 12), (0, 255, 120), 1)


def _crop_fit(bgr: np.ndarray, bbox_norm: tuple[float, float, float, float], dst_w: int, dst_h: int) -> np.ndarray:
    h, w = bgr.shape[:2]
    x1 = max(0, min(w - 2, int(round(bbox_norm[0] * w))))
    y1 = max(0, min(h - 2, int(round(bbox_norm[1] * h))))
    x2 = max(x1 + 2, min(w, int(round(bbox_norm[2] * w))))
    y2 = max(y1 + 2, min(h, int(round(bbox_norm[3] * h))))
    crop = bgr[y1:y2, x1:x2]
    ch, cw = crop.shape[:2]
    scale = min(dst_w / max(1, cw), dst_h / max(1, ch))
    nw = max(1, min(dst_w, int(round(cw * scale))))
    nh = max(1, min(dst_h, int(round(ch * scale))))
    interp = cv2.INTER_NEAREST if scale >= 1.5 else cv2.INTER_CUBIC
    resized = cv2.resize(crop, (nw, nh), interpolation=interp)
    out = np.full((dst_h, dst_w, 3), (18, 20, 24), dtype=np.uint8)
    ox = (dst_w - nw) // 2
    oy = (dst_h - nh) // 2
    out[oy:oy + nh, ox:ox + nw] = resized
    return out


def render_composite_canvas(
    bgr: np.ndarray,
    *,
    hud_bbox_norm: tuple[float, float, float, float] | None = None,
    step_bbox_norm: tuple[float, float, float, float] | None = None,
    main_w: int = 640,
    main_h: int = 360,
    strip_h: int = 110,
    quality: int = 80,
    crosshair: bool = True,
) -> tuple[bytes, int, int]:
    """Compose main view + 1:1 center crosshair crop + 2-3x zoomed HUD strip into ONE JPEG.

    Returns `(jpeg_bytes, main_w, main_h)` so the caller reports coordinates strictly relative to
    the top main panel.
    """
    h, w = bgr.shape[:2]
    bar_h = 18
    canvas = np.full((main_h + bar_h + strip_h, main_w, 3), (18, 20, 24), dtype=np.uint8)

    # 1. Top main panel
    main = cv2.resize(bgr, (main_w, main_h), interpolation=cv2.INTER_AREA) if (w != main_w or h != main_h) else bgr.copy()
    if crosshair:
        _draw_ruler_and_crosshair(main)
    canvas[:main_h, :] = main

    # 2. Divider label bar
    cv2.rectangle(canvas, (0, main_h), (main_w, main_h + bar_h), (28, 34, 42), -1)
    cv2.putText(
        canvas,
        "SOL: NISANGAH 1:1 | SAG: HUD YAKINLASTIRMA (koordinatlar YUKARIDAKI ana kareye gore)",
        (8, main_h + 13),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.38,
        (210, 235, 220),
        1,
        cv2.LINE_AA,
    )

    # 3. Bottom-left: 1:1 crisp center crosshair crop (never obscures center pixel)
    left_w = max(120, min(224, int(round(main_w * 0.30))))
    cx, cy = w // 2, h // 2
    cw = min(w, left_w)
    ch = min(h, strip_h)
    lx1 = max(0, min(w - cw, cx - cw // 2))
    ly1 = max(0, min(h - ch, cy - ch // 2))
    center_crop = bgr[ly1:ly1 + ch, lx1:lx1 + cw]
    c_panel = np.full((strip_h, left_w, 3), (18, 20, 24), dtype=np.uint8)
    ox, oy = (left_w - cw) // 2, (strip_h - ch) // 2
    c_panel[oy:oy + ch, ox:ox + cw] = center_crop
    # Subtle edge ticks pointing to center without covering the exact target pixel
    cv2.line(c_panel, (left_w // 2, 0), (left_w // 2, 10), (0, 255, 120), 1)
    cv2.line(c_panel, (left_w // 2, strip_h - 10), (left_w // 2, strip_h - 1), (0, 255, 120), 1)
    cv2.line(c_panel, (0, strip_h // 2), (10, strip_h // 2), (0, 255, 120), 1)
    cv2.line(c_panel, (left_w - 10, strip_h // 2), (left_w - 1, strip_h // 2), (0, 255, 120), 1)
    canvas[main_h + bar_h:, :left_w] = c_panel

    # Vertical separator
    cv2.line(canvas, (left_w, main_h + bar_h), (left_w, main_h + bar_h + strip_h - 1), (70, 82, 95), 2)

    # 4. Bottom-right: 2-3x zoomed HUD / step-change strip (discovered dynamically)
    right_w = main_w - left_w
    zoom_box = step_bbox_norm or hud_bbox_norm
    if zoom_box is not None and math.isfinite(zoom_box[0]):
        r_panel = _crop_fit(bgr, zoom_box, right_w, strip_h)
        if step_bbox_norm is not None:
            cv2.rectangle(r_panel, (1, 1), (right_w - 2, strip_h - 2), (0, 210, 255), 2)
    else:
        r_panel = np.full((strip_h, right_w, 3), (24, 26, 30), dtype=np.uint8)
        cv2.putText(
            r_panel,
            "HUD bolgesi kalibre ediliyor...",
            (18, strip_h // 2),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.48,
            (160, 175, 190),
            1,
            cv2.LINE_AA,
        )
    canvas[main_h + bar_h:, left_w:] = r_panel

    ok, buf = cv2.imencode(".jpg", canvas, [int(cv2.IMWRITE_JPEG_QUALITY), max(20, min(95, int(quality)))])
    if not ok:
        raise RuntimeError("Composite JPEG encode failed")
    return buf.tobytes(), main_w, main_h
