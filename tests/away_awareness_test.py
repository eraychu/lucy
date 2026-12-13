"""Away = no model spend, a return needs evidence, an unheard line is a fact, she knows what she did while he was away
(2026-11-30, after a night with Eray away ~17 h; `logs/system.log` 10:48-14:37).

A  `presence.away_model_calls` (default off) is the ONE switch: while presence is `away` the life loop (`yasam`) and the
   acquaintance evaluation (`tanima`) make no model call; her body's own gesture pull (local) and anything Eray causes
   (a poke / invitation / his chat ending) are not held back; switched on, everything runs as before.
B  A return needs evidence: one keyboard/mouse blip after a long absence neither flips `away -> present`, nor publishes
   the event, nor builds the return report; input that continues (or his voice) does.
C  A reminder spoken and followed by no sign of him (then presence falls to `away`) becomes a fact for his next confirmed
   return; a sign after the line (input, voice, a turn) means he was there: no record.
D  On a return her prompt carries TRUE facts about the absence: how long, that her process stayed up, whether she
   really was in sleep mode and for how long (and "not asleep" when she was not), what her mind did (or that it did
   nothing), what the journal recorded. The Haiku `live` lane reads the same lines.
E  What was already told, or whose job is settled, is not weighed or offered again in the next return report.

No network: fake model, fake speaker / scheduler, temp data dirs, no input devices.
"""
import json
import os
import sys
import tempfile
import time
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import config.settings  # noqa: E402,F401  (.env loads first; env below is written after it)

TMP = Path(tempfile.mkdtemp(prefix="away_awareness_"))
for _k, _n in (("JARVIS_LOG_DIR", "logs"), ("JARVIS_WILL_FILE", "will.json"), ("JARVIS_RAPPORT_FILE", "rapport.json"),
               ("JARVIS_COMMITMENTS_FILE", "commitments.json"), ("JARVIS_ACTIVITY_FILE", "activity.json"),
               ("JARVIS_LIFE_FILE", "life.json"), ("JARVIS_ABSENCE_FILE", "absence.json"),
               ("JARVIS_MISSIONS_DIR", "missions"), ("JARVIS_LUCY_ALAN_DIR", "alan")):
    os.environ[_k] = str(TMP / _n)
os.environ["JARVIS_LUCY_ALAN_INDEX"] = str(TMP / "idx" / "alan_index.json")
os.environ.pop("JARVIS_AWAY_MODEL_CALLS", None)

from core import bus, config, listening  # noqa: E402
from core import presence as P  # noqa: E402
from core.mind import self_loop as SL  # noqa: E402
from core.presence import absence as A  # noqa: E402

PASS = 0
T0 = 1795900000.0
FIXED = {"ekran": lambda: ("youtube", "oynuyor"), "is": lambda: (), "haber": lambda: (),
         "duygu": lambda: "happy", "defter": lambda: "x", "beden": lambda: "standing|"}
GECMIS = {k: (lambda: "h") for k in ("g_sozler", "g_beden", "g_bekleyen", "g_sonuclar")}
R = {**FIXED, **GECMIS}
SECTIONS = {k: (lambda an, k=k: f"{k} bölümü") for k, _t, _f in SL.BOLUMLER}
DONE: list = []


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def _an(**kw):
    base = dict(id="a1", t=T0, olaylar=(), durtuler=frozenset(), ayrinti=(), varlik="present", uzaktan=False,
                eray_etkinlik="video", eray_tonu="", since_chat=4000.0, sikilma=0.1, enerji=0.7)
    base.update(kw)
    return SL.An(**base)


def _kayit(k, an):
    DONE.append((k.tur, k.jest, an.id))
    return {"durum": "yapildi", "neden": ""}


class _Model:
    def __init__(self, answer='{"karar": "hic", "neden": "gerek yok"}'):
        self.answer, self.calls = answer, []

    def __call__(self, msgs):
        self.calls.append(msgs)
        return self.answer, {"prompt_tokens": 100, "completion_tokens": 20}, "claude-sonnet-5-5"


def _fresh_loop(model, yerlesme=None):
    SL.reset_for_tests()
    DONE.clear()
    log = TMP / f"journal_{uuid.uuid4().hex}.jsonl"
    SL.install_for_tests(llm=model, log_path=log, kaynaklar=SECTIONS, yurutucu=_kayit, tohum=1, yerlesme=yerlesme)
    return log


def _reset_all() -> None:
    P.reset_for_tests()
    A.reset_for_tests()
    A._RUNNER = lambda fn: fn()      # the return report runs inline (no thread)
    A.set_decider(None)
    A.set_told_checker(None)
    listening.reset_for_tests()
    try:
        os.unlink(os.environ["JARVIS_ABSENCE_FILE"])
    except OSError:
        pass


