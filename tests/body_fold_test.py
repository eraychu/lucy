"""Wave 2c / 1d (2026-12-12): Eray's `beden` clip and `git` walk requests are folded into HER hand.

The quick lane no longer moves her for them (`beden.anlama_oynatir` off, the default; on = the rollback): the turn goes to her
full reply and her own tags do the act (`[anim: <id>]`, `[yuru: <place>]`). What this file pins:
  - ONE hand vocabulary: every move / place the understanding can read as his request is a move / place her tag can name,
    and the teaching lines are generated from those tables (no second list);
  - the request is a FACT with his words and the body's true outcome, also when her reply carried no tag (nothing forces her);
  - a walk her tag carries out for his request keeps the source `istek` (quiet hours never held back a walk he asked for), no dice;
  - the understanding hands the request to the fact (`turn_control._start_understanding`).
No Qt, no network, no model.

Run: python tests/body_fold_test.py
"""
from __future__ import annotations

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

TMP = Path(tempfile.mkdtemp(prefix="body_fold_"))
for _k, _n in (("JARVIS_LOG_DIR", "logs"), ("JARVIS_LIFE_FILE", "life.json"), ("JARVIS_WILL_FILE", "will.json"),
               ("JARVIS_RAPPORT_FILE", "rapport.json"), ("JARVIS_COMMITMENTS_FILE", "commitments.json"),
               ("JARVIS_ABSENCE_FILE", "absence.json"), ("JARVIS_ACTIVITY_FILE", "activity.json"),
               ("JARVIS_LUCY_STATE_FILE", "lucy_state.json")):
    os.environ[_k] = str(TMP / _n)

from core import posture, state_manager  # noqa: E402
from core.lucy_presence import parse_directives  # noqa: E402
from core.mind import gesture as G, initiative as I  # noqa: E402
from core.understanding import schema  # noqa: E402

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def anlam(*items, kime="lucy"):
    return SimpleNamespace(kime=kime, hizli_eylem=[SimpleNamespace(ad=a, nesne=n) for a, n in items], durum_degisikligi=[],
                           changes=lambda: [])


def one_vocabulary():
    """Everything the quick lane could do is nameable by her tags, from the same tables (S2 of 1d)."""
    for clip in schema.BEDEN_EYLEMLERI:
        check(parse_directives(f"[anim: {clip}]")[1] == clip, f"[anim: {clip}] names the clip the understanding can read")
    for place in schema.GIT_HEDEFLERI:
        check(I.walk_tag(f"[yuru: {place}]") == place and place in I.yer_etiketleri(), f"[yuru: {place}] names the place")
    line = I.yuru_satiri()
    check(I.YURU_SATIRI == line, "the constant IS the generated line")
    for place in I.yer_etiketleri():
        check(f"{place} = " in line, f"the walk line explains {place} from the table")
    check("sözle de sözsüz de çalışır" in line, "the walk line says a tag acts with or without words")
    from core.brain_context import directive_instruction

    t = directive_instruction()
    check("sözle de sözsüz de çalışır" in t, "the clip line says a tag acts with or without words")
    check("cartwheel" in t and "flip_back" in t, "the moves Eray can ask for that the catalogue does not describe are named")
    import re

    for clip in schema.BEDEN_EYLEMLERI:
        named = re.search(rf"(?<![\w]){clip}(?![\w])", t) is not None
        if clip in ("walk", "run", "come_back", "run_away", "sit_on_window"):
            # S3: walking has its own hand (`[yuru:]`), a window seat its own way: no clip tag is offered for them
            check(not named, f"the clip line does not offer {clip} as a clip tag")
        elif clip != "sit":   # `sit` is the posture hand's (its own sentence, only when the body offers it)
            check(named, f"the clip line mentions {clip}")


def teaching_while_seated():
    """The walk tag is taught while she sits / lies (the tag stands her up first), not only while she stands."""
    for seat in ("standing", "sitting", "lying_side"):
        fresh()
        if seat != "standing":
            posture.register_applier(None)
            posture.request(seat, "self", "test seat")
        with World():
            check(I._yuru_satiri_simdi() in I.prompt_line(), f"{seat}: the walk tag is taught")
            if seat == "standing":
                check("otur" not in I.YURU_SATIRI and "yat" not in I.YURU_SATIRI.replace("yatıyorsun",""), "standing: the walk line does not mention sitting at all")
            else:
                check("yürürsen beden seni önce kaldırır" in I.prompt_line(), f"{seat}: the seat is a fact of her body in the line")
    fresh()
    posture.register_applier(None)
    posture.get_machine().base = "falling"
    with World():
        check("Bedenin şu an yürüyebilir" not in I.prompt_line(), "a falling body is not taught a walk it cannot make")


