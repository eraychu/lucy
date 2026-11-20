"""Adım 3 — son bütün incelemesinin düzeltmeleri (final-review I-1..I-4, Minor 1–8).

- I-1: konuşma yorgunluğu kendi zaman sabitiyle doğal söner (Eray hiç konuşmasa da yığılmaz).
- I-2: ret isteğin şiddetini düşürür (Eray'ın kararlılığı × yakınlık × oyunbazlık); pazarlık iç durum söndükçe
  kendiliğinden ukde'ye / vazgeçti'ye döner; açık sorusu olan müzakere yeniden önerilmez. Sayaç yok.
- I-3: oyunda / odaklı işte alıcılık neredeyse sıfır; cevapsız seslenme sonraki seslenmenin alıcılığını kısar
  (umursanmadım duygusu; Eray seslenince geçer).
- I-4: persona "8. İraden" bölümü yalnız bayrak açıkken isteme girer.
- Minor: kendiliğinden söz cümlede biter; sıkılma katsayıları persona'da; bayat tavır etiketi uygulanmaz; okuma yolu
  salt okunur; yedek ukde değeri; aynı düşünce iki kez düşünülmez, var olan istekler düşünceye verilir; öneri sorusunun
  ömrü persona'dan.
Ağ yok; sahte saat; tohumlu; birkaç saniye.
"""
import contextlib
import math
import os
import sys
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import config.settings  # noqa: E402,F401  (.env override=True yükler; ortam bundan SONRA yazılır)

os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))
TMP = Path(tempfile.mkdtemp(prefix="adim3_final_"))
os.environ["JARVIS_RAPPORT_FILE"] = str(TMP / "rapport.json")
os.environ["JARVIS_WILL_FILE"] = str(TMP / "will.json")

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


@contextlib.contextmanager
def flag(on: bool):
    old = os.environ.get("JARVIS_CANLILIK_V1")
    os.environ["JARVIS_CANLILIK_V1"] = "1" if on else "0"
    try:
        yield
    finally:
        if old is None:
            os.environ.pop("JARVIS_CANLILIK_V1", None)
        else:
            os.environ["JARVIS_CANLILIK_V1"] = old


def _clock(t0=None):
    T = [float(t0 if t0 is not None else time.time())]
    fake = SimpleNamespace(time=lambda: T[0], monotonic=lambda: T[0], strftime=time.strftime, sleep=lambda s: None)
    return T, fake


def _fresh(name: str):
    from core.mind import initiative as I, pending as P, private_voice as PV, rapport, urges as U, will as W
    from core.mind.repeat_guard import guard
    from soul import mood

    I.reset_for_tests()
    U.reset_for_tests()
    U.set_seed_for_tests(name)
    PV.reset_for_tests()
    rapport.reset_for_tests(str(TMP / f"rapport_{name}.json"))
    W.reset_for_tests(str(TMP / f"will_{name}.json"))
    P.reset_for_tests() if hasattr(P, "reset_for_tests") else None
    mood.MOOD_PATH = TMP / f"mood_{name}.json"
    mood.reset()
    guard().clear()


LINE = ("Eray, bu sayfadaki şu fotoğraf bana geçen hafta konuştuğumuz deniz kenarındaki kasabayı hatırlattı, "
        "gördün mü?")


# ---------------------------------------------------------------- I-1
def i1_fatigue_decays_in_silence():
    """fatigue_repro.py: 6 dk'da bir kendiliğinden söz, Eray hiç konuşmuyor → yorgunluk kararlı kalır (≈0.24)."""
    from core import bus
    from core.mind import urges as U
    from soul import mood

    with flag(True):
        _fresh("i1")
        T, fake = _clock()
        tau = float(U.params()["duygu"]["konusma_yorgunlugu_tau_sn"])
        with patch.object(mood, "time", fake):
            mood.reset()
            seen = []
            for _ in range(12):
                T[0] += 6 * 60
                bus.publish(bus.LUCY_SPOKE, text=LINE, source="inner_monologue")
                seen.append(mood.emotion_axes()["speech_fatigue"])
            inc = min(0.08, len(LINE) / 1600.0)
            steady = inc / (1.0 - math.exp(-360.0 / tau))
            check(max(seen) <= steady + 0.02, f"I-1: yorgunluk doğrusal yığılmaz (kararlı ≈{steady:.2f}): {seen}")
            check(seen[-1] >= steady * 0.8, f"I-1: kararlı değere yaklaşır: {seen[-1]:.3f} ~ {steady:.3f}")
            # Uzun sessizlik: okuma yolu sönmüş görünümü verir (bir duygu olayını beklemeden).
            before = seen[-1]
            T[0] += tau * 2
            view = mood.emotion_axes()["speech_fatigue"]
            check(abs(view - before * math.exp(-2.0)) < 0.01, f"I-1: sessizlikte görünüm söner: {before}→{view}")
            # Görünüm yazmaz: dosyadaki değer aynı kalır, sonraki olay geçen zamanı yine bir kez uygular.
            check(abs(float(mood._load()["axes"]["speech_fatigue"]) - before) < 0.002, "I-1: görünüm salt okunur")
            mood.on_user_message("selam")
            after = mood.emotion_axes()["speech_fatigue"]
            check(abs(after - view) < 0.02, f"I-1: Eray'ın mesajı ani düşüş yaratmaz: görünüm {view} → {after}")