# ================================================================== A
def switch_default_off():
    check(config.get("presence.away_model_calls") is False, "default: no background model calls while away")
    check(config.source("presence.away_model_calls") == "default", "nothing in this environment flips it")


def switch_semantics():
    P.reset_for_tests()
    check(not P.away_calls_blocked(), "present: nothing blocked")
    P.observe(900.0, now=1000.0)
    check(P.state() == "away" and P.away_calls_blocked(), "away + switch off: blocked")
    check(P.away_calls_blocked("away") and not P.away_calls_blocked("present") and not P.away_calls_blocked("idle"),
          "a moment's own state decides when it is given (the life loop's snapshot)")
    with patch.dict(os.environ, {"JARVIS_AWAY_MODEL_CALLS": "1"}):
        check(not P.away_calls_blocked(), "switch on: nothing blocked (re-opening is one switch)")
    with patch.object(P, "_enabled", lambda: False):
        check(not P.away_calls_blocked(), "presence authority off: nothing can claim he is away")
    P.reset_for_tests()


def life_loop_makes_no_call_while_away():
    m = _Model()
    log = _fresh_loop(m)
    r = SL.isle(_an(id="p1", olaylar=("sohbet_bitti",)), okuyucular=R)
    check(r["cagri"] and len(m.calls) == 1, "present: the first look reaches the model as before")
    n = len(m.calls)
    r = SL.isle(_an(id="a1", t=T0 + 30, varlik="away", olaylar=("sikilma",)), okuyucular=R)
    check(not r["cagri"] and r["kapi"] == "uzakta" and len(m.calls) == n, f"away: no call ({r['kapi']})")
    r = SL.isle(_an(id="a2", t=T0 + 60, varlik="away", olaylar=("etkinlik_degisti", "duygu")), okuyucular=R)
    check(not r["cagri"] and len(m.calls) == n, "away: soft wakes reach no model either")
    # her body's own pull to move is local (no model): it stays
    with patch("core.mind.gesture.pick_for_urge", lambda *a, **k: "wave"):
        r = SL.isle(_an(id="a3", t=T0 + 90, varlik="away", olaylar=("durtu",), durtuler=frozenset({"jest"}),
                        duzey=(("jest", 0.9),)), okuyucular=R)
    check(r["kapi"] == "jest_yerel" and not r["cagri"] and DONE and DONE[-1][0] == "jest" and len(m.calls) == n,
          f"a local gesture still plays while he is away: {r['kapi']}")
    # something HE caused is never held back (a poke from his phone)
    r = SL.isle(_an(id="a4", t=T0 + 120, varlik="away", olaylar=("durtme",), ayrinti=("Eray seni telefondan dürttü",)),
                okuyucular=R)
    check(r["cagri"] and len(m.calls) == n + 1, "his poke reaches the model even while he is away")
    # the switch on = the old behaviour
    with patch.dict(os.environ, {"JARVIS_AWAY_MODEL_CALLS": "1"}):
        r = SL.isle(_an(id="a5", t=T0 + 150, varlik="away", olaylar=("sikilma",), ayrinti=("x",)), okuyucular=R)
    check(r["cagri"] and len(m.calls) == n + 2, "switch on: she looks while he is away again")
    recs = [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()]
    check(any(x.get("kapi") == "uzakta" for x in recs), "the held look is in the journal as 'uzakta' (not a silent drop)")
    SL.reset_for_tests()


def away_wake_reaches_no_queue():
    m = _Model()
    _fresh_loop(m, yerlesme=0.05)
    with patch.object(P, "is_away", lambda: True), patch.object(P, "state", lambda: "away"), \
            patch.object(P, "remote_reachable", lambda: False):
        SL.uyandir("sikilma")
        SL.uyandir("duygu")
        time.sleep(0.3)
        check(len(SL._S["kuyruk"]) == 0 and SL._S["thread"] is None and not m.calls,
              "away, switch off: her own wakes queue nothing and start no thread")
        SL.uyandir("durtme", "Eray seni telefondan dürttü")   # his poke: queued
        deadline = time.time() + 12
        while time.time() < deadline and not m.calls:
            time.sleep(0.05)
    check(len(m.calls) == 1, "his poke wakes her even while he is away")
    SL.reset_for_tests()


