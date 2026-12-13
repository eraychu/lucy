from memory import db as _db

DB_PATH = None   # None -> memory.db path rule; tests/eval set a path here


def connect():
    return _db.connect(DB_PATH)


_TRAILS_DDL = ("CREATE TABLE IF NOT EXISTS message_trails ("
               "message_id INTEGER PRIMARY KEY, trail TEXT NOT NULL)")


def initialize():
    with connect() as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        db.execute(_TRAILS_DDL)


def save_message(role, content):
    """Saves one row; returns its id (None if the driver gives none)."""
    with connect() as db:
        cur = db.execute(
            "INSERT INTO messages (role, content) VALUES (?, ?)",
            (role, content)
        )
        return getattr(cur, "lastrowid", None)


def save_trail(message_id, trail):
    """Her own record of what her hands did in the turn that wrote `message_id` (core/turn/trail.py). A side table, not
    part of the row text: everything that reads what she SAID (repeat, "was it a question", voice, memory) stays pure
    speech; only the model's chat history shows the trail (`get_history` -> `trail` key). Orphans (rows removed by the
    retention / forget jobs) are dropped here."""
    if not message_id or not str(trail or "").strip():
        return
    with connect() as db:
        db.execute(_TRAILS_DDL)
        db.execute("INSERT OR REPLACE INTO message_trails (message_id, trail) VALUES (?, ?)", (int(message_id), str(trail)))
        db.execute("DELETE FROM message_trails WHERE message_id NOT IN (SELECT id FROM messages)")


def get_latest_message_id():
    with connect() as db:
        row = db.execute("SELECT COALESCE(MAX(id), 0) FROM messages").fetchone()
        return int(row[0]) if row else 0


def get_history(limit=20, min_id=0):
    """[{role, content}] oldest first; a row that has a trail also carries `trail` (other keys unchanged)."""
    with connect() as db:
        try:
            rows = db.execute(
                "SELECT m.role, m.content, t.trail FROM messages m LEFT JOIN message_trails t ON t.message_id = m.id "
                "WHERE m.id > ? ORDER BY m.id DESC LIMIT ?",
                (min_id, limit)
            ).fetchall()
        except Exception:   # noqa: BLE001 — no trail table yet (nothing was ever recorded): the plain rows
            rows = [(r, c, None) for r, c in db.execute(
                "SELECT role, content FROM messages WHERE id > ? ORDER BY id DESC LIMIT ?", (min_id, limit)).fetchall()]
    return [{"role": role, "content": content, **({"trail": trail} if trail else {})}
            for role, content, trail in reversed(rows)]


def get_history_rows(limit=20, min_id=0):
    """Like `get_history` but with the row id: [{id, role, content}], oldest first (stepped chat window, brain)."""
    with connect() as db:
        rows = db.execute(
            "SELECT id, role, content FROM messages WHERE id > ? ORDER BY id DESC LIMIT ?",
            (min_id, limit)
        ).fetchall()
    return [{"id": rid, "role": role, "content": content} for rid, role, content in reversed(rows)]


def get_last_message(min_id=0):
    """Son mesaj: {role, content, ts} (ts = UNIX saniye, UTC) veya None."""
    with connect() as db:
        row = db.execute(
            "SELECT role, content, CAST(strftime('%s', created_at) AS REAL) FROM messages "
            "WHERE id > ? ORDER BY id DESC LIMIT 1",
            (min_id,),
        ).fetchone()
    if not row:
        return None
    return {"role": row[0], "content": row[1], "ts": row[2]}


def clear_history():
    with connect() as db:
        db.execute("DELETE FROM messages")
        db.execute(_TRAILS_DDL)   # clearing never fails on a database that never recorded a trail
        db.execute("DELETE FROM message_trails")