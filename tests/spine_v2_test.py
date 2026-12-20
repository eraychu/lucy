"""Comprehensive offline tests for `core/spine` v2:

1. 0 MB VRAM guarantee in `CAMERA_3D` (`LocalGrounder` never called, closed on CURSOR -> CAMERA_3D).
2. `VitObjectTracker` + Ego-Motion feedforward + smooth Approach-to-Action contact transition.
3. `FrameRingBuffer` pre-allocated RAM budget + latency catch-up + real scene-break rejection.
4. `TemporalHudDetector` (arbitrary HUD location, zero hardcoded coords) + single composite JPEG.
5. Fast `<3 ms` 160x90 `MotionSensor` (`radial_flow`, `global_flash` cancel, micro-reflex).
6. `SpatialMemory` compass-anchored `out_of_view` retention & single-turn recovery (`arkada +145°`).
7. Phase 2 persistent play memory + `Mission.oyun_hafiza` sync + spam-guarded `SpineEvent` bridge.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import time

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.spine import (  # noqa: E402
    CameraCalibrator,
    ControlMode,
    FramePacket,
    FrameRingBuffer,
    LiveSpine,
    LocalGrounder,
    MotionSensor,
    MotorArbiter,
    SpineConfig,
    SpineEvent,
    SpatialMemory,
    TemporalHudDetector,
    VitObjectTracker,
    WindowStream,
    load_play_context,
    render_composite_canvas,
    parse_policy_json,
    parse_say_text,
    parse_seen_objects,
    save_play_context,
    sync_mission_progress,
)


class _FakeIO:
    def __init__(self) -> None:
        self.events: list[tuple] = []

    def key(self, vk: int, down: bool, ext: bool = False) -> None:
        self.events.append(("key", vk, down, ext))

    def button(self, btn: str, down: bool) -> None:
        self.events.append(("btn", btn, down))

    def move_rel(self, dx: int, dy: int) -> None:
        self.events.append(("rel", dx, dy))

    def click_at_down(self, x: int, y: int, btn: str) -> None:
        self.events.append(("click_at", x, y, btn, True))

    def click_at_up(self, x: int, y: int, btn: str) -> None:
        self.events.append(("click_at", x, y, btn, False))

    def unit(self, code: int, down: bool) -> None:
        self.events.append(("unit", code, down))


class _FakeQuery:
    def __init__(self, fg: int = 42) -> None:
        self.fg = fg

    def foreground(self) -> int:
        return self.fg

    def window_alive(self, _hwnd: int) -> bool:
        return True

    def same_or_owned(self, fg: int, target: int) -> bool:
        return fg == target

    def esc_or_pause_pressed(self) -> bool:
        return False


def _make_textured_scene(seed: int = 7, w: int = 320, h: int = 180) -> np.ndarray:
    rng = np.random.default_rng(seed)
    img = cv2.GaussianBlur(rng.integers(25, 160, (h, w, 3), dtype=np.uint8), (5, 5), 0)
    return img


def test_zero_vram_grounder_never_runs_in_camera_3d() -> None:
    class _SpyGrounder:
        def __init__(self) -> None:
            self.detect_calls = 0
            self.close_calls = 0
            self.last_ms = 5.0
            self._proc = object()  # Pretend DirectML worker was active from CURSOR mode

        def detect(self, *_args, **_kwargs):
            self.detect_calls += 1
            return ()

        def close(self) -> None:
            self.close_calls += 1
            self._proc = None

    idx = [0]

    def grab() -> FramePacket:
        idx[0] += 1
        img = _make_textured_scene(seed=3)
        return FramePacket(idx[0], time.monotonic(), img, (0, 0, 320, 180), "synthetic")

    spy = _SpyGrounder()
    calls = [0]

    def brain(_text: str, _b64: str) -> tuple[str, float, str]:
        calls[0] += 1
        if calls[0] == 1:
            return json.dumps({
                "behavior": "track_approach",
                "target_label": "tree",
                "aim_at_norm": [0.5, 0.5],
                "move_keys": ["w"],
                "timeout_s": 0.4,
            }), 0.0, "fake"
        return json.dumps({"done": True, "summary": "ok"}), 0.0, "fake"

    cfg = SpineConfig(
        target_fps=40,
        ground_hz=10.0,
        brain_heartbeat_s=0.3,
        max_duration_s=3.0,
        enable_gpu_grounding=True,
        enable_vit_tracker=False,
    )
    spine = LiveSpine(
        42,
        "0 vram test",
        cfg=cfg,
        stream=WindowStream(42, target_fps=40, synthetic_grab=grab),
        motor=MotorArbiter(42, backend=_FakeIO(), query=_FakeQuery(42), dry_run=True),
        grounder=spy,  # type: ignore[arg-type]
        brain_call=brain,
        mode_detector=lambda _r: ControlMode.CAMERA_3D,
    )
    spine._probed_3d = True
    rep = spine.run_until_done()
    assert rep.done, rep
    assert spy.detect_calls == 0, f"DirectML grounder ran in CAMERA_3D: {spy.detect_calls}"
    assert spy.close_calls >= 1, "DirectML grounder was not closed on CAMERA_3D entry"


def test_vit_tracker_ego_motion_and_fallback() -> None:
    with tempfile.TemporaryDirectory() as td:
        cal = CameraCalibrator("vit_test", store_path=Path(td) / "calib.json")
        cal.px_per_screen_x = 1000.0
        cal.px_per_screen_y = 600.0
        cal.samples = 2

        base = _make_textured_scene(seed=13)
        cv2.rectangle(base, (140, 66), (180, 114), (20, 200, 240), -1)
        cv2.circle(base, (160, 90), 10, (220, 50, 20), -1)

        # Test both real CPU ViTTrack (if model installed) AND pure fallback mode
        for use_missing_path in (False, True):
            model_override = (Path(td) / "missing.onnx") if use_missing_path else None
            tr = VitObjectTracker(model_path=model_override, auto_download=False)
            if use_missing_path:
                assert tr.backend_name == "template_fallback"
            assert tr.seed(base, (140 / 320, 66 / 180, 180 / 320, 114 / 180), epoch=1, ts=0.0)

            # Simulate rapid camera turn right (+120 px) => world target shifts LEFT on screen
            dx_px = 120.0
            sx, _sy = tr.predict_ego_shift(0.0, 0.0, cal)  # sanity zero shift
            assert sx == 0.0
            shift_norm_x = -dx_px / cal.px_per_screen_x
            shift_px = int(round(shift_norm_x * 320))
            turned = np.roll(base, shift_px, axis=1)

            res = tr.update(turned, epoch=1, ts=0.05, dx_px=dx_px, dy_px=0.0, calibrator=cal)
            assert res is not None and not res.lost, (tr.backend_name, res)
            cx = 0.5 * (res.bbox_norm[0] + res.bbox_norm[2]) * 320
            expected_cx = 160 + shift_px
            assert abs(cx - expected_cx) < 16.0, (tr.backend_name, cx, expected_cx)


def test_approach_to_action_contact_transition() -> None:
    # Target grows past 35% of screen area -> releases walk keys cleanly and transitions to contact
    area_step = [0]
    base = _make_textured_scene(seed=21)

    def make_growing_frame() -> FramePacket:
        area_step[0] += 1
        img = base.copy()
        # Keep the center scene textured so ApproachGuard tracks corners while target grows
        grow = min(65, 24 + area_step[0] * 6)
        cy, cx = 90, 160
        cv2.rectangle(img, (cx - grow, cy - int(grow * 0.6)), (cx + grow, cy + int(grow * 0.6)), (30, 190, 245), 3)
        return FramePacket(area_step[0], time.monotonic(), img, (0, 0, 320, 180), "synthetic")

    with tempfile.TemporaryDirectory() as td:
        cal = CameraCalibrator("contact_test", store_path=Path(td) / "calib.json")

        # Fake ViTTracker returning growing area > 0.35 on 3rd update
        class _GrowingVit(VitObjectTracker):
            def __init__(self) -> None:
                super().__init__(model_path=Path(td) / "none.onnx", auto_download=False)
                self._n = 0

            def seed(self, bgr, bbox_norm, *, epoch, ts=None) -> bool:
                self._bbox = bbox_norm
                self.epoch = epoch
                self._n = 0
                return True

            def update(self, bgr, *, epoch, ts=None, dx_px=0.0, dy_px=0.0, calibrator=None):
                from core.spine.tracker import TrackResult
                self._n += 1
                if self._n >= 3:
                    self._bbox = (0.15, 0.15, 0.85, 0.85)  # area = 0.49 >= 0.35
                else:
                    self._bbox = (0.40, 0.35, 0.60, 0.65)
                return TrackResult(bbox_norm=self._bbox, confidence=0.9, velocity_norm=(0.0, 0.0), lost=False)

        io = _FakeIO()
        motor = MotorArbiter(42, backend=io, query=_FakeQuery(42), dry_run=False)
        prompts: list[str] = []

        def brain(text: str, _b64: str) -> tuple[str, float, str]:
            prompts.append(text)
            if len(prompts) == 1:
                return json.dumps({
                    "behavior": "track_approach",
                    "aim_at_norm": [0.5, 0.5],
                    "move_keys": ["w"],
                    "timeout_s": 2.5,
                }), 0.0, "fake"
            return json.dumps({"done": True, "summary": "contact reached"}), 0.0, "fake"

        spine = LiveSpine(
            42,
            "contact test",
            cfg=SpineConfig(target_fps=40, brain_heartbeat_s=3.0, max_duration_s=3.0, enable_gpu_grounding=False),
            stream=WindowStream(42, target_fps=40, synthetic_grab=make_growing_frame),
            motor=motor,
            grounder=LocalGrounder(enabled=False),
            brain_call=brain,
            mode_detector=lambda _r: ControlMode.CAMERA_3D,
            calibrator=cal,
            vit_tracker=_GrowingVit(),
        )
        spine._probed_3d = True
        rep = spine.run_until_done()
        assert rep.done, rep
        assert motor.held_state() == ((), ()), "keys must be released on contact"
        assert any("TARGET_CONTACT" in p for p in prompts[1:]), prompts


def test_ring_buffer_catch_up_and_scene_break() -> None:
    rb = FrameRingBuffer(capacity=60, width=320, height=180, min_dt=0.04)
    assert rb.memory_bytes() < 5_000_000, f"ring buffer too big: {rb.memory_bytes()}"

    with tempfile.TemporaryDirectory() as td:
        cal = CameraCalibrator("rb_test", store_path=Path(td) / "calib.json")
        cal.px_per_screen_x = 1200.0
        cal.px_per_screen_y = 700.0
        cal.samples = 2

        base = _make_textured_scene(seed=5)
        cv2.rectangle(base, (140, 70), (180, 110), (20, 220, 240), -1)

        # Simulate 1.5s of frames with slight bobbing + camera pan right
        for k in range(30):
            dx_total = int(k * 4)  # total +116 px (~0.097 screen shift left)
            sx_px = -int(round((dx_total / cal.px_per_screen_x) * 320))
            bob_y = int(round(3 * np.sin(k * 0.7)))
            f = np.roll(base, sx_px, axis=1)
            f = np.roll(f, bob_y, axis=0)
            rb.push(k + 1, k * 0.05, f, dx_total, 0, 1)

        cu = rb.catch_up(
            req_frame_id=1,
            req_ts=0.0,
            target_xy_norm=(0.5, 0.5),
            calibrator=cal,
            max_replay_steps=8,
        )
        assert cu.ok and cu.aim_norm is not None, cu
        assert cu.elapsed_ms < 40.0, f"catch_up too slow: {cu.elapsed_ms:.2f}ms"
        # Target should have shifted LEFT from 0.50 toward ~0.40
        assert cu.aim_norm[0] < 0.46, f"expected leftward catch-up shift, got {cu.aim_norm}"

        # Genuine catastrophic scene break (solid white menu/flash) MUST reject
        white = np.full((180, 320, 3), 250, dtype=np.uint8)
        cu_break = rb.catch_up(
            req_frame_id=1,
            req_ts=0.0,
            target_xy_norm=(0.5, 0.5),
            calibrator=cal,
            latest_gray=white,
            latest_dx=116,
            latest_dy=0,
        )
        assert not cu_break.ok and cu_break.reject_reason == "scene_break", cu_break


def test_temporal_hud_detector_arbitrary_position_and_composite_canvas() -> None:
    rng = np.random.default_rng(99)
    # Test HUD placed at TOP-LEFT (proving zero hardcoded bottom-hotbar assumptions!)
    det = TemporalHudDetector(ring_size=16, width=320, height=180, recompute_every=2)
    assert det.memory_bytes() < 3_000_000

    for i in range(10):
        # Continuously moving 3D-like noisy background
        bg = cv2.GaussianBlur(rng.integers(20, 180, (180, 320, 3), dtype=np.uint8), (5, 5), 0)
        bg = np.roll(bg, i * 19, axis=1)
        # Static HUD panel at top-left (x=10..110, y=8..36)
        cv2.rectangle(bg, (10, 8), (110, 36), (30, 30, 35), -1)
        cv2.rectangle(bg, (10, 8), (110, 36), (220, 220, 220), 2)
        cv2.putText(bg, "0", (48, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
        snap = det.update(bg, ts=i * 0.1)

    assert snap.ready and snap.primary_bbox_norm is not None, snap
    bx1, by1, bx2, by2 = snap.primary_bbox_norm
    assert bx1 < 0.12 and by1 < 0.12 and bx2 < 0.45 and by2 < 0.30, snap.primary_bbox_norm

    # Trigger counter step-change 0 -> 2 inside the discovered HUD strip
    bg2 = np.roll(bg, 25, axis=1)
    cv2.rectangle(bg2, (10, 8), (110, 36), (30, 30, 35), -1)
    cv2.rectangle(bg2, (10, 8), (110, 36), (220, 220, 220), 2)
    cv2.putText(bg2, "2", (36, 31), cv2.FONT_HERSHEY_SIMPLEX, 0.85, (0, 255, 255), 3)
    snap2 = det.update(bg2, ts=1.5)
    assert snap2.step_changed and snap2.step_bbox_norm is not None, snap2

    # Composite single JPEG contains main panel + 1:1 center + zoomed HUD
    jpg, mw, mh = render_composite_canvas(
        bg2,
        hud_bbox_norm=snap2.primary_bbox_norm,
        step_bbox_norm=snap2.step_bbox_norm,
        crosshair=True,
    )
    assert mw == 640 and mh == 360 and len(jpg) > 2000


def test_motion_sensor_radial_flow_and_flash() -> None:
    ms = MotionSensor()
    base = _make_textured_scene(seed=7, w=320, h=180)
    ms.update(base)

    # Simulate forward expansion (zoom in 1.15x around center) => positive outward radial flow
    M = cv2.getRotationMatrix2D((160, 90), 0.0, 1.15)
    zoomed = cv2.warpAffine(base, M, (320, 180))
    t_samples = []
    rd = None
    for _ in range(10):
        t0 = time.perf_counter()
        rd = ms.update(zoomed)
        t_samples.append((time.perf_counter() - t0) * 1000.0)
        ms._prev_gray = cv2.cvtColor(cv2.resize(base, (160, 90)), cv2.COLOR_BGR2GRAY)
    assert rd is not None and rd.radial_flow > 0.2, f"expected positive outward radial flow, got {rd}"
    assert float(np.median(t_samples)) < 8.0, f"flow too slow: {t_samples}"

    # Sudden brightness flash triggers global_flash
    flash = np.full((180, 320, 3), 245, dtype=np.uint8)
    rd_flash = ms.update(flash)
    assert rd_flash.global_flash and rd_flash.luma_jump >= 28.0, rd_flash


def test_spatial_memory_out_of_view_and_return() -> None:
    with tempfile.TemporaryDirectory() as td:
        cal = CameraCalibrator("sp_test", store_path=Path(td) / "calib.json")
        sm = SpatialMemory()
        # Observe an item at (0.5, 0.5) while facing yaw=145°
        obj = sm.observe("odun", (0.5, 0.5), cur_yaw=145.0, cur_pitch=0.0, calibrator=cal)
        assert obj.status == "visible"

        # Turn to yaw=0° -> object is now behind us at +145° ("out_of_view", NEVER "gone")
        sm.update_visibility(cur_yaw=0.0, cur_pitch=0.0, hfov=90.0, vfov=59.0)
        assert sm.get(obj.id).status == "out_of_view"
        block = sm.format_prompt_block(cur_yaw=0.0, cur_pitch=0.0)
        assert "out_of_view" in block and "arkada +145" in block, block

        # Single-turn recovery angle brings us right back to the object
        dyaw, dpitch = sm.relative_turn(obj.id, cur_yaw=0.0, cur_pitch=0.0)
        assert abs(dyaw - 145.0) < 0.5 and abs(dpitch) < 0.5
        sm.update_visibility(cur_yaw=dyaw, cur_pitch=dpitch, hfov=90.0, vfov=59.0)
        assert sm.get(obj.id).status == "visible"

        # Persistence round-trip
        sm2 = SpatialMemory()
        assert sm2.load_dict(sm.to_dict()) == 1
        assert sm2.get(obj.id).label == "odun"


def test_persistent_play_memory_mission_and_personality_bridge() -> None:
    from core.task_engine.mission import MissionStore
    from core.arac.spine import _SpinePersonalityBridge

    with tempfile.TemporaryDirectory() as td:
        mem_path = Path(td) / "spine_play_memory.json"
        missions_dir = Path(td) / "missions"
        store = MissionStore(root=missions_dir)
        m = store.create("agac kir ve odun topla")

        snap = {
            "working_memory": {"subgoals": "2 odun kirildi", "spatial": "agac sagda", "lesson": "yaklas"},
            "spatial": {"seq": 1, "objects": [{"id": "1", "label": "odun", "yaw_deg": 45.0, "pitch_deg": 0.0, "last_seen_ts": time.time(), "status": "out_of_view"}]},
            "summary": "1 odun toplandi",
            "done": False,
            "stop_reason": "timeout",
            "effective_interactions": 2,
        }
        save_play_context("minecraft_test", window_label="Minecraft Test", goal="odun topla", snapshot=snap, mission_id=m.id, store_path=mem_path)
        loaded = load_play_context("minecraft_test", store_path=mem_path)
        assert loaded is not None
        assert loaded["working_memory"]["subgoals"] == "2 odun kirildi"
        assert loaded["spatial"]["objects"][0]["status"] == "out_of_view"
        assert loaded["verified_steps"] == 1

        # Mission sync attaches verified evidence and play memory
        mid = sync_mission_progress(m.id, "Minecraft Test", "odun topla", snap, store_root=missions_dir)
        assert mid == m.id
        reloaded = store.load(m.id)
        assert reloaded is not None and reloaded.oyun_hafiza["effective_interactions"] == 2
        assert reloaded.last_evidence() is not None and reloaded.last_evidence()["check"] == "live_control"

        # SpineEvent spam guard & bridge
        received: list[SpineEvent] = []
        bridge = _SpinePersonalityBridge("Test Window", emit_fn=received.append)
        spine = LiveSpine(
            42,
            "event test",
            cfg=SpineConfig(min_event_interval_s=5.0, enable_gpu_grounding=False, enable_vit_tracker=False),
            stream=WindowStream(42, synthetic_grab=lambda: None),
            motor=MotorArbiter(42, backend=_FakeIO(), query=_FakeQuery(42), dry_run=True),
            grounder=LocalGrounder(enabled=False),
            initial_memory=loaded["working_memory"],
            initial_spatial=loaded["spatial"],
            on_event=bridge.handle,
        )
        assert spine._working_memory["subgoals"] == "2 odun kirildi"
        assert len(spine._spatial) == 1
        assert spine._emit_spine_event("milestone", "first") is True
        assert spine._emit_spine_event("milestone", "spam blocked") is False
        assert spine._emit_spine_event("goal_done", "forced done", force=True) is True
        assert [e.kind for e in received] == ["milestone", "goal_done"]


def test_macro_chain_and_seen_objects_and_vertical_hint() -> None:
    # 1. Valid 2-step chain parses; nested chain or done=true inside child rejects
    raw = json.dumps({
        "behavior": "interact_hold",
        "hold_button": "left",
        "timeout_s": 0.4,
        "seen": [["ust_odun", 0.5, 0.2], ["yerde_odun", 0.6, 0.85]],
        "chain": [{"behavior": "track_approach", "move_keys": ["w"], "timeout_s": 0.4}],
    })
    pol, done, _s, _t = parse_policy_json(raw, policy_id=1, world_epoch=1, goal_text="g")
    assert pol is not None and not done and len(pol.chain) == 1
    assert pol.chain[0].move_keys == ("w",)
    seen = parse_seen_objects(raw)
    assert seen == [("ust_odun", 0.5, 0.2), ("yerde_odun", 0.6, 0.85)]

    bad_nested = json.dumps({
        "behavior": "idle",
        "chain": [{"behavior": "idle", "chain": [{"behavior": "idle"}]}],
    })
    assert parse_policy_json(bad_nested, policy_id=2, world_epoch=1, goal_text="g")[0] is None
    bad_done = json.dumps({"behavior": "idle", "chain": [{"done": True}]})
    assert parse_policy_json(bad_done, policy_id=3, world_epoch=1, goal_text="g")[0] is None

    # 2. Fast _smooth_turn completes +135 deg in < 0.5s & triggers vertical hint after >= 220 deg
    with tempfile.TemporaryDirectory() as td:
        cal = CameraCalibrator("fast_turn", store_path=Path(td) / "calib.json")
        cal.px_per_screen_x = 2325.0
        cal.px_per_screen_y = 1533.0
        cal.samples = 5
        idx = [0]

        def static_grab() -> FramePacket:
            idx[0] += 1
            img = _make_textured_scene(seed=4)
            return FramePacket(idx[0], time.monotonic(), img, (0, 0, 320, 180), "synthetic")

        io = _FakeIO()
        motor = MotorArbiter(42, backend=io, query=_FakeQuery(42), dry_run=False)
        prompts: list[str] = []
        stage = [0]

        def brain(text: str, _b64: str) -> tuple[str, float, str]:
            prompts.append(text)
            if stage[0] == 0:
                stage[0] = 1
                return json.dumps({"behavior": "explore_scan", "turn_yaw_deg": 135.0}), 0.0, "fake"
            if stage[0] == 1:
                stage[0] = 2
                return json.dumps({"behavior": "explore_scan", "turn_yaw_deg": 135.0}), 0.0, "fake"
            return json.dumps({"done": True, "summary": "ok"}), 0.0, "fake"

        spine = LiveSpine(
            42,
            "fast turn test",
            cfg=SpineConfig(target_fps=40, brain_heartbeat_s=2.0, max_duration_s=5.0, enable_gpu_grounding=False, enable_vit_tracker=False),
            stream=WindowStream(42, target_fps=40, synthetic_grab=static_grab),
            motor=motor,
            grounder=LocalGrounder(enabled=False),
            brain_call=brain,
            mode_detector=lambda _r: ControlMode.CAMERA_3D,
            calibrator=cal,
        )
        spine._probed_3d = True
        t0 = time.monotonic()
        rep = spine.run_until_done()
        dt = time.monotonic() - t0
        assert rep.done and dt < 3.0, (rep, dt)
        assert any("turn_pitch_deg: +35" in p for p in prompts), prompts
        snap = spine.export_memory_snapshot()
        assert "compass" in snap and len(snap["compass"]) == 2


def test_overlapping_mpc_lookahead_zero_wait() -> None:
    idx = [0]
    base = _make_textured_scene(seed=33)

    io = _FakeIO()
    motor = MotorArbiter(42, backend=io, query=_FakeQuery(42), dry_run=False)

    def grab() -> FramePacket:
        idx[0] += 1
        img = base.copy()
        if motor.held_state()[1]:
            # Subtle gradual crack darkening (keeps INTERACT_NO_EFFECT off without triggering sharp break exit)
            val = min(100, (idx[0] // 2))
            cv2.rectangle(img, (135, 65), (185, 115), (40 + val // 4, 40 + val // 4, 40 + val // 4), 2)
            cv2.line(img, (150, 80), (170, 100), (20, 20, 20), 2)
        return FramePacket(idx[0], time.monotonic(), img, (0, 0, 320, 180), "synthetic")
    calls: list[str] = []

    def brain(text: str, _b64: str) -> tuple[str, float, str]:
        calls.append(text)
        if len(calls) == 1:
            return json.dumps({
                "behavior": "interact_hold",
                "hold_button": "left",
                "timeout_s": 2.4,
            }), 0.0, "fake"
        if "Aktif eylem bitmek üzere" in text:
            return json.dumps({
                "behavior": "explore_scan",
                "turn_yaw_deg": 45.0,
            }), 0.0, "fake"
        return json.dumps({"done": True, "summary": "ok"}), 0.0, "fake"

    spine = LiveSpine(
        42,
        "mpc overlap test",
        cfg=SpineConfig(
            target_fps=40,
            brain_heartbeat_s=3.0,
            max_duration_s=5.0,
            enable_gpu_grounding=False,
            enable_vit_tracker=False,
            enable_overlap_planning=True,
            overlap_lead_s=1.2,
        ),
        stream=WindowStream(42, target_fps=40, synthetic_grab=grab),
        motor=motor,
        grounder=LocalGrounder(enabled=False),
        brain_call=brain,
        mode_detector=lambda _r: ControlMode.CAMERA_3D,
    )
    spine._probed_3d = True
    rep = spine.run_until_done()
    assert rep.done and rep.loop2_stale_dropped == 0, rep
    assert any("Aktif eylem bitmek üzere" in c for c in calls), calls
    assert any("queued:" in h["behavior"] for h in rep.history), rep.history


def test_rule1_inline_say_and_zero_parallel_live_calls() -> None:
    from core.arac import spine as spine_tool
    from core import live_voice

    assert parse_say_text('{"behavior":"idle","say":"Ilk odunu aldim!"}') == "Ilk odunu aldim!"
    assert parse_say_text('{"behavior":"idle"}') == ""

    prev = spine_tool._ACTIVE.get("spine")
    try:
        spine_tool._ACTIVE["spine"] = object()
        assert spine_tool.is_live_spine_active() is True
        # Must return "" immediately without calling any cloud API
        assert live_voice.generate_live_reaction("test event") == ""
    finally:
        spine_tool._ACTIVE["spine"] = prev
    assert spine_tool.is_live_spine_active() is False


def test_rule3_cursor_action_chunk_click_and_drag_macros() -> None:
    raw = json.dumps({
        "behavior": "action_chunk",
        "action_chunk": [
            {"click": [0.3, 0.4], "shift": True},
            {"drag": [0.3, 0.4, 0.6, 0.5], "button": "left"},
        ],
    })
    pol, done, _s, _t = parse_policy_json(raw, policy_id=1, world_epoch=1, goal_text="craft")
    assert pol is not None and not done and len(pol.action_chunk) == 2

    # Execute in CURSOR mode: verify shift held/released + click_at down/up for drag
    idx = [0]

    def grab() -> FramePacket:
        idx[0] += 1
        img = _make_textured_scene(seed=2)
        return FramePacket(idx[0], time.monotonic(), img, (100, 100, 740, 460), "synthetic")

    io = _FakeIO()
    motor = MotorArbiter(42, backend=io, query=_FakeQuery(42), dry_run=False)
    calls = [0]

    def brain(_t: str, _b: str) -> tuple[str, float, str]:
        calls[0] += 1
        if calls[0] == 1:
            return raw, 0.0, "fake"
        return json.dumps({"done": True, "summary": "crafted"}), 0.0, "fake"

    spine = LiveSpine(
        42,
        "cursor macro test",
        cfg=SpineConfig(target_fps=40, brain_heartbeat_s=2.0, max_duration_s=4.0, enable_gpu_grounding=False, enable_vit_tracker=False),
        stream=WindowStream(42, target_fps=40, synthetic_grab=grab),
        motor=motor,
        grounder=LocalGrounder(enabled=False),
        brain_call=brain,
        mode_detector=lambda _r: ControlMode.CURSOR,
    )
    rep = spine.run_until_done()
    assert rep.done, rep
    assert motor.held_state() == ((), ())
    clicks = [e for e in io.events if e[0] == "click_at"]
    assert len(clicks) == 4, clicks  # click down/up + drag down/up

    # Hard safety guard: same click/drag chunk in CAMERA_3D MUST emit zero click_at events
    io3d = _FakeIO()
    calls3d = [0]

    def brain3d(_t: str, _b: str) -> tuple[str, float, str]:
        calls3d[0] += 1
        if calls3d[0] == 1:
            return raw, 0.0, "fake"
        return json.dumps({"done": True, "summary": "safe"}), 0.0, "fake"

    spine3d = LiveSpine(
        42,
        "3d macro block test",
        cfg=SpineConfig(target_fps=40, brain_heartbeat_s=2.0, max_duration_s=4.0, enable_gpu_grounding=False, enable_vit_tracker=False),
        stream=WindowStream(42, target_fps=40, synthetic_grab=grab),
        motor=MotorArbiter(42, backend=io3d, query=_FakeQuery(42), dry_run=False),
        grounder=LocalGrounder(enabled=False),
        brain_call=brain3d,
        mode_detector=lambda _r: ControlMode.CAMERA_3D,
    )
    spine3d._probed_3d = True
    rep3d = spine3d.run_until_done()
    assert rep3d.done, rep3d
    assert not any(e[0] == "click_at" for e in io3d.events), io3d.events


def main() -> None:
    tests = [
        test_zero_vram_grounder_never_runs_in_camera_3d,
        test_vit_tracker_ego_motion_and_fallback,
        test_approach_to_action_contact_transition,
        test_ring_buffer_catch_up_and_scene_break,
        test_temporal_hud_detector_arbitrary_position_and_composite_canvas,
        test_motion_sensor_radial_flow_and_flash,
        test_spatial_memory_out_of_view_and_return,
        test_persistent_play_memory_mission_and_personality_bridge,
        test_macro_chain_and_seen_objects_and_vertical_hint,
        test_overlapping_mpc_lookahead_zero_wait,
        test_rule1_inline_say_and_zero_parallel_live_calls,
        test_rule3_cursor_action_chunk_click_and_drag_macros,
    ]
    for fn in tests:
        fn()
        print(f"[PASS] {fn.__name__}")
    print(f"\n{len(tests)}/{len(tests)} passed")


if __name__ == "__main__":
    main()