def i1_flag_off_legacy():
    from soul import mood

    with flag(False):
        _fresh("i1off")
        T, fake = _clock()
        with patch.object(mood, "time", fake):
            mood.reset()
            mood.note("test", speech_fatigue=0.8)
            f0 = mood.emotion_axes()["speech_fatigue"]
            T[0] += 12 * 60
            check(mood.emotion_axes()["speech_fatigue"] == f0, "I-1 kapalı: okuma görünümü eskisi gibi (sönmesiz)")
            mood.on_user_message("selam")
            f1 = mood.emotion_axes()["speech_fatigue"]
            check(abs(f1 - f0 * 0.5) < 0.02, f"I-1 kapalı: eski 12 dk yarılanma aynen: {f0} → {f1}")


# ---------------------------------------------------------------- I-2
def _cevap(tur, alinti="hayır", guven=0.9, ciddi=False):
    from core.understanding.schema import OneriCevabi

    return OneriCevabi(soru_id="", tur=tur, alinti=alinti, guven=guven, ciddi=ciddi)


def _refused(name, siddet=0.9, guven=0.9, t0=1_000_000.0):
    from core.mind import will as W

    _fresh(name)
    d = W.desire("Eray'la birlikte bu akşam film izlemek", siddet, "ic_ses", now=t0)
    W.propose(d["id"], soz="Bu akşam film izleyelim mi?", now=t0 + 1)
    durum = W.on_answer(d["id"], _cevap("ret", guven=guven), now=t0 + 5)
    rec = W._find(d["id"])
    return W, d["id"], durum, W.strength(rec, t0 + 5)


def i2_refusal_lowers_desire():
    from core.mind import will as W
    from soul import mood

    with flag(True):
        W_, rid, durum, g = _refused("i2a")
        check(durum == "muzakere" and g < 0.9 * 0.8, f"I-2: ret isteği söndürür ({g:.2f}), müzakere sürer")
        check(0.0 < W.feed_strength(1_000_005.0) <= g + 1e-9, "I-2: öneriyi sönmüş şiddetiyle besler")
        _, _, _, g_firm = _refused("i2b", guven=0.98)
        _, _, _, g_soft = _refused("i2c", guven=0.76)
        check(g_firm < g_soft, f"I-2: kararlı ret daha çok söndürür: {g_firm:.2f} < {g_soft:.2f}")
        # Oyunbazken pazarlığa heveslidir: aynı ret daha az söndürür (iç durumdan; kelime değil).
        _fresh("i2d")
        mood.note("test", playful=0.9)
        t0 = 1_000_000.0
        d = W.desire("Eray'la birlikte bu akşam film izlemek", 0.9, "ic_ses", now=t0)
        W.propose(d["id"], now=t0 + 1)
        W.on_answer(d["id"], _cevap("ret"), now=t0 + 5)
        g_play = W.strength(W._find(d["id"]), t0 + 5)
        check(g_play > g, f"I-2: oyunbazken ret daha az söndürür: {g_play:.2f} > {g:.2f}")
        # Koşul ret değildir: şiddet değişmez.
        _fresh("i2e")
        d = W.desire("Eray'la birlikte bu akşam film izlemek", 0.9, "ic_ses", now=t0)
        W.propose(d["id"], now=t0 + 1)
        W.on_answer(d["id"], _cevap("kosul", alinti="önce iş"), now=t0 + 5)
        check(abs(W.strength(W._find(d["id"]), t0 + 5) - 0.9 * math.exp(-5 / W._params()["istek_tau_sn"])) < 1e-6,
              "I-2: koşul isteği söndürmez")


