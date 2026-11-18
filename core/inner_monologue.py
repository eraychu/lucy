"""Otonom iç monolog: Lucy uzun süre sessiz kalınca veya ekran değişince
kendi içinden kısa, özgün bir cümle söyler.

Statik replik yoktur; metin `Jarvis.inner_voice` üzerinden LLM'den gelir.
Konuşma sırasında, kullanıcı konuşurken, sohbet kilidi varken ve proaktif
mod kapalıyken susar.
"""
from __future__ import annotations
from core.jarvis_log import swallowed as _swallowed

import threading
import time
from collections import deque

_lock = threading.Lock()
_state = {
    "started": False,
    "thread": None,
    "stop": threading.Event(),
    "speaker": None,
    "listener": None,
    "brain": None,
    "last_user": 0.0,
    "last_spoke": 0.0,
    "last_screen": 0.0,
    "screen_dirty": False,
    "times": deque(maxlen=32),
    "lines": deque(maxlen=12),
    "skipped": "",
    "spoken": 0,
}

LOOP_SEC = 5.0
MIN_GAP_SEC = 45.0
MIN_USER_QUIET_FOR_SCREEN = 20.0
SCREEN_SETTLE_SEC = 8.0
MAX_PER_HOUR = 12


def _busy() -> bool:
    sp = _state.get("speaker")
    li = _state.get("listener")
    try:
        if sp is not None and sp.is_speaking():
            return True
    except Exception:
        return True
    try:
        if li is not None and li.is_user_speaking():
            return True
    except Exception:
        return True
    try:
        from core import state_manager
        if not state_manager.can("proactive"):
            _state["skipped"] = "state_locked"
            return True
    except Exception:
        _swallowed()
    try:
        from core import watch_react
        if watch_react.is_chat_active():
            _state["skipped"] = "chat_active"
            return True
        last_watch = float((watch_react.status() or {}).get("last_at") or 0.0)
        if last_watch and (time.monotonic() - last_watch) < 30.0:
            _state["skipped"] = "watch_recent"
            return True
    except Exception:
        _swallowed()
    return False


def _own_window_active() -> bool:
    try:
        from body import pet_windows
        own = pet_windows.get_own_hwnds()
        if not own:
            return False
        import ctypes
        return int(ctypes.windll.user32.GetForegroundWindow() or 0) in own
    except Exception:
        return False


def _context() -> str:
    parts = []
    # Tekil bilinç snapshot'ı: ruh hali + duruş aynı kaynaktan.
    try:
        from core import consciousness

        snap = consciousness.snapshot()
        parts.append(f"Ruh hali: {snap.get('label')}")
        parts.append(f"Duruş: {snap.get('pose')}")
    except Exception:
        _swallowed()
    try:
        from core.screen_watcher import get_screen_change_status
        ev = get_screen_change_status() or {}
        if ev.get("changed") and (time.time() - float(ev.get("ts") or 0.0)) < 120:
            parts.append(f"Ekranda son değişim: {ev.get('active_window') or 'bilinmiyor'}")
    except Exception:
        _swallowed()
    try:
        from tools.window_state import foreground_title
        fg = foreground_title()
        if fg and not _own_window_active():
            parts.append(f"Ön plan penceresi: {fg}")
    except Exception:
        _swallowed()
    try:
        from tools import video
        if video.is_listening():
            desc = video.last_frame_desc()
            if desc:
                parts.append(f"İzlenen sahne: {desc}")
    except Exception:
        _swallowed()
    if _own_window_active():
        parts.append("Ön planda kendi penceren var; bunu sahne sanma.")
    return "\n".join(parts)


def note_user_activity() -> None:
    with _lock:
        _state["last_user"] = time.monotonic()


def note_screen_change(ev=None) -> None:
    try:
        if isinstance(ev, dict) and ev.get("changed") is False:
            return
        active = str((ev or {}).get("active_window") or "").casefold()
        if "jarvis" in active or _own_window_active():
            return  # kendi penceremizin hareketi sahne değişimi sayılmasın
    except Exception:
        _swallowed()
    with _lock:
        _state["last_screen"] = time.monotonic()
        _state["screen_dirty"] = True


def note_lucy_spoke(text: str = "") -> None:
    with _lock:
        _state["last_spoke"] = time.monotonic()
        _state["times"].append(time.monotonic())
        if text:
            _state["lines"].append(str(text)[:180])
    if text:
        try:
            from core import consciousness

            consciousness.note_line(str(text))
        except Exception:
            _swallowed()


def recent_lines(limit: int = 8) -> list[str]:
    """İç monologun son cümleleri (bilinç snapshot'ı için)."""
    with _lock:
        return list(_state["lines"])[-max(1, int(limit)):]


def _should_try(now: float) -> tuple[bool, str]:
    """Ekran değişimi olayı (sahne oturdu, kullanıcı bir süredir sessiz) iç sese uygun mu?
    Sessizlik/sıkılma tetikleri artık core.mind.initiative'de (rastgele zamanlayıcı yok)."""
    with _lock:
        if now - float(_state["last_spoke"] or 0.0) < MIN_GAP_SEC:
            return False, "min_gap"
        recent = [t for t in _state["times"] if now - t <= 3600]
        if len(recent) >= MAX_PER_HOUR:
            return False, "hour_limit"
        screen_due = (
            bool(_state["screen_dirty"])
            and (now - float(_state["last_screen"] or 0.0)) >= SCREEN_SETTLE_SEC
            and (now - float(_state["last_user"] or 0.0)) >= MIN_USER_QUIET_FOR_SCREEN
        )
        return screen_due, ("screen" if screen_due else "not_due")