# ================================================================== B
def blip_is_not_a_return():
    m = P.PresenceMachine(since=0.0)
    m.observe(10.0, 5.0)
    check(m.observe(700.0, 690.0) == "away", "setup: away")
    t = 50_000.0   # 790 minutes later
    check(m.observe(t, 1.0) is None and m.state == "away", "ONE input blip is not a return")
    check(m.blip_note and "dönüş sayılmadı" in m.blip_note, f"the ignored blip is noted for the log: {m.blip_note}")
    for dt in (3.0, 60.0, 120.0, 200.0, 400.0):   # the blip ages through the 'idle' range: still away
        check(m.observe(t + dt, 1.0 + dt) is None and m.state == "away", f"+{dt:.0f}s: still away (no idle flip)")
    check(m.away_started == 10.0, "the absence is one absence (counted from his last real input)")
    # input that continues IS a return
    m2 = P.PresenceMachine(since=0.0)
    m2.observe(10.0, 5.0)
    m2.observe(700.0, 690.0)
    check(m2.observe(1000.0, 0.5) is None, "first input of a run")
    check(m2.observe(1008.0, 0.5) is None and m2.state == "away", "8 s of input is not enough yet")
    check(m2.observe(1016.0, 0.5) == "present", "input that continued RETURN_SPAN_SEC is a return")
    check(m2.last_return["away_minutes"] > 15, f"the absence length is kept: {m2.last_return}")
    # a gap breaks the run
    m3 = P.PresenceMachine(since=0.0)
    m3.observe(10.0, 5.0)
    m3.observe(700.0, 690.0)
    m3.observe(1000.0, 0.5)
    m3.observe(1100.0, 0.5)    # 100 s later: a new run, not a continuation
    check(m3.observe(1108.0, 0.5) is None and m3.state == "away", "two blips minutes apart are not one run of input")
    # his voice needs no span
    m4 = P.PresenceMachine(since=0.0)
    m4.observe(10.0, 5.0)
    m4.observe(700.0, 690.0)
    m4.note_voice(5000.0)
    check(m4.observe(5000.0, 0.0) == "present", "words heard through the microphone are proof on their own")
    # media-idle (no input at all) is no claim of a return; a blip afterwards still is not one
    m5 = P.PresenceMachine(since=0.0)
    m5.observe(10.0, 5.0)
    m5.observe(700.0, 690.0)
    check(m5.observe(900.0, 890.0, media_audio=0.05) == "idle", "music with no input: idle, as before")
    check(m5.observe(2000.0, 0.5) is None and m5.state == "idle", "idle after an absence: a blip is not a return either")
    m5.observe(2008.0, 0.5)
    check(m5.observe(2016.0, 0.5) == "present", "continuing input ends it")
    # present <-> idle ordinary life is untouched
    m6 = P.PresenceMachine(since=0.0)
    check(m6.observe(10.0, 5.0) is None and m6.observe(200.0, 190.0) == "idle" and m6.observe(205.0, 1.0) == "present",
          "idle -> present on any input (no absence in progress)")


def blip_builds_no_report_and_publishes_nothing():
    _reset_all()
    events, called = [], []
    sub = lambda **p: events.append((p.get("old"), p.get("new")))  # noqa: E731
    bus.subscribe(bus.PRESENCE_CHANGED, sub, module="away_awareness_test")
    A.set_decider(lambda items: called.append([i["id"] for i in items]) or {"kararlar": []})
    t = time.time()
    P.observe(1000.0, now=t - 900.0)
    check(P.state() == "away", "setup: away")
    A.record("olay", "yokken bir şey oldu")
    events.clear()
    P.observe(1.0, now=t)          # the stray input event of 10:48
    P.observe(1.0, now=t + 60.0)
    check(P.state() == "away" and events == [] and called == [], f"no event, no report on a blip: {events} {called}")
    check(not P.audible_ok()[0], "she still does not speak into the empty room")
    P.observe(0.5, now=t + 100.0)
    P.observe(0.5, now=t + 108.0)
    P.observe(0.5, now=t + 116.0)
    check(P.state() == "present" and ("away", "present") in events, f"continuing input: the return event: {events}")
    check(len(called) == 1, "the return report is built once, on the confirmed return")
    A.set_decider(None)
    _reset_all()


# ================================================================== C
class _Sched:
    def __init__(self):
        self.alerts, self.acked, self.released = [], [], []

    def pop_alerts(self):
        out, self.alerts = self.alerts, []
        return out

    def ack_alerts(self, ids):
        self.acked.extend(ids)

    def release_alerts(self, ids):
        self.released.extend(ids)


class _Tasks:
    def pop_notifications(self):
        return []

    def pop_approval(self):
        return None

    def cancel(self, tid):
        return True


