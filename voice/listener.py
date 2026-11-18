import jarvis_bridge
from core.jarvis_log import swallowed as _swallowed
from collections import deque
import io
import queue
import re
import threading
import time
import wave
import warnings
warnings.filterwarnings("ignore", category=DeprecationWarning)
warnings.filterwarnings("ignore", category=RuntimeWarning)
warnings.filterwarnings("ignore", module="sounddevice")

import httpx
import numpy as np
import sounddevice as sd

from config.settings import GROQ_API_KEY, GROQ_WHISPER_MODEL


SAMPLE_RATE = 16000
FRAME_SAMPLES = 480  # 30 ms @ 16kHz

WAKE_ALIASES = (
    "lucy", "lusi", "lüsi", "lüsiy", "lucie", "luzi", "lussi", "lusy",
)

# Yalnızca özel isimler/teknik terimler: komut kelimeleri (aç, çal, bak...) buraya KONMAZ; yoksa halüsinasyon
# filtresi gerçek komutları "istem tekrarı" sanıp atar.
WHISPER_PROMPT = "Lucy, Eray, JARVIS, GitHub, FastAPI, YouTube, Spotify, Discord, Chrome, Python."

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

# Whisper'ın kendi "sessizlik" kuralı: no_speech_prob > 0.6 ve avg_logprob < -1.0
_NO_SPEECH_PROB = 0.6
_LOW_LOGPROB = -1.0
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
    """STT prompt'una eklenecek bağlam: ekrandaki pencere başlığı (hassas pencerelerde boş)."""
    title = get_foreground_title()
    if not title:
        return ""
    low = title.casefold()
    if any(k in low for k in SENSITIVE_TITLE_HINTS):
        return ""
    return title[:120]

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


