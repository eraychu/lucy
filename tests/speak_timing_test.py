"""WHEN she talks in his game (Eray 2026-12-13: "ne zaman konuşacağını bilmeli"): core/mind/speak_timing.py.

Fakes only: fake frames for the fast sense, a fake understanding record, a fake voice (say_own), a fake listener. No
model, no capture, no audio, no Lucy.

Checked:
- the fast sense keeps how busy the screen has been (`intensity`): a jump shows as a moment, a still screen as calm;
- comms burst: her look carries "he is speaking now", how much he talked to others, the screen intensity, the game cost
  fact; the instructions describe the "zaman": "sakin" hand; her `soyle` with "sakin" is HELD (nothing voiced);
- the held line is released at the calm-window fact (through `self_act.seslendir` -> `say_own`), not before; a refusal of
  a moment that was not quiet keeps it waiting; it drops when he talks to her, when she gives it up, when a new line
  replaces it, and at the engineering freeze guard — every end is a fact in her next look;
- her game notes round-trip (written from her decision's "oyun_notu", read back in her look);
- what followed her last in-game line reaches her (his words to her, his voice to others, nothing);
- no speech starts while his voice is active (the listener / floor are checked before her voice).
"""
import os
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import config.settings  # noqa: E402,F401  (.env loads first; env below is written after it)

TMP = Path(tempfile.mkdtemp(prefix="speak_timing_"))
os.environ["JARVIS_LOG_DIR"] = str(TMP / "logs")
os.environ["JARVIS_WILL_FILE"] = str(TMP / "will.json")
os.environ["JARVIS_MISSIONS_DIR"] = str(TMP / "missions")
os.environ["JARVIS_LUCY_ALAN_DIR"] = str(TMP / "alan")
os.environ["JARVIS_LUCY_ALAN_INDEX"] = str(TMP / "idx" / "alan_index.json")
os.environ["JARVIS_LIFE_FILE"] = str(TMP / "life.json")
os.environ["JARVIS_RAPPORT_FILE"] = str(TMP / "rapport.json")
os.environ["JARVIS_COMMITMENTS_FILE"] = str(TMP / "commitments.json")

from core import inner_monologue  # noqa: E402
from core import memory_gist  # noqa: E402
from core.mind import initiative, self_act, speak_timing as ST, urges  # noqa: E402
from core.mind import self_loop as SL  # noqa: E402
from core.understanding import overheard  # noqa: E402
from tests.fast_sense_test import Rig, frame_of, steady  # noqa: E402

VALORANT = "VALORANT-Win64-Shipping.exe"
PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def an(t=None, etk="oyun", ani=(("ani_id", "x"), ("tur", "ekran"), ("guc", 0.5))):
    return SL.An(id="a", t=time.time() if t is None else t, olaylar=("seyir_ani",), durtuler=frozenset(),
                 ayrinti=(), varlik="present", uzaktan=False, eray_etkinlik=etk, eray_tonu="", since_chat=4000.0,
                 sikilma=0.1, enerji=0.7, ani=ani)


QUIET = {"aktif": True, "pencere_sn": 20.0, "simdi": 0.01, "ort": 0.02, "tepe": 0.05, "ekran_ani": 0, "ses_ani": 0,
         "son_ani_sn": None, "ses_kat": 1.0, "sakin_ornek": 9, "ornek": 80}
BUSY = dict(QUIET, simdi=0.35, ekran_ani=6, ses_ani=4, son_ani_sn=0.4, sakin_ornek=0)


