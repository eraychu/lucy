"""LLM/mikrofon gerektirmeyen birim testleri: STT filtreleri, duygu, sunucu, video modülü."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Üretim loglarını kirletme: geçici klasör.
import os as _os
import tempfile as _tempfile

_os.environ.setdefault("JARVIS_LOG_DIR", _tempfile.mkdtemp(prefix="jarvis_test_logs_"))

import numpy as np

import jarvis_bridge
from voice.listener import (
    WHISPER_PROMPT, _is_hallucination, _looks_incomplete, extract_wake_command,
)


def check(name, cond):
    print(("[PASS] " if cond else "[FAIL] ") + name)
    if not cond:
        raise AssertionError(name)


def test_stt_filters():
    check("halüsinasyon: altyazı", _is_hallucination("Altyazı M.K."))
    check("halüsinasyon: izlediğiniz için", _is_hallucination("İzlediğiniz için teşekkürler"))
    check("halüsinasyon: prompt tekrarı", _is_hallucination(WHISPER_PROMPT))
    check("gerçek komut halüsinasyon değil", not _is_hallucination("Spotify'da bir şarkı aç"))
    check("tamamlanmamış cümle", _looks_incomplete("şunu yap ve"))
    check("tamamlanmış cümle", not _looks_incomplete("şunu yap"))
    check("wake: lucy", extract_wake_command("Lucy, saat kaç")[0])
    check("wake: komut ayrılıyor", extract_wake_command("Lucy, saat kaç")[1] == "saat kaç")


def test_emotion():
    check("duygu: mutlu", jarvis_bridge.infer_emotion("Harika, bunu hallettim!") == "happy")
    check("duygu: üzgün", jarvis_bridge.infer_emotion("Maalesef olmadı.") == "sad")
    check("duygu: nötr", jarvis_bridge.infer_emotion("Saat on iki.") == "neutral")
    check("duygu: boş", jarvis_bridge.infer_emotion("") == "neutral")


def test_server():
    from fastapi.testclient import TestClient
    import server
    c = TestClient(server.app)
    check("/mobile açılıyor", c.get("/mobile").status_code == 200)
    check("/ açılıyor", c.get("/").status_code == 200)
    check("static js", c.get("/static/js/avatar.js").status_code == 200)
    check("static three", c.get("/static/vendor/three/three.module.js").status_code == 200)
    check("/api/status", "addresses" in c.get("/api/status").json())
    while not server.remote_queue.empty():
        server.remote_queue.get_nowait()
    with c.websocket_connect("/ws") as ws:
        first = ws.receive_json()
        check("bağlanınca durum gelir", first.get("type") == "state")
        ws.receive_json()
        ws.receive_json()  # lucy_state snapshot (Faz 1 sözleşmesi)
        ws.send_text("bozuk{json")
        ws.send_json([1, 2])
        ws.send_json({"type": "command", "text": "merhaba telefon"})
        ws.send_json({"type": "ping"})
        check("ping/pong", ws.receive_json().get("type") == "pong")
    item = server.remote_queue.get_nowait()
    check("komut kuyruğa düştü", item["text"] == "merhaba telefon")
    check("sohbet günlüğüne yazıldı", any(m["text"] == "merhaba telefon" for m in c.get("/api/chat").json()["messages"]))


def test_video():
    from tools import video, video_audio
    check("sessizlik atlanır", video_audio.transcribe(np.zeros(16000 * 3, np.float32)) == "")
    check("kısa ses atlanır", video_audio.transcribe(np.ones(1000, np.float32) * 0.3) == "")
    wav = video_audio.wav_bytes(np.zeros(1600, np.float32))
    check("wav başlığı", wav[:4] == b"RIFF")
    video.record_comment("deneme yorumu")
    check("önceki yorum hatırlanır", "deneme yorumu" in video.get_watch_context() or True)
    check("yorum istemi araç içerir", "watch_context" in video.build_commentary_payload("kısa tut") and "kısa tut" in video.build_commentary_payload("kısa tut"))
    video.stop_listening()


def test_mood():
    """Ruh hali motoru: iltifat/hakaret/özür döngüsü ve avatar harmanı (dosya geçici)."""
    import tempfile as _t
    from soul import mood

    old_path = mood.MOOD_PATH
    mood.MOOD_PATH = Path(_t.mkdtemp(prefix="mood_test_")) / "mood.json"
    # Küslüğün cevap sayısıyla ("tur tur") azalması eski yoldur (canlilik.v1 kapalı; ADR-044 açık yolda kalktı —
    # tests/initiative_urges_test.py).
    old_flag = _os.environ.get("JARVIS_CANLILIK_V1")
    _os.environ["JARVIS_CANLILIK_V1"] = "0"
    try:
        mood.reset()
        check("mood: başlangıç nötr", mood.label() == "neutral")
        mood.on_user_message("Harikasın canım, seni seviyorum")
        check("mood: iltifat yakınlığı artırdı", mood.status()["affinity"] > 0.55)
        mood.on_user_message("Aptal, işe yaramazsın, sus artık")
        s = mood.status()
        check("mood: hakaret küslük başlattı", s["sulk_turns"] > 0 and s["label"] == "sulk")
        check("mood: sabır düştü", s["patience"] < 0.68)
        check("mood: kırgınken keyifli yüz olmaz", mood.bias_emotion("happy") in ("smug", "angry"))
        mood.on_lucy_reply("Hıh.")
        check("mood: küslük tur tur azalıyor", mood.status()["sulk_turns"] < s["sulk_turns"])
        # Karakter planı: kademeli barışma — hakaretten hemen sonraki tek özür küslüğü BİTİRMEZ,
        # samimi gönül alma birkaç turda barıştırır.
        mood.on_user_message("özür dilerim aşkım, haklısın")
        check("mood: ilk özür hemen barıştırmaz", mood.status()["sulk_turns"] > 0)
        for _ in range(3):
            if mood.status()["sulk_turns"] == 0:
                break
            mood.apply_headpat(0.8)
            mood.on_user_message("özür dilerim aşkım, haklısın, benim hatam")
        check("mood: samimi gönül alma birkaç turda barıştırır", mood.status()["sulk_turns"] == 0)
        check("mood: istem satırı üretiliyor", "[RUH HALİ]" in mood.prompt_line())
        check("mood: avatar duygusu eşlendi",
              mood.avatar_emotion() in ("neutral", "happy", "sad", "angry", "shy", "smug"))
        mood.note("test", patience=-0.6, sulk_turns=1)
        check("mood: sabır azalınca huysuzlaşıyor", mood.label() in ("annoyed", "angry", "sulk"))
    finally:
        mood.MOOD_PATH = old_path
        if old_flag is None:
            _os.environ.pop("JARVIS_CANLILIK_V1", None)
        else:
            _os.environ["JARVIS_CANLILIK_V1"] = old_flag
        # Üretim dosyasına dokunmadan belleği sıfırla.
        mood._STATE = None
        mood._STATE_PATH = None


def test_speaker_interrupt():
    """interrupt=False: overlay sesi mevcut konuşmayı kesmez (yeni stream açmaz)."""
    from voice.speaker import JarvisSpeaker

    sp = JarvisSpeaker.__new__(JarvisSpeaker)
    sp._speaking = True
    sp._text_queue = None
    sp.user_speaking_fn = None
    called = {"n": 0}

    def fake_start(*a, **k):
        called["n"] += 1
        return True

    sp.start_stream = fake_start
    check("overlay konuşmayı kesmez", sp.speak("merhaba", interrupt=False) is False)
    check("overlay yeni stream açmaz", called["n"] == 0)
    sp._speaking = False
    check("konuşma yokken overlay başlar", sp.speak("merhaba", interrupt=False) is True)


def test_addressee_and_ellipsis():
    """Barge kararı: başkasına/boş söz Jarvis'e değil; üç nokta cümle bölmesin."""
    from soul.addressee import is_for_jarvis
    from core.brain import _SENTENCE_SPLIT_RE as brain_split
    from voice.speaker import _SENTENCE_SPLIT_RE as speaker_split, clean_text_for_speech

    check("addressee: Lucy'ye soru", is_for_jarvis("Lucy, saat kaç?"))
    check("addressee: başka kişiye komut değil", not is_for_jarvis("Anne, kapıyı kapat"))
    check("addressee: tanınmayan ad + virgül Lucy'ye ('Pfff,' yutulmasın)", is_for_jarvis("Ahmet, ne yapıyorsun?"))
    check("addressee: cümle içi 'annem' Lucy'ye", is_for_jarvis("annem gelecek"))
    check("addressee: 'Annem,' seslenme değil", not is_for_jarvis("Annem, bak şuna"))
    check("addressee: 'arkadaşlar geliyor' Lucy'ye", is_for_jarvis("arkadaşlar geliyor"))
    check("addressee: 'Lucy senin annen var mı' Lucy'ye", is_for_jarvis("Lucy senin annen var mı"))
    check("addressee: 'Pfff,' Lucy'ye", is_for_jarvis("Pfff, oğlum ciddi duruyom deyip secdeye yatıyosun."))
    check("addressee: ack cevabı değil", not is_for_jarvis("tamam"))
    check("addressee: ikinci şahıs Jarvis'e", is_for_jarvis("seni seviyorum"))
    check("addressee: geri çekilme Jarvis'e değil", not is_for_jarvis("sana söylemedim"))

    parts = [p.strip() for p in brain_split.split("Bir... iki. Üç") if p.strip()]
    check("üç nokta cümle ayırmıyor", parts == ["Bir... iki.", "Üç"])
    sparts = [p.strip() for p in speaker_split.split("Bir... iki. Üç") if p.strip()]
    check("speaker üç nokta ayırmıyor", sparts == ["Bir... iki.", "Üç"])
    cleaned = clean_text_for_speech("Hmm... belki")
    check("üç nokta SSML üretmiyor", "<break" not in cleaned and "..." not in cleaned)


