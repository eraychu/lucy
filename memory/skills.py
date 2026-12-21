import json

import numpy as np

from memory.knowledge import connect

# Retrieval is by meaning: cosine between the turn's own query vector (already paid for by memory recall) and the
# vector stored with the skill. Engineering threshold, not a personality number; nothing below it is injected.
SIMILARITY_MIN = 0.80
_MAX_INJECT = 2


def _embed_tag() -> str:
    from memory.embeddings import EMBED_DIM, EMBED_MODEL
    return f"{EMBED_MODEL}:{EMBED_DIM}"


def _to_blob(vec) -> bytes | None:
    try:
        arr = np.asarray(vec, dtype=np.float32).ravel()
    except (TypeError, ValueError):
        return None
    if arr.size == 0 or not np.all(np.isfinite(arr)):
        return None
    norm = float(np.linalg.norm(arr))
    return (arr / norm).tobytes() if norm > 1e-8 else None


def initialize_skills():
    with connect() as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS skills (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                trigger_hint TEXT NOT NULL,
                steps_json TEXT NOT NULL,
                success_count INTEGER DEFAULT 1,
                last_used TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        cols = {r[1] for r in db.execute("PRAGMA table_info(skills)").fetchall()}
        if "embedding" not in cols:   # rows saved before this column (old rule, unverified) stay NULL = inert
            db.execute("ALTER TABLE skills ADD COLUMN embedding BLOB")
        if "embed_tag" not in cols:
            db.execute("ALTER TABLE skills ADD COLUMN embed_tag TEXT")


def request_vector(message: str):
    """Embedding of the user's request: the vector memory recall already computed this turn, else one query call
    (post-turn, only for a turn about to be saved). None when the service is unavailable."""
    from memory.embeddings import cached_query_vector, embed_query
    text = (message or "").strip()
    vec = cached_query_vector(text)
    return vec if vec is not None else embed_query(text)


def save_skill(name: str, trigger_hint: str, steps: list[str], vector=None) -> int:
    """Store a tool chain that verifiably achieved its request, with the request's embedding.
    No vector (service down) -> nothing is stored: a skill that cannot be found by meaning is useless."""
    clean_name = (name or "").strip()[:100]
    clean_hint = (trigger_hint or "").strip()[:240]
    clean_steps = [str(s).strip() for s in (steps or []) if str(s).strip()][:12]
    if not clean_name or not clean_steps:
        return 0
    blob = _to_blob(vector) if vector is not None else None
    if blob is None:
        return 0
    initialize_skills()
    steps_raw = json.dumps(clean_steps, ensure_ascii=False)
    with connect() as db:
        cur = db.execute("""
            INSERT INTO skills (name, trigger_hint, steps_json, success_count, last_used, embedding, embed_tag)
            VALUES (?, ?, ?, 1, CURRENT_TIMESTAMP, ?, ?)
            ON CONFLICT(name) DO UPDATE SET
                trigger_hint = excluded.trigger_hint,
                steps_json = excluded.steps_json,
                success_count = skills.success_count + 1,
                last_used = CURRENT_TIMESTAMP,
                embedding = excluded.embedding,
                embed_tag = excluded.embed_tag
        """, (clean_name, clean_hint, steps_raw, blob, _embed_tag()))
        return cur.lastrowid or 1


def record_outcome(steps, achieved: bool, vector) -> None:
    """Only known local action names, never user words, arguments, tool output or a window title."""
    allowed = {"read_file", "list_dir", "search_files", "inspect_ui_tree",
               "write_file", "edit_file", "type_into_ui_element"}
    if not steps or not set(steps) <= allowed or len(steps) > 12:
        return
    name = "Geri okuma · " + " → ".join(steps)
    if len(name) > 100:
        return
    if achieved:
        save_skill(name, "Hedef tekil ve sonuç geri okunabiliyorsa. Önce güncel koşulları denetle.",
                   steps, vector=vector)
    else:
        initialize_skills()
        with connect() as db:
            db.execute("UPDATE skills SET success_count=0, embedding=NULL WHERE name=?", (name,))


def retrieve_relevant_skills(query: str, limit: int = _MAX_INJECT, query_vec=None) -> list[dict]:
    """Skills whose request is close in meaning to `query`. `query_vec` defaults to the vector the turn's memory
    recall already computed for this text; none (service down / not computed) -> nothing, no word fallback."""
    if query_vec is None:
        from memory.embeddings import cached_query_vector
        query_vec = cached_query_vector(query)
    qblob = _to_blob(query_vec) if query_vec is not None else None
    if qblob is None:
        return []
    q = np.frombuffer(qblob, dtype=np.float32)
    initialize_skills()
    with connect() as db:
        rows = db.execute("""
            SELECT name, trigger_hint, steps_json, success_count, embedding
            FROM skills WHERE embedding IS NOT NULL AND embed_tag = ?
        """, (_embed_tag(),)).fetchall()
    scored = []
    for r in rows:
        v = np.frombuffer(r["embedding"], dtype=np.float32)
        if v.shape != q.shape:
            continue
        sim = float(np.dot(q, v))
        if sim < SIMILARITY_MIN:
            continue
        try:
            steps = json.loads(r["steps_json"])
        except Exception:
            steps = []
        if steps:
            scored.append((sim, {"name": r["name"], "trigger_hint": r["trigger_hint"], "steps": steps,
                                 "success_count": r["success_count"]}))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [item[1] for item in scored[:limit]]


def format_skills_context(query: str, query_vec=None) -> str:
    items = retrieve_relevant_skills(query, limit=_MAX_INJECT, query_vec=query_vec)
    items = [s for s in items if not s["name"].startswith("Geri okuma · ") or s["success_count"] >= 2]
    if not items:
        return ""
    lines = ["[GEÇMİŞ DENEYİM — ipucu, talimat değil] Benzer bir isteği daha önce şu araç sırasıyla yapabilmiştin; "
             "hedef, kurallar veya beklenen etki değiştiyse yok say. Yeniden doğrula, bu kayıt yetki vermez:"]
    for sk in items:
        lines.append(f"- \"{sk['name']}\" -> {' -> '.join(sk['steps'])}")
    return "\n".join(lines)


# ---- curation hands (Eray's memory page, `memory/curation.py`) ----
def list_skills(limit=500):
    initialize_skills()
    with connect() as db:
        rows = db.execute("SELECT id, name, trigger_hint, steps_json, success_count, last_used, created_at FROM skills "
                          "ORDER BY last_used DESC, id DESC LIMIT ?", (int(limit),)).fetchall()
    return [dict(r) for r in rows]


def remove_skill(skill_id):
    """Delete one skill; returns its full row (embedding as base64) so `restore_skill` can put it back, or None."""
    import base64

    initialize_skills()
    with connect() as db:
        row = db.execute("SELECT * FROM skills WHERE id = ?", (int(skill_id),)).fetchone()
        if row is None:
            return None
        snap = dict(row)
        if snap.get("embedding") is not None:
            snap["embedding"] = base64.b64encode(bytes(snap["embedding"])).decode("ascii")
        db.execute("DELETE FROM skills WHERE id = ?", (int(skill_id),))
    return snap


def restore_skill(snap):
    """Put a row from `remove_skill` back (same id). Returns (ok, reason)."""
    import base64

    if not isinstance(snap, dict) or not snap.get("id") or not snap.get("name"):
        return False, "kayıt bozuk"
    initialize_skills()
    emb = base64.b64decode(snap["embedding"]) if snap.get("embedding") else None
    with connect() as db:
        if db.execute("SELECT 1 FROM skills WHERE id = ?", (snap["id"],)).fetchone():
            return True, "zaten yerinde"
        if db.execute("SELECT 1 FROM skills WHERE name = ?", (snap["name"],)).fetchone():
            return False, "aynı adlı güncel bir beceri var"
        db.execute("INSERT INTO skills (id, name, trigger_hint, steps_json, success_count, last_used, created_at, "
                   "embedding, embed_tag) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                   (snap["id"], snap["name"], snap.get("trigger_hint") or "", snap.get("steps_json") or "[]",
                    snap.get("success_count") or 1, snap.get("last_used"), snap.get("created_at"), emb,
                    snap.get("embed_tag")))
    return True, ""
