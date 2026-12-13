"""Reflex layer (vision §8C.6, 0 tokens): perception/reflex.py.

A stimulus (sound onset / mouse rush / screen jolt) goes through her inner state and habituation into a small bodily
response (gaze slot, brief face flicker), is published as `beden.refleks` and enters her own body record. Fake body,
fake inner state and an injected clock: no real sleeps, no Lucy, no model (the gateway is patched to raise).
"""
import os
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_reflex_logs_"))

from body import gaze  # noqa: E402
from core import bus, config, modules  # noqa: E402
from core.mind import gesture  # noqa: E402
from perception import reflex as R  # noqa: E402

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
    """A fixed dice: random() returns `v` (0 = every probabilistic response fires, 0.99 = none unless certain)."""
    def __init__(self, v=0.0):
        self.v = v

    def random(self):
        return self.v


class FakeBody:
    def __init__(self):
        self.gazes, self.faces, self.off_keys = [], [], set()
        self.gaze_ok, self.face_ok = True, True
        self.rect = (0, 0, 1920, 1080)

    def off(self, key):
        return "kapalı" if key in self.off_keys else ""

    def gaze(self, rect, point, ttl):
        self.gazes.append({"rect": rect, "point": point, "ttl": ttl})
        return self.gaze_ok

    def face(self, emotion, hold_ms):
        self.faces.append((emotion, hold_ms))
        return self.face_ok

    def glance_rect(self):
        return self.rect


def make(inner=None, roll=0.0, flag=True):
    """(engine, body, clock, events, records) wired to fakes."""
    body, clk, events, records = FakeBody(), Clock(), [], []
    state = {"inner": inner or R.Inner(), "flag": flag}
    eng = R.Reflex(body=body, sense=lambda: state["inner"], clock=clk, rng=Roll(roll),
                   enabled=lambda: state["flag"], record=lambda k, p: records.append((k, p)),
                   publish=lambda **p: events.append(p))
    eng.state = state
    return eng, body, clk, events, records


def bang(eng, rms=0.3, base=0.01):
    return eng.on_audio_spike(rms=rms, threshold=base)


def responsiveness_shape():
    calm, absorbed = R.Inner(), R.Inner(absorbed=1.0)
    check(R.responsiveness(calm) > R.responsiveness(absorbed) * 3, "an absorbed Lucy is far less open than an idle one")
    check(R.responsiveness(R.Inner(energy=0.2)) < R.responsiveness(R.Inner(energy=0.9)), "tired energy dulls it")
    check(R.responsiveness(R.Inner(anger=0.8)) > R.responsiveness(calm), "keyed up (anger / flustered) sharpens it")
    check(R.responsiveness(R.Inner(hurt=0.9)) < R.responsiveness(calm), "a hurt, withdrawn Lucy keeps still")
    check(R.responsiveness(R.Inner(dozing=True)) < R.responsiveness(calm), "drowsy dulls it")
    check(R.responsiveness(R.Inner(fatigue=1.0)) < R.responsiveness(calm), "body fatigue dulls it")


