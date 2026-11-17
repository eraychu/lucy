import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent / "jarvis.db"


def connect():
    return sqlite3.connect(DB_PATH, timeout=10.0)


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


def save_message(role, content):
    with connect() as db:
        db.execute(
            "INSERT INTO messages (role, content) VALUES (?, ?)",
            (role, content)
        )


def get_latest_message_id():
    with connect() as db:
        row = db.execute("SELECT COALESCE(MAX(id), 0) FROM messages").fetchone()
        return int(row[0]) if row else 0


def get_history(limit=20, min_id=0):
    with connect() as db:
        rows = db.execute(
            "SELECT role, content FROM messages WHERE id > ? ORDER BY id DESC LIMIT ?",
            (min_id, limit)
        ).fetchall()
    return [{"role": role, "content": content} for role, content in reversed(rows)]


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