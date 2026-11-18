import re
from core.jarvis_log import swallowed as _swallowed
import sqlite3
import threading
import time
from pathlib import Path
from typing import Callable, Optional

_DB_PATH = Path(__file__).resolve().parent.parent / "memory" / "jarvis.db"
_URL_RE = re.compile(r"^https?://\S+$", re.I)
_ERR_RE = re.compile(r"(Traceback \(most recent call last\)|Exception:|Error:|HATA:|SyntaxError|TypeError|ValueError)", re.I)

_WATCHER_RUNNING = False
_LATEST_CLIP_EVENT: dict = {}


def classify_clipboard(text: str) -> str:
    clean = (text or "").strip()
    if not clean:
        return "empty"
    if _URL_RE.match(clean):
        return "url"
    if _ERR_RE.search(clean):
        return "error"
    if len(clean) >= 180:
        return "long_text"
    return "short_text"


def _save_clip_db(kind: str, content: str):
    try:
        with sqlite3.connect(_DB_PATH, timeout=10.0) as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS clipboard_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    kind TEXT NOT NULL,
                    content TEXT NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            db.execute("INSERT INTO clipboard_history (kind, content) VALUES (?, ?)", (kind, content[:4000]))
    except Exception:
        _swallowed()


def _sensitive_window() -> bool:
    """Parola yöneticisi / banka / giriş penceresi öndeyken pano OKUNMAZ (G-SEC c)."""
    try:
        from core.brain_policy import SENSITIVE_WINDOW_KEYWORDS
        from tools.window_state import foreground_title

        title = (foreground_title() or "").casefold()
        return any(k in title for k in SENSITIVE_WINDOW_KEYWORDS)
    except ImportError:
        return False


def screen_clip(cur: str) -> tuple[str, str]:
    """(kaydedilecek metin, gizli türü). Gizliyse metin boş döner: DB'ye ve RAM'e GİRMEZ (G-SEC c)."""
    from core import secret_filter

    kind = secret_filter.classify(cur)
    if kind and len(cur.strip()) <= 160:
        return "", kind             # kısa pano = büyük ihtimalle yalnız gizli bilginin kendisi
    return secret_filter.redact(cur), ""   # uzun metin (log vb.): gizliler sansürlenerek saklanır


def get_latest_clipboard_event() -> dict:
    return dict(_LATEST_CLIP_EVENT)


def start_clipboard_watcher(on_actionable_clip: Optional[Callable[[str, str, str], None]] = None, poll_sec: float = 0.8):
    """Panoyu arka planda izler; URL, hata kodu veya uzun metin kopyalandığında tetiklenir."""
    global _WATCHER_RUNNING
    if _WATCHER_RUNNING:
        return
    _WATCHER_RUNNING = True

    def _loop():
        global _LATEST_CLIP_EVENT
        try:
            import pyperclip
        except Exception:
            return
        last_seen = ""
        try:
            last_seen = pyperclip.paste() or ""
        except Exception:
            _swallowed()

        while _WATCHER_RUNNING:
            try:
                cur = pyperclip.paste() or ""
                if cur and cur != last_seen:
                    last_seen = cur
                    if _sensitive_window():
                        continue
                    cur, secret = screen_clip(cur)
                    if secret:
                        # İçerik değil, yalnız TÜR loglanır.
                        from core.system_log import system_log
                        system_log("info", "clipboard", f"gizli bilgi ({secret}) kaydedilmedi", echo_console=False)
                        continue
                    kind = classify_clipboard(cur)
                    _save_clip_db(kind, cur)
                    if kind in ("url", "error", "long_text"):
                        hints = {
                            "url": "Panoya yeni bir bağlantı kopyalandı; içeriğini özetleyebilir veya açabilirim.",
                            "error": "Panoya bir hata kaydı kopyalandı; nedenini ve çözümünü hemen analiz edebilirim.",
                            "long_text": "Panoya uzun bir metin kopyalandı; özetleyebilir veya çevirebilirim.",
                        }
                        _LATEST_CLIP_EVENT = {"kind": kind, "content": cur, "hint": hints[kind], "ts": time.time()}
                        if on_actionable_clip:
                            on_actionable_clip(kind, cur, hints[kind])
            except Exception:
                _swallowed()
            time.sleep(poll_sec)

    threading.Thread(target=_loop, daemon=True).start()