def i2_negotiation_fades_naturally():
    from core.mind import will as W

    with flag(True):
        # Zayıf istek reddedilince pazarlığa hevesi kalmaz: hemen ukde (ama hâlâ içinde).
        _W, rid, durum, g = _refused("i2f", siddet=0.4)
        check(durum == "ukde" and W._find(rid).ukde_siddet > 0, f"I-2: zayıf istek reddedilince ukde: {durum} {g:.2f}")
        check(any(x["id"] == rid for x in W.grudges(1_000_006.0)), "I-2: ukde özel iç seste görünür")
        # Güçlü istek: müzakere iç durum söndükçe kendiliğinden ukde'ye döner (sayaç yok, yalnız sönme).
        _W, rid, durum, g = _refused("i2g")
        p = W._params()
        t_end = 1_000_005.0 + p["istek_tau_sn"] * math.log(g / (p["muzakere_esigi"] * 0.95))
        check(W.open_items(t_end - 600)[0]["durum"] == "muzakere", "I-2: heves sürerken müzakere sürer")
        check(not W.open_items(t_end), "I-2: heves sönünce istek yaşayan listeden çıkar")
        rec = W._find(rid)
        check(rec.durum == "ukde" and "kaldı" in rec.kapanis, f"I-2: müzakere → ukde: {rec.durum} {rec.kapanis}")
        # Uzun aradan sonra (tick yokken) istek unutma eşiğinin altına da inmişse vazgeçer.
        _W, rid, _d, _g = _refused("i2h")
        W.open_items(1_000_005.0 + p["istek_tau_sn"] * 20)
        check(W._find(rid).durum == "vazgecti", "I-2: tamamen sönen müzakere → vazgeçti")


def i2_no_repropose_while_waiting():
    from core.mind import will as W

    with flag(True):
        _W, rid, durum, g = _refused("i2i")
        check(W.next_proposal(1_000_006.0) is not None, "I-2: müzakerede (soru yok) yeniden önerilebilir")
        W.choose_stance(rid, "diretme", now=1_000_007.0)
        check(W._find(rid).soru_id, "I-2: üsteleme yeni soru açtı")
        check(W.next_proposal(1_000_008.0) is None, "I-2: kendi üstelemesine cevap beklerken yeniden önermez")
        check(W.feed_strength(1_000_008.0) == 0.0, "I-2: cevap beklenirken öneri beslenmez")


# ---------------------------------------------------------------- I-3
def _ctx(activity, since_chat=1e9):
    from core.mind.initiative import Context

    return Context(activity=activity, title="x", idle_sec=0, audio=0, fullscreen=False, since_chat=since_chat)


def i3_receptivity_game_focus():
    from core.mind import initiative as I

    with flag(True):
        _fresh("i3a")
        for act in ("oyun", "odaklı_iş"):
            r = I.receptivity("callout", _ctx(act))
            check(r < 0.01, f"I-3: {act} sırasında alıcılık neredeyse sıfır: {r:.4f}")
        check(I.receptivity("callout", _ctx("geziniyor")) > 0.3, "I-3: gezinirken alıcılık olağan")
        near = I.receptivity("callout", _ctx("oyun", since_chat=5))
        check(near > 0.5, f"I-3: Eray az önce onunla konuştuysa oyunda da duyar: {near:.2f}")


def i3_unheeded_callout():
    from core.mind import initiative as I

    with flag(True):
        _fresh("i3b")
        T, fake = _clock()
        ctx = _ctx("geziniyor")
        with patch.object(I, "time", fake):
            r0 = I.receptivity("callout", ctx)
            I.note_callout_unanswered()
            r1 = I.receptivity("callout", ctx)
            I.note_callout_unanswered()
            r2 = I.receptivity("callout", ctx)
            check(r2 < r1 < r0 * 0.75, f"I-3: cevapsız seslenme sonrakinin alıcılığını kısar: {r0:.2f}>{r1:.2f}>{r2:.2f}")
            check(abs(I.receptivity("watch", ctx) - I.receptivity("watch", ctx)) < 1e-9
                  and I.receptivity("watch", ctx) > r1, "I-3: yalnız seslenme kısılır (yorum değil)")
            T[0] += 6 * 3600
            check(I.receptivity("callout", ctx) > r0 * 0.95, "I-3: umursanmadım duygusu kendiliğinden söner")
            I.note_callout_unanswered()
            I.note_user_chat()
            check(abs(I.receptivity("callout", ctx) - r0) < 1e-6, "I-3: Eray seslenince duygu geçer")
            I.note_callout_unanswered()
            I._on_contact()
            check(abs(I.receptivity("callout", ctx) - r0) < 1e-6, "I-3: dokunma da karşılıktır")


