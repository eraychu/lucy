"""Faz 1 testleri: anahtar havuzu, soğuma, sağlayıcı fallback, model politikası, maliyet kaydı.

Ağ/gerçek API çağrısı yok; sahte istemcilerle çalışır.
"""
import logging
import sys
import time
from pathlib import Path
from types import SimpleNamespace

# Testlerde setup_logging() çağrılmıyor; uyarılar `logging.lastResort` üzerinden stderr'e
# düşüp test çıktısını kirletiyordu. Sadece uyarı seviyesi susturuluyor (sonuçlar stdout'ta).
logging.disable(logging.WARNING)

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Testler üretim loglarını (logs/agents.jsonl, jarvis.log) kirletmesin: geçici klasör.
import os as _os
import tempfile as _tempfile

_os.environ.setdefault("JARVIS_LOG_DIR", _tempfile.mkdtemp(prefix="jarvis_test_logs_"))

from core import llm_gateway as gw
from core import metrics
from core.model_policy import chain_for, infer_provider, price_for, scope_settings

# Testler gerçek kullanım sayaçlarını (data/usage.json) kirletmesin: geçici dosya kullan.
import tempfile
metrics.USAGE_PATH = Path(tempfile.mkdtemp()) / "usage.json"
metrics._usage = None
metrics._lat.clear()


def check(name, cond):
    print(("[PASS] " if cond else "[FAIL] ") + name)
    if not cond:
        raise AssertionError(name)


class _FakeCompletions:
    def __init__(self, fail=False):
        self.fail = fail
        self.calls = 0
        self.models = []

    def create(self, **kw):
        self.calls += 1
        self.models.append(kw.get("model"))
        if self.fail:
            err = RuntimeError("boom")
            err.status_code = 500
            raise err
        return SimpleNamespace(usage=None, choices=[], model=kw.get("model"))


def _fake_slot(provider, key_id, fail=False, base_url="http://x"):
    slot = gw._Slot.__new__(gw._Slot)
    slot.provider = provider
    slot.key_id = key_id
    slot.cooldown = 0.0
    slot.errors = 0
    slot.calls = 0
    slot.disabled = False
    slot.client = SimpleNamespace(chat=SimpleNamespace(completions=_FakeCompletions(fail)))
    return slot


def _with_slots(mapping):
    """Sağlayıcı -> slot listesi eşlemesini geçici olarak kurar."""
    old_slots, old_rr = dict(gw._slots), dict(gw._rr)
    gw._slots.clear()
    gw._slots.update(mapping)
    for name in mapping:
        gw._rr[name] = 0
    return old_slots, old_rr


def _restore(saved):
    gw._slots.clear()
    gw._slots.update(saved[0])
    gw._rr.clear()
    gw._rr.update(saved[1])


def test_key_rotation():
    a, b, c = _fake_slot("deepseek", "1"), _fake_slot("deepseek", "2"), _fake_slot("deepseek", "3")
    saved = _with_slots({"deepseek": [a, b, c]})
    try:
        picked = [gw._pick("deepseek").key_id for _ in range(6)]
        check("anahtarlar sırayla dönüyor", picked[:3] == ["1", "2", "3"] and picked[3:] == ["1", "2", "3"])
    finally:
        _restore(saved)


def test_cooldown():
    a, b = _fake_slot("deepseek", "1"), _fake_slot("deepseek", "2")
    saved = _with_slots({"deepseek": [a, b]})
    try:
        err = RuntimeError("rate limit 429")
        err.status_code = 429
        gw._penalize(a, err)
        check("429 sonrası anahtar soğumada", a.cooldown > 0)
        seq = {gw._pick("deepseek").key_id for _ in range(6)}
        check("soğumadaki anahtar atlanıyor", seq == {"2"})
    finally:
        _restore(saved)


def test_fallback():
    bad = _fake_slot("deepseek", "1", fail=True)
    good = _fake_slot("groq", "1")
    saved = _with_slots({"deepseek": [bad], "groq": [good]})
    old_chain = gw.build_chain
    try:
        gw.build_chain = lambda purpose, model=None: [("deepseek", "m1"), ("groq", "m2")]
        resp = gw.create("chat", messages=[{"role": "user", "content": "hi"}], model="m1")
        check("ilk sağlayıcı hata verince ikinciye geçildi", resp.model == "m2")
        check("her iki sağlayıcı da denendi", bad.client.chat.completions.calls == 1 and good.client.chat.completions.calls == 1)
        check("hata sonrası anahtar soğumaya alındı", bad.cooldown > 0)
    finally:
        gw.build_chain = old_chain
        _restore(saved)


