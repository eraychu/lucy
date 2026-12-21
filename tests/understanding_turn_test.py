"""A3a — sözün kararı Anlama'dan (ADR-043; plan §6C).

Eskiden sesli söz modele varmadan kelime kapılarından geçiyordu (EXIT/SLEEP alt dizesi, BARE_STOP, "tamam" yutucu, hitap
kalıbı, beden komutu kalıbı, veto, hızlı refleks; görev sürerken PAUSE/RESUME/STOP/is_command). Artık karar anlamdan:
kime söylendi, cevap bekliyor mu, uyku/kapanma/durdurma, hızlı iş. Bu test karar mantığını ve bağlantıyı sınar; anlamanın
kalitesi `tools/understand_eval.py --live` ile gerçek modelde ölçülür.
"""
import contextlib
import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


@contextlib.contextmanager
def sakin_ruh_hali():
    """Gerçek `data/mood.json`'dan yalıt (C3 Task 4): hızlı işin kararı öfkeli Lucy'nin ret teklifine bağlı
    (`soul/veto_gate.offer`); bu testler sakin Lucy'nin kararını sınar."""
    from soul import mood

    old = (mood.MOOD_PATH, mood._STATE, mood._STATE_PATH)
    mood.flush()
    mood.MOOD_PATH = Path(tempfile.mkdtemp(prefix="turn_mood_")) / "mood.json"
    mood._STATE = None
    mood._STATE_PATH = None
    try:
        mood.reset()
        yield
        mood.flush()
    finally:
        mood.MOOD_PATH, mood._STATE, mood._STATE_PATH = old


def A(**over):
    from core.understanding import schema as S

    base = {"kime": "lucy", "anlam": "test", "guven": 0.9, "cevap_gerekir": True}
    base.update(over)
    return S.parse(json.dumps(base, ensure_ascii=False))


def schema_v2():
    from core.understanding import schema as S

    check(S.SCHEMA_VERSION >= 2, "şema sürümü arttı")
    a = A(hizli_eylem=[{"ad": "beden", "nesne": "dance"}, {"ad": "uygulama_ac", "nesne": "spotify"}])
    check(a and [h.ad for h in a.hizli_eylem] == ["beden", "uygulama_ac"], f"hızlı işler okunur: {a}")
    check(A(hizli_eylem=[{"ad": "bilgisayari_bicimlendir"}]) is None, "Lucy'nin listesinde olmayan iş kabul edilmez")
    check(A(hizli_eylem=[{"ad": "beden", "nesne": "uç"}]) is None, "katalogda olmayan beden hareketi kabul edilmez")
    check(A(durum_degisikligi=[{"tur": "programi_kapat"}]) is not None, "kapanma bir durum değişikliği türü")
    from core.understanding.schema import parse
    check(parse(json.dumps({"kime": "lucy", "anlam": "x", "guven": 0.9})).cevap_gerekir is True,
          "cevap_gerekir yoksa varsayılan: cevap ver (güvenli)")


