"""Unified 3-Loop Asynchronous Live Spine (`LiveSpine`).

Architecture:
- Loop 0 (30-60 Hz OS thread): reads latest `WindowStream` frame -> verifies Esc/kill/focus via `MotorArbiter`
  -> detects `ControlMode` (`CURSOR` vs `CAMERA_3D`) -> runs CPU SIMD `TemplateTracker` + `MotionSensor`
  -> executes active `PolicySpec` continuously (PID aim, key holds, anchor clicks, action chunks, scan)
  -> emits generic `InterruptEvent`s without EVER waiting for Loop 1 or Loop 2!
- Loop 1 (2-5 Hz OS thread): runs DirectML GPU `LocalGrounder` (`icon`+`ocr` in CURSOR mode; `object`+`icon`
  in CAMERA_3D mode) -> updates `state.scene_elements` -> re-anchors Loop 0's `TemplateTracker` to matched
  targets so visual tracking never drifts!
- Loop 2 (Event-driven async brain thread): wakes on `InterruptEvent`, policy completion, live goal update,
  or heartbeat -> snapshots `req_epoch` -> sends compact SoM-annotated keyframe + anchor list + reflex
  telemetry to the chosen vision LLM (`deploy:deepseek-v4.1-flash-1214` or `bedrock:eu.anthropic.claude-sonnet-4-6`)
  with exact per-call USD accounting and a hard dollar cap -> rejects stale responses if `world_epoch`
  changed mid-flight -> atomically installs the new `PolicySpec`!
"""
from __future__ import annotations

from dataclasses import dataclass, field
import json
import re
import threading
import time
import math
from typing import Any, Callable

import cv2
import numpy as np

from core.jarvis_log import get_logger, swallowed as _swallowed
from core.spine.capture import WindowStream
from core.spine.grounding import LocalGrounder, encode_b64, format_anchor_table, render_som_jpeg
from core.spine.motor import MotorArbiter, detect_control_mode, _MAX_REL_TICK
from core.spine.state import (
    ControlMode,
    FramePacket,
    PolicySpec,
    ReflexTelemetry,
    ServoBehavior,
    SharedSpineState,
)
from core.spine.tracker import CameraCalibrator, MotionSensor, PidAim, TemplateTracker, measure_visual_shift

_JSON_BLOCK_RE = re.compile(r"\{.*\}", re.DOTALL)
_log = get_logger("spine")

BRAIN_SYSTEM_PROMPT = (
    "Sen Lucy'nin canlı görsel-motor beynisin. Bir Windows uygulamasını veya oyunu gerçek zamanlı "
    "kontrol ediyorsun. Senin altında 30-60 Hz çalışan yerel bir refleks/servo katmanı (Loop 0) ve "
    "yerel GPU öğe algılayıcı (Loop 1) var.\n"
    "Görevin: Loop 0'ın kesintisiz yürüteceği kısa bir `PolicySpec` JSON kararı vermek.\n"
    "Kurallar:\n"
    "- Yalnızca TEK bir geçerli JSON nesnesi döndür, başka açıklama yazma.\n"
    "- `mode` alanı şu anki fare modunu gösterir: `cursor` (masaüstü/menü/envanter) veya `camera_3d` (3B oyun kamerası).\n"
    "- `cursor` modunda tıklamak için mümkünse numaralı GPU çapalarını (`target_anchor_id`: \"3\" gibi) veya "
    "`target_bbox_norm`: [x1,y1,x2,y2] (0.0-1.0) kullan; `behavior`: \"click_anchor\". "
    "Tek adımda tıklayıp yazıp bitirmek için `type_text`, `press_enter` ve `done_after`: true ver — tek bulut turunda biter.\n"
    "- `camera_3d` modunda görüntüde yarı saydam koordinat cetveli (x: 0.2/0.35/0.5/0.65/0.8, y: 0.25/0.5/0.75) var; "
    "hedefin koordinatını doğrudan gözünle cetvelden oku.\n"
    "- Tek-atış nişan için `behavior`: \"aim_at\" ve `aim_at_norm`: [x, y] (0.0-1.0) kullan — kalibre dönüp durur.\n"
    "- Hedefe dönüp yürümek için `behavior`: \"track_approach\" (`aim_at_norm`: [x, y] veya `target_bbox_norm`/`target_label`, "
    "`move_keys`: [\"w\"] veya [\"w\",\"shift\"], opsiyonel `on_stuck_keys`: [\"space\"]). "
    "3B'de kısa kontrollü yürüyüş yap (`timeout_s`: 1.0–1.5; dar hedefe yaklaşırken uzun kör yürüyüş yapma).\n"
    "- 3B hedef ekranda görünüyorsa explore_scan yerine aim_at_norm ile doğrudan merkezini seç. "
    "Yakın ve açık yolda yaklaşırken etkileşim güvenliyse tek interact_hold içinde aim_at_norm, move_keys=[\"w\"], "
    "hold_button ve timeout_s=5 ver. Yürüyüş engelde veya 1.25 saniyede kesilir, düğme basılı kalır.\n"
    "- Bir bloğa/nesneye basılı tutarak etkileşmek (kırmak/toplamak/kullanmak) için `behavior`: \"interact_hold\" "
    "(`hold_button`: \"left\" veya \"right\", `timeout_s`: 3.5-6.0; nişangah zaten hedefteyse `target_bbox_norm`: null bırak). "
    "Bir blok kırıldığında/nesne düştüğünde yerden toplamak için kısa ileri adım (`track_approach`, `move_keys`: [\"w\"], `timeout_s`: 0.7, `aim_at_norm`: null) at.\n"
    "- Etrafı taramak için sabit açılı `behavior`: \"explore_scan\" (`turn_yaw_deg`: + sağ, - sol, ör. 45 veya -60; "
    "opsiyonel `turn_pitch_deg`: + yukarı, - aşağı, -30..30) "
    "kullan; dönüp durur, net kare alırsın.\n"
    "- Kısa sıralı tuş/fare dizisi için `behavior`: \"action_chunk\" (`action_chunk`: [{\"key\":\"e\"}, {\"wait\":0.3}, {\"move\":[120,0]}]).\n"
    "- Kompakt `memory` alanını doldur ki sonraki tura taşınsın: `{\"subgoals\":\"ilerleme\", \"spatial\":\"pusula/yön notu\", \"lesson\":\"kısa ders\"}`.\n"
    "- `SON EYLEM SONUCU` etkisiz eylem uyarısı verirse aynı eylemi tekrarlama; yaklaş, yön değiştir veya yeniden nişan al.\n"
    "- Hedef tamamen gerçekleştiyse `done`: true ve `summary` ile kısa Türkçe özet dön.\n"
    "- Asla ödeme/satın alma veya geri alınamaz silme yapma.\n"
    "JSON şeması:\n"
    "{\"thought\":\"kısa gözlem\", \"done\":false, \"done_after\":false, \"summary\":\"\", "
    "\"behavior\":\"idle|click_anchor|aim_at|track_approach|interact_hold|explore_scan|action_chunk\", "
    "\"target_anchor_id\":null, \"target_label\":null, \"target_bbox_norm\":null, \"aim_at_norm\":null, "
    "\"turn_yaw_deg\":0, \"turn_pitch_deg\":0, \"move_keys\":[], \"hold_button\":null, \"click_button\":\"left\", "
    "\"double_click\":false, \"type_text\":null, \"press_enter\":false, \"yaw_rate_px\":0, \"pitch_rate_px\":0, "
    "\"on_stuck_keys\":[], \"action_chunk\":[], \"stop_condition\":\"timeout\", \"timeout_s\":3.0, "
    "\"memory\":{\"subgoals\":\"\", \"spatial\":\"\", \"lesson\":\"\"}}"
)