def _sim_hour(activity_title, seed, minutes=60):
    """sim.py'nin küçültülmüş hali: gerçek `initiative.tick` sahte saatle, Eray kendi işine dalmış (girdi canlı)."""
    from core import presence as P, state_manager
    from core.mind import initiative as I, pending as PD, private_voice as PV, urges as U, will as W

    _fresh(f"sim-{seed}")
    U.set_seed_for_tests(seed)
    I._RNG.seed(f"init:{seed}")
    U._RNG.seed(f"urges:{seed}")
    T, fake = _clock()
    spoken = []
    I.register(speak=lambda intent, extra="": spoken.append((T[0], intent)) or True, think=lambda why: False)
    patches = [patch.object(m, "time", fake) for m in (I, U, PV, W, PD, P)]
    patches += [patch.object(I, "_foreground", lambda: (activity_title, False)),
                patch.object(I, "_idle_seconds", lambda: 1.0), patch.object(I, "_audio_level", lambda: 0.0),
                patch.object(state_manager, "can", lambda *a, **k: True)]
    for p in patches:
        p.start()
    try:
        t_end = T[0] + minutes * 60
        while T[0] < t_end:
            T[0] += 5.0
            I.tick()
    finally:
        for p in patches:
            p.stop()
        I.register(speak=lambda *a, **k: False, think=lambda *a, **k: False)
    return spoken


def i3_sim_game_and_code():
    with flag(True):
        for title in ("VALORANT", "main.py - Visual Studio Code"):
            n = sum(len(_sim_hour(title, s)) for s in ("s1", "s2", "s3"))
            check(n == 0, f"I-3 sim: {title} 3×60 dk: kendiliğinden seslenme yok (eski yolda 0): {n}")
        n = sum(len(_sim_hour("Hesap makinesi", s)) for s in ("s1", "s2"))
        check(n >= 1, f"I-3 sim: masada boşta iken Lucy yine seslenir (bastırma yok): {n}")


# ---------------------------------------------------------------- I-4
def i4_persona_will_behind_flag():
    from soul import persona

    with flag(True):
        on = persona.identity()
        check("### 8. İraden" in on and "[tavir:" in on and "[teklif:" in on, "I-4 açık: irade tarifi istemde")
        check(on.index("### 7.") < on.index("### 8.") < on.index("YETENEK VE DÜRÜSTLÜK"),
              "I-4 açık: bölüm eski yerinde (7 ile YETENEK arasında)")
        check("{irade}" not in on and "{user}" not in on, "I-4: yer tutucular doldu")
    with flag(False):
        off = persona.identity()
        check("İraden" not in off and "[tavir" not in off and "[teklif" not in off and "{irade}" not in off,
              "I-4 kapalı: irade tarifi ve etiket sözleşmesi istemde yok")
        check("\n\n\n" not in off, "I-4 kapalı: boş satır kalıntısı yok")
        # Yapaylık temizliği koşulsuz kalır (vizyon §3): kimliğin geri kalanı bayraktan bağımsız aynıdır.
    check(off == on.replace("\n\n" + persona.irade(), ""), "I-4: bayrak yalnız irade bölümünü ekler/çıkarır")


# ---------------------------------------------------------------- Minor 1
def m1_spontaneous_line_not_clipped():
    from core import llm_gateway
    from core.brain import Jarvis

    long_text = ("Bu sayfadaki fotoğraf bana geçen hafta konuştuğumuz deniz kenarındaki o küçük kasabayı hatırlattı. "
                 "Hani şu dar sokakları ve mavi kapıları olan yer, gerçekten gitmek isterdim bir gün seninle. "
                 "Belki bu yaz olur, ne dersin?")

    def run(content, finish):
        resp = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content),
                                                        finish_reason=finish)])
        me = SimpleNamespace(_voice_lock=threading.Lock(), _voice_context=lambda *a: ("s", "u"), _voice_recent=[])
        with patch.object(llm_gateway, "create", lambda *a, **k: resp):
            return Jarvis.inner_voice(me, "spontaneous")

    full = run(long_text, "stop")
    check(full == " ".join(long_text.split()) and len(full) > 180, f"M1: söz 180'de kesilmez: {len(full)}")
    cut = run(long_text + " Bir de şu yolun sonundaki", "length")
    check(cut.endswith("ne dersin?"), f"M1: sigortaya takılan söz son tam cümlede biter: …{cut[-30:]}")


