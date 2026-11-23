import jarvis_bridge
from core.jarvis_log import swallowed as _swallowed
import base64
import io
import json
import os
import struct
import uuid
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

from pathlib import Path
import queue
import random
import re
import threading
import time

import httpx
import pygame
try:
    from websockets.sync.client import connect as ws_connect
except Exception:
    ws_connect = None

from config.settings import (
    CARTESIA_API_KEY,
    CARTESIA_MODEL,
    CARTESIA_VOICE_ID,
    ELEVENLABS_API_KEY,
    ELEVENLABS_MODEL,
    ELEVENLABS_VOICE_ID,
    FISH_EMOTION_TAGS,
    FISH_MODEL,
    TTS_PROVIDER,
)


CACHE_DIR = Path(__file__).resolve().parent / "cache"
# CT1 B4 (mühendislik): Lucy konuşurken Eray'ın sesi gelince çalan ses bu düzeye KISILIR (geri alınabilir; kesme
# barge tetiğinde/Anlama'nın "durdur"unda). Duyulur kalır, mikrofona dönen yankısı düşer.
DUCK_VOLUME = 0.25

_EMOJI_RE = re.compile(
    "["
    "\U0001F300-\U0001FAFF"
    "\U00002600-\U000027BF"
    "\U0000FE00-\U0000FE0F"
    "\U0001F1E6-\U0001F1FF"
    "]+",
    flags=re.UNICODE,
)
# Üç nokta (...) cümle sonu değildir; TTS metni "Hmm.." gibi bozuk parçalara bölünmesin.
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])(?<!\.\.)\s+|\n+")

# --- Fish Audio S2 / drama-3 doğal dil kontrolü -------------------------------
# `[whisper]`, `[laugh]` gibi köşeli parantezli etiketler seslendirilmez, ton olarak
# yorumlanır (Fish dokümanı: S2 ailesi doğal dil kontrolü; drama-3 aynı istek şemasını
# kullanır). Yalnız whitelist etiketleri TTS'e geçer; [anim: ...], [ifade: ...], [SESSIZ]
# ve atıf/ID parantezleri her durumda silinir.
_FISH_TAG_ALIASES = {
    "fısıltı": "whisper", "fısılda": "whisper", "fısıldıyor": "whisper", "fısıldar": "whisper",
    "gülüyor": "laugh", "gülüş": "laugh", "kahkaha": "laugh",
    "iç çekiyor": "sigh", "iç çekme": "sigh", "of çek": "sigh",
    "kızgın": "angry", "öfkeli": "angry", "sinirli": "angry",
    "heyecanlı": "excited", "sevinçli": "excited",
    "üzgün": "sad", "hüzünlü": "sad", "mahzun": "sad",
    "şaşkın": "surprised", "şaşırdı": "surprised",
    "meraklı": "curious", "mutlu": "happy", "neşeli": "happy",
    "gergin": "nervous", "endişeli": "nervous",
    "bağırıyor": "shout", "bağır": "shout", "ağlıyor": "crying", "ağla": "crying",
    "vurgu": "emphasis", "ciddi": "serious", "alaycı": "sarcastic",
    "muzip": "playful", "şakacı": "playful", "sakin": "calm", "yumuşak": "gentle",
    "sıcak": "warm", "kırgın": "disappointed", "gıcık": "annoyed",
}
_FISH_TAGS_KEEP = {
    "whisper", "soft tone", "laugh", "laughing", "chuckle", "giggle", "sigh", "gasp",
    "pause", "inhale", "exhale", "emphasis", "angry", "excited", "sad", "surprised",
    "curious", "happy", "nervous", "shout", "screaming", "crying", "sob", "serious",
    "sarcastic", "playful", "calm", "gentle", "warm", "disappointed", "annoyed",
}
_FISH_TAG_RE = re.compile(r"\[\s*([^\]\n]{1,40})\s*\]")
# Korunan etiketler temizlik sırasında kaybolmasın: önce yer tutucuya çevrilir, en sonda geri konur.
_FISH_TAG_HOLD_RE = re.compile(r"\x00([^\x00\n]{1,40})\x00")


def _fish_tag_sub(match):
    """Eşleşen etiketi Fish etiketine çevirir; whitelist dışındaysa siler."""
    body = re.sub(r"\s+", " ", match.group(1)).strip().lower()
    tag = _FISH_TAG_ALIASES.get(body, body)
    return f"\x00{tag}\x00" if tag in _FISH_TAGS_KEEP else " "


def _restore_fish_tags(text):
    """Yer tutucudaki Fish etiketlerini `[tag]` biçimine geri döndürür."""
    return _FISH_TAG_HOLD_RE.sub(lambda m: f"[{m.group(1)}]", text)


