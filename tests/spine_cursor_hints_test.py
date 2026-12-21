"""Focused synthetic tests for cursor button geometry hints and controller text."""
from __future__ import annotations

import re
import sys
import threading
import time
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.spine.controller import LiveSpine
from core.spine.state import ControlMode, FramePacket, SpineConfig, StepRecord
from core.spine.visual import button_hints

_HINT_RE = re.compile(
    r"merkez=\(([0-9.]+), ([0-9.]+)\) boyut=\(([0-9.]+), ([0-9.]+)\)"
)


def _frame(w: int, h: int, bg: int = 24) -> np.ndarray:
    return np.full((h, w, 3), (bg, bg, bg), dtype=np.uint8)


def _parse_hints(hints: list[str]) -> list[tuple[float, float, float, float]]:
    out = []
    for hint in hints:
        m = _HINT_RE.search(hint)
        assert m is not None, f"unparseable hint: {hint!r}"
        assert "Düğme adayı" in hint
        out.append(tuple(float(g) for g in m.groups()))
    return out


def test_blank_and_noise_only_frames_have_no_hints() -> None:
    assert button_hints(_frame(640, 480)) == []
    assert button_hints(np.zeros((0, 0, 3), dtype=np.uint8)) == []
    rng = np.random.default_rng(7)
    noisy = np.clip(rng.normal(80, 18, (480, 640, 3)), 0, 255).astype(np.uint8)
    assert button_hints(noisy) == []


def test_single_rectangle_offsets_and_scales() -> None:
    cases = [
        (800, 600, (200, 150, 400, 200)),
        (1920, 1080, (720, 540, 1200, 620)),
        (500, 400, (40, 30, 200, 80)),
    ]
    for w, h, (x1, y1, x2, y2) in cases:
        img = _frame(w, h)
        cv2.rectangle(img, (x1, y1), (x2, y2), (230, 230, 230), -1)
        hints = button_hints(img)
        assert len(hints) == 1, f"{w}x{h}: {hints}"
        cx, cy, nw, nh = _parse_hints(hints)[0]
        # Normalized to the frame (width fractions are preserved by the max-1200 downscale).
        assert abs(cx - ((x1 + x2) / 2 / w)) < 0.004
        assert abs(cy - ((y1 + y2) / 2 / h)) < 0.004
        assert abs(nw - ((x2 - x1) / w)) < 0.012
        assert abs(nh - ((y2 - y1) / h)) < 0.012