def test_chain_config():
    # Default brain is Bedrock Claude (head of the chat chain); the cheap model (Deploy) opens the backup pool.
    # The Claude head is covered in bedrock_chain_test; here the backup tail is checked.
    chat_full = [p for p, _ in chain_for("chat")]
    check("chat zinciri brain (bedrock) ile başlar", chat_full[0] == "bedrock")
    chat = [p for p in chat_full if p not in ("anthropic", "bedrock")]
    critic = [p for p, _ in chain_for("critic") if p not in ("anthropic", "bedrock")]
    check("chat yedeği cheap model (deploy) ile başlar", chat[0] == "deploy")
    check("chat zincirinde OpenRouter yedek var", "openrouter" in chat)
    check("critic farklı sağlayıcı ailesiyle başlar", critic[0] in ("deploy", "gemini", "groq"))  # cheap pool, never the Claude brain
    check("critic'te OpenRouter var ama ilk değil", "openrouter" in critic and critic[0] != "openrouter")
    check("critic'te OpenRouter farklı aile (Claude değil)", any(
        p == "openrouter" and "claude" not in (m or "").lower() for p, m in chain_for("critic")))
    pairs = chain_for("chat")
    check("chain'de tekrar yok (provider+model çifti)", len(pairs) == len(set(pairs)))
    check("model->sağlayıcı tahmini", infer_provider("deepseek-chat") == "deepseek"
          and infer_provider("gemini-2.5-flash") == "gemini"
          and infer_provider("qwen/qwen3-235b") == "openrouter")
    sc = scope_settings()
    check("kapsam bütçeleri okunuyor", sc["standard_max_attempts"] >= 1 and sc["full_max_attempts"] >= sc["standard_max_attempts"])


def test_retry_after_cooldown():
    a = _fake_slot("groq", "1")
    err = RuntimeError("rate limit 429")
    err.status_code = 429
    err.response = SimpleNamespace(headers={"retry-after": "45"})
    gw._penalize(a, err)
    left = a.cooldown - time.time()
    check("retry-after başlığı soğuma süresine uygulandı", 44.0 <= left <= 46.0)

    b = _fake_slot("groq", "2")
    err2 = RuntimeError("rate limit 429")
    err2.status_code = 429
    err2.response = SimpleNamespace(headers={"retry-after": "99999"})
    gw._penalize(b, err2)
    check("retry-after üst sınırla kırpıldı", (b.cooldown - time.time()) <= gw.MAX_COOLDOWN + 1)

    c = _fake_slot("groq", "3")
    err3 = RuntimeError("boom")
    err3.status_code = 500
    gw._penalize(c, err3)
    check("başlıksız hatada eski davranış (kısa soğuma)", (c.cooldown - time.time()) <= gw.COOLDOWN_ERROR * 4 + 1)

    d = _fake_slot("openrouter", "1")
    err4 = RuntimeError("Error code: 401 - User not found.")
    err4.status_code = 401
    gw._penalize(d, err4)
    check("geçersiz anahtar uzun süre devre dışı", (d.cooldown - time.time()) >= gw.MAX_COOLDOWN - 1)


def test_cost_record():
    check("deepseek fiyatı biliniyor", price_for("deepseek", "deepseek-flash") is not None)
    check("groq ücretsiz katmanda maliyet yok", price_for("groq", "openai/gpt-oss-120b") is None)
    check("OpenRouter üzerinden gpt-oss fiyatlı", price_for("openrouter", "openai/gpt-oss-120b") is not None)

    slot = _fake_slot("deepseek", "1")
    captured = {}
    old = metrics.record_cost
    metrics.record_cost = lambda model, usd, **_k: captured.update(model=model, usd=usd)
    try:
        usage = SimpleNamespace(prompt_tokens=1_000_000, completion_tokens=1_000_000,
                                prompt_cache_hit_tokens=0)
        gw._record(slot, "test", "deepseek-flash", time.monotonic(), SimpleNamespace(usage=usage))
    finally:
        metrics.record_cost = old
    # 1M giriş (0.15) + 1M çıkış (0.6) = 0.75 $
    check("maliyet doğru hesaplandı (in+out)", abs(captured.get("usd", 0) - 0.75) < 1e-6)

    captured.clear()
    old = metrics.record_cost
    metrics.record_cost = lambda model, usd, **_k: captured.update(model=model, usd=usd)
    try:
        usage2 = SimpleNamespace(prompt_tokens=1_000_000, completion_tokens=0,
                                 prompt_cache_hit_tokens=1_000_000)
        gw._record(slot, "test", "deepseek-flash", time.monotonic(), SimpleNamespace(usage=usage2))
    finally:
        metrics.record_cost = old
    check("cache hit indirimi uygulandı (0.003 $)", abs(captured.get("usd", 0) - 0.003) < 1e-6)

    before = float((metrics._day().get("maliyet") or {}).get("toplam_usd") or 0)
    metrics.record_cost("deepseek-flash", 0.002)
    after = float((metrics._day().get("maliyet") or {}).get("toplam_usd") or 0)
    check("günlük maliyet sayacı arttı", after >= before + 0.001)


def test_thinking_toggle():
    kw = {"messages": [], "max_tokens": 20}
    a = gw._prepare("deepseek", "critic", kw)
    check("critic için thinking kapatıldı",
          (a.get("extra_body") or {}).get("thinking", {}).get("type") == "disabled")
    b = gw._prepare("deepseek", "chat", kw)
    check("sohbet için thinking AÇIK (tam kapasite)",
          (b.get("extra_body") or {}).get("thinking", {}).get("type") != "disabled")
    c = gw._prepare("gemini", "critic", kw)
    check("thinking parametresi diğer sağlayıcılara gitmiyor", "extra_body" not in c)
    check("girdi sözlüğü değiştirilmedi", "extra_body" not in kw)


