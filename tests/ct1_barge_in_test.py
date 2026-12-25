"""CT1 B4 (canlı test 1, 2026-11-20): "susma çalıştı ama çok geç tepki veriyor".

Ölçüm (systematic-debugging, sahte kare kuyruğu): Lucy konuşurken korunan eşik `speech_threshold × barge_in_multiplier`
(kulaklık 1.5, hoparlör 3.0, varsayılan 2.2). Eray'ın sakin sesi (1.5 × eşik) hoparlör/varsayılan çarpanda HİÇ tetik
üretmez ve kaydedilmez: söz ancak Lucy susunca (ya da Eray sesini yükseltince) duyulur, sonra STT + Anlama gelir.
Tetik gelince kesme anındadır (stop() < 1 ms). Düzeltme (ADR-043: kelime listesi yok):
- Lucy konuşurken normal eşiği aşan ama barge eşiğinin altında kalan ses `on_voice_hint(True)` → ses KISILIR (geri
  alınabilir). Kısılınca korunan eşik yankı payına göre düşer: `speech_threshold × max(1, çarpan × DUCK_ECHO_FACTOR)` →
  aynı ses tetikler, kaydedilir, kesme tetikte (`_stop_speaking_on_user_voice`) ve Anlama'nın "durdur"unda.
- Ses sönerse (öksürük, kısa ses) `on_voice_hint(False)` → ses geri açılır.
- Ölçüm satırları: "[BARGE-IN] ses kısıldı", "[BARGE-IN] ses kesildi Δ=… ms".
Düzeltme turu (inceleme): kısma ses yoluna oturana dek (DUCK_SETTLE_SEC) düşük eşik yok → hoparlörde Lucy kendi
yankısıyla kendini kesmez; tetiksiz sönen kısa sakin söz STT'ye gider (kendi yankısı yazıyla süzülür); onay sorusu
söylenirken barge dinlemesi açık (soru kesilebilir, cevap soru bitmeden alınır).
Gerçek mikrofon/hoparlör yok: kareler sahte kuyruğa, saat sahte (kare başına 30 ms).
"""
import io
import os
import queue
import sys
import tempfile
import tokenize
import re
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="ct1_barge_"))
os.environ.setdefault("JARVIS_LOG_DIR", str(TMP))
os.environ["JARVIS_COMMITMENTS_FILE"] = str(TMP / "commitments.json")
os.environ.setdefault("JARVIS_RAPPORT_FILE", str(TMP / "rapport.json"))
os.environ.setdefault("JARVIS_LUCY_STATE_FILE", str(TMP / "lucy_state.json"))

import config.settings  # noqa: E402,F401 — .env'i yükler; anahtarlar SONRA temizlenir

for _k in [k for k in os.environ if "_API_KEY" in k or k.startswith("AWS_")]:   # numbered Deploy keys, AWS too
    os.environ.pop(_k, None)

import numpy as np  # noqa: E402

import jarvis_bridge  # noqa: E402

jarvis_bridge.set_state = lambda *a, **k: None   # ön yüze gitmesin

from voice import listener as L  # noqa: E402

PASS = 0
FRAME_SEC = L.FRAME_SAMPLES / L.SAMPLE_RATE
TH = 0.0065   # kalibrasyonun alt sınırı (canlı kayıtta: eşik 0.0097 = 1.5 × 0.0065)


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


class _Clock:
    """Sahte saat: her kare 30 ms ilerletir (gerçek zamanı beklemeden zaman eşikleri sınanır)."""

    def __init__(self):
        self.t = 1000.0

    def monotonic(self):
        return self.t


class _FrameQ(queue.Queue):
    def __init__(self, clock, frames):
        super().__init__()
        self.clock = clock
        for f in frames:
            self.put_nowait(f)

    def get(self, block=True, timeout=None):
        try:
            item = super().get(block=False)
        except queue.Empty:
            self.clock.t += timeout or 0.1
            raise
        self.clock.t += FRAME_SEC
        return item


class _DynQ(_FrameQ):
    """Kare düzeyi o anki saate (ve konuşmacının kısma durumuna) göre üretilir: gecikmeli yankı modeli."""

    def __init__(self, clock, level_fn, n):
        super().__init__(clock, [])
        self.level_fn, self.left = level_fn, n

    def get(self, block=True, timeout=None):
        if self.left <= 0:
            self.clock.t += timeout or 0.1
            raise queue.Empty
        self.left -= 1
        level = self.level_fn(self.clock.t)
        self.clock.t += FRAME_SEC
        return np.full(L.FRAME_SAMPLES, level, dtype=np.float32)


def _frames(level, n):
    return [np.full(L.FRAME_SAMPLES, level, dtype=np.float32) for _ in range(n)]


