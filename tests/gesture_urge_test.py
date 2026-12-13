"""C5 G1: gestures from understanding and the `jest` urge (core/mind/gesture, initiative.allows_gesture).

Fake clock, seeded rng. No word lists (ADR-043), no gap/quota/counter (ADR-044).
"""
import contextlib
import os
import random
import sys
import time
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
from tests.fixtures import gesture_catalog_fixture as GCF  # noqa: E402

GCF.install()   # the body-knowledge catalogue (what each clip shows) is the source of what suits a feeling

PASS = 0
T0 = 1_000_000.0
ROLLBACK = {"JARVIS_BEDEN_ANLAMA_OYNATIR": "1"}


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
    check(G.requested_from(_anlam(durum=("kalk",))) == frozenset({"stand", "sit_to_stand"}), "kalk -> either stand tag of her reply")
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
    """How often the `jest` urge fires in `secs` of ticks at a fixed emotional vigour (one mind: a firing wakes her
    life loop; which gesture, if any, is her decision). A firing counts as acted on (the urge is spent)."""
    played = []
    with ortam(seed, playful=playful, vigour=vigour, activity=activity, hurt=hurt):
        t = T0
        I._S.jest_fed_at = t
        while t < T0 + secs:
            t += step
            I._feed_jest(t)
            if I.allows_gesture(_ctx(activity), t)[0]:
                played.append(t)
                I.note_gestured("gestured", now=t)
    return played


def aralik_yok():
    excited = _rate("aralik", vigour=1.0)
    calm = _rate("aralik", vigour=0.05)
    check(len(excited) > 2 * max(1, len(calm)), f"excited gestures far more often than calm: {len(excited)} vs {len(calm)}")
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
    # Playful: the flip plays when her habituation allows; whatever plays is the flip and nothing else (no substitute).
    check(lively and set(lively) == {"flip_forward"}, f"playful -> the flip, only the flip: {lively}")
    check(not flat, f"not playful -> nothing plays (no light gesture instead): {flat}")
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
    """Travel / window moves are still not a reply-tag move (no light gesture instead); a posture tag is her hand now
    (`durus_etiketi_kendi_elin`); the rollback switch brings the old "posture is the body's, Eray did not ask" back."""
    with ortam("beden"):
        for i in range(10):
            U.feed("jest", 50.0, "test", now=T0 + i * 30)
            g, why = G.choose("walk", "happy", "", now=T0 + i * 30)
            check(g is None, f"travel suggestion -> nothing (no light gesture instead): {g} {why}")
            with patch.dict(os.environ, {"JARVIS_BEDEN_ANLAMA_OYNATIR": "1"}):
                g, why = G.choose("sit", "happy", "", now=T0 + i * 30)
            check(g is None, f"rollback: unrequested posture suggestion -> nothing: {g} {why}")


def bow_bir_jest():
    """`bow` is a one-shot greeting move that returns to the same posture: a reply tag `[anim: bow]` goes through the
    ordinary gesture path (urge dice, a dramatic move needs her energy), never refused as "a body move". Checked against
    the SHIPPED catalogue (the fixture's bow is not what the body knows)."""
    from core import posture

    G._cat.install_for_tests(None)
    try:
        check(G._cat.known("bow") and not G._is_body("bow"), "real catalogue: bow is known and not a body move")
        check(posture.posture_for_action("bow") is None and G.own_posture("bow") is None,
              "bow names no posture: her base posture stays as it is")
        played, reasons = 0, []
        with ortam("bow"):
            for i in range(40):
                U.feed("jest", 50.0, "test", now=T0 + i * 30)
                g, why = G.choose("bow", "shy", "", now=T0 + i * 30, rng=random.Random(i))
                if g:
                    played += 1
                    check(g == "bow", f"only the bow plays, no substitute: {g}")
                else:
                    reasons.append(why)
        check(played >= 1, f"bow plays through the gesture path when the urge and energy allow: {played}/40")
        check(not any("cevap etiketiyle oynamaz" in r for r in reasons), f"never refused as a posture/travel move: {set(reasons)}")
        with ortam("bow2", away=True, vigour=1.0):    # the body's hard no (away) still applies as for any gesture
            g, why = G.choose("bow", "shy", "", now=T0)
            check(g is None and "cevap etiketiyle oynamaz" not in why, f"away: declined for the body's reason: {why}")
        with ortam("bow3"):    # Eray asks for it: plays with no filter
            g, why = G.choose("bow", "shy", "", requested=frozenset({"bow"}), now=T0)
            check(g == "bow" and why == G.WHY_REQUESTED, f"requested bow plays: {g} {why}")
    finally:
        GCF.install()


def yoklukta_jest_yok():
    with ortam("yok", away=True, vigour=1.0) as st:
        check(I.body_receptivity("jest", _ctx()) == 0.0, "away -> receptivity 0")
        U.feed("jest", 50.0, "test", now=T0)
        check(not any(I.allows_gesture(_ctx(), T0 + i)[0] for i in range(1, 30)), "away -> never fires")
        check(G.react("sulk_start") is None, "away -> no affect gesture")
        st.away = False
        g = G.react("sulk_start")
        check(g and G._cat.fit(g, "sad") >= G._cat.FIT_MIN, f"present -> affect gesture that suits sulking: {g}")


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
            seen.append(G._pick_light("happy", exclude=seen[-1] if seen else "", rng=random.Random(i), now=T0 + i))
            G.note_played(seen[-1], T0 + i)
        check(len(set(seen)) >= 3, f"happy: varied within the family: {set(seen)}")
        check(all(a != b for a, b in zip(seen, seen[1:])), "never the same gesture back to back")