def _mood_speech_tag() -> str:
    """Ruh haline göre Fish TTS duygu etiketi (whitelist içinden) seçer.

    Duygu otoritesi v2 açıkken tek ifade eşlemesi (`soul.affect` `expression()`): şefkat bağlamında
    (Eray yorgun/üzgün) yumuşak ton. Kapalıysa eski eşik tablosu.
    """
    try:
        from soul import affect

        if affect.enabled():
            from soul import conversation

            return affect.expression(conversation.last_user_text()).tts_tag
    except Exception:  # noqa: BLE001 — ifade okunamazsa eski tablo
        _swallowed()
    try:
        from soul import mood

        ax = mood.emotion_axes()
    except Exception:
        return ""
    try:
        if float(ax.get("anger") or 0.0) >= 0.55:
            return "angry"
        if float(ax.get("hurt") or 0.0) >= 0.50 or str(ax.get("label")) == "sulk":
            return "disappointed"
        if float(ax.get("flustered") or 0.0) >= 0.55:
            return "nervous"
        if str(ax.get("label")) == "annoyed":
            return "annoyed"
        if float(ax.get("playful") or 0.0) >= 0.50:
            return "playful"
        if float(ax.get("energy") or 1.0) < 0.30:
            return "calm"
        if float(ax.get("speech_fatigue") or 0.0) >= 0.60:
            return "soft tone"
    except Exception:
        return ""
    return ""


def _expression_gain() -> float:
    """Çalma kazancı: şefkatli anda kısık (Eray 2026-11-18: "şefkatli ama biraz sesi yüksek")."""
    try:
        from soul import affect, conversation

        if affect.enabled():
            return max(0.5, min(1.0, float(affect.expression(conversation.last_user_text()).gain)))
    except Exception:  # noqa: BLE001 — kazanç okunamazsa tam ses
        _swallowed()
    return 1.0


def _apply_mood_tags(text: str) -> str:
    """Fish metnine ruh hali etiketini bir kez ekler (duygu tek karardan beslenir)."""
    body = str(text or "").strip()
    if not body:
        return body
    tag = _mood_speech_tag()
    if not tag or f"[{tag}]" in body:
        return body
    return f"[{tag}] {body}"



def strip_emotion_tags(text):
    """Tüm köşeli parantezli etiketleri siler (Fish dışı sağlayıcılara giden metin için)."""
    return re.sub(r"\s+", " ", re.sub(r"\[[^\]\n]{1,80}\]", " ", text or "")).strip()


def _report_no_audio(kind: str) -> None:
    """Gecikme ölçümüne: bir akış hiç ses çalmadan kesildi ("cut") ya da bitti ("failed")."""
    try:
        from core import latency
        (latency.audio_cut if kind == "cut" else latency.audio_failed)()
    except Exception:
        _swallowed()


def clean_text_for_speech(text, fish_tags=False):
    """TTS öncesi metni temizler.

    fish_tags=True (Fish S2/drama-3): whitelist'teki duygu etiketleri ([laugh], [whisper] ...)
    korunur; Türkçe karşılıklar İngilizce etikete çevrilir. Direktifler ([anim: ...],
    [ifade: ...]), [SESSIZ] ve whitelist dışı tüm parantezler her iki modda da silinir.
    """
    if not text:
        return ""
    cleaned = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL | re.IGNORECASE)
    cleaned = re.sub(r"<\s*[｜|/]*\s*DSML.*", "", cleaned, flags=re.DOTALL | re.IGNORECASE)
    # Markdown bağlantı ve kod blokları (metni koru, işareti at)
    cleaned = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", cleaned)
    cleaned = re.sub(r"```.*?```", " ", cleaned, flags=re.DOTALL)
    cleaned = re.sub(r"`([^`]*)`", r"\1", cleaned)
    cleaned = re.sub(r"<(?!break\b)[^>]+>", " ", cleaned, flags=re.IGNORECASE)
    # Gizli etiketler ([SESSIZ], [mutlu], [gülüyor] ...) sese karışmasın.
    # Animasyon/ifade direktifleri ve gizli etiketler ([SESSIZ], [mutlu], [anim: ...])
    cleaned = re.sub(
        r"\[\s*(?:anim|animasyon|action|ifade|duygu|emotion|expr)\s*:[^\]]*\]?",
        " ", cleaned, flags=re.IGNORECASE,
    )
    # İrade etiketleri (Adım 3 / C3: [tavir: …], [teklif: …], [istek: …], [ret: …]) uzunluğundan bağımsız; kapanmamışsa
    # sonuna kadar — tek liste core/mind/will.IRADE_ETIKETLERI.
    from core.mind.will import TAG_RE as _will_tag_re
    cleaned = _will_tag_re.sub(" ", cleaned)
    if fish_tags:
        # Fish S2/drama-3: whitelist etiketleri koru ([laugh] vb.), gerisini sil.
        cleaned = _FISH_TAG_RE.sub(_fish_tag_sub, cleaned)
        # Whitelist dışı (40+ karakter) parantez artıklarını temizle, sonra etiketleri geri koy.
        cleaned = re.sub(r"\[[^\]\n]{1,80}\]", " ", cleaned)
        cleaned = _restore_fish_tags(cleaned)
    else:
        cleaned = re.sub(r"\[[^\]\n]{1,80}\]", " ", cleaned)
    cleaned = _EMOJI_RE.sub("", cleaned)
    cleaned = cleaned.replace("**", "").replace("__", "").replace("~~", "")
    for _md in ("*", "#", "`", "|"):
        cleaned = cleaned.replace(_md, " ")
    cleaned = cleaned.replace("—", ", ").replace("–", ", ")
    cleaned = re.sub(r"^\s*[-*#]+\s*", "", cleaned, flags=re.MULTILINE)
    # Fish/Cartesia'ya SSML <break> gönderme: düz metin olarak okunabiliyordu.
    # Üç noktayı kısa doğal duraklama için virgüle çevir.
    cleaned = re.sub(r"(?:\.{3,}|…+)", ", ", cleaned); cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if not re.search(r"[0-9a-zA-ZçğıöşüÇĞİÖŞÜ]", cleaned):
        return ""
    return cleaned


