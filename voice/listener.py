import jarvis_bridge
from core.jarvis_log import swallowed as _swallowed
from core import mic_switch   # Eray's microphone switch (2026-11-29): OFF = nothing is captured/heard at all
from core import liveness   # slice 6h: the voice loop stamps a heartbeat the watchdog reads
from collections import deque
import io
import os
import queue
import re
import threading
import time
import uuid
import wave
import warnings
warnings.filterwarnings("ignore", category=DeprecationWarning)
warnings.filterwarnings("ignore", category=RuntimeWarning)
warnings.filterwarnings("ignore", module="sounddevice")

import httpx
import numpy as np
import sounddevice as sd

from config.settings import GROQ_API_KEY, GROQ_WHISPER_MODEL
from voice.overlap import PauseDecode
from voice import input_level


SAMPLE_RATE = 16000
FRAME_SAMPLES = 480  # 30 ms @ 16kHz

# CT1 B4 (mühendislik): Lucy'nin sesi kısılınca (speaker.DUCK_VOLUME) mikrofona dönen yankı da düşer; korunan eşik
# `speech_threshold × max(1, çarpan × DUCK_ECHO_FACTOR)` olur (kısma 0.25 → yankı payı temkinli 0.5).
DUCK_ECHO_FACTOR = 0.5
# Kısma ipucunu doğuran ses bu kadar süre sönük kalırsa (öksürük, kısa ses) ipucu geri alınır → ses geri açılır.
HINT_RELEASE_SEC = 0.6
# Kısma ses yoluna (karıştırıcı/çıkış tamponu) bu sürede oturur; o ana dek yankı tam seslidir → düşük eşik beklenir.
DUCK_SETTLE_SEC = 0.25
# Tetiksiz aday sözün (kısık dinleme) en uzun süresi; yoklama zaman aşımını da en çok bu kadar uzatır.
HINT_MAX_SEC = 4.0
# Tetiksiz sönen aday söz en az bu kadar etkin ses taşırsa STT'ye gider ("sus" gibi kısa söz); daha kısası (öksürük) düşer.
CAND_MIN_FRAMES = 8   # 8 × 30 ms = 240 ms
# Oturma süresi (hoparlör) içindeki kareler yankı olabilir: tetiksiz aday, kısma OTURDUKTAN sonra da en az bu kadar
# etkin kare taşımalı (ses kısılınca sönmeyen ses = Lucy'nin kendi yankısı değil). Kulaklıkta oturma yok.
CAND_POST_FRAMES = 2
# Slice 6h (engineering): the mic switch is ON and the stream claims to be active, but no frame has arrived for this long
# (Windows sleep/resume, headset unplugged, default device changed): reopen it on the current default input device.
DEAF_SEC = 10.0
DEAF_RETRY_MAX_SEC = 300.0   # attempts back off 10, 20, 40 ... up to this while the device stays gone (no tight loop)
CLOSE_WAIT_SEC = 3.0         # closing a dead device can block: never wait for it longer than this
DEAF_REPORT_AFTER = 3        # the pages / her fact show the device trouble only once this many reopen attempts failed

# Groq STT resilience: bounded request time, rate-limit circuit, no retries.
GROQ_STT_URL = "https://api.groq.com/openai/v1/audio/transcriptions"
GROQ_STT_DEADLINE_SEC = 5.5
GROQ_CONNECT_TIMEOUT_SEC = 1.5
GROQ_WRITE_TIMEOUT_SEC = 4.0
GROQ_READ_TIMEOUT_SEC = 5.0
GROQ_POOL_TIMEOUT_SEC = 1.0
GROQ_RATE_LIMIT_DEFAULT_SEC = 8.0
GROQ_CIRCUIT_MAX_SEC = 60.0
LOCAL_PREWARM_SILENCE_SEC = 0.30


def _retry_after_seconds(value, now=None):
    """Parse Retry-After seconds or HTTP-date into a bounded non-negative delay."""
    if not value:
        return GROQ_RATE_LIMIT_DEFAULT_SEC
    text = str(value).strip()
    try:
        return max(0.0, min(GROQ_CIRCUIT_MAX_SEC, float(text)))
    except ValueError:
        pass
    try:
        from email.utils import parsedate_to_datetime
        then = parsedate_to_datetime(text)
        current = time.time() if now is None else now
        delay = then.timestamp() - current
        return max(0.0, min(GROQ_CIRCUIT_MAX_SEC, delay))
    except (TypeError, ValueError, OverflowError):
        return GROQ_RATE_LIMIT_DEFAULT_SEC


def _mic_generation() -> int:
    """Mic off/on generation snapshot; tolerant of test doubles replacing core.mic_switch."""
    fn = getattr(mic_switch, "generation", None)
    if not callable(fn):
        return 0
    try:
        return int(fn())
    except (TypeError, ValueError):
        return 0


def _safe_groq_error(error):
    """Never expose request details, headers or response bodies in logs."""
    if isinstance(error, httpx.TimeoutException):
        return "zaman aşımı"
    if isinstance(error, httpx.ConnectError):
        return "bağlantı hatası"
    return "istek hatası"


def _dev_log(level: str, msg: str) -> None:
    try:
        from core.system_log import system_log
        system_log(level, "listener", msg)
    except Exception:  # noqa: BLE001 - a device/PortAudio hiccup must never stop the capture loop
        _swallowed()


def barge_log(line: str) -> None:
    """Barge-in ölçüm satırı (system.log'a stdout yoluyla). Konsol kodlaması Δ'yı taşımazsa satır yine yazılır."""
    try:
        print(line)
    except UnicodeEncodeError:
        print(line.encode("ascii", "replace").decode("ascii"))


def voice_hint_hooks(speaker) -> dict:
    """CT1 B4: barge eşiğinin altındaki ses bir İPUCUdur: Lucy'nin sesi anında kısılır (geri alınabilir), kısık seste
    korunan eşik yankı payına göre iner ve aynı ses tetikler. Kesme yine akustik tetikte ve Anlama'nın "durdur"unda
    (ADR-043: kelime listesi yok); ses sönerse (öksürük) geri açılır. Kısma yeteneği olmayan konuşmacıda kanca yok."""
    duck = getattr(speaker, "duck", None)
    is_ducked = getattr(speaker, "is_ducked", None)
    if not callable(duck) or not callable(is_ducked):
        return {}

    def _on_voice_hint(on):
        if on:
            if not speaker.is_speaking():
                return   # çalan ses yok (korunma yalnız yankı penceresinden): kısılacak bir şey yok
            duck(True)
            barge_log("\n[BARGE-IN] ses kısıldı")
        elif is_ducked():
            duck(False)
            barge_log("\n[BARGE-IN] ses geri açıldı (tetik yok)")

    return {"on_voice_hint": _on_voice_hint, "is_ducked_fn": is_ducked}


def log_barge_cut(listener) -> None:
    """CT1 B4 ölçümü: ilk ses ipucu (yoksa tetik) anından `speaker.stop()` dönüşüne kadar geçen süre."""
    fn = getattr(listener, "barge_elapsed_ms", None)
    ms = fn() if callable(fn) else None
    if ms is not None:
        barge_log(f"[BARGE-IN] ses kesildi Δ={ms:.0f} ms")


def barge_listen_kwargs(speaker, listener) -> dict:
    """Lucy konuşurken dinlemenin barge-in parametreleri (ana döngü dışındaki dinlemeler için, ör. onay konuşması):
    konuşma bayrağı, tetikte kesme + ölçüm, kısma kancaları ve oturumun çarpanı (yoksa en temkinlisi: hoparlör 3.0).
    `is_speaking` olmayan konuşmacıda {} (eski davranış)."""
    is_speaking = getattr(speaker, "is_speaking", None)
    stop = getattr(speaker, "stop", None)
    if not callable(is_speaking) or not callable(stop):
        return {}

    def _cut():
        if is_speaking():
            stop()
            log_barge_cut(listener)

    kw = {"is_speaking_fn": is_speaking, "on_speech_start": _cut,
          "barge_in_multiplier": getattr(listener, "barge_multiplier", None) or 3.0}
    kw.update(voice_hint_hooks(speaker))
    return kw

WAKE_ALIASES = (
    "lucy", "lusi", "lüsi", "lüsiy", "lucie", "luzi", "lussi", "lusy",
)

# Yalnızca çekirdek özel adlar: uygulama/ekran adları (Discord, Opera vb.) veya komut kelimeleri KONMAZ;
# aksi halde Whisper sessiz/boğuk seslerde prompt'taki kelimeleri Eray söylemiş gibi uyduruyor (canlı 2026-12-18).
WHISPER_PROMPT = "Lucy, Eray, JARVIS."

# Gerçek bir cümle olabilecek kısa sözler: yalnızca güven düşükse halüsinasyon sayılır.
SOFT_HALLUCINATIONS = {"merhaba", "teşekkürler", "teşekkür ederim", "sağ ol", "tamam"}

WHISPER_HALLUCINATIONS = {
    "",
    "altyazı m.k.",
    "altyazı mk",
    "altyazı",
    "altyazılar",
    "izlediğiniz için teşekkürler",
    "izlediğiniz için teşekkür ederim",
    "izlediğin için teşekkürler",
    "iyi seyirler",
    "abone olmayı unutmayın",
    "teşekkürler",
    "teşekkürler.",
    "merhaba.",
    "merhaba",
    "thanks for watching",
    "thank you for watching",
}

# Kısa metinde bu parçalardan biri geçiyorsa Whisper'ın sessizlikte uydurduğu kalıp sayılır.
_HALLUCINATION_SUBSTR = (
    "altyazı m",
    "izlediğiniz için",
    "izlediğin için",
    "abone ol",
    "amara org",
    "thanks for watching",
    "thank you for watching",
)

# Whisper'ın kendi "sessizlik" kuralı: no_speech_prob > 0.6 ve avg_logprob < -1.0;
# ayrıca aşırı düşük güvenli (avg_logprob < -1.25) tekil halüsinasyon parçaları (ör. 'Dissord' -1.62).
_NO_SPEECH_PROB = 0.6
_LOW_LOGPROB = -1.0
_SEVERE_LOW_LOGPROB = -1.25
_MAX_COMPRESSION = 2.4

SENSITIVE_TITLE_HINTS = (
    "banka", "bank", "parola", "şifre", "password", "oturum aç", "sign in",
    "giriş yap", "2fa", "authenticator", "bitwarden", "keepass", "1password",
)


