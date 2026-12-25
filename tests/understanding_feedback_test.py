"""Live review 2026-12-08 — three understanding-layer causes (no network, temp files).

1. Feedback is not an insult: the stance `elestiri` (he corrects / complains about how Lucy works) opens no insult
   reaction; a real insult (`hakaret`) still does.
2. Misheard transcript: the understanding's corrected reading reaches the brain turn as a fact, only when there is one.
3. Standing requests are kept: stored in his own words with the time, replaced only as the understanding names them
   (`yerine`), `uslup` requests are independent of speech requests, persisted atomically, shown as fact lines.
Run: python tests/understanding_feedback_test.py
"""
import copy
import json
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
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))
TMP = Path(tempfile.mkdtemp(prefix="understand_fb_"))
os.environ["JARVIS_RAPPORT_FILE"] = str(TMP / "rapport.json")
os.environ["JARVIS_WILL_FILE"] = str(TMP / "will.json")
try:
    import config.settings  # noqa: F401
except ImportError:
    pass

PASS = 0
BASE = {"kime": "lucy", "anlam": "x", "guven": 0.9, "beklenti": "", "bekleyen_sorular": [], "durum_degisikligi": [],
        "hedefler": [], "ton": "sinirli", "cevap_gerekir": True, "hizli_eylem": [], "tutum": [], "oneri_cevabi": None,
        "ciddi": False}


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def _parse(**kw):
    from core.understanding.schema import parse

    return parse(json.dumps({**BASE, **kw}, ensure_ascii=False))


def _feel(anlam, text):
    """Shared feeling gate on a temp mood file -> (before, after)."""
    from mind import turn_control as TC
    from soul import mood
    from soul.affect import appraisal

    old = mood.MOOD_PATH
    mood.flush()
    try:
        mood.MOOD_PATH = TMP / f"mood_{abs(hash(text))}.json"
        mood.reset()
        appraisal.drain()
        before = copy.deepcopy(mood._load())
        TC._FELT.update(text="", at=0.0)
        with patch("core.emotion_sync.push", lambda *a, **k: None), \
                patch("core.system_log.system_log", lambda *a, **k: None):
            TC._apply_feelings(anlam, text)
        mood.flush()
        after = copy.deepcopy(mood._load())
    finally:
        mood.MOOD_PATH = old
    return before, after


def feedback_is_not_an_insult():
    from core.understanding import SYSTEM
    from core.understanding.schema import TUTUM_TURLERI
    from soul.mood import signals_to_hits

    check("elestiri" in TUTUM_TURLERI, "the feedback stance exists")
    feedback = _parse(tutum=[{"tur": "elestiri", "siddet": 0.6, "kanit": "Bağırma artık"}])
    check(feedback is not None and feedback.tutum[0].tur == "elestiri", "feedback stance parses")
    h = signals_to_hits(feedback.tutum)
    check(h["insult"] == 0 and h["ai_label"] == 0 and h["insult_sid"] is None, f"no insult trigger: {h}")
    insult = _parse(tutum=[{"tur": "hakaret", "siddet": 0.7, "kanit": "aptal bir programsın"}])
    check(signals_to_hits(insult.tutum)["insult"] >= 1, "a real insult still triggers the insult reaction")

    text = "Bağırma artık, bana sürekli sorma."
    b, a = _feel(_parse(tutum=[{"tur": "elestiri", "siddet": 0.7, "kanit": "Bağırma artık"}]), text)
    check(a["axes"]["anger"] == b["axes"]["anger"] and a["axes"]["hurt"] == b["axes"]["hurt"],
          "feedback raises neither anger nor hurt")
    check(a.get("last_trigger") != "insult" and not [x for x in a.get("appraisals") or [] if x.get("kind") == "insult"],
          "feedback opens no insult appraisal / grievance")
    text2 = "Sen aptal bir programsın."
    b, a = _feel(_parse(tutum=[{"tur": "hakaret", "siddet": 0.7, "kanit": "aptal bir programsın"}]), text2)
    check(a["axes"]["anger"] > b["axes"]["anger"] and a["axes"]["hurt"] > b["axes"]["hurt"],
          "a real insult still hurts her")

    i = SYSTEM.index("- tutum:")
    block = SYSTEM[i:SYSTEM.index("- guncel_bilgi_gerekir:")]
    check("elestiri=" in block and "hakaret DEĞİLDİR" in block, "prompt: feedback is not an insult")
    check("KİŞİ olarak" in block and "hakaret kanıtı olamaz" in block, "prompt: insult needs contempt as evidence")
    check("bağlam" in SYSTEM.split("- hedefler:")[1].split("- ton:")[0] and "yetenek ekran" in SYSTEM,
          "prompt: a question whose answer is on his screen gets the screen target")