# ---------------------------------------------------------------- Minor 2
def m2_boredom_from_persona():
    from core.mind import initiative as I, urges as U

    with flag(True):
        _fresh("m2")
        p = U.params()["sikilma"]
        check(set(p["soz_giderir"]) >= {"seslenme", "kiskanclik", "ic_ses", "oneri"}, "M2: söz giderme persona'da")
        check(I._spoke_relief("seslenme", 0.0) == p["soz_giderir"]["seslenme"], "M2: seslenme payı persona'dan")
        check(I._boredom_params() == (p["tau_sn"], tuple(p["esikler"])), "M2: sıkılma hızı / eşikleri persona'dan")
        full = U.params()
        with patch.object(U, "params", lambda: {**full, "sikilma": {**p, "tau_sn": 1e9}}):
            with I._LOCK:
                I._S.last_engagement = time.time() - 3600
            check(I.boredom() < 0.01, "M2: sıkılma persona'daki süreyle büyür (kodda sabit yok)")
    with flag(False):
        check(I._boredom_params() == (float(I.BOREDOM_TAU_SEC), I.BOREDOM_BANDS), "M2 kapalı: eski yol sabitleri")


# ---------------------------------------------------------------- Minor 4
def m4_read_path_pure():
    from core.mind import will as W

    with flag(True):
        _fresh("m4")
        t0 = 1_000_000.0
        d = W.desire("Eray'la birlikte bir oyun oynamak", 0.5, "ic_ses", now=t0)
        raw = W.STORE.read_text(encoding="utf-8")
        far = t0 + W._params()["istek_tau_sn"] * 10
        check(W.prompt_line(far) == "", "M4: sönmüş istek bilinç satırında yok")
        check(W._find(d["id"]).durum == "acik", "M4: okuma yolu durumu değiştirmez (decay tick'te)")
        check(W.STORE.read_text(encoding="utf-8") == raw, "M4: okuma yolu will.json yazmaz")
        check(W.describe()["istekler"] == [] or all(x["guc"] >= 0 for x in W.describe()["istekler"]), "M4: describe")
        W.open_items(far)
        check(W._find(d["id"]).durum == "sondu", "M4: tick yolu (open_items) sönmeyi uygular")


# ---------------------------------------------------------------- Minor 3
def m3_stale_stance_not_applied():
    from core.mind import will as W

    with flag(True):
        # Öneri beklerken Lucy alakasız bir söze [tavir:] yazdı (t+10); Eray 15. sn'de ret dedi (söz damgası).
        _fresh("m3a")
        t0 = time.time()
        d = W.desire("Eray'la birlikte pencereden dışarı bakmak", 0.9, "ic_ses", now=t0)
        W.propose(d["id"], now=t0 + 1)
        W.note_reply("Neyse, boşver. [tavir: gecistirme]", now=t0 + 10)
        durum = W.on_answer(d["id"], _cevap("ret"), now=t0 + 16, heard_at=t0 + 15)
        check(durum == "muzakere" and W._find(d["id"]).tavir == "", f"M3: bayat tavır gerçek redde uygulanmaz: {durum}")
        # Asıl cevabın tavrı (Eray'ın sözünden sonra yazılan) uygulanır.
        W.note_reply("Ama çok istiyorum! [tavir: diretme]", now=t0 + 17)
        check(W._find(d["id"]).tavir == "diretme", "M3: asıl cevabın tavrı uygulanır")
        # Yarış (sesli kip): Lucy'nin bu söze cevabı anlamadan önce bitti → etiket sözden sonra, uygulanır.
        _fresh("m3b")
        d = W.desire("Eray'la birlikte pencereden dışarı bakmak", 0.9, "ic_ses", now=t0)
        W.propose(d["id"], now=t0 + 1)
        W.note_reply("Hadi ama! [tavir: diretme]", now=t0 + 16)
        W.on_answer(d["id"], _cevap("ret"), now=t0 + 18, heard_at=t0 + 15)
        check(W._find(d["id"]).tavir == "diretme", "M3: aynı söze verilen cevabın etiketi yarışta da uygulanır")


