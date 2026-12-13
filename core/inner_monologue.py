"""Lucy's voice loop driver and the delivery of her own decided lines (one mind, ADR-065).

- The 5 s loop drives the initiative tick (senses, inner-state drift, wake events for her life loop) and the activity
  evidence check (engineering poll).
- `say_own`: her life loop's decided line -> VoiceGate -> speaker -> `jarvis_bridge` (memory_gist + phone mirror).
Her private thoughts are no longer generated here by a second model call: what she thinks is her life loop's own
reasoning (`self_loop` notes the `neden` of a quiet look in the private voice, `core/mind/private_voice`).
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
    "last_spoke": 0.0,
    "lines": deque(maxlen=12),
    "skipped": "",
    "spoken": 0,
}

LOOP_SEC = 5.0


def _busy() -> bool:
    """Konuşmacı / dinleyici / proaktif kip / sohbet. "İzleme yorumundan sonra N sn" bloğu yok: zemin ve dürtü karar
    verir."""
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
        return False
    except Exception:
        _swallowed()
    return False


def note_lucy_spoke(text: str = "") -> None:
    with _lock:
        _state["last_spoke"] = time.monotonic()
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


def _after_spoken(text: str, intent: str, now: float) -> None:
    note_lucy_spoke(text)

    try:
        import jarvis_bridge
        jarvis_bridge.send_chat("assistant", text)
    except Exception:
        _swallowed()
    with _lock:
        _state["spoken"] = int(_state.get("spoken") or 0) + 1
        _state["skipped"] = ""
    print(f"\n[LUCY] {text}")


def say_own(text: str, intent: str = "kendi", composed_at: float | None = None, picture_at: float | None = None):
    """One mind (ADR-065): her own decided line (`core/mind/self_act`), spoken through VoiceGate (presence / floor /
    already-speaking gates, repeat guard) and the speaker; recorded like every line of hers (`_after_spoken`:
    consciousness, `jarvis_bridge` chat = memory_gist + phone mirror). Returns VoiceGate's `SayResult`; a refused
    line is dropped, never queued. composed_at: when she looked and composed it (wall clock), so a living line is
    judged against the screen she saw, not the one at speak time (canli_soz). picture_at: when the picture she actually
    looked at was taken (the instant-spectator "after" grab), when she acted from one: the living line's basis is the ring
    frame nearest it, not the frame before the moment."""
    from core import mind

    speaker = _state.get("speaker")
    if speaker is None:
        return mind.SayResult(False, reason="konuşmacı yok")
    if _busy():
        return mind.SayResult(False, reason=f"meşgul ({_state.get('skipped') or 'ses/dinleme'})")
    line = " ".join(str(text or "").split())

    def _deliver(s: str) -> bool:
        # speak() returns False when another sound is playing: not counted as spoken.
        kw = {} if composed_at is None else {"composed_at": composed_at}
        if picture_at is not None:
            kw["picture_at"] = picture_at
        return speaker.speak(s, block=False, interrupt=False, **kw) is not False

    res = mind.say(intent, lambda _avoid: line, _deliver)
    if res.spoken:
        _after_spoken(res.text, intent, time.monotonic())
    else:
        _state["skipped"] = res.reason or "empty"
    return res


def tick() -> str:
    """Loop step: the initiative tick (senses, inner-state drift, wakes her life loop) and the activity check."""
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
    return ""   # the run record's heartbeat is the server's 5 s beat (run_jarvis3d.start_fastapi), not her mind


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
        _state["last_spoke"] = 0.0
        if _state["started"]:
            return
        _state["started"] = True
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


# ---- Modül sözleşmesi (Faz 3) ----
from core import modules as _modules  # noqa: E402

MANIFEST = _modules.register(_modules.Manifest(
    name="inner_monologue",
    summary="Ses döngüsü: inisiyatif tick'i ve Lucy'nin kendi kararıyla söylediği söz",
    reads=("mood", "posture", "consciousness"),
    writes=("voice", "inner_lines"),
    subscribes=(),
    publishes=(),
    flag="JARVIS_MODULE_INNER_MONOLOGUE",
    shutdown=stop,
))
