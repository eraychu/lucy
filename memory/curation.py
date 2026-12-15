"""Eray reads, corrects and withdraws what Lucy remembers (memory page `/memory`; Lucy's own `forget_memory` hand).

ONE authority for these changes: every store keeps its own writer (`memory.knowledge`, `memory.sessions`,
`memory.hatiralar`, `memory.skills`, `core.mind.rapport`); this module only orchestrates their small curation functions
and keeps the log. No SQL against another store lives here, none in the HTTP router.

- Kinds (what is listed): `bilgi` (knowledge graph: facts, notes, goals), `hatira` (emotionally weighted memories),
  `ozet` (session summaries), `izlenim` (what she learned about him), `beceri` (the playbook of tool chains).
  Raw conversation rows, the rolling gist tail and the acquaintance evidence buffer are working records, not memories
  he curates; `forget_all_memory` still covers them.
- A withdrawal is REVERSIBLE: the store's own record is removed (so every reader — recall, `memory_lookup`, the prompt
  builders, the embedding matrix — sees it gone at once) and a full snapshot goes to `memory_curation`; `undo` puts it
  back. A summary keeps its row with an empty text (the summarizer's coverage mark must not move); a deleted `hatira`
  leaves a tombstone on its evidence ref, so the same evidence does not write it again.
- The log is also what Lucy learns from: `prompt_line()` states plainly that Eray changed her memory (a fact, no
  instruction, nothing routed through her diary). What she makes of it is hers.
- Privacy: snapshots hold Eray's data, so `forget_all_memory` wipes this table too (`memory/retention.FORGET_TABLES`).
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from datetime import datetime, timezone

from core.jarvis_log import swallowed as _swallowed
from memory import db as _db
from memory import knowledge

TABLE = "memory_curation"
KINDS = {"bilgi": "Bildiklerim", "hatira": "Anılar", "ozet": "Oturum özetleri", "izlenim": "İzlenimler",
         "beceri": "Becerilerim"}
EDITABLE = frozenset({"bilgi", "hatira", "ozet", "izlenim"})   # skills are matched by the vector of the original request
MAX_TEXT = 2000        # engineering: one corrected entry (same bound as `remember_fact`)
KEEP_LOG = 500         # engineering: log rows kept; older rows lose their snapshot (their undo), then the row itself
PROMPT_ITEMS = 4       # engineering: how many recent changes ride in her prompt line
PROTECTED = frozenset({"eray", "jarvis"})   # the learner may not delete these by name; her own hand honours that too
_LOCK = threading.RLock()


class CurationError(RuntimeError):
    """A refused or failed change; the message is plain Turkish and safe to show on the page."""


# ------------------------------------------------------------------ log table
def _ddl() -> None:
    with knowledge.connect() as db:
        db.execute(
            f"CREATE TABLE IF NOT EXISTS {TABLE} ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, at REAL NOT NULL, action TEXT NOT NULL, kind TEXT NOT NULL, "
            "ref TEXT NOT NULL, label TEXT NOT NULL DEFAULT '', before_json TEXT NOT NULL DEFAULT '', "
            "after_text TEXT NOT NULL DEFAULT '', evidence TEXT NOT NULL DEFAULT '', actor TEXT NOT NULL DEFAULT 'eray', "
            "undone INTEGER NOT NULL DEFAULT 0)")
        db.execute(f"CREATE INDEX IF NOT EXISTS idx_{TABLE}_ev ON {TABLE}(kind, evidence)")


def _table_exists() -> bool:
    try:
        with knowledge.connect() as db:
            return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (TABLE,)).fetchone() is not None
    except (sqlite3.Error, OSError):
        return False


def _backup_gate() -> None:
    """The first DDL on the REAL db needs a verified backup (same rule as `hatiralar`); failing = no table, no change."""
    from core import state_backup

    with _db.connect(knowledge.DB_PATH) as db:
        res = db.execute("PRAGMA integrity_check").fetchone()
    if not res or str(res[0]).lower() != "ok":
        raise CurationError("Bellek veritabanı doğrulanamadı; değişiklik yapılmadı.")
    dest = state_backup.snapshot("pre-curation")
    if dest is None or not any(n.endswith(".db") for n in state_backup.restore(dest, dry_run=True)):
        raise CurationError("Yedek alınamadı; değişiklik yapılmadı.")


def _ensure() -> None:
    def fn() -> None:
        if not _table_exists():
            try:
                from memory import hatiralar

                real = hatiralar._is_real_db(knowledge.DB_PATH or _db.default_path())
            except (ImportError, AttributeError):
                real = False
            if real:
                _backup_gate()
            _ddl()

    knowledge.initialize_knowledge()
    _db.run_once("curation.ddl", knowledge.DB_PATH, fn)


def _log_change(action: str, kind: str, ref: str, label: str = "", before=None, after_text: str = "",
                evidence: str = "", actor: str = "eray") -> int:
    _ensure()
    with _LOCK, knowledge.connect() as db:
        cur = db.execute(
            f"INSERT INTO {TABLE} (at, action, kind, ref, label, before_json, after_text, evidence, actor) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (time.time(), action, kind, str(ref), label[:80], json.dumps(before, ensure_ascii=False) if before is not None
             else "", after_text[:MAX_TEXT], evidence[:200], actor))
        new_id = cur.lastrowid
        # storage bound: the oldest rows past KEEP_LOG go (an undo that old is not offered any more)
        db.execute(f"DELETE FROM {TABLE} WHERE id <= ?", (new_id - KEEP_LOG,))
    return int(new_id)


def is_tombstoned(kind: str, evidence: str) -> bool:
    """Was a memory of this kind built from this evidence withdrawn (and not undone)? Missing table = no."""
    if not evidence or not _table_exists():
        return False
    with knowledge.connect() as db:
        return db.execute(f"SELECT 1 FROM {TABLE} WHERE kind=? AND evidence=? AND action='delete' AND undone=0 LIMIT 1",
                          (kind, evidence)).fetchone() is not None


def withdrawn_facts(limit: int = 300) -> list[dict]:
    """Knowledge records that were withdrawn and not undone, newest first: [{"name", "text"}]. The memory writer reads
    them so it does not write back what Eray took out of her memory. Missing table = []."""
    if not _table_exists():
        return []
    out = []
    with knowledge.connect() as db:
        rows = db.execute(f"SELECT label, before_json FROM {TABLE} WHERE kind='bilgi' AND action='delete' AND undone=0 "
                          "ORDER BY id DESC LIMIT ?", (int(limit),)).fetchall()
    for row in rows:
        try:
            ent = (json.loads(row["before_json"] or "{}") or {}).get("entity") or {}
        except (ValueError, TypeError, AttributeError):
            ent = {}
        name = str(ent.get("name") or row["label"] or "").strip()
        if name:
            out.append({"name": name, "text": str(ent.get("description") or "").strip()})
    return out


# ------------------------------------------------------------------ reading
_TR =str.maketrans({"ç": "c", "ğ": "g", "ı": "i", "ö": "o", "ş": "s", "ü": "u", "â": "a", "î": "i", "û": "u"})


def _fold(text) -> str:
    """Search folding (formatting work, not a decision): case and Turkish letters ignored."""
    return str(text or "").replace("İ", "i").replace("I", "ı").casefold().translate(_TR)


def _epoch(value) -> float:
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return datetime.strptime(str(value)[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc).timestamp()
    except ValueError:
        return 0.0


_SOURCE_TR = {"remember_fact": "kendi aklında tuttu", "conversation": "sohbetten çıkardı"}


def _item(kind: str, ident, title: str, text: str, typ: str, source: str, at: float, **extra) -> dict:
    return {"kind": kind, "id": str(ident), "title": title, "text": text, "type": typ, "source": source,
            "at": round(float(at), 1), "editable": kind in EDITABLE, **extra}


def _items_bilgi() -> list[dict]:
    out = []
    for r in knowledge.list_entities():
        try:
            meta = json.loads(r["metadata_json"] or "{}")
        except ValueError:
            meta = {}
        hist = meta.get("status") == "historical"
        out.append(_item("bilgi", r["id"], r["name"], r["description"] or "",
                         r["entity_type"] + (" (eski)" if hist else ""),
                         _SOURCE_TR.get(r["source_type"] or "", r["source_type"] or "bilgi grafiği"),
                         _epoch(r["updated_at"] or r["created_at"])))
    return out


def _items_ozet() -> list[dict]:
    from memory import sessions

    return [_item("ozet", r["id"], "Oturum özeti", r["summary"], "özet", "konuşmalardan özetlendi",
                  _epoch(r["created_at"])) for r in sessions.list_summaries()]


def _items_hatira() -> list[dict]:
    from memory import hatiralar

    out = []
    for r in hatiralar.list_all():
        try:
            details = json.loads(r.get("ayrintilar") or "[]")
        except ValueError:
            details = []
        text = r["ozet"] + ("".join(f"\n- {d}" for d in details) if details and not r.get("detay_silindi") else "")
        out.append(_item("hatira", r["id"], "Anı", text, "anı", r.get("kaynak") or "yaşanan", r.get("created") or 0))
    return out


def _items_izlenim() -> list[dict]:
    from core.mind import rapport

    return [_item("izlenim", r["id"], "İzlenim", r["metin"], r.get("davranis") or "genel",
                  r.get("kaynak") or "gözlemlerinden", r.get("at") or 0) for r in rapport.listed_impressions()]


def _items_beceri() -> list[dict]:
    from memory import skills

    out = []
    for r in skills.list_skills():
        try:
            steps = " → ".join(json.loads(r["steps_json"] or "[]"))
        except ValueError:
            steps = ""
        text = (r["trigger_hint"] + "\n" if r["trigger_hint"] else "") + steps
        out.append(_item("beceri", r["id"], r["name"], text, "beceri", "başarıyla yaptığı işten öğrendi",
                         _epoch(r["last_used"] or r["created_at"])))
    return out


_LISTERS = {"bilgi": _items_bilgi, "hatira": _items_hatira, "ozet": _items_ozet, "izlenim": _items_izlenim,
            "beceri": _items_beceri}


def kinds_info(counts: dict | None = None) -> list[dict]:
    return [{"kind": k, "title": t, "count": (counts or {}).get(k, 0)} for k, t in KINDS.items()]


def list_items(kind: str = "", query: str = "", limit: int = 300, offset: int = 0) -> dict:
    """{"items", "total", "counts"}: every live item (or one kind), newest first, optionally those containing every word
    of `query` (case and Turkish letters ignored). One unreadable store is reported in `errors`, never hides the rest."""
    if kind and kind not in KINDS:
        raise CurationError("Bilinmeyen tür.")
    words = [w for w in _fold(query).split() if w][:8]
    items: list[dict] = []
    counts: dict = {}
    errors: list[str] = []
    for k, fn in _LISTERS.items():
        try:
            rows = fn()
        except (sqlite3.Error, OSError, ImportError, ValueError, TypeError, KeyError):
            _swallowed()
            errors.append(k)
            continue
        if words:
            rows = [r for r in rows if all(w in _fold(f"{r['title']} {r['text']} {r['type']} {r['source']}") for w in words)]
        counts[k] = len(rows)
        if not kind or kind == k:
            items.extend(rows)
    items.sort(key=lambda r: r["at"], reverse=True)
    total = len(items)
    lim = max(1, min(int(limit), 500))
    return {"items": items[max(0, int(offset)):max(0, int(offset)) + lim], "total": total, "counts": counts,
            "errors": errors}


def get_item(kind: str, ident) -> dict | None:
    """One live item or None (also the read-back that proves a withdrawal)."""
    if kind not in KINDS:
        return None
    try:
        return next((r for r in _LISTERS[kind]() if r["id"] == str(ident)), None)
    except (sqlite3.Error, OSError, ImportError, ValueError, TypeError, KeyError):
        _swallowed()
        return None


# ------------------------------------------------------------------ changes
def _after_change() -> None:
    """Everything that may still carry the old content: the recall caches and the hatiralar prompt line (the latter is
    dropped by the store's own writer)."""
    try:
        from memory import retrieval

        retrieval.invalidate_caches()
    except (ImportError, AttributeError):
        _swallowed()
    try:
        from memory import embeddings

        embeddings._QUERY_CACHE.clear()
    except (ImportError, AttributeError):
        _swallowed()


def _embed_sync() -> None:
    try:
        from memory.retrieval import schedule_embedding_sync

        schedule_embedding_sync()
    except Exception:  # noqa: BLE001 — the correction is stored; re-embedding is an optimisation
        _swallowed()


def _int(ident, what="Numara") -> int:
    try:
        return int(str(ident))
    except (TypeError, ValueError):
        raise CurationError(f"{what} geçersiz.") from None


def _short_label(title: str, text: str) -> str:
    """A topic hint for the log: only a real label (not the memory's own sentence)."""
    t = " ".join(str(title or "").split())
    return t if t and t != " ".join(str(text or "").split()) and len(t) <= 40 else ""


def delete(kind: str, ident, actor: str = "eray") -> dict:
    """Withdraw one item (reversible). Returns {"change": <log id>, "kind", "id"}; raises `CurationError`."""
    if kind not in KINDS:
        raise CurationError("Bilinmeyen tür.")
    ident = str(ident)
    label, evidence = "", ""
    with _LOCK:
        _ensure()
        if kind == "bilgi":
            snap = knowledge.remove_entity(_int(ident))
            if snap:
                ent = snap["entity"]
                label = _short_label(ent["name"], ent["description"])
        elif kind == "ozet":
            from memory import sessions

            snap = sessions.get_summary(_int(ident))
            if snap and not snap["summary"]:
                snap = None
            if snap:
                sessions.set_summary(snap["id"], "")
        elif kind == "hatira":
            from memory import hatiralar

            snap = hatiralar.remove(ident)
            evidence = (snap or {}).get("kayit_ref", "")
        elif kind == "izlenim":
            from core.mind import rapport

            snap = rapport.forget_impression(ident)
        else:
            from memory import skills

            snap = skills.remove_skill(_int(ident))
            if snap:
                label = _short_label(snap["name"], "")
        if not snap:
            raise CurationError("Böyle bir kayıt yok (ya da zaten silinmiş).")
        change = _log_change("delete", kind, ident, label, snap, evidence=evidence, actor=actor)
    _after_change()
    _audit(f"{actor}: {kind} #{ident} geri alınabilir biçimde silindi (değişiklik {change})")
    return {"change": change, "kind": kind, "id": ident}


def edit(kind: str, ident, text: str, title: str | None = None, actor: str = "eray") -> dict:
    """Replace the text of one item (his correction; the old text stays in the log for undo)."""
    if kind not in EDITABLE:
        raise CurationError("Bu tür düzenlenemez; silip Lucy'nin yeniden öğrenmesine izin verebilirsin.")
    clean = " ".join(str(text or "").split()) if kind != "hatira" else " ".join(str(text or "").split("\n")[0].split())
    if not clean:
        raise CurationError("Metin boş olamaz (silmek için Sil'i kullan).")
    if len(clean) > MAX_TEXT:
        raise CurationError(f"Metin çok uzun (en fazla {MAX_TEXT} karakter).")
    ident = str(ident)
    with _LOCK:
        _ensure()
        if kind == "bilgi":
            old = knowledge.set_entity_text(_int(ident), clean, name=title if title else None)
            before = old
            label = _short_label((old or {}).get("name", ""), clean)
        elif kind == "ozet":
            from memory import sessions

            prev = sessions.get_summary(_int(ident))
            old = sessions.set_summary(prev["id"], clean) if prev and prev["summary"] else None
            before, label = ({"description": old} if old is not None else None), ""
        elif kind == "hatira":
            from memory import hatiralar

            old = hatiralar.set_ozet(ident, clean)
            before, label = ({"description": old} if old is not None else None), ""
        else:
            from core.mind import rapport

            old = rapport.edit_impression(ident, clean)
            before, label = ({"description": old} if old is not None else None), ""
        if before is None:
            raise CurationError("Kayıt bulunamadı ya da bu ad başka bir kayıtta kullanılıyor.")
        change = _log_change("edit", kind, ident, label, before, after_text=clean, actor=actor)
    if kind == "bilgi":
        _embed_sync()
    _after_change()
    _audit(f"{actor}: {kind} #{ident} düzeltildi (değişiklik {change})")
    return {"change": change, "kind": kind, "id": ident}


def _restore(kind: str, ident: str, snap: dict) -> tuple[bool, str]:
    if kind == "bilgi":
        ok, why = knowledge.restore_entity(snap)
        if ok:
            _embed_sync()
        return ok, why
    if kind == "ozet":
        from memory import sessions

        return (sessions.set_summary(snap["id"], snap["summary"]) is not None), "kayıt yok"
    if kind == "hatira":
        from memory import hatiralar

        return hatiralar.restore(snap)
    if kind == "izlenim":
        from core.mind import rapport

        return rapport.restore_impression(snap), "izlenim geri konamadı"
    from memory import skills

    return skills.restore_skill(snap)


def _reapply(kind: str, ident: str, before: dict) -> bool:
    text = str((before or {}).get("description") or "")
    if kind == "bilgi":
        done = knowledge.set_entity_text(_int(ident), text, name=(before or {}).get("name") or None) is not None
        if done:
            _embed_sync()
        return done
    if kind == "ozet":
        from memory import sessions

        return sessions.set_summary(_int(ident), text) is not None
    if kind == "hatira":
        from memory import hatiralar

        return hatiralar.set_ozet(ident, text) is not None
    from core.mind import rapport

    return rapport.edit_impression(ident, text) is not None


def undo(change_id) -> dict:
    """Reverse one logged change (a delete comes back, an edit returns to the old text). Raises `CurationError`."""
    cid = _int(change_id, "Değişiklik numarası")
    with _LOCK:
        _ensure()
        with knowledge.connect() as db:
            row = db.execute(f"SELECT * FROM {TABLE} WHERE id = ?", (cid,)).fetchone()
        if row is None or not row["before_json"]:
            raise CurationError("Bu değişiklik artık geri alınamıyor.")
        if row["undone"]:
            raise CurationError("Bu değişiklik zaten geri alınmış.")
        try:
            before = json.loads(row["before_json"])
        except ValueError:
            raise CurationError("Değişikliğin kaydı bozuk; geri alınamıyor.") from None
        if row["action"] == "delete":
            ok, why = _restore(row["kind"], row["ref"], before)
        else:
            ok, why = _reapply(row["kind"], row["ref"], before), "kayıt artık yok"
        if not ok:
            raise CurationError(f"Geri alınamadı: {why}.")
        with knowledge.connect() as db:
            db.execute(f"UPDATE {TABLE} SET undone = 1 WHERE id = ?", (cid,))
    _after_change()
    _audit(f"değişiklik {cid} geri alındı")
    return {"change": cid, "kind": row["kind"], "id": row["ref"]}


def changes(limit: int = 40) -> list[dict]:
    """Recent log rows (newest first) for the page; no snapshot content leaves this function."""
    if not _table_exists():
        return []
    with knowledge.connect() as db:
        rows = db.execute(f"SELECT id, at, action, kind, ref, label, after_text, actor, undone, before_json <> '' AS can "
                          f"FROM {TABLE} ORDER BY id DESC LIMIT ?", (max(1, min(int(limit), 200)),)).fetchall()
    return [{"change": r["id"], "at": r["at"], "action": r["action"], "kind": r["kind"], "id": r["ref"],
             "label": r["label"], "text": r["after_text"] if r["action"] == "edit" else "", "actor": r["actor"],
             "undone": bool(r["undone"]), "can_undo": bool(r["can"]) and not r["undone"]} for r in rows]


# ------------------------------------------------------------------ what Lucy knows about it
def _when(t: float, now: float) -> str:
    days = (datetime.fromtimestamp(now).date() - datetime.fromtimestamp(t).date()).days
    return "bugün" if days <= 0 else "dün" if days == 1 else f"{days} gün önce"


_KIND_PHRASE = {"bilgi": "bildiğin bir şeyi", "hatira": "bir anını", "ozet": "bir oturum özetini",
                "izlenim": "bir izlenimini", "beceri": "bir becerini"}


def prompt_line(now: float | None = None) -> str:
    """A plain fact for her consciousness block: Eray changed her memory himself (empty when he did not, or undid it).
    A withdrawn memory's content is NOT repeated here (only a short topic label when there is a real one); a correction
    shows the new text, which is her memory now. No instruction: what she makes of it is hers. Read fresh each time
    (one tiny query): a cache would keep saying it after `forget_all_memory` wiped the log."""
    t = time.time() if now is None else float(now)
    text = ""
    try:
        if _table_exists():
            with knowledge.connect() as db:
                rows = db.execute(f"SELECT at, action, kind, label, after_text FROM {TABLE} "
                                  "WHERE actor='eray' AND undone=0 ORDER BY id DESC LIMIT ?",
                                  (PROMPT_ITEMS,)).fetchall()
            parts = []
            for r in rows:
                what = _KIND_PHRASE.get(r["kind"], "bir kaydını")
                tag = f" («{r['label']}»)" if r["label"] else ""
                if r["action"] == "delete":
                    parts.append(f"{what} sildi{tag} ({_when(r['at'], t)})")
                else:
                    parts.append(f"{what} düzeltti: «{r['after_text'][:100]}» ({_when(r['at'], t)})")
            if parts:
                text = ("- Eray belleğini kendi sayfasından kendisi değiştirdi: " + "; ".join(parts)
                        + ". (Silinenler artık hatıran değil; düzeltilenler yeni haliyle hatıran.)")
    except (sqlite3.Error, OSError):
        _swallowed()
        text = ""
    return text


def _audit(msg: str) -> None:
    try:
        from core.system_log import system_log

        system_log("info", "bellek", msg, echo_console=False)
    except (ImportError, OSError):
        _swallowed()
