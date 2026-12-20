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
import tempfile
import threading
import time
from types import SimpleNamespace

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
    measure_visual_shift,
    parse_memory_json,
    parse_policy_json,
    render_som_jpeg,
)
from core.spine.controller import COMPACT_PROMPT  # noqa: E402
from core.spine.state import ReflexTelemetry  # noqa: E402
from core.spine.tracker import ApproachGuard  # noqa: E402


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


def test_strict_policy_json_contract() -> None:
    def parse(raw: str):
        return parse_policy_json(raw, policy_id=11, world_epoch=5, goal_text="strict goal")

    def assert_invalid(raw: str) -> None:
        pol, done, summary, thought = parse(raw)
        assert pol is None and not done and summary == "", (raw, pol, done, summary, thought)
        assert thought == raw.strip()[:180], (raw, thought)

    full = {
        "thought": "strict full policy",
        "done": False,
        "done_after": True,
        "summary": "summary text",
        "behavior": "action_chunk",
        "target_anchor_id": "3",
        "target_label": "Tree",
        "target_bbox_norm": [0.1, 0.2, 0.3, 0.4],
        "move_keys": ["W", "space"],
        "on_stuck_keys": ["space"],
        "action_chunk": [
            {"key": "e"},
            {"key": "e", "sec": 0.1},
            {"hold": "w", "sec": 0.5},
            {"move": [25, 0]},
            {"text": "hello", "enter": True},
            {"wait": 0.2},
        ],
        "hold_button": "left",
        "click_button": "RIGHT",
        "double_click": True,
        "type_text": "hi",
        "press_enter": True,
        "yaw_rate_px": 99,
        "pitch_rate_px": -99,
        "aim_at_norm": [0.5, 0.5],
        "turn_yaw_deg": 200,
        "turn_pitch_deg": -80,
        "stop_condition": "anchor_reached",
        "timeout_s": 4.0,
        "mode": "camera_3d",
        "memory": {"lesson": "ignored by policy parser"},
    }
    pol, done, summary, thought = parse(json.dumps(full))
    assert not done and pol is not None
    assert pol.behavior == ServoBehavior.ACTION_CHUNK
    assert pol.target_anchor_id == "3" and pol.target_label == "Tree"
    assert pol.target_bbox_norm == (0.1, 0.2, 0.3, 0.4)
    assert pol.move_keys == ("w", "space") and pol.on_stuck_keys == ("space",)
    assert pol.action_chunk == tuple(full["action_chunk"])
    assert pol.hold_button == "left" and pol.click_button == "right"
    assert pol.double_click is True and pol.press_enter is True and pol.done_after is True
    assert pol.type_text == "hi" and pol.aim_at_norm == (0.5, 0.5)
    assert pol.yaw_rate_px == 35.0 and pol.pitch_rate_px == -25.0
    assert pol.turn_yaw_deg == 135.0 and pol.turn_pitch_deg == -60.0
    assert pol.stop_condition == "anchor_reached" and pol.timeout_s == 4.0
    assert summary == "summary text" and thought == "strict full policy"

    pol, done, summary, thought = parse(
        '```json\r\n{"thought":"idle legacy","behavior":"idle","timeout_s":0.3}\r\n```'
    )
    assert not done and pol is not None and pol.behavior == ServoBehavior.IDLE
    assert pol.click_button == "left" and pol.stop_condition == "timeout"
    assert pol.move_keys == () and pol.on_stuck_keys == () and pol.action_chunk == ()
    assert pol.target_anchor_id is None and pol.target_label is None and pol.target_bbox_norm is None
    assert pol.hold_button is None and pol.type_text is None and pol.aim_at_norm is None
    assert pol.timeout_s == 0.3 and summary == "" and thought == "idle legacy"

    pol, done, summary, thought = parse("```\n{\"behavior\":\"idle\",\"thought\":\"bare fence\"}\n```")
    assert not done and pol is not None and pol.behavior == ServoBehavior.IDLE
    assert pol.timeout_s == 3.0 and thought == "bare fence"

    pol, done, summary, thought = parse(json.dumps({
        "behavior": "idle",
        "target_anchor_id": None,
        "target_label": None,
        "target_bbox_norm": None,
        "hold_button": None,
        "type_text": None,
        "aim_at_norm": None,
        "action_chunk": [],
        "move_keys": [],
        "on_stuck_keys": [],
        "turn_pitch_deg": 45.0,
        "timeout_s": 12.0,
    }))
    assert not done and pol is not None and pol.turn_pitch_deg == 45.0 and pol.timeout_s == 12.0

    pol, done, summary, thought = parse(
        json.dumps({"thought": "t", "done": True, "summary": "s"})
    )
    assert pol is None and done and summary == "s" and thought == "t"
    pol, done, summary, thought = parse(json.dumps({"thought": "only thought", "done": True}))
    assert pol is None and done and summary == "only thought" and thought == "only thought"

    track = parse(json.dumps({
        "behavior": "track_approach",
        "timeout_s": 1.0,
        "aim_at_norm": [0.4, 0.5],
        "target_anchor_id": None,
        "mode": "camera_3d",
    }))
    assert not track[1] and track[0] is not None
    assert track[0].behavior == ServoBehavior.TRACK_AND_APPROACH and track[0].move_keys == ()

    interact = parse(json.dumps({
        "behavior": "interact_hold",
        "hold_button": "left",
        "timeout_s": 0.3,
        "memory": {"subgoals": "x"},
    }))
    assert not interact[1] and interact[0] is not None
    assert interact[0].hold_button == "left" and interact[0].timeout_s == 0.3

    invalid_inputs = [
        '{}', '{"action":"idle"}', '{"behavior":"aim_at"}',
        '{"behavior":"track_approach","timeout_s":1}', '{"behavior":"explore_scan"}',
        "",
        "   ",
        "[]",
        "42",
        '"hello"',
        '{"behavior":"idle"',
        'Here is the policy: {"behavior":"idle"}',
        '{"behavior":"idle"} thanks',
        '{"behavior":"idle"}{"behavior":"idle"}',
        '```json\n{"behavior":"idle"}',
        'Here\n```json\n{"behavior":"idle"}\n```',
        '```json\n{"behavior":"idle"}\n```\nDone',
        '```python\n{"behavior":"idle"}\n```',
        '```json\n{"a":1}\n```\n```json\n{"b":2}\n```',
        '{"behavior":"idle","behavior":"explore_scan"}',
        '{"behavior":"idle","memory":{"lesson":"a","lesson":"b"}}',
        '{"behavior":"idle","timeout_s":NaN}',
        '{"behavior":"idle","timeout_s":Infinity}',
        '{"behavior":"idle","timeout_s":-Infinity}',
        '{"behavior":"idle","memory":{"lesson":1e999}}',
        '{"behavior":"dance"}',
        '{"behavior":""}',
        '{"behavior":null}',
        '{"behavior":1}',
        '{"behavior":true}',
        '{"thought":null}',
        '{"thought":5}',
        '{"summary":null}',
        '{"summary":5}',
        '{"done":true,"summary":5}',
        '{"done":true,"summary":null}',
        '{"done":"true"}',
        '{"done":1}',
        '{"done_after":1}',
        '{"double_click":"false"}',
        '{"press_enter":1}',
        '{"target_bbox_norm":"[0.1,0.2,0.3,0.4]"}',
        '{"target_bbox_norm":[0.1,0.2,0.3]}',
        '{"target_bbox_norm":[0.1,0.2,0.3,0.4,0.5]}',
        '{"target_bbox_norm":[false,0.2,0.3,0.4]}',
        '{"target_bbox_norm":["0.1",0.2,0.3,0.4]}',
        '{"target_bbox_norm":[-0.1,0.2,0.3,0.4]}',
        '{"target_bbox_norm":[0.1,0.2,1.1,0.4]}',
        '{"target_bbox_norm":[0.6,0.2,0.4,0.4]}',
        '{"target_bbox_norm":[0.2,0.2,0.2,0.4]}',
        '{"target_bbox_norm":[0.2,0.2,0.4,0.2]}',
        '{"target_bbox_norm":{"x1":0.1,"y1":0.2,"x2":0.3,"y2":0.4}}',
        '{"aim_at_norm":"[0.5,0.5]"}',
        '{"aim_at_norm":[0.5]}',
        '{"aim_at_norm":[0.5,0.5,0.5]}',
        '{"aim_at_norm":[true,0.5]}',
        '{"aim_at_norm":["0.5",0.5]}',
        '{"aim_at_norm":[-0.1,0.5]}',
        '{"aim_at_norm":[0.5,1.1]}',
        '{"move_keys":"w"}',
        '{"move_keys":null}',
        '{"move_keys":[1]}',
        '{"move_keys":[null]}',
        '{"move_keys":[""]}',
        '{"move_keys":[" "]}',
        '{"move_keys":["notakey"]}',
        '{"move_keys":["foo+bar"]}',
        '{"move_keys":["win"]}',
        '{"move_keys":["escape"]}',
        '{"move_keys":["esc"]}',
        '{"move_keys":["w","a","s","d","space"]}',
        '{"on_stuck_keys":"space"}',
        '{"on_stuck_keys":["space","w","a"]}',
        '{"on_stuck_keys":["win"]}',
        '{"on_stuck_keys":["escape"]}',
        '{"click_button":"side"}',
        '{"click_button":""}',
        '{"click_button":null}',
        '{"click_button":1}',
        '{"hold_button":"side"}',
        '{"hold_button":""}',
        '{"hold_button":1}',
        '{"hold_button":false}',
        '{"type_text":5}',
        '{"type_text":true}',
        '{"type_text":["x"]}',
        '{"yaw_rate_px":null}',
        '{"yaw_rate_px":"10"}',
        '{"yaw_rate_px":true}',
        '{"pitch_rate_px":[10]}',
        '{"turn_yaw_deg":1e999}',
        '{"turn_pitch_deg":null}',
        '{"stop_condition":"forever"}',
        '{"stop_condition":null}',
        '{"stop_condition":1}',
        '{"stop_condition":""}',
        '{"timeout_s":null}',
        '{"timeout_s":"3"}',
        '{"timeout_s":true}',
        '{"timeout_s":0}',
        '{"timeout_s":-1}',
        '{"timeout_s":0.29}',
        '{"timeout_s":12.1}',
        '{"behavior":"track_approach"}',
        '{"behavior":"track_approach","timeout_s":null}',
        '{"behavior":"track_approach","timeout_s":0}',
        '{"behavior":"track_approach","timeout_s":"2"}',
        '{"behavior":"interact_hold","hold_button":"left"}',
        '{"behavior":"interact_hold","timeout_s":1.0}',
        '{"behavior":"interact_hold","hold_button":null,"timeout_s":1.0}',
        '{"behavior":"interact_hold","hold_button":"left","timeout_s":null}',
        '{"behavior":"action_chunk"}',
        '{"behavior":"action_chunk","action_chunk":[]}',
        '{"behavior":"action_chunk","action_chunk":null}',
        '{"action_chunk":null}',
        '{"action_chunk":{}}',
        '{"action_chunk":["key"]}',
        '{"action_chunk":[1]}',
        '{"action_chunk":[null]}',
        '{"action_chunk":[{}]}',
        '{"action_chunk":[{"jump":1}]}',
        '{"action_chunk":[{"key":"e","wait":0.1}]}',
        '{"action_chunk":[{"key":"e","foo":1}]}',
        '{"action_chunk":[{"move":[1,1],"sec":0.1}]}',
        '{"action_chunk":[{"text":"x","sec":1}]}',
        '{"action_chunk":[{"wait":0.1,"enter":true}]}',
        '{"action_chunk":[{"key":"e","enter":true}]}',
        '{"action_chunk":[{"key":"e","sec":0}]}',
        '{"action_chunk":[{"key":"e","sec":-0.1}]}',
        '{"action_chunk":[{"key":"e","sec":"0.1"}]}',
        '{"action_chunk":[{"key":"e","sec":true}]}',
        '{"action_chunk":[{"key":"e","sec":null}]}',
        '{"action_chunk":[{"key":null}]}',
        '{"action_chunk":[{"key":1}]}',
        '{"action_chunk":[{"key":""}]}',
        '{"action_chunk":[{"key":"win"}]}',
        '{"action_chunk":[{"key":"esc"}]}',
        '{"action_chunk":[{"key":"notakey"}]}',
        '{"action_chunk":[{"hold":null}]}',
        '{"action_chunk":[{"hold":""}]}',
        '{"action_chunk":[{"hold":"escape"}]}',
        '{"action_chunk":[{"hold":"w","sec":0}]}',
        '{"action_chunk":[{"hold":"w","sec":"0.1"}]}',
        '{"action_chunk":[{"hold":"w","sec":false}]}',
        '{"action_chunk":[{"move":[1]}]}',
        '{"action_chunk":[{"move":[1,2,3]}]}',
        '{"action_chunk":[{"move":"1,2"}]}',
        '{"action_chunk":[{"move":[1,"2"]}]}',
        '{"action_chunk":[{"move":[true,1]}]}',
        '{"action_chunk":[{"move":null}]}',
        '{"action_chunk":[{"move":{}}]}',
        '{"action_chunk":[{"move":[]}]}',
        '{"action_chunk":[{"text":""}]}',
        '{"action_chunk":[{"text":5}]}',
        '{"action_chunk":[{"text":true}]}',
        '{"action_chunk":[{"text":null}]}',
        '{"action_chunk":[{"text":"x","enter":"yes"}]}',
        '{"action_chunk":[{"text":"x","enter":1}]}',
        '{"action_chunk":[{"text":"x","enter":null}]}',
        '{"action_chunk":[{"wait":0}]}',
        '{"action_chunk":[{"wait":-1}]}',
        '{"action_chunk":[{"wait":"0.1"}]}',
        '{"action_chunk":[{"wait":true}]}',
        '{"action_chunk":[{"wait":null}]}',
        json.dumps({"action_chunk": [{"wait": 0.1}] * 17}),
    ]
    for raw in invalid_inputs:
        assert_invalid(raw)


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

    spine._probed_3d = True  # Synthetic scene cannot respond to relative mouse input.

    def steer_later() -> None:
        time.sleep(0.75)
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
    from core.spine import encode_b64

    assert encode_b64(b"ok") == "b2s="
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
         patch.object(spine_tool, "_resolve_hwnd", return_value=(42, "Fake", "")), \
         patch("tools.hands.focus_window", return_value=(SimpleNamespace(hwnd=42), True, "")):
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
         patch("tools.hands.focus_window", return_value=(SimpleNamespace(hwnd=42), True, "")), \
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


