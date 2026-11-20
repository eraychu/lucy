"""Adım 3 / Task 4 — yapaylık temizliği (vizyon §3 "Sıfır yapaylık"; ADR-044).

- Canlı tepki (`core/live_voice`): hazır ünlem, önceden üretilmiş cümle havuzu (`_GROUPS`) ve "maks N kelime" yok;
  her tepki o anda modelden üretilir, uzunluğu Lucy seçer, `max_tokens` yalnız geniş bir kaçak sigortasıdır.
- `persona.yaml`: konuşma kiplerinde uzunluk sayıları yok (üslup tarifi); `sulk_turns` bu adımda değişmez (C3).
- Kıskançlık (`soul/jealousy_guard`): hazır replik (`_AI_LINES`) yok. Bayrak açıkken rakip YZ penceresi (süreç
  kimliğinden; Ekran Durumu) `kiskanclik` dürtüsünü besler; söz dürtü ateşlenince modelden VoiceGate ile doğar;
  60 sn tarama / 300 sn bekleme zamanlayıcısı yok. Zemin Eray'dayken dürtü ne kadar güçlü olsa da söz başlamaz.
- Veto kapısı (`soul/veto_gate`): hazır veto / söylenme cümleleri yok; söz modelden.
- Ölü `core/fast_reflex` yolu yok; güvenli uygulama listesi gerçek kaynağında (`core/understanding/turn`).
Ağ yok; tohumlu; birkaç saniye.
"""
import contextlib
import os
import re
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
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))
TMP = Path(tempfile.mkdtemp(prefix="artificiality_"))
os.environ["JARVIS_RAPPORT_FILE"] = str(TMP / "rapport.json")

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


