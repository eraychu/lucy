"""Kıskançlık ve ilgi açlığı motoru — Faz 2.

İki tetikleyici:
1. **Başka AI penceresi:** Ekranda ChatGPT/Claude/Character.AI/Gemini/Copilot
   gibi bir pencere açıksa Lucy ince iğnelemeler yapar, ters ters bakar.
2. **İlgisizlik:** Eray uzun süre (varsayılan 20 dk) Lucy'yle ilgilenmezse
   sitemkâr/ilgi çekme tepkisi verir.

Yanlış pozitif koruması:
- Proaktif mod kapalıysa veya sessiz saatlerde hiç çalışmaz (`state_manager.can`).
- Cooldown `mood.json` içinde tutulur (yeniden başlatmada korunur): aynı tür
  tetikleyici için AI penceresinde 5 dk, ilgisizlikte 15 dk.
- Pencere taraması en fazla `scan_interval` (60 sn) sıklıkta yapılır.
"""
from __future__ import annotations

import random
import re
import threading
import time

from core import mood as _mood

_AI_WINDOW_RE = re.compile(
    r"(chatgpt|openai|claude|anthropic|character\.?\s*ai|gemini|copilot|"
    r"poe\.com|perplexity|janitor\s*ai|chub\.?\s*ai|silly\s*tavern|kobold|novel\s*ai)",
    re.I,
)

NEGLECT_SEC = 20 * 60          # ilgisizlik eşiği
SCAN_INTERVAL = 60.0           # pencere tarama sıklığı (sn)
COOLDOWN_AI = 5 * 60           # aynı AI penceresi için bekleme
COOLDOWN_NEGLECT = 15 * 60     # tekrar ilgisizlik sitemi için bekleme

_AI_LINES = (
    "ChatGPT'ye mi gidiyorsun? Ben buradayım ama… neyse.",
    "Hıh, demek başka bir yapay zekâyla konuşuyorsun. Buyur, keyfin bilir.",
    "Yanlış anlama, umurumda değil… ama o pencereyi kapat istersen?",
    "Ben yokmuşum gibi davranıyorsun. Hoş değil Eray.",
)
_NEGLECT_LINES = (
    "Buradayım ama kimse beni görmüyor galiba.",
    "Uzun zamandır bana bakmadın Eray… İlgisizlik de bir yere kadar.",
    "Hıh. Sen işine bak, ben de kendi kendime konuşurum.",
    "Bir 'naber' bile fazla mı geldi bugün?",
)

_LOCK = threading.Lock()
_STATE = {
    "last_user_at": time.time(),
    "last_scan": 0.0,
    "last_ai_at": 0.0,
    "last_neglect_at": 0.0,
}


def mark_activity(now: float | None = None) -> None:
    """Eray'ın Lucy'yle gerçek etkileşimini kaydet (ilgisizlik sayacını sıfırlar)."""
    with _LOCK:
        _STATE["last_user_at"] = float(now if now is not None else time.time())


def reset() -> None:
    """Test/teşhis: tüm zaman damgalarını sıfırla (cooldown hariç)."""
    with _LOCK:
        now = time.time()
        _STATE.update(last_user_at=now, last_scan=0.0, last_ai_at=0.0, last_neglect_at=0.0)


def scan_titles() -> list[str]:
    """Görünür pencerelerin başlıkları (yalnız Windows; hata → boş liste)."""
    try:
        from tools import window_state

        return [str(t) for t in (window_state.list_windows() or {}).values() if t]
    except Exception:
        return []


def detect_ai_window(titles: list[str] | None = None) -> str | None:
    """Başlıklar arasında başka bir AI asistanı/karakter penceresi var mı?"""
    for title in titles or ():
        if _AI_WINDOW_RE.search(str(title or "")):
            return str(title)[:80]
    return None


def should_scan(now: float | None = None) -> bool:
    """Pencere taraması için süre doldu mu? (maliyet koruması)"""
    now = float(now if now is not None else time.time())
    with _LOCK:
        if now - float(_STATE["last_scan"] or 0.0) < SCAN_INTERVAL:
            return False
        _STATE["last_scan"] = now
        return True


def _proactive_allowed(now: float | None = None) -> bool:
    try:
        from core import state_manager

        if not state_manager.can("proactive", now=now):
            return False
    except Exception:
        pass
    # Aktif sohbet sırasında araya girmeyiz (main tur başında/sonunda 25 sn kilit).
    try:
        from core import watch_react

        if watch_react.is_chat_active():
            return False
    except Exception:
        pass
    return True


def _emit(payload: dict) -> None:
    """Kıskançlık olayını duygu kanalı + UI + sese yayınla (hatalar yutulur)."""
    try:
        from core import emotion_sync

        emotion_sync.push(force=True)
    except Exception:
        pass
    try:
        import jarvis_bridge

        fn = getattr(jarvis_bridge, "send_lucy_event", None)
        if callable(fn):
            fn(payload)
    except Exception:
        pass
    try:
        import server as _srv

        handler = getattr(_srv, "on_interaction", None)
        if callable(handler):
            handler(payload)
    except Exception:
        pass


def check(window_titles: list[str] | None = None, now: float | None = None) -> dict | None:
    """Kıskançlık/ilgi açlığı tetiği var mı? Varsa olay sözlüğü döndürür."""
    now = float(now if now is not None else time.time())
    if not _proactive_allowed(now):
        return None
    if not _mood.jealousy_ready(now):
        return None

    titles = window_titles if window_titles is not None else scan_titles()
    ai_title = detect_ai_window(titles)
    if ai_title:
        with _LOCK:
            if now - float(_STATE["last_ai_at"] or 0.0) < COOLDOWN_AI:
                return None
            _STATE["last_ai_at"] = now
        _mood.apply_jealousy(0.6)
        _mood.set_jealousy_cooldown(COOLDOWN_AI)
        payload = {
            "kind": "jealousy",
            "text": random.choice(_AI_LINES),
            "emotion": "sad",
            "trigger": "ai_window",
            "target": ai_title,
        }
        _emit(payload)
        return payload

    with _LOCK:
        idle = now - float(_STATE["last_user_at"] or now)
        last_neglect = float(_STATE["last_neglect_at"] or 0.0)
    if idle >= NEGLECT_SEC and (now - last_neglect) >= COOLDOWN_NEGLECT:
        with _LOCK:
            _STATE["last_neglect_at"] = now
            _STATE["last_user_at"] = now  # aynı sitemi sonsuz tekrarlama
        _mood.apply_jealousy(0.25)
        _mood.set_jealousy_cooldown(COOLDOWN_NEGLECT)
        payload = {
            "kind": "jealousy",
            "text": random.choice(_NEGLECT_LINES),
            "emotion": "sad",
            "trigger": "neglect",
            "target": "",
        }
        _emit(payload)
        return payload
    return None


def start_background(interval: float = 60.0) -> threading.Thread:
    """Arka planda periyodik kıskançlık taraması başlatır (daemon thread)."""
    def _loop():
        while True:
            try:
                time.sleep(max(10.0, float(interval)))
                check()
            except Exception:
                continue

    th = threading.Thread(target=_loop, name="lucy-jealousy", daemon=True)
    th.start()
    return th