def _release_speaking_state() -> None:
    """Akış bitti (söz, sentez/çözme hatası, kesilme): yayınlanan durum hâlâ "speaking" ise boşa çek. Eskiden yalnız
    `_play_wav_bytes` sonunda iniyordu; sentez/çözme hatasında hiç oraya varılmıyor ve durum "speaking"de takılıyordu
    (dışarıdan `set_state("speaking")` çağıranlar: izleme yorumu). Başka bir durumu (thinking) ezmez."""
    import sys

    srv = sys.modules.get("server")
    state = getattr(srv, "last_state", None) if srv is not None else None
    if isinstance(state, dict) and state.get("state") == "speaking":
        try:
            jarvis_bridge.send_amplitude(0.0)
            jarvis_bridge.set_state("idle")
        except (AttributeError, RuntimeError, OSError):
            _swallowed()


def _infer_voice_controls(text: str) -> dict:
    t = (text or "").lower()
    if "?" in t:
        return {"speed": 0.05, "emotion": ["curiosity:highest", "surprise:high"]}
    if any(w in t for w in ("uyku", "sessiz", "kıstım", "kısıyorum", "durdurdum", "sakin", "dinlen", "gece", "yavaş", "üzgün", "üzül")):
        return {"speed": -0.25, "emotion": ["sadness:high", "positivity:lowest"]}
    if any(w in t for w in ("kız", "sinir", "yeter", "bıktım", "kızgın", "küstüm")):
        return {"speed": 0.15, "emotion": ["anger:high", "positivity:lowest"]}
    if any(w in t for w in ("vay", "şaşır", "inanmıyorum", "gerçekten mi", "yok artık")):
        return {"speed": 0.1, "emotion": ["surprise:highest", "curiosity:high"]}
    if any(w in t for w in ("utan", "kızar", "hıh", "sanki seni")):
        return {"speed": -0.1, "emotion": ["positivity:high", "sadness:low"]}
    if "!" in t or any(w in t for w in ("harika", "süper", "keyfine", "coşku", "başlıyor", "hazırım", "bayram", "enerji", "tamam", "hadi", "vay", "yaşasın")):
        return {"speed": 0.28, "emotion": ["positivity:highest", "surprise:high"]}
    return {"speed": 0.0, "emotion": ["positivity:high"]}