def m3_turn_control_stamps():
    from core.mind import will as W
    from mind import turn_control as TC

    seen = {}
    with flag(True), patch.object(W, "handle_understanding",
                                  lambda anlam, text, now=None, heard_at=None: seen.update(h=heard_at) or []):
        TC._apply_will(SimpleNamespace(), "hayır", 123.0)
    check(seen.get("h") == 123.0, "M3: anlama kapısı sözün duyulduğu anı iradeye iletir")
    src = (ROOT / "mind" / "turn_control.py").read_text(encoding="utf-8")
    check("heard_at = time.time()" in src and "_apply_will(anlam, text, heard_at)" in src,
          "M3: söz damgası anlama başlarken alınır")


# ---------------------------------------------------------------- Minor 5, 8
def m5_m8_params():
    from core.mind import pending as P, urges as U, will as W

    check(U._YEDEK_OZEL_SES["ukde_tau_sn"] == 43200.0, "M5: yedek ukde ömrü persona ve will ile aynı")
    with flag(True):
        _fresh("m8")
        d = W.desire("Eray'la birlikte bir şarkı dinlemek", 0.8, "ic_ses")
        qid = W.propose(d["id"])["soru_id"]
        q = P.get(qid)
        ttl = q.expires_at - q.created_at
        check(abs(ttl - W._params()["oneri_bekleme_sn"]) < 1e-6 and ttl > P.DEFAULT_TTL_SEC,
              f"M8: öneri sorusu persona'daki süre kadar bekler: {ttl:.0f} sn")


# ---------------------------------------------------------------- Minor 6
def m6_single_thought_and_known_desires():
    from core import inner_monologue as IM
    from core.mind import will as W

    with flag(True):
        _fresh("m6")
        W.desire("Eray'la birlikte bir film izlemek", 0.7, "ic_ses")
        calls, extras = [], []
        gate = threading.Event()
        release = threading.Event()

        def voice(kind, extra="", tags=None, **_k):
            calls.append(kind)
            extras.append(extra)
            gate.set()
            release.wait(2)
            return "Sakin bir düşünce."

        with patch.dict(IM._state, {"brain": SimpleNamespace(inner_voice=voice)}), \
                patch.object(IM, "_busy", lambda: False), patch.object(IM, "_context", lambda: ""):
            th = threading.Thread(target=IM.think, args=("sayfa değişti",))
            th.start()
            gate.wait(2)
            second = IM.think("etkinlik değişti")
            release.set()
            th.join(3)
        check(second == "" and len(calls) == 1, f"M6: aynı anda iki düşünce isteği tek çağrı: {len(calls)}")
        check("«Eray'la birlikte bir film izlemek»" in extras[0] and "aynen" in extras[0],
              "M6: düşünce içindeki istekleri bilir (aynı istek aynı metinle; eşleme modelde)")


# ---------------------------------------------------------------- Takip dalgası N-1..N-4
def n1_refused_echo_does_not_revive():
    from core import inner_monologue as IM
    from core.mind import urges as U, will as W

    with flag(True):
        _W, rid, durum, g = _refused("n1a")
        rec = W._find(rid)
        at0, s0 = rec.at, rec.istek_siddeti
        lvl0 = U.level("oneri")
        W.desire("Eray'la birlikte bu akşam film izlemek", 0.9, "ic_ses", now=1_000_600.0)
        rec = W._find(rid)
        check(rec.at == at0 and rec.istek_siddeti == s0, "N-1: reddedilen isteğin yankısı şiddeti/saati sıfırlamaz")
        check(W.strength(rec, 1_000_600.0) < g, "N-1: yankıdan sonra da söner")
        check(U.level("oneri") <= lvl0 + 1e-9, "N-1: yankı öneriyi beslemez")
        _T, fake = _clock(1_000_600.0)
        with patch.object(W, "time", fake):
            ctx = IM._desire_context()
        check("Eray şunları reddetti" in ctx and "yeniden [istek:] olarak doğurma" in ctx
              and "İçinde zaten" not in ctx, f"N-1: düşünce reddedilen isteği 'reddetti' diye görür: {ctx}")
        # Reddedilmemiş istek yine tazelenir (eski davranış).
        _fresh("n1b")
        d = W.desire("Eray'la birlikte bir şarkı dinlemek", 0.4, "ic_ses", now=1_000_000.0)
        W.desire("Eray'la birlikte bir şarkı dinlemek", 0.8, "ic_ses", now=1_000_100.0)
        check(abs(W._find(d["id"]).istek_siddeti - 0.8) < 1e-9, "N-1: reddedilmemiş istek tazelenir")