def beden_hafizasi():
    """Motor memory: a just-performed clip has little pull, and a body that has gestured a lot gestures less (no gap,
    counter or quota: a continuous trace that fades)."""
    with ortam("hafiza", emotion="shy"):
        check(G.recent_motion(T0) == 0.0 and G.appetite(T0) == 1.0, "rested body: full appetite")
        G.note_played("bashful", T0)
        check(0.0 < G.appetite(T0) < 1.0, "a gesture just performed lowers the appetite")
        check(G.appetite(T0 + 1200) > 0.99, "the trace fades with time: rested again")
        # Weighted by pull: the clip performed a moment ago is picked far less than the unused ones of the family.
        G.note_played("bashful", T0 + 1200)
        picks = {"bashful": 0, "look_away": 0, "relieved_sigh": 0}
        for i in range(300):
            picks[G._pick_light("shy", exclude="look_away", rng=random.Random(i), now=T0 + 1201)] += 1
        check(picks["look_away"] == 0 and picks["relieved_sigh"] > 2 * picks["bashful"],
              f"just-performed clip has little pull: {picks}")
    with ortam("hafiza2", emotion="shy"):
        G.performed("bashful", T0)
        check(G.recent_body_line(T0 + 1) != "" or G.appetite(T0 + 1) < 1.0,
              "her own decided gesture enters the body's memory (`performed`)")


def react_aralik_kalkti():
    with ortam("react"):
        a = G.react("refusal", now=T0)
        b = G.react("rival", now=T0 + 1)
        check(a and b and G._cat.fit(a, "angry") >= G._cat.FIT_MIN and G._cat.fit(b, "sad") >= G._cat.FIT_MIN,
              f"two events 1 s apart -> two gestures that suit the feelings: {a} {b}")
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


def _own_catalog():
    """The default fixture plus one of HER OWN kept moves whose fit does not name the feeling she has now (live 2026-12-12:
    `own_selam_bas`, happy reply, the clip fits shy)."""
    cat = dict(GCF.CATALOG)
    cat["own_selam_bas"] = {"does": "elini alnına götürüp askerce selam verir.", "short": "askerce selam verir",
                            "you_did": "askerce selam verdin", "quiet_desk": True, "kind": "jest", "intensity": "düşük",
                            "feelings": [], "fit": {"shy": 0.7}, "own": True}
    return cat


def _facts(gid):
    from core.mind import action_ledger

    return [f for f in action_ledger.recent_failures(60) if f["id"] == gid]


def adiyla_ya_da_hic():
    """ONE rule for stock and own moves (2026-12-12 re-plan): the body plays EXACTLY the move she named, or NOTHING; never
    another clip. Every no leaves a true reason in the action ledger (her next turn's "yaptım DEME" line)."""
    from core.mind import action_ledger

    GCF.install(_own_catalog())
    try:
        for gid, emo in (("bashful", "happy"), ("own_selam_bas", "happy"), ("nod", "sad"), ("wave", "angry")):
            action_ledger.reset()
            with ortam("rule-" + gid, emotion=emo, vigour=1.0):
                got, nones = [], 0
                for i in range(80):
                    U.feed("jest", 5.0, "test", now=T0 + i * 40)
                    action_ledger.reset()   # the ledger keeps only the newest 20: judge one choice at a time
                    n_before = 0
                    g, why = G.choose(gid, emo, "", now=T0 + i * 40, rng=random.Random(i))
                    got.append(g)
                    if g is None:
                        nones += 1
                        check(len(_facts(gid)) == n_before + 1 and _facts(gid)[-1]["reason"],
                              f"{gid}: not played -> one ledger fact with a reason: {why}")
                        check(gid in why and "oynamadı" in why or "jest yok" in why, f"{gid}: why names the move: {why}")
                    else:
                        check(len(_facts(gid)) == n_before, f"{gid}: played -> no refusal fact")
                check(set(got) <= {gid, None}, f"{gid}: exactly the named move or nothing, never another clip: {set(got)}")
                check(gid in got and nones > 0, f"{gid}: the urge decides - both outcomes occur: {nones}/80 none")
                check(gid in [x for x, _t in G._state["log"]], f"{gid}: a played move enters the body's memory")
        # Eray asked for it: plays as it always did, own move included.
        action_ledger.reset()
        with ortam("rule-req", emotion="sad", vigour=0.0):
            for gid in ("own_selam_bas", "bashful", "dance"):
                g, why = G.choose(gid, "sad", "", requested=frozenset({gid}), now=T0 + 7, rng=random.Random(1))
                check(g == gid and why == G.WHY_REQUESTED, f"requested {gid} plays: {g} {why}")
            check(not action_ledger.recent_failures(60), "a requested move leaves no refusal")
    finally:
        GCF.install()