def _is_hallucination(text: str) -> bool:
    norm = _norm_hall(text)
    if not norm or norm in _HALL_NORM:
        return True
    if len(norm.split()) <= 8 and any(s in norm for s in _HALLUCINATION_SUBSTR):
        return True
    prompt_norm = _norm_hall(WHISPER_PROMPT)
    if norm == prompt_norm or (len(norm) >= 18 and norm in prompt_norm):
        return True
    p_words = set(re.findall(r"\w+", prompt_norm))
    t_words = re.findall(r"\w+", norm)
    if len(t_words) >= 3 and sum(1 for w in t_words if w in p_words) / len(t_words) >= 0.75:
        return True
    return False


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

        self.ambient_rms = 0.003
        self.speech_threshold = 0.0065
        self._stop_event = threading.Event()
        self._frame_q = queue.Queue(maxsize=250)
        self._stream = None
        self._stream_lock = threading.Lock()
        self._http = httpx.Client(timeout=15.0)
        self._user_speaking = False
        # Son çevirinin güven özeti ({'avg_logprob','no_speech'}); düşük güvenli komutlarda teyit için kullanılır.
        self.last_confidence = None
        # STT prompt'una eklenecek bağlam (varsayılan: ön plandaki pencere başlığı).
        self.prompt_hint_fn = default_context_hint

        if self.groq_api_key:
            print(f"Ses tanıma hazır (Groq {self.groq_model}).")
        else:
            self._get_local_model()

    def _ensure_stream(self):
        with self._stream_lock:
            if self._stop_event.is_set():
                return
            if self._stream is not None and self._stream.active:
                return
            if self._stream is not None:
                try:
                    self._stream.close()
                except Exception:
                    _swallowed()
                self._stream = None

            def callback(indata, frames, time_info, status):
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

            self._stream = sd.InputStream(
                samplerate=SAMPLE_RATE,
                channels=1,
                dtype="float32",
                blocksize=FRAME_SAMPLES,
                callback=callback,
            )
            self._stream.start()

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

    def _get_local_model(self):
        if self._local_model is None:
            from faster_whisper import WhisperModel
            print(f"Yerel ses tanıma modeli yükleniyor ({self.model_size})...")
            self._local_model = WhisperModel(
                self.model_size,
                device=self.device,
                compute_type=self.compute_type,
            )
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

    def _build_prompt(self) -> str:
        """Sabit kelime ipuçlarına ekrandaki pencere başlığını ekler (İngilizce video/uygulama adları için)."""
        hint = ""
        fn = self.prompt_hint_fn
        if fn is not None:
            try:
                hint = (fn() or "").strip()
            except Exception:
                hint = ""
        if not hint:
            return WHISPER_PROMPT
        return f"{WHISPER_PROMPT} {hint}"[:400]

    def _transcribe_audio(self, audio):
        prompt = self._build_prompt()
        if self.groq_api_key:
            try:
                wav_bytes = _float32_to_wav_bytes(audio)
                resp = self._http.post(
                    "https://api.groq.com/openai/v1/audio/transcriptions",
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
                if resp.status_code != 200:
                    raise RuntimeError(f"Groq HTTP {resp.status_code}: {resp.text[:160]}")
                payload = resp.json()
                segs = payload.get("segments") or []
                self.last_confidence = _summarize_confidence(segs)
                if segs:
                    good = [s for s in segs if not _segment_is_noise(s)]
                    if not good:
                        return ""  # tüm parçalar konuşma değil gibi: Whisper halüsinasyonu
                    if len(good) != len(segs):
                        return " ".join((s.get("text") or "").strip() for s in good).strip()
                return (payload.get("text") or "").strip()
            except Exception as error:
                print(f"\nSES UYARISI (Groq) > {error}")

        model = self._get_local_model()
        segments, _ = model.transcribe(
            audio,
            language="tr",
            vad_filter=False,
            condition_on_previous_text=False,
            beam_size=5,
            initial_prompt=prompt,
        )
        seg_list = list(segments)
        self.last_confidence = _summarize_confidence(seg_list)
        return " ".join(seg.text.strip() for seg in seg_list if not _segment_is_noise(seg)).strip()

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
    ):
        if drain_before:
            self._drain_old_frames(keep_last=drain_keep)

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

        while not self._stop_event.is_set():
            now = time.monotonic()

            if not triggered:
                if abort_event is not None and abort_event.is_set():
                    return None
                if wake_event is not None and wake_event.is_set():
                    return None
                if timeout is not None and (now - listen_start) >= timeout:
                    return None

            try:
                frame = self._frame_q.get(timeout=0.1)
            except queue.Empty:
                continue

            rms = float(np.sqrt(np.mean(frame ** 2)))
            bot_speaking = bool(is_speaking_fn and is_speaking_fn())
            if was_bot_speaking and not bot_speaking:
                echo_guard_until = now + 0.25
            was_bot_speaking = bot_speaking

            guarded = bot_speaking or (now < echo_guard_until)
            active_threshold = (
                self.speech_threshold * barge_in_multiplier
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
                if rms >= active_threshold:
                    consecutive_speech += 1
                    if consecutive_speech >= needed_frames:
                        triggered = True
                        self._user_speaking = True
                        speech_start_time = now
                        last_voice_time = now
                        active_speech_frames = needed_frames
                        recorded.extend(pre_roll)
                        jarvis_bridge.set_state("listening")
                        if guarded:
                            print(f"\n[BARGE-IN] rms={rms:.4f} eşik={active_threshold:.4f}")
                        if on_speech_start is not None:
                            try:
                                on_speech_start()
                            except Exception as cb_err:
                                print(f"\nSES UYARISI (on_speech_start) > {cb_err}")
                else:
                    # Tek bir düşük kare sayacı sıfırlamasın (doğal konuşmada kısa düşüşler olur).
                    consecutive_speech = max(0, consecutive_speech - 1)
            else:
                recorded.append(frame)
                if rms >= continue_threshold:
                    last_voice_time = now
                    active_speech_frames += 1

                if (now - last_voice_time) >= silence_duration:
                    break
                if (now - speech_start_time) >= max_record_seconds:
                    break

        self._user_speaking = False
        if triggered:
            jarvis_bridge.set_state("idle")
            self._last_voice_end = last_voice_time  # gecikme ölçümü: kullanıcının sustuğu an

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
    ):
        self._ensure_stream()
        self.last_confidence = None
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
            )
        finally:
            self._user_speaking = False
        if seg is None or isinstance(seg, str):
            return seg

        t0 = time.monotonic()
        text = self._transcribe_audio(seg)
        conf = self.last_confidence or {}
        if _is_hallucination(text) and not self._is_confident_soft(text):
            _log_stt(text, conf, time.monotonic() - t0, len(seg) / SAMPLE_RATE, dropped=True)
            _observe_laughter(seg, text, dropped=True)
            return ""
        _log_stt(text, conf, time.monotonic() - t0, len(seg) / SAMPLE_RATE, dropped=False)
        _observe_laughter(seg, text, dropped=False)

        if smart_endpoint:
            for _ in range(2):
                if (abort_event is not None and abort_event.is_set()) or (wake_event is not None and wake_event.is_set()):
                    break
                if not (_looks_incomplete(text) or self._has_queued_voice()):
                    break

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
                if cont_seg is None or isinstance(cont_seg, str):
                    break

                cont_text = self._transcribe_audio(cont_seg)
                if not _is_hallucination(cont_text):
                    text = (text.rstrip(".… ") + " " + cont_text).strip()
                else:
                    break

        if text and getattr(self, "_last_voice_end", 0.0):
            try:
                from core import latency
                latency.turn_start(at=self._last_voice_end, src="voice")
                latency.mark_once("stt_done")
            except Exception:
                _swallowed()
        return text

    def stop(self):
        self._stop_event.set()
        self._user_speaking = False
        with self._stream_lock:
            if self._stream is not None:
                try:
                    self._stream.stop()
                    self._stream.close()
                except Exception:
                    _swallowed()
                self._stream = None
        try:
            self._http.close()
        except Exception:
            _swallowed()