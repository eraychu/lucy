"""`perception/screen_delta.py`: the changed fraction, the black (not capturable) frame, the fact lines, and the real snap's
cropping against a FAKE capture (the real screen is never grabbed here).
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ["JARVIS_LOG_DIR"] = os.environ.get("JARVIS_LOG_DIR") or tempfile.mkdtemp(prefix="jarvis_test_logs_")

from perception import screen_delta as sd  # noqa: E402

FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    print(f"  {'ok ' if cond else 'FAIL'} {name} {'' if cond else detail}".rstrip())
    if not cond:
        FAILS.append(name)


def thumb(fill: int = 100, changed: int = 0, n: int = 100) -> bytes:
    return bytes([fill] * (n - changed) + [(fill + 90) % 256] * changed)


def test_delta() -> None:
    a = thumb(100)
    check("identical frames: 0", sd.delta(a, a) == 0.0)
    check("a fifth of the pixels changed: 0.2", abs(sd.delta(a, thumb(100, changed=20)) - 0.2) < 1e-9)
    small = bytes([100] * 50 + [105] * 50)
    check("a difference below the per-pixel threshold is noise, not change", sd.delta(a, small) == 0.0)
    check("everything changed: 1.0", sd.delta(a, bytes([200] * 100)) == 1.0)
    check("black vs black is NOT 'unchanged': not capturable", sd.delta(bytes(100), bytes(100)) is None)
    check("a black frame on one side is not capturable", sd.delta(a, bytes(100)) is None and sd.delta(bytes(100), a) is None)
    check("a nearly black frame (brightest pixel at the limit) is black", sd.is_black(bytes([8] * 99 + [3])) and not sd.is_black(bytes([9] * 100)))
    check("a uniform white frame is a readable frame", not sd.is_black(bytes([255] * 100)) and sd.delta(bytes([255] * 100), bytes([255] * 100)) == 0.0)
    check("empty / different sizes: None", sd.delta(b"", a) is None and sd.delta(a, a[:50]) is None)


def test_fact_lines() -> None:
    f = sd.Frame
    flat = thumb(100)
    check("a missing first or last frame: no line", sd.fact_line(None, f(flat), f(flat)) == "" and sd.fact_line(f(flat), f(flat), None) == "")
    check("sizes differ (another monitor): no line, no claim", sd.fact_line(f(flat), f(flat), f(flat[:50])) == "")
    line = sd.fact_line(f(flat), None, f(thumb(100, changed=30)))
    check("without the middle frame the 'was still' clause is not claimed", line == "Girdiden sonra ekranda değişen alan: %30.", line)
    line = sd.fact_line(f(flat), f(flat), f(thumb(100, changed=1)))
    check("1% is above the still threshold and said as it is", line == "Girdiden sonra ekranda değişen alan: %1 (öncesinde ekran durgundu).", line)
    line = sd.fact_line(f(bytes(1000)), f(bytes(1000)), f(bytes(1000)))
    check("black everywhere: the black statement", line == sd.BLACK_LINE, line)
    big = thumb(100, n=10000)
    line = sd.fact_line(f(big), f(big), f(thumb(100, changed=60, n=10000)))
    check("a change below 1% (above the still threshold) prints with a comma",
          line == "Girdiden sonra ekranda değişen alan: %0,6 (öncesinde ekran durgundu).", line)
    line = sd.fact_line(f(big), f(big), f(thumb(100, changed=10, n=10000)))
    check("…and 0.1% is under the still threshold: unchanged", line == "Girdiden sonra ekran değişmedi.", line)
    bad = ("başarılı", "başarısız", "tekrar", "çalıştı", "çalışmadı")
    allv = [sd.fact_line(f(flat), f(flat), f(thumb(100, changed=c))) for c in (0, 5, 40)] + [sd.BLACK_LINE]
    check("no verdict words in any line", not any(w in ln for ln in allv for w in bad), f"{allv}")


def test_real_snap_with_fake_capture() -> None:
    """The real `_real_snap` on a fake `tools.vision._grab_screen`: the crop maths, negative monitor origin, thumbnails."""
    from PIL import Image, ImageDraw

    from tools import vision

    img = Image.new("RGB", (1920, 1080), (30, 30, 30))
    ImageDraw.Draw(img).rectangle([960, 540, 1100, 600], fill=(250, 250, 250))
    calls: list = []

    def fake_grab(question="", monitor=0):
        calls.append(monitor)
        return img, -1920, 0, 1920, 1080, [{"index": 2, "left": -1920}]

    old, old_mons = vision._grab_screen, vision.get_monitors
    vision._grab_screen = fake_grab
    vision.get_monitors = lambda: [{"index": 1, "left": 0, "top": 0, "width": 1920, "height": 1080},
                                   {"index": 2, "left": -1920, "top": 0, "width": 1920, "height": 1080}]
    try:
        fr = sd._real_snap((-1920 + 1000, 560), 0)
        check("the frame carries the monitor index", fr is not None and fr.monitor == 2, f"{fr and fr.monitor}")
        check("a positioned click is read on the monitor that holds the point, not the front window's", calls[-1] == 2,
              f"{calls[-1]}")
        sd._real_snap((100, 100), 0)
        check("a point on the primary monitor asks for the primary", calls[-1] == 1, f"{calls[-1]}")
        sd._real_snap((100, 100), 2)
        check("a monitor the caller named is kept (later frames of one call)", calls[-1] == 2, f"{calls[-1]}")
        sd._real_snap((9000, 9000), 0)
        check("a point on no monitor leaves the grab's own default", calls[-1] == 0, f"{calls[-1]}")
        check("whole thumbnail: 160 wide, aspect kept", fr is not None and len(fr.whole) == 160 * 90, f"{fr and len(fr.whole)}")
        check("the box is a 24x24 greyscale thumbnail, the bright rectangle inside it",
              fr.box is not None and len(fr.box) == 24 * 24 and max(fr.box) > 200, f"{fr.box and len(fr.box)}")
        check("a point on the plain background reads dark", sd._real_snap((-1920 + 100, 100), 0).box is not None
              and max(sd._real_snap((-1920 + 100, 100), 0).box) < 60)
        check("a point outside the monitor has no box", sd._real_snap((5000, 5000), 0).box is None)
        check("a point on the very edge is cropped, not refused", sd._real_snap((-1920, 0), 0).box is not None)
        check("no point: no box, and the wanted monitor is passed on", sd._real_snap(None, 3).box is None and calls[-1] == 3)
        vision._grab_screen = lambda question="", monitor=0: "EKRAN YAKALAMA HATASI: sahte"
        check("a capture error text is None, not an exception", sd._real_snap(None, 0) is None)
    finally:
        vision._grab_screen, vision.get_monitors = old, old_mons
    old_snap = sd._snap
    sd._snap = lambda region=None, monitor=0: (_ for _ in ()).throw(RuntimeError("boom"))
    try:
        check("snap swallows a raising capture", sd.snap((1, 2)) is None)
    finally:
        sd._snap = old_snap


def test_scoped_fact_lines_say_window() -> None:
    f = sd.Frame
    flat = thumb(100)
    ws = lambda t: sd.Frame(t, scoped=True)   # noqa: E731
    check("a whole-monitor frame keeps its wording exactly",
          sd.fact_line(f(flat), f(flat), f(thumb(100, changed=30))) == "Girdiden sonra ekranda değişen alan: %30 (öncesinde ekran durgundu).")
    line = sd.fact_line(ws(flat), ws(flat), ws(thumb(100, changed=30)))
    check("a window-scoped frame says window", line == "Girdiden sonra pencerede değişen alan: %30 (öncesinde pencere durgundu).", line)
    check("window: unchanged", sd.fact_line(ws(flat), ws(flat), ws(flat)) == "Girdiden sonra pencere değişmedi.")
    line = sd.fact_line(ws(flat), ws(thumb(100, changed=8)), ws(thumb(100, changed=17)))
    check("window: already moving", line == "Pencere zaten hareketliydi (%8); girdiden sonraki fark (%9) tek başına kanıt değil.", line)
    check("black stays the black statement", sd.fact_line(ws(bytes(100)), ws(bytes(100)), ws(bytes(100))) == sd.BLACK_LINE)
    from core import tool_result
    for ln in (sd.fact_line(ws(flat), ws(flat), ws(flat)), sd.fact_line(f(flat), f(flat), f(flat))):
        check("the status of a hand result does not depend on its screen tail",
              tool_result.classify("GİRDİ GÖNDERİLDİ: d | " + ln).status == "ok")


def _grid_thumb(blocks=(), w=160, h=90, size=16) -> bytes:
    b = bytearray([100] * (w * h))
    for cx, cy in blocks:
        for y in range(cy * size, min(h, cy * size + size)):
            for x in range(cx * size, min(w, cx * size + size)):
                b[y * w + x] = 220
    return bytes(b)


def test_changed_boxes() -> None:
    base = _grid_thumb()
    check("nothing changed: no box", sd.changed_boxes(base, base, 160, (1024, 576)) == [])
    one = sd.changed_boxes(base, _grid_thumb([(2, 1)]), 160, (1600, 900))
    check("one block: one box in FRAME pixels (thumb x10)", one == [[320, 160, 160, 160]], str(one))
    two = sd.changed_boxes(base, _grid_thumb([(0, 0), (1, 0), (8, 4)]), 160, (160, 90))
    check("two regions, the larger first; touching blocks are one region", two == [[0, 0, 32, 16], [128, 64, 16, 16]], str(two))
    diag = sd.changed_boxes(base, _grid_thumb([(0, 0), (1, 1)]), 160, (160, 90))
    check("a diagonal touch is one region", diag == [[0, 0, 32, 32]], str(diag))
    many = sd.changed_boxes(base, _grid_thumb([(0, 0), (3, 0), (6, 0), (9, 0), (0, 3)]), 160, (160, 90), max_boxes=3)
    blocks = [(0, 0), (3, 0), (6, 0), (9, 0), (0, 3)]
    many = sd.changed_boxes(base, _grid_thumb(blocks), 160, (160, 90), max_boxes=3)
    inside = lambda bx, blk: bx[0] <= blk[0] * 16 and bx[1] <= blk[1] * 16 and bx[0] + bx[2] >= blk[0] * 16 + 16 and bx[1] + bx[3] >= blk[1] * 16 + 16   # noqa: E731
    check("over the limit: the rest merge into one covering box, nothing that changed is left out",
          len(many) == 3 and all(any(inside(bx, blk) for bx in many) for blk in blocks), str(many))
    check("black / empty / mismatched / odd width: []", sd.changed_boxes(bytes(14400), base, 160, (160, 90)) == []
          and sd.changed_boxes(b"", base, 160, (160, 90)) == [] and sd.changed_boxes(base, base[:-1], 160, (160, 90)) == []
          and sd.changed_boxes(base, _grid_thumb([(0, 0)]), 7, (160, 90)) == [])
    check("a pixel change below the noise threshold is no box", sd.changed_boxes(base, bytes([105] * len(base)), 160, (160, 90)) == [])
    thin = _grid_thumb([(0, 5)], h=90)   # the last, partial row of cells (rows 80-89) stays inside the frame
    edge = sd.changed_boxes(base, thin, 160, (320, 180))
    check("a partial edge cell is clipped to the frame", edge and edge[0][1] + edge[0][3] <= 180, str(edge))


def test_snap_scoped_to_a_window_rect() -> None:
    from PIL import Image, ImageDraw

    from tools import vision

    def image(x0):
        img = Image.new("RGB", (1920, 1080), (30, 30, 30))
        ImageDraw.Draw(img).rectangle([x0, 400, x0 + 79, 479], fill=(250, 250, 250))   # one 80 px "cell"
        return img

    shots = [image(1000), image(1080)]   # the cell moved one cell to the right
    calls: list = []

    def fake_grab(question="", monitor=0):
        calls.append(monitor)
        return shots[0 if len(calls) % 2 else 1], -1920, 0, 1920, 1080, [{"index": 2, "left": -1920}]

    old, old_mons = vision._grab_screen, vision.get_monitors
    vision._grab_screen = fake_grab
    vision.get_monitors = lambda: [{"index": 1, "left": 0, "top": 0, "width": 1920, "height": 1080},
                                   {"index": 2, "left": -1920, "top": 0, "width": 1920, "height": 1080}]
    try:
        win = (-1920 + 400, 100, -1920 + 400 + 802, 100 + 592)   # a small game window on monitor 2 (desktop pixels)
        a = sd._real_snap(None, 0, win)
        check("a window rect: its thumbnail is that window only (160 wide, window aspect)",
              a is not None and a.scoped and len(a.whole) == 160 * round(160 * 592 / 802), f"{a and len(a.whole)}")
        check("the monitor is the one under the rectangle's centre", calls[-1] == 2, f"{calls[-1]}")
        b = sd._real_snap(None, 2, win)
        whole_a, whole_b = sd._real_snap(None, 2), sd._real_snap(None, 2)
        scoped, full = sd.delta(a.whole, b.whole), sd.delta(whole_a.whole, whole_b.whole)
        check("a 1-cell move is far above the still threshold in the window", scoped is not None and scoped > 0.02, f"{scoped}")
        check("…and the same move on the whole monitor is at the edge of it", full is not None and full < 0.0075, f"{full}")
        check("an unusable rect (a sliver / minimised) reads the whole monitor", not sd._real_snap(None, 2, (-32000, -32000, -31840, -31840)).scoped
              and len(sd._real_snap(None, 2, (10, 10, 12, 12)).whole) == 160 * 90)
        check("a bad rect is not an exception", sd._real_snap(None, 2, ("a", 1, 2, 3)) is not None)
    finally:
        vision._grab_screen, vision.get_monitors = old, old_mons

    seen: list = []
    old_snap = sd._snap
    try:
        sd._snap = lambda region=None, monitor=0: seen.append(("2arg", region, monitor)) or None   # an older fake
        sd.snap((1, 2), 3)
        sd._snap = lambda region=None, monitor=0, rect=None: seen.append(("3arg", region, monitor, rect)) or None
        sd.snap((1, 2), 3, (0, 0, 50, 50))
    finally:
        sd._snap = old_snap
    check("snap: no rect = the two-argument call (older seams keep working); a rect is passed on",
          seen == [("2arg", (1, 2), 3), ("3arg", (1, 2), 3, (0, 0, 50, 50))], str(seen))


def main() -> int:
    for fn in (test_delta, test_fact_lines, test_real_snap_with_fake_capture, test_scoped_fact_lines_say_window,
               test_changed_boxes, test_snap_scoped_to_a_window_rect):
        print(fn.__name__)
        fn()
    if FAILS:
        print(f"SCREEN DELTA TEST FAILED ({len(FAILS)}): {FAILS}")
        return 1
    print("SCREEN DELTA TEST PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