def ret_nedenleri_gercek():
    """Each refusal branch writes its own TRUE reason to the ledger (and never substitutes)."""
    from core.mind import action_ledger

    GCF.install(_own_catalog())
    try:
        # unknown clip (stock or own): a fact, not a swap
        for gid in ("mystery_clip", "own_yok_boyle_bir"):
            action_ledger.reset()
            with ortam("unk", vigour=1.0):
                U.feed("jest", 50.0, "test", now=T0)
                g, why = G.choose(gid, "happy", "", now=T0, rng=random.Random(1))
                check(g is None and "bilinmeyen" in why and _facts(gid) and "bilinmeyen" in _facts(gid)[0]["reason"],
                      f"{gid}: unknown move -> nothing + fact: {g} {why}")
        # travel move from a reply tag: nothing + fact, not a light gesture (a sit / lie tag is her posture hand now; the
        # rollback switch keeps the old refusal for it)
        for gid, rollback in (("walk", False), ("sit", True), ("lie_down", True)):
            action_ledger.reset()
            with ortam("durus", vigour=1.0), patch.dict(os.environ, {"JARVIS_BEDEN_ANLAMA_OYNATIR": "1"} if rollback else {}):
                U.feed("jest", 50.0, "test", now=T0)
                g, why = G.choose(gid, "happy", "", now=T0, rng=random.Random(1))
                check(g is None and _facts(gid) and "duruş" in _facts(gid)[0]["reason"] or
                      (not rollback and g is None and _facts(gid) and "başka yoldan" in _facts(gid)[0]["reason"]),
                      f"{gid}: travel / rollback posture move -> {g} {why}")
        # the body's own hard no: Eray away
        action_ledger.reset()
        with ortam("away", away=True, vigour=1.0):
            U.feed("jest", 50.0, "test", now=T0)
            g, why = G.choose("nod", "happy", "", now=T0, rng=random.Random(1))
            check(g is None and _facts("nod") and "beden şu an hareket etmiyor" in _facts("nod")[0]["reason"],
                  f"away -> body reason: {why}")
        action_ledger.reset()
        with ortam("call", activity="görüşme", vigour=1.0):
            U.feed("jest", 50.0, "test", now=T0)
            g, _ = G.choose("own_selam_bas", "happy", "", now=T0, rng=random.Random(3))
            check(g is None and _facts("own_selam_bas"), "in a call: nothing + fact")
        # the urge did not fire: "içinden gelmedi" (the reply tag itself feeds the urge a little; the roll decides)
        with ortam("calm", vigour=0.0):
            silent = 0
            for i in range(60):
                action_ledger.reset()
                g, why = G.choose("nod", "happy", "", now=T0 + i * 200, rng=random.Random(i))
                check(g in (None, "nod"), f"calm: the named move or nothing: {g}")
                if g is None:
                    if "jest yok" in why:   # the urge roll said no (the other no here is habituation, tested below)
                        silent += 1
                        check(_facts("nod") and _facts("nod")[0]["reason"] == "içinden gelmedi", f"urge silent: {why}")
            check(silent > 0, "a calm body often does not follow the tag")
        # a dramatic move her energy cannot carry: nothing + fact (no light gesture instead)
        action_ledger.reset()
        with ortam("flat", playful=0.0, vigour=1.0):
            for i in range(10):
                U.feed("jest", 50.0, "test", now=T0 + i * 30)
                g, why = G.choose("flip_forward", "happy", "", now=T0 + i * 30, rng=random.Random(i))
                check(g is None, f"not playful: no flip and no substitute: {g}")
            check(any("enerjin yok" in f["reason"] for f in _facts("flip_forward")), "dramatic refusal says why")
        # habituation: she has just done it -> a lower chance, a fact, never another clip
        action_ledger.reset()
        with ortam("habit", vigour=1.0):
            skipped = []
            for i in range(40):
                G.note_played("nod", T0 + i)
                U.feed("jest", 50.0, "test", now=T0 + i)
                g, why = G.choose("nod", "happy", "", now=T0 + i, rng=random.Random(i))
                check(g in (None, "nod"), f"habituation never swaps: {g}")
                if g is None:
                    skipped.append(why)
            check(skipped and any("az önce" in f["reason"] for f in _facts("nod")), "habituation is available as a fact")
    finally:
        GCF.install()


def durus_zaten_orada():
    """Live 2026-12-12 (s3/s4): `soul/self_control` sat her as `self`, then the reply's own `[anim: sit]` (requested) was sent
    as Eray's source and re-marked the seat his; an unrequested `stand_to_sit` was written to the ledger as "not done" and she
    then said her sitting had not happened. A posture tag naming the posture she is ALREADY in is a plain no-op: nothing
    played, nothing re-marked, no refusal fact. A requested posture she is not in yet is entered as her own (`self`)."""
    import threading

    import jarvis_bridge
    from core import posture
    from core.mind import action_ledger
    from core.turn import speech

    with ortam("durus"):
        posture.reset_machine()
        action_ledger.reset()
        posture.request("sitting", "self", "Eray: otur")   # what self_control does
        for gid, req in (("sit", frozenset({"sit"})), ("stand_to_sit", frozenset()), ("sit", frozenset())):
            g, why = G.choose(gid, "relaxed", "", requested=req, now=T0)
            check(g is None and "zaten oturuyorsun" in why, f"{gid} req={sorted(req)}: already seated -> no-op ({g} {why})")
        check(not [f for f in action_ledger.recent_failures(60) if f["id"] in ("sit", "stand_to_sit")],
              "no 'yaptım DEME' fact for a posture she is in")
        check(posture.get_machine().entered_source == "self", "the seat was not re-marked as Eray's")
        check(not G.recent_body_line(T0), "no second animation remembered as done")
        # a requested posture she is NOT in yet: entered as her own (self), the source of a hold's world, not a seat of his
        posture.reset_machine()
        box = {"ev": threading.Event(), "anlam": None}
        sent = []
        with patch.object(jarvis_bridge, "send_action", lambda g, params=None, source="auto": sent.append((g, source))), \
                patch.object(jarvis_bridge, "set_emotion", lambda *a, **k: None):
            w = speech._wrap_directives(lambda s: None, requested=speech.requested_body(box))
            box["anlam"] = _anlam(durum=("otur",))
            box["ev"].set()
            w("Tamam. [anim: sit]")
        check(sent == [("sit", "self")], f"requested posture tag goes as her own (self): {sent}")
        posture.reset_machine()


