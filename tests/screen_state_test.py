"""A4 — Ekran Durumu (ADR-043 A4; docs/archive/plans-2026-11/PLAN_ANLAYAN_LUCY_2026-11-19.md §6F, PLAN_BIRLIKTE_IZLEME §1-B).

Kanıt (2026-11-19 17:32–17:34): Eray videoya tıkladıktan 27 sn sonra Lucy hâlâ "ana sayfadasın / medya oturumu
yok, video görünmüyor" dedi. Kök nedenler: tek otorite yok, "bilinmiyor" = "yok", başlık değişimi kullanılmıyor,
bağlam kırpılıyor, yalnız ana monitör, bayat söz seslendiriliyor.
"""
import os
import sys
import tempfile
import time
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


HOME = "YouTube - Opera"
VIDEO = "(3) Elraenn GTA VI BÖLÜM 2 - YouTube - Opera GX"


def page_parse():
    from perception.screen_state import page_of

    check(page_of(HOME) == ("youtube_ana", ""), f"ana sayfa: {page_of(HOME)}")
    check(page_of(VIDEO) == ("youtube", "Elraenn GTA VI BÖLÜM 2"), f"video sayfası + başlık: {page_of(VIDEO)}")
    check(page_of("Netflix - Google Chrome")[0] == "medya", "başka medya sitesi")
    check(page_of("main.py - Jarvis - Visual Studio Code")[0] == "diger", "medya değil")
    check(page_of("") == ("", ""), "boş")


def timeline_replay():
    """17:32–17:34 olay dizisi: ana sayfa → videoya tıklama → ses başladı."""
    from perception import screen_state as S
    from core import bus

    S.reset_for_tests()
    got = []
    bus.subscribe(bus.SCREEN_STATE, lambda **p: got.append(p.get("kind")), module="screen_state_test")
    mons = [("ana monitör", HOME)]
    S.update(now=100.0, fg=HOME, monitors=mons, audio_level=0.0)
    s0 = S.snapshot()
    check(s0.page == "youtube_ana" and s0.medya.durum == "bilinmiyor",
          f"medya penceresi var, ses yok → bilinmiyor (yok DEĞİL): {s0.medya}")
    pv0 = s0.page_version
    S.update(now=101.0, fg=VIDEO, monitors=[("ana monitör", VIDEO)], audio_level=0.0)
    s1 = S.snapshot()
    check(s1.page == "youtube" and s1.page_title == "Elraenn GTA VI BÖLÜM 2" and s1.page_version > pv0,
          f"başlık değişimi = sayfa değişimi (tıklamadan ≤1 sn): {s1}")
    check(S.stale(pv0), "ana sayfaya dayanan söz artık bayat")
    S.update(now=102.0, fg=VIDEO, monitors=[("ana monitör", VIDEO)], audio_level=0.05)
    s2 = S.snapshot()
    check(s2.medya.durum == "oynuyor" and "ses" in s2.medya.kanit, f"başlık + ses → oynuyor: {s2.medya}")
    check("page_changed" in got and "playback_started" in got, f"olaylar yayınlandı: {got}")
    line = S.prompt_line(now=103.0)
    check("Ekranda şu an" in line and "Elraenn GTA VI BÖLÜM 2" in line and "oynuyor" in line and "sn önce" in line,
          f"bağlam satırı taze ve doğru: {line}")
    check("ana sayfa" not in line.casefold(), "eski 'ana sayfa' bilgisi satırda yok")
    # eval 2026-12-13 f3: a title is not sight — the line says what it is and where sight comes from
    check("pencerenin başlığı" in line and "ekranın içi: görülmedi" in line and "bakman" in line,
          f"başlık görme sayılmaz: {line}")

    # Sessiz sahne: 20 sn'den kısa sessizlik oynamayı bitirmez; uzun sessizlik → bilinmiyor (duraklatıldı DEMEZ)
    S.update(now=110.0, fg=VIDEO, monitors=[("ana monitör", VIDEO)], audio_level=0.0)
    check(S.snapshot().medya.durum == "oynuyor", "kısa sessizlikte oynuyor sürer (watching düşüp kalkmaz)")
    S.update(now=125.0, fg=VIDEO, monitors=[("ana monitör", VIDEO)], audio_level=0.0)
    m = S.snapshot().medya
    check(m.durum == "bilinmiyor" and "duraklatılmış" in m.kanit, f"uzun sessizlik → bilinmiyor: {m}")
    check("playback_paused" in got, "oynatma bitti olayı")