def decide_turn():
    from core.understanding.turn import decide_turn as D

    check(D(None) == "cevap", "anlama yoksa beyin kendisi anlar (kelime yedeği yok)")
    check(D(A(kime="baska")) == "yok_say", "başkasına söylenen sözle tur açılmaz")
    check(D(A(kime="baska", guven=0.4)) == "cevap", "emin değilse yok saymaz (cevap verir)")
    check(D(A(cevap_gerekir=False)) == "geri_bildirim", "'hı hı' gibi geri bildirimde tur açılmaz")
    check(D(A(cevap_gerekir=False, hedefler=[{"eylem": "aç"}])) == "cevap", "hedef varsa geri bildirim sayılmaz")
    check(D(A(durum_degisikligi=[{"tur": "uyu"}])) == "uyu", "uyku isteği")
    check(D(A(durum_degisikligi=[{"tur": "programi_kapat"}], guven=0.95)) == "kapan", "kapanma isteği (yüksek güven)")
    check(D(A(durum_degisikligi=[{"tur": "programi_kapat"}], guven=0.7)) == "cevap",
          "kapanma için güven yetmezse kapanmaz, Lucy konuşur (yanlış kapanma yok)")
    check(D(A(durum_degisikligi=[{"tur": "devam_et"}])) == "devam", "kesilen cevaba devam isteği")
    check(D(A(hizli_eylem=[{"ad": "medya_sonraki"}])) == "hizli", "tek hızlı iş → beyin turu gerekmez")
    check(D(A(hizli_eylem=[{"ad": "medya_sonraki"}], hedefler=[{"eylem": "araştır"}])) == "cevap",
          "hızlı iş + başka hedef → tam tur (iş yarım kalmaz)")
    # 2026-12-08: call-side "Efendim?" read as kime=belirsiz + tekrarla replayed her whole last line. The quick path is
    # only for words said to her; an unclear addressee goes to a full turn (her mind decides with the whole context).
    check(D(A(kime="belirsiz", guven=0.6, hizli_eylem=[{"ad": "tekrarla"}])) == "cevap",
          "belirsiz + tekrarla → tam tur (son cevap kelimesi kelimesine tekrarlanmaz)")
    check(D(A(kime="lucy", hizli_eylem=[{"ad": "tekrarla"}])) == "hizli", "Lucy'ye + tekrarla → hızlı yol (aynı)")
    check(D(A(kime="belirsiz", hizli_eylem=[{"ad": "ses_kis"}])) == "cevap",
          "belirsiz + ses_kis → tam tur (iş kaybolmaz, tam turda araçla yapılır)")
    check(D(A(kime="baska", hizli_eylem=[{"ad": "medya_sonraki"}])) == "yok_say", "başkasına + hızlı iş → yok say (aynı)")
    check(D(A(kime="baska", guven=0.4, hizli_eylem=[{"ad": "tekrarla"}])) == "cevap",
          "emin olunamayan 'başkasına' + hızlı iş de tam tur")
    check(D(A(durum_degisikligi=[{"tur": "programi_kapat"}], guven=0.95,
              hizli_eylem=[{"ad": "tekrarla"}])) == "kapan", "kapan önceliği değişmez")
    check(D(A(kime="belirsiz", durum_degisikligi=[{"tur": "programi_kapat"}], guven=0.95)) == "cevap",
          "belirsiz sözdeki durum değişikliği zaten uygulanmaz (changes() yalnız Lucy'ye söyleneni sayar)")
    o1_alone_vs_company(D)


def o1_alone_vs_company(D):
    """O1 (chat eval 2026-12-14): who heard it is separate from whether it needs a reply. Alone in the room with her
    (no game / call / other voice), an unclear or muttered line goes to HER turn (she may stay quiet); with company the
    old routing stays (side talk is overheard, never answered)."""
    from core.understanding import overheard, turn as T

    with patch.object(T, "company", lambda: False):
        check(D(A(kime="belirsiz", guven=0.6, cevap_gerekir=False)) == "cevap", "alone: unclear casual line -> her turn")
        check(D(A(kime="kendi", guven=0.8, cevap_gerekir=False)) == "cevap", "alone: a mutter in her room -> her turn")
        check(D(A(kime="kendi", guven=0.8, hedefler=[{"eylem": "sil"}])) == "yok_say",
              "alone: a muttered plan is no request to her hands")
        check(D(A(kime="baska", guven=0.8)) == "yok_say", "alone: words to someone else are still not hers")
        check(D(A(kime="lucy", cevap_gerekir=False)) == "geri_bildirim", "alone: 'hı hı' to her stays feedback")
    with patch.object(T, "company", lambda: True):
        check(D(A(kime="belirsiz", guven=0.6, cevap_gerekir=False)) == "geri_bildirim", "company: unclear side talk -> silent")
        check(D(A(kime="kendi", guven=0.8, cevap_gerekir=False)) == "yok_say", "company: a mutter -> not hers (as before)")
    from core.mind import initiative

    with patch.object(initiative, "work_activity", lambda: "oyun"):
        check(T.company(), "in a game (teammates on comms) -> company")
    with patch.object(initiative, "work_activity", lambda: "görüşme"):
        check(T.company(), "in a call -> company")
    with patch.object(initiative, "work_activity", lambda: "odaklı_iş"), \
            patch.object(initiative, "current_activity", lambda: "lucy_ile"), \
            patch.object(overheard, "recent", lambda now=None: []):
        check(not T.company(), "coding, nobody overheard -> alone with her")
        with patch.object(overheard, "recent", lambda now=None: [{"kime": "baska", "soz": "x", "t": 0}]):
            check(T.company(), "he just talked to someone else -> company")
        with patch.object(overheard, "recent", lambda now=None: [{"kime": "kendi", "soz": "x", "t": 0}]):
            check(not T.company(), "his own mutter is no other person")
    with patch.object(initiative, "work_activity", lambda: (_ for _ in ()).throw(TypeError("x"))):
        check(T.company(), "unreadable -> company (fail closed: the old routing)")


