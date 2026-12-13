"""Frontend köprüsü — backend'den frontend'e durum/sinyal gönderme."""
from core.jarvis_log import swallowed as _swallowed

def set_state(state):
    """Avatar durumunu güvenle ayarlar."""
    try:
        import jarvis_bridge
        jarvis_bridge.set_state(state)
        if str(state) == "thinking":
            try:
                from soul import mood
                _emo = mood.avatar_emotion()
                if _emo and _emo != "neutral":
                    jarvis_bridge.set_emotion(_emo, hold_ms=20000)
            except Exception:
                _swallowed()
    except Exception:
        _swallowed()


def publish_screen_change(ev=None):
    """Ekran izleyici geri çağrısı → olay yolu."""
    try:
        from core.nervous_system.event_bus import publish, SCREEN_CHANGED
        publish(SCREEN_CHANGED, event=ev)
    except Exception:
        _swallowed()


def set_chat_hold(hold_sec=25.0, *, floor=None, turn=None):
    """Sohbet kilidi / konuşma zemini girişi.

    Sabit süreli kilit yoktur; `turn` (kim bir söz söyledi: "eray"/"lucy") ve `floor` (zemin kimde:
    "eray"/"lucy"/"bos") konuşma zeminine yazılır (core/mind/urges; tek yazar initiative). Yalnız süreyle çağrılırsa
    (eski çağıranlar: dokunma tepkisi, kısa karşılık) Lucy'nin bir sözü sayılır; zemini tutmaz.
    `hold_sec` yalnız eski konumsal çağıranlar için durur; yok sayılır."""
    try:
        from core.mind import initiative
        if floor is None and turn is None:
            turn = "lucy"
        initiative.floor_input(holder=floor, turn=turn)
    except (ImportError, ValueError):
        _swallowed()


def set_floor(holder):
    """Konuşma zemini kimde ("eray" | "lucy" | "bos")."""
    try:
        from core.mind import initiative
        initiative.floor_input(holder=holder)
    except (ImportError, ValueError):
        _swallowed()


def send_chat(role, text, tur=None):
    """Sohbet mesajını bridge'e gönder. `tur`: satırın kaynağındaki tür etiketi (ör. "devam", "tekrar"); verilirse
    memory_gist kaydına yazılır (okuyan taraf yeniden söylenen/sürdürülen satırı "kendi örüntü" saymasın)."""
    try:
        import jarvis_bridge
        if tur:
            jarvis_bridge.send_chat(role, text, tur=tur)
        else:
            jarvis_bridge.send_chat(role, text)
    except Exception:
        _swallowed()