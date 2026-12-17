"""Fish Audio: TTS + ses klonlama (Kano).

Akış:
1. `prepare_reference()` — `voice/studio/library/kano.wav` ilk 10 sn'sini temiz referansa kırpar,
   Groq Whisper ile transkriptini çıkarır (inline klon modu için gerekli).
2. `clone_voice()` — `POST /model` (train_mode=fast) ile kalıcı `voice_id` üretir.
   Abonelik/doğrulama hatası olursa None döner; o durumda `synthesize()` **inline `references`**
   moduna düşer (model oluşturmadan, her istekte referans ses gönderir).
3. `synthesize(text)` — `POST /v1/tts` → WAV (44.1 kHz, 16-bit mono) bytes.

Model env ile seçilir: FISH_MODEL=drama-3 (dramatik/çok konuşmacılı, $50/1M UTF-8 bayt),
s2.1-pro ($15/1M) veya s2.1-pro-free ($0, fair-use). `[whisper]`/`[laugh]` gibi köşeli
parantezli etiketler S2 ailesi ve drama-3'te ton olarak yorumlanır (temizliği
`voice/speaker.py` yapar; FISH_EMOTION_TAGS=0 ile kapatılır).
"""
from core.jarvis_log import swallowed as _swallowed
import base64
import json
import threading
import time
from pathlib import Path

import httpx

try:  # MessagePack gövdesi (inline referans) — requirements.txt'te kurulu gelir
    import ormsgpack
except Exception:  # kurulu değilse JSON'a düşülür (gövde ~4× büyür, biraz yavaşlar)
    ormsgpack = None

from config.settings import (
    FISH_API_KEY,
    FISH_BASE_URL,
    FISH_LATENCY,
    FISH_MODEL,
    FISH_VOICE_ID,
    GROQ_API_KEY,
    GROQ_WHISPER_MODEL,
)
from core import preferences
from core.jarvis_log import get_logger

log = get_logger("fish")

BASE_DIR = Path(__file__).resolve().parent.parent
SRC_WAV = BASE_DIR / "voice" / "studio" / "library" / "kano.wav"
REF_WAV = BASE_DIR / "voice" / "studio" / "library" / "kano_ref.wav"
REF_TXT = BASE_DIR / "voice" / "studio" / "library" / "kano_ref.txt"

_lock = threading.RLock()
_client = None
_client_lock = threading.Lock()


def available() -> bool:
    return bool(FISH_API_KEY)


def _http() -> httpx.Client:
    """Kalıcı bağlantı (TLS handshake tekrarı olmasın → ~100-200 ms tasarruf)."""
    global _client
    with _client_lock:
        if _client is None:
            _client = httpx.Client(
                timeout=httpx.Timeout(30.0, connect=6.0),
                limits=httpx.Limits(max_keepalive_connections=4, max_connections=8),
                headers={"User-Agent": "JARVIS-Lucy/1.0"},
            )
        return _client


def prepare_client() -> None:
    """Build the local HTTP pool and TLS context. No request or synthesis."""
    if available():
        _http()


def _auth() -> dict:
    return {"Authorization": f"Bearer {FISH_API_KEY}"}


# ------------------------------------------------------------------ referans ses
def prepare_reference(seconds: float = 10.0, force: bool = False):
    """İlk N saniyeyi temiz WAV olarak yazar ve transkriptini döndürür. -> (Path, text)"""
    with _lock:
        if REF_WAV.exists() and not force:
            text = REF_TXT.read_text(encoding="utf-8").strip() if REF_TXT.exists() else ""
            if text:
                return REF_WAV, text
        import soundfile as sf

        data, sr = sf.read(str(SRC_WAV))
        n = max(1, int(seconds * sr))
        clip = data[:n]
        sf.write(str(REF_WAV), clip, sr, subtype="PCM_16")
        text = _transcribe(REF_WAV)
        if not text:
            # Groq bazen boş döner (ağ/limit); bir kez daha dene. Boş transkript klon kalitesini düşürür.
            time.sleep(0.6)
            text = _transcribe(REF_WAV)
        if not text:
            log.warning("referans transkripti boş — inline klon metinsiz çalışacak (kalite düşebilir)")
        REF_TXT.write_text(text, encoding="utf-8")
        log.info(f"referans hazır: {REF_WAV.name} ({seconds:.0f} sn) — transkript {len(text)} karakter")
        return REF_WAV, text