_INTENT_HINT = {
    "inner_monologue": "",
    "callout": ("Şu an canın sıkıldı ve Eray'a doğrudan seslenmek istiyorsun. Onun o an yaptığı şeye "
                "uygun, kısa ve doğal bir laf at (soru, takılma ya da öneri); onu bölmeyecek bir tonda."),
}


def speak(intent: str = "inner_monologue", extra: str = "") -> bool:
    """Kendiliğinden tek cümle (iç ses ya da kullanıcıya laf atma). İzin kararı VoiceGate→initiative."""
    now = time.monotonic()
    if _busy():
        _state["skipped"] = "busy"
        return False
    with _lock:
        if now - float(_state["last_spoke"] or 0.0) < MIN_GAP_SEC:
            _state["skipped"] = "min_gap"
            return False
        if len([x for x in _state["times"] if now - x <= 3600]) >= MAX_PER_HOUR:
            _state["skipped"] = "hour_limit"
            return False
    brain = _state.get("brain")
    speaker = _state.get("speaker")
    if brain is None or speaker is None:
        _state["skipped"] = "no_brain"
        return False
    from core import bus, mind

    ctx_extra = "\n".join(x for x in (_context(), extra, _INTENT_HINT.get(intent, "")) if x)

    def _produce(avoid: str) -> str:
        try:
            return brain.inner_voice("spontaneous", extra=ctx_extra, avoid=avoid)
        except Exception:
            return ""

    def _deliver(line: str) -> bool:
        speaker.speak(line, block=False, interrupt=False)
        return True

    res = mind.say(intent, _produce, _deliver)
    if not res.spoken:
        _state["skipped"] = res.reason or "empty"
        return False
    text = res.text
    note_lucy_spoke(text)
    bus.publish(bus.CHAT_ACTIVE, hold_sec=10)
    try:
        import jarvis_bridge
        jarvis_bridge.send_chat("assistant", text)
    except Exception:
        _swallowed()
    with _lock:
        _state["spoken"] = int(_state.get("spoken") or 0) + 1
        _state["skipped"] = ""
        _state["times"].append(now)
        _state["last_user"] = time.monotonic()
    print(f"\n[{'LAF ATTI' if intent == 'callout' else 'İÇ SES'}] {text}")
    return True


def tick() -> str:
    """Döngü adımı: önce inisiyatif motoru (tetik varsa davranış seçer), sonra ekran-değişimi iç sesi."""
    try:
        from core.mind import initiative
        initiative.tick()
    except Exception:
        _swallowed()
    # Etkinlik kanıtlarını kaynağına sor (bayat kanıt → etkinlik biter; core/activity).
    try:
        from core import activity
        activity.tick()
    except (ImportError, RuntimeError, OSError, ValueError):
        _swallowed()
    now = time.monotonic()
    if _busy():
        return ""
    ok, why = _should_try(now)
    if not ok:
        _state["skipped"] = why
        return ""
    with _lock:
        _state["screen_dirty"] = False
    return "screen" if speak("inner_monologue") else ""


def _loop() -> None:
    stop = _state["stop"]
    while not stop.wait(LOOP_SEC):
        try:
            tick()
        except Exception:
            _state["skipped"] = "error"


def start(speaker=None, listener=None, brain=None) -> None:
    with _lock:
        _state.update(speaker=speaker, listener=listener, brain=brain)
        _state["last_user"] = time.monotonic()
        _state["last_spoke"] = 0.0
        if _state["started"]:
            return
        _state["started"] = True
        try:
            from core.mind import initiative
            initiative.register(speak=speak)
        except Exception:
            _swallowed()
        _state["stop"] = threading.Event()
        _state["thread"] = threading.Thread(target=_loop, daemon=True)
        _state["thread"].start()


def stop() -> None:
    with _lock:
        _state["started"] = False
        _state["stop"].set()
        _state["thread"] = None


def status() -> dict:
    with _lock:
        return {
            "started": bool(_state["started"]),
            "spoken": int(_state.get("spoken") or 0),
            "skipped": _state.get("skipped", ""),
            "last_at": float(_state.get("last_spoke") or 0.0),
            "lines": list(_state["lines"]),
        }


# ---- Modül sözleşmesi + olay abonelikleri (Faz 3) ----
from core import bus as _bus  # noqa: E402
from core import modules as _modules  # noqa: E402

MANIFEST = _modules.register(_modules.Manifest(
    name="inner_monologue",
    summary="Sessizlikte/ekran değişince kendi içinden kısa cümle (iç ses)",
    reads=("mood", "posture", "consciousness", "screen"),
    writes=("voice", "inner_lines"),
    subscribes=(_bus.USER_ACTIVITY, _bus.SCREEN_CHANGED),
    publishes=(),
    flag="JARVIS_MODULE_INNER_MONOLOGUE",
    shutdown=stop,
))


def _on_user_activity(**_payload) -> None:
    note_user_activity()


def _on_screen_changed(event=None, **_payload) -> None:
    if MANIFEST.enabled():
        note_screen_change(event)


_bus.subscribe(_bus.USER_ACTIVITY, _on_user_activity, module="inner_monologue")
_bus.subscribe(_bus.SCREEN_CHANGED, _on_screen_changed, module="inner_monologue")
