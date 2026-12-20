"""Unified real-time computer & game perception-action spine (Loops 0, 1, 2)."""
from __future__ import annotations

from core.spine.capture import WindowStream, grab_window_once, window_rect
from core.spine.controller import LiveSpine, SpineConfig, SpineReport, parse_memory_json, parse_policy_json, parse_say_text, parse_seen_objects
from core.spine.grounding import LocalGrounder, encode_b64, format_anchor_table, fuse_anchors, gpu_env_available, render_som_jpeg
from core.spine.hud_canvas import HudSnapshot, TemporalHudDetector, render_composite_canvas
from core.spine.motor import MotorArbiter, detect_control_mode
from core.spine.play_memory import load_play_context, normalize_window_key, save_play_context, sync_mission_progress
from core.spine.ring_buffer import CatchUpResult, FrameRingBuffer
from core.spine.spatial_memory import SpatialMemory, SpatialObject
from core.spine.state import (
    ControlMode,
    FramePacket,
    InterruptEvent,
    PolicySpec,
    ReflexTelemetry,
    ServoBehavior,
    SharedSpineState,
    SpineEvent,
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
from core.spine.vit_tracker import VitObjectTracker, default_vittrack_path, ensure_vittrack_model

__all__ = [
    "CameraCalibrator",
    "CatchUpResult",
    "ControlMode",
    "FramePacket",
    "FrameRingBuffer",
    "HudSnapshot",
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
    "SpineEvent",
    "SpineReport",
    "SpatialMemory",
    "SpatialObject",
    "TargetAnchor",
    "TemplateTracker",
    "TemporalHudDetector",
    "TrackResult",
    "VitObjectTracker",
    "WindowStream",
    "default_vittrack_path",
    "detect_control_mode",
    "encode_b64",
    "ensure_vittrack_model",
    "format_anchor_table",
    "fuse_anchors",
    "gpu_env_available",
    "grab_window_once",
    "load_play_context",
    "measure_visual_shift",
    "normalize_window_key",
    "parse_memory_json",
    "parse_policy_json",
    "parse_say_text",
    "parse_seen_objects",
    "render_composite_canvas",
    "render_som_jpeg",
    "save_play_context",
    "sync_mission_progress",
    "window_rect",
]