def durus_etiketi_kendi_elin():
    """2026-12-12 (wave 2): a posture tag (sit / stand / lie) in HER reply is her own decision about her own state: it goes to
    the ONE posture authority as source "self", no urge dice, for any reason she has; the body's hard refusals stay and come
    back as facts; already there = a no-op; travel and the mood's sulk are not this hand."""
    import jarvis_bridge
    from core import posture
    from core.mind import action_ledger
    from core.turn import speech

    G.reset_for_tests()
    check(G.own_posture("sit") == "sitting" and G.own_posture("lie_down") == "lying_side"
          and G.own_posture("sit_to_stand") == "standing" and G.own_posture("stand_to_sit") == "sitting",
          "the hand names the posture a tag asks for")
    check(G.own_posture("walk") is None and G.own_posture("sulk") is None and G.own_posture("wave") is None,
          "travel, the mood's sulking and gestures are not this hand")
    with patch.dict(os.environ, {"JARVIS_BEDEN_ANLAMA_OYNATIR": "1"}):
        check(G.own_posture("sit") is None, "rollback: not her hand")
    # no dice: whatever the urge / receptivity / seed, the tag is returned; the jest gate is never asked
    with ortam("el", vigour=0.0, away=True), patch.object(I, "allows_gesture", side_effect=AssertionError("dice rolled")):
        for i in range(40):
            posture.reset_machine()
            action_ledger.reset()
            gid = ("sit", "lie_down", "stand_to_sit")[i % 3]
            g, why = G.choose(gid, "sad", "", now=T0 + i, rng=random.Random(i))
            check(g == gid and why == G.WHY_OWN_POSTURE, f"{gid}: her tag is her decision, no dice (away, urge 0): {g} {why}")
            check(not action_ledger.recent_failures(60), "no refusal fact for it")
    # through the chat wrapper: source "self", the body's true outcome is noted, clean sentence forwarded
    sent = []
    with ortam("el2"), patch.object(jarvis_bridge, "set_emotion", lambda *a, **k: None), \
            patch.object(jarvis_bridge, "send_action", lambda g, params=None, source="auto": sent.append((g, source)) or True):
        posture.reset_machine()
        heard = []
        speech._wrap_directives(heard.append)("[anim: sit] Tamam, oturuyorum.")
        check(sent == [("sit", "self")] and heard == ["Tamam, oturuyorum."], f"source self, clean text: {sent} {heard}")
        check(G.posture_act().get("pose") == "sitting" and G.posture_act().get("did") == "yere oturdun",
              f"her act of this exchange: {G.posture_act()}")
    # the REAL body path: a hard refusal (grabbed / falling) is a fact with the machine's reason, never a pose change
    with ortam("el3"), patch.object(jarvis_bridge, "set_emotion", lambda *a, **k: None):
        for hard in ("grabbed", "falling"):
            posture.reset_machine()
            action_ledger.reset()
            G.reset_for_tests()
            posture.get_machine().base = hard
            speech._wrap_directives(lambda s: None)("[anim: sit] Oturuyorum.")
            facts = _facts("sit")
            check(posture.current() == hard and facts and hard in facts[0]["reason"] and "reddetti" in facts[0]["reason"],
                  f"{hard}: refused, fact with the machine's reason: {facts}")
            act = G.posture_act()
            check(act and not act["pose"] and "beden kabul etmedi" in act["did"], f"{hard}: the act says she did not: {act}")
        # locked: Eray's rule / pose lock (hard) still refuses her own sit
        posture.reset_machine()
        action_ledger.reset()
        posture.set_locked(True)
        speech._wrap_directives(lambda s: None)("[anim: sit] Oturuyorum.")
        check(posture.current() == "standing" and _facts("sit") and "kilitli" in _facts("sit")[0]["reason"],
              f"locked: {_facts('sit')}")
        posture.set_locked(False)
        # no body bridge: still a fact, not a silent pass
        posture.reset_machine()
        # already there: a plain no-op (no animation, no refusal, the act is recorded as "already")
        action_ledger.reset()
        G.reset_for_tests()
        posture.request("sitting", "self", "x")
        sent2 = []
        with patch.object(jarvis_bridge, "send_action", lambda g, params=None, source="auto": sent2.append(g) or True):
            speech._wrap_directives(lambda s: None)("[anim: sit] Zaten oturuyorum.")
        check(not sent2 and not action_ledger.recent_failures(60), f"already seated: nothing sent, no refusal: {sent2}")
        check(G.posture_act().get("did") == "zaten oturuyordun" and G.posture_act().get("pose") == "sitting",
              f"already seated: the act says so: {G.posture_act()}")
        # a new exchange starts clean
        G.fast_done()
        check(G.posture_act() == {}, "a new exchange forgets her act")
    posture.reset_machine()
    # the real hand: standing -> sitting -> standing -> lying, then seat to seat (sit <-> lie) and up again
    cat = dict(GCF.CATALOG)
    cat["sit_to_stand"] = cat["stand_to_sit"] = cat["sit"]   # the real catalogue offers these ids (body-knowledge file)
    GCF.install(cat)
    try:
        with ortam("el4"), patch.object(jarvis_bridge, "set_emotion", lambda *a, **k: None):
            action_ledger.reset()
            for tag, want in (("sit", "sitting"), ("sit_to_stand", "standing"), ("lie_down", "lying_side")):
                speech._wrap_directives(lambda s: None)(f"[anim: {tag}] ok")
                check(posture.current() == want, f"{tag} -> {want}: {posture.current()}")
            # 2026-12-12 rehearsal: lying on her side, "otur" -> `[anim: stand_to_sit]` used to be refused by the machine
            # ("lying_side iken kendiliğinden sitting yok"); a seat-to-seat change is hers as it is Eray's now.
            action_ledger.reset()
            for tag, want in (("stand_to_sit", "sitting"), ("lie_down", "lying_side"), ("sit", "sitting"),
                              ("lie_down", "lying_side"), ("sit_to_stand", "standing")):
                speech._wrap_directives(lambda s: None)(f"[anim: {tag}] ok")
                check(posture.current() == want and not _facts(tag), f"{tag} -> {want}: {posture.current()} {_facts(tag)}")
            check(G.posture_act().get("pose") == "standing", f"the act of the exchange is the last one: {G.posture_act()}")
            # a window-ledge seat is a seat (review W2A S5): a sit tag there is a no-op fact "zaten oturuyorsun (pencere
            # kenarında)", never a refusal line in her ledger, and nothing is sent to the body
            posture.reset_machine()
            action_ledger.reset()
            G.reset_for_tests()
            posture.get_machine().base = "ledge_sitting"
            speech._wrap_directives(lambda s: None)("[anim: sit] ok")
            check(posture.current() == "ledge_sitting" and not _facts("sit"), f"ledge -> sit: no refusal fact: {_facts('sit')}")
            check("pencere kenarında" in G._already_in_posture("sit") and "pencere kenarında" in G._already_in_posture("stand_to_sit"),
                  f"ledge seat is 'already seated' for a sit tag: {G._already_in_posture('sit')}")
            check(G.posture_act().get("pose") == "sitting" and G.posture_act().get("ok"), f"the act is an 'already': {G.posture_act()}")
            check(not G._already_in_posture("lie_down"), "a ledge seat is not 'already lying'")
    finally:
        GCF.install()
    posture.reset_machine()
    # the quick lane's posture act counts as hers for this exchange (the holds cite it)
    G.reset_for_tests()
    G.note_fast_body("sit")
    check(G.posture_act().get("pose") == "sitting", f"quick-lane posture act is recorded: {G.posture_act()}")
    G.reset_for_tests()


