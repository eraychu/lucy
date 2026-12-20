"""Online self-calibrating 3D camera mouse-to-angle mapping (zero game-specific code).

Features:
- Chunked relative mouse sending (`<= 40 px/tick`) so 45 px safety clamps never clip turns.
- Adaptive round-trip (`+dx` / `-dx`) symmetry probe returning net camera displacement to `0`,
  rejecting flat or repetitive textures when `|sx_pos + sx_neg| / max(|sx_pos|, 1e-4) > 0.25`.
- Rectilinear projection (`atan` / `tan`) with `[-82, +82]` degree pitch clamping.
- Persistent per-process calibration in `data/spine_calib.json` via `core.data_paths`.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
import re
import statistics
import threading
import time
from typing import Any, Callable

import cv2
import numpy as np

from core.jarvis_log import swallowed as _swallowed

_CALIB_W, _CALIB_H = 320, 180
_CALIB_X1, _CALIB_X2 = int(_CALIB_W * 0.2), int(_CALIB_W * 0.8)
_CALIB_Y1, _CALIB_Y2 = int(_CALIB_H * 0.2), int(_CALIB_H * 0.8)
_CALIB_HANNING = cv2.createHanningWindow((_CALIB_X2 - _CALIB_X1, _CALIB_Y2 - _CALIB_Y1), cv2.CV_64F)
_KEY_RE = re.compile(r"[^a-z0-9._-]+")


def _center_gray_crop(bgr: np.ndarray | None) -> np.ndarray | None:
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

    Sign convention: rotating camera right (`dx > 0`) shifts image content left, returning positive `norm_sx`.
    Pitching camera down (`dy > 0`) returns positive `norm_sy`. Flat/low-texture frames return `(0, 0, 0)`.
    """
    crop_a = _center_gray_crop(before_bgr)
    crop_b = _center_gray_crop(after_bgr)
    if not _crop_has_texture(crop_a) or crop_b is None or crop_b.shape != crop_a.shape:
        return 0.0, 0.0, 0.0
    (sx, sy), resp = cv2.phaseCorrelate(np.float64(crop_a), np.float64(crop_b), _CALIB_HANNING)
    if not (np.isfinite(sx) and np.isfinite(sy) and np.isfinite(resp)):
        return 0.0, 0.0, 0.0
    return float(-sx / _CALIB_W), float(-sy / _CALIB_H), float(resp)


def send_relative_chunked(
    motor: Any,
    dx: float,
    dy: float,
    *,
    max_tick: float = 40.0,
    tick_sleep: float = 0.008,
    stop_ev: threading.Event | None = None,
) -> tuple[int, int]:
    """Send `(dx, dy)` relative mouse counts in `<= 40 px/tick` chunks so nothing gets clipped."""
    cap = max(1.0, min(40.0, float(max_tick)))
    rx = float(dx)
    ry = float(dy)
    steps = max(1, int(math.ceil(max(abs(rx), abs(ry)) / cap)))
    sx = rx / steps
    sy = ry / steps
    sent_x0, sent_y0 = motor.rel_totals()
    for i in range(steps):
        if stop_ev is not None and stop_ev.is_set():
            break
        if not motor.move_relative(sx, sy, max_step=cap):
            break
        if i + 1 < steps and tick_sleep > 0:
            if stop_ev is not None:
                if stop_ev.wait(tick_sleep):
                    break
            else:
                time.sleep(tick_sleep)
    sent_x1, sent_y1 = motor.rel_totals()
    return sent_x1 - sent_x0, sent_y1 - sent_y0


def _wait_probe_frame(
    get_frame: Callable[[], Any],
    after_frame_id: int,
    *,
    min_wait_s: float = 0.10,
    max_wait_s: float = 0.35,
    stop_ev: threading.Event | None = None,
) -> Any:
    """Wait at least `min_wait_s` AND until `frame_id > after_frame_id + 1` (bounded by `max_wait_s`)."""
    t0 = time.monotonic()
    target_id = int(after_frame_id) + 1
    while True:
        if stop_ev is not None and stop_ev.is_set():
            return get_frame()
        elapsed = time.monotonic() - t0
        pkt = get_frame()
        if elapsed >= min_wait_s and pkt is not None and int(getattr(pkt, "frame_id", 0)) > target_id:
            return pkt
        if elapsed >= max_wait_s:
            return pkt
        time.sleep(0.015)


