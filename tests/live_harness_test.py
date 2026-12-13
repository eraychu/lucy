"""C5 H1 live harness: dev overrides (TTL/flag), airborne masking, frame-time validity, rubric verdict parsing."""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT, ROOT / "tools"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

RESULTS: list[str] = []
FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name} {detail}".rstrip()
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


def test_dev_overrides() -> None:
    from core import dev_overrides as d

    with patch.dict(os.environ, {"JARVIS_DEV_API": "0"}):
        check("off without flag (set)", d.set_body_state({"fatigue": 1})["ok"] is False)
        check("off without flag (get)", d.get_body_state() is None)
    with patch.dict(os.environ, {"JARVIS_DEV_API": "1"}):
        d.clear()
        r = d.set_body_state({"fatigue": 2.0, "arousal": -1, "caution": 0.4}, ttl=9999, now=100.0)
        check("set ok, clamped values", r["ok"] and r["detail"]["values"] == {"fatigue": 1.0, "arousal": 0.0, "caution": 0.4})
        check("ttl capped at 120 s", r["detail"]["ttl"] == 120.0)
        check("read inside ttl", (d.get_body_state(now=200.0) or {}).get("fatigue") == 1.0)
        check("expired after ttl", d.get_body_state(now=221.0) is None)
        check("expired entry stays gone", d.get_body_state(now=150.0) is None)
        check("no keys rejected", d.set_body_state({})["ok"] is False)
        check("non-number rejected", d.set_body_state({"fatigue": "x"})["ok"] is False)
        d.clear()


def test_dev_act_body_state() -> None:
    import server
    with patch.dict(os.environ, {"JARVIS_DEV_API": "1"}):
        r = server._dev_act({"action": "body_state", "fatigue": 0.3, "ttl": 10})
        check("dev act body_state ok", r["ok"] is True, str(r))
        from core import dev_overrides
        dev_overrides.clear()


def _meta(n=60, fps=30, jitter=None, jump_at=None):
    t0, frames, x = 1000.0, [], 100.0
    for i in range(n):
        dt = 1.0 / fps if not jitter else jitter(i)
        t0 += dt
        x += 4.0 if jump_at != i else 400.0
        frames.append({"t": t0, "wall": 5000.0 + (t0 - 1000.0), "rect": [int(x), 100, int(x) + 200, 400],
                       "found": True, "mon": 0, "motion": 1.0, "gmotion": 1.0})
    return {"fps": fps, "frames": frames}


def test_analyze() -> None:
    import lucy_video as v

    m = _meta(jump_at=30)
    a = v.analyze_meta(m)
    check("unmasked jump counts as teleport", a["teleports"] == 1 and a["valid"], str(a)[:160])
    wall_jump = m["frames"][30]["wall"]
    a2 = v.analyze_meta(m, airborne=[(wall_jump - 0.1, wall_jump + 0.1)])
    check("airborne window masks the jump", a2["teleports"] == 0 and a2["airborne_frames"] >= 1, str(a2)[:160])
    slow = _meta(jitter=lambda i: 0.2 if i % 5 == 0 else 1 / 30)
    check("frame-time p95 > 2x period -> invalid", v.analyze_meta(slow)["valid"] is False)
    check("too few frames", v.analyze_meta({"fps": 30, "frames": []})["valid"] is False)


def test_maneuver_parse() -> None:
    import lucy_video as v

    ts = time.strftime("%Y-%m-%d %H:%M:%S")
    lines = [f"[{ts}.100] [INFO] [walk] maneuver hop start", "noise",
             f"[{ts}.900] [INFO] [walk] maneuver hop end"]
    w = v.parse_maneuvers(lines, pad=0.0)
    check("maneuver start/end -> one window", len(w) == 1 and abs((w[0][1] - w[0][0]) - 0.8) < 0.01, str(w))
    w2 = v.parse_maneuvers(lines[:1] + [f"[{ts}.500] [INFO] [x] other"], pad=0.0)
    check("unmatched start closed at last stamp", len(w2) == 1 and w2[0][1] > w2[0][0])


