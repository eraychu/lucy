"""One mind (ADR-065): her decisions are executed once, through the existing actuators.

- Each decision kind reaches its actuator exactly once (`core/mind/self_act`): soyle -> `inner_monologue.say_own`
  (VoiceGate), jest -> `initiative.play_gesture`, git -> `walk_to` / `roam` / `body_fiils.yap`, izle ->
  `watch_activity.basla`, is -> `autonomy.own_goal` / `drop_page`, not -> `notebook.yaz`.
- A gate refusal is a result (olmadi + why), never queued; the result appears in her next snapshot.
- A reused look (same situation, a known one) never executes again.
- Her running own job survives her attention moving; only her `is birak` stops it.
- Wake sources: tick triggers, a risen urge (incl. her mind drifting, `dalma`) and `uyandir` -> one look.
- ozerklik off -> `is` is not executed (honest reason).
- Speech: only her own decided line (and Eray's narration mode) may speak on its own; never mid-conversation nor
  before her opening line.
- Nothing imports the deleted rule layer.
No network: fake model, fake actuators, temp stores.
"""
import os
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import config.settings  # noqa: E402,F401  (.env loads first; env below is written after it)

TMP = Path(tempfile.mkdtemp(prefix="one_mind_test_"))
for _k, _n in (("JARVIS_LOG_DIR", "logs"), ("JARVIS_WILL_FILE", "will.json"), ("JARVIS_MISSIONS_DIR", "missions"),
               ("JARVIS_LUCY_ALAN_DIR", "alan"), ("JARVIS_LUCY_ALAN_INDEX", "idx/alan_index.json"),
               ("JARVIS_LIFE_FILE", "life.json"), ("JARVIS_RAPPORT_FILE", "rapport.json"),
               ("JARVIS_COMMITMENTS_FILE", "commitments.json"), ("JARVIS_ABSENCE_FILE", "absence.json"),
               ("JARVIS_ACTIVITY_FILE", "activity.json")):
    os.environ[_k] = str(TMP / _n)
os.environ.pop("JARVIS_OZERKLIK_ENABLED", None)

from core.mind import autonomy, initiative as I, self_act, self_loop as SL, urges as U, will  # noqa: E402

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def _an(**kw):
    base = dict(id="m1", t=time.time(), olaylar=(), durtuler=frozenset(), ayrinti=(), varlik="present",
                uzaktan=False, eray_etkinlik="izliyor", eray_tonu="", since_chat=1e9, sikilma=0.2, enerji=0.7)
    base.update(kw)
    return SL.An(**base)


FIXED = {"ekran": lambda: ("youtube",), "is": lambda: (), "haber": lambda: (), "duygu": lambda: "calm",
         "defter": lambda: "d", "beden": lambda: "standing|"}
GECMIS = {"g_sozler": lambda: "", "g_beden": lambda: "", "g_bekleyen": lambda: "", "g_sonuclar": lambda: "x"}


class _Model:
    def __init__(self, answer):
        self.answer, self.calls = answer, 0

    def __call__(self, msgs):
        self.calls += 1
        return self.answer, {"prompt_tokens": 10, "completion_tokens": 5}, "test"


def _fresh(answer='{"karar":"hic","neden":"x"}', yurutucu=None):
    SL.reset_for_tests()
    m = _Model(answer)
    SL.install_for_tests(llm=m, log_path=TMP / f"j_{os.urandom(6).hex()}.jsonl", kaynaklar={}, yurutucu=yurutucu)
    return m


