"""Clean v3 unit tests for `core/spine` and `core/arac/spine.py` (0 OS input, 0 network, 0 GPU)."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import threading
import time
from typing import Any
from unittest.mock import patch

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.spine import (  # noqa: E402
    CameraCalibrator,
    ControlMode,
    FramePacket,
    LiveSpine,
    MotorArbiter,
    SpineConfig,
    SpineEvent,
    SpineReport,
    compute_frame_diff,
    compute_flow_mag,
    encode_b64,
    extract_native_crop,
    load_play_context,
    normalize_window_key,
    parse_action_json,
    render_camera_3d_frame,
    render_closed_loop_aux,
    render_cursor_frame,
    save_play_context,
    send_relative_chunked,
)


class _FakeIO:
    def __init__(self) -> None:
        self.events: list[tuple[Any, ...]] = []

    def key(self, vk: int, down: bool, ext: bool = False) -> None:
        self.events.append(("key", vk, down))

    def button(self, name: str, down: bool) -> None:
        self.events.append(("button", name, down))

    def move_rel(self, dx: int, dy: int) -> None:
        self.events.append(("move_rel", dx, dy))

    def move_abs(self, x: int, y: int) -> tuple[int, int]:
        self.events.append(("move_abs", x, y))
        return (x, y)

    def click_at_down(self, x: int, y: int, btn: str) -> None:
        self.events.append(("click_at_down", x, y, btn))

    def click_at_up(self, x: int, y: int, btn: str) -> None:
        self.events.append(("click_at_up", x, y, btn))

    def unit(self, code: int, down: bool) -> None:
        self.events.append(("unit", chr(code), down))


class _FakeQuery:
    def __init__(self) -> None:
        self.esc = False
        self.fg = 100
        self.alive = True

    def foreground(self) -> int:
        return self.fg

    def window_alive(self, hwnd: int) -> bool:
        return self.alive

    def same_or_owned(self, fg: int, target: int) -> bool:
        return fg == target

    def esc_or_pause_pressed(self) -> bool:
        return self.esc

    def detect_control_mode(self, _rect: Any) -> ControlMode:
        return ControlMode.CURSOR

    def cursor_pos(self) -> tuple[int, int] | None:
        return (500, 300)


class _FakeStream:
    def __init__(self, frames: list[np.ndarray] | None = None, *, rect=(0, 0, 1280, 720)) -> None:
        self.backend = "synthetic"
        self.rect = rect
        self._frames = frames or [_textured_frame(seed=1)]
        self._idx = 0
        self._fid = 1
        self._auto_advance = True

    def set_frame(self, bgr: np.ndarray, *, bump: bool = True) -> None:
        self._frames = [bgr]
        self._idx = 0
        if bump:
            self._fid += 1

    def push_frame(self, bgr: np.ndarray) -> None:
        self._frames.append(bgr)

    def start(self) -> None:
        pass

    def stop(self) -> None:
        pass

    def latest(self) -> FramePacket:
        if self._auto_advance and self._idx + 1 < len(self._frames):
            self._idx += 1
            self._fid += 1
        return FramePacket(
            frame_id=self._fid,
            ts=time.monotonic(),
            bgr=self._frames[self._idx],
            rect=self.rect,
            backend=self.backend,
        )


def _textured_frame(*, w: int = 960, h: int = 540, seed: int = 42) -> np.ndarray:
    rng = np.random.default_rng(seed)
    img = rng.integers(30, 220, size=(h, w, 3), dtype=np.uint8)
    for x in range(0, w, 80):
        col = (30, 60, 180) if (x // 80) % 2 == 0 else (210, 220, 40)
        cv2.rectangle(img, (x, 120), (x + 40, 420), col, -1)
    cv2.circle(img, (480, 270), 75, (20, 200, 90), -1)
    return img


def _shift_image(bgr: np.ndarray, dx_px: int, dy_px: int = 0) -> np.ndarray:
    """Simulate camera rotating right (`dx_px > 0`) by shifting scene content left."""
    return np.roll(np.roll(bgr, -dx_px, axis=1), -dy_px, axis=0)


# ------------------------------------------------------------------ 1. Calibration & Symmetry Probe
def test_calibration_symmetry_probe_chunking_and_clamp() -> None:
    io = _FakeIO()
    q = _FakeQuery()
    motor = MotorArbiter(100, backend=io, query=q)

    # Chunked relative sending must never exceed 40 px/tick
    sdx, sdy = send_relative_chunked(motor, 115.0, -55.0, max_tick=40.0, tick_sleep=0.0)
    assert sdx == 115 and sdy == -55
    rel_moves = [(ev[1], ev[2]) for ev in io.events if ev[0] == "move_rel"]
    assert len(rel_moves) >= 3
    assert all(abs(mx) <= 40 and abs(my) <= 40 for mx, my in rel_moves)

    # Pitch clamp [-82, +82]
    assert CameraCalibrator.clamp_pitch(95.0) == 82.0
    assert CameraCalibrator.clamp_pitch(-95.0) == -82.0
    assert CameraCalibrator.clamp_pitch(45.0) == 45.0

    # Symmetry probe accept & reject repetitive/asymmetric
    with tempfile.TemporaryDirectory() as td:
        store = Path(td) / "calib.json"
        cal = CameraCalibrator("test_game.exe", store_path=store)
        base = _textured_frame(w=960, h=540, seed=7)
        mid = _shift_image(base, 64, 0)     # ~0.067 screen shift
        after = _shift_image(mid, -64, 0)   # exact return
        ok, abs_sx = cal.accept_symmetry_pair(base, mid, after, probe_dx=80.0)
        assert ok is True
        assert 0.05 < abs_sx < 0.09
        assert cal.samples == 1
        assert store.is_file()

        # Reload persistence
        cal2 = CameraCalibrator("test_game.exe", store_path=store)
        assert cal2.samples == 1
        assert abs(cal2.px_per_screen_x - cal.px_per_screen_x) < 1.0

        # Asymmetric / repetitive texture must be rejected
        bad_after = _shift_image(mid, -20, 0)
        ok_bad, _ = cal.accept_symmetry_pair(base, mid, bad_after, probe_dx=80.0)
        assert ok_bad is False

        # Adaptive probe: small shift at 80 -> retries 240 and succeeds
        io2 = _FakeIO()
        motor2 = MotorArbiter(100, backend=io2, query=q)
        cal3 = CameraCalibrator("low_sens.exe", store_path=store)
        fid = [1]
        cam_x = [0.0]

        def _get_frame() -> FramePacket:
            fid[0] += 1
            cur_x = motor2.rel_totals()[0]
            cam_x[0] = cur_x
            # 1800 px/screen -> 80 px = 0.044 screen? Make it 5000 px/screen -> 80 px = 15 px shift (<0.02), 240 px = 46 px (~0.048)
            shift_px = int(round(cur_x * 960.0 / 5000.0))
            return FramePacket(fid[0], time.monotonic(), _shift_image(base, shift_px), (0, 0, 960, 540), "synthetic")

        assert cal3.run_symmetry_probe(motor2, _get_frame, min_wait_s=0.01) is True
        assert motor2.rel_totals()[0] == 0  # net camera displacement is 0
        # Rectilinear projection: small-angle center gain is ~5000 * (pi/4) ~= 3927 px/screen
        assert 3600.0 <= cal3.px_per_screen_x <= 4300.0


# ------------------------------------------------------------------ 2. click_desktop mods + settle order
def test_click_desktop_mods_and_settle_order() -> None:
    io = _FakeIO()
    q = _FakeQuery()
    motor = MotorArbiter(100, backend=io, query=q)
    ok = motor.click_desktop(420, 310, button="left", mods=("shift",), double=False, focus_settle_s=0.0)
    assert ok is True
    kinds = [ev[0] for ev in io.events]
    # move_abs -> shift down -> button down -> button up -> shift up
    assert kinds == ["move_abs", "key", "button", "button", "key"]
    assert io.events[0] == ("move_abs", 420, 310)
    assert io.events[1][2] is True   # shift down
    assert io.events[2] == ("button", "left", True)
    assert io.events[3] == ("button", "left", False)
    assert io.events[4][2] is False  # shift up
    assert motor.held_state() == ((), ())


# ------------------------------------------------------------------ 3. Visual closed-loop rendering
def test_visual_grid_echo_and_native_crop() -> None:
    img = _textured_frame(w=960, h=540, seed=11)
    # CURSOR frame upscales to >= 1280 width
    c_jpg, cw, ch = render_cursor_frame(img, cursor_norm=(0.45, 0.52))
    assert cw >= 1280 and ch > 0 and len(c_jpg) > 5000
    dec_c = cv2.imdecode(np.frombuffer(c_jpg, np.uint8), cv2.IMREAD_COLOR)
    assert dec_c is not None and dec_c.shape[1] >= 1280

    # CAMERA_3D frame is clean 960x540
    g_jpg, gw, gh = render_camera_3d_frame(img)
    assert (gw, gh) == (960, 540) and len(g_jpg) > 4000

    # 1:1 native crop is exact 256x256
    crop = extract_native_crop(img, (0.5, 0.5), size=256)
    assert crop.shape == (256, 256, 3)

    # Action-echo + crop combined panel
    img2 = _shift_image(img, 20, 0)
    aux_jpg = render_closed_loop_aux(img, img2, mode=ControlMode.CURSOR, last_xy=(0.4, 0.5), cursor_norm=(0.45, 0.52))
    dec_aux = cv2.imdecode(np.frombuffer(aux_jpg, np.uint8), cv2.IMREAD_COLOR)
    assert dec_aux is not None and dec_aux.shape == (256, 455 + 4 + 256, 3)

    # Diff & flow
    g0, c0 = compute_frame_diff(img, img)
    assert g0 == 0.0 and c0 == 0.0
    g1, c1 = compute_frame_diff(img, img2)
    assert g1 > 10.0 and c1 > 10.0
    assert compute_flow_mag(img, img) < 0.05


# ------------------------------------------------------------------ 4. 5 Universal primitives & parser
def test_parse_action_json_five_primitives() -> None:
    p_look = parse_action_json('{"action":"look","target":[0.7,0.4],"plan":["[ ] Bul"]}')
    assert p_look is not None and p_look["action"] == "look" and p_look["target"] == (0.7, 0.4)

    p_move = parse_action_json('```json\n{"action":"move","keys":["w"],"duration_s":1.5,"jump_if_stuck":true}\n```')
    assert p_move is not None and p_move["action"] == "move" and p_move["jump_if_stuck"] is True

    p_int = parse_action_json('{"action":"interact","button":"left","hold_s":3.2,"stop_on_change":false}')
    assert p_int is not None and p_int["hold_s"] == 3.2 and p_int["stop_on_change"] is False

    # UI caps at max 2 steps
    p_ui = parse_action_json(json.dumps({
        "action": "ui",
        "steps": [
            {"op": "click", "xy": [0.3, 0.4], "mods": ["shift"]},
            {"op": "type", "text": "merhaba", "enter": True},
            {"op": "click", "xy": [0.9, 0.9]},
        ],
    }))
    assert p_ui is not None and len(p_ui["steps"]) == 2
    assert p_ui["steps"][0]["mods"] == ("shift",)

    p_done = parse_action_json('{"action":"done","summary":"Bitti","say":"Tamamdır!"}')
    assert p_done is not None and p_done["action"] == "done" and p_done["say"] == "Tamamdır!"
    assert parse_action_json("not json") is None
    assert parse_action_json('{"action":"move"}') is None
    assert parse_action_json('{"action":"interact","button":"left","hold_s":NaN}') is None
    assert parse_action_json('{"action":"ui","steps":[{"op":"click","xy":[3,2]},{"op":"type","text":"A"}]}') is None


# ------------------------------------------------------------------ 5. Adaptive effort + 2048 + fallback
def test_adaptive_effort_and_length_fallback() -> None:
    io = _FakeIO()
    q = _FakeQuery()
    motor = MotorArbiter(100, backend=io, query=q)
    f1 = _textured_frame(seed=1)
    f2 = _textured_frame(seed=2)
    stream = _FakeStream([f1, f1, f2, f2, f2])
    calls: list[tuple[str, int]] = []
    modes = [ControlMode.CAMERA_3D, ControlMode.CAMERA_3D, ControlMode.CURSOR]
    mode_idx = [0]

    def _mode(_rect: Any) -> ControlMode:
        m = modes[min(mode_idx[0], len(modes) - 1)]
        return m

    def _brain(_msgs: list[dict[str, Any]], effort: str, max_tokens: int) -> tuple[str, str, float, str]:
        calls.append((effort, max_tokens))
        n = len(calls)
        if n == 1:
            # Routine 3D -> effort="none", trigger a length truncation
            return ("{bad", "length", 0.0001, "deploy:deepseek-ai/deepseek-v4.1-flash-1214")
        if n == 2:
            # First step was parse_err -> next step must escalate to "low"
            mode_idx[0] = 1
            return ('{"action":"wait","seconds":0.1}', "stop", 0.0001, "deploy:deepseek-ai/deepseek-v4.1-flash-1214")
        if n == 3:
            # Now switch to CURSOR -> effort must be "low"
            mode_idx[0] = 2
            return ('{"action":"done","summary":"OK"}', "stop", 0.0001, "deploy:deepseek-ai/deepseek-v4.1-flash-1214")
        return ('{"action":"done","summary":"OK"}', "stop", 0.0001, "deploy:deepseek-ai/deepseek-v4.1-flash-1214")

    with tempfile.TemporaryDirectory() as td:
        cal = CameraCalibrator("t.exe", store_path=Path(td) / "c.json")
        cal.samples = 2  # skip probe
        spine = LiveSpine(
            100,
            "Test hedef",
            cfg=SpineConfig(max_duration_s=5.0, max_steps=6, wgc_wait_ms=40),
            stream=stream,
            motor=motor,
            calibrator=cal,
            brain_fn=_brain,
            mode_fn=_mode,
        )
        rep = spine.run_until_done()
        assert not rep.done and rep.stop_reason == "unverified"
        assert all(mt >= 2048 for _, mt in calls)
        assert calls[0][0] == "none"   # routine 3D
        assert calls[1][0] == "low"    # after parse_err
        assert calls[2][0] == "low"    # CURSOR or screen_changed=False


# ------------------------------------------------------------------ 6. 20ms Esc stop & WGC 150ms static fallback
def test_interruptible_esc_stop_and_wgc_static_fallback() -> None:
    io = _FakeIO()
    q = _FakeQuery()
    motor = MotorArbiter(100, backend=io, query=q)
    static_frame = _textured_frame(seed=9)
    stream = _FakeStream([static_frame])
    stream._auto_advance = False  # WGC static frame trap: frame_id never increments!

    step_n = [0]

    def _brain(_msgs: list[dict[str, Any]], _effort: str, _mt: int) -> tuple[str, str, float, str]:
        step_n[0] += 1
        if step_n[0] == 1:
            return ('{"action":"interact","button":"left","hold_s":0.1}', "stop", 0.0001, "deploy:1214")
        # Step 2: start a long 3s hold, then Esc triggers after 40ms
        def _trigger_esc() -> None:
            time.sleep(0.04)
            q.esc = True
        threading.Thread(target=_trigger_esc, daemon=True).start()
        return ('{"action":"interact","button":"left","hold_s":3.0}', "stop", 0.0001, "deploy:1214")

    with tempfile.TemporaryDirectory() as td:
        cal = CameraCalibrator("t.exe", store_path=Path(td) / "c.json")
        cal.samples = 1
        t0 = time.monotonic()
        spine = LiveSpine(
            100,
            "Static + Esc test",
            cfg=SpineConfig(max_duration_s=6.0, wgc_wait_ms=60),
            stream=stream,
            motor=motor,
            calibrator=cal,
            brain_fn=_brain,
            mode_fn=lambda _r: ControlMode.CAMERA_3D,
        )
        rep = spine.run_until_done()
        dt = time.monotonic() - t0
        assert rep.stop_reason == "esc_pressed"
        assert dt < 1.5  # stopped rapidly, nowhere near 3.0s hold
        assert motor.held_state() == ((), ())
        # Verify step 1 recorded WGC static fallback cleanly
        assert len(spine._history) >= 1
        assert spine._history[0].screen_changed is False
        assert spine._history[0].note == "wgc_static"


# ------------------------------------------------------------------ 7. core/arac/spine.py integration
def test_arac_spine_integration_and_personality_bridge() -> None:
    from core.arac import spine as arac_spine

    assert callable(encode_b64)
    assert arac_spine.is_live_spine_active() is False

    # Verify default seconds is 45.0 in live_control schema & runner
    seen_cfg: list[SpineConfig] = []
    seen_events: list[SpineEvent] = []

    class _MockSpine:
        def __init__(self, hwnd: int, goal: str, *, cfg: SpineConfig, on_event=None, **_kw: Any) -> None:
            self.hwnd = hwnd
            self.goal = goal
            self.cfg = cfg
            self._done_ev = threading.Event()
            seen_cfg.append(cfg)
            if on_event:
                on_event(SpineEvent(kind="say", ts=time.monotonic(), detail="Oduna bakıyorum."))

        def stop(self, _reason: str = "stopped") -> None:
            self._done_ev.set()

        def update_goal(self, new_goal: str) -> None:
            self.goal = new_goal

        def run_until_done(self) -> SpineReport:
            self._done_ev.set()
            return SpineReport(
                goal=self.goal,
                done=True,
                stop_reason="done",
                summary="Test tamam",
                elapsed_s=1.2,
                steps=2,
                brain_calls=2,
                median_brain_ms=800.0,
                parse_errors=0,
                events_sent=4,
                cost_usd=0.0005,
                model="deploy:deepseek-ai/deepseek-v4.1-flash-1214",
                capture_backend="synthetic",
                effective_interactions=1,
            )

        def export_memory_snapshot(self) -> dict[str, Any]:
            return {"working_memory": {"plan": ["[x] Test"]}, "done": True, "effective_interactions": 1}

    with tempfile.TemporaryDirectory() as td:
        mem_file = Path(td) / "mem.json"
        save_play_context(normalize_window_key("TestWin"), window_label="TestWin", goal="g", snapshot={"working_memory": {"plan": []}}, store_path=mem_file)
        assert load_play_context("TestWin", store_path=mem_file) is None

    with (
        patch.object(arac_spine, "_resolve_hwnd", return_value=(1234, "MockWin", "")),
        patch("core.spine.LiveSpine", _MockSpine),
        patch("core.spine.save_play_context"),
        patch("core.spine.load_play_context", return_value=None),
        patch("core.turn.voice_draft.may_dispatch", return_value=True),
        patch("core.turn.voice_draft.current_proposal", return_value=None),
        patch("core.turn.addenda.pending_steering", return_value=()),
    ):
        res = arac_spine._yurut({"action": "run", "goal": "Hedef", "bring_front": False}, None)
        assert res.startswith("DOĞRULANAMADI")
        assert "2 adım" in res
        assert seen_cfg and seen_cfg[0].max_duration_s == 45.0

    bridge = arac_spine._SpinePersonalityBridge("MockWin", emit_fn=seen_events.append)
    bridge.handle(SpineEvent(kind="say", ts=time.monotonic(), detail="Merhaba"))
    assert len(seen_events) == 1 and seen_events[0].detail == "Merhaba"

    # Regression: real model_policy.price_for returns 3-tuple (in, out, cache)
    from core import model_policy
    prices = model_policy.price_for("deploy", "deepseek-ai/deepseek-v4.1-flash-1214")
    assert len(prices) >= 2 and float(prices[0]) >= 0.0 and float(prices[1]) >= 0.0


# ------------------------------------------------------------------ 7b. unapplied steering blocks verification
def test_arac_spine_unapplied_steering_blocks_verification() -> None:
    from core.arac import spine as arac_spine

    class _MockSpine:
        applied: tuple[str, ...] = ()

        def __init__(self, hwnd: int, goal: str, *, cfg: SpineConfig, verify=None, on_event=None,
                     initial_memory=None, **_kw: Any) -> None:
            self.hwnd = hwnd
            self.goal = goal
            self.cfg = cfg
            self.verify = verify
            self.control = None
            self._applied = tuple(type(self).applied)
            self._done_ev = threading.Event()

        def stop(self, _reason: str = "stopped") -> None:
            self._done_ev.set()

        def update_goal(self, new_goal: str) -> None:
            self.goal = new_goal

        def run_until_done(self) -> SpineReport:
            self._done_ev.set()
            return SpineReport(
                goal=self.goal, done=True, stop_reason="verified", summary="tamam",
                elapsed_s=0.1, steps=1, brain_calls=1, median_brain_ms=10.0, parse_errors=0,
                events_sent=1, cost_usd=0.0, model="test:model", capture_backend="synthetic",
                effective_interactions=1,
            )

    def run_case(pending_after_start: tuple[str, ...], applied: tuple[str, ...]):
        _MockSpine.applied = applied
        read_calls: list[int] = []
        verified: list[str] = []
        calls = {"n": 0}

        def steering(_task: str):
            calls["n"] += 1
            return () if calls["n"] == 1 else pending_after_start

        with (
            patch.object(arac_spine, "_resolve_hwnd", return_value=(1234, "MockWin", "")),
            patch("core.spine.LiveSpine", _MockSpine),
            patch("core.spine.field_reader", return_value=lambda: read_calls.append(1) or True),
            patch("core.spine.save_play_context"),
            patch("core.spine.load_play_context", return_value=None),
            patch("core.turn.lane.current_task", return_value=""),
            patch("core.turn.lane.turn_task", return_value=""),
            patch("core.turn.voice_draft.may_dispatch", return_value=True),
            patch("core.turn.voice_draft.current_proposal", return_value=None),
            patch("core.turn.addenda.pending_steering", side_effect=steering),
            patch("core.turn.effect_verify.mark_verified", side_effect=lambda *a, **_k: verified.append(a[0])),
        ):
            res = arac_spine._yurut({"action": "run", "goal": "Hedef", "bring_front": False,
                                     "field": "text", "value": "tamam"}, None)
        return res, read_calls, verified

    res, reads, verified = run_case((), ())
    assert res.startswith("Doğrulandı.") and reads == [1] and verified == ["live_control"]

    res, reads, verified = run_case(("yeni hedef",), ("yeni hedef",))
    assert res.startswith("Doğrulandı.") and reads == [1] and verified == ["live_control"]

    for applied in ((), ("eski",)):
        res, reads, verified = run_case(("yeni hedef",), applied)
        assert res.startswith("DOĞRULANAMADI"), res
        assert reads == [] and verified == []


# ------------------------------------------------------------------ 8. 3D UI block, look pitch clamp, move stuck guard
def test_3d_ui_block_pitch_clamp_and_move_stuck() -> None:
    io = _FakeIO()
    q = _FakeQuery()
    motor = MotorArbiter(100, backend=io, query=q)
    static_frame = _textured_frame(seed=33)
    stream = _FakeStream([static_frame])
    stream._auto_advance = False
    actions = [
        '{"action":"ui","steps":[{"op":"click","xy":[0.5,0.5]}]}',
        '{"action":"look","yaw_deg":20,"pitch_deg":120}',
        '{"action":"move","keys":["w"],"duration_s":1.2,"jump_if_stuck":false}',
        '{"action":"done","summary":"Tümü denendi"}',
    ]
    idx = [0]

    def _brain(_msgs: list[dict[str, Any]], _effort: str, _mt: int) -> tuple[str, str, float, str]:
        out = actions[min(idx[0], len(actions) - 1)]
        idx[0] += 1
        return (out, "stop", 0.0001, "deploy:1214")

    with tempfile.TemporaryDirectory() as td:
        cal = CameraCalibrator("t.exe", store_path=Path(td) / "c.json")
        cal.samples = 1
        spine = LiveSpine(
            100,
            "3D guard test",
            cfg=SpineConfig(max_duration_s=6.0, wgc_wait_ms=25),
            stream=stream,
            motor=motor,
            calibrator=cal,
            brain_fn=_brain,
            mode_fn=lambda _r: ControlMode.CAMERA_3D,
        )
        rep = spine.run_until_done()
        assert not rep.done and rep.stop_reason == "unverified"
        assert spine._history[0].note == "ui_blocked_in_camera_3d"
        assert spine._est_pitch <= 82.0
        assert spine._history[2].stuck is True
        assert motor.held_state() == ((), ())


def test_scoped_proof():
    from core.task_engine.mission import MissionStore
    from core.spine.play_memory import sync_mission_progress

    with tempfile.TemporaryDirectory() as d:
        store = MissionStore(root=d)
        a = store.create("aynı başlık", task_id="a")
        b = store.create("aynı başlık", task_id="b")
        snap = dict(task_id="a", revision=2, mission_revision=a.updated, proof="field_readback",
                    done=True, stop_reason="verified")
        assert not sync_mission_progress(b.id, "x", a.goal, snap, store_root=d)
        assert not sync_mission_progress("", "x", a.goal, snap, store_root=d)
        assert sync_mission_progress(a.id, "x", a.goal, snap, store_root=d) == a.id
        assert not sync_mission_progress(a.id, "x", a.goal, snap, store_root=d)
        assert not store.load(b.id).evidence and store.load(a.id).active
        path = Path(d)/"memory.json"
        save_play_context("pencere", window_label="gizli", goal="gizli", snapshot=snap, store_path=path)
        assert "gizli" not in path.read_text() and "pencere" not in path.read_text()
        assert not load_play_context("pencere", task_id="a", revision=1, store_path=path)
        assert load_play_context("pencere", task_id="a", revision=2, store_path=path)["verified_steps"] == 1


def test_engine_live_readback():
    from types import SimpleNamespace as NS
    from unittest.mock import patch
    from core.arac.spine import _run_live
    from core.task_engine.engine import Engine
    from core.task_engine.mission import MissionStore, live_owner
    from core.spine.play_memory import field_reader
    from tools import uia_hands

    with tempfile.TemporaryDirectory() as d:
        store = MissionStore(root=d)
        m = store.create("seç", task_id="task")
        ctx = NS(mission=m, tek_karar=True, pause_event=threading.Event(), cancel_event=threading.Event())
        ctx.engine = NS(store=store, _lock=threading.RLock(),
                        external=lambda name, args: _run_live(args, NS()))
        tgt = NS(name="Tercih", password=False, root_hwnd=111, pid=9, runtime_id=(1,), ctype="CheckBoxControl", elem=None)
        backend = NS(call=lambda fn, timeout: (True, fn(), None), resolve=lambda *a: (tgt, ""),
                     patterns=lambda e: {}, read_state=lambda *a: dict(exists=True, name="Tercih", toggle=1))
        with patch.object(uia_hands, "BACKEND", backend), patch("core.arac.spine._resolve_hwnd", return_value=(111, "x", "")), \
                patch("core.spine.LiveSpine") as sp, \
                patch("core.spine.load_play_context", return_value={"mission_id": m.id}), \
                patch("core.spine.save_play_context") as save:
            read = field_reader(111, "Tercih", True, "toggle")
            assert read()
            tgt.runtime_id = (2,)
            assert read() is None
            sp.return_value.run_until_done.return_value = NS(done=True, stop_reason="already_satisfied", summary="ok")
            from core.task_engine.step_runner import execute_tool
            ctx.gate = lambda *a: True
            ctx.tasinan_bekleyen = ()
            ctx.silme_karari = None
            def invoke(name, args):
                return execute_tool(name, args, ctx, Engine._external(ctx.engine, ctx))
            args = dict(goal=m.goal, field=tgt.name, state_key="toggle", value=True, bring_front=False, mission_id="M9999")
            result = invoke("live_control", args)
            assert live_owner.get() is None and "Doğrulandı" in str(result), result
            assert save.call_args.kwargs["mission_id"] == m.id
            assert sp.call_args.kwargs["initial_memory"]["state_note"]
            assert m.evidence == store.load(m.id).evidence and m.evidence and m.active
            def changed():
                m.touch()
                return sp.return_value.run_until_done.return_value
            sp.return_value.run_until_done.side_effect = changed
            invoke("live_control", args)
            assert len(m.evidence) == 1 and save.call_count == 1


def test_revision_noise_and_readback():
    from core.turn import addenda, voice_draft
    from core.understanding.schema import Anlam
    from core.understanding.turn import decide_interruption

    assert decide_interruption(Anlam(kime="lucy", anlam="yön", guven=.9, yonlendirme=True),
                               False, "task") == "ekle"
    hold = voice_draft.SpeechHold()
    with voice_draft.proposal(hold, 0, None, None):
        old = voice_draft.dispatch_guard()
        hold.begin()
        assert not old()
        hold.release()
        assert not old()
    addenda.push("trial", "İlerleme nasıl?", "durum")
    addenda.push("trial", "Sadece üst alan", steering=True)
    assert addenda.pending_steering("trial") == ("Sadece üst alan",)
    assert len(addenda.drain("trial")) == 2

    def trial(brain, verify=None):
        io, q = _FakeIO(), _FakeQuery()
        motor = MotorArbiter(100, backend=io, query=q)
        stream = _FakeStream([_textured_frame()])
        def call(msgs, effort, limit):
            response = brain(sp, stream, q, msgs)
            return json.dumps(response), "stop", 0.0, "stub"
        sp = LiveSpine(100, "ilk", cfg=SpineConfig(max_steps=3, max_duration_s=2,
                                                     constraints="komşuya dokunma", expected="alan dolu"),
                       motor=motor, stream=stream, brain_fn=call, verify=verify,
                       mode_fn=lambda r: ControlMode.CURSOR, cursor_fn=q.cursor_pos)
        rep = sp.run_until_done()
        assert not any(e for e in io.events if e[0] in ("key", "unit"))
        return sp, rep, io.events

    def stale(sp, stream, q, msgs):
        if sp.goal == "ilk":
            sp.update_goal("düzeltme")
            threading.Timer(.04, lambda: stream.set_frame(_textured_frame())).start()
            return dict(action="ui", plan=["eski"], state_note="eski",
                        steps=[dict(op="type", text="eski")])
        text = msgs[1]["content"][0]["text"]
        assert all(word in text for word in ("düzeltme", "komşuya dokunma", "alan dolu"))
        assert sp.verify is None
        return dict(action="done")
    sp, rep, events = trial(stale)
    assert not events and not sp._plan and not sp._state_note and not rep.done
    assert rep.brain_calls == 2

    def lost(sp, stream, q, msgs):
        q.fg = 200
        return dict(action="interact", button="left")
    _, rep, events = trial(lost)
    assert not events and rep.stop_reason == "focus_lost"

    def background(sp, stream, q, msgs):
        img = stream.latest().bgr.copy()
        img[:40, :] = 255 - img[:40, :]
        stream.set_frame(img)
        return dict(action="interact", button="left", hold_s=.05)
    sp, rep, events = trial(background)
    assert rep.stop_reason == "no_progress" and not sp._history[0].screen_changed
    assert events.count(("button", "left", True)) == 1
    _, rep, events = trial(background, lambda: None)
    assert not events and not rep.done and rep.stop_reason == "target_unavailable"
    delayed = iter([False, True])
    _, rep, events = trial(background, lambda: next(delayed))
    assert rep.done and not events and rep.brain_calls == 1
    _, rep, events = trial(background, lambda: True)
    assert rep.done and rep.stop_reason == "already_satisfied" and not events and not rep.brain_calls

    def late_change(sp, stream, q, msgs):
        if not sp._state_note:
            stream.set_frame(255 - stream.latest().bgr)
            return dict(action="ui", steps=[dict(op="click", xy=[.5, .5])])
        return dict(action="done")
    _, rep, events = trial(late_change)
    assert not events and not rep.done and rep.brain_calls == 2


def test_windows_ocr_items_png_normalization_and_failures() -> None:
    from types import SimpleNamespace as NS
    from core.spine import grounding
    from tools import screen_text

    bgr = np.zeros((50, 100, 3), dtype=np.uint8)
    bgr[:, :50], bgr[:, 50:] = (10, 80, 200), (200, 30, 10)
    seen: dict[str, Any] = {}

    async def fake(png: bytes, lang: str):
        seen.update(png=png, lang=lang)
        return NS(lines=[NS(words=[
            NS(text="  Merhaba  ", bounding_rect=NS(x=10.0, y=8.0, width=30.0, height=12.0)),
            NS(text="x" * 80, bounding_rect=NS(x=90.0, y=40.0, width=40.0, height=30.0)),
            NS(text="   ", bounding_rect=NS(x=0.0, y=0.0, width=5.0, height=5.0)),
            NS(text="dışarı", bounding_rect=NS(x=-10.0, y=-5.0, width=4.0, height=4.0)),
        ])]), "tr-TR"

    with patch.object(screen_text, "_ocr_async", fake):
        items = grounding.windows_ocr_items(bgr)
    assert seen["lang"] == "" and seen["png"][:4] == b"\x89PNG"
    decoded = cv2.imdecode(np.frombuffer(seen["png"], dtype=np.uint8), cv2.IMREAD_COLOR)
    assert decoded is not None and np.array_equal(decoded, bgr)
    assert not grounding._WIN_OCR_LOCK.locked()
    assert [(i["label"], i["bbox"], i["conf"], i["source"]) for i in items] == [
        ("Merhaba", [0.1, 0.16, 0.4, 0.4], 0.5, "ocr"),
        ("x" * 60, [0.9, 0.8, 1.0, 1.0], 0.5, "ocr"),
    ]
    assert len(grounding.fuse_anchors(items, frame_ts=1.0, world_epoch=1)) == 2

    async def raises(png, lang):
        raise ImportError("winsdk yok")

    async def none(png, lang):
        return None, ""

    for bad in (raises, none):
        with patch.object(screen_text, "_ocr_async", bad):
            assert grounding.windows_ocr_items(bgr) == []
        assert not grounding._WIN_OCR_LOCK.locked()


def test_windows_ocr_items_timeout_single_flight_and_lock_recovery() -> None:
    from types import SimpleNamespace as NS
    from core.spine import grounding
    from tools import screen_text

    bgr = np.full((20, 40, 3), 128, dtype=np.uint8)
    started, release, calls = threading.Event(), threading.Event(), []

    async def slow(png, lang):
        calls.append(1)
        started.set()
        release.wait(2)
        return NS(lines=[]), "tr"

    lock = grounding._WIN_OCR_LOCK
    with patch.object(screen_text, "_ocr_async", slow), patch.object(grounding, "_WIN_OCR_TIMEOUT_S", 0.02):
        try:
            assert grounding.windows_ocr_items(bgr) == []
            assert started.wait(1.0) and lock.locked()
            assert grounding.windows_ocr_items(bgr) == [] and len(calls) == 1
        finally:
            release.set()
        assert lock.acquire(timeout=2)
        lock.release()


def test_arac_inspect_ocr_routes_status_and_fallback() -> None:
    from types import SimpleNamespace as NS
    from core.arac import spine as arac_spine
    from core.spine import grounding
    from core.turn import eyes as eyes_mod
    from tools import screen_text

    bgr = np.full((10, 20, 3), 7, dtype=np.uint8)
    calls: list[dict[str, Any]] = []
    closed: list[bool] = []

    class FakeGrounder:
        def __init__(self, *, enabled: bool = True) -> None:
            self.last_ms = 12.5

        def detect(self, frame, **kw):
            calls.append({"frame": frame, **kw})
            return ()

        def close(self) -> None:
            closed.append(True)

    def run(include_ocr: bool) -> str:
        calls.clear()
        pkt = NS(bgr=bgr, ts=1.25, backend="test")
        with patch.object(arac_spine, "_resolve_hwnd", return_value=(4321, "Notepad", "")), \
                patch("core.spine.LocalGrounder", FakeGrounder), \
                patch("core.spine.grab_window_once", return_value=pkt), \
                patch("core.spine.render_som_jpeg", return_value=(b"jpg", 20, 10)), \
                patch("core.spine.format_anchor_table", return_value="[1] ocr: Dosya"), \
                patch.object(eyes_mod, "armed", return_value=False), \
                patch.object(eyes_mod, "brain_vision_model", return_value=""):
            return arac_spine._run_inspect("Notepad", include_ocr)

    words = [{"label": "Dosya", "bbox": [0.1, 0.1, 0.3, 0.25], "conf": 0.5, "source": "ocr"}]
    with patch.object(grounding, "windows_ocr_items", side_effect=AssertionError("çağrılmamalı")):
        off = run(False)
    assert calls[0]["modes"] == ("icon", "object") and calls[0]["extra_raw"] == []
    assert "OCR=kapalı" in off and "yerel işçi 12.5 ms" in off and "Windows OCR" not in off

    with patch.object(grounding, "windows_ocr_items", return_value=words):
        hit = run(True)
    assert calls[0]["frame"] is bgr and calls[0]["extra_raw"] == words and calls[0]["modes"] == ("icon", "object")
    assert calls[0]["frame_ts"] == 1.25 and calls[0]["world_epoch"] == 1
    assert "OCR=Windows OCR" in hit and "RapidOCR" not in hit and "yerel işçi 12.5 ms" in hit

    with patch.object(grounding, "windows_ocr_items", return_value=[]):
        miss = run(True)
    assert calls[0]["modes"] == ("icon", "object", "ocr") and calls[0]["extra_raw"] == []
    assert "OCR=RapidOCR istendi" in miss and "Windows OCR" not in miss

    async def missing(png, lang):
        raise ImportError("winsdk yok")

    with patch.object(screen_text, "_ocr_async", missing):
        failed = run(True)
    assert calls[0]["modes"] == ("icon", "object", "ocr") and calls[0]["extra_raw"] == []
    assert "OCR=RapidOCR istendi" in failed and not grounding._WIN_OCR_LOCK.locked()
    assert len(closed) == 4 and all(closed)


def main() -> int:
    tests = [
        test_engine_live_readback,
        test_scoped_proof,
        test_revision_noise_and_readback,
        test_calibration_symmetry_probe_chunking_and_clamp,
        test_click_desktop_mods_and_settle_order,
        test_visual_grid_echo_and_native_crop,
        test_parse_action_json_five_primitives,
        test_adaptive_effort_and_length_fallback,
        test_interruptible_esc_stop_and_wgc_static_fallback,
        test_arac_spine_integration_and_personality_bridge,
        test_arac_spine_unapplied_steering_blocks_verification,
        test_3d_ui_block_pitch_clamp_and_move_stuck,
        test_windows_ocr_items_png_normalization_and_failures,
        test_windows_ocr_items_timeout_single_flight_and_lock_recovery,
        test_arac_inspect_ocr_routes_status_and_fallback,
    ]
    for fn in tests:
        fn()
        print(f"PASS {fn.__name__}")
    print(f"ALL {len(tests)}/{len(tests)} PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
