"""Sistem sesini (WASAPI loopback) yakalar ve konuşmayı yazıya çevirir: videoyu 'duymak' için."""
from core.jarvis_log import swallowed as _swallowed
import io
import os
import threading
import time
import wave

import httpx
import numpy as np

from config.settings import GROQ_API_KEY, GROQ_WHISPER_MODEL
from core.jarvis_log import get_logger

log = get_logger("video.audio")
_groq_cooldown_until: float = 0.0
TARGET_RATE = 16000
MIN_RMS = 0.0025
# take() bekleyen tampon en fazla bu kadar tutulur; eskiden take() çağrılmazsa saatte ~230 MB büyüyordu.
MAX_PENDING_SEC = 30.0
_HTTP = httpx.Client(timeout=25.0)
_local_model = None


def _groq_enabled() -> bool:
    return os.environ.get("JARVIS_VIDEO_STT_GROQ", "").strip().lower() in ("1", "true", "yes", "on")


def lucy_speaking() -> bool:
    """Lucy konuşurken sistem sesine kendi sesi karışır; o anlar videoya sayılmaz."""
    try:
        import server
        return server.last_state.get("state") == "speaking"
    except Exception:
        return False


def wav_bytes(audio) -> bytes:
    pcm = np.clip(audio * 32767.0, -32768, 32767).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(TARGET_RATE)
        wf.writeframes(pcm.tobytes())
    return buf.getvalue()


class LoopbackRecorder:
    """Varsayılan çıkış aygıtının sesini 16 kHz mono float32 olarak biriktirir."""

    def __init__(self):
        self._pa = None
        self._stream = None
        self._lock = threading.Lock()
        self._chunks = []
        self._samples = 0
        self._rate = 48000
        self._channels = 2
        self._phase = 0.0
        self.error = ""
        self.level = 0.0

    def start(self) -> bool:
        try:
            import pyaudiowpatch as pyaudio
        except Exception as exc:
            self.error = f"pyaudiowpatch kurulu değil: {exc}"
            return False
        try:
            self._pa = pyaudio.PyAudio()
            dev = self._pa.get_default_wasapi_loopback()
            self._rate = int(dev["defaultSampleRate"])
            self._channels = max(1, int(dev["maxInputChannels"]))
            ratio = self._rate / TARGET_RATE

            def callback(in_data, frame_count, time_info, status):
                try:
                    a = np.frombuffer(in_data, dtype=np.int16).astype(np.float32) / 32768.0
                    if self._channels > 1:
                        n = len(a) // self._channels * self._channels
                        a = a[:n].reshape(-1, self._channels).mean(axis=1)
                    pos = np.arange(self._phase, len(a), ratio)
                    if len(pos) == 0:
                        self._phase -= len(a)
                        return (None, pyaudio.paContinue)
                    out = np.interp(pos, np.arange(len(a)), a).astype(np.float32)
                    self._phase = pos[-1] + ratio - len(a)
                    if lucy_speaking():
                        out = np.zeros_like(out)
                    self.level = float(np.sqrt(np.mean(out ** 2)))
                    try:
                        from perception.audio_ring import RING
                        RING.push(out)  # Omni-Watch: son ~3 dk sabit boyutlu halka (yalnız RAM)
                    except Exception:
                        _swallowed()
                    try:
                        from perception import fast_sense
                        fast_sense.audio_rms(self.level, time.time())  # instant spectator: one deque append (a no-op while off)
                    except Exception:
                        _swallowed()
                    with self._lock:
                        self._chunks.append(out)
                        self._samples += len(out)
                        limit = int(MAX_PENDING_SEC * TARGET_RATE)
                        while self._samples > limit and len(self._chunks) > 1:
                            self._samples -= len(self._chunks.pop(0))
                except Exception as exc:
                    log.warning(f"loopback callback: {exc}")
                return (None, pyaudio.paContinue)

            self._stream = self._pa.open(
                format=pyaudio.paInt16, channels=self._channels, rate=self._rate, input=True,
                input_device_index=dev["index"], frames_per_buffer=1024, stream_callback=callback,
            )
            log.info(f"loopback başladı: {dev['name']} {self._rate} Hz x{self._channels}")
            return True
        except Exception as exc:
            self.error = f"loopback açılamadı: {exc}"
            log.error(self.error)
            return False

    def buffered_seconds(self) -> float:
        return self._samples / TARGET_RATE

    def take(self):
        with self._lock:
            arr = np.concatenate(self._chunks) if self._chunks else np.zeros(0, np.float32)
            self._chunks, self._samples = [], 0
        return arr

    def stop(self):
        for obj, method in ((self._stream, "stop_stream"), (self._stream, "close"), (self._pa, "terminate")):
            try:
                if obj is not None:
                    getattr(obj, method)()
            except Exception as exc:
                log.debug(f"loopback kapatma: {exc}")
        self._stream = self._pa = None


VAD_PAD_MS = 250