def _transcribe(path: Path) -> str:
    """Groq Whisper ile referansın transkripti (inline klonun doğruluğu için)."""
    if not GROQ_API_KEY:
        return ""
    try:
        raw = Path(path).read_bytes()
        resp = _http().post(
            "https://api.groq.com/openai/v1/audio/transcriptions",
            headers={"Authorization": f"Bearer {GROQ_API_KEY}"},
            files={"file": (Path(path).name, raw, "audio/wav")},
            data={"model": GROQ_WHISPER_MODEL, "language": "tr", "response_format": "json"},
            timeout=60.0,
        )
        if resp.status_code == 200:
            return str((resp.json() or {}).get("text") or "").strip()
        log.warning(f"transkript hatası {resp.status_code}: {resp.text[:150]}")
    except Exception as exc:
        log.warning(f"transkript hatası: {exc}")
    return ""


# ------------------------------------------------------------------ klon
def clone_voice(title: str = "Kano") -> dict | None:
    """Kalıcı klon: POST /model (train_mode=fast). Başarılıysa voice_id kaydedilir."""
    if not available():
        return None
    ref, text = prepare_reference()
    try:
        raw = ref.read_bytes()
        resp = _http().post(
            f"{FISH_BASE_URL}/model",
            headers=_auth(),
            data={
                "type": "tts",
                "title": title,
                "description": "JARVIS Lucy — Kano sesi (kano.wav ilk 10 sn)",
                "visibility": "private",
                "train_mode": "fast",
            },
            files={"voices": (ref.name, raw, "audio/wav")},
            timeout=180.0,
        )
    except Exception as exc:
        log.warning(f"klon isteği başarısız: {exc}")
        return None
    if resp.status_code == 403:
        # "API model creation limit reached (0/0). Top up API credit" → bakiye yüklenince açılır.
        preferences.set("tts.fish_state", "needs_credit")
        log.warning("klon için bakiye gerekiyor (403) — inline klonla devam edilecek")
        return None
    if resp.status_code != 200:
        log.warning(f"klon oluşturulamadı ({resp.status_code}): {resp.text[:200]}")
        return None
    data = resp.json() or {}
    vid = str(data.get("_id") or data.get("id") or "").strip()
    state = str(data.get("state") or "").strip()
    if not vid:
        log.warning(f"klon yanıtında id yok: {str(data)[:200]}")
        return None
    preferences.set("tts.fish_voice_id", vid)
    preferences.set("tts.fish_state", state or "created")
    preferences.set("tts.provider", "fish")
    log.info(f"klon hazır: {vid} (state={state})")
    return {"id": vid, "state": state, "reference_text": text}


def voice_id() -> str:
    """Klon kimliği: preferences > persona > .env."""
    vid = str(preferences.get("tts.fish_voice_id", "") or "").strip()
    if vid:
        return vid
    try:
        from soul import persona

        vid = str((persona.voice() or {}).get("fish_voice_id") or "").strip()
        if vid:
            return vid
    except Exception:
        _swallowed()
    return (FISH_VOICE_ID or "").strip()


def ensure_voice(force: bool = False) -> str:
    """Klon yoksa oluşturur; olmazsa "" döner (çağıran inline moda düşer).

    Bakiye yokluğu bir kez tespit edilirse (`tts.fish_state=needs_credit`) tekrar denenmez;
    bakiye yükledikten sonra `force=True` (veya CLI `clone`) ile yeniden denenir.
    """
    vid = voice_id()
    if vid:
        return vid
    if not force and str(preferences.get("tts.fish_state", "")) == "needs_credit":
        return ""
    res = clone_voice()
    return (res or {}).get("id", "")