def sound_arc():
    eng, body, clk, events, records = make()
    r = bang(eng)
    check(r.fired and r.drive > R.FACE_FROM, f"a loud bang onto a calm idle Lucy fires strongly: {r}")
    check(len(body.gazes) == 1 and body.gazes[0]["rect"] == body.rect and body.gazes[0]["point"] is None,
          "a direction-less sound glances at the active window / screen (rect), through the gaze authority")
    check(R.GAZE_TTL_BASE <= body.gazes[0]["ttl"] <= R.GAZE_TTL_BASE + R.GAZE_TTL_GAIN, "the glance has its own short ttl")
    check(body.faces and body.faces[0][0] == R.FACE_EMOTION and body.faces[0][1] <= R.FACE_HOLD_BASE + R.FACE_HOLD_GAIN,
          "a strong bang adds a brief face flicker")
    check(events and events[0]["tur"] == "ses" and events[0]["tepki"] == ["goz", "yuz"] and events[0]["v"] == 1
          and events[0]["yon"] == "ekran", f"published: {events}")
    check(records and records[0][0] == "ses" and "ani bir ses duyunca" in records[0][1] and "irkildin" in records[0][1],
          f"her body record gets a Turkish past-tense phrase: {records}")
    # a small blip is not a stimulus at all; a mid bang is eyes only
    eng2, body2, *_ = make()
    r2 = eng2.on_audio_spike(rms=0.004, threshold=0.003)
    check(not r2.fired and not body2.gazes and eng2.habit("ses") == 0.0, "a faint blip does not move her nor numb her")
    eng3, body3, *_ = make()
    r3 = eng3.on_audio_spike(rms=0.08, threshold=0.02)
    check(r3.fired and body3.gazes and not body3.faces, f"a mid bang moves the eyes only (drive {r3.drive:.2f})")
    check(eng3.on_audio_spike(rms="x", threshold=None) is None, "garbage payload is ignored")


def modulation_by_inner_state():
    mid = {"rms": 0.08, "base": 0.02}
    calm, body_c, *_ = make(R.Inner(), roll=0.3)
    absorbed, body_a, *_ = make(R.Inner(absorbed=1.0), roll=0.3)
    rc, ra = bang(calm, **mid), bang(absorbed, **mid)
    check(rc.fired and not ra.fired, f"same bang, same dice: calm idle Lucy glances, an absorbed one does not ({rc.drive:.2f} vs {ra.drive:.2f})")
    check(ra.drive < rc.drive / 3 and not body_a.gazes, "absorbed drive is a fraction of the idle drive")
    lucky, body_l, *_ = make(R.Inner(absorbed=1.0), roll=0.0)
    rl = bang(lucky, **mid)
    check(rl.fired and body_l.gazes and not body_l.faces, "absorbed + a lucky roll: at most a flick of the eyes, never the face")
    strong_abs, body_s, *_ = make(R.Inner(absorbed=1.0), roll=0.0)
    bang(strong_abs)
    check(not body_s.faces, "even a huge bang does not startle the face of an absorbed Lucy")
    asleep, body_z, _c, ev_z, rec_z = make(R.Inner(asleep=True))
    rz = bang(asleep)
    check(not rz.fired and not body_z.gazes and not body_z.faces and not ev_z and not rec_z, "asleep: inert")
    held, body_h, *_ = make(R.Inner(held=True))
    check(not bang(held).fired and not body_h.gazes, "held / falling: the physical flow owns the body, inert")
    doze, body_d, *_ = make(R.Inner(dozing=True), roll=0.3)
    calm2, body_c2, *_ = make(R.Inner(), roll=0.3)
    check(bang(doze, **mid).drive < bang(calm2, **mid).drive, "drowsy = smaller drive")
    angry, body_g, *_ = make(R.Inner(face_held=True), roll=0.0)
    rg = bang(angry)
    check(rg.fired and body_g.gazes and not body_g.faces, "an angry / sulking face is not repainted by a flinch; eyes still move")


