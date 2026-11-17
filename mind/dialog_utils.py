"""Diyalog yardımcıları — ses modu, arka plan gözlemciler."""
from core.jarvis_log import swallowed as _swallowed
from core.nervous_system.frontend_bridge import publish_screen_change


def log_tts_mode():
    """Açılışta hangi seslendirme yolunun aktif olduğunu tek satır yazar."""
    try:
        from tools import fish_voice
        if not fish_voice.available():
            print("[SES] Fish anahtarı yok — Cartesia kullanılacak.")
            return
        vid = fish_voice.voice_id()
        if vid:
            print(f"[SES] Fish klonu aktif: {vid[:10]}…")
        else:
            print("[SES] Fish inline klon modu (her cümlede referans gönderiliyor). "
                  "Kalıcı klon için fish.audio'da bakiye yükleyip: python -m tools.fish_voice clone")
    except Exception:
        _swallowed()


def audio_mode() -> bool:
    """Kulaklık mı kullanılıyor? -> True/False.

    Sıra: JARVIS_AUDIO_MODE (.env/ortam) > tercih (ses.audio_mode) > soru.
    Etkileşimsiz başlatmada (stdin yok/tty değil) sormadan varsayılana düşer;
    böylece servis/otomasyon başlatmalarında Jarvis soruya takılmaz.
    """
    from core import config as _config

    env = str(_config.get("audio.mode") or "").strip().lower()
    if env in ("headphones", "kulaklik", "kulaklık", "e", "evet", "yes", "1", "true"):
        return True
    if env in ("speakers", "hoparlor", "hoparlör", "h", "hayir", "hayır", "no", "0", "false"):
        return False
    try:
        from core import preferences

        pref = str(preferences.get("ses.audio_mode", "") or "").strip().lower()
    except Exception:
        pref = ""
    if pref in ("headphones", "speakers"):
        return pref == "headphones"
    try:
        import sys as _sys

        if not _sys.stdin or not _sys.stdin.isatty():
            print("[SES] Kulaklık sorusu atlandı (etkileşimsiz başlatma) — varsayılan: kulaklık.")
            return True
        ans = input("Kulaklık mı kullanıyorsun? (E/h) [bir kez sorulur, kaydedilir]: ").strip().lower()
    except (EOFError, OSError, KeyboardInterrupt):
        print("[SES] Kulaklık sorusu yanıtsız — varsayılan: kulaklık (kaydedilmedi).")
        return True
    headphones = ans not in ("h", "hayır", "hayir", "hoparlör", "hoparlor", "no")
    try:
        from core import preferences
        preferences.set("ses.audio_mode", "headphones" if headphones else "speakers")
        print("[SES] Tercih kaydedildi (data/preferences.json → ses.audio_mode).")
    except Exception:
        _swallowed()
    return headphones


def ensure_background_watchers(on_kill=None):
    """Tüm arka plan gözlemcilerini başlat."""
    try:
        from core.clipboard_watcher import start_clipboard_watcher
        start_clipboard_watcher(
            on_actionable_clip=lambda kind, content, hint: print(f"\n[PANO NÖBETÇİSİ - {kind.upper()}] {hint}")
        )
    except Exception:
        _swallowed()
    try:
        from core.screen_watcher import start_screen_watcher
        from core import inner_monologue as _inner
        start_screen_watcher(on_screen_change=publish_screen_change)
    except Exception:
        _swallowed()
    try:
        from core.safety_shield import start_global_killswitch
        start_global_killswitch(on_trigger=on_kill)
    except Exception:
        _swallowed()
    # Faz 2: kıskançlık/ilgi açlığı taraması (proaktif moda ve sessiz saate saygılı).
    try:
        from core import jealousy_guard
        jealousy_guard.start_background(interval=60.0)
    except Exception:
        _swallowed()