"""Instant spectator, step 3a: `initiative.moment(ani)` (a moment from the fast sense reaches her own urge roll).

A fast-sense moment feeds her `yorum` / `jest` urges like a notable moment, then rolls `yorum` at once with the existing
dice and the receptivity of watching (the same probability law as the tick, event-driven). A fired roll wakes her life
loop with the moment (`seyir_ani`); the look and her words are hers there. Seeded; no network; no real capture.
"""
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))
TMP = Path(tempfile.mkdtemp(prefix="initiative_moment_"))
import config.settings  # noqa: E402,F401  (.env loads with override=True: the env below is written AFTER it)

os.environ["JARVIS_RAPPORT_FILE"] = str(TMP / "rapport.json")
os.environ["JARVIS_LIFE_FILE"] = str(TMP / "life.json")
os.environ["JARVIS_WILL_FILE"] = str(TMP / "will.json")
os.environ["JARVIS_COMMITMENTS_FILE"] = str(TMP / "commitments.json")


def _yalitim():
    from core.mind import commitments, life, rapport, will
    from soul import mood

    with mood._WRITE_LOCK:
        mood._PENDING = None
    mood.MOOD_PATH = TMP / "mood.json"
    commitments.reset_for_tests(str(TMP / "commitments.json"))
    for ad, yol in (("life", life.STORE), ("will", will.STORE), ("rapport", rapport.STORE),
                    ("mood", mood.MOOD_PATH), ("commitments", commitments.STORE)):
        if TMP.resolve() not in Path(yol).resolve().parents:
            raise SystemExit(f"ABORT: {ad} store not under temp dir: {yol}")


_yalitim()

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def _ctx(activity: str, since_chat: float = 1e9):
    from core.mind.initiative import Context

    return Context(activity=activity, title="x", idle_sec=0, audio=0, fullscreen=False, since_chat=since_chat)


def _fresh(seed="moment", activity="oyun"):
    from core.mind import initiative as I, rapport, urges as U
    from soul import mood

    I.reset_for_tests()
    U.reset_for_tests()
    U.set_seed_for_tests(seed)
    rapport.reset_for_tests(str(TMP / f"rapport_{seed}.json"))
    mood.flush()
    mood.MOOD_PATH = TMP / f"mood_{seed}.json"
    mood.reset()
    I._S.last_ctx = _ctx(activity)
    return I, U


ANI = {"v": 1, "ani_id": "an1", "tur": "ekran", "guc": 0.8, "fark": 0.4, "parlaklik": 0.5, "doygunluk": 0.0,
       "el_hareketi": 0.0, "kat": 0.0, "ts": 1.0, "monitor": "0,0,1920,1080"}


class Wakes:
    """Stand-in for `self_loop.uyandir`: records every wake."""
    def __init__(self):
        self.calls = []

    def __call__(self, olay, ayrinti="", durtu="", now=None, ani=None):
        self.calls.append({"olay": olay, "ayrinti": ayrinti, "durtu": durtu, "ani": ani})


def _open(I, wakes, flag=True, yasam=True, narrating=False, sound_ok=True):
    from core import narration
    from core.mind import self_loop

    return (patch.object(I, "_seyirci_acik", lambda: flag), patch.object(I, "_yasam_acik", lambda: yasam),
            patch.object(self_loop, "uyandir", wakes), patch.object(narration, "narrating", lambda: narrating),
            patch.object(I, "_seyirci_log", lambda m: wakes.calls.append({"log": m})))


class _Ctxs:
    def __init__(self, patches):
        self.patches = patches

    def __enter__(self):
        for p in self.patches:
            p.start()

    def __exit__(self, *a):
        for p in self.patches:
            p.stop()


def flag_off_is_today():
    I, U = _fresh("off")
    w = Wakes()
    with _Ctxs(_open(I, w, flag=False)):
        check(I.moment(dict(ANI)) is False, "flag off: nothing happens")
        check(w.calls == [] and U.level("yorum") == 0.0 and U.level("jest") == 0.0, "flag off: no feed, no wake")
    # the real default is OFF and the subscription exists but does nothing
    check(I._seyirci_acik() is False, "seyirci.enabled defaults off")
    I, U = _fresh("off2")
    w = Wakes()
    from core import bus
    from core.mind import self_loop
    with patch.object(self_loop, "uyandir", w):
        bus.publish(bus.SAHNE_ANI, **ANI)
    check(w.calls == [] and U.level("yorum") == 0.0, "a published moment with the flag off changes nothing")


