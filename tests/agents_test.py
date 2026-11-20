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
    # DeepSeek beyni (llm.brain varsayılanı): ağ geçidi anthropic çiftlerini çıkarır; Claude başı claude_gateway_test'te.
    chat = [p for p, _ in chain_for("chat") if p != "anthropic"]
    critic = [p for p, _ in chain_for("critic") if p != "anthropic"]
    check("chat zinciri deepseek ile başlar", chat[0] == "deepseek")
    check("chat zincirinde OpenRouter yedek var", "openrouter" in chat)
    check("critic farklı sağlayıcı ailesiyle başlar", critic[0] in ("gemini", "groq"))
    check("critic'te OpenRouter var ama ilk değil", "openrouter" in critic and critic[0] != "openrouter")
    check("critic'te OpenRouter farklı aile (Llama)", any(
        p == "openrouter" and "llama" in (m or "").lower() for p, m in chain_for("critic")))
    check("chain'de tekrar yok", len(chat) == len(set(chat)))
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
    metrics.record_cost = lambda model, usd: captured.update(model=model, usd=usd)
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
    metrics.record_cost = lambda model, usd: captured.update(model=model, usd=usd)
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
    check("YouTube için ön çalıştırma hazır", bool(yt["prefetch"])
          and yt["prefetch"]["name"] == "youtube_find"      # A2: ön çalıştırma yalnız aday arar, Lucy seçer
          and yt["prefetch"]["args"]["sorgu"] == "Bilim")
    check("kısa görevde araç listesi daraltıldı", yt["tools"] and len(yt["tools"]) <= 14)

    vis = T.advice("ekranda ne var")
    check("ekran sorusunda see_screen var", "see_screen" in vis["tools"])
    check("ekran sorusunda ui_tree/windows yok",
          "ui_tree" not in vis["tools"] and "windows" not in vis["tools"])

    multi = T.advice("masaüstündeki dosyayı oku ve sonra özetle")
    check("karmaşık görevde filtre yok", multi["tools"] is None and multi["prefetch"] is None)

    defs = [{"type": "function", "function": {"name": n}} for n in ("see_screen", "browser_open", "windows")]
    kept = T.filter_definitions(defs, {"tools": {"see_screen"}})
    check("araç şemaları süzüldü", [d["function"]["name"] for d in kept] == ["see_screen"])
    check("boş sonuç olursa hepsi kalır", T.filter_definitions(defs, {"tools": {"yok"}}) == defs)
    check("ipucu metni üretiliyor", "ARAÇ POLİTİKASI" in T.hint_block(yt))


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


