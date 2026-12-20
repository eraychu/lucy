"""Loop 0 CPU SIMD visual tracking, optical-flow motion sensing, and PID aiming (<5 ms/frame).

Zero game-specific heuristics (ADR-073):
- `TemplateTracker`: tracks any visual target patch (seeded by Loop 1 or Loop 2) at 30-60 Hz using
  local-window normalized cross-correlation (`cv2.matchTemplate`) + exponential velocity prediction.
- `MotionSensor`: computes cheap 160x90 grayscale frame diff, dense optical-flow magnitude
  (`cv2.calcOpticalFlowFarneback`), and red-edge delta (pure visual facts, never hardcoded game rules).
- `PidAim`: smooth clamped PD controller mapping normalized crosshair/cursor error to relative mouse delta.
"""
from __future__ import annotations

from dataclasses import dataclass
import time
import cv2
import numpy as np

_WORK_W, _WORK_H = 320, 180
_FLOW_W, _FLOW_H = 128, 72


@dataclass(frozen=True)
class TrackResult:
    bbox_norm: tuple[float, float, float, float]
    confidence: float
    velocity_norm: tuple[float, float]
    lost: bool


class TemplateTracker:
    """Fast local-window normalized cross-correlation tracker with velocity prediction (~1-2 ms/frame)."""

    def __init__(self, *, min_conf: float = 0.52, search_pad: float = 2.2) -> None:
        self.min_conf = float(min_conf)
        self.search_pad = float(search_pad)
        self._tmpl: np.ndarray | None = None
        self._bbox: tuple[float, float, float, float] | None = None
        self._vel: tuple[float, float] = (0.0, 0.0)
        self._last_ts: float = 0.0
        self.epoch: int = 0
        self.losses = 0
        self.recoveries = 0
        self._was_lost = False

    def clear(self) -> None:
        self._tmpl = None
        self._bbox = None
        self._vel = (0.0, 0.0)
        self._was_lost = False

    def seed(self, bgr: np.ndarray, bbox_norm: tuple[float, float, float, float], *, epoch: int, ts: float | None = None) -> bool:
        """Seed or re-anchor the tracker on `bbox_norm` (x1, y1, x2, y2 in [0, 1])."""
        if bgr is None or bgr.size == 0:
            return False
        small = cv2.resize(bgr, (_WORK_W, _WORK_H), interpolation=cv2.INTER_AREA)
        x1, y1, x2, y2 = (max(0.0, min(1.0, float(v))) for v in bbox_norm)
        px1, py1 = int(round(x1 * _WORK_W)), int(round(y1 * _WORK_H))
        px2, py2 = int(round(x2 * _WORK_W)), int(round(y2 * _WORK_H))
        # Ensure template has sensible size (at least 10x10, at most 60% of frame)
        if px2 - px1 < 10:
            cx = (px1 + px2) // 2
            px1, px2 = max(0, cx - 8), min(_WORK_W, cx + 8)
        if py2 - py1 < 10:
            cy = (py1 + py2) // 2
            py1, py2 = max(0, cy - 8), min(_WORK_H, cy + 8)
        if px2 - px1 > int(_WORK_W * 0.6) or py2 - py1 > int(_WORK_H * 0.6):
            cx, cy = (px1 + px2) // 2, (py1 + py2) // 2
            hw, hh = min((px2 - px1) // 2, int(_WORK_W * 0.25)), min((py2 - py1) // 2, int(_WORK_H * 0.25))
            px1, px2 = max(0, cx - hw), min(_WORK_W, cx + hw)
            py1, py2 = max(0, cy - hh), min(_WORK_H, cy + hh)
        patch = small[py1:py2, px1:px2]
        if patch.shape[0] < 6 or patch.shape[1] < 6 or float(patch.std()) < 2.0:
            return False
        self._tmpl = np.ascontiguousarray(patch)
        self._bbox = (px1 / _WORK_W, py1 / _WORK_H, px2 / _WORK_W, py2 / _WORK_H)
        self._vel = (0.0, 0.0)
        self._last_ts = float(ts if ts is not None else time.monotonic())
        self.epoch = int(epoch)
        self._was_lost = False
        return True

    def update(self, bgr: np.ndarray, *, epoch: int, ts: float | None = None) -> TrackResult | None:
        if self._tmpl is None or self._bbox is None or epoch != self.epoch:
            return None
        now = float(ts if ts is not None else time.monotonic())
        dt = max(1e-3, min(0.5, now - self._last_ts))
        self._last_ts = now

        small = cv2.resize(bgr, (_WORK_W, _WORK_H), interpolation=cv2.INTER_AREA)
        th, tw = self._tmpl.shape[:2]
        x1, y1, x2, y2 = self._bbox
        cx = 0.5 * (x1 + x2) + self._vel[0] * dt
        cy = 0.5 * (y1 + y2) + self._vel[1] * dt
        pcx, pcy = int(round(cx * _WORK_W)), int(round(cy * _WORK_H))

        rad_x = max(tw, int(tw * self.search_pad))
        rad_y = max(th, int(th * self.search_pad))
        sx1, sy1 = max(0, pcx - rad_x), max(0, pcy - rad_y)
        sx2, sy2 = min(_WORK_W, pcx + rad_x), min(_WORK_H, pcy + rad_y)
        roi = small[sy1:sy2, sx1:sx2]
        if roi.shape[0] < th or roi.shape[1] < tw:
            roi = small
            sx1, sy1 = 0, 0

        res = cv2.matchTemplate(roi, self._tmpl, cv2.TM_CCOEFF_NORMED)
        _, max_val, _, max_loc = cv2.minMaxLoc(res)
        conf = float(max_val)
        if not np.isfinite(conf) or conf < self.min_conf:
            self.losses += 1
            self._was_lost = True
            return TrackResult(bbox_norm=self._bbox, confidence=0.0 if not np.isfinite(conf) else conf, velocity_norm=self._vel, lost=True)

        nx1 = (sx1 + max_loc[0]) / _WORK_W
        ny1 = (sy1 + max_loc[1]) / _WORK_H
        nx2 = (sx1 + max_loc[0] + tw) / _WORK_W
        ny2 = (sy1 + max_loc[1] + th) / _WORK_H
        ncx, ncy = 0.5 * (nx1 + nx2), 0.5 * (ny1 + ny2)
        ocx, ocy = 0.5 * (x1 + x2), 0.5 * (y1 + y2)
        vx = (ncx - ocx) / dt
        vy = (ncy - ocy) / dt
        self._vel = (0.55 * vx + 0.45 * self._vel[0], 0.55 * vy + 0.45 * self._vel[1])
        self._bbox = (nx1, ny1, nx2, ny2)
        if self._was_lost:
            self.recoveries += 1
            self._was_lost = False
        return TrackResult(bbox_norm=self._bbox, confidence=conf, velocity_norm=self._vel, lost=False)


@dataclass(frozen=True)
class MotionReading:
    diff_frac: float       # fraction of pixels changed significantly [0..1]
    flow_mag: float        # mean optical-flow magnitude in flow pixels/frame
    red_edge_frac: float   # redness excess around frame borders [0..1] (pure visual fact)
    sudden_change: bool    # large global frame jump


class MotionSensor:
    """Cheap optical-flow + frame-diff + border-color sensor (~1.5 ms/frame on CPU)."""

    def __init__(self, *, sudden_diff_thresh: float = 0.28) -> None:
        self.sudden_diff_thresh = float(sudden_diff_thresh)
        self._prev_gray: np.ndarray | None = None
        self._prev_red: float = 0.0

    def reset(self) -> None:
        self._prev_gray = None
        self._prev_red = 0.0

    def update(self, bgr: np.ndarray) -> MotionReading:
        small = cv2.resize(bgr, (_FLOW_W, _FLOW_H), interpolation=cv2.INTER_AREA)
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)

        # Border redness excess: R - max(G, B) along top/bottom/left/right 8px border
        b = small[:, :, 0].astype(np.int16)
        g = small[:, :, 1].astype(np.int16)
        r = small[:, :, 2].astype(np.int16)
        red_ex = np.clip(r - np.maximum(g, b), 0, 255)
        border = np.concatenate([
            red_ex[:8, :].ravel(), red_ex[-8:, :].ravel(),
            red_ex[:, :8].ravel(), red_ex[:, -8:].ravel(),
        ])
        red_edge = float((border > 45).mean())

        if self._prev_gray is None:
            self._prev_gray = gray
            self._prev_red = red_edge
            return MotionReading(diff_frac=0.0, flow_mag=0.0, red_edge_frac=red_edge, sudden_change=False)

        diff = cv2.absdiff(gray, self._prev_gray)
        diff_frac = float((diff > 20).mean())

        flow = cv2.calcOpticalFlowFarneback(
            self._prev_gray, gray, None,
            pyr_scale=0.5, levels=2, winsize=9, iterations=2, poly_n=5, poly_sigma=1.1, flags=0,
        )
        mag = np.hypot(flow[..., 0], flow[..., 1])
        flow_mag = float(mag.mean())

        sudden = diff_frac >= self.sudden_diff_thresh or (red_edge - self._prev_red) >= 0.18
        self._prev_gray = gray
        self._prev_red = 0.7 * self._prev_red + 0.3 * red_edge
        return MotionReading(diff_frac=diff_frac, flow_mag=flow_mag, red_edge_frac=red_edge, sudden_change=sudden)