def feeds_and_rolls_once():
    I, U = _fresh("feeds")
    w = Wakes()
    rolls = []

    def fake_roll(ch, rec, now, event=False):
        rolls.append((ch, rec, now))
        return True, 0.5

    with _Ctxs(_open(I, w)), patch.object(I, "_roll", fake_roll):
        check(I.moment(dict(ANI)) is True, "a fired roll wakes her loop")
        check(U.level("yorum") > 0.0 and U.level("jest") > 0.0, "the moment fed her yorum and jest urges")
        check(len(rolls) == 1 and rolls[0][0] == "yorum", "ONE immediate roll of the yorum channel")
        check(abs(rolls[0][1] - I.receptivity("watch", I.last_context())) < 1e-9,
              "... with the receptivity of watching (the existing law)")
        wake = [c for c in w.calls if "olay" in c]
        check(len(wake) == 1 and wake[0]["olay"] == "seyir_ani" and wake[0]["durtu"] == "yorum"
              and wake[0]["ani"]["ani_id"] == "an1", f"the wake carries the moment: {wake}")
        logs = [c["log"] for c in w.calls if "log" in c]
        check(len(logs) == 1 and logs[0].startswith("uyandi ani=an1") and "alicilik=" in logs[0] and "durtu=yorum" in logs[0],
              f"logged: {logs}")
        # a declined roll: fed, not woken, logged
        w.calls.clear()
        rolls.clear()
    with _Ctxs(_open(I, w)), patch.object(I, "_roll", lambda ch, rec, now, event=False: (False, 0.1)):
        check(I.moment(dict(ANI, ani_id="an2")) is False, "a declined roll wakes nobody")
        logs = [c["log"] for c in w.calls if "log" in c]
        check(not [c for c in w.calls if "olay" in c] and logs and logs[0].startswith("uyanmadi ani=an2"),
              f"declined: logged, no wake: {w.calls}")
    check("ready" not in str(I._S.ready.get("yorum", "")) and "yorum" not in I._S.ready, "no stale ready memo left behind")


def strength_scales_the_feed():
    I, U = _fresh("scale")
    w = Wakes()
    with _Ctxs(_open(I, w)), patch.object(I, "_roll", lambda ch, rec, now, event=False: (False, 0.0)):
        I.moment(dict(ANI, guc=0.2))
        weak = U.level("yorum")
        U.reset_for_tests()
        U.set_seed_for_tests("scale")
        I.moment(dict(ANI, guc=0.9, ani_id="an9"))
        strong = U.level("yorum")
    check(strong > weak * 3, f"a stronger moment feeds her urge more ({weak:.3f} -> {strong:.3f})")
    with _Ctxs(_open(I, w)):
        check(I.moment(dict(ANI, guc=0.0)) is False and I.moment(dict(ANI, guc="x")) is False and I.moment("junk") is False,
              "no strength / garbage: nothing")


