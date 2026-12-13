"""Adım 3 / Task 2 (ADR-044) — `initiative` dürtü motoruna bağlanır: alıcılık, zemin girişleri, konuşma yorgunluğu.

- Kendiliğinden söz `urges` zemininden geçer: zemin Eray'da ya da Lucy'de iken HİÇBİR
  niyet konuşamaz (tek kesin kural). Zemin atomik alınır (VoiceGate talebi) ve sözden hemen önce yeniden denetlenir.
- Alıcılık (Eray'ın dikkat olasılığı) varlık, etkinlik, son etkileşim, rica eğimi ve konuşma yorgunluğundan doğar.
- `LUCY_SPOKE` konuşma yorgunluğunu artırır; Lucy'nin cevabı küslük sayacını düşürmez (eski tur bağı kalktı).
Ağ yok; tohumlu; birkaç saniye.
"""
import contextlib
import math
import os
import sys
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))
TMP = Path(tempfile.mkdtemp(prefix="initiative_urges_"))
os.environ["JARVIS_RAPPORT_FILE"] = str(TMP / "rapport.json")
import config.settings  # noqa: E402,F401  (.env loads with override=True: the env below is written AFTER it)

# Lucy's life / will stores: fail-closed isolation (abort if not under TMP).
os.environ["JARVIS_RAPPORT_FILE"] = str(TMP / "rapport.json")
os.environ["JARVIS_LIFE_FILE"] = str(TMP / "life.json")
os.environ["JARVIS_WILL_FILE"] = str(TMP / "will.json")
os.environ["JARVIS_COMMITMENTS_FILE"] = str(TMP / "commitments.json")


def _yalitim():
    from core.mind import commitments, life, rapport, will
    from soul import mood

    with mood._WRITE_LOCK:
        mood._PENDING = None
    mood.MOOD_PATH = TMP / "mood.json"
    commitments.reset_for_tests(str(TMP / "commitments.json"))
    for ad, yol in (("life", life.STORE), ("will", will.STORE), ("rapport", rapport.STORE),
                    ("mood", mood.MOOD_PATH), ("commitments", commitments.STORE)):
        if TMP.resolve() not in Path(yol).resolve().parents:
            raise SystemExit(f"ABORT: {ad} store not under temp dir: {yol}")


_yalitim()

PASS = 0
INTENTS = ("watch", "inner_monologue", "callout", "jealousy")


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def _ctx(activity: str, since_chat: float = 1e9):
    from core.mind.initiative import Context

    return Context(activity=activity, title="x", idle_sec=0, audio=0, fullscreen=False, since_chat=since_chat)


def _fresh(seed: str = "init-urges"):
    from core.mind import initiative as I, rapport, urges as U
    from soul import mood

    I.reset_for_tests()
    U.reset_for_tests()
    U.set_seed_for_tests(seed)
    rapport.reset_for_tests(str(TMP / f"rapport_{seed}.json"))
    mood.flush()
    mood.MOOD_PATH = TMP / f"mood_{seed}.json"
    mood.reset()
    return I, U


def zemin_kesin_kural():
    for holder in ("eray", "lucy"):
        I, U = _fresh(f"zemin-{holder}")
        for ch in U.CHANNELS:
            U.feed(ch, 1000.0, "çok güçlü an")
        U.floor_set(holder)
        with patch.object(I, "boredom", lambda now=None: 0.95):
            hits = sum(1 for _ in range(500) for intent in INTENTS
                       for ctx in (_ctx("boşta"), _ctx("lucy_ile", 5.0), _ctx("izliyor"))
                       if I.allows_speech(intent, ctx)[0])
        check(hits == 0, f"zemin {holder} iken hiçbir niyet konuşamaz (oldu: {hits})")
        check(I.claim_floor("watch") == "", f"zemin {holder} iken zemin talebi alınamaz")
    I, U = _fresh("zemin-bos")
    with patch.object(I, "_soz_kapisi", lambda: ""), patch.object(I, "_yasam_acik", lambda: True):
        ok, why = I.allows_speech(I.OWN_INTENT, _ctx("boşta"))
        check(ok, f"floor free: her own decided line may speak: {why}")
        for intent in ("callout", "watch", "inner_monologue", "jealousy", "proposal", "news"):
            ok, why = I.allows_speech(intent, _ctx("boşta"))
            check(not ok and "Lucy'nin kendisi karar verir" in why,
                  f"one mind: {intent} never speaks on its own ({why})")


