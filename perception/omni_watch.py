"""Omni-Watch — Lucy'nin 7/24 ekran algısı (tek yakalama döngüsü, 0 token).

* Saniyede 1 kez ekranı küçük yakalar (Lucy'nin pencereleri dışlanır), önceki kareyle
  farkı ölçer; değişimde `SCREEN_CHANGED` yayınlar (eski `core/screen_watcher` döngüsünün
  yerini alır → ekran artık iki kez yakalanmaz).
* Saniyede 1 kareyi JPEG olarak `perception.frame_ring.RING`'e koyar (son ~3 dk, RAM).
* Pencere başlığı geçmişini tutar ("ne zamandır VS Code'da").
* Gizlilik: görüşme (Zoom/Teams…) ya da şifre/banka/2FA başlıklı pencerede yakalama DURUR
  ve halkalar boşaltılır. Hiçbir kare/ses diske yazılmaz.
* LLM çağrısı YAPMAZ. İlginçlik skoru ve kapılı kolaj VLM `perception.interest` /
  `perception.attention` adımlarındadır.

Açma: `core.config` → `omni.enabled` (preferences.json `omni.enabled: true` ya da
`JARVIS_OMNI_ENABLED=1`). Kapalıyken eski `screen_watcher` aynen çalışır.
"""
from __future__ import annotations
from core.jarvis_log import swallowed as _swallowed

import io
import re
import threading
import time
from collections import deque
from typing import Any, Callable

from perception.frame_ring import RING as FRAMES
from perception.frame_ring import Frame, dhash

_LOCK = threading.Lock()
_state: dict[str, Any] = {
    "running": False, "thread": None, "stop": None, "paused": "", "ticks": 0,
    "frames": 0, "changes": 0, "last_diff": 0.0, "last_title": "", "tick_ms": 0.0,
    "on_change": None, "on_tick": None,
}
TITLE_HISTORY: deque[tuple[float, str]] = deque(maxlen=200)

_CALL_RE = re.compile(r"zoom|microsoft teams|\bteams\b|google meet|meet\.google|skype|webex|"
                      r"discord.*(?:arama|call|voice|ses)", re.I)


def _cfg(key: str, default):
    try:
        from core import config

        return config.get(key, default)
    except Exception:
        return default


def enabled() -> bool:
    return bool(_cfg("omni.enabled", False))


def _sensitive_reason(title: str) -> str:
    t = (title or "").casefold()
    if _CALL_RE.search(t):
        return "görüşme"
    try:
        from core.brain_policy import SENSITIVE_WINDOW_KEYWORDS

        for kw in SENSITIVE_WINDOW_KEYWORDS:
            if kw in t:
                return "hassas pencere"
    except Exception:
        _swallowed()
    return ""


def _foreground_title() -> str:
    try:
        from tools.window_state import foreground_title

        return foreground_title() or ""
    except Exception:
        return ""


def _own_window_front() -> bool:
    try:
        from tools.video import _own_window_active

        return bool(_own_window_active())
    except Exception:
        return False


def _log(level: str, msg: str) -> None:
    try:
        from core.system_log import system_log

        system_log(level, "omni", msg, echo_console=False)
    except Exception:
        _swallowed()


def _clear_rings() -> None:
    FRAMES.clear()
    try:
        from perception.audio_ring import RING as AUDIO

        AUDIO.clear()
    except Exception:
        _swallowed()


def title_dwell(now: float | None = None) -> tuple[str, float]:
    """(şu anki başlık, bu başlıkta kaç saniyedir)."""
    now = float(now if now is not None else time.time())
    with _LOCK:
        if not TITLE_HISTORY:
            return "", 0.0
        ts, title = TITLE_HISTORY[-1]
    return title, max(0.0, now - ts)


