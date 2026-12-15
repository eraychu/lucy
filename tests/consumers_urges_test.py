"""Adım 3 / Task 3 (ADR-044) — kendiliğinden söz tüketicileri dürtü motoruna taşınır.

- İzleme yorumu (`watch_react`): sahne ve Ekran Durumu olayı yorum dürtüsünü besler; söz dürtü ateşlenince doğar,
  kota / en az ara / sıralı tavır (STYLES) yoktur; model söz ya da [SESSIZ] der ([SESSIZ] dürtüyü kısmen harcar).
- Anlatım (`narration`): "sürekli anlat" zamanlayıcı işi kurmaz; rapport `anlatim` `artir` ricası + anlatım dürtüsü
  (ekran değiştikçe beslenir); `narration.stop` anlatımı hemen ve GERÇEKTEN durdurur, dürtü artık beslenmez.
- İç ses (`inner_monologue`): "düşün" ile "söyle" ayrı; düşünce özel iç sese (`private_voice`) yazılır, söz yalnız
  `ic_ses` dürtüsü ateşlenince. Özel iç ses doğal söner ve bilinç bloğunu şişirmez.
- Görev sesi (`task_engine.voice`): kilometre taşı olaydır; `speak_gap_sec` kullanılmaz.
Ağ yok; tohumlu; birkaç saniye.
"""
import os
os.environ.setdefault("JARVIS_YASAM_V1", "1")   # her own-life loop is off by default since 2026-12-15; this test exercises it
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


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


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

    W._state.update(handler=handler, last_desc="", last_at=0.0, skipped="")


def _body(path: str, name: str) -> str:
    src = (ROOT / path).read_text(encoding="utf-8")
    m = re.search(rf"\n(\s*)def {re.escape(name)}\(", src)
    assert m, f"{path}: {name} yok"
    indent = m.group(1)
    rest = src[m.end():]
    end = re.search(rf"\n{indent}(?:def |class |@|[A-Za-z_])", rest)
    return rest[: end.start()] if end else rest


# ---------------------------------------------------------------- izleme yorumu


def siradan_akis():
    """The watch loop may bring a scene every second: an ordinary flow feeds the `yorum` urge only a little (whether she
    says anything is her life loop's; this is the urge she perceives)."""
    import random
    from core import watch_react as W

    vocab = ("adam", "kadın", "araba", "masa", "pencere", "kedi", "yol", "ağaç", "kapı", "telefon", "deniz", "ekran",
             "kitap", "bardak", "sokak", "gökyüzü", "merdiven", "lamba", "çanta", "köprü", "bulut", "tren", "duvar")
    I, U = _fresh("siradan")
    rnd = random.Random("siradan-akis")
    t, fake = _clock(400_000.0)
    _watch_reset(lambda text: True)
    levels = []
    with patch.object(I, "time", fake), patch.object(U, "time", fake), patch.object(I, "sense", lambda: _ctx("izliyor")):
        for _ in range(600):   # 20 min, a scene every 2 s
            t[0] += 2.0
            scene = " ".join(rnd.sample(vocab, 5))
            W.note_scene(f"Ekranda {scene} görünüyor", diff=rnd.uniform(0.03, 0.15), now=t[0])
            levels.append(U.level("yorum"))
    check(sum(levels) / len(levels) < 0.5, f"sıradan akış dürtüyü az biriktirir (ort. {sum(levels) / len(levels):.3f})")
    check(W.last_scene(now=t[0]) is not None, "the latest scene is what her eyes see (for her snapshot)")
    check(W.last_scene(now=t[0] + W.SAHNE_TAZE_SN + 1) is None, "a stale scene is not 'now'")