def corrected_reading_reaches_the_turn():
    from core.understanding import turn_facts as TF

    TF.reset_for_tests()
    soz = "Dağa çıkmasına 4 saat falan var"
    a = _parse(duzeltmeler=[{"duyulan": "Dağa", "kastedilen": "daha", "guven": 0.8}])
    check(len(a.duzeltmeler) == 1 and a.heard_corrections(soz)[0].kastedilen == "daha", "correction parses")
    check(a.heard_corrections("başka bir söz") == (), "a correction whose word is not in the utterance is dropped")
    check(_parse(kime="baska", duzeltmeler=[{"duyulan": "Dağa", "kastedilen": "daha"}]).heard_corrections(soz) == (),
          "no reading for words not said to her")
    check(_parse(duzeltmeler=[{"duyulan": "Dağa", "kastedilen": "dağa"}]).heard_corrections(soz) == (),
          "a 'correction' that changes nothing is dropped")
    check(_parse().duzeltmeler == () and _parse(duzeltmeler="x").duzeltmeler == (), "absent / bad field -> none")

    line = TF.note(soz, a)
    check("duyulan: «Dağa»" in line and "büyük olasılıkla kastedilen: «daha»" in line, f"fact line: {line}")
    unsure = TF.reading_line(_parse(duzeltmeler=[{"duyulan": "Asma", "kastedilen": "yansıma", "guven": 0.4}]).duzeltmeler)
    check("emin değil" in unsure and "büyük olasılıkla" not in unsure, "an unsure reading is marked unsure")

    with patch("core.mind.rapport.standing_lines", lambda *x, **k: []):
        got = TF.turn_facts(soz)
        check(got == line, "the brain turn for these words gets the reading")
        check(TF.turn_facts("tamamen başka bir söz") == "", "other words: nothing added")
        TF.note(soz, _parse())   # the same words understood again without a correction clear the reading
        check(TF.turn_facts(soz) == "", "no correction: nothing added")


def job_question_field():
    """A7: `is_sonucu_sorusu` — the interjection asks what the running job is itself producing. A real bool only (a string, a
    number or a missing field is False = the live voice behaves as before); the prompt describes its meaning (not a word
    list); `turn_facts.note` keeps it per utterance for the live voice (`job_question_for`)."""
    from core import understanding as U
    from core.understanding import turn_facts as TF

    check(_parse(is_sonucu_sorusu=True).is_sonucu_sorusu is True, "true parses")
    check(_parse().is_sonucu_sorusu is False and _parse(is_sonucu_sorusu=False).is_sonucu_sorusu is False, "absent / false")
    check(all(_parse(is_sonucu_sorusu=v).is_sonucu_sorusu is False for v in ("true", 1, "evet", None, [])),
          "only a real bool counts")
    check("işin kendi sorusu" in _parse(is_sonucu_sorusu=True).summary(), "the log line shows it")
    block = U.SYSTEM[U.SYSTEM.index("- is_sonucu_sorusu:"):U.SYSTEM.index("- duzeltmeler:")]
    check("lucy_su_an" in block and "KENDİ konusuna" in block and "DURUMUNU" in block and "Kelimeye değil" in block,
          "the prompt gives its meaning (the running job's own subject; status questions / greetings are not it)")
    TF.reset_for_tests()
    soz = "Onu nasıl düzelteceğim bu oyunda?"
    TF.note(soz, _parse(is_sonucu_sorusu=True))
    check(TF.job_question_for(soz) and TF.job_question_for("  " + soz + " "), "noted per utterance (whitespace-insensitive)")
    check(not TF.job_question_for("baksana"), "other words: no")
    TF.note(soz, _parse())   # the same words read again as something else clear it
    check(not TF.job_question_for(soz), "re-read otherwise: cleared")
    TF.reset_for_tests()


