"""Telefondan gelen ses kaydını (webm/ogg/mp4/wav) Groq Whisper ile metne çevirir."""
import time

import httpx

from config.settings import GROQ_API_KEY, GROQ_WHISPER_MODEL
from core.jarvis_log import get_logger, log_event

log = get_logger("phone.stt")
_HTTP = httpx.Client(timeout=30.0)
_PROMPT = "Türkçe günlük konuşma."
MIN_BYTES = 1500  # bundan küçük kayıt boş/yanlışlıkla basılmış sayılır


def _ext_for(content_type: str) -> str:
    ct = (content_type or "").lower()
    if "webm" in ct:
        return "webm"
    if "ogg" in ct:
        return "ogg"
    if "mp4" in ct or "m4a" in ct or "aac" in ct:
        return "mp4"
    if "wav" in ct:
        return "wav"
    if "mpeg" in ct or "mp3" in ct:
        return "mp3"
    return "webm"


def transcribe(data: bytes, content_type: str = "audio/webm") -> str:
    """Ses baytlarını Türkçe metne çevirir; başaramazsa boş metin döner."""
    if not data or len(data) < MIN_BYTES:
        return ""
    from core import mic_switch
    if mic_switch.is_off():   # Eray's microphone switch: no audio leaves for STT (core/mic_switch)
        return ""
    if not GROQ_API_KEY:
        log.warning("[TELEFON] GROQ_API_KEY yok, telefon sesi çevrilemedi")
        return ""
    ext = _ext_for(content_type)
    t0 = time.monotonic()
    try:
        resp = _HTTP.post(
            "https://api.groq.com/openai/v1/audio/transcriptions",
            headers={"Authorization": f"Bearer {GROQ_API_KEY}"},
            files={"file": (f"phone.{ext}", data, content_type or "audio/webm")},
            data={
                "model": GROQ_WHISPER_MODEL,
                "language": "tr",
                "temperature": "0",
                "prompt": _PROMPT,
                "response_format": "json",
            },
        )
        if resp.status_code != 200:
            log.warning(f"[TELEFON] STT HTTP {resp.status_code}: {resp.text[:150]}")
            return ""
        text = (resp.json().get("text") or "").strip()
    except Exception as exc:
        log.warning(f"[TELEFON] STT hatası: {exc}")
        return ""
    secs = time.monotonic() - t0
    log.info(f"[TELEFON] STT {len(data) // 1024} KB, {secs:.1f} sn -> {text[:100]!r}")
    log_event("stt_phone", text=text, bytes=len(data), seconds=round(secs, 2))
    return text
