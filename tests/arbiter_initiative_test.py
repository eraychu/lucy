"""Y1 Task 5 (ADR-058) — `initiative` wiring: the tick and the speech gate go through the utility arbiter.

Tick (pre-flight D7): sense → own-work step → structured triggers (arbiter event queue; a trigger also starts a THOUGHT
in parallel) → feeders → ripening → ONE arbiter decision + execution → narration (own gate) → trigger fidget reflex.
Gate (D5): presence / floor / voice checks unchanged; ready path; a channel newly ripened at the gate is weighed by the
arbiter; any arbiter error → False. Speech spending stays with the VoiceGate (D4): `spoke` opens the speech experience.
Fake callbacks, fake clock, seeded; no network; fail-closed data isolation (every store under a temp dir or abort).
"""
import contextlib
import inspect
import os
import random
import re
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import config.settings  # noqa: E402,F401  (.env loads with override=True: env below is written AFTER it)

TMP = Path(tempfile.mkdtemp(prefix="arbiter_initiative_"))
os.environ.setdefault("JARVIS_LOG_DIR", str(TMP / "logs"))
for _k, _n in (("JARVIS_LIFE_FILE", "life.json"), ("JARVIS_WILL_FILE", "will.json"),
               ("JARVIS_RAPPORT_FILE", "rapport.json"), ("JARVIS_COMMITMENTS_FILE", "commitments.json"),
               ("JARVIS_ABSENCE_FILE", "absence.json"), ("JARVIS_ACTIVITY_FILE", "activity.json"),
               ("JARVIS_LUCY_STATE_FILE", "lucy_state.json"), ("JARVIS_MOVED_PATHS_FILE", "moved_paths.json"),
               ("JARVIS_TOOL_EFFECTS_FILE", "tool_effects.json"), ("JARVIS_LUCY_ACCOUNTS_FILE", "accounts.json")):
    os.environ[_k] = str(TMP / _n)
os.environ["JARVIS_MISSIONS_DIR"] = str(TMP / "missions")
os.environ.pop("JARVIS_YASAM_V1", None)
for _k in [k for k in os.environ if k.endswith("_API_KEY") or k.endswith("_API_KEYS")]:
    os.environ.pop(_k, None)

PASS = 0
LIFE_EXISTED = (ROOT / "data" / "life.json").exists()


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def _under(path) -> bool:
    return TMP.resolve() in Path(path).resolve().parents


def _guard():
    from core.mind import commitments, life, rapport, will
    from soul import mood

    with mood._WRITE_LOCK:
        mood._PENDING = None
    mood.MOOD_PATH = TMP / "mood.json"
    commitments.reset_for_tests(str(TMP / "commitments.json"))
    for name, p in (("life", life.STORE), ("will", will.STORE), ("rapport", rapport.STORE),
                    ("mood", mood.MOOD_PATH), ("commitments", commitments.STORE)):
        if not _under(p):
            raise SystemExit(f"ABORT: {name} store not under temp dir: {p}")


_guard()

from core.mind import advertisers as AD  # noqa: E402
from core.mind import arbiter as A  # noqa: E402
from core.mind import body_urge  # noqa: E402
from core.mind import initiative as I  # noqa: E402
from core.mind import urges as U  # noqa: E402

AD._ozetler = lambda: []   # session summaries (memory DB) never read in this test


# ---------------------------------------------------------------- düzenek
def _fresh(seed: str):
    from core import posture, presence
    from core.mind import autonomy, commitments, life, private_voice, rapport, will
    from core.mind.repeat_guard import guard
    from soul import mood

    I.reset_for_tests()
    I._RNG.seed(seed)
    U.reset_for_tests()
    U.set_seed_for_tests(seed)
    U._RNG.seed(f"u:{seed}")
    rapport.reset_for_tests(str(TMP / f"rapport_{seed}.json"))
    commitments.reset_for_tests(str(TMP / f"commitments_{seed}.json"))
    will.reset_for_tests(str(TMP / f"will_{seed}.json"))
    life.reset_for_tests(str(TMP / f"life_{seed}.json"))
    private_voice.reset_for_tests()
    autonomy.reset_for_tests()
    A.reset_for_tests()
    A._RNG.seed(f"a:{seed}")
    AD.reset_for_tests()
    posture.reset_machine()
    guard().clear()
    mood.flush()
    mood.MOOD_PATH = TMP / f"mood_{seed}.json"
    mood.reset()
    presence.reset_for_tests()
    for name, p in (("life", life.STORE), ("will", will.STORE), ("rapport", rapport.STORE), ("mood", mood.MOOD_PATH)):
        if not _under(p):
            raise SystemExit(f"ABORT: {name} store not under temp dir: {p}")


def _ctx(activity="boşta", idle=0.0, since_chat=1e9):
    return I.Context(activity=activity, title="x", idle_sec=idle, audio=0.0, fullscreen=False, since_chat=since_chat)


@contextlib.contextmanager
def _dunya(clock, activity="boşta", boredom=0.0, empty=False, can_roam=True):
    """Fake world: clock, perception (drives the real presence machine), boredom, the 'stay put' rule, monitors."""
    from core import presence as P, state_manager
    from core.mind import body_urge

    w = SimpleNamespace(activity=activity, idle=0.0, since_chat=1e9)

    def sense():
        P.observe(w.idle, 0.0, now=clock[0])
        ctx = _ctx(w.activity, w.idle, w.since_chat)
        with I._LOCK:
            I._S.last_ctx = ctx
        return ctx

    with patch.object(I, "boredom", lambda now=None: boredom), patch.object(I, "sense", sense), \
            patch.object(I.time, "time", lambda: clock[0]), \
            patch.object(state_manager, "can", lambda action, now=None: can_roam if action == "roam" else True), \
            patch.object(body_urge, "empty_monitor", lambda: empty), patch.object(I, "_lucy_audible", lambda: False):
        P._M.since = clock[0]
        I._S.last_engagement = clock[0]
        P.observe(0.0, 0.0, now=clock[0])
        yield w


@contextlib.contextmanager
def _kararlar():
    real = A.karar
    calls = []

    def k(*a, **kw):
        calls.append({"olgun": frozenset(a[0]) if a else frozenset(kw.get("olgun", ())),
                      "olaylar": tuple(a[1]) if len(a) > 1 else tuple(kw.get("olaylar", ())),
                      "kaynak": a[2] if len(a) > 2 else kw.get("kaynak", "")})
        return real(*a, **kw)

    with patch.object(A, "karar", k):
        yield calls


@contextlib.contextmanager
def _bosaltmalar():
    real = U.discharge
    calls = []

    def d(channel, outcome, now=None):
        calls.append((channel, outcome))
        return real(channel, outcome, now=now)

    with patch.object(U, "discharge", d):
        yield calls


def _yalniz(*adlar):
    I._hakem_hazir()
    for ad in list(A.reklamcilar()):
        if ad not in adlar:
            A.unregister(ad)


def _kayit(**cb):
    calls = {k: [] for k in cb}

    def wrap(name, ret):
        def f(*a, **_k):
            calls[name].append(a)
            return ret(*a) if callable(ret) else ret
        return f

    I.register(**{k: wrap(k, v) for k, v in cb.items()})
    return calls


# ---------------------------------------------------------------- tick
def tick_tek_karar():
    _fresh("tek-karar")
    clock = [100_000.0]
    calls = _kayit(speak=True, roam=True)
    with _dunya(clock, activity="boşta"), _kararlar() as k:
        U.feed("seslenme", 1000.0, "çok sıkıldı", now=clock[0])
        U.feed("hareket", 1000.0, "kıpır kıpır", now=clock[0])
        clock[0] += 5.0
        I.tick()
    check(len(k) == 1, f"tick_tek_karar: one tick → exactly one arbiter decision: {k}")
    check({"seslenme", "hareket"} <= set(k[0]["olgun"]), f"tick_tek_karar: olgun ⊇ seslenme, hareket: {k}")
    check(len(calls["speak"]) + len(calls["roam"]) <= 1, f"tick_tek_karar: one behaviour per tick: {calls}")