def _listener(frames, clock):
    li = L.JarvisListener.__new__(L.JarvisListener)
    li.ambient_rms = 0.003
    li.speech_threshold = TH
    li._stop_event = __import__("threading").Event()
    li._frame_q = _DynQ(clock, *frames) if isinstance(frames, tuple) else _FrameQ(clock, frames)
    li._user_speaking = False
    return li


class _Speaker:
    """Sahte konuşmacı: ses çalıyor; duck/stop çağrıları kaydedilir."""

    def __init__(self, speaking=True):
        self._speaking = speaking
        self._ducked = False
        self.calls = []
        self.clock = None
        self.duck_t = None

    def is_speaking(self):
        return self._speaking

    def duck(self, on):
        self._ducked = bool(on)
        self.duck_t = self.clock.t if (on and self.clock is not None) else None
        self.calls.append(("duck", bool(on)))

    def is_ducked(self):
        return self._ducked

    def stop(self):
        self._speaking = False
        self._ducked = False
        self.calls.append(("stop",))


def _capture(frames, *, speaking=True, mult=2.2, speaker=None, hooks=True, timeout=6.0):
    """Lucy konuşurken (ya da değilken) kare akışını yakalar; ipucu/tetik/duck kayıtlarını döndürür."""
    from mind import dialog_loop as D

    clock = _Clock()
    old_time = L.time
    L.time = SimpleNamespace(monotonic=clock.monotonic, sleep=lambda s: None, time=old_time.time)
    sp = speaker or _Speaker(speaking)
    sp.clock = clock
    if isinstance(frames, tuple):   # (düzey_fn(t, konuşmacı), kare sayısı): yankı modeli kısma anını okur
        fn, n = frames
        frames = ((lambda t: fn(t, sp)), n)
    li = _listener(frames, clock)
    hints, starts = [], []
    kw = {}
    if hooks:
        hk = D._voice_hint_hooks(sp)
        inner = hk["on_voice_hint"]

        def _hint(on):
            hints.append(bool(on))
            inner(on)
        kw = {"on_voice_hint": _hint, "is_ducked_fn": hk["is_ducked_fn"]}

    def _start():
        starts.append(clock.t)
        if sp.is_speaking():
            sp.stop()
            D._log_barge_cut(li)

    out = io.StringIO()
    try:
        with redirect_stdout(out):
            seg = li._capture_segment(timeout=timeout, silence_duration=1.25, is_speaking_fn=sp.is_speaking,
                                      on_speech_start=_start, barge_in_multiplier=mult, drain_before=False, **kw)
    finally:
        L.time = old_time
    return SimpleNamespace(seg=seg, hints=hints, starts=starts, sp=sp, out=out.getvalue(), li=li)


def _is_audio(seg):
    return isinstance(seg, np.ndarray) and len(seg) >= int(L.SAMPLE_RATE * 0.35)


def olcum_kok_neden():
    """Kök neden kanıtı (ölçüm): ipucu YOKKEN hoparlör/varsayılan çarpanda sakin ses hiç tetiklemez ve kaydedilmez."""
    for mult in (2.2, 3.0):
        r = _capture(_frames(0.002, 10) + _frames(1.5 * TH, 34) + _frames(0.002, 40), mult=mult, hooks=False)
        check(not r.starts and not _is_audio(r.seg), f"ipucusuz {mult}: sakin ses tetiklememeli (kök neden) {r.starts}")
    r = _capture(_frames(0.002, 10) + _frames(3.2 * TH, 34) + _frames(0.002, 60), mult=3.0, hooks=False)
    check(r.starts and (r.starts[0] - 1000.0 - 10 * FRAME_SEC) <= 6 * FRAME_SEC + 1e-6,
          f"güçlü ses ≤ 6 kare içinde tetiklemeli: {r.starts}")


def yumusak_ses_kisar():
    """(a) Lucy konuşuyor + Eray 1.5 × eşik 1 sn → ipucu(True) → sahte konuşmacı duck(True)."""
    r = _capture(_frames(0.002, 10) + _frames(1.5 * TH, 34) + _frames(0.002, 60), mult=2.2)
    check(r.hints[:1] == [True], f"ilk ipucu True olmalı: {r.hints}")
    check(("duck", True) in r.sp.calls, f"ses kısılmalı: {r.sp.calls}")
    check("[BARGE-IN] ses kısıldı" in r.out, f"kısma satırı yazılmalı: {r.out!r}")
    check(r.hints.count(True) == 1, f"ipucu BİR kez: {r.hints}")
    # Kısma, sesin başından en geç 'needed_frames' (5 kare = 150 ms) sonra.
    duck_i = r.sp.calls.index(("duck", True))
    check(duck_i == 0, f"kısma kesmeden önce: {r.sp.calls}")


