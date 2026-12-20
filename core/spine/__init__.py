"""Unified real-time computer & game perception-action spine (Loops 0, 1, 2)."""
from __future__ import annotations

from core.spine.capture import WindowStream, grab_window_once, window_rect
from core.spine.controller import LiveSpine, SpineConfig, SpineReport, parse_memory_json, parse_policy_json
from core.spine.grounding import LocalGrounder, encode_b64, format_anchor_table, fuse_anchors, gpu_env_available, render_som_jpeg
from core.spine.motor import MotorArbiter, detect_control_mode
from core.spine.state import (
    ControlMode,
    FramePacket,
    InterruptEvent,
    PolicySpec,
    ReflexTelemetry,
    ServoBehavior,
    SharedSpineState,
    TargetAnchor,
)
from core.spine.tracker import (
    CameraCalibrator,
    MotionReading,
    MotionSensor,
    PidAim,
    TemplateTracker,
    TrackResult,
    measure_visual_shift,
)

__all__ = [
    "CameraCalibrator",
    "ControlMode",
    "FramePacket",
    "InterruptEvent",
    "LiveSpine",
    "LocalGrounder",
    "MotionReading",
    "MotionSensor",
    "MotorArbiter",
    "PidAim",
    "PolicySpec",
    "ReflexTelemetry",
    "ServoBehavior",
    "SharedSpineState",
    "SpineConfig",
    "SpineReport",
    "TargetAnchor",
    "TemplateTracker",
    "TrackResult",
    "WindowStream",
    "detect_control_mode",
    "encode_b64",
    "format_anchor_table",
    "fuse_anchors",
    "gpu_env_available",
    "grab_window_once",
    "measure_visual_shift",
    "parse_memory_json",
    "parse_policy_json",
    "render_som_jpeg",
    "window_rect",
]