def standing_requests():
    from core.mind import rapport as R
    from core.understanding.schema import parse
    from soul import self_control as SC

    path = TMP / "standing.json"
    R.reset_for_tests(str(path))
    cur = {"tur": "oyun", "medya": ""}
    r1 = R.accept("uslup", "azalt", "Eray: kısa anlat", gecerlilik="kalici", current=cur, now=1000.0,
                  soz="Tamam bana uzun uzun ne gördüğünü anlatma", yerine=())
    r2 = R.accept("uslup", "azalt", "Eray: bağırma", gecerlilik="kalici", current=cur, now=1100.0,
                  soz="Bağırma artık", yerine=())
    ids = {r.id for r in R.active(cur, 1200.0)}
    check({r1.id, r2.id} <= ids, "two style requests stand together (no replacement by behaviour name)")
    # an old-style same-behaviour request (narration / initiative) does not wipe them
    R.accept("uslup", "azalt", "x", gecerlilik="kalici", current=cur, now=1150.0)
    check({r1.id, r2.id} <= {r.id for r in R.active(cur, 1200.0)}, "uslup is independent of by-name supersede")
    # a speech release does not end style requests
    R.release(neden="konuşabilirsin")
    check({r1.id, r2.id} <= {r.id for r in R.active(cur, 1200.0)}, "'konuşabilirsin' does not end how-she-answers requests")
    # speech tilt is untouched by a style request
    check(R.tilt("konusma", current=cur, now=1200.0) == 0.0, "a style request does not restrain her speaking")

    lines = R.standing_lines(now=1200.0)
    text = "\n".join(lines)
    check("«Tamam bana uzun uzun ne gördüğünü anlatma»" in text and "«Bağırma artık»" in text, f"his own words: {text}")
    check("bugün" in text and "artık hep" in text, "when he said it and how long it holds")
    check(R.prompt_line(requests=False) == "" and "Bağırma" not in R.prompt_line(requests=False),
          "the consciousness line no longer repeats them")

    # model-named replacement: the new request ends exactly the id it names
    r3 = R.accept("uslup", "azalt", "Eray: hiç bağırma", gecerlilik="kalici", current=cur, now=1300.0,
                  soz="Hiç bağırma", yerine=(r2.id,))
    live = {r.id for r in R.active(cur, 1400.0)}
    check(r2.id not in live and r1.id in live and r3.id in live, "only the named request is replaced")
    check(R.end_ids((r1.id,), neden="Eray kaldırdı") == 1 and r1.id not in {r.id for r in R.active(cur, 1400.0)},
          "a lift by id ends that request")
    check(R.end_ids(()) == 0 and R.end_ids(("nonexistent",)) == 0, "unknown / empty ids end nothing")

    # persisted, atomic write (no temp left), survives a restart
    check(path.exists() and not list(TMP.glob("standing.tmp")), "stored atomically (tmp replaced)")
    saved = json.loads(path.read_text(encoding="utf-8"))
    check(any(x.get("soz") == "Hiç bağırma" for x in saved["ricalar"]), "his words are in the file")
    R.reset_for_tests(str(path), keep_file=True)
    check({r.id for r in R.active(cur, 1400.0)} == {r3.id} | live - {r1.id}
          and "«Hiç bağırma»" in "\n".join(R.standing_lines(now=1400.0)), "standing requests survive a restart")

    # the applier: quote verified against the utterance; model replacement ids honoured; lift by id
    R.reset_for_tests(str(TMP / "applier.json"))
    utter = "Tamam bana uzun uzun anlatma. Boş konuşuyorsun arada bazen."
    ch = SimpleNamespace(tur="rica", davranis="uslup", yon="azalt", gecerlilik="kalici", siddet=0.8, ayrinti="kısa konuş",
                         kapsam="", alinti="bana uzun uzun anlatma", yerine=())
    out = SC.apply_change(ch, utter)
    check(out and out["kind"] == "rica", "rica applied")
    check(R.all_requests()[-1].soz == "bana uzun uzun anlatma", "the verified quote is stored")
    fake = SimpleNamespace(**{**vars(ch), "alinti": "uydurma bir alıntı", "ayrinti": ""})
    SC.apply_change(fake, utter)
    check(R.all_requests()[-1].soz.startswith("Tamam bana uzun uzun anlatma"), "an unverifiable quote falls back to his words")
    first = R.all_requests()[0].id
    lift = SimpleNamespace(tur="rica", davranis="uslup", yon="eski_haline", gecerlilik="belirsiz", siddet=0.0, ayrinti="",
                           kapsam="", alinti="", yerine=(first,))
    res = SC.apply_change(lift, "artık uzun anlatabilirsin")
    check(res["kaldirilan"] == 1 and first not in {r.id for r in R.active(cur, 9e9)}
          and any(r.durum == "gecerli" for r in R.all_requests()), "a lift ends only the request it names")

    # parse: ids must exist in the context list; absent field = None (old behaviour)
    item = {"tur": "rica", "davranis": "uslup", "yon": "azalt", "gecerlilik": "kalici", "alinti": "Bağırma artık"}
    a = parse(json.dumps({**BASE, "durum_degisikligi": [{**item, "yerine": ["abc123", "uydurma-kimlik-çok-uzun-xxxxx"]}]}),
              rica_ids={"abc123"})
    check(a.durum_degisikligi[0].yerine == ("abc123",), f"made-up ids are dropped: {a.durum_degisikligi[0].yerine}")
    check(parse(json.dumps({**BASE, "durum_degisikligi": [item]})).durum_degisikligi[0].yerine is None,
          "field not written -> None (old by-behaviour replacement)")
    check(parse(json.dumps({**BASE, "durum_degisikligi": [{**item, "davranis": "uslup"}]})).durum_degisikligi[0].alinti
          == "Bağırma artık", "quote parsed")