def test_preferences():
    import tempfile
    from core import preferences as P

    old_path, old_cache = P.PATH, dict(P._cache)
    tmp = Path(tempfile.mkdtemp()) / "preferences.json"
    P.PATH = tmp
    P._cache.update(sig=None, data=None)
    try:
        check("varsayılan tarayıcı tespiti metin döndürüyor", isinstance(P.detect_system_browser(), str))
        check("tarayıcı adı normalizasyonu", P.normalize_browser("Opera GX") == "opera-gx"
              and P.normalize_browser("edge'de") == "edge"
              and P.normalize_browser("bilinmeyen") == "")
        check("açık tercih öncelikli", P.effective_browser("chrome") == "chrome")

        # Alışkanlık: 5 kullanımda varsayılan olur
        name = "chrome"
        notas = [P.remember_browser(name) for _ in range(P.HABIT_THRESHOLD)]
        check("alışkanlık eşiğinde varsayılan güncellendi",
              P.get("browser.default") == name and any(notas))
        check("kullanım sayacı tutuldu", P.get("browser.stats")[name] == P.HABIT_THRESHOLD)
        check("açık istek tercihi anında değiştiriyor",
              bool(P.note_explicit_browser("edge")) and P.get("browser.default") == "edge")
        check("istem özeti tarayıcıyı içeriyor", "tarayıcı" in P.summary_line().lower())

        P.set("watch.frame_interval_sec", 12)
        check("noktalı ayar yazılıp okunuyor", P.get("watch.frame_interval_sec") == 12)
        check("izleme varsayılanları hazır", P.get("watch.auto_start") is True
              and P.get("watch.diff_trigger") and P.get("watch.react") is True)

        P.set("watch.auto_start", False)
        from tools import video as _video
        check("auto_start kapalıyken oto-izleme başlamaz", "kapalı" in _video.start_auto_watch())
    finally:
        P.PATH = old_path
        P._cache.update(**old_cache)


def test_observer_llm():
    from core import agent_events
    from core.agents import observer
    import core.model_policy as mp

    observer.attach()
    check("anomalisiz görevde LLM çağrısı yok", observer.second_opinion("olmayan-gorev", "hedef") is None)

    tid = agent_events.new_task_id("obs-llm")
    agent_events.emit("task_started", task_id=tid, goal="ekranı gör")
    for _ in range(observer.REPEAT_LIMIT):
        agent_events.emit("tool_started", task_id=tid, name="see_screen", args="{}")
        agent_events.emit("tool_finished", task_id=tid, name="see_screen", ok=False, preview="EKRAN YAKALAMA HATASI")

    old_create = gw.create
    calls = {"n": 0}

    class _Msg:
        content = '{"verdict": "abort", "reason": "Ekran alınamadı, gördüm demesi yanlış"}'

    def fake_create(purpose, **kw):
        calls["n"] += 1
        return SimpleNamespace(choices=[SimpleNamespace(message=_Msg())], model="obs-test")

    old_scope = mp.scope_settings
    try:
        gw.create = fake_create
        mp.scope_settings = lambda: {"observer_llm": "off"}
        check("observer_llm=off ise çağrı yok", observer.second_opinion(tid, "ekranı gör") is None)

        mp.scope_settings = lambda: {"observer_llm": "full_only"}
        check("full_only modunda STANDARD çağrı yapmaz", observer.second_opinion(tid, "ekranı gör", scope="standard") is None)

        mp.scope_settings = lambda: {"observer_llm": "on_anomaly"}
        res = observer.second_opinion(tid, "ekranı gör", scope="standard")
        check("anomalide ikinci görüş alındı", bool(res) and res["verdict"] == "abort" and calls["n"] == 1)
        again = observer.second_opinion(tid, "ekranı gör", scope="standard")
        check("görev başına tek çağrı (cache)", again is res and calls["n"] == 1)
    finally:
        gw.create = old_create
        mp.scope_settings = old_scope


def test_tool_policy():
    from core import tool_policy as T

    yt = T.advice("Bilim kanalının son videosunu aç")
    check("YouTube kuralı eşleşti", yt["rule"] == "youtube_latest")
    # Step 5 T8: the word path only hints (no prefetch, no filter); `tools` = suggested tools in the hint.
    check("kelime yolu araç çalıştırmaz", "prefetch" not in yt)
    check("kısa görevde önerilen araçlar odaklı", yt["tools"] and len(yt["tools"]) <= 14)

    vis = T.advice("ekranda ne var")
    check("ekran sorusunda see_screen var", "see_screen" in vis["tools"])
    check("ekran sorusunda ui_tree/windows yok",
          "ui_tree" not in vis["tools"] and "windows" not in vis["tools"])

    multi = T.advice("masaüstündeki dosyayı oku ve sonra özetle")
    check("karmaşık görevde öneri yok", multi["tools"] is None)
    check("süzgeç kalmadı (T8: her şerit tam liste)", not hasattr(T, "filter_definitions"))
    check("ipucu metni üretiliyor", "ARAÇ İPUCU" in T.hint_block(yt))


def test_watch_frame():
    from tools import video

    old = dict(video._vision)
    try:
        video._vision.update(desc="", at=0.0)
        check("kare yokken boş döner", video.last_frame_desc() == "")
        video._vision.update(desc="Mavi arka planda bir grafik var.", at=__import__("time").monotonic())
        txt = video.last_frame_desc()
        check("son kare özeti yaş bilgisiyle döner", "grafik" in txt and "sn önce" in txt)
    finally:
        video._vision.update(old)