class World:
    """His game on screen, the senses faked; `say` records what reached her voice."""

    def __init__(self):
        self.said = []
        self.intensity = dict(QUIET)
        self.say_result = None
        self.last_chat = 0.0
        self.ctx = initiative.Context(activity="oyun", title="VALORANT  ", idle_sec=0, audio=0.1, fullscreen=True,
                                      since_chat=1e9)
        self._p = []

    def _say_own(self, text, intent="kendi", composed_at=None, picture_at=None):
        self.said.append(text)
        if self.say_result is not None:
            return self.say_result
        return SimpleNamespace(spoken=True, text=text, reason="", matched="", matched_at=0.0)

    def __enter__(self):
        ps = [patch("perception.anticheat.protected_game", lambda fresh=False: VALORANT),
              patch.object(initiative, "last_context", lambda: self.ctx),
              patch.object(initiative, "work_activity", lambda: "oyun"),
              patch.object(initiative, "lucy_audible", lambda: False),
              patch.object(initiative, "last_chat_at", lambda: self.last_chat),
              patch.object(initiative, "note_callout_unanswered", lambda now=None: None),
              patch.object(ST, "intensity", lambda now=None: dict(self.intensity)),
              patch.object(inner_monologue, "say_own", self._say_own),
              patch.object(self_act, "_sessiz_saat", lambda an: False),
              patch.object(self_act, "_rahatla", lambda an: None),
              patch.object(SL, "acilis_tamam", lambda: True),
              patch.dict(inner_monologue._state, {"listener": None, "speaker": None})]
        for p in ps:
            p.start()
        self._p = ps
        ST.install_for_tests(threads=False)
        overheard.reset_for_tests()
        urges.floor_set("bos")
        SL._S["sonuclar"].clear()
        return self

    def __exit__(self, *exc):
        for p in reversed(self._p):
            p.stop()
        ST.reset_for_tests()
        overheard.reset_for_tests()
        urges.floor_set("bos")
        return False


def heard(text, kime, ago):
    overheard.note(text, SimpleNamespace(kime=kime, guven=0.9), spoken=True, now=time.time() - ago)


def last_rows():
    return list(SL._S["sonuclar"])


# ------------------------------------------------------------------ the sense
def sense_intensity():
    rig = Rig(cfg={"seyirci.game_sample_hz": 4.0})
    rng = np.random.RandomState(3)
    frames, base = steady(rng, 40)
    rig.run(frames)
    it = rig.sense.intensity(20.0)
    check(it["aktif"] and it["ekran_ani"] == 0 and it["son_ani_sn"] is None and it["ornek"] > 0,
          f"a still screen: no moment, samples kept: {it}")
    check(it["simdi"] < 0.08, f"still screen reads still: {it['simdi']}")
    rig.run([frame_of(250)] * 2)
    it = rig.sense.intensity(20.0)
    check(it["ekran_ani"] >= 1 and it["son_ani_sn"] is not None and it["son_ani_sn"] < 1.0,
          f"a jump is a moment just now: {it}")
    rig.run(steady(rng, 60, base=np.full((54, 96, 3), 250))[0])
    later = rig.sense.intensity(5.0)
    check(later["ekran_ani"] == 0 and later["son_ani_sn"] > 5.0 and later["sakin_ornek"] >= 2,
          f"after it settles the window holds no moment, the calm samples count: {later}")
    rig.gate = "kapalı"
    rig.step()
    check(rig.sense.intensity()["aktif"] is False, "gated off: not sampling, no screen facts claimed")


# ------------------------------------------------------------------ comms burst -> facts, she can wait
def comms_burst_she_can_wait():
    with World() as w:
        w.intensity = dict(BUSY)
        for i, ago in enumerate((30, 18, 9, 2)):
            heard(f"B site {i}", "baska", ago)
        urges.floor_set("eray")
        a = an()
        blok = SL._ani_blogu(a)
        check("Eray şu an konuşuyor." in blok, f"he is speaking now: {blok!r}")
        check("takımına söylediklerinin üstüne biner" in blok, "the cost of her voice in his game is a fact")
        sec = SL._b_oyun(a)
        for want in ("4 sözünü duydu (4 tanesi başkasına)", "ekranda 6 ani değişim, seste 4 ani patlama",
                     "Ekran şu an ani bir değişimin içinde", "hareketli kalmaya devam ediyor", "Bu oyun için kendi notun yok."):
            check(want in sec, f"game section has {want!r}: {sec!r}")
        check("B site" not in sec, "his words to others are counted, never quoted")
        check('"zaman": "simdi"' in SL.TALIMAT and '"sakin"' in SL.TALIMAT and '"oyun_notu"' in SL.TALIMAT,
              "the instructions describe her timing hand and her game note")
        k = SL.coz('{"karar": "soyle", "soz": "Bu raundu temiz aldın.", "zaman": "sakin", "oyun_ani": "canlı raunt",'
                   ' "neden": "konuşuyor, sonra söylerim"}')
        check(k is not None and ST.zaman_of(k) == "sakin", "her answer parses with her timing choice")
        rec = ST.after_decision(k, a)
        check(rec.get("zaman") == "sakin" and rec.get("oyun_ani") == "canlı raunt", f"journal facts: {rec}")
        out = self_act._soyle(k, a)
        check(out["durum"] == "basladi" and "sakinleşince" in out["neden"], f"held, honestly: {out}")
        check(w.said == [], "nothing voiced while he talks")
        check("Beklettiğin bir söz var" in SL._b_az_once(a) and "temiz aldın" in SL._b_az_once(a),
              "her next look shows the held line")
        check(ST.tick() == "bekliyor" and w.said == [], "floor his: the line keeps waiting")
        check(ST.zaman_of(SL.coz('{"karar": "soyle", "soz": "x", "neden": "y"}')) == "simdi", "default is now")


