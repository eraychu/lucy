"""Instant spectator, step 2: the reflex takes `SAHNE_ANI` (perception/reflex.on_moment).

Fake body, fake inner state, an injected clock and a fake fast sense: no real capture, no window, no model.
The reflex is involuntary orientation only: eyes (and on a strong drive a face flicker) to the game window; it never
speaks and never picks a gesture. While the fast sense runs it is the one source of screen / sound stimuli.
"""
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_reflex_moment_logs_"))

from core import bus, modules  # noqa: E402
from perception import fast_sense, reflex as R  # noqa: E402

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


class Clock:
    def __init__(self, t=1000.0):
        self.t = t

    def __call__(self):
        return self.t


class Roll:
    def __init__(self, v=0.0):
        self.v = v

    def random(self):
        return self.v


class FakeBody:
    def __init__(self):
        self.gazes, self.faces = [], []
        self.rect = (1920, 0, 3840, 1080)      # the game window on his second monitor

    def off(self, key):
        return ""

    def gaze(self, rect, point, ttl):
        self.gazes.append({"rect": rect, "point": point, "ttl": ttl})
        return True

    def face(self, emotion, hold_ms):
        self.faces.append((emotion, hold_ms))
        return True

    def glance_rect(self):
        return self.rect


def make(inner=None, roll=0.0):
    body, clk, events, records = FakeBody(), Clock(), [], []
    eng = R.Reflex(body=body, sense=lambda: inner or R.Inner(), clock=clk, rng=Roll(roll), enabled=lambda: True,
                   record=lambda k, p: records.append((k, p)), publish=lambda **p: events.append(p))
    return eng, body, clk, events, records


class Covering:
    """A stand-in fast sense: covers() is whatever the test says."""
    def __init__(self, on):
        self.on = on

    def covers(self, kind):
        return self.on


def moment_moves_the_eyes():
    eng, body, clk, events, records = make()
    r = eng.on_moment(ani_id="a1", tur="ekran", guc=0.8)
    check(r.fired and body.gazes and body.gazes[0]["rect"] == body.rect and body.gazes[0]["point"] is None,
          f"a strong screen moment turns her eyes to the game window: {r}")
    check(events and events[0]["tur"] == "ekran" and "goz" in events[0]["tepki"] and events[0]["yon"] == "ekran",
          f"published as a reflex: {events}")
    check(records and records[0][0] == "ekran" and "ani bir değişiklik" in records[0][1], f"her body record: {records}")
    check(eng.moment_phrase("a1") == r.phrase and r.phrase, "the phrase is kept for her look of that moment")
    check(eng.moment_phrase("zzz") == "", "unknown moment -> no phrase")
    # a sound moment
    eng2, body2, *_ = make()
    r2 = eng2.on_moment(ani_id="s1", tur="ses", guc=0.7)
    check(r2.fired and body2.gazes, "a sound moment moves the eyes")
    check(eng2.habit("ses") > 0.0 and eng2.habit("ekran") == 0.0, "each kind habituates on its own")


def reflex_stays_involuntary():
    eng, body, clk, events, records = make(roll=0.0)
    # a very strong moment may flicker the face (the existing rare tier), never anything else
    eng.on_moment(ani_id="a1", tur="ekran", guc=1.0)
    check(all(f[0] == R.FACE_EMOTION for f in body.faces), "the only face it ever paints is the startle flicker")
    src = Path(R.__file__).read_text(encoding="utf-8")
    body_src = src.split("    def on_moment", 1)[1].split("    def moment_phrase", 1)[0].split('"""')[2]   # code after the docstring
    check("say" not in body_src and "speak" not in body_src and "uyandir" not in body_src and "play_gesture" not in body_src
          and "posture" not in body_src, "on_moment never speaks, wakes her loop, plays a gesture or touches posture")