def test_failover_cost_attribution_and_spine_retry_guard() -> None:
    from unittest.mock import patch
    from core import llm_gateway, model_policy

    # 1. Role is "cheap" and build_chain("spine") excludes Claude unless explicitly requested
    assert model_policy.role_of("spine") == "cheap"
    with patch.object(llm_gateway, "has_keys", return_value=True), \
         patch.object(model_policy, "brain_pairs", return_value=[("bedrock", "eu.anthropic.claude-sonnet-4-6")]), \
         patch.object(model_policy, "cheap_pairs", return_value=[("deploy", "deepseek-ai/deepseek-v4.1-flash-1214")]):
        ch = llm_gateway.build_chain("spine")
        assert all(not model_policy.is_claude_provider(p) for p, _m in ch), f"Claude leaked into spine chain: {ch}"
        assert ("deploy", "deepseek-ai/deepseek-v4.1-flash-1214") in ch

    # 2. _invoke_brain prices using ACTUAL served (provider, model), never req_prov
    spine = LiveSpine(
        42,
        "cost test",
        cfg=SpineConfig(model="deploy:deepseek-ai/deepseek-v4.1-flash-1214", enable_gpu_grounding=False),
        stream=WindowStream(42, synthetic_grab=lambda: None),
        motor=MotorArbiter(42, backend=_FakeIO(), query=_FakeQuery(fg=42), dry_run=True),
        grounder=LocalGrounder(enabled=False),
    )
    fake_resp = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content='{"done":true}'))],
        model="claude-sonnet-4-6",
        usage=SimpleNamespace(prompt_tokens=1_000_000, completion_tokens=0, prompt_cache_hit_tokens=0),
    )
    delta = SimpleNamespace(delta=SimpleNamespace(content='{"done":true}'), finish_reason="stop")
    stream = [SimpleNamespace(choices=[delta], model=fake_resp.model),
              SimpleNamespace(choices=[], usage=fake_resp.usage)]
    with patch("core.llm_gateway.create", return_value=stream), \
         patch("core.llm_gateway.last_served", return_value=("bedrock", "eu.anthropic.claude-sonnet-4-6")):
        _content, usd, used_model = spine._invoke_brain("hi", "AAAA")
        assert _content and spine._first_text_ms >= 0
        delta.finish_reason = None
        assert not spine._invoke_brain("hi", "AAAA")[0]
    assert abs(usd - 3.0) < 1e-6, f"expected Bedrock Sonnet $3.00, got {usd}"
    assert "bedrock" in used_model and "claude-sonnet-4-6" in used_model, used_model

    # 3. create("spine") retries transient HTTP 500 up to 2 times before succeeding
    class _Fake500(RuntimeError):
        status_code = 500

    attempts = [0]

    def _flaky_create(**_kw):
        attempts[0] += 1
        if attempts[0] < 3:
            raise _Fake500("Internal Server Error")
        return fake_resp

    fake_slot = SimpleNamespace(
        provider="deploy",
        key_id="0",
        client=SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=_flaky_create))),
        cooldown=0.0,
        errors=0,
        calls=0,
        disabled=False,
    )
    with patch.object(llm_gateway, "_SPINE_RETRY_DELAYS", (0.0, 0.0)), \
         patch.object(llm_gateway, "_offline_gate", return_value=None), \
         patch.object(llm_gateway, "fuse_check", return_value=None), \
         patch.object(llm_gateway, "budget_gate", return_value=None), \
         patch.object(llm_gateway, "build_chain", return_value=[("deploy", "deepseek-ai/deepseek-v4.1-flash-1214")]), \
         patch.object(llm_gateway, "_healthy_first", side_effect=lambda c: c), \
         patch.object(llm_gateway, "_provider_allowed", return_value=True), \
         patch.object(llm_gateway, "has_keys", return_value=True), \
         patch.object(llm_gateway, "_pick", return_value=fake_slot), \
         patch.object(llm_gateway, "_record", return_value=None), \
         patch.object(llm_gateway, "_note_served", return_value=None):
        resp = llm_gateway.create("spine", messages=[{"role": "user", "content": "hi"}])
    assert resp is fake_resp and attempts[0] == 3, f"expected 3 attempts (2 retries), got {attempts[0]}"
    assert llm_gateway.last_served() == ("deploy", "deepseek-ai/deepseek-v4.1-flash-1214")


