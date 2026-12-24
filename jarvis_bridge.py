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


def _send(payload: dict) -> bool:
    """Queue a payload for every client. True = handed to the event loop (delivery to a client is not known here);
    False = no loop to carry it (nothing left the process)."""
    try:
        from body import unity_link
        unity_link.mirror(payload)              # her Unity body (when running) gets the same moments
    except (ImportError, OSError, ValueError, TypeError, RuntimeError):
        _swallowed()
    if broadcast is not None and _loop and _loop.is_running():
        asyncio.run_coroutine_threadsafe(broadcast(payload), _loop)
        return True
    return False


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


def send_aside(text: str):
    """A separate bubble outside ask(). Only these lines lack a normal conversation row."""
    from core.turn.display import visible

    words = visible(text)
    if words:
        send_chat("assistant", words)
        try:
            from memory.database import save_message
            save_message("assistant", words)
        except Exception:  # noqa: BLE001 — a history failure cannot undo the bubble
            _swallowed()


def send_chat(role: str, text: str, tur: str | None = None):
    """Telefon/arayüzde sohbet balonu göstermek için ('user' | 'assistant' | 'system'). `tur`: gist kaydındaki tür
    etiketi; verilmezse memory_gist kendi bağlamından türetir (cevap / kendiliğinden)."""
    from core.turn.display import visible

    text = visible(text) if role == "assistant" else (text or "").strip()
    if not text:
        return
    entry = None
    try:
        import server
        entry = server.remember_chat(role, text)
    except Exception:
        _swallowed()
    try:
        from core import memory_gist
        if tur:
            memory_gist.append_turn(role, text, tur=tur)
        else:
            memory_gist.append_turn(role, text)
    except Exception:
        _swallowed()
    payload = {"type": "chat", "role": role, "text": text}
    if isinstance(entry, dict) and entry.get("id"):
        payload["id"] = entry["id"]
    _send(payload)


def send_status(text: str):
    """Kısa durum satırı (ör. 'Ekrana bakıyorum', '3/5. adım')."""
    _send({"type": "status", "value": text or ""})


def send_ui_event(payload: dict) -> bool:
    """A UI message for every view (the stage surface and subtitles: core/stage; the pages only render it)."""
    return _send(payload) if isinstance(payload, dict) and payload.get("type") else False


def send_lucy_state(state: dict):
    # Davranış/izin/poz durumunu tüm istemcilere yayınlar.
    if isinstance(state, dict):
        _send({"type": "lucy_state", **state})


class ActionResult:
    """What `send_action` tells its caller: `ok` = the body took the action (sent; the frontend's `action_done` is
    still the proof it was played, see the ActionLedger), else `reason` says why it was NOT done. Truthy when taken."""
    __slots__ = ("ok", "reason")

    def __init__(self, ok: bool, reason: str = ""):
        self.ok = bool(ok)
        self.reason = str(reason or "")

    def __bool__(self) -> bool:
        return self.ok

    def __repr__(self) -> str:
        return f"ActionResult(ok={self.ok}, reason={self.reason!r})"


def _refused(action_id, reason: str) -> ActionResult:
    """The body did not take the action: it is journalled as NOT done with the reason (her snapshot says so, she
    never claims it), and the caller gets a falsy result."""
    try:
        from core.mind import actions
        actions.refused(str(action_id or ""), reason)
    except Exception:  # noqa: BLE001 — the refusal trace never changes the refusal
        _swallowed()
    return ActionResult(False, reason)


def _own_move_params(action_id: str, params: dict | None) -> tuple[dict, str]:
    """One of her own moves (`own_*`, `core/mind/own_moves`) -> the action params the body plays:
    {"clip": "lucyclip:<id>@<rev>", "layer", "expr"}, or ({}, why it cannot be played). Without `params["rev"]` the
    latest KEPT revision plays; with an explicit `rev` that revision (kept, or the draft carrying it: `try_move`)."""
    try:
        from core.mind import own_moves

        want = (params or {}).get("rev")
        rev = None
        if want is not None:
            if isinstance(want, bool) or not str(want).strip().isdigit() or int(want) < 1:
                return {}, "hareketin revizyonu geçersiz"
            rev = int(want)
        clip = own_moves.get(action_id, rev)
        if clip is None:
            if rev is None and own_moves.draft(action_id) is not None:
                return {}, "bu hareket henüz saklanmadı (yalnız taslak var); denemek için revizyonunu ver ya da önce sakla"
            return {}, "böyle bir hareket yok ya da silinmiş"
        rev = int(clip.get("rev") or 0)
        comp = own_moves.compiled(action_id, rev)
        if comp is None or rev < 1:
            return {}, "hareket oynatılacak biçime çevrilemedi"
        return {"clip": f"lucyclip:{action_id}@{rev}", "layer": str(clip.get("layer") or "upper"),
                "expr": bool(comp.get("expr"))}, ""
    except (ImportError, OSError, ValueError, TypeError, KeyError):
        _swallowed()
        return {}, "hareket kütüphanesi okunamadı"


