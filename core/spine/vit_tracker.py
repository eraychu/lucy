"""CPU-only ViTTrack object tracker with Ego-Motion feedforward (0 MB VRAM).

Uses OpenCV Zoo `object_tracking_vittrack_2023sep.onnx` (~715 KB) running strictly on CPU
(`cv2.dnn.DNN_BACKEND_OPENCV`, `cv2.dnn.DNN_TARGET_CPU`). Gracefully falls back to an
ego-motion-shifted `TemplateTracker` when the ONNX file is unavailable (e.g. offline tests).

Zero game-specific heuristics (ADR-073): pure pixel tracking + calibrated relative-mouse
rectilinear projection feedforward so rapid 3D camera rotations never drop the target.
"""
from __future__ import annotations

import hashlib
import math
import os
from pathlib import Path
import threading
import time
import urllib.error
import urllib.request
from typing import Any

import cv2
import numpy as np

from core.jarvis_log import get_logger, swallowed as _swallowed
from core.spine.tracker import CameraCalibrator, TemplateTracker, TrackResult

_log = get_logger("spine.vit")

VITTRACK_FILENAME = "object_tracking_vittrack_2023sep.onnx"
VITTRACK_MIN_BYTES = 500_000
VITTRACK_EXPECTED_BYTES = 714_726
VITTRACK_SHA256 = "2990f0b7cd44d92afa48cd97db6de7be113fc1d9594fddb74e2725c10478e91d"
VITTRACK_URLS = (
    "https://github.com/opencv/opencv_zoo/raw/main/models/object_tracking_vittrack/object_tracking_vittrack_2023sep.onnx",
    "https://huggingface.co/opencv/object_tracking_vittrack/resolve/main/object_tracking_vittrack_2023sep.onnx",
)

_VIT_W, _VIT_H = 320, 180
_DOWNLOAD_LOCK = threading.Lock()


def default_vittrack_path() -> Path:
    """Shared read-only weights location under `%LOCALAPPDATA%\\Lucy\\models\\`."""
    base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
    return base / "Lucy" / "models" / VITTRACK_FILENAME


def _verify_model_file(path: Path) -> bool:
    try:
        if not path.is_file():
            return False
        size = path.stat().st_size
        if size < VITTRACK_MIN_BYTES:
            return False
        digest = hashlib.sha256()
        with path.open("rb") as fh:
            for chunk in iter(lambda: fh.read(65536), b""):
                digest.update(chunk)
        return digest.hexdigest().lower() == VITTRACK_SHA256
    except OSError:
        return False


def ensure_vittrack_model(model_path: str | Path | None = None, *, auto_download: bool = True, timeout_s: float = 15.0) -> Path | None:
    """Return verified local ONNX path, downloading atomically once if `auto_download=True`."""
    target = Path(model_path) if model_path is not None else default_vittrack_path()
    if _verify_model_file(target):
        return target
    if not auto_download or model_path is not None:
        return None
    with _DOWNLOAD_LOCK:
        if _verify_model_file(target):
            return target
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
        except OSError:
            _swallowed()
            return None
        tmp = target.with_suffix(".onnx.tmp")
        for url in VITTRACK_URLS:
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "Lucy-Spine/2.0"})
                with urllib.request.urlopen(req, timeout=timeout_s) as resp:
                    data = resp.read()
                if len(data) < VITTRACK_MIN_BYTES:
                    continue
                if hashlib.sha256(data).hexdigest().lower() != VITTRACK_SHA256:
                    _log.warning(f"ViTTrack SHA-256 mismatch from {url}")
                    continue
                tmp.write_bytes(data)
                os.replace(tmp, target)
                _log.info(f"ViTTrack model downloaded ({len(data)} bytes) -> {target}")
                return target
            except (OSError, urllib.error.URLError, ValueError, RuntimeError) as exc:
                _log.warning(f"ViTTrack download failed from {url}: {type(exc).__name__}")
                try:
                    if tmp.exists():
                        tmp.unlink()
                except OSError:
                    _swallowed()
        return None


