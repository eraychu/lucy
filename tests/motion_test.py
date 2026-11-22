"""C5 M1: body fatigue (core/mind/motion)."""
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
    check(motion.level(0) > 0.2, "fall and jump stack")
    motion.note_effort("bogus", 5, now=0)
    motion.note_effort("walk", -3, now=0)
    motion.note_effort("walk", float("nan"), now=0)
    b = motion.level(0)
    check(abs(b - 0.23) < 1e-6, "invalid effort ignored")
    motion.reset()
    motion.note_effort("fall", 1, now=0)
    motion.note_effort("fall", 100, now=0)
    check(motion.level(0) == 1.0, "clamped to 1")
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
    import core.mind.arbiter as arb
    motion.note_effort("fall", 1, now=1000.0)
    check(arb._beden_yorgunlugu(1000.0) > 0.1, "arbiter reads motion.level")
    motion.reset()
    print(f"MOTION TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