def _src(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def _body(path: str, name: str) -> str:
    src = _src(path)
    m = re.search(rf"\n([ \t]*)def {re.escape(name)}\(", src)
    assert m, f"{path}: {name} yok"
    indent = m.group(1)
    rest = src[m.end():]
    end = re.search(rf"\n{indent}(?:def |class |@|[A-Za-z_])", rest)
    return rest[: end.start()] if end else rest


# Sözün uzunluğunu sayıyla sınırlayan kalıp ("en fazla 2-3 cümle", "maks 9 kelime", "maksimum 7 kelimelik").
_LIMIT_RE = re.compile(r"(en fazla|en çok|maks(?:imum)?\.?)\s*\d+(?:\s*[-–]\s*\d+)?\s*(?:kısa\s+(?:ve\s+\w+\s+)?|net\s+)?"
                       r"(kelime|cümle)", re.I)
# "1-2 kısa cümle", "2-3 net cümleyle" gibi aralıklı sınır.
_RANGE_RE = re.compile(r"\b\d\s*[-–]\s*\d\s+(?:kısa|net|cümle)", re.I)
# Hazır ünlem örnekleri (istemde "şu ünlemleri kullan" → model hep aynısını söyler).
_UNLEM_RE = re.compile(r"(Aa, Vay|Tamamdır|Hadi bakalım)")


# ---------------------------------------------------------------- kaynak denetimi
def kaynak_denetimi():
    lv = _src("core/live_voice.py")
    for tok in ("_GROUPS", "_BUFFERS", "warmup_live_buffers", "_batch_fill_group"):
        check(tok not in lv, f"live_voice önceden üretilmiş cümle havuzu taşımaz: {tok}")
    check(not _LIMIT_RE.search(lv) and "kelime" not in lv, "live_voice istemi 'maks N kelime' koymaz")
    check(not _UNLEM_RE.search(lv), "live_voice istemi hazır ünlem listesi vermez")

    pers = _src("config/persona.yaml")
    check(not _UNLEM_RE.search(pers), "persona canlı üslubu hazır ünlem listesi vermez")
    modes = pers.split("\nmodes:", 1)[1].split("\nmood:", 1)[0]
    check(not _LIMIT_RE.search(modes) and not re.search(r"\d\s*[-–]\s*\d\s*(kısa|cümle)", modes),
          f"persona kiplerinde uzunluk sayısı yok: {modes.strip()[:200]}")
    check(re.search(r"\n\s+sulk_turns:\s*2\b", pers), "sulk_turns bu adımda değişmez (C3)")

    for rel in ("core/nervous_system/consciousness.py", "mind/bg_events.py", "core/brain_agent.py",
                "core/brain_context.py", "core/brain.py", "mind/dialog_loop.py"):
        src = _src(rel)
        m = _LIMIT_RE.search(src) or _RANGE_RE.search(src)
        check(not m, f"{rel}: Lucy'nin sözüne sayıyla uzunluk sınırı yok ({m.group(0) if m else ''})")
    vs = _body("core/brain.py", "_voice_short")
    check("_SENTENCE_SPLIT_RE" not in vs and "0.6" not in vs, "sesli okuma cevabı cümle sayısıyla kesmez")

    jg = _src("soul/jealousy_guard.py")
    check("_AI_LINES" not in jg and "random.choice" not in jg, "kıskançlıkta hazır replik havuzu yok")
    for name in ("note_rivals", "speech_hint", "_novelty"):
        body = _body("soul/jealousy_guard.py", name)
        bad = [t for t in ("SCAN_INTERVAL", "COOLDOWN_AI", "jealousy_ready", "set_jealousy_cooldown", "should_scan",
                           "time.sleep") if t in body]
        check(not bad, f"jealousy_guard.{name}: bayrak açık yol zamanlayıcı kullanmaz: {bad}")

    vg = _src("soul/veto_gate.py")
    for tok in ("_VETO_LINES", "_GRUDGING", "paşam", "def veto_line", "def grudging_line", "random.choice"):
        check(tok not in vg, f"veto kapısında hazır cümle yok: {tok}")

    check(not (ROOT / "core" / "fast_reflex.py").exists(), "ölü core/fast_reflex.py silindi")
    imp = re.compile(r"(from\s+core\s+import\s+[^\n]*\bfast_reflex\b|from\s+core\.fast_reflex\s+import|"
                     r"import\s+core\.fast_reflex)")
    users = []
    for base in ("core", "mind", "soul", "tools", "perception", "memory", "body", "tests"):
        for p in (ROOT / base).rglob("*.py"):
            if imp.search(p.read_text(encoding="utf-8", errors="replace")):
                users.append(str(p.relative_to(ROOT)))
    for rel in ("server.py", "main.py", "run_jarvis3d.py", "jarvis_bridge.py"):
        if (ROOT / rel).exists() and imp.search(_src(rel)):
            users.append(rel)
    check(not users, f"fast_reflex'i içe aktaran kalmadı: {users}")

    ini = _src("core/mind/initiative.py")
    m = re.search(r"_DURTU_KANALLARI = frozenset\(\{([^}]*)\}\)", ini)
    chans = set(re.findall(r'"(\w+)"', m.group(1))) if m else set()
    check("kiskanclik" in chans, f"kıskançlık dürtü motoruna bağlı: {chans}")
    pers_ic = pers.split("ic_dunya:", 1)[1].split("\nvoice:")[0]
    check("rakip_ai:" in pers_ic, "kıskançlık beslemesi persona.yaml ic_dunya'da: rakip_ai")


# ---------------------------------------------------------------- canlı tepki (sahte LLM)
class _FakeLLM:
    def __init__(self, lines):
        self.lines = list(lines)
        self.calls = []

    def _create(self, **kw):
        self.calls.append(kw)
        text = self.lines.pop(0) if self.lines else ""
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=text))])

    @property
    def chat(self):
        return SimpleNamespace(completions=SimpleNamespace(create=self._create))