def yokken_sessiz():
    from core import presence as P

    I, U = _fresh("away")
    for ch in U.CHANNELS:
        U.feed(ch, 1000.0, "çok güçlü an")
    P.observe(600.0, 0.0, now=50_000.0)
    check(P.state() == "away", "Eray yok")
    for intent in INTENTS:
        check(I.receptivity(intent, _ctx("boşta")) == 0.0, f"{intent}: yokken alıcılık 0")
        ok, why = I.allows_speech(intent, _ctx("boşta"))
        check(not ok and "Eray yok" in why, f"{intent}: yokken sesli söz yok ({why})")
    I.reset_for_tests()


def alicilik_rica():
    from core.mind import rapport

    I, U = _fresh("rica")
    cur = {"tur": "izliyor", "medya": ""}
    with patch.object(rapport, "situation", lambda: dict(cur)):
        r0 = I.receptivity("watch", _ctx("izliyor"))
        check(0.0 < r0 < math.inf, f"izlerken alıcılık pozitif: {r0}")
        rapport.accept("yorum", "artir", "Eray daha çok yorum yapmamı istedi", siddet=0.7, gecerlilik="bugun",
                       current=cur)
        r1 = I.receptivity("watch", _ctx("izliyor"))
        check(r1 > r0, f"'daha çok yorum' ricası alıcılığı artırır: {r0:.3f} -> {r1:.3f}")
        rapport.reset_for_tests(str(TMP / "rapport_sus.json"))
        rapport.accept("konusma", "azalt", "Eray sessiz kalmamı istedi", siddet=0.9, gecerlilik="bugun",
                       current=cur)
        r2 = I.receptivity("watch", _ctx("izliyor"))
        check(r2 < r0, f"'sus' ricası alıcılığı düşürür: {r0:.3f} -> {r2:.3f}")
    I, U = _fresh("rica-gorusme")
    check(I.receptivity("watch", _ctx("görüşme")) == 0.0, "Eray başkasıyla görüşürken alıcılık 0")
    near = I.receptivity("callout", _ctx("lucy_ile", since_chat=5.0))
    far = I.receptivity("callout", _ctx("odaklı_iş"))
    check(near > far, f"az önce konuştuysa dikkati Lucy'ye daha yakın: {near:.3f} > {far:.3f}")
    from soul import mood
    fresh = I.receptivity("callout", _ctx("diğer"))
    mood.note("test", speech_fatigue=0.9)
    tired = I.receptivity("callout", _ctx("diğer"))
    check(tired < fresh, f"konuşma yorgunluğu alıcılığı kısar: {fresh:.3f} -> {tired:.3f}")
    src = (ROOT / "core" / "mind" / "initiative.py").read_text(encoding="utf-8")
    body = src.split("def receptivity", 1)[1].split("\ndef ", 1)[0]
    check("INTERRUPTIBILITY" not in body, "alıcılık sabit bölünebilirlik tablosunu kullanmaz")