def etiket_kapidan_sonra():
    """Review W2A M1: a body tag (posture, gesture, emotion) acts only AFTER the sentence it rides on passed the turn gate
    (`on_sentence` returned, and not False). A reply drafted before the understanding landed (TV, a guest, overheard words,
    "uyu", a quick action, a tool turn that never speaks it) moves nothing, writes no posture act and no ledger line."""
    import jarvis_bridge
    from core import posture
    from core.mind import action_ledger
    from core.turn import speech

    cat = dict(GCF.CATALOG)
    cat["sit_to_stand"] = cat["stand_to_sit"] = cat["sit"]
    GCF.install(cat)
    try:
        with ortam("m1"):
            # the gate says no (False): nothing acts, nothing is written
            posture.reset_machine()
            action_ledger.reset()
            G.reset_for_tests()
            emo = []
            with patch.object(jarvis_bridge, "set_emotion", lambda e, **k: emo.append(e)):
                w = speech._wrap_directives(lambda s: False)
                w("[anim: sit] [ifade: happy] Tamam, oturuyorum.")
                w("[anim: sit_to_stand] Kalktım.")
                w("[anim: wave]")   # a tag-only part after a blocked sentence stays dropped
            check(posture.current() == "standing" and not emo, f"gate said no: she did not move, no emotion: {posture.current()} {emo}")
            check(G.posture_act() == {} and not action_ledger.recent_failures(60) and not G.recent_body_line(T0),
                  f"gate said no: no posture act, no ledger line, no body memory: {G.posture_act()} {action_ledger.recent_failures(60)}")
            # a normal turn: acts AFTER the sentence is handed on (no wait of its own), at the first sentence
            order = []
            with patch.object(jarvis_bridge, "set_emotion", lambda e, **k: order.append(("emo", e))), \
                    patch.object(jarvis_bridge, "send_action", lambda g, params=None, source="auto": order.append(("act", g, source)) or True):
                posture.reset_machine()
                G.reset_for_tests()
                w = speech._wrap_directives(lambda s: order.append(("say", s)))
                w("[anim: sit] [ifade: happy] Tamam, oturuyorum.")
            check(order == [("say", "Tamam, oturuyorum."), ("emo", "happy"), ("act", "sit", "self")],
                  f"the first sentence passes the gate, then the body acts: {order}")
            # None (no gate: console / test sinks) counts as taken; a gate that exceeds nothing changes nothing for old callers
            sent = []
            with patch.object(jarvis_bridge, "set_emotion", lambda *a, **k: None), \
                    patch.object(jarvis_bridge, "send_action", lambda g, params=None, source="auto": sent.append(g) or True):
                posture.reset_machine()
                G.reset_for_tests()
                speech._wrap_directives(lambda s: None)("[anim: sit] Tamam.")
            check(sent == ["sit"], f"no gate = taken: {sent}")
            # a tag-only part waits for a sentence that passes: before it nothing acts, after it the whole queue does
            sent.clear()
            said = []
            with patch.object(jarvis_bridge, "set_emotion", lambda *a, **k: None), \
                    patch.object(jarvis_bridge, "send_action", lambda g, params=None, source="auto": sent.append(g) or True):
                posture.reset_machine()
                G.reset_for_tests()
                w = speech._wrap_directives(lambda s: said.append(s))
                w("[anim: sit]")
                check(not sent and not said, "a tag-only first part waits (the gate has not said yes)")
                w("Tamam.")
                check(sent == ["sit"] and said == ["Tamam."], f"…and acts when the next sentence is taken: {sent} {said}")
                w("[anim: wave]")
                check(sent == ["sit", "wave"] or sent == ["sit"], f"a tag-only part after a taken sentence acts at once: {sent}")
            # a reply that is ONLY tags (she was asked to hush, she sits and says nothing): the sink's gate probe decides
            for verdict, want in ((True, ["sit"]), (False, [])):
                sent.clear()
                with patch.object(jarvis_bridge, "set_emotion", lambda *a, **k: None), \
                        patch.object(jarvis_bridge, "send_action", lambda g, params=None, source="auto": sent.append(g) or True):
                    posture.reset_machine()
                    G.reset_for_tests()

                    def _sink(s):
                        raise AssertionError("a tag-only reply never reaches the sink")
                    _sink.gate_probe = lambda v=verdict: v
                    speech._wrap_directives(_sink)("[anim: sit, ifade: sakin]")
                check(sent == want, f"tag-only reply, probe {verdict}: {sent}")
            # a gate that says yes first and no later (the turn was cut / not hers after all): the later tags do not act
            sent.clear()
            gate = {"ok": True}
            with patch.object(jarvis_bridge, "set_emotion", lambda *a, **k: None), \
                    patch.object(jarvis_bridge, "send_action", lambda g, params=None, source="auto": sent.append(g) or True):
                posture.reset_machine()
                G.reset_for_tests()
                w = speech._wrap_directives(lambda s: None if gate["ok"] else False)
                w("Hmm.")
                gate["ok"] = False
                w("[anim: sit] Oturuyorum.")
                w("[anim: lie_down]")
            check(not sent, f"after the gate said no nothing acts: {sent}")
    finally:
        GCF.install()
    posture.reset_machine()
    G.reset_for_tests()