def test_cursor_done_after_and_focus_settle() -> None:
    io = _FakeIO()
    q = _FakeQuery(fg=42, alive=True, esc=False, same=True)
    motor = MotorArbiter(42, backend=io, query=q, dry_run=False)
    t0 = time.monotonic()
    assert motor.click_desktop(50, 50, focus_settle_s=0.14)
    assert time.monotonic() - t0 >= 0.12, "focus_settle_s did not sleep"

    idx = [0]

    def synth_grab() -> FramePacket:
        idx[0] += 1
        img = np.full((180, 320, 3), 240, dtype=np.uint8)
        return FramePacket(frame_id=idx[0], ts=time.monotonic(), bgr=img, rect=(0, 0, 320, 180), backend="synthetic")

    calls = [0]

    def one_shot_brain(_text: str, _b64: str) -> tuple[str, float, str]:
        calls[0] += 1
        return json.dumps({
            "thought": "click and type",
            "done": False,
            "done_after": True,
            "summary": "Not yazıldı.",
            "behavior": "click_anchor",
            "target_bbox_norm": [0.2, 0.2, 0.8, 0.8],
            "type_text": "canlı",
            "press_enter": True,
            "timeout_s": 3.0,
        }), 0.0004, "deploy:deepseek-v4.1-flash-1214"

    io2 = _FakeIO()
    spine = LiveSpine(
        42,
        "type live",
        cfg=SpineConfig(target_fps=60, brain_heartbeat_s=2.0, max_duration_s=3.0, enable_gpu_grounding=False),
        stream=WindowStream(42, target_fps=60, synthetic_grab=synth_grab),
        motor=MotorArbiter(42, backend=io2, query=_FakeQuery(fg=42), dry_run=False),
        grounder=LocalGrounder(enabled=False),
        brain_call=one_shot_brain,
        mode_detector=lambda _r: ControlMode.CURSOR,
    )
    rep = spine.run_until_done()
    assert rep.done and rep.stop_reason == "done" and rep.loop2_calls == 1, rep
    assert rep.summary == "Not yazıldı."
    typed = "".join(chr(e[1]) for e in io2.events if e[0] == "unit" and e[2] is True)
    assert typed == "canlı", f"expected 'canlı', got {typed!r}"


def test_combined_approach_releases_walk_before_button() -> None:
    from types import SimpleNamespace
    motor = MotorArbiter(42, backend=_FakeIO(), query=_FakeQuery(fg=42), dry_run=True)
    spine = LiveSpine(42, "approach", cfg=SpineConfig(dry_run=True), motor=motor)
    spine.state.control_mode = ControlMode.CAMERA_3D
    pkt = FramePacket(1, time.monotonic(), np.zeros((180, 320, 3), np.uint8), (0, 0, 320, 180), "synthetic")
    for pid, stalled in enumerate((False, True), start=1):
        pol = PolicySpec(pid, 0, "hold", ServoBehavior.INTERACT_HOLD, move_keys=("w",), hold_button="left")
        motion = SimpleNamespace(flow_mag=0.0 if stalled else 1.0)
        spine._exec_policy_tick(pol, pkt, motion)
        assert motor.held_state() == (("w",), ("left",))
        if stalled:
            spine._stuck_since = time.monotonic() - 0.4
        spine._exec_policy_tick(pol, pkt, motion, 0.5 if stalled else 1.3)
        assert motor.held_state() == ((), ("left",))
        motor.release_all()


