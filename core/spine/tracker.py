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
import json
import math
from pathlib import Path
import re
import time
import cv2
import numpy as np

from core.jarvis_log import swallowed as _swallowed

_WORK_W, _WORK_H = 320, 180
_FLOW_W, _FLOW_H = 160, 90
_FLOW_MASK = np.ones((_FLOW_H, _FLOW_W), dtype=bool)
_FLOW_MASK[int(_FLOW_H * 0.78):, :] = False  # Exclude bottom 22% HUD/hotbar strip
_FLOW_MASK[int(_FLOW_H * 0.55):, int(_FLOW_W * 0.65):] = False  # Exclude bottom-right hand/item corner
_FY, _FX = np.mgrid[0:_FLOW_H, 0:_FLOW_W].astype(np.float32)
_RDX = _FX - (_FLOW_W * 0.5)
_RDY = _FY - (_FLOW_H * 0.5)
_RNORM = np.maximum(1e-3, np.hypot(_RDX, _RDY))
_RADIAL_UX = _RDX / _RNORM
_RADIAL_UY = _RDY / _RNORM
_RADIAL_MASK = _FLOW_MASK & (_RNORM >= 8.0)


@dataclass(frozen=True)
class TrackResult:
    bbox_norm: tuple[float, float, float, float]
    confidence: float
    velocity_norm: tuple[float, float]
    lost: bool


class ApproachGuard:
    """Track the post-turn patch during translation. Never steer the camera."""

    def __init__(self, bgr: np.ndarray):
        self.prev = self._gray(bgr)
        self._mask = np.zeros_like(self.prev)
        self._mask[54:126, 120:200] = 255
        self._mask[82:99, 152:169] = 0  # fixed reticle
        self.points = self._detect(self.prev)
        self.origin = self.points
        self._cum_dx = 0.0
        self._cum_dy = 0.0
        self._miss_streak = 0

    @staticmethod
    def _gray(bgr: np.ndarray) -> np.ndarray:
        return cv2.cvtColor(cv2.resize(bgr, (_WORK_W, _WORK_H)), cv2.COLOR_BGR2GRAY)

    def _detect(self, gray: np.ndarray) -> np.ndarray | None:
        return cv2.goodFeaturesToTrack(gray, 32, 0.03, 5, mask=self._mask)

    def retained(self, bgr: np.ndarray) -> bool:
        if self.points is None or len(self.points) < 4:
            return False
        gray = self._gray(bgr)
        opts = dict(winSize=(13, 13), maxLevel=2)
        dst, ok, err = cv2.calcOpticalFlowPyrLK(self.prev, gray, self.points, None, **opts)
        if dst is None:
            keep = np.zeros((len(self.points),), dtype=bool)
        else:
            back, valid, _ = cv2.calcOpticalFlowPyrLK(gray, self.prev, dst, None, **opts)
            if back is None or ok is None or valid is None or err is None:
                keep = np.zeros((len(self.points),), dtype=bool)
            else:
                keep = ((ok & valid).astype(bool) & (err < 28)
                        & (np.linalg.norm(back - self.points, axis=2) < 1.5)).ravel()
        kept = int(keep.sum())
        if kept < 4 or kept < len(keep) * 0.35:
            self._miss_streak += 1
            if kept < 2 or self._miss_streak >= 2:
                return False
            self.prev = gray
            return True
        step = dst[keep] - self.points[keep]
        dx, dy = np.median(step, axis=0)[0]
        self._cum_dx += float(dx)
        self._cum_dy += float(dy)
        self._miss_streak = 0
        self.prev = gray
        self.points = dst[keep]
        self.origin = self.points.copy()
        if abs(self._cum_dx) >= 28.0 or abs(self._cum_dy) >= 28.0:
            return False
        if len(self.points) < 10:
            fresh = self._detect(gray)
            if fresh is not None and len(fresh) >= 4:
                self.points = fresh
                self.origin = fresh.copy()
        return True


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
    radial_flow: float = 0.0   # outward radial optical flow (+ when walking freely, ~0 when blocked)
    luma_jump: float = 0.0     # sudden global brightness shift (damage/flash/transition)
    global_flash: bool = False # True on sudden brightness jump or red-edge spike