def standing_lift():
    """A12: a standing `uslup` request ends only by his understood, addressed words naming it (`yerine`); the ended one
    leaves her lines but a trace (reason + when) stays in the store; nothing else ends it."""
    from core.mind import rapport as R
    from core.turn import interruption as I

    R.reset_for_tests(str(TMP / "lift.json"))
    cur = {"tur": "oyun", "medya": ""}
    short = R.accept("uslup", "azalt", "Eray: kısa anlat", gecerlilik="kalici", current=cur, now=1000.0,
                     soz="bundan sonra kısaca anlat", yerine=())
    loud = R.accept("uslup", "azalt", "Eray: bağırma", gecerlilik="kalici", current=cur, now=1100.0,
                    soz="bağırma", yerine=())

    def _anlam(durum, **top):
        from core.understanding.schema import parse

        return parse(json.dumps({**BASE, **top, "durum_degisikligi": [durum]}, ensure_ascii=False),
                     rica_ids={short.id, loud.id})

    def _lift(*ids):
        return {"tur": "rica", "davranis": "uslup", "yon": "eski_haline", "gecerlilik": "belirsiz",
                "alinti": "uzun uzun anlatabilirsin", "yerine": list(ids)}

    def _standing():
        return chr(10).join(R.standing_lines(now=1500.0))

    # his words not addressed to her (ambient speech / talking to someone else): nothing is applied, nothing ends
    for kime in ("baska", "kendi", "belirsiz"):
        a = _anlam(_lift(short.id), kime=kime)
        check(a.changes() == () and I.apply_changes(a, f"ambient {kime}") == [], f"{kime}: no change applies")
    check({short.id, loud.id} <= {r.id for r in R.active(cur, 1500.0)}, "ambient speech lifted nothing")
    check(I.apply_changes(_anlam(_lift(short.id), guven=0.3), "belki uzun anlatabilirsin") == [],
          "an unsure reading (below the change confidence) lifts nothing")

    # a made-up id (not in his list) is dropped by parse: the lift names nothing valid, so nothing ends, not reported done
    a = _anlam(_lift("uydurma123"))
    check(a.durum_degisikligi[0].yerine == (), f"made-up id dropped: {a.durum_degisikligi[0].yerine}")
    check(I.apply_changes(a, "uzun anlatabilirsin ya da neyse") == [], "an unnamed how-she-answers lift is not 'applied'")
    check({short.id, loud.id} <= {r.id for r in R.active(cur, 1500.0)}, "no sweep by behaviour name: both still stand")
    # a lift with the field missing is the same (no guess)
    item = _lift()
    item.pop("yerine")
    check(I.apply_changes(_anlam(item), "uzun anlatabilirsin hı") == [] and
          {short.id, loud.id} <= {r.id for r in R.active(cur, 1500.0)}, "field missing: nothing ends")

    # the real lift: only the named request ends
    t0 = time.time()
    got = I.apply_changes(_anlam(_lift(short.id)), "artık uzun uzun anlatabilirsin")
    check(got and got[0].startswith("rica"), f"the lift is applied: {got}")
    live = {r.id for r in R.active(cur, 1500.0)}
    check(short.id not in live and loud.id in live, "only the named request ended")
    text = _standing()
    check("kısaca anlat" not in text and "«bağırma»" in text, f"a lifted request is no longer a standing line: {text}")
    old = next(r for r in R.all_requests() if r.id == short.id)
    check(old.durum == "bitti" and old.bitis and old.bitis_at >= t0, f"trace: reason + when kept ({old.bitis!r}, {old.bitis_at})")
    saved = json.loads((TMP / "lift.json").read_text(encoding="utf-8"))
    row = next(x for x in saved["ricalar"] if x["id"] == short.id)
    check(row["durum"] == "bitti" and row["bitis_at"] > 0 and row["soz"] == "bundan sonra kısaca anlat",
          "the trace is persisted with his original words")

    # replacement: a new request about the same matter that the model marks as replacing ends the old and is stored
    new = _anlam({"tur": "rica", "davranis": "uslup", "yon": "azalt", "gecerlilik": "kalici",
                  "alinti": "sadece fısılda", "yerine": [loud.id]})
    I.apply_changes(new, "bundan sonra sadece fısılda")
    live = {r.id: r for r in R.active(cur, 1500.0)}
    check(loud.id not in live and any(r.soz == "sadece fısılda" for r in live.values()),
          "old ended, new stored")
    # a new request that does NOT name an old one leaves it (complements / unrelated)
    n_before = len(live)
    I.apply_changes(_anlam({"tur": "rica", "davranis": "uslup", "yon": "azalt", "gecerlilik": "kalici",
                            "alinti": "az soru sor", "yerine": []}), "ve bir de az soru sor")
    check(len(R.active(cur, 1500.0)) == n_before + 1, "an unrelated new request does not end the standing ones")
    # a restart does not bring the lifted one back
    R.reset_for_tests(str(TMP / "lift.json"), keep_file=True)
    check(short.id not in {r.id for r in R.active(cur, 1500.0)}, "lifted request stays lifted after a restart")