def istenen_beden_kendi_etiketi():
    """1d (the fold): Eray's `beden` clip / `git` walk is her own tag's. The request is a FACT with his words and the body's true
    outcome (`gesture.body_request_line`); a clip she writes plays as asked (no urge dice); no tag = "bir şey yapmadın" (nothing
    forces her); the understanding's verdict that lands AFTER her tag is waited for on its own thread."""
    import threading
    from types import SimpleNamespace
    from unittest.mock import patch

    import jarvis_bridge
    from core.turn import speech

    def anlam(*items, kime="lucy"):
        return SimpleNamespace(kime=kime, hizli_eylem=[SimpleNamespace(ad=a, nesne=n) for a, n in items], durum_degisikligi=[],
                               changes=lambda: [])

    G.reset_for_tests()
    wave = anlam(("beden", "wave"))
    check(G.asked_body(wave) == [("clip", "wave")] and G.asks_body(wave), "a beden item is a body ask")
    check(G.asked_body(anlam(("git", "bos_yer"), ("ses_kis", ""))) == [("git", "bos_yer")], "only beden / git items are folded")
    check(G.asked_body(anlam(("beden", "wave"), kime="baska")) == [], "not for her: no ask")
    with patch.dict(os.environ, {"JARVIS_BEDEN_ANLAMA_OYNATIR": "1"}):
        check(G.asked_body(wave) == [] and not G.asks_body(wave), "rollback: the quick lane keeps them")
    # the request is a fact; her outcome comes from her tag
    G.begin_exchange()
    G.note_body_request(wave, "el salla biraz")
    line = G.body_request_line()
    check("«el salla biraz»" in line and "henüz bir şey yapmadın" in line, f"pending, nothing yet: {line}")
    G.note_clip_act("wave", True)
    line = G.body_request_line()
    check("bedenin: " in line and "henüz" not in line and "oynamadı" not in line, f"her tag answered it: {line}")
    # no tag: the next exchange settles it as "did nothing" and she still sees the request once (window)
    G.reset_for_tests()
    G.begin_exchange()
    G.note_body_request(anlam(("beden", "wave"), ("git", "bos_yer")), "el salla ve boş bir yere git")
    G.begin_exchange()
    line = G.body_request_line()
    check(line.count("Eray şunu istedi") == 1 and line.count("bir şey yapmadın") == 1 and "henüz" not in line, f"nothing was done: {line}")
    # the body's refusal reason shows
    G.reset_for_tests()
    G.begin_exchange()
    G.note_body_request(wave, "el salla")
    G.note_clip_act("wave", False, "tutuluyorsun")
    check("tutuluyorsun" in G.body_request_line(), f"the body's reason: {G.body_request_line()}")
    # a requested clip tag plays without the dice / energy rule; the same tag unasked is hers only
    G.reset_for_tests()
    sent: list = []
    box = {"ev": threading.Event(), "anlam": wave}
    box["ev"].set()
    with patch.object(jarvis_bridge, "set_emotion", lambda *a, **k: None), \
            patch.object(jarvis_bridge, "send_action", lambda g, params=None, source="auto": sent.append((g, source)) or True):
        G.begin_exchange()
        G.note_body_request(wave, "el salla")
        speech._wrap_directives(lambda s: None, requested=speech.requested_body(box, False))("[anim: wave] Selam!")
    check(sent == [("wave", "user")], f"her tag played it as his request: {sent}")
    check("bedenin: " in G.body_request_line() and "henüz" not in G.body_request_line(), "and the fact reads the outcome")
    # the verdict lands after the tag: the tag does NOT wait for it (2026-12-12): it plays at once as her own hand, and the verdict
    # arriving later changes nothing (no thread, no second play)
    G.reset_for_tests()
    sent.clear()
    late = {"ev": threading.Event(), "anlam": None}
    with patch.object(jarvis_bridge, "set_emotion", lambda *a, **k: None), \
            patch.object(jarvis_bridge, "send_action", lambda g, params=None, source="auto": sent.append((g, source)) or True):
        w = speech._wrap_directives(lambda s: None, requested=speech.requested_body(late, False))
        w("[anim: wave] Selam!")
        check(sent == [("wave", "speech")], f"the verdict is not here yet: the clip plays at once as her own: {sent}")
        late["anlam"] = wave
        late["ev"].set()
        time.sleep(0.3)
    check(sent == [("wave", "speech")] and not [t for t in threading.enumerate() if t.name == "etiket-bekle"],
          f"the late verdict neither waits nor replays: {sent}")
    G.reset_for_tests()