def _sim_reject(seed, hours=3.0, echo=0.3):
    """sim_echo.py (yeniden incelemenin betiği) aynen: gerçek `initiative.tick` + `inner_monologue._tick_live` +
    VoiceGate + `M.speak`, sahte saat / beyin / hoparlör; Eray gezinir (sayfa değişimleri, okuma araları), ret 5. sn'de
    (kanıtlı). Düşüncelerin `echo` kadarı bağlamdaki herhangi bir istek metnini (reddedilen dahil — modelin talimata
    uymadığı en kötü durum) yeniden `[istek:]` olarak yazar. Dönüş: retten sonraki yeniden öneri sayısı."""
    import random
    import re as _re

    from core import bus, inner_monologue as M, presence as P, state_manager
    from core.mind import initiative as I, pending as PD, private_voice as PV, urges as U, will as W

    _fresh(f"rej-{seed}")
    U.set_seed_for_tests(seed)
    M._RNG.seed(f"think:{seed}")
    I._RNG.seed(f"init:{seed}")
    U._RNG.seed(f"urges:{seed}")
    rnd = random.Random(f"reject:{seed}")
    T, fake = _clock()
    t0 = T[0]
    n = [0]

    def inner_voice(kind, extra="", avoid="", tags=None, **_k):
        n[0] += 1
        if tags is not None:
            m = _re.search("«([^»]+)»", extra or "")
            if m and rnd.random() < echo:
                tags.append(f"[istek: 0.6 | {m.group(1)}]")
            return " ".join(rnd.sample(["sayfa", "renk", "haber", "yazi", "resim", "fikir", "merak", "garip"], 5))                 + f" {n[0]}"
        return " ".join(rnd.sample(["kedi", "bulut", "kahve", "deniz", "yildiz", "kitap", "muzik", "film"], 5))             + f" {n[0]}?"

    saved = dict(M._state)
    M._state.update(brain=SimpleNamespace(inner_voice=inner_voice), listener=None, meaningful=None, thoughts=0,
                    speaker=SimpleNamespace(speak=lambda text, **k: True, is_speaking=lambda: False))
    M._state["seen_pages"].clear()
    I.register(speak=M.speak, think=M.consider)
    props = []
    orig_log = I._decide_log
    idle, pause, title = [0.0], [0.0], ["Haber - Google Chrome"]
    patches = [patch.object(m, "time", fake) for m in (I, U, M, PV, W, PD, P)]
    patches += [patch.object(I, "_foreground", lambda: (title[0], False)),
                patch.object(I, "_idle_seconds", lambda: idle[0]), patch.object(I, "_audio_level", lambda: 0.0),
                patch.object(M, "_context", lambda: ""), patch.object(M, "_screen_stamp", lambda: None),
                patch.object(I, "_decide_log", lambda kind, text: (props.append(T[0]) if kind == "önerdi" else None)
                             or orig_log(kind, text)),
                patch.object(state_manager, "can", lambda *a, **k: True)]
    for p in patches:
        p.start()
    try:
        W.desire("Eray'la birlikte bu akşam film izlemek", 0.9, kaynak="ic_ses", now=T[0])
        rejected = False
        pages = 0
        next_page = t0 + rnd.uniform(30, 180)
        while T[0] < t0 + hours * 3600:
            T[0] += 1.0
            if pause[0] > 0:
                pause[0] -= 1
                idle[0] += 1.0
            else:
                idle[0] = rnd.uniform(0.0, 3.0)
                if rnd.random() < 1 / 40:
                    pause[0] = rnd.uniform(10, 90)
            if T[0] >= next_page:
                pages += 1
                title[0] = f"Sayfa {pages} - Google Chrome"
                bus.publish(bus.SCREEN_STATE, kind="page_changed", version=pages, page_version=pages, page="web",
                            page_title=title[0], durum="gorunmuyor")
                next_page = T[0] + rnd.uniform(30, 180)
            if int(T[0] - t0) % 5 == 0:
                I.tick()
                M._tick_live()
            if not rejected:
                for it in W.open_items():
                    if it["durum"] == "onerildi" and it["soru_id"]:
                        W.on_answer(it["id"], _cevap("ret"), now=T[0])
                        rejected = True
    finally:
        for p in patches:
            p.stop()
        I.register(speak=lambda *a, **k: False, think=lambda *a, **k: False)
        M._state.clear()
        M._state.update(saved)
    return max(0, len(props) - 1)   # ilk öneri reddedilen öneridir


def n1_sim_echo_reproposals():
    with flag(True):
        counts = [_sim_reject(s) for s in ("s1", "s2", "s3", "s4", "s5")]
        check(max(counts) <= 1, f"N-1 sim: %30 yankıyla 3 sa'te yeniden öneri ≤ 1: {counts}")


