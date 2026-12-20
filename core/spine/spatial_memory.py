"""Structured compass-anchored SpatialObjectMemory for 3D exploration (ADR-073).

Tracks observed targets by relative world `(yaw_deg, pitch_deg)` angles derived from the
spine's calibrated compass so objects that leave the viewport are marked `"out_of_view"`
with their exact relative turn angle (e.g. `"arkada +145°"`) instead of being forgotten
or falsely declared `"gone"`.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
import time
from typing import Any

from core.spine.tracker import CameraCalibrator

VALID_STATUSES = frozenset(("visible", "out_of_view", "collected", "gone"))


def _wrap_yaw(deg: float) -> float:
    return (float(deg) + 180.0) % 360.0 - 180.0


def _clamp_pitch(deg: float) -> float:
    return max(-85.0, min(85.0, float(deg)))


def _relative_dir_label(dyaw_deg: float) -> str:
    ad = abs(dyaw_deg)
    if ad <= 22.0:
        return f"önünde {dyaw_deg:+.0f}°"
    if ad >= 130.0:
        return f"arkada {dyaw_deg:+.0f}°"
    if dyaw_deg > 0.0:
        return f"sağda {dyaw_deg:+.0f}°"
    return f"solda {dyaw_deg:+.0f}°"


@dataclass
class SpatialObject:
    id: str
    label: str
    yaw_deg: float
    pitch_deg: float
    last_seen_ts: float
    status: str = "visible"          # visible | out_of_view | collected | gone
    bbox_norm: tuple[float, float, float, float] | None = None
    confidence: float = 0.7

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "label": self.label,
            "yaw_deg": round(self.yaw_deg, 2),
            "pitch_deg": round(self.pitch_deg, 2),
            "last_seen_ts": round(self.last_seen_ts, 3),
            "status": self.status,
            "bbox_norm": [round(v, 4) for v in self.bbox_norm] if self.bbox_norm is not None else None,
            "confidence": round(self.confidence, 3),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SpatialObject | None:
        if not isinstance(data, dict):
            return None
        oid = str(data.get("id") or "").strip()
        lbl = str(data.get("label") or "").strip()
        if not oid or not lbl:
            return None
        status = str(data.get("status") or "out_of_view")
        if status not in VALID_STATUSES:
            status = "out_of_view"
        raw_box = data.get("bbox_norm")
        box: tuple[float, float, float, float] | None = None
        if isinstance(raw_box, (list, tuple)) and len(raw_box) == 4:
            try:
                box = (float(raw_box[0]), float(raw_box[1]), float(raw_box[2]), float(raw_box[3]))
            except (TypeError, ValueError):
                box = None
        try:
            return cls(
                id=oid,
                label=lbl[:48],
                yaw_deg=_wrap_yaw(float(data.get("yaw_deg", 0.0))),
                pitch_deg=_clamp_pitch(float(data.get("pitch_deg", 0.0))),
                last_seen_ts=float(data.get("last_seen_ts", 0.0)),
                status=status,
                bbox_norm=box,
                confidence=max(0.0, min(1.0, float(data.get("confidence", 0.5)))),
            )
        except (TypeError, ValueError):
            return None


class SpatialMemory:
    """Bounded compass-anchored memory of salient scene objects."""

    def __init__(self, *, max_objects: int = 24) -> None:
        self.max_objects = max(4, int(max_objects))
        self._objects: dict[str, SpatialObject] = {}
        self._seq = 0

    def __len__(self) -> int:
        return len(self._objects)

    def clear(self) -> None:
        self._objects.clear()
        self._seq = 0

    def objects(self) -> list[SpatialObject]:
        return list(self._objects.values())

    def get(self, obj_id: str) -> SpatialObject | None:
        return self._objects.get(str(obj_id))

    @staticmethod
    def _screen_to_world(
        xy_norm: tuple[float, float],
        cur_yaw: float,
        cur_pitch: float,
        calibrator: CameraCalibrator | None,
    ) -> tuple[float, float]:
        nx = float(xy_norm[0]) - 0.5
        ny = float(xy_norm[1]) - 0.5
        if calibrator is not None:
            hfov = float(calibrator.HFOV_DEG)
            vfov = float(calibrator.vfov_deg())
        else:
            hfov, vfov = 90.0, 58.7
        dyaw = math.degrees(math.atan(2.0 * nx * math.tan(math.radians(hfov * 0.5))))
        dpitch = -math.degrees(math.atan(2.0 * ny * math.tan(math.radians(vfov * 0.5))))
        return _wrap_yaw(cur_yaw + dyaw), _clamp_pitch(cur_pitch + dpitch)

    def observe(
        self,
        label: str,
        xy_or_bbox: tuple[float, ...],
        cur_yaw: float,
        cur_pitch: float,
        calibrator: CameraCalibrator | None = None,
        *,
        ts: float | None = None,
        confidence: float = 0.7,
        status: str = "visible",
    ) -> SpatialObject:
        """Record or update an object in world-angle coordinates."""
        clean_lbl = " ".join(str(label or "hedef").split())[:48] or "hedef"
        now = float(ts if ts is not None else time.time())
        bbox: tuple[float, float, float, float] | None = None
        if len(xy_or_bbox) == 4:
            x1, y1, x2, y2 = (float(v) for v in xy_or_bbox)
            bbox = (x1, y1, x2, y2)
            xy = (0.5 * (x1 + x2), 0.5 * (y1 + y2))
        else:
            xy = (float(xy_or_bbox[0]), float(xy_or_bbox[1]))

        yaw, pitch = self._screen_to_world(xy, cur_yaw, cur_pitch, calibrator)
        st = status if status in VALID_STATUSES else "visible"

        # Merge with existing nearby matching label (within ±18° yaw, ±15° pitch)
        needle = clean_lbl.casefold()
        for existing in self._objects.values():
            if existing.status in ("collected", "gone"):
                continue
            if existing.label.casefold() == needle:
                dy = abs(_wrap_yaw(yaw - existing.yaw_deg))
                dp = abs(pitch - existing.pitch_deg)
                if dy <= 18.0 and dp <= 15.0:
                    existing.yaw_deg = _wrap_yaw(existing.yaw_deg + 0.5 * _wrap_yaw(yaw - existing.yaw_deg))
                    existing.pitch_deg = _clamp_pitch(0.5 * (existing.pitch_deg + pitch))
                    existing.last_seen_ts = now
                    existing.status = st
                    existing.bbox_norm = bbox or existing.bbox_norm
                    existing.confidence = max(existing.confidence, float(confidence))
                    return existing

        # Evict oldest non-visible entry if full
        if len(self._objects) >= self.max_objects:
            oldest = min(self._objects.values(), key=lambda o: (0 if o.status in ("collected", "gone") else 1, o.last_seen_ts))
            self._objects.pop(oldest.id, None)

        self._seq += 1
        oid = str(self._seq)
        obj = SpatialObject(
            id=oid,
            label=clean_lbl,
            yaw_deg=yaw,
            pitch_deg=pitch,
            last_seen_ts=now,
            status=st,
            bbox_norm=bbox,
            confidence=max(0.0, min(1.0, float(confidence))),
        )
        self._objects[oid] = obj
        return obj

    def update_visibility(
        self,
        cur_yaw: float,
        cur_pitch: float,
        *,
        hfov: float = 90.0,
        vfov: float = 59.0,
    ) -> None:
        """Transition objects leaving the FOV to `out_of_view` (NEVER `gone`)."""
        half_h = float(hfov) * 0.48
        half_v = float(vfov) * 0.48
        for obj in self._objects.values():
            if obj.status in ("collected", "gone"):
                continue
            dy = abs(_wrap_yaw(obj.yaw_deg - cur_yaw))
            dp = abs(obj.pitch_deg - cur_pitch)
            if dy <= half_h and dp <= half_v:
                obj.status = "visible"
            else:
                obj.status = "out_of_view"

    def mark_collected(
        self,
        label_or_id: str | None = None,
        *,
        cur_yaw: float | None = None,
        cur_pitch: float | None = None,
    ) -> bool:
        if label_or_id and str(label_or_id) in self._objects:
            self._objects[str(label_or_id)].status = "collected"
            return True
        cands = [o for o in self._objects.values() if o.status in ("visible", "out_of_view")]
        if label_or_id:
            needle = str(label_or_id).casefold()
            cands = [o for o in cands if needle in o.label.casefold()]
        if not cands:
            return False
        if cur_yaw is not None:
            cy = float(cur_yaw)
            cp = float(cur_pitch or 0.0)
            target = min(cands, key=lambda o: abs(_wrap_yaw(o.yaw_deg - cy)) + abs(o.pitch_deg - cp))
        else:
            target = max(cands, key=lambda o: o.last_seen_ts)
        target.status = "collected"
        return True

    def mark_gone(self, obj_id: str) -> bool:
        obj = self._objects.get(str(obj_id))
        if obj is None:
            return False
        obj.status = "gone"
        return True

    def relative_turn(self, obj_id: str, cur_yaw: float, cur_pitch: float) -> tuple[float, float] | None:
        obj = self._objects.get(str(obj_id))
        if obj is None or obj.status in ("collected", "gone"):
            return None
        return _wrap_yaw(obj.yaw_deg - cur_yaw), obj.pitch_deg - cur_pitch

    def format_prompt_block(self, cur_yaw: float, cur_pitch: float, *, limit: int = 8) -> str:
        active = [o for o in self._objects.values() if o.status in ("visible", "out_of_view")]
        if not active:
            return "(boş)"
        active.sort(key=lambda o: (0 if o.status == "visible" else 1, -o.last_seen_ts))
        parts: list[str] = []
        for obj in active[:limit]:
            dyaw = _wrap_yaw(obj.yaw_deg - cur_yaw)
            dpitch = obj.pitch_deg - cur_pitch
            dir_lbl = _relative_dir_label(dyaw)
            if abs(dpitch) >= 8.0:
                parts.append(f"#{obj.id} \"{obj.label}\" [{obj.status}, {dir_lbl}, Δpitch={dpitch:+.0f}°]")
            else:
                parts.append(f"#{obj.id} \"{obj.label}\" [{obj.status}, {dir_lbl}]")
        return " | ".join(parts)

    def to_dict(self) -> dict[str, Any]:
        return {
            "seq": self._seq,
            "objects": [o.to_dict() for o in self._objects.values()],
        }

    def load_dict(self, data: dict[str, Any] | None) -> int:
        if not isinstance(data, dict):
            return 0
        self._objects.clear()
        self._seq = max(0, int(data.get("seq") or 0))
        loaded = 0
        for raw in data.get("objects") or []:
            obj = SpatialObject.from_dict(raw)
            if obj is not None:
                self._objects[obj.id] = obj
                if obj.id.isdigit():
                    self._seq = max(self._seq, int(obj.id))
                loaded += 1
        return loaded