def posture_request_goes_to_her_full_reply():
    """Review W2A S2: her posture tag is the only hand for a sit / lie / stand request, so a turn that carries one never
    ends as a quick action, a status line or "feedback" (silent non-action). The other changes of the turn keep working;
    the rollback switch (`beden.anlama_oynatir`) brings the old routing back. Understanding fields only, no words."""
    from core.understanding.turn import decide_turn as D, posture_with_quick

    for tur in ("otur", "uzan", "kalk"):
        check(D(A(durum_degisikligi=[{"tur": tur}], cevap_gerekir=False)) == "cevap", f"{tur} alone, no reply asked -> full reply")
        check(D(A(durum_degisikligi=[{"tur": tur}])) == "cevap", f"{tur} -> full reply")
    check(D(A(durum_degisikligi=[{"tur": "otur"}, {"tur": "sessizlik"}], cevap_gerekir=False)) == "cevap",
          "'otur ve sus' -> full reply (sus is applied by the understanding as before)")
    check(D(A(durum_degisikligi=[{"tur": "otur"}], hizli_eylem=[{"ad": "ses_kis"}])) == "cevap",
          "sit + a quick item -> full reply (the quick item runs silently after it)")
    check(posture_with_quick(A(durum_degisikligi=[{"tur": "otur"}], hizli_eylem=[{"ad": "ses_kis"}])), "…and says so")
    check(not posture_with_quick(A(durum_degisikligi=[{"tur": "otur"}])) and not posture_with_quick(A(hizli_eylem=[{"ad": "ses_kis"}]))
          and not posture_with_quick(A(durum_degisikligi=[{"tur": "otur"}], hizli_eylem=[{"ad": "tekrarla"}])),
          "no quick item / no posture request / only a repeat: not that case")
    check(D(A(hizli_eylem=[{"ad": "ses_kis"}])) == "hizli", "a quick item alone is still the quick lane")
    # The fold (1d): a `beden` clip / `git` walk is her own tag's: the turn is a full reply, never the quick lane.
    for item in ({"ad": "beden", "nesne": "wave"}, {"ad": "beden", "nesne": "sit"}, {"ad": "git", "nesne": "bos_yer"},
                 {"ad": "git", "nesne": "kenara_cekil"}):
        check(D(A(hizli_eylem=[item])) == "cevap", f"{item['ad']} {item['nesne']} -> full reply (her tag)")
    check(D(A(hizli_eylem=[{"ad": "beden", "nesne": "wave"}], cevap_gerekir=False)) == "cevap", "…even when the model said no reply is needed")
    check(D(A(kime="baska", hizli_eylem=[{"ad": "beden", "nesne": "wave"}])) == "yok_say", "not for her: nothing is asked of her body")
    wave_vol = A(hizli_eylem=[{"ad": "beden", "nesne": "wave"}, {"ad": "ses_kis"}])
    check(D(wave_vol) == "cevap" and posture_with_quick(wave_vol), "wave + volume -> full reply, the volume runs silently after it")
    check(not posture_with_quick(A(hizli_eylem=[{"ad": "beden", "nesne": "wave"}])), "a body item alone: nothing left for the late quick path")
    check(not posture_with_quick(A(hizli_eylem=[{"ad": "git", "nesne": "bos_yer"}, {"ad": "tekrarla"}])), "body + repeat: not that case")
    check(D(A(durum_degisikligi=[{"tur": "sessizlik"}], cevap_gerekir=False)) == "geri_bildirim", "sus alone: unchanged")
    check(D(A(kime="baska", durum_degisikligi=[{"tur": "otur"}])) == "yok_say", "not for her: nothing is asked of her body")
    with patch("core.understanding.turn.company", lambda: True):   # someone else hears him: the old routing
        check(D(A(kime="belirsiz", guven=0.6, durum_degisikligi=[{"tur": "otur"}], cevap_gerekir=False)) == "geri_bildirim",
              "unclear addressee: changes() is empty, so no posture request is read from it")
    check(D(A(durum_degisikligi=[{"tur": "uyu"}, {"tur": "otur"}])) == "uyu", "sleep keeps its priority")
    with patch.dict(os.environ, {"JARVIS_BEDEN_ANLAMA_OYNATIR": "1"}):   # rollback: the old routing
        check(D(A(durum_degisikligi=[{"tur": "otur"}], cevap_gerekir=False)) == "geri_bildirim", "rollback: old lane")
        check(D(A(durum_degisikligi=[{"tur": "otur"}], hizli_eylem=[{"ad": "ses_kis"}])) == "hizli", "rollback: old quick lane")
        check(not posture_with_quick(A(durum_degisikligi=[{"tur": "otur"}], hizli_eylem=[{"ad": "ses_kis"}])), "rollback: no late quick")
        check(D(A(hizli_eylem=[{"ad": "beden", "nesne": "wave"}])) == "hizli" and D(A(hizli_eylem=[{"ad": "git", "nesne": "bos_yer"}])) == "hizli",
              "rollback: a body item is the quick lane again")
    # the typed path: "otur ve sus" is not answered with a short line that cannot carry the tag
    from types import SimpleNamespace
    from mind import turn_control as TC

    prompts = []
    fake = SimpleNamespace(generate_live_reaction=lambda p, fallback="": prompts.append(p) or "Tamam.")
    two = A(durum_degisikligi=[{"tur": "otur"}, {"tur": "sessizlik"}])
    with patch.dict(sys.modules, {"core.live_voice": fake}), patch.object(TC, "send_chat"), patch.object(TC, "set_chat_hold"):
        check(not TC._reply_if_only_change(two, "otur ve sus", applied=["sessizlik"]) and not prompts,
              "'otur ve sus' -> not a short change reply: the turn goes on to her full reply")
        mute = A(durum_degisikligi=[{"tur": "sessizlik"}])
        check(TC._reply_if_only_change(mute, "sus", applied=["sessizlik"]), "sus alone is still a short reply")
        with patch.dict(os.environ, {"JARVIS_BEDEN_ANLAMA_OYNATIR": "1"}):
            check(TC._reply_if_only_change(two, "otur ve sus", applied=["otur", "sessizlik"]), "rollback: the old short reply")