def tick_bos():
    _fresh("bos")
    clock = [110_000.0]
    with _dunya(clock, activity="oyun", can_roam=False), _kararlar() as k:
        clock[0] += 5.0
        out = I.tick()
    check(k == [] and out == "", f"tick_bos: no ripening and no event → no decision, tick() == '': {k} {out!r}")


def tetik_dusunce_paralel():
    _fresh("tetik")
    clock = [120_000.0]
    calls = _kayit(think="düşündüm", fidget=True)
    with _dunya(clock, activity="diğer", boredom=0.1, can_roam=False) as w, _kararlar() as k:
        w.since_chat = 5.0
        clock[0] += 5.0
        I.tick()
        w.since_chat = 1e9   # sohbet bitti
        clock[0] += 5.0
        I.tick()
    check(len(calls["think"]) == 1 and "sohbet bitti" in calls["think"][0][0],
          f"tetik_dusunce_paralel: the trigger starts ONE thought: {calls['think']}")
    check(any("sohbet_bitti" in c["olaylar"] for c in k), f"tetik_dusunce_paralel: sohbet_bitti reaches the arbiter: {k}")


def _hatirla_ticki(seed, dusunce):
    """Trigger tick (sohbet bitti) with only the ic/katalog advertisers (persona catalog holds hatirla) and one memory; returns (think, recall, decisions)."""
    _fresh(seed)
    clock = [125_000.0]
    calls = _kayit(think=dusunce, recall="eski sohbeti düşündüm", fidget=False)
    ozet = [{"id": 7, "summary": "kahve üzerine konuştuk"}]
    with _dunya(clock, activity="diğer", boredom=0.9, can_roam=False) as w, _kararlar() as k,             patch.object(AD, "_ozetler", lambda: ozet):
        _yalniz("ic", "katalog")
        w.since_chat = 5.0
        clock[0] += 5.0
        I.tick()
        n_think, n_recall = len(calls["think"]), len(calls["recall"])
        w.since_chat = 1e9   # sohbet bitti → tetik düşüncesi + hatirla olayı aynı anda
        clock[0] += 5.0
        I.tick()
    return calls["think"][n_think:], calls["recall"][n_recall:], k


def tek_an_tek_dusunce():
    """Review finding (important): a trigger tick must not run a second LLM thought (ic:hatirla) after the trigger
    thought. One thought per moment; if the trigger produced no thought, hatirla may still run."""
    think, recall, k = _hatirla_ticki("tek-dusunce", "düşündüm")
    check(any("sohbet_bitti" in c["olaylar"] for c in k), f"tek_an_tek_dusunce: event reached the arbiter: {k}")
    check(len(think) == 1 and recall == [],
          f"tek_an_tek_dusunce: thought + hatirla tick → exactly one think, no recall: {think} {recall}")
    check(not I.thought_this_moment(), "tek_an_tek_dusunce: the per-moment mark is cleared after the tick")
    think2, recall2, _k = _hatirla_ticki("tek-dusunce-bos", "")
    check(len(think2) == 1 and len(recall2) == 1,
          f"tek_an_tek_dusunce: no trigger thought → hatirla still recalls once: {think2} {recall2}")


def seslenme_yan_etkileri():
    _fresh("seslenme")
    clock = [130_000.0]
    calls = _kayit(speak=True)
    unanswered, engaged = [], []
    with _dunya(clock, activity="boşta", can_roam=False), \
            patch.object(I, "note_callout_unanswered", lambda now=None: unanswered.append(1)), \
            patch.object(I, "engaged", lambda weight=1.0: engaged.append(weight)):
        U.feed("seslenme", 1000.0, "çok sıkıldı", now=clock[0])
        for _ in range(40):
            clock[0] += 5.0
            I.tick()
            if calls["speak"]:
                break
    check(calls["speak"] and calls["speak"][0][0] == "callout", f"seslenme_yan_etkileri: callout spoken: {calls}")
    check(unanswered == [1], f"seslenme_yan_etkileri: note_callout_unanswered once: {unanswered}")
    check(engaged and abs(engaged[0] - I._spoke_relief("seslenme", 0.6)) < 1e-9,
          f"seslenme_yan_etkileri: engaged with today's share: {engaged}")


def gezinme_hakemden():
    _fresh("gez")
    clock = [140_000.0]
    calls = _kayit(roam=True)
    with _dunya(clock, activity="boşta", boredom=0.3):
        U.feed("hareket", 1000.0, "kıpır kıpır", now=clock[0])
        clock[0] += 5.0
        out = I.tick()
    check(calls["roam"] == [({"niyet": "kesif"},)], f"gezinme_hakemden: roam {{'niyet': 'kesif'}} once: {calls}")
    son = A.son_kararlar(1)
    check(son and son[-1]["secilen"] in ("hobi:gezinmek", "beden:gez") and out == son[-1]["secilen"],
          f"gezinme_hakemden: the arbiter chose the wander option: {son} {out!r}")
    src = inspect.getsource(I)
    check("_motion_step" not in src, "gezinme_hakemden: no _motion_step left in initiative (source audit)")


def oneri_bos_gez_ayni_tick():
    _fresh("oneri-gez")
    clock = [150_000.0]
    calls = _kayit(roam=True, speak=True)
    with _dunya(clock, activity="boşta"):
        U.feed("oneri", 1000.0, "bir isteğim var", now=clock[0])
        U.feed("hareket", 1000.0, "kıpır kıpır", now=clock[0])
        clock[0] += 5.0
        I.tick()
    son = A.son_kararlar(1)
    check(calls["roam"] and not calls["speak"] and son and "oneri" in son[-1]["tetikler"],
          f"oneri ripe + nothing proposable + hareket ripe → wander the same tick: {calls} {son}")


def davet_gezinir():
    """'Biraz etrafta dolaş istersen' → hareket_davet feed; Lucy gets up within ~3 min in ≥ 80% of 8 seeds."""
    kalkti = 0
    for sd in range(8):
        _fresh(f"davet-{sd}")
        clock = [200_000.0 + sd * 10_000]
        calls = _kayit(roam=True)
        with _dunya(clock, activity="lucy_ile", boredom=0.0):
            U.feed("hareket", float(U.params()["besleme"]["hareket_davet"]), "davet", now=clock[0])
            for _ in range(36):
                clock[0] += 5.0
                I.tick()
                if calls["roam"]:
                    break
        kalkti += bool(calls["roam"])
    check(kalkti >= 7, f"davet_gezinir: invited → wanders in ≥ 80% of 8 seeds: {kalkti}/8")


def hareket_altin():
    """The hareket feeder moved verbatim: level after idle ticks equals the pre-change golden (1e-9)."""
    altin = {False: 0.6661396035240039, True: 1.4454670840132755}   # recorded on the pre-Task-5 code
    from core import posture
    from core.mind import commitments, rapport
    from soul import mood

    for empty, beklenen in altin.items():
        seed = "golden-hareket"   # same reset set as ct1_motion_test._fresh (the golden's source)
        I.reset_for_tests()
        U.reset_for_tests()
        U.set_seed_for_tests(seed)
        rapport.reset_for_tests(str(TMP / f"rapport_{seed}.json"))
        commitments.reset_for_tests(str(TMP / f"commitments_{seed}.json"))
        posture.reset_machine()
        mood.flush()
        mood.MOOD_PATH = TMP / f"mood_{seed}.json"
        mood.reset()
        clock = [300_000.0]
        from core import state_manager
        from core.mind import body_urge

        ctx = _ctx("diğer")
        with patch.object(I, "boredom", lambda now=None: 0.6), patch.object(I, "sense", lambda: ctx), \
                patch.object(I.time, "time", lambda: clock[0]), \
                patch.object(state_manager, "can", lambda action, now=None: False if action == "roam" else True), \
                patch.object(body_urge, "empty_monitor", lambda: empty), patch.object(I, "_lucy_audible", lambda: False):
            for _ in range(120):
                clock[0] += 5.0
                I.tick()
            lvl = U.level("hareket", now=clock[0])
        check(abs(lvl - beklenen) < 1e-9, f"hareket_altin (empty={empty}): {lvl!r} == golden {beklenen!r}")