def habituation_inner_variable():
    eng, body, clk, events, records = make(roll=0.0)
    drives = []
    for _ in range(4):
        drives.append(bang(eng).drive)
        clk.t += 5.0
    check(all(a > b for a, b in zip(drives, drives[1:])), f"repeated bangs numb her step by step: {[round(d, 2) for d in drives]}")
    h = eng.habit("ses")
    check(0.5 < h < 1.0, f"habituation is an inner variable (now {h:.2f})")
    tau = R.HABIT["ses"][1]
    clk.t += tau
    check(abs(eng.habit("ses") - h * 0.3678794) < 0.01, "it decays exponentially with its own time constant")
    clk.t += 20 * tau
    check(eng.habit("ses") < 0.001, "and is gone after a long calm")
    d_rest = bang(eng).drive
    check(abs(d_rest - drives[0]) < 0.02, f"a rested Lucy reacts to the same bang as the first time ({d_rest:.2f} vs {drives[0]:.2f})")
    # per kind: sound habituation does not numb the cursor
    check(eng.habit("imlec") == 0.0, "habituation is per kind of stimulus")
    # no cooldown: bangs 1 s apart still each get a (shrinking) probabilistic chance, none is refused by a gap
    eng2, *_ = make(roll=0.0)
    seen = [bang(eng2).drive for _ in range(3)]
    check(all(d > 0 for d in seen) and seen[0] > seen[1] > seen[2], "no time gap: the drive just falls, nothing is blocked")
    # a numbed Lucy still perceives (habituation grows) while she yields to speech
    eng3, b3, c3, *_ = make(R.Inner(busy="konuşuyor"))
    for _ in range(3):
        bang(eng3)
    check(eng3.habit("ses") > 0.5 and not b3.gazes, "while speaking she yields but the sound still numbs her")


def yields_and_switches():
    for busy in ("konuşuyor", "hareket", "okşanıyor"):
        eng, body, _c, events, records = make(R.Inner(busy=busy))
        r = bang(eng)
        check(not r.fired and "boyun eğdi" in r.why and not body.gazes and not body.faces and not events and not records,
              f"yields to a deliberate act ({busy})")
    eng, body, *_ = make(R.Inner(busy="konuşuyor"))
    bang(eng)
    eng.state["inner"] = R.Inner()
    check(bang(eng).fired, "as soon as the deliberate act is over the reflex works again")
    eng, body, *_ = make()
    body.off_keys = {R.OFF_ALL}
    check(not bang(eng).fired and not body.gazes and eng.habit("ses") == 0.0, "body_off `refleks`: nothing moves")
    eng, body, *_ = make()
    body.off_keys = {R.OFF_FACE}
    r = bang(eng)
    check(r.fired and body.gazes and not body.faces and r.tepki == ("goz",), "body_off `refleks_yuz`: eyes only")
    eng, body, *_ = make()
    body.off_keys = {R.OFF_EYES}
    r = bang(eng)
    check(r.fired and not body.gazes and body.faces and r.tepki == ("yuz",), "body_off `refleks_goz`: face only")
    eng, body, _c, events, records = make(flag=False)
    r = bang(eng)
    check(not r.fired and not body.gazes and not body.faces and not events and not records and eng.habit("ses") == 0.0,
          "flag off: completely inert")
    eng.state["flag"] = True
    check(bang(eng).fired, "flag back on: works")
    # honesty: a body that took nothing leaves no record and no event
    eng, body, _c, events, records = make()
    body.gaze_ok = body.face_ok = False
    r = bang(eng)
    check(not r.fired and not events and not records and r.why == "beden almadı", "no body channel took it: not claimed")