def smtc_and_monitors():
    from perception import screen_state as S

    S.reset_for_tests()
    S.update(now=200.0, fg=VIDEO, monitors=[("ana monitör", VIDEO)], audio_level=0.0,
             smtc={"title": "Elraenn GTA VI BÖLÜM 2", "status": "duraklatildi", "app": "Opera GX", "at": 200.0})
    m = S.snapshot().medya
    check(m.durum == "duraklatildi" and m.kaynak == "smtc", f"Windows medya oturumu kesin kanıt: {m}")
    S.update(now=201.0, fg=VIDEO, monitors=[("ana monitör", VIDEO)], audio_level=0.0,
             smtc={"title": "x", "status": "oynuyor", "app": "Opera GX", "at": 201.0})
    check(S.snapshot().medya.durum == "oynuyor", "SMTC oynuyor")

    S.reset_for_tests()
    S.update(now=300.0, fg="Claude", monitors=[("ana monitör", VIDEO), ("diğer monitör", "Claude")],
             audio_level=0.03)
    s = S.snapshot()
    check(s.page == "youtube" and s.medya.durum == "oynuyor" and s.media_window == VIDEO,
          f"odak 2. monitörde olsa da 1. monitördeki video görülür: {s}")
    line = S.prompt_line(now=301.0)
    check("diğer monitör" in line and "Claude" in line and "ana monitör" in line, f"iki monitör: {line}")

    S.reset_for_tests()
    S.update(now=400.0, fg="main.py - Visual Studio Code", monitors=[("ana monitör", "main.py - Visual Studio Code")],
             audio_level=0.0)
    m = S.snapshot().medya
    check(m.durum == "gorunmuyor", f"medya penceresi ve ses yok → görünmüyor: {m}")
    check(" yok" not in S.media_line().casefold() or "görünmüyor" in S.media_line().casefold(),
          f"'medya yok = video yok' denmez: {S.media_line()}")


def visual():
    from perception import screen_state as S

    S.reset_for_tests()
    S.update(now=500.0, fg=VIDEO, monitors=[("ana monitör", VIDEO)], audio_level=0.05)
    pv = S.snapshot().page_version
    check(S.set_visual("Karakter arabayla kaçıyor, sağ üstte 'Wanted' yazısı", pv, now=501.0), "taze görsel kabul")
    check("Wanted" in S.prompt_line(now=503.0) and "2 sn önce" in S.prompt_line(now=503.0), "görülen sahne yaşıyla")
    check("ekranın içi: görülmedi" not in S.prompt_line(now=503.0), "bir bakış varken 'görülmedi' denmez")
    S.update(now=504.0, fg=HOME, monitors=[("ana monitör", HOME)], audio_level=0.0)
    check(not S.set_visual("eski sayfanın açıklaması", pv, now=505.0), "sayfa değiştiyse eski bakış yazılmaz")
    check("Wanted" not in S.prompt_line(now=505.0), "önceki sayfanın sahnesi 'şimdi' diye gösterilmez")


def freshness_guard():
    from perception import screen_state as S
    from core.mind import voice_gate

    S.reset_for_tests()
    S.update(now=600.0, fg=HOME, monitors=[("ana monitör", HOME)], audio_level=0.0)
    v = S.snapshot().page_version
    said = []

    def produce(_avoid):
        # Söz üretilirken Eray videoya tıkladı
        S.update(now=601.0, fg=VIDEO, monitors=[("ana monitör", VIDEO)], audio_level=0.0)
        return "Hâlâ ana sayfadasın, bir video seçsene."

    with patch("core.mind.voice_gate._proactive_allowed", return_value=(True, "")):
        res = voice_gate.say("watch", produce, lambda t: said.append(t) or True, screen_version=v)
    check(not res.spoken and said == [] and "bayat" in res.reason, f"ekran değiştiyse eski söz söylenmez: {res}")
    v2 = S.snapshot().page_version
    with patch("core.mind.voice_gate._proactive_allowed", return_value=(True, "")):
        res = voice_gate.say("watch", lambda a: "Bu bölüm iyi başladı.", lambda t: said.append(t) or True,
                             screen_version=v2)
    check(res.spoken and said, "ekran aynıysa söz söylenir")