def alicilik_oyunda_rica():
    """Instant spectator (2026-12-13): his active request to comment more IS his attention being open to her. In a game
    it counts like having just talked to her; without it a reaction to his game reads `alicilik.seyir.oyun` (his 12-13
    yes to her watching), other talk stays at the 0.003 game base; "sus" stays."""
    from core.mind import rapport

    I, U = _fresh("oyun-rica")
    cur = {"tur": "oyun", "medya": ""}
    with patch.object(rapport, "situation", lambda: dict(cur)):
        # 2026-12-13 Eray "yes, watch my matches": a reaction to his game reads persona `alicilik.seyir.oyun`; other
        # talk in his game (a callout) stays near-silent
        seyir = U.params()["alicilik"]["seyir"]["oyun"]
        base = I.receptivity("watch", _ctx("oyun"))
        check(abs(base - seyir) < 0.02 and 0.05 < base < 0.4, f"no request: his openness to her watching ({base:.4f})")
        check(0.0 < I.receptivity("callout", _ctx("oyun")) < 0.01, "no request: a callout in his game stays near-silent")
        out = I.receptivity("watch", _ctx("odaklı_iş"))
        check(0.0 < out < 0.01, f"no request: focused work likewise ({out:.4f})")
        rapport.accept("yorum", "artir", "Eray oyun oynarken yorum yapmamı istedi", siddet=0.7, gecerlilik="bugun",
                       current=cur)
        boost = I.speech_boost("oyun", "watch")
        check(boost > 0.3, f"the request is on the books ({boost:.2f})")
        r = I.receptivity("watch", _ctx("oyun"))
        check(r > 0.3 and abs(r - (base + (1.0 - base) * min(1.0, boost))) < 0.05,
              f"with the request his openness in a game is the request's strength, not base x 1.8 ({r:.3f})")
        check(I.receptivity("watch", _ctx("oyun", since_chat=5.0)) >= r - 1e-9,
              "just talked to her is at least as near as the request")
        check(I.receptivity("watch", _ctx("görüşme")) == 0.0, "in a call the request opens nothing")
        # another activity: unchanged in kind (still raises, never above 1 now)
        r_izle = I.receptivity("watch", _ctx("izliyor"))
        check(0.55 < r_izle <= 1.0, f"watching + request: raised, bounded ({r_izle:.3f})")
        # "sus" unchanged: lowers
        rapport.reset_for_tests(str(TMP / "rapport_oyun_sus.json"))
        rapport.accept("konusma", "azalt", "Eray sessiz kalmamı istedi", siddet=0.9, gecerlilik="bugun", current=cur)
        r_sus = I.receptivity("watch", _ctx("oyun"))
        check(r_sus <= base + 1e-9, f"'sus' request: not raised ({r_sus:.4f} <= {base:.4f})")
    src = (ROOT / "core" / "mind" / "initiative.py").read_text(encoding="utf-8")
    body = src.split("def receptivity", 1)[1].split("\ndef ", 1)[0]
    check("max(near, boost)" in body, "the request is attention (the old multiplier stays only as a floor)")


def konusma_yorgunlugu_kusluk():
    from core import bus
    from soul import mood

    _fresh("fatigue")
    f0 = mood.emotion_axes()["speech_fatigue"]
    bus.publish(bus.LUCY_SPOKE, text="Bu oldukça uzun bir cümle; Lucy epey konuştu, sesi biraz yoruldu. " * 3,
                source="watch")
    f1 = mood.emotion_axes()["speech_fatigue"]
    check(f1 > f0, f"LUCY_SPOKE konuşma yorgunluğunu artırır: {f0} -> {f1}")
    mood.on_lucy_reply("Uzun bir cevap daha, yorgunluk burada ikinci kez sayılmamalı. " * 3)
    f2 = mood.emotion_axes()["speech_fatigue"]
    check(abs(f2 - f1) < 1e-9, f"cevap yorgunluğu ikinci kez saymaz (tek yol LUCY_SPOKE): {f1} -> {f2}")
    # C3 Task 1: bayrak açık yolda küslük elle tur yazılarak değil hakaretin açtığı kırgınlıktan doğar (`kus`).
    mood.on_user_message("sen aptalsın")
    k0 = dict(mood._load()["kus"])
    mood.on_lucy_reply("Hıh.")
    check(k0["duzey"] > 0 and mood._load()["kus"] == k0,
          "Lucy'nin cevabı küslüğe dokunmaz (tur bağı kalktı)")