def cursor_rush():
    def sweep(eng, clk, dists, dt, **kw):
        out = []
        for d in dists:
            clk.t += dt
            out.append(eng.on_user_gaze(inside=True, nx=d, ny=0.0, x=500.0, y=400.0, **kw))
        return [o for o in out if o is not None]

    eng, body, clk, events, records = make(roll=0.0)
    out = sweep(eng, clk, [6.0, 5.0, 4.0, 3.0, 2.0, 1.2, 0.8, 0.6], 0.04)       # ~ 25 half-widths/s toward her
    check(len(out) == 1 and out[0].fired, f"one stimulus per rush: {len(out)}")
    check(body.gazes[0]["point"] == (500.0, 400.0) and body.gazes[0]["rect"] is None, "she looks at the cursor point")
    check(events[0]["tur"] == "imlec" and events[0]["yon"] == "imlec" and "fare" in records[0][1], "event + record for the rush")
    out2 = sweep(eng, clk, [0.5, 0.4, 0.3], 0.04)
    check(not out2, "the same flick does not fire again")
    eng2, body2, clk2, *_ = make(roll=0.0)
    check(not sweep(eng2, clk2, [6.0, 5.5, 5.0, 4.5, 4.0, 3.5, 3.0, 2.5, 2.0], 0.1), "a slow approach is not a rush")
    eng3, body3, clk3, *_ = make(roll=0.0)
    check(not sweep(eng3, clk3, [0.6, 1.2, 2.0, 3.0, 4.0, 5.0, 6.0], 0.04), "moving away is not a rush")
    eng4, body4, clk4, *_ = make(roll=0.0)
    check(not sweep(eng4, clk4, [14.0, 12.0, 10.0, 8.0, 7.0], 0.04), "a fast move that ends far from her is not at her")
    # a second rush after she is far again is a new stimulus, numbed by the first
    clk.t += 0.5
    sweep(eng, clk, [7.0, 7.0, 7.0, 7.0, 7.0, 7.0, 7.0, 7.0], 0.05)
    out3 = sweep(eng, clk, [6.0, 5.0, 4.0, 3.0, 2.0, 1.2, 0.8], 0.04)
    check(len(out3) == 1 and out3[0].drive < out[0].drive, "a repeat rush is a new stimulus, numbed by the first")
    eng5, *_ = make()
    check(eng5.on_user_gaze(inside=True, nx="bad", ny=None) is None, "garbage cursor payload is ignored")
    # no point given (a shell that cannot tell logical px): the glance falls back to the active window
    eng6, body6, clk6, *_ = make(roll=0.0)
    for d in [6.0, 5.0, 4.0, 3.0, 2.0, 1.2, 0.8]:
        clk6.t += 0.04
        eng6.on_user_gaze(inside=True, nx=d, ny=0.0)
    check(body6.gazes and body6.gazes[0]["rect"] == body6.rect, "without a point it looks at the active window / screen")


def screen_jolt():
    eng, body, clk, events, records = make(roll=0.0)
    for _ in range(8):                              # ordinary churn: a scrolling page, 1 Hz, diff 0.15
        clk.t += 1.0
        eng.on_screen_changed(event={"diff_ratio": 0.15})
    check(eng.seen["fired"] == 0 and not body.gazes, "ordinary screen churn is not a jolt")
    check(eng.habit("ekran") < 0.2, "and it does not numb her to a real jolt")
    clk.t += 1.0
    r = eng.on_screen_changed(event={"diff_ratio": 0.8})
    check(r.fired and body.gazes and events[-1]["tur"] == "ekran" and "ekranda ani bir değişiklik" in records[-1][1],
          f"a sudden big change on a quiet screen: {r}")
    mm, bm, cm, *_ = make(R.Inner(media=True), roll=0.0)
    nm, bn, cn, *_ = make(R.Inner(media=False), roll=0.0)
    rm = mm.on_screen_changed(event={"diff_ratio": 0.5})
    rn = nm.on_screen_changed(event={"diff_ratio": 0.5})
    check(rm.drive < rn.drive / 3, f"while a video plays its own cuts hardly count ({rm.drive:.2f} vs {rn.drive:.2f})")
    check(eng.on_screen_changed(event=None) is not None, "no event payload is a zero-strength stimulus, no crash")
    check(eng.on_screen_changed(event={"diff_ratio": "x"}) is None, "garbage diff is ignored")


def never_asks_a_model():
    import core.llm_gateway as gw

    def boom(*a, **k):
        raise AssertionError("the reflex layer touched the model")

    with patch.object(gw, "create", boom), patch.object(gw, "make_client", boom), patch.object(gw, "budget_gate", boom):
        eng, body, clk, events, records = make(roll=0.0)
        bang(eng)
        for d in [6.0, 5.0, 4.0, 3.0, 2.0, 1.2]:
            clk.t += 0.04
            eng.on_user_gaze(nx=d, ny=0.0, x=1.0, y=2.0)
        eng.on_screen_changed(event={"diff_ratio": 0.9})
        check(eng.seen["fired"] >= 2, "reflexes fired with the model gateway booby-trapped")
    src = (ROOT / "perception" / "reflex.py").read_text(encoding="utf-8")
    imports = [ln for ln in src.splitlines() if ln.lstrip().startswith(("import ", "from "))]
    check(imports and not [ln for ln in imports if "llm" in ln or "brain" in ln or "understanding" in ln],
          "the module does not import the model layer")
    for word in ("sleep(", "Timer(0"):
        check(word not in src.replace("threading.Timer(hold_ms", ""), f"no wall-clock gate ({word})")


