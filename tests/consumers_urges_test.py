"""Adım 3 / Task 3 (ADR-044) — kendiliğinden söz tüketicileri dürtü motoruna taşınır.

- İzleme yorumu (`watch_react`): sahne ve Ekran Durumu olayı yorum dürtüsünü besler; söz dürtü ateşlenince doğar,
  kota / en az ara / sıralı tavır (STYLES) yoktur; model söz ya da [SESSIZ] der ([SESSIZ] dürtüyü kısmen harcar).
- Anlatım (`narration`): "sürekli anlat" zamanlayıcı işi kurmaz; rapport `anlatim` `artir` ricası + anlatım dürtüsü
  (ekran değiştikçe beslenir); `narration.stop` anlatımı hemen ve GERÇEKTEN durdurur, dürtü artık beslenmez.
- İç ses (`inner_monologue`): "düşün" ile "söyle" ayrı; düşünce özel iç sese (`private_voice`) yazılır, söz yalnız
  `ic_ses` dürtüsü ateşlenince. Özel iç ses doğal söner ve bilinç bloğunu şişirmez.
- Görev sesi (`task_engine.voice`): kilometre taşı olaydır; `speak_gap_sec` bayrak açıkken kullanılmaz.
- Bayrak kapalıyken eski yol aynen.
Ağ yok; tohumlu; birkaç saniye.
"""
import contextlib
import os
import re
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))
TMP = Path(tempfile.mkdtemp(prefix="consumers_urges_"))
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


def _ctx(activity: str, since_chat: float = 1e9):
    from core.mind.initiative import Context

    return Context(activity=activity, title="x", idle_sec=0, audio=0, fullscreen=False, since_chat=since_chat)


def _fresh(seed: str):
    from core.mind import initiative as I, private_voice as PV, rapport, urges as U
    from core.mind.repeat_guard import guard
    from soul import mood

    I.reset_for_tests()
    U.reset_for_tests()
    U.set_seed_for_tests(seed)
    PV.reset_for_tests()
    rapport.reset_for_tests(str(TMP / f"rapport_{seed}.json"))
    mood.flush()
    mood.MOOD_PATH = TMP / f"mood_{seed}.json"
    mood.reset()
    guard().clear()
    return I, U


def _clock(start: float):
    t = [start]
    fake = SimpleNamespace(time=lambda: t[0], monotonic=time.monotonic, strftime=time.strftime)
    return t, fake


def _watch_reset(handler):
    from core import watch_react as W

    W._state.update(handler=handler, last_desc="", last=0.0, skipped="")
    W._state["seen_descs"].clear()
    W._state["lines"].clear()
    W._state["times"].clear()


def _body(path: str, name: str) -> str:
    src = (ROOT / path).read_text(encoding="utf-8")
    m = re.search(rf"\n(\s*)def {re.escape(name)}\(", src)
    assert m, f"{path}: {name} yok"
    indent = m.group(1)
    rest = src[m.end():]
    end = re.search(rf"\n{indent}(?:def |class |@|[A-Za-z_])", rest)
    return rest[: end.start()] if end else rest


# ---------------------------------------------------------------- izleme yorumu
def iki_guclu_an():
    """Art arda iki güçlü ekran olayı → iki yorum mümkün (sabit en az ara yok)."""
    from core import watch_react as W

    with flag(True):
        both, contexts = 0, []
        for i in range(20):
            I, U = _fresh(f"iki-an-{i}")
            t, fake = _clock(100_000.0 + i * 1000)
            spoken = []
            lines = iter((f"Aa, tam uçurumun kenarından atladı, seed {i} inanılmaz!",
                          f"Yok artık, ipe son anda tutunup çıktı, bunu hiç beklemiyordum {i}!"))

            def gen(ctx, fallback="", **_k):
                contexts.append(ctx)
                return next(lines, "")

            _watch_reset(lambda text: spoken.append(text) or True)
            with patch.object(I, "time", fake), patch.object(U, "time", fake), \
                    patch.object(I, "sense", lambda: _ctx("izliyor")), patch.object(W, "_busy", lambda: False), \
                    patch("core.live_voice.generate_live_reaction", gen):
                # Güçlü an = Omni'nin ilginç anı (dürtüyü note_interest besler), ardından sahne (attention → olay).
                I.note_interest(1.0, ("ses", "fark"))
                W.maybe_react("Karakter uçurumun kenarından boşluğa atlıyor, herkes çığlık atıyor", diff=0.9,
                              spike=True, interest=1.0)
                t[0] += 12.0
                I.note_interest(1.0, ("ses", "fark"))
                W.maybe_react("Kahraman son anda ipe tutunup yukarı tırmanıyor ve kurtuluyor", diff=0.9,
                              spike=True, interest=1.0)
            if len(spoken) == 2:
                both += 1
        check(both >= 1, f"iki güçlü an 12 sn arayla iki yoruma dönüşebilir (20 tohumda {both})")
        check(both < 20, f"söz olasılıklıdır, her seferinde değil (20 tohumda {both})")
        from core.watch_react import STYLES

        check(contexts and not any(s in c for c in contexts for s in STYLES),
              "bayrak açıkken sıralı tavır (STYLES) isteme girmez; tavrı modelin anlık hali seçer")
        check(not any("20 kelime" in c for c in contexts), "bayrak açıkken 'en fazla N kelime' yok")