def _tick(prev_thumb, last_frame_at: float):
    """Bir yakalama adımı. (yeni_thumb, son_kare_zamanı) döndürür."""
    from tools.video import _grab_screen, _thumb
    from core.screen_watcher import compute_frame_diff, record_change

    now = time.time()
    title = _foreground_title()
    if _own_window_front():
        title = _state["last_title"] or title  # Lucy'nin penceresi önde: kullanıcı etkinliği değişmedi
    reason = _sensitive_reason(title)
    if reason:
        if _state["paused"] != reason:
            _clear_rings()
            _log("info", f"yakalama durdu ({reason}); halkalar boşaltıldı")
        _state["paused"] = reason
        return None, last_frame_at
    if _state["paused"]:
        _log("info", f"yakalama sürüyor (önceki: {_state['paused']})")
        _state["paused"] = ""

    if title and title != _state["last_title"]:
        with _LOCK:
            TITLE_HISTORY.append((now, title))
        _state["last_title"] = title

    img = _grab_screen(512)
    thumb = _thumb(img)
    diff = compute_frame_diff(prev_thumb, thumb) if prev_thumb is not None else 0.0
    _state["last_diff"] = diff

    if now - last_frame_at >= float(_cfg("omni.frame_sec", 1.0)):
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=60)
        FRAMES.add(Frame(ts=now, jpeg=buf.getvalue(), thumb=thumb.tobytes(), dhash=dhash(thumb),
                         title=title[:120], diff=diff))
        _state["frames"] += 1
        last_frame_at = now

    if prev_thumb is not None and diff >= float(_cfg("omni.change_threshold", 0.035)):
        ev = {"changed": True, "diff_ratio": round(diff, 4), "active_window": title, "ts": now}
        _state["changes"] += 1
        try:
            record_change(ev)
        except Exception:
            _swallowed()
        cb = _state.get("on_change")
        if callable(cb):
            cb(ev)

    _update_screen(title, now=now)
    _feed_media(title)
    hook = _state.get("on_tick")
    if callable(hook):
        try:
            hook(now=now, diff=diff, title=title)
        except Exception as exc:
            _log("warning", f"on_tick hatası: {type(exc).__name__}: {exc}")
    return thumb, last_frame_at


def _audio_level() -> float:
    rec = _state.get("recorder")
    return float(getattr(rec, "level", 0.0) or 0.0) if rec is not None else 0.0


def _update_screen(title: str, now: float) -> None:
    """Ekran Durumu'nun TEK yazarı (perception/screen_state; ADR-043 A4): ön plan + iki monitör + ses + SMTC."""
    try:
        from perception import screen_state
        from tools import window_state

        events = screen_state.update(now=now, fg=title, monitors=window_state.visible_by_monitor(),
                                     audio_level=_audio_level(), smtc=screen_state.smtc_now(),
                                     ai_windows=window_state.other_ai_titles())   # tur 3 #2: süreç kimliğinden
    except Exception as exc:  # noqa: BLE001 — durum güncellenemezse yakalama döngüsü sürsün; görünür kalsın
        _log("warning", f"ekran durumu hatası: {type(exc).__name__}: {exc}")
        return
    # Tur 2 N5: seviye tetiklemeli — medya oynuyor ve dökümü yapan yoksa başlat. Yalnız "playback_started" kenarına
    # bakınca, duraklatma sonrası durmakta olan işçi henüz bitmemişken video sürdürülürse dinleme hiç dönmüyordu.
    if "playback_started" in events or screen_state.snapshot().medya.durum == "oynuyor":
        _listen_while_watching()
    _stop_listening_when_media_gone(now)


# Mühendislik payı: kısa duraklatma, reklam arası ya da sekme geçişi kendiliğinden başlayan dökümü kesmesin.
LISTEN_GRACE_SEC = 30.0


def _stop_listening_when_media_gone(now: float) -> None:
    """Hata avı C4: `playback_started` ile kendiliğinden başlayan döküm, medya durunca / kapanınca (kısa bir bekleme
    sonrası) durur; eskiden 4 saat sürüp her sistem sesini "video" sayıyordu. Eray'ın istediği dinlemeye dokunulmaz."""
    try:
        from perception import screen_state
        from tools import video

        playing = screen_state.snapshot().medya.durum == "oynuyor"
        if playing or not video.is_listening() or video._state.get("origin") != "self":
            _state["media_gone_at"] = 0.0
            return
        since = float(_state.get("media_gone_at") or 0.0)
        if not since:
            _state["media_gone_at"] = now
            return
        if now - since >= LISTEN_GRACE_SEC:
            _state["media_gone_at"] = 0.0
            video.stop_listening()
            _log("info", "medya durdu / kapandı → video sesi dökümü durdu")
    except Exception as exc:  # noqa: BLE001 — durdurulamazsa döküm sürer (üst sınır MAX_SESSION_SEC); görünür kalsın
        _log("warning", f"dinleme durdurulamadı: {type(exc).__name__}: {exc}")


def _listen_while_watching() -> None:
    """Medya oynamaya başladı: sistem sesi dökümü kendiliğinden başlar (yalnız hoparlör sesi, mikrofon değil; ADR-043
    A4e). Eray yokken başlamaz. Kayıt cihazı Omni'ninkiyle paylaşılır (tek aygıt)."""
    rec = _state.get("recorder")
    if rec is None or not bool(_cfg("screen.listen_while_watching", True)):
        return
    try:
        from core import presence

        if presence.is_away():
            return
        from tools import video

        if not video.is_listening():
            video.start_listening(existing_recorder=rec)
            _log("info", "medya oynuyor → video sesi dökümü başladı")
    except Exception as exc:  # noqa: BLE001 — dinleme başlamazsa izleme sürer; görünür kalsın
        _log("warning", f"dinleme başlatılamadı: {type(exc).__name__}: {exc}")