def n2_condition_is_not_refusal():
    """kosul.py: zayıf isteğe koşul → müzakere (ukde değil); ret → ukde."""
    from core.mind import will as W

    with flag(True):
        for tur, want in (("kosul", "muzakere"), ("ret", "ukde"), ("erteleme", "ertelendi")):
            _fresh(f"n2-{tur}")
            t = time.time()
            d = W.desire("birlikte film izlemek", 0.28, kaynak="ic_ses", now=t)
            W.propose(d["id"], "film izleyelim mi?", now=t + 1)
            got = W.on_answer(d["id"], _cevap(tur, alinti="olur ama yemekten sonra" if tur == "kosul" else "hayır"),
                              now=t + 5)
            check(got == want and (W._find(d["id"]).ukde == "") == (tur != "ret"), f"N-2: {tur} → {got} (bekl. {want})")
        # Koşullu müzakere zamanla pazarlık eşiğinde ukde'ye dönmez (ret değil); unutma eşiğinde kapanır.
        _fresh("n2-time")
        t = time.time()
        d = W.desire("birlikte film izlemek", 0.9, kaynak="ic_ses", now=t)
        W.propose(d["id"], now=t + 1)
        W.on_answer(d["id"], _cevap("kosul", alinti="olur ama yemekten sonra"), now=t + 5)
        p = W._params()
        mid = t + 5 + p["istek_tau_sn"] * math.log(0.9 / (p["muzakere_esigi"] * 0.5))
        W.open_items(mid)
        check(W._find(d["id"]).durum == "muzakere", "N-2: koşullu müzakere pazarlık eşiğinde kapanmaz")


def n3_no_settle_while_question_open():
    from core.mind import pending as P, will as W

    with flag(True):
        t0 = time.time()
        _W, rid, durum, g = _refused("n3", t0=t0)
        W.choose_stance(rid, "diretme", now=t0 + 6)
        qid = W._find(rid).soru_id
        p = W._params()
        late = t0 + 6 + p["istek_tau_sn"] * math.log(g / (p["muzakere_esigi"] * 0.8))
        W.open_items(late)
        rec = W._find(rid)
        check(rec.durum == "muzakere" and rec.soru_id == qid and P.get(qid).status == "acik",
              "N-3: üsteleme sorusu açıkken pazarlık kapanmaz")
        check(any(x["id"] == rid for x in W.view(late)), "N-3: okuma görünümü de açık tutar")
        P.resolve(qid, "zaman_asimi")
        W.open_items(late)
        check(W._find(rid).durum == "ukde", "N-3: soru kapanınca pazarlık kendiliğinden ukde'ye döner")


def n4_own_speech_does_not_keep_energy_high():
    from core import bus
    from soul import mood

    def run(eray_talks):
        T, fake = _clock()
        with patch.object(mood, "time", fake):
            mood.reset()
            mood.on_user_message("selam")
            for _ in range(12):
                T[0] += 6 * 60
                if eray_talks:
                    mood.on_user_message("hmm devam")
                bus.publish(bus.LUCY_SPOKE, text=LINE, source="inner_monologue")
            return mood.emotion_axes()["energy"]

    with flag(True):
        _fresh("n4a")
        alone = run(False)
        _fresh("n4b")
        together = run(True)
        check(alone < 0.55, f"N-4: Eray yokken Lucy'nin kendi sözü enerjiyi yüksek tutmaz: {alone:.2f}")
        check(together > alone + 0.1, f"N-4: Eray'la etkileşim enerjiyi toparlar: {together:.2f} > {alone:.2f}")


def main():
    for fn in (i1_fatigue_decays_in_silence, i1_flag_off_legacy, i2_refusal_lowers_desire,
               i2_negotiation_fades_naturally, i2_no_repropose_while_waiting, i3_receptivity_game_focus,
               i3_unheeded_callout, i3_sim_game_and_code, i4_persona_will_behind_flag,
               m1_spontaneous_line_not_clipped, m2_boredom_from_persona, m3_stale_stance_not_applied,
               m3_turn_control_stamps, m4_read_path_pure, m5_m8_params, m6_single_thought_and_known_desires,
               n1_refused_echo_does_not_revive, n1_sim_echo_reproposals, n2_condition_is_not_refusal,
               n3_no_settle_while_question_open, n4_own_speech_does_not_keep_energy_high):
        fn()
        print(f"  ok  {fn.__name__}")
    print(f"PASS {PASS}")


if __name__ == "__main__":
    main()