def faint_and_garbage():
    eng, body, *_ = make()
    r = eng.on_moment(ani_id="a", tur="ekran", guc=0.02)
    check(not r.fired and not body.gazes and eng.habit("ekran") == 0.0, "below the perception floor: nothing, no habituation")
    check(eng.on_moment(ani_id="a", tur="ekran", guc="x") is None, "garbage strength is ignored")
    eng2, body2, *_ = make(R.Inner(absorbed=1.0), roll=0.9)
    r2 = eng2.on_moment(ani_id="b", tur="ekran", guc=0.4)
    check(not r2.fired and not body2.gazes, "an absorbed Lucy with the dice against her: no glance")
    eng3, body3, *_ = make(R.Inner(asleep=True))
    r3 = eng3.on_moment(ani_id="c", tur="ekran", guc=1.0)
    check(not r3.fired and not body3.gazes and eng3.moment_phrase("c") == "", "asleep: inert")
    eng4, body4, *_ = make(R.Inner(busy="konuşuyor"))
    r4 = eng4.on_moment(ani_id="d", tur="ses", guc=1.0)
    check(not r4.fired and not body4.gazes, "while she speaks the reflex yields (the moment still habituates her)")
    check(eng4.habit("ses") > 0.0, "... a perceived stimulus numbs her whether or not she moves")


def habituation_in_a_firefight():
    eng, body, clk, *_ = make()
    first = eng.on_moment(ani_id="1", tur="ekran", guc=0.6)
    for i in range(2, 8):
        eng.on_moment(ani_id=str(i), tur="ekran", guc=0.6)
    late = eng.on_moment(ani_id="9", tur="ekran", guc=0.6)
    check(first.drive > late.drive * 1.8, f"the eighth moment in a row moves her far less ({first.drive:.2f} -> {late.drive:.2f})")
    for i in range(20):
        eng.on_moment(ani_id=f"m{i}", tur="ekran", guc=0.6)
    check(len(eng._moment_phrase) <= 8, "the phrase memory is bounded")


def one_source_per_kind():
    eng, body, *_ = make()
    with patch.object(fast_sense, "covers", Covering(True).covers):
        check(eng.on_audio_spike(rms=0.3, threshold=0.01) is None and not body.gazes,
              "while the fast sense covers sound, the 1 Hz spike path stands down")
        check(eng.on_screen_changed(event={"diff_ratio": 0.9}) is None and not body.gazes,
              "while it covers the screen, the 1 Hz screen path stands down")
        check(eng.habit("ses") == 0.0 and eng.habit("ekran") == 0.0, "the stood-down paths do not habituate her either")
        check(eng.on_moment(ani_id="x", tur="ekran", guc=0.8).fired, "the moment path still works")
    with patch.object(fast_sense, "covers", Covering(False).covers):
        check(eng.on_audio_spike(rms=0.3, threshold=0.01).fired, "the sense is not running: the old sound path works")
        eng2, body2, *_ = make()
        check(eng2.on_screen_changed(event={"diff_ratio": 0.9}).fired, "... and the old screen path works")
    real = fast_sense.SENSE
    check(real.covers("ekran") is False, "the default sense (flag off, never started) covers nothing")


def bus_wiring():
    m = modules.get("reflex")
    check(bus.SAHNE_ANI in m.subscribes and bus.BEDEN_REFLEKS in m.publishes, "manifest lists the new subscription")
    from core.nervous_system import event_bus

    subs = event_bus._S.subs.get(bus.SAHNE_ANI, [])
    check(any(s.module == "reflex" for s in subs), "reflex is subscribed to the moment topic")
    eng, body, clk, events, records = make()
    prev = R.ENGINE
    R.set_engine(eng)
    try:
        bus.publish(bus.SAHNE_ANI, v=1, ani_id="bus1", tur="ekran", guc=0.9, fark=0.4, parlaklik=0.5, doygunluk=0.0,
                    el_hareketi=0.0, kat=0.0, ts=1.0, monitor="0,0,1,1")
    finally:
        R.set_engine(prev)
    check(body.gazes and eng.moment_phrase("bus1"), "a published moment reaches the reflex end to end (extra payload keys ignored)")


def main():
    for fn in (moment_moves_the_eyes, reflex_stays_involuntary, faint_and_garbage, habituation_in_a_firefight,
               one_source_per_kind, bus_wiring):
        fn()
    print(f"REFLEX MOMENT TESTS PASSED ({PASS} checks)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