def ekran_olayi_yorumu_besler():
    from core import bus, watch_react as W  # noqa: F401  (abonelik için yükle)

    I, U = _fresh("ekran-olayi")
    bus.publish(bus.SCREEN_STATE, kind="page_changed", version=3, page_version=2, page="youtube",
                page_title="Kedi videosu", durum="oynuyor")
    check(U.level("yorum") > 0.0, "Ekran Durumu olayı (sayfa değişti) yorum dürtüsünü besler")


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
    from core import bus, narration as N
    from core.mind import rapport
    from core.understanding.schema import DurumDegisikligi as DD
    from soul import self_control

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
                patch.object(I, "sense", lambda: _ctx("izliyor")), \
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
    from core import narration as N
    from core.mind import rapport

    I, U = _fresh("anlatim-ek")
    N.bind(SimpleNamespace(scheduler=_Sched(), tasks=_Tasks()))
    cur = {"tur": "izliyor", "medya": ""}
    spoken, origins = [], []
    _watch_reset(lambda text: spoken.append(text) or True)
    t, fake = _clock(600_000.0)
    try:
        with patch.object(rapport, "situation", lambda: dict(cur)), patch.object(I, "time", fake), \
                patch.object(U, "time", fake), \
                patch.object(I, "sense", lambda: _ctx("izliyor")), \
                patch("tools.video.start_listening", lambda **k: origins.append(k.get("origin")) or "ok"), \
                patch("tools.video.get_watch_context", lambda: "EKRANDAKİ SAHNE: kız koşuyor"), \
                patch("tools.video.record_comment", lambda text: None), \
                patch("core.live_voice.generate_live_reaction",
                      lambda ctx, fallback="", **k: "Bak bak, kız merdivenden koşarak iniyor!"):
            N.start(narrate=False)
            U.feed("yorum", 50.0, "test: güçlü an")
            N.stop("Eray: yorum yapma")
            check(U.level("yorum") == 0.0, "yorum kipi durunca bekleyen yorum isteği söner")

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
    """C4: bakış söz değildir. Bakılamazsa (kare yok / bayat / sigorta) yorum dürtüsü harcanmaz ve söz isteği
    yaratılmaz; baktı ve sıradan buldu → yorum dürtüsüne dokunulmaz, merak (kısmen değil) tamamen harcanır."""
    from perception import attention as A, screen_state
    from perception.frame_ring import RING

    frames = [SimpleNamespace(ts=1.0, diff=0.3, jpeg=b""), SimpleNamespace(ts=2.0, diff=0.4, jpeg=b"")]
    res = SimpleNamespace(score=0.9, reasons=("fark",), parts={})

    def run(name, before_feed=50.0, **patches):
        I, U = _fresh(f"attention-{name}")
        U.feed("yorum", before_feed, "test: ilginç an")
        U.feed("merak", 5.0, "test: merak")
        with patch.object(I, "sense", lambda: _ctx("izliyor")),                 patch.object(RING, "since", patches.get("since", lambda ts: list(frames))),                 patch.object(A, "pick_keyframes", lambda fr: list(fr)), patch.object(A, "build_collage", lambda fr: b"x"),                 patch("tools.vision.analyze_frame_fast", patches.get("vlm", lambda *a, **k: '{"ne": "x", "ilginc": 0}')),                 patch.object(screen_state, "stale", patches.get("stale", lambda since: False)),                 patch.object(A, "_transcribe_recent", lambda s: ""):
            before, m_before = U.level("yorum"), U.level("merak")
            A._state["last_scene"] = ""
            A._consider(time.time(), res, "Video - YouTube")
            return I, U, before, U.level("yorum"), m_before, U.level("merak")

    for name, kw in (("kare", {"since": lambda ts: []}),
                     ("bayat", {"vlm": lambda *a, **k: '{"ne": "patlama", "ilginc": 3}', "stale": lambda s: True})):
        I, U, before, after, m_before, m_after = run(name, **kw)
        check("yorum" not in I._S.ready, f"{name}: bakış söz isteği yaratmaz")
        check(abs(after - before) < 0.01 * before, f"{name}: yorum dürtüsü harcanmadı ({before:.2f} -> {after:.2f})")
    I, U, before, after, m_before, m_after = run("sirada")
    check("yorum" not in I._S.ready and abs(after - before) < 0.01 * before,
          f"sıradan sonuç: yorum dürtüsüne dokunulmaz ({before:.2f} -> {after:.2f})")
    check(m_after < m_before, f"baktı → merak harcandı ({m_before:.2f} -> {m_after:.2f})")


# ---------------------------------------------------------------- iç ses
def ic_ses_ozel():
    """One mind (2026-11-29 cost pass): no second model writes her thoughts. The reason of a quiet look of her life
    loop is her unspoken thought: kept in the private voice, seen by the chat brain, never spoken by itself."""
    from core.mind import private_voice as PV, self_loop as SL

    _fresh("ic-ses")
    PV.reset_for_tests()
    said = []
    thought = "Bu derleme hiç bitmeyecek galiba, Eray sabırla bekliyor."
    SL.reset_for_tests()
    SL.install_for_tests(llm=lambda msgs: (f'{{"karar":"hic","neden":"{thought}"}}', None, "test"),
                         log_path=Path(tempfile.mkdtemp()) / "j.jsonl", kaynaklar={},
                         yurutucu=lambda k, an: said.append(k) or {"durum": "yapildi", "neden": ""})
    try:
        SL.isle(SL.an_al(("sohbet_bitti",), frozenset(), ()), okuyucular={
            "ekran": lambda: (), "is": lambda: (), "haber": lambda: (), "duygu": lambda: "calm",
            "defter": lambda: "", "beden": lambda: "ayakta|"})
        items = PV.recent(5)
        check(items and items[-1]["metin"] == thought and not items[-1]["soylendi"],
              f"a quiet look's reason is written to the private voice unspoken: {items}")
        check(any("Söylemediğin düşüncelerin" in ln and thought[:20] in ln for ln in PV.prompt_lines()),
              "the unspoken thought is in the chat brain's consciousness")
        check(not said, "a thought is never spoken by itself (saying is her loop's decision)")
        check(not hasattr(__import__("core.inner_monologue", fromlist=["x"]), "think"),
              "no second thought generator in the voice loop")
    finally:
        SL.reset_for_tests()
        PV.reset_for_tests()