class MotionSensor:
    """Cheap 160x90 optical-flow + radial-flow + luma-flash sensor (<2 ms/frame on CPU)."""

    def __init__(self, *, sudden_diff_thresh: float = 0.28, flash_luma_thresh: float = 28.0) -> None:
        self.sudden_diff_thresh = float(sudden_diff_thresh)
        self.flash_luma_thresh = float(flash_luma_thresh)
        self._scratch_bgr = np.empty((_FLOW_H, _FLOW_W, 3), dtype=np.uint8)
        self._prev_gray: np.ndarray | None = None
        self._prev_red: float = 0.0
        self._prev_luma: float = 0.0

    def reset(self) -> None:
        self._prev_gray = None
        self._prev_red = 0.0
        self._prev_luma = 0.0

    def update(self, bgr: np.ndarray, *, extra_exclude_mask: np.ndarray | None = None) -> MotionReading:
        if bgr.shape[1] == _FLOW_W and bgr.shape[0] == _FLOW_H:
            np.copyto(self._scratch_bgr, bgr)
        else:
            cv2.resize(bgr, (_FLOW_W, _FLOW_H), dst=self._scratch_bgr, interpolation=cv2.INTER_AREA)
        small = self._scratch_bgr
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        mean_luma = float(gray[_FLOW_MASK].mean())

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
            self._prev_luma = mean_luma
            return MotionReading(
                diff_frac=0.0,
                flow_mag=0.0,
                red_edge_frac=red_edge,
                sudden_change=False,
                radial_flow=0.0,
                luma_jump=0.0,
                global_flash=False,
            )

        diff = cv2.absdiff(gray, self._prev_gray)
        diff_frac = float((diff > 20).mean())
        luma_jump = abs(mean_luma - self._prev_luma)

        mask = _FLOW_MASK
        rmask = _RADIAL_MASK
        if extra_exclude_mask is not None and extra_exclude_mask.shape == mask.shape:
            mask = mask & (~extra_exclude_mask)
            rmask = rmask & (~extra_exclude_mask)
            if not mask.any():
                mask = _FLOW_MASK
                rmask = _RADIAL_MASK

        flow = cv2.calcOpticalFlowFarneback(
            self._prev_gray, gray, None,
            pyr_scale=0.5, levels=2, winsize=7, iterations=1, poly_n=5, poly_sigma=1.1, flags=0,
        )
        mag = np.hypot(flow[..., 0], flow[..., 1])
        flow_mag = float(mag[mask].mean())
        radial = (flow[..., 0] * _RADIAL_UX + flow[..., 1] * _RADIAL_UY)[rmask]
        radial_flow = float(radial.mean()) if radial.size else 0.0

        red_spike = (red_edge - self._prev_red) >= 0.16
        global_flash = luma_jump >= self.flash_luma_thresh or red_spike
        sudden = diff_frac >= self.sudden_diff_thresh or red_spike
        self._prev_gray = gray
        self._prev_red = 0.7 * self._prev_red + 0.3 * red_edge
        self._prev_luma = 0.7 * self._prev_luma + 0.3 * mean_luma
        return MotionReading(
            diff_frac=diff_frac,
            flow_mag=flow_mag,
            red_edge_frac=red_edge,
            sudden_change=sudden,
            radial_flow=radial_flow,
            luma_jump=luma_jump,
            global_flash=global_flash,
        )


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


_CALIB_W, _CALIB_H = 320, 180
_CALIB_X1, _CALIB_X2 = int(_CALIB_W * 0.2), int(_CALIB_W * 0.8)
_CALIB_Y1, _CALIB_Y2 = int(_CALIB_H * 0.2), int(_CALIB_H * 0.8)
_CALIB_HANNING = cv2.createHanningWindow((_CALIB_X2 - _CALIB_X1, _CALIB_Y2 - _CALIB_Y1), cv2.CV_64F)
_KEY_SANITIZE_RE = re.compile(r"[^a-z0-9._-]+")


def _center_gray_crop(bgr: np.ndarray) -> np.ndarray | None:
    if bgr is None or bgr.size == 0:
        return None
    small = cv2.resize(bgr, (_CALIB_W, _CALIB_H), interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY) if small.ndim == 3 else small
    return gray[_CALIB_Y1:_CALIB_Y2, _CALIB_X1:_CALIB_X2]


def _crop_has_texture(crop: np.ndarray | None) -> bool:
    if crop is None or crop.size == 0:
        return False
    if float(crop.std()) < 12.0:
        return False
    return float(cv2.Laplacian(crop, cv2.CV_32F).var()) >= 20.0