def receptivity_gates_the_roll():
    # his game, no request: a moment is rolled at his openness to her watching (persona `alicilik.seyir.oyun`, Eray
    # 2026-12-13 "yes, watch my matches"), while talk about something else in a game stays near-silent
    I, U = _fresh("gate", activity="oyun")
    w = Wakes()
    seen = []
    with _Ctxs(_open(I, w)), patch.object(I, "_roll", lambda ch, rec, now, event=False: (seen.append(rec) or (False, 0.0))):
        I.moment(dict(ANI))
    seyir = U.params()["alicilik"]["seyir"]["oyun"]
    check(seen and abs(seen[0] - seyir) < 0.02 and 0.05 < seen[0] < 0.4,
          f"in his game a moment is rolled at his openness to her watching ({seen}, persona {seyir:.3f})")
    check(I.receptivity("callout", I.last_context()) < 0.01, "other talk in his game stays near-silent")
    I, U = _fresh("gate0", activity="odaklı_iş")
    seen0 = []
    with _Ctxs(_open(I, w)), patch.object(I, "_roll", lambda ch, rec, now, event=False: (seen0.append(rec) or (False, 0.0))):
        I.moment(dict(ANI))
    check(seen0 and seen0[0] < 0.01, f"an activity with no `seyir` entry keeps its own tiny openness ({seen0})")
    # with his request ("comment while I play") the same moment is rolled at his openness
    from core.mind import rapport

    I, U = _fresh("gate2", activity="oyun")
    cur = {"tur": "oyun", "medya": ""}
    seen2 = []
    with patch.object(rapport, "situation", lambda: dict(cur)):
        rapport.accept("yorum", "artir", "oyun oynarken yorum yap", siddet=0.8, gecerlilik="bugun", current=cur)
        with _Ctxs(_open(I, w)), patch.object(I, "_roll", lambda ch, rec, now, event=False: (seen2.append(rec) or (False, 0.0))):
            I.moment(dict(ANI))
    check(seen2 and seen2[0] > 0.3, f"with his request the roll uses his open attention ({seen2})")
    # away / in a call: receptivity 0 -> no roll at all
    I, U = _fresh("gate3", activity="görüşme")
    seen3 = []
    with _Ctxs(_open(I, w)), patch.object(I, "_roll", lambda ch, rec, now, event=False: (seen3.append(rec) or (True, 0.0))):
        woke = I.moment(dict(ANI))
    check(not woke and seen3 == [], "no receptivity (a call): no roll, no wake")


def floor_blocks_the_wake():
    I, U = _fresh("floor")
    w = Wakes()
    U.floor_set("eray")
    patches = _open(I, w)
    from core.mind import rapport

    cur = {"tur": "oyun", "medya": ""}
    with patch.object(rapport, "situation", lambda: dict(cur)):
        rapport.accept("yorum", "artir", "oyun oynarken yorum yap", siddet=0.9, gecerlilik="bugun", current=cur)
        with _Ctxs(patches):
            hits = sum(1 for i in range(60) if I.moment(dict(ANI, ani_id=f"f{i}", guc=1.0)))
    check(hits == 0, f"while Eray speaks (the floor is his) no moment wakes her ({hits})")
    # control: floor free, same request, the real dice: she does wake on some of the same moments
    I, U = _fresh("floor2")
    w = Wakes()
    with patch.object(rapport, "situation", lambda: dict(cur)):
        rapport.accept("yorum", "artir", "oyun oynarken yorum yap", siddet=0.9, gecerlilik="bugun", current=cur)
        with _Ctxs(_open(I, w)):
            # each moment is a fresh one: her urge was spent by the look that followed the last (no pile-up)
            hits = sum(1 for i in range(60) if (U.discharge("yorum", "spoke") or True)
                       and I.moment(dict(ANI, ani_id=f"g{i}", guc=0.25)))
    check(0 < hits < 60, f"control: with the floor free she wakes on some, not all ({hits}/60)")


