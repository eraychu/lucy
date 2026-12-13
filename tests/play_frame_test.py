"""core/play/frame.py: crop, scale and the frame <-> desktop round trip on multi-monitor origins (negative), the black
frame fact, native `bak` crops, and the play tools' coordinate conversion. Fake grab / rect / monitors: no screen access.
"""
from __future__ import annotations

import io
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PIL import Image, ImageDraw  # noqa: E402

from core.play import frame as fr  # noqa: E402
from core.play import tools as pt  # noqa: E402

# a second monitor left of and above the primary: origin (-1080, -545), 1920x1080
MON2 = {"index": 2, "primary": False, "left": -1080, "top": -545, "right": 840, "bottom": 535, "width": 1920, "height": 1080}
MON1 = {"index": 1, "primary": True, "left": 840, "top": 0, "right": 2760, "bottom": 1080, "width": 1920, "height": 1080}
MONS = [MON1, MON2]
RECT = (-900, -400, -100, 100)          # an 800x500 window on monitor 2
MARK = (-500, -200)                     # desktop pixel of a red marker inside the window


def _shot(black=False):
    img = Image.new("RGB", (1920, 1080), (0, 0, 0) if black else (40, 90, 160))
    if not black:
        d = ImageDraw.Draw(img)
        mx, my = MARK[0] - MON2["left"], MARK[1] - MON2["top"]
        d.rectangle([mx - 6, my - 6, mx + 6, my + 6], fill=(250, 20, 20))
    return img


def _grab_factory(black=False, seen=None):
    def grab(monitor=0):
        if seen is not None:
            seen.append(monitor)
        return _shot(black), MON2["left"], MON2["top"], 1920, 1080, [MON2]
    return grab


def _cap(long_edge=400, black=False, rect=RECT, seen=None):
    return fr.capture(0x1234, grab=_grab_factory(black, seen), rect_of=lambda h: rect, monitors_of=lambda: MONS,
                      long_edge=long_edge, quality=85)


def _px(frame, x, y):
    return Image.open(io.BytesIO(frame.jpeg)).convert("RGB").getpixel((int(x), int(y)))


def test_capture_crops_window_scales_and_picks_the_right_monitor():
    seen = []
    f = _cap(400, seen=seen)
    assert isinstance(f, fr.Frame) and seen == [2]
    assert (f.left, f.top, f.crop_w, f.crop_h) == (-900, -400, 800, 500)
    assert max(f.width, f.height) == 400 and (f.width, f.height) == (400, 250)
    assert f.monitor == 2
    assert Image.open(io.BytesIO(f.jpeg)).size == (400, 250)


def test_round_trip_on_negative_origin_and_marker_lands_where_computed():
    f = _cap(400)
    fx, fy = fr.to_frame(f, *MARK)
    assert abs(fx - (MARK[0] - -900) * 0.5) < 1e-6 and abs(fy - (MARK[1] - -400) * 0.5) < 1e-6
    r, g, b = _px(f, fx, fy)
    assert r > 180 and g < 90 and b < 90
    for x, y in ((0, 0), (10, 20), (199, 125), (399, 249)):
        dx, dy = fr.to_desktop(f, x, y)
        bx, by = fr.to_frame(f, dx, dy)
        assert abs(bx - x) <= 1 / f.sx + 1e-6 and abs(by - y) <= 1 / f.sy + 1e-6
    assert fr.to_desktop(f, 0, 0) == (-900, -400)
    assert fr.to_desktop(f, 400, 250) == (-101, 99)


def test_to_desktop_clamps_inside_the_window():
    f = _cap(400)
    assert fr.to_desktop(f, -50, -50) == (-900, -400)
    assert fr.to_desktop(f, 9999, 9999) == (-101, 99)


def test_never_scales_up():
    f = _cap(4000)
    assert (f.width, f.height) == (800, 500) and f.sx == 1.0


