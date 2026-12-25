"""`see_screen` capture/encode path (2026-12-05): what is captured, at what width, encoded how often. No model call:
`_send_vision_request` is a fake that records the picture it would have sent; the screen grab is a fake image.

- A look inside the primary monitor grabs the primary display only (`all_screens=False`, ~30 ms cheaper); a look that
  touches another monitor asks for the whole virtual desktop. One monitor per look: the tool's `monitor` picks it (0 =
  the monitor of the front window, else the primary); words of the question never do (ADR-043). The header lists all
  monitors, marks the shown one and says how another is seen (2026-12-08 rehearsal R1).
- The picture is JPEG-encoded ONCE and the grid labels are drawn at their final size (the old path drew at 1920 px,
  decoded, shrank to 1280 and encoded again).
- Text must stay readable: a quick-model look at ONE monitor goes out at 1280 px; a detail question keeps 1920 px.
- A capture-excluded foreground window (or an unreadable capture-exclusion state) refuses the grab before ImageGrab:
  no pixels, no model request, no picture.
"""
import base64
import io
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))

from PIL import Image  # noqa: E402

from tools import vision  # noqa: E402

PASS = 0
MONS = [
    {"primary": True, "left": 0, "top": 0, "right": 1920, "bottom": 1080, "width": 1920, "height": 1080, "index": 1},
    {"primary": False, "left": -1080, "top": -545, "right": 0, "bottom": 1375, "width": 1080, "height": 1920, "index": 2},
]


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


FRONT = {"rect": None}   # the front window's rectangle the fake desktop reports (None = none known)


def _look(question: str, monitor: int):
    grabs, sent = [], {}

    def fake_grab(bbox=None, all_screens=False, **_kw):
        grabs.append((bbox, all_screens))
        return Image.new("RGB", (bbox[2] - bbox[0], bbox[3] - bbox[1]), (30, 30, 30))

    def fake_send(b64, mime, prompt, **_kw):
        raw = base64.b64decode(b64)
        sent.update(size=Image.open(io.BytesIO(raw)).size, mime=mime, calls=sent.get("calls", 0) + 1)
        return "tamam"

    with patch.object(vision, "get_monitors", lambda: [dict(m) for m in MONS]), \
            patch.object(vision, "_foreground_capture_exclusion", lambda: False), \
            patch.object(vision.ImageGrab, "grab", fake_grab), \
            patch.object(vision, "_send_vision_request", fake_send), \
            patch.object(vision, "_mask_own_windows_on_shot", lambda *a, **k: None), \
            patch.object(vision, "_foreground_rect", lambda: FRONT["rect"]), \
            patch.object(vision, "_FAST_SCREEN_MODEL", "fast-model"):
        out = vision.capture_and_analyze_screen(question=question, monitor=monitor)
    return grabs, sent, out


def primary_look_grabs_only_the_primary_display():
    grabs, sent, out = _look("Ekranda ne var?", 1)
    check(grabs == [((0, 0, 1920, 1080), False)], f"primary only, no virtual-desktop grab: {grabs}")
    check(sent["size"] == (1280, 720), f"quick look at one monitor goes out at 1280 px: {sent}")
    check(sent["calls"] == 1 and "MON 1" in out, f"one model request, monitor named: {out}")
    # the header states ALL monitors that exist, which one the picture shows, and how the other is seen
    check("MON 2" in out and "dikey" in out and "1080x1920" in out and "solunda" in out, f"all monitors as facts: {out}")
    mon1 = next(x for x in out.split(" | ") if x.startswith("[MONİTÖRLER: MON 1") or x.startswith("MON 1"))
    check(out.count("[BU GÖRÜNTÜDE]") == 1 and "[BU GÖRÜNTÜDE]" in mon1, f"which monitor the picture shows: {out}")
    check("monitor=2" in out and "yalnız MON 1" in out, f"how another monitor is seen: {out}")


def detail_question_keeps_full_width():
    grabs, sent, _ = _look("butonların koordinatlarını oku", 1)
    check(sent["size"] == (1920, 1080), f"a detail question is not shrunk: {sent}")
    check(grabs[0][1] is False, "still the primary display only")


