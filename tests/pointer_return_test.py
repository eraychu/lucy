"""Shared desk on the `tools/hands.py` pointer tools (12-13 rehearsal: a `click` left Eray's pointer on her target).

click / drag / positioned scroll put the pointer back where it was; `move` keeps it; the foreground goes back to Eray's
window only while he is using the PC (the `tools/input_hands.py` rule). Fake backend only: no real input."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tools import hands  # noqa: E402
from tools import input_hands as ih  # noqa: E402

FAILS = []


def check(cond, msg):
    print(("  ok  " if cond else "  FAIL ") + msg)
    if not cond:
        FAILS.append(msg)


class _Pt:
    def __init__(self):
        self.x = self.y = 0


class _W:
    POINT = _Pt


class _U:
    def __init__(self, fake):
        self.fake = fake

    def GetCursorPos(self, ref):
        p = ref._obj
        p.x, p.y = self.fake.cur


class Fake:
    def __init__(self):
        self.cur = (1690, 1047)
        self.log = []
        self.w = _W()
        self.u = _U(self)

    def monitors(self):
        return [(0, 0, 1920, 1080), (-1080, -545, 0, 1375)]

    def set_cursor(self, x, y):
        self.cur = (int(x), int(y))
        self.log.append(("to", self.cur))
        return self.cur

    def mouse(self, flags, data=0):
        self.log.append(("mouse", flags, self.cur))

    def sleep(self, s):
        pass


def run(name, args, eray_window=(0, "")):
    fake = Fake()
    old = (hands.BACKEND, hands._anticheat_refusal, ih._his_window, ih._give_back, ih._fg)
    gave = []
    hands.BACKEND = fake
    hands._anticheat_refusal = lambda: ""
    ih._his_window = lambda: eray_window
    ih._give_back = lambda his, post: gave.append(his) or f" | ön pencere Eray'ın kullandığına geri verildi: {his[1]}"
    ih._fg = lambda: (99, "Lucy Prova")
    try:
        text, err = hands.pointer_local(name, args)
    finally:
        hands.BACKEND, hands._anticheat_refusal, ih._his_window, ih._give_back, ih._fg = old
    return text, err, fake, gave


def main():
    import ctypes  # noqa: F401 - byref on the fake POINT needs a ctypes-compatible object

    # ctypes.byref needs a ctypes instance: give the fake a real POINT-like structure
    class POINT(ctypes.Structure):
        _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

    _W.POINT = POINT

    text, err, fake, gave = run("click", {"x": -763, "y": 406})
    check(not err and text.startswith("CLICKED left at (-763, 406)"), f"click done: {text}")
    downs = [e for e in fake.log if e[0] == "mouse" and e[1] == 0x0002]
    check(downs and downs[0][2] == (-763, 406), f"the press lands on her point: {fake.log}")
    check(fake.cur == (1690, 1047), f"the pointer is back where it was: {fake.cur}")
    check("imleç geri kondu (1690, 1047)" in text, f"the result says so: {text}")
    check(not gave, "Eray not using the PC: no foreground hand-back")

    text, err, fake, gave = run("click", {"x": 100, "y": 100}, eray_window=(42, "Opera"))
    check(gave == [(42, "Opera")] and "geri verildi: Opera" in text, f"Eray using the PC: foreground handed back: {text}")

    text, err, fake, gave = run("drag", {"x": 10, "y": 10, "to_x": 200, "to_y": 50})
    check(not err and fake.cur == (1690, 1047), f"drag: pointer back: {fake.cur} {text}")

    text, err, fake, gave = run("scroll", {"x": 300, "y": 300, "notches": -2})
    check(not err and fake.cur == (1690, 1047), f"positioned scroll: pointer back: {fake.cur}")

    text, err, fake, gave = run("move", {"x": 300, "y": 300})
    check(not err and fake.cur == (300, 300) and "geri" not in text, f"move keeps the pointer where she put it: {text}")

    text, err, fake, gave = run("click", {"x": 5000, "y": 5000})
    check(err and fake.cur == (1690, 1047), f"a point on no monitor: refused, pointer untouched: {text}")

    # tap: the result gets the give-back facts; focus-free first when the flag is on
    res = {"content": [{"type": "text", "text": "tapped 'Yedi'"}], "isError": False}
    hands._append_text(res, " | imleç geri kondu (1, 2)")
    check(res["content"][0]["text"] == "tapped 'Yedi' | imleç geri kondu (1, 2)", f"tap result carries the fact: {res}")
    from core import config
    from tools import uia_hands
    old_get, old_act = config.get, uia_hands.act_click
    try:
        config.get = lambda k, d=None: True if k == "hands.focus_free" else old_get(k, d)
        uia_hands.act_click = lambda name, window="": uia_hands.Outcome(True, f"ÇAĞRILDI: '{name}' — odak ve imleç alınmadan")
        r = hands._tap_focus_free({"text": "Yedi", "window": "Hesap Makinesi"})
        check(r is not None and not r["isError"] and "ÇAĞRILDI: 'Yedi'" in r["content"][0]["text"], f"focus-free tap: {r}")
        uia_hands.act_click = lambda name, window="": uia_hands.Outcome(False)
        check(hands._tap_focus_free({"text": "Yedi"}) is None, "no focus-free way: the plain tap runs")
        config.get = lambda k, d=None: False if k == "hands.focus_free" else old_get(k, d)
        check(hands._tap_focus_free({"text": "Yedi"}) is None, "flag off: the plain tap runs")
    finally:
        config.get, uia_hands.act_click = old_get, old_act

    print(f"\n{'POINTER RETURN TEST PASSED' if not FAILS else 'POINTER RETURN TEST FAILED'} ({len(FAILS)} failure(s))")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
