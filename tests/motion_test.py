"""C5 M1: body fatigue (core/mind/motion)."""
import math
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))

from core.mind import motion  # noqa: E402

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def main():
    motion.reset()
    check(motion.level(0) == 0.0, "starts rested")
    motion.note_effort("walk", 10, now=0)
    a = motion.level(0)
    check(0 < a < 1, "walk adds fatigue")
    check(motion.level(240) < a, "decays over time")
    check(abs(motion.level(240) - a * 0.3679) < 0.01, "exp decay with tau")
    motion.reset()
    motion.note_effort("fall", 1, now=0)
    motion.note_effort("jump", 1, now=0)
    check(motion.level(0) > 0.15, "fall and jump stack")
    motion.note_effort("bogus", 5, now=0)
    motion.note_effort("walk", -3, now=0)
    motion.note_effort("walk", float("nan"), now=0)
    b = motion.level(0)
    check(abs(b - (1 - math.exp(-0.17))) < 1e-6, "invalid effort ignored")
    motion.reset()
    motion.note_effort("fall", 1, now=0)
    motion.note_effort("fall", 100, now=0)
    check(0.999 < motion.level(0) <= 1.0, "saturates toward 1")
    # A few crossings tire her, they do not pin her at 1 (X1 live: 0.9-0.98 after a few crossings).
    motion.reset()
    t = 0.0
    for i in range(5):
        motion.note_effort("walk", 8, now=t)
        motion.note_effort("jump" if i % 2 == 0 else "fall", 1.3 if i % 2 == 0 else 0.33, now=t + 8)
        t += 32.0
    few = motion.level(t)
    check(0.1 < few < 0.5, f"a few crossings: tired, not maxed ({few:.2f})")
    for i in range(60):
        motion.note_effort("walk", 8, now=t)
        motion.note_effort("jump", 1.3, now=t + 8)
        t += 32.0
    many = motion.level(t)
    check(few < many < 0.8, f"a long run of crossings stays below exhaustion ({many:.2f})")
    motion.reset()
    motion.note_effort("jump", 1, now=0)
    a1 = motion.level(0)
    motion.note_effort("jump", 1, now=0)
    check(motion.level(0) - a1 < a1, "a tired body takes the same effort less (remaining capacity)")
    # The persona knob is live: ic_dunya.hareket_yorgunluk (a direct child, not under kanallar) is read.
    from soul import persona
    raw = persona.ic_dunya().get("hareket_yorgunluk")
    check(isinstance(raw, dict) and raw.get("yurume"), f"persona has ic_dunya.hareket_yorgunluk: {raw}")
    saved = dict(motion._DEFAULTS)
    try:
        motion._DEFAULTS.update({k: 999.0 for k in motion._DEFAULTS})
        got = motion._params()
        check(all(got[k] == float(raw[k]) for k in raw), f"persona values override the defaults: {got}")
    finally:
        motion._DEFAULTS.update(saved)
    # seated decays faster
    motion.reset()
    motion.note_effort("jump", 5, now=0)
    start = motion.level(0)
    motion.note_posture("ledge_sitting", now=0)
    seated = motion.level(60)
    motion.reset()
    motion.note_effort("jump", 5, now=0)
    standing = motion.level(60)
    check(seated < standing < start, "seated decays faster than standing")
    motion.on_posture_event(old="sitting", new="standing")
    check(motion._S["seated"] is False, "event handler switches rate back")
    motion.reset()
    import time as _time

    from core import bus
    bus.publish(bus.POSTURE_CHANGED, old="standing", new="sitting", source="user")
    for _ in range(50):
        if motion._S["seated"]:
            break
        _time.sleep(0.02)
    check(motion._S["seated"] is True, "subscribed to POSTURE_CHANGED (seated decay is live)")
    motion.reset()
    from core.mind import initiative
    motion.note_effort("fall", 1, now=1000.0)
    check(motion.level(1000.0) > 0.1, "effort raises the body fatigue level the body reads")
    initiative.reset_for_tests()
    initiative._S.kurulu = False
    initiative._kur()
    check("core.mind.motion" in sys.modules, "the first tick wires body fatigue (posture subscription)")
    motion.reset()
    print(f"MOTION TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