def freshness_wiring():
    att = (ROOT / "perception" / "attention.py").read_text(encoding="utf-8")
    wr = (ROOT / "core" / "watch_react.py").read_text(encoding="utf-8")
    # Tur 2 N3: damga ana monitör karelerine göre (screen_state.frame_stamp); sahne yalnız kareler sayfayı gösteriyorsa
    # otoriteye yazılır (davranış: tests/bug_c_fixes_test.py n3_*).
    check("screen_state.frame_stamp(" in att and "screen_version=stamp" in att
          and "if on_page:\n        screen_state.set_visual(desc, stamp)" in att,
          "dikkat: bakılan anın sürümü olaya girer, sahne otoriteye yazılır")
    # One mind: watch_react writes no lines (no VoiceGate call of its own); narration keeps the freshness guard.
    nar = (ROOT / "core" / "narration.py").read_text(encoding="utf-8")
    check("mind.say(" not in wr and "screen_version=screen_version" in nar,
          "watch_react speaks no line; narration passes the freshness guard")


def consumers():
    from perception import screen_state as S

    S.reset_for_tests()
    S.update(now=time.time(), fg=VIDEO, monitors=[("ana monitör", VIDEO)], audio_level=0.05)
    from tools import video
    with patch("tools.local.media_control", side_effect=AssertionError("PowerShell medya sorgusu çağrılmamalı")):
        line = video._media_line()
    check("Elraenn" in line and "oynuyor" in line and "bulunamadı" not in line, f"watch_context Ekran Durumu'ndan: {line}")
    src = (ROOT / "tools" / "video.py").read_text(encoding="utf-8")
    check("_media_cache" not in src and "_cached_media" not in src, "45 sn medya önbelleği (kopya durum) kalktı")

    brain = (ROOT / "core" / "brain_context.py").read_text(encoding="utf-8")   # Task 0: istem kurulumu mixin'de
    check("screen_state.prompt_line()" in brain and "protect=(_screen,"  in brain,
          "ekran satırı bağlama girer ve KIRPILMAZ")
    from core.brain_prompt import _fit_budget
    big = "x" * 5000
    out, _ = _fit_budget([big, "Ekranda şu an: " + "y" * 3500], 4000, 3000, protect=("Ekranda şu an: " + "y" * 3500,))
    check(out[1].startswith("Ekranda şu an") and len(out[1]) > 3500, "koruma kırpmayı engeller")
    cons = (ROOT / "core" / "nervous_system" / "consciousness.py").read_text(encoding="utf-8")
    check("- Ortam: {r['activity']}" not in cons, "bilinç bloğundaki ham 'Ortam' sözlüğü (kopya) kalktı")
    check("pencerenin başlığı" in cons and "yalnız " in cons and "bakman gerekir" in cons,
          "Omni kapalıyken ortam satırı başlığı başlık diye söyler (eval f3)")

    from core.activity.feeders import media
    from core import activity
    media.reset_for_tests()
    S.reset_for_tests()
    with patch.object(activity, "is_active", return_value=False), \
            patch.object(activity, "touch", return_value=False), \
            patch.object(activity, "start", return_value=type("D", (), {"accepted": True})()) as start:
        S.update(now=time.time(), fg="Claude", monitors=[("ana monitör", VIDEO), ("diğer monitör", "Claude")],
                 audio_level=0.0, smtc={"title": "Elraenn", "status": "oynuyor", "app": "Opera GX", "at": time.time()})
        from perception import omni_watch
        omni_watch._feed_media("Claude")
    check(start.called, "izleme kanıtı: medya penceresi 1. monitörde + SMTC oynuyor (odak 2. monitörde olsa da)")