def measure_visual_shift(before_bgr: np.ndarray, after_bgr: np.ndarray) -> tuple[float, float, float]:
    """Measure normalized camera rotation `(norm_sx, norm_sy, response)` between two BGR frames.

    Sign convention: rotating camera right (`dx > 0`) shifts image content left, so this returns
    positive `norm_sx`. Pitching camera down (`dy > 0`) returns positive `norm_sy`.
    Low-texture / flat frames return `(0.0, 0.0, 0.0)`.
    """
    crop_a = _center_gray_crop(before_bgr)
    crop_b = _center_gray_crop(after_bgr)
    if not _crop_has_texture(crop_a) or crop_b is None or crop_b.shape != crop_a.shape:
        return 0.0, 0.0, 0.0
    (sx, sy), resp = cv2.phaseCorrelate(np.float64(crop_a), np.float64(crop_b), _CALIB_HANNING)
    if not (np.isfinite(sx) and np.isfinite(sy) and np.isfinite(resp)):
        return 0.0, 0.0, 0.0
    return float(-sx / _CALIB_W), float(-sy / _CALIB_H), float(resp)


class CameraCalibrator:
    """Safe, online self-calibrating relative-mouse-to-screen gain (zero game-specific code)."""

    DEFAULT_PX_X = 650.0
    MIN_PX_X = 250.0
    MAX_PX_X = 12000.0
    MIN_PX_Y = 150.0
    MAX_PX_Y = 12000.0
    HFOV_DEG = 90.0

    def __init__(
        self,
        key: str = "default",
        *,
        aspect: float = 16.0 / 9.0,
        store_path: Path | None = None,
    ) -> None:
        self.key = _KEY_SANITIZE_RE.sub("_", str(key or "default").strip().lower()).strip("_")[:48] or "default"
        self.aspect = max(0.5, min(4.0, float(aspect or (16.0 / 9.0))))
        if store_path is not None:
            self._store_path = Path(store_path)
        else:
            from core import data_paths
            self._store_path = data_paths.data_file("JARVIS_SPINE_CALIB_FILE", "spine_calib.json")

        self.px_per_screen_x: float = self.DEFAULT_PX_X
        self.px_per_screen_y: float = self._clamp_y(self.DEFAULT_PX_X / self.aspect)
        self.samples: int = 0
        self.y_calibrated: bool = False
        self._load()

    def _clamp_x(self, v: float) -> float:
        return max(self.MIN_PX_X, min(self.MAX_PX_X, float(v)))

    def _clamp_y(self, v: float) -> float:
        return max(self.MIN_PX_Y, min(self.MAX_PX_Y, float(v)))

    def set_aspect(self, w: int, h: int) -> None:
        if w > 0 and h > 0:
            self.aspect = max(0.5, min(4.0, float(w) / float(h)))
            if not self.y_calibrated:
                self.px_per_screen_y = self._clamp_y(self.px_per_screen_x * self.vfov_deg() / self.HFOV_DEG)

    def _load(self) -> None:
        try:
            if not self._store_path.is_file():
                return
            data = json.loads(self._store_path.read_text(encoding="utf-8"))
            entry = data.get(self.key) if isinstance(data, dict) else None
            if not isinstance(entry, dict):
                return
            gx = float(entry.get("px_per_screen_x", 0.0))
            gy = float(entry.get("px_per_screen_y", 0.0))
            if self.MIN_PX_X <= gx <= self.MAX_PX_X:
                self.px_per_screen_x = gx
            if self.MIN_PX_Y <= gy <= self.MAX_PX_Y:
                self.px_per_screen_y = gy
            self.samples = max(0, int(entry.get("samples") or 0))
            self.y_calibrated = bool(entry.get("y_calibrated"))
        except (OSError, ValueError, TypeError):
            _swallowed()

    def save(self) -> None:
        try:
            from core import data_paths
            data: dict = {}
            if self._store_path.is_file():
                try:
                    loaded = json.loads(self._store_path.read_text(encoding="utf-8"))
                    if isinstance(loaded, dict):
                        data = loaded
                except (OSError, ValueError):
                    data = {}
            data[self.key] = {
                "px_per_screen_x": round(self.px_per_screen_x, 2),
                "px_per_screen_y": round(self.px_per_screen_y, 2),
                "samples": int(self.samples),
                "y_calibrated": bool(self.y_calibrated),
            }
            data_paths.atomic_write_json(self._store_path, data, indent=2)
        except (OSError, ValueError, TypeError):
            _swallowed()

    def has_good_texture(self, bgr: np.ndarray) -> bool:
        return _crop_has_texture(_center_gray_crop(bgr))

    def vfov_deg(self) -> float:
        half_hfov = math.radians(self.HFOV_DEG * 0.5)
        return math.degrees(2.0 * math.atan(math.tan(half_hfov) / self.aspect))

    def norm_to_px(self, dx_norm: float, dy_norm: float) -> tuple[float, float]:
        half_hfov = math.radians(self.HFOV_DEG * 0.5)
        half_vfov = math.radians(self.vfov_deg() * 0.5)
        dyaw_deg = math.degrees(math.atan(2.0 * float(dx_norm) * math.tan(half_hfov)))
        dpitch_deg = -math.degrees(math.atan(2.0 * float(dy_norm) * math.tan(half_vfov)))
        return self.deg_to_px(dyaw_deg, dpitch_deg)

    def deg_to_px(self, dyaw_deg: float, dpitch_deg: float) -> tuple[float, float]:
        # Standard 3D sign: +yaw = right (dx_px > 0), +pitch = UP (dy_px < 0), -pitch = DOWN (dy_px > 0)
        px_per_deg_x = self.px_per_screen_x / self.HFOV_DEG
        px_per_deg_y = self.px_per_screen_y / max(1e-3, self.vfov_deg())
        return float(dyaw_deg) * px_per_deg_x, -float(dpitch_deg) * px_per_deg_y

    def px_to_deg(self, dx_px: float, dy_px: float) -> tuple[float, float]:
        # Standard 3D sign: dx_px > 0 => +yaw (right), dy_px < 0 => +pitch (UP), dy_px > 0 => -pitch (DOWN)
        px_per_deg_x = max(1e-3, self.px_per_screen_x / self.HFOV_DEG)
        px_per_deg_y = max(1e-3, self.px_per_screen_y / max(1e-3, self.vfov_deg()))
        return float(dx_px) / px_per_deg_x, -float(dy_px) / px_per_deg_y

    @staticmethod
    def _gain(sent: float, shift: float, fov: float) -> float:
        angle = math.degrees(math.atan(2 * abs(shift) * math.tan(math.radians(fov / 2))))
        return abs(sent) * fov / angle

    def accept_probe(self, before_bgr: np.ndarray, after_bgr: np.ndarray, probe_dx_px: float = 60.0) -> bool:
        norm_sx, _norm_sy, resp = measure_visual_shift(before_bgr, after_bgr)
        if resp < 0.30 or abs(_norm_sy) > 0.015 or not 0.02 <= abs(norm_sx) <= 0.25 or (norm_sx * probe_dx_px) <= 0.0:
            return False
        implied_x = self._gain(probe_dx_px, norm_sx, self.HFOV_DEG)
        if not (self.MIN_PX_X <= implied_x <= self.MAX_PX_X):
            return False
        self.px_per_screen_x = implied_x
        self.px_per_screen_y = self._clamp_y(implied_x * self.vfov_deg() / self.HFOV_DEG)
        self.samples = 1
        self.save()
        return True

    def update_from_turn(self, before_bgr: np.ndarray, after_bgr: np.ndarray, sent_dx: float, sent_dy: float,
                         *, shift: tuple[float, float, float] | None = None) -> bool:
        norm_sx, norm_sy, resp = shift or measure_visual_shift(before_bgr, after_bgr)
        if resp < 0.25:
            return False
        alpha = 1.0 if not self.samples else 0.30 if self.samples < 3 else 0.18
        updated_x = False
        updated_y = False
        if abs(sent_dx) >= 25.0 and (norm_sx * sent_dx) > 0.0 and 0.02 <= abs(norm_sx) <= 0.45:
            implied_x = self._gain(sent_dx, norm_sx, self.HFOV_DEG)
            if self.MIN_PX_X <= implied_x <= self.MAX_PX_X and (not self.samples or 0.6 < implied_x / self.px_per_screen_x < 1.6):
                self.px_per_screen_x = self._clamp_x((1.0 - alpha) * self.px_per_screen_x + alpha * implied_x)
                updated_x = True
        if abs(sent_dy) >= 20.0 and (norm_sy * sent_dy) > 0.0 and 0.02 <= abs(norm_sy) <= 0.45:
            implied_y = self._gain(sent_dy, norm_sy, self.vfov_deg())
            if self.samples and self.MIN_PX_Y <= implied_y <= self.MAX_PX_Y and 0.6 < implied_y / self.px_per_screen_y < 1.6:
                self.px_per_screen_y = self._clamp_y((1.0 - alpha) * self.px_per_screen_y + alpha * implied_y)
                self.y_calibrated = True
                updated_y = True
        if updated_x and not updated_y and not self.y_calibrated:
            self.px_per_screen_y = self._clamp_y(self.px_per_screen_x * self.vfov_deg() / self.HFOV_DEG)
        if updated_x or updated_y:
            self.samples += 1
            self.save()
            return True
        return False