def siradan_akis():
    """İzleme döngüsü saniyede bir sahne getirebilir: sıradan akış dürtüyü az biriktirir (dakikalarca sessizlik olur)."""
    import random
    from core import watch_react as W

    vocab = ("adam", "kadın", "araba", "masa", "pencere", "kedi", "yol", "ağaç", "kapı", "telefon", "deniz", "ekran",
             "kitap", "bardak", "sokak", "gökyüzü", "merdiven", "lamba", "çanta", "köprü", "bulut", "tren", "duvar")
    with flag(True):
        I, U = _fresh("siradan")
        rnd = random.Random("siradan-akis")
        t, fake = _clock(400_000.0)
        spoken_at = []
        _watch_reset(lambda text: spoken_at.append(t[0]) or True)
        k = [0]

        def gen(ctx, fallback="", **_k):
            k[0] += 1
            return f"Hmm, bu kısım fena değil, {k[0]} numaralı an {rnd.choice(vocab)} gibi duruyor."

        levels = []
        with patch.object(I, "time", fake), patch.object(U, "time", fake), \
                patch.object(I, "sense", lambda: _ctx("izliyor")), patch.object(W, "_busy", lambda: False), \
                patch("core.live_voice.generate_live_reaction", gen):
            for _ in range(600):   # 20 dk, 2 sn'de bir sahne
                t[0] += 2.0
                scene = " ".join(rnd.sample(vocab, 5))
                W.maybe_react(f"Ekranda {scene} görünüyor", diff=rnd.uniform(0.03, 0.15))
                levels.append(U.level("yorum"))
        gaps = [b - a for a, b in zip([400_000.0] + spoken_at, spoken_at + [t[0]])]
        check(max(gaps) >= 180.0, f"sıradan akışta dakikalarca sessiz pencere var (en uzun {max(gaps):.0f} sn)")
        check(sum(levels) / len(levels) < 0.5, f"sıradan akış dürtüyü az biriktirir (ort. {sum(levels) / len(levels):.3f})")


def yorum_sessiz_kismi():
    """Yorum [SESSIZ] → dürtü kısmen harcanır (silent), tamamı değil."""
    from core import watch_react as W

    with flag(True):
        I, U = _fresh("sessiz")
        t, fake = _clock(200_000.0)
        spoken = []
        _watch_reset(lambda text: spoken.append(text) or True)
        with patch.object(I, "time", fake), patch.object(U, "time", fake), \
                patch.object(I, "sense", lambda: _ctx("izliyor")), patch.object(W, "_busy", lambda: False), \
                patch("core.live_voice.generate_live_reaction", lambda ctx, fallback="", **k: "[SESSIZ]"):
            U.feed("yorum", 50.0, "test: çok güçlü an")
            before = U.level("yorum")
            # interest verildi: dürtüyü Omni'nin ilginç anı (initiative.note_interest) zaten besledi → ikinci besleme yok
            W.maybe_react("Ekranda bir menü açılıp kapanıyor ve imleç bekliyor", diff=0.5, interest=0.9)
            after = U.level("yorum")
        k = U.params()["kanallar"]["yorum"]["kismi_tuketim"]
        check(not spoken, "[SESSIZ] söylenmez")
        check(abs(after - before * (1.0 - k)) < 1e-6 and after > 0.0,
              f"[SESSIZ] dürtüyü kısmen harcar: {before:.2f} -> {after:.2f} (beklenen {before * (1 - k):.2f})")


def ekran_olayi_yorumu_besler():
    from core import bus, watch_react as W  # noqa: F401  (abonelik için yükle)

    with flag(True):
        I, U = _fresh("ekran-olayi")
        bus.publish(bus.SCREEN_STATE, kind="page_changed", version=3, page_version=2, page="youtube",
                    page_title="Kedi videosu", durum="oynuyor")
        check(U.level("yorum") > 0.0, "Ekran Durumu olayı (sayfa değişti) yorum dürtüsünü besler")
    with flag(False):
        I, U = _fresh("ekran-olayi-kapali")
        bus.publish(bus.SCREEN_STATE, kind="page_changed", version=4, page_version=3, page="youtube",
                    page_title="Başka video", durum="oynuyor")
        check(U.level("yorum") == 0.0, "bayrak kapalıyken Ekran Durumu dürtü beslemez")


# ---------------------------------------------------------------- anlatım
class _Sched:
    def __init__(self):
        self.jobs = []

    def list_jobs(self, limit=15):
        return list(self.jobs)

    def add_job(self, title, delay_seconds=0, kind="reminder", payload="", interval_sec=0, run_at=None, **_k):
        self.jobs.append({"id": len(self.jobs) + 1, "title": title, "interval_sec": interval_sec})
        return len(self.jobs)

    def cancel_matching(self, text):
        n = sum(1 for j in self.jobs if text.casefold() in j["title"].casefold())
        self.jobs = [j for j in self.jobs if text.casefold() not in j["title"].casefold()]
        return n


class _Tasks:
    def __init__(self):
        self.items, self.cancelled = [], []

    def list_tasks(self):
        return list(self.items)

    def cancel(self, tid):
        self.cancelled.append(tid)
        return True


