"""Replay the memory writer (`memory.learner`) on Eray's real past messages — free, through his Claude subscription.

    python tools/memory_writer_replay.py --out <dir> [--model sonnet] [--jobs 4] [--random 25] [--seed 7]
    python tools/memory_writer_replay.py --out <dir> --report        # rebuild report.md from results.jsonl

Cases come from the 2026-12-15 hand cleanup log (`memory_curation`, ids 213-269) of the source DB:
- `junk`: the messages behind every record that cleanup deleted (trivia, one-off moods/requests stored as preferences,
  one record per pet-name use, misheard names, dev feedback about Lucy, one-off tasks). The writer should keep nothing
  lasting from them (a `durum` with a horizon is fine).
- `rewrite`: the messages behind "right now" records that cleanup rewrote as dated facts. A lasting part may be kept; a
  "right now" state may only come back as a `durum` with a horizon.
- `kept`: the messages behind the records cleanup kept. The writer should still produce a record about the same thing.
- `random`: other real messages of his (seeded sample), to read what the writer keeps from ordinary talk.
- `seq-pet`: the pet-name messages in order on ONE store: at most one pet-name record may come out.

Every case runs on its own throw-away copy of today's (cleaned) knowledge records, minus the records that case's message
produced, so the writer must decide from scratch; the curation log is NOT copied (its "withdrawn" list would make the
junk cases trivial — this measures the writer's own judgement). The source DB is opened read-only. No embeddings
(lexical recall only), no paid model: `claude -p` only (it uses the Max plan).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import sqlite3
import subprocess
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

CLEANUP_IDS = (213, 269)
REWRITE_IDS = {254, 259, 260, 262, 263, 264, 266, 267, 268}   # "right now" / one-off records rewritten as dated facts
PET_IDS = {233, 234, 235, 236, 237, 238}                        # one record per pet-name use
KNOWLEDGE_TABLES = ("entities", "relations", "sources", "entity_sources")


# ------------------------------------------------------------------ the model, through the subscription
class SubscriptionClient:
    """The OpenAI-like surface `learn_from_message` calls, answered by `claude -p` (no tools, hooks, memory or MCP)."""

    def __init__(self, model: str, work: Path):
        self.model, self.work = model, work
        outer = self

        class _Comp:
            @staticmethod
            def create(messages, **_kw):
                system = next(m["content"] for m in messages if m["role"] == "system")
                user = next(m["content"] for m in messages if m["role"] == "user")
                return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=outer.ask(system, user)))])

        self.chat = SimpleNamespace(completions=_Comp)

    def ask(self, system: str, user: str) -> str:
        sp = self.work / f"system_{os.getpid()}.txt"
        sp.write_text(system, encoding="utf-8")
        empty = self.work / "empty_cwd"
        empty.mkdir(exist_ok=True)
        cmd = ["claude", "-p", "--model", self.model, "--system-prompt-file", str(sp), "--tools", "",
               "--no-session-persistence", "--disable-slash-commands", "--strict-mcp-config",
               "--settings", '{"disableAllHooks": true, "autoMemoryEnabled": false}']
        env = {k: v for k, v in os.environ.items() if k not in ("ANTHROPIC_API_KEY", "LUCY_DEV_PAID")}
        env["CLAUDE_CODE_DISABLE_AUTO_MEMORY"] = "1"
        last = ""
        for _ in range(2):
            p = subprocess.run(cmd, input=user, capture_output=True, text=True, encoding="utf-8", errors="replace",
                               timeout=300, cwd=str(empty), env=env)
            if p.returncode == 0 and "{" in (p.stdout or ""):
                return p.stdout.strip()
            last = (p.stderr or p.stdout or "")[-300:]
        raise RuntimeError(f"claude -p failed: {last}")


# ------------------------------------------------------------------ cases from the source DB (read-only)
def _ro(path: Path) -> sqlite3.Connection:
    db = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    return db


def _local_day(stamp: str) -> str:
    try:
        return (datetime.strptime(str(stamp)[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
                .astimezone().date().isoformat())
    except ValueError:
        return datetime.now().date().isoformat()


def build_cases(src: Path, n_random: int, seed: int) -> list[dict]:
    db = _ro(src)
    msgs = {}
    for r in db.execute("SELECT id, content, created_at FROM messages WHERE role='user'"):
        h = hashlib.sha256((r["content"] or "").strip().encode("utf-8")).hexdigest()
        msgs.setdefault(h, dict(r))

    def context(mid: int) -> list[dict]:
        rows = db.execute("SELECT role, content FROM messages WHERE id < ? ORDER BY id DESC LIMIT 2", (mid,)).fetchall()
        return [{"role": r["role"], "content": r["content"]} for r in reversed(rows)]

    def source_msgs(entity_id: int) -> list[dict]:
        out = []
        for r in db.execute("SELECT s.content_hash FROM entity_sources es JOIN sources s ON s.id = es.source_id "
                            "WHERE es.entity_id = ?", (entity_id,)):
            if r["content_hash"] in msgs:
                out.append(msgs[r["content_hash"]])
        return out

    cases: dict[int, dict] = {}

    def add(cls: str, m: dict, record: str, cid: int | None = None) -> None:
        c = cases.setdefault(m["id"], {"msg_id": m["id"], "message": m["content"], "day": _local_day(m["created_at"]),
                                       "context": context(m["id"]), "classes": [], "records": [], "log_ids": []})
        if cls not in c["classes"]:
            c["classes"].append(cls)
        c["records"].append(record)
        if cid:
            c["log_ids"].append(cid)

    touched = set()
    for row in db.execute("SELECT * FROM memory_curation WHERE id BETWEEN ? AND ? ORDER BY id", CLEANUP_IDS):
        before = json.loads(row["before_json"] or "{}")
        if row["action"] == "delete":
            ent = before.get("entity") or {}
            touched.add(ent.get("id"))
            label = f"{ent.get('name')}: {ent.get('description')}"
            for s in before.get("sources") or []:
                if s.get("content_hash") in msgs:
                    add("junk", msgs[s["content_hash"]], label, row["id"])
        elif row["id"] in REWRITE_IDS:
            eid = int(row["ref"])
            touched.add(eid)
            for m in source_msgs(eid):
                add("rewrite", m, f"{before.get('name')}: {before.get('description')} -> {row['after_text']}", row["id"])
    for ent in db.execute("SELECT id, name, description FROM entities"):
        if ent["id"] in touched:
            continue
        for m in source_msgs(ent["id"]):
            add("kept", m, f"#{ent['id']} {ent['name']}: {ent['description']}")
    chosen = set(cases)
    pool = [m for m in msgs.values() if m["id"] not in chosen and len((m["content"] or "").strip()) >= 15]
    random.Random(seed).shuffle(pool)
    for m in pool[:n_random]:
        add("random", m, "")
    return sorted(cases.values(), key=lambda c: c["msg_id"])


# ------------------------------------------------------------------ one case on its own store
def _seed_store(src: Path, dest: Path, drop_hashes: list[str]) -> None:
    """Today's knowledge tables into a throw-away DB, minus the records the case's message produced."""
    s = _ro(src)
    d = sqlite3.connect(dest)
    for t in KNOWLEDGE_TABLES:
        ddl = s.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (t,)).fetchone()[0]
        d.execute(ddl)
        rows = s.execute(f"SELECT * FROM {t}").fetchall()
        if rows:
            d.executemany(f"INSERT INTO {t} VALUES ({','.join('?' * len(rows[0].keys()))})", [tuple(r) for r in rows])
    if drop_hashes:
        q = ",".join("?" * len(drop_hashes))
        ids = [r[0] for r in d.execute(f"SELECT es.entity_id FROM entity_sources es JOIN sources s ON s.id = es.source_id "
                                       f"WHERE s.content_hash IN ({q})", drop_hashes)]
        for eid in ids:
            d.execute("DELETE FROM relations WHERE source_entity_id = ? OR target_entity_id = ?", (eid, eid))
            d.execute("DELETE FROM entity_sources WHERE entity_id = ?", (eid,))
            d.execute("DELETE FROM entities WHERE id = ?", (eid,))
        d.execute(f"DELETE FROM sources WHERE content_hash IN ({q})", drop_hashes)
    d.commit()
    d.close()
    s.close()


def _isolate(work: Path, db_path: Path):
    os.environ["JARVIS_DB_PATH"] = str(db_path)
    os.environ.setdefault("JARVIS_DATA_ROOT", str(work / "data_root"))
    os.environ.pop("JARVIS_REAL_DATA", None)
    from memory import knowledge, learner, retrieval

    knowledge.DB_PATH = db_path
    retrieval.embed_query = lambda q: None                       # lexical recall only: no message leaves for embeddings
    retrieval.schedule_embedding_sync = lambda *a, **k: False
    learner.sync_missing_embeddings = lambda *a, **k: 0
    return learner


def _hash(text: str) -> str:
    return hashlib.sha256((text or "").strip().encode("utf-8")).hexdigest()


def run_case(case: dict, src: str, work: str, model: str) -> dict:
    work_p = Path(work)
    tmp = Path(tempfile.mkdtemp(dir=work_p / "stores")) / "k.db"
    _seed_store(Path(src), tmp, [_hash(case["message"])])
    learner = _isolate(work_p, tmp)
    client = SubscriptionClient(model, work_p)
    try:
        r = learner.learn_from_message(case["message"], recent_history=case["context"], client=client,
                                       today=datetime.strptime(case["day"], "%Y-%m-%d").date())
        return {**case, "result": {k: r.get(k) for k in ("status", "records", "dropped", "archived", "deleted")}}
    except Exception as exc:  # noqa: BLE001 - one failed case is reported, the run goes on
        return {**case, "error": f"{type(exc).__name__}: {exc}"}


def run_sequence(cases: list[dict], src: str, work: str, model: str) -> dict:
    """The pet-name messages in order on ONE store (seeded without today's merged pet-name record)."""
    work_p = Path(work)
    tmp = Path(tempfile.mkdtemp(dir=work_p / "stores")) / "seq.db"
    _seed_store(Path(src), tmp, [_hash(c["message"]) for c in cases])
    d = sqlite3.connect(tmp)
    d.execute("DELETE FROM entities WHERE name LIKE '%hitap%'")
    d.commit()
    d.close()
    learner = _isolate(work_p, tmp)
    client = SubscriptionClient(model, work_p)
    steps = []
    for c in cases:
        try:
            r = learner.learn_from_message(c["message"], recent_history=c["context"], client=client,
                                           today=datetime.strptime(c["day"], "%Y-%m-%d").date())
            steps.append({"message": c["message"], "records": r.get("records"), "dropped": r.get("dropped")})
        except Exception as exc:  # noqa: BLE001
            steps.append({"message": c["message"], "error": f"{type(exc).__name__}: {exc}"})
    d = sqlite3.connect(tmp)
    rows = d.execute("SELECT id, name, description FROM entities WHERE name LIKE '%hitap%' OR description LIKE '%hitap%' "
                     "OR description LIKE '%diye seslen%' OR description LIKE '%der.%'").fetchall()
    d.close()
    return {"classes": ["seq-pet"], "steps": steps, "pet_records": [list(r) for r in rows]}


# ------------------------------------------------------------------ report
def _rec_line(r: dict) -> str:
    until = f", {r['until']}'e kadar" if r.get("until") else ""
    merged = " (birleşti)" if r.get("merged") else ""
    return f"  - WRITE [{r['kind']}{until}]{merged} {r['name']}: {r['text']}"


def report(out: Path) -> str:
    res = [json.loads(line) for line in (out / "results.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    lines = ["# Memory writer replay", ""]
    tally = {}
    for cls in ("junk", "rewrite", "kept", "random"):
        rows = [r for r in res if cls in r.get("classes", []) and "steps" not in r]
        wrote = [r for r in rows if (r.get("result") or {}).get("records")]
        lasting = [r for r in rows if any(x["kind"] != "durum" for x in (r.get("result") or {}).get("records") or [])]
        errors = [r for r in rows if r.get("error")]
        tally[cls] = {"cases": len(rows), "wrote_any": len(wrote), "wrote_lasting": len(lasting), "errors": len(errors)}
        lines += [f"## {cls}: {len(rows)} messages, wrote something on {len(wrote)}, a lasting record on {len(lasting)}, "
                  f"errors {len(errors)}", ""]
        for r in rows:
            msg = " ".join((r["message"] or "").split())[:220]
            lines.append(f"- msg {r['msg_id']} ({r['day']}): \"{msg}\"")
            for rec in r.get("records") or []:
                if rec:
                    lines.append(f"  - was: {' '.join(rec.split())[:200]}")
            if r.get("error"):
                lines.append(f"  - ERROR {r['error'][:200]}")
            for x in (r.get("result") or {}).get("records") or []:
                lines.append(_rec_line(x))
            drops = (r.get("result") or {}).get("dropped") or []
            if drops:
                lines.append("  - dropped: " + "; ".join(f"{d['kind']}:{d['name']}" for d in drops))
        lines.append("")
    for r in res:
        if "steps" in r:
            lines += ["## seq-pet: pet-name messages in order on one store", ""]
            for s in r["steps"]:
                lines.append(f"- \"{' '.join(s['message'].split())[:160]}\"")
                for x in s.get("records") or []:
                    lines.append(_rec_line(x))
                if s.get("error"):
                    lines.append(f"  - ERROR {s['error'][:200]}")
            lines.append(f"- records about how he addresses Lucy at the end: {len(r['pet_records'])}")
            for pr in r["pet_records"]:
                lines.append(f"  - #{pr[0]} {pr[1]}: {pr[2]}")
            tally["seq-pet"] = {"pet_records": len(r["pet_records"])}
    lines[1:1] = ["", "```", json.dumps(tally, ensure_ascii=False, indent=1), "```"]
    text = "\n".join(lines)
    (out / "report.md").write_text(text, encoding="utf-8")
    return json.dumps(tally, ensure_ascii=False)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(ROOT / "memory" / "jarvis.db"), help="source DB (opened read-only)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--model", default="sonnet")
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--random", type=int, default=25)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--only", default="", help="comma list of classes to run (junk,rewrite,kept,random,seq-pet)")
    ap.add_argument("--limit", type=int, default=0, help="run only the first N cases (a smoke run)")
    ap.add_argument("--report", action="store_true", help="only rebuild report.md")
    a = ap.parse_args()
    if os.environ.get("LUCY_DEV_PAID"):
        print("LUCY_DEV_PAID is set: this tool runs on the subscription only; unset it.")
        return 2
    out = Path(a.out).resolve()
    if a.report:
        print(report(out))
        return 0
    (out / "stores").mkdir(parents=True, exist_ok=True)
    cases = build_cases(Path(a.db), a.random, a.seed)
    only = {x for x in a.only.split(",") if x}
    pet = [c for c in cases if set(c["log_ids"]) & PET_IDS]
    run = [c for c in cases if not only or set(c["classes"]) & only]
    if a.limit:
        run = run[:a.limit]
    (out / "cases.json").write_text(json.dumps(run, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(run)} cases (+ {len(pet)} pet-name messages in sequence); model {a.model} via claude -p", flush=True)
    results = out / "results.jsonl"
    done = 0
    with results.open("w", encoding="utf-8") as fh, ProcessPoolExecutor(max_workers=a.jobs) as pool:
        futs = [pool.submit(run_case, c, a.db, str(out), a.model) for c in run]
        if not only or "seq-pet" in only:
            futs.append(pool.submit(run_sequence, sorted(pet, key=lambda c: c["msg_id"]), a.db, str(out), a.model))
        for f in as_completed(futs):
            fh.write(json.dumps(f.result(), ensure_ascii=False) + "\n")
            fh.flush()
            done += 1
            if done % 10 == 0:
                print(f"  {done}/{len(futs)}", flush=True)
    print(report(out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