class _Speaker:
    def __init__(self):
        self.said = []

    def is_speaking(self):
        return False

    def speak(self, text, block=False, interrupt=False):
        self.said.append(text)
        return True


class _Listener:
    def is_user_speaking(self):
        return False


def _say_reminder(text="su iç", rid=1):
    from mind import bg_events as BG

    BG._READY.clear()
    BG._DEFERRED_SPEECH.clear()
    j = SimpleNamespace(scheduler=_Sched(), tasks=_Tasks(),
                        summarize_for_speech=lambda c, instruction=None, fallback=None: f"Eray, {c}")
    j.scheduler.alerts = [{"id": rid, "message": text, "late": False}]
    sp = _Speaker()
    BG._drain_bg_events(j, speaker=sp, listener=_Listener(), async_render=False)
    return sp, j


def reminder_said_to_nobody_is_a_fact():
    _reset_all()
    t = time.time()
    P.observe(2.0, now=t)                       # the blip's input, just before the line
    sp, j = _say_reminder()
    check(sp.said == ["Eray, su iç"] and j.scheduler.acked == [1], "the reminder was delivered and acked (as before)")
    check(len(A._SAID) == 1, "the line waits for a sign of him")
    P.observe(600.0, now=t + 600.0)             # nobody came: presence falls to away
    check(P.state() == "away" and A._SAID == [], "settled when presence fell away")
    recs = [r for r in A.recent() if r["tur"] == "duyulmadi"]
    check(len(recs) == 1 and "su iç" in recs[0]["ozet"] and "hiçbir işaret yok" in recs[0]["ozet"],
          f"recorded as said-but-apparently-not-heard: {recs}")
    check(any("söylendi" in k for k in recs[0]["kanit"]), "evidence line: when it was said")
    # his next CONFIRMED return carries it; she decides what to do (no timer, no counter, no canned line)
    seen = []
    A.set_decider(lambda items: seen.append([i["tur"] for i in items]) or {"kararlar": []})
    t2 = t + 700.0
    P.observe(0.5, now=t2)
    check(P.state() == "away" and not seen, "(a single blip builds nothing)")
    P.observe(0.5, now=t2 + 8.0)
    P.observe(0.5, now=t2 + 16.0)
    check(P.state() == "present" and seen and "duyulmadi" in seen[-1], f"in the return report: {seen}")
    rec = [r for r in A.recent() if r["tur"] == "duyulmadi"][0]
    check(rec["rapor"].get("karar") == "anlat", "it is for her to say again (he asked for the reminder himself)")
    lines = A.prompt_lines()
    check("su iç" in lines and "duymadığı söz" in lines and "hiçbir işaret yok" in lines,
          f"her prompt carries the fact, in data form: {lines[:300]}")
    A.set_decider(None)
    _reset_all()


def sign_after_the_line_means_he_was_there():
    for how in ("input", "voice", "turn", "phone"):
        _reset_all()
        t = time.time()
        P.observe(2.0, now=t)
        _say_reminder()
        time.sleep(0.02)
        if how == "input":
            P.observe(0.2, now=time.time() + 3.0)
        elif how == "voice":
            P.note_voice(now=time.time() + 3.0)
        elif how == "turn":
            bus.publish(bus.USER_ACTIVITY, text="tamam")
        else:
            P.note_remote("tamam", now=time.time() + 3.0)
        P.observe(900.0, now=t + 1500.0)
        check(P.state() == "away" and not [r for r in A.recent() if r["tur"] == "duyulmadi"],
              f"a sign ({how}) after the line: he was there, no record")
    _reset_all()


def reminder_path_is_wired_and_flagged():
    from mind import bg_events as BG

    _reset_all()
    seen = []
    with patch.object(A, "note_said", lambda text, kind="hatirlatma", now=None: seen.append((text, kind))):
        _say_reminder("ilaç", rid=5)
    check(seen == [("Eray, ilaç", "hatirlatma")], f"the drain notes what was said: {seen}")
    seen.clear()
    with patch.object(A, "note_said", lambda *a, **k: seen.append(a)), patch.object(BG, "_donus_raporu", lambda: False):
        _say_reminder("ilaç", rid=6)
    check(not seen, "flag off: old path, nothing noted")
    # an item that is NOT a reminder (a plain note) is not tracked
    _reset_all()
    from mind import bg_events as BG2

    j = SimpleNamespace(scheduler=_Sched(), tasks=_Tasks(), summarize_for_speech=lambda c, instruction=None, fallback=None: c)
    BG2._drain_bg_events(j, speaker=_Speaker(), listener=_Listener(), async_render=False)
    check(A._SAID == [], "nothing said, nothing tracked")
    _reset_all()


