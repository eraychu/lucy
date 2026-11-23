"""C5 G1: gestures from understanding and the `jest` urge (core/mind/gesture, initiative.allows_gesture).

Fake clock, seeded rng. No word lists (ADR-043), no gap/quota/counter (ADR-044).
"""
import contextlib
import os
import random
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))

from core.mind import body_urge, gesture as G, initiative as I, motion, urges as U  # noqa: E402
from core.understanding.schema import Anlam, DurumDegisikligi, HizliEylem  # noqa: E402

PASS = 0
T0 = 1_000_000.0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def _ctx(activity="diğer"):
    return I.Context(activity=activity)


@contextlib.contextmanager
def ortam(seed="g1", emotion="happy", playful=0.0, away=False, activity="diğer", vigour=0.0, hurt=0.0):
    """Isolated urge/initiative/gesture state; mood, presence and rapport faked."""
    from core import presence

    U.set_seed_for_tests(seed)
    with U._LOCK:
        U._S.update(U._blank())
        U._S["seed"] = seed
    I.reset_for_tests()
    G.reset_for_tests(seed)
    motion.reset()
    st = SimpleNamespace(emotion=emotion, playful=playful, away=away, hurt=hurt)
    with I._LOCK:
        I._S.last_ctx = _ctx(activity)
    with patch.object(G, "_mood_emotion", lambda: st.emotion), patch.object(G, "_playful", lambda: st.playful), \
            patch.object(presence, "is_away", lambda: st.away), \
            patch.object(I, "speech_boost", lambda *a, **k: 0.0), \
            patch.object(I, "restraint_level", lambda *a, **k: 0.0), \
            patch.object(body_urge, "vigour", lambda: vigour), \
            patch.object(body_urge, "withdrawal", lambda: st.hurt):
        yield st
    U.set_seed_for_tests(None)


def _anlam(hizli=(), durum=(), kime="lucy"):
    return Anlam(kime=kime, anlam="x", guven=0.9, hizli_eylem=tuple(HizliEylem(ad="beden", nesne=n) for n in hizli),
                 durum_degisikligi=tuple(DurumDegisikligi(tur=t) for t in durum))


def requested_from():
    check(G.requested_from(_anlam(hizli=("dance",))) == frozenset({"dance"}), "hizli beden -> requested")
    check(G.requested_from(_anlam(durum=("otur",))) == frozenset({"sit"}), "durum otur -> sit")
    check(G.requested_from(_anlam(durum=("uzan", "sessizlik"))) == frozenset({"lie_down"}), "uzan -> lie_down only")
    check(G.requested_from(_anlam(hizli=("dance",), kime="baska")) == frozenset(), "not to Lucy -> nothing")
    check(G.requested_from(None) == frozenset(), "no understanding -> nothing")


def istenen_dogrudan():
    with ortam("istenen", emotion="sad"):
        g, why = G.choose("flip_back", "sad", "Tamam", requested=frozenset({"flip_back"}), now=T0)
        check(g == "flip_back" and why == G.WHY_REQUESTED, f"requested dramatic plays regardless of mood: {g} {why}")
        g, why = G.choose("flip_back", "sad", "Tamam", requested=frozenset({"flip_back"}), now=T0 + 1)
        check(g == "flip_back", "requested twice in a row still plays (Eray asked)")
        check(U.level("jest", now=T0 + 1) == 0.0, "the request does not feed or roll the urge")


def hizli_yol_yinelenmez():
    with ortam("hizli"):
        G.note_fast_body("dance")
        g, why = G.choose("dance", "happy", "", requested=frozenset({"dance"}), now=T0)
        check(g is None and "hızlı" in why, f"fast path did it -> the reply's [anim] does not repeat: {g} {why}")
        g, why = G.choose("dance", "happy", "", requested=frozenset({"dance"}), now=T0 + 1)
        check(g == "dance", "the mark is consumed once")
        G.note_fast_body("jump")
        G.fast_done()
        g, _ = G.choose("jump", "happy", "", requested=frozenset({"jump"}), now=T0 + 2)
        check(g == "jump", "a new turn (fast_done) forgets old fast marks")


def kelime_yolu_yok():
    import inspect

    check("user_text" not in inspect.signature(G.choose).parameters, "choose has no user_text")
    with ortam("kelime"):
        # "zıpla" in the sentence text means nothing: without understanding the urge decides.
        outs = set()
        for i in range(20):
            U.feed("jest", 50.0, "test", now=T0 + i * 30)
            outs.add(G.choose("jump", "neutral", "zıpla zıpla dans et", now=T0 + i * 30, rng=random.Random(i))[0])
        check("jump" not in outs, f"words in the text do not make it a request (not playful -> no jump): {outs}")
        src = (ROOT / "core" / "mind" / "gesture.py").read_text(encoding="utf-8")
        check("re.compile" not in src and "re.search" not in src, "gesture.py has no regex")