@dataclass
class SpineConfig:
    target_fps: int = 60
    ground_hz: float = 3.0
    brain_heartbeat_s: float = 3.5
    max_duration_s: float = 60.0
    max_usd: float = 0.50
    max_brain_calls: int = 30
    model: str = ""                 # "" = default brain/cheap; e.g. "deploy:deepseek-ai/deepseek-v4.1-flash-1214" or "bedrock:eu.anthropic.claude-sonnet-4-6"
    purpose: str = "spine"
    enable_gpu_grounding: bool = True
    enable_ocr_in_cursor: bool = False
    include_popups: bool = False
    dry_run: bool = False
    allow_esc_in_game: bool = False
    som_long_edge: int = 960
    jpeg_quality: int = 76


@dataclass
class SpineReport:
    goal: str
    model: str
    stop_reason: str
    done: bool
    summary: str
    elapsed_s: float
    loop0_frames: int
    loop0_fps: float
    loop1_runs: int
    loop1_median_ms: float
    loop2_calls: int
    loop2_stale_dropped: int
    loop2_median_ms: float
    cost_usd: float
    events_sent: int
    capture_backend: str
    history: list[dict[str, Any]] = field(default_factory=list)


def parse_policy_json(raw_text: str, *, policy_id: int, world_epoch: int, goal_text: str) -> tuple[PolicySpec | None, bool, str, str]:
    """Parse Loop 2 JSON into `(PolicySpec | None, done, summary, thought)`."""
    text = str(raw_text or "").strip()
    m = _JSON_BLOCK_RE.search(text)
    if not m:
        return None, False, "", text[:180]
    try:
        data = json.loads(m.group(0))
        if not isinstance(data, dict):
            return None, False, "", text[:180]
    except ValueError:
        return None, False, "", text[:180]

    thought = str(data.get("thought") or "")[:240]
    done = bool(data.get("done"))
    summary = str(data.get("summary") or "")[:300]
    if done:
        return None, True, summary or thought, thought

    raw_beh = str(data.get("behavior") or "idle").strip().lower()
    try:
        beh = ServoBehavior(raw_beh)
    except ValueError:
        beh = ServoBehavior.IDLE

    bbox = None
    raw_box = data.get("target_bbox_norm")
    if isinstance(raw_box, (list, tuple)) and len(raw_box) == 4:
        try:
            b = [max(0.0, min(1.0, float(v))) for v in raw_box]
            if b[2] > b[0] and b[3] > b[1]:
                bbox = (b[0], b[1], b[2], b[3])
        except (TypeError, ValueError):
            bbox = None

    move_keys = tuple(str(k).strip().lower() for k in (data.get("move_keys") or []) if str(k).strip())[:4]
    stuck_keys = tuple(str(k).strip().lower() for k in (data.get("on_stuck_keys") or []) if str(k).strip())[:2]
    chunk = tuple(s for s in (data.get("action_chunk") or []) if isinstance(s, dict))[:16]
    hold_btn = str(data.get("hold_button") or "").strip().lower() or None
    if hold_btn not in ("left", "right", "middle"):
        hold_btn = None
    click_btn = str(data.get("click_button") or "left").strip().lower()
    if click_btn not in ("left", "right", "middle"):
        click_btn = "left"

    aim_norm = None
    raw_aim = data.get("aim_at_norm")
    if isinstance(raw_aim, (list, tuple)) and len(raw_aim) == 2:
        try:
            ax = max(0.0, min(1.0, float(raw_aim[0])))
            ay = max(0.0, min(1.0, float(raw_aim[1])))
            aim_norm = (ax, ay)
        except (TypeError, ValueError):
            aim_norm = None

    try:
        turn_yaw_deg = max(-135.0, min(135.0, float(data.get("turn_yaw_deg") or 0.0)))
    except (TypeError, ValueError):
        turn_yaw_deg = 0.0
    try:
        turn_pitch_deg = max(-60.0, min(60.0, float(data.get("turn_pitch_deg") or 0.0)))
    except (TypeError, ValueError):
        turn_pitch_deg = 0.0

    policy = PolicySpec(
        policy_id=policy_id,
        world_epoch=world_epoch,
        goal_text=goal_text,
        behavior=beh,
        target_anchor_id=str(data["target_anchor_id"]).strip() if data.get("target_anchor_id") is not None else None,
        target_label=str(data["target_label"]).strip() if data.get("target_label") else None,
        target_bbox_norm=bbox,
        move_keys=move_keys,
        hold_button=hold_btn,
        click_button=click_btn,
        double_click=bool(data.get("double_click")),
        type_text=str(data["type_text"])[:300] if data.get("type_text") is not None else None,
        press_enter=bool(data.get("press_enter")),
        yaw_rate_px=max(-35.0, min(35.0, float(data.get("yaw_rate_px") or 0.0))),
        pitch_rate_px=max(-25.0, min(25.0, float(data.get("pitch_rate_px") or 0.0))),
        aim_at_norm=aim_norm,
        turn_yaw_deg=turn_yaw_deg,
        turn_pitch_deg=turn_pitch_deg,
        done_after=bool(data.get("done_after")),
        done_summary=summary or thought,
        on_stuck_keys=stuck_keys,
        action_chunk=chunk,
        stop_condition=str(data.get("stop_condition") or "timeout").strip().lower(),
        timeout_s=max(0.3, min(12.0, float(data.get("timeout_s") or 3.0))),
    )
    return policy, False, summary, thought


def parse_memory_json(raw_text: str) -> dict[str, str] | None:
    """Extract compact working memory `{subgoals, spatial, lesson}` from Loop 2 JSON, or None."""
    text = str(raw_text or "").strip()
    m = _JSON_BLOCK_RE.search(text)
    if not m:
        return None
    try:
        data = json.loads(m.group(0))
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    mem = data.get("memory")
    if not isinstance(mem, dict):
        return None
    limits = (("subgoals", 140), ("spatial", 120), ("lesson", 100))
    out: dict[str, str] = {}
    for key, cap in limits:
        val = mem.get(key)
        if val is not None:
            s = " ".join(str(val).split())[:cap]
            if s:
                out[key] = s
    return out or None