def anlatim():
    from core import bus, narration as N, watch_react as W
    from core.mind import rapport
    from core.understanding.schema import DurumDegisikligi as DD
    from soul import self_control

    with flag(True):
        I, U = _fresh("anlatim")
        j = SimpleNamespace(scheduler=_Sched(), tasks=_Tasks())
        N.bind(j)
        cur = {"tur": "izliyor", "medya": ""}
        spoken, made = [], []
        n_line = iter(f"Şimdi kız kapıyı açıp içeri giriyor, {k}. sahne başladı." for k in range(100))

        def gen(ctx, fallback="", **_k):
            made.append(ctx)
            return next(n_line)

        _watch_reset(lambda text: spoken.append(text) or True)
        try:
            t, fake = _clock(300_000.0)
            with patch.object(rapport, "situation", lambda: dict(cur)), patch.object(I, "time", fake), \
                    patch.object(U, "time", fake), \
                    patch.object(I, "sense", lambda: _ctx("izliyor")), patch.object(W, "_busy", lambda: False), \
                    patch("tools.video.start_listening", lambda **k: "dinleme açık"), \
                    patch("tools.video.get_watch_context", lambda: "EKRANDAKİ SAHNE: kız kapının önünde"), \
                    patch("tools.video.record_comment", lambda text: None), \
                    patch("core.live_voice.generate_live_reaction", gen):
                msg = N.start(narrate=True, note="")
                check(N.active() and not j.scheduler.jobs, f"sürekli anlat → anlatım açık, zamanlayıcı işi YOK: {msg}")
                check("sn'de bir" not in msg and "AÇIK" in N.prompt_line() and "sn'de bir" not in N.prompt_line(),
                      "anlatım sabit aralık vaat etmez")
                check(rapport.tilt("anlatim", current=cur) > 0.0, "sürekli anlat → rapport `anlatim` `artir` ricası")
                l0 = U.level("anlatim")
                check(l0 > 0.0, "Eray'ın ricası anlatım dürtüsünü besler")
                bus.publish(bus.SCREEN_STATE, kind="page_changed", version=7, page_version=5, page="youtube",
                            page_title="Film", durum="oynuyor")
                l1 = U.level("anlatim")
                check(l1 > l0, f"Ekran Durumu sürümü değişince anlatım dürtüsü beslenir: {l0:.3f} -> {l1:.3f}")
                check(N.tick() and spoken and "kapıyı" in spoken[-1], f"dürtü ateşlenince anlatır: {spoken}")
                check(U.level("anlatim") < l1, "anlatım sözü dürtüyü harcar")
                # Durdurma GERÇEKTEN durdurur.
                r = N.stop("Eray: anlatmayı bırak")
                check(not N.active() and r.get("mode"), f"narration.stop anlatımı hemen kapatır: {r}")
                check(U.level("anlatim") == 0.0, "durdurma bekleyen anlatım dürtüsünü söndürür")
                check(rapport.tilt("anlatim", current=cur) <= 0.0, "durdurma 'sürekli anlat' ricasını bitirir")
                n_spoken = len(spoken)
                bus.publish(bus.SCREEN_STATE, kind="page_changed", version=8, page_version=6, page="youtube",
                            page_title="Film 2", durum="oynuyor")
                N.on_scene(scene="Adam arabaya binip hızla uzaklaşıyor", diff=0.8)
                check(U.level("anlatim") == 0.0, "durdurulduktan sonra ekran değişimi anlatım dürtüsünü BESLEMEZ")
                check(not N.tick() and len(spoken) == n_spoken, "durdurulduktan sonra anlatım sözü yok")
                check(not N.active() and N.prompt_line() == "", "bilinçte anlatım kapalı görünür")

                # Üretim sürerken durdurulursa söz söylenmez (canlı test 3b: geç gelen yorum).
                N.start(narrate=True)

                def gen_stop(ctx, fallback="", **_k):
                    made.append("durdurma sırasında üretim")
                    N.stop("Eray: sus")
                    return "Şimdi adam merdivenden aşağı koşuyor, çok hızlı."

                with patch("core.live_voice.generate_live_reaction", gen_stop):
                    n_spoken = len(spoken)
                    t[0] += 5.0   # initiative tick periyodu (mühendislik)
                    N.tick()
                check(made[-1] == "durdurma sırasında üretim", "anlatım üretimi başlamıştı")
                check(len(spoken) == n_spoken and not N.active(), "durdurmadan önce başlamış anlatım söylenmez")

                # Anlama → öz-denetim: "anlatmayı bırak" / "sus" anlatımı durdurur (canlı test 3b).
                N.start(narrate=True)
                self_control.apply_change(DD("anlatim_kapat"), "Tamam anlatmayı bırak.")
                check(not N.active() and U.level("anlatim") == 0.0, "anlatim_kapat → anlatım durur")
                N.start(narrate=True)
                self_control.apply_change(DD("sessizlik", kapsam="hepsi", siddet=0.9), "sus artık")
                check(not N.active(), "sessizlik ('sus') anlatımı da durdurur")
                # Yorum kipi (birlikte izleme): zamanlayıcı yok, yorum ricası; durdurulabilir.
                rapport.reset_for_tests(str(TMP / "rapport_yorum_kipi.json"))
                msg = N.start(narrate=False)
                check(N.active() and not j.scheduler.jobs and rapport.tilt("yorum", current=cur) > 0.0,
                      f"birlikte izleme yorumu: zamanlayıcı yok, yorum ricası: {msg}")
                N.stop("araç")
                check(not N.active() and rapport.tilt("yorum", current=cur) <= 0.0, "yorum kipi de durur")
                # Rica biterse (Eray izlemeyi bıraktı) anlatım kipi de biter: oturum/etkinlik ömürlü.
                rapport.reset_for_tests(str(TMP / "rapport_bitis.json"))
                N.start(narrate=True)
                cur.update(tur="odaklı_iş")
                check(not N.active(), "Eray başka işe geçince anlatım kipi biter (rica bitti)")
                cur.update(tur="izliyor")
        finally:
            N.stop("test sonu")
            N.bind(None)