def reset_voice() -> None:
    preferences.set("tts.fish_voice_id", "")
    preferences.set("tts.fish_state", "")


# ------------------------------------------------------------------ sentez
_ref_cache = {"mtime": 0.0, "raw": b"", "text": ""}


def _reference_payload() -> list[dict] | None:
    """Inline klon için referans: HAM BYTE (Fish "ClientSideReferenceAudio" bunu bekliyor).

    JSON'da `list(bytes)` de çalışıyor ama gövde 4× büyüyor (2,97 sn vs 1,52 sn);
    bu yüzden MessagePack kullanıyoruz.
    """
    try:
        ref, text = prepare_reference()
        if not ref.exists():
            return None
        mtime = ref.stat().st_mtime
        if _ref_cache["mtime"] != mtime or not _ref_cache["raw"]:
            _ref_cache.update(mtime=mtime, raw=ref.read_bytes(), text=text)
        item = {"audio": _ref_cache["raw"]}
        if _ref_cache["text"]:
            item["text"] = _ref_cache["text"]
        return [item]
    except Exception as exc:
        log.warning(f"inline referans hazırlanamadı: {exc}")
        return None


def _tts_body(payload: dict) -> tuple[bytes | None, str]:
    """TTS istek gövdesini hazırlar → (gövde, Content-Type).

    Referans ses varsa MessagePack (ham byte) tercih edilir: gövde ~4× küçük, ~2× hızlı.
    `ormsgpack` kurulu değilse JSON'a düşer; byte'lar `list[int]`e çevrilir (çalışır, yavaş).
    Referans yoksa (kalıcı klon) gövde None kalır → httpx `json=` ile gönderilir.
    """
    if "references" not in payload:
        return None, "application/json"
    if ormsgpack is not None:
        try:
            return ormsgpack.packb(payload), "application/msgpack"
        except Exception as exc:  # beklenmeyen tip → JSON'a düş (çalışır, gövde büyür)
            log.warning(f"msgpack paketlenemedi ({exc}) — JSON gövdesine düşülüyor")
    refs = [
        {key: list(val) if isinstance(val, (bytes, bytearray)) else val for key, val in ref.items()}
        for ref in payload["references"]
    ]
    return json.dumps({**payload, "references": refs}).encode("utf-8"), "application/json"


def synthesize(text: str, stop_event=None, latency: str | None = None, timeout: float = 30.0):
    """Fish TTS → WAV bytes (44.1 kHz, 16-bit mono). Başarısızsa None.

    voice_id varsa `reference_id` (hızlı), yoksa inline `references` (abonelik/model gerekmez).
    """
    text = (text or "").strip()
    if not available() or not text:
        return None
    if stop_event is not None and stop_event.is_set():
        return None
    vid = voice_id()
    payload = {
        "text": text,
        "format": "wav",
        "sample_rate": 44100,
        "language": "tr",
        "latency": latency or FISH_LATENCY,
    }
    if vid:
        payload["reference_id"] = vid
    else:
        refs = _reference_payload()
        if not refs:
            return None
        payload["references"] = refs
    # Gövde: referans ses varsa MessagePack (ham byte) → gövde 4× küçük, ~2× hızlı.
    # ormsgpack yoksa JSON + byte listesi (çalışır ama yavaş).
    body, ctype = _tts_body(payload)
    url = f"{FISH_BASE_URL}/v1/tts"

    def _send(model: str):
        headers = {**_auth(), "model": model, "Content-Type": ctype}
        if body is not None:
            return _http().post(url, headers=headers, content=body, timeout=timeout)
        return _http().post(url, headers=headers, json=payload, timeout=timeout)

    try:
        resp = _send(FISH_MODEL)
        if resp.status_code in (402, 429) and FISH_MODEL != "s2.1-pro-free":
            # Kredi bitti / limit: ücretsiz S2.1 modeli aynı kalitede, 0 $ (drama-3 fiyatı 3× fazla).
            log.warning(f"Fish {FISH_MODEL} reddetti ({resp.status_code}) → s2.1-pro-free deneniyor")
            resp = _send("s2.1-pro-free")
    except Exception as exc:
        log.warning(f"TTS isteği başarısız: {exc}")
        return None
    if resp.status_code != 200:
        log.warning(f"TTS hatası ({resp.status_code}): {resp.text[:200]}")
        return None
    data = resp.content or b""
    if len(data) < 44 or data[:4] != b"RIFF":
        log.warning(f"TTS beklenmeyen çıktı ({len(data)} byte): {data[:60]!r}")
        return None
    return data