def zemin_talebi():
    """M1: should_fire True ile söz arasındaki yarış — zemin atomik alınır, sözden önce yeniden denetlenir."""
    from core.mind import urges as U

    U.reset_for_tests()
    tok = U.try_claim("yorum")
    check(bool(tok) and U.floor_state()["holder"] == "lucy", "talep zemini Lucy'ye geçirir")
    check(U.try_claim("seslenme") == "", "zemin Lucy'deyken ikinci talep alınamaz")
    check(U.claim_valid(tok), "talep geçerli")
    U.floor_set("bos")
    check(U.claim_valid(tok) and U.floor_state()["holder"] == "lucy", "sohbet döngüsünün 'boş'u süren talebi bozmaz")
    U.floor_set("eray")
    check(not U.claim_valid(tok) and U.floor_state()["holder"] == "eray", "Eray konuşmaya başlayınca talep düşer")
    check(U.release_claim(tok, spoke=False) is False and U.floor_state()["holder"] == "eray",
          "düşmüş talep bırakılınca Eray'ın zeminine dokunmaz")
    U.floor_set("bos")
    tok2 = U.try_claim("yorum")
    lv0 = U.floor_state()["liveliness"]
    check(U.release_claim(tok2, spoke=True) and U.floor_state()["holder"] == "bos", "söz bitince zemin boşa döner")
    check(U.floor_state()["liveliness"] > lv0, "söylenen söz sohbet canlılığını artırır")
    check(U.release_claim(tok2, spoke=True) is False, "aynı talep iki kez bırakılamaz")
    # Yarış: aynı anda 16 iş parçacığı → tam bir talep.
    U.reset_for_tests()
    got, start = [], threading.Barrier(16)

    def _try():
        start.wait()
        t = U.try_claim("yorum")
        if t:
            got.append(t)

    ths = [threading.Thread(target=_try) for _ in range(16)]
    for th in ths:
        th.start()
    for th in ths:
        th.join()
    check(len(got) == 1, f"eşzamanlı taleplerden yalnız biri zemini alır: {len(got)}")
    # Mühendislik sigortası: bırakılmayan talep sonsuza dek susturmaz.
    U.reset_for_tests()
    tok3 = U.try_claim("yorum", now=1000.0)
    check(U.floor_state(now=1000.0 + 5)["holder"] == "lucy", "taze talep sürer")
    check(U.floor_state(now=1000.0 + 10_000)["holder"] == "bos" and not U.claim_valid(tok3, now=1000.0 + 10_000),
          "unutulmuş talep sigortayla düşer")
    # M3: sonlu olmayan güç bekletir.
    U.reset_for_tests()
    check(U.floor_blocks(float("nan")) is True and U.floor_blocks(float("inf")) is True,
          "sonlu olmayan dürtü gücü zemin tarafından bekletilir")


def voice_gate_zemin():
    from core.mind import urges as U, voice_gate as V

    I, _ = _fresh("vg")
    U.feed("seslenme", 1000.0, "çok sıkıldı")
    produced, delivered = [], []

    def produce(avoid):
        produced.append(avoid)
        return "Eray, biraz ara versene, gözlerin kızarmış."

    with patch.object(I, "boredom", lambda now=None: 0.95), patch.object(I, "sense", lambda: _ctx("boşta")), \
            patch.object(I, "_yasam_acik", lambda: True), patch("core.presence.audible_ok", lambda: (True, "")):
        U.floor_set("eray")
        res = V.say(I.OWN_INTENT, produce, lambda t: delivered.append(t) or True)
        check(not res.spoken and not produced, f"zemin Eray'dayken üretim bile başlamaz: {res.reason}")
        U.floor_set("bos")

        def produce_barge(avoid):
            U.floor_set("eray")    # Lucy düşünürken Eray konuşmaya başladı
            return "Bir şey diyecektim aslında."

        res = V.say(I.OWN_INTENT, produce_barge, lambda t: delivered.append(t) or True)
        check(not res.spoken and not delivered, f"sözden hemen önce zemin yeniden denetlenir: {res.reason}")
        check(U.floor_state()["holder"] == "eray", "Eray'ın zemini korunur")
        U.floor_set("bos")
        seen_holder = []
        res = V.say(I.OWN_INTENT, produce, lambda t: seen_holder.append(U.floor_state()["holder"]) or True)
        check(res.spoken and seen_holder == ["lucy"], f"söz sırasında zemin Lucy'de: {res.reason} {seen_holder}")
        check(U.floor_state()["holder"] == "bos", "söz bitince zemin boşa döner")

        def boom(avoid):
            raise RuntimeError("model düştü")

        res = V.say(I.OWN_INTENT, boom, lambda t: True)
        check(not res.spoken and U.floor_state()["holder"] == "bos", "üretim hatasında zemin boşa döner")
        res = V.say(I.OWN_INTENT, lambda a: "[SESSIZ]", lambda t: True)
        check(not res.spoken and U.floor_state()["holder"] == "bos", "[SESSIZ] sonrası zemin boşa döner")