def test_fast_vision_fallback():
    from tools import vision as V

    old = V._openrouter_vision
    old_claude = V._look_with_claude
    calls = []
    try:
        V._look_with_claude = lambda *a, **k: None   # this test is the OUTAGE route: no Claude answer
        V._fast_stats.clear()
        V._openrouter_vision = lambda model, *a, **k: (calls.append(model), None)[1]
        check("hiçbir model yoksa boş döner",
              V.analyze_frame_fast("abc") == "" and calls == list(V.FAST_VISION_MODELS))

        V._fast_stats.clear()
        calls.clear()
        V._openrouter_vision = (lambda model, *a, **k:
                                "sahne: test" if model == V.FAST_VISION_MODELS[1]
                                else (calls.append(model), None)[1])
        check("yedek model devreye girdi", V.analyze_frame_fast("abc") == "sahne: test")
        check("ilk model denendi", calls == [V.FAST_VISION_MODELS[0]])

        # Uyarlanabilir sıralama: yavaşlayan model geriye düşer
        V._fast_stats.clear()
        V._fast_stats[V.FAST_VISION_MODELS[0]] = {"ms": 6000.0, "fail": 0}
        check("yavaş model sıralamada geriye düştü",
              V._rank_fast_models()[0] != V.FAST_VISION_MODELS[0])
        # D3 (2026-12-13): the look is Sonnet's via the gateway `vision` purpose; the cheap route is outage-only.
        V._fast_stats.clear()
        calls.clear()
        V._look_with_claude = lambda b64, mime, prompt, mt: (calls.append(("claude", mt)), "Sonnet gördü")[1]
        V._openrouter_vision = lambda model, *a, **k: (calls.append(model), "ucuz")[1]
        check("Claude cevap verirse ucuz yola hiç gidilmez",
              V.analyze_frame_fast("abc", "q", max_tokens=160) == "Sonnet gördü" and calls == [("claude", 160)])
        V._look_with_claude = lambda *a, **k: ""   # fuse / offline: no fallback model may dodge it
        calls.clear()
        check("sigorta/çevrimdışı: yedek model çağrılmaz", V.analyze_frame_fast("abc") == "" and calls == [])

        # The Claude look itself: gateway purpose `vision`, picture + prompt, RunawayLoop/Offline -> "" (no fallback).
        from types import SimpleNamespace
        from unittest.mock import patch

        from core import llm_gateway as gw
        from core import model_policy as mp

        V._look_with_claude = old_claude
        seen = {}

        def fake_create(purpose, **kw):
            seen.update(purpose=purpose, kw=kw)
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="Maç ekranı, skor 7-5."))])

        with patch.object(mp, "brain_sees", lambda: True), \
                patch.object(gw, "create", fake_create):
            out = V._look_with_claude("QUJD", "image/jpeg", "ne var?", 160)
        parts = seen["kw"]["messages"][0]["content"]
        check("Claude bakışı: amaç 'vision', resim+soru gönderilir",
              out == "Maç ekranı, skor 7-5." and seen["purpose"] == "vision" and seen["kw"]["max_tokens"] == 160
              and parts[1]["image_url"]["url"].startswith("data:image/jpeg;base64,"))
        with patch.object(mp, "brain_sees", lambda: False):
            check("Claude beyni değilse None (yedek yol)", V._look_with_claude("QUJD", "image/jpeg", "q", 32) is None)

        def boom(purpose, **kw):
            raise gw.RunawayLoop("fuse")

        with patch.object(mp, "brain_sees", lambda: True), \
                patch.object(gw, "create", boom):
            check("sigorta atınca '' (yedek modele kaçılmaz)", V._look_with_claude("QUJD", "image/jpeg", "q", 32) == "")
        with patch.object(mp, "brain_sees", lambda: True), \
                patch.object(gw, "create", lambda purpose, **kw: (_ for _ in ()).throw(RuntimeError("api"))):
            check("API hatasında None (kesinti yolu)", V._look_with_claude("QUJD", "image/jpeg", "q", 32) is None)

        # Resolution the callers send (>= 1280 px long edge) and the play frame default.
        from core import config as cfg
        from perception import attention, screen_vision
        from tools import video as vid

        check("bakış genişliği >= 1280", screen_vision.LOOK_WIDTH >= 1280 and vid.LOOK_WIDTH >= 1280)
        check("kolaj uzun kenarı >= 1280", attention.COLLAGE_TILE[0] * 3 >= 1280)
        check("play.frame_long_edge 1568", cfg.get("play.frame_long_edge") == 1568)
    finally:
        V._openrouter_vision = old
        V._look_with_claude = old_claude
        V._fast_stats.clear()