def health() -> dict:
    """Bakiye + klon durumu (salt okunur).

    Dönen alanlar: credit (kalan $), top_up (kümülatif yükleme), clone_limit
    (`accessible_upper_bound`, 0 ise klon açılamaz), clone_count, voice_id, state.
    """
    if not available():
        return {"ok": False, "reason": "FISH_API_KEY yok"}
    out = {
        "ok": True,
        "model": FISH_MODEL,
        "voice_id": voice_id() or None,
        "state": str(preferences.get("tts.fish_state", "") or "") or None,
    }
    try:
        r = _http().get(f"{FISH_BASE_URL}/wallet/self/api-credit", headers=_auth(), timeout=15.0)
        if r.status_code == 200:
            data = r.json() or {}
            out["credit"] = data.get("credit")
            out["top_up"] = data.get("cumulative_top_up")
        else:
            out["wallet_error"] = f"{r.status_code} {r.text[:100]}"
    except Exception as exc:
        out["wallet_error"] = str(exc)[:120]
    try:
        r = _http().get(f"{FISH_BASE_URL}/model?self=true&page_size=1", headers=_auth(), timeout=15.0)
        if r.status_code == 200:
            data = r.json() or {}
            out["clone_limit"] = data.get("accessible_upper_bound")
            out["clone_count"] = data.get("total")
        else:
            out["model_error"] = f"{r.status_code} {r.text[:100]}"
    except Exception as exc:
        out["model_error"] = str(exc)[:120]
    return out


def clone_and_time() -> dict:
    """Teşhis: klon + tek cümle sentezi, sürelerle."""
    t0 = time.monotonic()
    res = clone_voice()
    clone_secs = round(time.monotonic() - t0, 2)
    out = {"clone": res, "clone_seconds": clone_secs}
    if res:
        t1 = time.monotonic()
        wav = synthesize("Merhaba Eray, sesim nasıl geliyor?")
        out.update(tts_seconds=round(time.monotonic() - t1, 2), bytes=len(wav or b""))
    return out


if __name__ == "__main__":
    import os as _os

    # This CLI writes Lucy's real prefs (a paid voice-clone id); without the flag data_paths would send it to a
    # per-process temp file and the id would be lost.
    _os.environ["JARVIS_REAL_DATA"] = "1"
    # Kullanım:
    #   python -m tools.fish_voice health   → bakiye / klon durumu
    #   python -m tools.fish_voice clone    → kalıcı klon (bakiye yüklendikten sonra)
    #   python -m tools.fish_voice test     → 3 cümle sentez + süre
    import sys as _sys

    cmd = (_sys.argv[1] if len(_sys.argv) > 1 else "health").lower()
    if cmd == "clone":
        print(clone_and_time())
    elif cmd == "test":
        for s in ("Merhaba Eray.", "Bu bir deneme cümlesi.", "Sesim nasıl geliyor?"):
            t = time.monotonic()
            wav = synthesize(s)
            print(f"{time.monotonic()-t:.2f}s  {len(wav or b'')//1024} KB  :: {s}")
    else:
        print(health())