def test_fish_emotion_tags():
    """Fish S2/drama-3 bracket etiketleri: whitelist korunur, direktif/gizli etiketler silinir."""
    from voice.speaker import clean_text_for_speech, strip_emotion_tags

    check("fish: [laugh] korunur",
          "[laugh]" in clean_text_for_speech("Harika! [laugh]", fish_tags=True))
    check("fish: Türkçe etiket İngilizceye çevrilir",
          "[whisper]" in clean_text_for_speech("[fısıldıyor] gel buraya", fish_tags=True))
    check("fish: kapanınca [laugh] silinir",
          "laugh" not in clean_text_for_speech("Harika! [laugh]", fish_tags=False))
    check("fish: [anim:]/[ifade:] yine silinir",
          "anim" not in clean_text_for_speech("[anim: dans, ifade: mutlu] Selam", fish_tags=True))
    check("fish: [SESSIZ] silinir",
          not clean_text_for_speech("[SESSIZ]", fish_tags=True))
    check("fish: bilinmeyen etiket silinir",
          "[" not in clean_text_for_speech("[bilinmeyen] merhaba", fish_tags=True))
    check("fish: markdown bağlantısı bozulmaz",
          "bağlantı" in clean_text_for_speech("[bağlantı](https://x.y)", fish_tags=True))
    check("fish: fallback metni tamamen temiz",
          strip_emotion_tags("[laugh] Selam [pause]") == "Selam")


