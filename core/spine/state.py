"""Unified real-time spine data contracts (lock-free immutable snapshots across Loops 0, 1, 2).

Design:
- Loop 0 (30-60 Hz) never takes contended locks and never waits on Loop 1 or Loop 2.
- All cross-loop messages are frozen dataclasses swapped atomically by reference on `SharedSpineState`.
- Every world-altering change (mode flip, sudden screen shift, manual revision) increments `world_epoch`;
  Loop 2 drops any cloud policy whose `req_epoch != state.world_epoch` (no stale clicks / stale aims).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
import threading
import time
from typing import Any


class ControlMode(str, Enum):
    CURSOR = "cursor"        # Desktop apps, browsers, game menus/inventory (visible unclipped cursor)
    CAMERA_3D = "camera_3d"  # Grabbed/hidden mouse (3D FPS/sandbox camera look + WASD)


class ServoBehavior(str, Enum):
    IDLE = "idle"
    CLICK_ANCHOR = "click_anchor"            # Re-ground anchor -> move cursor -> click/type
    TRACK_AND_APPROACH = "track_approach"    # PID aim at anchor/ROI + hold movement key(s)
    INTERACT_HOLD = "interact_hold"          # Aim at anchor/ROI + hold mouse/key until stop condition
    EXPLORE_SCAN = "explore_scan"            # Fixed-angle yaw/pitch turn (+ optional forward motion)
    ACTION_CHUNK = "action_chunk"            # Short continuous multi-key/mouse chunk with live interrupt monitoring
    AIM_AT = "aim_at"                        # One-shot calibrated turn toward normalized [x, y] target


@dataclass(frozen=True)
class TargetAnchor:
    """One grounded visual/UI element in normalized [0.0, 1.0] window coordinates."""
    anchor_id: str
    label: str
    bbox_norm: tuple[float, float, float, float]  # (x1, y1, x2, y2) in [0.0, 1.0]
    confidence: float
    source: str                                   # "icon" | "object" | "ocr" | "uia" | "tracker" | "llm"
    frame_ts: float
    world_epoch: int

    @property
    def center(self) -> tuple[float, float]:
        x1, y1, x2, y2 = self.bbox_norm
        return (0.5 * (x1 + x2), 0.5 * (y1 + y2))

    @property
    def area(self) -> float:
        x1, y1, x2, y2 = self.bbox_norm
        return max(0.0, x2 - x1) * max(0.0, y2 - y1)


@dataclass(frozen=True)
class PolicySpec:
    """Model-authored real-time control policy executed continuously by Loop 0 (ADR-073: Lucy decides, code helps)."""
    policy_id: int
    world_epoch: int
    goal_text: str
    behavior: ServoBehavior
    target_anchor_id: str | None = None
    target_label: str | None = None
    target_bbox_norm: tuple[float, float, float, float] | None = None
    move_keys: tuple[str, ...] = ()               # e.g. ("w",) or ("w", "shift")
    hold_button: str | None = None                # "left" | "right" | None
    click_button: str = "left"                    # for CLICK_ANCHOR
    double_click: bool = False
    type_text: str | None = None
    press_enter: bool = False
    yaw_rate_px: float = 0.0                      # legacy EXPLORE_SCAN rate (converted to bounded angle)
    pitch_rate_px: float = 0.0
    aim_at_norm: tuple[float, float] | None = None
    turn_yaw_deg: float = 0.0
    turn_pitch_deg: float = 0.0
    done_after: bool = False
    done_summary: str = ""
    on_stuck_keys: tuple[str, ...] = ()           # optional model-chosen recovery tap when optical flow stalls
    action_chunk: tuple[dict[str, Any], ...] = () # short primitive steps for ACTION_CHUNK
    stop_condition: str = "timeout"               # "timeout" | "target_gone" | "mode_flip" | "change_spike" | "anchor_reached"
    timeout_s: float = 4.0
    created_ts: float = field(default_factory=time.monotonic)
    chain: tuple["PolicySpec", ...] = ()          # Optional up to 3 sequential sub-policies (macro-chain)


@dataclass(frozen=True)
class InterruptEvent:
    """Generic 0-token visual/input fact emitted by Loop 0 to wake Loop 2."""
    reason: str        # "MODE_FLIP" | "SUDDEN_CHANGE" | "STUCK_MOTION" | "TARGET_LOST" | "POLICY_DONE" | "GOAL_UPDATED" | "FOCUS_LOST" | "ESC_STOP"
    world_epoch: int
    ts: float
    metrics: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class SpineEvent:
    """Sparse meaningful milestone/obstacle event emitted to Lucy's personality bridge."""
    kind: str          # "milestone" | "obstacle" | "goal_steered" | "goal_done"
    ts: float
    detail: str
    metrics: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class FramePacket:
    """One captured window frame (BGR uint8 numpy array) with desktop geometry."""
    frame_id: int
    ts: float
    bgr: Any                                       # np.ndarray (H, W, 3) uint8
    rect: tuple[int, int, int, int]                # desktop (left, top, right, bottom)
    backend: str                                   # "wgc" | "dxgi" | "mss" | "synthetic"


