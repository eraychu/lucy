"""C5 A3: send_beden_durum throttling/accumulation and the motion.note_effort hook."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import jarvis_bridge as jb
from core.mind import motion

sent = []
jb._send = lambda p: sent.append(p)
FAIL = []


def check(name, ok):
    print(("OK   " if ok else "FAIL ") + name)
    if not ok:
        FAIL.append(name)


jb._BEDEN.update(t=0.0, fatigue=None, effort=0.0)
check("first send", jb.send_beden_durum(0.2, 0.05, now=100.0) and sent[-1]["effort"] == 0.05)
check("unchanged -> none", not jb.send_beden_durum(0.2, 0.0, now=101.0))
check("rate cap keeps effort", not jb.send_beden_durum(0.3, 0.04, now=100.01))
ok = jb.send_beden_durum(0.3, 0.0, now=100.1)
check("accumulated effort delivered", ok and abs(sent[-1]["effort"] - 0.04) < 1e-9 and sent[-1]["fatigue"] == 0.3)
check("bad input", not jb.send_beden_durum("x", 0.1, now=200.0) and not jb.send_beden_durum(float("nan"), 0, now=200.0))

sent.clear()
jb._BEDEN.update(t=0.0, fatigue=None, effort=0.0)
motion.reset()
motion.note_effort("jump", 1, now=1000.0)
check("note_effort pushes", len(sent) == 1 and sent[0]["type"] == "beden_durum" and sent[0]["effort"] > 0)
sys.exit(1 if FAIL else 0)
