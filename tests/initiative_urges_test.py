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
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))
TMP = Path(tempfile.mkdtemp(prefix="initiative_urges_"))
os.environ["JARVIS_RAPPORT_FILE"] = str(TMP / "rapport.json")
import config.settings  # noqa: E402,F401  (.env loads with override=True: the env below is written AFTER it)

# Y1 (ADR-058): the arbiter reads/writes Lucy's life and will stores; fail-closed isolation (abort if not under TMP).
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
    from core.mind import advertisers

    advertisers._ozetler = lambda: []   # the hatirla verb never reads the real session-summary DB here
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
    U.feed("seslenme", 1000.0, "çok sıkıldı")
    with patch.object(I, "boredom", lambda now=None: 0.95):
        ok = any(I.allows_speech("callout", _ctx("boşta"))[0] for _ in range(50))
    check(ok, "zemin boşken güçlü seslenme dürtüsü söze dönüşebilir")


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

    with patch.object(I, "boredom", lambda now=None: 0.95), patch.object(I, "sense", lambda: _ctx("boşta")):
        U.floor_set("eray")
        res = V.say("callout", produce, lambda t: delivered.append(t) or True)
        check(not res.spoken and not produced, f"zemin Eray'dayken üretim bile başlamaz: {res.reason}")
        U.floor_set("bos")

        def produce_barge(avoid):
            U.floor_set("eray")    # Lucy düşünürken Eray konuşmaya başladı
            return "Bir şey diyecektim aslında."

        res = V.say("callout", produce_barge, lambda t: delivered.append(t) or True)
        check(not res.spoken and not delivered, f"sözden hemen önce zemin yeniden denetlenir: {res.reason}")
        check(U.floor_state()["holder"] == "eray", "Eray'ın zemini korunur")
        check(U.level("seslenme") > 900, "söylenemeyen söz dürtüyü harcamaz (blocked)")
        U.floor_set("bos")
        seen_holder = []
        res = V.say("callout", produce, lambda t: seen_holder.append(U.floor_state()["holder"]) or True)
        check(res.spoken and seen_holder == ["lucy"], f"söz sırasında zemin Lucy'de: {res.reason} {seen_holder}")
        check(U.floor_state()["holder"] == "bos", "söz bitince zemin boşa döner")
        check(U.level("seslenme") < 1.0, "söylenen söz dürtüyü harcar")

        U.feed("seslenme", 1000.0, "yine sıkıldı")

        def boom(avoid):
            raise RuntimeError("model düştü")

        res = V.say("callout", boom, lambda t: True)
        check(not res.spoken and U.floor_state()["holder"] == "bos", "üretim hatasında zemin boşa döner")
        res = V.say("callout", lambda a: "[SESSIZ]", lambda t: True)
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
    from core.mind import urges as U

    I, _ = _fresh("tick")
    calls = []
    I.register(speak=lambda intent, extra: calls.append(intent) or True)
    t = [10_000.0]
    with patch.object(I, "boredom", lambda now=None: 0.9), patch.object(I, "sense", lambda: _ctx("boşta")), \
         patch.object(I.time, "time", lambda: t[0]):
        for _ in range(400):
            t[0] += 5.0
            I.tick()
            if "callout" in calls:
                break
    check(U.snapshot()["kanallar"]["seslenme"]["neden"] != "", "sıkılma seslenme dürtüsünü besler")
    check("callout" in calls, f"sıkılan Lucy tetik beklemeden seslenebilir: {calls}")
    I, _ = _fresh("tick-eray")
    calls.clear()
    I.register(speak=lambda intent, extra: calls.append(intent) or True)
    U.floor_set("eray")
    t = [10_000.0]
    with patch.object(I, "boredom", lambda now=None: 0.9), patch.object(I, "sense", lambda: _ctx("boşta")), \
         patch.object(I.time, "time", lambda: t[0]):
        for _ in range(400):
            t[0] += 5.0
            I.tick()
    check(not [c for c in calls if c in ("callout", "inner_monologue")], f"Eray konuşurken seslenmez: {calls}")
    I.reset_for_tests()