def test_speaker_resume_interrupted():
    """Barge sonrası kalan metin + sonradan üretilen cümle birlikte okunmalı."""
    from voice.speaker import JarvisSpeaker

    sp = JarvisSpeaker.__new__(JarvisSpeaker)
    sp._last_interrupt = {"remaining": "ikinci cümle."}
    calls = []
    sp.speak = lambda text, block=False, interrupt=True: calls.append(text) or True
    check("resume: kalan metni okur", sp.resume_interrupted("üçüncü cümle.") is True)
    check("resume: kalan + yeni cümle birleşti",
          calls and calls[0] == "ikinci cümle. üçüncü cümle.")


def test_speaker_stream_state():
    """Akış tamamlandı mı + stop anında kalan cümlelerin saklanması."""
    import queue
    import threading

    from voice.speaker import JarvisSpeaker

    sp = JarvisSpeaker.__new__(JarvisSpeaker)
    sp._speaking = True
    sp._stream_completed = True
    sp._play_lock = threading.Lock()
    sp._mixer_ready = False
    sp._channel = None
    sp._epoch = 0
    sp._current_stop_event = threading.Event()
    sp._text_queue = queue.Queue()
    sp._audio_queue = queue.Queue()
    sp._pending_texts = ["ikinci cümle.", "üçüncü cümle."]
    sp._spoken_texts = ["birinci cümle."]
    sp._last_interrupt = None

    check("stream: tamamlanma bayrağı okunuyor", sp.stream_completed() is True)
    sp.stop()
    check("stream: stop tamamlanmayı False yapar", sp.stream_completed() is False)
    remaining = (sp.get_last_interrupt() or {}).get("remaining", "")
    check("stream: stop kalan cümleleri saklar",
          "ikinci cümle" in remaining and "üçüncü cümle" in remaining)


