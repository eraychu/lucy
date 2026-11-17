"""Kişisel veri saklama süresi + "her şeyi unut" komutu.

Saklama (açılışta bir kez, `apply()`):
  * Ham sohbet mesajları `memory.retention_days` günden eskiyse silinir — YALNIZ oturum özetine
    girmiş olanlar (session_summaries.to_msg_id). Özetlenmemiş mesaj asla kaybolmaz.
  * Pano geçmişi `memory.clipboard_retention_days` günden eskiyse silinir (şifre içerebilir).
  * Bilgi grafiği (entities/relations) uzun vadeli bellektir: süreyle silinmez.
  0 gün = sınırsız.

Unutma (iki adımlı, sesli):
  "Lucy her şeyi unut"  → ne silineceğini söyler, onay ister (45 sn)
  "evet, hepsini unut"  → sohbet geçmişi, özetler, pano, bilgi grafiği, son konuşma özeti silinir.
  Zamanlanmış işler, öğrenilmiş rutinler ve ayarlar KALIR.
"""
from __future__ import annotations
from core.jarvis_log import swallowed as _swallowed

import re
import sqlite3
import threading
import time
from pathlib import Path

_DB_DEFAULT = Path(__file__).resolve().parent / "jarvis.db"
CONFIRM_WINDOW_SEC = 45.0

_FOLD = str.maketrans("çğıöşü", "cgiosu")
_RE_FORGET = re.compile(
    r"\b(her ?seyi unut|hepsini unut|tum hafizani (sil|temizle|sifirla)|hafizani (sil|temizle|sifirla)|"
    r"beni unut|butun hafizani sil)\b")
_RE_CONFIRM = re.compile(r"\b(evet\W*(hepsini|her ?seyi) unut|evet\W*sil|onayliyorum|eminim\W*sil)\b")
_RE_CANCEL = re.compile(r"\b(vazgectim|iptal|hayir|unutma|silme)\b")

_LOCK = threading.Lock()
_pending = {"at": 0.0}


def _norm(text: str) -> str:
    t = (text or "").replace("İ", "i").replace("I", "ı").casefold().translate(_FOLD)
    t = re.sub(r"^(?:hey\s+|tamam\s+)?(?:lucy|jarvis)[,\s]+", "", t)
    return re.sub(r"\s+", " ", t).strip(" .,!?…")


def _connect(db_path: Path | None = None):
    return sqlite3.connect(str(db_path or _DB_DEFAULT), timeout=10.0)


def _tables(db) -> set[str]:
    return {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def _log(msg: str) -> None:
    try:
        from core.system_log import system_log
        system_log("info", "memory", msg)
    except Exception:
        _swallowed()


def apply(db_path: Path | None = None, retention_days: int | None = None,
          clipboard_days: int | None = None) -> dict:
    """Süresi dolan kişisel veriyi sil. Dönüş: silinen satır sayıları."""
    if retention_days is None or clipboard_days is None:
        from core import config
        retention_days = config.get("memory.retention_days") if retention_days is None else retention_days
        clipboard_days = config.get("memory.clipboard_retention_days") if clipboard_days is None else clipboard_days
    out: dict[str, int | str] = {"messages": 0, "clipboard": 0}
    try:
        with _connect(db_path) as db:
            tabs = _tables(db)
            if retention_days and retention_days > 0 and "messages" in tabs:
                summarized = 0
                if "session_summaries" in tabs:
                    summarized = int(db.execute(
                        "SELECT COALESCE(MAX(to_msg_id), 0) FROM session_summaries").fetchone()[0] or 0)
                cur = db.execute(
                    "DELETE FROM messages WHERE id <= ? AND created_at < datetime('now', ?)",
                    (summarized, f"-{int(retention_days)} days"))
                out["messages"] = cur.rowcount or 0
            if clipboard_days and clipboard_days > 0 and "clipboard_history" in tabs:
                cur = db.execute("DELETE FROM clipboard_history WHERE created_at < datetime('now', ?)",
                                 (f"-{int(clipboard_days)} days",))
                out["clipboard"] = cur.rowcount or 0
    except sqlite3.Error as exc:
        out["error"] = f"{type(exc).__name__}: {exc}"
    if out.get("messages") or out.get("clipboard") or out.get("error"):
        _log(f"saklama süresi: {out}")
    return out


def apply_in_background() -> None:
    threading.Thread(target=apply, name="memory-retention", daemon=True).start()


FORGET_TABLES = ("messages", "session_summaries", "clipboard_history",
                 "entity_embeddings", "entity_sources", "relations", "sources", "entities")


def forget_everything(db_path: Path | None = None, clear_gist: bool = True) -> dict:
    """Sohbet + özet + pano + bilgi grafiği. Zamanlanmış işler, rutinler, ayarlar kalır."""
    out: dict = {}
    with _connect(db_path) as db:
        tabs = _tables(db)
        for t in FORGET_TABLES:
            if t in tabs:
                out[t] = db.execute(f"DELETE FROM {t}").rowcount or 0  # noqa: S608 — sabit liste
    if clear_gist:
        try:
            from core import memory_gist
            memory_gist.clear()
        except Exception:
            _swallowed()
    try:
        from memory import embeddings
        embeddings._QUERY_CACHE.clear()
    except Exception:
        _swallowed()
    _log(f"KULLANICI İSTEĞİYLE HER ŞEY UNUTULDU: {out}")
    return out


def handle_command(text: str, now: float | None = None, db_path: Path | None = None) -> str | None:
    """Unutma komutu ve onayı. Cevap cümlesi ya da (komut değilse) None."""
    norm = _norm(text)
    if not norm:
        return None
    now = time.monotonic() if now is None else now
    with _LOCK:
        waiting = _pending["at"] > 0 and now - _pending["at"] < CONFIRM_WINDOW_SEC
        if waiting and _RE_CONFIRM.search(norm):
            _pending["at"] = 0.0
            confirm = True
        elif waiting and _RE_CANCEL.search(norm):
            _pending["at"] = 0.0
            return "Tamam, vazgeçtim. Hiçbir şeyi silmedim."
        elif _RE_FORGET.search(norm) and len(norm.split()) <= 8:
            _pending["at"] = now
            return ("Bu, konuşmalarımızı, öğrendiğim her şeyi ve pano geçmişini kalıcı olarak siler, geri "
                    "alınamaz. Hatırlatmaların ve rutinlerin kalır. Emin misin? Eminsen 'evet, hepsini unut' de.")
        else:
            return None
    if confirm:
        try:
            res = forget_everything(db_path=db_path)
        except Exception as exc:
            _log(f"unutma başarısız: {type(exc).__name__}: {exc}")
            return "Silmeye çalıştım ama bir hata oldu; hiçbir şeyin silindiğinden emin değilim."
        n = sum(v for v in res.values() if isinstance(v, int))
        return f"Tamam. Her şeyi unuttum ({n} kayıt silindi). Yeni bir sayfa açıyoruz."
    return None


def _reset_for_tests() -> None:
    with _LOCK:
        _pending["at"] = 0.0
