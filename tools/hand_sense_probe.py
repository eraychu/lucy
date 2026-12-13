"""Evidence that the hand sense classifies synthetic input as injected on THIS machine (7a, 2026-12-12).

Starts the Raw Input sense, sends ONE relative mouse move of 1 count and ONE harmless key (F24 down + up) through the
input hands' own backend, waits 5 s and prints counts only (never key identities). Exit 0 when the sense saw both kinds
of injected input and counted them as injected; exit 1 otherwise (including: the sense could not start).

Run: python tools/hand_sense_probe.py     (no Lucy needed; do not run it while Eray is mid-game)
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from perception import hand_sense  # noqa: E402
from tools import input_hands as ih  # noqa: E402

VK_F24 = 0x87
WAIT_SEC = 5.0


def main() -> int:
    sense = hand_sense.SENSE
    if not sense.ensure():
        print("hand sense: UNAVAILABLE (not Windows, flag off, or Raw Input registration failed)")
        return 1
    time.sleep(0.3)    # let the message loop settle
    before_phys = sense.physical_counts()
    t0 = sense.now()
    ih.BACKEND.move_rel(1, 0)
    ih.BACKEND.key(VK_F24, True)
    ih.BACKEND.key(VK_F24, False)
    time.sleep(WAIT_SEC)
    inj = sense.injected_counts()
    phys = sense.physical_counts()
    h = sense.since(t0)
    print("sent: 1 relative mouse move (1 count), 1 key press (down+up)")
    print(f"injected events seen (classified injected): {inj}")
    print(f"physical events by kind before: {before_phys}  after: {phys}")
    print(f"since(t0): keys={h.keys} buttons={h.buttons} wheel={h.wheel} travel={h.travel} peak={h.peak_travel} "
          f"available={h.available} deliberate={sense.deliberate(h)}")
    seen_both = inj.get("move", 0) > 0 and inj.get("key", 0) > 0
    sense.stop()
    if not seen_both:
        print("RESULT: FAIL - injected move/key not seen as injected (hDevice may be non-NULL, or the events were missed)")
        return 1
    print("RESULT: OK - injected input is seen and classified injected")
    return 0


if __name__ == "__main__":
    sys.exit(main())
