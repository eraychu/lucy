"""Emotionally weighted memories (C6 T5b-store). Interim store under ADR-022 Open Decision 8: a narrow facade on
`memory.db.connect`; no raw SQL leaks to callers.

- Strength is computed lazily at read time: `exp(-age / tau)`, `tau = taban_tau x (1 + duygu_carpani x agirlik^2) x
  (1 + iz)` (`ic_dunya.hatira`). Nothing ticks; no counter or clock decides behaviour (G44).
- Details fade faster than the gist (`guc ** ayrinti_us`); `prune()` physically deletes faded details (the gist stays,
  `silik=True`). `prune()` is called at the T4 boundary.
- `note_recalled(id)` is the ONLY trace writer and runs on a real recall only (an advertiser `hatirla` or a
  `memory_lookup` hit), never on prompt display. `recall()` and `prompt_section()` are read-only.
- DDL runs on the first `add` (`db.run_once`); reads tolerate a missing table. Before the first DDL on the REAL db a
  verified backup is required (`state_backup.snapshot` + `integrity_check`); if it fails no table is created.
- `kayit_ref = "<evidence_id>:<kind>"` is UNIQUE (idempotent add). Raw Eray text never goes in (PRIV): summaries and
  details are model paraphrases with engineering length bounds.
"""
from __future__ import annotations

import json
import math
import sqlite3
import sys
import threading
import time
import uuid
from pathlib import Path

from core import data_paths
from core.jarvis_log import swallowed as _swallowed
from memory import db as _db

TABLE = "hatiralar"
_TAG = "hatiralar.ddl"
_LOCK = threading.RLock()

# engineering bounds (storage / prompt budget), not behaviour
OZET_MAX = 200
AYRINTI_MAX = 200
AYRINTI_ADET_MAX = 5
PROMPT_CAP = 400          # chars of the "Hatırladıkların" section (the consciousness block budget is 3000)
PROMPT_ADET = 4           # memories shown at most
REKABET_ILK_N = 20        # top-N by strength re-ranked by embedding similarity in recall()
_CACHE_TTL_SN = 300.0     # engineering: prompt cache refresh (the cache is also dropped on every write)

_DEFAULTS = {"taban_tau_sn": 172800.0, "duygu_carpani": 25.0, "ayrinti_us": 2.0, "unutma_esigi": 0.15,
             "anilma_artis": 0.5}

_CACHE: dict = {"text": None, "at": 0.0, "gen": 0}   # gen: bumped on every write/forget


class _BackupGateError(RuntimeError):
    """The pre-DDL backup/integrity gate failed: no table is created."""


def _params() -> dict:
    try:
        from soul import persona

        raw = persona.ic_dunya().get("hatira")
    except (ImportError, AttributeError):
        _swallowed()
        raw = None
    out = dict(_DEFAULTS)
    if isinstance(raw, dict):
        for k in _DEFAULTS:
            try:
                out[k] = float(raw[k])
            except (KeyError, TypeError, ValueError):
                pass
    return out


def onem(word: str) -> float:
    """Memory weight for the model's importance word (`zayif | orta | guclu`; `ic_dunya.hatira.onem`)."""
    fb = {"zayif": 0.2, "orta": 0.5, "guclu": 0.9}
    if word not in fb:
        raise ValueError(f"bilinmeyen önem: {word}")
    try:
        from soul import persona

        tab = (persona.ic_dunya().get("hatira") or {}).get("onem") or {}
        return max(0.0, min(1.0, float(tab[word])))
    except (ImportError, AttributeError, KeyError, TypeError, ValueError):
        return fb[word]


# ------------------------------------------------------------------ storage
def _ddl(path) -> None:
    with _db.connect(path) as db:
        db.execute(
            f"CREATE TABLE IF NOT EXISTS {TABLE} ("
            "id TEXT PRIMARY KEY, ozet TEXT NOT NULL, ayrintilar TEXT NOT NULL DEFAULT '[]', "
            "duygu TEXT NOT NULL DEFAULT '{}', agirlik REAL NOT NULL, kaynak TEXT NOT NULL DEFAULT '', "
            "kayit_ref TEXT NOT NULL, created REAL NOT NULL, hatirlandi REAL, iz REAL NOT NULL DEFAULT 0, "
            "detay_silindi INTEGER NOT NULL DEFAULT 0)")
        db.execute(f"CREATE UNIQUE INDEX IF NOT EXISTS idx_{TABLE}_ref ON {TABLE}(kayit_ref)")