def _feed_media(title: str) -> None:
    """Video izleme kanıtı (core/activity/feeders/media): ses (ya da SMTC "oynuyor") + medya penceresi (iki
    monitörde de; Ekran Durumu) → `watching`."""
    try:
        from core.activity.feeders import media
        from perception import screen_state

        snap = screen_state.snapshot()
        media.observe(_audio_level(), snap.media_window or title,
                      smtc_playing=snap.medya.kaynak == "smtc" and snap.medya.durum == "oynuyor")
    except Exception as exc:  # noqa: BLE001 — besleyici hatası yakalama döngüsünü durdurmasın; görünür kalsın
        _log("warning", f"medya besleyici hatası: {type(exc).__name__}: {exc}")


def _loop(stop: threading.Event) -> None:
    prev, last_frame_at = None, 0.0
    tick = float(_cfg("omni.tick_sec", 1.0))
    while not stop.is_set():
        t0 = time.perf_counter()
        try:
            prev, last_frame_at = _tick(prev, last_frame_at)
        except Exception as exc:
            _log("warning", f"yakalama hatası: {type(exc).__name__}: {exc}")
            prev = None
        dt = time.perf_counter() - t0
        _state["ticks"] += 1
        _state["tick_ms"] = round(0.9 * _state["tick_ms"] + 0.1 * dt * 1000, 2)
        stop.wait(max(0.05, tick - dt))


def start(on_screen_change: Callable[[dict], None] | None = None,
          on_tick: Callable[..., object] | None = None) -> bool:
    """Omni açıksa yakalama döngüsünü başlat (True). Kapalıysa False → çağıran eski izleyiciyi kullanır."""
    if not enabled():
        return False
    with _LOCK:
        if _state["running"]:
            if on_screen_change:
                _state["on_change"] = on_screen_change
            if on_tick:
                _state["on_tick"] = on_tick
            return True
        if on_tick is None:
            from perception import attention
            on_tick = attention.on_tick
        _state.update(running=True, on_change=on_screen_change, on_tick=on_tick, stop=threading.Event())
        th = threading.Thread(target=_loop, args=(_state["stop"],), name="omni-watch", daemon=True)
        _state["thread"] = th
    th.start()
    _start_audio()
    try:
        from perception import screen_state, screen_vision
        screen_state.start_smtc()
        screen_vision.start()   # değişimde net görme (ADR-043 A4d)
    except Exception:
        _swallowed()
    try:
        from core import lifecycle
        lifecycle.register("omni", stop)  # kaydedici + yakalama döngüsü kapanışta durur
    except Exception:
        _swallowed()
    _log("info", "Omni-Watch başladı")
    return True


def _start_audio() -> None:
    """Sistem sesi kaydedicisi: ses halkasını besler; tools.video ile paylaşılır (tek aygıt)."""
    try:
        from tools import video
        from tools.video_audio import LoopbackRecorder

        if video._auto.get("recorder") is not None:
            return
        rec = LoopbackRecorder()
        if rec.start():
            video._auto["recorder"] = rec
            _state["recorder"] = rec
        else:
            _log("warning", f"ses yakalanamadı: {rec.error}")
    except Exception as exc:
        _log("warning", f"ses başlatılamadı: {type(exc).__name__}: {exc}")


def set_tick_hook(fn: Callable[..., None] | None) -> None:
    _state["on_tick"] = fn


def stop() -> None:
    with _LOCK:
        ev = _state.get("stop")
        _state["running"] = False
    if ev is not None:
        ev.set()
    try:
        from perception import screen_vision
        screen_vision.stop()
    except Exception:
        _swallowed()
    rec = _state.pop("recorder", None)
    if rec is not None:
        try:
            from tools import video
            if video._auto.get("recorder") is rec:
                video._auto["recorder"] = None
            rec.stop()
        except Exception:
            _swallowed()
    _clear_rings()


def status() -> dict:
    try:
        from perception.audio_ring import RING as AUDIO

        audio = AUDIO.stats()
        audio["mb"] = round(AUDIO.nbytes() / 1e6, 1)
    except Exception:
        audio = {}
    return {"enabled": enabled(), "running": _state["running"], "paused": _state["paused"],
            "frames": len(FRAMES), "frames_mb": round(FRAMES.nbytes() / 1e6, 1),
            "changes": _state["changes"], "tick_ms": _state["tick_ms"], "last_diff": _state["last_diff"],
            "title": _state["last_title"][:80], "dwell_sec": round(title_dwell()[1]), "audio": audio}