def decide_interruption():
    from core.understanding.turn import decide_interruption as I

    check(I(A(durum_degisikligi=[{"tur": "durdur"}]), False) == "durdur", "durdurma")
    check(I(A(durum_degisikligi=[{"tur": "beklet"}]), False) == "duraklat", "bekletme")
    check(I(A(durum_degisikligi=[{"tur": "devam_et"}]), True) == "devam", "duraklatılmışken devam")
    check(I(A(kime="baska"), False) == "surdur", "başkasına söylenen söz işi kesmez")
    check(I(A(cevap_gerekir=False), False) == "surdur", "geri bildirim işi kesmez")
    # CT1 B5 (ADR-049): yeni hedef süren işi iptal etmez — eklenir ("ekle"; eskiden "yeni_istek" işi öldürüyordu).
    check(I(A(hedefler=[{"eylem": "kapat", "nesne": "video"}]), False) == "ekle", "yeni istek süren işe eklenir")
    # Ölçüm 2026-11-19 23:02: model "Spotify'ı aç"ı hem hızlı işe hem hedefe yazdı → gereksiz tam tur.
    from core.understanding.turn import decide_turn as D
    dup = dict(hizli_eylem=[{"ad": "uygulama_ac", "nesne": "spotify"}],
               hedefler=[{"eylem": "aç", "nesne": "Spotify", "yetenek": "uygulama"}])
    check(D(A(**dup)) == "hizli" and I(A(**dup), False) == "hizli", "hızlı işi tekrarlayan hedef tam tur açmaz")
    more = dict(dup, hedefler=dup["hedefler"] + [{"eylem": "söyle", "nesne": "hava durumu", "yetenek": "web"}])
    check(D(A(**more)) == "cevap" and I(A(**more), False) == "ekle", "hızlı iş + başka hedef = tam tur (CT1: eklenir)")
    # Same rule for an interjection: a quick action runs blind only when the words were for her.
    check(I(A(hizli_eylem=[{"ad": "ses_kis"}]), False) == "hizli", "araya giren + Lucy'ye + hızlı iş → hızlı (aynı)")
    check(I(A(kime="belirsiz", hizli_eylem=[{"ad": "ses_kis"}]), False) == "ekle",
          "araya giren belirsiz söz + hızlı iş kör çalışmaz: tam beyne eklenir (iş kaybolmaz)")
    # T6 review S5: an unclear "Efendim?" / "ne dedin?" has nothing to join or re-run (a joined re-run repeats her whole first
    # answer); it is a status question: no cut, her own call whether to say anything. A goal beside it still joins.
    check(I(A(kime="belirsiz", guven=0.6, hizli_eylem=[{"ad": "tekrarla"}]), False) == "durum",
          "araya giren belirsiz 'tekrarla' birleşmez / yeniden çalıştırmaz: durum")
    check(I(A(kime="baska", guven=0.4, hizli_eylem=[{"ad": "tekrarla"}]), False) == "durum", "emin olunamayan 'başkasına' + tekrarla da durum")
    check(I(A(kime="lucy", hizli_eylem=[{"ad": "tekrarla"}]), False) == "hizli", "Lucy'ye + tekrarla → hızlı yol (aynı)")
    check(I(A(kime="belirsiz", hizli_eylem=[{"ad": "tekrarla"}, {"ad": "ses_kis"}]), False) == "ekle",
          "belirsiz tekrarla + başka hızlı iş: iş kaybolmaz, eklenir")
    check(I(A(kime="belirsiz", hizli_eylem=[{"ad": "tekrarla"}], hedefler=[{"eylem": "aç", "nesne": "x", "yetenek": "web"}]),
            False) == "ekle", "belirsiz tekrarla + hedef: eklenir")
    check(I(A(kime="baska", hizli_eylem=[{"ad": "ses_kis"}]), False) == "surdur", "başkasına söz işi kesmez (aynı)")
    check(I(A(kime="baska", guven=0.4, hizli_eylem=[{"ad": "ses_kis"}]), False) == "ekle",
          "emin olunamayan 'başkasına' + hızlı iş de eklenir")
    # Ölçüm 2026-11-19 22:59: "onu bırak, YouTube'u aç" → durdur + hedef; yeni istek kayboluyordu.
    check(I(A(durum_degisikligi=[{"tur": "durdur"}], hedefler=[{"eylem": "aç", "nesne": "YouTube"}]), False)
          == "yeni_istek", "durdur + yeni hedef → eski iş bırakılır, yeni istek yapılır")
    check(I(A(anlam="ne durumda diye soruyor"), False) == "durum", "hedefsiz soru → durum cevabı")
    # Hata avı B7 (2026-11-20): anlaşılamayan söz ("hı hı", arka plan sesi) süren işi kesmez → durum cevabı.
    check(I(None, False) == "durum", "anlaşılamazsa iş sürer, Lucy durumu söyler (anlaşılamayan sözde iş yapılmaz)")