def hazir_durtu():
    """Ateşlenen dürtü söze dönene kadar hazır kalır (ön kontrol + VoiceGate iki kez zar atmaz)."""
    from core.mind import urges as U

    I, _ = _fresh("hazir")
    U.feed("seslenme", 1000.0, "çok sıkıldı")
    with patch.object(I, "boredom", lambda now=None: 0.9):
        first = next((n for n in range(200) if I.allows_speech("callout", _ctx("boşta"))[0]), None)
        check(first is not None, "güçlü dürtü ateşlenir")
        check(all(I.allows_speech("callout", _ctx("boşta"))[0] for _ in range(20)),
              "ateşlenmiş dürtü söylenene kadar hazır kalır")
        I.note_spoken("callout", "spoke")
        check(U.level("seslenme") == 0.0, "söylenince dürtü harcanır")
        check(not any(I.allows_speech("callout", _ctx("boşta"))[0] for _ in range(50)),
              "harcanan dürtü hemen yeniden ateşlenmez")


def hazir_durtu_rica_sonrasi():
    """Fix 1: ateşlenen istek, ardından gelen "sus" ricasıyla yeniden tartılır (hazır durum ricayı ezmez)."""
    from core.mind import rapport, urges as U

    I, _ = _fresh("hazir-rica")
    U.feed("seslenme", 1000.0, "çok sıkıldı")
    cur = {"tur": "diğer", "medya": ""}
    with patch.object(I, "boredom", lambda now=None: 0.9), patch.object(rapport, "situation", lambda: dict(cur)):
        fired = any(I.allows_speech("callout", _ctx("diğer"))[0] for _ in range(200))
        check(fired, "güçlü dürtü ateşlendi (hazır)")
        rapport.accept("konusma", "azalt", "Eray sessiz kalmamı istedi", siddet=0.9, gecerlilik="bugun",
                       current=cur)
        check(I.restraint_level("diğer", intent="callout") > 0.5, "sus ricası kabul edildi")
        after = [I.allows_speech("callout", _ctx("diğer"))[0] for _ in range(5)]
        check(not any(after), f"ricadan sonra hazır istek söze dönmez: {after}")
        calls = []
        I.register(speak=lambda intent, extra: calls.append(intent) or True)
        with patch.object(I, "sense", lambda: _ctx("diğer")):
            I.tick()
        check("callout" not in calls, f"ricadan sonraki tick seslenmez: {calls}")


def uretim_sonrasi_ret():
    """Fix 2: üretimden sonraki ret (teslim edilmedi, tekrar, hata) kısmen harcar, hazır durumu bitirir — model her tick
    yeniden çağrılmaz. Yalnız zemin reddi `blocked`dır."""
    from core.mind import urges as U, voice_gate as V

    I, _ = _fresh("uretim-ret")
    U.feed("seslenme", 1000.0, "çok sıkıldı")
    produced = []

    def produce(avoid):
        produced.append(avoid)
        return f"Eray, şuna bir bak {len(produced)}."

    with patch.object(I, "boredom", lambda now=None: 0.9), patch.object(I, "sense", lambda: _ctx("boşta")):
        first = None
        for _ in range(200):
            res = V.say("callout", produce, lambda t: False)
            if produced:
                first = res
                break
        check(first is not None and not first.spoken and first.reason == "teslim edilmedi",
              f"teslim edilemeyen söz: {first}")
        lvl = U.level("seslenme")
        check(lvl < 1000.0 * 0.95, f"teslim edilemeyen söz dürtüyü kısmen harcar: {lvl:.1f}")
        check("seslenme" not in I._S.ready, "teslim edilemeyen sözden sonra hazır durum biter")
        n = len(produced)
        for _ in range(5):
            V.say("callout", produce, lambda t: False)
        check(len(produced) - n <= 1, f"model her denemede yeniden çağrılmaz: {len(produced) - n}")
    for reason, outcome in (("zemin dolu", "blocked"), ("zemin: söz sırası başkasına geçti", "blocked"),
                            ("tekrar: aynı açılış", "silent"), ("bayat: ekran değişti", "silent"),
                            ("teslim hatası: OSError", "silent"), ("üretim hatası: RuntimeError", "silent"),
                            ("sessiz/boş", "silent")):
        check(V._outcome(V.SayResult(False, reason=reason)) == outcome, f"sonuç eşlemesi: {reason} -> {outcome}")
    check(V._outcome(V.SayResult(True, text="x")) == "spoke", "söz -> spoke")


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
    age(12.0)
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
        res = V.say("callout", lambda a: produced.append(a) or "Merhaba.", lambda t: True)
    check(not res.spoken and not produced and res.reason == "zemin dolu",
          f"bayrak açıkken talep hatası = söz yok: {res}")