class LiveSpine:
    """Asynchronous 3-loop generalist computer & game control spine."""

    def __init__(
        self,
        hwnd: int,
        goal: str,
        *,
        cfg: SpineConfig | None = None,
        stream: WindowStream | None = None,
        motor: MotorArbiter | None = None,
        grounder: LocalGrounder | None = None,
        brain_call: Callable[..., tuple[str, float, str]] | None = None,
        mode_detector: Callable[[tuple[int, int, int, int] | None], ControlMode] | None = None,
        calibrator: CameraCalibrator | None = None,
        calib_key: str = "",
    ) -> None:
        self.hwnd = int(hwnd)
        self.cfg = cfg or SpineConfig()
        self.state = SharedSpineState()
        self.state.goal_text = str(goal or "").strip()

        self.stream = stream or WindowStream(
            self.hwnd,
            prefer="wgc",
            include_popups=self.cfg.include_popups,
            target_fps=self.cfg.target_fps,
        )
        self.motor = motor or MotorArbiter(
            self.hwnd,
            dry_run=self.cfg.dry_run,
            allow_esc_in_game=self.cfg.allow_esc_in_game,
        )
        self.grounder = grounder or LocalGrounder(enabled=self.cfg.enable_gpu_grounding)
        self._brain_call = brain_call
        self._mode_detector = mode_detector or detect_control_mode
        if calibrator is not None:
            self._calibrator = calibrator
        else:
            key = calib_key
            if not key and self.hwnd > 0:
                try:
                    from tools import hands
                    w = hands.win_of(self.hwnd)
                    key = w.proc if w is not None and w.proc else f"hwnd_{self.hwnd}"
                except (ImportError, OSError, AttributeError, ValueError, TypeError):
                    key = f"hwnd_{self.hwnd}"
            self._calibrator = CameraCalibrator(key or "default")

        self._tracker = TemplateTracker()
        self._tracker_lock = threading.Lock()
        self._motion = MotionSensor()
        self._pid = PidAim()
        self._loop1_ready = threading.Event()

        self._stop = threading.Event()
        self._done_ev = threading.Event()
        self._threads: list[threading.Thread] = []
        self._t_start = 0.0
        self._stop_reason = ""
        self._done = False
        self._summary = ""

        # Metrics
        self._loop0_frames = 0
        self._loop1_runs = 0
        self._loop1_ms: list[float] = []
        self._loop2_calls = 0
        self._loop2_stale = 0
        self._loop2_ms: list[float] = []
        self._cost_usd = 0.0
        self._actual_model = self.cfg.model or "default"
        self._history: list[dict[str, Any]] = []
        self._executed_policy_ids: set[int] = set()
        self._turned_policy_ids: set[int] = set()
        self._seeded_policy_id: int = 0
        self._chunk_running_id: int = 0
        self._stuck_since: float = 0.0
        self._last_stuck_tap: float = 0.0
        self._brain_hold_until: float = 0.0
        self._probed_3d: bool = False
        self._probing = False
        self._approach_finished = False
        self._probe_retry = 0.0
        self._probe_attempts = 0
        self._motion_start: tuple[int, float] | None = None
        self._aspect_set: bool = False
        self._est_yaw_deg: float = 0.0
        self._est_pitch_deg: float = 0.0
        self._last_motor_rel: tuple[int, int] = (0, 0)
        self._working_memory: dict[str, str] = {"subgoals": "", "spatial": "", "lesson": ""}
        self._policy_track: dict[str, Any] | None = None
        self._last_action_outcome: str = ""
        self._ineffective_streak: int = 0

    # ------------------------------------------------------------------ lifecycle
    def start(self) -> None:
        self._stop.clear()
        self._t_start = time.monotonic()
        self.stream.start()
        self.stream.wait_frame(timeout=1.5)
        t0 = threading.Thread(target=self._loop0, name="spine-loop0", daemon=True)
        t1 = threading.Thread(target=self._loop1, name="spine-loop1", daemon=True)
        t2 = threading.Thread(target=self._loop2, name="spine-loop2", daemon=True)
        self._threads = [t0, t1, t2]
        t0.start()
        t1.start()
        if self.cfg.enable_gpu_grounding:
            self._loop1_ready.wait(timeout=1.5)
        self.state.wake_brain.set()  # initial strategic decision with fresh GPU anchors
        t2.start()

    def update_goal(self, new_goal: str) -> None:
        """Live mid-task / mid-game goal steering without restarting capture or Loop 0."""
        self.state.goal_text = str(new_goal or "").strip()
        self.motor.release_all()
        self.state.active_policy = None
        self.state.emit_interrupt("GOAL_UPDATED", {"goal": self.state.goal_text}, bump_epoch=True)

    def stop(self, reason: str = "stopped") -> None:
        if not self._stop_reason:
            self._stop_reason = reason
        self._stop.set()
        self.state.wake_brain.set()
        self.motor.emergency_stop(reason)

    def run_until_done(self) -> SpineReport:
        """Start all 3 async loops and block until goal done, Esc/focus stop, budget cap, or timeout."""
        self.start()
        try:
            deadline = self._t_start + float(self.cfg.max_duration_s)
            while not self._stop.is_set():
                if time.monotonic() >= deadline:
                    self.stop("timeout")
                    break
                time.sleep(0.05)
        finally:
            self.stop(self._stop_reason or "finished")
            for t in self._threads:
                if t.is_alive() and t is not threading.current_thread():
                    t.join(timeout=2.5)
            self.stream.stop()
            self.motor.close()
            self.grounder.close()
            self._done_ev.set()
        return self.report()

    def report(self) -> SpineReport:
        import statistics
        elapsed = max(1e-3, time.monotonic() - self._t_start) if self._t_start else 0.0
        return SpineReport(
            goal=self.state.goal_text,
            model=self._actual_model,
            stop_reason=self._stop_reason or ("done" if self._done else "running"),
            done=self._done,
            summary=self._summary,
            elapsed_s=round(elapsed, 2),
            loop0_frames=self._loop0_frames,
            loop0_fps=round(self._loop0_frames / elapsed, 1) if elapsed > 0 else 0.0,
            loop1_runs=self._loop1_runs,
            loop1_median_ms=round(statistics.median(self._loop1_ms), 1) if self._loop1_ms else 0.0,
            loop2_calls=self._loop2_calls,
            loop2_stale_dropped=self._loop2_stale,
            loop2_median_ms=round(statistics.median(self._loop2_ms), 1) if self._loop2_ms else 0.0,
            cost_usd=round(self._cost_usd, 6),
            events_sent=self.motor.events_sent,
            capture_backend=self.stream.backend,
            history=list(self._history),
        )

    def _sync_compass(self) -> None:
        rx, ry = self.motor.rel_totals()
        ddx = rx - self._last_motor_rel[0]
        ddy = ry - self._last_motor_rel[1]
        if ddx == 0 and ddy == 0:
            return
        self._last_motor_rel = (rx, ry)
        dyaw, dpitch = self._calibrator.px_to_deg(ddx, ddy)
        yaw = (self._est_yaw_deg + dyaw + 180.0) % 360.0 - 180.0
        pitch = max(-85.0, min(85.0, self._est_pitch_deg + dpitch))
        self._est_yaw_deg = yaw
        self._est_pitch_deg = pitch

    def _run_safe_3d_probe(self, pkt: FramePacket) -> None:
        cal = self._calibrator
        if cal.samples or self.cfg.dry_run:
            self._probed_3d = True
            return
        if time.monotonic() < self._probe_retry or self.state.active_policy is not None:
            return
        self._probe_retry = time.monotonic() + 0.5
        if not cal.has_good_texture(pkt.bgr):
            return
        self._probe_attempts += 1
        sent = 0.0
        yaw = self._est_yaw_deg
        for target in (60, 120, 240, 360):
            if self._stop.is_set() or self.motor.check_safety() or self._mode_detector(pkt.rect) != ControlMode.CAMERA_3D:
                return
            dx, _ = self._smooth_turn(target - sent, 0, calibrate=False)
            sent += dx
            self._stop.wait(0.105)
            after = self.stream.latest()
            if after is None or after.frame_id == pkt.frame_id:
                break
            accepted = cal.accept_probe(pkt.bgr, after.bgr, sent)
            _log.info(f"[calib] probe={sent} accepted={accepted} gain={cal.px_per_screen_x:.1f}/{cal.px_per_screen_y:.1f}")
            if accepted:
                break
        if self._mode_detector(pkt.rect) == ControlMode.CAMERA_3D:
            back, _ = self._smooth_turn(-sent, 0, calibrate=False)
            if abs(sent + back) < 1:
                self._est_yaw_deg = yaw
            self._stop.wait(0.09)
        self._probed_3d = bool(cal.samples) or self._probe_attempts >= 2
        self._probe_retry = time.monotonic() + 4

    def _smooth_turn(
        self,
        dx_px: float,
        dy_px: float,
        *,
        before_bgr: np.ndarray | None = None,
        calibrate: bool = True,
    ) -> tuple[float, float]:
        self._sync_compass()
        # Clamp single-turn pitch delta to ±45° and absolute pitch to [-65°, +65°]
        _dyaw, dpitch = self._calibrator.px_to_deg(dx_px, dy_px)
        dpitch_clamped = max(-45.0, min(45.0, dpitch))
        target_pitch = max(-65.0, min(65.0, self._est_pitch_deg + dpitch_clamped))
        allowed_dpitch = target_pitch - self._est_pitch_deg
        _unused_dx, dy_px = self._calibrator.deg_to_px(0.0, allowed_dpitch)

        if abs(dx_px) < 1.0 and abs(dy_px) < 1.0:
            return 0.0, 0.0

        start_rel = self.motor.rel_totals()
        steps = max(4, math.ceil(max(abs(dx_px), abs(dy_px)) / _MAX_REL_TICK))
        sx = dx_px / steps
        sy = dy_px / steps
        for _ in range(steps):
            if self._stop.is_set() or self.motor.check_safety():
                break
            if not self.motor.move_relative(sx, sy):
                break
            self._stop.wait(0.016)
        self._sync_compass()
        end_rel = self.motor.rel_totals()
        actual_dx = float(end_rel[0] - start_rel[0])
        actual_dy = float(end_rel[1] - start_rel[1])

        if calibrate and before_bgr is not None and not self._stop.is_set():
            self._stop.wait(0.09)
            after_pkt = self.stream.latest()
            if after_pkt is not None:
                shift = measure_visual_shift(before_bgr, after_pkt.bgr)
                expected = self._calibrator.norm_to_px(*shift[:2])
                _log.info(f"[calib] sent={actual_dx:.0f}/{actual_dy:.0f} visual={expected[0]:.0f}/{expected[1]:.0f} response={shift[2]:.2f}")
                self._calibrator.update_from_turn(before_bgr, after_pkt.bgr, actual_dx, actual_dy, shift=shift)
        return actual_dx, actual_dy

    @staticmethod
    def _small_gray(bgr: np.ndarray) -> np.ndarray:
        small = cv2.resize(bgr, (128, 72), interpolation=cv2.INTER_AREA)
        return cv2.cvtColor(small, cv2.COLOR_BGR2GRAY) if small.ndim == 3 else small

    @staticmethod
    def _center_roi_gray(bgr: np.ndarray, size: int = 48) -> np.ndarray:
        img = cv2.resize(bgr, (640, 360), interpolation=cv2.INTER_AREA) if bgr.shape[0] > 360 else bgr
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
        h, w = gray.shape[:2]
        half = size // 2
        cy, cx = h // 2, w // 2
        y1, y2 = max(0, cy - half), min(h, cy + half)
        x1, x2 = max(0, cx - half), min(w, cx + half)
        return gray[y1:y2, x1:x2]

    @staticmethod
    def _pitch_dir_label(pitch_deg: float) -> str:
        if pitch_deg <= -10.0:
            return "(AŞAĞI/YER)"
        if pitch_deg >= 10.0:
            return "(YUKARI)"
        return "(UFUK)"

    def _begin_policy_track(self, pol: PolicySpec, pkt: FramePacket) -> None:
        self._policy_track = {
            "policy_id": pol.policy_id,
            "behavior": pol.behavior.value,
            "start_gray": self._small_gray(pkt.bgr),
            "start_center_roi": self._center_roi_gray(pkt.bgr),
            "max_center_diff": 0.0,
            "max_diff": 0.0,
            "flow_sum": 0.0,
            "ticks": 0,
            "had_move": bool(pol.move_keys),
            "had_hold": bool(pol.hold_button),
        }

    def _update_interact_center_diff(self, bgr: np.ndarray) -> float:
        tr = self._policy_track
        if tr is None:
            return 0.0
        start_roi = tr.get("start_center_roi")
        if start_roi is None or start_roi.size == 0:
            return 0.0
        cur_roi = self._center_roi_gray(bgr)
        if cur_roi.shape != start_roi.shape:
            return float(tr.get("max_center_diff", 0.0))
        cdiff = float((cv2.absdiff(cur_roi, start_roi) > 18).mean())
        tr["max_center_diff"] = max(float(tr.get("max_center_diff", 0.0)), cdiff)
        return float(tr["max_center_diff"])

    def _record_policy_track(self, motion) -> None:
        tr = self._policy_track
        if tr is None or motion is None:
            return
        tr["max_diff"] = max(tr["max_diff"], float(motion.diff_frac))
        tr["flow_sum"] += float(motion.flow_mag)
        tr["ticks"] += 1

    def _finalize_policy_outcome(self, pol: PolicySpec, end_bgr: np.ndarray, elapsed_s: float) -> None:
        tr = self._policy_track
        self._policy_track = None
        if tr is None or tr["policy_id"] != pol.policy_id:
            return
        end_gray = self._small_gray(end_bgr)
        diff = cv2.absdiff(end_gray, tr["start_gray"])
        total_diff = float((diff > 18).mean())
        center = diff[22:50, 38:90]
        center_diff = float((center > 18).mean()) if center.size else total_diff
        avg_flow = tr["flow_sum"] / max(1, tr["ticks"])
        max_diff = float(tr["max_diff"])
        beh = tr["behavior"]

        if beh == ServoBehavior.INTERACT_HOLD.value and elapsed_s >= 1.0 and center_diff < 0.04 and max_diff < 0.08:
            self._ineffective_streak += 1
            self._last_action_outcome = (
                f"UYARI ({self._ineffective_streak}x): interact_hold belirgin değişim üretmedi "
                f"(merkez_diff={center_diff:.3f}, max_diff={max_diff:.3f}). Aynı eylemi tekrarlama; yaklaş veya yeniden nişan al."
            )
        elif beh == ServoBehavior.TRACK_AND_APPROACH.value and tr["had_move"] and elapsed_s >= 0.8 and avg_flow < 0.25 and total_diff < 0.05:
            self._ineffective_streak += 1
            self._last_action_outcome = (
                f"UYARI ({self._ineffective_streak}x): track_approach ilerleme üretmedi "
                f"(ort_flow={avg_flow:.2f}, toplam_diff={total_diff:.3f}). Engele takılmış olabilirsin; zıpla veya yön değiştir."
            )
        else:
            self._ineffective_streak = 0
            self._last_action_outcome = f"{beh} tamam (diff={total_diff:.3f}, merkez={center_diff:.3f}, flow={avg_flow:.2f})"

    # ------------------------------------------------------------------ Loop 0 (30-60 Hz Reflex/Servo)
    def _loop0(self) -> None:
        dt = 1.0 / max(1, int(self.cfg.target_fps))
        last_frame_id = 0
        had_focus = False
        focus_lost_since = 0.0
        while not self._stop.is_set():
            tick0 = time.monotonic()
            if self.stream.is_closed:
                self.stop("window_closed")
                break
            safety = self.motor.check_safety()
            if safety:
                if safety in ("esc_pressed", "kill_switch", "window_closed"):
                    self.state.emit_interrupt("ESC_STOP" if safety == "esc_pressed" else safety.upper(), bump_epoch=True)
                    self.stop(safety)
                    break
                # focus_lost: keys already released; stop if focus stays lost >= 0.30s after having focus
                if safety == "focus_lost" and had_focus:
                    if not focus_lost_since:
                        focus_lost_since = tick0
                    elif tick0 - focus_lost_since >= 0.30:
                        self.state.emit_interrupt("FOCUS_LOST", bump_epoch=True)
                        self.stop("focus_lost")
                        break
                self._stop.wait(0.05)
                continue
            had_focus = True
            focus_lost_since = 0.0

            pkt = self.stream.latest()
            if pkt is None:
                self._stop.wait(0.01)
                continue

            is_new_frame = pkt.frame_id != last_frame_id
            last_frame_id = pkt.frame_id
            self._loop0_frames += 1
            if not self._aspect_set and pkt.bgr is not None and pkt.bgr.ndim >= 2:
                fh, fw = pkt.bgr.shape[:2]
                if fw > 0 and fh > 0:
                    self._calibrator.set_aspect(fw, fh)
                    self._aspect_set = True

            # 1. Dual-mode mouse detection (CURSOR vs CAMERA_3D)
            mode = self._mode_detector(pkt.rect)
            if mode != self.state.control_mode:
                self.state.control_mode = mode
                self.motor.release_all()
                with self._tracker_lock:
                    self._tracker.clear()
                self._pid.reset()
                self.state.active_policy = None
                self.state.active_anchor = None
                self._policy_track = None
                self.state.emit_interrupt("MODE_FLIP", {"mode": mode.value}, bump_epoch=True)

            if mode == ControlMode.CAMERA_3D and not self._probed_3d:
                attempts = self._probe_attempts
                self._probing = True
                try:
                    self._run_safe_3d_probe(pkt)
                finally:
                    self._probing = False
                if attempts != self._probe_attempts:
                    continue

            # 2. Cheap visual motion / optical-flow / red-edge sensor
            motion = self._motion.update(pkt.bgr) if is_new_frame else None
            if motion is not None and motion.sudden_change:
                self.state.emit_interrupt("SUDDEN_CHANGE", {"diff": round(motion.diff_frac, 3), "red": round(motion.red_edge_frac, 3)})

            # 3. Execute active PolicySpec continuously
            pol = self.state.active_policy
            aim_err = (0.0, 0.0)
            tr_conf = 0.0
            tr_lost = False
            pol_status = "idle"
            pol_elapsed = 0.0

            if pol is not None:
                started = self._motion_start
                pol_elapsed = time.monotonic() - (started[1] if started and started[0] == pol.policy_id else pol.created_ts)
                if self._policy_track is None or self._policy_track["policy_id"] != pol.policy_id:
                    self._begin_policy_track(pol, pkt)
                if motion is not None:
                    self._record_policy_track(motion)
                if pol.world_epoch != self.state.world_epoch:
                    self._finalize_policy_outcome(pol, pkt.bgr, pol_elapsed)
                    self.motor.release_all()
                    self.state.active_policy = None
                    self.state.active_anchor = None
                    pol_status = "preempted"
                elif pol_elapsed >= pol.timeout_s:
                    self._finalize_policy_outcome(pol, pkt.bgr, pol_elapsed)
                    self.motor.release_all()
                    self.state.active_policy = None
                    self.state.active_anchor = None
                    pol_status = "done"
                    self.state.emit_interrupt("POLICY_DONE", {"policy_id": pol.policy_id})
                else:
                    pol_status, aim_err, tr_conf, tr_lost = self._exec_policy_tick(pol, pkt, motion, pol_elapsed)
                    if pol_status in ("done", "arrived_or_blocked", "early_stop"):
                        if pol_status != "early_stop":
                            end_pkt = self.stream.latest() or pkt
                            self._finalize_policy_outcome(pol, end_pkt.bgr, pol_elapsed)
                        self.motor.release_all()
                        self.state.active_policy = None
                        self.state.active_anchor = None
                        if pol_status == "done" and pol.done_after and not tr_lost and not self._stop.is_set():
                            self._done = True
                            self._summary = pol.done_summary or pol.goal_text or "Hedef tamamlandı."
                            self.stop("done")
                            break
                        if pol_status == "done":
                            self.state.emit_interrupt("POLICY_DONE", {"policy_id": pol.policy_id})
            else:
                self.motor.set_held_keys(())
                self.motor.set_held_buttons(())
                self._stuck_since = 0.0
                self._policy_track = None

            self._sync_compass()
            elapsed_total = max(1e-3, time.monotonic() - self._t_start)
            hk, hb = self.motor.held_state()
            self.state.telemetry = ReflexTelemetry(
                fps=round(self._loop0_frames / elapsed_total, 1),
                frames=self._loop0_frames,
                control_mode=self.state.control_mode,
                aim_err_norm=(round(aim_err[0], 3), round(aim_err[1], 3)),
                flow_mag=round(motion.flow_mag, 3) if motion else self.state.telemetry.flow_mag,
                diff_frac=round(motion.diff_frac, 3) if motion else self.state.telemetry.diff_frac,
                red_edge_frac=round(motion.red_edge_frac, 3) if motion else self.state.telemetry.red_edge_frac,
                stuck_s=round(time.monotonic() - self._stuck_since, 2) if self._stuck_since else 0.0,
                tracker_conf=round(tr_conf, 3),
                tracker_lost=tr_lost,
                held_keys=hk,
                held_buttons=hb,
                policy_elapsed_s=round(pol_elapsed, 2),
                policy_id=pol.policy_id if pol else 0,
                policy_status=pol_status,
                est_yaw_deg=round(self._est_yaw_deg, 1),
                est_pitch_deg=round(self._est_pitch_deg, 1),
                px_per_screen_x=round(self._calibrator.px_per_screen_x, 1),
                px_per_screen_y=round(self._calibrator.px_per_screen_y, 1),
                last_action_outcome=self._last_action_outcome,
            )

            rem = dt - (time.monotonic() - tick0)
            if rem > 0:
                self._stop.wait(rem)

    def _resolve_target_bbox(self, pol: PolicySpec) -> tuple[float, float, float, float] | None:
        if pol.target_anchor_id:
            for a in self.state.scene_elements:
                if a.anchor_id == pol.target_anchor_id:
                    return a.bbox_norm
        if pol.target_label:
            needle = pol.target_label.casefold()
            for a in self.state.scene_elements:
                if needle in a.label.casefold():
                    return a.bbox_norm
        if self.state.active_anchor is not None and self.state.active_anchor.world_epoch == self.state.world_epoch:
            return self.state.active_anchor.bbox_norm
        return pol.target_bbox_norm

    def _exec_policy_tick(
        self,
        pol: PolicySpec,
        pkt: FramePacket,
        motion,
        pol_elapsed: float = 0.0,
    ) -> tuple[str, tuple[float, float], float, bool]:
        beh = pol.behavior
        mode = self.state.control_mode
        if beh == ServoBehavior.IDLE:
            self.motor.set_held_keys(())
            self.motor.set_held_buttons(())
            return "idle", (0.0, 0.0), 0.0, False

        if beh == ServoBehavior.CLICK_ANCHOR:
            if pol.policy_id in self._executed_policy_ids:
                return "done", (0.0, 0.0), 1.0, False
            if mode == ControlMode.CAMERA_3D:
                # Never send absolute cursor warps in 3D mouse-grab mode; emit crosshair button tap instead
                self.motor.set_held_buttons([pol.click_button])
                self._stop.wait(0.04)
                self.motor.set_held_buttons(())
                self._executed_policy_ids.add(pol.policy_id)
                return "done", (0.0, 0.0), 1.0, False
            bbox = self._resolve_target_bbox(pol)
            if bbox is None:
                return "done", (0.0, 0.0), 0.0, True
            cx = 0.5 * (bbox[0] + bbox[2])
            cy = 0.5 * (bbox[1] + bbox[3])
            l, t, r, b = pkt.rect
            dx = int(round(l + cx * max(1, r - l)))
            dy = int(round(t + cy * max(1, b - t)))
            self.motor.click_desktop(dx, dy, button=pol.click_button, double=pol.double_click, focus_settle_s=0.14)
            if pol.type_text and not self._stop.is_set():
                self.motor.type_unicode(pol.type_text, press_enter=pol.press_enter)
            self._executed_policy_ids.add(pol.policy_id)
            return "done", (0.0, 0.0), 1.0, False

        if beh == ServoBehavior.AIM_AT:
            if pol.policy_id not in self._turned_policy_ids:
                self._turned_policy_ids.add(pol.policy_id)
                if mode == ControlMode.CAMERA_3D and pol.aim_at_norm is not None:
                    ax, ay = pol.aim_at_norm
                    dx_px, dy_px = self._calibrator.norm_to_px(ax - 0.5, ay - 0.5)
                    self._smooth_turn(dx_px, dy_px, before_bgr=pkt.bgr, calibrate=True)
            return "done", (0.0, 0.0), 1.0, False

        if beh == ServoBehavior.EXPLORE_SCAN:
            if mode == ControlMode.CAMERA_3D and pol.policy_id not in self._turned_policy_ids:
                self._turned_policy_ids.add(pol.policy_id)
                if pol.turn_yaw_deg or pol.turn_pitch_deg:
                    yaw_deg, pitch_deg = pol.turn_yaw_deg, pol.turn_pitch_deg
                elif pol.yaw_rate_px or pol.pitch_rate_px:
                    yaw_deg = max(-75.0, min(75.0, pol.yaw_rate_px * 2.5))
                    pitch_deg = max(-30.0, min(30.0, -pol.pitch_rate_px * 1.5))
                elif not pol.move_keys:
                    yaw_deg, pitch_deg = 45.0, 0.0
                else:
                    yaw_deg, pitch_deg = 0.0, 0.0
                if yaw_deg or pitch_deg:
                    dx_px, dy_px = self._calibrator.deg_to_px(yaw_deg, pitch_deg)
                    self._smooth_turn(dx_px, dy_px, before_bgr=pkt.bgr, calibrate=not pol.move_keys)
                    if pol.move_keys:
                        self._motion_start = (pol.policy_id, time.monotonic())
            if not pol.move_keys:
                return "done", (0.0, 0.0), 1.0, False
            self.motor.set_held_keys(pol.move_keys)
            self.motor.set_held_buttons(())
            if self._check_stuck(pol, motion) == "arrived_or_blocked":
                return "arrived_or_blocked", (0.0, 0.0), 0.0, False
            return "active", (0.0, 0.0), 0.0, False

        if beh == ServoBehavior.ACTION_CHUNK:
            if pol.policy_id in self._executed_policy_ids:
                return "done", (0.0, 0.0), 1.0, False
            self._executed_policy_ids.add(pol.policy_id)
            try:
                for step in pol.action_chunk:
                    if self._stop.is_set() or self.motor.check_safety():
                        break
                    if "key" in step:
                        self.motor.tap_key(str(step["key"]), float(step.get("sec", 0.05)))
                    elif "hold" in step:
                        self.motor.set_held_keys([str(step["hold"])])
                        dur = max(0.02, min(4.0, float(step.get("sec", 0.3))))
                        end_t = time.monotonic() + dur
                        while time.monotonic() < end_t and not self._stop.is_set():
                            if self.motor.check_safety():
                                break
                            self._stop.wait(min(0.02, max(0.0, end_t - time.monotonic())))
                        self.motor.set_held_keys(())
                    elif "move" in step and isinstance(step["move"], (list, tuple)) and len(step["move"]) == 2:
                        mx, my = float(step["move"][0]), float(step["move"][1])
                        n_sub = max(1, int(max(abs(mx), abs(my)) // 25) + 1)
                        for _ in range(n_sub):
                            if self._stop.is_set() or self.motor.check_safety():
                                break
                            self.motor.move_relative(mx / n_sub, my / n_sub)
                            self._stop.wait(0.016)
                    elif "text" in step:
                        self.motor.type_unicode(str(step["text"]), press_enter=bool(step.get("enter")))
                    elif "wait" in step:
                        dur = max(0.01, min(3.0, float(step["wait"])))
                        end_t = time.monotonic() + dur
                        while time.monotonic() < end_t and not self._stop.is_set():
                            if self.motor.check_safety():
                                break
                            self._stop.wait(min(0.02, max(0.0, end_t - time.monotonic())))
            finally:
                self.motor.release_all()
            return "done", (0.0, 0.0), 1.0, False

        # CAMERA_3D: never run 2D TemplateTracker + PidAim continuous camera pull during walking/interacting.
        # Perform at most one calibrated _smooth_turn on the first tick, then keep the camera steady.
        if mode == ControlMode.CAMERA_3D and beh in (ServoBehavior.INTERACT_HOLD, ServoBehavior.TRACK_AND_APPROACH):
            if pol.policy_id not in self._turned_policy_ids:
                self._turned_policy_ids.add(pol.policy_id)
                self._approach_finished = False
                self._stuck_since = 0.0
                aim_xy = pol.aim_at_norm
                if aim_xy is None and (pol.target_bbox_norm is not None or pol.target_anchor_id or pol.target_label):
                    bbox = self._resolve_target_bbox(pol)
                    if bbox is not None:
                        aim_xy = (0.5 * (bbox[0] + bbox[2]), 0.5 * (bbox[1] + bbox[3]))
                if aim_xy is not None:
                    dx_px, dy_px = self._calibrator.norm_to_px(aim_xy[0] - 0.5, aim_xy[1] - 0.5)
                    self._smooth_turn(dx_px, dy_px, before_bgr=pkt.bgr, calibrate=True)
                    if self._stop.is_set() or self.motor.check_safety() or self._mode_detector(pkt.rect) != mode:
                        return "early_stop", (0.0, 0.0), 0.0, True
                    self._motion_start = (pol.policy_id, time.monotonic())
                    pol_elapsed = 0.0
                    post_pkt = self.stream.latest() or pkt
                    if self._policy_track is not None and self._policy_track["policy_id"] == pol.policy_id:
                        self._policy_track["start_gray"] = self._small_gray(post_pkt.bgr)
                        self._policy_track["start_center_roi"] = self._center_roi_gray(post_pkt.bgr)
                        self._policy_track["max_center_diff"] = 0.0

            if beh == ServoBehavior.INTERACT_HOLD:
                # Always keep space released during INTERACT_HOLD
                keys = tuple(k for k in pol.move_keys if k != "space")
                # Combined approach and hold: stop translation on low flow or
                # at the bounded approach deadline, keep the requested button.
                if keys and pol.hold_button and not self._approach_finished:
                    if motion is not None:
                        if motion.flow_mag >= 0.25:
                            self._stuck_since = 0.0
                        elif not self._stuck_since:
                            self._stuck_since = time.monotonic()
                    stalled = self._stuck_since and time.monotonic() - self._stuck_since >= 0.35
                    if stalled or pol_elapsed >= min(1.25, pol.timeout_s / 2):
                        self._approach_finished = True
                        self._stuck_since = 0.0
                        _log.info(f"[approach] stopped at {pol_elapsed:.2f}s low_flow={bool(stalled)}")
                self.motor.set_held_keys(() if self._approach_finished else keys)
                self.motor.set_held_buttons([pol.hold_button] if pol.hold_button else ())
                if motion is not None:
                    max_cdiff = self._update_interact_center_diff(pkt.bgr)
                    if not keys and pol_elapsed >= 1.1 and max_cdiff < 0.025:
                        self.motor.release_all()
                        self._ineffective_streak += 1
                        self._last_action_outcome = (
                            "UYARI: interact_hold etkileşim menzil dışında veya etkisiz — "
                            "hedefe 1 adım daha yaklaş veya yeniden nişan al"
                        )
                        self._policy_track = None
                        self.state.emit_interrupt(
                            "INTERACT_NO_EFFECT",
                            {"center_diff": round(max_cdiff, 4), "elapsed_s": round(pol_elapsed, 2)},
                        )
                        return "early_stop", (0.0, 0.0), 1.0, False
                if motion is not None and pol.stop_condition == "change_spike" and motion.diff_frac >= 0.20:
                    return "done", (0.0, 0.0), 1.0, False
                return "active", (0.0, 0.0), 1.0, False

            self.motor.set_held_keys(pol.move_keys)
            self.motor.set_held_buttons(())
            if motion is not None and pol.stop_condition == "change_spike" and motion.diff_frac >= 0.20:
                return "done", (0.0, 0.0), 1.0, False
            if self._check_stuck(pol, motion) == "arrived_or_blocked":
                return "arrived_or_blocked", (0.0, 0.0), 1.0, False
            return "active", (0.0, 0.0), 1.0, False

        # Non-3D: INTERACT_HOLD or aim-only TRACK_AND_APPROACH without an explicit target keeps steady
        if (
            beh in (ServoBehavior.INTERACT_HOLD, ServoBehavior.TRACK_AND_APPROACH)
            and pol.target_bbox_norm is None
            and pol.target_label is None
        ):
            self.motor.set_held_keys(pol.move_keys)
            if beh == ServoBehavior.INTERACT_HOLD and pol.hold_button:
                self.motor.set_held_buttons([pol.hold_button])
            else:
                self.motor.set_held_buttons(())
            if motion is not None and pol.stop_condition == "change_spike" and motion.diff_frac >= 0.20:
                return "done", (0.0, 0.0), 1.0, False
            self._check_stuck(pol, motion)
            return "active", (0.0, 0.0), 1.0, False

        # TRACK_AND_APPROACH or INTERACT_HOLD: seed/update visual tracker + PID aim + holds
        if self._seeded_policy_id != pol.policy_id:
            bbox = self._resolve_target_bbox(pol)
            if bbox is not None:
                with self._tracker_lock:
                    self._tracker.seed(pkt.bgr, bbox, epoch=pol.world_epoch, ts=pkt.ts)
                self._pid.reset()
            self._seeded_policy_id = pol.policy_id

        with self._tracker_lock:
            tr = self._tracker.update(pkt.bgr, epoch=pol.world_epoch, ts=pkt.ts)
        aim_err = (0.0, 0.0)
        conf = tr.confidence if tr else 0.0
        lost = bool(tr.lost) if tr else False

        if tr is not None and not tr.lost:
            tcx = 0.5 * (tr.bbox_norm[0] + tr.bbox_norm[2])
            tcy = 0.5 * (tr.bbox_norm[1] + tr.bbox_norm[3])
            aim_err = (tcx - 0.5, tcy - 0.5)
            if mode == ControlMode.CAMERA_3D:
                if beh != ServoBehavior.INTERACT_HOLD or abs(tcx - 0.5) > 0.06 or abs(tcy - 0.5) > 0.06:
                    dx, dy = self._pid.step((tcx, tcy))
                    if (self._est_pitch_deg >= 65.0 and dy > 0) or (self._est_pitch_deg <= -65.0 and dy < 0):
                        dy = 0.0
                    if dx or dy:
                        self.motor.move_relative(dx, dy)
        elif lost and pol.stop_condition == "target_gone":
            self.state.emit_interrupt("TARGET_LOST", {"policy_id": pol.policy_id})
            return "done", aim_err, conf, True

        self.motor.set_held_keys(pol.move_keys)
        if beh == ServoBehavior.INTERACT_HOLD and pol.hold_button:
            self.motor.set_held_buttons([pol.hold_button])
        else:
            self.motor.set_held_buttons(())

        if motion is not None and pol.stop_condition == "change_spike" and motion.diff_frac >= 0.20:
            return "done", aim_err, conf, lost

        self._check_stuck(pol, motion)
        return "active", aim_err, conf, lost

    def _check_stuck(self, pol: PolicySpec, motion) -> str | None:
        if not pol.move_keys or motion is None:
            self._stuck_since = 0.0
            return None
        now = time.monotonic()
        if motion.flow_mag < 0.25:
            if not self._stuck_since:
                self._stuck_since = now
                return None
            stuck_dur = now - self._stuck_since
            if self.state.control_mode == ControlMode.CAMERA_3D:
                if stuck_dur < 0.45:
                    return None
                if not pol.on_stuck_keys:
                    # Never blind-jump in 3D: stop walking and wake Loop 2 immediately.
                    self._stuck_since = 0.0
                    self.motor.release_all()
                    self.state.emit_interrupt(
                        "ARRIVED_OR_BLOCKED",
                        {"flow_mag": round(motion.flow_mag, 3), "stuck_s": round(stuck_dur, 2)},
                    )
                    return "arrived_or_blocked"
                if now - self._last_stuck_tap >= 0.9:
                    self._last_stuck_tap = now
                    for k in pol.on_stuck_keys:
                        self.motor.tap_key(k, 0.06)
                    # Wait >= 0.45s for landing settle before sending a frame to Loop 2.
                    settle_end = time.monotonic() + 0.45
                    self._brain_hold_until = settle_end
                    while time.monotonic() < settle_end and not self._stop.is_set():
                        if self.motor.check_safety():
                            break
                        self._stop.wait(min(0.02, max(0.0, settle_end - time.monotonic())))
                    self.state.emit_interrupt(
                        "STUCK_MOTION",
                        {"flow_mag": round(motion.flow_mag, 3), "stuck_s": round(stuck_dur, 2)},
                    )
                    self._stuck_since = time.monotonic()
                return None
            if stuck_dur >= 0.85:
                if pol.on_stuck_keys and now - self._last_stuck_tap >= 0.9:
                    self._last_stuck_tap = now
                    for k in pol.on_stuck_keys:
                        self.motor.tap_key(k, 0.06)
                self.state.emit_interrupt(
                    "STUCK_MOTION",
                    {"flow_mag": round(motion.flow_mag, 3), "stuck_s": round(stuck_dur, 2)},
                )
                self._stuck_since = now  # re-arm
        else:
            self._stuck_since = 0.0
        return None

    # ------------------------------------------------------------------ Loop 1 (2-5 Hz Local GPU Grounding)
    def _loop1(self) -> None:
        period = 1.0 / max(0.5, float(self.cfg.ground_hz))
        last_ocr_epoch = -1
        last_ocr_ts = 0.0
        while not self._stop.is_set():
            t0 = time.monotonic()
            pkt = self.stream.latest()
            if pkt is not None and self.cfg.enable_gpu_grounding:
                mode = self.state.control_mode
                ep = self.state.world_epoch
                if mode == ControlMode.CURSOR:
                    want_ocr = (
                        self.cfg.enable_ocr_in_cursor
                        and (ep != last_ocr_epoch or (t0 - last_ocr_ts >= 2.0 and self.state.telemetry.diff_frac >= 0.02))
                    )
                    modes = ("icon", "ocr") if want_ocr else ("icon",)
                    if want_ocr:
                        last_ocr_epoch = ep
                        last_ocr_ts = t0
                else:
                    pol = self.state.active_policy
                    if pol is None or not pol.target_label:
                        self.state.scene_elements = ()
                        self._loop1_ready.set()
                        self._stop.wait(period)
                        continue
                    modes = ("object", "icon")
                try:
                    req_ep = self.state.world_epoch
                    anchors = self.grounder.detect(
                        pkt.bgr,
                        modes=modes,
                        frame_ts=pkt.ts,
                        world_epoch=req_ep,
                    )
                    self._loop1_runs += 1
                    if self.grounder.last_ms > 0:
                        self._loop1_ms.append(self.grounder.last_ms)
                    if self.state.world_epoch != req_ep:
                        continue
                    self.state.scene_elements = anchors
                    # Re-anchor Loop 0 tracker by semantic label + spatial proximity (never volatile re-numbered anchor_id)
                    pol = self.state.active_policy
                    if pol is not None and pol.world_epoch == req_ep and pol.target_label:
                        needle = pol.target_label.casefold()
                        cands = [a for a in anchors if needle in a.label.casefold()]
                        if cands:
                            ref_box = self.state.active_anchor.bbox_norm if self.state.active_anchor else pol.target_bbox_norm
                            if ref_box is not None:
                                rcx, rcy = 0.5 * (ref_box[0] + ref_box[2]), 0.5 * (ref_box[1] + ref_box[3])
                                match = min(cands, key=lambda a: (a.center[0] - rcx) ** 2 + (a.center[1] - rcy) ** 2)
                            else:
                                match = cands[0]
                            self.state.active_anchor = match
                            if mode != ControlMode.CAMERA_3D:
                                with self._tracker_lock:
                                    self._tracker.seed(pkt.bgr, match.bbox_norm, epoch=req_ep, ts=pkt.ts)
                    self._loop1_ready.set()
                except (OSError, RuntimeError, ValueError, TypeError):
                    _swallowed()
            rem = period - (time.monotonic() - t0)
            if rem > 0:
                self._stop.wait(rem)

    # ------------------------------------------------------------------ Loop 2 (Event-driven Cloud Brain)
    def _loop2(self) -> None:
        while not self._stop.is_set():
            self.state.wake_brain.wait(timeout=self.cfg.brain_heartbeat_s)
            self.state.wake_brain.clear()
            if self._stop.is_set():
                break
            if self._loop2_calls >= self.cfg.max_brain_calls:
                self.stop("max_brain_calls")
                break
            if self.cfg.max_usd > 0 and self._cost_usd >= self.cfg.max_usd:
                self.stop(f"budget_cap_${self._cost_usd:.4f}")
                break

            # A wake queued during inference belongs to the old frame. In 3D, wait
            # for the motor outcome instead of planning from a pre-turn image.
            if self.state.control_mode == ControlMode.CAMERA_3D:
                while not self._stop.is_set() and self.state.control_mode == ControlMode.CAMERA_3D:
                    active = self.state.active_policy
                    if not self._probing and (active is None or active.world_epoch != self.state.world_epoch):
                        break
                    self._stop.wait(0.015)
                self.state.wake_brain.clear()
                self._stop.wait(0.08)

            while self._brain_hold_until > time.monotonic() and not self._stop.is_set():
                self._stop.wait(min(0.05, max(0.0, self._brain_hold_until - time.monotonic())))
            if self._stop.is_set():
                break

            pkt = self.stream.latest()
            if pkt is None:
                continue
            if not self.motor.is_focused() and (time.monotonic() - self._t_start) > 0.5:
                self._stop.wait(0.1)
                continue

            req_epoch = self.state.world_epoch
            anchors = self.state.scene_elements
            tel = self.state.telemetry
            intr = self.state.last_interrupt

            jpeg, jw, jh = render_som_jpeg(
                pkt.bgr,
                anchors,
                long_edge=self.cfg.som_long_edge,
                quality=self.cfg.jpeg_quality,
                crosshair=(tel.control_mode == ControlMode.CAMERA_3D),
            )
            b64 = encode_b64(jpeg)
            recent_hist = "\n".join(
                f"#{h['step']}: {h['behavior']} ({h['thought'][:80]})" for h in self._history[-5:]
            ) or "(ilk adım)"
            mem_parts = [f"{k}={v}" for k, v in self._working_memory.items() if v]
            mem_line = " | ".join(mem_parts) if mem_parts else "(henüz yok)"
            outcome_line = self._last_action_outcome or "(yok)"
            user_text = (
                f"HEDEF: {self.state.goal_text}\n"
                f"MOD: {tel.control_mode.value} | EKRAN: {jw}x{jh} | FPS: {tel.fps} | "
                f"SON OLAY: {intr.reason if intr else 'start'} {intr.metrics if intr else {}}\n"
                f"PUSULA: Δyaw={tel.est_yaw_deg:+.1f}° Δpitch={tel.est_pitch_deg:+.1f}° {self._pitch_dir_label(tel.est_pitch_deg)} "
                f"(oturum göreli, kalib={tel.px_per_screen_x:.0f}/{tel.px_per_screen_y:.0f} px/ekran)\n"
                f"ÇALIŞMA BELLEĞİ: {mem_line}\n"
                f"SON EYLEM SONUCU: {outcome_line}\n"
                f"TELEMETRİ: flow={tel.flow_mag} diff={tel.diff_frac} red_edge={tel.red_edge_frac} "
                f"stuck_s={tel.stuck_s} tracker_conf={tel.tracker_conf} lost={tel.tracker_lost} "
                f"held={tel.held_keys}/{tel.held_buttons}\n"
                f"YEREL GPU ÇAPALARI:\n{format_anchor_table(anchors)}\n"
                f"SON ADIMLAR:\n{recent_hist}"
            )

            t0 = time.perf_counter()
            try:
                raw_text, call_usd, used_model = self._invoke_brain(user_text, b64)
            except (OSError, RuntimeError, ValueError, TypeError, KeyError, AttributeError) as exc:
                self._history.append({"step": self._loop2_calls + 1, "behavior": "error", "thought": f"{type(exc).__name__}: {exc}"[:180]})
                if len(self._history) >= 3 and all(h["behavior"] == "error" for h in self._history[-3:]):
                    self.stop(f"brain_error:{type(exc).__name__}")
                    break
                continue

            ms = (time.perf_counter() - t0) * 1000.0
            self._loop2_calls += 1
            self._loop2_ms.append(ms)
            self._cost_usd += call_usd
            if used_model:
                self._actual_model = used_model
            if self._stop.is_set():
                break

            # Reject stale policy if world_epoch moved while cloud was thinking
            if self.state.world_epoch != req_epoch:
                self._loop2_stale += 1
                self.state.wake_brain.set()  # immediately replan on fresh state
                continue

            mem_upd = parse_memory_json(raw_text)
            if mem_upd:
                self._working_memory.update(mem_upd)

            pid = self.state.next_policy_id()
            pol, done, summary, thought = parse_policy_json(
                raw_text, policy_id=pid, world_epoch=req_epoch, goal_text=self.state.goal_text
            )
            self._history.append({
                "step": self._loop2_calls,
                "ms": round(ms, 1),
                "usd": round(call_usd, 6),
                "behavior": "done" if done else (pol.behavior.value if pol else "parse_err"),
                "thought": thought,
            })
            beh_label = "done" if done else (pol.behavior.value if pol else "parse_err")
            aim_s = f"({pol.aim_at_norm[0]:.2f},{pol.aim_at_norm[1]:.2f})" if (pol and pol.aim_at_norm) else "-"
            yaw_s = f"{pol.turn_yaw_deg:+.0f}" if (pol and pol.turn_yaw_deg) else "0"
            mem_s = ";".join(f"{k}={v}" for k, v in self._working_memory.items() if v)
            _log.info(
                f"step={self._loop2_calls} beh={beh_label} ms={ms:.0f} usd={call_usd:.5f} model={self._actual_model} "
                f"yaw={self._est_yaw_deg:+.1f} pitch={self._est_pitch_deg:+.1f} "
                f"calib={self._calibrator.px_per_screen_x:.0f}/{self._calibrator.px_per_screen_y:.0f} "
                f"aim={aim_s} turn={yaw_s} mem=[{mem_s[:140]}] out=[{self._last_action_outcome[:90]}] "
                f"thought={thought[:100]!r}"
            )
            if done:
                self._done = True
                self._summary = summary or "Hedef tamamlandı."
                self.stop("done")
                break
            if pol is not None:
                if not self.state.install_policy(pol, require_epoch=req_epoch):
                    self._loop2_stale += 1
                    self.state.wake_brain.set()

    def _invoke_brain(self, user_text: str, b64_jpeg: str) -> tuple[str, float, str]:
        if self._brain_call is not None:
            return self._brain_call(user_text, b64_jpeg)

        from core import llm_gateway, model_policy
        from core.play.session import usage_cost

        msgs = [
            {"role": "system", "content": BRAIN_SYSTEM_PROMPT},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": user_text},
                    {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64_jpeg}"}},
                ],
            },
        ]
        kw: dict[str, Any] = {"messages": msgs, "max_tokens": 1024, "timeout": 20.0}
        if self.cfg.model:
            kw["model"] = self.cfg.model
        resp = llm_gateway.create(self.cfg.purpose, **kw)
        content = str(resp.choices[0].message.content or "")
        served = getattr(llm_gateway, "last_served", lambda: None)()
        resp_model = str(getattr(resp, "model", "") or "")
        req_prov, _, req_mod = self.cfg.model.partition(":") if ":" in self.cfg.model else ("", "", self.cfg.model)
        if isinstance(served, tuple) and len(served) == 2 and served[0] and served[1]:
            used_provider, used_model = str(served[0]), str(served[1])
        elif resp_model:
            used_provider = model_policy.infer_provider(resp_model) or req_prov or "deploy"
            used_model = resp_model
        else:
            used_provider = req_prov or "deploy"
            used_model = req_mod
        price = model_policy.price_for(used_provider, used_model)
        if not price and "claude" in used_model.lower():
            price = (
                model_policy.price_for("bedrock", f"eu.anthropic.{used_model}")
                or model_policy.price_for("anthropic", used_model)
                or llm_gateway._dearest_claude_price()
            )
        usd = usage_cost(getattr(resp, "usage", None), price)
        model_label = f"{used_provider}:{used_model}" if used_provider and ":" not in used_model else used_model
        return content, usd, model_label