# ================================================================== D
def _write_journal(path: Path, rows: list) -> None:
    path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows), encoding="utf-8")


def _return_after(minutes_ago_start: float, t: float | None = None) -> float:
    """Eray was away from t-minutes_ago_start*60 and has just returned (continuing input). Returns the return time."""
    t = time.time() if t is None else t
    P.observe(int(minutes_ago_start * 60), now=t - 20.0)
    assert P.state() == "away"
    for dt in (-16.0, -8.0, 0.0):
        P.observe(0.5, now=t + dt)
    assert P.state() == "present"
    return t


def return_facts_are_true():
    from core import self_knowledge as SK

    _reset_all()
    SK.reset_for_tests()
    t = time.time()
    log = TMP / "d_journal.jsonl"
    SL.reset_for_tests()
    SL.install_for_tests(llm=None, log_path=log)
    # --- she really slept for most of it
    listening.note(False, now=t - 7000.0)
    listening.note(True, now=t - 3500.0)
    listening.note(False, now=t + 1.0)
    _write_journal(log, [])
    _return_after(77.0, t)
    with patch.object(SK, "started_at", lambda: t - 20000.0):
        facts = A.return_facts(t + 5.0)
    txt = "\n".join(facts)
    check("kesintisiz açıktı" in txt, f"her process stayed up: {txt}")
    check("gerçekten Uyku modundaydın" in txt and "58 dk" in txt, f"real sleep, with its length: {txt}")
    check("yalnız Eray'ın sesini dinlememektir" in txt, "what sleep mode is (the voice loop, not her mind)")
    check("hiç düşünmedin" in txt and "kapalı" in txt, f"her mind did nothing (and the switch is off): {txt}")
    check("hiçbir iş sonucu ya da eser kaydı" in txt, f"the journal recorded nothing: {txt}")
    check("Eray " in facts[0] and "(1 sa 16 dk)" in facts[0] or "(1 sa 17 dk)" in facts[0], f"how long he was gone: {facts[0]}")
    check(listening.fact_line(t + 5.0).count("Uyanmadan önce") == 1 and "58 dk" in listening.fact_line(t + 5.0),
          "she just woke: the sleep that ended is a fact too")
    # --- the same lines reach the chat brain's block, her life-loop snapshot and the Haiku `live` lane
    with patch.object(SK, "started_at", lambda: t - 20000.0):
        sk = SK.facts(t + 5.0)
        check(sk and sk[0].startswith("Eray ") and "gerçekten Uyku modundaydın" in "\n".join(sk), "self_knowledge: first lines")
        check(any("Uyku modundaydın" in x for x in SK.prompt_lines(t + 5.0)), "chat brain consciousness block")
        kendin = SL._b_kendin(_an(t=t + 5.0))
        check("gerçekten Uyku modundaydın" in kendin, f"life-loop snapshot section 'kendin': {kendin[:200]}")
        from core import live_voice

        check("gerçekten Uyku modundaydın" in live_voice._self_part(),
              "the `live` lane (wake-word reply) reads the same facts, not only her previous line")
    # --- she was NOT asleep: the facts say so (and do not say she slept)
    _reset_all()
    SK.reset_for_tests()
    listening.reset_for_tests()
    listening.note(False, now=t - 9000.0)
    _write_journal(log, [{"t": t - 3000.0, "cagri": True, "karar": {"tur": "hic", "neden": "x"}},
                         {"t": t - 2000.0, "cagri": True, "karar": {"tur": "not", "neden": "yazdım"},
                          "sonuc": {"durum": "yapildi"}}])
    A.record("is_sonucu", "Yedekleme bitti", now=t - 1000.0)
    _return_after(77.0, t)
    with patch.object(SK, "started_at", lambda: t - 20000.0), patch.dict(os.environ, {"JARVIS_AWAY_MODEL_CALLS": "1"}):
        txt = "\n".join(A.return_facts(t + 5.0))
    check("Uyku modunda değildin" in txt and "gerçekten Uyku modundaydın" not in txt,
          f"not asleep -> she is told so: {txt}")
    check("kendi kendine bakıp düşündün" in txt and "2 kez" not in txt and "defterine yazdın" in txt,
          f"what her mind did (no count of model calls): {txt}")
    check("1 iş sonucu / eser kaydı" in txt, f"what the journal recorded: {txt}")
    # --- nothing is claimed from a missing record
    _reset_all()
    SK.reset_for_tests()
    SL.reset_for_tests()
    SL.install_for_tests(llm=None, log_path=TMP / "does_not_exist.jsonl")
    _return_after(30.0, t)
    with patch.object(SK, "started_at", lambda: 0.0):
        txt = "\n".join(A.return_facts(t + 5.0))
    check("düşün" not in txt and "Uyku modunda" not in txt and "kesintisiz" not in txt,
          f"unreadable journal / unknown start / no voice loop: no claim: {txt}")
    # --- only while the return is fresh
    check(A.return_facts(t + P.RETURN_WINDOW_SEC + 30.0) == [], "after the return window: no return facts")
    # --- a restart inside the absence is not hidden
    with patch.object(SK, "started_at", lambda: t - 600.0):
        txt = "\n".join(A.return_facts(t + 5.0))
    check("yeniden açıldın" in txt and "kesintisiz" not in txt, f"restart inside the window: {txt}")
    # --- once she has spoken after his return the facts stay while the return is fresh (he may ask on turn 3), carrying
    # the fact that she has already spoken since he came back (when) and no count of model calls
    with patch.object(SK, "started_at", lambda: t - 600.0):
        before = A.return_facts(t + 5.0)
    P.note_spoken(now=t + 6.0)
    with patch.object(SK, "started_at", lambda: t - 600.0):
        after = A.return_facts(t + 126.0)
        txt = "\n".join(after)
        check(len(after) == len(before) + 1 and len(before) >= 2,
              f"the facts are still there after her first line, one line added: {after}")
        check("onunla konuşmaya başladın" in after[0] and "2 dk önce" in after[0], f"first line says when she spoke: {after[0]}")
        check("yeniden açıldın" in txt and "kez" not in txt, f"the same true facts, still no count: {txt}")
        check(P.prompt_line(t + 126.0).count("söyledin") == 1 and "2 dk önce" in P.prompt_line(t + 126.0),
              f"the presence line states it as a fact: {P.prompt_line(t + 126.0)}")
        check("konuş." not in P.prompt_line(t + 126.0), "no instruction pointing at the facts")
    check(A.return_facts(t + P.RETURN_WINDOW_SEC + 30.0) == [], "after the window the shared return has no facts either")
    SL.reset_for_tests()
    _reset_all()