def moment_chance_is_its_own():
    """Gap 1 (SPECTATOR_E2E): the moment's roll was weighed by "time since the last yorum roll" (the 5 s tick resets
    it): ~1 in 8 for a strong moment. An event roll asks the sparse-call question itself (dt = the urge's own life)."""
    import math
    import random

    I, U = _fresh("chance", activity="izliyor")
    p = U.params()["kanallar"]["yorum"]
    rec, trials, t0 = 0.5, 600, 1000.0
    tau, k = float(p["tau_sn"]), float(p["k"])

    def rate(event: bool, gap: float, guc: float) -> float:
        U.set_seed_for_tests("chance-rate")
        hits = 0
        for i in range(trials):
            U.discharge("yorum", "spoke")                    # the same starting level every trial
            I._S.ready.pop("yorum", None)
            now = t0 + i * 1000.0
            I._S.rolled["yorum"] = now - gap                 # the tick rolled `gap` s ago
            U.feed("yorum", 1.2 * guc, now=now)
            hits += bool(I._roll("yorum", rec, now, event=event)[0])
        return hits / trials

    before = rate(False, 5.0, 1.0)
    after = rate(True, 5.0, 1.0)
    want_before = 1.0 - math.exp(-k * 1.2 * rec * 5.0)
    want_after = 1.0 - math.exp(-k * 1.2 * rec * tau)
    check(abs(before - want_before) < 0.06, f"tick-path law unchanged: {before:.3f} vs {want_before:.3f}")
    check(abs(after - want_after) < 0.06, f"the event roll is the urge's own life: {after:.3f} vs {want_after:.3f}")
    check(after > before * 3, f"a strong moment no longer wakes her ~1 in 10 ({before:.3f} -> {after:.3f})")
    weak = rate(True, 5.0, 0.15)
    check(weak < after * 0.6, f"strength still matters: a faint moment wakes her far less ({weak:.3f} vs {after:.3f})")
    check(rate(True, 0.2, 1.0) > want_after - 0.07 and rate(True, 5000.0, 1.0) > want_after - 0.07,
          "the roll does not depend on when the tick last rolled")
    print(f"  strong moment wake probability at receptivity {rec}: tick-weighted {before:.3f} -> event roll {after:.3f}")
    # the tick's own roll memo is untouched by an event roll (the tick path keeps its cadence)
    I._S.rolled["yorum"] = 4242.0
    U.feed("yorum", 1.0, now=9000.0)
    I._roll("yorum", rec, 9000.0, event=True)
    check(I._S.rolled["yorum"] == 4242.0, "an event roll leaves the tick's last-roll memo alone")
    I._S.ready.pop("yorum", None)
    # an already-fired (ready) urge stays the tick's: the moment does not roll a second die (tonight's double-roll fix)
    random.seed(1)
    I._S.ready["yorum"] = (9000.0, rec)
    w = Wakes()
    with _Ctxs(_open(I, w)):
        I.moment(dict(ANI, ani_id="rdy"))
    check("yorum" in I._S.ready, "a firing the tick already made is not consumed by the moment")


def narration_owns_the_line():
    I, U = _fresh("narr")
    w = Wakes()
    fed = []
    from core import narration
    with _Ctxs(_open(I, w, narrating=True)), patch.object(narration, "_feed", lambda g, r: fed.append((g, r))):
        check(I.moment(dict(ANI)) is False, "narration mode: the moment does not wake her loop")
    check(w.calls == [] and len(fed) == 1 and abs(fed[0][0] - 0.8) < 1e-9, f"... it feeds the narration urge instead: {fed}")
    check(U.level("yorum") == 0.0, "one speaker per moment: the yorum urge is not fed")


def yasam_off_is_silent():
    I, U = _fresh("yasam")
    w = Wakes()
    with _Ctxs(_open(I, w, yasam=False)):
        check(I.moment(dict(ANI)) is False and w.calls == [] and U.level("yorum") == 0.0,
              "yasam.v1 off (nothing on her own): the moment does nothing")


def bus_wiring():
    from core import bus
    from core.nervous_system import event_bus
    I, U = _fresh("bus")
    subs = event_bus._S.subs.get(bus.SAHNE_ANI, [])
    check(any(s.module == "initiative" for s in subs), "initiative is subscribed to the moment topic")
    got = []
    with patch.object(I, "moment", lambda p: got.append(p) or True):
        bus.publish(bus.SAHNE_ANI, **ANI)
    check(got and got[0]["ani_id"] == "an1", "a published moment reaches initiative.moment")
    src = (ROOT / "core" / "mind" / "initiative.py").read_text(encoding="utf-8")
    body = src.split("def moment(", 1)[1].split("\ndef ", 1)[0]
    check("time.sleep" not in body and "threading.Timer" not in body, "no clock, no timer in the moment path")
    check("kendi" not in body and "say_own" not in body and "voice_gate" not in body,
          "the moment never speaks itself: it only wakes her life loop")


def main():
    for fn in (flag_off_is_today, feeds_and_rolls_once, strength_scales_the_feed, receptivity_gates_the_roll,
               floor_blocks_the_wake, moment_chance_is_its_own, narration_owns_the_line, yasam_off_is_silent, bus_wiring):
        fn()
    print(f"INITIATIVE MOMENT TESTS PASSED ({PASS} checks)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
