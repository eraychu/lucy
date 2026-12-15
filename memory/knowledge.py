import json
from datetime import datetime, timezone

from memory import db as _db

DB_PATH = None   # None -> memory.db path rule; tests/eval set a path here
PROTECTED_DELETE_KEYS = {"eray", "jarvis"}


def _norm_key(text):
    if not text:
        return ""
    return text.strip().replace("İ", "i").replace("I", "ı").casefold()


def _utc_now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def _parse_metadata(raw):
    if not raw:
        return {}
    try:
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def connect():
    return _db.connect(DB_PATH, rows=True)


def initialize_knowledge():
    """Knowledge-graph schema; the DDL runs once per DB file (it used to run on every memory fetch)."""
    _db.run_once("knowledge", DB_PATH, _create_knowledge_schema)


def _create_knowledge_schema():
    with connect() as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS entities (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                entity_type TEXT NOT NULL,
                description TEXT DEFAULT '',
                metadata_json TEXT DEFAULT '{}',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );

            CREATE UNIQUE INDEX IF NOT EXISTS idx_entities_name_type
            ON entities(name COLLATE NOCASE, entity_type);

            CREATE TABLE IF NOT EXISTS relations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source_entity_id INTEGER NOT NULL,
                target_entity_id INTEGER NOT NULL,
                relation_type TEXT NOT NULL,
                weight REAL DEFAULT 1.0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(source_entity_id) REFERENCES entities(id)
                    ON DELETE CASCADE,
                FOREIGN KEY(target_entity_id) REFERENCES entities(id)
                    ON DELETE CASCADE,
                UNIQUE(source_entity_id, target_entity_id, relation_type)
            );

            CREATE TABLE IF NOT EXISTS sources (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source_type TEXT NOT NULL,
                title TEXT NOT NULL,
                content_hash TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS entity_sources (
                entity_id INTEGER NOT NULL,
                source_id INTEGER NOT NULL,
                excerpt TEXT DEFAULT '',
                FOREIGN KEY(entity_id) REFERENCES entities(id)
                    ON DELETE CASCADE,
                FOREIGN KEY(source_id) REFERENCES sources(id)
                    ON DELETE CASCADE,
                PRIMARY KEY(entity_id, source_id)
            );

            CREATE INDEX IF NOT EXISTS idx_relations_source
            ON relations(source_entity_id);

            CREATE INDEX IF NOT EXISTS idx_relations_target
            ON relations(target_entity_id);

            CREATE INDEX IF NOT EXISTS idx_entity_sources_source
            ON entity_sources(source_id);

            CREATE TABLE IF NOT EXISTS entity_embeddings (
                entity_id INTEGER PRIMARY KEY,
                model TEXT NOT NULL,
                dim INTEGER NOT NULL,
                text_hash TEXT NOT NULL,
                vector BLOB NOT NULL,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(entity_id) REFERENCES entities(id)
                    ON DELETE CASCADE
            );
        """)


# ---- validity (2026-12-14 memory proposal): the learner's model says how long a fact holds; code only stores and ages it.
# `kalici` = still true next month; `simdilik` = true for now (weeks); `o_gun` = true only on `valid_on`. Old rows carry none
# of these fields and read as unknown validity (never aged out, never private).
VALIDITIES = ("kalici", "simdilik", "o_gun")
SIMDILIK_HORIZON_DAYS = 14   # engineering: how long a `simdilik` fact stays in the profile after the day it was true


def _local_date(value):
    """A `YYYY-MM-DD[ ...]` string -> date or None."""
    try:
        return datetime.strptime(str(value)[:10], "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def _updated_local_date(updated_at):
    """The DB's UTC `updated_at` stamp -> the local calendar day, or None."""
    try:
        return (datetime.strptime(str(updated_at)[:19], "%Y-%m-%d %H:%M:%S")
                .replace(tzinfo=timezone.utc).astimezone().date())
    except (TypeError, ValueError):
        return None


def record_validity(meta):
    """`kalici` / `simdilik` / `o_gun`, or "" when the record carries none (an old row)."""
    v = str((meta or {}).get("validity") or "").strip().casefold()
    return v if v in VALIDITIES else ""


def record_private(meta):
    return (meta or {}).get("private") is True


def validity_lapsed(meta, updated_at=None, today=None):
    """True when the record's own validity has run out. A record with `until` (the writer's own horizon, 2026-12-15) lapses
    the day after it; else `o_gun` lapses when it is not that day, `simdilik` past its horizon. The day it was true is
    `valid_on` (else the day it was written). Unknown validity never lapses."""
    today = today or datetime.now().astimezone().date()
    until = _local_date((meta or {}).get("until"))
    if until is not None:
        return today > until
    v = record_validity(meta)
    if v not in ("simdilik", "o_gun"):
        return False
    day = _local_date((meta or {}).get("valid_on")) or _updated_local_date(updated_at)
    if day is None:
        return False
    age = (today - day).days
    return age != 0 if v == "o_gun" else age > SIMDILIK_HORIZON_DAYS


# ---- record kinds (memory writer 2026-12-15): what kind of thing a record is, decided by the writer's model per candidate.
# `kalici` = who he is / his world (people, places, things, goals, habits); `tercih` = a standing preference or a rule for
# how Lucy treats him; `olay` = a dated event worth remembering; `durum` = true for now, ends at `until`. Old rows carry no
# kind and read as before.
RECORD_KINDS = ("kalici", "tercih", "olay", "durum")
EVIDENCE_KEEP = 6   # engineering: his own words kept per record (the newest), so a record shows what it stands on


def record_kind(meta):
    k = str((meta or {}).get("kind") or "").strip().casefold()
    return k if k in RECORD_KINDS else ""


def _merge_meta(meta, extra_meta, evidence):
    """`extra_meta` over the stored meta (a record once private stays private); `evidence` = {"day", "text"} appended."""
    was_private = record_private(meta)
    if extra_meta:
        meta.update(extra_meta)
        if was_private:
            meta["private"] = True
        if "until" not in extra_meta:
            meta.pop("until", None)   # a lasting update clears an old horizon
    if evidence and evidence.get("text"):
        ev = meta.get("evidence")
        ev = ev if isinstance(ev, list) else []
        if not any(isinstance(e, dict) and e.get("text") == evidence["text"] for e in ev):
            ev.append(dict(evidence))
        meta["evidence"] = ev[-EVIDENCE_KEEP:]
    meta["status"] = "active"
    return meta


def _push_history(meta, old_desc, new_desc):
    if new_desc and old_desc and old_desc != new_desc:
        history = meta.get("history")
        history = history if isinstance(history, list) else []
        history.append({"description": old_desc, "archived_at": _utc_now_iso()})
        meta["history"] = history[-10:]


def find_entity_id(name):
    """The id of the record with this name in ANY type (normalized), or None: the writer merges into it instead of
    opening a same-named twin of another type."""
    key = _norm_key(name)
    if not key:
        return None
    with connect() as db:
        for row in db.execute("SELECT id, name FROM entities ORDER BY updated_at DESC, id DESC"):
            if _norm_key(row["name"]) == key:
                return row["id"]
    return None


def update_entity(entity_id, description, extra_meta=None, evidence=None):
    """The writer's merge into one existing record (by id): its name and type stay, the new text replaces the old one
    (which goes to `history`), validity fields are merged, his words are added to `evidence`. Returns the id, or None
    when the record does not exist."""
    clean_desc = " ".join(str(description or "").split())
    with connect() as db:
        row = db.execute("SELECT id, description, metadata_json FROM entities WHERE id = ?", (int(entity_id),)).fetchone()
        if row is None:
            return None
        meta = _parse_metadata(row["metadata_json"])
        old_desc = (row["description"] or "").strip()
        _push_history(meta, old_desc, clean_desc)
        meta = _merge_meta(meta, extra_meta, evidence)
        db.execute("UPDATE entities SET description = ?, metadata_json = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                   (clean_desc or old_desc, json.dumps(meta, ensure_ascii=False), row["id"]))
        if clean_desc and clean_desc != old_desc:
            db.execute("DELETE FROM entity_embeddings WHERE entity_id = ?", (row["id"],))   # re-embedded on next sync
        return row["id"]


def upsert_entity(name, entity_type, description="", extra_meta=None, evidence=None):
    """`extra_meta`: validity / valid_on / until / kind / confidence / private from the learner, merged into
    `metadata_json`. A record once private stays private (privacy is never relaxed by a later update). `evidence`:
    {"day", "text"} — his own words this record stands on (kept newest `EVIDENCE_KEEP`)."""
    clean_name = name.strip()
    clean_type = entity_type.strip()
    clean_desc = description.strip()

    with connect() as db:
        existing = db.execute("""
            SELECT id, description, metadata_json
            FROM entities
            WHERE name = ? COLLATE NOCASE AND entity_type = ?
        """, (clean_name, clean_type)).fetchone()

        if existing:
            meta = _parse_metadata(existing["metadata_json"])
            old_desc = (existing["description"] or "").strip()
            _push_history(meta, old_desc, clean_desc)
            meta = _merge_meta(meta, extra_meta, evidence)
            final_desc = clean_desc if clean_desc else old_desc

            db.execute("""
                UPDATE entities
                SET description = ?,
                    metadata_json = ?,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
            """, (
                final_desc,
                json.dumps(meta, ensure_ascii=False),
                existing["id"],
            ))
            return existing["id"]

        meta_json = json.dumps(_merge_meta({}, extra_meta, evidence), ensure_ascii=False)
        cursor = db.execute("""
            INSERT INTO entities (name, entity_type, description, metadata_json)
            VALUES (?, ?, ?, ?)
        """, (clean_name, clean_type, clean_desc, meta_json))
        return cursor.lastrowid


def archive_entity(name, reason=""):
    target_key = _norm_key(name)
    if not target_key or target_key in PROTECTED_DELETE_KEYS:
        return False

    with connect() as db:
        rows = db.execute(
            "SELECT id, name, description, metadata_json FROM entities"
        ).fetchall()

        matched = [row for row in rows if _norm_key(row["name"]) == target_key]
        if not matched:
            return False

        for row in matched:
            meta = _parse_metadata(row["metadata_json"])
            meta["status"] = "historical"
            meta["archived_at"] = _utc_now_iso()
            if reason:
                meta["archive_reason"] = reason.strip()

            db.execute("""
                UPDATE entities
                SET metadata_json = ?,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
            """, (json.dumps(meta, ensure_ascii=False), row["id"]))

        return True


def delete_entity_by_name(name):
    target_key = _norm_key(name)
    if not target_key or target_key in PROTECTED_DELETE_KEYS:
        return None

    with connect() as db:
        rows = db.execute("SELECT id, name FROM entities").fetchall()
        matched = [row for row in rows if _norm_key(row["name"]) == target_key]
        if not matched:
            return None

        deleted_names = []
        for row in matched:
            db.execute("DELETE FROM entities WHERE id = ?", (row["id"],))
            deleted_names.append(row["name"])

        return deleted_names[0]


def add_relation(source_id, target_id, relation_type, weight=1.0):
    with connect() as db:
        db.execute("""
            INSERT INTO relations (
                source_entity_id,
                target_entity_id,
                relation_type,
                weight
            )
            VALUES (?, ?, ?, ?)
            ON CONFLICT(
                source_entity_id,
                target_entity_id,
                relation_type
            )
            DO UPDATE SET weight = excluded.weight
        """, (source_id, target_id, relation_type, weight))


def add_source(source_type, title, content_hash=None):
    with connect() as db:
        cursor = db.execute("""
            INSERT INTO sources (source_type, title, content_hash)
            VALUES (?, ?, ?)
        """, (source_type, title, content_hash))
        return cursor.lastrowid


def link_entity_source(entity_id, source_id, excerpt=""):
    with connect() as db:
        db.execute("""
            INSERT OR IGNORE INTO entity_sources
            (entity_id, source_id, excerpt)
            VALUES (?, ?, ?)
        """, (entity_id, source_id, excerpt))


def search_entities(query, limit=20):
    with connect() as db:
        rows = db.execute("""
            SELECT id, name, entity_type, description, metadata_json
            FROM entities
            WHERE name LIKE ? OR description LIKE ?
            ORDER BY updated_at DESC
            LIMIT ?
        """, (f"%{query}%", f"%{query}%", limit)).fetchall()

        return [dict(row) for row in rows]


def get_graph(limit=500):
    with connect() as db:
        nodes = db.execute("""
            SELECT id, name, entity_type, description, metadata_json
            FROM entities
            ORDER BY id
            LIMIT ?
        """, (limit,)).fetchall()

        edges = db.execute("""
            SELECT source_entity_id AS source,
                   target_entity_id AS target,
                   relation_type,
                   weight
            FROM relations
            ORDER BY id
        """).fetchall()

        return {
            "nodes": [dict(row) for row in nodes],
            "edges": [dict(row) for row in edges],
        }

# ---------------------------------------------------------------- curation hands (Eray's memory page, `memory/curation.py`)
# Small single-purpose functions so the curation module never writes SQL against this store itself. A removed entity
# is returned as a snapshot (entity row, relations, source links, embedding) that `restore_entity` can put back with
# the same id, so a delete from the page is reversible.
def _b64(blob):
    import base64

    return base64.b64encode(bytes(blob)).decode("ascii") if blob is not None else None


def entity_snapshot(entity_id):
    """Everything stored for one entity (None when it does not exist). JSON-serialisable."""
    with connect() as db:
        row = db.execute("SELECT * FROM entities WHERE id = ?", (int(entity_id),)).fetchone()
        if row is None:
            return None
        rels = db.execute("SELECT * FROM relations WHERE source_entity_id = ? OR target_entity_id = ?",
                          (row["id"], row["id"])).fetchall()
        srcs = db.execute("""
            SELECT es.excerpt AS excerpt, s.id AS source_id, s.source_type, s.title, s.content_hash, s.created_at
            FROM entity_sources es JOIN sources s ON s.id = es.source_id WHERE es.entity_id = ?
        """, (row["id"],)).fetchall()
        emb = db.execute("SELECT * FROM entity_embeddings WHERE entity_id = ?", (row["id"],)).fetchone()
    return {"entity": dict(row), "relations": [dict(r) for r in rels], "sources": [dict(s) for s in srcs],
            "embedding": ({**dict(emb), "vector": _b64(emb["vector"])} if emb is not None else None)}


def remove_entity(entity_id):
    """Take one entity out of the graph (relations, source links and its embedding go with it through the foreign
    keys). Returns its snapshot, or None when it did not exist. Every reader (recall, lookup, the graph view) sees it
    gone at once: there is no second copy to invalidate besides the embedding matrix, whose cache key follows the rows."""
    snap = entity_snapshot(entity_id)
    if snap is None:
        return None
    with connect() as db:
        db.execute("DELETE FROM entities WHERE id = ?", (int(entity_id),))
    return snap


def restore_entity(snap):
    """Put a snapshot from `remove_entity` back with its original id. Returns (ok, reason)."""
    import base64

    ent = (snap or {}).get("entity") or {}
    if not ent.get("id"):
        return False, "kayıt bozuk"
    with connect() as db:
        if db.execute("SELECT 1 FROM entities WHERE id = ?", (ent["id"],)).fetchone():
            return True, "zaten yerinde"
        clash = db.execute("SELECT id FROM entities WHERE name = ? COLLATE NOCASE AND entity_type = ?",
                           (ent["name"], ent["entity_type"])).fetchone()
        if clash:
            return False, "aynı adlı güncel bir kayıt var"
        db.execute("INSERT INTO entities (id, name, entity_type, description, metadata_json, created_at, updated_at) "
                   "VALUES (?, ?, ?, ?, ?, ?, ?)",
                   (ent["id"], ent["name"], ent["entity_type"], ent.get("description") or "",
                    ent.get("metadata_json") or "{}", ent.get("created_at"), ent.get("updated_at")))
        for r in snap.get("relations") or []:
            ends = (r["source_entity_id"], r["target_entity_id"])
            if all(db.execute("SELECT 1 FROM entities WHERE id = ?", (e,)).fetchone() for e in ends):
                db.execute("INSERT OR IGNORE INTO relations (source_entity_id, target_entity_id, relation_type, weight, "
                           "created_at) VALUES (?, ?, ?, ?, ?)",
                           (*ends, r["relation_type"], r.get("weight", 1.0), r.get("created_at")))
        for s in snap.get("sources") or []:
            if db.execute("SELECT 1 FROM sources WHERE id = ?", (s["source_id"],)).fetchone() is None:
                db.execute("INSERT INTO sources (id, source_type, title, content_hash, created_at) VALUES (?, ?, ?, ?, ?)",
                           (s["source_id"], s["source_type"], s["title"], s.get("content_hash"), s.get("created_at")))
            db.execute("INSERT OR IGNORE INTO entity_sources (entity_id, source_id, excerpt) VALUES (?, ?, ?)",
                       (ent["id"], s["source_id"], s.get("excerpt") or ""))
        emb = snap.get("embedding")
        if emb and emb.get("vector"):
            db.execute("INSERT OR REPLACE INTO entity_embeddings (entity_id, model, dim, text_hash, vector, updated_at) "
                       "VALUES (?, ?, ?, ?, ?, ?)",
                       (ent["id"], emb["model"], emb["dim"], emb["text_hash"], base64.b64decode(emb["vector"]),
                        emb.get("updated_at")))
    return True, ""


def set_entity_text(entity_id, text, name=None):
    """Eray's correction of one entity: the description (and optionally the name) is replaced. The old text is not
    pushed into `history` (that is Lucy's own revision trail; the curation log keeps what he changed). The stale
    embedding is dropped so semantic recall never matches the old wording; the next sync re-embeds. Returns the old
    {"name", "description"} or None when the entity does not exist / the name would clash with another entity."""
    clean = " ".join(str(text or "").split())
    with connect() as db:
        row = db.execute("SELECT id, name, entity_type, description FROM entities WHERE id = ?",
                         (int(entity_id),)).fetchone()
        if row is None:
            return None
        new_name = " ".join(str(name).split()) if name else row["name"]
        if new_name != row["name"] and db.execute(
                "SELECT 1 FROM entities WHERE name = ? COLLATE NOCASE AND entity_type = ? AND id != ?",
                (new_name, row["entity_type"], row["id"])).fetchone():
            return None
        db.execute("UPDATE entities SET name = ?, description = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                   (new_name, clean, row["id"]))
        db.execute("DELETE FROM entity_embeddings WHERE entity_id = ?", (row["id"],))
    return {"name": row["name"], "description": row["description"] or ""}


def list_entities(limit=5000):
    """Rows for the memory page: entity + the type of its first source (where it came from). Newest first."""
    with connect() as db:
        rows = db.execute("""
            SELECT e.id, e.name, e.entity_type, e.description, e.metadata_json, e.created_at, e.updated_at,
                   (SELECT s.source_type FROM entity_sources es JOIN sources s ON s.id = es.source_id
                    WHERE es.entity_id = e.id ORDER BY s.id LIMIT 1) AS source_type
            FROM entities e ORDER BY e.updated_at DESC, e.id DESC LIMIT ?
        """, (int(limit),)).fetchall()
    return [dict(r) for r in rows]