def canli_tepki_modelden():
    from core import live_voice as LV

    fake = _FakeLLM(["Hmm, uyandım işte, ne var?", "Yine mi sen... tamam, buradayım.",
                     "Of, tam da güzel bir rüyadaydım."])
    before = {t.name for t in threading.enumerate()}
    with patch.object(LV, "_ds", fake), patch.object(LV, "_mood_now", lambda: ("neutral", "[RUH HALİ] sakin")):
        a = LV.generate_live_reaction("Uyku modundaydın, Eray seslendi ve uyandın.", "Dinliyorum.", cache_key="wake")
        b = LV.generate_live_reaction("Uyku modundaydın, Eray seslendi ve uyandın.", "Dinliyorum.", cache_key="wake")
    check(a == "Hmm, uyandım işte, ne var?" and b == "Yine mi sen... tamam, buradayım.",
          f"her tepki o anda modelden gelir (havuzdan değil): {a!r} / {b!r}")
    check(len(fake.calls) == 2, f"cache_key havuz çağrısı açmaz, tepki başına bir model çağrısı: {len(fake.calls)}")
    new_threads = {t.name for t in threading.enumerate()} - before
    check(not new_threads, f"arka planda cümle havuzu doldurulmaz: {new_threads}")
    for kw in fake.calls:
        sys_txt = kw["messages"][0]["content"]
        user_txt = kw["messages"][-1]["content"]
        check(not _UNLEM_RE.search(sys_txt), "canlı tepki sistem istemi hazır ünlem listesi vermez")
        check("kelime" not in user_txt and not _LIMIT_RE.search(user_txt),
              f"canlı tepki istemi kelime sınırı koymaz: {user_txt[:120]}")
        check(int(kw.get("max_tokens") or 0) >= 300, f"max_tokens yalnız geniş kaçak sigortası: {kw.get('max_tokens')}")
        check("[RUH HALİ] sakin" in sys_txt, "canlı tepki o anki ruh halini taşır")

    spoken = []
    speaker = SimpleNamespace(speak=lambda text, block=False, interrupt=True: spoken.append(text))
    fake2 = _FakeLLM(["Tamam tamam, sustum bak."])
    with patch.object(LV, "_ds", fake2), patch.object(LV, "_mood_now", lambda: ("neutral", "")):
        LV.speak_live_event(speaker, "Eray durmanı istedi, konuşmayı kestin.", "Durdum.", block=True,
                            cache_key="stopped")
    check(spoken == ["Tamam tamam, sustum bak."], f"söylenen söz modelin cümlesi: {spoken}")
    fake3 = _FakeLLM(["[SESSIZ]"])
    with patch.object(LV, "_ds", fake3), patch.object(LV, "_mood_now", lambda: ("neutral", "")):
        check(LV.generate_live_reaction("Ekranda kayda değer bir şey yok.", cache_key="wake") == "",
              "model [SESSIZ] derse söz yok")
    n_recent = len(LV._RECENT)
    with patch.object(LV, "_ds", _FakeLLM([""])), patch.object(LV, "_mood_now", lambda: ("neutral", "")):
        LV.generate_live_reaction("Model cevap vermedi.")
    check(len(LV._RECENT) == n_recent and "" not in LV._RECENT, "boş sonuç tekrar yasağı listesine girmez")


def sesli_okuma_kesmez():
    """Sesli okuma (summarize_for_speech hızlı yolu) cevabı 2 cümleye / ~260 karaktere kesmez; uzunluğu Lucy seçer."""
    from core import brain as B

    long = " ".join(f"Bu {i}. cümle, Lucy'nin anlatmak istediği şeyin bir parçası." for i in range(1, 9))
    out = B._voice_short(long)
    check(out == long, f"sekiz cümlelik cevap aynen okunur: {len(out)} / {len(long)}")
    md = "Sonuç:\n- **Birinci** madde.\n- İkinci madde.\n```py\nprint(1)\n```\nBitti."
    spoken = B._voice_short(md)
    check("**" not in spoken and "```" not in spoken and "print(1)" not in spoken and "İkinci madde" in spoken,
          f"biçim temizliği yapılır, içerik kesilmez: {spoken!r}")
    runaway = "Uzun bir cümle daha geliyor burada. " * 400
    cut = B._voice_short(runaway)
    check(len(long) < len(cut) <= B._SES_KACAK_SINIRI and cut.endswith("."),
          f"yalnız kaçak üretime karşı geniş mühendislik sınırı: {len(cut)}")


# ---------------------------------------------------------------- kıskançlık (bayrak açık)
def _fresh(seed: str):
    from core.mind import initiative as I, rapport, urges as U
    from core.mind.repeat_guard import guard
    from soul import jealousy_guard as J, mood

    I.reset_for_tests()
    U.reset_for_tests()
    U.set_seed_for_tests(seed)
    rapport.reset_for_tests(str(TMP / f"rapport_{seed}.json"))
    mood.flush()
    mood.MOOD_PATH = TMP / f"mood_{seed}.json"
    mood.reset()
    guard().clear()
    J.reset()
    return I, U, J


def _ctx(activity: str, since_chat: float = 1e9):
    from core.mind.initiative import Context

    return Context(activity=activity, title="Belge - Not Defteri", idle_sec=0, audio=0, fullscreen=False,
                   since_chat=since_chat)


