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
import contextlib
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
from voice import loudness


CACHE_DIR = Path(__file__).resolve().parent / "cache"
# CT1 B4 (mühendislik): Lucy konuşurken Eray'ın sesi gelince çalan ses bu düzeye KISILIR (geri alınabilir; kesme
# barge tetiğinde/Anlama'nın "durdur"unda). Duyulur kalır, mikrofona dönen yankısı düşer.
DUCK_VOLUME = 0.25

_EMOJI_RE = re.compile(
    "["
    "\U0001F000-\U0001FAFF"   # pictographs, symbols, flags, enclosed alphanumerics, emoticons, transport, supplemental
    "\U00002600-\U000027BF"
    "\U0000FE00-\U0000FE0F"   # variation selectors
    "\U0000200D\U000020E3"    # zero-width joiner, keycap
    "\U0000203C\U00002049\U00002122\U00002139\U00002194-\U000021AA"
    "\U0000231A-\U000023FF\U000024C2\U000025AA-\U000025FE\U00002B00-\U00002BFF"
    "\U00003030\U0000303D\U00003297\U00003299"
    "\U000E0020-\U000E007F"   # tag characters (subdivision flags)
    "]+",
    flags=re.UNICODE,
)
# Any `[word: ...]` control tag, whatever its family (anim, ifade, tavir, sitem, a family added tomorrow): format work.
# Closed, or open to the end of the text when the model left it unclosed. Fish delivery tags have no colon.
_CONTROL_TAG_RE = re.compile(r"\[\s*[^\W\d_][\w -]{0,23}\s*:[^\]\n]*(?:\]|$)", flags=re.MULTILINE)
# Üç nokta (...) cümle sonu değildir; TTS metni "Hmm.." gibi bozuk parçalara bölünmesin.
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])(?<!\.\.)\s+|\n+")


def split_sentences(text) -> list:
    """The text as the stream's sentences (format work): a resumed line is pushed one clip per sentence, never as one
    long clip (2026-12-13 voice harness: a resumed remainder played as ONE 41 s clip)."""
    return [p.strip() for p in _SENTENCE_SPLIT_RE.split(str(text or "")) if p.strip()]

# --- Fish Audio S2 / drama-3 doğal dil kontrolü -------------------------------
# `[whisper]`, `[laugh]` gibi köşeli parantezli etiketler seslendirilmez, ton olarak
# yorumlanır (Fish dokümanı: S2 ailesi doğal dil kontrolü; drama-3 aynı istek şemasını
# kullanır). Yalnız whitelist etiketleri TTS'e geçer; [anim: ...], [ifade: ...], [SESSIZ]
# ve atıf/ID parantezleri her durumda silinir.
from core.turn.display import TONE_ALIASES as _FISH_TAG_ALIASES, TONES as _FISH_TAGS_KEEP  # noqa: E402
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


def _report_no_audio(kind: str, stop_event) -> None:
    """Gecikme ölçümüne: bir akış hiç ses çalmadan kesildi ("cut") ya da bitti ("failed")."""
    try:
        from core import latency
        context = getattr(stop_event, "latency_context", None)
        if context is None or context["kind"] != "status":
            report = latency.audio_cut if kind == "cut" else latency.audio_failed
            if context and context.get("turn_id"):
                report(turn_id=context["turn_id"])
            else:
                report()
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
    cleaned = _CONTROL_TAG_RE.sub(" ", cleaned)   # every other `[word: ...]` control tag, closed or not
    if fish_tags:
        # Fish S2/drama-3: whitelist etiketleri koru ([laugh] vb.), gerisini sil.
        cleaned = _FISH_TAG_RE.sub(_fish_tag_sub, cleaned)
        # Whitelist dışı (40+ karakter) parantez artıklarını temizle, sonra etiketleri geri koy.
        cleaned = re.sub(r"\[[^\]\n]{1,80}\]", " ", cleaned)
        cleaned = re.sub(r"[\[\]]", " ", cleaned)   # a stray bracket (a tag cut by a sentence split) is never spoken
        cleaned = _restore_fish_tags(cleaned)
    else:
        cleaned = re.sub(r"\[[^\]\n]{1,80}\]", " ", cleaned)
        cleaned = re.sub(r"[\[\]]", " ", cleaned)
    cleaned = _EMOJI_RE.sub("", cleaned)
    cleaned = cleaned.replace("**", "").replace("__", "").replace("~~", "")
    for _md in ("*", "#", "`", "|"):
        cleaned = cleaned.replace(_md, " ")
    cleaned = cleaned.replace("—", ", ").replace("–", ", ")
    cleaned = re.sub(r"^\s*[-*#]+\s*", "", cleaned, flags=re.MULTILINE)
    # Fish/Cartesia'ya SSML <break> gönderme: düz metin olarak okunabiliyordu.
    # Bağımsız `(Etiket: metin)` sahne notu: yalnız dış parantez tek dengeli grup,
    # kısa Unicode harf/boşluk etiketi ve boş olmayan içerik. Anahtar kelime yok.
    _aside = re.sub(r"\s+", " ", cleaned).strip()
    while _aside.startswith("["):
        _tag_end = _aside.find("]")
        if _tag_end <= 0 or _aside[1:_tag_end].strip().lower() not in _FISH_TAGS_KEEP:
            break
        _aside = _aside[_tag_end + 1:].lstrip()
    while _aside and _aside[-1] in ".!?…,;:":
        _aside = _aside[:-1].rstrip()
    if _aside.startswith("(") and _aside.endswith(")"):
        _inner = _aside[1:-1]
        if "(" not in _inner and ")" not in _inner:
            _colon = _inner.find(":")
            if _colon > 0:
                _label = _inner[:_colon].strip()
                _content = _inner[_colon + 1:].strip()
                if (_content and 1 <= len(_label) <= 24
                        and all(_c.isalpha() or _c == " " for _c in _label)):
                    return ""
    # Üç noktayı kısa doğal duraklama için virgüle çevir.
    cleaned = re.sub(r"(?:\.{3,}|…+)", ", ", cleaned); cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if not re.search(r"[0-9a-zA-ZçğıöşüÇĞİÖŞÜ]", cleaned):
        return ""
    return cleaned