def ic_ses_teslim():
    """Fix 5: inner_monologue teslimi speak() False dönerse söylenmiş sayılmaz."""
    import collections
    import types
    from core import inner_monologue as M
    from core.mind import urges as U

    I, _ = _fresh("ic-ses-teslim")
    U.feed("seslenme", 1000.0, "çok sıkıldı")
    sp = types.SimpleNamespace(speak=lambda *a, **k: False, is_speaking=lambda: False)
    br = types.SimpleNamespace(inner_voice=lambda *a, **k: "Eray, biraz mola versene artık.")
    old = dict(M._state)
    M._state.update(brain=br, speaker=sp, listener=None, last_spoke=0.0, times=collections.deque(maxlen=32))
    try:
        with patch.object(I, "boredom", lambda now=None: 0.9), patch.object(I, "sense", lambda: _ctx("boşta")), \
             patch.object(M, "_busy", lambda: False), patch.object(M, "_context", lambda: ""):
            results = [M.speak("callout") for _ in range(50)]
        check(not any(results), "speak() False → iç ses söylenmiş sayılmaz")
    finally:
        M._state.clear()
        M._state.update(old)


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


def hazir_oran_tek_zar():
    """Fix round 2 / 2–3: oran reddinde dt baştan başlar; bir denemede (tick → VoiceGate) oran bir kez tartılır."""
    from core.mind import rapport, urges as U

    I, _ = _fresh("oran")
    U.feed("seslenme", 1000.0, "çok sıkıldı")
    cur = {"tur": "diğer", "medya": ""}
    with patch.object(I, "boredom", lambda now=None: 0.9), patch.object(rapport, "situation", lambda: dict(cur)):
        rec_hi = I.receptivity("callout", _ctx("diğer"))
        rapport.accept("konusma", "azalt", "Eray biraz daha az konuşmamı istedi", siddet=0.5, gecerlilik="bugun",
                       current=cur)
        rec_lo = I.receptivity("callout", _ctx("diğer"))
        ratio = rec_lo / rec_hi
        check(0.3 < ratio < 0.7, f"yarı alıcılık: {ratio:.2f}")
        both = 0
        n = 600
        for _ in range(n):
            t = I.time.time()
            with I._LOCK:
                I._S.ready["seslenme"] = (t, rec_hi)
            first = I.allows_speech("callout", _ctx("diğer"))[0]
            if not first:
                check(I._S.rolled.get("seslenme", 0.0) >= t, "oran reddinde zar aralığı şimdiden başlar")
                continue
            if I.allows_speech("callout", _ctx("diğer"))[0]:
                both += 1
        rate = both / n
        check(abs(rate - ratio) < 0.08, f"bir denemede oran bir kez tartılır: {rate:.2f} ≈ {ratio:.2f} "
                                        f"(ratio² = {ratio * ratio:.2f})")


def jest_kipirdanma():
    """C5 G1: gesture receptivity (`body_receptivity("jest")`) keeps "sus" (a speech request) out of the body and is
    0 in a call; the boredom-gated fidget kind is gone."""
    from core.mind import initiative as I

    I.reset_for_tests()
    with patch.object(I, "boredom", lambda now=None: 0.9), patch.object(I, "_persist_restraint", lambda: None):
        I.restrain(0.9, "test")
        check("izlerken + sus ricası: jest olabilir", I.body_receptivity("jest", _ctx("izliyor")) > 0.0)
        ok, why = I.allows_motion("roam", _ctx("izliyor"))
        check("izlerken: ekranda gezinme yok", not ok)
        check("görüşmede: jest yok", I.body_receptivity("jest", _ctx("görüşme")) == 0.0)
        try:
            I.allows_motion("fidget", _ctx("izliyor"))
            check("fidget türü kalmadı", False)
        except ValueError:
            check("fidget türü kalmadı", True)
        I.release("test")