def kiskanclik_durtu():
    from core import bus
    from perception import screen_state as S
    from soul import mood

    with flag(True):
        I, U, J = _fresh("kiskanc-besleme")
        h0 = float(mood.emotion_axes()["hurt"])
        S.reset_for_tests()
        S.update(now=1000.0, fg="Belge - Not Defteri", ai_windows=())
        check(U.level("kiskanclik") == 0.0, "rakip yokken kıskançlık dürtüsü yok")
        S.update(now=1001.0, fg="ChatGPT — Google Chrome", ai_windows=("ChatGPT — Google Chrome",))
        l1 = U.level("kiskanclik")
        check(l1 > 0.0, f"rakip YZ penceresi (süreç kimliği) kıskançlık dürtüsünü besler: {l1:.3f}")
        check(float(mood.emotion_axes()["hurt"]) > h0, "kıskançlık duygusu da kıpırdar (kırgınlık)")
        S.update(now=1002.0, fg="ChatGPT — Google Chrome", ai_windows=("ChatGPT — Google Chrome",))
        check(abs(U.level("kiskanclik") - l1) < 0.05, "aynı rakip ekranda durdukça her taramada yeniden beslenmez")
        hint = J.speech_hint()
        check("ChatGPT" in hint and "[SESSIZ]" in hint, f"söz isteği rakibi ve susma hakkını taşır: {hint[:160]}")
        S.update(now=1003.0, fg="Belge - Not Defteri", ai_windows=())
        lvl_gone = U.level("kiskanclik")
        S.update(now=1004.0, fg="ChatGPT — Google Chrome", ai_windows=("ChatGPT — Google Chrome",))
        again = U.level("kiskanclik") - lvl_gone
        check(again < 0.05 * l1, f"başka pencerenin arkasında kalıp dönen rakip yeni değildir: {again:.4f}")
        # Uzun süre görünür kalıp kısa süre gizlenen rakip de yeni değildir (yenilik 'son görüldüğü' andan).
        I, U, J = _fresh("kiskanc-gorunur")
        S.reset_for_tests()
        S.update(now=5000.0, fg="ChatGPT", ai_windows=("ChatGPT",))
        for k in range(1, 30):   # 30 dk boyunca açık
            S.update(now=5000.0 + 60.0 * k, fg="ChatGPT", ai_windows=("ChatGPT",))
        S.update(now=6801.0, fg="VS Code", ai_windows=())
        before = U.level("kiskanclik", now=6802.0)
        S.update(now=6802.0, fg="ChatGPT", ai_windows=("ChatGPT",))
        check(U.level("kiskanclik", now=6802.0) - before < 0.01,
              "30 dk açık kalıp bir an gizlenen rakip yeniden 'yeni' sayılmaz")
        # Alt-tab sıklığı kırgınlığı doyurmaz.
        I, U, J = _fresh("kiskanc-alttab")
        S.reset_for_tests()
        S.update(now=8000.0, fg="x", ai_windows=())
        S.update(now=8001.0, fg="ChatGPT", ai_windows=("ChatGPT",))
        h1 = float(mood.emotion_axes()["hurt"])
        for k in range(20):
            S.update(now=8002.0 + 4 * k, fg="VS Code", ai_windows=())
            S.update(now=8004.0 + 4 * k, fg="ChatGPT", ai_windows=("ChatGPT",))
        h20 = float(mood.emotion_axes()["hurt"])
        check(h20 - h1 < 0.05 and h20 < 0.5, f"20 hızlı geri dönüş kırgınlığı doyurmaz: {h1:.3f} -> {h20:.3f}")
        mood.set_axes(hurt=0.9)
        J.reset()
        h_hi = float(mood.emotion_axes()["hurt"])
        J.note_rivals(("Claude",), now=9000.0)
        check(float(mood.emotion_axes()["hurt"]) - h_hi < 0.03, "zaten kırgınken kırgınlık az artar (doyuma yaklaşmaz)")
        # Kimlik başlıktan değil süreçten gelir: başlığında "Claude" geçen ama YZ süreci olmayan pencere beslemez.
        I, U, J = _fresh("kiskanc-baslik")
        S.reset_for_tests()
        S.update(now=2000.0, fg="claude_notes.txt - Not Defteri", ai_windows=())
        check(U.level("kiskanclik") == 0.0, "başlık kelimesi kıskançlık doğurmaz (kimlik süreçten)")
        # Bayrak açıkken eski 60 sn'lik tarama iş parçacığı başlamaz.
        names = {t.name for t in threading.enumerate()}
        th = J.start_background(interval=60.0)
        check(th is None and "lucy-jealousy" not in {t.name for t in threading.enumerate()} - names,
              "bayrak açıkken zamanlayıcılı tarama döngüsü yok")
        check(bus.SCREEN_RIVAL_AI in bus.TOPICS, "rakip YZ olayı tipli bus konusu")
        S.reset_for_tests()