def ic_ses_izleme_blogu_yok():
    """Bayrak açık: izleme yorumundan sonraki 30 sn iç ses bloğu ve MIN_GAP / saatlik sınır yok."""
    from core import inner_monologue as M, state_manager, watch_react as W

    _fresh("izleme-blogu")
    old = dict(M._state)
    M._state.update(speaker=None, listener=None)
    try:
        with patch.object(state_manager, "can", lambda a, now=None: True), \
                patch.object(W, "status", lambda: {"last_at": time.monotonic()}), \
                patch.object(W, "is_chat_active", lambda: False):
            check(not M._busy(), "bayrak açık: yeni bir izleme yorumu iç sesi bloklamaz")
    finally:
        M._state.clear()
        M._state.update(old)


# ---------------------------------------------------------------- özel iç ses + bilinç
def ozel_ses_sonme_ve_sinir():
    from core.mind import private_voice as PV
    from core.nervous_system import consciousness as C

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


# ---------------------------------------------------------------- görev sesi
def gorev_sesi():
    from core.task_engine.voice import VoicePolicy

    m = SimpleNamespace(id="M1", task_id="T1")
    v = VoicePolicy()
    check(v.milestone(m, "plan", "a") is not None, "plan söylenir")
    check(v.milestone(m, "progress", "b") is not None, "bayrak açık: kilometre taşı olaydır (ara yok)")
    check(v.milestone(m, "problem", "c") is not None, "yöntem değişimi de hemen söylenir")
    check(v.milestone(m, "visible", "d") is not None and v.milestone(m, "visible", "e") is None,
          "görünür ilk sonuç bir kez (olay)")


# ---------------------------------------------------------------- kaynak denetimi
def kaynak_denetimi():
    forbidden = ("react_min_gap_sec", "react_max_per", "STYLES[", "MAX_PER_HOUR", "MIN_GAP_SEC", "speak_gap_sec")
    live = {
        "core/watch_react.py": ("note_scene", "_on_screen_state"),
        "core/inner_monologue.py": ("say_own", "tick", "_busy"),
        "core/narration.py": ("start", "tick", "_attempt", "on_scene", "_on_screen_state"),
        "core/task_engine/voice.py": ("__init__", "milestone"),
    }
    for path, names in live.items():
        for name in names:
            body = _body(path, name)
            bad = [tok for tok in forbidden if tok in body]
            check(not bad, f"{path}:{name} bayrak açık yolu sabit kota/ara kullanmaz: {bad}")
    im = (ROOT / "core" / "inner_monologue.py").read_text(encoding="utf-8")
    check("_canlilik" not in im and "canlilik" not in _body("core/inner_monologue.py", "_busy"),
          "iç ses meşguliyet denetimi bayrağa bağlı değil")
    ini = (ROOT / "core" / "mind" / "initiative.py").read_text(encoding="utf-8")
    m = re.search(r"_SOZ_UYANDIRAN = \(([^)]*)\)", ini)
    chans = set(re.findall(r'"(\w+)"', m.group(1))) if m else set()
    check({"seslenme", "yorum", "ic_ses"} <= chans, f"speech urges wake her life loop: {chans}")
    pers = (ROOT / "config" / "persona.yaml").read_text(encoding="utf-8").split("ic_dunya:", 1)[1].split("\nvoice:")[0]
    for key in ("sahne", "ekran_olayi", "anlatim", "anlatim_istegi", "dusunce", "ozel_ses"):
        check(f"{key}:" in pers, f"iç dünya besleme/sönme değeri persona.yaml ic_dunya'da: {key}")


def main():
    siradan_akis()
    ekran_olayi_yorumu_besler()
    anlatim()
    anlatim_ek()
    attention_iptal_yollari()
    ic_ses_ozel()
    ic_ses_izleme_blogu_yok()
    ozel_ses_sonme_ve_sinir()
    gorev_sesi()
    kaynak_denetimi()
    print(f"TUKETICILER + DURTU TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