# ---------------------------------------------------------------- each kind -> its actuator, once
def each_kind_reaches_its_actuator_once():
    calls: list = []
    said = SimpleNamespace(spoken=True, text="Bu sahne çok iyiydi.", reason="")
    rec = lambda name, ret: (lambda *a, **k: calls.append((name, a)) or ret)  # noqa: E731
    with patch("core.inner_monologue.say_own", rec("say_own", said)), \
            patch.object(I, "play_gesture", rec("play_gesture", (True, "yaptın"))), \
            patch.object(I, "walk_to", rec("walk_to", (True, "yürüyorsun"))), \
            patch.object(I, "roam", rec("roam", (True, "dolaşıyorsun"))), \
            patch("core.mind.body_fiils.yap", rec("body_fiils.yap", (True, "yanina komutu"))), \
            patch("perception.watch_activity.basla", rec("watch.basla", (True, "izliyorsun"))), \
            patch.object(autonomy, "own_goal", rec("own_goal", (True, "başladın (M1)"))), \
            patch.object(autonomy, "drop_page", rec("drop_page", (True, "bıraktın"))), \
            patch("core.mind.notebook.yaz", rec("notebook.yaz", "DEFTERE YAZILDI (doğrulandı): «x» güncellendi.")), \
            patch("core.mind.notebook.sayfalar", lambda: []), patch.object(SL, "acilis_tamam", lambda: True), \
            patch.object(I, "note_callout_unanswered", lambda *a, **k: None):
        cases = [
            (SL.Karar("soyle", soz="Bu sahne çok iyiydi."), "say_own"),
            (SL.Karar("jest", jest="nod"), "play_gesture"),
            (SL.Karar("git", nereye="sol_ekran"), "walk_to"),
            (SL.Karar("git", nereye="gez"), "roam"),
            (SL.Karar("git", nereye="yanina_git"), "body_fiils.yap"),
            (SL.Karar("izle"), "watch.basla"),
            (SL.Karar("is", is_eylem="basla", sayfa="Türbinler", yazi="not yaz", olcut="dosya", ilk_adim="ara"),
             "own_goal"),
            (SL.Karar("is", is_eylem="surdur", sayfa="Türbinler", yazi="devam et"), "own_goal"),
            (SL.Karar("is", is_eylem="birak", sayfa="Türbinler", neden="olmuyor"), "drop_page"),
            (SL.Karar("not", sayfa="Türbinler", yazi="kaynak buldum"), "notebook.yaz"),
        ]
        for k, actuator in cases:
            calls.clear()
            out = self_act.yurut(k, _an())
            check([c[0] for c in calls] == [actuator] and out["durum"] in ("yapildi", "basladi"),
                  f"{k.tur}/{k.nereye or k.is_eylem}: exactly one call to {actuator}: {calls} {out}")
    check(self_act.yurut(SimpleNamespace(tur="dans"), _an())["durum"] == "olmadi", "unknown kind -> olmadi")


# ---------------------------------------------------------------- refusal is a result, shown in the next snapshot
def refusal_is_a_result():
    _fresh()
    refused = SimpleNamespace(spoken=False, text="", reason="susar: zemin Eray'da")
    with patch("core.inner_monologue.say_own", lambda text, intent="kendi", **_k: refused), \
            patch.object(SL, "acilis_tamam", lambda: True):
        k = SL.Karar("soyle", soz="Selam.")
        out = SL.yurut(k, _an())
    check(out["durum"] == "olmadi" and "zemin" in out["neden"], f"refused by the gate -> olmadi + why: {out}")
    az = SL._b_az_once(_an(t=time.time() + 60))
    check("olmadı" in az and "zemin" in az and "konuşmak" in az, f"her next snapshot says what failed and why: {az}")
    with patch("core.mind.initiative.last_chat_at", lambda: time.time() + 5.0):
        out = self_act.yurut(SL.Karar("soyle", soz="x"), _an())
    check(out["durum"] == "olmadi" and "düşünürken konuştu" in out["neden"], "his turn came while she decided -> his first")
    with patch.object(SL, "acilis_tamam", lambda: False):
        out = self_act.yurut(SL.Karar("soyle", soz="Günaydın!"), _an())
    check(out["durum"] == "olmadi" and "açılış" in out["neden"], "never before her opening line is out")
    SL.reset_for_tests()


# ---------------------------------------------------------------- reused looks never execute again
def reused_look_does_not_reexecute():
    done: list = []
    m = _fresh('{"karar":"jest","jest":"nod","neden":"onaylıyorum"}',
               yurutucu=lambda k, an: done.append(k.tur) or {"durum": "yapildi", "neden": ""})
    with patch("core.mind.gesture_catalog.known", lambda g: g == "nod"):
        r1 = SL.isle(_an(id="r1", olaylar=("sohbet_bitti",)), okuyucular={**FIXED, **GECMIS})
        r2 = SL.isle(_an(id="r2"), okuyucular={**FIXED, **GECMIS})
    check(r1["cagri"] and r1["sonuc"]["durum"] == "yapildi" and done == ["jest"], f"fresh look executed once: {done}")
    check(not r2["cagri"] and r2["kapi"] == "ayni_durum" and done == ["jest"] and m.calls == 1,
          "same situation -> her standing decision, NOT executed again")
    SL.reset_for_tests()