def kisinca_tetik_gelir():
    """(a) + kısma etkin → aynı sakin ses artık tetikler (on_speech_start) ve kaydedilir; kesme tetikte."""
    r = _capture(_frames(0.002, 10) + _frames(1.5 * TH, 34) + _frames(0.002, 60), mult=2.2)
    check(len(r.starts) == 1, f"kısılınca tetik gelmeli: {r.starts}")
    check(_is_audio(r.seg), f"söz kaydedilmeli: {type(r.seg)}")
    check(r.sp.calls[:2] == [("duck", True), ("stop",)] and ("duck", False) not in r.sp.calls,
          f"kısma → tetikte kesme; kesmeden sonra geri açma yok: {r.sp.calls}")
    # Ses başı (kare 10) → kısma (5 kare) + oturma (DUCK_SETTLE_SEC) + kısık eşikte 5 kare: ≤ 19 kare (~570 ms).
    settle = int(L.DUCK_SETTLE_SEC / FRAME_SEC) + 1
    check(r.starts[0] - 1000.0 - 10 * FRAME_SEC <= (5 + settle + 5) * FRAME_SEC + 1e-6, f"tetik geç: {r.starts}")
    check(r.out.count("[BARGE-IN] rms=") == 1 and "(kısık)" in r.out, f"tetik satırı kısık: {r.out!r}")
    # Hoparlör çarpanında da (3.0): kısılınca eşik 1.5 × eşik → sakin ses tetikler.
    r3 = _capture(_frames(0.002, 10) + _frames(1.6 * TH, 34) + _frames(0.002, 60), mult=3.0)
    check(len(r3.starts) == 1 and _is_audio(r3.seg), f"hoparlörde de kısılınca tetik: {r3.starts} {r3.sp.calls}")
    # Kulaklık (1.5): ipucu eşiği = normal eşik; 1.2 × eşik sakin ses kısılır ve tetikler (M6).
    r4 = _capture(_frames(0.002, 10) + _frames(1.2 * TH, 34) + _frames(0.002, 60), mult=1.5)
    check(len(r4.starts) == 1 and _is_audio(r4.seg) and r4.sp.calls[:2] == [("duck", True), ("stop",)],
          f"kulaklıkta sakin ses kısılıp tetikler: {r4.starts} {r4.sp.calls}")
    # N3: kulaklıkta (×1.5) oturma beklemesi yok → kısma (3 kare) + kısık eşikte tetik (3 kare), gecikme bedeli yok.
    check(r4.starts[0] - 1000.0 - 10 * FRAME_SEC <= (3 + 3 + 1) * FRAME_SEC + 1e-6, f"kulaklık geç: {r4.starts}")
    # Kısık başlayıp tetiklenen sözün kaydı aday sözün başından (ön tampon dahil): ilk sakin kareler kaybolmaz.
    voiced = int(np.sum([float(np.sqrt(np.mean(f ** 2))) >= TH for f in np.split(r.seg, len(r.seg) // L.FRAME_SAMPLES)]))
    check(voiced == 34, f"34 sesli karenin hepsi kayıtta: {voiced}")


def yanki_kendini_kesmez():
    """I2: hoparlörde kısma ses yoluna ~200 ms'de oturur; o ana dek tam sesli yankı düşük eşiği aşsa da Lucy kendini
    KESMEZ (DUCK_SETTLE_SEC). Aynı yankı üstünde Eray'ın gerçek sözü yine tetikler."""
    full, low, delay = 2.0 * TH, 2.0 * TH * 0.25, 0.2   # yankı: korunan eşiğin (3.0) altında, kısık eşiğin (1.5) üstünde

    def echo(t, sp):
        if t < 1000.3 or not sp.is_speaking():
            return 0.002
        if sp.is_ducked() and sp.duck_t is not None and t >= sp.duck_t + delay:
            return low
        return full

    r = _capture((echo, 90), mult=3.0, timeout=2.5)
    check(not r.starts, f"yalnız yankı: Lucy kendini kesmemeli: {r.starts} {r.sp.calls}")
    check(("stop",) not in r.sp.calls, f"kesme yok: {r.sp.calls}")
    check(r.sp.calls[-1:] == [("duck", False)], f"kısma geri açılır: {r.sp.calls}")
    # N1: oturma süresindeki tam sesli yankı tetiksiz aday sayılmaz → Lucy'nin kendi sesi STT'ye gitmez.
    check(r.seg is None and not r.li._last_seg_untriggered, f"yalnız yankı aday söz üretmez: {type(r.seg)}")
    check("kısık söz tetiksiz bitti" not in r.out, f"yankıda tetiksiz söz satırı yok: {r.out!r}")

    def echo_and_eray(t, sp):
        e = echo(t, sp)
        v = 1.6 * TH if 1000.3 <= t < 1001.5 else 0.0
        return float(np.sqrt(e * e + v * v))

    r2 = _capture((echo_and_eray, 150), mult=3.0, timeout=2.5)
    check(len(r2.starts) == 1 and ("stop",) in r2.sp.calls, f"yankı üstünde gerçek söz tetikler: {r2.starts} {r2.sp.calls}")


def kisa_sakin_soz_kaybolmaz():
    """I3 + N1: tetik üretmeden sönen kısa sakin söz STT'ye gider (karar Anlama'nın). Hoparlörde kısma oturduktan SONRA
    da süren ses gerekir (oturma süresindeki kareler yankı olabilir): ~450 ms "sus" gider; 300 ms'lik söz hoparlörde
    yankıdan ayırt edilemez (yankı giderici yok) ve düşer. Kulaklıkta oturma yok: 300 ms "sus" tetikler."""
    r = _capture(_frames(0.002, 10) + _frames(1.6 * TH, 15) + _frames(0.002, 60), mult=3.0)
    check(not r.starts, f"kısa söz tetiklemez: {r.starts}")
    check(_is_audio(r.seg), f"hoparlörde 450 ms sakin söz segment olarak döner: {type(r.seg)}")
    check(r.li._last_seg_untriggered is True and r.sp.calls == [("duck", True), ("duck", False)],
          f"tetiksiz aday + kısma geri açıldı: {r.sp.calls}")
    voiced = int(np.sum([float(np.sqrt(np.mean(f ** 2))) >= TH for f in np.split(r.seg, len(r.seg) // L.FRAME_SAMPLES)]))
    check(voiced == 15, f"sözün 15 sesli karesinin hepsi kayıtta (ön tampon): {voiced}")
    r300 = _capture(_frames(0.002, 10) + _frames(1.6 * TH, 10) + _frames(0.002, 60), mult=3.0)
    check(r300.seg is None and not r300.starts, f"hoparlörde 300 ms söz yankıdan ayrılamaz → düşer: {type(r300.seg)}")
    rk = _capture(_frames(0.002, 10) + _frames(1.2 * TH, 10) + _frames(0.002, 60), mult=1.5)
    check(len(rk.starts) == 1 and _is_audio(rk.seg),
          f"kulaklıkta 300 ms sakin söz oturma beklemeden tetikler ve kaydedilir: {rk.starts} {type(rk.seg)}")


def kendi_yankisi_suzulur():
    """N2 (ADR-043): yankı süzgeci sözü ATMAZ; yalnız o an ÇALAN cümleyle sırası korunmuş ardışık ≥3 kelime eşleşmesi
    atılır. Diğer tetiksiz kısık söz Anlama'ya "yankı olabilir" duyma ipucuyla gider; sıradaki (söylenmemiş) cümleler
    karşılaştırmaya girmez."""
    calan = ["Ekran kartı fiyatları şu an epey yüksek."]
    drop, hint = L._echo_verdict("ekran kartı", calan, calan[0])
    check(not drop and hint and "yankı olabilir" in hint and "%100" in hint,
          f"Eray 2 kelime alıntılar → atılmaz, ipucuyla gider: {drop} {hint}")
    drop, hint = L._echo_verdict("kartı fiyatları şu", calan, calan[0])
    check(drop and hint is None, "çalan cümleden ardışık 3 kelime → atılır")
    drop, hint = L._echo_verdict("fiyatları kartı ekran", calan, calan[0])
    check(not drop, "sırası bozuk 3 kelime atılmaz (ipucu)")
    drop, hint = L._echo_verdict("ikinci cümle burada bekliyor", calan, calan[0])
    check(not drop and hint is None, f"henüz söylenmemiş cümleyle eşleşme atılmaz; örtüşme %0 → ipucu yok: {hint}")
    # CT1 final (ADR-043): örtüşme yoksa ya da Lucy'nin sözü boşsa ipucu YOK — Eray'ın sakin "sus"u yok sayılmaya itilmez.
    drop, hint = L._echo_verdict("sus", calan, calan[0])
    check(not drop and hint is None, f"%0 örtüşmede 'sus' ipucusuz gider: {hint}")
    drop, hint = L._echo_verdict("ekran kartı", [], "")
    check(not drop and hint is None, f"Lucy'nin sözü boş → ipucu yok: {hint}")
    drop, hint = L._echo_verdict("ekran güzel", calan, calan[0])
    check(not drop and hint and "%50" in hint, f"örtüşme > 0 → ipucu var: {hint}")

    # Gerçek konuşmacı: yankı metni yalnız çalan + az önce biten cümle; sıradakiler girmez.
    from voice import speaker as S
    sp = S.JarvisSpeaker.__new__(S.JarvisSpeaker)
    sp._now_playing = "Ekran kartı fiyatları şu an epey yüksek."
    sp._spoken_texts = ["Baktım."]
    sp._pending_texts = ["Ekran kartı fiyatları şu an epey yüksek.", "İkinci cümle burada bekliyor."]
    playing, recent = sp.echo_texts()
    check(playing == ["Ekran kartı fiyatları şu an epey yüksek."] and "İkinci" not in recent,
          f"sıradaki cümle karşılaştırmaya girmez: {playing} {recent!r}")

    li = L.JarvisListener.__new__(L.JarvisListener)
    li._ensure_stream = lambda: None
    li._user_speaking = False
    audio = np.full(L.SAMPLE_RATE, 1.6 * TH, dtype=np.float32)
    said = {"t": ""}

    def _seg(**_k):
        li._last_seg_untriggered = True
        li._cand_echo = (list(calan), calan[0])
        return audio
    li._capture_segment = _seg
    li._transcribe_audio = lambda a: said["t"]
    old = L._log_stt, L._observe_laughter
    L._log_stt = L._observe_laughter = lambda *a, **k: None
    try:
        li.echo_text_fn = sp.echo_texts
        said["t"] = "kartı fiyatları şu an"
        with redirect_stdout(io.StringIO()) as out:
            check(li.listen_once(smart_endpoint=False) == "", "çalan cümlenin yankısı atıldı")
        check("atıldı" in out.getvalue(), "atma satırı yazıldı")
        said["t"] = "ekran kartı"
        check(li.listen_once(smart_endpoint=False) == "ekran kartı" and "yankı olabilir" in (li.last_hearing_hint or ""),
              f"2 kelime alıntı geçer + duyma ipucu: {li.last_hearing_hint}")
        li.echo_text_fn = None
        check(li.listen_once(smart_endpoint=False) == "ekran kartı" and li.last_hearing_hint is None,
              "yankı kaynağı yokken (kulaklık) ipucu yok")
    finally:
        L._log_stt, L._observe_laughter = old

    # Duyma ipucu Anlama'ya gider: sohbet ve görev-arası yolu (karar modelin; kelime kapısı yok).
    from mind.dialog_loop import _hearing_fact
    check(_hearing_fact(None, "yankı olabilir: x") == "yankı olabilir: x", "duyma ipucu korunur")
    both = _hearing_fact({"avg_logprob": -3.0}, "yankı olabilir: x")
    check("düşük güven" in both and "yankı olabilir: x" in both, "iki sinyal birlikte taşınır")
    import mind.turn_control as TC
    seen = {}
    old_start = TC._start_understanding

    def _fake_start(text, hints=None, running=None):
        seen["hints"] = hints
        ev = __import__("threading").Event()
        ev.set()
        return {"ev": ev, "anlam": None}
    TC._start_understanding = _fake_start
    try:
        TC._understand_interruption("ekran kartı", "araştır", "arıyorum", False, hearing="yankı olabilir: x")
    finally:
        TC._start_understanding = old_start
    check((seen.get("hints") or {}).get("duyma") == "yankı olabilir: x" and "lucy_su_an" in seen["hints"],
          f"araya giren söz ipucu birleşir: {seen}")


def onay_sorusu_kesilebilir():
    """I4: onay sorusu söylenirken dinleme açık: Eray soruyu bitirmeden cevap verir / araya girer; soru beklemeden
    (block=False) söylenir; dinleme oturumun çarpanını ve kısma kancalarını kullanır. Karar yolu değişmez."""
    from mind import approval as A
    from core.mind import pending as P

    class _Sp(_Speaker):
        def __init__(self):
            super().__init__(speaking=False)
            self.said = []

        def speak(self, text, block=False, interrupt=True, living=True):
            self.said.append((text, block))
            self._speaking = True
            return True

    class _Li:
        barge_multiplier = 3.0

        def __init__(self):
            self.calls = []

        def listen_once(self, **kw):
            self.calls.append(kw)
            if len(self.calls) == 2:          # soru sürerken Eray araya girdi: tetik → Lucy susar, söz döner
                kw["on_speech_start"]()
                return "Onaylıyorum"
            return None

    P.reset_for_tests()
    sp, li = _Sp(), _Li()
    with redirect_stdout(io.StringIO()):
        res = A.converse(sp, li, "write_file", {"path": "C:/x/notlar.md", "content": "x"}, request="not al",
                         question_fn=lambda *a: "Masaüstüne yazayım mı?", understand_fn=lambda *a, **k: None,
                         verify_fn=lambda s, q: True)
    check(sp.said and sp.said[0] == ("Masaüstüne yazayım mı?", False), f"soru beklemeden söylenir: {sp.said}")
    first = li.calls[0]
    check(first.get("is_speaking_fn") is not None and first.get("on_voice_hint") is not None
          and first.get("is_ducked_fn") is not None and first.get("barge_in_multiplier") == 3.0,
          f"soru sürerken barge + kısma açık: {sorted(first)}")
    check(first.get("timeout") == A._REPLY_POLL_SEC, f"soru sürerken kısa yoklama: {first.get('timeout')}")
    check(("stop",) in sp.calls and len(li.calls) == 2, f"araya girince soru kesildi, cevap alındı: {sp.calls}")
    check(not res and "Onaylıyorum" in res.note, f"karar yolu aynı (anlaşılamadı → yapılmadı): {res.note}")
    # Barge yeteneği olmayan (eski) konuşmacı: tek dinleme, eski zaman aşımı.
    P.reset_for_tests()

    class _OldSp:
        def speak(self, text, block=False, interrupt=False, living=True):
            return True

    class _OldLi:
        def __init__(self):
            self.calls = []

        def listen_once(self, **kw):
            self.calls.append(kw)
            return None

    ol = _OldLi()
    A.converse(_OldSp(), ol, "write_file", {"path": "C:/x/n.md", "content": "x"}, question_fn=lambda *a: "Yazayım mı?",
               understand_fn=lambda *a, **k: None, verify_fn=lambda s, q: True)
    check(len(ol.calls) == 1 and ol.calls[0].get("timeout") == 12 and "is_speaking_fn" not in ol.calls[0],
          f"eski konuşmacıda eski dinleme: {ol.calls}")


def gurultu_geri_acar():
    """Kısa ses (3 kare, kulaklık çarpanı) sonra sessizlik → ipucu(False) → duck(False); tetik yok."""
    r = _capture(_frames(0.002, 10) + _frames(1.2 * TH, 3) + _frames(0.002, 80), mult=1.5)
    check(r.hints == [True, False], f"ipucu aç-kapa: {r.hints}")
    check(r.sp.calls == [("duck", True), ("duck", False)], f"kısma geri açılmalı: {r.sp.calls}")
    check(not r.starts and not _is_audio(r.seg), f"kısa ses tetiklememeli: {r.starts}")
    # Varsayılan çarpanda öksürük (6 kare < CAND_MIN_FRAMES) → kısılır, söner, geri açılır; STT'ye gitmez.
    r2 = _capture(_frames(0.002, 10) + _frames(1.5 * TH, 6) + _frames(0.002, 80), mult=2.2)
    check(r2.sp.calls == [("duck", True), ("duck", False)] and not r2.starts and not _is_audio(r2.seg),
          f"öksürük: {r2.sp.calls} {r2.starts}")
    # Tek tük gürültü karesi sönmeyi uzatmaz (M2): kısa ses + aralıklı tek kareler → yine geri açılır.
    sparse = _frames(0.002, 10) + _frames(1.5 * TH, 6)
    for _ in range(8):
        sparse += _frames(0.002, 4) + _frames(1.5 * TH, 1)
    r5 = _capture(sparse + _frames(0.002, 60), mult=2.2, timeout=6.0)
    check(r5.sp.calls == [("duck", True), ("duck", False)] and not r5.starts, f"tek kareler uzatmaz: {r5.sp.calls}")
    # Lucy kısıkken susarsa ipucu tutulmaz (M3): kısma hemen geri açılır.
    class _Sp6(_Speaker):
        off_t = None

        def is_speaking(self):
            return self.clock.t < 1000.5   # Lucy cümlesini 1000.5'te bitirir

        def duck(self, on):
            super().duck(on)
            if not on:
                self.off_t = self.clock.t

    sp6 = _Sp6(True)
    r6 = _capture(_frames(0.002, 10) + _frames(1.5 * TH, 15) + _frames(0.002, 60), mult=2.2, speaker=sp6)
    check(r6.hints[:2] == [True, False] and sp6.off_t is not None and sp6.off_t < 1000.5 + 0.25 + 0.1,
          f"Lucy susunca kısma (yankı penceresi biter bitmez) kapanır, sönme beklenmez: {r6.hints} {sp6.off_t}")
    # Dinleme zaman aşımıyla biterse kısma asılı kalmaz.
    r3 = _capture(_frames(0.002, 10) + _frames(1.5 * TH, 6), mult=2.2, timeout=0.5)
    check(r3.seg is None and r3.sp.calls[-1:] == [("duck", False)], f"zaman aşımında geri açılmalı: {r3.sp.calls}")


def guclu_ses_aninda_keser():
    """(b) 3 × eşik → mevcut davranış: tetik (on_speech_start) + kesme; Δ ölçümü yazılır."""
    r = _capture(_frames(0.002, 10) + _frames(3 * TH, 34) + _frames(0.002, 60), mult=2.2)
    check(len(r.starts) == 1 and _is_audio(r.seg), f"güçlü ses tetiklemeli: {r.starts}")
    check(r.starts[0] - 1000.0 - 10 * FRAME_SEC <= 6 * FRAME_SEC + 1e-6, f"güçlü ses anında: {r.starts}")
    check(("stop",) in r.sp.calls, f"kesme: {r.sp.calls}")
    m = re.search(r"\[BARGE-IN\] ses kesildi Δ=(\d+) ms", r.out)
    check(m is not None, f"Δ satırı yazılmalı: {r.out!r}")
    check(r.li.barge_at is not None, "tetik anı ölçülmeli")


def konusmuyorken_degisiklik_yok():
    """(c) Lucy konuşmuyor → ipucu çağrılmaz, kısma yok; normal tetik."""
    sp = _Speaker(speaking=False)
    r = _capture(_frames(0.002, 10) + _frames(1.5 * TH, 34) + _frames(0.002, 60), mult=2.2, speaker=sp)
    check(r.hints == [], f"konuşmuyorken ipucu yok: {r.hints}")
    check(sp.calls == [], f"konuşmuyorken kısma/kesme yok: {sp.calls}")
    check(len(r.starts) == 1 and _is_audio(r.seg), f"normal tetik: {r.starts}")
    check("[BARGE-IN]" not in r.out, f"konuşmuyorken barge satırı yok: {r.out!r}")


def konusmaci_kismasi():
    """Gerçek JarvisSpeaker: duck kanal sesini DUCK_VOLUME yapar, geri alır; stop() ve yeni akış sıfırlar."""
    from voice import speaker as S

    class _Chan:
        def __init__(self):
            self.vol = 1.0

        def set_volume(self, v):
            self.vol = v

        def stop(self):
            pass

    sp = S.JarvisSpeaker.__new__(S.JarvisSpeaker)
    sp.__dict__.update(dict(_play_lock=__import__("threading").Lock(), _current_stop_event=None, _text_queue=None,
                            _audio_queue=None, _speaking=True, _mixer_ready=True, _channel=_Chan(),
                            _last_interrupt=None, _pending_texts=[], _spoken_texts=[], _epoch=0,
                            _stream_completed=False))
    old_init, old_stop = S.pygame.mixer.get_init, S.jarvis_bridge.send_audio_stop
    S.pygame.mixer.get_init = lambda: True
    S.jarvis_bridge.send_audio_stop = lambda: None
    try:
        check(sp.is_ducked() is False, "başta kısık değil (eski nesne alanı yok)")
        sp.duck(True)
        check(sp.is_ducked() and abs(sp._channel.vol - S.DUCK_VOLUME) < 1e-9, f"kısıldı: {sp._channel.vol}")
        check(0.0 < S.DUCK_VOLUME < 1.0, "kısma sesi duyulur ama düşük (mühendislik sabiti)")
        sp.duck(False)
        check(not sp.is_ducked() and sp._channel.vol == 1.0, "geri açıldı")
        sp.duck(True)
        sp.stop()
        check(not sp.is_ducked() and sp._channel.vol == 1.0, "stop kısmayı sıfırlar")
    finally:
        S.pygame.mixer.get_init, S.jarvis_bridge.send_audio_stop = old_init, old_stop


def dinleme_cagrilari_bagli():
    """dialog_loop'taki üç barge dinlemesi de (görev, sohbet, uyku) ipucu kancalarıyla çağrılır."""
    src = (ROOT / "mind" / "dialog_loop.py").read_text(encoding="utf-8")
    n_barge = src.count("on_speech_start=_stop_speaking_on_user_voice")
    n_hint = src.count("**_hint_kw")
    check(n_barge == 3 and n_hint == n_barge, f"her barge dinlemesi kısma kancalı: barge={n_barge} kanca={n_hint}")
    check("_log_barge_cut(listener)" in src, "tetikte kesme ölçüm satırı")
    from mind import dialog_loop as D
    check(D._voice_hint_hooks(SimpleNamespace(is_speaking=lambda: True)) == {},
          "duck'ı olmayan konuşmacıda kanca yok (eski davranış)")


def kelime_kapisi_yok():
    """ADR-043: listener/dialog_loop kaynağında "sus"/"dur" kelime kalıbı EKLENMEDİ (yalnız eski iki dize)."""
    allowed = {("mind/dialog_loop.py", '"mikrofonu sustur"'), ("mind/dialog_loop.py", '"DUR"')}
    word = re.compile(r"(?<![\wçğıöşü])(sus|dur|sustur|yeter|sessiz ol|kes)(?![\wçğıöşü])", re.I)
    # Python 3.12: f-string parçaları STRING değil FSTRING_MIDDLE jetonudur (M6) — ikisi de taranır.
    kinds = {tokenize.STRING, getattr(tokenize, "FSTRING_MIDDLE", tokenize.STRING)}
    found = []
    for rel in ("voice/listener.py", "mind/dialog_loop.py", "mind/approval.py"):
        src = (ROOT / rel).read_text(encoding="utf-8")
        for tok in tokenize.generate_tokens(io.StringIO(src).readline):
            if tok.type in kinds and word.search(tok.string) and (rel, tok.string) not in allowed:
                if tok.string.startswith(('"""', "'''")):
                    continue   # belge dizisi açıklama, kalıp değil
                found.append((rel, tok.start[0], tok.string[:60]))
    check(not found, f"kelime kalıbı bulundu: {found}")


def pause_revision():
    """A pause permits local work only. One new voiced frame revokes the snapshot."""
    from unittest.mock import patch

    class Immediate:
        def __init__(self, decode):
            self.value = decode()

        def done(self):
            return True

        def result(self):
            return self.value

    for remote in (False, True):
        clock = _Clock()
        frames = (_frames(0.04, 22) + _frames(0.001, 20)
                  + _frames(0.08, 28) + _frames(0.001, 65))
        li = _listener(frames, clock)
        li._local_overlap = True
        li._preview = None
        li.groq_api_key = "stub" if remote else ""
        li.prompt_hint_fn = None
        li.last_confidence = None
        calls = []

        def decode(audio, prompt):
            calls.append(float(audio.max()))
            return ("son" if calls[-1] > 0.06 else "ilk", {"avg_logprob": -0.2})

        li._decode_local = decode
        with patch.object(L, "PauseDecode", Immediate), patch.object(L, "time", clock):
            seg = li._capture_segment(drain_before=False, silence_duration=0.95)
        check(li.last_confidence is None, "no provisional confidence published")
        if remote:
            check(not calls and li._settled is None, "no speculative remote request")
        else:
            check(len(calls) == 2 and calls[0] < 0.06, "two distinct snapshots")
            check(li._finish_segment(seg) == "son" and len(calls) == 2, "only final snapshot consumed once")
            check(li._settled is None, "no carry to next utterance")


def baslayan_soz_yoklama_siniri():
    """Yoklama bitmeden başlayan söz tetiklenir; tek sivri ve kesintili ses sınırlı kalır."""
    r_sessiz = _capture(_frames(TH * 4, 5) + _frames(0, 55), speaking=False, timeout=0.085)
    check(len(r_sessiz.starts) == 1 and _is_audio(r_sessiz.seg),
          f"sessizken başlayan söz tetiklenmeli: {r_sessiz.starts}")
    check(np.count_nonzero(r_sessiz.seg) == 5 * L.FRAME_SAMPLES,
          f"sessizken ilk beş kare kaydedilmeli: {np.count_nonzero(r_sessiz.seg)}")

    r_konusan = _capture(_frames(TH * 4, 5) + _frames(0, 55), speaking=True, mult=2.2, timeout=0.085)
    check(len(r_konusan.starts) == 1 and _is_audio(r_konusan.seg),
          f"konuşurken başlayan söz tetiklenmeli: {r_konusan.starts}")
    check(np.count_nonzero(r_konusan.seg) == 5 * L.FRAME_SAMPLES,
          f"konuşurken ilk beş kare kaydedilmeli: {np.count_nonzero(r_konusan.seg)}")

    sivri = _capture(_frames(0, 2) + _frames(TH * 4, 1) + _frames(0, 55), speaking=False, timeout=0.085)
    check(len(sivri.starts) == 0 and sivri.seg is None,
          f"tek sivri ses tetiklememeli: {sivri.starts}")
    elapsed_sivri = sivri.li._frame_q.clock.monotonic() - 1000.0
    check(elapsed_sivri < 0.25, f"tek sivri ses yoklamayı erken bitirmeli: {elapsed_sivri}")

    kesintili = _capture((_frames(TH * 4, 1) + _frames(0, 1)) * 30, speaking=False, timeout=0.085)
    check(len(kesintili.starts) == 0 and kesintili.seg is None,
          f"kesintili ses tetiklememeli: {kesintili.starts}")
    elapsed_kesintili = kesintili.li._frame_q.clock.monotonic() - 1000.0
    check(elapsed_kesintili < 0.25, f"kesintili ses yoklamayı erken bitirmeli: {elapsed_kesintili}")


def main():
    pause_revision()
    olcum_kok_neden()
    yumusak_ses_kisar()
    kisinca_tetik_gelir()
    gurultu_geri_acar()
    yanki_kendini_kesmez()
    kisa_sakin_soz_kaybolmaz()
    kendi_yankisi_suzulur()
    onay_sorusu_kesilebilir()
    guclu_ses_aninda_keser()
    konusmuyorken_degisiklik_yok()
    konusmaci_kismasi()
    dinleme_cagrilari_bagli()
    kelime_kapisi_yok()
    baslayan_soz_yoklama_siniri()
    print(f"CT1 BARGE-IN TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
