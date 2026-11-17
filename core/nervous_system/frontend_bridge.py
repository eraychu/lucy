"""Frontend köprüsü — backend'den frontend'e durum/sinyal gönderme."""

def set_state(state):
    """Avatar durumunu güvenle ayarlar."""
    try:
        import jarvis_bridge
        jarvis_bridge.set_state(state)
        if str(state) == "thinking":
            try:
                from core import mood
                _emo = mood.avatar_emotion()
                if _emo and _emo != "neutral":
                    jarvis_bridge.set_emotion(_emo, hold_ms=20000)
            except Exception:
                pass
    except Exception:
        from core.jarvis_log import swallowed as _swallowed
        _swallowed()


def publish_screen_change(ev=None):
    """Ekran izleyici geri çağrısı → olay yolu."""
    try:
        from core.nervous_system.event_bus import publish, SCREEN_CHANGED
        publish(SCREEN_CHANGED, event=ev)
    except Exception:
        from core.jarvis_log import swallowed as _swallowed
        _swallowed()


def set_chat_hold(hold_sec=25.0):
    """Sohbet kilidi: izleme yorumları bu süre boyunca susar."""
    try:
        from core.nervous_system.event_bus import publish, CHAT_ACTIVE
        publish(CHAT_ACTIVE, hold_sec=hold_sec)
    except Exception:
        from core.jarvis_log import swallowed as _swallowed
        _swallowed()


def send_chat(role, text):
    """Sohbet mesajını bridge'e gönder."""
    try:
        import jarvis_bridge
        jarvis_bridge.send_chat(role, text)
    except Exception:
        from core.jarvis_log import swallowed as _swallowed
        _swallowed()