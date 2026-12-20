"""Offline tests for the unified real-time spine (`core/spine` + `core/arac/spine.py`).

Covers:
1. Lock-free SharedSpineState epoch preemption (stale cloud policy rejected when world_epoch advances).
2. MotorArbiter safety invariants: guaranteed key/button release on Esc, focus loss, window close,
   sub-pixel float remainder accumulation for 3D camera moves, and same-PID/owned-popup focus grace.
3. Loop 0 CPU SIMD TemplateTracker + MotionSensor + PidAim on a moving 60 Hz synthetic scene.
4. Loop 1 anchor IoU deduplication (UIA > OCR > Object > Icon priority) + Set-of-Mark JPEG rendering.
5. Full 3-loop async LiveSpine run (synthetic 60 Hz stream + fake brain + live mid-task `update_goal()`
   + stale response rejection + budget cap stop + clean shutdown with zero stuck keys).
6. Tool registry contract (`live_control` registered cleanly, `inspect` / `status` / `stop` safe).
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import threading
import time
from types import SimpleNamespace

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.spine import (  # noqa: E402
    ControlMode,
    FramePacket,
    LiveSpine,
    LocalGrounder,
    MotionSensor,
    MotorArbiter,
    PidAim,
    PolicySpec,
    ServoBehavior,
    SharedSpineState,
    SpineConfig,
    TemplateTracker,
    WindowStream,
    format_anchor_table,
    fuse_anchors,
    parse_policy_json,
    render_som_jpeg,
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
    def __init__(self, *, fg: int = 100, alive: bool = True, esc: bool = False, same: bool = True) -> None:
        self.fg = fg
        self.alive = alive
        self.esc = esc
        self.same = same

    def foreground(self) -> int:
        return self.fg

    def window_alive(self, hwnd: int) -> bool:
        return self.alive

    def same_or_owned(self, fg: int, target: int) -> bool:
        return self.same and fg == target

    def esc_or_pause_pressed(self) -> bool:
        return self.esc


def test_epoch_preemption_rejects_stale_policy() -> None:
    st = SharedSpineState()
    ep0 = st.world_epoch
    st.emit_interrupt("MODE_FLIP", {"mode": "cursor"}, bump_epoch=True)
    assert st.world_epoch == ep0 + 1
    stale = PolicySpec(policy_id=1, world_epoch=ep0, goal_text="g", behavior=ServoBehavior.EXPLORE_SCAN)
    assert not st.install_policy(stale, require_epoch=ep0)
    assert st.active_policy is None
    fresh = PolicySpec(policy_id=2, world_epoch=st.world_epoch, goal_text="g", behavior=ServoBehavior.EXPLORE_SCAN)
    assert st.install_policy(fresh, require_epoch=st.world_epoch)
    assert st.active_policy is fresh


def test_motor_arbiter_focus_esc_and_subpixel_accumulator() -> None:
    io = _FakeIO()
    q = _FakeQuery(fg=100, alive=True, esc=False, same=True)
    m = MotorArbiter(100, backend=io, query=q, dry_run=False)
    try:
        assert m.set_held_keys(["w", "shift"])
        assert m.set_held_buttons(["left"])
        assert m.held_state() == (("shift", "w"), ("left",))

        # Sub-pixel float remainder accumulation: 4 x 0.3 = 1.2 -> emits at least 1 pixel
        for _ in range(4):
            assert m.move_relative(0.3, 0.0)
        rel_dx = sum(e[1] for e in io.events if e[0] == "rel")
        assert rel_dx == 1, f"expected accumulated dx=1, got {rel_dx}"

        # Focus loss immediately releases all held keys & buttons
        q.fg = 999
        assert not m.set_held_keys(["w"])
        assert m.held_state() == ((), ())
        up_keys = [e for e in io.events if e[0] == "key" and e[2] is False]
        up_btns = [e for e in io.events if e[0] == "btn" and e[2] is False]
        assert len(up_keys) >= 2 and len(up_btns) >= 1

        # Esc hard-stops the arbiter permanently
        q.fg = 100
        assert m.set_held_keys(["a"])
        q.esc = True
        assert m.check_safety() == "esc_pressed"
        assert m.stopped and m.held_state() == ((), ())
    finally:
        m.close()


def test_template_tracker_motion_and_pid_aim() -> None:
    tr = TemplateTracker(min_conf=0.50)
    ms = MotionSensor()
    pid = PidAim()

    def make_frame(cx: int, cy: int, red_border: bool = False) -> np.ndarray:
        img = np.full((180, 320, 3), (35, 45, 35), dtype=np.uint8)
        cv2.rectangle(img, (cx - 14, cy - 14), (cx + 14, cy + 14), (20, 180, 240), -1)
        cv2.circle(img, (cx, cy), 6, (240, 60, 40), -1)
        if red_border:
            img[:14, :, :] = (0, 0, 250)
            img[-14:, :, :] = (0, 0, 250)
            img[:, :14, :] = (0, 0, 250)
            img[:, -14:, :] = (0, 0, 250)
        return img

    f0 = make_frame(100, 90)
    assert tr.seed(f0, (84 / 320, 74 / 180, 116 / 320, 106 / 180), epoch=1, ts=1.0)
    ms.update(f0)

    f1 = make_frame(120, 96)
    res = tr.update(f1, epoch=1, ts=1.05)
    assert res is not None and not res.lost and res.confidence > 0.7
    tcx = 0.5 * (res.bbox_norm[0] + res.bbox_norm[2]) * 320
    assert abs(tcx - 120) < 6.0, f"tracker drifted: {tcx}"

    # PID aims left (negative dx) because target x=120 < center x=160
    dx, dy = pid.step((tcx / 320.0, 96 / 180.0))
    assert dx < 0 and dy >= 0

    # Sudden red-border flash triggers sudden_change
    f2 = make_frame(120, 96, red_border=True)
    rd = ms.update(f2)
    assert rd.sudden_change and rd.red_edge_frac > 0.5


def test_grounding_fusion_and_som_render() -> None:
    raw = [
        {"label": "icon", "bbox": [0.10, 0.10, 0.20, 0.20], "conf": 0.9, "source": "icon"},
        {"label": "Save", "bbox": [0.105, 0.102, 0.198, 0.198], "conf": 0.85, "source": "ocr"},
        {"label": "tree", "bbox": [0.60, 0.30, 0.80, 0.85], "conf": 0.72, "source": "object"},
    ]
    anchors = fuse_anchors(raw, frame_ts=1.0, world_epoch=2)
    assert len(anchors) == 2
    assert anchors[0].label == "Save" and anchors[0].source == "ocr"
    assert anchors[1].label == "tree" and anchors[1].source == "object"
    tbl = format_anchor_table(anchors)
    assert "[1]" in tbl and "Save" in tbl and "tree" in tbl

    img = np.full((360, 640, 3), 40, dtype=np.uint8)
    jpg, w, h = render_som_jpeg(img, anchors, long_edge=480, crosshair=True)
    assert len(jpg) > 500 and w == 480 and h == 270


def test_parse_policy_json() -> None:
    raw = '```json\n{"thought":"ok","done":false,"behavior":"track_approach","target_bbox_norm":[0.4,0.4,0.6,0.6],"move_keys":["w"],"on_stuck_keys":["space"],"timeout_s":2.5}\n```'
    pol, done, summary, thought = parse_policy_json(raw, policy_id=7, world_epoch=3, goal_text="walk")
    assert not done and pol is not None
    assert pol.behavior == ServoBehavior.TRACK_AND_APPROACH
    assert pol.move_keys == ("w",) and pol.on_stuck_keys == ("space",)
    assert thought == "ok"


def test_full_three_loop_async_spine_and_live_steering() -> None:
    frame_idx = [0]

    def synth_grab() -> FramePacket:
        frame_idx[0] += 1
        x = 120 + (frame_idx[0] * 2) % 80
        img = np.full((180, 320, 3), 30, dtype=np.uint8)
        cv2.rectangle(img, (x - 12, 78), (x + 12, 102), (40, 220, 250), -1)
        return FramePacket(frame_id=frame_idx[0], ts=time.monotonic(), bgr=img, rect=(0, 0, 320, 180), backend="synthetic")

    io = _FakeIO()
    q = _FakeQuery(fg=42, alive=True, esc=False, same=True)
    stream = WindowStream(42, target_fps=60, synthetic_grab=synth_grab)
    motor = MotorArbiter(42, backend=io, query=q, dry_run=False)
    grounder = LocalGrounder(enabled=False)

    calls = [0]
    saw_new_goal = threading.Event()

    def fake_brain(user_text: str, _b64: str) -> tuple[str, float, str]:
        calls[0] += 1
        if "yeni hedef" in user_text:
            saw_new_goal.set()
            return json.dumps({"thought": "finished new goal", "done": True, "summary": "Yeni hedef bitti."}), 0.001, "fake-1214"
        return json.dumps({
            "thought": "approaching target",
            "done": False,
            "behavior": "track_approach",
            "target_bbox_norm": [0.35, 0.4, 0.50, 0.6],
            "move_keys": ["w"],
            "timeout_s": 0.4,
        }), 0.001, "fake-1214"

    cfg = SpineConfig(target_fps=60, ground_hz=5.0, brain_heartbeat_s=0.4, max_duration_s=4.0, enable_gpu_grounding=False)
    spine = LiveSpine(
        42,
        "eski hedef",
        cfg=cfg,
        stream=stream,
        motor=motor,
        grounder=grounder,
        brain_call=fake_brain,
        mode_detector=lambda _r: ControlMode.CAMERA_3D,
    )

    def steer_later() -> None:
        time.sleep(0.25)
        spine.update_goal("yeni hedef")

    threading.Thread(target=steer_later, daemon=True).start()
    rep = spine.run_until_done()
    assert rep.done and rep.stop_reason == "done", f"unexpected report: {rep}"
    assert saw_new_goal.is_set()
    assert rep.loop0_frames >= 5
    assert rep.cost_usd > 0
    assert motor.held_state() == ((), ()), "must release all keys on finish"


def test_win32input_contract_matches_motor_arbiter() -> None:
    from tools import input_hands

    for attr in ("key", "unit", "move_rel", "button", "click_at_down", "click_at_up"):
        assert hasattr(input_hands.Win32Input, attr), f"Win32Input missing {attr}"


def test_tool_registry_live_control() -> None:
    from core.arac import kayit

    a = kayit.get("live_control")
    assert a is not None and a.etki == "gorev"
    res = a.yurut({"action": "status"}, SimpleNamespace(cancel_event=None))
    assert "Canlı kontrol" in res


def test_redteam_hardening_guards() -> None:
    # 1. Flat (zero-variance) frame is rejected by TemplateTracker.seed (no false sky/solid lock)
    flat = np.full((180, 320, 3), 128, dtype=np.uint8)
    trk = TemplateTracker()
    assert not trk.seed(flat, (100 / 320, 60 / 180, 140 / 320, 100 / 180), epoch=1, ts=1.0)
    assert trk.update(flat, epoch=1, ts=1.05) is None

    # 2. MotorArbiter blocks synthetic escape tap
    io = _FakeIO()
    q = _FakeQuery(fg=42, alive=True, esc=False, same=True)
    motor = MotorArbiter(42, backend=io, query=q, dry_run=False)
    assert motor.tap_key("escape") is False
    assert motor.tap_key("esc") is False
    assert not any(ev[0] == "key" for ev in io.events)

    # 3. CLICK_ANCHOR in CAMERA_3D must NOT warp absolute cursor
    idx = [0]

    def synth_grab() -> FramePacket:
        idx[0] += 1
        img = np.full((180, 320, 3), 30, dtype=np.uint8)
        cv2.rectangle(img, (120, 70), (160, 110), (40, 220, 250), -1)
        return FramePacket(frame_id=idx[0], ts=time.monotonic(), bgr=img, rect=(0, 0, 320, 180), backend="synthetic")

    io2 = _FakeIO()
    q2 = _FakeQuery(fg=42, alive=True, esc=False, same=True)
    stream = WindowStream(42, target_fps=60, synthetic_grab=synth_grab)
    motor2 = MotorArbiter(42, backend=io2, query=q2, dry_run=False)
    grounder = LocalGrounder(enabled=False)
    calls = [0]

    def brain_click_in_3d(_text: str, _b64: str) -> tuple[str, float, str]:
        calls[0] += 1
        if calls[0] == 1:
            return json.dumps({
                "thought": "try click anchor in 3d",
                "done": False,
                "behavior": "click_anchor",
                "target_bbox_norm": [0.4, 0.4, 0.5, 0.5],
                "timeout_s": 0.4,
            }), 0.0005, "fake"
        return json.dumps({"thought": "recovered", "done": True, "summary": "ok"}), 0.0005, "fake"

    cfg = SpineConfig(target_fps=60, ground_hz=5.0, brain_heartbeat_s=0.3, max_duration_s=3.0, enable_gpu_grounding=False)
    spine = LiveSpine(
        42,
        "test click guard",
        cfg=cfg,
        stream=stream,
        motor=motor2,
        grounder=grounder,
        brain_call=brain_click_in_3d,
        mode_detector=lambda _r: ControlMode.CAMERA_3D,
    )
    rep = spine.run_until_done()
    assert rep.done
    assert not any(ev[0] == "click_at" for ev in io2.events), "CLICK_ANCHOR must not warp in CAMERA_3D"


def test_run_live_cancel_and_update_goal_steering() -> None:
    from unittest.mock import patch
    from core.arac import spine as spine_tool
    from core.turn import addenda, lane, voice_draft

    class _FakeLiveSpine:
        last_instance = None

        def __init__(self, hwnd, goal, cfg=None):
            self.hwnd = hwnd
            self.goal = goal
            self.cfg = cfg
            self.updated_goals: list[str] = []
            self.stopped_reasons: list[str] = []
            self.done = False
            self._done_ev = threading.Event()
            self._stop_ev = threading.Event()
            _FakeLiveSpine.last_instance = self

        def update_goal(self, new_goal: str) -> None:
            self.goal = new_goal
            self.updated_goals.append(new_goal)
            if "yeni yon" in new_goal:
                self.done = True
                self._stop_ev.set()

        def stop(self, reason: str = "stopped") -> None:
            self.stopped_reasons.append(reason)
            self._stop_ev.set()

        def run_until_done(self):
            self._stop_ev.wait(timeout=1.5)
            self._done_ev.set()
            return SimpleNamespace(
                goal=self.goal,
                model="fake",
                stop_reason=self.stopped_reasons[0] if self.stopped_reasons else ("done" if self.done else "timeout"),
                done=self.done,
                summary="ok" if self.done else "",
                elapsed_s=0.1,
                loop0_frames=6,
                loop0_fps=60.0,
                loop1_runs=1,
                loop1_median_ms=10.0,
                loop2_calls=1,
                loop2_stale_dropped=0,
                loop2_median_ms=10.0,
                cost_usd=0.0,
                events_sent=0,
                capture_backend="synthetic",
                history=[],
            )

    # 1. Hard cancel stops immediately with stop_reason == "cancelled"
    cancel_ev = threading.Event()
    with patch("core.spine.LiveSpine", _FakeLiveSpine), \
         patch.object(spine_tool, "_resolve_hwnd", return_value=(42, "Fake", "")):
        def _cancel_later() -> None:
            time.sleep(0.08)
            cancel_ev.set()

        threading.Thread(target=_cancel_later, daemon=True).start()
        out = spine_tool._run_live({"window": "Fake", "goal": "ilk hedef", "seconds": 5}, SimpleNamespace(cancel_event=cancel_ev))
    assert "durum=cancelled" in out, out
    assert _FakeLiveSpine.last_instance.stopped_reasons[0] == "cancelled"

    # 2. Addressed mid-task revision calls update_goal without killing the spine; durum/belirsiz ignored
    addenda.reset_for_tests()
    hold = voice_draft.SpeechHold()
    cancel_ev2 = threading.Event()
    turn_id = "spine-steer-test"
    with patch("core.spine.LiveSpine", _FakeLiveSpine), \
         patch.object(spine_tool, "_resolve_hwnd", return_value=(42, "Fake", "")), \
         patch.object(lane, "turn_task", return_value=turn_id), \
         voice_draft.proposal(hold, 0, cancel_ev2, None):
        def _steer_later() -> None:
            time.sleep(0.06)
            addenda.push(turn_id, "hava nasil", kaynak="durum")
            addenda.push(turn_id, "biri konustu", kaynak="belirsiz")
            time.sleep(0.08)
            addenda.push(turn_id, "yeni yon sec", kaynak="ara")
            hold.revise()

        threading.Thread(target=_steer_later, daemon=True).start()
        out2 = spine_tool._run_live({"window": "Fake", "goal": "ilk hedef", "seconds": 5}, SimpleNamespace(cancel_event=cancel_ev2))
    inst = _FakeLiveSpine.last_instance
    assert "tamamlandı=True" in out2 and "durum=done" in out2, out2
    assert len(inst.updated_goals) == 1 and "yeni yon sec" in inst.updated_goals[0], inst.updated_goals
    assert not inst.stopped_reasons, inst.stopped_reasons
    leftover = addenda.drain(turn_id)
    assert [e["kaynak"] for e in leftover] == ["durum", "belirsiz"], leftover
    addenda.reset_for_tests()


def test_focus_loss_stops_spine_and_releases_keys() -> None:
    idx = [0]

    def synth_grab() -> FramePacket:
        idx[0] += 1
        img = np.full((180, 320, 3), 40, dtype=np.uint8)
        return FramePacket(frame_id=idx[0], ts=time.monotonic(), bgr=img, rect=(0, 0, 320, 180), backend="synthetic")

    io = _FakeIO()
    q = _FakeQuery(fg=42, alive=True, esc=False, same=True)
    stream = WindowStream(42, target_fps=60, synthetic_grab=synth_grab)
    motor = MotorArbiter(42, backend=io, query=q, dry_run=False)
    grounder = LocalGrounder(enabled=False)

    def hold_brain(_text: str, _b64: str) -> tuple[str, float, str]:
        return json.dumps({
            "thought": "hold w",
            "done": False,
            "behavior": "interact_hold",
            "move_keys": ["w"],
            "hold_button": "left",
            "timeout_s": 5.0,
        }), 0.0, "fake"

    cfg = SpineConfig(target_fps=60, ground_hz=5.0, brain_heartbeat_s=2.0, max_duration_s=4.0, enable_gpu_grounding=False)
    spine = LiveSpine(42, "focus test", cfg=cfg, stream=stream, motor=motor, grounder=grounder, brain_call=hold_brain,
                      mode_detector=lambda _r: ControlMode.CAMERA_3D)

    def lose_focus_later() -> None:
        time.sleep(0.15)
        q.fg = 999

    threading.Thread(target=lose_focus_later, daemon=True).start()
    rep = spine.run_until_done()
    assert rep.stop_reason == "focus_lost", f"expected focus_lost, got {rep.stop_reason}"
    assert motor.held_state() == ((), ())


def test_single_live_control_gate_registry() -> None:
    from core.arac import kayit

    names = set(kayit.adlar("beyin"))
    assert "live_control" in names
    assert "visual_play" not in names
    assert "play_session" not in names
    assert "cua" not in names


def main() -> None:
    tests = [
        test_epoch_preemption_rejects_stale_policy,
        test_motor_arbiter_focus_esc_and_subpixel_accumulator,
        test_template_tracker_motion_and_pid_aim,
        test_grounding_fusion_and_som_render,
        test_parse_policy_json,
        test_full_three_loop_async_spine_and_live_steering,
        test_win32input_contract_matches_motor_arbiter,
        test_tool_registry_live_control,
        test_redteam_hardening_guards,
        test_run_live_cancel_and_update_goal_steering,
        test_focus_loss_stops_spine_and_releases_keys,
        test_single_live_control_gate_registry,
    ]
    for fn in tests:
        fn()
        print(f"[PASS] {fn.__name__}")
    print(f"\n{len(tests)}/{len(tests)} passed")


if __name__ == "__main__":
    main()