def test_auto_watch_trigger():
    """Ses algılanınca izleme kendiliğinden başlıyor mu? (sahte kayıt cihazı)"""
    import tempfile
    import time as _t
    from core import preferences as P
    from tools import video as V

    old_path, old_cache = P.PATH, dict(P._cache)
    P.PATH = Path(tempfile.mkdtemp()) / "preferences.json"
    P._cache.update(sig=None, data=None)
    P.set("watch.auto_start", True)
    P.set("watch.vision_frames", False)  # kare/VLM çağrısı olmasın

    class _FakeRec:
        error = ""

        def __init__(self):
            self.t0 = _t.monotonic()

        def start(self):
            return True

        @property
        def level(self):
            return 0.02 if (_t.monotonic() - self.t0) > 0.2 else 0.0

        def buffered_seconds(self):
            return 0.0

        def take(self):
            return b""

        def stop(self):
            pass

    class _FakeAudio:
        LoopbackRecorder = _FakeRec

    old_audio = V.video_audio
    old_state = dict(V._state)
    old_auto = dict(V._auto)
    try:
        V.video_audio = _FakeAudio
        check("oto-izleme başlatıldı", "açık" in V.start_auto_watch())
        deadline = _t.monotonic() + 4.0
        while _t.monotonic() < deadline and not V.is_listening():
            _t.sleep(0.1)
        check("ses algılanınca dinleme kendiliğinden başladı", V.is_listening())
        check("kayıt cihazı paylaşıldı (çift cihaz açılmadı)", V._state.get("shared") is True)
    finally:
        V.stop_auto_watch()
        V.stop_listening()
        V.video_audio = old_audio
        V._state.clear()
        V._state.update(old_state)
        V._auto.clear()
        V._auto.update(old_auto)
        V._auto["thread"] = None
        P.PATH = old_path
        P._cache.update(**old_cache)


def test_fish_provider():
    from voice import speaker as S
    from tools import fish_voice as F

    sp = S.JarvisSpeaker.__new__(S.JarvisSpeaker)
    sp.provider = "fish"
    sp._fish_block_until = 0.0
    old_syn, old_available = F.synthesize, F.available
    try:
        F.available = lambda: True
        F.synthesize = lambda text, stop_event=None, **k: b"RIFF" + b"\0" * 40
        wav = sp._try_fish("Merhaba Eray", None)
        check("fish WAV döndürdü", bool(wav) and wav[:4] == b"RIFF")
        day = metrics._day()
        check("tts karakter sayacı arttı",
              int((day.get("birimler") or {}).get("tts_karakter", 0)) >= len("Merhaba Eray"))

        F.synthesize = lambda text, stop_event=None, **k: None
        sp._fish_block_until = 0.0
        check("fish başarısızsa None", sp._try_fish("Merhaba", None) is None)
        check("başarısızlıkta 60 sn devre dışı", sp._fish_block_until > time.time())

        # fish başarısız → cartesia (WS) yoluna düşmeli
        sp2 = S.JarvisSpeaker.__new__(S.JarvisSpeaker)
        sp2.provider = "fish"
        sp2._fish_block_until = 0.0
        sp2._try_fish = lambda text, ev: None
        sp2._synthesize_ws = lambda text, ev: b"RIFF" + b"\0" * 40
        wav2, retry = sp2._synthesize_attempt("Merhaba", __import__("threading").Event())
        check("yedek sağlayıcıya düşüldü", bool(wav2) and retry is False)
    finally:
        F.synthesize, F.available = old_syn, old_available


def test_fish_msgpack():
    from tools import fish_voice as F

    old_ref, old_http, old_vid, old_available = F._reference_payload, F._http, F.voice_id, F.available
    captured = {}

    class _Resp:
        status_code = 200
        content = b"RIFF" + b"\0" * 40
        text = ""

    class _Client:
        def post(self, url, headers=None, content=None, json=None, timeout=None):
            captured.update(headers=headers, content=content, json=json)
            return _Resp()

    try:
        F.available = lambda: True
        F._reference_payload = lambda: [{"audio": b"\x01\x02" * 8, "text": "deneme"}]
        F._http = lambda: _Client()
        F.voice_id = lambda: ""
        wav = F.synthesize("Merhaba")
        check("inline klonda msgpack gövdesi", captured["headers"].get("Content-Type") == "application/msgpack")
        check("gövde ham byte", isinstance(captured["content"], (bytes, bytearray)) and len(captured["content"]) > 8)
        check("msgpack yanıtı WAV", bool(wav) and wav[:4] == b"RIFF")
    finally:
        F._reference_payload, F._http, F.voice_id, F.available = old_ref, old_http, old_vid, old_available


def test_fish_free_fallback():
    from tools import fish_voice as F

    old_ref, old_http, old_vid, old_available = F._reference_payload, F._http, F.voice_id, F.available
    models = []

    class _R402:
        status_code, content, text = 402, b"", "no credit"

    class _R200:
        status_code, content, text = 200, b"RIFF" + b"\0" * 40, ""

    class _Client:
        def post(self, url, headers=None, content=None, json=None, timeout=None):
            models.append((headers or {}).get("model"))
            return _R402() if len(models) == 1 else _R200()

    try:
        F.available = lambda: True
        F._reference_payload = lambda: [{"audio": b"\x00" * 8, "text": "deneme"}]
        F._http = lambda: _Client()
        F.voice_id = lambda: ""
        wav = F.synthesize("Merhaba")
        check("402'de ücretsiz modele düşüldü",
              len(models) == 2 and models[1] == "s2.1-pro-free" and bool(wav))
    finally:
        F._reference_payload, F._http, F.voice_id, F.available = old_ref, old_http, old_vid, old_available


def test_metrics_record():
    before = metrics._day().get("çağrılar", {}).get("deepseek", {}).get("n", 0)
    metrics.record_call("deepseek", "test", 0.42, ok=True, key_id="2", model="deepseek-chat")
    after = metrics._day().get("çağrılar", {}).get("deepseek", {}).get("n", 0)
    check("çağrı sayacı arttı", after == before + 1)
    keys = metrics._day().get("anahtarlar", {})
    check("anahtar kırılımı yazıldı", "deepseek:2" in keys)
    check("model kırılımı yazıldı", "deepseek-chat" in metrics._day().get("modeller", {}))