def _show_subtitle(text: str, dur_sec: float) -> None:
    """Sentence-level subtitle (core/stage; off unless `ui.subtitles`): the sentence that just started playing."""
    try:
        from core import stage
        stage.subtitle(text, float(dur_sec) * 1000.0)
    except Exception:  # noqa: BLE001 - a subtitle never breaks speech
        _swallowed()


def _clear_subtitle() -> None:
    try:
        from core import stage
        stage.subtitle_clear()
    except Exception:  # noqa: BLE001
        _swallowed()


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


class _Clip(bytes):
    """WAV bytes that remember the exact text sent to the TTS (the delivery tags included), so the playback side can log
    and tell what the clip was asked to sound like. Behaves as plain bytes everywhere else."""
    sent = ""


def _tag_clip(wav, text):
    if wav is None:
        return None
    clip = _Clip(wav)
    clip.sent = str(text or "")
    return clip


def _canli(key, default):
    """A `canli_soz.*` setting (core/config); `default` if the config layer is unavailable (a bare test import)."""
    try:
        from core import config
        return config.get(key, default)
    except Exception:  # noqa: BLE001 - a settings read must never stop speech
        return default


PREFETCH_TTL_SEC = 15.0   # engineering: a held sentence's clip older than this is never used (the held turn is long over)
_PREFETCH_LOCK = threading.Lock()
_ACTIVE = None   # the process's voice (`JarvisSpeaker`), for `prefetch_held` (core/turn/speech.py has no speaker handle)


def prefetch_held(text) -> bool:
    """Start synthesizing a sentence that is HELD (the spoken chat stream's first sentence waits for the understanding's
    verdict: core/turn/lane.py). Nothing is played: the clip is used only if the same sentence is pushed to a stream soon.
    False = nothing started (no voice in this process, switch off, empty text)."""
    sp = _ACTIVE
    if sp is None:
        return False
    try:
        return bool(sp.prefetch(text))
    except Exception:  # noqa: BLE001 - a speed-up must never stop speech
        _swallowed()
        return False


_CLIP_FALLBACK_CPS = 13.0   # engineering: speech rate used to estimate a clip whose header cannot be read


def _wav_seconds(wav, text=""):
    """Length of a WAV clip in seconds from its header (RIFF `fmt ` byte rate + `data` size clamped to the bytes really
    there, so a streaming header with a bogus size cannot inflate it). Unreadable -> estimated from the text length."""
    try:
        b = bytes(wav)
        if b[:4] == b"RIFF" and b[8:12] == b"WAVE":
            pos, byte_rate = 12, 0
            while pos + 8 <= len(b):
                cid, size = b[pos:pos + 4], struct.unpack("<I", b[pos + 4:pos + 8])[0]
                body = pos + 8
                if cid == b"fmt " and body + 12 <= len(b):
                    byte_rate = struct.unpack("<I", b[body + 8:body + 12])[0]
                elif cid == b"data":
                    if byte_rate > 0:
                        left = len(b) - body
                        return max(0.0, (left if size == 0 or size > left else size) / float(byte_rate))
                    break
                pos = body + size + (size & 1)
    except Exception:  # noqa: BLE001 - falls through to the estimate
        _swallowed()
    return max(0.2, len(str(text or "")) / _CLIP_FALLBACK_CPS)