def get_foreground_title() -> str:
    """Ön plandaki pencerenin başlığını (ctypes ile, ek bağımlılık olmadan) döndürür."""
    try:
        import ctypes
        u32 = ctypes.windll.user32
        hwnd = u32.GetForegroundWindow()
        if not hwnd:
            return ""
        length = u32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return ""
        buf = ctypes.create_unicode_buffer(length + 1)
        u32.GetWindowTextW(hwnd, buf, length + 1)
        return buf.value.strip()
    except Exception:
        return ""


def default_context_hint() -> str:
    """STT prompt'una eklenecek bağlam: boş (canlı 2026-12-18: ön plandaki pencere başlığını Whisper'a vermek
    ekrandaki Discord kanal/sunucu adlarını — 'Yaratıcı Bir İsim', '🎮Masa-1🎮', 'Dissord' — Eray'ın sözü gibi
    uydurtuyor; ekran bağlamı STT'ye değil Anlama katmanına gider)."""
    return ""

TRAILING_CONNECTORS = {
    "ve", "veya", "ama", "fakat", "ancak", "lakin", "çünkü", "sonra",
    "ardından", "ayrıca", "hem", "ile", "için", "ki", "yani", "şey",
    "bir de", "ya da", "mesela", "örneğin", "şimdi", "peki", "eee", "ııı",
}


def _norm_tr(text):
    if not text:
        return ""
    return text.replace("İ", "i").replace("I", "ı").casefold().strip()


def _norm_hall(text) -> str:
    """Noktalama dahil her şeyi boşluğa çevirip karşılaştırır ('Altyazı M.K.' == 'altyazı m k')."""
    t = re.sub(r"[^\w]+", " ", _norm_tr(text))
    return re.sub(r"\s+", " ", t).strip()


_HALL_NORM = {_norm_hall(x) for x in WHISPER_HALLUCINATIONS}


def _longest_run(words: list, ref: list) -> int:
    """İki kelime dizisinin sırası korunmuş en uzun ortak ARDIŞIK parçası (kelime sayısı)."""
    best = 0
    prev = [0] * (len(ref) + 1)
    for w in words:
        cur = [0] * (len(ref) + 1)
        for j, r in enumerate(ref, 1):
            if w == r:
                cur[j] = prev[j - 1] + 1
                best = max(best, cur[j])
        prev = cur
    return best


def _echo_verdict(text: str, playing: list, recent: str):
    """CT1 B4 N2: tetiksiz (kısık) aday sözün yazısı için yankı değerlendirmesi. Dönüş: (at, ipucu).
    Doğrudan atma YALNIZ o an çalan cümleyle sırası korunmuş ardışık ≥3 kelime eşleşmesinde (biçim: kendi sesi
    mikrofona dönmüş). Diğer her durumda söz atılmaz; örtüşme oranı + "yankı olabilir" bilgisi Anlama'ya ipucu olarak
    gider, kararı model verir (ADR-043). Henüz söylenmemiş cümleler karşılaştırmaya girmez."""
    words = _norm_hall(text).split()
    if not words:
        return False, None
    for cumle in playing or ():
        if _longest_run(words, _norm_hall(cumle).split()) >= 3:
            return True, None
    own = set(_norm_hall(recent).split())
    ratio = (sum(w in own for w in words) / len(words)) if own else 0.0
    if ratio <= 0:   # CT1 final (ADR-043): Lucy'nin sözüyle hiç örtüşme yoksa ipucu yok — Eray'ın sakin "sus"u
        return False, None   # "yankı olabilir, yok say" diye modele itilmesin
    return False, (f"yankı olabilir: bu söz Lucy konuşurken kısık sesle ve tetiksiz duyuldu; Lucy'nin o anki/az önceki "
                   f"sözüyle kelime örtüşmesi %{round(ratio * 100)}. Lucy'nin kendi sesi mikrofona dönmüş olabilir — "
                   f"Eray'ın sözü değilse yok say")


def _is_hint_echo(text: str, hint: str) -> bool:
    """Whisper sometimes writes back a slice of its own prompt instead of the sound it got (a cough, a far voice). The
    fixed prompt is covered by `_is_hallucination`; this covers any dynamic hint appended to the prompt (live 2026-12-08:
    "Lucy- Opera", "Dicord- Opera"; live 2026-12-18: "Yaratıcı Bir İsim", "🎮Masa-1🎮 🎮Masa-1🎮"). A format check on the
    recogniser's own artefact, not a reading of what Eray meant: the transcript must be, word for word (a small spelling
    slip allowed), a contiguous run of TWO or more words from the hint (or a repeated token from it). A single word he
    may really say ("Discord") is never dropped."""
    words = _norm_hall(text).split()
    ref = _norm_hall(hint).split()
    if len(words) < 2 or not ref:
        return False
    import difflib

    def _sim(a: str, b: str) -> bool:
        return a == b or difflib.SequenceMatcher(None, a, b).ratio() >= 0.8

    if len(words) <= len(ref):
        for i in range(len(ref) - len(words) + 1):
            if all(_sim(w, r) for w, r in zip(words, ref[i:i + len(words)])):
                return True
    if len(set(words)) == 1 and any(_sim(words[0], r) for r in ref):
        return True
    return False


def _is_hallucination(text: str) -> bool:
    norm = _norm_hall(text)
    if not norm or norm in _HALL_NORM:
        return True
    if len(norm.split()) <= 8 and any(s in norm for s in _HALLUCINATION_SUBSTR):
        return True
    # Aynı gürültü/simge parçasının 3+ kez tekrarı (ör. '🎮Masa-1🎮 🎮Masa-1🎮 🎮Masa-1🎮') Whisper döngü
    # halüsinasyonudur. Anlamlı konuşma tekrarı ("dur dur dur", "hayır hayır hayır") korunur: yalnız harf olmayan
    # (simge/rakam/emoji/noktalama içeren) parçalar döngü sayılır.
    raw_toks = [t for t in str(text or "").strip().split() if t]
    # Normal sentence punctuation is not decoration: "dur! dur! dur!" is confident speech. Strip it before the
    # repeated-token check, while emojis/digits/symbols (often Whisper noise like "🎮Masa-1🎮") stay and reject.
    sentence_punct = ".,!?;:…\"“”‘’()[]{}"
    toks = [_norm_tr(t.strip(sentence_punct)) for t in raw_toks]
    if len(raw_toks) >= 3 and len(set(toks)) == 1:
        tok = toks[0]
        if not tok or any(not (ch.isalpha() or ch == "'") for ch in tok):
            return True
    prompt_norm = _norm_hall(WHISPER_PROMPT)
    if norm == prompt_norm or (len(norm) >= 18 and norm in prompt_norm):
        return True
    p_words = set(re.findall(r"\w+", prompt_norm))
    t_words = re.findall(r"\w+", norm)
    if len(t_words) >= 3 and sum(1 for w in t_words if w in p_words) / len(t_words) >= 0.75:
        return True
    return False


def _is_prompt_fragment(text: str) -> bool:
    words = _norm_hall(text).split()
    prompt_words = _norm_hall(WHISPER_PROMPT).split()
    if len(words) < 2 or len(words) > len(prompt_words):
        return False
    return any(
        prompt_words[i:i + len(words)] == words
        for i in range(len(prompt_words) - len(words) + 1)
    )


def _summarize_confidence(segs):
    """Whisper segmentlerinden tek bir güven özeti: {'avg_logprob', 'no_speech'} (ölçülemezse None)."""
    lps, nsps = [], []
    for seg in segs or []:
        get = seg.get if isinstance(seg, dict) else (lambda k, d=None, _s=seg: getattr(_s, k, d))
        lp, nsp = get("avg_logprob", None), get("no_speech_prob", None)
        if isinstance(lp, (int, float)):
            lps.append(float(lp))
        if isinstance(nsp, (int, float)):
            nsps.append(float(nsp))
    if not lps:
        return None
    return {
        "avg_logprob": round(sum(lps) / len(lps), 3),
        "no_speech": round(max(nsps), 3) if nsps else 0.0,
    }


def _segment_is_noise(seg) -> bool:
    """Whisper segmenti konuşma değil gürültü/halüsinasyon gibi mi duruyor?"""
    try:
        get = seg.get if isinstance(seg, dict) else (lambda k, d=None: getattr(seg, k, d))
        nsp = get("no_speech_prob", None)
        lp = get("avg_logprob", None)
        cr = get("compression_ratio", None)
        if isinstance(cr, (int, float)) and cr > _MAX_COMPRESSION:
            return True
        if isinstance(lp, (int, float)) and lp < _SEVERE_LOW_LOGPROB:
            return True
        if isinstance(nsp, (int, float)) and isinstance(lp, (int, float)):
            return nsp > _NO_SPEECH_PROB and lp < _LOW_LOGPROB
    except Exception:
        _swallowed()
    return False


def _log_stt(text, conf, seconds, audio_sec, dropped):
    """Her ses tanıma sonucunu logs/events.jsonl'e yazar: yanlış anlamaları sonradan ölçmek için."""
    try:
        from core.jarvis_log import log_event
        log_event(
            "stt", text=text, dropped=dropped, avg_logprob=(conf or {}).get("avg_logprob"),
            no_speech=(conf or {}).get("no_speech"), stt_sec=round(seconds, 2), audio_sec=round(audio_sec, 2),
        )
    except Exception:
        _swallowed()


def _observe_laughter(seg, text, dropped):
    """Gülme algısı (K2, gölge mod): bayrak açıksa ARKA PLANDA puanlar ve loglar; dinlemeyi geciktirmez,
    davranışı değiştirmez. Whisper'ın attığı ("Altyazı M.K.") parçalar en değerli örneklerdir."""
    try:
        from perception import laughter
        laughter.observe(seg, SAMPLE_RATE, text=text, dropped=dropped)
    except ImportError:
        _swallowed()


def _looks_incomplete(text: str) -> bool:
    if not text:
        return False
    s = text.strip()
    if s.endswith(("...", "…", ",", ";", ":", "-")):
        return True
    norm = _norm_tr(s).rstrip(".,!?… ")
    if not norm:
        return False
    for conn in TRAILING_CONNECTORS:
        if norm == conn or norm.endswith(" " + conn):
            return True
    return False


def extract_wake_command(text):
    norm = _norm_tr(text)
    for alias in WAKE_ALIASES:
        match = re.search(rf"(?<!\w){re.escape(alias)}(?:['’]\w+)?(?!\w)", norm)
        if match:
            after = text[match.end():].lstrip(" ,.:;!?-")
            return True, after.strip()
    return False, ""