def other_monitor_asks_for_the_virtual_desktop():
    grabs, sent, out = _look("Ekranda ne var?", 2)
    check(grabs[0][1] is True and grabs[0][0] == (-1080, -545, 0, 1375), f"second monitor: {grabs}")
    check(sent["size"] == (1080, 1920), f"portrait monitor keeps its pixels: {sent}")
    check("yalnız MON 2" in out and "monitor=1" in out, f"the header names the shown and the other monitor: {out}")


def words_in_the_question_never_pick_the_monitor():
    """ADR-043: "sol ekran", "iki ekran" ... used to choose the monitor; now only the tool's `monitor` does."""
    FRONT["rect"] = None   # no front window known -> primary
    for q in ("sol ekranda ne var", "solda ne var", "iki ekranda ne var", "tüm ekranlara bak", "2. ekran"):
        grabs, _, out = _look(q, 0)
        check(grabs == [((0, 0, 1920, 1080), False)], f"{q!r} did not move the look: {grabs}")
        check("yalnız MON 1" in out, f"{q!r}: {out}")


def default_monitor_is_the_one_with_the_front_window():
    for rect, want in (((-1000, 100, -100, 1200), (-1080, -545, 0, 1375)),    # inside the portrait monitor
                       ((100, 100, 1500, 900), (0, 0, 1920, 1080)),           # inside the primary
                       ((-300, 200, 700, 800), (0, 0, 1920, 1080)),           # straddles: the larger part is on the primary
                       ((-32000, -32000, -31840, -31972), (0, 0, 1920, 1080))):  # minimised: nowhere -> primary
        FRONT["rect"] = rect
        grabs, _, out = _look("Ekranda ne var?", 0)
        check(grabs[0][0] == want, f"{rect}: {grabs}")
    FRONT["rect"] = (-1000, 100, -100, 1200)
    _, _, out = _look("Ekranda ne var?", 0)
    FRONT["rect"] = None
    check("yalnız MON 2" in out and "monitor verilmediğinde" in out, f"the default is stated: {out}")
    mons1 = [MONS[0]]
    check(vision.default_monitor(mons1) == 1, "one monitor: no guessing")


def a_monitor_that_does_not_exist_is_an_error_not_another_monitor():
    grabs, sent, out = _look("Ekranda ne var?", 5)
    check(not grabs and not sent and "monitor=5" in out and "MON 1" in out and "MON 2" in out, f"stated, nothing captured: {out}")


def eyes_look_header_carries_all_monitors_and_the_note():
    grabs = []

    def fake_grab(bbox=None, all_screens=False, **_kw):
        grabs.append(bbox)
        return Image.new("RGB", (bbox[2] - bbox[0], bbox[3] - bbox[1]), (30, 30, 30))

    with patch.object(vision, "get_monitors", lambda: [dict(m) for m in MONS]), \
            patch.object(vision, "_foreground_capture_exclusion", lambda: False), \
            patch.object(vision.ImageGrab, "grab", fake_grab), \
            patch.object(vision, "_mask_own_windows_on_shot", lambda *a, **k: None), \
            patch.object(vision, "_foreground_rect", lambda: (-1000, 100, -100, 1200)), \
            patch.object(vision._ScreenOcr, "result", lambda self: ""):
        look = vision.capture_for_eyes("bak", 0, "claude-sonnet-5-5")
        one = vision.capture_for_eyes("bak", 1, "claude-sonnet-5-5")
    check(grabs[0] == (-1080, -545, 0, 1375) and look["shown"] == [2], f"default = monitor of the front window: {grabs}")
    check("MON 1" in look["monitors"] and "MON 2" in look["monitors"] and look["monitors"].count("[BU GÖRÜNTÜDE]") == 1,
          look["monitors"])
    check(look["others"] == [1] and look["monitor_given"] is False, f"{look['others']} {look['monitor_given']}")
    check(one["monitor_given"] is True and one["others"] == [2] and one["shown"] == [1], f"explicit monitor: {one}")
    with patch.object(vision, "get_monitors", lambda: [dict(MONS[0])]), \
            patch.object(vision, "_foreground_capture_exclusion", lambda: False), \
            patch.object(vision.ImageGrab, "grab", fake_grab), \
            patch.object(vision, "_mask_own_windows_on_shot", lambda *a, **k: None), \
            patch.object(vision._ScreenOcr, "result", lambda self: ""):
        single = vision.capture_for_eyes("bak", 0, "claude-sonnet-5-5")
    check(single["others"] == [] and single["shown"] == [1], "one monitor: nothing to explain")