def test_events_and_observer():
    from core import agent_events
    from core.agents import observer

    observer.attach()
    tid = agent_events.new_task_id("test")
    agent_events.emit("task_started", task_id=tid, goal="deneme")
    for _ in range(3):
        agent_events.emit("tool_started", task_id=tid, name="read_file", args='{"path":"a.txt"}')
        agent_events.emit("tool_finished", task_id=tid, name="read_file", ok=True, preview="içerik")
    s = observer.summary(tid)
    check("tekrar döngüsü yakalandı", any(a["code"] == "repeat_loop" for a in s["anomalies"]))
    check("araç sayısı tutuldu", s["tools"] == 3)

    tid2 = agent_events.new_task_id("test")
    agent_events.emit("task_started", task_id=tid2, goal="hata denemesi")
    for _ in range(2):
        agent_events.emit("tool_started", task_id=tid2, name="run_powershell", args="{}")
        agent_events.emit("tool_finished", task_id=tid2, name="run_powershell", ok=False, preview="HATA: patladı")
    codes = {a["code"] for a in observer.summary(tid2)["anomalies"]}
    check("üst üste hata yakalandı", "error_pile" in codes)
    check("hata metni yakalandı", "tool_error_text" in codes)

    tid3 = agent_events.new_task_id("test")
    for i in range(observer.TOOL_BUDGET):
        agent_events.emit("tool_started", task_id=tid3, name=f"tool{i}", args="{}")
    check("araç bütçesi sapması yakalandı",
          any(a["code"] == "tool_budget" for a in observer.summary(tid3)["anomalies"]))

    lines = agent_events.AGENT_LOG.read_text(encoding="utf-8").splitlines() if agent_events.AGENT_LOG.exists() else []
    check("agents.jsonl yazıldı", any(tid in l for l in lines[-80:]))


def test_critic_and_recovery():
    from core.agents import critic, recovery

    class _Msg:
        content = '{"accepted": false, "score": 30, "reasons": ["araç kanıtı yok"], "fix_hint": "araçla doğrula"}'

    fake = SimpleNamespace(choices=[SimpleNamespace(message=_Msg())], model="gemini-test")
    old = gw.create

    def fake_create(purpose, **kw):
        return fake

    try:
        gw.create = fake_create
        v = critic.evaluate("hedef iş", "cevap", {"anomalies": [], "tools": 1},
                            [{"name": "x", "ok": True, "preview": "y"}])
        check("critic reddetti", v.accepted is False and bool(v.fix_hint))
        check("retry kararı bütçeye uyuyor", recovery.should_retry(v, 0) and recovery.should_retry(v, 1) and not recovery.should_retry(v, 2))
        p = recovery.build_prompt("hedef iş", "cevap", v)
        check("düzeltme istemi hedef + ipucu içerir", "hedef iş" in p and "araçla doğrula" in p)

        class _Ok:
            content = '{"accepted": true, "score": 88, "reasons": ["uygun"], "fix_hint": ""}'

        gw.create = lambda purpose, **kw: SimpleNamespace(choices=[SimpleNamespace(message=_Ok())], model="m")
        v2 = critic.evaluate("hedef", "cevap")
        check("critic onayladı", v2.accepted is True and v2.score == 88)

        class _Alt:
            content = '{"status": "success", "message": "dosya silindi ve doğrulandı"}'

        gw.create = lambda purpose, **kw: SimpleNamespace(choices=[SimpleNamespace(message=_Alt())], model="m")
        v4 = critic.evaluate("hedef", "cevap")
        check("şema dışı onay JSON'u kabul edildi", v4.accepted is True and not v4.skipped)

        class _AltReject:
            content = '{"verdict": "fail", "message": "kanıt yok"}'

        gw.create = lambda purpose, **kw: SimpleNamespace(choices=[SimpleNamespace(message=_AltReject())], model="m")
        v5 = critic.evaluate("hedef", "cevap")
        check("şema dışı ret JSON'u reddediyor", v5.accepted is False)

        def boom(*a, **k):
            raise RuntimeError("sağlayıcı yok")

        gw.create = boom
        v3 = critic.evaluate("hedef", "cevap")
        check("critic hatasında fail-open", v3.accepted is True and v3.skipped.startswith("error"))
    finally:
        gw.create = old