def test_window_partly_off_monitor_is_clipped():
    f = _cap(400, rect=(-1200, -700, -400, -200))
    assert (f.left, f.top, f.crop_w, f.crop_h) == (-1080, -545, 680, 345)


def test_black_frame_is_a_fact_not_a_picture():
    out = _cap(black=True)
    assert out == fr.FACT_BLACK and isinstance(out, str)


def test_facts_for_missing_rect_offscreen_and_grab_error():
    assert fr.capture(1, rect_of=lambda h: None, monitors_of=lambda: MONS) == fr.FACT_NO_RECT
    assert _cap(rect=(5000, 5000, 5100, 5100)) == fr.FACT_OFF_SCREEN
    err = fr.capture(1, grab=lambda m=0: "EKRAN YAKALAMA HATASI: x", rect_of=lambda h: RECT, monitors_of=lambda: MONS)
    assert err == "EKRAN YAKALAMA HATASI: x"


def test_monitor_pick_by_largest_overlap():
    assert fr.monitor_for((800, 100, 1200, 300), MONS) == 1
    assert fr.monitor_for((-500, 100, -100, 300), MONS) == 2
    assert fr.monitor_for((9000, 0, 9100, 10), MONS) == 0


def test_bak_crop_is_native_resolution_and_maps_back():
    f = _cap(400)
    fx, fy = fr.to_frame(f, *MARK)
    c = fr.crop(f, [fx - 20, fy - 10, 40, 20])
    assert isinstance(c, fr.Frame)
    assert (c.crop_w, c.crop_h) == (80, 40) and (c.width, c.height) == (80, 40) and c.sx == 1.0
    cx, cy = fr.to_frame(c, *MARK)
    assert abs(cx - 40) <= 1 and abs(cy - 20) <= 1
    r, g, b = _px(c, cx, cy)
    assert r > 180 and g < 90
    assert all(abs(a - b2) <= 1 for a, b2 in zip(fr.to_desktop(c, cx, cy), MARK))


def test_bak_crop_facts_for_bad_boxes():
    f = _cap(400)
    assert isinstance(fr.crop(f, [900, 900, 10, 10]), str)
    assert isinstance(fr.crop(f, ["a", 1, 2, 3]), str)
    assert isinstance(fr.crop(f, [10, 10, 0, 0]), str)


def test_encode_is_jpeg_and_respects_quality_order():
    img = _shot()
    hi, _, _ = fr.encode(img, 1024, 95)
    lo, _, _ = fr.encode(img, 1024, 20)
    assert hi[:2] == b"\xff\xd8" and len(lo) < len(hi)


def test_tool_adapter_converts_mouse_and_sequence_to_steps_but_not_relative_moves():
    f = _cap(400)
    m = pt.to_desktop_args("mouse", {"action": "click", "x": 0, "y": 0, "button": "left"}, f)
    assert (m["x"], m["y"]) == (-900, -400) and m["button"] == "left"
    s = pt.to_desktop_args("input_sequence", {"steps": [{"to": [200, 125]}, {"move": [5, 5], "sec": 0.1}, {"key": "e"}]}, f)
    assert s["steps"][0]["to"] == [-500, -150]
    assert s["steps"][1] == {"move": [5, 5], "sec": 0.1} and s["steps"][2] == {"key": "e"}
    rel = pt.to_desktop_args("mouse", {"action": "move", "dx": 5, "dy": 5}, f)
    assert rel == {"action": "move", "dx": 5, "dy": 5}
    orig = {"action": "click", "x": 3, "y": 4}
    pt.to_desktop_args("mouse", orig, f)
    assert orig == {"action": "click", "x": 3, "y": 4}


def main() -> int:
    fails = 0
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_") and callable(f)]
    for name, fn in tests:
        try:
            fn()
            print(f"[PASS] {name}")
        except Exception as exc:  # noqa: BLE001
            fails += 1
            traceback.print_exc()
            print(f"[FAIL] {name}: {type(exc).__name__}: {exc}")
    print(f"\n{len(tests) - fails}/{len(tests)} passed")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