def speech_only(audio):
    """Silero VAD (faster_whisper, kurulu; ADR-043 A4e): yalnız konuşma bölümleri. Konuşma yoksa None (STT'ye gitmez:
    müzik/efekt/sessizlik). VAD kullanılamazsa ses aynen döner (duyma kaybolmasın)."""
    try:
        from faster_whisper.vad import VadOptions, get_speech_timestamps
    except ImportError:
        return audio
    try:
        spans = get_speech_timestamps(audio, VadOptions(min_silence_duration_ms=400, speech_pad_ms=VAD_PAD_MS))
    except Exception as exc:  # noqa: BLE001 — VAD hatası duymayı engellemesin
        log.debug(f"VAD hatası: {exc}")
        return audio
    if not spans:
        return None
    return np.concatenate([audio[int(s["start"]):int(s["end"])] for s in spans])


def join_tail(tail, audio):
    """Örtüşme: önceki parçanın son kısmı bu parçanın başına (kelime parça sınırında bölünmesin)."""
    if tail is None or not len(tail):
        return audio
    return np.concatenate([tail, audio])


OVERLAP_MAX_WORDS = 6   # mühendislik: 0,8 sn örtüşmeye sığabilecek kelime sayısının üstü (daha uzun eşleşme tesadüf)


def _word_key(w: str) -> str:
    return "".join(ch for ch in w.casefold() if ch.isalnum())


def drop_overlap(prev: str, text: str, max_words: int = OVERLAP_MAX_WORDS) -> str:
    """Örtüşen kuyruk iki parçada da yazıya dökülür; yeni metnin başındaki, öncekinin sonuyla AYNI kelimeleri at
    (hata avı C11). Biçim karşılaştırması: büyük/küçük harf ve noktalama yok sayılır."""
    words = str(text or "").split()
    prev_keys = [_word_key(w) for w in str(prev or "").split()][-max_words:]
    new_keys = [_word_key(w) for w in words]
    for k in range(min(len(prev_keys), len(new_keys), max_words), 0, -1):
        if prev_keys[-k:] == new_keys[:k] and any(prev_keys[-k:]):
            return " ".join(words[k:]).strip()
    return " ".join(words).strip()


def transcribe(audio) -> str:
    """16 kHz mono float32 ses -> metin. Groq Whisper (JARVIS_VIDEO_STT_GROQ=1 ile açık); yoksa yerel faster-whisper. Konuşma yoksa (VAD) gönderilmez."""
    global _local_model, _groq_cooldown_until
    if audio is None or len(audio) < TARGET_RATE * 1.5:
        return ""
    if float(np.sqrt(np.mean(audio ** 2))) < MIN_RMS:
        return ""
    audio = speech_only(audio)
    if audio is None or len(audio) < TARGET_RATE * 0.4:
        return ""
    if _groq_enabled() and GROQ_API_KEY and time.monotonic() >= _groq_cooldown_until:
        try:
            resp = _HTTP.post(
                "https://api.groq.com/openai/v1/audio/transcriptions",
                headers={"Authorization": f"Bearer {GROQ_API_KEY}"},
                files={"file": ("video.wav", wav_bytes(audio), "audio/wav")},
                data={"model": GROQ_WHISPER_MODEL, "response_format": "verbose_json"},
            )
            if resp.status_code == 200:
                payload = resp.json()
                segs = payload.get("segments") or []
                good = [s for s in segs if not (s.get("no_speech_prob", 0) > 0.6 and s.get("avg_logprob", 0) < -1.0)]
                text = " ".join((s.get("text") or "").strip() for s in good) if segs else (payload.get("text") or "")
                return text.strip()
            if resp.status_code == 429:
                retry_after = None
                headers = getattr(resp, "headers", None)
                if headers is not None:
                    try:
                        retry_after = headers.get("retry-after")
                    except Exception:
                        retry_after = None
                try:
                    cooldown_s = min(max(float(retry_after), 60.0), 600.0)
                except (TypeError, ValueError):
                    cooldown_s = 300.0
                if cooldown_s != cooldown_s:  # NaN
                    cooldown_s = 300.0
                _groq_cooldown_until = time.monotonic() + cooldown_s
                log.warning(f"Groq video STT HTTP 429: Retry-After={retry_after!r}, {cooldown_s:.0f} sn soğuma")
            else:
                log.warning(f"Groq video STT HTTP {resp.status_code}: {resp.text[:120]}")
        except Exception as exc:
            log.warning(f"Groq video STT hatası: {exc}")
    try:
        if _local_model is None:
            from faster_whisper import WhisperModel
            _local_model = WhisperModel("small", device="cpu", compute_type="int8")
        segs, _ = _local_model.transcribe(audio, vad_filter=True, condition_on_previous_text=False, beam_size=1)
        return " ".join(s.text.strip() for s in segs if s.no_speech_prob < 0.6).strip()
    except Exception as exc:
        log.warning(f"yerel video STT hatası: {exc}")
        return ""