def y1_satisfy_pass_over_perform():
    """Y1 Task 3 (ADR-058): small initiative APIs the arbiter spends urges through (single urge writer)."""
    I, U = _fresh("y1-api")
    U.feed("hareket", 0.8, "test")
    before = U.level("hareket")
    I.satisfy("hareket", 0.5)
    after = U.level("hareket")
    check(0.0 < after < before, f"satisfy spends a share ({before:.3f} -> {after:.3f})")
    with I._LOCK:
        I._S.ready["hareket"] = (1.0, 1.0)
    I.satisfy("hareket", 0.3)
    check("hareket" in I._S.ready, "partial satisfy keeps the ready state")
    I.satisfy("hareket", 1.0)
    check("hareket" not in I._S.ready and U.level("hareket") <= 1e-9, "full satisfy ends ready, urge gone")
    I.satisfy("hareket", float("nan"))
    I.satisfy("yok_boyle", 1.0)   # unknown channel: logged, no raise
    check(True, "satisfy tolerates bad input")

    I, U = _fresh("y1-pass")
    U.feed("seslenme", 0.8, "test")
    lvl = U.level("seslenme")
    with I._LOCK:
        I._S.ready["seslenme"] = (1.0, 1.0)
    I.pass_over("seslenme")
    check("seslenme" not in I._S.ready, "pass_over ends the ready state")
    check(U.level("seslenme") < lvl, "pass_over partly spends (silent semantics)")
    I.pass_over("yok_boyle")
    check(True, "pass_over tolerates an unknown channel")

    I, U = _fresh("y1-perform")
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
    """C5 G1: boredom's thoughts come from the `dalma` urge (probabilistic, no band crossing): a bored, quiet Lucy's
    mind drifts into thoughts, a barely bored one rarely; a boredom band crossing is still an arbiter event but births
    no thought; a call (görüşme) keeps her mind from drifting; a born thought spends part of the urge."""
    def run(seed, b, activity="boşta", secs=3600, trig=None):
        I, U = _fresh(seed)
        thoughts = []
        I.register(think=lambda why: thoughts.append(why) or "düşündüm")
        t = [10_000.0]
        with contextlib.ExitStack() as st:
            st.enter_context(patch.object(I, "boredom", lambda now=None: b))
            st.enter_context(patch.object(I, "sense", lambda: _ctx(activity)))
            st.enter_context(patch.object(I.time, "time", lambda: t[0]))
            st.enter_context(patch.object(I, "_yasam_acik", lambda: False))
            if trig is not None:
                st.enter_context(patch.object(I, "_triggers", lambda ctx: list(trig)))
            while t[0] < 10_000.0 + secs:
                t[0] += 5.0
                I.tick()
        lvl = U.level("dalma", now=t[0])
        I.reset_for_tests()
        return thoughts, lvl

    bored, _ = run("dalma-sikkin", 0.6)
    calm, _ = run("dalma-sakin", 0.05)
    check(len(bored) >= 3 and all("aklı daldı" in w for w in bored), f"bored + quiet: her mind drifts ({len(bored)}/h)")
    check(len(bored) > 3 * max(1, len(calm)), f"barely bored: rare drifting ({len(calm)} vs {len(bored)})")
    print(f"  dalma: sıkılma 0.6 → {len(bored)} düşünce/sa, 0.05 → {len(calm)}")
    call, lvl = run("dalma-gorusme", 0.9, activity="görüşme")
    check(call == [] and lvl > 0.0, f"in a call her mind does not drift (urge kept): {call}")
    band, _ = run("dalma-bant", 0.0, secs=60, trig=[("sikilma", "sıkılma eşiği 0.4")])
    check(band == [], f"a boredom band crossing births no thought by itself: {band}")
    I, U = _fresh("dalma-harca")
    I.register(think=lambda why: "düşündüm")
    U.feed("dalma", 5.0, "test", now=20_000.0)
    with patch.object(I.time, "time", lambda: 20_000.0), patch.object(U, "should_fire", lambda *a, **k: True):
        check(I._dalma_step(_ctx("boşta"), 20_000.0), "fired + thought formed")
    check(0.0 < U.level("dalma", now=20_000.0) < 5.0, "a born thought spends part of the urge")
    I.register(think=lambda why: "")
    before = U.level("dalma", now=20_000.0)
    with patch.object(U, "should_fire", lambda *a, **k: True):
        I._S.thought_now = False
        check(not I._dalma_step(_ctx("boşta"), 20_000.0), "fired, no thought formed")
    check(U.level("dalma", now=20_000.0) == before, "no thought -> the urge is not spent")
    I.reset_for_tests()


def main():
    zemin_kesin_kural()
    yokken_sessiz()
    alicilik_rica()
    konusma_yorgunlugu_kusluk()
    zemin_talebi()
    voice_gate_zemin()
    zemin_girisleri()
    tick_seslenme()
    hazir_durtu()
    hazir_durtu_rica_sonrasi()
    uretim_sonrasi_ret()
    kusluk_kirginlikla_biter()
    zemin_ses_ve_talep_hatasi()
    ic_ses_teslim()
    ses_durumu_takilmaz()
    hazir_oran_tek_zar()
    jest_kipirdanma()
    y1_satisfy_pass_over_perform()
    y1_donus_nedeni_sikilmayla_ezilmez()
    dalma_dusunce()
    print(f"INISIYATIF + DURTU TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