def _table_exists(path) -> bool:
    try:
        with _db.connect(path) as db:
            return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (TABLE,)).fetchone() is not None
    except (sqlite3.Error, OSError):  # unreadable DB = no table
        _swallowed()
        return False


def _is_real_db(path) -> bool:
    try:
        return data_paths.real_data() and Path(path).resolve() == Path(_db.REAL_DB).resolve()
    except (OSError, ValueError):
        return False


def _backup_gate(path) -> None:
    """Verified backup + integrity before the first DDL on the real DB; raises `_BackupGateError` on any failure."""
    from core import state_backup

    # integrity first: snapshotting a corrupt DB on every retry would rotate good snapshots out (KEEP_LAST)
    with _db.connect(path) as db:
        res = db.execute("PRAGMA integrity_check").fetchone()
    if not res or str(res[0]).lower() != "ok":
        raise _BackupGateError("integrity_check failed")
    dest = state_backup.snapshot("pre-hatiralar")
    if dest is None:
        raise _BackupGateError("snapshot failed")
    names = state_backup.restore(dest, dry_run=True)
    if not any(n.endswith(".db") for n in names):
        raise _BackupGateError("snapshot has no db")


def _ensure(path) -> None:
    def fn() -> None:
        if not _table_exists(path):
            if _is_real_db(path):
                _backup_gate(path)
            _ddl(path)

    _db.run_once(_TAG, path, fn)


def _invalidate() -> None:
    with _LOCK:
        _CACHE["gen"] += 1
        _CACHE["text"] = None


def _paused() -> bool:
    """Omni paused (Eray's private moment) -> no record. Unreadable = paused (privacy side)."""
    mod = sys.modules.get("perception.omni_watch")
    if mod is None:
        return False
    try:
        return bool(mod.status().get("paused"))
    except (AttributeError, TypeError, ValueError, KeyError, RuntimeError, OSError):
        _swallowed()
        return True


def _clean(text: object, cap: int) -> str:
    return " ".join(str(text or "").split())[:cap]


def add(ozet: str, ayrintilar: list[str], duygu: dict, agirlik: float, kaynak: str, kayit_ref: str,
        now: float | None = None) -> str:
    """Store one memory; returns its id, or "" when nothing was stored (no evidence ref, private moment, backup gate
    failed). Idempotent: the same `kayit_ref` returns the existing id."""
    ref = _clean(kayit_ref, 120)
    gist = _clean(ozet, OZET_MAX)
    if not ref or ":" not in ref or not gist:
        return ""   # no evidence, no memory
    if _paused():
        return ""
    if _tombstoned(ref):
        return ""   # Eray deleted this memory from his page: the same evidence does not bring it back
    details = [d for d in (_clean(x, AYRINTI_MAX) for x in (ayrintilar or [])) if d][:AYRINTI_ADET_MAX]
    try:
        w = max(0.0, min(1.0, float(agirlik)))
    except (TypeError, ValueError):
        return ""
    feel = duygu if isinstance(duygu, dict) else {}
    t = time.time() if now is None else float(now)
    path = _db.default_path()
    try:
        _ensure(path)
    except _BackupGateError:
        _swallowed("hatiralar backup gate")
        return ""
    new_id = uuid.uuid4().hex[:12]
    with _LOCK, _db.connect(path) as db:
        db.execute(f"INSERT OR IGNORE INTO {TABLE} (id, ozet, ayrintilar, duygu, agirlik, kaynak, kayit_ref, created) "
                   "VALUES (?,?,?,?,?,?,?,?)",
                   (new_id, gist, json.dumps(details, ensure_ascii=False), json.dumps(feel, ensure_ascii=False),
                    w, _clean(kaynak, 80), ref, t))
        row = db.execute(f"SELECT id FROM {TABLE} WHERE kayit_ref=?", (ref,)).fetchone()
    _invalidate()
    return row[0] if row else ""


def _tombstoned(ref: str) -> bool:
    try:
        from memory import curation

        return curation.is_tombstoned("hatira", ref)
    except (ImportError, AttributeError, sqlite3.Error, OSError, ValueError):   # no log table / unreadable: not deleted
        return False