def listening_periods_are_real():
    listening.reset_for_tests()
    listening.note(False, now=100.0)
    listening.note(True, now=1000.0)
    check(listening.sleep_overlap(0.0, 2000.0, 1500.0)[0] == 500.0, "the running sleep counts up to now")
    listening.note(False, now=2000.0)
    sec, why, known = listening.sleep_overlap(500.0, 1500.0, 2100.0)
    check(sec == 500.0 and known and "kendiliğinden" in why, f"overlap with the window only: {sec} {why} {known}")
    check(listening.sleep_overlap(0.0, 50.0, 2100.0)[2] is False, "before the loop reported: unknown, never 'awake'")
    check("Uyanmadan önce" in listening.fact_line(2100.0), "just woke: the sleep's length is in the fact line")
    check("Uyanmadan önce" not in listening.fact_line(2100.0 + listening._UYKU_TAZE_SN + 5.0), "…and fades")
    listening.reset_for_tests()


# ================================================================== E
def told_and_settled_records_are_not_offered_again():
    _reset_all()
    t = time.time()
    r1 = A.record("onay_bekliyor", "bilinmeyen bir dosyanın üzerine yazılacak (eski, söylendi)", ref="W1", now=t - 900)
    r2 = A.record("onay_bekliyor", "başka bir dosya silinecekti (işi bitti)", ref="W2", now=t - 800)
    r3 = A.record("onay_bekliyor", "gerçekten bekleyen bir iş", ref="W3", now=t - 700)
    check(A.mark_told(r1["id"], now=t - 890), "told live (as the evening's two were)")
    closed = A.resolve(["W2", "W9"], neden="tamamlandı", now=t - 100)
    check(closed == [r2["id"]], f"only the settled matter's record closes: {closed}")
    check(not any(r["id"] in (r1["id"], r2["id"]) for r in A._S["kayitlar"] if A._to_tell(r)),
          "neither is 'to tell' any more")
    got, events = [], []
    sub = lambda **p: events.append(p)  # noqa: E731
    bus.subscribe(bus.DONUS_RAPORU, sub, module="away_awareness_test")
    out = A.on_return(now=t, decide_fn=lambda items: got.append([i["id"] for i in items]) or {"kararlar": []})
    check(got == [[r3["id"]]], f"only the open matter is weighed: {got}")
    check([k["id"] for k in out] == [r3["id"]] and [k["karar"] for k in out] == ["anlat"], f"{out}")
    check(events and events[-1].get("anlat") == [r3["id"]], f"the report event says ONE important record: {events[-1:]}")
    lines = A.prompt_lines()
    check("gerçekten bekleyen bir iş" in lines and "söylendi" not in lines and "işi bitti" not in lines,
          f"her prompt offers only the open matter: {lines[:300]}")
    # persistence + a second report weighs nothing again
    data = json.loads(Path(os.environ["JARVIS_ABSENCE_FILE"]).read_text(encoding="utf-8"))
    byid = {r["id"]: r for r in data["kayitlar"]}
    check(r2["id"] not in byid or byid[r2["id"]].get("cozuldu"), "the settled record is closed in the file")
    check(A.on_return(now=t + 5, decide_fn=lambda items: got.append("again") or {"kararlar": []}) == [] and "again" not in got,
          "nothing is weighed twice")
    # only onay_bekliyor records close by ref (a job's own result is not "settled" by itself)
    A.record("is_sonucu", "iş bitti", ref="W4")
    check(A.resolve(["W4"]) == [], "results are not approval questions")
    A.set_decider(None)
    _reset_all()