def zemin_girisleri():
    from core import watch_react as W
    from core.mind import urges as U
    from core.nervous_system import frontend_bridge as FB

    _fresh("fb")
    FB.set_chat_hold(30, floor="lucy", turn="eray")
    st = U.floor_state()
    check(st["holder"] == "lucy" and st["son_konusan"] == "eray", f"Eray konuştu → Lucy'nin sırası: {st}")
    check(W.is_chat_active(), "izleme: sohbet kilidi zeminden okunur")
    FB.set_chat_hold(25, floor="bos", turn="lucy")
    st = U.floor_state()
    check(st["holder"] == "bos" and st["liveliness"] > 0.5, f"cevap bitti → zemin boş, sohbet canlı: {st}")
    check(not W.is_chat_active(), "izleme: sabit süreli kilit yok (zemin boş)")
    FB.set_floor("eray")
    check(U.floor_state()["holder"] == "eray", "Eray'ın sesi başlayınca zemin Eray'da")
    FB.set_floor("bos")
    FB.set_chat_hold(8)
    check(U.floor_state()["holder"] == "bos" and U.floor_state()["son_konusan"] == "lucy",
          "eski çağrı (yalnız süre) Lucy'nin sözü sayılır, zemini tutmaz")
    src = (ROOT / "core" / "watch_react.py").read_text(encoding="utf-8")
    body = src.split("def is_chat_active", 1)[1].split("\ndef ", 1)[0]
    check("floor" in body, "izleme sohbet kilidi zemine bağlı")


def tick_seslenme():
    """Boredom feeds the urge to call out; when it fires the tick WAKES her life loop (what she says is hers)."""
    from core.mind import self_loop as SL, urges as U

    def run(holder):
        I, _ = _fresh(f"tick-{holder}")
        U.floor_set(holder)
        wakes = []
        t = [10_000.0]
        with patch.object(I, "boredom", lambda now=None: 0.9), patch.object(I, "sense", lambda: _ctx("boşta")), \
             patch.object(I.time, "time", lambda: t[0]), patch.object(I, "_yasam_acik", lambda: True), \
             patch.object(SL, "uyandir", lambda olay, ayrinti="", durtu="", now=None: wakes.append(durtu)):
            for _ in range(400):
                t[0] += 5.0
                I.tick()
                if "seslenme" in wakes:
                    break
        return I, wakes

    I, wakes = run("bos")
    check(U.snapshot()["kanallar"]["seslenme"]["neden"] != "", "sıkılma seslenme dürtüsünü besler")
    check("seslenme" in wakes, f"a bored Lucy's urge to call out wakes her loop without a trigger: {wakes}")
    I, wakes = run("eray")
    check("seslenme" not in wakes and "ic_ses" not in wakes, f"while Eray talks no speech urge wakes her: {wakes}")
    I.reset_for_tests()


def kusluk_kirginlikla_biter():
    """Fix 3 → C3 Task 1: bayrak açık — küslük (`kus`) kırgınlıktan doğar, zamanla çözülür (sayaç yok); küslük ≠
    kırgınlık: küslük yarım saat mertebesinde geçer, kırgınlık saatlerce iz bırakır (eski ~3.4 sa "taban HURT_HIGH
    altına inene dek küs" geçici kararının yerini aldı)."""
    from soul import mood
    from soul.affect import grievances

    def age(hours):
        data = mood._load()
        for g in data.get("grievances") or []:
            g["at"] = float(g["at"]) - hours * 3600
            g["last"] = float(g.get("last") or g["at"]) - hours * 3600
        data["last_ts"] = float(data.get("last_ts") or 0.0) - hours * 3600
        if isinstance(data.get("kus"), dict):
            data["kus"]["at"] = float(data["kus"].get("at") or 0.0) - hours * 3600

    _fresh("kusluk")
    mood.on_user_message("sen aptalsın")
    check(mood.label() == "sulk", "hakaret küstürdü (tur yazılmadan)")
    k0 = dict(mood._load()["kus"])
    for _ in range(4):
        mood.on_lucy_reply("Hıh.")
    check(mood._load()["kus"] == k0 and mood.label() == "sulk", "cevaplar küslüğe dokunmaz")
    age(1.0)
    mood.on_user_message("bugün hava nasıl")
    check(mood.label() != "sulk", f"1 saat sonra küslük çözüldü: {mood.kus_level()}")
    check(bool(grievances.open_list(mood._load())), "kırgınlık ise sürüyor (küslük ≠ kırgınlık)")
    age(72.0)   # the memory of a hurt lives long (HALF_LIFE_H 8 h, slice 4b); days later it is gone
    mood.on_user_message("bugün hava nasıl")
    check(not grievances.open_list(mood._load()) and mood.kus_level() == 0.0, "kırgınlık kapanınca küslük yok")