def clip_etiketi_kendi_elin():
    """2026-12-12 (W2D, ADR-073): a clip tag she writes is HER hand like a posture tag. It plays when the body can, whether or not the
    understanding labelled his words: no urge dice, no energy veto, no "just did it" pull. Only hard limits refuse, each with its own
    true reason as a fact; `send_action` keeps the body's own refusals (clip off, no connection)."""
    from core import posture
    from core.mind import action_ledger

    GCF.install(_own_catalog())
    try:
        with ortam("hand", emotion="sad", playful=0.0, vigour=0.0):
            # no urge, a tired body, a move she has just done: every one of them still plays, exactly as named
            for gid in ("wave", "bashful", "own_selam_bas", "nod"):
                action_ledger.reset()
                for i in range(12):
                    G.note_played(gid, T0 + i)
                    g, why = G.choose(gid, "sad", "", now=T0 + i, rng=random.Random(i))
                    check(g == gid and why == G.WHY_OWN_CLIP, f"{gid}: her tag plays, no dice ({i}): {g} {why}")
                check(not _facts(gid), f"{gid}: nothing refused")
            motion.note_effort("jump", 5.0)
            g, why = G.choose("flip_forward", "sad", "", now=T0, rng=random.Random(1))
            check(g == "flip_forward", f"a dramatic move plays too, her energy shows as a fact, not a veto: {g} {why}")
            # a vocabulary move the catalogue does not describe is still the body's: never "bilinmeyen hareket"
            g, why = G.choose("cartwheel", "sad", "", now=T0, rng=random.Random(1))
            check(g == "cartwheel", f"a body-known id the catalogue lacks plays: {g} {why}")
            # her tag feeds the urge and a played one spends it (inner state; it never decides)
            check(G._state["last"] == "cartwheel", "the body remembers it")
            # hard limits, each with its own true reason
            action_ledger.reset()
            for gid, why_part in (("walk", "yuru"), ("come_back", "yuru"), ("sit_on_window", "yuru"), ("run", "yuru")):
                g, why = G.choose(gid, "sad", "", now=T0, rng=random.Random(1))
                reasons = [f["reason"] for f in _facts(gid)]
                check(g is None and reasons and why_part in reasons[0] and "bilinmeyen" not in reasons[0],
                      f"{gid}: a travel id is the walk hand's, never 'bilinmeyen hareket': {g} {reasons}")
            for gid in ("mystery_clip", "own_yok_boyle_bir"):
                g, why = G.choose(gid, "sad", "", now=T0, rng=random.Random(1))
                check(g is None and "bilinmeyen" in why, f"{gid}: an id the body does not have: {why}")
            for base, word in (("sleeping", "uyuyorsun"), ("grabbed", "tutuluyorsun"), ("falling", "düşüyorsun"), ("landing", "iniyorsun")):
                posture.reset_machine()
                posture.get_machine().base = base
                action_ledger.reset()
                g, why = G.choose("wave", "sad", "", now=T0, rng=random.Random(1))
                check(g is None and word in why and _facts("wave") and word in _facts("wave")[0]["reason"]
                      and "içine çekildin" not in why, f"{base}: the one true reason: {why}")
            posture.reset_machine()
        with ortam("call", activity="görüşme"):
            action_ledger.reset()
            g, why = G.choose("wave", "happy", "", now=T0, rng=random.Random(1))
            check(g is None and "görüşmede" in why and "uyuyorsun" not in why, f"a call: its own reason: {why}")
        with ortam("away", away=True):
            g, why = G.choose("wave", "happy", "", now=T0, rng=random.Random(1))
            check(g == "wave", f"'away' is no limit on a tag she wrote (a typed turn of his is not presence either): {g} {why}")
        # Eray's own clip is not interrupted by a later unasked one; the fact says why; another asked clip plays
        with ortam("busy"):
            G.reset_for_tests()
            action_ledger.reset()
            G.begin_exchange()
            G.note_body_request(_anlam(hizli=("wave",)), "el salla")
            g, _w = G.choose("wave", "happy", "", now=T0, rng=random.Random(1))
            check(g == "wave", "the asked clip plays")
            G.note_clip_act("wave", True)
            g, why = G.choose("nod", "happy", "", now=T0 + 1, rng=random.Random(1))
            check(g is None and "wave" in why and "sürüyor" in why and _facts("nod"), f"an unasked clip does not cut his asked one: {why}")
            g, _w = G.choose("nod", "happy", "", requested=frozenset({"wave", "nod"}), now=T0 + 2, rng=random.Random(1))
            check(g == "nod", "another clip he asked for plays")
            G.begin_exchange()
            g, _w = G.choose("nod", "happy", "", now=T0 + 3, rng=random.Random(1))
            check(g == "nod", "a new exchange: nothing of his is running")
        # the rollback keeps the dice for the same tags (a calm body often does not follow)
        with patch.dict(os.environ, ROLLBACK), ortam("calm-rb", vigour=0.0):
            nones = sum(1 for i in range(40) if G.choose("nod", "happy", "", now=T0 + i * 200, rng=random.Random(i))[0] is None)
            check(nones > 0, "rollback: the urge still decides")
        # the urge reaches her mind as a short fact in words, no number
        with ortam("line", vigour=0.0):
            line = G.urge_line()
            check(line.startswith("- Hareket etme isteğin: ") and not any(c.isdigit() for c in line), f"urge line: {line}")
            U.feed("jest", 50.0, "test", now=time.time())
            check("belirgin" in G.urge_line(), f"a strong urge shows: {G.urge_line()}")
    finally:
        GCF.install()
        posture.reset_machine()
        G.reset_for_tests()