def autonomy_closes_the_approval_questions_of_a_finished_job():
    from core.mind import autonomy as AU

    _reset_all()
    t = time.time()
    r = A.record("onay_bekliyor", "dosyanın üzerine yazılacak", ref="REQ1", now=t - 50)
    m = SimpleNamespace(phase="tamamlandı", summary="ok", workspace="", evidence=[], updated=t, active=False)
    try:
        AU._bitir({"gorev": "M1", "id": "REQ1", "is_tanimi": "x", "metin": "y"}, m, t)
    except Exception as exc:  # noqa: BLE001 — the unrelated stores may be missing in a temp env; the wiring is what is tested
        check(False, f"autonomy._bitir raised in the temp env: {type(exc).__name__}: {exc}")
    rec = next(x for x in A._S["kayitlar"] if x["id"] == r["id"])
    check(rec["cozuldu"] > 0 and not A._to_tell(rec), "a finished job settles its approval question")
    r2 = A.record("onay_bekliyor", "başka dosya", ref="REQ2", now=t - 50)
    m2 = SimpleNamespace(phase="onay_bekliyor", summary="", workspace="", evidence=[], updated=t, active=True)
    AU._bitir({"gorev": "M2", "id": "REQ2", "is_tanimi": "x", "metin": "y"}, m2, t)
    rec2 = next(x for x in A._S["kayitlar"] if x["id"] == r2["id"])
    check(not rec2["cozuldu"] and A._to_tell(rec2), "a job still waiting on Eray keeps its question")
    _reset_all()



# ================================================================== F  (2026-12-05: the switch's two gaps, the unheard list)
def _away_now():
    P.reset_for_tests()
    P.observe(900.0, now=time.time() - 5.0)
    assert P.state() == "away"


def commentary_and_summary_are_behind_the_away_switch():
    import sqlite3

    from core import mind, narration, watch_react
    from memory import sessions as SS
    from tools import video as V

    # --- narration (`start_video_commentary` mode): the attempt makes no model call while he is away, resumes after
    said = []
    with patch.object(watch_react, "has_handler", lambda: True),             patch.object(mind, "say", lambda *a, **k: said.append(a) or SimpleNamespace(spoken=False, text="")):
        _away_now()
        check(narration._attempt(None) is False and not said, "away: the commentary attempt reaches no model")
        P.reset_for_tests()
        narration._attempt(None)
        check(len(said) == 1, "present again: the same mode resumes by itself (no new state)")
        with patch.dict(os.environ, {"JARVIS_AWAY_MODEL_CALLS": "1"}):
            _away_now()
            narration._attempt(None)
            check(len(said) == 2, "the one switch re-opens it")
    # --- the video loops: no transcription call, no frame look, while away; the buffer does not pile up
    class Rec:
        level = 0.1

        def __init__(self):
            self.sec, self.taken = 99.0, 0

        def buffered_seconds(self):
            return self.sec

        def take(self):
            self.taken += 1
            self.sec = 0.0
            return [0.0] * 16000

        def stop(self):
            pass

    class Stop:
        def __init__(self, rounds):
            self.n = rounds

        def is_set(self):
            return False

        def wait(self, _t):
            self.n -= 1
            return self.n < 0

    calls = []
    V._state["started"] = time.monotonic()
    for away, expect in ((True, 0), (False, 1)):
        rec, calls[:] = Rec(), []
        P.reset_for_tests()
        if away:
            _away_now()
        with patch.object(V.video_audio, "transcribe", lambda chunk: calls.append(1) or ""),                 patch.object(V.video_audio, "join_tail", lambda tail, audio: audio),                 patch.object(V, "_omni_paused", lambda: False), patch.object(V, "_note_audio", lambda r: None):
            V._worker(Stop(1), rec)
        check(len(calls) == expect, f"{'away' if away else 'present'}: transcription calls = {len(calls)}")
        check(rec.taken == 1, "the buffer is taken either way (dropped while away, sent otherwise)")
    P.reset_for_tests()
    # --- the session summary at process start
    db = sqlite3.connect(":memory:", check_same_thread=False)
    db.row_factory = sqlite3.Row
    db.execute("CREATE TABLE messages (id INTEGER PRIMARY KEY, role TEXT, content TEXT)")
    for i in range(1, 9):
        db.execute("INSERT INTO messages (id, role, content) VALUES (?, ?, ?)", (i, "user" if i % 2 else "assistant", f"m{i}"))
    asked = []
    with patch.object(SS, "connect", lambda: db):
        _away_now()
        check(SS.summarize_pending(None, "m", 8, complete=lambda s, u: asked.append(u) or "özet") is None and not asked,
              "away: the start-up summary makes no model call (the next start covers these messages too)")
        P.reset_for_tests()
        check(SS.summarize_pending(None, "m", 8, complete=lambda s, u: asked.append(u) or "özet") == "özet" and asked,
              "present: summarized as before")
    P.reset_for_tests()