def _rate(seed, vigour, playful=0.0, secs=600, step=2.0, activity="diğer", hurt=0.0):
    """Spontaneous gestures in `secs` of ticks (initiative gesture step) at a fixed emotional vigour."""
    played = []
    with ortam(seed, playful=playful, vigour=vigour, activity=activity, hurt=hurt):
        I.register(jest=lambda g: played.append(g) or True)
        t = T0
        I._S.jest_fed_at = t
        while t < T0 + secs:
            t += step
            I._feed_jest(t)
            with patch.object(G, "_mood_emotion", lambda: "happy"):
                if I._gesture_step(_ctx(activity), t):
                    pass
        I._S.callbacks.pop("jest", None)
    return played


def aralik_yok():
    excited = _rate("aralik", vigour=1.0)
    calm = _rate("aralik", vigour=0.05)
    check(len(excited) > 3 * max(1, len(calm)), f"excited gestures far more often than calm: {len(excited)} vs {len(calm)}")
    # No fixed gap: an excited Lucy sometimes gestures twice within a few seconds.
    with ortam("ikili", vigour=1.0):
        U.feed("jest", 30.0, "test", now=T0)
        fired = [I.allows_gesture(_ctx(), T0 + i * 2.0)[0] for i in range(1, 6)]
        check(sum(fired) >= 2, f"two gestures within 10 s are possible (no MIN_GAP): {fired}")


def bosalinca_seyrek():
    with ortam("bosal"):
        U.feed("jest", 3.0, "test", now=T0)
        I.note_gestured("gestured", now=T0)
        check(U.level("jest", now=T0) == 0.0, "a gesture spends the urge")
        U.feed("jest", 3.0, "test", now=T0)
        I.note_gestured("skipped", now=T0)
        check(0.0 < U.level("jest", now=T0) < 3.0, "skipped spends part of it")
        before = U.level("jest", now=T0)
        I.note_gestured("blocked", now=T0)
        check(U.level("jest", now=T0) == before, "blocked does not spend")
    calm = _rate("seyrek", vigour=0.0)
    check(calm == [], f"calm and no suggestions -> long still stretch: {calm}")