def send_action(action_id: str, params: dict | None = None, source: str = "auto") -> ActionResult:
    """Avatara aksiyon komutu gönderir (git/dön/takla/zıplama/dans...).

    Duruş değiştiren aksiyonlar (otur/yat/kalk/küs) klip olarak gönderilmez;
    duruş otoritesine (PostureMachine) istek olarak gider. `source`: sesli
    kullanıcı komutu için "user", LLM direktifi için "rule".

    An `own_*` id is one of her own moves: it is looked up in the library and goes out with `params` {clip, layer, expr}
    (`_own_move_params`; the caller's only param is an optional `rev`); an unknown / deleted one is refused.

    Returns an `ActionResult` (truthy = the body took it). A refusal (action switched off, no body to send to,
    posture authority said no, no window to sit on) is also written to the ActionLedger as "not done" + reason.
    """
    if not action_id:
        return ActionResult(False, "hareket adı yok")
    if source != "user":
        # The one switch-off list (config/body_off.json): her own and the conversation brain's picks skip a move
        # that is marked broken; Eray's own command still plays it.
        try:
            from core.mind import gesture_catalog
            why = gesture_catalog.off_reason(str(action_id))
        except (ImportError, OSError, ValueError, TypeError, AttributeError):
            _swallowed()
            why = ""
        if why:
            try:
                from core.system_log import system_log
                system_log("info", "beden", f"kapalı hareket atlandı ({source}): {action_id}")
            except (ImportError, OSError, ValueError, TypeError):
                _swallowed()
            return _refused(action_id, f"bu hareket kapalı: {why}")
    if str(action_id).startswith("own_"):
        params, why = _own_move_params(str(action_id), params)
        if why:
            return _refused(action_id, why)
    if str(action_id) == "sit_on_window":
        # Pencere kenarına oturma kabuk işidir (konum + kenar takibi); sonucu ActionLedger'a yazılır.
        try:
            from core.mind import actions
            actions.pending("sit_on_window")
            if window_command({"op": "sit_on_window", "source": source}) is None:
                actions.fail("sit_on_window", "masaüstü penceresi yok")
                return ActionResult(False, "masaüstü penceresi yok")
        except Exception:
            _swallowed()
            return _refused(action_id, "oturma isteği gönderilemedi")
        return ActionResult(True)
    try:
        from core import posture
        target = posture.posture_for_action(action_id)
        if target:
            d = posture.request(target, source, f"aksiyon:{action_id}")
            if d is None:
                # The shell took the request and decides on its queue; the decision is side-effect free, so ask it
                # the same question to learn a refusal (the shell traces its own).
                try:
                    src = source if source in posture.PRIORITY else "auto"
                    d = posture.get_machine().decide(target, src)
                except Exception:  # noqa: BLE001 — the question for the refusal reason only; the shell traces its own
                    _swallowed()
                    d = None
            if d is not None and not d.accepted:
                return _refused(action_id, f"duruş reddetti: {d.reason}")
            return ActionResult(True)
        posture.set_overlay("acting")
    except Exception:
        _swallowed()
    if not _send({"type": "action", "id": str(action_id), "params": params or {}}):
        return _refused(action_id, "beden bağlantısı yok")
    try:
        # "Yaptım" ancak frontend `action_done` ile doğrulayınca kaydedilir (ActionLedger).
        from core.mind import actions
        actions.pending(str(action_id), params or {})
    except Exception:
        _swallowed()
    return ActionResult(True)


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


def send_amplitude(level: float, tone: float | None = None):
    """Mouth opening 0..1 from the real sound; `tone` 0..1 = how bright the sound is right now (spectral centroid:
    low = rounded o/u, high = spread e/i/s), so the mouth shape follows the sound, not a timer."""
    clamped = max(0.0, min(1.0, float(level)))
    msg = {"type": "lip_sync", "value": clamped}
    if tone is not None:
        msg["tone"] = round(max(0.0, min(1.0, float(tone))), 3)
    _send(msg)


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
        # Silence is a closed mouth: frames under the gate (pauses between words, breath, room noise) are a hard 0,
        # the rest is rescaled from the gate up so a soft syllable still opens a little (Eray 2026-11-29: the mouth
        # never closed between words).
        envelope = [0.0 if v < _LIP_GATE else (v - _LIP_GATE) / (1.0 - _LIP_GATE) for v in envelope]
    return envelope


_LIP_GATE = 0.22   # engineering: share of the clip's peak (after the 0.85 curve) below which the mouth is shut


def compute_mouth_tone(wav_bytes: bytes, fps: int = 40) -> list[float]:
    """Per frame (same grid as `compute_rms_envelope`) how bright the sound is, 0..1: the spectral centroid under
    4 kHz mapped from 700 Hz (dark: o/u) to 2300 Hz (bright: e/i). Language-free; [] when unreadable."""
    try:
        with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
            rate, width, channels = wf.getframerate(), wf.getsampwidth(), wf.getnchannels()
            raw = wf.readframes(wf.getnframes())
    except (wave.Error, EOFError, OSError):
        return []
    dtype = np.int16 if width == 2 else np.int8
    x = np.frombuffer(raw, dtype=dtype).astype(np.float32)
    if channels > 1:
        x = x.reshape(-1, channels).mean(axis=1)
    step = max(1, int(rate / fps))
    out: list[float] = []
    for i in range(0, len(x), step):
        chunk = x[i:i + step]
        if chunk.size < 16:
            out.append(out[-1] if out else 0.5)
            continue
        mag = np.abs(np.fft.rfft(chunk * np.hanning(chunk.size)))
        f = np.fft.rfftfreq(chunk.size, 1.0 / rate)
        band = f < 4000.0                      # the voice's formant range (hiss above it is not a mouth shape)
        tot = float(mag[band].sum())
        c = float((mag[band] * f[band]).sum() / tot) if tot > 1e-9 else 1500.0
        out.append(max(0.0, min(1.0, (c - 700.0) / 1600.0)))   # voiced frames of her TTS: ~700..2300 Hz
    return out

try:
    from core import state_manager as _state_manager
    _state_manager.subscribe(lambda st: _send({"type": "lucy_state", **st}))
except Exception:
    _swallowed()