# ------------------------------------------------------------------ release on calm / stale / replaced
def held_line_lifecycle():
    with World() as w:
        a = an()
        k = SL.coz('{"karar": "soyle", "soz": "Alım evresinde söyleyeyim: güzel çıktın.", "zaman": "sakin", "neden": "n"}')
        self_act._soyle(k, a)
        w.intensity = dict(BUSY)
        check(ST.tick() == "bekliyor" and not w.said, "a burst on screen: not calm yet")
        w.intensity = dict(QUIET)
        heard("rotate", "baska", 1.0)
        check(ST.tick() == "bekliyor" and not w.said, "he spoke to teammates a moment ago: not calm yet")
        overheard.reset_for_tests()
        w.say_result = SimpleNamespace(spoken=False, text="", reason="zemin dolu", matched="", matched_at=0.0)
        check(ST.tick() == "bekliyor" and ST.pending(), "the floor was taken at that instant: still held")
        w.say_result = None
        w.said.clear()
        check(ST.tick() == "soylendi" and w.said == [k.soz], f"calm window: released through her voice path {w.said}")
        check(ST.pending() == "", "nothing held any more")
        rows = last_rows()
        check(rows[-1]["durum"] == "yapildi" and "sakin bir anda söyledin" in rows[-1]["neden"],
              f"the release is a fact for her: {rows[-1]}")
        check("sakin bir an bekleyip söyledin" in ST.tepki_olgusu(), "her last line remembers it waited")

        # stale: the freeze guard
        self_act._soyle(k, a)
        h = ST._S["held"]
        check(ST.tick(now=h["t"] + 181.0) == "dustu" and "sakin bir an gelmedi" in last_rows()[-1]["neden"],
              "no calm moment within the engineering guard: dropped, and she is told")
        # he talked to her meanwhile
        self_act._soyle(k, an(t=time.time()))
        w.last_chat = time.time() + 1.0
        check(ST.tick(now=time.time() + 2.0) == "dustu" and "seninle konuştu" in last_rows()[-1]["neden"],
              "he spoke to her: the held line does not land inside their talk")
        w.last_chat = 0.0
        # replaced by a newer one / given up / superseded by an immediate line
        self_act._soyle(k, an())
        k2 = SL.coz('{"karar": "soyle", "soz": "Başka bir şey.", "zaman": "sakin", "neden": "n"}')
        self_act._soyle(k2, an())
        check("Başka bir şey." in ST.pending() and "yerine yenisini" in last_rows()[-1]["neden"], "newer line replaces")
        hic = SL.coz('{"karar": "hic", "neden": "boşver", "bekleyen": "birak"}')
        check(ST.after_decision(hic, an()).get("bekleyen") == "birak" and ST.pending() == "", "she gives it up")
        self_act._soyle(k2, an())
        k3 = SL.coz('{"karar": "soyle", "soz": "Şimdi diyorum.", "neden": "n"}')
        w.said.clear()
        check(self_act._soyle(k3, an())["durum"] == "yapildi" and w.said == ["Şimdi diyorum."] and ST.pending() == "",
              "an immediate line supersedes the held one")