def resume_after_add():
    from core.understanding.turn import decide_interruption as I, resume_after_add as R, pause_with_add as P
    wait = A(durum_degisikligi=[{"tur": "beklet"}], yonlendirme=True)
    check(P(wait, "t1") and not R(wait, True, "t1"), "beklerken düzeltmeyi sakla, devam etme")
    check(not P(A(durum_degisikligi=[{"tur": "beklet"}]), "t1"), "salt beklet ek iş değildir")

    base = dict(durum_degisikligi=[{"tur": "devam_et"}], yonlendirme=True)
    a = A(**base)
    check(I(a, True, "t1") == "ekle", "duraklatılmış işe yönlendirmeli devam_et ekle kararı")
    check(R(a, True, "t1") is True, "duraklatılmış işe eklenen açık devam_et duraklatmayı kaldırır")
    check(R(a, False, "t1") is False, "duraklatılmamışsa resume_after_add yok")
    check(R(a, True, "") is False, "süren iş yoksa resume_after_add yok")
    check(R(None, True, "t1") is False, "anlam yoksa resume_after_add yok")
    check(R(A(durum_degisikligi=[{"tur": "devam_et"}], kime="baska", yonlendirme=True), True, "t1") is False,
          "başkasına söz resume_after_add değil")
    check(R(A(durum_degisikligi=[{"tur": "devam_et"}]), True, "t1") is False, "yonlendirme yoksa resume_after_add yok")
    check(R(A(**dict(base, netlestir="hangi iş?")), True, "t1") is False, "netleştirme resume_after_add değil")
    check(R(A(**dict(base, is_sonucu_sorusu=True)), True, "t1") is False, "sonuç sorusu resume_after_add değil")
    check(R(A(durum_degisikligi=[{"tur": "devam_et"}, {"tur": "beklet"}], yonlendirme=True), True, "t1") is False,
          "başka değişiklik varken resume_after_add yok")
    check(R(A(durum_degisikligi=[{"tur": "devam_et", "is_id": "t2"}], yonlendirme=True), True, "t1") is False,
          "başka işe devam_et resume_after_add değil")