def anlatim_ek():
    """Fix 1: yorum kipi durunca hazır yorum isteği söner; durdur+yeniden başlat arasında üretilen söz söylenmez
    (kuşak sayacı); Lucy kendisi açtıysa ricası yazılmaz."""
    from core import narration as N, watch_react as W
    from core.mind import rapport

    with flag(True):
        I, U = _fresh("anlatim-ek")
        N.bind(SimpleNamespace(scheduler=_Sched(), tasks=_Tasks()))
        cur = {"tur": "izliyor", "medya": ""}
        spoken, origins = [], []
        _watch_reset(lambda text: spoken.append(text) or True)
        t, fake = _clock(600_000.0)
        try:
            with patch.object(rapport, "situation", lambda: dict(cur)), patch.object(I, "time", fake), \
                    patch.object(U, "time", fake), \
                    patch.object(I, "sense", lambda: _ctx("izliyor")), patch.object(W, "_busy", lambda: False), \
                    patch("tools.video.start_listening", lambda **k: origins.append(k.get("origin")) or "ok"), \
                    patch("tools.video.get_watch_context", lambda: "EKRANDAKİ SAHNE: kız koşuyor"), \
                    patch("tools.video.record_comment", lambda text: None), \
                    patch("core.live_voice.generate_live_reaction",
                          lambda ctx, fallback="", **k: "Bak bak, kız merdivenden koşarak iniyor!"):
                N.start(narrate=False)
                U.feed("yorum", 50.0, "test: güçlü an")
                check(I.allows_speech("watch", _ctx("izliyor"))[0] and "yorum" in I._S.ready, "hazırlık: yorum hazır")
                N.stop("Eray: yorum yapma")
                check("yorum" not in I._S.ready and U.level("yorum") == 0.0, "yorum kipi durunca hazır yorum söner")
                t[0] += 5.0
                out = W.maybe_react("Kız merdivenden koşarak iniyor ve kapıyı çarpıyor", diff=0.5, interest=0.9)
                check(out is None and not spoken, "durdurulduktan sonra hazır yorum isteği söze dönmez")
                check("Kız merdivenden" not in " ".join(W._state["seen_descs"]),
                      "yorumlanmayan sahne 'görüldü' sayılmaz (sonra yeniden tartılabilir)")

                # Kuşak: üretim sürerken durdur + yeniden başlat → eski üretim söylenmez.
                N.start(narrate=True)

                def gen_restart(ctx, fallback="", **_k):
                    N.stop("Eray: dur")
                    N.start(narrate=True)
                    return "Şimdi adam pencereden dışarı bakıyor, çok düşünceli."

                with patch("core.live_voice.generate_live_reaction", gen_restart):
                    t[0] += 5.0
                    n = len(spoken)
                    N.tick()
                check(len(spoken) == n and N.active(), "durdur+başlat arasında üretilen anlatım söylenmez (kuşak)")
                N.stop("test")

                # Lucy kendisi açtıysa: Eray'ın ricası yazılmaz, dinleme "self"; etkinlik değişince biter.
                rapport.reset_for_tests(str(TMP / "rapport_self.json"))
                origins.clear()
                N.start(narrate=True, origin="self")
                check(origins == ["self"] and rapport.tilt("anlatim", current=cur) == 0.0 and N.active(),
                      f"Lucy'nin kendi anlatımı: rica yok, dinleme self ({origins})")
                cur.update(tur="odaklı_iş")
                check(not N.active(), "kendi açtığı anlatım etkinlik değişince biter")
                cur.update(tur="izliyor")
                origins.clear()
                N.start(narrate=True, origin="user")
                check(origins == ["user"] and rapport.tilt("anlatim", current=cur) > 0.0, "Eray isteyince rica + user")
        finally:
            N.stop("test sonu")
            N.bind(None)
        src = (ROOT / "core" / "brain_exec.py").read_text(encoding="utf-8")
        check('origin="user" if _lane.in_user_turn() else "self"' in src, "araç kaynağı turdan geçirilir")