def record_and_awareness():
    gesture.reset_for_tests()
    eng, body, clk, events, _ = make(roll=0.0)
    eng.record = R._record                       # the real body record
    t0 = time.time()
    bang(eng)
    line = gesture.recent_body_line(t0 + 1)
    check("ani bir ses duyunca" in line and "az önce" in line and line.startswith("- Bedenin"), f"she knows: {line!r}")
    check(gesture.recent_body_line(t0 + 5000) == "", "and the memory fades like any gesture's")
    check(gesture.recent_motion(t0 + 1) < 1.0, "a flinch is a small motion in her motor memory")
    gesture.reset_for_tests()
    check(gesture.recent_body_line(t0 + 1) == "", "reset clears reflex phrases too")
    gesture.note_reflex("", "x")
    gesture.note_reflex("ses", "  ")
    check(gesture.recent_body_line(time.time()) == "", "an empty reflex entry records nothing")


def bus_wiring_and_boot():
    check(bus.BEDEN_REFLEKS in bus.TOPICS, "the event is a typed topic")
    check("perception.reflex" in modules.BUILTIN, "the boot module loader imports the engine")
    modules.load_builtin()
    check("reflex" in {m["name"] for m in modules.all_modules()}, "manifest registered")
    subs = bus.stats()["subscribers"]
    for topic in (bus.AUDIO_SPIKE, bus.SCREEN_CHANGED, bus.USER_GAZE):
        check(any(s.startswith("reflex(") for s in subs.get(topic, [])), f"subscribed to {topic}")
    eng, body, clk, events, records = make(roll=0.0)
    old = R.ENGINE
    got = []
    h = lambda **p: got.append(p)       # noqa: E731
    bus.subscribe(bus.BEDEN_REFLEKS, h, module="reflex_test")
    try:
        R.set_engine(eng)
        eng.publish = R._publish          # the real bus publish
        bus.publish(bus.AUDIO_SPIKE, rms=0.3, threshold=0.01)
        check(body.gazes and got and got[0]["tur"] == "ses", f"AUDIO_SPIKE on the bus -> body + beden.refleks event: {got}")
        clk.t += 600
        bus.publish(bus.SCREEN_CHANGED, event={"diff_ratio": 0.9, "active_window": "x"})
        check(got[-1]["tur"] == "ekran", "SCREEN_CHANGED on the bus")
        clk.t += 600
        for d in [6.0, 5.0, 4.0, 3.0, 2.0, 1.2]:
            clk.t += 0.04
            bus.publish(bus.USER_GAZE, inside=True, nx=d, ny=0.0, x=10, y=20)
        check(got[-1]["tur"] == "imlec", "USER_GAZE on the bus")
        eng.state["flag"] = False
        n = len(got)
        bus.publish(bus.AUDIO_SPIKE, rms=0.3, threshold=0.01)
        check(len(got) == n, "flag off through the bus: nothing")
    finally:
        bus.unsubscribe(bus.BEDEN_REFLEKS, h)
        R.set_engine(old)