def test_long_turn_and_slow_camera() -> None:
    import tempfile
    from pathlib import Path

    with tempfile.TemporaryDirectory() as td:
        cal = CameraCalibrator("slow", store_path=Path(td) / "gain.json")
        tex = np.random.default_rng(9).integers(0, 256, (180, 320, 3), dtype=np.uint8)
        assert not cal.accept_probe(tex, np.roll(tex, 12, axis=1), 240)
        assert cal.accept_probe(tex, np.roll(tex, -12, axis=1), 240)
        assert 4600 < cal.px_per_screen_x < 5500
        motor = MotorArbiter(42, backend=_FakeIO(), query=_FakeQuery(fg=42), dry_run=True)
        spine = LiveSpine(42, "turn", cfg=SpineConfig(dry_run=True), motor=motor, calibrator=cal)
        assert spine._smooth_turn(1537, 0) == (1537, 0)
        spine._stop.set()
        assert spine._smooth_turn(-1537, 0) == (0, 0)


def test_hud_ruler_and_camera_calibrator() -> None:
    import tempfile

    base = np.full((360, 640, 3), 50, dtype=np.uint8)
    j_plain, w1, h1 = render_som_jpeg(base, (), long_edge=480, crosshair=False)
    j_hud, w2, h2 = render_som_jpeg(base, (), long_edge=480, crosshair=True)
    assert (w1, h1) == (w2, h2) == (480, 270)
    im_plain = cv2.imdecode(np.frombuffer(j_plain, np.uint8), cv2.IMREAD_COLOR)
    im_hud = cv2.imdecode(np.frombuffer(j_hud, np.uint8), cv2.IMREAD_COLOR)
    assert int((cv2.absdiff(im_plain, im_hud) > 10).sum()) > 500, "HUD ruler did not draw guides/labels"

    # Low-texture frame rejected
    flat = np.full((180, 320, 3), 120, dtype=np.uint8)
    assert measure_visual_shift(flat, flat) == (0.0, 0.0, 0.0)

    # Textured synthetic camera rotation: shift image left by 32 px => camera rotated right (+0.10 screen)
    rng = np.random.default_rng(7)
    tex = rng.integers(0, 256, (180, 320, 3), dtype=np.uint8)
    tex = cv2.GaussianBlur(tex, (5, 5), 1.2)
    shifted = np.roll(tex, -32, axis=1)
    sx, sy, resp = measure_visual_shift(tex, shifted)
    assert resp > 0.5 and abs(sx - 0.10) < 0.02 and abs(sy) < 0.02, (sx, sy, resp)

    with tempfile.TemporaryDirectory() as td:
        store = Path(td) / "spine_calib.json"
        cal = CameraCalibrator("javaw.exe", store_path=store)
        # Out-of-range gain rejected (e.g. probe_dx=10 => implied 100 < 250)
        assert not cal.accept_probe(tex, shifted, probe_dx_px=10.0)
        assert cal.samples == 0
        # Valid gain accepted (probe_dx=60 => rectilinear projection)
        assert cal.accept_probe(tex, shifted, probe_dx_px=60.0)
        assert cal.samples == 1 and abs(cal.px_per_screen_x - 477.4) < 25.0
        # Online EMA update smoothly nudges gain toward 716
        old_x = cal.px_per_screen_x
        assert cal.update_from_turn(tex, shifted, sent_dx=90.0, sent_dy=0.0)
        assert old_x < cal.px_per_screen_x < 716.0
        # Persists and reloads cleanly
        cal2 = CameraCalibrator("javaw.exe", store_path=store)
        assert abs(cal2.px_per_screen_x - cal.px_per_screen_x) < 0.1 and cal2.samples == 2


def test_one_shot_aim_fixed_angle_explore_and_pitch_clamp() -> None:
    import tempfile

    with tempfile.TemporaryDirectory() as td:
        cal = CameraCalibrator("test3d", store_path=Path(td) / "calib.json")
        idx = [0]

        def synth_grab() -> FramePacket:
            idx[0] += 1
            img = np.full((180, 320, 3), 40, dtype=np.uint8)
            return FramePacket(frame_id=idx[0], ts=time.monotonic(), bgr=img, rect=(0, 0, 320, 180), backend="synthetic")

        io = _FakeIO()
        motor = MotorArbiter(42, backend=io, query=_FakeQuery(fg=42), dry_run=False)
        step = [0]

        def brain_seq(_text: str, _b64: str) -> tuple[str, float, str]:
            step[0] += 1
            if step[0] == 1:
                return json.dumps({"thought": "aim right", "behavior": "aim_at", "aim_at_norm": [0.7, 0.5]}), 0.0, "fake"
            if step[0] == 2:
                return json.dumps({"thought": "scan 45", "behavior": "explore_scan", "turn_yaw_deg": 45.0}), 0.0, "fake"
            if step[0] == 3:
                return json.dumps({"thought": "extreme pitch", "behavior": "aim_at", "aim_at_norm": [0.5, 1.0]}), 0.0, "fake"
            if step[0] == 4:
                return json.dumps({"thought": "extreme pitch 2", "behavior": "aim_at", "aim_at_norm": [0.5, 1.0]}), 0.0, "fake"
            return json.dumps({"thought": "done", "done": True, "summary": "ok"}), 0.0, "fake"

        spine = LiveSpine(
            42,
            "3d test",
            cfg=SpineConfig(target_fps=60, brain_heartbeat_s=0.3, max_duration_s=5.0, enable_gpu_grounding=False),
            stream=WindowStream(42, target_fps=60, synthetic_grab=synth_grab),
            motor=motor,
            grounder=LocalGrounder(enabled=False),
            brain_call=brain_seq,
            mode_detector=lambda _r: ControlMode.CAMERA_3D,
            calibrator=cal,
        )
        rep = spine.run_until_done()
        assert rep.done and step[0] >= 5, (rep, step[0])
        assert abs(spine._est_pitch_deg) <= 65.5, f"pitch exceeded clamp: {spine._est_pitch_deg}"
        # Total yaw should be roughly +0.2*90 + 45 = +63 deg (NOT infinite spin!)
        assert 40.0 <= spine._est_yaw_deg <= 90.0, f"unexpected yaw: {spine._est_yaw_deg}"


def test_compass_memory_and_ineffective_action_warning() -> None:
    parsed = parse_memory_json('{"thought":"x","memory":{"subgoals":"1/3 wood","spatial":"yaw+45","lesson":"move closer"}}')
    assert parsed == {"subgoals": "1/3 wood", "spatial": "yaw+45", "lesson": "move closer"}

    idx = [0]

    def static_grab() -> FramePacket:
        idx[0] += 1
        img = np.full((180, 320, 3), 60, dtype=np.uint8)
        return FramePacket(frame_id=idx[0], ts=time.monotonic(), bgr=img, rect=(0, 0, 320, 180), backend="synthetic")

    seen_prompts: list[str] = []

    def brain_mem(user_text: str, _b64: str) -> tuple[str, float, str]:
        seen_prompts.append(user_text)
        if len(seen_prompts) == 1:
            return json.dumps({
                "thought": "hold left on tree",
                "behavior": "interact_hold",
                "hold_button": "left",
                "timeout_s": 1.1,
                "memory": {"subgoals": "0/3 odun", "spatial": "kuzey", "lesson": "deneme"},
            }), 0.0, "fake"
        return json.dumps({"thought": "stop", "done": True, "summary": "ok"}), 0.0, "fake"

    spine = LiveSpine(
        42,
        "mem test",
        cfg=SpineConfig(target_fps=30, brain_heartbeat_s=2.0, max_duration_s=4.0, enable_gpu_grounding=False),
        stream=WindowStream(42, target_fps=30, synthetic_grab=static_grab),
        motor=MotorArbiter(42, backend=_FakeIO(), query=_FakeQuery(fg=42), dry_run=True),
        grounder=LocalGrounder(enabled=False),
        brain_call=brain_mem,
        mode_detector=lambda _r: ControlMode.CAMERA_3D,
    )
    rep = spine.run_until_done()
    assert rep.done and len(seen_prompts) >= 2
    p2 = seen_prompts[1]
    assert "PUSULA:" in p2
    assert "0/3 odun" in p2 and "kuzey" in p2 and "deneme" in p2, p2
    assert "UYARI" in p2 and "interact_hold" in p2, p2