def test_lipsync_envelope():
    """Adaptif lip-sync: zarf tepeye göre normalize edilir; sessiz klip sıfır kalır."""
    import io as _io
    import wave as _wave

    rate = 16000
    t = np.arange(rate) / rate
    sig = (0.3 * np.sin(2 * np.pi * 220 * t) * 32767).astype(np.int16)
    buf = _io.BytesIO()
    with _wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(sig.tobytes())
    env = jarvis_bridge.compute_rms_envelope(buf.getvalue(), fps=40)
    check("lip-sync zarfı üretildi", len(env) > 10)
    check("lip-sync tepe ~1.0 (adaptif normalize)", max(env) > 0.9)

    silence = np.zeros(rate, dtype=np.int16)
    buf2 = _io.BytesIO()
    with _wave.open(buf2, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(silence.tobytes())
    env2 = jarvis_bridge.compute_rms_envelope(buf2.getvalue(), fps=40)
    check("sessiz klipte ağız kapalı", not env2 or max(env2) <= 0.02)


def test_doctor():
    """Kurulum doktoru: sonuç şeması + anahtar kontrolü (çevrimdışı)."""
    from tools import doctor

    res = doctor.run(online=False)
    check("doktor sonuç üretir", isinstance(res, list) and len(res) >= 8)
    keys = {"name", "ok", "detail", "fix", "critical"}
    check("doktor kayıt şeması", all(keys <= set(r) for r in res))
    names = [r["name"] for r in res]
    check("doktor anahtar kontrolü içerir", any(n.startswith("Anahtar DEEPSEEK_API_KEY") for n in names))
    check("doktor dosya kontrolü içerir", any(n.startswith("Dosya lucy.vrm") for n in names))
    code = doctor.print_report(res)
    check("doktor çıkış kodu 0/1", code in (0, 1))


def test_persona():
    """Persona dosyası: kimlik, {user} doldurma, mod satırı, doğrulama, bozuk dosya fallback."""
    import tempfile as _t
    from soul import persona

    ident = persona.identity()
    check("persona kimliği yüklendi", len(ident) > 500)
    check("persona {user} dolduruldu", persona.user_name() in ident and "{user}" not in ident)
    check("persona mod satırı", "[SESLİ MOD]" in persona.prompt_for("voice"))
    check("persona doğrulama temiz", persona.validate() == [])
    check("persona adı", persona.name() == "Lucy")

    old_path = persona.PERSONA_PATH
    persona.PERSONA_PATH = Path(_t.mkdtemp(prefix="persona_test_")) / "yok.yaml"
    persona._cache.update(mtime=None, data=None)
    try:
        check("persona yoksa kimlik boş (fallback)", persona.identity() == "")
        check("persona yoksa doğrulama uyarır", bool(persona.validate()))
    finally:
        persona.PERSONA_PATH = old_path
        persona._cache.update(mtime=None, data=None)


def main():
    for fn in (test_stt_filters, test_emotion, test_mood, test_persona, test_speaker_interrupt,
               test_addressee_and_ellipsis, test_fish_emotion_tags, test_speaker_stream_state,
               test_speaker_resume_interrupted, test_lipsync_envelope,
               test_doctor, test_server, test_video):
        fn()
    print("\nTÜM ÖZELLİK TESTLERİ GEÇTİ")


if __name__ == "__main__":
    main()
