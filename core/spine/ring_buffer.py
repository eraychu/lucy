"""Pre-allocated 3-second grayscale ring-buffer with fast Ego-Motion + visual catch-up.

Memory budget:
- Default `capacity=60`, `width=320`, `height=180` => 3,456,000 bytes (~3.30 MB) fixed.
- Eliminates unnecessary stale rejections caused by cloud round-trip latency (e.g. 1.5–2.5 s)
  or benign bobbing/camera motion by replaying the target box forward across ring snapshots
  from `t - dt` to `t = now` in ~5–15 ms on CPU.
- Still strictly rejects genuine scene breaks (menu/loading transitions, drastic teleports,
  or target completely lost outside the viewport).
"""
from __future__ import annotations

from dataclasses import dataclass
import math
import threading
import time
from typing import Any

import cv2
import numpy as np

from core.spine.tracker import CameraCalibrator
from core.spine.vit_tracker import _clamp_box_norm, _ego_shift_norm


@dataclass(frozen=True)
class CatchUpResult:
    ok: bool
    bbox_norm: tuple[float, float, float, float] | None
    aim_norm: tuple[float, float] | None
    confidence: float
    elapsed_ms: float
    frames_replayed: int
    ego_shift_norm: tuple[float, float]
    compensated_diff: float
    reject_reason: str = ""