def attention_iptal_yollari():
    """Fix 2: dikkat ön kontrolü yorum isteğini ateşler; bakılamazsa hazır istek bırakılır, VLM 'sıradan' derse kısmen
    harcanır."""
    from perception import attention as A, screen_state
    from perception.frame_ring import RING

    frames = [SimpleNamespace(ts=1.0, diff=0.3, jpeg=b""), SimpleNamespace(ts=2.0, diff=0.4, jpeg=b"")]
    res = SimpleNamespace(score=0.9, reasons=("fark",), parts={})

    def run(name, before_feed=50.0, **patches):
        I, U = _fresh(f"attention-{name}")
        U.feed("yorum", before_feed, "test: ilginç an")
        with patch.object(I, "sense", lambda: _ctx("izliyor")), \
                patch.object(A, "_hour_count", patches.get("hour", lambda now: 0)), \
                patch.object(RING, "since", patches.get("since", lambda ts: list(frames))), \
                patch.object(A, "pick_keyframes", lambda fr: list(fr)), patch.object(A, "build_collage", lambda fr: b"x"), \
                patch("tools.vision.analyze_frame_fast", patches.get("vlm", lambda *a, **k: '{"ne": "x", "ilginc": 0}')), \
                patch.object(screen_state, "stale", patches.get("stale", lambda since: False)), \
                patch.object(A, "_transcribe_recent", lambda s: ""):
            before = U.level("yorum")
            A._consider(time.time(), res, "Video - YouTube")
            return I, U, before, U.level("yorum")

    with flag(True):
        k = None
        for name, kw in (("saat", {"hour": lambda now: 10 ** 6}), ("kare", {"since": lambda ts: []}),
                         ("bayat", {"vlm": lambda *a, **k: '{"ne": "patlama", "ilginc": 3}', "stale": lambda s: True})):
            I, U, before, after = run(name, **kw)
            check("yorum" not in I._S.ready, f"{name}: bakılamadı → hazır yorum isteği bırakıldı")
            check(abs(after - before) < 0.01 * before, f"{name}: dürtü harcanmadı ({before:.2f} -> {after:.2f})")
        I, U, before, after = run("sirada")
        k = U.params()["kanallar"]["yorum"]["kismi_tuketim"]
        check("yorum" not in I._S.ready and abs(after - before * (1 - k)) < 0.01 * before,
              f"VLM sıradan dedi: baktı ve sustu → kısmen harcandı ({before:.2f} -> {after:.2f})")


def anlatim_bayrak_kapali():
    """Bayrak kapalı: brain_exec eski zamanlayıcı yolunu kullanır (kaynak), narration.start yeni yolu kurmaz."""
    src = (ROOT / "core" / "brain_exec.py").read_text(encoding="utf-8")
    seg =src.split('if name == "start_video_commentary":', 1)[1].split('if name == "stop_video_commentary":', 1)[0]
    check("narration.live()" in seg and seg.index("narration.live()") < seg.index("self.scheduler.add_job("),
          "bayrak açık: anlatım zamanlayıcı işi kurulmadan narration.start'a gider")
    check("0.35 if narrate" in seg, "bayrak kapalı eski yol aynen")


# ---------------------------------------------------------------- iç ses
def ic_ses_ozel():
    from core import inner_monologue as M
    from core.mind import initiative, private_voice as PV

    with flag(True):
        I, U = _fresh("ic-ses")
        said = []
        sp = SimpleNamespace(speak=lambda text, **k: said.append(text) or True, is_speaking=lambda: False)
        thought = "Bu derleme hiç bitmeyecek galiba, Eray sabırla bekliyor."
        br = SimpleNamespace(inner_voice=lambda *a, **k: thought)
        old = dict(M._state)
        now = time.monotonic()
        M._state.update(brain=br, speaker=sp, listener=None, screen_dirty=True, last_screen=now - 60.0,
                        last_user=now, last_spoke=now, meaningful=None)
        try:
            with patch.object(initiative, "tick", lambda: ""), patch("core.activity.tick", lambda: None), \
                    patch.object(M, "_busy", lambda: False), patch.object(M, "_context", lambda: ""), \
                    patch("perception.screen_state.stale", lambda since: False), \
                    patch.object(M, "_wants_to_think", lambda novelty: True):
                check(M.tick() == "" and not M._state["meaningful"],
                      "yalnız piksel/başlık kıpırtısı (screen_dirty) bayrak açıkken düşünce doğurmaz")
                M.note_screen_state("page_changed", page_title="Derleme çıktısı — terminal", now=now - 60.0)
                out = M.tick()
                check(not said, f"anlamlı ekran değişimi bayrak açıkken SÖZ değil DÜŞÜNCE doğurur: {said}")
                items = PV.recent(5)
                check(items and items[-1]["metin"] == thought and not items[-1]["soylendi"],
                      f"düşünce özel iç sese söylenmeden yazılır: {items}")
                check(U.level("ic_ses") > 0.0, "düşünce iç ses dürtüsünü besler")
                check(out == "think" and not M._state["meaningful"], "anlamlı değişim işlendi")
                check(any("Söylemediğin düşüncelerin" in ln and thought[:20] in ln for ln in PV.prompt_lines()),
                      "söylenmeyen düşünce bilinçte görünür")
                U.feed("ic_ses", 500.0, "test: içinden taşıyor")
                with patch.object(I, "sense", lambda: _ctx("boşta")):
                    ok = M.speak("inner_monologue")
                check(ok and said == [thought], f"ic_ses ateşlenince düşünce söze döner: {said}")
                check(PV.recent(5)[-1]["soylendi"], "söylenen düşünce işaretlenir")
                check(not any(thought[:20] in ln for ln in PV.prompt_lines() if "Söylemediğin" in ln),
                      "söylenen düşünce artık 'söylemediğin' değildir")
        finally:
            M._state.clear()
            M._state.update(old)