def etiket_beklemez():
    """No verdict wait (2026-12-12): a clip tag never waits for the understanding (no `etiket-bekle` thread, either setting), and a
    reply the turn gate rejected or cancelled plays no clip, so the wait's removal opened no hole."""
    import threading

    import jarvis_bridge
    from core.turn import speech

    for rollback in (False, True):
        with patch.dict(os.environ, ROLLBACK if rollback else {}), ortam("nowait", vigour=1.0):
            U.feed("jest", 50.0, "test", now=time.time())
            sent: list = []
            with patch.object(jarvis_bridge, "set_emotion", lambda *a, **k: None), \
                    patch.object(jarvis_bridge, "send_action", lambda g, params=None, source="auto": sent.append((g, source)) or True):
                # the verdict never lands: nothing waits
                box = {"ev": threading.Event(), "anlam": None}
                w = speech._wrap_directives(lambda s: None, requested=speech.requested_body(box, False))
                w("[anim: wave] Selam!")
                check(not [t for t in threading.enumerate() if t.name == "etiket-bekle"], f"rollback={rollback}: no waiting thread")
                if not rollback:
                    check(sent == [("wave", "speech")], f"her tag plays at once: {sent}")
                sent.clear()
                # the gate rejected the sentence (not for her / cut): no clip, before or after a late verdict
                box2 = {"ev": threading.Event(), "anlam": None}
                w = speech._wrap_directives(lambda s: False, requested=speech.requested_body(box2, False))
                w("[anim: wave] Selam!")
                w("[anim: nod]")
                box2["anlam"] = _anlam(hizli=("wave",))
                box2["ev"].set()
                time.sleep(0.2)
                check(not sent, f"rollback={rollback}: a gate-rejected reply plays no clip: {sent}")
                # a reply of only tags, the turn cancelled (the probe says no): no clip either
                def _sink(s):
                    raise AssertionError("a tag-only reply never reaches the sink")
                _sink.gate_probe = lambda: False
                speech._wrap_directives(_sink, requested=speech.requested_body(box2, False))("[anim: wave]")
                time.sleep(0.2)
                check(not sent, f"rollback={rollback}: a cancelled tag-only reply plays no clip: {sent}")
    G.reset_for_tests()


def main():
    requested_from()
    with patch.dict(os.environ, ROLLBACK):   # the urge / energy dice judge a tag only under the rollback `beden.anlama_oynatir`
        adiyla_ya_da_hic()
        ret_nedenleri_gercek()
    clip_etiketi_kendi_elin()
    etiket_beklemez()
    istenen_dogrudan()
    hizli_yol_yinelenmez()
    with patch.dict(os.environ, ROLLBACK):
        kelime_yolu_yok()   # the dice read no words: the text of a sentence is not a request
    aralik_yok()
    bosalinca_seyrek()
    with patch.dict(os.environ, ROLLBACK):   # the energy / urge dice of a reply tag
        dramatik_duygudan()
    beden_onerisi_durus_degil()
    with patch.dict(os.environ, ROLLBACK):   # the energy / urge dice of a reply tag
        bow_bir_jest()
    yoklukta_jest_yok()
    kirgin_durgun()
    gorusme_yok()
    cesitlilik()
    beden_hafizasi()
    react_aralik_kalkti()
    dispatch_action_yok()
    kaynak_denetimi()
    wrap_requested()
    durus_zaten_orada()
    durus_etiketi_kendi_elin()
    etiket_kapidan_sonra()
    istenen_beden_kendi_etiketi()
    print(f"GESTURE URGE TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