AUDIO_OVERRUN_SEC = 4.0  # engineering (slice 6h): a sound still "playing" this long after its own length means a dead output device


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
        self._prefetch_job = None   # `prefetch`: the clip of a held sentence being bought before it is released
        self._ensure_mixer()
        global _ACTIVE
        _ACTIVE = self
        loudness.mark_ready()   # she has a voice in this process: `voice/self_facts` may tell her so
        try:   # slice 6h: Windows sleep / lock / resume can leave the mixer's output device dead: open it fresh at resume
            from core import liveness
            liveness.on_resume(self._on_resume)
        except Exception:  # noqa: BLE001 - audio device trouble must never stop speech or the resume hook
            _swallowed()

    def _ensure_mixer(self):
        if not self._mixer_ready:
            pygame.mixer.init(frequency=44100)
            pygame.mixer.set_num_channels(8)
            self._channel = pygame.mixer.Channel(0)
            self._mixer_ready = True

    def reinit_mixer(self, why: str = "") -> None:
        """Slice 6h: the audio output device can die under a running mixer (sleep/resume, headset unplugged, default device
        changed): SDL keeps the channel "busy" and nothing is heard. Open the mixer afresh on the current default output."""
        try:
            from core.system_log import system_log
            system_log("warning", "speaker", f"ses çıkışı yeniden açılıyor: {why}")
        except Exception:  # noqa: BLE001 - audio device trouble must never stop speech or the resume hook
            _swallowed()
        with self._play_lock:
            try:
                if self._channel is not None:
                    self._channel.stop()
            except Exception:  # noqa: BLE001 - audio device trouble must never stop speech or the resume hook
                _swallowed()
            try:
                pygame.mixer.quit()
            except Exception:  # noqa: BLE001 - audio device trouble must never stop speech or the resume hook
                _swallowed()
            self._mixer_ready = False
            self._channel = None
            try:
                self._ensure_mixer()
            except Exception:   # no output device at all right now: the next play() tries again through `_ensure_mixer`  # noqa: BLE001 - audio device trouble must never stop speech or the resume hook
                _swallowed()

    def _on_resume(self) -> None:
        if not self._speaking:
            self.reinit_mixer("sistem uykudan/kilitten döndü")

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
                return _tag_clip(wav, text)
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

    def _play_wav_bytes(self, wav_bytes, stop_event, text="", sub_text=""):
        if not wav_bytes or (stop_event is not None and stop_event.is_set()):
            return
        _t_enter = time.perf_counter()   # perf slice: play_prep = decode + envelope + emotion + state, up to first audio
        _sent = getattr(wav_bytes, "sent", "")
        # Every clip comes out at one level (+ her own level setting), whatever delivery the TTS rendered; the phone gets
        # the same levelled clip. Unreadable clips pass untouched.
        wav_bytes, _clip = loudness.condition(wav_bytes)
        try:
            sound = pygame.mixer.Sound(io.BytesIO(wav_bytes))
            total_dur = max(0.2, float(sound.get_length() or 1.0))
            out_wav = wav_bytes   # what actually reaches an output device (PC mixer or the phone)
            if loudness.silent_output():
                # JARVIS_SILENT_OUTPUT (driven test copy): same clip length, every sample zero; the lip-sync envelope below
                # and all waits, logs and barge state still come from the real clip.
                out_wav = loudness.silence(wav_bytes, total_dur)
                sound = pygame.mixer.Sound(io.BytesIO(out_wav))
        except Exception as err:
            print(f"SES ÇÖZME HATASI > {err}")
            return

        envelope = jarvis_bridge.compute_rms_envelope(wav_bytes, fps=40)
        tone = jarvis_bridge.compute_mouth_tone(wav_bytes, fps=40)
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
        try:
            from body import unity_link
            unity_link.say_bytes(wav_bytes, _emo if text else "")   # her Unity body speaks this clip with her
        except (ImportError, OSError, ValueError, TypeError, RuntimeError):
            _swallowed()
        jarvis_bridge.set_state("speaking")
        # Komut telefondan geldiyse ve telefon sesi açıksa ses yalnızca telefonda çalar (PC susar).
        # Telefon bağlı değilse ya da sesi açmadıysa otomatik olarak PC hoparlörüne düşer.
        routed_phone = False
        try:
            import server
            if server.audio_goes_to_phone():
                routed_phone = jarvis_bridge.send_audio(out_wav, text) > 0
        except Exception:
            _swallowed()

        start_t = time.monotonic()
        _gain = 1.0
        started_now = False
        with self._play_lock:
            if stop_event is not None and stop_event.is_set():
                jarvis_bridge.send_amplitude(0.0)
                jarvis_bridge.set_state("idle")
                return
            if not routed_phone:
                self._ensure_mixer()
                _gain = _expression_gain()
                sound.set_volume(_gain)
                self._channel.play(sound)
                # CT1 B4: kanal sesi her çalmada kısma durumuna göre (kısma sürerken sonraki cümle de kısık).
                try:
                    self._channel.set_volume(DUCK_VOLUME if self.is_ducked() else 1.0)
                except (AttributeError, RuntimeError, TypeError):
                    _swallowed()
            if self._audio_started_for is not stop_event:
                self._audio_started_for = stop_event
                started_now = True

        if started_now:
            try:
                from core import latency
                latency.audio_started(async_io=True, context=getattr(stop_event, "latency_context", None),
                                      at=time.monotonic(), text=text, tts_synth=getattr(stop_event, "synth_ms", None),
                                      play_prep=(time.perf_counter() - _t_enter) * 1000)
            except Exception:
                _swallowed()

        loudness.record(_clip, sent=_sent, expr_gain=_gain, text=text)   # what this clip measured + one log line
        self._now_playing = text or ""   # CT1 B4: yankı süzgeci yalnız ÇALAN cümleyle karşılaştırır
        _show_subtitle(text or sub_text, total_dur)
        try:
            while stop_event is None or not stop_event.is_set():
                if routed_phone:
                    busy = (time.monotonic() - start_t) < total_dur
                else:
                    with self._play_lock:
                        busy = self._channel is not None and self._channel.get_busy()
                if not busy:
                    break
                if not routed_phone and (time.monotonic() - start_t) > total_dur + AUDIO_OVERRUN_SEC:
                    # The sound should have finished long ago yet the channel is "busy": its output device is dead.
                    self.reinit_mixer("ses kanalı süresi geçtiği halde bitmedi")
                    break
                if envelope:
                    idx = min(len(envelope) - 1, int((time.monotonic() - start_t) * 40))
                    jarvis_bridge.send_amplitude(envelope[idx], tone[idx] if idx < len(tone) else None)
                wait = getattr(stop_event, "wait", None)
                if callable(wait):
                    wait(0.025)
                else:
                    time.sleep(0.025)
        finally:
            self._now_playing = ""
            jarvis_bridge.send_amplitude(0.0)
            jarvis_bridge.set_state("idle")

        if stop_event is not None and stop_event.is_set():
            _clear_subtitle()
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
                        # facts of the cut for her choice afterwards (`live_voice.cut_facts`)
                        "said_n": len(self._spoken_texts),
                        "last_said": self._spoken_texts[-1] if self._spoken_texts else "",
                        "at": time.time(),
                    }
        else:
            if text:
                self._spoken_texts.append(text)
                if text in self._pending_texts:
                    self._pending_texts.remove(text)

    # ---- Living speech seams (canli_soz): per-stream state lives on the stream's stop_event ----
    # living_on (flag on AND the caller asked for a living stream), gen (generation of the queued words; a clip whose gen
    # differs from stop_event.gen is superseded and never plays), superseded, lock (RLock: gen bump + queue drain are one
    # step), text_q / audio_q (the stream's queues), play_until (monotonic end of the clip being played), composed_at,
    # basis (set by the step-3 watcher). Every reader below uses getattr defaults: a bare Event runs the flag-off path.
    @staticmethod
    def _living_mode(stop_event) -> bool:
        return bool(getattr(stop_event, "living_on", False))

    @staticmethod
    def _stream_lock(stop_event):
        return getattr(stop_event, "lock", None) or contextlib.nullcontext()

    @staticmethod
    def _clip_sec(wav, text="") -> float:
        """Seconds of a synthesized clip, from its WAV header (no pygame decode)."""
        return _wav_seconds(wav, text)

    def _ahead_sec(self, stop_event, audio_q=None) -> float:
        """Audio already bought but not yet heard: the rest of the clip playing + the current-gen clips queued."""
        q = audio_q if audio_q is not None else getattr(stop_event, "audio_q", None)
        ahead = max(0.0, float(getattr(stop_event, "play_until", 0.0) or 0.0) - time.monotonic())
        if q is None:
            return ahead
        gen = getattr(stop_event, "gen", 0)
        with q.mutex:
            items = list(q.queue)
        for it in items:
            if isinstance(it, tuple) and len(it) == 4 and it[0] == gen:
                ahead += float(it[3] or 0.0)
        return ahead

    @staticmethod
    def _canli_log(msg, level="info") -> None:
        try:
            from core.system_log import system_log
            system_log(level, "canli_soz", msg, echo_console=False)
        except Exception:  # noqa: BLE001 - a log line is a convenience
            _swallowed()

    def _hold_for_decision(self, stop_event) -> None:
        """Called by the play worker before it takes the next clip of a living stream (a clip boundary). While a mid-line
        decision of hers is in flight it waits here, at most `canli_soz.hold_max_sec` and at most ONCE per decision
        (engineering: a freeze guard), checking the stream every 25 ms so a barge-in ends it at once. No decision in
        flight -> returns immediately (a stream with no watcher state, e.g. a bare Event, never holds)."""
        if not getattr(stop_event, "deciding", False):
            return
        token = getattr(stop_event, "dec_id", 0)
        if getattr(stop_event, "held_id", None) == token:
            return
        stop_event.held_id = token
        cap = max(0.0, float(_canli("canli_soz.hold_max_sec", 1.0)))
        t0 = time.monotonic()
        while (not stop_event.is_set() and getattr(stop_event, "deciding", False)
               and getattr(stop_event, "dec_id", 0) == token and time.monotonic() - t0 < cap):
            stop_event.wait(0.025)
        waited = time.monotonic() - t0
        if stop_event.is_set():
            return
        landed = not getattr(stop_event, "deciding", False) or getattr(stop_event, "dec_id", 0) != token
        if not landed:
            stop_event.late_id = token   # the decision will land after the hold: `gec_karar`
        self._canli_log(f"bekleme sn={waited:.2f} sonuc={'geldi' if landed else 'zaman_asimi'}")

    def _drop_old_clip(self, stop_event, gen, text="") -> None:
        self._canli_log(f"atildi_eski_klip gen={gen} su_an={getattr(stop_event, 'gen', 0)} «{str(text)[:60]}»")

    # ---- The world watcher: senses a change on the screen while she speaks, asks her, applies her answer ----
    # Code senses (scene_since), holds a boundary (_hold_for_decision) and does what she wrote (_apply_decision); every
    # choice of words is hers (core/living_speech.decide). A stream is `living` only when canli_soz.enabled and the caller
    # did not say living=False (a red-line question is never revised).
    def _snapshot(self, stop_event):
        """(spoken, current, unsaid) of this stream now: sentences heard, the clip being said, queued-but-unsaid."""
        spoken = [t for t in list(self._spoken_texts) if t]
        current = getattr(stop_event, "current_text", "") or ""
        unsaid = [t for t in list(self._pending_texts) if t]
        if current and current in unsaid:
            unsaid.remove(current)
        return spoken, current, unsaid

    @staticmethod
    def _unsaid_sec(stop_event, unsaid) -> float:
        """Estimate of how long the unsaid sentences take aloud: this stream's measured speed (13 chars/s until a clip played)."""
        chars = sum(len(t) for t in unsaid)
        sec = float(getattr(stop_event, "spoken_sec", 0.0) or 0.0)
        cps = (float(getattr(stop_event, "spoken_chars", 0)) / sec) if sec > 0.5 else _CLIP_FALLBACK_CPS
        return chars / max(1.0, cps)

    @staticmethod
    def _basis_for(stop_event, scene_since):
        """The picture the line is judged against: the frame she LOOKED at (`picture_at`, nearest ring frame) when the
        caller knew when that was, else the newest frame at or before the time the words were composed."""
        seen = getattr(stop_event, "picture_at", None)
        if seen is not None:
            return scene_since.basis_at(float(seen), nearest=True)
        return scene_since.basis_at(stop_event.composed_at)

    def _world_watch(self, stop_event):
        """Per-stream watcher thread (started by start_stream when the stream is living_on): samples the screen against
        the picture she composed against, every `canli_soz.poll_sec`, and starts one decision per material change while
        unsaid text exists and no decision is in flight. Never raises."""
        try:
            from perception import scene_since
        except Exception:  # noqa: BLE001 - no sense, no watcher: the line simply goes on
            _swallowed()
            return
        poll = max(0.05, float(_canli("canli_soz.poll_sec", 0.5)))
        abandon = 2.0 * float(_canli("canli_soz.timeout_sec", 4.0)) + 2.0   # engineering: a hung call must not freeze the watcher
        try:
            stop_event.basis = self._basis_for(stop_event, scene_since)
        except Exception:  # noqa: BLE001
            _swallowed()
        while not stop_event.wait(poll):
            if getattr(stop_event, "play_done", False):
                break
            try:
                if getattr(stop_event, "deciding", False):
                    if time.monotonic() - float(getattr(stop_event, "dec_t0", 0.0)) > abandon:
                        with self._stream_lock(stop_event):
                            stop_event.dec_id += 1   # its answer, if it ever comes, is late and is dropped
                            stop_event.deciding = False
                        self._canli_log(f"karar_yok sebep=takildi sn>{abandon:.0f}")
                    continue
                basis = getattr(stop_event, "basis", None)
                if basis is None:
                    if not getattr(stop_event, "baseless_logged", False):   # engineering log, once per stream
                        stop_event.baseless_logged = True
                        self._canli_log("bazsiz (kare halkasi bos: Omni kapali/duraklatilmis; soz izlenmeden suruyor)")
                    stop_event.basis = self._basis_for(stop_event, scene_since)
                    continue
                miss = None if getattr(stop_event, "miss_logged", False) else []
                change = scene_since.changed(basis, miss=miss)
                if miss:   # engineering log, once per stream: the picture moved, but only as much as it usually does
                    stop_event.miss_logged = True
                    ham, esik, olagan = miss[0]
                    self._canli_log(f"bastirildi ham={ham} esik={esik} olagan={olagan} (ekranin kendi olagan hareketi)")
                if change is not None:
                    self._start_decision(stop_event, change)
            except Exception:  # noqa: BLE001 - a failed look must not stop the speech
                _swallowed()

    def _start_decision(self, stop_event, change) -> None:
        spoken, current, unsaid = snap = self._snapshot(stop_event)
        if not unsaid:
            if not getattr(stop_event, "bare_logged", False):
                stop_event.bare_logged = True
                self._canli_log(f"degisim ham={change.ham} esik={change.threshold} sirada=0 (karar yok)")
            return
        with self._stream_lock(stop_event):
            if stop_event.is_set() or getattr(stop_event, "play_done", False) or getattr(stop_event, "deciding", False):
                return
            stop_event.dec_id += 1
            token = stop_event.dec_id
            stop_event.deciding = True
            stop_event.dec_t0 = time.monotonic()
        frac = "?" if change.frac is None else f"%{round(change.frac * 100)}"
        self._canli_log(f"degisim ham={change.ham} esik={change.threshold} fark={frac} baslik={int(bool(change.title_changed))} "
                        f"gorsel={int(bool(change.visual))} | soylenen={len(spoken)} sirada={len(unsaid)}")
        threading.Thread(target=self._decide_worker, args=(stop_event, token, snap, change), daemon=True).start()

    def _decide_worker(self, stop_event, token, snap, change) -> None:
        """Ask her (one `live` call, off the speech threads; the current clip keeps playing), then land the answer."""
        t0 = time.monotonic()
        decision = None
        try:
            from core import living_speech
            scene = pace = None
            try:
                from core import watch_react
                scene = watch_react.last_scene()
            except Exception:  # noqa: BLE001
                _swallowed()
            try:
                from perception import scene_since
                pace = scene_since.pace()
            except Exception:  # noqa: BLE001
                _swallowed()
            spoken, current, unsaid = snap
            decision = living_speech.decide(spoken, current, unsaid, change, pace=pace,
                                            unsaid_sec=self._unsaid_sec(stop_event, unsaid), scene=scene)
        except Exception:  # noqa: BLE001 - no decision: the queue goes on as it is
            _swallowed()
        try:
            self._land_decision(stop_event, token, snap, change, decision, time.monotonic() - t0)
        except Exception:  # noqa: BLE001
            _swallowed()
        finally:
            with self._stream_lock(stop_event):
                if getattr(stop_event, "dec_id", 0) == token:
                    stop_event.deciding = False

    def _land_decision(self, stop_event, token, snap, change, decision, sec) -> None:
        with self._stream_lock(stop_event):
            if stop_event.is_set():
                return   # barge-in / a new stream: nothing of it is applied
            if getattr(stop_event, "dec_id", 0) != token:
                self._canli_log(f"gec_karar atildi sebep=terk_edildi sn={sec:.2f}")
                return
            late = getattr(stop_event, "late_id", None) == token
            try:   # she has now seen these frames (also when no answer came: the same change must not ask her again)
                from perception import scene_since
                if getattr(stop_event, "basis", None) is not None:
                    stop_event.basis = scene_since.advance(stop_event.basis, change)
            except Exception:  # noqa: BLE001
                _swallowed()
            if decision is None:
                self._canli_log(f"karar_yok sn={sec:.2f} (cevap gelmedi; soz oldugu gibi surer)")
                return
            outcome, detail = self._apply_decision(stop_event, decision, snap)
        model = getattr(decision, "model", "")
        usd = float(getattr(decision, "usd", 0.0) or 0.0)
        if outcome == "atildi":
            self._canli_log(f"gec_karar atildi sebep={detail} sn={sec:.2f}" if late else
                            f"karar model={model} sn={sec:.2f} usd={usd:.5f} sonuc=atildi sebep={detail}")
            return
        if late:
            self._canli_log(f"gec_karar uygulandi sn={sec:.2f}")
        self._canli_log(f"karar model={model} sn={sec:.2f} usd={usd:.5f} sonuc={outcome} yeni=«{decision.text[:80]}»")
        try:   # her tags in a line that is voiced reach their owners (will / mood / body); a changed line is remembered
            from core import live_voice
            live_voice._note_tags(decision.raw)
            if outcome == "degisti" and decision.text:
                from core.mind import voice_gate
                voice_gate.remember(decision.text, "canli_soz")
        except Exception:  # noqa: BLE001
            _swallowed()

    def _apply_decision(self, stop_event, decision, snapshot):
        """Do what she wrote, to what is still unsaid NOW (the snapshot may be a few clips old). Returns (outcome, detail):
        "ayni" (her words repeat the unsaid: nothing changes), "sustu" (nothing follows the current sentence), "degisti"
        (her words replace the rest), or "atildi" (stopped / finished / the queue moved on: nothing applied).
        The current clip always ends naturally. Under the stream lock: bump the generation (any old clip still in flight is
        dropped at its next gate), drain both queues, re-queue the clips she kept as the new generation, push her new
        sentences, end the stream behind them (the brain's tail of the replaced line is ignored: `superseded`), rewrite
        `_pending_texts`."""
        from core import living_speech

        text_q, audio_q = getattr(stop_event, "text_q", None), getattr(stop_event, "audio_q", None)
        if text_q is None or audio_q is None:
            return "atildi", "kuyruk_yok"
        snap_unsaid = list(snapshot[2])
        with self._stream_lock(stop_event):
            if stop_event.is_set():
                return "atildi", "durduruldu"
            if getattr(stop_event, "play_done", False):
                return "atildi", "akis_bitti"
            current = getattr(stop_event, "current_text", "") or ""
            now_unsaid = [t for t in list(self._pending_texts) if t]
            if current and current in now_unsaid:
                now_unsaid.remove(current)
            # the unsaid she saw is a suffix-aligned prefix of what is unsaid now (clips were said, the brain may have added)
            d = next((k for k in range(len(snap_unsaid) + 1) if now_unsaid[:len(snap_unsaid) - k] == snap_unsaid[k:]), None)
            if d is None:
                return "atildi", "kuyruk_degisti"
            if d >= len(snap_unsaid):
                return "atildi", "sirada_kalmadi"
            keep_n, new = living_speech.split_kept(snap_unsaid, decision.text)
            if not new and keep_n >= len(snap_unsaid):
                return "ayni", ""
            keep_eff = max(0, keep_n - d)
            kept = now_unsaid[:keep_eff]
            fish = getattr(self, "_fish_tags", False)
            new_pairs = [(s, clean_text_for_speech(s, fish_tags=fish)) for s in new]
            new_pairs = [(raw, clean) for raw, clean in new_pairs if clean]

            old_gen = getattr(stop_event, "gen", 0)
            stop_event.gen = gen = old_gen + 1
            stop_event.superseded = True
            clips = []
            while True:
                try:
                    it = audio_q.get_nowait()
                except queue.Empty:
                    break
                if isinstance(it, tuple) and len(it) == 4:
                    clips.append(it)   # (the `None` sentinel is dropped: the stream is ended again below)
            keep_clips, matching = [], True
            for it in clips:
                if matching and len(keep_clips) < len(kept) and it[0] == old_gen and it[1] == kept[len(keep_clips)]:
                    keep_clips.append((gen, it[1], it[2], it[3]))
                else:
                    matching = False
                    self._drop_old_clip(stop_event, it[0], it[1])
            resynth = kept[len(keep_clips):]
            while True:
                try:
                    text_q.get_nowait()
                except queue.Empty:
                    break
            for c in keep_clips:
                audio_q.put(c)
            for t in resynth:
                text_q.put((gen, t))
            for raw, _clean in new_pairs:
                text_q.put((gen, raw))
            if getattr(stop_event, "synth_done", False):
                # the synth worker already ended (it had seen the whole line): start one for what must still be bought
                if resynth or new_pairs:
                    stop_event.synth_done = False
                    text_q.put(None)
                    self._synth_thread = threading.Thread(target=self._stream_synth_worker,
                                                          args=(text_q, audio_q, stop_event), daemon=True)
                    stop_event.synth_thread = self._synth_thread
                    self._synth_thread.start()
                else:
                    audio_q.put_nowait(None)
            else:
                text_q.put(None)
            self._pending_texts[:] = ([current] if current else []) + kept + [clean for _raw, clean in new_pairs]
        if not new_pairs and not kept:
            return "sustu", ""
        return "degisti", ""

    def _stream_synth_worker(self, text_q, audio_q, stop_event):
        living = self._living_mode(stop_event)
        ahead_cap = float(_canli("canli_soz.ahead_sec", 2.0)) if living else 0.0
        closed = False   # True once the end of the audio was told under the stream lock (living, natural end of the text)
        try:
            while not stop_event.is_set():
                if living:
                    # One sentence ahead (engineering): buy the next clip only when less than ahead_sec of audio is waiting.
                    # Waiting happens BEFORE taking the text, so unsynthesized sentences stay in text_q (drainable).
                    while not stop_event.is_set() and self._ahead_sec(stop_event, audio_q) >= ahead_cap:
                        stop_event.wait(0.05)
                    if stop_event.is_set():
                        break
                try:
                    sentence = text_q.get(timeout=0.1)
                except queue.Empty:
                    continue

                gen = getattr(stop_event, "gen", 0)
                if isinstance(sentence, tuple):   # living stream: (gen, text), tagged by push_stream under the stream lock
                    gen, sentence = sentence

                if sentence is None and living and not stop_event.is_set():
                    # The end of the text. Under the stream lock: if a decision pushed her new sentences behind the
                    # sentinel it replaced, go on; else this worker is done and the end of the audio is told in one step
                    # (a decision that lands later starts a new worker: `synth_done`).
                    with self._stream_lock(stop_event):
                        if not text_q.empty():
                            continue
                        stop_event.synth_done = True
                        audio_q.put_nowait(None)
                        closed = True
                    break

                if sentence is None or stop_event.is_set():
                    break

                if living and gen != getattr(stop_event, "gen", 0):
                    self._drop_old_clip(stop_event, gen, sentence)   # words of a replaced line, never bought
                    continue

                clean = clean_text_for_speech(sentence, fish_tags=getattr(self, "_fish_tags", False))
                if not clean:
                    continue

                _t_syn = time.perf_counter()
                wav_bytes = self._take_prefetch(clean, stop_event)   # bought while the sentence was held (lane gate)
                if wav_bytes is None and not stop_event.is_set():
                    wav_bytes = self._synthesize_bytes(clean, stop_event)
                if not hasattr(stop_event, "synth_ms") and wav_bytes:
                    stop_event.synth_ms = (time.perf_counter() - _t_syn) * 1000   # first chunk only (latency span)
                if wav_bytes and not stop_event.is_set():
                    if not living:
                        audio_q.put((clean, wav_bytes))
                        continue
                    dur = self._clip_sec(wav_bytes, clean)
                    with self._stream_lock(stop_event):
                        if gen == getattr(stop_event, "gen", 0):
                            audio_q.put((gen, clean, wav_bytes, dur))
                            continue
                    self._drop_old_clip(stop_event, gen, clean)   # synthesized while a decision replaced the line
        finally:
            if not closed:
                try:
                    with self._stream_lock(stop_event):
                        if living:
                            stop_event.synth_done = True
                        audio_q.put_nowait(None)
                except Exception:
                    _swallowed()

    def _stream_play_worker(self, audio_q, stop_event):
        living = self._living_mode(stop_event)
        try:
            while not stop_event.is_set():
                if living:
                    self._hold_for_decision(stop_event)
                try:
                    wav_bytes = audio_q.get(timeout=0.1)
                except queue.Empty:
                    continue

                if wav_bytes is None and living and not stop_event.is_set():
                    # The end mark. A decision may have started a new synth worker after it was put: then it is stale.
                    with self._stream_lock(stop_event):
                        if not getattr(stop_event, "synth_done", True) or not audio_q.empty():
                            continue
                        stop_event.play_done = True
                    break

                if wav_bytes is None or stop_event.is_set():
                    break

                if isinstance(wav_bytes, tuple) and len(wav_bytes) == 4:
                    gen, cur_text, raw_wav, dur = wav_bytes
                    with self._stream_lock(stop_event):   # the gen check and "this clip is now being said" are one step
                        stale = gen != getattr(stop_event, "gen", 0)
                        if not stale:
                            stop_event.current_text = cur_text
                            stop_event.play_until = time.monotonic() + float(dur or 0.0)
                    if stale:
                        self._drop_old_clip(stop_event, gen, cur_text)
                        continue
                    try:
                        self._play_wav_bytes(raw_wav, stop_event, text=cur_text)
                    finally:
                        with self._stream_lock(stop_event):
                            stop_event.play_until = 0.0
                            stop_event.current_text = ""
                            if not stop_event.is_set():
                                stop_event.spoken_chars = getattr(stop_event, "spoken_chars", 0) + len(cur_text or "")
                                stop_event.spoken_sec = getattr(stop_event, "spoken_sec", 0.0) + float(dur or 0.0)
                    continue
                if isinstance(wav_bytes, tuple):
                    cur_text, raw_wav = wav_bytes
                else:
                    cur_text, raw_wav = "", wav_bytes
                self._play_wav_bytes(raw_wav, stop_event, text=cur_text)
        finally:
            if living:
                with self._stream_lock(stop_event):
                    stop_event.play_done = True   # the watcher ends; a decision that lands later is dropped
            if self._current_stop_event is stop_event:
                self._speaking = False
                _release_speaking_state()
                # stop() ile kesilmediyse akış doğal olarak tamamlanmıştır.
                self._stream_completed = not stop_event.is_set()
            if (not stop_event.is_set() and getattr(stop_event, "has_speech", False)
                    and self._audio_started_for is not stop_event):
                _report_no_audio("failed", stop_event)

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
                self._play_wav_bytes(wav_bytes, stop_event, sub_text=text)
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

    def prefetch(self, text) -> bool:
        """Buy the clip of a sentence that is not released yet (see `prefetch_held`). Only one is kept: a new sentence
        replaces (and cancels) the previous one. Playing is never started here."""
        if not _canli("ses.ilk_cumle_onsentez", True):
            return False
        clean = clean_text_for_speech(text, fish_tags=getattr(self, "_fish_tags", False))
        if not clean:
            return False
        with _PREFETCH_LOCK:
            old = getattr(self, "_prefetch_job", None)
            if old is not None and old["clean"] == clean and time.monotonic() - old["t"] <= PREFETCH_TTL_SEC:
                return True
            if old is not None:
                old["stop"].set()
            job = {"clean": clean, "stop": threading.Event(), "done": threading.Event(), "wav": None,
                   "t": time.monotonic()}
            self._prefetch_job = job

        def _run():
            try:
                job["wav"] = self._synthesize_bytes(clean, job["stop"])
            except Exception:  # noqa: BLE001 - the stream synthesizes the sentence itself then
                _swallowed()
            finally:
                job["done"].set()

        threading.Thread(target=_run, daemon=True, name="tts-prefetch").start()
        return True

    def _take_prefetch(self, clean, stop_event):
        """The clip `prefetch` bought for exactly this sentence (waits for it to finish, never past the stream's stop), or
        None (nothing bought for it, too old, failed, or the stream stopped): the caller synthesizes it then."""
        with _PREFETCH_LOCK:
            job = getattr(self, "_prefetch_job", None)
            if job is None or job["clean"] != clean:
                return None
            self._prefetch_job = None
        if time.monotonic() - job["t"] > PREFETCH_TTL_SEC:
            job["stop"].set()
            return None
        while not job["done"].wait(0.02):
            if stop_event.is_set():
                job["stop"].set()
                return None
        return job["wav"]

    def start_stream(self, living=True, composed_at=None, picture_at=None, turn_id=None):
        """Yeni bir konuşma akışı başlatır. Kullanıcı o an konuşuyorsa başlatmaz ve False döner.

        living: the stream may be revised while it speaks (canli_soz; False for a red-line question etc.). composed_at:
        wall-clock time her words were composed (None = now); picture_at: wall-clock time of the picture she actually
        looked at when composing (None = unknown: the frame at composed_at is used); all are stored on the stream for the
        step-3 watcher.
        With canli_soz.enabled off the stream is exactly the old one: unbounded read-ahead, untagged queues."""
        if self._user_is_speaking():
            return False
        self.stop()
        self._pending_texts = []
        self._spoken_texts = []
        self._last_interrupt = None
        self._stream_completed = False
        stop_event = threading.Event()
        from core import latency
        stop_event.latency_context = latency.audio_context(turn_id, composed_at)
        text_q = queue.Queue()
        audio_q = queue.Queue()
        stop_event.living = bool(living)
        stop_event.living_on = bool(living) and bool(_canli("canli_soz.enabled", True))
        stop_event.composed_at = time.time() if composed_at is None else float(composed_at)
        stop_event.picture_at = None if picture_at is None else float(picture_at)
        stop_event.gen = 0
        stop_event.superseded = False
        stop_event.basis = None
        stop_event.lock = threading.RLock()
        stop_event.text_q = text_q
        stop_event.audio_q = audio_q
        stop_event.play_until = 0.0
        stop_event.synth_done = False    # the synth worker ended (it saw the end of the text)
        stop_event.play_done = False     # the play worker ended (the watcher stops; a late decision is dropped)
        stop_event.current_text = ""     # the clip being said now (set with the generation check, under the lock)
        stop_event.deciding = False      # a mid-line decision of hers is in flight
        stop_event.dec_id = 0
        stop_event.dec_t0 = 0.0
        stop_event.held_id = None        # the decision the play worker already held a boundary for
        stop_event.late_id = None        # the decision whose hold timed out
        stop_event.spoken_chars = 0      # measured speech speed of this stream (for the unsaid-seconds estimate)
        stop_event.spoken_sec = 0.0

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
        if stop_event.living_on:
            stop_event.watch_thread = threading.Thread(target=self._world_watch, args=(stop_event,), daemon=True)
            stop_event.watch_thread.start()
        return True

    def push_stream(self, text):
        if self._text_queue is not None and text and text.strip():
            ev = self._current_stop_event
            if ev is not None and getattr(ev, "superseded", False):
                self._log_superseded_once(ev)
                return   # the tail of a replaced line (a decision of hers replaced the rest); nothing of it is spoken
            clean = clean_text_for_speech(text, fish_tags=getattr(self, "_fish_tags", False))
            if ev is not None and self._living_mode(ev):
                with self._stream_lock(ev):   # the gen tag, the pending text and the queue put are one step against a decision
                    if ev.superseded:         # (a decision may have landed since the check above)
                        self._log_superseded_once(ev)
                        return
                    if clean:
                        self._pending_texts.append(clean)
                        ev.has_speech = True
                    self._text_queue.put((ev.gen, text))
                return
            if clean:
                self._pending_texts.append(clean)
                if ev is not None:
                    ev.has_speech = True   # bu akışa söylenecek söz verildi (ölçüm)
            self._text_queue.put(text)

    def _log_superseded_once(self, ev) -> None:
        if not getattr(ev, "superseded_logged", False):
            ev.superseded_logged = True
            self._canli_log("sozun_kalani_yok_sayildi (brain'in degistirilen sozun devami)")

    def end_stream(self):
        if self._text_queue is not None:
            try:
                self._text_queue.put_nowait(None)
            except Exception:
                _swallowed()

    def speak(self, text, block=False, interrupt=True, living=True, composed_at=None, picture_at=None, turn_id=None):
        """Metni seslendirir.

        interrupt=False: arka plan/izleme sesi mevcut konuşmayı ASLA kesmez
        (konuşma varsa istek sessizce düşer). Sohbet cevapları varsayılan
        interrupt=True ile konuşur; kullanıcı zaten konuşuyorsa yine başlamaz.
        living / composed_at: see start_stream. A living line (canli_soz on) is split at every sentence so the stream has
        boundaries to be revised at; otherwise the old rule holds (a line under 220 characters is ONE clip).
        """
        clean = clean_text_for_speech(text, fish_tags=getattr(self, "_fish_tags", False))
        if not clean:
            return False
        if not interrupt and (self._speaking or self._user_is_speaking()):
            return False

        timing = {"turn_id": turn_id} if turn_id is not None else {}
        if self.start_stream(living=living, composed_at=composed_at, picture_at=picture_at, **timing) is False:
            return False  # kullanıcı konuşuyor; üstüne konuşma
        split_all = bool(living) and bool(_canli("canli_soz.enabled", True))
        parts = ([clean] if (len(clean) < 220 and not split_all)
                 else [p.strip() for p in _SENTENCE_SPLIT_RE.split(clean) if p.strip()])
        for part in (parts or [clean]):
            self.push_stream(part)
        self.end_stream()

        if block and self._play_thread is not None:
            self._play_thread.join()
        return True

    def speak_cached(self, cache_key, text, block=False, interrupt=True, turn_id=None):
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
        from core import latency
        stop_event.latency_context = latency.audio_context(turn_id)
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
            _report_no_audio("cut", self._current_stop_event)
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
                    "said_n": len(self._spoken_texts),
                    "last_said": self._spoken_texts[-1] if self._spoken_texts else "",
                    "at": time.time(),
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