def test_watch_react():
    from core import watch_react as W

    old_cfg, old_gen = W._cfg, None
    spoken = []

    def cfg(key, default):
        return {"watch.react": True, "watch.react_min_gap_sec": 0,
                "watch.react_max_per_10min": 3, "watch.react_max_per_hour": 20}.get(key, default)

    import core.live_voice as lv
    old_gen = lv.generate_live_reaction
    counter = {"i": 0}
    havuz = (
        "Grafikler ilginç görünüyor, ne anlatıyor bu video?",
        "CPU yüzde doksana fırlamış, video mu yaptı bunu?",
        "Fanlar coştu, makine ısınıyor galiba.",
        "Bu sahne tanıdık geldi ama emin olamadım.",
    )

    def fake_gen(ctx, fallback="", cache_key=""):
        line = havuz[counter["i"] % len(havuz)]
        counter["i"] += 1
        return line

    lv.generate_live_reaction = fake_gen
    W._cfg = cfg
    # Gerçek data/lucy_state.json'dan bağımsız: kullanıcı sessiz mod açmış olabilir.
    from unittest.mock import patch as _patch
    _iso = [_patch("core.state_manager.can", lambda *a, **k: True),
            _patch("core.mind.voice_gate._proactive_allowed", lambda i: (True, ""))]
    for _p in _iso:
        _p.start()
    from core import mind as _mind
    _mind.guard().clear()
    W._state.update(last=0.0, times=__import__("collections").deque(maxlen=64),
                    last_desc="", last_line="", spoken=0, skipped="", styles=0,
                    silent=0, lines=__import__("collections").deque(maxlen=4))
    # Bu bölüm eski yolu (en az ara, 10 dk tavanı, tavır sırası) sınar: canlilik.v1 kapalı sabitlenir. Bayrak açık yol
    # (dürtü motoru, kota/sıra yok) tests/consumers_urges_test.py'de.
    _outer_flag = _os.environ.get("JARVIS_CANLILIK_V1")
    _os.environ["JARVIS_CANLILIK_V1"] = "0"
    try:
        check("handler yoksa yorum yok", W.maybe_react("Ekranda bir grafik var") is None)

        W.set_handler(lambda t: spoken.append(t) or True)
        line = W.maybe_react("Ekranda bir grafik var", diff=0.2)
        check("yeni sahnede yorum üretildi", bool(line) and spoken == [line])

        check("aynı sahne tekrar yorumlanmaz",
              W.maybe_react("Ekranda bir grafik var", prev="Ekranda bir grafik var", diff=0.0) is None)
        check("benzer sahne 'similar' olarak atlandı", W.status()["skipped"] == "similar")

        # Ses patlaması: görüntü aynı olsa da tepki verilmeli
        W._state["last"] = 0.0
        line2 = W.maybe_react("Ekranda bir grafik var", prev="Ekranda bir grafik var",
                              diff=0.0, spike=True, heard="[5 sn önce] buna bak")
        check("ses patlaması benzer sahneye rağmen tepki verdi", bool(line2))
        check("stil rotasyonu ilerledi", W._state.get("styles", 0) >= 2)
        check("son yorumlar hafızada", len(W._state.get("lines") or []) >= 2)

        W._state["times"] = __import__("collections").deque(
            [__import__("time").monotonic()] * 3, maxlen=64)
        check("10 dakika limiti uygulandı", W.maybe_react("Bambaşka bir sahne", diff=0.3) is None)

        # [SESSIZ] sözleşmesi: model konuşmaya değmez derse hiç konuşulmaz.
        W._state["times"].clear()
        W._state["last"] = 0.0
        lv.generate_live_reaction = lambda *a, **k: "[SESSIZ]"
        check("[SESSIZ] etiketi konuşmuyor", W.maybe_react("Bambaşka bir sahne", diff=0.5) is None)
        check("[SESSIZ] nedeni kaydedildi", W.status()["skipped"] == "silent_tag")
        check("[SESSIZ] sayacı arttı", W.status()["silent"] >= 1)
        lv.generate_live_reaction = fake_gen

        # Sohbet kilidi: aktifken proaktif yorum üretilmez (sohbeti bölmesin). Sabit süreli kilit eski yoldur
        # (canlilik.v1 kapalı); bayrak açık yolda yerini konuşma zemini alır (tests/initiative_urges_test.py).
        _old_flag = _os.environ.get("JARVIS_CANLILIK_V1")
        _os.environ["JARVIS_CANLILIK_V1"] = "0"
        W._state["times"].clear()
        W._state["last"] = 0.0
        W.set_chat_active(True, hold_sec=30)
        check("sohbet kilidi yorumu engeller", W.maybe_react("Yepyeni bir sahne", diff=0.9) is None)
        check("sohbet kilidi nedeni kaydedildi", W.status()["skipped"] == "chat_active")
        check("sohbet kilidi durumu görünür", W.status()["chat_active"] is True)
        W.set_chat_active(False)
        check("sohbet kilidi kalkınca serbest", W.status()["chat_active"] is False)
        if _old_flag is None:
            _os.environ.pop("JARVIS_CANLILIK_V1", None)
        else:
            _os.environ["JARVIS_CANLILIK_V1"] = _old_flag
    finally:
        if _outer_flag is None:
            _os.environ.pop("JARVIS_CANLILIK_V1", None)
        else:
            _os.environ["JARVIS_CANLILIK_V1"] = _outer_flag
        for _p in _iso:
            _p.stop()
        W._cfg = old_cfg
        lv.generate_live_reaction = old_gen
        W.set_handler(None)
        W.set_chat_active(False)
        W._state.update(last=0.0, times=__import__("collections").deque(maxlen=64))


def test_fast_vision_fallback():
    from tools import vision as V

    old = V._openrouter_vision
    calls = []
    try:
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
    finally:
        V._openrouter_vision = old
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
    old_syn = F.synthesize
    try:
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
        F.synthesize = old_syn


def test_fish_msgpack():
    from tools import fish_voice as F

    old_ref, old_http, old_vid = F._reference_payload, F._http, F.voice_id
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
        F._reference_payload = lambda: [{"audio": b"\x01\x02" * 8, "text": "deneme"}]
        F._http = lambda: _Client()
        F.voice_id = lambda: ""
        wav = F.synthesize("Merhaba")
        check("inline klonda msgpack gövdesi", captured["headers"].get("Content-Type") == "application/msgpack")
        check("gövde ham byte", isinstance(captured["content"], (bytes, bytearray)) and len(captured["content"]) > 8)
        check("msgpack yanıtı WAV", bool(wav) and wav[:4] == b"RIFF")
    finally:
        F._reference_payload, F._http, F.voice_id = old_ref, old_http, old_vid


def test_fish_free_fallback():
    from tools import fish_voice as F

    old_ref, old_http, old_vid = F._reference_payload, F._http, F.voice_id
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
        F._reference_payload = lambda: [{"audio": b"\x00" * 8, "text": "deneme"}]
        F._http = lambda: _Client()
        F.voice_id = lambda: ""
        wav = F.synthesize("Merhaba")
        check("402'de ücretsiz modele düşüldü",
              len(models) == 2 and models[1] == "s2.1-pro-free" and bool(wav))
    finally:
        F._reference_payload, F._http, F.voice_id = old_ref, old_http, old_vid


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
        check("retry kararı bütçeye uyuyor", recovery.should_retry(v, 0) and not recovery.should_retry(v, 1))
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

    C.evaluate = always_reject
    try:
        out = B.Jarvis._verify_and_recover(FakeJarvis(), "hedef", "ilk cevap")
    finally:
        C.evaluate = real_eval
    check("sonsuz döngü yok: en fazla 2 denetim", calls["n"] == 2)
    check("düzeltilmiş cevap kullanıldı", "düzeltilmiş cevap" in out)
    check("doğrulanamadı notu eklendi", "doğrulayamadım" in out)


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