def request_fact_and_outcome():
    G.reset_for_tests()
    wave, walk = anlam(("beden", "wave")), anlam(("git", "kenara_cekil"))
    G.begin_exchange()
    G.note_body_request(wave, "el salla biraz")
    G.note_body_request(walk, "biraz kenara çekil")
    line = I.davet_satiri()
    check("«el salla biraz» (anlama: wave)" in line and "«biraz kenara çekil» (anlama: kenara_cekil)" in line, f"both requests are facts: {line}")
    check(line.count("henüz bir şey yapmadın") == 2, f"nothing yet in this exchange: {line}")
    G.note_clip_act("wave", True)
    G.note_body_act("git", "kenara_cekil", False, "kalkamadın: tutuluyorsun")
    line = I.davet_satiri()
    check("henüz" not in line and "tutuluyorsun" in line, f"the body's own words: {line}")
    # no tag at all: the next exchange settles it, and the fact stays a while (she sees it on her next turn)
    G.reset_for_tests()
    G.begin_exchange()
    G.note_body_request(wave, "el salla")
    G.begin_exchange()
    line = I.davet_satiri()
    check("«el salla»" in line and "bedenin: bir şey yapmadın." in line, f"she did nothing: {line}")
    # an interjection (said while she talks / works): it is NOT a quick item (the quick lane skips the folded items and the loop took
    # the empty result for "done": no act, no reply); her mind gets the words, and nothing counts as done by itself (W2C M1)
    from core.understanding.schema import Anlam, HizliEylem
    from core.understanding.turn import decide_interruption, quick_done, run_quick

    real = Anlam(kime="lucy", anlam="kenara çekilmesini istiyor", guven=0.9, hizli_eylem=(HizliEylem(ad="git", nesne="kenara_cekil"),))
    check(decide_interruption(real, False, "") == "yeni_istek" and decide_interruption(real, False, "job1") == "ekle",
          "an interjected body request reaches her mind (a turn / the running job), never the quick lane")
    check(run_quick(real) == [] and not quick_done(run_quick(real)), "the quick lane does nothing for it, and nothing is not 'done'")
    G.begin_exchange()
    G.note_body_request(walk, "kenara çekil")
    G.begin_exchange()
    check("«kenara çekil»" in I.davet_satiri(), "and the request stays a fact until her tags answer it")
    # rollback: nothing is recorded (the quick lane did it)
    G.reset_for_tests()
    with patch.dict(os.environ, {"JARVIS_BEDEN_ANLAMA_OYNATIR": "1"}):
        G.begin_exchange()
        G.note_body_request(wave, "el salla")
    check(G.body_request_line() == "", "rollback: no request fact")


class Body:
    def __init__(self):
        self.roam_calls = []

    def applier(self, cmd):
        posture.gate(cmd["pose"], cmd["source"], cmd.get("reason", ""))
        return True

    def roam(self, yer):
        self.roam_calls.append(dict(yer))
        return {"durum": "yola_cikti", "neden": ""}


class World:
    def __init__(self, quiet=False):
        why = (lambda action, now=None: "quiet_hours") if quiet else (lambda action, now=None: "allowed")
        self._p = [patch.object(state_manager, "can", lambda action, now=None: not quiet),
                   patch.object(state_manager, "reason", why),
                   patch.object(I, "_ret_istegi", lambda: (1.0, "Eray'a kızgındın")),   # even a furious Lucy: no dice on her own tag
                   patch.object(I, "_yasam_acik", lambda: True)]

    def __enter__(self):
        for p in self._p:
            p.start()
        return self

    def __exit__(self, *exc):
        for p in reversed(self._p):
            p.stop()
        posture.register_applier(None)


def fresh():
    I.reset_for_tests()
    G.reset_for_tests()
    posture.register_applier(None)
    posture.reset_machine()
    b = Body()
    posture.register_applier(b.applier)
    I.register(roam=b.roam)
    return b