def test_bring_front_default_and_failure() -> None:
    from unittest.mock import patch
    from core.arac import spine as spine_tool

    with patch.object(spine_tool, "_resolve_hwnd", return_value=(77, "Target", "")), \
         patch("tools.hands.focus_window", return_value=(None, False, "blocked")) as mock_focus:
        out = spine_tool._run_live({"window": "Target", "goal": "test"}, SimpleNamespace(cancel_event=None))
    assert "YAPILMADI" in out and "öne getirilemedi" in out, out
    mock_focus.assert_called_once_with(77)

    class _MinSpine:
        def __init__(self, hwnd, goal, cfg=None):
            self._done_ev = threading.Event()
        def stop(self, reason="stopped"):
            pass
        def run_until_done(self):
            self._done_ev.set()
            return SimpleNamespace(
                goal="t", model="m", stop_reason="done", done=True, summary="ok",
                elapsed_s=0.1, loop0_frames=1, loop0_fps=10.0, loop1_runs=0, loop1_median_ms=0.0,
                loop2_calls=1, loop2_stale_dropped=0, loop2_median_ms=1.0, cost_usd=0.0,
                events_sent=0, capture_backend="synthetic", history=[],
            )

    with patch.object(spine_tool, "_resolve_hwnd", return_value=(77, "Target", "")), \
         patch("tools.hands.focus_window") as mock_focus2, \
         patch("core.spine.LiveSpine", _MinSpine):
        out2 = spine_tool._run_live({"window": "Target", "goal": "test", "bring_front": False}, SimpleNamespace(cancel_event=None))
    assert "durum=done" in out2
    mock_focus2.assert_not_called()


def test_3d_track_approach_no_pid_or_template_drift() -> None:
    import tempfile

    with tempfile.TemporaryDirectory() as td:
        cal = CameraCalibrator("no_pid_3d", store_path=Path(td) / "calib.json")
        idx = [0]

        def drifting_grab() -> FramePacket:
            idx[0] += 1
            img = np.full((180, 320, 3), 40, dtype=np.uint8)
            cy = min(155, 80 + idx[0] * 2)
            cv2.rectangle(img, (148, cy - 12), (172, cy + 12), (20, 200, 240), -1)
            return FramePacket(frame_id=idx[0], ts=time.monotonic(), bgr=img, rect=(0, 0, 320, 180), backend="synthetic")

        io = _FakeIO()
        motor = MotorArbiter(42, backend=io, query=_FakeQuery(fg=42), dry_run=False)
        calls = [0]

        def brain_walk(_text: str, _b64: str) -> tuple[str, float, str]:
            calls[0] += 1
            if calls[0] == 1:
                return json.dumps({
                    "thought": "walk straight to centered target",
                    "behavior": "track_approach",
                    "target_bbox_norm": [0.45, 0.45, 0.55, 0.55],
                    "move_keys": ["w"],
                    "on_stuck_keys": ["space"],
                    "timeout_s": 0.4,
                }), 0.0, "fake"
            return json.dumps({"thought": "done", "done": True, "summary": "ok"}), 0.0, "fake"

        spine = LiveSpine(
            42,
            "no pid drift test",
            cfg=SpineConfig(target_fps=60, brain_heartbeat_s=0.6, max_duration_s=3.0, enable_gpu_grounding=False),
            stream=WindowStream(42, target_fps=60, synthetic_grab=drifting_grab),
            motor=motor,
            grounder=LocalGrounder(enabled=False),
            brain_call=brain_walk,
            mode_detector=lambda _r: ControlMode.CAMERA_3D,
            calibrator=cal,
        )
        spine._probed_3d = True
        rep = spine.run_until_done()
        assert rep.done, rep
        rel_events = [e for e in io.events if e[0] == "rel"]
        assert all(abs(e[1]) <= 14 and abs(e[2]) <= 14 for e in rel_events), f"3D steering exceeded bounded step: {rel_events}"
        assert abs(spine._est_pitch_deg) <= 65.0, f"pitch exceeded clamp: {spine._est_pitch_deg}"


def test_pitch_sign_convention_and_compass_labels() -> None:
    import tempfile

    with tempfile.TemporaryDirectory() as td:
        cal = CameraCalibrator("pitch_sign", store_path=Path(td) / "calib.json")
        _dx_up, dy_up = cal.deg_to_px(0.0, 20.0)
        _dx_dn, dy_dn = cal.deg_to_px(0.0, -20.0)
        assert dy_up < 0 and dy_dn > 0, (dy_up, dy_dn)
        ry, rp = cal.px_to_deg(*cal.deg_to_px(30.0, -25.0))
        assert abs(ry - 30.0) < 1e-4 and abs(rp - (-25.0)) < 1e-4, (ry, rp)

        idx = [0]

        def static_grab() -> FramePacket:
            idx[0] += 1
            img = np.full((180, 320, 3), 50, dtype=np.uint8)
            return FramePacket(frame_id=idx[0], ts=time.monotonic(), bgr=img, rect=(0, 0, 320, 180), backend="synthetic")

        io = _FakeIO()
        motor = MotorArbiter(42, backend=io, query=_FakeQuery(fg=42), dry_run=False)
        prompts: list[str] = []
        stage = [0]

        def brain_seq(user_text: str, _b64: str) -> tuple[str, float, str]:
            prompts.append(user_text)
            if "Δpitch=-" in user_text and stage[0] == 1:
                stage[0] = 2
                return json.dumps({"thought": "look up", "behavior": "explore_scan", "turn_pitch_deg": 45.0}), 0.0, "fake"
            if "Δpitch=+" in user_text and stage[0] == 2:
                return json.dumps({"thought": "done", "done": True, "summary": "ok"}), 0.0, "fake"
            if stage[0] == 0:
                stage[0] = 1
                return json.dumps({"thought": "look down", "behavior": "explore_scan", "turn_pitch_deg": -25.0}), 0.0, "fake"
            return json.dumps({"thought": "wait", "behavior": "idle", "timeout_s": 0.3}), 0.0, "fake"

        spine = LiveSpine(
            42,
            "pitch label test",
            cfg=SpineConfig(target_fps=60, brain_heartbeat_s=0.35, max_duration_s=4.5, enable_gpu_grounding=False),
            stream=WindowStream(42, target_fps=60, synthetic_grab=static_grab),
            motor=motor,
            grounder=LocalGrounder(enabled=False),
            brain_call=brain_seq,
            mode_detector=lambda _r: ControlMode.CAMERA_3D,
            calibrator=cal,
        )
        rep = spine.run_until_done()
        assert rep.done and len(prompts) >= 3, (rep, len(prompts))
        assert any("(UFUK)" in p for p in prompts), prompts
        assert any("(AŞAĞI/YER)" in p and "Δpitch=-" in p for p in prompts), prompts
        assert any("(YUKARI)" in p and "Δpitch=+" in p for p in prompts), prompts


