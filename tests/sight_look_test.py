"""Sight authority (blindness as state, back-off, once-logged) and same-scene look reuse. Fakes only: no network, no
real screen, no real session lock."""
from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

PASS = 0
FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    global PASS
    if cond:
        PASS += 1
    else:
        FAILS.append(f"{name} {detail}".strip())
        print(f"[FAIL] {name} {detail}")


def test_sight() -> None:
    from perception import sight

    logs: list[tuple] = []
    sight.reset_for_tests()
    with patch.object(sight, "_log", lambda lvl, msg: logs.append((lvl, msg))), \
            patch.object(sight, "session_locked", lambda: False):
        check("sees by default", not sight.blind() and sight.prompt_line() == "")
        t = 1000.0
        sight.note_fail(OSError("BitBlt"), t)
        sight.note_fail(OSError("BitBlt"), t + 1)
        check("two failures are a hiccup, not blindness", not sight.blind() and not logs)
        sight.note_fail(OSError("BitBlt"), t + 2)
        check("third failure = blind, logged once", sight.blind() and len(logs) == 1 and logs[0][0] == "warning")
        for i in range(50):
            sight.note_fail(OSError("BitBlt"), t + 3 + i)
        check("no log spam while blind", len(logs) == 1, str(len(logs)))
        check("back-off: no grab right after a failure", sight.before_capture(t + 53 + 0.1) is False)
        check("back-off ends (30 s cap)", sight.before_capture(t + 53 + 31) is True)
        check("wait_sec backs off", sight.wait_sec(1.0) >= sight.LOCKED_POLL_SEC)
        line = sight.prompt_line(t + 3700)
        check("prompt line says blind, since when and not to invent", "Görüş: YOK" in line and "uydurma" in line
              and "1 sa" in line, line)
        sight.note_ok(t + 3800)
        check("recovery logged once, state cleared", len(logs) == 2 and logs[1][0] == "info" and not sight.blind()
              and sight.prompt_line() == "")
        check("immediate resume", sight.before_capture(t + 3801) is True and sight.wait_sec(1.0) == 1.0)

    sight.reset_for_tests()
    logs.clear()
    with patch.object(sight, "_log", lambda lvl, msg: logs.append((lvl, msg))), \
            patch.object(sight, "session_locked", lambda: True):
        check("locked: no grab attempted", sight.before_capture(5000.0) is False)
        check("locked: blind at once with the reason", sight.blind() and "kilitli" in sight.status()["reason"])
        for i in range(20):
            sight.before_capture(5001.0 + i)
        check("locked: one log line for the loss", len(logs) == 1)
    with patch.object(sight, "_log", lambda lvl, msg: logs.append((lvl, msg))), \
            patch.object(sight, "session_locked", lambda: False):
        check("unlock: the very next tick may grab", sight.before_capture(5030.0) is True)
        sight.note_ok(5030.0)
        check("unlock: recovery logged", not sight.blind() and logs[-1][1].startswith("görüş geri geldi"))
    sight.reset_for_tests()


def test_omni_tick_uses_sight() -> None:
    from perception import omni_watch, sight

    sight.reset_for_tests()
    grabs = []

    def boom(_w):
        grabs.append(1)
        raise OSError("BitBlt")

    import tools.video as video

    with patch.object(sight, "_log", lambda *a: None), patch.object(sight, "session_locked", lambda: False), \
            patch.object(video, "_grab_screen", boom), patch.object(omni_watch, "_foreground_title", lambda: "x"), \
            patch.object(omni_watch, "_own_window_front", lambda: False), patch.object(omni_watch, "_log", lambda *a: None):
        r = None
        for _ in range(3):
            r = omni_watch._tick(None, 0.0)
        check("failed grab does not raise, returns no thumb", r == (None, 0.0))
        check("three failures -> blind", sight.blind())
        n = len(grabs)
        omni_watch._tick(None, 0.0)
        check("blind: back-off skips the grab", len(grabs) == n)
    sight.reset_for_tests()


def _snap_media(page_version: int = 1):
    from perception import screen_state

    screen_state.reset_for_tests()
    screen_state.update(now=100.0, fg="Tavuk Videosu - YouTube - Opera")
    snap = screen_state.snapshot()
    screen_state.set_visual("komik bir video", snap.page_version, now=101.0)
    return screen_state.snapshot()


def test_same_scene_reuse() -> None:
    from PIL import Image

    from perception import screen_state, screen_vision as V

    V.reset_for_tests()
    snap = _snap_media()
    calls: list[str] = []
    imgs = {"a": Image.new("RGB", (1280, 720), (30, 30, 30)), "b": Image.new("RGB", (1280, 720), (30, 30, 30)),
            "c": Image.new("RGB", (1280, 720), (240, 240, 240))}
    cur = {"k": "a"}

    def fake_fast(b64, prompt, max_tokens=32):
        calls.append(prompt)
        return "yeni sahne"

    from tools import vision

    with patch.object(V, "grab_window", lambda title, w=1280: imgs[cur["k"]]), \
            patch.object(vision, "analyze_frame_fast", fake_fast), patch.object(V, "_log", lambda *a: None):
        screen_state.set_visual("ilk tarif", snap.page_version, now=102.0)
        # first look on this page really calls the model
        check("first look calls the model", V.look("merak") is True and len(calls) == 1)
        check("caption prompt carries the window title and media facts", "Tavuk Videosu" in calls[0])
        cur["k"] = "b"
        screen_state.set_visual("ilk tarif", snap.page_version, now=103.0)
        ok = V.look("merak")
        check("same scene: reused, no new call, still True", ok is True and len(calls) == 1, str(len(calls)))
        check("reuse counted", V.status()["reused"] == 1)
        g = screen_state.snapshot().gorsel
        check("description kept with its original timestamp", g is not None and g.ts == 103.0 and g.metin == "ilk tarif")
        cur["k"] = "c"
        V.look("merak")
        check("changed scene: new call", len(calls) == 2)
        cur["k"] = "c"
        V.look("merak", force=True)
        check("force bypasses the reuse (task / Eray asked)", len(calls) == 3)
    V.reset_for_tests()
    screen_state.reset_for_tests()


def main() -> None:
    for fn in (test_sight, test_omni_tick_uses_sight, test_same_scene_reuse):
        fn()
    print(f"sight_look_test: {PASS} checks passed, {len(FAILS)} failed")
    if FAILS:
        sys.exit(1)


if __name__ == "__main__":
    main()