def anlatim_denenir():
    from core import narration as N

    _fresh("anlatim")
    clock = [160_000.0]
    denemeler = []
    with _dunya(clock, activity="izliyor", can_roam=False), \
            patch.object(N, "_attempt", lambda sv=None: denemeler.append(sv) or False):
        N._STATE.update(kip="anlatim", origin="self", anchor="", started_at=clock[0], stopped_at=0.0)
        I.feed_event("anlatim", "anlatim", scale=1.0, reason="sahne")
        clock[0] += 5.0
        I.tick()
        N._STATE.update(kip="", note="", origin="", anchor="", stopped_at=0.0)
    check(len(denemeler) == 1, f"anlatim_denenir: narration mode + screen feed → attempted: {denemeler}")


def sohbet_bitti_kipirdanir():
    """C5 G1: a trigger is no gesture reflex any more; with a calm mood (no jest urge) 'sohbet bitti' is only a thought."""
    _fresh("kipir")
    clock = [170_000.0]
    calls = _kayit(think="", jest=True)
    with _dunya(clock, activity="diğer", boredom=0.5, can_roam=False) as w,             patch.object(body_urge, "vigour", lambda: 0.0):
        w.since_chat = 5.0
        clock[0] += 5.0
        I.tick()
        n = len(calls["jest"])
        w.since_chat = 1e9
        clock[0] += 5.0
        out = I.tick()
    check(len(calls["jest"]) == n and calls["think"][-1] == ("sohbet bitti",),
          f"sohbet_bitti_kipirdanir: 'sohbet bitti' → thought, no boredom fidget: {calls} {out!r}")


def ilginc_an_yalniz_beden():
    _fresh("ilginc")
    clock = [175_000.0]
    calls = _kayit(think="", jest=True)
    with _dunya(clock, activity="izliyor", boredom=0.5, can_roam=False),             patch.object(body_urge, "vigour", lambda: 0.0):
        clock[0] += 5.0
        I.tick()
        nt = len(calls["think"])
        before = U.level("jest", now=clock[0])
        I.note_interest(0.9, ("ses",))
        fed = U.level("jest", now=clock[0])
        clock[0] += 1.0
        I.tick()
    check(len(calls["think"]) == nt and fed > before,
          f"interest-only tick: no thought; the moment feeds the jest urge ({before:.2f} → {fed:.2f}): {calls}")


def kendi_isi_ve_bitis():
    """Away + own work on + a candidate → the arbiter's el:kendi_isi starts it (Yetki lucy_hedefi, ref = wish id);
    while away receptivity('proposal') == 0; the fake job finishing is closed by the next tick's sweep."""
    from core import bus
    from core.mind import autonomy, will

    class Motor:
        def __init__(self):
            self.started, self.missions = [], {}

        def start(self, goal, task_id="", background=True, yetki=None):
            mid = f"F{len(self.started) + 1}"
            self.missions[mid] = SimpleNamespace(id=mid, goal=goal, phase="yürütülüyor", active=True, workspace="",
                                                 evidence=[], summary="", failure_reason="", bekleyen_onaylar=[],
                                                 updated=time.time())
            self.started.append({"goal": goal, "yetki": yetki})
            return self.missions[mid]

        def get(self, mid):
            return self.missions.get(mid)

        def cancel(self, mid):
            m = self.missions.get(mid)
            if m is not None:
                m.phase, m.active = "vazgeçildi", False
            return m is not None

    olaylar = []

    def _ozerk(**p):
        olaylar.append(dict(p))

    bus.subscribe(bus.OZERK_IS, _ozerk, module="arbiter_initiative_test")
    try:
        _fresh("kendi-isi")
        eng = Motor()
        autonomy.set_engine(eng)
        clock = [400_000.0]
        calls = _kayit(speak=True)
        with patch.object(autonomy, "enabled", lambda: True), _dunya(clock, activity="boşta", can_roam=False) as w:
            d = will.desire("kendime küçük bir oyun yazmak", 0.95, now=clock[0],
                            is_tanimi="Belgeler\\LucyProjeleri altında küçük bir oyun yaz")
            rid = d["id"]
            w.idle = 900.0
            clock[0] += 5.0
            I.tick()
            from core import presence

            check(presence.state() == "away", f"kendi_isi: Eray away: {presence.state()}")
            check(I.receptivity("proposal", _ctx("boşta", 900.0)) == 0.0, "kendi_isi: away → receptivity('proposal') 0")
            for _ in range(200):
                clock[0] += 5.0
                I.tick()
                if eng.started:
                    break
            check(len(eng.started) == 1, f"kendi_isi_uzakta: started within 200 ticks: {eng.started}")
            y = eng.started[0]["yetki"] if eng.started else None
            check(getattr(y, "kaynak", "") == "lucy_hedefi" and getattr(y, "ref", "") == rid,
                  f"kendi_isi_uzakta: Yetki lucy_hedefi, ref = wish id: {y!r}")
            check(not calls["speak"], f"kendi_isi_uzakta: no speech while away: {calls['speak']}")
            son = [r for r in A.son_kararlar(64) if r["secilen"].startswith("el:kendi_isi:")]
            check(son and son[-1]["secilen"] == f"el:kendi_isi:{rid}", f"kendi_isi: chosen by the arbiter: {son}")
            mid = next(iter(eng.missions))
            m = eng.missions[mid]
            m.phase, m.active, m.summary = "tamamlandı", False, "küçük oyun yazıldı"
            clock[0] += 5.0
            I.tick()
            rec = next(r for r in will._S["istekler"] if r.id == rid)
            check(rec.durum == "yapildi", f"job finished → next tick closes it: will yapildi: {rec.durum}")
            check(any(p.get("durum") == "bitti" for p in olaylar), f"job finished → OZERK_IS bitti: {olaylar}")
        # Eray present: never started; the proposal path works instead.
        _fresh("kendi-isi-burada")
        eng = Motor()
        autonomy.set_engine(eng)
        clock = [500_000.0]
        calls = _kayit(speak=True)
        with patch.object(autonomy, "enabled", lambda: True), _dunya(clock, activity="boşta", can_roam=False):
            will.desire("kendime küçük bir oyun yazmak", 0.95, now=clock[0],
                        is_tanimi="Belgeler\\LucyProjeleri altında küçük bir oyun yaz")
            for _ in range(400):
                clock[0] += 5.0
                I.tick()
                if any(c[0] == "proposal" for c in calls["speak"]):
                    break
        check(eng.started == [], f"kendi_isi present → never started: {eng.started}")
        check(any(c[0] == "proposal" for c in calls["speak"]), f"present → the proposal path speaks: {calls['speak']}")
    finally:
        bus.unsubscribe(bus.OZERK_IS, _ozerk)
        autonomy.set_engine(None)