def _ego_shift_norm(dx_px: float, dy_px: float, calibrator: CameraCalibrator) -> tuple[float, float]:
    """Convert relative camera mouse delta `(dx_px, dy_px)` to normalized image shift `(sx, sy)`.

    Sign convention:
    - Moving camera RIGHT (`dx_px > 0`, `+yaw`) shifts world features LEFT on screen (`sx < 0`).
    - Moving camera DOWN (`dy_px > 0`, `-pitch`) shifts world features UP on screen (`sy < 0`).
    """
    if (dx_px == 0.0 and dy_px == 0.0) or calibrator is None:
        return 0.0, 0.0
    dyaw_deg, dpitch_deg = calibrator.px_to_deg(dx_px, dy_px)
    half_hfov = math.radians(max(10.0, min(160.0, float(calibrator.HFOV_DEG))) * 0.5)
    half_vfov = math.radians(max(10.0, min(140.0, float(calibrator.vfov_deg()))) * 0.5)
    # Clamp angle inside (-75, 75) deg to avoid tan() blowup
    dyaw_rad = math.radians(max(-75.0, min(75.0, dyaw_deg)))
    dpitch_rad = math.radians(max(-70.0, min(70.0, dpitch_deg)))
    denom_x = max(1e-3, 2.0 * math.tan(half_hfov))
    denom_y = max(1e-3, 2.0 * math.tan(half_vfov))
    # +yaw => target shifts left (-sx); +pitch (UP) => target shifts down (+sy)
    sx = -math.tan(dyaw_rad) / denom_x
    sy = math.tan(dpitch_rad) / denom_y
    return float(sx), float(sy)


def _clamp_box_norm(bbox: tuple[float, float, float, float]) -> tuple[float, float, float, float]:
    x1, y1, x2, y2 = bbox
    w = max(0.03, min(0.95, float(x2 - x1)))
    h = max(0.04, min(0.95, float(y2 - y1)))
    cx = max(w * 0.5, min(1.0 - w * 0.5, 0.5 * (x1 + x2)))
    cy = max(h * 0.5, min(1.0 - h * 0.5, 0.5 * (y1 + y2)))
    return (cx - w * 0.5, cy - h * 0.5, cx + w * 0.5, cy + h * 0.5)


def _norm_to_rect(bbox_norm: tuple[float, float, float, float], w: int, h: int) -> tuple[int, int, int, int]:
    x1, y1, x2, y2 = bbox_norm
    rx = int(round(x1 * w))
    ry = int(round(y1 * h))
    rw = max(4, int(round((x2 - x1) * w)))
    rh = max(4, int(round((y2 - y1) * h)))
    rx = max(0, min(w - 4, rx))
    ry = max(0, min(h - 4, ry))
    rw = max(4, min(w - rx, rw))
    rh = max(4, min(h - ry, rh))
    return (rx, ry, rw, rh)


def _rect_to_norm(rect: tuple[float, float, float, float], w: int, h: int) -> tuple[float, float, float, float]:
    x, y, rw, rh = rect
    x1 = max(0.0, min(1.0, float(x) / max(1, w)))
    y1 = max(0.0, min(1.0, float(y) / max(1, h)))
    x2 = max(x1 + 0.01, min(1.0, float(x + rw) / max(1, w)))
    y2 = max(y1 + 0.01, min(1.0, float(y + rh) / max(1, h)))
    return (x1, y1, x2, y2)