def zemin_ses_ve_talep_hatasi():
    """Fix 4: Lucy'nin önceki sözü hâlâ duyuluyorsa yeni söz başlamaz. Fix 7: talep alınamazsa (hata) söz yok."""
    from core.mind import urges as U, voice_gate as V

    I, _ = _fresh("ses")
    tok = U.try_claim("seslenme")
    playing = [True]
    I.register(audible=lambda: playing[0])
    check(not I.floor_still_mine(tok), "Lucy'nin sesi sürerken talep söz başlatmaz")
    playing[0] = False
    check(I.floor_still_mine(tok), "ses bitince talep geçerli")
    U.release_claim(tok, spoke=False)
    produced = []
    with patch.object(V, "_proactive_allowed", lambda i: (True, "")), \
         patch.object(V, "_claim", side_effect=RuntimeError("zemin okunamadı")):
        res = V.say(I.OWN_INTENT, lambda a: produced.append(a) or "Merhaba.", lambda t: True)
    for reason, outcome in (("zemin dolu", "blocked"), ("zemin: söz sırası başkasına geçti", "blocked"),
                            ("tekrar: aynı açılış", "silent"), ("bayat: ekran değişti", "silent"),
                            ("teslim hatası: OSError", "silent"), ("üretim hatası: RuntimeError", "silent"),
                            ("sessiz/boş", "silent")):
        check(V._outcome(V.SayResult(False, reason=reason)) == outcome, f"sonuç eşlemesi: {reason} -> {outcome}")
    check(not res.spoken and not produced and res.reason == "zemin dolu",
          f"bayrak açıkken talep hatası = söz yok: {res}")


def ses_durumu_takilmaz():
    """Fix round 2 / 1: sentez hatasında yayınlanan "speaking" takılı kalmaz; `_lucy_audible` canlı oynatma bayrağına
    güvenir, konuşmacı yoksa yayınlanan duruma yalnız tazeyse."""
    import types
    import jarvis_bridge
    from voice import speaker as S

    fake = types.SimpleNamespace(last_state={"state": "idle"})
    states = []

    def fake_set_state(st):
        jarvis_bridge._STATE_AT["at"] = __import__("time").monotonic()
        fake.last_state["state"] = st
        states.append(st)

    sp = S.JarvisSpeaker.__new__(S.JarvisSpeaker)
    sp.__dict__.update(_speaking=False, _stream_completed=False, _play_lock=threading.Lock(), _mixer_ready=False,
                       _channel=None, _epoch=0, _current_stop_event=None, _text_queue=None, _audio_queue=None,
                       _synth_thread=None, _play_thread=None, _pending_texts=[], _spoken_texts=[],
                       _last_interrupt=None, user_speaking_fn=None, _fish_tags=False)
    with patch.dict(sys.modules, {"server": fake}), patch.object(jarvis_bridge, "set_state", fake_set_state), \
         patch.object(jarvis_bridge, "send_amplitude", lambda *a: None), \
         patch.object(jarvis_bridge, "send_audio_stop", lambda *a: None), \
         patch.object(sp, "_synthesize_bytes", lambda text, stop_event: None):
        check(sp.speak("Bu cümle seslendirilemeyecek.", block=False, interrupt=False) is True, "akış başladı")
        fake_set_state("speaking")   # izleme tutucusu speak() True dönünce böyle yapıyor (dialog_loop)
        sp._synth_thread.join(5)
        sp._play_thread.join(5)
        check(not sp.is_speaking(), "sentez hatası: konuşmacı konuşmuyor")
        check(fake.last_state["state"] == "idle", f"sentez hatası: yayınlanan durum boşa döner ({states})")

        from core.mind import initiative as I
        I.reset_for_tests()
        I.register(audible=sp.is_speaking)
        fake.last_state["state"] = "speaking"      # bayat/takılı yayın
        check(not I._lucy_audible(), "canlı oynatma bayrağı yayınlanan bayat 'speaking'i yener")
        sp._speaking = True
        check(I._lucy_audible(), "konuşmacı çalıyorsa Lucy duyuluyor")
        sp._speaking = False
        I.reset_for_tests()                         # konuşmacı kayıtlı değil: yayına yalnız tazeyse güven
        jarvis_bridge._STATE_AT["at"] = __import__("time").monotonic()
        check(I._lucy_audible(), "taze 'speaking' yayını duyuluyor sayılır")
        jarvis_bridge._STATE_AT["at"] = __import__("time").monotonic() - 10 * I._SES_BAYAT_SN
        check(not I._lucy_audible(), "bayat 'speaking' yayını Lucy'yi susturmaz")