def vision_on_change():
    from perception import screen_state as S, screen_vision as V

    S.reset_for_tests()
    V.reset_for_tests()
    S.update(now=700.0, fg=VIDEO, monitors=[("ana monitör", VIDEO)], audio_level=0.05)
    snap = S.snapshot()
    check(V.due(700.5, snap, V._STATE, None) == "", "sayfa yerleşmeden bakılmaz")
    check(V.due(701.5, snap, V._STATE, None) == "sayfa değişti", "medya sayfası değişince bakılır")
    S.reset_for_tests()
    S.update(now=700.0, fg="main.py - Visual Studio Code", monitors=[], audio_level=0.0)
    check(V.due(705.0, S.snapshot(), V._STATE, None) == "", "medya olmayan pencerede başlık yeterli (bakış yok)")

    S.reset_for_tests()
    S.update(now=800.0, fg=VIDEO, monitors=[("ana monitör", VIDEO)], audio_level=0.05)
    pv = S.snapshot().page_version
    from PIL import Image
    seen = []

    def analyze(b64, prompt, max_tokens=32):
        seen.append(max_tokens)
        return "GTA VI'da karakter polisten kaçıyor; sağ üstte 'WANTED' yazısı"

    with patch.object(V, "grab_window", return_value=Image.new("RGB", (1280, 720))), \
            patch("tools.vision.analyze_frame_fast", side_effect=analyze):
        check(V.look("sayfa değişti", now=801.0), "bakış yazıldı")
    s = S.snapshot()
    check(s.gorsel and "WANTED" in s.gorsel.metin and s.gorsel.page_version == pv and seen == [160],
          f"görülen sahne bu sayfaya ait, ≤160 token: {s.gorsel}")
    check(V.due(805.0, s, V._STATE, None) == "", "aynı sayfada hemen yeniden bakılmaz")
    V._STATE["hash"] = 0
    check(V.due(900.0, s, V._STATE, (1 << 20) - 1) == "", "C4: tazeleme zamanlayıcısı yok (merak ister)")

    def analyze_while_page_changes(b64, prompt, max_tokens=32):
        S.update(now=820.0, fg=HOME, monitors=[("ana monitör", HOME)], audio_level=0.0)
        return "eski sayfanın sahnesi"

    with patch.object(V, "grab_window", return_value=Image.new("RGB", (64, 64), (255, 255, 255))), \
            patch("tools.vision.analyze_frame_fast", side_effect=analyze_while_page_changes):
        check(not V.look("tazeleme", now=819.0), "bakarken sayfa değiştiyse sahne yazılmaz")
    check(S.snapshot().gorsel is None, "eski sahne yeni sayfaya taşınmaz")

    S.reset_for_tests()
    V.reset_for_tests()
    S.update(now=time.time() - 5, fg=VIDEO, monitors=[("ana monitör", VIDEO)], audio_level=0.05)
    with patch("core.presence.is_away", return_value=True), \
            patch.object(V, "look", side_effect=AssertionError("Eray yokken bakılmaz")):
        check(V.tick() == "", "Eray yokken bakış yok")
    omni = (ROOT / "perception" / "omni_watch.py").read_text(encoding="utf-8")
    check("screen_vision.start()" in omni and "screen_state.start_smtc()" in omni, "Omni açılınca SMTC ve bakış başlar")