def _float32_to_wav_bytes(audio_float32, sample_rate=SAMPLE_RATE):
    peak = float(np.max(np.abs(audio_float32))) if len(audio_float32) else 0.0
    if 0.004 < peak < 0.75:
        audio_float32 = audio_float32 * (0.75 / peak)
    pcm16 = np.clip(audio_float32 * 32767.0, -32768, 32767).astype(np.int16)

    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm16.tobytes())
    buf.seek(0)
    return buf.getvalue()


class _LocalHedge:
    """Private speculative local decode overlapping one cloud request.

    It never publishes timing or confidence; only the owning transcription consumes it.
    """

    def __init__(self, listener, audio, prompt, local_only, grace_sec, mic_gen=None):
        self._listener = listener
        self._audio = audio
        self._prompt = prompt
        self._local_only = local_only
        self._grace_sec = max(0.0, float(grace_sec))
        self._mic_gen = mic_gen
        self._gate = threading.Event()
        self._cancel = False
        self._done = threading.Event()
        self._value = None
        self.started = time.monotonic()
        self.elapsed_ms = 0.0
        self.decode_started = None
        self.decode_ended = None
        self.failed = False
        threading.Thread(target=self._run, daemon=True, name="voice-stt-hedge").start()

    def _run(self):
        self._gate.wait(self._grace_sec)
        if self._cancel or self._listener._hedge_aborted(self._mic_gen):
            self._done.set()
            self._listener._clear_hedge(self)
            return
        decode_started = time.monotonic()
        self.decode_started = decode_started
        try:
            value = self._listener._decode_local(
                self._audio,
                self._prompt,
                local_only=self._local_only,
            )
            if self._cancel or self._listener._hedge_aborted(self._mic_gen):
                value = None
            self._value = value
        except (ImportError, OSError, ValueError, RuntimeError):
            self.failed = True
            self._value = None
        finally:
            decode_ended = time.monotonic()
            self.decode_ended = decode_ended
            self.elapsed_ms = round((decode_ended - decode_started) * 1000.0, 1)
            self._done.set()
            self._listener._clear_hedge(self)

    def cancel(self):
        self._cancel = True
        self._gate.set()

    def release(self):
        self._gate.set()

    def done(self):
        return self._done.is_set()

    def result(self):
        self._done.wait()
        return self._value


