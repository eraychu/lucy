"""Click-through (body/hit_mask.py): the page's occupancy mask decides whether her window passes mouse input through.
Pure logic with a fake window style and a fake clock: no display, no Win32 call, no Qt, no network."""
import base64
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", str(Path(tempfile.mkdtemp(prefix="jarvis_hitmask_")) / "logs"))

from body import hit_mask as H  # noqa: E402

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


W, G = 40, 60


def pack(cells: set, w=W, h=G) -> str:
    """cells = {(x, y)} -> the page's wire format (row-major, LSB first)."""
    raw = bytearray((w * h + 7) // 8)
    for x, y in cells:
        i = y * w + x
        raw[i >> 3] |= 1 << (i & 7)
    return base64.b64encode(bytes(raw)).decode()


def payload(cells, w=W, h=G, age=0, seq=1, **over):
    p = {"v": 1, "w": w, "h": h, "seq": seq, "age": age, "cells": len(cells), "b": pack(cells, w, h)}
    p.update(over)
    return p


# her body: columns 15..24, rows 10..49 (centre of a 40x60 grid)
BODY = {(x, y) for x in range(15, 25) for y in range(10, 50)}


class FakeStyle:
    def ex_style(self):
        return None

    def __init__(self):
        self.on = False
        self.sets = []
        self.fail = False
        self.lie = None   # an external actor flips the real flag

    def get(self):
        return self.on

    def set(self, on):
        self.sets.append(on)
        if self.fail:
            return False
        self.on = on
        return True


class Clock:
    t = 100.0

    def __call__(self):
        return self.t


def make():
    st, clk = FakeStyle(), Clock()
    return H.ClickThrough(st, clk), st, clk


RECT = (1000, 500, 300, 450)   # x, y, w, h (logical): one cell = 7.5 x 7.5 px


def at(fx, fy):
    """Window fraction -> a logical cursor position."""
    return (RECT[0] + fx * RECT[2], RECT[1] + fy * RECT[3])


# ---- decode -----------------------------------------------------------------------------------------------------
got = H.Mask.decode(payload(BODY, age=250))
check(got is not None, "valid payload decodes")
m, age = got
check(m.w == W and m.h == G and m.n == len(BODY), "grid size and cell count survive the round trip")
check(abs(age - 0.25) < 1e-9, "the sample age is milliseconds -> seconds")
check(m.drawn(20 / 40 + 0.001, 30 / 60 + 0.001) and m.drawn(15 / 40, 10 / 60), "cells inside her are drawn (incl. the corner cell)")
check(not m.drawn(5 / 40, 30 / 60) and not m.drawn(35 / 40, 30 / 60), "cells beside her are not drawn")
check(not m.drawn(20 / 40, 5 / 60) and not m.drawn(20 / 40, 55 / 60), "row 0 is the TOP: above her head / below her feet are empty")
check(m.drawn(0.5, 10 / 60 + 0.001) and not m.drawn(0.5, 9 / 60 + 0.001), "top edge of the body is row 10 exactly")
check(H.Mask.decode(payload({(0, 0)}, w=8, h=8)) is not None, "smallest legal grid")
check(H.Mask.decode(dict(payload(BODY), w=40.0, h=60.0)) is not None, "whole-number floats from the JS bridge are accepted")

# ---- malformed masks are ignored (the page is not trusted) --------------------------------------------------------
bad = [None, "x", 5, [], {}, {"v": 2, "w": 40, "h": 60, "b": pack(BODY)},
       payload(BODY, v=True), dict(payload(BODY), w=True), dict(payload(BODY), w="40"), dict(payload(BODY), w=4), dict(payload(BODY), h=500),
       dict(payload(BODY), w=40.5), payload(BODY, b=""), payload(BODY, b=None), payload(BODY, b=123),
       payload(BODY, b="!!!notbase64!!!"), payload(BODY, b=pack(BODY)[:-8]), payload(BODY, b=pack(BODY) + "AAAA"),
       payload(BODY, b="A" * 4000), payload(set()), dict(payload(BODY), w=39)]
for i, b in enumerate(bad):
    check(H.Mask.decode(b) is None, f"malformed payload {i} is rejected without raising")
# real shape seen live through Qt WebEngine: a JS object arrives as '' (so the page sends a JSON string)
import json  # noqa: E402
js = json.dumps(payload(BODY, age=488))
check(H.Mask.decode(js) is not None and H.Mask.decode(js.encode()) is not None, "JSON string (the real page reply) and its bytes decode")
check(H.Mask.parse(js)[1] == "", "an accepted payload has an empty reason")
check(H.Mask.decode(json.dumps(dict(payload(BODY), w=40.0, h=60.0, seq=3.0, age=12.5))) is not None, "float numbers in JSON accepted")
for i, bad_s in enumerate(["{", "[]", "null", "\"x\"", json.dumps(payload(BODY, w=5)), json.dumps(payload(BODY, b="AAAA")),
                          json.dumps(payload(set())), json.dumps(payload(BODY, v=2)), "x" * 5000, b"\xff\xfe"]):
    r = H.Mask.parse(bad_s)
    check(r[0] is None and r[1], f"malformed string/bytes payload {i} is rejected with a reason ({r[1]})")
ct0 = H.ClickThrough(None)
check(ct0.set_mask("", 0.0) is False and ct0.rejected == 0 and ct0.mask is None, "'' (Qt's null) is 'no mask', not a rejection")
check(ct0.set_mask("{", 0.0) is False and ct0.rejected == 1 and ct0.last_reject, "a malformed string counts and keeps its reason")
check(ct0.set_mask(js, 0.0) is True and ct0.accepted == 1, "the JSON reply is accepted by the state machine")
check(H.Mask.decode(payload(BODY, age="soon"))[1] == 0.0, "a nonsense age counts as fresh-0, not a crash")
check(H.Mask.decode(payload(BODY, age=float("nan")))[1] == 0.0 and H.Mask.decode(payload(BODY, age=-5))[1] == 0.0,
      "NaN / negative age clamp to 0")
check(H.Mask.decode(payload(BODY, age=1e12))[1] == 60.0, "a huge age is clamped")
ct, st, clk = make()
check(ct.set_mask(payload(BODY), clk()) is True, "a good mask is accepted")
for b in bad[3:]:
    ct.set_mask(b, clk())
check(ct.mask is not None and ct.rejected >= len(bad) - 3, "garbage after a good mask is counted and does not replace it")
check(ct.set_mask(None, clk()) is False and ct.mask is None, "null from the page (not the pet page / reloaded) clears the mask")

# ---- near / padding ---------------------------------------------------------------------------------------------
m = H.Mask.decode(payload(BODY))[0]
check(m.near(14.5 / 40, 30 / 60, 1) and not m.near(14.5 / 40, 30 / 60, 0), "one cell left of her: within PAD_IN, not drawn")
check(m.near(13.5 / 40, 30 / 60, 2) and not m.near(13.5 / 40, 30 / 60, 1), "two cells away: only inside the wide ring")
check(not m.near(5 / 40, 30 / 60, 2), "far away is not near")
check(not m.near(float("nan"), 0.5, 1) and not m.near(0.5, float("inf"), 1) and not m.near(50.0, 0.5, 1),
      "non-finite / absurd fractions are simply not near (no raise)")
check(m.near(-0.001, 30 / 60, 15) in (True, False), "a ring reaching the grid from outside the window does not raise")
check(m.near(0.5, 10 / 60 - 0.001, 1), "padding reaches above the head")

# ---- window_fraction / DPI ---------------------------------------------------------------------------------------
check(H.window_fraction((1150, 725), RECT) == (0.5, 0.5), "logical cursor -> fraction")
check(H.window_fraction((1150 * 1.5, 725 * 1.5), RECT, scale=1.5) == (0.5, 0.5), "physical cursor with the screen's DPI scale -> same fraction")
fx, fy = H.window_fraction((1000 * 2.0 + 150, 500 * 2.0 + 225), RECT, scale=2.0)
check(abs(fx - 0.25) < 1e-9 and abs(fy - 0.25) < 1e-9, "200% scaling: the window origin is in logical px, the cursor in device px")
check(H.window_fraction((1, 1), (0, 0, 0, 450)) is None and H.window_fraction((1, 1), (0, 0, 300, -1)) is None,
      "degenerate window -> None")
check(H.window_fraction((1, 1), RECT, scale=0) is None and H.window_fraction("a", RECT) is None
      and H.window_fraction((float("nan"), 1), RECT) is None, "bad inputs -> None")
check(H.is_hot(at(0.5, 0.5), RECT) and H.is_hot((RECT[0] - 50, RECT[1]), RECT) and not H.is_hot((RECT[0] - 200, RECT[1]), RECT),
      "hot = on or within the margin of her window")

# ---- the rule: over her -> opaque, beside her -> pass-through ---------------------------------------------------------
ct, st, clk = make()
ct.set_mask(payload(BODY), clk())
check(ct.step(at(0.5, 0.5), RECT, now=clk()) is False and st.on is False, "cursor on her body: the window stays opaque")
clk.t += H.LEAVE_DWELL_S + 0.01   # (the leave dwell is tested below)
check(ct.step(at(0.05, 0.5), RECT, now=clk()) is True and st.on is True, "cursor in empty space: pass-through")
check(ct.step(at(0.5, 0.5), RECT, now=clk()) is False and st.on is False, "back onto her: opaque again at once")
clk.t += H.LEAVE_DWELL_S + 0.01
check(ct.step(at(0.95, 0.95), RECT, now=clk()) is True, "far corner: pass-through")
check(ct.step((RECT[0] - 400, RECT[1] - 400), RECT, now=clk()) is True, "cursor outside her window entirely: pass-through (harmless)")

# edge: approaching her from the side, the window must be opaque BEFORE the cursor touches a drawn cell
ct, st, clk = make()
ct.set_mask(payload(BODY), clk())
ct.step(at(0.05, 0.5), RECT, now=clk())
check(st.on, "setup: pass-through")
ct.step(at(14.2 / 40, 0.5), RECT, now=clk())
check(st.on is False, "one cell short of her edge the window is already opaque (a click lands on her)")

# ---- hysteresis ----------------------------------------------------------------------------------------------------
ct, st, clk = make()
ct.set_mask(payload(BODY), clk())
ct.step(at(0.5, 0.5), RECT, now=clk())                                  # opaque, last_near = now
clk.t += 0.01
ct.step(at(0.05, 0.5), RECT, now=clk())
check(st.on is False, "leaving her: the dwell keeps the window opaque for a moment (no edge flicker)")
clk.t += H.LEAVE_DWELL_S + 0.01
ct.step(at(0.05, 0.5), RECT, now=clk())
check(st.on is True, "after the dwell: pass-through")
n = len(st.sets)
ct.step(at(13.5 / 40, 0.5), RECT, now=clk())     # two cells left of her: outside PAD_IN, inside PAD_OUT
check(st.on is True, "while pass-through the ring is the SMALL one: two cells away stays pass-through")
ct.step(at(14.5 / 40, 0.5), RECT, now=clk())
check(st.on is False, "..and 0.5 cell away flips to opaque")
clk.t += 1.0
ct.step(at(13.5 / 40, 0.5), RECT, now=clk())
check(st.on is False, "once opaque, the WIDE ring keeps it opaque at two cells (hysteresis)")
ct2, st2, clk2 = make()
ct2.set_mask(payload(BODY), clk2())
flips = 0
last = None
for k in range(200):   # jitter across the PAD_IN boundary: bounded flips
    clk2.t += 0.016
    fx = (13.5 + (k % 2)) / 40   # cells 13 and 14: either side of the PAD_IN boundary
    ct2.step(at(fx, 0.5), RECT, now=clk2.t)
    if last is not None and st2.on != last:
        flips += 1
    last = st2.on
check(flips <= 2, f"a cursor jittering by a cell at the edge does not flicker the window ({flips} flips in 200 polls)")

# ---- a drag / grab / popup / held button keeps things safe ------------------------------------------------------------
ct, st, clk = make()
ct.set_mask(payload(BODY), clk())
ct.step(at(0.05, 0.5), RECT, now=clk())
check(st.on, "setup: pass-through")
ct.step(at(0.05, 0.5), RECT, grabbing=True, now=clk())
check(st.on is False, "grab in progress: the window is forced opaque even with the cursor in empty space")
for k in range(50):
    clk.t += 0.016
    ct.step(at(0.9, 0.9), RECT, grabbing=True, now=clk())
check(st.on is False and st.sets.count(True) == 1, "a long drag with the cursor far from the drawn cells never goes pass-through")
clk.t += 1.0
ct.step(at(0.9, 0.9), RECT, grabbing=False, now=clk())
check(st.on is True, "released: the normal rule applies again")
ct.step(at(0.9, 0.9), RECT, popup=True, now=clk())
check(st.on is False, "a popup / context menu open: opaque")
ct.step(at(0.9, 0.9), RECT, now=clk())
check(st.on is True, "popup closed: pass-through again")
# a button held in ANOTHER window while the cursor crosses her: do not change state either way
ct, st, clk = make()
ct.set_mask(payload(BODY), clk())
ct.step(at(0.05, 0.5), RECT, now=clk())
ct.step(at(0.5, 0.5), RECT, button_down=True, now=clk())
check(st.on is True, "button held elsewhere (pass-through): crossing her does not steal the rest of that click")
ct.step(at(0.5, 0.5), RECT, button_down=False, now=clk())
check(st.on is False, "button released: opaque over her")
ct.step(at(0.05, 0.5), RECT, button_down=True, now=clk())
clk.t += 1.0
ct.step(at(0.05, 0.5), RECT, button_down=True, now=clk())
check(st.on is False, "button held while opaque: frozen opaque (her own press sequence)")

# ---- flag off / unusable mask = the old behaviour ------------------------------------------------------------------------
ct, st, clk = make()
ct.set_mask(payload(BODY), clk())
ct.step(at(0.05, 0.5), RECT, now=clk())
check(st.on is True, "setup: pass-through")
ct.step(at(0.05, 0.5), RECT, enabled=False, now=clk())
check(st.on is False, "kill switch off: opaque at once, exactly the old behaviour")
for k in range(10):
    clk.t += 0.1
    ct.step(at(0.05, 0.5), RECT, enabled=False, now=clk())
check(st.on is False and st.sets == [True, False], "kill switch off: no further style calls")
ct, st, clk = make()
ct.step(at(0.05, 0.5), RECT, now=clk())
check(st.on is False and st.sets == [], "no mask yet: the window is never touched")
ct.set_mask(payload(BODY), clk())
ct.step(at(0.05, 0.5), RECT, now=clk())
check(st.on is True, "setup: pass-through")
clk.t += H.MASK_STALE_S + 0.5
ct.step(at(0.05, 0.5), RECT, now=clk())
check(st.on is False, "a stale mask (page frozen / hidden) is not trusted: opaque")
ct.set_mask(payload(BODY, age=5000), clk())
ct.step(at(0.05, 0.5), RECT, now=clk())
check(st.on is False, "a sample the page says is already old is stale on arrival")
ct.set_mask(payload(BODY, age=100), clk())
ct.step(at(0.05, 0.5), RECT, now=clk())
check(st.on is True, "a fresh one works again")
ct.step(at(0.05, 0.5), RECT, visible=False, now=clk())
check(st.on is False, "window hidden: opaque")
ct.set_mask(None, clk())
ct.step(at(0.05, 0.5), RECT, now=clk())
check(st.on is False, "the page lost its mask (reload / panel page): opaque")
ct.set_mask(payload(BODY), clk())
ct.step(None, RECT, now=clk())
check(st.on is False, "no cursor: opaque")

# ---- the style layer ---------------------------------------------------------------------------------------------------
ct, st, clk = make()
ct.set_mask(payload(BODY), clk())
st.fail = True
for k in range(8):
    clk.t += 0.1
    ct.step(at(0.05, 0.5), RECT, now=clk())
check(ct.disabled and ct.transparent is False, "a window flag that cannot be set disables the feature (stays opaque)")
n = len(st.sets)
clk.t += 0.1
ct.step(at(0.05, 0.5), RECT, now=clk())
check(len(st.sets) == n, "once disabled it stops calling Win32")
ct, st, clk = make()
ct.set_mask(payload(BODY), clk())
ct.step(at(0.05, 0.5), RECT, now=clk())
st.on = False                           # somebody (Qt re-creating the window) cleared the flag behind our back
clk.t += H.HEAL_S + 0.1
ct.step(at(0.05, 0.5), RECT, now=clk())
check(st.on is True and ct.heals == 1, "a flag changed behind our back is noticed and re-applied")

# ---- Win32 layer (real HWND not needed): the class is importable and inert off-window --------------------------------------
w = H.Win32Style(lambda: 0)
check(w.get() is None and w.set(True) is False and w.ex_style() is None, "no window: reads None, sets nothing, never raises")
check(isinstance(w.buttons_down(), bool), "button probe returns a bool")

# ---- fact line and dev probe without a driver ---------------------------------------------------------------------------------
H.CURRENT = None
check(H.fact_line() == "", "no driver installed: no fact claimed")
check(H.dev_probe({"x": 1, "y": 1})["ok"] is False, "dev probe without a driver says so")


class FakeDriver:
    def __init__(self, ctl, style):
        self.ctl, self.style = ctl, style
        self.last_rect, self.dev_cursor = RECT, None
        self._enabled = True

    def snapshot(self):
        c = self.ctl
        return {"enabled": self._enabled, "failed": "", "disabled": c.disabled, "input_transparent": self.style.get(),
                "usable": c.usable(), "mask_age_s": c.mask_age()}


ct, st, clk = make()
H.CURRENT = FakeDriver(ct, st)
check(H.fact_line() == "", "driver without a mask: she is not told a thing that is not running")
ct.set_mask(payload(BODY), clk.t)
ct.step(at(0.05, 0.5), RECT, now=clk.t)
_clock_patch = patch.object(H.time, "monotonic", clk)   # the probe reads the monotonic clock
_clock_patch.start()
r = H.dev_probe({"x": at(0.5, 0.5)[0], "y": at(0.5, 0.5)[1], "dump": True})
d = r["detail"]
check(r["ok"] and d["inside_window"] is True and d["drawn"] is True and d["near"] is True, "probe over her body: inside, drawn")
check(d["would_pass"] is False and d["input_transparent"] is True, "probe reports the rule's answer and the REAL flag separately")
check(len(d["rows"]) == G and len(d["rows"][0]) == W and d["rows"][30][20] == "#" and d["rows"][0][0] == ".", "probe dumps the grid")
d = H.dev_probe({"x": at(0.05, 0.5)[0], "y": at(0.05, 0.5)[1]})["detail"]
check(d["inside_window"] is True and d["drawn"] is False and d["would_pass"] is True, "probe beside her: empty, would pass through")
d = H.dev_probe({"x": 5, "y": 5})["detail"]
check(d["inside_window"] is False, "probe outside the window")
d = H.dev_probe({"nx": 0.5, "ny": 0.5})["detail"]
check(d["drawn"] is True and d["fraction"] == [0.5, 0.5], "probe by window fraction")
check("fraction" not in H.dev_probe({})["detail"] and H.dev_probe({"x": "a", "y": None})["ok"], "probe with junk input does not raise")
check(d["mask_age_s"] is not None and d["layered"] is None, "probe carries the mask age; a fake window has no ex-style")
check("pencere" in H.fact_line() and "arkandaki" in H.fact_line(), "with a fresh mask she gets the fact (Turkish)")
H.CURRENT._enabled = False
check(H.fact_line() == "", "kill switch off: the fact is withdrawn")
H.CURRENT = None
_clock_patch.stop()

# ---- config + wiring on disk ----------------------------------------------------------------------------------------------
from core import config  # noqa: E402

check(config.SETTINGS["ui.click_through"].default is True and config.SETTINGS["ui.click_through"].type is bool,
      "kill switch exists, default ON")
os.environ["JARVIS_UI_CLICK_THROUGH"] = "0"
check(config.get("ui.click_through") is False and H._enabled() is False, "env switch turns it off")
os.environ.pop("JARVIS_UI_CLICK_THROUGH")
html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
check(html.index("hitmask.js") < html.index("/static/js/avatar.js"), "hitmask.js is loaded before avatar.js (it wraps rAF first)")
js = (ROOT / "frontend" / "js" / "hitmask.js").read_text(encoding="utf-8")
check("__hitMask" in js and "take(" in js and "ALPHA_MIN" in js and "GW = 40, GH = 60" in js, "page side exposes the pull API with the 40x60 grid")
check(H.GW_MIN <= 40 <= H.GW_MAX and H.GW_MIN <= 60 <= H.GW_MAX, "the page's grid is inside what Python accepts")
src = (ROOT / "run_jarvis3d.py").read_text(encoding="utf-8")
check("hit_mask.install(self)" in src, "the window shell installs it")
check(".setWindowFlag" not in (ROOT / "body" / "hit_mask.py").read_text(encoding="utf-8"),
      "no window-flag change (that would recreate the window: flicker, lost affinity)")
hm = (ROOT / "body" / "hit_mask.py").read_text(encoding="utf-8")
check("SetWindowPos" not in hm.split('"""', 2)[2] and "SetWindowDisplayAffinity" not in hm.split('"""', 2)[2],
      "no z-order / display-affinity call in the implementation")

print(f"hit_mask_test: {PASS} checks passed")