def test_rectilinear_norm_to_px_projection() -> None:
    import math
    import tempfile

    with tempfile.TemporaryDirectory() as td:
        cal = CameraCalibrator("rect_proj", aspect=16.0 / 9.0, store_path=Path(td) / "calib.json")
        edge_dx, edge_dy = cal.norm_to_px(0.5, 0.0)
        assert abs(edge_dx - 0.5 * cal.px_per_screen_x) < 1e-3 and abs(edge_dy) < 1e-3, (edge_dx, edge_dy)

        dx_norm, dy_norm = 0.2, -0.25
        got_dx, got_dy = cal.norm_to_px(dx_norm, dy_norm)
        half_hfov = math.radians(cal.HFOV_DEG * 0.5)
        half_vfov = math.radians(cal.vfov_deg() * 0.5)
        exp_yaw = math.degrees(math.atan(2.0 * dx_norm * math.tan(half_hfov)))
        exp_pitch = -math.degrees(math.atan(2.0 * dy_norm * math.tan(half_vfov)))
        exp_dx, exp_dy = cal.deg_to_px(exp_yaw, exp_pitch)
        assert abs(got_dx - exp_dx) < 1e-3 and abs(got_dy - exp_dy) < 1e-3, ((got_dx, got_dy), (exp_dx, exp_dy))
        assert got_dx > 0 and got_dy < 0, (got_dx, got_dy)
        # Rectilinear projection must differ from naive linear scaling off-center (non-edge)
        assert abs(got_dx - dx_norm * cal.px_per_screen_x) > 5.0, (got_dx, dx_norm * cal.px_per_screen_x)


def test_3d_stuck_arrived_or_blocked_and_interact_early_exit() -> None:
    # 1. MotionSensor excludes bottom-right hand/HUD corner
    ms = MotionSensor()
    f0 = np.full((180, 320, 3), 40, dtype=np.uint8)
    ms.update(f0)
    f1 = f0.copy()
    # Bottom-right hand area (in 128x72: y>=39, x>=83 -> in 320x180: y>=105, x>=215)
    cv2.rectangle(f1, (240, 120), (305, 170), (240, 240, 240), -1)
    rd = ms.update(f1)
    assert rd.flow_mag < 0.05, f"hand/HUD motion leaked into flow_mag: {rd.flow_mag}"

    # 2. TRACK_AND_APPROACH without on_stuck_keys stops on ARRIVED_OR_BLOCKED without pressing space
    idx = [0]

    def static_grab() -> FramePacket:
        idx[0] += 1
        img = np.full((180, 320, 3), 60, dtype=np.uint8)
        return FramePacket(frame_id=idx[0], ts=time.monotonic(), bgr=img, rect=(0, 0, 320, 180), backend="synthetic")

    io = _FakeIO()
    prompts: list[str] = []
    sent_walk = [False]

    def brain_stuck(user_text: str, _b64: str) -> tuple[str, float, str]:
        prompts.append(user_text)
        if not sent_walk[0] and "MOD: camera_3d" in user_text:
            sent_walk[0] = True
            return json.dumps({
                "thought": "walk forward",
                "behavior": "track_approach",
                "move_keys": ["w"],
                "on_stuck_keys": [],
                "timeout_s": 3.0,
            }), 0.0, "fake"
        if not sent_walk[0]:
            return json.dumps({"thought": "wait 3d", "behavior": "idle", "timeout_s": 0.3}), 0.0, "fake"
        if "ARRIVED_OR_BLOCKED" in user_text:
            return json.dumps({"thought": "done", "done": True, "summary": "ok"}), 0.0, "fake"
        return json.dumps({"thought": "waiting", "behavior": "idle", "timeout_s": 0.3}), 0.0, "fake"

    t0 = time.monotonic()
    spine = LiveSpine(
        42,
        "stuck test",
        cfg=SpineConfig(target_fps=40, brain_heartbeat_s=4.0, max_duration_s=4.0, enable_gpu_grounding=False),
        stream=WindowStream(42, target_fps=40, synthetic_grab=static_grab),
        motor=MotorArbiter(42, backend=io, query=_FakeQuery(fg=42), dry_run=False),
        grounder=LocalGrounder(enabled=False),
        brain_call=brain_stuck,
        mode_detector=lambda _r: ControlMode.CAMERA_3D,
    )
    rep = spine.run_until_done()
    dt_stuck = time.monotonic() - t0
    assert rep.done and dt_stuck < 1.8, (rep, dt_stuck)
    assert any("ARRIVED_OR_BLOCKED" in p for p in prompts[1:]), prompts
    space_events = [e for e in io.events if e[0] == "key" and e[1] == 0x20]
    assert not space_events, f"must never auto-press space: {space_events}"

    # 3. INTERACT_HOLD keeps space released and exits early around 1.1s on zero center ROI change
    io2 = _FakeIO()
    prompts2: list[str] = []
    sent_mine = [False]

    def brain_interact(user_text: str, _b64: str) -> tuple[str, float, str]:
        prompts2.append(user_text)
        if not sent_mine[0] and "MOD: camera_3d" in user_text:
            sent_mine[0] = True
            return json.dumps({
                "thought": "mine block",
                "behavior": "interact_hold",
                "hold_button": "left",
                "move_keys": ["space"],
                "timeout_s": 4.5,
            }), 0.0, "fake"
        if not sent_mine[0]:
            return json.dumps({"thought": "wait 3d", "behavior": "idle", "timeout_s": 0.3}), 0.0, "fake"
        if "INTERACT_NO_EFFECT" in user_text or "etkileşim menzil dışında" in user_text:
            return json.dumps({"thought": "done", "done": True, "summary": "ok"}), 0.0, "fake"
        return json.dumps({"thought": "waiting", "behavior": "idle", "timeout_s": 0.3}), 0.0, "fake"

    t1 = time.monotonic()
    spine2 = LiveSpine(
        42,
        "interact early exit test",
        cfg=SpineConfig(target_fps=40, brain_heartbeat_s=5.0, max_duration_s=5.0, enable_gpu_grounding=False),
        stream=WindowStream(42, target_fps=40, synthetic_grab=static_grab),
        motor=MotorArbiter(42, backend=io2, query=_FakeQuery(fg=42), dry_run=False),
        grounder=LocalGrounder(enabled=False),
        brain_call=brain_interact,
        mode_detector=lambda _r: ControlMode.CAMERA_3D,
    )
    rep2 = spine2.run_until_done()
    dt_int = time.monotonic() - t1
    assert rep2.done and dt_int < 2.6, (rep2, dt_int)
    space_events2 = [e for e in io2.events if e[0] == "key" and e[1] == 0x20]
    assert not space_events2, f"INTERACT_HOLD must force space released: {space_events2}"
    assert any("UYARI:" in p and "etkileşim menzil dışında veya etkisiz" in p for p in prompts2[1:]), prompts2


def test_approach_guard_and_hold_overlap() -> None:
    rng = np.random.default_rng(4)
    texture = rng.integers(0, 256, (180, 320, 3), dtype=np.uint8)
    guard = ApproachGuard(texture)
    assert guard.retained(np.roll(texture, 2, axis=1))
    assert not guard.retained(np.zeros_like(texture))
    hud = np.zeros_like(texture)
    hud[86:95, 156:165] = 255
    hud[145:] = texture[145:]
    assert not ApproachGuard(hud).retained(hud)

    calls: list[str] = []
    motor = MotorArbiter(42, backend=_FakeIO(), query=_FakeQuery(fg=42), dry_run=False)

    def grab() -> FramePacket:
        img = np.zeros_like(texture)
        if motor.held_state()[1] or len(calls) >= 2:
            img[70:110, 140:180] = 120 if len(calls) == 1 else 255
        return FramePacket(1, time.monotonic(), img, (0, 0, 320, 180), "synthetic")

    def brain(prompt: str, _image: str) -> tuple[str, float, str]:
        calls.append(prompt)
        if len(calls) == 1:
            return '{"behavior":"interact_hold","hold_button":"left","timeout_s":1.0}', 0., "fake"
        if len(calls) == 2:
            assert not motor.held_state()[1] and "STALE" not in prompt
            return '{"behavior":"explore_scan","turn_yaw_deg":30}', 0., "fake"
        assert not motor.held_state()[1] and "STALE" not in prompt
        return '{"done":true,"summary":"ok"}', 0., "fake"

    spine = LiveSpine(42, "test", cfg=SpineConfig(max_duration_s=7, enable_gpu_grounding=False, enable_overlap_planning=False),
                      stream=WindowStream(42, synthetic_grab=grab), motor=motor,
                      brain_call=brain, mode_detector=lambda _: ControlMode.CAMERA_3D)
    spine._probed_3d = True
    report = spine.run_until_done()
    assert report.done and report.loop2_stale_dropped == 0 and len(calls) >= 3, report
    rx, ry = motor.rel_totals()
    assert rx > 0 and ry == 0, (rx, ry)