def resume_after_add_wiring():
    import mind.turn_control as TC

    class Ev:
        def wait(self, timeout=None):
            return True

    seen = {}

    def fake_start(text, hints=None, running=None):
        seen["hints"] = hints
        return {"ev": Ev(), "anlam": A(durum_degisikligi=[{"tur": "devam_et"}], yonlendirme=True)}

    with patch.object(TC, "_start_understanding", fake_start), \
            patch.object(TC, "_turn_running", lambda worker=None: "t1"), \
            patch.object(TC, "_log_interruption", lambda *a, **k: None):
        box, act = TC._understand_interruption("devam et, kırmızıyı seç", "önceki", "durum", True, hearing="düşük güven")
    check(isinstance(seen["hints"].get("lucy_su_an"), str) and "duraklatıldı" in seen["hints"]["lucy_su_an"],
          "duraklatılmış iş anlamaya söylenir (lucy_su_an metni)")
    check(seen["hints"].get("duyma") == "düşük güven", "duyma ipucu korunur")
    check(act == "ekle" and box["paused"] is True and box["resume_after_add"] is True and box["running"] == "t1",
          "anlama kutusu paused ve resume_after_add taşır")


def quick_actions_run_verified():
    from core.understanding import turn as T

    calls = []
    with patch("tools.local.media_control", side_effect=lambda a: calls.append(("medya", a)) or "Sonraki parça."), \
         patch.object(T, "_quick_app", lambda n: True), \
         patch("tools.local.open_target", side_effect=lambda t: calls.append(("ac", t)) or "Uygulama başlatıldı: spotify"), \
         patch("jarvis_bridge.send_action", side_effect=lambda i, p=None, source="": calls.append(("beden", i)) or True):
        three = A(hizli_eylem=[{"ad": "medya_sonraki"}, {"ad": "uygulama_ac", "nesne": "Spotify"},
                               {"ad": "beden", "nesne": "dance"}])
        # Default (2026-12-12): a `beden` / `git` item is her own tag's, the quick lane runs the reflex items only.
        done = T.run_quick(three)
        check(("medya", "next") in calls and ("ac", "Spotify") in calls and ("beden", "dance") not in calls, f"reflexler yapılır, beden değil: {calls}")
        check(len(done) == 2 and all(d["ok"] for d in done), f"sonuçlar doğrulanmış kaydedilir: {done}")
        calls.clear()
        with patch.dict(os.environ, {"JARVIS_BEDEN_ANLAMA_OYNATIR": "1"}):   # rollback: the old quick lane does it too
            done = T.run_quick(three)
        check(("medya", "next") in calls and ("ac", "Spotify") in calls and ("beden", "dance") in calls, f"rollback: işler yapılır: {calls}")
        check(len(done) == 3 and all(d["ok"] for d in done), f"rollback: sonuçlar doğrulanmış kaydedilir: {done}")
    with patch.object(T, "_quick_app", lambda n: True), \
            patch("tools.local.open_target", side_effect=lambda t: "AÇMA HATASI: bulunamadı"):
        done = T.run_quick(A(hizli_eylem=[{"ad": "uygulama_ac", "nesne": "spotify"}]))
    check(done and not done[0]["ok"], "başarısız iş 'yaptım' sayılmaz")
    with patch("tools.local.open_target", side_effect=AssertionError("çağrılmamalı")):
        done = T.run_quick(A(hizli_eylem=[{"ad": "uygulama_ac", "nesne": "C:/Windows/System32/cmd.exe"}]))
    check(done and not done[0]["ok"] and T.TAM_TUR_NOTU in done[0]["sonuc"],
          "yol hızlı yoldan açılmaz; ses döngüsü tam tura düşer (beyin + kırmızı çizgi)")