class PidAim:
    """Clamped PD controller converting normalized target offset into smooth relative mouse delta."""

    def __init__(self, *, kp_x: float = 140.0, kp_y: float = 110.0, kd: float = 12.0, deadzone: float = 0.025, max_step: float = 38.0) -> None:
        self.kp_x = float(kp_x)
        self.kp_y = float(kp_y)
        self.kd = float(kd)
        self.deadzone = float(deadzone)
        self.max_step = float(max_step)
        self._prev_err: tuple[float, float] | None = None

    def reset(self) -> None:
        self._prev_err = None

    def step(self, target_xy: tuple[float, float], ref_xy: tuple[float, float] = (0.5, 0.5)) -> tuple[float, float]:
        ex = float(target_xy[0] - ref_xy[0])
        ey = float(target_xy[1] - ref_xy[1])
        if abs(ex) < self.deadzone:
            ex = 0.0
        if abs(ey) < self.deadzone:
            ey = 0.0
        if self._prev_err is None:
            dex, dey = 0.0, 0.0
        else:
            dex = ex - self._prev_err[0]
            dey = ey - self._prev_err[1]
        self._prev_err = (ex, ey)
        dx = max(-self.max_step, min(self.max_step, self.kp_x * ex + self.kd * dex))
        dy = max(-self.max_step, min(self.max_step, self.kp_y * ey + self.kd * dey))
        return dx, dy