def test_verdict() -> None:
    import lucy_scenarios as s

    txt = "1. YES - fine\n**2. NO** - feet slide\nQ3: YES\n2. YES ignored\nrandom text"
    v = s.parse_verdict(txt)
    check("verdict parsing", v == {1: True, 2: False, 3: True}, str(v))
    c = s.calibrate(v, {1: False, 2: False, 3: True})
    check("calibration: YES after L0 NO = pass", c[1] == "pass")
    check("calibration: NO after L0 NO = fail", c[2] == "fail")
    check("calibration: L0 YES = uncalibrated", c[3] == "uncalibrated")
    check("no L0 = uncalibrated", set(s.calibrate(v, None).values()) == {"uncalibrated"})
    check("all scenarios registered", {"cross_rl", "cross_lr", "walk_stop", "sit_window", "idle_talk", "look_at4",
                                       "watch_turn"} <= set(s.SCENARIOS))
    check("every scenario has a rubric", all(s.RUBRIC_OF[n] in s.RUBRICS for n in s.RUBRIC_OF))


def test_presence_hold() -> None:
    """Rehearsal seam: a driven copy (nobody at its keyboard) reads `present` while held; the real Lucy never does."""
    from core import dev_overrides as d, presence
    from core.mind import initiative

    with patch.dict(os.environ, {"JARVIS_DEV_API": "0"}):
        d.clear()
        check("hold off without the dev flag (set)", d.set_presence_hold(60)["ok"] is False)
        check("hold off without the dev flag (read)", d.presence_held() is False)
    with patch.dict(os.environ, {"JARVIS_DEV_API": "1"}):
        d.clear()
        check("no hold unless set", d.presence_held(now=0.0) is False)
        r = d.set_presence_hold(9999, now=100.0)
        check("ttl capped at 120 s", r["ok"] and r["detail"]["presence_hold_ttl"] == 120.0)
        check("held inside ttl", d.presence_held(now=200.0) is True)
        check("expires", d.presence_held(now=221.0) is False and d.presence_held(now=150.0) is False)
        check("bad ttl rejected", d.set_presence_hold("x")["ok"] is False)
        d.set_presence_hold(30, now=1000.0)
        d.set_presence_hold(30, now=1020.0)   # renewed
        check("renewable", d.presence_held(now=1045.0) is True and d.presence_held(now=1051.0) is False)
        # downstream through the real presence machine: input "just now" reads present, nothing else is faked
        presence.reset_for_tests()
        t0 = time.time()
        presence.observe(900.0, 0.0, now=t0)
        check("a long idle reads away", presence.state() == "away", presence.state())
        d.set_presence_hold(60)
        for i in range(1, 21):   # a return needs ~15 s of continuing input, like a person sitting down
            presence.observe(initiative._idle_seconds(), 0.0, now=t0 + i)
        check("held: the machine reads present through its own rules",
              initiative._idle_seconds() == 0.5 and presence.state() == "present", presence.state())
        check("... and audible_ok follows", presence.audible_ok()[0] is True)
        d.clear()
        check("cleared: the reading is the keyboard's again", d.presence_held() is False)
        presence.reset_for_tests()
        r = __import__("server")._dev_act({"action": "presence_hold", "ttl": 5})
        check("dev act presence_hold ok", r["ok"] is True and d.presence_held() is True, str(r))
        d.clear()


def main() -> int:
    for fn in (test_dev_overrides, test_dev_act_body_state, test_presence_hold, test_analyze, test_maneuver_parse, test_verdict):
        try:
            fn()
        except Exception as exc:  # noqa: BLE001 - test runner reports any crash
            import traceback
            traceback.print_exc()
            check(f"{fn.__name__} crashed", False, repr(exc))
    print("\n".join(RESULTS))
    if FAILS:
        print(f"\n{len(FAILS)} FAILED.")
        return 1
    print(f"\nLIVE HARNESS TESTS PASSED ({len(RESULTS)}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
