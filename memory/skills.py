import json
import re
from memory.knowledge import connect


def _norm(text: str) -> str:
    return (text or "").replace("İ", "i").replace("I", "ı").casefold().translate(str.maketrans("çğıöşü", "cgiosu"))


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


def save_skill(name: str, trigger_hint: str, steps: list[str]) -> int:
    initialize_skills()
    clean_name = (name or "").strip()[:100]
    clean_hint = (trigger_hint or "").strip()[:240]
    clean_steps = [str(s).strip() for s in (steps or []) if str(s).strip()][:12]
    if not clean_name or not clean_steps:
        return 0
    steps_raw = json.dumps(clean_steps, ensure_ascii=False)
    with connect() as db:
        cur = db.execute("""
            INSERT INTO skills (name, trigger_hint, steps_json, success_count, last_used)
            VALUES (?, ?, ?, 1, CURRENT_TIMESTAMP)
            ON CONFLICT(name) DO UPDATE SET
                trigger_hint = excluded.trigger_hint,
                steps_json = excluded.steps_json,
                success_count = skills.success_count + 1,
                last_used = CURRENT_TIMESTAMP
        """, (clean_name, clean_hint, steps_raw))
        return cur.lastrowid or 1


def retrieve_relevant_skills(query: str, limit: int = 3) -> list[dict]:
    initialize_skills()
    tokens = [t for t in re.findall(r"[0-9a-z]+", _norm(query)) if len(t) >= 3]
    if not tokens:
        return []
    with connect() as db:
        rows = db.execute("""
            SELECT id, name, trigger_hint, steps_json, success_count
            FROM skills
            ORDER BY success_count DESC, last_used DESC
            LIMIT 40
        """).fetchall()
    scored = []
    for r in rows:
        blob = _norm(f"{r['name']} {r['trigger_hint']}")
        hits = sum(1 for t in tokens if t in blob)
        if hits > 0:
            try:
                steps = json.loads(r["steps_json"])
            except Exception:
                steps = []
            scored.append((hits, r["success_count"], {
                "name": r["name"],
                "trigger_hint": r["trigger_hint"],
                "steps": steps,
                "success_count": r["success_count"],
            }))
    scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
    return [item[2] for item in scored[:limit]]


def format_skills_context(query: str) -> str:
    items = retrieve_relevant_skills(query, limit=2)
    if not items:
        return ""
    lines = ["[KAZANILMIŞ BECERİLER / PLAYBOOK]"]
    for sk in items:
        lines.append(f"- {sk['name']} (başarı: {sk['success_count']}): {' -> '.join(sk['steps'])}")
    return "\n".join(lines)
