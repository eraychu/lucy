import asyncio
import math
import time
import io
import wave
import numpy as np

import base64

from core.jarvis_log import swallowed as _swallowed

try:
    from server import broadcast, broadcast_audio
except Exception:
    broadcast = None
    broadcast_audio = None

_loop: asyncio.AbstractEventLoop | None = None


def bind_event_loop(loop: asyncio.AbstractEventLoop):
    global _loop
    _loop = loop


def submit_coroutine(coro):
    """Başka thread'den FastAPI event loop'una coroutine gönder (thread-safe)."""
    if _loop is not None and _loop.is_running():
        try:
            return asyncio.run_coroutine_threadsafe(coro, _loop)
        except Exception:
            try:
                coro.close()
            except Exception:
                _swallowed()
            return None
    # Loop yok (test/erken açılış): yarım kalan coroutine uyarısını önle.
    try:
        coro.close()
    except Exception:
        _swallowed()
    return None


# --- Pencere (Desktop Pet) kontrol köprüsü: run_jarvis3d bir kontrolcü takar ---
_window_controller = None


def set_window_controller(fn):
    """DesktopPetWindow komut kuyruğunu (callable) kaydeder. Komut: dict."""
    global _window_controller
    _window_controller = fn


def window_command(cmd: dict):
    """Pencereye komut gönder (walk_to / walk_dir / grab / drop). Thread-safe kuyruk."""
    fn = _window_controller
    if fn is None:
        return None
    try:
        return fn(cmd)
    except Exception:
        return None


def set_gaze_target(why: str, rect_phys=None, point_logical=None, ttl: float | None = None) -> bool:
    """Where Lucy looks (C5 T1): body/gaze.py owns it; the shell pushes it to the frontend on its cursor tick.

    rect_phys = Win32 physical (l, t, r, b); point_logical = Qt logical (x, y); neither = clear this `why` only.
    """
    from body import gaze
    return gaze.set_gaze_target(why, rect_phys=rect_phys, point_logical=point_logical, ttl=ttl)


def set_pose(pose: str, source: str = "auto", reason: str = "bridge"):
    """Geriye uyumluluk: pozu duruş otoritesine iletir (karar orada verilir)."""
    from core import posture
    return posture.request(str(pose or "standing"), source, reason)


def _send(payload: dict):
    if broadcast is not None and _loop and _loop.is_running():
        asyncio.run_coroutine_threadsafe(broadcast(payload), _loop)


def _remember(key: str, value: str):
    """Yeni bağlanan istemci (telefon) son durumu görsün diye server.last_state güncellenir."""
    try:
        import server
        server.last_state[key] = value
    except Exception:
        _swallowed()


_STATE_AT = {"at": 0.0}


def state_age() -> float | None:
    """Son `set_state` çağrısından bu yana geçen süre (sn; hiç çağrılmadıysa None) — bayat durum bekçisi."""
    at = _STATE_AT["at"]
    return (time.monotonic() - at) if at else None


def set_state(state: str):
    """state: 'idle' | 'listening' | 'thinking' | 'speaking' | 'watching'"""
    _STATE_AT["at"] = time.monotonic()
    _remember("state", state)
    _send({"type": "state", "value": state})
    try:
        from core import posture
        posture.set_overlay(str(state))  # üst vücut; alt vücut değişmez
    except Exception:
        _swallowed()
    try:
        from core import self_state
        self_state.record_state(str(state))
    except Exception:
        _swallowed()


def set_emotion(emotion: str, hold_ms: int = 0):
    """emotion: neutral | happy | sad | angry | surprised | relaxed | shy | smug | thinking

    hold_ms > 0: avatar bu duyguyu belirtilen süre korur (sürekli ruh hali için;
    idle'a dönünce anında nötre dönmesin).
    """
    _remember("emotion", emotion)
    payload = {"type": "emotion", "value": emotion}
    try:
        if int(hold_ms or 0) > 0:
            payload["hold"] = int(hold_ms)
    except Exception:
        _swallowed()
    _send(payload)
    try:
        from core import self_state
        self_state.record_emotion(str(emotion))
    except Exception:
        _swallowed()


def set_blush(level: float, hold_ms: int = 0):
    """Avatar kızarma (blush) seviyesi 0..1 (Faz 2 duygu senkronu).

    `interactionController`/`face.js` tarafında blend shape'e eşlenir; 0.35 üzeri
    görünür kızarma sayılır. hold_ms > 0 ise avatar bu seviyeyi korur.
    """
    try:
        lvl = round(max(0.0, min(1.0, float(level))), 3)
    except Exception:
        lvl = 0.0
    payload = {"type": "blush", "value": lvl}
    try:
        if int(hold_ms or 0) > 0:
            payload["hold"] = int(hold_ms)
    except Exception:
        _swallowed()
    _send(payload)