def test_reject_reasons_measurable_and_stop_hint() -> None:
    changed = [False]
    stage = [0]

    def grab() -> FramePacket:
        img = np.full((180, 320, 3), 40, dtype=np.uint8)
        if changed[0]:
            stage[0] = min(5, stage[0] + 1)
            img[:36 * stage[0]] = 230
        return FramePacket(1, time.monotonic(), img, (0, 0, 320, 180), "synthetic")

    calls: list[str] = []

    def brain(prompt: str, _image: str) -> tuple[str, float, str]:
        calls.append(prompt)
        if len(calls) == 1:
            changed[0] = True
            time.sleep(0.18)
            return json.dumps({
                "thought": "hold",
                "behavior": "interact_hold",
                "hold_button": "left",
                "timeout_s": 1.0,
            }), 0.0, "fake"
        return json.dumps({"thought": "done", "done": True, "summary": "ok"}), 0.0, "fake"

    spine = LiveSpine(
        42,
        "reject test",
        cfg=SpineConfig(target_fps=60, brain_heartbeat_s=5.0, max_duration_s=4.0, enable_gpu_grounding=False),
        stream=WindowStream(42, target_fps=60, synthetic_grab=grab),
        motor=MotorArbiter(42, backend=_FakeIO(), query=_FakeQuery(fg=42), dry_run=False),
        grounder=LocalGrounder(enabled=False),
        brain_call=brain,
        mode_detector=lambda _r: ControlMode.CAMERA_3D,
    )
    rep = spine.run_until_done()
    assert rep.done and len(calls) == 2, (rep, len(calls))
    assert rep.loop2_stale_dropped == 1, rep
    assert rep.loop2_reject_reasons.get("global_diff") == 1, rep.loop2_reject_reasons

    from core.arac import spine as spine_tool
    from unittest.mock import patch

    class _FakeSpine:
        def __init__(self, hwnd, goal, cfg=None):
            self._done_ev = threading.Event()

        def stop(self, reason="stopped"):
            pass

        def run_until_done(self):
            self._done_ev.set()
            return SimpleNamespace(
                goal="t", model="test", stop_reason="user_stop", done=False, summary="",
                elapsed_s=0.1, loop0_frames=1, loop0_fps=10.0, loop1_runs=0, loop1_median_ms=0.0,
                loop2_calls=1, loop2_median_ms=0.0, loop2_stale_dropped=1, cost_usd=0.0,
                events_sent=0, capture_backend="synthetic",
                loop2_reject_reasons={"global_diff": 2, "frame_stale": 1},
            )

    prev_last = spine_tool._ACTIVE.get("last")
    try:
        with patch("core.spine.LiveSpine", _FakeSpine), \
             patch.object(spine_tool, "_resolve_hwnd", return_value=(42, "Fake", "")), \
             patch("tools.hands.focus_window", return_value=(SimpleNamespace(hwnd=42), True, "")):
            out = spine_tool._run_live({"window": "Fake", "goal": "test"}, SimpleNamespace(cancel_event=None))
    finally:
        spine_tool._ACTIVE["last"] = prev_last
    assert "durum=user_stop" in out, out
    assert "ret=frame_stale:1,global_diff:2" in out, out
    assert "yeni live_control başlatma" in out, out


