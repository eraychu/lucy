"""Fiziksel temas refleksleri — poke/headpat/grab/drop → anında sesli LLM tepkisi.

Eskiden iki parçaydı: etkileşim mantığı (core/interaction_react.py) + 
ses çıkış köprüsü (main.py _bind_interaction_reactor). 
Artık tek modülde: react() → işle, deliver() → konuş.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from typing import Callable

from core.jarvis_log import swallowed as _swallowed

# ---- Durum ----
_LOCK = threading.Lock()
_state = {
    "brain": None,
    "busy_fn": None,
    "user_busy_fn": None,
    "lines": deque(maxlen=4),
}


def set_brain(brain) -> None:
    """LLM bağlamı için brain örneğini kaydet.

    İç sesi `core.interaction_react` üretir; ona da bağlanır. (B.3 refaktöründe bu çağrı düşmüştü →
    sesli modda dokunma/okşama/sallama tepkisi HİÇ üretilmiyordu; canlı test 2026-11-18.)
    """
    with _LOCK:
        _state["brain"] = brain
    from core import interaction_react
    interaction_react.set_brain(brain)


def set_busy_fns(busy_fn, user_busy_fn) -> None:
    """Konuşma durumu sorgulama fonksiyonlarını kaydet."""
    with _LOCK:
        _state["busy_fn"] = busy_fn
        _state["user_busy_fn"] = user_busy_fn
    from core import interaction_react
    interaction_react.set_busy_fns(busy_fn, user_busy_fn)


def _is_busy() -> bool:
    """Lucy veya Eray şu an konuşuyor mu?"""
    try:
        busy = _state.get("busy_fn")
        user = _state.get("user_busy_fn")
        if callable(busy) and busy():
            return True
        if callable(user) and user():
            return True
    except Exception:
        _swallowed()
    return False


def _deliver(text: str, speaker, deliver_fn=None) -> bool:
    """Üretilen metni konuştur (önce harici handler, yoksa doğrudan speaker)."""
    if not text or not text.strip():
        return False
    try:
        if callable(deliver_fn):
            deliver_fn(text)
            return True
        if speaker is not None:
            speaker.speak(text, block=False, interrupt=False)
            try:
                import jarvis_bridge
                jarvis_bridge.send_chat("assistant", text)
            except Exception:
                _swallowed()
            from core.nervous_system.frontend_bridge import set_chat_hold
            set_chat_hold(8, turn="lucy")   # canlilik.v1: Lucy'nin sözü (zemini tutmaz)
            return True
    except Exception:
        _swallowed()
    return False


def handle_physical_contact(payload: dict, speaker=None, deliver_fn=None):
    """Fiziksel temas olayını işle: LLM'e sor, konuştur.
    
    Bu fonksiyon _bind_interaction_reactor'da yapılanı yapar.
    main.py'den şu şekilde çağrılır:
        on_interaction = lambda p: touch_reflex.handle_physical_contact(p, speaker)
    """
    data = payload or {}
    kind = str(data.get("trigger") or data.get("kind") or "").strip().lower()
    if kind.endswith("_ack"):
        kind = kind[:-4]
    if not kind:
        return
    
    if _is_busy():
        return
    
    with _LOCK:
        _state["lines"].append(f"{kind}:{data.get('region','?')}")
    
    # Event bus'a yayınla — interaction_react dinler
    try:
        from core.nervous_system.event_bus import publish, PHYSICAL_CONTACT
        publish(PHYSICAL_CONTACT, kind=kind,
                region=str(data.get("region") or "?"),
                intensity=float(data.get("intensity") or 0.5),
                deliver=lambda text: _deliver(text, speaker, deliver_fn))
    except Exception:
        _swallowed()


def status() -> dict:
    with _LOCK:
        return {"lines": list(_state["lines"]), "has_brain": _state["brain"] is not None}