def real_authorities():
    gaze._reset_for_tests()
    b = R.Body()
    check(b.gaze((0, 0, 100, 100), None, 1.0) is True and gaze.active()["why"] == "refleks", "real gaze slot `refleks`")
    gaze.set_gaze_target("izle", rect_phys=(0, 0, 50, 50))
    check(gaze.active()["why"] == "refleks", "the reflex outranks her own look while it lasts (gaze PRIORITY table)")
    gaze.clear_gaze_target("izle")
    check(gaze.active()["why"] == "refleks", "...and the reflex glance is still its own slot until it ends")
    gaze._slots["refleks"]["exp"] = time.monotonic() - 1
    check(gaze.active() is None, "the glance ends by itself (ttl); the cursor-follow / deliberate gaze comes back")
    check(b.gaze(None, None, 1.0) is False, "no direction: no gaze")
    gaze._reset_for_tests()
    with patch("core.emotion_sync.push") as push, patch("jarvis_bridge.set_emotion") as se:
        check(b.face("surprised", 10) is True and se.call_args[0][0] == "surprised", "face goes through the bridge")
        time.sleep(0.4)
        check(push.called, "and her mood face is pushed back afterwards")
    # inner state read from the real authorities
    from core import listening, posture
    from core.mind import actions, body_urge, motion
    from soul import mood
    with patch.object(posture, "snapshot", return_value={"base": "sleeping", "overlay": "idle"}):
        check(R.read_inner().asleep, "posture sleeping -> asleep")
    with patch.object(posture, "snapshot", return_value={"base": "falling", "overlay": "idle"}):
        check(R.read_inner().held, "posture falling -> held")
    with patch.object(posture, "snapshot", return_value={"base": "standing", "overlay": "speaking"}):
        check(R.read_inner().busy == "konuşuyor", "overlay speaking -> busy")
    with patch.object(actions, "snapshot", return_value={"pending": ["wave"]}):
        check(R.read_inner().busy == "hareket", "a clip still pending in the ledger -> busy")
    with patch.object(mood, "emotion_axes", return_value={"energy": 0.2, "anger": 0.7, "hurt": 0.1, "flustered": 0.3,
                                                          "label": "angry", "sulking": False}):
        i = R.read_inner()
        check(i.energy == 0.2 and i.anger == 0.7 and i.face_held, "mood axes + held face")
    with patch.object(body_urge, "heavy_work", return_value="Lucy bir iş yapıyor"), patch.object(motion, "level", return_value=0.4):
        i = R.read_inner()
        check(i.absorbed == 1.0 and abs(i.fatigue - 0.4) < 1e-9, "absorption (heavy_work) + body fatigue")
    with patch.object(listening, "state", return_value={"uyuyor": True}):
        check(R.read_inner().dozing, "the voice loop's sleep -> dozing")
    with patch.object(posture, "snapshot", side_effect=RuntimeError("x")):
        i = R.read_inner()
        check(isinstance(i, R.Inner), "an unreadable authority leaves its default")


def flag_and_dev():
    check(config.get("beden.refleks") is True and config.SETTINGS["beden.refleks"].prefs, "setting exists, default ON")
    with patch.dict(os.environ, {"JARVIS_BEDEN_REFLEKS": "0"}):
        check(R._flag_on() is False, "env switches the real flag off")
    check(R._flag_on() is True, "default on")
    old = R.ENGINE
    eng, body, *_ = make(roll=0.0)
    R.set_engine(eng)
    try:
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("JARVIS_DEV_API", None)
            check(R.dev_inject("ses")["ok"] is False and not body.gazes, "dev injection needs the dev API")
        with patch.dict(os.environ, {"JARVIS_DEV_API": "1"}):
            res = R.dev_inject("ses", 0.9)
            check(res["ok"] and res["detail"]["fired"] and body.gazes, f"dev injection runs the real arc: {res}")
            check(R.dev_inject("kokusu")["ok"] is False and R.dev_inject("ses", "x")["ok"] is False, "bad dev input refused")
    finally:
        R.set_engine(old)


def main():
    responsiveness_shape()
    sound_arc()
    modulation_by_inner_state()
    habituation_inner_variable()
    yields_and_switches()
    cursor_rush()
    screen_jolt()
    never_asks_a_model()
    record_and_awareness()
    bus_wiring_and_boot()
    real_authorities()
    flag_and_dev()
    print(f"REFLEKS TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
