"""Kişisel veri saklama süresi + "her şeyi unut" komutu.

Saklama (açılışta bir kez, `apply()`):
  * Ham sohbet mesajları `memory.retention_days` günden eskiyse silinir — YALNIZ oturum özetine
    girmiş olanlar (session_summaries.to_msg_id). Özetlenmemiş mesaj asla kaybolmaz.
  * Pano geçmişi `memory.clipboard_retention_days` günden eskiyse silinir (şifre içerebilir).
  * Bilgi grafiği (entities/relations) uzun vadeli bellektir: süreyle silinmez.
  0 gün = sınırsız.

Unutma (`forget_everything`): sohbet geçmişi, özetler, pano, bilgi grafiği, son konuşma özeti silinir; zamanlanmış
işler, öğrenilmiş rutinler ve ayarlar KALIR. Yalnız `forget_all_memory` aracıyla, Eray'ın konuşmalı onayıyla çalışır
(R4, geri alınamaz; ADR-043 A3c). Eskiden kelimeyle tetik + kelimeyle onay + hazır cümlelerdi.
"""
from __future__ import annotations
from core.jarvis_log import swallowed as _swallowed

import sqlite3
import threading
from pathlib import Path

from memory import db as _db

_DB_DEFAULT: Path | None = None   # None -> memory.db path rule; tests set a path here


def _connect(db_path: Path | None = None):
    return _db.connect(db_path or _DB_DEFAULT)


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
            if "heard_words" in tabs:   # raw overheard words: summary purges them; this is the hard upper age
                import time

                from memory.database import HEARD_MAX_AGE_SEC
                cur = db.execute("DELETE FROM heard_words WHERE t < ?", (time.time() - HEARD_MAX_AGE_SEC,))
                if cur.rowcount:
                    out["heard"] = cur.rowcount
    except sqlite3.Error as exc:
        out["error"] = f"{type(exc).__name__}: {exc}"
    if out.get("messages") or out.get("clipboard") or out.get("heard") or out.get("error"):
        _log(f"saklama süresi: {out}")
    return out


def apply_in_background() -> None:
    threading.Thread(target=apply, name="memory-retention", daemon=True).start()


FORGET_TABLES = ("messages", "heard_words", "session_summaries", "clipboard_history",
                 "entity_embeddings", "entity_sources", "relations", "sources", "entities", "hatiralar", "memory_curation",
                 "gelistirme_is")   # Step 6: extension job results can hold Eray's data


def forget_everything(db_path: Path | None = None, clear_gist: bool = True) -> dict:
    """Sohbet + özet + pano + bilgi grafiği. Zamanlanmış işler, rutinler, ayarlar kalır."""
    out: dict = {}
    # FENCE (C6): wipe the acquaintance book first (generation bump: an in-flight evaluation applies nothing), then the
    # impression evidence texts, then the tables - so nothing is re-learned from old evidence.
    # Separate guards: a failed book wipe must not keep the evidence texts.
    try:
        from core.mind import acquaintance

        acquaintance.clear_all()
    except (ImportError, AttributeError, OSError, ValueError):
        _swallowed()
    try:
        from core.mind import rapport

        rapport.forget_evidence()
    except (ImportError, AttributeError, OSError, ValueError):
        _swallowed()
    with _connect(db_path) as db:
        tabs = _tables(db)
        for t in FORGET_TABLES:
            if t in tabs:
                out[t] = db.execute(f"DELETE FROM {t}").rowcount or 0  # noqa: S608 — sabit liste
        if "scheduled_job_provenance" in tabs:
            # Adım 4: zamanlı işler kalır; köken kayıtlarındaki okunan içerik parmak izleri unutulur (yetki ve
            # kirlilik kalır → kirli iş güvenli tarafta koşar). Silinen kayıt değil, sayıya katılmaz.
            from core.scheduler import forget_job_content
            forget_job_content(db)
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
    try:
        from memory import hatiralar
        hatiralar.invalidate_cache()   # drop the cached "Hatırladıkların" line with the table
    except (ImportError, AttributeError):
        _swallowed()
    if db_path is None:   # Y2 D4: only on the real path (tests pass a db_path; scratch processes skip the real bin)
        try:
            from core import own_space

            out["gunluk"] = own_space.forget_diary()   # binned | unverified | none | skipped; works stay
        except (ImportError, AttributeError, OSError, ValueError):
            _swallowed()
            out["gunluk"] = "unverified"
    _log(f"KULLANICI İSTEĞİYLE HER ŞEY UNUTULDU: {out}")
    return out