class VitObjectTracker:
    """CPU ViTTrack wrapper with Ego-Motion feedforward and automatic NCC fallback."""

    def __init__(
        self,
        *,
        model_path: str | Path | None = None,
        auto_download: bool = False,
        score_threshold: float = 0.20,
        work_size: tuple[int, int] = (_VIT_W, _VIT_H),
    ) -> None:
        self._work_w = max(160, int(work_size[0]))
        self._work_h = max(90, int(work_size[1]))
        self._scratch_bgr = np.empty((self._work_h, self._work_w, 3), dtype=np.uint8)
        self._score_threshold = float(score_threshold)
        self._model_path: Path | None = ensure_vittrack_model(model_path, auto_download=auto_download)
        self._vit: Any = None
        self._fallback = TemplateTracker(min_conf=0.45, search_pad=2.4)
        self._use_vit: bool = False
        self._bbox: tuple[float, float, float, float] | None = None
        self._vel: tuple[float, float] = (0.0, 0.0)
        self._pending_shift: tuple[float, float] = (0.0, 0.0)
        self._last_patch: np.ndarray | None = None
        self._last_ts: float = 0.0
        self.epoch: int = 0
        self.losses: int = 0
        self.recoveries: int = 0
        self._was_lost: bool = False
        self.backend_name: str = "vittrack_cpu" if self._can_create_vit() else "template_fallback"

    def _can_create_vit(self) -> bool:
        return bool(self._model_path is not None and self._model_path.is_file() and hasattr(cv2, "TrackerVit_create"))

    def _create_vit(self) -> Any:
        if not self._can_create_vit():
            return None
        try:
            params = cv2.TrackerVit_Params()
            params.net = str(self._model_path)
            params.backend = cv2.dnn.DNN_BACKEND_OPENCV
            params.target = cv2.dnn.DNN_TARGET_CPU
            params.tracking_score_threshold = self._score_threshold
            return cv2.TrackerVit_create(params)
        except (cv2.error, OSError, RuntimeError, AttributeError) as exc:
            _log.warning(f"TrackerVit_create failed ({type(exc).__name__}); using TemplateTracker fallback")
            return None

    def _prep_frame(self, bgr: np.ndarray) -> np.ndarray:
        if bgr.ndim == 2:
            if bgr.shape[1] != self._work_w or bgr.shape[0] != self._work_h:
                gray = cv2.resize(bgr, (self._work_w, self._work_h), interpolation=cv2.INTER_AREA)
            else:
                gray = bgr
            cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR, dst=self._scratch_bgr)
            return self._scratch_bgr
        if bgr.shape[1] == self._work_w and bgr.shape[0] == self._work_h:
            np.copyto(self._scratch_bgr, bgr)
        else:
            cv2.resize(bgr, (self._work_w, self._work_h), dst=self._scratch_bgr, interpolation=cv2.INTER_AREA)
        return self._scratch_bgr

    @property
    def area_frac(self) -> float:
        if self._bbox is None:
            return 0.0
        x1, y1, x2, y2 = self._bbox
        return max(0.0, x2 - x1) * max(0.0, y2 - y1)

    @property
    def bbox_norm(self) -> tuple[float, float, float, float] | None:
        return self._bbox

    def clear(self) -> None:
        self._vit = None
        self._use_vit = False
        self._fallback.clear()
        self._bbox = None
        self._vel = (0.0, 0.0)
        self._pending_shift = (0.0, 0.0)
        self._last_patch = None
        self._was_lost = False

    def predict_ego_shift(self, dx_px: float, dy_px: float, calibrator: CameraCalibrator) -> tuple[float, float]:
        """Shift the predicted target bbox by `-k*(dx_px, dy_px)` before the next frame update."""
        sx, sy = _ego_shift_norm(dx_px, dy_px, calibrator)
        if self._bbox is not None and (sx != 0.0 or sy != 0.0):
            x1, y1, x2, y2 = self._bbox
            self._bbox = _clamp_box_norm((x1 + sx, y1 + sy, x2 + sx, y2 + sy))
            self._pending_shift = (self._pending_shift[0] + sx, self._pending_shift[1] + sy)
            # Also shift fallback tracker bbox so fallback stays aligned with ego-motion
            if self._fallback._bbox is not None:
                fx1, fy1, fx2, fy2 = self._fallback._bbox
                self._fallback._bbox = _clamp_box_norm((fx1 + sx, fy1 + sy, fx2 + sx, fy2 + sy))
        return sx, sy

    def _relocalize_ncc(self, frame: np.ndarray, pred_bbox: tuple[float, float, float, float]) -> tuple[tuple[float, float, float, float] | None, float]:
        if self._last_patch is None or self._last_patch.size == 0:
            return None, 0.0
        th, tw = self._last_patch.shape[:2]
        if th < 6 or tw < 6 or th >= self._work_h or tw >= self._work_w:
            return None, 0.0
        cx = int(round(0.5 * (pred_bbox[0] + pred_bbox[2]) * self._work_w))
        cy = int(round(0.5 * (pred_bbox[1] + pred_bbox[3]) * self._work_h))
        rad_x = max(tw, int(round(tw * 1.6)))
        rad_y = max(th, int(round(th * 1.6)))
        sx1 = max(0, cx - rad_x)
        sy1 = max(0, cy - rad_y)
        sx2 = min(self._work_w, cx + rad_x)
        sy2 = min(self._work_h, cy + rad_y)
        roi = frame[sy1:sy2, sx1:sx2]
        if roi.shape[0] < th or roi.shape[1] < tw:
            return None, 0.0
        res = cv2.matchTemplate(roi, self._last_patch, cv2.TM_CCOEFF_NORMED)
        _, max_val, _, max_loc = cv2.minMaxLoc(res)
        conf = float(max_val)
        if not math.isfinite(conf) or conf < 0.42:
            return None, 0.0
        nx1 = (sx1 + max_loc[0]) / self._work_w
        ny1 = (sy1 + max_loc[1]) / self._work_h
        nx2 = (sx1 + max_loc[0] + tw) / self._work_w
        ny2 = (sy1 + max_loc[1] + th) / self._work_h
        return _clamp_box_norm((nx1, ny1, nx2, ny2)), conf

    def _capture_patch(self, frame: np.ndarray, bbox_norm: tuple[float, float, float, float]) -> None:
        rx, ry, rw, rh = _norm_to_rect(bbox_norm, self._work_w, self._work_h)
        patch = frame[ry:ry + rh, rx:rx + rw]
        if patch.shape[0] >= 6 and patch.shape[1] >= 6 and float(patch.std()) >= 2.0:
            self._last_patch = np.ascontiguousarray(patch)

    def seed(self, bgr: np.ndarray, bbox_norm: tuple[float, float, float, float], *, epoch: int, ts: float | None = None) -> bool:
        """Seed tracker on `bbox_norm` (x1, y1, x2, y2 in [0, 1]). Rejects flat zero-variance patches."""
        if bgr is None or bgr.size == 0:
            return False
        frame = self._prep_frame(bgr)
        clamped = _clamp_box_norm(bbox_norm)
        rx, ry, rw, rh = _norm_to_rect(clamped, self._work_w, self._work_h)
        patch = frame[ry:ry + rh, rx:rx + rw]
        if patch.shape[0] < 6 or patch.shape[1] < 6 or float(patch.std()) < 2.0:
            return False

        self._bbox = _rect_to_norm((rx, ry, rw, rh), self._work_w, self._work_h)
        self._last_patch = np.ascontiguousarray(patch)
        self._vel = (0.0, 0.0)
        self._pending_shift = (0.0, 0.0)
        self._last_ts = float(ts if ts is not None else time.monotonic())
        self.epoch = int(epoch)
        self._was_lost = False

        vit = self._create_vit()
        if vit is not None:
            try:
                vit.init(frame, (rx, ry, rw, rh))
                self._vit = vit
                self._use_vit = True
                self.backend_name = "vittrack_cpu"
                return True
            except cv2.error as exc:
                _log.warning(f"TrackerVit.init failed ({exc}); using TemplateTracker fallback")
        self._vit = None
        self._use_vit = False
        self.backend_name = "template_fallback"
        return self._fallback.seed(frame, self._bbox, epoch=epoch, ts=self._last_ts)

    def update(
        self,
        bgr: np.ndarray,
        *,
        epoch: int,
        ts: float | None = None,
        dx_px: float = 0.0,
        dy_px: float = 0.0,
        calibrator: CameraCalibrator | None = None,
    ) -> TrackResult | None:
        if self._bbox is None or epoch != self.epoch:
            return None
        now = float(ts if ts is not None else time.monotonic())
        dt = max(1e-3, min(0.5, now - self._last_ts))
        self._last_ts = now

        if calibrator is not None and (dx_px != 0.0 or dy_px != 0.0):
            self.predict_ego_shift(dx_px, dy_px, calibrator)

        frame = self._prep_frame(bgr)
        prev_bbox = self._bbox
        shift_mag = math.hypot(self._pending_shift[0], self._pending_shift[1])
        self._pending_shift = (0.0, 0.0)

        new_bbox: tuple[float, float, float, float] | None = None
        conf = 0.0
        lost = False

        # Large ego-motion jump (> 10% screen): re-localize around predicted bbox and re-init ViTTrack
        if shift_mag >= 0.10:
            reloc, rconf = self._relocalize_ncc(frame, prev_bbox)
            if reloc is not None:
                new_bbox = reloc
                conf = rconf
                if self._use_vit and self._vit is not None:
                    try:
                        self._vit.init(frame, _norm_to_rect(reloc, self._work_w, self._work_h))
                    except cv2.error:
                        _swallowed()
                else:
                    self._fallback.seed(frame, reloc, epoch=epoch, ts=now)
            elif self._use_vit and self._vit is not None:
                try:
                    self._vit.init(frame, _norm_to_rect(prev_bbox, self._work_w, self._work_h))
                except cv2.error:
                    _swallowed()

        if new_bbox is None:
            if self._use_vit and self._vit is not None:
                try:
                    ok, rect = self._vit.update(frame)
                    score = float(self._vit.getTrackingScore()) if hasattr(self._vit, "getTrackingScore") else (0.75 if ok else 0.0)
                    if not math.isfinite(score):
                        score = 0.0
                    if ok and score >= self._score_threshold:
                        new_bbox = _clamp_box_norm(_rect_to_norm(rect, self._work_w, self._work_h))
                        conf = score
                    else:
                        lost = True
                        conf = score
                except cv2.error:
                    lost = True
                    conf = 0.0
                if lost:
                    reloc, rconf = self._relocalize_ncc(frame, prev_bbox)
                    if reloc is not None:
                        new_bbox = reloc
                        conf = rconf
                        lost = False
                        try:
                            self._vit.init(frame, _norm_to_rect(reloc, self._work_w, self._work_h))
                        except cv2.error:
                            _swallowed()
            else:
                res = self._fallback.update(frame, epoch=epoch, ts=now)
                if res is not None and not res.lost:
                    new_bbox = _clamp_box_norm(res.bbox_norm)
                    conf = res.confidence
                else:
                    lost = True
                    conf = res.confidence if res is not None else 0.0

        if lost or new_bbox is None:
            self.losses += 1
            self._was_lost = True
            return TrackResult(bbox_norm=prev_bbox, confidence=conf, velocity_norm=self._vel, lost=True)

        ocx, ocy = 0.5 * (prev_bbox[0] + prev_bbox[2]), 0.5 * (prev_bbox[1] + prev_bbox[3])
        ncx, ncy = 0.5 * (new_bbox[0] + new_bbox[2]), 0.5 * (new_bbox[1] + new_bbox[3])
        vx = (ncx - ocx) / dt
        vy = (ncy - ocy) / dt
        self._vel = (0.55 * vx + 0.45 * self._vel[0], 0.55 * vy + 0.45 * self._vel[1])
        self._bbox = new_bbox
        if conf >= 0.55:
            self._capture_patch(frame, new_bbox)
        if self._was_lost:
            self.recoveries += 1
            self._was_lost = False
        return TrackResult(bbox_norm=new_bbox, confidence=conf, velocity_norm=self._vel, lost=False)
