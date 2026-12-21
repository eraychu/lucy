"""Live voice while a tool turn runs (live review 2026-12-08, B3): the line is HER, in the same conversation, speaking to Eray
in the second person, knowing truly what her hands are doing and nothing more.

The four lines of that session this pins (cause, not sentence):
- "Eray'ın «baksana» deyişini duydum…" / "mod hâlâ bende değil": the prompt narrated the interruption in the third person
  inside the user turn ("Sen bir iş yaparken Eray araya girip sordu: «…»", "hiçbir şey yapamazsın, yalnız durumu
  söylersin") and the model wrote about the briefing. Now his words ARE the last user turn, verbatim; the situation is a
  system fact block.
- "ekrana bakıyorum" when the tool had finished 7 s ago: the brain's status label is set at tool start and never
  cleared. Now the facts come from the turn's own tool events (`hands_now`).
- "Nexus'ta bir mod var galiba" (11:32:24): the turn saves its composed answer to the history BEFORE speaking it
  (saved 11:32:10, spoken 11:32:24) and the live prompt showed it. Now the brain MARKS the moment the final answer is
  composed (`lane.mark_answer_composed`); the live prompt hides exactly that row and the facts say "answer written, will
  be voiced" only then (not from the shape of the history: after `need_hands` the line she spoke is a row too).
- "[tavir: gecistirme]" / "[sitem: k719207]": control tags taught by the persona/feelings block were printed and read
  by nothing. Now they leave the line and reach their authorities.
No network: fake LLM client; DB / ledger / events temporary.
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
TMP = Path(tempfile.mkdtemp(prefix="live_voice_hands_"))
os.environ.setdefault("JARVIS_LOG_DIR", str(TMP))
os.environ["JARVIS_COMMITMENTS_FILE"] = str(TMP / "commitments.json")
os.environ["JARVIS_ACTIVITY_FILE"] = str(TMP / "activity.json")
os.environ.setdefault("JARVIS_RAPPORT_FILE", str(TMP / "rapport.json"))
os.environ.setdefault("JARVIS_LUCY_STATE_FILE", str(TMP / "lucy_state.json"))
os.environ.setdefault("JARVIS_GIST_FILE", str(TMP / "gist.jsonl"))

import config.settings  # noqa: E402,F401 — loads .env first; keys are removed AFTER

for _k in [k for k in os.environ if "_API_KEY" in k or k.startswith("AWS_")]:   # numbered Deploy keys, AWS too
    os.environ.pop(_k, None)

PASS = 0


def check(cond, msg=""):
    global PASS
    assert cond, msg
    PASS += 1


class FakeLLM:
    def __init__(self, lines):
        self.lines = list(lines)
        self.calls = []

    def _create(self, **kw):
        self.calls.append(kw)
        text = self.lines.pop(0) if self.lines else ""
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=text), finish_reason="stop")])

    @property
    def chat(self):
        return SimpleNamespace(completions=SimpleNamespace(create=self._create))


def lv():
    from core import live_voice as LV

    return LV


def calm():
    return patch.object(lv(), "_mood_now", lambda: ("neutral", "[RUH HALİ] sakin"))


def fresh():
    """Empty history / ledger / event stream."""
    from core import agent_events as AE
    from core.mind import commitments as C
    from memory import database as DB
    from perception import screen_state as S

    DB.DB_PATH = TMP / f"db_{time.monotonic_ns()}.db"
    DB.initialize()
    C.reset_for_tests(str(TMP / f"c_{time.monotonic_ns()}.json"))
    S.reset_for_tests()
    AE._recent.clear()
    lv()._EXCHANGES.clear()
    lv()._RECENT.clear()
    from core.turn import lane

    lane._COMPOSED.clear()
    return C, DB, AE


def event(AE, kind, task, name, ago, **extra):
    AE._recent.append({"ts": time.time() - ago, "kind": kind, "task_id": task, "name": name, **extra})


def msgs_text(fake, role="system"):
    out = []
    for m in fake.calls[0]["messages"]:
        if m["role"] == role:
            out.append(m["content"] if isinstance(m["content"], str) else " ".join(b.get("text", "") for b in m["content"]))
    return "\n".join(out)


def job_with_events():
    """A running tool job: see_screen finished 7 s ago, web_search running for 3 s."""
    C, DB, AE = fresh()
    DB.save_message("user", "Marvel Rivals'ta noktalı görüntü nasıl düzelir?")
    C.begin("noktalı görüntü nasıl düzelir", task_id="tk1")
    event(AE, "tool_started", "tk1", "see_screen", 14)
    event(AE, "tool_finished", "tk1", "see_screen", 7, ok=True, status="ok")
    event(AE, "tool_started", "tk1", "web_search", 3)
    return C, DB, AE


def hands_state():
    LV = lv()
    C, DB, AE = fresh()
    check(LV.hands_now() == {}, "iş yokken eller boş")
    C.begin("fiyat araştırması", task_id="tk9")
    h = LV.hands_now()
    check(h["task_id"] == "tk9" and h["open"] == [] and h["done"] == [], f"iş var, araç yok: {h}")
    event(AE, "tool_started", "tk9", "web_search", 12)
    event(AE, "tool_started", "tk9", "see_screen", 20)
    event(AE, "tool_finished", "tk9", "see_screen", 14, ok=True, preview="SIZMAMALI: araç çıktısı")
    event(AE, "tool_started", "tk-eski", "read_file", 5)            # başka turun aracı: sayılmaz
    event(AE, "tool_started", "tk9", "web_read", 4, background=True)   # arka plan kaydı: sayılmaz
    h = LV.hands_now()
    check([n for n, _ in h["open"]] == ["web_search"] and [n for n, _ in h["done"]] == ["see_screen"], f"{h}")
    check(h["goal"] == "fiyat araştırması", h)
    check("SIZMAMALI" not in repr(h), "araç çıktısı hiçbir yerde taşınmaz (yalnız ad ve zaman)")
    AE._recent.clear()
    event(AE, "tool_started", "tk9", "web_search", 5000)               # ölü kayıt: bitişi hiç yazılmamış
    check(LV.hands_now()["open"] == [], "çok eski, bitmemiş araç kaydı çalışıyor sayılmaz")
    # İki aynı adlı araç: biri bitti → biri hâlâ açık.
    AE._recent.clear()
    event(AE, "tool_started", "tk9", "web_search", 30)
    event(AE, "tool_started", "tk9", "web_search", 20)
    event(AE, "tool_finished", "tk9", "web_search", 10)
    check(len(LV.hands_now()["open"]) == 1 and len(LV.hands_now()["done"]) == 1, "eşleşme sayı olarak yürür")


def istem_sozu_son_mesaj_ve_gercek_durum():
    LV = lv()
    job_with_events()
    fake = FakeLLM(["İnternette bakıyorum, bulunca söylerim."])
    with patch.object(LV, "_ds", fake), calm():
        out = LV.status_reply("Baksana.", "ekrana bakıyorum")   # the brain's status label is STALE (tool finished)
    last = fake.calls[0]["messages"][-1]
    check(last == {"role": "user", "content": "Baksana."}, f"son mesaj Eray'ın sözü, olduğu gibi: {last}")
    every = " ".join(m["content"] if isinstance(m["content"], str) else str(m["content"]) for m in fake.calls[0]["messages"])
    for third in ("araya girip sordu", "yalnız durumu söylersin", "hiçbir şey yapamazsın", "İşi bırakmadan"):
        check(third not in every, f"üçüncü şahıs anlatı / senaryo yönergesi istemde yok: {third}")
    sys_txt = msgs_text(fake)
    check("[ELLERİN ŞU AN" in sys_txt and "internet araması" in sys_txt and "ekran bakışı" in sys_txt, sys_txt[-900:])
    check("web_search" not in every and "see_screen" not in every, "araç adı sızmaz")
    check("«noktalı görüntü nasıl düzelir»" in sys_txt, "süren iş Eray'ın sözüyle")
    check("[ARAYA GİRME]" in sys_txt and "son mesaj onun sözü" in sys_txt, "durum bir olgu olarak sistemde")
    check("henüz hazır değil" in sys_txt and "cevabını yazdın" not in sys_txt, "cevap hazır değil olgusu")
    check(out == "İnternette bakıyorum, bulunca söylerim.", out)


def eller_bos_ve_bayat_etiket():
    LV = lv()
    C, DB, AE = fresh()
    DB.save_message("user", "bak ekrana")
    C.begin("ekrana bak", task_id="tk2")
    event(AE, "tool_started", "tk2", "see_screen", 14)
    event(AE, "tool_finished", "tk2", "see_screen", 7)
    fake = FakeLLM([""])
    with patch.object(LV, "_ds", fake), calm():
        out = LV.status_reply("Baksana.", "ekrana bakıyorum")   # status label is stale: the tool finished 7 s ago
    sys_txt = msgs_text(fake)
    check("Şu an hiçbir araç çalıştırmıyorsun" in sys_txt and
          "Çağrısı biten araçlar (başarı kanıtı değil): ekran bakışı" in sys_txt, sys_txt[-700:])
    check("Şu an yaptığın: ekrana bakıyorum" not in sys_txt, "bayat etiket olgu gibi sunulmaz")
    check(out == "", f"çalışan araç yokken yedek 'Şu an …' yok (yalan olurdu): {out!r}")
    event(AE, "tool_started", "tk2", "web_search", 2)
    with patch.object(LV, "_ds", FakeLLM([""])), calm():
        out2 = LV.status_reply("Ne yapıyorsun?", "ekrana bakıyorum")
    check(out2 == "Şu an internette arama yapıyorum." or out2.startswith("Şu an "), f"gerçekten çalışan araç yedek olur: {out2!r}")
    from core.turn import activity_label as AL
    check(out2 == f"Şu an {AL.label('web_search')}.", out2)


def cevap_yazildi_ama_soylenmedi():
    LV = lv()
    C, DB, AE = fresh()
    DB.save_message("user", "Marvel Rivals'ta noktalı görüntü nasıl düzelir?")
    C.begin("noktalı görüntü", task_id="tk3")
    event(AE, "tool_started", "tk3", "web_search", 20)
    event(AE, "tool_finished", "tk3", "web_search", 18)
    final = "[anim: nod]\nBaktım. Nexus'ta bunu kaldıran modlar var ama önermem."
    DB.save_message("assistant", final)   # composed, not spoken
    from core.turn import lane

    lane.mark_answer_composed(final, tid="tk3")   # what the brain does right before it saves the final answer
    fake = FakeLLM(["Cevap hazır, birazdan söylerim."])
    with patch.object(LV, "_ds", fake), calm():
        LV.status_reply("Onu nasıl düzelteceğim?", "internette arama yapıyorum")
    sys_txt = msgs_text(fake)
    check("Nexus" not in sys_txt and "modlar" not in sys_txt, f"işin söylenmemiş cevabı konuşma geçmişinde görünmez: {sys_txt[-600:]}")
    check("Marvel Rivals'ta noktalı görüntü nasıl düzelir?" in sys_txt, "Eray'ın mesajı geçmişte kalır")
    check("cevabını yazdın" in sys_txt and "birazdan sesli söylenecek" in sys_txt and "henüz hazır değil" not in sys_txt, sys_txt[-600:])
    # Aynı konuşma, iş sürmüyorken (olay tepkisi): söylenmiş cevap geçmişte görünür.
    fake2 = FakeLLM(["Tamam."])
    with patch.object(LV, "_ds", fake2), calm():
        LV.generate_live_reaction("Eray seslendi.")
    check("Nexus" in msgs_text(fake2), "iş yokken (olay tepkisi) önceki cevap geçmişte görünür")


def etiketler_sozden_cikar_sahibine_gider():
    LV = lv()
    job_with_events()
    got = {}
    fake = FakeLLM(["Bağırmadım, sert söyledim. [sitem: k719207] [tavir: gecistirme]"])
    with patch.object(LV, "_ds", fake), calm(), \
            patch("core.mind.will.note_reply", lambda raw, *a, **k: got.setdefault("will", raw)), \
            patch("soul.mood.note_voiced", lambda raw: got.setdefault("mood", raw)):
        out = LV.status_reply("Niye bağırıyosun?", "")
    check(out == "Bağırmadım, sert söyledim.", f"etiketsiz söz: {out!r}")
    check("[tavir: gecistirme]" in got.get("will", "") and "[sitem: k719207]" in got.get("mood", ""),
          f"etiketler sahiplerine ham haliyle gitti: {got}")
    check("sitem" not in " ".join(LV._RECENT) and "tavir" not in " ".join(LV._RECENT), "tekrar ipucuna etiket girmez")
    # Olay tepkisi: etiket temizlenir; C4 izleyicisi (keep_silent) ham satırını okur.
    with patch.object(LV, "_ds", FakeLLM(["Geldim. [tavir: diretme]"])), calm():
        check(LV.generate_live_reaction("Uyandın.") == "Geldim.", "olay tepkisinden de etiket çıkar")
    with patch.object(LV, "_ds", FakeLLM(["Hmm. [his: huzur 0.4]"])), calm():
        check(LV.generate_live_reaction("Sahne.", keep_silent=True) == "Hmm. [his: huzur 0.4]",
              "keep_silent: izleyicinin kendi etiketi çağırana ham gider")
    # security review #10: a reaction to an EVENT is not her answer to his proposal: its stance tag never reaches his request
    # (will.note_reply); her mood mark and body tag still reach their owners
    ev = {"will": [], "mood": [], "init": []}
    with patch.object(LV, "_ds", FakeLLM(["Geldim. [tavir: diretme] [sitem: k719207] [yuru: bos_yer]"])), calm(),             patch("core.mind.will.note_reply", lambda raw, *a, **k: ev["will"].append(raw)),             patch("soul.mood.note_voiced", lambda raw: ev["mood"].append(raw)),             patch("core.mind.initiative.note_reply", lambda raw, *a, **k: ev["init"].append(raw)):
        check(LV.generate_live_reaction("Ekranda bir bildirim açıldı.") == "Geldim.", "olay tepkisi etiketsiz")
    check(ev["will"] == [] and len(ev["mood"]) == 1 and len(ev["init"]) == 1,
          f"olay tepkisinin tavır etiketi isteğe gitmez, sitem ve yürüyüş etiketi sahibine gider: {ev}")


def ayni_islte_onceki_sozler_gercek_tur_olur():
    LV = lv()
    job_with_events()
    f1 = FakeLLM(["Efendim, buradayım."])
    with patch.object(LV, "_ds", f1), calm():
        LV.status_reply("Luce", "")
    f2 = FakeLLM(["Aramaya devam ediyorum."])
    with patch.object(LV, "_ds", f2), calm():
        LV.status_reply("Onu nasıl düzelteceğim?", "")
    roles = [(m["role"], m["content"]) for m in f2.calls[0]["messages"] if m["role"] != "system"]
    check(roles == [("user", "Luce"), ("assistant", "Efendim, buradayım."), ("user", "Onu nasıl düzelteceğim?")],
          f"aynı işteki önceki söz ve karşılığı gerçek sohbet turu: {roles}")
    # Başka iş: temiz başlar.
    C, DB, AE = fresh()
    C.begin("başka iş", task_id="tk-baska")
    f3 = FakeLLM(["Tamam."])
    LV._EXCHANGES.append(("tk1", "Luce", "Efendim."))
    with patch.object(LV, "_ds", f3), calm():
        LV.status_reply("Ne oldu?", "")
    check([m["role"] for m in f3.calls[0]["messages"] if m["role"] != "system"] == ["user"], "başka işin sözleri taşınmaz")


def verdigi_sozler_ve_ortak_olgular():
    LV = lv()
    job_with_events()
    fake = FakeLLM(["Tamam."])
    with patch.object(LV, "_ds", fake), calm(), \
            patch("core.mind.rapport.standing_lines", lambda *a, **k: ["Eray'a verdiğin sözler:", "- «uzun anlatma» (bugün 11:40, şimdilik)"]),             patch("core.understanding.turn_facts.reading_for", lambda said: "[KONUŞMA TANIMA]: duyulan: «Luce»; büyük olasılıkla kastedilen: «Lucy»."):
        LV.status_reply("Luce", "")
    sys_txt = msgs_text(fake)
    check("«uzun anlatma»" in sys_txt and "bugün 11:40" in sys_txt, "Eray'ın ricası canlı cevaba da girer (beynin kaynağı)")
    check("kastedilen: «Lucy»" in sys_txt, "yanlış duyulan sözün düzeltilmiş okuması bağlamda (turn_facts)")
    check(LV._voice_identity() in sys_txt and "sesli okunur" in sys_txt, "ortam: sesli duyulur olgusu (kimlik sonu)")
    from core import self_knowledge as SK
    hearing = [x for x in SK.facts() if "konuşma tanıma" in x]
    check(not hearing or hearing[0] in sys_txt, "konuşma tanıma olgusu (self_knowledge, beyinle aynı kaynak) bağlamda")


def kaynak_yok_olsa_da_ses_olur():
    """A fact source that cannot be read leaves her without that fact, never without a voice."""
    LV = lv()
    job_with_events()
    fake = FakeLLM(["Buradayım."])
    with patch.object(LV, "_ds", fake), calm(), patch.object(LV, "hands_now", side_effect=RuntimeError("x")):
        out = LV.status_reply("Efendim?", "")
    check(out == "Buradayım.", out)


def kacis_sonrasi_cevap_yazildi_sayilmaz():
    """M1 (live review 2026-12-08): after a `need_hands` escape the line she SPOKE is an assistant row right after his message.
    That is not "the job's answer is written": the flag the brain sets when the FINAL answer is composed decides."""
    LV = lv()
    from core.turn import lane

    C, DB, AE = fresh()
    DB.save_message("user", "Bak buldum Reflection Quality bak hangisini seçiyim")
    DB.save_message("assistant", "Bir bakayım, ekrana göz atıyorum.")   # spoken BEFORE the escape
    C.begin("reflection quality", task_id="tk4")
    event(AE, "tool_started", "tk4", "see_screen", 4)
    check(not LV._answer_composed("tk4") and not LV._answer_composed(), "the history shape no longer says 'answer written'")
    fake = FakeLLM(["Bakıyorum, bulunca söylerim."])
    with patch.object(LV, "_ds", fake), calm():
        LV.status_reply("Ne oldu?", "")
    sys_txt = msgs_text(fake)
    check("henüz hazır değil" in sys_txt and "cevabını yazdın" not in sys_txt and "birazdan sesli" not in sys_txt, sys_txt[-700:])
    check("Bir bakayım, ekrana göz atıyorum." in sys_txt, "the line she really spoke stays in the history she sees")
    # the brain marks the final answer BEFORE saving its row (core/brain.py), then the row follows
    final = "Reflection Quality için Yüksek seçili görünüyor, onu Orta yap."
    lane.mark_answer_composed(final, tid="tk4")
    check(LV._answer_composed("tk4") and LV._answer_composed(), "marked: the answer is composed")
    fake2 = FakeLLM(["Cevap hazır."])
    with patch.object(LV, "_ds", fake2), calm():
        LV.status_reply("Ne oldu?", "")
    check("Bir bakayım, ekrana göz atıyorum." in msgs_text(fake2) and "Yüksek seçili" not in msgs_text(fake2),
          "marked but the row is not saved yet: her spoken line stays, nothing to hide")
    DB.save_message("assistant", final)
    fake3 = FakeLLM(["Cevap hazır."])
    with patch.object(LV, "_ds", fake3), calm():
        LV.status_reply("Ne oldu?", "")
    sys3 = msgs_text(fake3)
    check("Yüksek seçili" not in sys3, "the unspoken final answer is hidden from the live line")
    check("Bir bakayım, ekrana göz atıyorum." in sys3, "…but not the line she spoke before it")
    check("cevabını yazdın" in sys3 and "henüz hazır değil" not in sys3, sys3[-500:])
    # the turn closes: the mark goes with it (single authority, cleared at turn end)
    import threading

    lane._OWNERS[threading.get_ident()] = "tk4"
    lane._TURN.state = {"owner": threading.get_ident(), "job_tid": "tk4", "tids": []}
    lane.end_turn(final, True)
    check(not LV._answer_composed("tk4"), "end_turn clears the mark")


def soylenmeyen_satir_hicbir_sey_yazmaz():
    """M3 (live review 2026-12-08): a line that is dropped unspoken must not count as voiced. `commit=False` hands back the line
    and the commit; tags / repeat guard / exchange record are written only by `.commit()` (once)."""
    LV = lv()
    job_with_events()
    got = {"will": [], "mood": [], "init": []}
    with patch.object(LV, "_ds", FakeLLM(["Bağırmadım, sert söyledim. [sitem: k719207] [tavir: gecistirme]"])), calm(), \
            patch("core.mind.will.note_reply", lambda raw, *a, **k: got["will"].append(raw)), \
            patch("soul.mood.note_voiced", lambda raw: got["mood"].append(raw)), \
            patch("core.mind.initiative.note_reply", lambda raw, *a, **k: got["init"].append(raw)):
        line = LV.status_reply("Niye bağırıyosun?", "", commit=False)
        check(isinstance(line, LV.SpokenLine) and line == "Bağırmadım, sert söyledim.", repr(line))
        check(not any(got.values()), f"nothing reached the tag owners before the line is voiced: {got}")
        check(not LV._RECENT and not LV._EXCHANGES, "the repeat guard and the exchange record are untouched")
        # (the caller drops the stale line here: it never calls commit() → still nothing)
        check(not any(got.values()) and not LV._RECENT, "a dropped line commits nothing")
        line.commit()
        check(len(got["will"]) == 1 and "[tavir: gecistirme]" in got["will"][0] and "[sitem: k719207]" in got["mood"][0]
              and len(got["init"]) == 1, f"voiced: the tags reach their owners: {got}")
        check(list(LV._RECENT) == ["Bağırmadım, sert söyledim."] and len(LV._EXCHANGES) == 1, "voiced: memory + exchange")
        line.commit()
        check(len(got["will"]) == 1 and len(LV._RECENT) == 1 and len(LV._EXCHANGES) == 1, "commit runs once")
        # the default (commit=True) is the old behaviour: written at once, a plain str
        got["will"].clear()
        LV._RECENT.clear()
        LV._EXCHANGES.clear()
    with patch.object(LV, "_ds", FakeLLM(["Bakıyorum. [tavir: sakin]"])), calm(), \
            patch("core.mind.will.note_reply", lambda raw, *a, **k: got["will"].append(raw)):
        out = LV.status_reply("Ne yapıyorsun?", "")
    check(type(out) is str and out == "Bakıyorum." and len(got["will"]) == 1 and len(LV._EXCHANGES) == 1,
          f"default commit=True: unchanged behaviour: {out!r}")
    # silent line: nothing to commit even when committed
    with patch.object(LV, "_ds", FakeLLM(["[SESSIZ]"])), calm():
        quiet = LV.status_reply("Peki.", "", commit=False)
    quiet.commit()
    check(quiet == "" and len(LV._EXCHANGES) == 1, "a silent line records nothing")


def is_sorusu_olgu_olarak_verilir():
    """A7 (11:32:24: "büyük ihtimalle film grain ya da dithering…", "bir şey buldum"): the understanding read the interjection as
    the question the running job is itself answering (`Anlam.is_sonucu_sorusu`) → the live line is GIVEN that as a fact (the
    answer is the job's, not known yet; she may only say where the job stands). Any other words: the prompt is as before."""
    import json

    from core.understanding import turn_facts as TF
    from core.understanding.schema import parse

    LV = lv()
    base = {"kime": "lucy", "anlam": "işin sorusunu tekrar soruyor", "guven": 0.9, "cevap_gerekir": True,
            "bekleyen_sorular": [], "durum_degisikligi": [], "hedefler": [], "hizli_eylem": []}
    asked = "Onu nasıl düzelteceğim bu oyunda?"
    TF.reset_for_tests()
    TF.note(asked, parse(json.dumps({**base, "is_sonucu_sorusu": True}, ensure_ascii=False)))
    TF.note("Baksana.", parse(json.dumps({**base, "is_sonucu_sorusu": False}, ensure_ascii=False)))
    TF.note("Lucy?", parse(json.dumps(base, ensure_ascii=False)))   # the model skipped the field
    job_with_events()
    fake = FakeLLM(["Hâlâ arıyorum, sonucu iş bitince söylerim."])
    with patch.object(LV, "_ds", fake), calm():
        out = LV.status_reply(asked, "internette arama yapıyorum")
    sys_txt = msgs_text(fake)
    check("[SORU İŞİN KENDİ KONUSU]" in sys_txt and "henüz bilinmiyor" in sys_txt and "tahmin" in sys_txt, sys_txt[-900:])
    check("[ELLERİN ŞU AN" in sys_txt and "henüz hazır değil" in sys_txt, "the true state of her hands stays in the prompt")
    check(out == "Hâlâ arıyorum, sonucu iş bitince söylerim.", out)
    for other in ("Baksana.", "Lucy?", "Ne yapıyorsun?"):
        job_with_events()
        fake2 = FakeLLM(["Bakıyorum."])
        with patch.object(LV, "_ds", fake2), calm():
            LV.status_reply(other, "internette arama yapıyorum")
        check("SORU İŞİN KENDİ KONUSU" not in msgs_text(fake2), f"{other!r}: not read as the job's question → prompt as before")
    # the job's answer is already written: the line is not to recite it piecemeal (fact differs, the question is the same)
    C, DB, AE = fresh()
    DB.save_message("user", "Marvel Rivals'ta noktalı görüntü nasıl düzelir?")
    C.begin("noktalı görüntü", task_id="tk3")
    event(AE, "tool_started", "tk3", "web_search", 20)
    event(AE, "tool_finished", "tk3", "web_search", 18)
    from core.turn import lane

    final = "Baktım, ayarlardan kapatılıyor."
    DB.save_message("assistant", final)
    lane.mark_answer_composed(final, tid="tk3")
    fake3 = FakeLLM(["[SESSIZ]"])
    with patch.object(LV, "_ds", fake3), calm():
        out3 = LV.status_reply(asked, "internette arama yapıyorum")
    sys3 = msgs_text(fake3)
    check("SORU İŞİN KENDİ KONUSU" in sys3 and "birazdan sesli söylenecek" in sys3 and "henüz bilinmiyor" not in sys3, sys3[-700:])
    check("ayarlardan" not in sys3 and out3 == "", "the written answer is still not shown to the live line")
    # a stand-in understanding without the field (old callers / tests) never raises
    TF.note("eski", SimpleNamespace(heard_corrections=lambda t: ()))
    check(not TF.job_question_for("eski") and not TF.job_question_for(""), "no field: not a job question")
    TF.reset_for_tests()


def main():
    hands_state()
    istem_sozu_son_mesaj_ve_gercek_durum()
    eller_bos_ve_bayat_etiket()
    cevap_yazildi_ama_soylenmedi()
    kacis_sonrasi_cevap_yazildi_sayilmaz()
    soylenmeyen_satir_hicbir_sey_yazmaz()
    etiketler_sozden_cikar_sahibine_gider()
    ayni_islte_onceki_sozler_gercek_tur_olur()
    verdigi_sozler_ve_ortak_olgular()
    kaynak_yok_olsa_da_ses_olur()
    is_sorusu_olgu_olarak_verilir()
    print(f"CANLI SES ELLER TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