class CameraCalibrator:
    """Online 3D relative-mouse gain calibrator with rectilinear projection and `±82°` pitch clamp."""

    DEFAULT_PX_X = 650.0
    MIN_PX_X = 250.0
    MAX_PX_X = 12000.0
    MIN_PX_Y = 150.0
    MAX_PX_Y = 12000.0
    HFOV_DEG = 90.0
    PITCH_LIMIT_DEG = 82.0

    def __init__(
        self,
        key: str = "default",
        *,
        aspect: float = 16.0 / 9.0,
        store_path: Path | None = None,
    ) -> None:
        self.key = _KEY_RE.sub("_", str(key or "default").strip().lower()).strip("_")[:48] or "default"
        self.aspect = max(0.5, min(4.0, float(aspect or (16.0 / 9.0))))
        if store_path is not None:
            self._store_path = Path(store_path)
        else:
            from core import data_paths
            self._store_path = data_paths.data_file("JARVIS_SPINE_CALIB_FILE", "spine_calib.json")

        self.px_per_screen_x: float = self.DEFAULT_PX_X
        self.px_per_screen_y: float = self._clamp_y(self.DEFAULT_PX_X * self.vfov_deg() / self.HFOV_DEG)
        self.samples: int = 0
        self.y_calibrated: bool = False
        self._recent_x: list[float] = []
        self._recent_y: list[float] = []
        self._load()

    def _clamp_x(self, v: float) -> float:
        return max(self.MIN_PX_X, min(self.MAX_PX_X, float(v)))

    def _clamp_y(self, v: float) -> float:
        return max(self.MIN_PX_Y, min(self.MAX_PX_Y, float(v)))

    @classmethod
    def clamp_pitch(cls, pitch_deg: float) -> float:
        return max(-cls.PITCH_LIMIT_DEG, min(cls.PITCH_LIMIT_DEG, float(pitch_deg)))

    def set_aspect(self, w: int, h: int) -> None:
        if w > 0 and h > 0:
            self.aspect = max(0.5, min(4.0, float(w) / float(h)))
            if not self.y_calibrated:
                self.px_per_screen_y = self._clamp_y(self.px_per_screen_x * self.vfov_deg() / self.HFOV_DEG)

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
        """Standard 3D sign: +yaw = right (dx>0), +pitch = UP (dy<0), -pitch = DOWN (dy>0)."""
        px_per_deg_x = self.px_per_screen_x / self.HFOV_DEG
        px_per_deg_y = self.px_per_screen_y / max(1e-3, self.vfov_deg())
        return float(dyaw_deg) * px_per_deg_x, -float(dpitch_deg) * px_per_deg_y

    def px_to_deg(self, dx_px: float, dy_px: float) -> tuple[float, float]:
        px_per_deg_x = max(1e-3, self.px_per_screen_x / self.HFOV_DEG)
        px_per_deg_y = max(1e-3, self.px_per_screen_y / max(1e-3, self.vfov_deg()))
        return float(dx_px) / px_per_deg_x, -float(dy_px) / px_per_deg_y

    @staticmethod
    def _gain(sent: float, shift: float, fov: float) -> float:
        angle = math.degrees(math.atan(2.0 * abs(shift) * math.tan(math.radians(fov * 0.5))))
        return abs(sent) * fov / max(1e-4, angle)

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
            data: dict[str, Any] = {}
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

    def accept_symmetry_pair(
        self,
        before_bgr: np.ndarray,
        mid_bgr: np.ndarray,
        after_bgr: np.ndarray,
        probe_dx: float,
    ) -> tuple[bool, float]:
        """Validate a `+dx` / `-dx` round-trip pair. Returns `(accepted, abs_sx_pos)`."""
        sx_pos, _sy_pos, r_pos = measure_visual_shift(before_bgr, mid_bgr)
        sx_neg, _sy_neg, r_neg = measure_visual_shift(mid_bgr, after_bgr)
        abs_pos = abs(sx_pos)
        if r_pos < 0.25 or r_neg < 0.25:
            return False, abs_pos
        if (sx_pos * probe_dx) <= 0.0 or (sx_neg * (-probe_dx)) <= 0.0:
            return False, abs_pos
        if not (0.02 <= abs_pos <= 0.25):
            return False, abs_pos
        asym = abs(sx_pos + sx_neg) / max(abs_pos, 1e-4)
        if asym > 0.25:
            return False, abs_pos
        avg_shift = 0.5 * (abs_pos + abs(sx_neg))
        implied_x = self._gain(probe_dx, avg_shift, self.HFOV_DEG)
        if not (self.MIN_PX_X <= implied_x <= self.MAX_PX_X):
            return False, abs_pos
        self._recent_x.append(implied_x)
        self._recent_x = self._recent_x[-5:]
        self.px_per_screen_x = self._clamp_x(statistics.median(self._recent_x))
        if not self.y_calibrated:
            self.px_per_screen_y = self._clamp_y(self.px_per_screen_x * self.vfov_deg() / self.HFOV_DEG)
        self.samples += 1
        self.save()
        return True, abs_pos

    def run_symmetry_probe(
        self,
        motor: Any,
        get_frame: Callable[[], Any],
        *,
        stop_ev: threading.Event | None = None,
        min_wait_s: float = 0.10,
    ) -> bool:
        """Adaptive `+dx` / `-dx` symmetry probe (80 -> 240 if small shift, 30 if huge shift)."""
        dx = 80.0
        for attempt in range(2):
            if stop_ev is not None and stop_ev.is_set():
                return False
            before = get_frame()
            if before is None or not _crop_has_texture(_center_gray_crop(before.bgr)):
                return False
            send_relative_chunked(motor, dx, 0.0, stop_ev=stop_ev)
            mid = _wait_probe_frame(get_frame, before.frame_id, min_wait_s=min_wait_s, stop_ev=stop_ev)
            send_relative_chunked(motor, -dx, 0.0, stop_ev=stop_ev)
            after = _wait_probe_frame(get_frame, getattr(mid, "frame_id", before.frame_id), min_wait_s=min_wait_s, stop_ev=stop_ev)
            if mid is None or after is None:
                return False
            ok, abs_sx = self.accept_symmetry_pair(before.bgr, mid.bgr, after.bgr, dx)
            if ok:
                return True
            if attempt == 0:
                if abs_sx < 0.02:
                    dx = 240.0
                elif abs_sx > 0.25:
                    dx = 30.0
                else:
                    return False
        return False

    def update_from_look(
        self,
        before_bgr: np.ndarray,
        after_bgr: np.ndarray,
        sent_dx: float,
        sent_dy: float,
    ) -> bool:
        """Online median/EMA refinement on pure `look` turns only (never call while walking)."""
        norm_sx, norm_sy, resp = measure_visual_shift(before_bgr, after_bgr)
        if resp < 0.30:
            return False
        alpha = 1.0 if self.samples == 0 else (0.30 if self.samples < 3 else 0.20)
        updated = False
        if abs(sent_dx) >= 25.0 and (norm_sx * sent_dx) > 0.0 and 0.02 <= abs(norm_sx) <= 0.40:
            implied_x = self._gain(sent_dx, norm_sx, self.HFOV_DEG)
            if self.MIN_PX_X <= implied_x <= self.MAX_PX_X and (
                self.samples == 0 or 0.60 < implied_x / self.px_per_screen_x < 1.65
            ):
                self._recent_x.append(implied_x)
                self._recent_x = self._recent_x[-5:]
                med_x = statistics.median(self._recent_x)
                self.px_per_screen_x = self._clamp_x((1.0 - alpha) * self.px_per_screen_x + alpha * med_x)
                updated = True
        if abs(sent_dy) >= 20.0 and (norm_sy * sent_dy) > 0.0 and 0.02 <= abs(norm_sy) <= 0.40:
            implied_y = self._gain(sent_dy, norm_sy, self.vfov_deg())
            if self.samples > 0 and self.MIN_PX_Y <= implied_y <= self.MAX_PX_Y and (
                0.60 < implied_y / self.px_per_screen_y < 1.65
            ):
                self._recent_y.append(implied_y)
                self._recent_y = self._recent_y[-5:]
                med_y = statistics.median(self._recent_y)
                self.px_per_screen_y = self._clamp_y((1.0 - alpha) * self.px_per_screen_y + alpha * med_y)
                self.y_calibrated = True
                updated = True
        if updated and not self.y_calibrated:
            self.px_per_screen_y = self._clamp_y(self.px_per_screen_x * self.vfov_deg() / self.HFOV_DEG)
        if updated:
            self.samples += 1
            self.save()
        return updated