class JarvisSpeaker:
    def __init__(self, api_key=None, voice_id=None, model=None):
        self.api_key = api_key or CARTESIA_API_KEY
        self.voice_id = voice_id or CARTESIA_VOICE_ID
        self.model = model or CARTESIA_MODEL
        # Sağlayıcı: fish (Kano klonu) birincil, cartesia yedek. "auto" = fish → cartesia.
        self.provider = (TTS_PROVIDER or "fish").strip().lower()
        # Fish S2/drama-3 [bracket] duygu etiketleri TTS'e geçsin mi? (FISH_EMOTION_TAGS=0 → kapalı)
        self._fish_tags = self.provider in ("fish", "auto") and FISH_EMOTION_TAGS
        self._fish_block_until = 0.0
        self._cartesia_block_until = 0.0

        self._play_lock = threading.Lock()
        self._current_stop_event = None
        # stab1: ilk sesi çalan son akışın stop_event'i — gecikme ölçümüne akış başına BİR "ilk ses" bildirilir,
        # hiç ses çalmadan kesilen/biten akış ayrıca bildirilir (core/latency: hangi cevabın sesi geldi/gelmedi).
        self._audio_started_for = None
        self._text_queue = None
        self._audio_queue = None
        self._synth_thread = None
        self._play_thread = None
        self._speaking = False
        self._ducked = False   # CT1 B4: duck() ile kısılmış mı
        # Akış normal şekilde sonuna kadar oynatıldı mı? (barge-in/stop ile kesilirse False)
        self._stream_completed = False
        self._mixer_ready = False
        self._channel = None
        self._last_variant_idx = {}
        self._last_interrupt = None
        self._pending_texts = []
        self._spoken_texts = []
        # Her stop() çağrısında artar; geç gelen (LLM'den üretilen) tepkilerin bayatlayıp
        # kullanıcı konuşmaya başladıktan sonra tekrar konuşmasını engellemek için kullanılır.
        self._epoch = 0
        # Kullanıcı şu an konuşuyorsa True dönen fonksiyon (listener.is_user_speaking).
        self.user_speaking_fn = None
        self._http = httpx.Client(timeout=18.0)
        self._ws = None
        self._ws_lock = threading.Lock()
        self._ensure_mixer()

    def _ensure_mixer(self):
        if not self._mixer_ready:
            pygame.mixer.init(frequency=44100)
            pygame.mixer.set_num_channels(8)
            self._channel = pygame.mixer.Channel(0)
            self._mixer_ready = True

    def _pcm_to_wav(self, pcm_bytes: bytes, sample_rate: int = 44100) -> bytes:
        n = len(pcm_bytes)
        header = struct.pack(
            "<4sI4s4sIHHIIHH4sI",
            b"RIFF", 36 + n, b"WAVE", b"fmt ", 16,
            1, 1, sample_rate, sample_rate * 2, 2, 16,
            b"data", n,
        )
        return header + pcm_bytes

    def _get_ws(self):
        """Cartesia WebSocket (yalnız yedek yol). Hata/kota durumunda None döner, thread'i çökertmez."""
        if ws_connect is None or not self.api_key:
            return None
        if time.time() < getattr(self, "_cartesia_block_until", 0.0):
            return None
        if self._ws is not None:
            return self._ws
        url = f"wss://api.cartesia.ai/tts/websocket?api_key={self.api_key}&cartesia_version=2025-04-16"
        try:
            self._ws = ws_connect(url, open_timeout=6.0, close_timeout=2.0)
        except Exception as exc:
            # 401/402/403 = anahtar/kota: uzun süre denemeyi bırak (log ve gecikme şişmesin).
            code = getattr(getattr(exc, "response", None), "status_code", None)
            self._cartesia_block_until = time.time() + (600.0 if code in (401, 402, 403) else 60.0)
            self._ws = None
            print(f"SES BILGISI > Cartesia WebSocket kapalı ({code or type(exc).__name__}) — Fish kullanılıyor.")
            return None
        return self._ws

    def _reset_ws(self):
        if self._ws is not None:
            try:
                self._ws.close()
            except Exception:
                _swallowed()
            self._ws = None

    def _synthesize_ws(self, text, stop_event):
        if ws_connect is None or not self.api_key or not self.voice_id or stop_event.is_set():
            return None
        ctx_id = str(uuid.uuid4())
        payload = {
            "model_id": self.model,
            "transcript": text,
            "voice": {"mode": "id", "id": self.voice_id, "__experimental_controls": _infer_voice_controls(text)},
            "language": "tr",
            "context_id": ctx_id,
            "output_format": {
                "container": "raw",
                "encoding": "pcm_s16le",
                "sample_rate": 44100,
            },
        }
        with self._ws_lock:
            for attempt in range(2):
                try:
                    ws = self._get_ws()
                    if ws is None:
                        return None
                    ws.send(json.dumps(payload))
                    pcm_parts = []
                    while not stop_event.is_set():
                        raw_msg = ws.recv(timeout=12.0)
                        msg = json.loads(raw_msg)
                        if msg.get("context_id") and msg.get("context_id") != ctx_id:
                            continue
                        if msg.get("type") == "chunk" and msg.get("data"):
                            pcm_parts.append(base64.b64decode(msg["data"]))
                        if msg.get("done") or msg.get("type") == "done":
                            break
                        if msg.get("type") == "error":
                            raise RuntimeError(msg.get("error", "WS error"))
                    if stop_event.is_set():
                        try:
                            ws.send(json.dumps({"context_id": ctx_id, "cancel": True}))
                        except Exception:
                            _swallowed()
                        return None
                    pcm = b"".join(pcm_parts)
                    return self._pcm_to_wav(pcm) if pcm else None
                except Exception:
                    self._reset_ws()
                    if attempt == 1:
                        return None
        return None

    def _synthesize_bytes(self, text, stop_event):
        """Cartesia geçici hatalarında (503/429/ağ) kısa beklemeyle 3 kez dener; ilk cümle sessizce kaybolmasın."""
        # Faz 2: Fish modunda ruh hali etiketini TTS metnine ekle (ses tonu).
        if getattr(self, "_fish_tags", False) and text:
            text = _apply_mood_tags(text)
        for attempt in range(3):
            wav, retryable = self._synthesize_attempt(text, stop_event)
            if wav is not None or not retryable or stop_event.is_set():
                return wav
            if attempt < 2:
                if stop_event.wait(0.5 * (attempt + 1)):
                    return None
        print("SES HATASI > Cartesia 3 denemede de yanıt vermedi; cümle seslendirilemedi.")
        return None

    def _try_fish(self, text, stop_event):
        """Fish Audio (Kano klonu) → WAV bytes. Başarısızsa None (60 sn devre dışı)."""
        if time.time() < self._fish_block_until:
            return None
        try:
            from tools import fish_voice
            if not fish_voice.available():
                return None
            t0 = time.monotonic()
            wav = fish_voice.synthesize(text, stop_event=stop_event)
            secs = time.monotonic() - t0
        except Exception as err:
            wav, secs = None, 0.0
            print(f"FISH SES HATASI > {err}")
        try:
            from core import metrics
            metrics.record_call("fish", "tts", secs, ok=bool(wav), model=FISH_MODEL)
        except Exception:
            _swallowed()
        if wav:
            try:
                from core import metrics
                metrics.count("tts_karakter", len(text or ""))
            except Exception:
                _swallowed()
            return wav
        if stop_event is not None and stop_event.is_set():
            # Söz kesme sentezi yarıda bıraktı: Fish arızalı DEĞİL. Eskiden burada 60 sn kapatılıyordu → sonraki
            # cevap anahtarsız Cartesia'ya düşüp sessiz kalıyordu ("anlatmayı bırak" cevabı duyulmadı; 3b, 2026-11-19).
            return None
        # Kota/anahtar sorunu: her cümlede beklememek için kısa süre devre dışı.
        self._fish_block_until = time.time() + 60
        return None

    def _try_elevenlabs(self, text, stop_event):
        """ElevenLabs duygulu TTS → WAV bytes. Anahtar yoksa/başarısızsa None.

        Duygu, voice_settings.style (duygu yoğunluğu) ve konuşma hızıyla yansıtılır.
        Yalnız TTS_PROVIDER=elevenlabs iken kullanılır; Fish klonu varsayılan kalır.
        """
        if not ELEVENLABS_API_KEY or not ELEVENLABS_VOICE_ID:
            return None
        if stop_event.is_set():
            return None
        ctrl = _infer_voice_controls(text)
        emo = " ".join(ctrl.get("emotion") or [])
        style = 0.65 if ("highest" in emo or "high" in emo) else 0.3
        speed = max(0.7, min(1.2, 1.0 + float(ctrl.get("speed") or 0.0)))
        url = f"https://api.elevenlabs.io/v1/text-to-speech/{ELEVENLABS_VOICE_ID}"
        headers = {"xi-api-key": ELEVENLABS_API_KEY, "Content-Type": "application/json"}
        payload = {
            "text": text,
            "model_id": ELEVENLABS_MODEL,
            "voice_settings": {
                "stability": 0.4,
                "similarity_boost": 0.75,
                "style": style,
                "use_speaker_boost": True,
                "speed": speed,
            },
        }
        try:
            resp = self._http.post(url, headers=headers, params={"output_format": "pcm_44100"}, json=payload)
            if stop_event.is_set():
                return None
            if resp.status_code != 200:
                print(f"ELEVENLABS SES HATASI ({resp.status_code}) > {resp.text[:160]}")
                return None
            return self._pcm_to_wav(resp.content, 44100)
        except Exception as err:
            if not stop_event.is_set():
                print(f"ELEVENLABS SENTEZ HATASI > {err}")
            return None

    def _synthesize_attempt(self, text, stop_event):
        """(wav_bytes | None, yeniden_denenebilir_mi) döndürür."""
        if self.provider == "elevenlabs":
            el_wav = self._try_elevenlabs(text, stop_event)
            if el_wav is not None:
                return el_wav, False
        if self.provider in ("fish", "auto"):
            fish_wav = self._try_fish(text, stop_event)
            if fish_wav is not None:
                return fish_wav, False
            if stop_event is not None and stop_event.is_set():
                return None, False   # söz kesildi: yedek sağlayıcıyı boşuna deneme
        # Fish başarısızsa Cartesia'ya duygu etiketleri sızmasın (okunabilir hale gelirdi).
        plain = strip_emotion_tags(text) if getattr(self, "_fish_tags", False) else text
        if time.time() < getattr(self, "_cartesia_block_until", 0.0):
            # Cartesia kota/anahtar nedeniyle kapalı: boşuna bağlantı/gecikme yaratma.
            return None, False
        ws_wav = self._synthesize_ws(plain, stop_event)
        if ws_wav is not None:
            return ws_wav, False
        if not self.api_key:
            print("SES HATASI > CARTESIA_API_KEY bulunamadı.")
            return None, False
        if not self.voice_id:
            print("SES HATASI > CARTESIA_VOICE_ID bulunamadı.")
            return None, False
        if stop_event.is_set():
            return None, False

        url = "https://api.cartesia.ai/tts/bytes"
        headers = {
            "X-API-Key": self.api_key,
            "Cartesia-Version": "2025-04-16",
            "Content-Type": "application/json",
        }
        payload = {
            "model_id": self.model,
            "transcript": plain,
            "voice": {"mode": "id", "id": self.voice_id, "__experimental_controls": _infer_voice_controls(plain)},
            "language": "tr",
            "output_format": {
                "container": "wav",
                "encoding": "pcm_s16le",
                "sample_rate": 44100,
            },
        }

        try:
            resp = self._http.post(url, headers=headers, json=payload)
            if stop_event.is_set():
                return None, False
            if resp.status_code != 200:
                print(f"CARTESIA SES HATASI ({resp.status_code}) > {resp.text[:200]}")
                return None, resp.status_code in (429, 500, 502, 503, 504)
            return resp.content, False
        except Exception as err:
            if not stop_event.is_set():
                print(f"SES SENTEZ HATASI > {err}")
            return None, not stop_event.is_set()

    def _play_wav_bytes(self, wav_bytes, stop_event, text=""):
        if not wav_bytes or stop_event.is_set():
            return
        _t_enter = time.perf_counter()   # perf slice: play_prep = decode + envelope + emotion + state, up to first audio
        try:
            sound = pygame.mixer.Sound(io.BytesIO(wav_bytes))
            total_dur = max(0.2, float(sound.get_length() or 1.0))
        except Exception as err:
            print(f"SES ÇÖZME HATASI > {err}")
            return

        envelope = jarvis_bridge.compute_rms_envelope(wav_bytes, fps=40)
        if text:
            # Cümle duygusu + kalıcı ruh hali harmanı: kırgınken keyifli cümle bile
            # gülümsemez. Ruh hali belirginse avatar duyguyu bir süre korur.
            _emo = jarvis_bridge.infer_emotion(text)
            _hold = 0
            try:
                from soul import mood
                _emo = mood.bias_emotion(_emo)
                if mood.is_active():
                    _hold = 25000
            except Exception:
                _swallowed()
            jarvis_bridge.set_emotion(_emo, hold_ms=_hold)
        jarvis_bridge.set_state("speaking")
        if self._audio_started_for is not stop_event:
            self._audio_started_for = stop_event
            try:
                from core import latency
                # tts_synth = first sentence's synth time (set by the synth worker); play_prep = this function's own
                # work before the avatar starts speaking. async_io: the record's disk write must not delay playback.
                latency.audio_started(async_io=True, tts_synth=getattr(stop_event, "synth_ms", None),
                                      play_prep=(time.perf_counter() - _t_enter) * 1000)
            except Exception:
                _swallowed()

        # Komut telefondan geldiyse ve telefon sesi açıksa ses yalnızca telefonda çalar (PC susar).
        # Telefon bağlı değilse ya da sesi açmadıysa otomatik olarak PC hoparlörüne düşer.
        routed_phone = False
        try:
            import server
            if server.audio_goes_to_phone():
                routed_phone = jarvis_bridge.send_audio(wav_bytes, text) > 0
        except Exception:
            _swallowed()

        start_t = time.monotonic()
        with self._play_lock:
            if stop_event.is_set():
                jarvis_bridge.send_amplitude(0.0)
                jarvis_bridge.set_state("idle")
                return
            if not routed_phone:
                self._ensure_mixer()
                sound.set_volume(_expression_gain())
                self._channel.play(sound)
                # CT1 B4: kanal sesi her çalmada kısma durumuna göre (kısma sürerken sonraki cümle de kısık).
                try:
                    self._channel.set_volume(DUCK_VOLUME if self.is_ducked() else 1.0)
                except (AttributeError, RuntimeError, TypeError):
                    _swallowed()

        self._now_playing = text or ""   # CT1 B4: yankı süzgeci yalnız ÇALAN cümleyle karşılaştırır
        try:
            while not stop_event.is_set():
                if routed_phone:
                    busy = (time.monotonic() - start_t) < total_dur
                else:
                    with self._play_lock:
                        busy = self._channel is not None and self._channel.get_busy()
                if not busy:
                    break
                if envelope:
                    idx = min(len(envelope) - 1, int((time.monotonic() - start_t) * 40))
                    jarvis_bridge.send_amplitude(envelope[idx])
                time.sleep(0.025)
        finally:
            self._now_playing = ""
            jarvis_bridge.send_amplitude(0.0)
            jarvis_bridge.set_state("idle")

        if stop_event.is_set():
            with self._play_lock:
                if self._channel is not None:
                    self._channel.stop()
            if text:
                elapsed = max(0.0, time.monotonic() - start_t)
                ratio = min(1.0, elapsed / total_dur)
                words = text.split()
                if words:
                    cut_idx = min(len(words) - 1, max(0, int(ratio * len(words))))
                    cut_word = words[cut_idx]
                    rem_current = " ".join(words[cut_idx:])
                    rest_queue = [t for t in self._pending_texts if t != text]
                    remaining = (rem_current + " " + " ".join(rest_queue)).strip()
                    self._last_interrupt = {
                        "cut_word": cut_word,
                        "spoken_part": " ".join(words[:cut_idx + 1]),
                        "remaining": remaining,
                        "full_text": " ".join(self._spoken_texts + [text] + rest_queue).strip(),
                    }
        else:
            if text:
                self._spoken_texts.append(text)
                if text in self._pending_texts:
                    self._pending_texts.remove(text)

    def _stream_synth_worker(self, text_q, audio_q, stop_event):
        try:
            while not stop_event.is_set():
                try:
                    sentence = text_q.get(timeout=0.1)
                except queue.Empty:
                    continue

                if sentence is None or stop_event.is_set():
                    break

                clean = clean_text_for_speech(sentence, fish_tags=getattr(self, "_fish_tags", False))
                if not clean:
                    continue

                _t_syn = time.perf_counter()
                wav_bytes = self._synthesize_bytes(clean, stop_event)
                if not hasattr(stop_event, "synth_ms") and wav_bytes:
                    stop_event.synth_ms = (time.perf_counter() - _t_syn) * 1000   # first chunk only (latency span)
                if wav_bytes and not stop_event.is_set():
                    audio_q.put((clean, wav_bytes))
        finally:
            try:
                audio_q.put_nowait(None)
            except Exception:
                _swallowed()

    def _stream_play_worker(self, audio_q, stop_event):
        try:
            while not stop_event.is_set():
                try:
                    wav_bytes = audio_q.get(timeout=0.1)
                except queue.Empty:
                    continue

                if wav_bytes is None or stop_event.is_set():
                    break

                if isinstance(wav_bytes, tuple):
                    cur_text, raw_wav = wav_bytes
                else:
                    cur_text, raw_wav = "", wav_bytes
                self._play_wav_bytes(raw_wav, stop_event, text=cur_text)
        finally:
            if self._current_stop_event is stop_event:
                self._speaking = False
                _release_speaking_state()
                # stop() ile kesilmediyse akış doğal olarak tamamlanmıştır.
                self._stream_completed = not stop_event.is_set()
            if (not stop_event.is_set() and getattr(stop_event, "has_speech", False)
                    and self._audio_started_for is not stop_event):
                _report_no_audio("failed")   # akış bitti, tek ses çalınamadı (TTS sağlayıcıları başarısız)

    def _run_cached(self, cache_path, text, stop_event):
        try:
            wav_bytes = None
            if cache_path.is_file() and cache_path.stat().st_size > 0:
                wav_bytes = cache_path.read_bytes()
            else:
                wav_bytes = self._synthesize_bytes(text, stop_event)
                if wav_bytes and not stop_event.is_set():
                    CACHE_DIR.mkdir(parents=True, exist_ok=True)
                    cache_path.write_bytes(wav_bytes)

            if wav_bytes and not stop_event.is_set():
                self._play_wav_bytes(wav_bytes, stop_event)
        finally:
            if self._current_stop_event is stop_event:
                self._speaking = False
                _release_speaking_state()

    def _user_is_speaking(self):
        fn = self.user_speaking_fn
        if fn is None:
            return False
        try:
            return bool(fn())
        except Exception:
            return False

    def start_stream(self):
        """Yeni bir konuşma akışı başlatır. Kullanıcı o an konuşuyorsa başlatmaz ve False döner."""
        if self._user_is_speaking():
            return False
        self.stop()
        self._pending_texts = []
        self._spoken_texts = []
        self._last_interrupt = None
        self._stream_completed = False
        stop_event = threading.Event()
        text_q = queue.Queue()
        audio_q = queue.Queue()

        self._current_stop_event = stop_event
        self._text_queue = text_q
        self._audio_queue = audio_q
        self._speaking = True

        self._synth_thread = threading.Thread(
            target=self._stream_synth_worker,
            args=(text_q, audio_q, stop_event),
            daemon=True,
        )
        self._play_thread = threading.Thread(
            target=self._stream_play_worker,
            args=(audio_q, stop_event),
            daemon=True,
        )
        self._synth_thread.start()
        self._play_thread.start()
        return True

    def push_stream(self, text):
        if self._text_queue is not None and text and text.strip():
            clean = clean_text_for_speech(text, fish_tags=getattr(self, "_fish_tags", False))
            if clean:
                self._pending_texts.append(clean)
                if self._current_stop_event is not None:
                    self._current_stop_event.has_speech = True   # bu akışa söylenecek söz verildi (ölçüm)
            self._text_queue.put(text)

    def end_stream(self):
        if self._text_queue is not None:
            try:
                self._text_queue.put_nowait(None)
            except Exception:
                _swallowed()

    def speak(self, text, block=False, interrupt=True):
        """Metni seslendirir.

        interrupt=False: arka plan/izleme sesi mevcut konuşmayı ASLA kesmez
        (konuşma varsa istek sessizce düşer). Sohbet cevapları varsayılan
        interrupt=True ile konuşur; kullanıcı zaten konuşuyorsa yine başlamaz.
        """
        clean = clean_text_for_speech(text, fish_tags=getattr(self, "_fish_tags", False))
        if not clean:
            return False
        if not interrupt and (self._speaking or self._user_is_speaking()):
            return False

        if self.start_stream() is False:
            return False  # kullanıcı konuşuyor; üstüne konuşma
        parts = [clean] if len(clean) < 220 else [p.strip() for p in _SENTENCE_SPLIT_RE.split(clean) if p.strip()]
        for part in (parts or [clean]):
            self.push_stream(part)
        self.end_stream()

        if block and self._play_thread is not None:
            self._play_thread.join()
        return True

    def speak_cached(self, cache_key, text, block=False, interrupt=True):
        clean = clean_text_for_speech(text, fish_tags=getattr(self, "_fish_tags", False))
        if not clean:
            return False
        if not interrupt and (self._speaking or self._user_is_speaking()):
            return False

        self.stop()
        # Cached kısa bildirim barge ile kesilirse eski cevabın interrupt'ını
        # yanlışlıkla resume etme.
        self._last_interrupt = None

        cache_path = CACHE_DIR / f"{cache_key}_{self.voice_id}.wav"
        stop_event = threading.Event()
        self._current_stop_event = stop_event
        self._speaking = True

        t = threading.Thread(
            target=self._run_cached,
            args=(cache_path, clean, stop_event),
            daemon=True,
        )
        self._play_thread = t
        t.start()

        if block:
            t.join()
        return True

    def speak_random_cached(self, category, variants, block=False, interrupt=True):
        if not variants:
            return
        last_idx = self._last_variant_idx.get(category)
        choices = [i for i in range(len(variants)) if i != last_idx]
        idx = random.choice(choices) if choices else 0
        self._last_variant_idx[category] = idx
        self.speak_cached(f"{category}_{idx}", variants[idx], block=block, interrupt=interrupt)

    def get_epoch(self):
        return self._epoch

    def stop(self):
        self._epoch += 1
        if (self._speaking and self._current_stop_event is not None
                and getattr(self._current_stop_event, "has_speech", False)
                and self._audio_started_for is not self._current_stop_event
                and not self._current_stop_event.is_set()):
            _report_no_audio("cut")   # süren akış hiç ses çalmadan kesiliyor (barge-in / yeni söz)
        if self._current_stop_event is not None:
            self._current_stop_event.set()
        if self._text_queue is not None:
            try:
                self._text_queue.put_nowait(None)
            except Exception:
                _swallowed()
            self._text_queue = None
        if self._audio_queue is not None:
            try:
                self._audio_queue.put_nowait(None)
            except Exception:
                _swallowed()
            self._audio_queue = None

        with self._play_lock:
            self._ducked = False   # CT1 B4: kesme kısmayı sıfırlar (yeni akış da stop() ile başlar)
            if self._mixer_ready and pygame.mixer.get_init() and self._channel is not None:
                try:
                    self._channel.stop()
                except Exception:
                    _swallowed()
                try:
                    self._channel.set_volume(1.0)
                except (AttributeError, RuntimeError, TypeError):
                    _swallowed()

        # Telefonda çalan/kuyruktaki sesi de kes.
        try:
            jarvis_bridge.send_audio_stop()
        except Exception:
            _swallowed()

        # Kesme anında henüz oynatılmamış cümleler varsa kalan metni sakla.
        # _play_wav_bytes stop sırasında daha ayrıntılı bir kayıt yazarsa onu ezme.
        if self._speaking and self._pending_texts and not self._last_interrupt:
            pending = [t for t in self._pending_texts if t]
            if pending:
                self._last_interrupt = {
                    "cut_word": "",
                    "spoken_part": "",
                    "remaining": " ".join(pending),
                    "full_text": " ".join(self._spoken_texts + pending).strip(),
                }

        self._speaking = False
        self._stream_completed = False

    def stream_completed(self):
        """Son akış normal şekilde tamamlandı mı (barge/stop ile kesilmedi mi)?"""
        return self._stream_completed

    def resume_interrupted(self, extra=""):
        """Barge/stop ile kesilen cevabı kaldığı yerden okur.

        `extra`, stop anından sonra LLM'in ürettiği yeni cümlelerdir.
        """
        intr = self._last_interrupt or {}
        remaining = (intr.get("remaining") or "").strip()
        extra = (extra or "").strip()
        if remaining and extra:
            remaining = f"{remaining} {extra}"
        elif extra:
            remaining = extra
        if not remaining:
            return False
        # speak() -> start_stream() eski interrupt'ı temizler; metni önceden aldık.
        return self.speak(remaining, block=False, interrupt=True)

    def get_last_interrupt(self):
        return self._last_interrupt

    def clear_last_interrupt(self):
        self._last_interrupt = None

    def is_speaking(self):
        return self._speaking

    def duck(self, on: bool) -> None:
        """CT1 B4: çalan sesi `DUCK_VOLUME`'a kısar (on=True) ya da geri açar. Geri alınabilir; kesme değildir.
        Yalnız yerel (pygame) kanal: telefon köprüsünde ses düzeyi komutu yok, orada kesme barge tetiğiyle olur."""
        with self._play_lock:
            self._ducked = bool(on)
            if self._mixer_ready and pygame.mixer.get_init() and self._channel is not None:
                try:
                    self._channel.set_volume(DUCK_VOLUME if on else 1.0)
                except (AttributeError, RuntimeError, TypeError):
                    _swallowed()

    def is_ducked(self) -> bool:
        return bool(getattr(self, "_ducked", False))

    def echo_texts(self):
        """CT1 B4 (yankı süzgeci): (o an ÇALAN cümleler, son söz metni = az önce biten + çalan). Henüz söylenmemiş
        (sıradaki) cümleler girmez: Eray onları duymadı, yankısı da olamaz."""
        playing = str(getattr(self, "_now_playing", "") or "")
        spoken = list(getattr(self, "_spoken_texts", None) or [])[-1:]
        return ([playing] if playing else []), " ".join(spoken + ([playing] if playing else []))

    def close(self):
        self.stop()
        self._reset_ws()
        try:
            self._http.close()
        except Exception:
            _swallowed()
        with self._play_lock:
            if self._mixer_ready and pygame.mixer.get_init():
                try:
                    pygame.mixer.quit()
                except Exception:
                    _swallowed()
                self._mixer_ready = False
                self._channel = None