def jest_kipirdanma():
    """C5 G1: gesture receptivity (`body_receptivity("jest")`) keeps "sus" (a speech request) out of the body and is
    0 in a call; the boredom-gated fidget kind is gone."""
    from core.mind import initiative as I

    I.reset_for_tests()
    with patch.object(I, "boredom", lambda now=None: 0.9), patch.object(I, "_persist_restraint", lambda: None):
        I.restrain(0.9, "test")
        check("izlerken + sus ricası: jest olabilir", I.body_receptivity("jest", _ctx("izliyor")) > 0.0)
        ok, why = I.allows_motion("roam", _ctx("izliyor"))
        check("no roam performer registered: the body cannot walk", not ok)
        check("görüşmede: jest yok", I.body_receptivity("jest", _ctx("görüşme")) == 0.0)
        try:
            I.allows_motion("fidget", _ctx("izliyor"))
            check("fidget türü kalmadı", False)
        except ValueError:
            check("fidget türü kalmadı", True)
        I.release("test")


def perform_api():
    """The performer registry the actuators go through (`perform` / `_call`)."""
    I, U = _fresh("perform")
    obj = object()

    def boom(*a):
        raise RuntimeError("kabuk yok")
    I.register(ham=lambda *a: obj, patlar=boom, args=lambda *a: a)
    check(I.perform("ham") is obj, "perform returns the raw callback value")
    check(I.perform("args", 1, "x") == (1, "x"), "perform passes arguments")
    check(I.perform("patlar") is None, "perform swallows an error (None)")
    check(I.perform("kayitsiz") is None, "perform without a registration → None")
    check(I._call("ham") is True and I._call("patlar") is False, "_call keeps its bool contract")
    check(isinstance(I.lucy_audible(), bool), "public lucy_audible wrapper")
    check(not hasattr(I, "satisfy") and not hasattr(I, "pass_over"), "the arbiter's urge-spending API is gone")


def y1_donus_nedeni_sikilmayla_ezilmez():
    """Gemini #5: `_feed_boredom` bekleyen dönüş raporunun nedenini ("donus") ezmez; rapor söylenince sıkılma yeniden
    nedendir. Ayrıca medya kalıbı "again/against/bargain/tabii" gibi kelimeleri izleme saymaz (Gemini #1)."""
    I, U = _fresh("donus-nedeni")
    t0 = 80_000.0
    with patch.object(I, "boredom", lambda now=None: 0.9):
        I._feed_boredom(t0)
        U.feed("seslenme", 1.0, reason="donus", now=t0)
        I._feed_boredom(t0 + 2.0)
        check(U.snapshot(t0 + 2.0)["kanallar"]["seslenme"]["neden"] == "donus",
              "bekleyen dönüş raporu sıkılma beslemesiyle ezilmez")
        U.discharge("seslenme", "spoke", now=t0 + 3.0)
        I._feed_boredom(t0 + 5.0)
        check(U.snapshot(t0 + 5.0)["kanallar"]["seslenme"]["neden"].startswith("sıkılma"),
              "rapor söylenince neden yeniden sıkılma")
    pat = dict(I.ACTIVITY_PATTERNS)["izliyor"]
    for t in ("Re: try again tomorrow - Gmail", "against the plan.docx - Word", "bargain list - Notepad",
              "tabii yarın konuşuruz - WhatsApp"):
        check(not pat.search(t), f"medya kalıbı izleme saymaz: {t}")
    check(bool(pat.search("Kızıl Goncalar - GAİN")) or bool(pat.search("Kizil Goncalar - Gain")),
          "gerçek Gain sekmesi hâlâ izleme")