def send_lucy_emotion(payload: dict):
    """Çok eksenli duygu paketini tüm istemcilere yayınlar.

    Beklenen alanlar: anger, hurt, flustered, playful, energy, speech_fatigue,
    label, bond, bond_label, sulking. Frontend kendi duygu hesabını bırakıp
    yalnız bu mesajı dinler (tek doğru kaynak ilkesi).
    """
    if not isinstance(payload, dict):
        return
    _send({"type": "lucy_emotion", **payload})


_BEDEN = {"t": 0.0, "fatigue": None, "effort": 0.0}
_BEDEN_MIN_DT = 1.0 / 30.0   # message rate cap (engineering, not behaviour)


def send_beden_durum(fatigue: float, effort: float = 0.0, now: float | None = None) -> bool:
    """C5 A3: body state for the frontend BodyLayer (breath rate/depth). On change only, at most 30 Hz.

    fatigue = core.mind.motion level 0..1; effort = one exertion pulse (fatigue units), accumulated until sent.
    """
    try:
        f, e = float(fatigue), float(effort or 0.0)
    except (TypeError, ValueError):
        return False
    if not (math.isfinite(f) and math.isfinite(e)):
        return False
    f, e = round(max(0.0, min(1.0, f)), 3), max(0.0, e)
    now = time.monotonic() if now is None else float(now)
    _BEDEN["effort"] += e
    if now - _BEDEN["t"] < _BEDEN_MIN_DT:
        return False
    if f == _BEDEN["fatigue"] and _BEDEN["effort"] <= 0.0:
        return False
    pulse, _BEDEN["effort"] = round(_BEDEN["effort"], 4), 0.0
    _BEDEN["t"], _BEDEN["fatigue"] = now, f
    _send({"type": "beden_durum", "fatigue": f, "effort": pulse})
    return True


def send_lucy_event(payload: dict):
    """Lucy olayı (onarım/barışma, poz, tetikleyici) yayınlar."""
    if not isinstance(payload, dict):
        return
    _send({"type": "lucy_event", **payload})


def send_chat(role: str, text: str):
    """Telefon/arayüzde sohbet balonu göstermek için ('user' | 'assistant' | 'system')."""
    text = (text or "").strip()
    if not text:
        return
    try:
        import server
        server.remember_chat(role, text)
    except Exception:
        _swallowed()
    try:
        from core import memory_gist
        memory_gist.append_turn(role, text)
    except Exception:
        _swallowed()
    _send({"type": "chat", "role": role, "text": text})


def send_status(text: str):
    """Kısa durum satırı (ör. 'Ekrana bakıyorum', '3/5. adım')."""
    _send({"type": "status", "value": text or ""})


def send_lucy_state(state: dict):
    # Davranış/izin/poz durumunu tüm istemcilere yayınlar.
    if isinstance(state, dict):
        _send({"type": "lucy_state", **state})


def send_action(action_id: str, params: dict | None = None, source: str = "auto"):
    """Avatara aksiyon komutu gönderir (git/dön/takla/zıplama/dans...).

    Duruş değiştiren aksiyonlar (otur/yat/kalk/küs) klip olarak gönderilmez;
    duruş otoritesine (PostureMachine) istek olarak gider. `source`: sesli
    kullanıcı komutu için "user", LLM direktifi için "rule".
    """
    if not action_id:
        return
    if str(action_id) == "sit_on_window":
        # Pencere kenarına oturma kabuk işidir (konum + kenar takibi); sonucu ActionLedger'a yazılır.
        try:
            from core.mind import actions
            actions.pending("sit_on_window")
            if window_command({"op": "sit_on_window", "source": source}) is None:
                actions.fail("sit_on_window", "masaüstü penceresi yok")
        except Exception:
            _swallowed()
        return
    try:
        from core import posture
        target = posture.posture_for_action(action_id)
        if target:
            posture.request(target, source, f"aksiyon:{action_id}")
            return
        posture.set_overlay("acting")
    except Exception:
        _swallowed()
    _send({"type": "action", "id": str(action_id), "params": params or {}})
    try:
        # "Yaptım" ancak frontend `action_done` ile doğrulayınca kaydedilir (ActionLedger).
        from core.mind import actions
        actions.pending(str(action_id), params or {})
    except Exception:
        _swallowed()


_POSITIVE = ("harika", "süper", "güzel", "tebrik", "sevindim", "yaşasın", "mükemmel", "keyifli", "komik", "haha")
_SAD = ("üzgün", "maalesef", "üzüldüm", "yazık", "kusura bakma", "özür", "olmadı", "başaramadım")
_SURPRISE = ("vay", "aa ", "ay ", "şaşırdım", "inanmıyorum", "gerçekten mi", "yok artık")
_SHY = ("utan", "kızar", "yapma ya", "hıh", "sanki seni")
_ANGRY = ("sinir", "kızdım", "yeter artık", "bıktım")