def bayrak_kapali_sessiz():
    from core.mind import autonomy, will

    _fresh("bayrak")
    clock = [600_000.0]
    calls = _kayit(speak=True, roam=True)
    starts = []
    with patch.dict(os.environ, {"JARVIS_YASAM_V1": "0"}), patch.object(autonomy, "enabled", lambda: True), \
            patch.object(autonomy, "start", lambda *a, **k: starts.append(a) or None), \
            _dunya(clock, activity="boşta", boredom=0.9, empty=True) as w:
        will.desire("kendime küçük bir oyun yazmak", 0.95, now=clock[0], is_tanimi="LucyProjeleri'nde bir oyun yaz")
        for i in range(10_000):
            if i % 500 == 0:
                for ch in ("seslenme", "ic_ses", "oneri", "hareket", "kiskanclik", "yorum"):
                    U.feed(ch, 1000.0, "çok güçlü", now=clock[0])
                w.idle = 900.0 if (i // 2500) % 2 else 0.0
            clock[0] += 5.0
            I.tick()
        w.idle = 0.0
        I.sense()   # Eray back at the desk: only the fuse keeps the gate closed
        ok, why = I.allows_speech("watch", _ctx("boşta"))
    check(not calls["speak"] and not calls["roam"] and not starts,
          f"bayrak_kapali_sessiz: yasam.v1 off, 10k ticks → speak/roam/start 0: {len(calls['speak'])} "
          f"{len(calls['roam'])} {len(starts)}")
    check(not ok and "kapalı" in why, f"bayrak_kapali_sessiz: gate closed too: {why}")


def varlik_olayi():
    from core.mind import life

    _fresh("varlik")
    clock = [700_000.0]
    with _dunya(clock, activity="boşta", can_roam=False) as w, _kararlar() as k:
        clock[0] += 5.0
        I.tick()
        w.idle = 900.0   # presence.changed → arbiter event queue
        clock[0] += 5.0
        I.tick()
        acik = (life._S["data"]["ritim"].get("acik") or {})
    check(any("varlik" in c["olaylar"] for c in k), f"varlik_olayi: presence.changed → 'varlik' in olaylar: {k}")
    check(acik.get("tur") == "yok", f"varlik_olayi: a record in the life rhythm ring: {acik}")


# ---------------------------------------------------------------- kapı
def _kapi_hazirla(seed, level=1000.0):
    from core import presence as P

    _fresh(seed)
    P.observe(0.0, 0.0)
    U.feed("yorum", level, "güçlü sahne")


@contextlib.contextmanager
def _kapi_sabit():
    """VoiceGate calls `allows_speech(intent)` without ctx: perception and the clock are fixed (no real desktop)."""
    t = time.time()
    with patch.object(I, "sense", lambda: _ctx("boşta")), patch.object(I.time, "time", lambda: t):
        yield


def kapi_soz_secildi():
    _kapi_hazirla("kapi-soz")
    with _kararlar() as k:
        ok1, why1 = I.allows_speech("watch", _ctx("boşta"))
        ok2, _ = I.allows_speech("watch", _ctx("boşta"))
    check(ok1 and "konus:yorum" in why1, f"kapi_soz_secildi: newly fired yorum, arbiter chose konus:yorum: {why1}")
    check(ok2 and len(k) == 1 and k[0]["kaynak"] == "kapi:watch", f"kapi_soz_secildi: second call ready path: {k}")


def kapi_alternatif():
    _kapi_hazirla("kapi-alt")
    _yalniz("hic")
    with _bosaltmalar() as b:
        ok, why = I.allows_speech("watch", _ctx("boşta"))
    check(not ok and "başka bir şey seçti" in why, f"kapi_alternatif: chose something else: {why}")
    check(b == [("yorum", "silent")] and U.level("yorum") > 0.0 and "yorum" not in I._S.ready,
          f"kapi_alternatif: the yorum level dropped by one kismi_tuketim: {b}")


def kapi_mesgul():
    _kapi_hazirla("kapi-mesgul")
    A._UCUS.acquire()
    try:
        with _bosaltmalar() as b:
            ok, why = I.allows_speech("watch", _ctx("boşta"))
    finally:
        A._UCUS.release()
    check(not ok and "karar verilemedi" in why, f"kapi_mesgul: busy arbiter → False: {why}")
    check(b == [] and "yorum" not in I._S.ready,
          "kapi_mesgul: yorum level unchanged, ready cleared (weighed again next time)")


def kapi_hata_firlatmaz():
    class Garip(Exception):
        pass

    for exc in (RuntimeError("boom"), Garip("garip")):
        _kapi_hazirla("kapi-hata")
        def patla(*_a, _e=exc, **_k):
            raise _e

        with patch.object(A, "karar", patla), _bosaltmalar() as b:
            ok, why = I.allows_speech("watch", _ctx("boşta"))
        check(not ok and "karar verilemedi" in why and b == [],
              f"allows_speech never raises ({type(exc).__name__}) → False, no spend: {why}")


def zemin_dolu_hakem_yok():
    _kapi_hazirla("kapi-zemin")
    U.floor_set("eray")
    with _kararlar() as k:
        ok, why = I.allows_speech("watch", _ctx("boşta"))
    check(not ok and k == [], f"zemin_dolu_hakem_yok: floor eray → False, arbiter not asked: {why} {k}")


def kanal_yok():
    _kapi_hazirla("kapi-kanal")
    ok, why = I.allows_speech("bilinmeyen_niyet", _ctx("boşta"))
    check(not ok and "kanal yok" in why, f"unmapped intent → 'kanal yok': {why}")


def kapi_bayrak_kapali():
    _kapi_hazirla("kapi-bayrak")
    ok, _ = I.allows_speech("watch", _ctx("boşta"))
    check(ok and "yorum" in I._S.ready, "kapi_bayrak_kapali: setup — yorum ready")
    with patch.dict(os.environ, {"JARVIS_YASAM_V1": "0"}), _bosaltmalar() as b:
        ok, why = I.allows_speech("watch", _ctx("boşta"))
    check(not ok and "yorum" not in I._S.ready and b == [],
          f"yasam.v1 off with yorum ready → False, ready cleared, no spend: {why}")


def kapi_zemin_alinamadi():
    from core.mind import life, voice_gate as V

    _kapi_hazirla("kapi-claim")
    uretildi = []
    with _kapi_sabit(), patch.object(I, "claim_floor", lambda intent: ""):
        once = U.level("yorum")
        res = V.say("watch", lambda avoid: uretildi.append(1) or "Aa bak şuna!", lambda text: True)
        sonra = U.level("yorum")
    rec = A.son_kararlar(1)
    check(not res.spoken and not uretildi and rec and rec[-1]["secilen"] == "konus:yorum",
          f"claim fails after gate konus:yorum → no speech: {res} {rec}")
    check(abs(sonra - once) < 1e-9 and "yorum" in I._S.ready and life.open_experiences() == []
          and not rec[-1]["kanitli"], "claim fails → level unchanged, ready kept, no experience")


def kapi_sessiz_tek_kismi():
    from core.mind import voice_gate as V

    _kapi_hazirla("kapi-sessiz")
    with _kapi_sabit(), _bosaltmalar() as b:
        res = V.say("watch", lambda avoid: "[SESSIZ]", lambda text: True)
    check(not res.spoken and b == [("yorum", "silent")], f"[SESSIZ] → exactly one kismi_tuketim: {b}")
    check("yorum" not in A._S.bekleyen_soz, "[SESSIZ] → pending speech dropped (no experience)")


def kapi_soylendi_tek_harcama():
    from core.mind import voice_gate as V

    _kapi_hazirla("kapi-soz-kanit")
    with _kapi_sabit(), _bosaltmalar() as b:
        res = V.say("watch", lambda avoid: "Aa, tam son anda yetişti!", lambda text: True)
    check(res.spoken and b == [("yorum", "spoke")], f"spoke → exactly one discharge: {b}")
    rec = A.son_kararlar(1)
    check(rec and rec[-1]["secilen"] == "konus:yorum" and rec[-1]["kanitli"], f"spoke → evidenced decision: {rec}")


def takil_deneyimi():
    """A tick speech option speaks synchronously: the VoiceGate `spoke` evidence arrives before the executor returns
    and still opens the activity's experience (pending speech is registered before the executor runs)."""
    from core.mind import life, voice_gate as V

    _fresh("takil")
    clock = [800_000.0]
    satir = iter(f"Eray, bir bakar mısın, {i}. kez soruyorum!" for i in range(100))
    soylenen = []

    def speak(intent, extra=""):
        r = V.say(intent, lambda avoid: next(satir), lambda text: soylenen.append(text) or True)
        return r.spoken

    I.register(speak=speak)
    with _dunya(clock, activity="boşta", can_roam=False):
        U.feed("seslenme", 1000.0, "çok sıkıldı", now=clock[0])
        for _ in range(60):
            clock[0] += 5.0
            I.tick()
            if soylenen:
                break
        son = A.son_kararlar(4)
        deneyim = life.open_experiences()
    secilen = [r["secilen"] for r in son if r["sonuc"] == "yapildi"]
    check(soylenen and secilen and secilen[-1] == "hobi:erayla_ugrasmak", f"takil chosen and spoken: {son}")
    check([e["anahtar"] for e in deneyim] == ["erayla_ugrasmak"], f"takil spoke → one experience opened: {deneyim}")
    check(not A._S.bekleyen_soz, f"no stale pending speech left: {A._S.bekleyen_soz}")


def _tick_soz_turu(seed, uret, claim=None):
    """seslenme + ic_ses + hareket ripe; speech through the real VoiceGate. Runs ticks until a speech executor calls
    speak; returns (spoken channel, discharges of that tick, roams of that tick, level before/after, ready after)."""
    from core.mind import voice_gate as V

    _fresh(seed)
    clock = [900_000.0]
    roams, kanal = [], []

    def speak(intent, extra=""):
        kanal.append(I.channel_for(intent))
        return V.say(intent, uret, lambda text: True).spoken

    I.register(speak=speak, roam=lambda *a: roams.append(a) or True, think=lambda *a: "")
    yamalar = [patch.object(I, "claim_floor", claim)] if claim is not None else []
    with contextlib.ExitStack() as st, _dunya(clock, activity="boşta", boredom=0.3):
        for y in yamalar:
            st.enter_context(y)
        for ch in ("seslenme", "ic_ses", "hareket"):
            U.feed(ch, 1000.0, "dolu", now=clock[0])
        for _ in range(60):
            clock[0] += 5.0
            seviye = {ch: U.level(ch, now=clock[0]) for ch in ("seslenme", "ic_ses")}
            r0 = len(roams)
            with _bosaltmalar() as b:
                I.tick()
            if kanal:
                ch = kanal[0]
                return ch, b, roams[r0:], seviye[ch], U.level(ch, now=clock[0]), set(I._S.ready)
    return None


def tick_sessiz_tek_kismi():
    """[SESSIZ] on a tick decision: VoiceGate already settled the channel → `bos`, no re-choice, no roam that moment,
    exactly one silent discharge for that channel."""
    denendi = 0
    for sd in range(12):
        out = _tick_soz_turu(f"tick-sessiz-{sd}", lambda avoid: "[SESSIZ]")
        if out is None:
            continue
        denendi += 1
        ch, b, roams, _, _, _ = out
        check([o for c, o in b if c == ch] == ["silent"], f"tick [SESSIZ] → one silent discharge for {ch}: {b}")
        check(roams == [], f"tick [SESSIZ] → no roam in the same moment: {roams} {A.son_kararlar(2)}")
    check(denendi >= 6, f"tick_sessiz_tek_kismi: speech decisions reached in enough seeds: {denendi}/12")


def tick_zemin_alinamadi():
    """Claim failure on a tick decision: refusal → no spend for that channel (only 'blocked'), ready kept, even when
    the arbiter re-chooses another option in the same decision (D8)."""
    denendi = 0
    for sd in range(12):
        out = _tick_soz_turu(f"tick-claim-{sd}", lambda avoid: "Eray, bakar mısın?", claim=lambda intent: "")
        if out is None:
            continue
        denendi += 1
        ch, b, _, once, sonra, ready = out
        check(all(o == "blocked" for c, o in b if c == ch), f"tick claim fails → no spend for {ch}: {b}")
        check(sonra >= once - 1e-9 and ch in ready, f"tick claim fails → {ch} level not spent, ready kept: "
              f"{once} {sonra} {ready}")
    check(denendi >= 6, f"tick_zemin_alinamadi: speech decisions reached in enough seeds: {denendi}/12")


# ---------------------------------------------------------------- kaynak
def kaynak_denetimi():
    src = "\n".join(inspect.getsource(f) for f in (I.tick, I._ripen, I._decide, I._kapida_karar, I._allows_speech,
                                                   I.allows_speech, I._feed_motion, I._triggers))
    check(not re.search(r'allows_speech\("callout"', src), "tick: no fixed-order allows_speech('callout') sequence")
    for tok in ("per_hour", "min_gap", "cooldown", "MAX_", "sleep(", ".hour", "interval"):
        check(tok not in src, f"kaynak_denetimi: no {tok!r} in the Task 5 wiring")
    full = inspect.getsource(I)
    for gone in ("_allows_speech_legacy", "SPEECH_NEED", "INTERRUPTIBILITY", "_speech_desire", "_motion_step"):
        check(gone not in full, f"kaynak_denetimi: {gone} deleted")
    # every non-reactive say() intent maps to a speech urge channel
    intents = set()
    for rel in ("core/watch_react.py", "core/narration.py", "core/interaction_react.py", "core/inner_monologue.py",
                "core/mind/advertisers.py", "core/mind/initiative.py"):
        text = (ROOT / rel).read_text(encoding="utf-8")
        intents |= set(re.findall(r'(?:mind\.say|_say_and_note)\(\s*"([a-z_]+)"', text))
        intents |= set(re.findall(r'(?:perform|_call)\(\s*"speak",\s*"([a-z_]+)"', text))
        intents |= set(re.findall(r'allows_speech\("([a-z_]+)"', text))
    intents |= set(AD.SOZ_NIYET.values())
    check({"watch", "narration", "jealousy", "callout", "inner_monologue", "proposal"} <= intents,
          f"source scan found the spontaneous intents: {sorted(intents)}")
    eksik = sorted(x for x in intents if I.channel_for(x) not in I._DURTU_KANALLARI)
    check(not eksik, f"every non-reactive say() intent maps to a channel: missing {eksik}")
    im = (ROOT / "core/inner_monologue.py").read_text(encoding="utf-8")
    check("recall=think" in im, "inner_monologue registers recall= (hatirla executor)")


# ---------------------------------------------------------------- §2.16 söz = eylem (Eray 2026-11-22)
def _davet_et():
    from soul import self_control

    I.sense()
    return self_control._invite_roam("Eray: biraz dolaş istersen")


def davet_hemen_karar():
    """Accepted invitation → she walks NOW (no 47 s lag), also while Eray watches a video; the recorded outcome is
    exactly what happened (gitti <=> roam queued)."""
    for activity, esik in (("lucy_ile", 7), ("video", 6)):
        gitti = 0
        for sd in range(8):
            _fresh(f"davet-hemen-{activity}-{sd}")
            clock = [700_000.0 + sd * 10_000]
            calls = _kayit(roam=True)
            with _dunya(clock, activity=activity, boredom=0.0):
                out = _davet_et()
            check(out is not None and not out.get("bekliyor"), f"decided at once ({activity}): {out}")
            check((out.get("sonuc") == "gitti") == bool(calls["roam"]),
                  f"words = action ({activity}/{sd}): {out} roam={calls['roam']}")
            gitti += bool(calls["roam"])
        check(gitti >= esik, f"invited while {activity}: walks immediately in >= {esik}/8: {gitti}/8")


def davet_kalirsa_soz_vermez():
    """When she does not go (her body cannot right now / the shell refuses), the brain is told so (she must not
    promise) and nothing walks; when exhausted the outcome still matches the action. Declining stays possible."""
    from core import posture
    from soul import mood

    for sd in range(6):
        _fresh(f"davet-yorgun-{sd}")
        clock = [800_000.0 + sd * 10_000]
        calls = _kayit(roam=True)
        with _dunya(clock, activity="lucy_ile"), \
                patch.object(mood, "emotion_axes", lambda: {"energy": 0.02, "speech_fatigue": 0.97, "playful": 0.0}):
            out = _davet_et()
            satir = I.davet_satiri()
        check((out.get("sonuc") == "gitti") == bool(calls["roam"]), f"tired: words = action {out} {calls['roam']}")
        check(("yürümeye başladın" in satir) == bool(calls["roam"]), f"line matches the action: {satir!r}")
    for durum, kur in (("shell refuses", lambda: _kayit(roam=False)), ("sitting", lambda: _kayit(roam=True))):
        _fresh(f"davet-kalir-{durum}")
        clock = [850_000.0]
        calls = kur()
        with _dunya(clock, activity="lucy_ile"), \
                patch.object(posture, "current", (lambda: "sitting") if durum == "sitting" else posture.current):
            out = _davet_et()
            satir = I.davet_satiri()
            pl = I.prompt_line()
        check(out.get("sonuc") == "kalmadi", f"{durum}: she stays ({out})")
        check("gideceğini söyleme" in satir and satir in pl, f"{durum}: decline reaches the brain: {satir!r}")
        check(not re.search(r"\d", satir), f"number-free line: {satir}")
        if durum == "sitting":
            check(not calls["roam"], "sitting: no walk command at all")
    clock[0] += I.CHAT_RECENT_SEC + 1.0
    with patch.object(I.time, "time", lambda: clock[0]):
        check(I.davet_satiri() == "", "the line is only about the invitation just now")


def davet_mesgulken_sonraki_tick():
    """Single flight busy at invitation time → the invitation waits; the next tick weighs it (kaynak davet:)."""
    _fresh("davet-mesgul")
    clock = [900_000.0]
    calls = _kayit(roam=True)
    with _dunya(clock, activity="lucy_ile"):
        A._UCUS.acquire()
        try:
            out = _davet_et()
        finally:
            A._UCUS.release()
        check(out.get("bekliyor") and not calls["roam"], f"busy → invitation pending: {out}")
        with _kararlar() as k:
            clock[0] += 5.0
            I.tick()
        check(k and k[0]["kaynak"] == "davet:hareket", f"next tick weighs the invitation: {k}")
        check(not I._S.davet.get("bekliyor"), "pending cleared")
    _fresh("davet-bayat")
    with _dunya(clock, activity="lucy_ile"):
        A._UCUS.acquire()
        try:
            _davet_et()
        finally:
            A._UCUS.release()
        with _kararlar() as k:
            clock[0] += I.CHAT_RECENT_SEC + 5.0
            I.tick()
        check(all(c["kaynak"] != "davet:hareket" for c in k), f"stale invitation dropped: {k}")


def _kabuk_yola_cikti(*_a):
    """Fake synchronous shell: resolved the place and set up the walk (real shell reports via `note_walk`)."""
    return {"durum": "yola_cikti"}


def dogrudan_istek():
    """'Sol ekrana geçer misin' (understood as hizli_eylem git): followed through the roam path with the named
    side; refused only with an inner reason (anger/sulk), probabilistically by its strength; never when serious."""
    _fresh("istek")
    clock = [950_000.0]
    calls = _kayit(roam=_kabuk_yola_cikti)
    with _dunya(clock, activity="video"):
        ok, why = I.move_on_request("sol_ekran")
        yer = calls["roam"][-1][0] if calls["roam"] else {}
        check(ok and yer.get("niyet") == "kesif" and yer.get("ekran") == "sol" and yer.get("istek"),
              f"direct ask walks to the named side: {ok} {why} {calls['roam']}")
        ok, _ = I.move_on_request("bos_yer")
        check(ok and "ekran" not in calls["roam"][-1][0], "bos_yer: plain exploration target")
        check(I.move_on_request("mars")[0] is False, "unknown place: nothing")
        rng = random.Random("istek-sakin")
        n = sum(I.move_on_request("sag_ekran", rng=rng)[0] for _ in range(40))
        check(n == 40, f"no inner reason → always followed: {n}/40")
        with patch.object(I, "_ret_istegi", lambda: (0.8, "Eray'a küstün")):
            rng = random.Random("istek-kus")
            sonuc = [I.move_on_request("sag_ekran", rng=rng) for _ in range(60)]
            ret = [w for ok, w in sonuc if not ok]
            check(0 < len(ret) < 60 and all("küstün" in w for w in ret), f"sulking: some refusals with reason {len(ret)}")
            rng = random.Random("istek-ciddi")
            check(all(I.move_on_request("sag_ekran", ciddi=True, rng=rng)[0] for _ in range(40)),
                  "serious ask is never refused")
    from soul import mood
    with patch.object(mood, "is_sulking", lambda: True), patch.object(mood, "kus_level", lambda now=None: 0.6), \
            patch.object(mood, "emotion_axes", lambda: {"anger": 0.1, "hurt": 0.2}):
        guc, neden = I._ret_istegi()
    check(guc == 0.6 and "küs" in neden, f"sulk reason from the C3 authority: {guc} {neden}")
    with patch.object(mood, "is_sulking", lambda: False), patch.object(mood, "emotion_axes", lambda: {"anger": 0.1}):
        check(I._ret_istegi() == (0.0, ""), "mild feelings: no reason to refuse")
    from core import posture
    with patch.object(posture, "current", lambda: "sitting"):
        ok, why = I.move_on_request("sol_ekran")
    check(not ok and "ayakta" in why, f"sitting: honest failure ({why})")


def dogrudan_istek_anlamadan():
    """The understanding output (fake model JSON) drives it: git → decide_turn 'hizli' → run_quick walks; the
    invalid place is rejected by the schema; ciddi is passed through. No keyword path."""
    import json

    from core.understanding import schema, turn

    def anlam(nesne="sol_ekran", ciddi=False):
        return schema.parse(json.dumps({"kime": "lucy", "anlam": "Eray sol ekrana geçmemi istiyor", "guven": 0.9,
                                        "hizli_eylem": [{"ad": "git", "nesne": nesne}], "ciddi": ciddi,
                                        "cevap_gerekir": True}))
    check(anlam("mars") is None, "schema: unknown git place → invalid output (no invented action)")
    a = anlam()
    check(a is not None and a.hizli_eylem[0].ad == "git", "schema: git sol_ekran parsed")
    _fresh("istek-anlam")
    clock = [960_000.0]
    calls = _kayit(roam=_kabuk_yola_cikti)
    with _dunya(clock, activity="lucy_ile"):
        check(turn.decide_turn(a) == "hizli", f"direct ask is a quick action: {turn.decide_turn(a)}")
        done = turn.run_quick(a)
        check(done and done[0]["ok"] and calls["roam"], f"run_quick walks: {done}")
        seen = []
        with patch.object(I, "move_on_request", lambda h, ciddi=False, rng=None: seen.append(ciddi) or (True, "")):
            turn.run_quick(anlam(ciddi=True))
        check(seen == [True], f"ciddi reaches the body decision: {seen}")
    params = set(inspect.signature(I.move_on_request).parameters) | set(inspect.signature(I._ret_istegi).parameters)
    check(params == {"hedef", "ciddi", "rng"}, f"the move decision never sees Eray's words (no keyword path): {params}")


def istek_durust_sonuc():
    """The direct ask reports the shell's REAL outcome: no monitor on that side → honest failure with the reason;
    shell silent → not a success; asynchronous report (GUI thread) → success; arrival only when the shell verified
    it (`vardi`), and the consciousness line says exactly that. A report for another request is ignored."""
    import threading

    _fresh("istek-sonuc")
    clock = [970_000.0]
    _kayit(roam=lambda *_a: {"durum": "yer_yok", "neden": "sağında başka bir ekran yoktu"})
    with _dunya(clock, activity="lucy_ile"):
        ok, why = I.move_on_request("sag_ekran")
        check(not ok and "sağında başka bir ekran yoktu" in why, f"no monitor there → honest failure: {why}")
        satir = I.yuruyus_satiri()
        check("gidemedin" in satir and "söyleme" in satir and satir in I.prompt_line(),
              f"the brain is told she did not go: {satir!r}")
    _fresh("istek-sessiz")
    _kayit(roam=True)
    with _dunya(clock, activity="lucy_ile"), patch.object(I, "YURUYUS_BEKLE_SN", 0.05):
        ok, why = I.move_on_request("sol_ekran")
    check(not ok and "bildirmedi" in why, f"shell silent → not claimed as success: {why}")
    _fresh("istek-async")
    clock = [980_000.0]

    def kabuk(yer):
        threading.Timer(0.02, lambda: I.note_walk(yer["istek"], "yola_cikti")).start()   # GUI thread, a frame later
        return True

    _kayit(roam=kabuk)
    with _dunya(clock, activity="lucy_ile"):
        ok, why = I.move_on_request("sol_ekran")
        check(ok and "henüz varmadın" in why, f"asynchronous shell report → started, not arrived: {why}")
        check("henüz varmadın" in I.yuruyus_satiri(), f"line: {I.yuruyus_satiri()!r}")
        rid = I._S.yuruyus["id"]
        I.note_walk("baska-istek", "vardi")
        check(I._S.yuruyus["durum"] == "yola_cikti", "another request's report is ignored")
        I.note_walk(rid, "vardi")
        satir = I.yuruyus_satiri()
        check("vardın" in satir and "Eray'ın isteğiyle" in satir and not re.search(r"\d", satir),
              f"verified arrival reaches the brain: {satir!r}")
        try:
            I.note_walk(rid, "belki")
            check(False, "unknown outcome must raise")
        except ValueError:
            check(True, "unknown outcome rejected")
        clock[0] += I.CHAT_RECENT_SEC + 1.0
        check(I.yuruyus_satiri() == "", "only about the walk just now")


def davet_yorgun_kalabilir():
    """Eray §2.16: declining an invitation by her own wish is normal. Invited + exhausted (energy ~0.05) → she stays
    in a substantial share of seeds; invited + rested → mostly walks; invited while sulking → stays; a direct ask
    while exhausted is still followed (asks stay strong). Words always match the action."""
    from soul import mood

    def davet(seed, energy, empty, sulk=False):
        _fresh(seed)
        clock = [1_100_000.0]
        calls = _kayit(roam=True)
        ax = {"energy": energy, "speech_fatigue": 0.2, "playful": 0.1}
        with _dunya(clock, activity="lucy_ile", empty=empty), patch.object(mood, "emotion_axes", lambda: ax), \
                patch.object(mood, "is_sulking", lambda: sulk), \
                patch.object(mood, "kus_level", lambda now=None: 0.7 if sulk else 0.0):
            out = _davet_et()
        check((out.get("sonuc") == "gitti") == bool(calls["roam"]), f"words = action {seed}: {out}")
        return out.get("sonuc") != "gitti"

    n = 30
    yorgun = sum(davet(f"yorgun-{sd}", 0.04 + 0.02 * (sd % 3) / 2, empty=bool(sd % 2)) for sd in range(n))
    dinc = sum(davet(f"dinc-{sd}", 0.75, empty=bool(sd % 2)) for sd in range(n))
    kus = sum(davet(f"kus-{sd}", 0.75, empty=bool(sd % 2), sulk=True) for sd in range(10))
    print(f"  invited: exhausted stays {yorgun}/{n}, rested stays {dinc}/{n}, sulking stays {kus}/10")
    check(yorgun >= n * 0.3, f"exhausted + invited: stays in a substantial share ({yorgun}/{n})")
    check(yorgun < n, f"exhausted + invited: still sometimes goes ({yorgun}/{n})")
    check(dinc <= n * 0.1, f"rested + invited: mostly walks ({dinc}/{n} stay)")
    check(kus >= 8, f"sulking: the invitation does not pull her ({kus}/10 stay)")
    _fresh("yorgun-istek")
    clock = [1_200_000.0]
    _kayit(roam=_kabuk_yola_cikti)
    with _dunya(clock, activity="lucy_ile"), \
            patch.object(mood, "emotion_axes", lambda: {"energy": 0.03, "speech_fatigue": 0.9}):
        rng = random.Random("yorgun-istek")
        check(all(I.move_on_request("sol_ekran", rng=rng)[0] for _ in range(20)),
              "direct ask while exhausted: still followed (only feelings refuse)")


def kendi_sozu_baglanir():
    """Own promise (§2.16): Lucy declares her own body move with a will tag at the end of her chat reply
    (`[yuru: hedef]`, her own structured output; no extra model call). The tag binds a real walk and is never spoken
    or shown; a reply without the tag makes no model call and no walk. Already walked this turn → no second walk;
    cannot go → the consciousness line retracts it; body cannot move → nothing, and the tag is not taught."""
    from core import llm_gateway
    from core.mind import will
    from core.turn import speech

    check(I.walk_tag("Bir tur atayım o zaman. [yuru: bos_yer]") == "bos_yer", "tag: valid target")
    check(I.walk_tag("Geçiyorum! [yürü: sol_ekran]") == "sol_ekran", "tag: Turkish spelling accepted")
    check(I.walk_tag("Hadi. [yuru: mars]") == "" and I.walk_tag("Bir tur atayım.") == "", "tag: invented/none → ''")
    spoken_samples = ("Bir tur atayım o zaman. [yuru: bos_yer]", "Sol ekrana geçiyorum. [yuru: sol_ekran",
                      "Tamam! [tavir: gecistirme] [yuru: sag_ekran]")
    for s in spoken_samples:
        clean = will.strip_tags(s)
        check("yuru" not in clean and "[" not in clean and clean, f"tag stripped from panel/memory/voice: {clean!r}")
        check(speech.split_will_tags(s)[0] == clean, "split_will_tags hides it too")
    check(will.TAG_OPEN_RE.search("Geçiyorum. [yürü: sol_ekran]"), "stream muter sees the tag (never voiced)")
    spoken = []
    mute = speech._wrap_directives(spoken.append)
    for part in ("Bir tur atayım o zaman.", " [yuru: bos_yer]"):
        mute(part)
    check(spoken == ["Bir tur atayım o zaman."], f"tag never spoken: {spoken}")

    model_calls = []

    def no_model(*a, **k):
        model_calls.append(a)
        raise AssertionError("own promise must not call a model")

    _fresh("kendi-sozu")
    clock = [1_300_000.0]
    calls = _kayit(roam=_kabuk_yola_cikti)
    with _dunya(clock, activity="lucy_ile"), patch.object(I, "_yasam_acik", lambda: True), \
            patch.object(llm_gateway, "create", no_model):
        check(I.YURU_SATIRI in I.prompt_line() and "[yuru:" in I.YURU_SATIRI, "taught while the body can walk")
        I.note_user_chat()
        clock[0] += 3.0
        ok0, why0 = I.bind_own_words("Bir tur atayım o zaman.")
        check(not ok0 and not calls["roam"], f"no tag → no walk: {why0}")
        bg = []
        with patch.object(I, "_run_bg", lambda fn, name: bg.append(name)):
            speech.remember_reply("Bir tur atayım o zaman.", raw="Bir tur atayım o zaman.")
        check(not bg, "reply without tag → nothing dispatched")
        with patch.object(I, "_run_bg", lambda fn, name: (bg.append(name), fn())):
            speech.remember_reply("Bir tur atayım o zaman.", raw="Bir tur atayım o zaman. [yuru: bos_yer]")
        check(bg == ["kendi-sozu"] and len(calls["roam"]) == 1 and calls["roam"][0][0].get("istek"),
              f"fake brain reply with tag → walk requested: {bg} {calls['roam']}")
        check("kendin söylediğin gibi" in I.yuruyus_satiri(), f"line: {I.yuruyus_satiri()!r}")
        ok2, why2 = I.bind_own_words("Geliyorum! [yuru: bos_yer]")
        check(not ok2 and len(calls["roam"]) == 1, f"already walked this turn → no second walk: {why2}")
        clock[0] += 5.0
        I.note_user_chat()
        clock[0] += 2.0
        ok3, _ = I.bind_own_words("Belki sonra gezerim.")
        check(not ok3 and len(calls["roam"]) == 1, "no tag (a later plan) → no walk")
        _davet_et()
        clock[0] += 1.0
        before = len(calls["roam"])
        I.bind_own_words("Tamam, bir tur atayım. [yuru: bos_yer]")
        check(len(calls["roam"]) == before, "invitation already walked her → no double walk")
    check(not model_calls, "no model call at all for own promises")
    _fresh("kendi-sozu-gidemez")
    clock = [1_400_000.0]
    _kayit(roam=lambda *_a: {"durum": "yer_yok", "neden": "solunda başka bir ekran yoktu"})
    with _dunya(clock, activity="lucy_ile"), patch.object(I, "_yasam_acik", lambda: True):
        I.note_user_chat()
        clock[0] += 2.0
        ok, why = I.bind_own_words("Sol ekrana geçiyorum. [yuru: sol_ekran]")
        satir = I.yuruyus_satiri()
        check(not ok and "gidemedin" in satir and "söyleme" in satir and satir in I.prompt_line(),
              f"cannot go → retracted in her consciousness: {satir!r}")
    from core import posture
    _fresh("kendi-sozu-oturuyor")
    clock = [1_500_000.0]
    calls = _kayit(roam=_kabuk_yola_cikti)
    with _dunya(clock, activity="lucy_ile"), patch.object(I, "_yasam_acik", lambda: True), \
            patch.object(posture, "current", lambda: "sitting"):
        I.bind_own_words("Bir tur atayım. [yuru: bos_yer]")
        check(I.YURU_SATIRI not in I.prompt_line(), "body cannot walk → tag not taught")
    check(not calls["roam"], "body cannot move → no walk")
    check(not I.YURU_SATIRI.count("{") and not re.search(r"\d", I.YURU_SATIRI), "teaching line is static text")
    params = set(inspect.signature(I.bind_own_words).parameters)
    check(params == {"text", "now"}, f"bind_own_words: reads only her own tag: {params}")


def yuru_kurali_istek():
    """y1-final ask_move_serious: anlama yarım kaldı, Lucy "Sağa geçiyorum" dedi ama etiketi yazmadı → kıpırdamadı.
    Kural (sabit metin) yürüyebilirken bilinç bloğunda; Eray'ın isteğini kabul eden cevabı da kapsar; sahte beyin
    etiketli cevabı yürür, etiketsizi yürümez."""
    from core.turn import speech

    _fresh("yuru-kurali-istek")
    clock = [1_600_000.0]
    calls = _kayit(roam=_kabuk_yola_cikti)
    with _dunya(clock, activity="lucy_ile"), patch.object(I, "_yasam_acik", lambda: True):
        line = I.prompt_line()
        check(I.YURU_SATIRI in line, "rule taught while she can walk")
        check("Eray'ın isteğini kabul ederek" in I.YURU_SATIRI, "rule covers accepting Eray's move request")
        check("[yuru: sag_ekran]" in I.YURU_SATIRI and "kıpırdamaz" in I.YURU_SATIRI,
              "one example + a spoken promise without the tag will not happen")
        I.note_user_chat()
        clock[0] += 2.0
        bg = []
        with patch.object(I, "_run_bg", lambda fn, name: (bg.append(name), fn())):
            speech.remember_reply("Neyse, ciddisin madem. Sağa geçiyorum.",
                                  raw="Neyse, ciddisin madem. Sağa geçiyorum.")
            check(not bg and not calls["roam"], "fake brain: promise without tag → no walk (the failure mode)")
            speech.remember_reply("Neyse, ciddisin madem. Sağa geçiyorum.",
                                  raw="Neyse, ciddisin madem. Sağa geçiyorum. [yuru: sag_ekran]")
        check(bg == ["kendi-sozu"] and len(calls["roam"]) == 1, f"fake brain: tagged accept → walk: {calls['roam']}")


def degisiklik_karsiligi_davet():
    """mind/turn_control._reply_if_only_change (live-voice path) sees the invitation outcome: a declined invitation
    is in the prompt (she must not promise to go there either)."""
    from types import SimpleNamespace as NS

    from core import live_voice
    from mind import turn_control as TC

    _fresh("degisiklik")
    clock = [1_700_000.0]
    _kayit(roam=False)
    istem = []
    anlam = NS(hedefler=[], netlestir="", hizli_eylem=[], bekleyen_sorular=[], anlam="Eray gezinebileceğimi söyledi")
    with _dunya(clock, activity="lucy_ile"), \
            patch.object(live_voice, "generate_live_reaction", lambda p, fallback="": istem.append(p) or "Hı hı."), \
            patch.object(TC, "send_chat", lambda *a, **k: None), patch.object(TC, "set_chat_hold", lambda *a, **k: None):
        _davet_et()
        check(I._S.davet.get("sonuc") == "kalmadi", "shell refused → she stayed")
        check(TC._reply_if_only_change(anlam, "gezinebilirsin", None, applied=["gezinme izni"]), "only-change reply")
        satir = I.davet_satiri()
    check(istem and satir and satir in istem[-1] and "gideceğini söyleme" in istem[-1],
          f"declined invitation reaches the live-voice prompt: {istem[-1] if istem else ''!r}")


def main():
    t0 = time.time()
    for fn in (tick_tek_karar, tick_bos, tetik_dusunce_paralel, tek_an_tek_dusunce, seslenme_yan_etkileri, gezinme_hakemden,
               oneri_bos_gez_ayni_tick, davet_gezinir, hareket_altin, anlatim_denenir, sohbet_bitti_kipirdanir,
               ilginc_an_yalniz_beden, kendi_isi_ve_bitis, varlik_olayi, kapi_soz_secildi, kapi_alternatif,
               kapi_mesgul, kapi_hata_firlatmaz, zemin_dolu_hakem_yok, kanal_yok, kapi_bayrak_kapali,
               kapi_zemin_alinamadi, kapi_sessiz_tek_kismi, kapi_soylendi_tek_harcama, takil_deneyimi,
               tick_sessiz_tek_kismi, tick_zemin_alinamadi,
               bayrak_kapali_sessiz, kaynak_denetimi, davet_hemen_karar, davet_kalirsa_soz_vermez,
               davet_mesgulken_sonraki_tick, dogrudan_istek, dogrudan_istek_anlamadan,
               istek_durust_sonuc, davet_yorgun_kalabilir, kendi_sozu_baglanir, yuru_kurali_istek,
               degisiklik_karsiligi_davet):
        print(f"- {fn.__name__}")
        fn()
    _guard()
    check((ROOT / "data" / "life.json").exists() == LIFE_EXISTED, "real data/life.json untouched (stores under temp)")
    print(f"arbiter_initiative_test: {PASS} checks PASS ({time.time() - t0:.1f} s)")


if __name__ == "__main__":
    random.seed(0)
    main()