def test_multiple_rectangles_filter_shapes_and_order() -> None:
    img = _frame(900, 600)
    rects = [
        (60, 40, 200, 85, (235, 235, 235)),      # "Kaydet"
        (520, 300, 820, 355, (190, 190, 190)),   # wide dialog button
        (700, 60, 840, 100, (170, 170, 170)),    # small header button
    ]
    for x1, y1, x2, y2, col in rects:
        cv2.rectangle(img, (x1, y1), (x2, y2), col, -1)
        cv2.putText(img, "OK", (x1 + 8, y2 - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (20, 20, 20), 1)
    # Non-button shapes: square (aspect < 1.3), tall bar, and a plus sign (low fill).
    cv2.rectangle(img, (60, 300), (160, 400), (220, 220, 220), -1)
    cv2.rectangle(img, (220, 300), (250, 560), (220, 220, 220), -1)
    cv2.line(img, (400, 480), (500, 480), (240, 240, 240), 3)
    cv2.line(img, (450, 430), (450, 530), (240, 240, 240), 3)

    hints = button_hints(img)
    parsed = _parse_hints(hints)
    assert len(parsed) == 3, hints
    expected = [
        ((60 + 200) / 2 / 900, (40 + 85) / 2 / 600),
        ((700 + 840) / 2 / 900, (60 + 100) / 2 / 600),
        ((520 + 820) / 2 / 900, (300 + 355) / 2 / 600),
    ]
    for got, (ex, ey) in zip(parsed, expected):
        assert abs(got[0] - ex) < 0.004 and abs(got[1] - ey) < 0.004, (parsed, expected)


def test_noisy_frame_still_finds_buttons_without_extras() -> None:
    rng = np.random.default_rng(42)
    img = _frame(1000, 700, bg=70)
    img = np.clip(img.astype(np.int16) + rng.normal(0, 9, img.shape).astype(np.int16), 0, 255).astype(np.uint8)
    for x1, y1, x2, y2 in [(100, 80, 320, 130), (560, 420, 860, 480), (120, 520, 300, 565)]:
        cv2.rectangle(img, (x1, y1), (x2, y2), (225, 225, 225), -1)
    hints = button_hints(img)
    parsed = _parse_hints(hints)
    assert len(parsed) == 3, hints
    assert all(0.0 < cx < 1.0 and 0.0 < cy < 1.0 for cx, cy, _w, _h in parsed)
    assert all(0.0 < w <= 1.0 and 0.0 < h <= 1.0 for _cx, _cy, w, h in parsed)


def test_dedup_and_max_sixteen_hints() -> None:
    img = _frame(1500, 1000)
    # Thick border on one rectangle generates near-identical inner/outer contours.
    cv2.rectangle(img, (60, 40), (360, 110), (230, 230, 230), -1)
    cv2.rectangle(img, (56, 36), (364, 114), (230, 230, 230), 2)
    one = _parse_hints(button_hints(img))
    assert len(one) == 1, one

    grid = _frame(1500, 1000)
    for row in range(4):
        for col in range(6):
            x1, y1 = 40 + col * 240, 40 + row * 220
            cv2.rectangle(grid, (x1, y1), (x1 + 140, y1 + 50), (220, 220, 220), -1)
    hints = button_hints(grid)
    parsed = _parse_hints(hints)
    assert len(hints) == 16
    assert len({(cx, cy) for cx, cy, _w, _h in parsed}) == 16


def _stub_spine() -> LiveSpine:
    sp = LiveSpine.__new__(LiveSpine)
    sp._goal = "Kaydet düğmesine bas"
    sp._goal_lock = threading.RLock()
    sp._revision = 0
    sp._history_start = 0
    sp._history = []
    sp._plan = []
    sp._state_note = ""
    sp._strategic = False
    sp._last_parse_err = False
    sp._est_pitch = 0.0
    sp.cfg = SpineConfig(expected="Kaydedildi", constraints="Başka yere tıklama")
    return sp


def test_controller_cursor_hints_and_miss_warning() -> None:
    sp = _stub_spine()
    img = _frame(800, 600)
    cv2.rectangle(img, (200, 400), (440, 460), (230, 230, 230), -1)
    pkt = FramePacket(frame_id=1, ts=time.monotonic(), bgr=img, rect=(0, 0, 800, 600), backend="synthetic")

    text = sp._build_user_text(ControlMode.CURSOR, pkt, (0.2, 0.3))
    assert "MOD: cursor" in text and "IMLEC: [0.200, 0.300]" in text
    assert "DÜĞME ADAYLARI" in text and "Düğme adayı" in text
    assert "otomatik tıklama yok" in text and "tam merkezi tercih et" in text
    parsed = _parse_hints([ln.strip() for ln in text.splitlines() if "Düğme adayı" in ln])
    assert len(parsed) == 1
    assert abs(parsed[0][0] - 0.4) < 0.005 and abs(parsed[0][1] - 0.717) < 0.005

    blank = FramePacket(frame_id=2, ts=time.monotonic(), bgr=_frame(800, 600),
                        rect=(0, 0, 800, 600), backend="synthetic")
    blank_text = sp._build_user_text(ControlMode.CURSOR, blank, None)
    assert "DÜĞME ADAYLARI" not in blank_text

    sp._history = [StepRecord(
        step=1, action="ui", detail="click(0.40,0.30)", mode="cursor",
        changed_pct=0.0, center_pct=0.0, screen_changed=False,
        target_xy=(0.4, 0.3),
    )]
    miss_text = sp._build_user_text(ControlMode.CURSOR, pkt, (0.4, 0.3))
    assert "SON TIKLAMA SONUÇSUZ: [0.400, 0.300]" in miss_text
    assert "yeniden konumlandır" in miss_text and "kör tekrar deneme" in miss_text
    # Simple cursor miss stays on effort=none; low only for parse error or strategic.
    assert sp._choose_effort(ControlMode.CURSOR) == "none"
    sp._last_parse_err = True
    assert sp._choose_effort(ControlMode.CURSOR) == "low"
    sp._last_parse_err = False
    sp._strategic = True
    assert sp._choose_effort(ControlMode.CURSOR) == "low"
    sp._strategic = False

    sp._history = [StepRecord(
        step=1, action="ui", detail="click(0.40,0.30)", mode="cursor",
        changed_pct=4.0, center_pct=9.0, screen_changed=True,
        target_xy=(0.4, 0.3),
    )]
    changed_text = sp._build_user_text(ControlMode.CURSOR, pkt, (0.4, 0.3))
    assert "SON TIKLAMA SONUÇSUZ" not in changed_text

    # 3D misses keep the existing low-effort recovery path.
    sp._history = [StepRecord(
        step=1, action="look", detail="yaw=+10° pitch=+0°", mode="camera_3d",
        changed_pct=0.0, center_pct=0.0, screen_changed=False,
    )]
    assert sp._choose_effort(ControlMode.CAMERA_3D) == "low"


def main() -> int:
    tests = [
        test_blank_and_noise_only_frames_have_no_hints,
        test_single_rectangle_offsets_and_scales,
        test_multiple_rectangles_filter_shapes_and_order,
        test_noisy_frame_still_finds_buttons_without_extras,
        test_dedup_and_max_sixteen_hints,
        test_controller_cursor_hints_and_miss_warning,
    ]
    for fn in tests:
        fn()
        print(f"PASS {fn.__name__}")
    print(f"ALL {len(tests)}/{len(tests)} PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