def _guc(row, now: float, p: dict) -> float:
    ref_t = row["hatirlandi"] if row["hatirlandi"] is not None else row["created"]
    age = max(0.0, now - float(ref_t))
    tau = p["taban_tau_sn"] * (1.0 + p["duygu_carpani"] * row["agirlik"] ** 2) * (1.0 + max(0.0, row["iz"]))
    return math.exp(-age / max(1.0, tau))


def _rows(now: float) -> list[dict]:
    """All memories with computed strength, strongest first. Missing table / unreadable DB -> []."""
    path = _db.default_path()
    p = _params()
    try:
        with _db.connect(path, rows=True) as db:
            raw = db.execute(f"SELECT * FROM {TABLE}").fetchall()
    except (sqlite3.Error, OSError):  # no table / unreadable DB -> empty
        return []
    out = []
    for r in raw:
        g = _guc(r, now, p)
        faded = bool(r["detay_silindi"]) or g ** p["ayrinti_us"] < p["unutma_esigi"]
        try:
            stored = [] if r["detay_silindi"] else list(json.loads(r["ayrintilar"]))
        except (ValueError, TypeError):
            stored = []
        out.append({"id": r["id"], "ozet": r["ozet"], "ayrintilar": [] if faded else stored, "silik": faded,
                    "guc": g, "agirlik": r["agirlik"], "_var": bool(stored)})
    out.sort(key=lambda m: m["guc"], reverse=True)
    return out


def recall(sorgu: str, n: int, now: float | None = None) -> list[dict]:
    """Top `n` memories for `sorgu`: ranked by strength, the top 20 re-ranked by embedding similarity (falls back to
    strength order when embeddings are unavailable). Read-only: the caller calls `note_recalled` on a real recall."""
    t = time.time() if now is None else float(now)
    rows = _rows(t)[:max(REKABET_ILK_N, n)]
    if (sorgu or "").strip() and len(rows) > 1:
        try:
            from memory import embeddings

            q = embeddings.embed_query(sorgu)
            docs = embeddings.embed_documents_batch([r["ozet"] for r in rows]) if q is not None else []
            if q is not None and len(docs) == len(rows) and all(d is not None for d in docs):
                sims = [float(q @ d) for d in docs]
                rows = [r for _, r in sorted(zip(sims, rows), key=lambda x: x[0], reverse=True)]
        except (ImportError, OSError, ValueError, TypeError, RuntimeError):  # best effort (network, numpy shape)
            _swallowed("hatiralar recall embeddings")
    return [{k: v for k, v in r.items() if k in ("id", "ozet", "ayrintilar", "silik", "guc")}
            for r in rows[:max(0, n)]]


def since(t0: float, n: int) -> list[dict]:
    """Memories created at or after `t0` (oldest first, at most `n`; gists only, no embeddings). Read-only: a look at
    the day for the diary is not a recall, so traces are not touched. Missing table / unreadable DB -> []."""
    if n <= 0:
        return []
    try:
        with _db.connect(_db.default_path(), rows=True) as db:
            raw = db.execute(f"SELECT id, ozet, created FROM {TABLE} WHERE created >= ? ORDER BY created ASC LIMIT ?",
                             (float(t0), int(n))).fetchall()
    except (sqlite3.Error, OSError, TypeError, ValueError):  # no table / unreadable DB -> empty
        return []
    return [{"id": r["id"], "ozet": r["ozet"], "at": float(r["created"])} for r in raw]


def note_recalled(mem_id: str, now: float | None = None) -> None:
    """Real recall: the trace saturates toward 1 and the age baseline restarts. The only trace writer."""
    t = time.time() if now is None else float(now)
    art = max(0.0, min(1.0, _params()["anilma_artis"]))
    try:
        with _LOCK, _db.connect(_db.default_path()) as db:
            db.execute(f"UPDATE {TABLE} SET iz = iz + (1.0 - iz) * ?, hatirlandi = ? WHERE id = ?", (art, t, mem_id))
    except (sqlite3.Error, OSError):  # no table yet / unreadable: nothing to reinforce
        _swallowed("hatiralar note_recalled")
        return
    _invalidate()