# ---------------------------------------------------------------- her own job survives her attention moving
def own_job_survives_attention():
    stops: list = []
    with patch.object(autonomy, "durdur", lambda mid, neden="": stops.append(mid) or True), \
            patch.object(autonomy, "drop_page", lambda sayfa, neden="": stops.append(f"page:{sayfa}") or (True, "")), \
            patch("core.inner_monologue.say_own", lambda text, intent="kendi", **_k: SimpleNamespace(spoken=True, text=text,
                                                                                               reason="")), \
            patch.object(I, "play_gesture", lambda g: (True, "")), patch.object(I, "roam", lambda: (True, "")), \
            patch("perception.watch_activity.basla", lambda e, now=None: (True, "")), \
            patch("core.mind.notebook.yaz", lambda *a, **k: "DEFTERE YAZILDI"), \
            patch("core.mind.notebook.sayfalar", lambda: []), patch.object(SL, "acilis_tamam", lambda: True), \
            patch.object(I, "note_callout_unanswered", lambda *a, **k: None):
        for k in (SL.Karar("soyle", soz="Bak şuna."), SL.Karar("jest", jest="nod"), SL.Karar("git", nereye="gez"),
                  SL.Karar("izle"), SL.Karar("not", sayfa="a", yazi="b")):
            self_act.yurut(k, _an())
        check(stops == [], f"looking elsewhere never stops her running job: {stops}")
        self_act.yurut(SL.Karar("is", is_eylem="birak", sayfa="Türbinler"), _an())
    check(stops == ["page:Türbinler"], "only her explicit `is birak` stops it")


# ---------------------------------------------------------------- ozerklik off -> `is` not executed
def ozerklik_off_no_job():
    started: list = []
    autonomy.set_engine(SimpleNamespace(start=lambda *a, **k: started.append(a) or SimpleNamespace(id="X"),
                                        get=lambda mid: None, cancel=lambda *a, **k: True))
    try:
        with patch.dict(os.environ, {"JARVIS_OZERKLIK_ENABLED": "0"}):
            out = self_act.yurut(SL.Karar("is", is_eylem="basla", sayfa="Türbinler", yazi="not yaz"), _an())
        check(out["durum"] == "olmadi" and "kapalı" in out["neden"] and not started,
              f"ozerklik off -> her job is not started, honest reason: {out}")
    finally:
        autonomy.set_engine(None)


# ---------------------------------------------------------------- wake sources lead to a look
def wakes_lead_to_a_look():
    wakes: list = []
    I.reset_for_tests()
    U.reset_for_tests()
    ctx = I.Context(activity="boşta", title="x", idle_sec=0.0, since_chat=1e9)
    with patch.object(SL, "uyandir", lambda olay, ayrinti="", durtu="", now=None: wakes.append((olay, durtu))), \
            patch.object(I, "sense", lambda: ctx), patch.object(I, "_yasam_acik", lambda: True), \
            patch.object(I, "_call", lambda *a: False), \
            patch.object(I, "_triggers", lambda c: [("sohbet_bitti", "sohbet bitti")]):
        I.tick()
    check(("sohbet_bitti", "") in wakes, f"a tick trigger wakes her: {wakes}")
    wakes.clear()
    U.feed("dalma", 50.0, "test")
    t = [10_000.0]
    with patch.object(SL, "uyandir", lambda olay, ayrinti="", durtu="", now=None: wakes.append((olay, durtu))), \
            patch.object(I, "sense", lambda: ctx), patch.object(I, "_yasam_acik", lambda: True), \
            patch.object(I, "_call", lambda *a: False), patch.object(I.time, "time", lambda: t[0]):
        for _ in range(200):
            t[0] += 5.0
            I.tick()
            if ("durtu", "dalma") in wakes:
                break
    check(("durtu", "dalma") in wakes, f"her mind drifting (inner drift, no outside change) wakes her: {wakes}")
    I.reset_for_tests()
    # uyandir -> worker -> one fresh look (model called)
    m = _fresh()
    SL.install_for_tests(llm=m, log_path=TMP / "wake.jsonl", kaynaklar={}, yerlesme=0.05,
                         yurutucu=lambda k, an: {"durum": "yapildi", "neden": ""})
    with patch.object(SL, "durum_imzasi", lambda an, okuyucular=None, onceki=None: {"x": 1}):
        SL.uyandir("durtme", "Eray seni telefondan dürttü")
        deadline = time.time() + 8
        while time.time() < deadline and m.calls == 0:
            time.sleep(0.05)
    check(m.calls == 1, "uyandir -> one fresh look of her mind")
    SL.reset_for_tests()