def test_recovery_loop_cap():
    from core import brain as B
    from core.agents import critic as C

    calls = {"n": 0}
    real_eval = C.evaluate

    def always_reject(**kw):
        calls["n"] += 1
        return C.Verdict(accepted=False, score=20, reasons=["eksik"], fix_hint="tekrar dene")

    class FakeJarvis:
        _agent_task_id = "test-loop"

        def ask(self, *a, **k):
            return "düzeltilmiş cevap"

    from core import live_voice as LV

    facts = []
    C.evaluate = always_reject
    try:
        from unittest.mock import patch

        with patch.object(LV, "generate_live_reaction", lambda fact, **k: facts.append(fact) or "Bunu doğrulayamadım, tekrar bakayım mı?"):
            out = B.Jarvis._verify_and_recover(FakeJarvis(), "hedef", "ilk cevap")
    finally:
        C.evaluate = real_eval
    check("sonsuz döngü yok: en fazla 3 denetim (standart kapsam: iki düzeltme)", calls["n"] == 3)
    # CLAIM_AUDIT cause 3: the rejected (corrected-but-still-rejected) text is not returned verbatim and carries no canned
    # note; she gets the rejection as a fact (draft claim + the reviewers' finding) and words the reply herself.
    check("reddedilen cevap olduğu gibi söylenmez, hazır not yok",
          out == "Bunu doğrulayamadım, tekrar bakayım mı?" and "düzeltilmiş cevap" not in out and "(Not:" not in out)
    check("söz üretimine ret olgu olarak gitti", len(facts) == 1 and "düzeltilmiş cevap" in facts[0] and "eksik" in facts[0]
          and "hedef" in facts[0])


def test_journal_rollback():
    import tempfile
    from memory import agent_journal

    tmp = Path(tempfile.mkdtemp()) / "deneme.txt"
    tmp.write_text("ilk hâli", encoding="utf-8")
    tid = "journal-test"
    snap = agent_journal.snapshot(str(tmp), tid)
    check("anlık görüntü alındı", bool(snap))
    check("görevde 1 yedek var", agent_journal.touched(tid) == 1)
    tmp.write_text("bozulmuş hâli", encoding="utf-8")
    restored = agent_journal.rollback(tid)
    check("geri alma sayısı", restored == 1)
    check("dosya eski hâline döndü", tmp.read_text(encoding="utf-8") == "ilk hâli")
    agent_journal.cleanup(tid)
    check("yedekler temizlendi", agent_journal.touched(tid) == 0)


def test_critic_scope_and_voice_short():
    """Critic kapsamı (yalnız eylem araçları) ve sesli kısaltma (LLM'siz)."""
    from core import brain as B

    check("critic: yazma aracı kapsamda", B._is_action_tool("write_file"))
    check("critic: powershell kapsamda", B._is_action_tool("run_powershell"))
    check("critic: see_screen kapsam dışı", not B._is_action_tool("see_screen"))
    check("critic: watch_context kapsam dışı", not B._is_action_tool("watch_context"))
    check("critic: boş ad kapsam dışı", not B._is_action_tool(""))
    # Adım 3 Task 4: sesli okuma cevabı cümle sayısıyla kesmez (uzunluğu Lucy seçer); yalnız kaçak sigortası.
    short = B._voice_short("Birinci cümle burada. İkinci cümle burada. Üçüncü cümle de okunur.")
    check("sesli okuma cümle kesmez", short == "Birinci cümle burada. İkinci cümle burada. Üçüncü cümle de okunur.")
    check("sesli kısaltma boş", B._voice_short("") == "")


def test_recovery_gate():
    """Yumuşak red (araç çağrılmadı gibi) yeni tam tur açmaz; sert red açar."""
    from core.agents import recovery as R
    from core.agents.critic import Verdict

    soft = Verdict(accepted=False, score=70, reasons=["araç çağrılmadı"])
    hard = Verdict(accepted=False, score=20, reasons=["kanıt yok, çelişki"])
    check("yumuşak red recovery açmaz", not R.should_retry(soft, 0))
    check("sert red recovery açar", R.should_retry(hard, 0))
    check("onaylı cevap recovery açmaz", not R.should_retry(Verdict(accepted=True), 0))


def test_worker_retired():
    """Step 6 S2: the worker queue is gone; the stubs are inert (dialog_loop / bg_events still call them)."""
    from core import worker_agent as WA

    check("worker stubs return nothing", WA.pop_completed_notifications() == [])
    check("worker bind is a no-op", WA.bind_worker_speaker(object()) is None)
    check("no enqueue path left", not any(hasattr(WA, n) for n in
          ("_COMPLETED_QUEUE", "_TASKS", "spawn_background_task", "try_worker_reflex", "synthesize_and_run")))


def test_agent_task_isolation():
    """Arka plan görevi sohbetin task_id'sini ezmemeli (S3)."""
    import threading
    from core.brain import Jarvis

    j = Jarvis.__new__(Jarvis)
    j._agent_local = threading.local()
    seen = {}

    def _bg():
        j._agent_task_id = "bg-test"
        seen["bg"] = j._agent_task_id

    t = threading.Thread(target=_bg)
    t.start()
    j._agent_task_id = "turn-test"
    t.join()
    check("task_id thread-local (arka plan)", seen.get("bg") == "bg-test")
    check("task_id thread-local (sohbet)", j._agent_task_id == "turn-test")


def test_purpose_models():
    from config.settings import DEEPSEEK_MODEL, DEEPSEEK_FAST_MODEL
    check("chat modeli tam kapasite", DEEPSEEK_MODEL.endswith("chat"))
    check("yardımcı model hızlı", "flash" in DEEPSEEK_FAST_MODEL)


