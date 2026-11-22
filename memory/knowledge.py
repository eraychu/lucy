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


def upsert_entity(name, entity_type, description=""):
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

            if clean_desc and old_desc and old_desc != clean_desc:
                history = meta.get("history")
                if not isinstance(history, list):
                    history = []
                history.append({
                    "description": old_desc,
                    "archived_at": _utc_now_iso(),
                })
                meta["history"] = history[-10:]

            meta["status"] = "active"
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

        meta_json = json.dumps({"status": "active"}, ensure_ascii=False)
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