def hearing():
    import numpy as np
    from tools import video, video_audio

    check(video._chunk_sec() == 6.0, "izlerken parça 6 sn (eskiden 14)")
    silence = np.zeros(16000 * 6, np.float32)
    check(video_audio.speech_only(silence) is None, "konuşma yoksa (VAD) STT'ye gitmez")
    noise = (np.random.RandomState(0).randn(16000 * 6) * 0.05).astype(np.float32)
    with patch("faster_whisper.vad.get_speech_timestamps", return_value=[]), \
            patch.object(video_audio, "_HTTP") as http:
        check(video_audio.transcribe(noise) == "" and not http.post.called, "müzik/efekt parçası Whisper'a gönderilmez")
    with patch("faster_whisper.vad.get_speech_timestamps", return_value=[{"start": 16000, "end": 40000}]):
        sp = video_audio.speech_only(noise)
    check(sp is not None and len(sp) == 24000, "yalnız konuşma bölümü kırpılır")
    joined = video_audio.join_tail(np.ones(800, np.float32), np.zeros(1000, np.float32))
    check(len(joined) == 1800 and joined[0] == 1.0, "parçalar örtüşür (kelime sınırda bölünmez)")

    from perception import omni_watch, screen_state as S
    S.reset_for_tests()

    class _Rec:
        level = 0.05

    omni_watch._state["recorder"] = _Rec()
    try:
        with patch("tools.window_state.visible_by_monitor", return_value=[("ana monitör", VIDEO)]), \
                patch.object(S, "smtc_now", return_value=None), \
                patch("core.presence.is_away", return_value=False), \
                patch("tools.video.is_listening", return_value=False), \
                patch("tools.video.start_listening") as start:
            omni_watch._update_screen(VIDEO, now=time.time())
        check(start.called and start.call_args.kwargs.get("existing_recorder") is omni_watch._state["recorder"],
              "medya oynamaya başlayınca döküm kendiliğinden başlar (paylaşılan kayıt cihazı)")
    finally:
        omni_watch._state.pop("recorder", None)


def omni_feeds_state():
    from perception import omni_watch, screen_state as S

    S.reset_for_tests()

    class _Rec:
        level = 0.04

    omni_watch._state["recorder"] = _Rec()
    try:
        with patch("tools.window_state.visible_by_monitor", return_value=[("ana monitör", VIDEO)]), \
                patch.object(S, "smtc_now", return_value=None), \
                patch.object(omni_watch, "_listen_while_watching"):
            omni_watch._update_screen(VIDEO, now=time.time())
    finally:
        omni_watch._state.pop("recorder", None)
    s = S.snapshot()
    check(s.page == "youtube" and s.medya.durum == "oynuyor", f"Omni tick'i tek yazar: {s}")


def encounter_only_media_titles():
    """Gemini #1: the media topic of what she saw comes only from a surely recognised streaming tab; again/against/
    bargain/youtube/film/dizi in a mail/chat/editor title yields no topic (the scene she keeps carries none)."""
    from core import watch_react as W
    from perception.screen_state import media_title_of

    check(media_title_of(VIDEO) == "Elraenn GTA VI BÖLÜM 2", f"YouTube video başlığı: {media_title_of(VIDEO)}")
    check(media_title_of("Kızıl Goncalar 12. Bölüm | Netflix - Google Chrome") == "Kızıl Goncalar 12. Bölüm",
          "Netflix sekmesi")
    check(media_title_of("Netflix - Google Chrome") == "", "yalnız servis adı konu değil")
    private = ["Re: try again tomorrow - Gmail - Google Chrome", "against the odds - Outlook",
               "bargain flat offer - WhatsApp", "youtube linki attım - WhatsApp",
               "Fwd: film gecesi planı - Gmail - Opera", "dizi önerileri.txt - Notepad",
               "main.py - youtube_bot - Visual Studio Code", "tatil_2026.mp4 - VLC media player",
               "(2) film izleyelim mi? - Discord"]
    for t in private:
        check(media_title_of(t) == "", f"medya başlığı değil: {t}")
    for i, t in enumerate(private):
        W.note_scene(f"özel pencerede bir sahne {i} görünüyor", diff=0.9, media=t, now=1000.0 + i)
        check((W.last_scene(now=1000.0 + i) or {}).get("medya") == "", f"private title carries no topic: {t}")
    W.note_scene("bir oyun videosu oynuyor, karakter koşuyor", diff=0.9, media=VIDEO, now=2000.0)
    check((W.last_scene(now=2000.0) or {}).get("medya") == "Elraenn GTA VI BÖLÜM 2", "a real video carries its title")


def main():
    page_parse()
    timeline_replay()
    smtc_and_monitors()
    visual()
    freshness_guard()
    freshness_wiring()
    vision_on_change()
    hearing()
    consumers()
    omni_feeds_state()
    encounter_only_media_titles()
    print(f"EKRAN DURUMU TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
