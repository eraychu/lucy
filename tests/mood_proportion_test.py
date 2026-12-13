"""Mood step is proportionate and recoverable (live review 2026-12-08, slug `mood`).

Eray's ordinary remarks were tagged `hakaret 0.2-0.4` and the anger axis went 0.25 -> 1.00 in two minutes and stayed
there while he apologised (`[angry]` on every sentence). Pure-function checks (fake clock, no model):
- the step scales with the severity Understanding reports across its whole range (a 0.2 is a fraction of a 0.9),
  while a harsh insult keeps about the old maximum reaction;
- repeated hits approach the ceiling with diminishing steps (no pin at 1.00 after three remarks);
- a sincere apology takes away about what a remark of the same strength added and loosens the grievance floor;
- a message carrying both a complaint and an apology applies them in order (complaint, then apology), each at its own
  strength: the complaint leaves its injury and grievance, the apology is a repair (no netting);
- criticism of what she did costs a little patience / mood / embarrassment, never anger, hurt or a grievance.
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
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))

PASS = 0
T0 = 1_900_000_000.0
CLOCK = [T0]
H = "hakaret"


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def _fresh():
    from soul import mood

    mood.flush()
    mood.MOOD_PATH = Path(tempfile.mkdtemp(prefix="moodprop_")) / "mood.json"
    mood.reset()
    CLOCK[0] = T0
    mood.on_user_message("merhaba", signals=[])   # sets last_ts so the decay runs from here
    return mood


def _say(mood, *sigs, at=None):
    if at is not None:
        CLOCK[0] = T0 + at
    mood.on_user_message("mesaj", signals=[{"tur": k, "siddet": s} for k, s in sigs])
    ax = mood.emotion_axes()
    return ax["anger"], ax["hurt"]


def _anger_after_one(sid):
    mood = _fresh()
    return _say(mood, (H, sid))


def proportional_step():
    with patch("time.time", lambda: CLOCK[0]):
        a = {s: _anger_after_one(s) for s in (0.2, 0.4, 0.6, 0.85)}
        check(a[0.2][0] < a[0.4][0] < a[0.6][0] < a[0.85][0], f"anger grows with the reported severity: {a}")
        check(a[0.2][1] < a[0.4][1] < a[0.6][1] < a[0.85][1], f"hurt grows with the reported severity: {a}")
        check(a[0.2][0] < 0.5 * a[0.85][0] and a[0.2][1] < 0.5 * a[0.85][1],
              f"a 0.2 is a fraction of a harsh insult, not 70% of it: {a}")
        check(0.38 <= a[0.85][0] <= 0.50, f"a harsh insult keeps about the old maximum anger (0.45): {a[0.85]}")
        mood = _fresh()
        _say(mood, (H, 0.9))
        d = mood._load()
        check(d["patience"] <= 0.68 - 0.18 and d["valence"] <= 0.15 - 0.25, f"patience/valence still drop hard: {d}")
        mood = _fresh()
        _say(mood, (H, 0.2))
        d = mood._load()
        check(d["patience"] > 0.68 - 0.08 and d["valence"] > 0.15 - 0.12, f"...but only a little for a 0.2: {d}")
        # word path (no severity, only a hit count): still a clear reaction, about the old size
        mood = _fresh()
        mood.on_user_message("sen aptalsın")
        check(0.30 <= mood.emotion_axes()["anger"] <= 0.5, f"word path: {mood.emotion_axes()}")


def saturation_not_pinned():
    with patch("time.time", lambda: CLOCK[0]):
        mood = _fresh()
        seq = [_say(mood, (H, 0.85), at=30 * i)[0] for i in range(3)]
        check(seq[0] < seq[1] < seq[2] < 0.9, f"three harsh insults in a minute do not pin the axis: {seq}")
        check(seq[1] - seq[0] < seq[0] and seq[2] - seq[1] < seq[1] - seq[0], f"diminishing steps: {seq}")
        mood = _fresh()
        seq4 = [_say(mood, (H, 0.3), at=40 * i)[0] for i in range(4)]
        check(seq4[-1] < 0.55, f"four mild complaints in two minutes stay below the [angry] threshold: {seq4}")
        # silence: anger comes down by itself (22 min half life) and does not stay above 0.55 for long
        above = 0
        for k in range(1, 61):
            CLOCK[0] = T0 + 60 + 60 * k
            mood.tick_turn()
            above += 1 if mood.emotion_axes()["anger"] >= 0.55 else 0
        check(above == 0, f"mild remarks leave no long anger: {above} min")
        mood = _fresh()
        for i in range(3):
            _say(mood, (H, 0.85), at=30 * i)
        above = 0
        for k in range(1, 61):
            CLOCK[0] = T0 + 60 + 60 * k
            mood.tick_turn()
            above += 1 if mood.emotion_axes()["anger"] >= 0.55 else 0
        check(0 < above <= 20, f"three harsh insults: angry for a while, then it eases: {above} min")


def sincere_apology_recovers():
    with patch("time.time", lambda: CLOCK[0]):
        mood = _fresh()
        a0, h0 = _say(mood, (H, 0.85))
        d = mood._load()
        floor_before = mood._mood_floor(d, CLOCK[0])
        a1, h1 = _say(mood, ("ozur", 0.8), at=120)
        a_expect = a0 * 0.5 ** (2 / 22.0)   # what the 2 minutes alone would have done
        check(a_expect - a1 >= 0.8 * 0.85 * 0.5 * 0.8, f"the apology takes away about what the remark added: {a0} -> {a1}")
        check(a1 < 0.12, f"anger is nearly gone after a sincere apology: {a1}")
        check(h1 < h0 - 0.2, f"hurt comes down a lot: {h0} -> {h1}")
        floor_after = mood._mood_floor(mood._load(), CLOCK[0])
        check(floor_after[0] < floor_before[0] - 0.2 and floor_after[1] < floor_before[1] - 0.05,
              f"the grievance floor loosens: {floor_before} -> {floor_after}")
        # a half-hearted 'pardon' does less
        mood = _fresh()
        _say(mood, (H, 0.85))
        a2, _h2 = _say(mood, ("ozur", 0.2), at=120)
        check(a2 > a1 + 0.1, f"a weak apology softens less: {a2} vs {a1}")


def mixed_message_is_in_order():
    from soul import mood as M

    # signals_to_hits no longer nets: both are reported, each at its own strength
    h = M.signals_to_hits([{"tur": "ozur", "siddet": 0.8}, {"tur": H, "siddet": 0.7}])
    check(h["insult"] >= 1 and h["insult_sid"] == 0.7 and h["apology"] == 1 and h["apology_q"] == 0.8, h)
    h = M.signals_to_hits([{"tur": H, "siddet": 0.6}])
    check(h["insult_sid"] == 0.6 and h["insult"] == 1 + round(1.2) and h["apology"] == 0, h)
    with patch("time.time", lambda: CLOCK[0]):
        # "özür dilerim ama sen tam bir salaksın" (apology 0.8, insult 0.7): the insult leaves a real injury and a
        # grievance (the old netting left nothing), the apology is recorded as a repair of it
        mood = _fresh()
        a, h_ = _say(mood, ("ozur", 0.8), (H, 0.7))
        d = mood._load()
        check(len(d["grievances"]) == 1 and d["grievances"][0]["severity"] >= 0.65, f"a grievance opens: {d['grievances']}")
        check(float(d["grievances"][0].get("repaired") or 0.0) > 0.0, "the apology is recorded as a repair of it")
        g = d["grievances"][0]
        check(g["repaired"] < 0.5 * g["severity"], f"one apology repairs only part of it: {g}")
        check(mood._kus_raw(d)[0] >= 0.5, f"she is hurt enough to sulk: {mood._kus_raw(d)}")
        check(h_ > 0.05 and a > 0.0, f"the floor keeps the axes up while the apology eases the step: hurt {h_}, anger {a}")
        kinds = [x["kind"] for x in d.get("appraisals", [])]
        check(kinds.index("insult") < kinds.index("apology"), f"the insult is applied first, then the apology: {kinds}")
        # the same insult alone leaves at least as much: the apology only eases, it never makes things worse
        mood2 = _fresh()
        a2, h2 = _say(mood2, (H, 0.7))
        check(a <= a2 + 1e-6 and h_ <= h2 + 1e-6, f"the apology only eases: alone {a2, h2} with apology {a, h_}")
        # a weak apology after the insult eases less than a sincere one
        mood3 = _fresh()
        a3, h3 = _say(mood3, ("ozur", 0.2), (H, 0.7))
        check(h3 > h_ and a3 > a, f"a weak apology eases less: {a3, h3} vs {a, h_}")
        # at a calm start a mixed message is no longer free: a 0.3 complaint with a 0.4 apology still opens a grievance
        mood4 = _fresh()
        _say(mood4, ("ozur", 0.4), (H, 0.3))
        check(len(mood4._load()["grievances"]) == 1, "the complaint is not erased by the apology")


def criticism_is_small_and_not_an_injury():
    with patch("time.time", lambda: CLOCK[0]):
        mood = _fresh()
        d0 = mood._load()
        p0, v0, f0 = d0["patience"], d0["valence"], mood.emotion_axes()["flustered"]
        a, h = _say(mood, ("elestiri", 0.9))
        d = mood._load()
        ax = mood.emotion_axes()
        check(d["patience"] < p0 and d["valence"] < v0 and ax["flustered"] > f0,
              f"criticism costs a little patience / mood and touches embarrassment: {d['patience'], d['valence'], ax}")
        check(a <= 0.01 and h <= 0.01 and not d["grievances"], f"no anger, no hurt, no grievance: {a, h, d['grievances']}")
        mood2 = _fresh()
        _say(mood2, (H, 0.3))
        d2 = mood2._load()
        check((p0 - d["patience"]) < (0.68 - d2["patience"]) + 0.02 and (v0 - d["valence"]) < (0.15 - d2["valence"]) + 0.05,
              f"a 0.9 criticism stays below a 0.3 insult: {d['patience'], d['valence']} vs {d2['patience'], d2['valence']}")
        kinds = [x["kind"] for x in d.get("appraisals", [])]
        check("criticism" in kinds, f"the cause is recorded so she can tell why: {kinds}")
        # scales with severity
        mood3 = _fresh()
        _say(mood3, ("elestiri", 0.2))
        check(mood3._load()["patience"] > d["patience"], "a 0.2 criticism costs less than a 0.9")


def floor_is_proportional():
    from soul import mood as M

    now = T0
    light = {"grievances": [{"kind": "insult", "severity": 0.31, "repaired": 0.0, "at": now, "last": now}]}
    harsh = {"grievances": [{"kind": "insult", "severity": 0.83, "repaired": 0.0, "at": now, "last": now}]}
    hl, al = M._mood_floor(light, now)
    hh, ah = M._mood_floor(harsh, now)
    check(hl < 0.4 and hh > 0.75 and al < 0.2 and ah > 0.38, f"light {hl, al} harsh {hh, ah}")
    harsh["grievances"][0]["repaired"] = 0.33   # one sincere apology's ledger repair (0.5 * 0.8 * sev)
    hr, ar = M._mood_floor(harsh, now)
    check(hr < 0.25 and ar < 0.15, f"the apology loosens the floor: {hr, ar}")
    check(M._mood_floor({"grievances": []}, now) == (0.0, 0.0), "no grievance, no floor")


def grievance_weight_is_proportional():
    from soul.affect import appraisal, grievances as G

    check(appraisal.insult_severity(None) == 0.55, "word path keeps the fixed weight")
    w = [appraisal.insult_severity(s) for s in (0.2, 0.5, 0.85)]
    check(w[0] < 0.25 and w[0] < w[1] < w[2] and 0.8 <= w[2] <= 0.9, f"weight follows the reported severity: {w}")
    # repeated mild complaints deepen a little ...
    d: dict = {}
    for i in range(4):
        G.open_(d, "insult", "x", 0.3, now=T0 + 40 * i)
    mild = d["grievances"][0]["severity"]
    check(mild < 0.5, f"four mild remarks do not build a ~0.75 grievance: {mild}")
    # ... repeated harsh contempt still deepens by about the old +0.12 per repeat, up to the ceiling
    d = {}
    seq = []
    for i in range(3):
        G.open_(d, "insult", "x", 0.85, now=T0 + 30 * i)
        seq.append(d["grievances"][0]["severity"])
    check(seq[0] < seq[1] < seq[2] <= 1.0 and 0.08 <= seq[1] - seq[0] <= 0.15, f"harsh contempt deepens: {seq}")
    # the mood-side hurt after the four mild remarks stays moderate (was 0.79 -> 1.00 with the flat deepening)
    with patch("time.time", lambda: CLOCK[0]):
        mood = _fresh()
        h = [_say(mood, (H, s), at=40 * i)[1] for i, s in enumerate((0.3, 0.3, 0.3, 0.4))]
        check(h[-1] < 0.65 and max(g["severity"] for g in mood._load()["grievances"]) < 0.5, f"hurt after four mild: {h}")


def main():
    for fn in (proportional_step, saturation_not_pinned, sincere_apology_recovers, mixed_message_is_in_order,
               criticism_is_small_and_not_an_injury, floor_is_proportional, grievance_weight_is_proportional):
        fn()
    print(f"MOOD ORANTI TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