def test_learner_filter():
    # ADR-043: no keyword gate any more; only format work (empty / too short / no letters) is skipped before the model
    from memory.learner import _nothing_to_read
    check("boş / çok kısa metin okunmaz", _nothing_to_read("") and _nothing_to_read("ok") and _nothing_to_read("?!?!?!?!"))
    check("soru ve sohbet isteği de modele gider (kararı modelin)",
          not _nothing_to_read("Kediler hakkında ilginç bir bilgi ver") and not _nothing_to_read("Kuzu napıyo?"))
    check("kişisel bilgi işlenir",
          not _nothing_to_read("Benim adım Eray ve İstanbul'da yaşıyorum"))
    # chat eval 2026-12-14: records said "JARVIS'in önerisine" and her [HAFIZA] then named her by the old project name
    from memory.learner import LEARNING_PROMPT, _format_learning_input
    ctx = _format_learning_input("tamam onu açarım", "", [{"role": "assistant", "content": "Futurama aç."}])
    check("hafıza Lucy adına tutulur", "Lucy'nin kişisel hafıza motoru" in LEARNING_PROMPT and "LUCY: Futurama" in ctx
          and "JARVIS:" not in ctx)


def test_router_groq_first():
    import os
    from core import router
    old_g, old_m = router._classify_with_groq, router._classify_with_gemini
    old_env = os.environ.get("JARVIS_SEMANTIC_ROUTER")
    calls = []
    try:
        os.environ["JARVIS_SEMANTIC_ROUTER"] = "0"  # semantic'i devre dışı bırak, LLM sırasını test et
        router._classify_with_groq = lambda p: (
            calls.append("groq") or {"intent": router.IntentType.CHAT, "needs_tools": False, "query": ""}
        )
        router._classify_with_gemini = lambda p: (calls.append("gemini") or None)
        res = router.route_request("bana bir hikaye anlat")
        check("router önce Groq'u dener",
              calls[:1] == ["groq"] and res["intent"] == router.IntentType.CHAT)
    finally:
        router._classify_with_groq, router._classify_with_gemini = old_g, old_m
        if old_env is None:
            os.environ.pop("JARVIS_SEMANTIC_ROUTER", None)
        else:
            os.environ["JARVIS_SEMANTIC_ROUTER"] = old_env


def test_semantic_router():
    from core.semantic_router import route_fast
    cases = {
        "kediler hakkında ilginç bir bilgi ver": "chat",
        "masaüstünde ne var": "computer_task",
        "ekranda ne var": "vision",
        "dolar kaç tl": "web_search",
        "bunu hafızana kaydet": "memory_command",
        "yarın saat dokuzda hatırlat": "schedule",
        "birlikte izle": "video",
        "arka plandaki görev ne": "job_management",
        "ne dedin duyamadım tekrar eder misin": "chat",
    }
    for msg, want in cases.items():
        res = route_fast(msg)
        check(f"semantic rota: {msg[:24]}", bool(res) and res["route"] == want)
    check("semantic belirsizde LLM'e bırakır", route_fast("bir şey") is None)
    check("semantic: tamam kuzu dur ekran",
          (route_fast("Tamam kuzu dur, ekranda ne var?") or {}).get("route") == "vision")
    check("semantic: masa üstü ayrı yazım",
          (route_fast("Masa üstünde ne var okur musun?") or {}).get("route") == "computer_task")
    check("semantic: video bağlamı vision",
          (route_fast("Bu video ne hakkında?") or {}).get("route") == "video")


def test_tool_rag():
    # Step 5 T8: tool RAG (top-k tool schemas per message) removed; every lane sends the full fixed list
    # (tests/tool_hints_test.py).
    from core import tool_policy
    check("tool rag kaldırıldı", not hasattr(tool_policy, "rank_definitions"))


def test_status_and_repeat():
    from tools.vision import _screen_vision_model

    # "ne dedin" artık anlamadan (hızlı iş `tekrarla`, ADR-043 A3c): tests/understanding_a3c_test.py
    from core.understanding.schema import HIZLI_EYLEMLER
    check("tekrar isteği anlamanın hızlı işi", "tekrarla" in HIZLI_EYLEMLER)
    check("basit ekran hızlı model", _screen_vision_model("ekranda ne var") is not None)
    check("detay ekran ağır model", _screen_vision_model("ekrandaki yazıyı oku") is None)


def test_router_semantic_first():
    from core import router

    old = router._classify_with_groq

    def _fail(_payload):
        raise AssertionError("semantic rota varken LLM router çağrılmamalı")

    router._classify_with_groq = _fail
    try:
        res = router.route_request("kediler hakkında ilginç bir bilgi ver")
        check("semantic LLM'siz chat", res["intent"] == router.IntentType.CHAT and not res["needs_tools"])
    finally:
        router._classify_with_groq = old


def main():
    for fn in (test_key_rotation, test_cooldown, test_fallback, test_chain_config,
               test_retry_after_cooldown, test_cost_record, test_thinking_toggle,
               test_preferences, test_observer_llm, test_tool_policy, test_watch_frame,
               test_fast_vision_fallback, test_auto_watch_trigger,
               test_fish_provider, test_fish_msgpack, test_fish_free_fallback,
               test_metrics_record, test_events_and_observer,
               test_critic_and_recovery, test_recovery_loop_cap, test_journal_rollback,
               test_critic_scope_and_voice_short, test_recovery_gate, test_worker_retired,
               test_agent_task_isolation, test_purpose_models, test_learner_filter,
               test_router_groq_first, test_semantic_router, test_tool_rag,
               test_status_and_repeat, test_router_semantic_first):
        fn()
    print("\nAJAN ALTYAPI TESTLERI GECTI")


if __name__ == "__main__":
    main()