# ------------------------------------------------------------------ notes
def notes_round_trip():
    from core.play import notes

    with World():
        key = ST.game_key()
        check(key == notes.game_key(VALORANT, "VALORANT  ") and "|valorant" in key, f"key = exe + title stem: {key}")
        k = SL.coz('{"karar": "hic", "neden": "n", "oyun_notu": "Alım evresinde konuşunca cevap veriyor; raunt içinde susuyor."}')
        rec = ST.after_decision(k, an())
        check(str(rec.get("oyun_notu", "")).startswith("Not yazıldı"), f"written: {rec}")
        check(last_rows()[-1]["tur"] == "oyun_notu" and "oyun notuna yazmak" in SL._b_az_once(an()),
              "the hand's answer reaches her next look")
        sec = SL._b_oyun(an())
        check("Bu oyun için kendi notların" in sec and "raunt içinde susuyor" in sec, f"read back in her look: {sec!r}")
        text = notes.read_full(key) or ""
        check(text.count("\n") == 1 and text.startswith("- ") and "Alım evresinde" in text, "a dated line, only her words")
        with patch.object(initiative, "last_context", lambda: initiative.Context("oyun", "", 0, 0, True, 1e9)), \
                patch("perception.anticheat.protected_game", lambda fresh=False: ""):
            r2 = ST.after_decision(k, an())
            check("belli değil" in r2.get("oyun_notu", ""), "no game to key: nothing written, said so")


# ------------------------------------------------------------------ his reaction
def reaction_reaches_her():
    with World():
        t0 = time.time() - 30.0
        ST.note_spoken("Güzel clutch.", now=t0)
        check("Ardından ne sana bir şey dedi ne de mikrofon" in ST.tepki_olgusu(), "nothing followed: said so")
        heard("bir sağda", "baska", 20.0)
        r = ST.tepki_olgusu()
        check("10 sn sonra konuştu (başkasına)" in r and "bir sağda" not in r, f"his voice to others, unquoted: {r!r}")
        with patch.object(memory_gist, "_records", lambda: [{"role": "user", "text": "şimdi değil Lucy", "at": t0 + 5}]):
            r = ST.tepki_olgusu()
        check("5,0 sn sonra sana «şimdi değil Lucy» dedi" in r, f"his words to her: {r!r}")
        with patch.object(initiative, "work_activity", lambda: "kodlama"), \
                patch("perception.anticheat.protected_game", lambda fresh=False: ""):
            ST.note_spoken("kod hakkında", now=time.time())
            check(SL._b_oyun(an(etk="kodlama")) == "", "not in a game: no game section")
        check("Güzel clutch." in ST.tepki_olgusu(), "a line outside a game does not overwrite the game line")


# ------------------------------------------------------------------ his voice wins at the last instant
def no_speech_over_his_voice():
    with World():
        urges.floor_set("eray")
        check(ST.calm_now() == (False, "Eray konuşuyor"), "floor his: not calm")
        urges.floor_set("bos")
        li = SimpleNamespace(is_user_speaking=lambda: True)
        with patch.dict(inner_monologue._state, {"listener": li}):
            check(ST.calm_now() == (False, "Eray konuşuyor"), "the listener hears him: not calm")
        check(ST.calm_now() == (True, ""), "quiet voice + quiet screen: calm")
    spoke = []
    sp = SimpleNamespace(is_speaking=lambda: False, speak=lambda *a, **k: spoke.append(a) or True)
    li = SimpleNamespace(is_user_speaking=lambda: True)
    with patch.dict(inner_monologue._state, {"speaker": sp, "listener": li}):
        res = inner_monologue.say_own("Bunu şimdi söylüyorum.")
    check(not res.spoken and res.reason.startswith("meşgul") and spoke == [],
          f"his voice active: her voice never starts ({res.reason})")
    check(any(res.reason.startswith(p) for p in ST._YENIDEN_DENE), "that refusal keeps a held line waiting")


def no_orders_in_facts():
    src = Path(ST.__file__).read_text(encoding="utf-8")
    for w in ("lütfen", "yapmalı", "sus ", "sessiz kal", "konuşmamalı", "alım evres", "buy phase"):
        check(w not in src.casefold(), f"speak_timing has no order / per-game rule: {w!r}")


def main():
    for fn in (sense_intensity, comms_burst_she_can_wait, held_line_lifecycle, notes_round_trip, reaction_reaches_her,
               no_speech_over_his_voice, no_orders_in_facts):
        fn()
    print(f"SPEAK TIMING TESTS PASSED ({PASS} checks)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