def unheard_line_survives_a_restart():
    _reset_all()
    t = time.time()
    P.observe(2.0, now=t)
    _say_reminder("su iç")
    check(len(A._SAID) == 1, "the line waits for a sign of him")
    raw = json.loads(Path(os.environ["JARVIS_ABSENCE_FILE"]).read_text(encoding="utf-8"))
    check([x["text"] for x in raw.get("soylenen", [])] == ["Eray, su iç"], f"it is in the absence journal file: {raw.keys()}")
    # the process restarts: memory is gone, the file stays
    A._SAID.clear()
    A._S.clear()
    A._S.update(A._blank())
    A._ensure()
    check(len(A._SAID) == 1 and A._SAID[0].get("restart"), f"read back after the restart: {A._SAID}")
    A._ensure()
    check(len(A._SAID) == 1, "reading again does not duplicate it")
    P.reset_for_tests()
    P.observe(600.0, now=t + 600.0)   # nobody came: presence falls away -> the fact for his return
    recs = [r for r in A.recent() if r["tur"] == "duyulmadi"]
    check(len(recs) == 1 and "su iç" in recs[0]["ozet"], f"settled into a record after the restart: {recs}")
    check(any("yeniden başladı" in k for k in recs[0]["kanit"]), "the restart is stated as evidence, not hidden")
    raw = json.loads(Path(os.environ["JARVIS_ABSENCE_FILE"]).read_text(encoding="utf-8"))
    check(raw.get("soylenen") == [] and A._SAID == [], "settled: no longer held in the file")
    # a sign after the line (this process) still means he was there
    _reset_all()
    t = time.time()
    P.observe(2.0, now=t)
    _say_reminder("ilaç", rid=2)
    A._SAID.clear()
    A._S.clear()
    A._S.update(A._blank())
    A._ensure()
    bus.publish(bus.USER_ACTIVITY, text="tamam")
    P.observe(900.0, now=t + 1500.0)
    check(not [r for r in A.recent() if r["tur"] == "duyulmadi"], "a sign after the line, after the restart: no record")
    # garbage rows in the file are skipped, never raise
    _reset_all()
    Path(os.environ["JARVIS_ABSENCE_FILE"]).write_text(json.dumps({"v": 1, "kayitlar": [], "son_donus": {},
                                                                   "soylenen": [7, {"at": "x"}, {"at": 1.0, "text": ""}]}),
                                                      encoding="utf-8")
    A._ensure()
    check(A._SAID == [], "unreadable rows are skipped")
    _reset_all()


def main():
    for fn in (switch_default_off, switch_semantics, life_loop_makes_no_call_while_away, away_wake_reaches_no_queue,
               blip_is_not_a_return, blip_builds_no_report_and_publishes_nothing,
               reminder_said_to_nobody_is_a_fact, sign_after_the_line_means_he_was_there,
               reminder_path_is_wired_and_flagged, return_facts_are_true, listening_periods_are_real,
               told_and_settled_records_are_not_offered_again, autonomy_closes_the_approval_questions_of_a_finished_job,
               commentary_and_summary_are_behind_the_away_switch, unheard_line_survives_a_restart):
        fn()
    print(f"AWAY AWARENESS TESTS PASSED ({PASS} checks)")


if __name__ == "__main__":
    main()