def test_moving_background_and_bobbing_item_not_false_stale() -> None:
    rng = np.random.default_rng(11)
    base = cv2.GaussianBlur(
        rng.integers(0, 256, (180, 320, 3), dtype=np.uint8), (5, 5), 0
    )

    def make_frame(i: int) -> np.ndarray:
        roll = 2 if (i // 2) % 2 == 0 else 0
        obj_dy = int(round(4 * np.sin(i * 0.8)))
        frame = np.roll(base, roll, axis=1).copy()
        cv2.circle(frame, (160, 90 + obj_dy), 12, (235, 235, 235), -1)
        return frame

    frames = [make_frame(i) for i in range(12)]
    guard = ApproachGuard(frames[0])
    motion = MotionSensor()
    rd = motion.update(frames[0])
    for frame in frames[1:]:
        assert guard.retained(frame), "moving background/bobbing item falsely lost approach guard"
        assert abs(guard._cum_dx) < 24 and abs(guard._cum_dy) < 24, (guard._cum_dx, guard._cum_dy)
        rd = motion.update(frame)
        assert not rd.sudden_change, rd
    assert abs(guard._cum_dy) < 24, guard._cum_dy

    class _FakeStream:
        def __init__(self) -> None:
            self.cur = None

        def latest(self):
            return self.cur

    with tempfile.TemporaryDirectory() as td:
        cal = CameraCalibrator("moving_test", store_path=Path(td) / "calib.json")
        stream = _FakeStream()
        spine = LiveSpine(
            42,
            "moving test",
            cfg=SpineConfig(enable_gpu_grounding=False),
            stream=stream,
            motor=MotorArbiter(42, backend=_FakeIO(), query=_FakeQuery(fg=42), dry_run=True),
            grounder=LocalGrounder(enabled=False),
            brain_call=lambda _t, _i: ('{"done":true,"summary":"ok"}', 0.0, "fake"),
            mode_detector=lambda _r: ControlMode.CAMERA_3D,
            calibrator=cal,
        )
        spine._probed_3d = True
        spine.state.control_mode = ControlMode.CAMERA_3D
        epoch = spine.state.world_epoch
        pol = PolicySpec(
            policy_id=1,
            world_epoch=epoch,
            goal_text="moving test",
            behavior=ServoBehavior.INTERACT_HOLD,
            timeout_s=1.0,
        )
        pkt = FramePacket(1, time.monotonic(), frames[0], (0, 0, 320, 180), "synthetic")
        stream.cur = FramePacket(2, time.monotonic(), frames[5], (0, 0, 320, 180), "synthetic")
        ok, reason, metrics = spine._check_current(pkt, epoch, pol, done=False)
        assert ok and reason == "ok", (reason, metrics)

        bright = np.full((180, 320, 3), 255, dtype=np.uint8)
        stream.cur = FramePacket(3, time.monotonic(), bright, (0, 0, 320, 180), "synthetic")
        ok2, reason2, metrics2 = spine._check_current(pkt, epoch, pol, done=False)
        assert not ok2 and reason2 == "global_diff", (reason2, metrics2)
        assert metrics2["gdiff"] > 0.45, metrics2


def test_post_motion_settle_and_visible_progress_ledger() -> None:
    assert "Her etkili etkileşimden sonra" in COMPACT_PROMPT
    assert "gereksiz devam etme" in COMPACT_PROMPT

    class _FreshStream:
        def __init__(self, img: np.ndarray) -> None:
            self.is_closed = False
            self._img = img
            self._fid = 1

        def set_frame(self, img: np.ndarray) -> None:
            self._fid += 1
            self._img = img

        def latest(self):
            return FramePacket(
                self._fid, time.monotonic(), self._img.copy(), (0, 0, 320, 180), "synthetic"
            )

    dark = np.full((180, 320, 3), 40, dtype=np.uint8)
    bright = np.full((180, 320, 3), 230, dtype=np.uint8)
    td = tempfile.TemporaryDirectory()
    cal = CameraCalibrator("settle_test", store_path=Path(td.name) / "calib.json")
    stream = _FreshStream(dark)
    spine = LiveSpine(
        42,
        "settle test",
        cfg=SpineConfig(target_fps=60, enable_gpu_grounding=False),
        stream=stream,
        motor=MotorArbiter(42, backend=_FakeIO(), query=_FakeQuery(fg=42), dry_run=True),
        grounder=LocalGrounder(enabled=False),
        brain_call=lambda _t, _i: ('{"done":true,"summary":"ok"}', 0.0, "fake"),
        mode_detector=lambda _r: ControlMode.CAMERA_3D,
        calibrator=cal,
    )
    try:
        spine._probed_3d = True
        spine.state.control_mode = ControlMode.CAMERA_3D
        spine._mode_ready.set()
        spine.state.telemetry = ReflexTelemetry(
            control_mode=ControlMode.CAMERA_3D, diff_frac=0.2, flow_mag=0.9
        )
        now = time.monotonic()
        spine._settle_until = now + 0.12
        spine._settle_max_until = now + 0.8
        res: list[tuple[FramePacket, int] | None] = []
        planner = threading.Thread(target=lambda: res.append(spine._planning_frame()), daemon=True)
        planner.start()
        time.sleep(0.06)
        assert not res, "planning frame returned while settle telemetry still moving"
        spine.state.telemetry = ReflexTelemetry(
            control_mode=ControlMode.CAMERA_3D, diff_frac=0.0, flow_mag=0.0
        )
        planner.join(timeout=2.0)
        assert not planner.is_alive() and res and res[0] is not None, res
        assert res[0][1] == spine.state.world_epoch
    finally:
        spine._stop.set()

    # Sudden change during settle must not bump the world epoch, then must after settle.
    loop_stream = _FreshStream(dark)
    loop_spine = LiveSpine(
        42,
        "settle epoch test",
        cfg=SpineConfig(target_fps=60, enable_gpu_grounding=False),
        stream=loop_stream,
        motor=MotorArbiter(42, backend=_FakeIO(), query=_FakeQuery(fg=42), dry_run=True),
        grounder=LocalGrounder(enabled=False),
        brain_call=lambda _t, _i: ('{"done":true,"summary":"ok"}', 0.0, "fake"),
        mode_detector=lambda _r: ControlMode.CAMERA_3D,
        calibrator=cal,
    )
    errors: list[BaseException] = []

    def _run_loop0() -> None:
        try:
            loop_spine._loop0()
        except (AssertionError, RuntimeError, ValueError, TypeError, OSError) as exc:  # pragma: no cover - surfaced in assertion below
            errors.append(exc)

    try:
        loop_spine._probed_3d = True
        loop_spine.state.control_mode = ControlMode.CAMERA_3D
        start = time.monotonic()
        loop_spine._settle_max_until = start + 0.6
        t0 = threading.Thread(target=_run_loop0, daemon=True)
        t0.start()
        time.sleep(0.08)
        loop_stream.set_frame(bright)
        time.sleep(0.12)
        assert not errors, errors
        assert loop_spine.state.last_interrupt is not None
        assert loop_spine.state.last_interrupt.reason in ("SUDDEN_CHANGE", "DAMAGE_OR_FLASH")
        assert loop_spine.state.world_epoch == 1, loop_spine.state.world_epoch

        sleep_more = start + 0.66 - time.monotonic()
        if sleep_more > 0:
            time.sleep(sleep_more)
        loop_spine._settle_max_until = 0.0
        loop_stream.set_frame(dark)
        time.sleep(0.12)
        assert not errors, errors
        assert loop_spine.state.world_epoch == 2, loop_spine.state.world_epoch
    finally:
        loop_spine._stop.set()
        t0.join(timeout=1.0)

    # Full flow: visible progress ledger appears on the next brain call.
    motor = MotorArbiter(42, backend=_FakeIO(), query=_FakeQuery(fg=42), dry_run=False)
    prompts: list[str] = []

    def grab() -> FramePacket:
        img = np.full((180, 320, 3), 40, dtype=np.uint8)
        if motor.held_state()[1]:
            img[66:114, 136:184] = 220
            img[145:175, :] = 150
        return FramePacket(1, time.monotonic(), img, (0, 0, 320, 180), "synthetic")

    def brain(prompt: str, _image: str) -> tuple[str, float, str]:
        prompts.append(prompt)
        if len(prompts) == 1:
            return json.dumps({
                "thought": "hold left",
                "behavior": "interact_hold",
                "hold_button": "left",
                "timeout_s": 0.8,
            }), 0.0, "fake"
        return json.dumps({"thought": "done", "done": True, "summary": "ok"}), 0.0, "fake"

    progress_spine = LiveSpine(
        42,
        "progress test",
        cfg=SpineConfig(target_fps=60, brain_heartbeat_s=5.0, max_duration_s=4.0, enable_gpu_grounding=False, enable_overlap_planning=False),
        stream=WindowStream(42, target_fps=60, synthetic_grab=grab),
        motor=motor,
        grounder=LocalGrounder(enabled=False),
        brain_call=brain,
        mode_detector=lambda _r: ControlMode.CAMERA_3D,
    )
    rep = progress_spine.run_until_done()
    assert rep.done and len(prompts) == 2, (rep, len(prompts))
    assert "İLERLEME:" in prompts[1] and "etkili_etkilesim=1" in prompts[1], prompts[1]
    td.cleanup()


def main() -> None:
    tests = [
        test_approach_guard_and_hold_overlap,
        test_reject_reasons_measurable_and_stop_hint,
        test_moving_background_and_bobbing_item_not_false_stale,
        test_post_motion_settle_and_visible_progress_ledger,
        test_epoch_preemption_rejects_stale_policy,
        test_motor_arbiter_focus_esc_and_subpixel_accumulator,
        test_template_tracker_motion_and_pid_aim,
        test_grounding_fusion_and_som_render,
        test_parse_policy_json,
        test_strict_policy_json_contract,
        test_full_three_loop_async_spine_and_live_steering,
        test_win32input_contract_matches_motor_arbiter,
        test_tool_registry_live_control,
        test_redteam_hardening_guards,
        test_run_live_cancel_and_update_goal_steering,
        test_focus_loss_stops_spine_and_releases_keys,
        test_single_live_control_gate_registry,
        test_failover_cost_attribution_and_spine_retry_guard,
        test_cursor_done_after_and_focus_settle,
        test_combined_approach_releases_walk_before_button,
        test_long_turn_and_slow_camera,
        test_hud_ruler_and_camera_calibrator,
        test_one_shot_aim_fixed_angle_explore_and_pitch_clamp,
        test_compass_memory_and_ineffective_action_warning,
        test_bring_front_default_and_failure,
        test_3d_track_approach_no_pid_or_template_drift,
        test_pitch_sign_convention_and_compass_labels,
        test_rectilinear_norm_to_px_projection,
        test_3d_stuck_arrived_or_blocked_and_interact_early_exit,
    ]
    for fn in tests:
        fn()
        print(f"[PASS] {fn.__name__}")
    print(f"\n{len(tests)}/{len(tests)} passed")


if __name__ == "__main__":
    main()