def dramatik_duygudan():
    def run(playful, seed):
        out, effort = [], []
        with ortam(seed, playful=playful), patch.object(motion, "note_effort",
                                                        lambda kind, amount=1.0, now=None: effort.append(kind)):
            for i in range(60):
                U.feed("jest", 50.0, "test", now=T0 + i * 30)
                g, _ = G.choose("flip_forward", "happy", "", now=T0 + i * 30, rng=random.Random(i))
                if g:
                    out.append(g)
        return out, effort
    lively, eff = run(1.0, "dram-hi")
    flat, _ = run(0.0, "dram-lo")
    # Playful: the flip fits whenever it is not a back-to-back repeat (then a light gesture of the family).
    check(lively.count("flip_forward") >= len(lively) // 2, f"playful -> the flip fits: {lively}")
    check(all(a != b for a, b in zip(lively, lively[1:])), "no gesture back to back, dramatic included")
    check("flip_forward" not in flat and flat, f"not playful -> a light gesture instead: {flat}")
    check(eff.count("jump") == lively.count("flip_forward"), "each played flip costs effort (motion)")
    with ortam("yorgun", playful=1.0):
        motion.note_effort("fall", 6.0)
        tired = []
        for i in range(30):
            U.feed("jest", 50.0, "test", now=T0 + i * 30)
            g, _ = G.choose("dance", "happy", "", now=T0 + i * 30, rng=random.Random(i))
            tired.append(g)
        check(tired.count("dance") < 10, f"tired -> dramatic rarely fits: {tired.count('dance')}/30")


def beden_onerisi_durus_degil():
    with ortam("beden"):
        for i in range(10):
            U.feed("jest", 50.0, "test", now=T0 + i * 30)
            g, why = G.choose("sit", "happy", "", now=T0 + i * 30)
            check(g is None or g in G.LIGHT, f"unrequested posture suggestion -> light gesture or none: {g} {why}")


def yoklukta_jest_yok():
    with ortam("yok", away=True, vigour=1.0) as st:
        check(I.body_receptivity("jest", _ctx()) == 0.0, "away -> receptivity 0")
        U.feed("jest", 50.0, "test", now=T0)
        check(not any(I.allows_gesture(_ctx(), T0 + i)[0] for i in range(1, 30)), "away -> never fires")
        check(G.react("sulk_start") is None, "away -> no affect gesture")
        st.away = False
        check(G.react("sulk_start") == "look_away", "present -> affect gesture")


def kirgin_durgun():
    """A hurt (sulking) Lucy draws into herself: her own gestures thin out by the hurt share (no fixed rule); hurt
    does not count as vigour (it does not animate the body)."""
    from soul import mood

    with ortam("kirgin", hurt=0.9):
        open_rec = I.body_receptivity("jest", _ctx("boşta"))
    with ortam("kirgin", hurt=0.0):
        free_rec = I.body_receptivity("jest", _ctx("boşta"))
    check(free_rec > 0.0 and abs(open_rec - 0.1 * free_rec) < 1e-9,
          f"hurt 0.9 -> gesture receptivity x 0.1: {open_rec:.3f} vs {free_rec:.3f}")
    with patch.object(mood, "emotion_axes", lambda: {"hurt": 1.0, "anger": 0.3, "playful": 0.0, "flustered": 0.0}):
        check(abs(body_urge.vigour() - 0.3) < 1e-9 and body_urge.withdrawal() == 1.0,
              f"hurt is withdrawal, not vigour: {body_urge.vigour()} {body_urge.withdrawal()}")
    sulky = _rate("kirgin-oran", vigour=1.0, hurt=0.9)
    free = _rate("kirgin-oran", vigour=1.0, hurt=0.0)
    check(len(free) > 3 * max(1, len(sulky)), f"a sulking Lucy gestures far less: {len(sulky)} vs {len(free)}")


def gorusme_yok():
    with ortam("gorusme", activity="görüşme"):
        check(I.body_receptivity("jest", _ctx("görüşme")) == 0.0, "call -> receptivity 0")
        check(G.react("refusal") is None, "call -> no affect gesture")
        check(I.body_receptivity("jest", _ctx("oyun")) < I.body_receptivity("jest", _ctx("lucy_ile")),
              "manners: fewer gestures while Eray games than while chatting")
        U.floor_set("eray", now=T0)
        speaking = I.body_receptivity("jest", _ctx("lucy_ile"))
        U.floor_set("bos", now=T0)
        check(0.0 < speaking < I.body_receptivity("jest", _ctx("lucy_ile")), "listening share: thinner, not zero")
        motion.note_effort("fall", 3.0)
        check(I.body_receptivity("jest", _ctx("lucy_ile")) < 1.0 * U.params()["jest"]["gorgu"]["lucy_ile"],
              "fatigue lowers receptivity")


def cesitlilik():
    with ortam("cesit"):
        seen = []
        for i in range(40):
            seen.append(G.spontaneous(rng=random.Random(i)))
            G.note_played(seen[-1])
        check(len(set(seen)) >= 3, f"happy: varied within the family: {set(seen)}")
        check(all(a != b for a, b in zip(seen, seen[1:])), "never the same gesture back to back")


def react_aralik_kalkti():
    with ortam("react"):
        a = G.react("refusal", now=T0)
        b = G.react("rival", now=T0 + 1)
        check(a == "angry_gesture" and b == "look_away", f"two events 1 s apart -> two gestures: {a} {b}")
        check(G.react("bilinmeyen") is None, "no table entry -> none")


def dispatch_action_yok():
    from core import lucy_presence

    check(not hasattr(lucy_presence, "dispatch_action") and not hasattr(lucy_presence, "_ACTIONS"),
          "lucy_presence regex action table deleted")


def kaynak_denetimi():
    bad = ("MIN_GAP_SEC", "DRAMATIC_GAP_SEC", "REQUEST_WORDS", "APOLOGY_RE", "idle_fidget", "dispatch_action",
           "choose_legacy")
    for rel in ("core/mind/gesture.py", "core/mind/initiative.py", "core/mind/body_urge.py", "core/turn/speech.py",
                "core/lucy_presence.py", "core/understanding/turn.py", "mind/dialog_loop.py", "core/brain.py"):
        src = (ROOT / rel).read_text(encoding="utf-8")
        for b in bad:
            check(b not in src, f"{rel}: no {b}")
    dl = (ROOT / "mind" / "dialog_loop.py").read_text(encoding="utf-8")
    check("fidget=" not in dl and "_fidget" not in dl, "dialog_loop: fidget registration removed")
    ini = (ROOT / "core" / "mind" / "initiative.py").read_text(encoding="utf-8")
    check('allows_motion("fidget"' not in ini and '_call("fidget"' not in ini, "initiative: fidget path removed")
    check(body_urge.KINDS == ("hareket", "jest"), "body_urge.KINDS += jest")


def wrap_requested():
    """`_wrap_directives` gets the requested set from a callable read per sentence (Understanding lands late)."""
    import threading

    import jarvis_bridge
    from core.turn import speech

    box = {"ev": threading.Event(), "anlam": None}
    sent = []
    with ortam("wrap"), patch.object(jarvis_bridge, "send_action",
                                     lambda g, params=None, source="auto": sent.append((g, source))), \
            patch.object(jarvis_bridge, "set_emotion", lambda *a, **k: None):
        heard = []
        w = speech._wrap_directives(heard.append, requested=speech.requested_body(box))
        box["anlam"] = _anlam(hizli=("dance",))
        box["ev"].set()
        w("Tamam, bak! [anim: dans]")
        check(("dance", "user") in sent, f"requested via anlam -> source user: {sent}")
        check(heard and "[anim" not in heard[0], f"clean sentence forwarded: {heard}")


def main():
    requested_from()
    istenen_dogrudan()
    hizli_yol_yinelenmez()
    kelime_yolu_yok()
    aralik_yok()
    bosalinca_seyrek()
    dramatik_duygudan()
    beden_onerisi_durus_degil()
    yoklukta_jest_yok()
    kirgin_durgun()
    gorusme_yok()
    cesitlilik()
    react_aralik_kalkti()
    dispatch_action_yok()
    kaynak_denetimi()
    wrap_requested()
    print(f"GESTURE URGE TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