def dusunme_karari():
    """Düşünme kararı iç durumdan: yenilik × iç dürtü × Eray'ın sessizliği; yazarken / konuşurken bastırılır."""
    from core import inner_monologue as M

    with flag(True):
        I, U = _fresh("dusunme")
        M._RNG.seed("dusunme")

        def rate(idle, novelty, drive=0.8, holder="bos"):
            U.floor_set(holder)
            with patch.object(M, "_input_idle", lambda: idle), patch.object(M, "_drive", lambda: drive):
                n = sum(1 for _ in range(2000) if M._wants_to_think(novelty))
            U.floor_set("bos")
            return n / 2000

        tekrar = U.params()["ozel_ses"]["tekrar_yenilik"]
        quiet, typing = rate(300.0, 1.0), rate(0.5, 1.0)
        check(quiet > 0.5, f"Eray sessizken yeni bir şey düşündürür: {quiet:.2f}")
        check(typing < quiet / 5, f"Eray yazarken düşünce bastırılır: {typing:.3f} << {quiet:.2f}")
        check(rate(300.0, tekrar) < quiet, "az önce görülen sayfaya dönmek daha az düşündürür")
        check(rate(300.0, 1.0, drive=0.05) < quiet / 3, "iç dürtü (sıkılma/oyunbazlık) yoksa az düşünür")
        check(rate(300.0, 1.0, holder="eray") == 0.0, "Eray konuşurken düşünce yok")
        old = dict(M._state)
        try:
            M._state["meaningful"] = None
            M._state["seen_pages"].clear()
            M.note_screen_state("title_changed", page_title="main.py ● — VS Code", now=10.0)
            check(M._state["meaningful"] is None, "başlık kıpırtısı anlamlı değişim değildir")
            M.note_screen_state("page_changed", page_title="Yeni belge", now=10.0)
            check(M._state["meaningful"][1] == 1.0, "yeni sayfa tam yenilik")
            M.note_screen_state("page_changed", page_title="Yeni belge", now=20.0)
            check(M._state["meaningful"][1] == tekrar, "aynı sayfaya dönüş daha az yeni")
        finally:
            M._state.clear()
            M._state.update(old)
        src = _body("core/inner_monologue.py", "_thought_strength")
        check("0.5" not in src and "guc_taban" in src, "düşünce gücü katsayıları persona'da (ic_dunya.ozel_ses)")


def odakli_is_20dk():
    """Tohumlu 20 dk odaklı iş: başlık 10-15 sn'de bir değişir, ara sıra gerçek sayfa değişimi; Eray çoğunlukla yazıyor.
    Düşünce (LLM) çağrısı ekran değişiminden çok az, söylenen düşünce nadir. Kota yok."""
    import random
    from core import bus, inner_monologue as M

    with flag(True):
        I, U = _fresh("odakli-is")
        M._RNG.seed("odakli-is")
        rnd = random.Random("odakli-is-akis")
        t0 = 500_000.0
        t, fake = _clock(t0)
        fake_m = SimpleNamespace(time=lambda: t[0], monotonic=lambda: t[0], strftime=time.strftime)
        said = []
        br = SimpleNamespace(inner_voice=lambda *a, **k: f"Eray bu dosyada epey uğraşıyor, {rnd.random():.4f}")
        sp = SimpleNamespace(speak=lambda text, **k: said.append(text) or True, is_speaking=lambda: False)
        old = dict(M._state)
        M._state.update(brain=br, speaker=sp, listener=None, meaningful=None, thoughts=0)
        M._state["seen_pages"].clear()
        idle, pause = [0.0], [False]
        titles = pages = 0
        try:
            with patch.object(I, "time", fake), patch.object(U, "time", fake), patch.object(M, "time", fake_m), \
                    patch.object(I, "sense", lambda: _ctx("odaklı_iş")), patch.object(I, "boredom", lambda now=None: 0.4), \
                    patch.object(M, "_busy", lambda: False), patch.object(M, "_context", lambda: ""), \
                    patch.object(M, "_input_idle", lambda: idle[0]), patch.object(M, "_screen_stamp", lambda: None):
                next_title, next_page = t0 + rnd.uniform(10, 15), t0 + rnd.uniform(180, 300)
                while t[0] < t0 + 1200:
                    t[0] += 1.0
                    if pause[0]:
                        idle[0] += 1.0
                        pause[0] = rnd.random() > 1 / 20
                    else:
                        idle[0] = rnd.uniform(0.0, 2.0)
                        pause[0] = rnd.random() < 1 / 90
                    if t[0] >= next_title:
                        titles += 1
                        bus.publish(bus.SCREEN_STATE, kind="title_changed", version=titles, page_version=pages,
                                    page="diger", page_title=f"main.py ● satır {titles} — VS Code", durum="gorunmuyor")
                        next_title += rnd.uniform(10, 15)
                    if t[0] >= next_page:
                        pages += 1
                        bus.publish(bus.SCREEN_STATE, kind="page_changed", version=titles + pages, page_version=pages,
                                    page="diger", page_title=f"Belge {pages % 3}", durum="gorunmuyor")
                        next_page += rnd.uniform(180, 300)
                    if int(t[0]) % 5 == 0:   # inner_monologue / initiative tick periyodu (mühendislik)
                        M._tick_live()
                        if I.allows_speech("inner_monologue", _ctx("odaklı_iş"))[0]:
                            M.speak("inner_monologue")
            thoughts = int(M._state.get("thoughts") or 0)
        finally:
            M._state.clear()
            M._state.update(old)
        changes = titles + pages
        check(changes >= 80 and pages >= 3, f"senaryo: {titles} başlık + {pages} sayfa değişimi")
        check(thoughts * 10 <= changes, f"düşünce çağrısı ekran değişiminden çok az: {thoughts} / {changes}")
        check(thoughts < pages, f"Eray yazarken her sayfa değişimi bile düşünce doğurmaz: {thoughts} / {pages}")
        check(len(said) <= max(1, thoughts) and len(said) <= 2,
              f"odaklı işte söylenen düşünce nadir: {len(said)} (düşünce {thoughts})")