def capture_exclusion_gate_refuses_before_pixels():
    """Gate True (own window hidden from capture) and None (unreadable): no ImageGrab, no model request, no b64."""
    for gate in (True, None):
        grabs, sends = [], []

        def fake_grab(**_kw):
            grabs.append(_kw)
            return Image.new("RGB", (10, 10), (30, 30, 30))

        def fake_send(*a, **k):
            sends.append((a, k))
            return "çağrılmamalı"

        with patch.object(vision, "get_monitors", lambda: [dict(m) for m in MONS]), \
                patch.object(vision, "_foreground_capture_exclusion", lambda gate=gate: gate), \
                patch.object(vision.ImageGrab, "grab", fake_grab), \
                patch.object(vision, "_send_vision_request", fake_send):
            analyzed = vision.capture_and_analyze_screen(question="Ekranda ne var?", monitor=1)
            look = vision.capture_for_eyes("bak", 1, "claude-sonnet-5-5")
        check(isinstance(analyzed, str) and analyzed.startswith("EKRAN YAKALAMA HATASI"),
              f"gate {gate!r}: analyze returns a capture error: {analyzed!r}")
        check(isinstance(look.get("error"), str) and look["error"].startswith("EKRAN YAKALAMA HATASI"),
              f"gate {gate!r}: eyes returns a capture error: {look!r}")
        check(look.get("b64") == "", f"gate {gate!r}: no picture encoded: {look!r}")
        check(not grabs, f"gate {gate!r}: ImageGrab was never called: {grabs!r}")
        check(not sends, f"gate {gate!r}: vision request was never called: {sends!r}")

    from core.hands import screen as hands_screen

    grabs = []

    def broken_grab(**_kw):
        grabs.append(_kw)
        return Image.new("RGB", (10, 10), (30, 30, 30))

    with patch.object(vision, "get_monitors", lambda: [dict(m) for m in MONS]), \
            patch.object(hands_screen.Env, "foreground_capture_exclusion",
                         side_effect=RuntimeError("win32 yok")), \
            patch.object(vision.ImageGrab, "grab", broken_grab):
        check(vision._foreground_capture_exclusion() is None, "helper: measurement error fails closed to None")
        out = vision.capture_and_analyze_screen(question="Ekranda ne var?", monitor=1)
    check(isinstance(out, str) and out.startswith("EKRAN YAKALAMA HATASI") and not grabs,
          f"measurement error refuses capture before ImageGrab: {out!r} grabs={grabs!r}")


def encoded_once_with_grid_at_final_size():
    calls = []
    real = vision._draw_grid_and_badges

    def spy(img, *a, **k):
        calls.append(k.get("max_w", 1920))
        return real(img, *a, **k)

    with patch.object(vision, "_draw_grid_and_badges", spy):
        _look("Ekranda ne var?", 0)
    check(calls == [1280], f"one grid pass at the final width: {calls}")
    check(not hasattr(vision, "_scaled_image"), "no second decode/resize/encode step left")


def main() -> int:
    for fn in (primary_look_grabs_only_the_primary_display, detail_question_keeps_full_width,
               other_monitor_asks_for_the_virtual_desktop, words_in_the_question_never_pick_the_monitor,
               default_monitor_is_the_one_with_the_front_window, a_monitor_that_does_not_exist_is_an_error_not_another_monitor,
               eyes_look_header_carries_all_monitors_and_the_note, capture_exclusion_gate_refuses_before_pixels,
               encoded_once_with_grid_at_final_size):
        fn()
    print(f"{PASS}/{PASS} geçti")
    return 0


if __name__ == "__main__":
    sys.exit(main())