def dalma_dusunce():
    """One mind: boredom feeds the `dalma` urge (her mind drifting); when it fires (probabilistic, no band crossing) it
    wakes her life loop — a bored, quiet Lucy often, a barely bored one rarely; a call keeps her mind from drifting."""
    from core.mind import self_loop as SL

    def run(seed, b, activity="boşta", secs=3600):
        I, U = _fresh(seed)
        wakes = []

        def wake(olay, ayrinti="", durtu="", now=None):
            if durtu == "dalma":
                wakes.append(durtu)
                U.discharge("dalma", "silent")

        t = [10_000.0]
        with contextlib.ExitStack() as st:
            st.enter_context(patch.object(I, "boredom", lambda now=None: b))
            st.enter_context(patch.object(I, "sense", lambda: _ctx(activity)))
            st.enter_context(patch.object(I.time, "time", lambda: t[0]))
            st.enter_context(patch.object(I, "_yasam_acik", lambda: True))
            st.enter_context(patch.object(SL, "uyandir", wake))
            while t[0] < 10_000.0 + secs:
                t[0] += 5.0
                I.tick()
        lvl = U.level("dalma", now=t[0])
        I.reset_for_tests()
        return wakes, lvl

    bored, _ = run("dalma-sikkin", 0.6)
    calm, _ = run("dalma-sakin", 0.05)
    check(len(bored) >= 3, f"bored + quiet: her mind drifts ({len(bored)}/h)")
    check(len(bored) > 3 * max(1, len(calm)), f"barely bored: rare drifting ({len(calm)} vs {len(bored)})")
    print(f"  dalma: sıkılma 0.6 → {len(bored)} uyanış/sa, 0.05 → {len(calm)}")
    call, lvl = run("dalma-gorusme", 0.9, activity="görüşme")
    check(call == [] and lvl > 0.0, f"in a call her mind does not drift (urge kept): {call}")


def sohbet_saati_yok():
    """kw sweep 2026-12-08 (ADR-044): "talked < 90 s ago -> no urge may wake her" was a clock veto. The conversation is
    judged by the floor (holder / liveliness inside `urges.should_fire`) and receptivity, not by a stopwatch: right after
    he spoke a strong silent urge still wakes her; while the floor is his or hers, nothing wakes."""
    I, U = _fresh("sohbet-saati")
    src = (ROOT / "core" / "mind" / "initiative.py").read_text(encoding="utf-8")
    body = src.split("def _urge_wakes", 1)[1].split("\ndef ", 1)[0]
    check("CHAT_RECENT_SEC" not in body and "since_chat <" not in body, "_urge_wakes has no chat-recency clock")
    for holder, ch, want in (("bos", "hareket", True), ("eray", "hareket", True),   # silent body channel: not floor-bound
                             ("bos", "yorum", True), ("eray", "yorum", False), ("lucy", "yorum", False)):
        I, U = _fresh(f"sohbet-saati-{holder}-{ch}")
        U.floor_set(holder)
        U.feed(ch, 1000.0, "çok güçlü an")
        with patch.object(I, "_durtu_alicilik", lambda c, ctx: 1.0), \
             patch.object(I, "allows_gesture", lambda ctx, now: (False, "")), \
             patch.object(I, "_uyandir", lambda olay, ayrinti="", durtu="": None):
            got = I._urge_wakes(_ctx("lucy_ile", since_chat=5.0), time.time())
        check((ch in got) is want, f"5 s after he spoke, floor {holder}, {ch}: fires={ch in got} (want {want})")
    I.reset_for_tests()


def main():
    sohbet_saati_yok()
    zemin_kesin_kural()
    yokken_sessiz()
    alicilik_rica()
    alicilik_oyunda_rica()
    konusma_yorgunlugu_kusluk()
    zemin_talebi()
    voice_gate_zemin()
    zemin_girisleri()
    tick_seslenme()
    kusluk_kirginlikla_biter()
    zemin_ses_ve_talep_hatasi()
    ses_durumu_takilmaz()
    jest_kipirdanma()
    perform_api()
    y1_donus_nedeni_sikilmayla_ezilmez()
    dalma_dusunce()
    print(f"INISIYATIF + DURTU TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
