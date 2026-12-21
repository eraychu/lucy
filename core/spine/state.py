"""Clean v3 data contracts for the synchronous perception-action spine."""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class ControlMode(str, Enum):
    CURSOR = "cursor"        # Desktop apps, browsers, game menus/inventory (visible unclipped cursor)
    CAMERA_3D = "camera_3d"  # Grabbed/hidden mouse (3D FPS/sandbox camera look + WASD)


@dataclass(frozen=True)
class TargetAnchor:
    """One grounded visual/UI element in normalized [0.0, 1.0] window coordinates (used by `inspect`)."""
    anchor_id: str
    label: str
    bbox_norm: tuple[float, float, float, float]
    confidence: float
    source: str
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
class FramePacket:
    """One captured window frame (BGR uint8 numpy array) with desktop geometry."""
    frame_id: int
    ts: float
    bgr: Any                                       # np.ndarray (H, W, 3) uint8
    rect: tuple[int, int, int, int]                # desktop (left, top, right, bottom)
    backend: str                                   # "wgc" | "dxgi" | "mss" | "synthetic"


@dataclass(frozen=True)
class SpineEvent:
    """Sparse meaningful event emitted to Lucy's personality bridge."""
    kind: str          # "say" | "milestone" | "goal_steered" | "goal_done"
    ts: float
    detail: str
    metrics: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class StepRecord:
    """Verified outcome of one synchronous Observe -> Reason -> Act -> Verify step."""
    step: int
    action: str
    detail: str
    mode: str
    changed_pct: float
    center_pct: float
    screen_changed: bool
    stuck: bool = False
    target_xy: tuple[float, float] | None = None
    duration_s: float = 0.0
    note: str = ""
    reason: str = ""


@dataclass
class SpineConfig:
    """Configuration for synchronous v3 `LiveSpine`."""
    max_duration_s: float = 45.0
    max_usd: float = 0.25
    max_steps: int = 40
    model: str = ""
    purpose: str = "spine"
    strategic: bool = False
    constraints: str = ""
    expected: str = ""
    max_tokens: int = 3072
    wgc_wait_ms: int = 150
    include_popups: bool = False
    dry_run: bool = False
    allow_esc_in_game: bool = False
    user_request: str = ""


@dataclass
class SpineReport:
    """Final or live-status summary of a v3 `LiveSpine` session."""
    goal: str
    done: bool
    stop_reason: str
    summary: str
    elapsed_s: float
    steps: int
    brain_calls: int
    median_brain_ms: float
    parse_errors: int
    events_sent: int
    cost_usd: float
    model: str
    capture_backend: str
    effective_interactions: int = 0
    calib_px_x: float = 650.0
    calib_px_y: float = 366.0
    calib_samples: int = 0