def voice_loop_has_no_keyword_gates():
    src = (ROOT / "mind" / "dialog_loop.py").read_text(encoding="utf-8")
    body = src[src.index("def run_voice_mode"):]
    for gate in ("EXIT_PHRASES", "SLEEP_PHRASES", "BARE_STOP_RE.match", "reason_not_for_jarvis(", "dispatch_action(",
                 "try_fast_reflex(", "_veto_check(", "PAUSE_RE.search", "RESUME_RE.search", "STOP_RE.search",
                 "is_command(", "is_ack("):
        check(gate not in body, f"sesli döngüde kelime kapısı kalmadı: {gate}")
    check("decide_turn(" in body and "_understand_interruption(" in body and "run_quick(" in body,
          "sesli döngü kararını Anlama'dan alır (araya giren söz: yazılı modla ortak _understand_interruption)")
    tc = (ROOT / "mind" / "turn_control.py").read_text(encoding="utf-8")   # Task 0: anlama kapısı kendi modülünde
    check("decide_interruption(" in tc[tc.index("def _understand_interruption"):], "ortak yardımcı Anlama kararı")


def main():
    schema_v2()
    with sakin_ruh_hali():
        decide_turn()
        posture_request_goes_to_her_full_reply()
        decide_interruption()
        resume_after_add()
    resume_after_add_wiring()
    quick_actions_run_verified()
    voice_loop_has_no_keyword_gates()
    print(f"ANLAMA TUR KARARI TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