def ic_ses_izleme_blogu_yok():
    """Bayrak açık: izleme yorumundan sonraki 30 sn iç ses bloğu ve MIN_GAP / saatlik sınır yok."""
    from core import inner_monologue as M, state_manager, watch_react as W

    with flag(True):
        _fresh("izleme-blogu")
        old = dict(M._state)
        M._state.update(speaker=None, listener=None)
        try:
            with patch.object(state_manager, "can", lambda a, now=None: True), \
                    patch.object(W, "status", lambda: {"last_at": time.monotonic()}), \
                    patch.object(W, "is_chat_active", lambda: False):
                check(not M._busy(), "bayrak açık: yeni bir izleme yorumu iç sesi bloklamaz")
            with flag(False), patch.object(state_manager, "can", lambda a, now=None: True), \
                    patch.object(W, "status", lambda: {"last_at": time.monotonic()}), \
                    patch.object(W, "is_chat_active", lambda: False):
                check(M._busy(), "bayrak kapalı: eski 30 sn izleme sonrası bloğu aynen")
        finally:
            M._state.clear()
            M._state.update(old)


# ---------------------------------------------------------------- özel iç ses + bilinç
def ozel_ses_sonme_ve_sinir():
    from core.mind import private_voice as PV
    from core.nervous_system import consciousness as C

    with flag(True):
        _fresh("ozel-ses")
        t0 = 1_000_000.0
        for k in range(40):
            PV.note_thought(f"düşünce {k}: " + "çok uzun bir iç ses cümlesi " * 6, "dusunce", 0.8, now=t0 + k)
        PV.note_thought("O filmi birlikte izlemek istiyordum, Eray istemedi.", "ukde", 0.9, now=t0)
        lines = PV.prompt_lines(now=t0 + 60)
        check(any(ln.startswith("- Söylemediğin düşüncelerin") for ln in lines), f"düşünce satırı: {lines}")
        check(any(ln.startswith("- Ukdelerin") and "filmi" in ln for ln in lines), f"ukde satırı: {lines}")
        size = len("\n".join(lines))
        check(size <= PV.BOLUM_SINIRI, f"özel iç ses bölümü sınırlı: {size} <= {PV.BOLUM_SINIRI}")
        check("düşünce 39" in "\n".join(lines), "en yeni düşünce önce yer bulur")
        later = PV.prompt_lines(now=t0 + 6 * 3600)
        check(not any("Söylemediğin" in ln for ln in later) and any("Ukdelerin" in ln for ln in later),
              f"düşünceler saatler içinde söner, ukde daha uzun yaşar: {later}")
        check(PV.prompt_lines(now=t0 + 30 * 86400) == [], "eski kayıtlar doğal söner (sayaç yok)")
        # Bilinç bloğu: özel iç ses girer ama bloğu şişirmez; son cümleler (tekrar yasağı) düşmez.
        PV.reset_for_tests()
        now = time.time()
        for k in range(40):
            PV.note_thought(f"bilinç düşüncesi {k}: " + "upuzun bir düşünce " * 8, "dusunce", 0.8, now=now)
        PV.note_thought("Eray o oyunu açmama izin vermedi, hâlâ içimde.", "ukde", 0.9, now=now)
        block = C.snapshot().prompt_block()
        check(len(block) <= C.BLOCK_MAX, f"bilinç bloğu sınırda: {len(block)}")
        check("Söylemediğin düşüncelerin" in block and "Ukdelerin" in block, "özel iç ses bilinç bloğunda")
        check("Son cümlelerin" in block, "özel iç ses tekrar yasağı satırını bloktan atmaz")
        PV.reset_for_tests()
    with flag(False):
        _fresh("ozel-ses-kapali")
        from core.mind import private_voice as PV2

        PV2.note_thought("bayrak kapalı düşünce", "dusunce", 0.8)
        check("Söylemediğin" not in C.snapshot().prompt_block(), "bayrak kapalı: bilinç bloğu eskisi gibi")
        PV2.reset_for_tests()