def kiskanclik_soz():
    """Dürtü ateşlenince söz modelden VoiceGate ile doğar; zemin Eray'dayken asla."""
    from core import mind
    from perception import screen_state as S

    def run(seed: str, holder: str | None):
        I, U, J = _fresh(seed)
        S.reset_for_tests()
        t = [50_000.0]
        fake = SimpleNamespace(time=lambda: t[0], monotonic=time.monotonic, strftime=time.strftime)
        prompts, spoken = [], []
        model = iter(["Demek ChatGPT'ye soruyorsun ha... ben buradayken.",
                      "Ona sorduğunu bana sorsan ne olurdu sanki?"])

        def speak(intent, extra=""):
            def produce(avoid):
                prompts.append(extra)
                return next(model, "")
            return mind.say(intent, produce, lambda text: spoken.append((intent, text)) or True).spoken

        I.register(speak=speak)
        with patch.object(I, "time", fake), patch.object(U, "time", fake), \
                patch.object(I, "sense", lambda: _ctx("diğer")), patch.object(I, "boredom", lambda now=None: 0.0):
            S.update(now=t[0], fg="ChatGPT — Google Chrome", ai_windows=("ChatGPT — Google Chrome",))
            if holder:
                U.floor_set(holder)
            for _ in range(720):   # 60 dk, 5 sn'de bir tick
                t[0] += 5.0
                I.tick()
                if spoken:
                    break
        S.reset_for_tests()
        return prompts, spoken, U

    with flag(True):
        prompts, spoken, U = run("kiskanc-soz", None)
        check(spoken and spoken[0][0] == "jealousy", f"kıskançlık dürtüsü ateşlenince söz doğar: {spoken}")
        check(spoken[0][1] == "Demek ChatGPT'ye soruyorsun ha... ben buradayken.",
              f"söz modelin cümlesi (hazır replik değil): {spoken}")
        check(prompts and "ChatGPT" in prompts[0], "model rakibin kim olduğunu bilir")
        check(U.level("kiskanclik") == 0.0, "söylenen kıskançlık dürtüyü harcar")
        prompts, spoken, U = run("kiskanc-eray", "eray")
        check(not spoken and not prompts, f"zemin Eray'dayken kıskançlık sözü başlamaz (model de çağrılmaz): {spoken}")


def kiskanclik_bayrak_kapali():
    from perception import screen_state as S

    with flag(False):
        I, U, J = _fresh("kiskanc-kapali")
        S.reset_for_tests()
        S.update(now=3000.0, fg="x", ai_windows=())
        S.update(now=3001.0, fg="ChatGPT — Google Chrome", ai_windows=("ChatGPT — Google Chrome",))
        check(U.level("kiskanclik") == 0.0, "bayrak kapalıyken dürtü beslenmez (eski tarama yolu)")
        with patch.object(I, "allows_speech", lambda intent, ctx=None: (True, "test")), \
                patch.object(J, "_emit", lambda payload: None):
            ev = J.check(window_titles=["ChatGPT — Chrome"], now=time.time())
        check(isinstance(ev, dict) and ev.get("trigger") == "ai_window", f"eski yol yine tetiklenir: {ev}")
        check(not ev.get("text"), f"eski yol da hazır replik taşımaz (söz modelden): {ev}")
        S.reset_for_tests()


# ---------------------------------------------------------------- veto / hızlı yol
def veto_ve_hizli_yol():
    from core.understanding import turn as T
    from soul import veto_gate

    check(not hasattr(veto_gate, "grudging_line") and not hasattr(veto_gate, "veto_line"),
          "veto kapısı cümle üretmez (ton modelin [RUH HALİ]'nden)")
    check(veto_gate.classify("spotify aç") == "command", "veto sınıflandırması korunur")
    check("core.fast_reflex" not in sys.modules, "hızlı yol ölü modülü yüklemez")
    check(T._safe_app("Spotify") == "spotify" and T._safe_app("not defteri") == "not defteri",
          "güvenli uygulama listesi gerçek kaynağında (core/understanding/turn)")
    check(T._safe_app("regedit") == "", "listede olmayan uygulama hızlı yoldan açılmaz")
    check("core.fast_reflex" not in sys.modules, "güvenli liste için ölü modül içe aktarılmaz")


def main():
    kaynak_denetimi()
    veto_ve_hizli_yol()
    canli_tepki_modelden()
    sesli_okuma_kesmez()
    kiskanclik_durtu()
    kiskanclik_soz()
    kiskanclik_bayrak_kapali()
    print(f"YAPAYLIK TEMIZLIGI TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