def urge_spent_by_what_she_did():
    U.reset_for_tests()
    U.feed("seslenme", 5.0, "test")
    before = U.level("seslenme")
    _fresh()
    SL.isle(_an(id="u1", durtuler=frozenset({"seslenme"})), okuyucular={**FIXED, **GECMIS})
    after = U.level("seslenme")
    check(0.0 < after < before, f"she let the urge go (hic) -> partly spent: {before:.2f} -> {after:.2f}")
    SL.reset_for_tests()


# ---------------------------------------------------------------- speech gate
def speech_gate():
    with patch.object(I, "_soz_kapisi", lambda: ""), patch.object(I, "_yasam_acik", lambda: True):
        check(I.allows_speech(I.OWN_INTENT)[0], "her own decided line may speak")
        for intent in ("watch", "callout", "inner_monologue", "jealousy", "proposal", "news"):
            check(not I.allows_speech(intent)[0], f"{intent} never speaks on its own")
    with patch.object(I, "_soz_kapisi", lambda: "susar: zemin Eray'da"):
        check(not I.allows_speech(I.OWN_INTENT)[0], "the floor rule holds for her own line too")


# ---------------------------------------------------------------- the rule layer is gone
def nothing_imports_the_deleted_layer():
    import importlib.util
    import re

    for mod in ("core.mind.arbiter", "core.mind.advertisers", "core.mind.life_review", "core.mind.utility",
                "core.mind.own_fiils", "tools.life_sim", "tools.curiosity_sim"):
        check(importlib.util.find_spec(mod) is None, f"{mod} deleted")
    pat = re.compile(r"(from core\.mind import[^\n]*\b(arbiter|advertisers|life_review|utility|own_fiils)\b"
                     r"|core\.mind\.(arbiter|advertisers|life_review|utility|own_fiils)\b)")
    bad = []
    for base in ("core", "mind", "soul", "perception", "body", "tools", "voice"):
        for p in (ROOT / base).rglob("*.py"):
            txt = p.read_text(encoding="utf-8", errors="replace")
            if pat.search(txt):
                bad.append(str(p.relative_to(ROOT)))
    for p in ROOT.glob("*.py"):
        if pat.search(p.read_text(encoding="utf-8", errors="replace")):
            bad.append(p.name)
    check(not bad, f"nothing imports the deleted modules: {bad}")
    for mod, gone in ((I, ("satisfy", "pass_over", "_kapida_karar", "_hakem_hazir", "_ripen", "_decide")),
                      (autonomy, ("ripe", "pass_over", "OLGUN_OLAYI")),
                      (will, ("next_proposal", "feed_strength", "goal", "goals"))):
        check(not any(hasattr(mod, n) for n in gone), f"{mod.__name__}: decision machinery gone")
    from core import config

    check("yasam.tek_zihin" not in config.SETTINGS, "the shadow switch is gone")


def main():
    for fn in (each_kind_reaches_its_actuator_once, refusal_is_a_result, reused_look_does_not_reexecute,
               own_job_survives_attention, ozerklik_off_no_job, wakes_lead_to_a_look, urge_spent_by_what_she_did,
               speech_gate, nothing_imports_the_deleted_layer):
        fn()
        print(f"  ok  {fn.__name__}")
    import shutil

    shutil.rmtree(TMP, ignore_errors=True)
    print(f"ONE MIND TESTS PASSED ({PASS} checks)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