@dataclass(frozen=True)
class ReflexTelemetry:
    """Compact snapshot of Loop 0 real-time state sent to Loop 2."""
    fps: float = 0.0
    frames: int = 0
    control_mode: ControlMode = ControlMode.CURSOR
    aim_err_norm: tuple[float, float] = (0.0, 0.0)
    flow_mag: float = 0.0
    diff_frac: float = 0.0
    red_edge_frac: float = 0.0
    stuck_s: float = 0.0
    tracker_conf: float = 0.0
    tracker_lost: bool = False
    held_keys: tuple[str, ...] = ()
    held_buttons: tuple[str, ...] = ()
    policy_elapsed_s: float = 0.0
    policy_id: int = 0
    policy_status: str = "idle"
    est_yaw_deg: float = 0.0
    est_pitch_deg: float = 0.0
    px_per_screen_x: float = 650.0
    px_per_screen_y: float = 366.0
    last_action_outcome: str = ""
    radial_flow: float = 0.0
    hud_step_change: bool = False
    target_area_frac: float = 0.0
    catch_up_ms: float = 0.0


class SharedSpineState:
    """Thread-safe shared state using atomic reference swaps and a lightweight epoch counter."""

    def __init__(self) -> None:
        self._epoch_lock = threading.Lock()
        self._world_epoch: int = 1
        self._policy_seq: int = 0
        self.control_mode: ControlMode = ControlMode.CURSOR
        self.active_policy: PolicySpec | None = None
        self.active_anchor: TargetAnchor | None = None
        self.scene_elements: tuple[TargetAnchor, ...] = ()
        self.last_interrupt: InterruptEvent | None = None
        self.telemetry: ReflexTelemetry = ReflexTelemetry()
        self.goal_text: str = ""
        self.wake_brain = threading.Event()

    @property
    def world_epoch(self) -> int:
        return self._world_epoch

    def bump_epoch(self) -> int:
        with self._epoch_lock:
            self._world_epoch += 1
            return self._world_epoch

    def next_policy_id(self) -> int:
        with self._epoch_lock:
            self._policy_seq += 1
            return self._policy_seq

    def emit_interrupt(self, reason: str, metrics: dict[str, Any] | None = None, *, bump_epoch: bool = False) -> InterruptEvent:
        ep = self.bump_epoch() if bump_epoch else self._world_epoch
        ev = InterruptEvent(reason=reason, world_epoch=ep, ts=time.monotonic(), metrics=dict(metrics or {}))
        self.last_interrupt = ev
        self.wake_brain.set()
        return ev

    def install_policy(self, policy: PolicySpec, *, require_epoch: int | None = None) -> bool:
        """Install `policy` atomically; returns False if `world_epoch` advanced past `require_epoch`."""
        with self._epoch_lock:
            if require_epoch is not None and self._world_epoch != require_epoch:
                return False
            self.active_policy = policy
            return True