# ---------------------------------------------------------------- görev sesi
def gorev_sesi():
    from core import config
    from core.task_engine.voice import VoicePolicy

    m = SimpleNamespace(id="M1", task_id="T1")
    t = [0.0]
    with flag(True):
        real_get = config.get

        def guarded(key, *a, **k):
            assert key != "task_engine.speak_gap_sec", "bayrak açıkken speak_gap_sec okunmaz"
            return real_get(key, *a, **k)

        with patch.object(config, "get", guarded):
            v = VoicePolicy(clock=lambda: t[0])
            check(v.milestone(m, "plan", "a") is not None, "plan söylenir")
            check(v.milestone(m, "progress", "b") is not None, "bayrak açık: kilometre taşı olaydır (ara yok)")
            check(v.milestone(m, "problem", "c") is not None, "yöntem değişimi de hemen söylenir")
            check(v.milestone(m, "visible", "d") is not None and v.milestone(m, "visible", "e") is None,
                  "görünür ilk sonuç bir kez (olay)")
    with flag(False):
        v = VoicePolicy(gap_sec=60, clock=lambda: t[0])
        check(v.milestone(m, "plan", "a") is not None and v.milestone(m, "progress", "b") is None,
              "bayrak kapalı: eski 60 sn arası aynen")


# ---------------------------------------------------------------- kaynak denetimi
def kaynak_denetimi():
    forbidden = ("react_min_gap_sec", "react_max_per", "STYLES[", "MAX_PER_HOUR", "MIN_GAP_SEC", "speak_gap_sec")
    live = {
        "core/watch_react.py": ("_react_live", "_live_context", "_on_screen_state"),
        "core/inner_monologue.py": ("think", "_speak_live", "_tick_live", "_should_think", "_thought_strength",
                                    "consider", "_wants_to_think", "_quiet", "note_screen_state"),
        "core/narration.py": ("start", "tick", "_attempt", "on_scene", "_on_screen_state", "live"),
        "core/task_engine/voice.py": ("__init__", "milestone"),
    }
    for path, names in live.items():
        for name in names:
            body = _body(path, name)
            bad = [tok for tok in forbidden if tok in body]
            check(not bad, f"{path}:{name} bayrak açık yolu sabit kota/ara kullanmaz: {bad}")
    im = (ROOT / "core" / "inner_monologue.py").read_text(encoding="utf-8")
    check("watch_recent" not in _body("core/inner_monologue.py", "_should_think"), "iç seste izleme sonrası blok yok")
    check("live = _canlilik()" in _body("core/inner_monologue.py", "_busy") and "def _canlilik" in im,
          "iç ses meşguliyet denetimi bayrağa göre ayrılır")
    ini = (ROOT / "core" / "mind" / "initiative.py").read_text(encoding="utf-8")
    m = re.search(r"_DURTU_KANALLARI = frozenset\(\{([^}]*)\}\)", ini)
    chans = set(re.findall(r'"(\w+)"', m.group(1))) if m else set()
    check({"seslenme", "yorum", "ic_ses", "anlatim"} <= chans, f"yorum / iç ses / anlatım motora bağlı: {chans}")
    pers = (ROOT / "config" / "persona.yaml").read_text(encoding="utf-8").split("ic_dunya:", 1)[1].split("\nvoice:")[0]
    for key in ("sahne", "ekran_olayi", "anlatim", "anlatim_istegi", "dusunce", "ozel_ses"):
        check(f"{key}:" in pers, f"iç dünya besleme/sönme değeri persona.yaml ic_dunya'da: {key}")


# ---------------------------------------------------------------- bayrak kapalı
def bayrak_kapali_izleme():
    from core import watch_react as W

    with flag(False):
        I, U = _fresh("kapali-izleme")
        spoken = []
        _watch_reset(lambda text: spoken.append(text) or True)
        W._state["last"] = time.monotonic()
        with patch.object(W, "_busy", lambda: False), patch.object(W, "is_chat_active", lambda: False), \
                patch("core.live_voice.generate_live_reaction", lambda ctx, fallback="", **k: "Bu sahne çok tatlı!"):
            out = W.maybe_react("Kedi kutunun içine atlıyor ve kayboluyor", diff=0.9, spike=True)
        check(out is None and W._state["skipped"] == "min_gap" and not spoken,
              "bayrak kapalı: eski en az ara (react_min_gap_sec) aynen")
        check(U.level("yorum") == 0.0, "bayrak kapalı: sahne dürtü beslemez")


def main():
    iki_guclu_an()
    siradan_akis()
    yorum_sessiz_kismi()
    ekran_olayi_yorumu_besler()
    anlatim()
    anlatim_ek()
    attention_iptal_yollari()
    anlatim_bayrak_kapali()
    ic_ses_ozel()
    dusunme_karari()
    odakli_is_20dk()
    ic_ses_izleme_blogu_yok()
    ozel_ses_sonme_ve_sinir()
    gorev_sesi()
    kaynak_denetimi()
    bayrak_kapali_izleme()
    print(f"TUKETICILER + DURTU TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