class JarvisListener:
    def __init__(
        self,
        model_size="small",
        device="cpu",
        compute_type="int8",
        groq_api_key=None,
        groq_model=None,
    ):
        self.model_size = model_size
        self.device = device
        self.compute_type = compute_type
        self.groq_api_key = groq_api_key or GROQ_API_KEY
        self.groq_model = groq_model or GROQ_WHISPER_MODEL
        self._local_model = None
        self._preview = None
        self._preview_inflight = []
        self._settled = None
        self._hedge = None
        self._hedge_lock = threading.Lock()
        self._local_overlap = os.getenv("JARVIS_LOCAL_OVERLAP", "1") != "0"
        self._model_lock = threading.Lock()
        self._prewarm_lock = threading.Lock()
        self._prewarm_started = False
        self._prewarm_thread = None
        self._prewarm_event = threading.Event()
        self._groq_circuit_lock = threading.Lock()
        self._groq_circuit_until = 0.0
        self._groq_probe_inflight = False
        self._groq_worker_lock = threading.Lock()
        self._groq_worker = None
        self._groq_deadline = GROQ_STT_DEADLINE_SEC
        self.last_stt_timing = {}

        self.ambient_rms = 0.003
        self.speech_threshold = 0.0065
        self._stop_event = threading.Event()
        self._frame_q = queue.Queue(maxsize=250)
        self._stream = None
        self._stream_lock = threading.Lock()
        self._active_mic_gen = None
        self._capture_gen = None
        self._pending_capture_gen = None
        self._stream_gen = None
        self._queue_gen = None
        self._settled_gen = None
        self._http = httpx.Client(timeout=httpx.Timeout(
            GROQ_READ_TIMEOUT_SEC,
            connect=GROQ_CONNECT_TIMEOUT_SEC,
            write=GROQ_WRITE_TIMEOUT_SEC,
            pool=GROQ_POOL_TIMEOUT_SEC,
        ))
        self._user_speaking = False
        # Son çevirinin güven özeti ({'avg_logprob','no_speech'}); düşük güvenli komutlarda teyit için kullanılır.
        self.last_confidence = None
        # CT1 B4 ölçümü (son yakalama): kısma ipucu anı / barge tetik anı (monotonic; yoksa None).
        self.barge_hint_at = None
        self.barge_at = None
        # Oturumun barge çarpanı (kulaklık 1.5 / hoparlör 3.0); ses modu seçilince dialog_loop yazar.
        self.barge_multiplier = None
        # Lucy'nin o an söylediği metin (hoparlör kipinde tetiksiz kısık sözün kendi yankısı mı diye bakılır); dialog_loop.
        self.echo_text_fn = None   # () -> (çalan cümleler, son söz metni); yalnız hoparlör kipinde
        self._last_seg_untriggered = False
        self._cand_echo = ([], "")
        # Mikrofon giriş düzeyi: son kabul edilmiş sözün kısa Türkçe notu ve önceki sözlerin dBFS geçmişi (ses saklanmaz).
        self.last_voice_level = None
        self._voice_level_tracker = input_level.VoiceLevelTracker()
        # Son dinlemenin Anlama'ya gidecek duyma ipucu (tetiksiz kısık söz; yoksa None).
        self.last_hearing_hint = None
        # STT prompt'una eklenecek bağlam (varsayılan: ön plandaki pencere başlığı).
        self.prompt_hint_fn = default_context_hint
        # Smart_endpoint devam yakalaması sırasında STT prompt'u kapatılır (Whisper ipucu parçasını söz sanmasın).
        self._suppress_prompt = False

        if self.groq_api_key:
            print(f"Ses tanıma hazır (Groq {self.groq_model}).")
            self._start_prewarm()
        else:
            self._get_local_model()

    def _ensure_stream(self):
        with self._stream_lock:
            if self._stop_event.is_set() or mic_switch.is_off():   # switch off: the device is never opened
                return
            stream_gen = _mic_generation()
            if self._stream is not None and self._stream.active:
                current_gen = getattr(self, "_stream_gen", None)
                if current_gen is None or current_gen == stream_gen:
                    return
                try:
                    self._stream.stop()
                    self._stream.close()
                except Exception:  # noqa: BLE001 - a stale stream close must never block a mic reopen
                    _swallowed()
                self._stream = None
                self._stream_gen = None
                self._drain_old_frames(keep_last=0)
                self._queue_gen = stream_gen
                self._reset_voice_level_reference()
            if self._stream is None and self._deaf_active and time.monotonic() < self._deaf_next_at:
                return   # the device is gone: no tight reopen loop, the back-off in `_check_deaf` paces the attempts
            if self._stream is not None:
                try:
                    self._stream.close()
                except Exception:
                    _swallowed()
                self._stream = None
                self._stream_gen = None
                self._reset_voice_level_reference()

            def callback(indata, frames, time_info, status):
                if mic_switch.is_off() or _mic_generation() != stream_gen:
                    return
                self._last_frame_at = time.monotonic()   # slice 6h: proof the device still delivers
                frame = indata[:, 0].copy()
                if self._frame_q.full():
                    try:
                        self._frame_q.get_nowait()
                    except queue.Empty:
                        _swallowed()
                try:
                    self._frame_q.put_nowait(frame)
                except queue.Full:
                    _swallowed()

            self._last_frame_at = time.monotonic()   # a fresh stream gets its DEAF_SEC of grace
            try:
                self._stream = sd.InputStream(
                    samplerate=SAMPLE_RATE,
                    channels=1,
                    dtype="float32",
                    blocksize=FRAME_SAMPLES,
                    callback=callback,
                )
                self._stream.start()
                self._stream_gen = stream_gen
                self._reset_voice_level_reference()
            except Exception as exc:  # noqa: BLE001 - no input device right now (unplugged, resuming): not a crash
                self._stream = None
                self._stream_gen = None
                self._reset_voice_level_reference()
                self._deaf_attempt(f"{type(exc).__name__}: {str(exc)[:100]}")

    # ---- slice 6h: a device that stops delivering frames (sleep/resume, unplugged, default device changed) is reopened
    _last_frame_at = None   # class defaults: tests build the listener without __init__
    _deaf_active = False    # an episode of "no frames although the switch is on" is open
    _deaf_attempts = 0
    _deaf_next_at = 0.0
    _active_mic_gen = None
    _capture_gen = None
    _pending_capture_gen = None
    _stream_gen = None
    _queue_gen = None
    _preview_inflight = None
    _settled_gen = None
    last_voice_level = None
    _voice_level_tracker = None

    def _deaf_attempt(self, detail: str) -> None:
        """One reopen attempt was made (it opened, or it failed): back the next one off, log the episode's start ONCE,
        and tell the pages only when the trouble keeps going (`DEAF_REPORT_AFTER` attempts)."""
        self._deaf_attempts += 1
        n = self._deaf_attempts
        self._deaf_next_at = time.monotonic() + min(DEAF_RETRY_MAX_SEC, DEAF_SEC * (2 ** min(n, 6)))
        if not self._deaf_active:
            self._deaf_active = True
            _dev_log("warning", f"mikrofon cihazı ses vermiyor ({detail}); akış yeniden açılıyor, olmazsa aralıklarla denenecek")
        if n >= DEAF_REPORT_AFTER:
            mic_switch.device_report(False, detail, n)

    def _check_deaf(self) -> None:
        """Mic switch ON, not stopped, yet no frame for DEAF_SEC: reopen on the CURRENT default input device. Switch OFF
        = the device stays released and nothing reopens it."""
        if self._stop_event.is_set() or mic_switch.is_off():
            return
        last = self._last_frame_at
        if last is None:
            return
        now = time.monotonic()
        if now - last < DEAF_SEC or now < self._deaf_next_at:
            return
        try:
            self._reopen_stream()
            if self._stream is not None:   # (a failed open was already counted by `_ensure_stream`)
                self._deaf_attempt("kare gelmiyordu; akış yeniden açıldı")
        except Exception as exc:  # noqa: BLE001 - the capture loop must go on; the next attempt comes later
            self._deaf_attempt(f"{type(exc).__name__}: {str(exc)[:100]}")

    def _reopen_stream(self) -> None:
        with self._stream_lock:
            old, self._stream = self._stream, None
        closed = True
        if old is not None:
            box: list = []

            def _close():
                try:
                    old.abort()
                except Exception:  # noqa: BLE001 - a device/PortAudio hiccup must never stop the capture loop
                    _swallowed()
                try:
                    old.close()
                except Exception:  # noqa: BLE001 - a device/PortAudio hiccup must never stop the capture loop
                    _swallowed()
                box.append(1)

            th = threading.Thread(target=_close, name="mic-close", daemon=True)
            th.start()
            th.join(CLOSE_WAIT_SEC)
            closed = bool(box)
        if closed:
            try:   # PortAudio caches the device list at start: re-read it so the CURRENT default input is used
                sd._terminate()
                sd._initialize()
            except Exception:  # noqa: BLE001 - a device/PortAudio hiccup must never stop the capture loop
                _swallowed()
        self._drain_old_frames(keep_last=0)
        self._reset_voice_level_reference()
        self._ensure_stream()

    def _note_heard(self) -> None:
        """A frame arrived while an episode was open: back to normal (logged once)."""
        if self._deaf_active:
            self._deaf_active, self._deaf_attempts, self._deaf_next_at = False, 0, 0.0
            _dev_log("info", "mikrofon yeniden ses veriyor")
            mic_switch.device_report(True)

    def _release_stream(self):
        """Mic switch off: close the input device (so another app, e.g. a dictation tool, can have it) and drop every
        queued frame (nothing recorded before the switch is heard later)."""
        with self._stream_lock:
            if self._stream is not None:
                try:
                    self._stream.stop()
                    self._stream.close()
                except Exception:  # noqa: BLE001 - a device/PortAudio hiccup must never stop the capture loop
                    _swallowed()
                self._stream = None
            self._stream_gen = None
        self._drain_old_frames(keep_last=0)
        self._queue_gen = _mic_generation()
        self._user_speaking = False
        self._reset_voice_level_reference()

    def _wait_mic_off(self, timeout, abort_event, wake_event):
        """`listen_once` while the mic switch is off: hear nothing, hold the device free, return None (= "nothing heard")
        on the caller's own terms: its timeout, its abort/wake events, the switch turning on. A caller with no timeout
        polls again after a short engineering slice."""
        self._release_stream()
        self.last_confidence = None
        self.last_hearing_hint = None
        self._reset_voice_level_reference()
        limit = 0.5 if timeout is None else max(0.0, float(timeout))
        t0 = time.monotonic()
        while not self._stop_event.is_set() and mic_switch.is_off():
            liveness.beat("voice")
            if abort_event is not None and abort_event.is_set():
                break
            if wake_event is not None and wake_event.is_set():
                break
            if time.monotonic() - t0 >= limit:
                break
            time.sleep(0.05)
        return None

    def _drain_old_frames(self, keep_last=4):
        items = []
        while True:
            try:
                items.append(self._frame_q.get_nowait())
            except queue.Empty:
                break
        if keep_last > 0 and items:
            for item in items[-keep_last:]:
                try:
                    self._frame_q.put_nowait(item)
                except queue.Full:
                    break

    def _has_queued_voice(self):
        with self._frame_q.mutex:
            frames = list(self._frame_q.queue)
        hits = sum(
            1 for f in frames
            if float(np.sqrt(np.mean(f ** 2))) >= self.speech_threshold
        )
        return hits >= 2

    def _local_model_cached(self, model_size=None):
        size = model_size or getattr(self, "model_size", "small")
        try:
            from faster_whisper.utils import download_model
            download_model(size, local_files_only=True)
            return True
        except (ImportError, OSError, ValueError, RuntimeError):
            _swallowed()
            return False

    def _start_prewarm(self):
        if not getattr(self, "groq_api_key", None):
            return False
        lock = getattr(self, "_prewarm_lock", None)
        if lock is None:
            lock = self._prewarm_lock = threading.Lock()
        with lock:
            if getattr(self, "_prewarm_started", False):
                return False
            self._prewarm_started = True
            if getattr(self, "_prewarm_event", None) is None:
                self._prewarm_event = threading.Event()

            def run():
                started = time.monotonic()
                try:
                    if self._local_model_cached(getattr(self, "model_size", "small")):
                        self._get_local_model(local_only=True, prime=True)
                        self._prewarm_elapsed_ms = (time.monotonic() - started) * 1000.0
                except (ImportError, OSError, ValueError, RuntimeError):
                    _swallowed()
                finally:
                    self._prewarm_event.set()

            thread = threading.Thread(target=run, daemon=True, name="voice-prewarm")
            self._prewarm_thread = thread
            thread.start()
            return True

    def _get_local_model(self, local_only=False, prime=False):
        model = getattr(self, "_local_model", None)
        if model is not None:
            return model
        lock = getattr(self, "_model_lock", None)
        if lock is None:
            lock = self._model_lock = threading.Lock()
        with lock:
            model = getattr(self, "_local_model", None)
            if model is not None:
                return model
            from faster_whisper import WhisperModel
            size = getattr(self, "model_size", "small")
            device = getattr(self, "device", "cpu")
            compute_type = getattr(self, "compute_type", "int8")
            use_local_only = bool(local_only or getattr(self, "groq_api_key", None))
            print(f"Yerel ses tanıma modeli yükleniyor ({size})...")
            started = time.monotonic()
            kwargs = {
                "device": device,
                "compute_type": compute_type,
                "cpu_threads": 6 if getattr(self, "_local_overlap", False) and device == "cpu" else 0,
            }
            if use_local_only:
                kwargs["local_files_only"] = True
            model = WhisperModel(size, **kwargs)
            self._local_model_load_ms = (time.monotonic() - started) * 1000.0
            if prime:
                prime_started = time.monotonic()
                try:
                    silence = np.zeros(int(SAMPLE_RATE * LOCAL_PREWARM_SILENCE_SEC), dtype=np.float32)
                    segments, _ = model.transcribe(
                        silence,
                        language="tr",
                        vad_filter=False,
                        condition_on_previous_text=False,
                        beam_size=1,
                        initial_prompt="",
                    )
                    list(segments)
                except (ImportError, OSError, ValueError, RuntimeError):
                    _swallowed()
                finally:
                    self._prewarm_prime_ms = (time.monotonic() - prime_started) * 1000.0
            self._local_model = model
            print("Yerel ses tanıma hazır.")
        return self._local_model

    def _is_confident_soft(self, text: str) -> bool:
        """'Merhaba' gibi kısa ama gerçek olabilecek sözleri, Whisper emin duyduysa halüsinasyon sayma."""
        if _norm_hall(text) not in {_norm_hall(x) for x in SOFT_HALLUCINATIONS}:
            return False
        conf = self.last_confidence or {}
        lp, nsp = conf.get("avg_logprob"), conf.get("no_speech")
        return lp is not None and lp > -0.55 and (nsp or 0.0) < 0.25

    def is_user_speaking(self) -> bool:
        """Mikrofon şu an kullanıcı konuşması yakaladıysa True (konuşma bitince/ses kesilince False)."""
        return self._user_speaking

    def _echo_snapshot(self):
        """Lucy'nin o an ÇALAN cümle(ler)i ve son söz metni (yankı süzgeci için; aday söz sürerken toplanır)."""
        fn = getattr(self, "echo_text_fn", None)
        if not callable(fn):
            return None
        try:
            playing, recent = fn()
            return [str(x) for x in (playing or []) if x], str(recent or "")
        except (AttributeError, TypeError, ValueError, RuntimeError):
            return None

    def barge_elapsed_ms(self):
        """CT1 B4: son yakalamadaki ilk ses ipucu (yoksa tetik) anından bu yana geçen ms; ikisi de yoksa None."""
        onset = getattr(self, "barge_hint_at", None) or getattr(self, "barge_at", None)
        if onset is None:
            return None
        return max(0.0, (time.monotonic() - onset) * 1000.0)

    def _build_prompt(self) -> str:
        """STT prompt'unu kurar: sabit adlar (WHISPER_PROMPT) ve varsa `prompt_hint_fn` bağlamı.
        Smart_endpoint devam yakalamasında `_suppress_prompt` açıkken boş döner ve `_last_hint`'i temizler;
        böylece Whisper devam parçasında ipucu adlarını söz olarak uydurmaz. İlk segmentin prompt'u değişmez."""
        if getattr(self, "_suppress_prompt", False):
            self._last_hint = ""
            return ""
        hint = ""
        fn = self.prompt_hint_fn
        if fn is not None:
            try:
                hint = (fn() or "").strip()
            except Exception:
                hint = ""
        self._last_hint = hint   # the changing part of the prompt: a transcript that only repeats it is an echo
        if not hint:
            return WHISPER_PROMPT
        return f"{WHISPER_PROMPT} {hint}"[:400]

    def _groq_request(self, audio, prompt, mic_gen=None):
        """Run one bounded HTTP request in a daemon worker; never mutates listener state."""
        mic_gen = self._resolve_mic_gen(mic_gen)
        box = {}
        worker_lock = getattr(self, "_groq_worker_lock", None)
        if worker_lock is None:
            worker_lock = self._groq_worker_lock = threading.Lock()

        def run():
            current = threading.current_thread()
            try:
                if self._mic_stale(mic_gen):
                    box["out"] = ("muted",)
                    return
                wav_bytes = _float32_to_wav_bytes(audio)
                if self._mic_stale(mic_gen):
                    box["out"] = ("muted",)
                    return
                resp = self._http.post(
                    GROQ_STT_URL,
                    headers={"Authorization": f"Bearer {self.groq_api_key}"},
                    files={"file": ("speech.wav", wav_bytes, "audio/wav")},
                    data={
                        "model": self.groq_model,
                        "language": "tr",
                        "prompt": prompt,
                        "temperature": "0",
                        "response_format": "verbose_json",
                    },
                )
                if self._mic_stale(mic_gen):
                    box["out"] = ("muted",)
                    return
                if resp.status_code != 200:
                    retry = resp.headers.get("retry-after") if resp.status_code == 429 else None
                    box["out"] = ("http", int(resp.status_code), _retry_after_seconds(retry))
                    return
                payload = resp.json()
                segs = payload.get("segments") or []
                conf = _summarize_confidence(segs)
                if segs:
                    good = [s for s in segs if not _segment_is_noise(s)]
                    if not good:
                        text = ""
                    elif len(good) != len(segs):
                        text = " ".join((s.get("text") or "").strip() for s in good).strip()
                    else:
                        text = (payload.get("text") or "").strip()
                else:
                    text = (payload.get("text") or "").strip()
                if self._mic_stale(mic_gen):
                    box["out"] = ("muted",)
                    return
                box["out"] = ("ok", text, conf)
            except Exception as error:
                box["out"] = ("error", _safe_groq_error(error))
            finally:
                with worker_lock:
                    if getattr(self, "_groq_worker", None) is current:
                        self._groq_worker = None

        with worker_lock:
            active = getattr(self, "_groq_worker", None)
            if active is not None and active.is_alive():
                return ("inflight",)
            self._groq_worker = None
            if self._mic_stale(mic_gen):
                return ("muted",)
            worker = threading.Thread(target=run, daemon=True, name="stt-groq")
            self._groq_worker = worker
            try:
                worker.start()
            except RuntimeError as error:
                self._groq_worker = None
                return ("error", _safe_groq_error(error))
        worker.join(max(0.0, float(getattr(self, "_groq_deadline", GROQ_STT_DEADLINE_SEC))))
        if worker.is_alive():
            return ("timeout",)
        if self._mic_stale(mic_gen):
            return ("muted",)
        return box.get("out", ("error", "istek hatası"))

    def _close_groq_circuit(self):
        lock = getattr(self, "_groq_circuit_lock", None)
        if lock is None:
            self._groq_circuit_until = 0.0
            return
        with lock:
            self._groq_circuit_until = 0.0

    def _open_groq_circuit(self, delay):
        delay = max(0.0, min(GROQ_CIRCUIT_MAX_SEC, float(delay)))
        lock = getattr(self, "_groq_circuit_lock", None)
        if lock is None:
            self._groq_circuit_until = time.monotonic() + delay
            return
        with lock:
            self._groq_circuit_until = time.monotonic() + delay

    def _transcribe_audio(self, audio, mic_gen=None):
        mic_gen = self._resolve_mic_gen(mic_gen)
        self.last_confidence = None
        self._stt_started_at = None
        self._stt_ended_at = None
        if self._mic_stale(mic_gen):   # switched off while a segment was being cut: it is never sent to STT
            self.last_stt_timing = {"route": "muted", "total_ms": 0.0, "muted": True}
            return ""
        prompt = self._build_prompt()
        started = time.monotonic()
        timing = {}
        actual_start = None
        actual_end = None
        hedge = None

        def finish(text, route):
            timing["route"] = route
            timing["total_ms"] = round((time.monotonic() - started) * 1000.0, 1)
            self.last_stt_timing = timing
            self._stt_started_at = actual_start
            self._stt_ended_at = actual_end
            return text

        if self.groq_api_key:
            circuit_until = getattr(self, "_groq_circuit_until", 0.0)
            now = time.monotonic()
            skip_cloud = circuit_until > now
            probe_acquired = False
            if skip_cloud:
                timing["circuit_open"] = True
            elif circuit_until > 0.0:
                lock = getattr(self, "_groq_circuit_lock", None)
                if lock is None:
                    lock = self._groq_circuit_lock = threading.Lock()
                with lock:
                    if getattr(self, "_groq_probe_inflight", False):
                        skip_cloud = True
                        timing["circuit_open"] = True
                    else:
                        self._groq_probe_inflight = True
                        probe_acquired = True
                timing["probe"] = probe_acquired
            if not skip_cloud:
                if self._mic_stale(mic_gen):
                    if probe_acquired:
                        with self._groq_circuit_lock:
                            self._groq_probe_inflight = False
                    self.last_confidence = None
                    timing["muted"] = True
                    return finish("", "muted")
                hedge = self._start_local_hedge(audio, prompt, True, mic_gen)
                cloud_started = time.monotonic()
                try:
                    outcome = self._groq_request(audio, prompt, mic_gen)
                except (httpx.HTTPError, OSError, RuntimeError, ValueError) as error:
                    outcome = ("error", _safe_groq_error(error))
                except BaseException:
                    if hedge is not None:
                        hedge.cancel()
                    raise
                cloud_ended = time.monotonic()
                timing["cloud_ms"] = round((cloud_ended - cloud_started) * 1000.0, 1)
                if hedge is not None:
                    if self._mic_stale(mic_gen) or outcome[0] in ("ok", "muted"):
                        hedge.cancel()
                    else:
                        hedge.release()
                failed_delay = GROQ_RATE_LIMIT_DEFAULT_SEC
                if self._mic_stale(mic_gen) or outcome[0] == "muted":
                    if hedge is not None:
                        hedge.cancel()
                    if probe_acquired:
                        with self._groq_circuit_lock:
                            self._groq_probe_inflight = False
                    self.last_confidence = None
                    timing["muted"] = True
                    return finish("", "muted")
                if outcome[0] == "ok":
                    if self._mic_stale(mic_gen):
                        if hedge is not None:
                            hedge.cancel()
                        if probe_acquired:
                            with self._groq_circuit_lock:
                                self._groq_probe_inflight = False
                        self.last_confidence = None
                        timing["muted"] = True
                        return finish("", "muted")
                    self.last_confidence = outcome[2]
                    self._close_groq_circuit()
                    if probe_acquired:
                        with self._groq_circuit_lock:
                            self._groq_probe_inflight = False
                    actual_start, actual_end = cloud_started, cloud_ended
                    return finish(outcome[1], "groq")
                if probe_acquired:
                    with self._groq_circuit_lock:
                        self._groq_probe_inflight = False
                if outcome[0] == "http":
                    status = outcome[1]
                    if status == 429:
                        failed_delay = outcome[2]
                        print("\nSES UYARISI (Groq) > Groq HTTP 429")
                    else:
                        print(f"\nSES UYARISI (Groq) > Groq HTTP {status}")
                else:
                    if outcome[0] == "timeout":
                        label = "zaman aşımı"
                    elif outcome[0] == "inflight":
                        label = "önceki istek hâlâ sürüyor"
                        timing["in_flight"] = True
                    else:
                        label = outcome[1]
                    print(f"\nSES UYARISI (Groq) > {label}")
                if outcome[0] == "http" and outcome[1] == 429:
                    self._open_groq_circuit(failed_delay)
                    timing["circuit_opened"] = True
                    if probe_acquired:
                        timing["circuit_reopened"] = True
                elif probe_acquired:
                    self._open_groq_circuit(failed_delay)
                    timing["circuit_reopened"] = True
                elif outcome[0] == "timeout":
                    timing["timeout"] = True

        if self._mic_stale(mic_gen):
            self.last_confidence = None
            if hedge is not None:
                hedge.cancel()
            timing["muted"] = True
            return finish("", "muted")
        if (hedge is None and getattr(self, "_local_overlap", False)
                and getattr(self, "_local_model", None) is not None and self._hedge_aborted(mic_gen)):
            self.last_confidence = None
            timing["hedge_discarded"] = True
            return finish("", "local")
        local_started = time.monotonic()
        local_only = bool(getattr(self, "groq_api_key", None))
        if hedge is not None:
            if self._hedge_aborted(mic_gen):
                self.last_confidence = None
                if self._mic_stale(mic_gen):
                    hedge.cancel()
                    timing["muted"] = True
                    return finish("", "muted")
                timing["hedge_discarded"] = True
                return finish("", "local")
            decoded = hedge.result()
            if self._hedge_aborted(mic_gen):
                self.last_confidence = None
                if self._mic_stale(mic_gen):
                    hedge.cancel()
                    timing["muted"] = True
                    return finish("", "muted")
                timing["hedge_discarded"] = True
                return finish("", "local")
            timing["hedge"] = True
            timing["local_decode_ms"] = round(float(getattr(hedge, "elapsed_ms", 0.0) or 0.0), 1)
            if decoded is None:
                self.last_confidence = None
                if self._mic_stale(mic_gen):
                    timing["muted"] = True
                    return finish("", "muted")
                if getattr(hedge, "failed", False):
                    timing["local_unavailable"] = True
                    print("\nSES UYARISI (Yerel) > yerel ses modeli kullanılamıyor")
                else:
                    timing["hedge_discarded"] = True
                return finish("", "local")
            if self._mic_stale(mic_gen):
                self.last_confidence = None
                hedge.cancel()
                timing["muted"] = True
                return finish("", "muted")
            actual_start = getattr(hedge, "decode_started", None)
            actual_end = getattr(hedge, "decode_ended", None)
            self.last_confidence = decoded[1]
            return finish(decoded[0], "local")
        try:
            self._get_local_model(local_only=local_only)
            timing["local_load_ms"] = round((time.monotonic() - local_started) * 1000.0, 1)
            if self._mic_stale(mic_gen):
                self.last_confidence = None
                timing["muted"] = True
                return finish("", "muted")
            decode_started = time.monotonic()
            text, confidence = self._decode_local(audio, prompt, local_only=local_only)
            decode_ended = time.monotonic()
            timing["local_decode_ms"] = round((decode_ended - decode_started) * 1000.0, 1)
        except (ImportError, OSError, ValueError, RuntimeError):
            self.last_confidence = None
            if self._mic_stale(mic_gen):
                timing["muted"] = True
                return finish("", "muted")
            timing["local_unavailable"] = True
            print("\nSES UYARISI (Yerel) > yerel ses modeli kullanılamıyor")
            return finish("", "local")
        if self._mic_stale(mic_gen):
            self.last_confidence = None
            timing["muted"] = True
            return finish("", "muted")
        actual_start, actual_end = decode_started, decode_ended
        self.last_confidence = confidence
        return finish(text, "local")

    def _mic_stale(self, mic_gen=None) -> bool:
        if mic_switch.is_off():
            return True
        return mic_gen is not None and _mic_generation() != mic_gen

    def _resolve_mic_gen(self, mic_gen=None, *, prefer_capture=False):
        if mic_gen is not None:
            return mic_gen
        if prefer_capture:
            gen = getattr(self, "_capture_gen", None)
            if gen is not None:
                return gen
        gen = getattr(self, "_active_mic_gen", None)
        if gen is not None:
            return gen
        return _mic_generation()

    def _hedge_aborted(self, mic_gen=None):
        if mic_gen is None:
            mic_gen = getattr(self, "_active_mic_gen", None)
        if self._mic_stale(mic_gen):
            return True
        stop = getattr(self, "_stop_event", None)
        if stop is not None and stop.is_set():
            return True
        return bool(getattr(self, "_user_speaking", False))

    def _clear_hedge(self, hedge):
        lock = getattr(self, "_hedge_lock", None)
        if lock is None:
            return
        with lock:
            if getattr(self, "_hedge", None) is hedge:
                self._hedge = None

    def _start_local_hedge(self, audio, prompt, local_only, mic_gen=None):
        if not getattr(self, "_local_overlap", False):
            return None
        if getattr(self, "_local_model", None) is None:
            return None
        mic_gen = self._resolve_mic_gen(mic_gen)
        if self._hedge_aborted(mic_gen):
            return None
        deadline = getattr(self, "_groq_deadline", GROQ_STT_DEADLINE_SEC)
        try:
            deadline = float(deadline)
        except (TypeError, ValueError):
            deadline = GROQ_STT_DEADLINE_SEC
        # Observed median local decode is 0.53 s; a short 15 ms gate still paid CPU cost on almost every
        # normal cloud success. Scale the delay with the request deadline and cap it below that median.
        grace = min(0.9, max(0.0, deadline * 0.25))
        lock = getattr(self, "_hedge_lock", None)
        if lock is None:
            lock = threading.Lock()
            self._hedge_lock = lock
        with lock:
            active = getattr(self, "_hedge", None)
            if active is not None and callable(getattr(active, "done", None)) and not active.done():
                return None
            if self._preview_busy():
                return None
            hedge = _LocalHedge(self, audio, prompt, local_only, grace, mic_gen)
            self._hedge = hedge
            return hedge

    def _clear_audio_state(self):
        self._settled = None
        self._settled_gen = None
        self._preview = None
        workers = getattr(self, "_preview_inflight", None)
        if isinstance(workers, list):
            workers[:] = [
                worker for worker in workers
                if callable(getattr(worker, "done", None)) and not worker.done()
            ]

    def _voice_level_state(self):
        tracker = getattr(self, "_voice_level_tracker", None)
        if tracker is None or not callable(getattr(tracker, "measure_and_record", None)) \
                or not callable(getattr(tracker, "reset", None)):
            tracker = input_level.VoiceLevelTracker()
            self._voice_level_tracker = tracker
        return tracker

    def _reset_voice_level_reference(self):
        self.last_voice_level = None
        self._voice_level_state().reset()

    def _update_voice_level(self, audio_parts, *, learn=True, mic_gen=None):
        if mic_switch.is_off():
            self._reset_voice_level_reference()
            return None
        if mic_gen is not None and self._mic_stale(mic_gen):
            self._reset_voice_level_reference()
            return None
        tracker = self._voice_level_state()
        result = tracker.measure_and_record(
            audio_parts,
            ambient_rms=getattr(self, "ambient_rms", 0.003),
            speech_threshold=getattr(self, "speech_threshold", 0.0065),
            learn=bool(learn),
        )
        if result is None:
            self.last_voice_level = None
            return None
        self.last_voice_level = result.text
        return result

    def _drop_stale_audio(self, *, clear_confidence=True, clear_hearing_hint=False, release_first=False):
        if release_first:
            self._release_stream()
        if clear_confidence:
            self.last_confidence = None
        if clear_hearing_hint:
            self.last_hearing_hint = None
        self._clear_audio_state()
        if not release_first:
            self._release_stream()
        self._reset_voice_level_reference()

    def _preview_busy(self):
        preview = getattr(self, "_preview", None)
        done = getattr(preview, "done", None)
        return preview is not None and callable(done) and not done()

    def _track_preview(self, preview):
        workers = getattr(self, "_preview_inflight", None)
        if not isinstance(workers, list):
            workers = self._preview_inflight = []
        workers[:] = [
            worker for worker in workers
            if callable(getattr(worker, "done", None)) and not worker.done()
        ]
        workers.append(preview)
        self._preview = preview

    def _finish_segment(self, audio, mic_gen=None):
        settled, self._settled = self._settled, None
        settled_gen, self._settled_gen = getattr(self, "_settled_gen", None), None
        if mic_gen is None:
            mic_gen = self._resolve_mic_gen(prefer_capture=True)
        self.last_confidence = None
        self._stt_started_at = None
        self._stt_ended_at = None
        if settled is None:
            if self._mic_stale(mic_gen):
                self._clear_audio_state()
                self.last_stt_timing = {"route": "muted", "total_ms": 0.0, "muted": True}
                return ""
            return self._transcribe_audio(audio)
        self._clear_audio_state()
        started = getattr(settled, "started", None)
        stop = getattr(self, "_stop_event", None)

        def stopped():
            return stop is not None and stop.is_set()

        def settled_total_ms():
            try:
                return round(max(0.0, (time.monotonic() - float(started)) * 1000.0), 1)
            except (TypeError, ValueError):
                return 0.0

        def muted_timing():
            timing = {"route": "muted", "total_ms": settled_total_ms(), "preview": True}
            if (self._mic_stale(mic_gen)
                    or (settled_gen is not None and self._mic_stale(settled_gen))):
                timing["muted"] = True
            if stopped():
                timing["stopped"] = True
            self.last_stt_timing = timing

        if self._mic_stale(mic_gen) or (settled_gen is not None and self._mic_stale(settled_gen)) or stopped():
            self.last_confidence = None
            muted_timing()
            return ""
        decoded = settled.result()
        if self._mic_stale(mic_gen) or (settled_gen is not None and self._mic_stale(settled_gen)) or stopped():
            self.last_confidence = None
            muted_timing()
            return ""
        if decoded is None:
            if settled_gen is not None and self._mic_stale(settled_gen):
                self.last_confidence = None
                muted_timing()
                return ""
            return self._transcribe_audio(audio)
        elapsed = getattr(settled, "elapsed_ms", 0.0)
        try:
            local_decode_ms = round(max(0.0, float(elapsed)), 1)
        except (TypeError, ValueError):
            local_decode_ms = 0.0
        text, confidence = decoded
        if self._mic_stale(mic_gen) or (settled_gen is not None and self._mic_stale(settled_gen)):
            self.last_confidence = None
            muted_timing()
            return ""
        try:
            preview_start = float(started)
            preview_end = preview_start + max(0.0, float(elapsed)) / 1000.0
        except (TypeError, ValueError):
            pass
        else:
            self._stt_started_at = preview_start
            self._stt_ended_at = preview_end
        self.last_confidence = confidence
        self.last_stt_timing = {
            "route": "local",
            "total_ms": settled_total_ms(),
            "preview": True,
            "local_decode_ms": local_decode_ms,
        }
        return text

    def _decode_local(self, audio, prompt, local_only=False):
        model = self._get_local_model(local_only=local_only)
        segments, _ = model.transcribe(
            audio,
            language="tr",
            vad_filter=False,
            condition_on_previous_text=False,
            beam_size=5,
            initial_prompt=prompt,
        )
        seg_list = list(segments)
        text = " ".join(seg.text.strip() for seg in seg_list if not _segment_is_noise(seg)).strip()
        return text, _summarize_confidence(seg_list)

    def calibrate(self, duration=0.7):
        self._ensure_stream()
        self._drain_old_frames(keep_last=0)

        frames = []
        target_frames = max(5, int(duration * SAMPLE_RATE / FRAME_SAMPLES))
        deadline = time.monotonic() + duration + 1.0

        while len(frames) < target_frames and time.monotonic() < deadline and not self._stop_event.is_set():
            try:
                frames.append(self._frame_q.get(timeout=0.1))
            except queue.Empty:
                continue

        if frames:
            rms_vals = [float(np.sqrt(np.mean(f ** 2))) for f in frames]
            self.ambient_rms = float(np.median(rms_vals))
            self.speech_threshold = max(self.ambient_rms * 1.75, 0.0065)

        return self.ambient_rms, self.speech_threshold

    def _capture_segment(
        self,
        timeout=None,
        silence_duration=1.25,
        max_record_seconds=24.0,
        is_speaking_fn=None,
        on_speech_start=None,
        barge_in_multiplier=2.2,
        abort_event=None,
        wake_event=None,
        drain_before=True,
        drain_keep=4,
        on_voice_hint=None,
        is_ducked_fn=None,
        mic_gen=None,
    ):
        if mic_gen is None:
            pending = getattr(self, "_pending_capture_gen", None)
            if pending is not None:
                self._pending_capture_gen = None
                mic_gen = pending
            else:
                mic_gen = _mic_generation()
        self._capture_gen = mic_gen
        self._active_mic_gen = mic_gen
        queue_gen = getattr(self, "_queue_gen", None)
        if queue_gen is not None and queue_gen != mic_gen:
            self._drain_old_frames(keep_last=0)
        self._queue_gen = mic_gen
        if drain_before:
            self._drain_old_frames(keep_last=drain_keep)

        self._clear_audio_state()
        preview = None
        # Keep a 390 ms clause break in the Turkish fixture below the speculation threshold.
        pause_delay = 0.42
        circuit_open = getattr(self, "_groq_circuit_until", 0.0) > time.monotonic()
        overlap = getattr(self, "_local_overlap", False) and (not self.groq_api_key or circuit_open)
        if overlap and circuit_open and getattr(self, "_local_model", None) is None:
            cached = getattr(self, "_local_model_cached", None)
            if not callable(cached) or not cached(getattr(self, "model_size", "small")):
                overlap = False
        pre_roll = deque(maxlen=18)
        recorded = []
        triggered = False
        consecutive_speech = 0
        active_speech_frames = 0
        speech_start_time = 0.0
        last_voice_time = 0.0
        listen_start = time.monotonic()
        echo_guard_until = 0.0
        was_bot_speaking = False
        continue_threshold = max(self.ambient_rms * 1.25, self.speech_threshold * 0.55)
        # CT1 B4: Lucy konuşurken barge eşiğinin altında kalan ses kısma İPUCUdur (kesme değil; ADR-043: kelime yok).
        # İpucu eşiği = kısılınca geçerli olacak korunan eşik: kısmaya değen ses, kısılınca tetikleyebilecek sestir.
        # İki ayrı durum: `hint_on` = kısma istendi (konuşmacı kancası); `cand` = aday söz kaydı (ön tampon + kareler).
        ducked_threshold = self.speech_threshold * max(1.0, barge_in_multiplier * DUCK_ECHO_FACTOR)
        hint_on = False
        cand = False
        cand_frames = []
        cand_active = 0
        cand_start = 0.0
        hint_run = 0
        hint_last_voice = 0.0
        duck_at = None
        self.barge_hint_at = None
        self.barge_at = None
        self._last_seg_untriggered = False
        self._cand_echo = ([], "")
        cand_post = 0
        # Kulaklıkta yankı yok: kısma oturma beklemesi (gecikme bedeli) yalnız hoparlör kipinde (N3).
        settle_sec = DUCK_SETTLE_SEC if barge_in_multiplier > 1.8 else 0.0
        echo_playing, echo_recent = [], ""

        def _snap_echo():
            nonlocal echo_recent
            snap = self._echo_snapshot()
            if snap is None:
                return
            for cumle in snap[0]:
                if cumle not in echo_playing:
                    echo_playing.append(cumle)
            echo_recent = snap[1] or echo_recent

        def _hint(on):
            nonlocal hint_on
            hint_on = on
            if on_voice_hint is not None:
                try:
                    on_voice_hint(on)
                except (AttributeError, TypeError, ValueError, RuntimeError, OSError) as cb_err:
                    print(f"\nSES UYARISI (on_voice_hint) > {cb_err}")

        def _ducked():
            if is_ducked_fn is None:
                return False
            try:
                return bool(is_ducked_fn())
            except (AttributeError, TypeError, ValueError, RuntimeError, OSError):
                return False

        def _end_cand():
            """Aday söz söndü (tetik yok): kısma geri açılır; yeterince etkin karesi olan kısa sakin söz (ör. "sus")
            STT'ye gider — kararı Anlama verir (CT1 B4 I3). Öksürük gibi çok kısa ses kaybolur."""
            nonlocal cand, cand_frames, cand_active, cand_post, hint_run, duck_at
            if cand:
                _snap_echo()
            if hint_on:
                _hint(False)
            frames, active, post = cand_frames, cand_active, cand_post
            cand, cand_frames, cand_active, cand_post, hint_run, duck_at = False, [], 0, 0, 0, None
            self.barge_hint_at = None
            # Oturma süresindeki kareler süre sayılır ama yankı olmadığının kanıtı değildir: hoparlörde ses kısıldıktan
            # SONRA da süren etkin kare gerekir (N1). Kulaklıkta oturma yok → her kare kanıttır.
            if active < max(needed_frames, CAND_MIN_FRAMES) or post < CAND_POST_FRAMES or not frames:
                return None
            if self._mic_stale(mic_gen):
                return None
            audio = np.concatenate(frames).astype(np.float32)
            if len(audio) < int(SAMPLE_RATE * 0.35):
                return None
            self._last_voice_end = hint_last_voice
            self._capture_end_at = time.monotonic()
            self._last_seg_untriggered = True
            self._cand_echo = (list(echo_playing), echo_recent)
            barge_log("\n[BARGE-IN] kısık söz tetiksiz bitti; Anlama'ya gidiyor")
            return audio

        def _drop_stale_capture():
            self._drop_stale_audio(clear_confidence=False)
            return None

        needed_frames = 4
        try:
            while not self._stop_event.is_set():
                now = time.monotonic()
                liveness.beat("voice")

                if self._mic_stale(mic_gen):   # Eray switched the microphone off mid-listen: drop what was heard so far
                    return _drop_stale_capture()
                if not triggered:
                    if abort_event is not None and abort_event.is_set():
                        return None
                    if wake_event is not None and wake_event.is_set():
                        return None
                    # Aday söz sürerken yoklama zaman aşımı bekler (tetik ya da sönme belirler); bekleme tavanlı.
                    if timeout is not None and (now - listen_start) >= timeout:
                        if not cand:
                            if consecutive_speech <= 0 or (now - listen_start) >= timeout + needed_frames * FRAME_SAMPLES / SAMPLE_RATE:
                                return None
                        elif (now - hint_last_voice) >= HINT_RELEASE_SEC or (now - cand_start) >= HINT_MAX_SEC:
                            seg = _end_cand()
                            if self._mic_stale(mic_gen):
                                return _drop_stale_capture()
                            return seg

                try:
                    frame = self._frame_q.get(timeout=0.1)
                except queue.Empty:
                    self._check_deaf()   # slice 6h: no frame for DEAF_SEC with the switch on -> reopen the device
                    # Kare gelmiyorsa da (akış takıldı) sönmüş aday kapanır: kısma asılı kalmaz.
                    if cand and not triggered and (now - hint_last_voice) >= HINT_RELEASE_SEC:
                        seg = _end_cand()
                        if self._mic_stale(mic_gen):
                            return _drop_stale_capture()
                        if seg is not None:
                            return seg
                    continue
                if self._mic_stale(mic_gen):
                    return _drop_stale_capture()
                if self._deaf_active:
                    self._note_heard()   # slice 6h: frames flow again

                rms = float(np.sqrt(np.mean(frame ** 2)))
                bot_speaking = bool(is_speaking_fn and is_speaking_fn())
                if was_bot_speaking and not bot_speaking:
                    echo_guard_until = now + 0.25
                was_bot_speaking = bot_speaking

                guarded = bot_speaking or (now < echo_guard_until)
                # Kısılmış sesin yankısı düşüktür: korunan eşik yankı payına göre iner (CT1 B4) — ama kısma ses yoluna
                # (çıkış tamponu) oturana dek tam sesli yankı sürer: düşük eşik yalnız DUCK_SETTLE_SEC sonrası kareler.
                low_ok = _ducked() and (duck_at is None or (now - duck_at) >= settle_sec)
                active_threshold = (
                    (ducked_threshold if low_ok else self.speech_threshold * barge_in_multiplier)
                    if guarded
                    else self.speech_threshold
                )
                # Kulaklıkta (düşük çarpan) yankı olmadığı için araya girme 3 kare (~90 ms) ile tetiklenir.
                if guarded:
                    needed_frames = 3 if barge_in_multiplier <= 1.8 else 5
                else:
                    needed_frames = 4

                if not triggered:
                    pre_roll.append(frame)
                    loud = rms >= ducked_threshold
                    if guarded or cand:
                        hint_run = hint_run + 1 if loud else max(0, hint_run - 1)
                    if cand:
                        cand_frames.append(frame)
                        if loud:
                            cand_active += 1
                            if duck_at is None or (now - duck_at) >= settle_sec:
                                cand_post += 1   # kısma oturduktan sonra da süren ses (yankı değil kanıtı)
                            if hint_run >= 2:   # sönme süresi yalnız süren sesle uzar (tek gürültü karesi uzatmaz)
                                hint_last_voice = now
                    if rms >= active_threshold:
                        consecutive_speech += 1
                        if consecutive_speech >= needed_frames:
                            triggered = True
                            self._user_speaking = True
                            speech_start_time = now
                            last_voice_time = now
                            active_speech_frames = needed_frames
                            # Aday söz varsa kaydı onun başından (ön tampon dahil): sakin başlangıç kaybolmaz.
                            recorded.extend(cand_frames if cand else pre_roll)
                            cand, cand_frames = False, []
                            jarvis_bridge.set_state("listening")
                            if guarded:
                                self.barge_at = now
                                barge_log(f"\n[BARGE-IN] rms={rms:.4f} eşik={active_threshold:.4f}"
                                          + (" (kısık)" if hint_on else ""))
                            if on_speech_start is not None:
                                try:
                                    on_speech_start()
                                except Exception as cb_err:
                                    print(f"\nSES UYARISI (on_speech_start) > {cb_err}")
                            try:
                                from core.hands import preread

                                preread.trigger()
                            except Exception:  # noqa: BLE001 - speech never waits for the pre-read
                                _swallowed()
                    else:
                        # Tek bir düşük kare sayacı sıfırlamasın (doğal konuşmada kısa düşüşler olur).
                        consecutive_speech = max(0, consecutive_speech - 1)
                    if not triggered:
                        if on_voice_hint is not None and guarded and loud and not cand and hint_run >= needed_frames:
                            # Kısma ipucu: korunan eşiğin altında ama kısılınca tetikleyebilecek ses, ardışık.
                            cand, cand_frames, cand_active, cand_start = True, list(pre_roll), hint_run, now
                            cand_post = 0
                            echo_playing.clear()
                            _snap_echo()
                            hint_last_voice = now
                            self.barge_hint_at = now
                            duck_at = now
                            consecutive_speech = 0   # kısma öncesi kareler tam sesli yankıyla ölçüldü (I2)
                            _hint(True)
                        elif not guarded and hint_on:
                            _hint(False)   # Lucy sustu: kısılacak ses yok; aday kayıt sönme/tetiğe kadar sürer
                        if cand and ((now - hint_last_voice) >= HINT_RELEASE_SEC
                                     or (now - cand_start) >= HINT_MAX_SEC):
                            seg = _end_cand()
                            if self._mic_stale(mic_gen):
                                return _drop_stale_capture()
                            if seg is not None:
                                return seg
                else:
                    recorded.append(frame)
                    quiet = now - last_voice_time
                    if rms >= continue_threshold:
                        # Keep all audio but revoke the hypothesis on every resumed frame.
                        preview = None
                        pause_delay = max(pause_delay, min(0.55, quiet + 0.06))
                        last_voice_time = now
                        active_speech_frames += 1
                    elif (overlap and preview is None and active_speech_frames >= 5
                          and pause_delay <= quiet < silence_duration
                          and not self._preview_busy()):
                        if self._mic_stale(mic_gen):
                            return _drop_stale_capture()
                        snapshot = np.concatenate(recorded).astype(np.float32)
                        prompt = self._build_prompt()
                        local_only = bool(getattr(self, "groq_api_key", None))

                        def _decode_preview(a=snapshot, p=prompt, _gen=mic_gen, _local_only=local_only):
                            if self._mic_stale(_gen):
                                return None
                            if _local_only:
                                result = self._decode_local(a, p, local_only=True)
                            else:
                                result = self._decode_local(a, p)
                            if self._mic_stale(_gen):
                                return None
                            return result

                        preview = PauseDecode(_decode_preview)
                        self._track_preview(preview)

                    # While decoding, still listen for revisions instead of committing
                    # a clipped turn. Never wait past the normal recording cap.
                    if (now - last_voice_time >= silence_duration
                            and (preview is None or preview.done() or quiet >= silence_duration + 0.6)):
                        self._settled = preview
                        self._settled_gen = mic_gen if preview is not None else None
                        break
                    if (now - speech_start_time) >= max_record_seconds:
                        self._settled = preview
                        self._settled_gen = mic_gen if preview is not None else None
                        break
        finally:
            if hint_on:
                _hint(False)   # dinleme bitti (tetik, zaman aşımı, durdurma, hata): kısma asılı kalmaz

        self._user_speaking = False
        if self._mic_stale(mic_gen):
            return _drop_stale_capture()
        if triggered:
            jarvis_bridge.set_state("idle")
            self._last_voice_end = last_voice_time  # gecikme ölçümü: kullanıcının sustuğu an
            self._capture_end_at = time.monotonic()  # ... ve sessizlik beklemesinin bittiği an (stt_endpoint_ms)

        if not recorded or active_speech_frames < 5:
            return ""

        audio = np.concatenate(recorded).astype(np.float32)
        if len(audio) < int(SAMPLE_RATE * 0.35):
            return ""
        return audio

    def listen_once(
        self,
        timeout=None,
        silence_duration=1.25,
        max_record_seconds=24.0,
        is_speaking_fn=None,
        on_speech_start=None,
        barge_in_multiplier=2.2,
        abort_event=None,
        wake_event=None,
        smart_endpoint=True,
        drain_keep=4,
        on_voice_hint=None,
        is_ducked_fn=None,
    ):
        liveness.beat("voice")
        self.last_voice_level = None
        if mic_switch.is_off():
            return self._wait_mic_off(timeout, abort_event, wake_event)
        mic_gen = _mic_generation()
        self._active_mic_gen = mic_gen
        self._capture_gen = mic_gen
        self._pending_capture_gen = mic_gen
        self._ensure_stream()
        if self._mic_stale(mic_gen):
            return self._drop_stale_audio(clear_hearing_hint=True)
        self.last_confidence = None
        self.last_hearing_hint = None
        self.last_voice_turn_id = None
        self._last_voice_end = 0.0
        self._capture_end_at = None
        self._stt_started_at = None
        self._stt_ended_at = None
        self._clear_audio_state()
        self._pending_capture_gen = mic_gen
        try:
            seg = self._capture_segment(
                timeout=timeout,
                silence_duration=silence_duration,
                max_record_seconds=max_record_seconds,
                is_speaking_fn=is_speaking_fn,
                on_speech_start=on_speech_start,
                barge_in_multiplier=barge_in_multiplier,
                abort_event=abort_event,
                wake_event=wake_event,
                drain_before=True,
                drain_keep=drain_keep,
                on_voice_hint=on_voice_hint,
                is_ducked_fn=is_ducked_fn,
            )
        finally:
            self._pending_capture_gen = None
            self._user_speaking = False
        if self._mic_stale(mic_gen):
            return self._drop_stale_audio()
        if seg is None or isinstance(seg, str):
            if seg == "":
                self._note_empty_stt()
            return seg
        if self._mic_stale(mic_gen):   # switched off while he was speaking: that speech is dropped, never transcribed
            return self._drop_stale_audio(clear_confidence=False, release_first=True)

        t0 = time.monotonic()
        preview = self._settled
        stt_start = stt_end = None

        def merge_stt_span():
            nonlocal stt_start, stt_end
            seg_start = getattr(self, "_stt_started_at", None)
            seg_end = getattr(self, "_stt_ended_at", None)
            if seg_start is not None and (stt_start is None or seg_start < stt_start):
                stt_start = seg_start
            if seg_end is not None and (stt_end is None or seg_end > stt_end):
                stt_end = seg_end

        text = self._finish_segment(seg)
        merge_stt_span()
        if self._mic_stale(mic_gen):
            return self._drop_stale_audio()
        if (_is_prompt_fragment(text)
                and not _is_hallucination(text)
                and getattr(self, "_local_model", None) is not None):
            stop = getattr(self, "_stop_event", None)
            cancelled = bool((stop is not None and stop.is_set())
                             or getattr(self, "_user_speaking", False))
            if not cancelled:
                decoded = None
                try:
                    decoded = self._decode_local(seg, "", local_only=True)
                except Exception:  # noqa: BLE001 — re-decode failure keeps the first result
                    _swallowed()
                if self._mic_stale(mic_gen):
                    return self._drop_stale_audio()
                stop = getattr(self, "_stop_event", None)
                cancelled = bool((stop is not None and stop.is_set())
                                 or getattr(self, "_user_speaking", False))
                if (not cancelled and isinstance(decoded, (tuple, list))
                        and len(decoded) == 2 and isinstance(decoded[0], str)):
                    text, self.last_confidence = decoded
        conf = self.last_confidence or {}
        if (_is_hallucination(text) and not self._is_confident_soft(text)) \
                or _is_hint_echo(text, getattr(self, "_last_hint", "")):
            _log_stt(text, conf, time.monotonic() - t0, len(seg) / SAMPLE_RATE, dropped=True)
            _observe_laughter(seg, text, dropped=True)
            self._note_empty_stt()
            return ""
        if getattr(self, "_last_seg_untriggered", False) and callable(getattr(self, "echo_text_fn", None)):
            playing, recent = getattr(self, "_cand_echo", ([], ""))
            drop, hint = _echo_verdict(text, playing, recent)
            if drop:
                _log_stt(text, conf, time.monotonic() - t0, len(seg) / SAMPLE_RATE, dropped=True)
                barge_log("\n[BARGE-IN] kısık söz çalan cümlenin yankısı (ardışık ≥3 kelime); atıldı")
                self._note_empty_stt()
                return ""
            self.last_hearing_hint = hint
        if self._mic_stale(mic_gen):
            return self._drop_stale_audio()
        untriggered = bool(getattr(self, "_last_seg_untriggered", False))
        level_audio = [seg]
        _log_stt(text, conf, time.monotonic() - t0, len(seg) / SAMPLE_RATE, dropped=False)
        _observe_laughter(seg, text, dropped=False)

        if smart_endpoint:
            for _ in range(2):
                if (abort_event is not None and abort_event.is_set()) or (wake_event is not None and wake_event.is_set()):
                    break
                if not (_looks_incomplete(text) or self._has_queued_voice()):
                    break

                if self._mic_stale(mic_gen):
                    return self._drop_stale_audio(release_first=True)
                previous_suppress = getattr(self, "_suppress_prompt", False)
                self._suppress_prompt = True
                try:
                    self._pending_capture_gen = mic_gen
                    try:
                        cont_seg = self._capture_segment(
                            timeout=2.2,
                            silence_duration=silence_duration,
                            max_record_seconds=16.0,
                            is_speaking_fn=None,
                            on_speech_start=None,
                            abort_event=abort_event,
                            wake_event=wake_event,
                            drain_before=False,
                        )
                    finally:
                        self._pending_capture_gen = None
                    if self._mic_stale(mic_gen):
                        return self._drop_stale_audio(release_first=True)
                    if cont_seg is None or isinstance(cont_seg, str):
                        break

                    cont_text = self._finish_segment(cont_seg)
                    if self._mic_stale(mic_gen):
                        return self._drop_stale_audio(release_first=True)
                finally:
                    self._suppress_prompt = previous_suppress
                if not _is_hallucination(cont_text) and not _is_hint_echo(cont_text, getattr(self, "_last_hint", "")):
                    text = (text.rstrip(".… ") + " " + cont_text).strip()
                    level_audio.append(cont_seg)
                    merge_stt_span()
                else:
                    break

        if self._mic_stale(mic_gen):
            # Switched off while this speech was being transcribed (2026-12-08: a sentence said two seconds before the
            # switch reached her 32 ms after it): off means nothing heard is acted on, so the transcript goes nowhere.
            return self._drop_stale_audio(release_first=True)

        if text and level_audio:
            try:
                self._update_voice_level(level_audio, learn=not untriggered, mic_gen=mic_gen)
            except (ValueError, TypeError, ArithmeticError, OSError):
                _swallowed()
            if self._mic_stale(mic_gen):
                return self._drop_stale_audio(release_first=True)

        if text:
            try:   # 6m (F1a): words heard through the microphone are the one text-like proof that Eray is at the PC
                from core import presence
                from perception import remote_input
                presence.note_voice()
                remote_input.note_voice_input()   # the latest input's door is his voice (`provenance` turn authority)
            except Exception:  # noqa: BLE001 — presence bookkeeping never costs a heard sentence
                _swallowed()
        if text and getattr(self, "_last_voice_end", 0.0):
            try:
                from core import latency
                clip = self._fake_clip()
                speech_end = clip["speech_end_mono"] if clip else self._last_voice_end
                self.last_voice_turn_id = clip["turn_id"] if clip else uuid.uuid4().hex
                latency.turn_start(at=speech_end, src="voice", turn_id=self.last_voice_turn_id,
                                   observe_answer=clip is not None)
                latency.mark_once("stt_done")
                if clip:
                    from voice import fake_mic
                    fake_mic.FEED.note_stt(clip["turn_id"], text)
                # stt_done = silence wait + transcription (+ a continuation capture when the sentence looked unfinished)
                cap_end = getattr(self, "_capture_end_at", None)
                if cap_end is not None:
                    latency.record("stt_endpoint", max(0.0, cap_end - speech_end) * 1000)
                latency.record("stt_transcribe", (time.monotonic() - t0) * 1000)
                if stt_start is not None:
                    latency.record("stt_start", (stt_start - speech_end) * 1000)
                if stt_end is not None:
                    latency.record("stt_end", (stt_end - speech_end) * 1000)
                if preview is not None and preview.started >= speech_end:
                    latency.record("stt_preview", preview.elapsed_ms)
                    latency.record("stt_preview_start", (preview.started - speech_end) * 1000)
            except Exception:
                _swallowed()
        return text

    def _fake_clip(self):
        from voice import fake_mic

        if fake_mic.installed() and getattr(self, "_last_voice_end", 0.0):
            return fake_mic.FEED.heard(self._last_voice_end)
        return None

    def _note_empty_stt(self):
        clip = self._fake_clip()
        if clip:
            from voice import fake_mic
            fake_mic.FEED.note_stt(clip["turn_id"], "")

    def stop(self):
        self._stop_event.set()
        liveness.retire("voice")   # a deliberate stop is not a hang
        self._user_speaking = False
        with self._stream_lock:
            if self._stream is not None:
                try:
                    self._stream.stop()
                    self._stream.close()
                except Exception:
                    _swallowed()
                self._stream = None
                self._stream_gen = None
        self._reset_voice_level_reference()
        try:
            self._http.close()
        except Exception:
            _swallowed()
        try:
            from core.hands import preread

            preread.shutdown()
        except Exception:  # noqa: BLE001
            _swallowed()