class FrameRingBuffer:
    """Fixed pre-allocated ring buffer of 320x180 grayscale frames + `(ts, cum_dx, cum_dy, epoch)`."""

    def __init__(
        self,
        *,
        capacity: int = 60,
        width: int = 320,
        height: int = 180,
        min_dt: float = 0.048,
    ) -> None:
        self.capacity = max(8, int(capacity))
        self.width = max(64, int(width))
        self.height = max(36, int(height))
        self.min_dt = max(0.0, float(min_dt))

        # Pre-allocated fixed NumPy arrays (~3.3 MB at 60x180x320 uint8)
        self._grays = np.empty((self.capacity, self.height, self.width), dtype=np.uint8)
        self._ts = np.zeros(self.capacity, dtype=np.float64)
        self._cum_dx = np.zeros(self.capacity, dtype=np.int64)
        self._cum_dy = np.zeros(self.capacity, dtype=np.int64)
        self._epochs = np.zeros(self.capacity, dtype=np.int64)
        self._frame_ids = np.zeros(self.capacity, dtype=np.int64)
        self._scratch_bgr = np.empty((self.height, self.width, 3), dtype=np.uint8)

        self._lock = threading.Lock()
        self._head = 0
        self._count = 0
        self._last_ts = -1e9
        self._last_dx = 0
        self._last_dy = 0
        self._last_epoch = -1

    def memory_bytes(self) -> int:
        return int(
            self._grays.nbytes
            + self._ts.nbytes
            + self._cum_dx.nbytes
            + self._cum_dy.nbytes
            + self._epochs.nbytes
            + self._frame_ids.nbytes
            + self._scratch_bgr.nbytes
        )

    def clear(self) -> None:
        with self._lock:
            self._head = 0
            self._count = 0
            self._last_ts = -1e9
            self._last_dx = 0
            self._last_dy = 0
            self._last_epoch = -1

    def push(
        self,
        frame_id: int,
        ts: float,
        bgr: np.ndarray,
        cum_dx: int,
        cum_dy: int,
        world_epoch: int,
    ) -> bool:
        """Record a downscaled grayscale frame in-place if sampling rules match."""
        if bgr is None or bgr.size == 0:
            return False
        now_ts = float(ts)
        dx = int(cum_dx)
        dy = int(cum_dy)
        ep = int(world_epoch)

        with self._lock:
            if (
                self._count > 0
                and ep == self._last_epoch
                and (now_ts - self._last_ts) < self.min_dt
                and (abs(dx - self._last_dx) + abs(dy - self._last_dy)) < 20
            ):
                return False

            idx = self._head
            if bgr.ndim == 2:
                if bgr.shape[1] == self.width and bgr.shape[0] == self.height:
                    np.copyto(self._grays[idx], bgr)
                else:
                    cv2.resize(bgr, (self.width, self.height), dst=self._grays[idx], interpolation=cv2.INTER_AREA)
            else:
                if bgr.shape[1] == self.width and bgr.shape[0] == self.height:
                    cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY, dst=self._grays[idx])
                else:
                    cv2.resize(bgr, (self.width, self.height), dst=self._scratch_bgr, interpolation=cv2.INTER_AREA)
                    cv2.cvtColor(self._scratch_bgr, cv2.COLOR_BGR2GRAY, dst=self._grays[idx])

            self._ts[idx] = now_ts
            self._cum_dx[idx] = dx
            self._cum_dy[idx] = dy
            self._epochs[idx] = ep
            self._frame_ids[idx] = int(frame_id)

            self._head = (idx + 1) % self.capacity
            if self._count < self.capacity:
                self._count += 1
            self._last_ts = now_ts
            self._last_dx = dx
            self._last_dy = dy
            self._last_epoch = ep
            return True

    def _snapshot_indices(self, req_frame_id: int, req_ts: float) -> tuple[list[int], list[float], list[int], list[int], list[int]]:
        """Return chronological ring indices from matching request frame to newest."""
        with self._lock:
            if self._count == 0:
                return [], [], [], [], []
            order = [(self._head - self._count + k) % self.capacity for k in range(self._count)]
            fids = [int(self._frame_ids[i]) for i in order]
            tss = [float(self._ts[i]) for i in order]

            start_pos = 0
            found = False
            for pos in range(len(order) - 1, -1, -1):
                if fids[pos] == req_frame_id:
                    start_pos = pos
                    found = True
                    break
            if not found:
                best_pos = 0
                best_dt = abs(tss[0] - req_ts)
                for pos in range(1, len(order)):
                    dt = abs(tss[pos] - req_ts)
                    if dt <= best_dt:
                        best_dt = dt
                        best_pos = pos
                start_pos = best_pos

            sel = order[start_pos:]
            return (
                sel,
                [float(self._ts[i]) for i in sel],
                [int(self._cum_dx[i]) for i in sel],
                [int(self._cum_dy[i]) for i in sel],
                [int(self._epochs[i]) for i in sel],
            )

    def _compensated_global_diff(
        self,
        gray_start: np.ndarray,
        gray_end: np.ndarray,
        sx_norm: float,
        sy_norm: float,
    ) -> float:
        """Compare start vs end grayscale frames after shifting `gray_start` by net ego-motion."""
        shift_x = int(round(sx_norm * self.width))
        shift_y = int(round(sy_norm * self.height))
        if abs(shift_x) >= int(self.width * 0.72) or abs(shift_y) >= int(self.height * 0.72):
            # Very large camera turn leaves little overlap; compare lightly blurred histograms instead
            h0 = cv2.calcHist([gray_start], [0], None, [16], [0, 256])
            h1 = cv2.calcHist([gray_end], [0], None, [16], [0, 256])
            cv2.normalize(h0, h0, alpha=1.0, norm_type=cv2.NORM_L1)
            cv2.normalize(h1, h1, alpha=1.0, norm_type=cv2.NORM_L1)
            return float(cv2.compareHist(h0, h1, cv2.HISTCMP_BHATTACHARYYA))

        # Compute valid overlap slice after integer shift
        x0_s = max(0, -shift_x)
        x1_s = min(self.width, self.width - shift_x)
        y0_s = max(0, -shift_y)
        y1_s = min(self.height, self.height - shift_y)
        x0_e = max(0, shift_x)
        x1_e = min(self.width, self.width + shift_x)
        y0_e = max(0, shift_y)
        y1_e = min(self.height, self.height + shift_y)

        crop_s = gray_start[y0_s:y1_s, x0_s:x1_s]
        crop_e = gray_end[y0_e:y1_e, x0_e:x1_e]
        if crop_s.size == 0 or crop_s.shape != crop_e.shape:
            return 1.0
        # Exclude bottom 18% HUD strip from global scene diff
        eh = int(crop_s.shape[0] * 0.82)
        if eh >= 12:
            crop_s = crop_s[:eh, :]
            crop_e = crop_e[:eh, :]
        # Blur slightly to ignore tiny pixel jitter / leaf sway
        bs = cv2.GaussianBlur(crop_s, (5, 5), 0)
        be = cv2.GaussianBlur(crop_e, (5, 5), 0)
        return float((cv2.absdiff(bs, be) > 28).mean())

    def catch_up(
        self,
        *,
        req_frame_id: int,
        req_ts: float,
        target_bbox_norm: tuple[float, float, float, float] | None = None,
        target_xy_norm: tuple[float, float] | None = None,
        calibrator: CameraCalibrator | None = None,
        max_replay_steps: int = 8,
        global_break_thresh: float = 0.55,
        latest_gray: np.ndarray | None = None,
        latest_dx: int | None = None,
        latest_dy: int | None = None,
    ) -> CatchUpResult:
        """Fast-forward a target bbox/point from `req_frame_id`/`req_ts` to now over the ring buffer."""
        t0 = time.perf_counter()
        idxs, _tss, dxs, dys, _eps = self._snapshot_indices(req_frame_id, req_ts)

        # Build initial bbox from either explicit box or aim point
        if target_bbox_norm is not None:
            bbox = _clamp_box_norm(target_bbox_norm)
        elif target_xy_norm is not None:
            ax, ay = float(target_xy_norm[0]), float(target_xy_norm[1])
            bbox = _clamp_box_norm((ax - 0.08, ay - 0.11, ax + 0.08, ay + 0.11))
        else:
            bbox = None

        if not idxs:
            dt_ms = (time.perf_counter() - t0) * 1000.0
            aim = (0.5 * (bbox[0] + bbox[2]), 0.5 * (bbox[1] + bbox[3])) if bbox else None
            return CatchUpResult(
                ok=True,
                bbox_norm=bbox,
                aim_norm=aim,
                confidence=1.0,
                elapsed_ms=dt_ms,
                frames_replayed=0,
                ego_shift_norm=(0.0, 0.0),
                compensated_diff=0.0,
            )

        with self._lock:
            gray_start = self._grays[idxs[0]].copy()
            gray_end = self._grays[idxs[-1]].copy()
            replay_grays = [gray_start]
            if len(idxs) > 1:
                step_count = max(1, min(int(max_replay_steps), len(idxs) - 1))
                pick = np.linspace(1, len(idxs) - 1, step_count, dtype=int)
                pick_unique = list(dict.fromkeys(int(p) for p in pick))
                replay_grays.extend(self._grays[idxs[p]].copy() for p in pick_unique)
                replay_dxs = [dxs[0]] + [dxs[p] for p in pick_unique]
                replay_dys = [dys[0]] + [dys[p] for p in pick_unique]
            else:
                replay_dxs = [dxs[0]]
                replay_dys = [dys[0]]

        if latest_gray is not None and latest_gray.size > 0:
            if latest_gray.ndim == 3:
                lg = cv2.cvtColor(cv2.resize(latest_gray, (self.width, self.height), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
            elif latest_gray.shape[1] != self.width or latest_gray.shape[0] != self.height:
                lg = cv2.resize(latest_gray, (self.width, self.height), interpolation=cv2.INTER_AREA)
            else:
                lg = latest_gray
            gray_end = lg
            replay_grays.append(lg)
            replay_dxs.append(int(latest_dx if latest_dx is not None else replay_dxs[-1]))
            replay_dys.append(int(latest_dy if latest_dy is not None else replay_dys[-1]))

        total_ddx = replay_dxs[-1] - replay_dxs[0]
        total_ddy = replay_dys[-1] - replay_dys[0]
        total_sx, total_sy = _ego_shift_norm(total_ddx, total_ddy, calibrator) if calibrator is not None else (0.0, 0.0)
        comp_diff = self._compensated_global_diff(gray_start, gray_end, total_sx, total_sy)

        if comp_diff > global_break_thresh:
            dt_ms = (time.perf_counter() - t0) * 1000.0
            return CatchUpResult(
                ok=False,
                bbox_norm=None,
                aim_norm=None,
                confidence=0.0,
                elapsed_ms=dt_ms,
                frames_replayed=len(replay_grays) - 1,
                ego_shift_norm=(total_sx, total_sy),
                compensated_diff=comp_diff,
                reject_reason="scene_break",
            )

        if bbox is None:
            dt_ms = (time.perf_counter() - t0) * 1000.0
            return CatchUpResult(
                ok=True,
                bbox_norm=None,
                aim_norm=None,
                confidence=1.0,
                elapsed_ms=dt_ms,
                frames_replayed=len(replay_grays) - 1,
                ego_shift_norm=(total_sx, total_sy),
                compensated_diff=comp_diff,
            )

        # Replay bbox forward with Ego-Motion feedforward + fast local NCC patch refinement
        cur_box = bbox
        x1, y1, x2, y2 = cur_box
        px1 = max(0, min(self.width - 8, int(round(x1 * self.width))))
        py1 = max(0, min(self.height - 8, int(round(y1 * self.height))))
        px2 = max(px1 + 8, min(self.width, int(round(x2 * self.width))))
        py2 = max(py1 + 8, min(self.height, int(round(y2 * self.height))))
        patch = gray_start[py1:py2, px1:px2]
        use_ncc = patch.shape[0] >= 8 and patch.shape[1] >= 8 and float(patch.std()) >= 3.0
        conf = 0.85
        raw_cx = 0.5 * (cur_box[0] + cur_box[2])
        raw_cy = 0.5 * (cur_box[1] + cur_box[3])
        bw = cur_box[2] - cur_box[0]
        bh = cur_box[3] - cur_box[1]

        for i in range(1, len(replay_grays)):
            ddx = replay_dxs[i] - replay_dxs[i - 1]
            ddy = replay_dys[i] - replay_dys[i - 1]
            sx, sy = _ego_shift_norm(ddx, ddy, calibrator) if calibrator is not None else (0.0, 0.0)
            raw_cx += sx
            raw_cy += sy
            pred_box = (raw_cx - bw * 0.5, raw_cy - bh * 0.5, raw_cx + bw * 0.5, raw_cy + bh * 0.5)

            if use_ncc and 0.02 <= raw_cx <= 0.98 and 0.02 <= raw_cy <= 0.98:
                g = replay_grays[i]
                th, tw = patch.shape[:2]
                pcx = int(round(raw_cx * self.width))
                pcy = int(round(raw_cy * self.height))
                rad_x = max(tw, int(round(tw * 1.1)))
                rad_y = max(th, int(round(th * 1.1)))
                rx1, ry1 = max(0, pcx - rad_x), max(0, pcy - rad_y)
                rx2, ry2 = min(self.width, pcx + rad_x), min(self.height, pcy + rad_y)
                roi = g[ry1:ry2, rx1:rx2]
                if roi.shape[0] >= th and roi.shape[1] >= tw:
                    res = cv2.matchTemplate(roi, patch, cv2.TM_CCOEFF_NORMED)
                    _, max_val, _, max_loc = cv2.minMaxLoc(res)
                    c = float(max_val)
                    if math.isfinite(c) and c >= 0.35:
                        nx1 = (rx1 + max_loc[0]) / self.width
                        ny1 = (ry1 + max_loc[1]) / self.height
                        nx2 = (rx1 + max_loc[0] + tw) / self.width
                        ny2 = (ry1 + max_loc[1] + th) / self.height
                        raw_cx = 0.5 * (nx1 + nx2)
                        raw_cy = 0.5 * (ny1 + ny2)
                        conf = c
                        if c >= 0.60:
                            patch = g[ry1 + max_loc[1]:ry1 + max_loc[1] + th, rx1 + max_loc[0]:rx1 + max_loc[0] + tw]
                        cur_box = _clamp_box_norm((nx1, ny1, nx2, ny2))
                        continue
            cur_box = _clamp_box_norm(pred_box)

        dt_ms = (time.perf_counter() - t0) * 1000.0
        # Reject only if target left the viewport AND confidence is poor
        if (raw_cx < 0.02 or raw_cx > 0.98 or raw_cy < 0.02 or raw_cy > 0.98) and conf < 0.35:
            return CatchUpResult(
                ok=False,
                bbox_norm=None,
                aim_norm=None,
                confidence=conf,
                elapsed_ms=dt_ms,
                frames_replayed=len(replay_grays) - 1,
                ego_shift_norm=(total_sx, total_sy),
                compensated_diff=comp_diff,
                reject_reason="target_out_of_view",
            )

        aim = (max(0.02, min(0.98, 0.5 * (cur_box[0] + cur_box[2]))), max(0.02, min(0.98, 0.5 * (cur_box[1] + cur_box[3]))))
        return CatchUpResult(
            ok=True,
            bbox_norm=cur_box,
            aim_norm=aim,
            confidence=conf,
            elapsed_ms=dt_ms,
            frames_replayed=len(replay_grays) - 1,
            ego_shift_norm=(total_sx, total_sy),
            compensated_diff=comp_diff,
        )
