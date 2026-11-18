"""Cümle seslendirme sarmalayıcıları (core/brain.py'den ayrıştırıldı — ADR-038 C, 2026-11-18).

`_wrap_directives`: [anim:..]/[ifade:..] yönergelerini ayıklar, duygu + jest gönderir, temiz cümleyi iletir.
"""
from core.jarvis_log import swallowed as _swallowed


def _wrap_directives(on_sentence, user_text=""):
    """on_sentence'i sarar: [anim:..]/[ifade:..] etiketlerini ayıkla, duygu + jest gönder.

    `[anim]` yalnız öneridir; oynatılacak jesti core.mind.gesture o anki duyguya göre seçer."""
    def _speaker(sentence):
        clean, action, emotion = sentence, None, None
        try:
            from core.lucy_presence import parse_directives
            clean, action, emotion = parse_directives(sentence)
        except Exception:
            _swallowed()
        try:
            import jarvis_bridge
            if emotion:
                jarvis_bridge.set_emotion(str(emotion), hold_ms=6000)
            if action:
                from core.mind import gesture
                chosen, why = gesture.choose(str(action), emotion, clean, user_text)
                try:
                    from core.system_log import system_log
                    system_log("info", "gesture", f"öneri={action} duygu={emotion} -> {chosen} ({why})",
                               echo_console=False)
                except Exception:
                    _swallowed()
                if chosen:
                    # Eray istediyse kullanıcı yetkisi; yoksa yalnız jest (speech) — PostureMachine
                    # ilkesi: konuşma/jest alt vücudu değiştiremez (eskiden "rule" ile zeminde değiştirebiliyordu).
                    src = "user" if why == gesture.WHY_REQUESTED else "speech"
                    jarvis_bridge.send_action(chosen, {}, source=src)
        except Exception:
            _swallowed()
        if clean:
            try:
                on_sentence(clean)
            except Exception:
                _swallowed()
    return _speaker