def infer_emotion(text: str) -> str:
    """Konuşulan cümleden hafif bir duygu tahmini (avatar yüz ifadesi için)."""
    t = (text or "").lower()
    if not t:
        return "neutral"
    # Semantik (sözlük tabanlı) motor önce denenir; güçlü eşleşme varsa onu kullan.
    try:
        from core import emote_engine
        _e, _s = emote_engine.emotion_of(text)
        if _e and _s >= 0.85:
            return _e
    except Exception:
        _swallowed()
    if any(w in t for w in _SHY):
        return "shy"
    if any(w in t for w in _ANGRY):
        return "angry"
    if any(w in t for w in _SAD):
        return "sad"
    if any(w in t for w in _SURPRISE) or "?!" in t:
        return "surprised"
    if any(w in t for w in _POSITIVE) or "!" in t:
        return "happy"
    return "neutral"


def send_amplitude(level: float):
    """0.0 - 1.0 arası ağız açıklığı gönderir."""
    clamped = max(0.0, min(1.0, float(level)))
    _send({"type": "lip_sync", "value": clamped})


def resample_wav(wav_bytes: bytes, target_rate: int = 24000) -> bytes:
    """44.1 kHz mono WAV -> 24 kHz mono WAV (telefona giden ses yarı boyutta olsun)."""
    try:
        with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
            rate, width, channels = wf.getframerate(), wf.getsampwidth(), wf.getnchannels()
            raw = wf.readframes(wf.getnframes())
        if width != 2:
            return wav_bytes
        samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
        if channels > 1:
            samples = samples.reshape(-1, channels).mean(axis=1)
        if rate != target_rate and samples.size > 1:
            n_out = int(samples.size * target_rate / rate)
            x_new = np.linspace(0, samples.size - 1, n_out)
            samples = np.interp(x_new, np.arange(samples.size), samples)
        out = io.BytesIO()
        with wave.open(out, "wb") as wo:
            wo.setnchannels(1)
            wo.setsampwidth(2)
            wo.setframerate(target_rate)
            wo.writeframes(np.clip(samples, -32768, 32767).astype(np.int16).tobytes())
        return out.getvalue()
    except Exception:
        _swallowed()
        return wav_bytes


def send_audio(wav_bytes: bytes, text: str = "") -> int:
    """Cevap sesini 'Sesi aç'a basmış telefonlara yollar. Kaç istemciye gittiğini döndürür (0 = hiçbiri)."""
    if broadcast_audio is None or not _loop or not _loop.is_running():
        return 0
    small = resample_wav(wav_bytes, 24000)
    msg = {"type": "tts", "format": "wav", "data": base64.b64encode(small).decode("ascii"), "text": text or ""}
    fut = asyncio.run_coroutine_threadsafe(broadcast_audio(msg), _loop)
    try:
        return int(fut.result(timeout=4) or 0)
    except Exception:
        _swallowed()
        return 0


def send_audio_stop():
    """Telefondaki ses kuyruğunu boşaltır (barge-in / yeni konuşma başladı)."""
    _send({"type": "tts_stop"})


def compute_rms_envelope(wav_bytes: bytes, fps: int = 40) -> list[float]:
    """WAV byte'larından saniyede 40 karelik ağız açıklığı listesi çıkarır."""
    try:
        with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
            rate = wf.getframerate()
            width = wf.getsampwidth()
            channels = wf.getnchannels()
            raw = wf.readframes(wf.getnframes())
    except Exception:
        return []

    dtype = np.int16 if width == 2 else np.int8
    samples = np.frombuffer(raw, dtype=dtype).astype(np.float32)
    if channels > 1:
        samples = samples.reshape(-1, channels).mean(axis=1)
    if samples.size == 0:
        return []

    samples /= (32768.0 if width == 2 else 128.0)
    step = max(1, int(rate / fps))
    envelope = []
    for i in range(0, len(samples), step):
        chunk = samples[i : i + step]
        rms = float(np.sqrt(np.mean(chunk ** 2)))
        envelope.append(min(1.0, rms * 4.8))
    # Adaptif normalizasyon: klibin en yüksek sesine göre ölçekle (Riko yaklaşımı).
    # Sessiz klonda da ağız dolgun oynar, yüksek seste taşmaz. Tamamen sessizse dokunma.
    peak = max(envelope) if envelope else 0.0
    if peak > 0.02:
        envelope = [min(1.0, (v / peak) ** 0.85) for v in envelope]
    return envelope

try:
    from core import state_manager as _state_manager
    _state_manager.subscribe(lambda st: _send({"type": "lucy_state", **st}))
except Exception:
    _swallowed()