def context_shows_ids():
    from core.mind import rapport as R
    from core.understanding import context as C

    R.reset_for_tests(str(TMP / "ctx.json"))
    r = R.accept("uslup", "azalt", "Eray: kısa", gecerlilik="kalici", current={"tur": "oyun", "medya": ""},
                 soz="kısa anlat", yerine=())
    with patch("core.narration.active", lambda: False):
        modes = C._modes()
    got = modes["gecerli_ricalar"]
    check(got and got[-1]["rica_id"] == r.id and got[-1]["soz"] == "kısa anlat", f"model sees id + his words: {got}")


def wiring():
    bc = (ROOT / "core" / "brain_context.py").read_text(encoding="utf-8")
    check("turn_facts.turn_facts(message, anlam_box=anlam_box)" in bc and "protect=(_screen, _agreed" in bc,
          "one section in the shared turn-context builder (chat and tool lane), protected from the budget cut")
    tc = (ROOT / "mind" / "turn_control.py").read_text(encoding="utf-8")
    check('turn_facts.note(text, anlam, spoken=kaynak == "voice")' in tc, "the gate passes the captured input channel")
    from core import self_knowledge

    check(any("konuşma tanıma" in x for x in self_knowledge.facts(1.0e9)),
          "she knows his voice reaches her through a transcription (chat, life loop and live voice read these facts)")
    from core.understanding import capabilities as CAP

    # 2026-12-08 (fixP, M2): "bağırma" went to media_control (the Windows volume); her own speaking level is
    # `system_settings action=voice`, which lives in the sistem family, and the media family is about what is playing
    check("konuşma ses" not in CAP.CATALOG["medya"].tanim and "bağırma" not in CAP.CATALOG["medya"].tanim,
          "the media family no longer claims her own speaking voice")
    check("KENDİ konuşma sesinin düzeyini" in CAP.CATALOG["sistem"].tanim and "action=voice" in CAP.CATALOG["sistem"].ipucu,
          "her own speaking level belongs to the family that owns system_settings")
    from core import understanding as _U

    check("bağırma" in _U.SYSTEM and "hedef değildir" in _U.SYSTEM, "the prompt says a remark about HOW she speaks needs no hand")


if __name__ == "__main__":
    for fn in (feedback_is_not_an_insult, corrected_reading_reaches_the_turn, job_question_field, standing_requests, standing_lift, context_shows_ids, wiring):
        fn()
        print(f"OK {fn.__name__}")
    print(f"understanding_feedback_test: {PASS} checks passed")