def prune(now: float | None = None) -> int:
    """Physically delete faded details (the gist stays). Returns the number of memories whose details were deleted."""
    t = time.time() if now is None else float(now)
    faded = [m["id"] for m in _rows(t) if m["silik"] and m["_var"]]
    if not faded:
        return 0
    try:
        with _LOCK, _db.connect(_db.default_path()) as db:
            db.executemany(f"UPDATE {TABLE} SET ayrintilar='[]', detay_silindi=1 WHERE id=?", [(i,) for i in faded])
    except (sqlite3.Error, OSError):
        _swallowed("hatiralar prune")
        return 0
    _invalidate()
    return len(faded)


def prompt_section() -> str:
    """The "Hatırladıkların" line for the consciousness block; reads a cache, never writes the trace. No strengths."""
    now_m = time.monotonic()
    with _LOCK:
        cached, gen = _CACHE["text"], _CACHE["gen"]
        if cached is not None and now_m - _CACHE["at"] < _CACHE_TTL_SN:
            return cached
    items = []
    for m in _rows(time.time())[:PROMPT_ADET]:
        s = m["ozet"]
        if m["silik"]:
            s += " (ayrıntısı silikleşti)"
        elif m["ayrintilar"]:
            s += " — " + m["ayrintilar"][0]
        items.append(s)
    text = ""
    if items:
        text = "- Hatırladıkların (Eray'la yaşadıkların): " + "; ".join(items)
        if len(text) > PROMPT_CAP:
            text = text[:PROMPT_CAP - 1].rstrip() + "…"
    with _LOCK:
        if _CACHE["gen"] == gen:   # a write/forget during the read: do not cache the stale (maybe deleted) text
            _CACHE["text"] = text
            _CACHE["at"] = now_m
    return text


def invalidate_cache() -> None:
    _invalidate()


# ---- curation hands (Eray's memory page, `memory/curation.py`) ----
def list_all() -> list[dict]:
    """Every memory as stored (newest first), for the page. Missing table / unreadable DB -> []."""
    try:
        with _db.connect(_db.default_path(), rows=True) as db:
            raw = db.execute(f"SELECT * FROM {TABLE} ORDER BY created DESC").fetchall()
    except (sqlite3.Error, OSError):
        return []
    return [dict(r) for r in raw]


def get(mem_id: str) -> dict | None:
    try:
        with _db.connect(_db.default_path(), rows=True) as db:
            row = db.execute(f"SELECT * FROM {TABLE} WHERE id=?", (str(mem_id),)).fetchone()
    except (sqlite3.Error, OSError):
        return None
    return dict(row) if row else None


def remove(mem_id: str) -> dict | None:
    """Delete one memory; returns its row so `restore` can put it back (None when it does not exist)."""
    snap = get(mem_id)
    if snap is None:
        return None
    with _LOCK, _db.connect(_db.default_path()) as db:
        db.execute(f"DELETE FROM {TABLE} WHERE id=?", (snap["id"],))
    _invalidate()   # the cached "Hatırladıkların" line must not keep saying it
    return snap


def restore(snap: dict) -> tuple[bool, str]:
    if not isinstance(snap, dict) or not snap.get("id") or not snap.get("kayit_ref"):
        return False, "kayıt bozuk"
    path = _db.default_path()
    try:
        _ensure(path)
    except _BackupGateError:
        return False, "yedek alınamadı"
    cols = ("id", "ozet", "ayrintilar", "duygu", "agirlik", "kaynak", "kayit_ref", "created", "hatirlandi", "iz",
            "detay_silindi")
    with _LOCK, _db.connect(path) as db:
        if db.execute(f"SELECT 1 FROM {TABLE} WHERE id=? OR kayit_ref=?", (snap["id"], snap["kayit_ref"])).fetchone():
            return True, "zaten yerinde"
        db.execute(f"INSERT INTO {TABLE} ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)})",
                   tuple(snap.get(c) for c in cols))
    _invalidate()
    return True, ""


def set_ozet(mem_id: str, text: str) -> str | None:
    """Replace the gist of one memory (Eray's correction). Returns the old gist, or None when it does not exist."""
    gist = _clean(text, OZET_MAX)
    if not gist:
        return None
    old = get(mem_id)
    if old is None:
        return None
    with _LOCK, _db.connect(_db.default_path()) as db:
        db.execute(f"UPDATE {TABLE} SET ozet=? WHERE id=?", (gist, old["id"]))
    _invalidate()
    return old["ozet"]