def test_worker_notifications():
    """İşçi ajanı bildirim kuyruğu tüketilebilmeli (main._drain_bg_events bağlar)."""
    from core import worker_agent as WA

    WA.pop_completed_notifications()  # artıkları temizle
    WA._COMPLETED_QUEUE.append({"id": "t1", "task": "deneme", "spoken": "Görev bitti.", "raw": {}})
    items = WA.pop_completed_notifications()
    check("işçi bildirimi tüketildi", bool(items) and items[0]["spoken"] == "Görev bitti.")
    check("işçi kuyruğu boşaldı", WA.pop_completed_notifications() == [])


def test_worker_spawn_completes_without_unbound_error():
    """Arka plan işçisi generate_live_reaction'ı gölgelemeden tamamlanmalı.

    Regresyon: _worker içindeki yerel import, modül düzeyindeki adı local yapıp
    satır 108'de UnboundLocalError üretiyordu; bildirim kuyruğa hiç düşmüyordu.
    """
    from core import worker_agent as WA

    old_synth = WA.synthesize_and_run
    old_gen = WA.generate_live_reaction
    old_speaker = WA._SPEAKER_REF
    WA.pop_completed_notifications()
    WA._TASKS.clear()
    try:
        WA.synthesize_and_run = lambda _task: {"ok": True, "summary": "test sonucu"}
        WA.generate_live_reaction = lambda *a, **k: "test bildirimi"
        WA.bind_worker_speaker(None)
        res = WA.spawn_background_task("arka plan testi")
        check("işçi görevi başlatıldı", bool(res.get("handled")))
        deadline = time.time() + 1.5
        notes = []
        while time.time() < deadline:
            notes = WA.pop_completed_notifications()
            if notes:
                break
            time.sleep(0.01)
        check("işçi çökmeden bildirim üretti",
              bool(notes) and notes[0].get("spoken") == "test bildirimi")
    finally:
        WA.synthesize_and_run = old_synth
        WA.generate_live_reaction = old_gen
        WA.bind_worker_speaker(old_speaker)
        WA._TASKS.clear()
        WA.pop_completed_notifications()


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
    from memory.learner import _is_trivial_message
    check("sohbet isteği hafızaya işlenmez",
          _is_trivial_message("Kediler hakkında ilginç bir bilgi ver"))
    check("soru hafızaya işlenmez", _is_trivial_message("Kuzu napıyo?"))
    check("kişisel bilgi işlenir",
          not _is_trivial_message("Benim adım Eray ve İstanbul'da yaşıyorum"))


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
    from core.tool_policy import rank_definitions
    names = {
        "read_file": "Dosya içeriğini okur",
        "list_dir": "Klasördeki dosyaları listeler",
        "open_youtube_latest": "YouTube kanalının son videosunu açar",
        "browser_open": "Tarayıcıda site açar",
    }
    defs = [
        {"type": "function", "function": {"name": n, "description": d}}
        for n, d in names.items()
    ]
    ranked = rank_definitions(defs, "masaüstündeki dosyayı oku ve sonra özetle", k=4)
    got = [d["function"]["name"] for d in (ranked or [])]
    check("tool rag read_file seçildi", "read_file" in got)
    check("tool rag sınırlı liste", len(got) <= 15)
    yt = [d["function"]["name"] for d in (rank_definitions(defs, "youtube videosunu aç", k=4) or [])]
    check("tool rag youtube seçildi", "open_youtube_latest" in yt)


def test_status_and_repeat():
    from core.worker_agent import try_worker_reflex
    from tools.vision import _screen_vision_model

    check("durum sorusu reflex'e takılmaz",
          try_worker_reflex("Arka planda calisan gorev var mi?") is None)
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
               test_watch_react, test_fast_vision_fallback, test_auto_watch_trigger,
               test_fish_provider, test_fish_msgpack, test_fish_free_fallback,
               test_metrics_record, test_events_and_observer,
               test_critic_and_recovery, test_recovery_loop_cap, test_journal_rollback,
               test_critic_scope_and_voice_short, test_recovery_gate, test_worker_notifications,
               test_worker_spawn_completes_without_unbound_error,
               test_agent_task_isolation, test_purpose_models, test_learner_filter,
               test_router_groq_first, test_semantic_router, test_tool_rag,
               test_status_and_repeat, test_router_semantic_first):
        fn()
    print("\nAJAN ALTYAPI TESTLERI GECTI")


if __name__ == "__main__":
    main()