def walk_by_tag_answers_his_request():
    b = fresh()
    with World():
        G.begin_exchange()
        G.note_body_request(anlam(("git", "bos_yer")), "boş bir yere git")
        check(G.git_asked(), "his walk request is open")
        ok, res = I.bind_own_words("Tamam, bakıyorum. [yuru: bos_yer]")
        sec = I.son_yuruyus()
    check(ok and b.roam_calls, f"her tag walked, no compliance dice (anger 1.0): {res}")
    check(sec.get("kaynak") == "istek", f"it keeps the source of his request: {sec}")
    check(not G.git_asked() and "doğru yürümeye başladın" in I.davet_satiri(), f"the fact reads her walk: {I.davet_satiri()}")
    # the same tag with no request of his is her own walk
    b = fresh()
    with World():
        ok, _res = I.bind_own_words("Tamam, bakıyorum. [yuru: bos_yer]")
    check(ok and I.son_yuruyus().get("kaynak") == "kendi_sozu", "unasked: her own walk")
    # the body cannot walk (quiet mode): the tag was written, nothing happened, and she is told why
    b = fresh()
    with World(quiet=True):
        G.begin_exchange()
        G.note_body_request(anlam(("git", "bos_yer")), "boş bir yere git")
        ok, res = I.bind_own_words("Gidiyorum. [yuru: bos_yer]")
        line = I.davet_satiri()
    check(not b.roam_calls and "gidemedin" in I.yuruyus_satiri(), f"a refused tag is a fact for her: {I.yuruyus_satiri()}")
    check("bedenin: " in line and "henüz" not in line, f"and her request fact says so: {line}")


def understanding_hands_the_request():
    """`turn_control._start_understanding`: the verdict that lands records the request (default), not on the rollback."""
    from mind import turn_control as TC
    from core.understanding.schema import Anlam, HizliEylem

    verdict = Anlam(kime="lucy", anlam="el sallamasını istiyor", guven=0.9, hizli_eylem=(HizliEylem(ad="beden", nesne="wave"),))

    def run(env):
        G.reset_for_tests()
        with patch.dict(os.environ, env), \
                patch("core.understanding.understand", lambda *a, **k: verdict), \
                patch.object(TC, "_apply_changes", lambda *a, **k: []), \
                patch.object(TC, "_answer_missions", lambda *a, **k: []), \
                patch.object(TC, "_apply_feelings", lambda *a, **k: None), \
                patch.object(TC, "_apply_will", lambda *a, **k: None), \
                patch.object(TC, "_note_acquaintance", lambda *a, **k: None), \
                patch("core.understanding.turn_facts.note", lambda *a, **k: None), \
                patch("core.understanding.overheard.note", lambda *a, **k: None):
            box = TC._start_understanding("el salla")
            box["ev"].wait(5)
            time.sleep(0.05)
        return G.body_request_line()

    line = run({})
    check("«el salla»" in line and "anlama: wave" in line, f"the landed verdict became the request fact: {line}")
    check(run({"JARVIS_BEDEN_ANLAMA_OYNATIR": "1"}) == "", "rollback: no fact (the quick lane does it)")


def silent_reply_still_acts():
    """The silent case (wave2c "otur ve sus": her whole reply was `[anim: sit, ifade: sakin]`, no sentence): the tag must reach the
    turn gate through the brain's timing wrapper, which hides `gate_probe` from the sink; the probe registered on the turn's thread
    (`speech.set_gate_probe`) does. A gate that says no still blocks the tag."""
    import jarvis_bridge
    from core.turn import speech

    def timed(f):   # what `brain.ask` does to the sink: a plain closure, no attributes
        return lambda s: f(s)

    for verdict, want in ((True, ["sit"]), (False, [])):
        sent = []
        b = fresh()
        probe = (lambda v=verdict: v)
        with World(), patch.object(jarvis_bridge, "set_emotion", lambda *a, **k: None), \
                patch.object(jarvis_bridge, "send_action", lambda g, params=None, source="auto": sent.append((g, source)) or True):
            speech.set_gate_probe(probe)
            try:
                sink = timed(lambda s: (_ for _ in ()).throw(AssertionError("a tag-only reply never reaches the sink")))
                speech._wrap_directives(sink)("[anim: sit, ifade: sakin]")
            finally:
                speech.set_gate_probe(None)
        check([g for g, _s in sent] == want, f"tag-only reply, gate {verdict}: {sent}")
        check(all(s == "self" for _g, s in sent), f"her own decision (self): {sent}")
        del b


def main():
    silent_reply_still_acts()
    one_vocabulary()
    teaching_while_seated()
    request_fact_and_outcome()
    walk_by_tag_answers_his_request()
    understanding_hands_the_request()
    print(f"BODY FOLD TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
