"""Memory clean-up (2026-12-14 proposal): apply Eray's per-group yes to `memory/jarvis.db`, safely and reversibly.

    python tools/memory_cleanup.py show                         # the groups in plain Turkish
    python tools/memory_cleanup.py dry-run --groups D1,M1 [--db PATH]   # exactly what would change; writes nothing
    python tools/memory_cleanup.py apply --groups D1,M1         # backup (verified) -> one transaction
    python tools/memory_cleanup.py restore --backup backups/memory_cleanup_<stamp>

Plan: `tools/memory_cleanup_plan.json` (groups: id, Turkish title, action, entity ids). `--groups all` means every group that
is not sensitive and not a question; those are named one by one. Actions:
  drop        entity (+ its relations, source links, embedding) moves to the `*_archive` tables: invisible to every reader
              of `entities` (retrieval, profile, learner), fully reversible (rows kept with the group that archived them).
  merge       relations and source links move to the survivor, the twins are archived; the survivor may be renamed.
  time_bound  `metadata_json.validity` = o_gun, `valid_on` = the day it was true (what memory/learner.py writes for new
              records); `validity_lapsed()` then keeps it out of the profile after that day.
  private     `metadata_json.private` = true (never in the profile unless a turn asks).
  rewrite     new description (the old one goes to `metadata_json.history`, as `upsert_entity` does).
  keep        no change (listed so Eray sees what stays).

`apply` refuses while Lucy runs (her named mutex `Local\\LucyJarvisDesktop`, run_jarvis3d.py `_single_instance`) or any
VALORANT process runs, and takes a verified backup first (file copy incl. -wal/-shm, PRAGMA integrity_check, row counts of
every table, sha256). Nothing here deletes a row for good; `restore` puts the whole DB back.
"""
from __future__ import annotations

import argparse
import contextlib
from contextlib import closing
import hashlib
import json
import os
import shutil
import sqlite3
import sys
import tempfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLAN_PATH = ROOT / "tools" / "memory_cleanup_plan.json"
LIVE_DB = ROOT / "memory" / "jarvis.db"
BACKUP_ROOT = ROOT / "backups"
MUTEX_NAME = r"Local\LucyJarvisDesktop"   # run_jarvis3d._single_instance: the one lock the app holds while it runs
ACTIONS = ("drop", "merge", "time_bound", "private", "rewrite", "keep")
NAME_W = 44   # a name in a listing is cut to this many characters

ARCHIVE_DDL = """
CREATE TABLE IF NOT EXISTS entities_archive (
    id INTEGER PRIMARY KEY, name TEXT NOT NULL, entity_type TEXT NOT NULL, description TEXT, metadata_json TEXT,
    created_at TIMESTAMP, updated_at TIMESTAMP,
    archived_at TEXT, archive_group TEXT, archive_reason TEXT, merged_into INTEGER
);
CREATE TABLE IF NOT EXISTS relations_archive (
    id INTEGER PRIMARY KEY, source_entity_id INTEGER NOT NULL, target_entity_id INTEGER NOT NULL,
    relation_type TEXT NOT NULL, weight REAL, created_at TIMESTAMP, archived_at TEXT, archive_group TEXT
);
CREATE TABLE IF NOT EXISTS entity_sources_archive (
    entity_id INTEGER NOT NULL, source_id INTEGER NOT NULL, excerpt TEXT, archived_at TEXT, archive_group TEXT,
    PRIMARY KEY(entity_id, source_id)
);
CREATE TABLE IF NOT EXISTS entity_embeddings_archive (
    entity_id INTEGER PRIMARY KEY, model TEXT, dim INTEGER, text_hash TEXT, vector BLOB, updated_at TIMESTAMP,
    archived_at TEXT, archive_group TEXT
);
"""


class Refused(Exception):
    """A safety refusal (Lucy runs, a game runs, bad backup, bad plan): nothing was changed."""


# ------------------------------------------------------------------ plan

def load_plan(path: Path | str | None = None) -> dict:
    with open(path or PLAN_PATH, encoding="utf-8") as fh:
        return json.load(fh)


def validate_plan(plan: dict) -> list[str]:
    """Problems that make the plan unsafe to run: unknown action, repeated group id, an entity listed in two groups that are not
    alternatives, a merge without survivor."""
    problems: list[str] = []
    seen_ids: set[str] = set()
    owner: dict[int, str] = {}
    groups = plan.get("groups", [])
    by_id = {g.get("id"): g for g in groups}
    for g in groups:
        gid = g.get("id")
        if not gid or gid in seen_ids:
            problems.append(f"group id missing or repeated: {gid!r}")
        seen_ids.add(gid)
        if g.get("action") not in ACTIONS:
            problems.append(f"{gid}: unknown action {g.get('action')!r}")
        if not g.get("title") or not isinstance(g.get("ids"), list) or not g["ids"]:
            problems.append(f"{gid}: needs a title and ids")
        if g.get("action") == "merge" and not isinstance(g.get("survivor"), int):
            problems.append(f"{gid}: merge needs a survivor id")
        if g.get("action") == "time_bound" and not (g.get("valid_on") or g.get("valid_on_by_id")):
            problems.append(f"{gid}: time_bound needs valid_on")
        if g.get("action") == "rewrite" and not all(str(i) in (g.get("rewrite") or {}) for i in g.get("ids", [])):
            problems.append(f"{gid}: rewrite needs a new description per id")
        if g.get("action") == "keep":
            continue
        # a merge survivor may also be marked/rewritten by another group (private, ...); only removed ids must be unique
        for i in g.get("ids", []):
            prev = owner.get(i)
            if prev and prev != gid and prev not in (g.get("exclusive_with") or []) \
                    and gid not in (by_id.get(prev, {}).get("exclusive_with") or []):
                problems.append(f"entity {i} is in both {prev} and {gid}")
            owner.setdefault(i, gid)
    for g in groups:
        for other in g.get("exclusive_with") or []:
            if other not in by_id:
                problems.append(f"{g.get('id')}: exclusive_with unknown group {other}")
    return problems


def select_groups(plan: dict, spec: str) -> list[dict]:
    """`all` = every group that is neither sensitive nor a question (and not the no-op keep list); otherwise the named
    groups. Returned in plan order. Raises Refused on an unknown id or two alternatives together."""
    groups = plan["groups"]
    by_id = {g["id"].casefold(): g for g in groups}
    if spec.strip().casefold() == "all":
        picked = [g for g in groups if not g.get("sensitive") and not g.get("needs_answer") and g["action"] != "keep"]
    else:
        names = [s.strip().casefold() for s in spec.split(",") if s.strip()]
        if not names:
            raise Refused("no groups named")
        unknown = [n for n in names if n not in by_id]
        if unknown:
            raise Refused(f"unknown group(s): {', '.join(unknown)}")
        wanted = {by_id[n]["id"] for n in names}
        picked = [g for g in groups if g["id"] in wanted]
    ids = {g["id"] for g in picked}
    for g in picked:
        clash = ids & set(g.get("exclusive_with") or [])
        if clash:
            raise Refused(f"{g['id']} and {', '.join(sorted(clash))} are alternatives; choose one")
    return picked


# ------------------------------------------------------------------ safety checks

def lucy_running() -> bool:
    """True while the app holds its single-instance mutex (it creates it at start and keeps it for the whole run)."""
    if os.name != "nt":
        return False
    try:
        import ctypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.OpenMutexW.restype = ctypes.c_void_p
        handle = k32.OpenMutexW(0x00100000, False, MUTEX_NAME)   # SYNCHRONIZE
        if handle:
            k32.CloseHandle(ctypes.c_void_p(handle))
            return True
        return False
    except (OSError, AttributeError, ValueError):
        return False


def valorant_running() -> bool:
    """Any process whose name starts with VALORANT (the game itself; Vanguard's service always runs and does not count)."""
    try:
        import psutil
    except ImportError:
        psutil = None
    if psutil is not None:
        try:
            return any(str(p.info.get("name") or "").casefold().startswith("valorant")
                       for p in psutil.process_iter(["name"]))
        except (OSError, psutil.Error):
            return False
    import subprocess
    try:
        out = subprocess.run(["tasklist"], capture_output=True, text=True, timeout=20).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    return any(line.casefold().startswith("valorant") for line in out.splitlines())


def require_idle() -> None:
    if lucy_running():
        raise Refused("Lucy is running (her instance mutex exists): close her first")
    if valorant_running():
        raise Refused("VALORANT is running: no heavy work while a game runs")


# ------------------------------------------------------------------ db helpers

def _ro_uri(path: Path | str) -> str:
    return Path(path).resolve().as_uri() + "?mode=ro"


def open_ro(path: Path | str) -> sqlite3.Connection:
    return sqlite3.connect(_ro_uri(path), uri=True)


def open_rw(path: Path | str) -> sqlite3.Connection:
    db = sqlite3.connect(str(path), timeout=30)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


def table_counts(db: sqlite3.Connection) -> dict[str, int]:
    names = [r[0] for r in db.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
    return {n: db.execute(f'SELECT COUNT(*) FROM "{n}"').fetchone()[0] for n in names}


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _meta(raw) -> dict:
    try:
        data = json.loads(raw) if raw else {}
        return data if isinstance(data, dict) else {}
    except (ValueError, TypeError):
        return {}


def _dump(meta: dict) -> str:
    return json.dumps(meta, ensure_ascii=False)


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _cut(text, n=NAME_W) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= n else text[:n - 1] + "…"


# ------------------------------------------------------------------ the actions (all inside the caller's transaction)

def _archive_entity(db, eid: int, group: str, reason: str, merged_into: int | None = None) -> dict | None:
    row = db.execute("SELECT * FROM entities WHERE id = ?", (eid,)).fetchone()
    if row is None:
        return None
    at = _now()
    db.execute(
        "INSERT OR REPLACE INTO entities_archive (id, name, entity_type, description, metadata_json, created_at, "
        "updated_at, archived_at, archive_group, archive_reason, merged_into) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (row["id"], row["name"], row["entity_type"], row["description"], row["metadata_json"], row["created_at"],
         row["updated_at"], at, group, reason, merged_into))
    rels = db.execute("SELECT * FROM relations WHERE source_entity_id = ? OR target_entity_id = ?", (eid, eid)).fetchall()
    for r in rels:
        db.execute(
            "INSERT OR REPLACE INTO relations_archive (id, source_entity_id, target_entity_id, relation_type, weight, "
            "created_at, archived_at, archive_group) VALUES (?,?,?,?,?,?,?,?)",
            (r["id"], r["source_entity_id"], r["target_entity_id"], r["relation_type"], r["weight"], r["created_at"], at, group))
    db.execute("DELETE FROM relations WHERE source_entity_id = ? OR target_entity_id = ?", (eid, eid))
    links = db.execute("SELECT * FROM entity_sources WHERE entity_id = ?", (eid,)).fetchall()
    for s in links:
        db.execute("INSERT OR REPLACE INTO entity_sources_archive (entity_id, source_id, excerpt, archived_at, archive_group) "
                   "VALUES (?,?,?,?,?)", (s["entity_id"], s["source_id"], s["excerpt"], at, group))
    db.execute("DELETE FROM entity_sources WHERE entity_id = ?", (eid,))
    emb = db.execute("SELECT * FROM entity_embeddings WHERE entity_id = ?", (eid,)).fetchone()
    if emb is not None:
        db.execute("INSERT OR REPLACE INTO entity_embeddings_archive (entity_id, model, dim, text_hash, vector, updated_at, "
                   "archived_at, archive_group) VALUES (?,?,?,?,?,?,?,?)",
                   (emb["entity_id"], emb["model"], emb["dim"], emb["text_hash"], emb["vector"], emb["updated_at"], at, group))
        db.execute("DELETE FROM entity_embeddings WHERE entity_id = ?", (eid,))
    db.execute("DELETE FROM entities WHERE id = ?", (eid,))
    return {"id": eid, "name": row["name"], "type": row["entity_type"], "relations": len(rels), "sources": len(links)}


def _stamp_meta(meta: dict, group: str) -> dict:
    meta["cleanup"] = {"group": group, "at": _now()}
    return meta


def _do_drop(db, g: dict) -> dict:
    out = {"changed": [], "missing": []}
    for eid in g["ids"]:
        res = _archive_entity(db, eid, g["id"], f"cleanup 2026-12-14 {g['id']}")
        (out["changed"].append(res) if res else out["missing"].append(eid))
    return out


def _do_merge(db, g: dict) -> dict:
    sid = g["survivor"]
    surv = db.execute("SELECT * FROM entities WHERE id = ?", (sid,)).fetchone()
    out = {"changed": [], "missing": [], "survivor": None, "warnings": []}
    if surv is None:
        out["missing"] = [sid] + list(g["ids"])
        out["warnings"].append(f"survivor {sid} not found: group skipped")
        return out
    twins = [i for i in g["ids"] if i != sid]
    twin_set = set(twins)
    moved = dup = 0
    src_moved = 0
    for tid in twins:
        trow = db.execute("SELECT id FROM entities WHERE id = ?", (tid,)).fetchone()
        if trow is None:
            out["missing"].append(tid)
            continue
        for r in db.execute("SELECT * FROM relations WHERE source_entity_id = ? OR target_entity_id = ?", (tid, tid)).fetchall():
            a = sid if r["source_entity_id"] in twin_set or r["source_entity_id"] == sid else r["source_entity_id"]
            b = sid if r["target_entity_id"] in twin_set or r["target_entity_id"] == sid else r["target_entity_id"]
            if a == b:
                continue   # a relation between the twins (or twin <-> survivor) folds away
            cur = db.execute("INSERT OR IGNORE INTO relations (source_entity_id, target_entity_id, relation_type, weight, "
                             "created_at) VALUES (?,?,?,?,?)", (a, b, r["relation_type"], r["weight"], r["created_at"]))
            moved += cur.rowcount
            dup += 1 - cur.rowcount
        for s in db.execute("SELECT * FROM entity_sources WHERE entity_id = ?", (tid,)).fetchall():
            cur = db.execute("INSERT OR IGNORE INTO entity_sources (entity_id, source_id, excerpt) VALUES (?,?,?)",
                             (sid, s["source_id"], s["excerpt"]))
            src_moved += cur.rowcount
        res = _archive_entity(db, tid, g["id"], f"cleanup 2026-12-14 {g['id']}: merged into {sid}", merged_into=sid)
        out["changed"].append(res)
    meta = _meta(surv["metadata_json"])
    sets, args = [], []
    new_name = g.get("new_name")
    if new_name and new_name != surv["name"]:
        clash = db.execute("SELECT id FROM entities WHERE name = ? COLLATE NOCASE AND entity_type = ? AND id != ?",
                           (new_name, surv["entity_type"], sid)).fetchone()
        if clash:
            out["warnings"].append(f"name {new_name!r} already used by entity {clash['id']}: survivor not renamed")
        else:
            sets.append("name = ?")
            args.append(new_name)
    new_desc = (g.get("new_description") or "").strip()
    if new_desc and new_desc != (surv["description"] or "").strip():
        history = meta.get("history") if isinstance(meta.get("history"), list) else []
        history.append({"description": (surv["description"] or "").strip(), "archived_at": _now()})
        meta["history"] = history[-10:]
        sets.append("description = ?")
        args.append(new_desc)
    if g.get("activate"):
        meta["status"] = "active"
        meta.pop("archived_at", None)
        meta.pop("archive_reason", None)
    sets.append("metadata_json = ?")
    args.append(_dump(_stamp_meta(meta, g["id"])))
    db.execute(f"UPDATE entities SET {', '.join(sets)} WHERE id = ?", (*args, sid))
    out["survivor"] = {"id": sid, "name": new_name if "name = ?" in sets else surv["name"]}
    out["relations_moved"], out["relations_duplicate"], out["sources_moved"] = moved, dup, src_moved
    return out


def _mark(db, g: dict, fn) -> dict:
    out = {"changed": [], "missing": []}
    for eid in g["ids"]:
        row = db.execute("SELECT id, name, entity_type, description, metadata_json FROM entities WHERE id = ?", (eid,)).fetchone()
        if row is None:
            out["missing"].append(eid)
            continue
        meta = _meta(row["metadata_json"])
        extra = fn(meta, row)
        db.execute("UPDATE entities SET metadata_json = ?{} WHERE id = ?".format(
            ", description = ?" if extra and "description" in extra else ""),
            (_dump(_stamp_meta(meta, g["id"])), *([extra["description"]] if extra and "description" in extra else []), eid))
        out["changed"].append({"id": eid, "name": row["name"], "type": row["entity_type"], **(extra or {})})
    return out


def _do_time_bound(db, g: dict) -> dict:
    by_id = g.get("valid_on_by_id") or {}

    def fn(meta, row):
        day = by_id.get(str(row["id"])) or g["valid_on"]
        meta["validity"] = g.get("validity", "o_gun")
        meta["valid_on"] = day
        return {"valid_on": day}
    return _mark(db, g, fn)


def _do_private(db, g: dict) -> dict:
    def fn(meta, row):
        meta["private"] = True
        return {}
    return _mark(db, g, fn)


def _do_rewrite(db, g: dict) -> dict:
    def fn(meta, row):
        new = g["rewrite"][str(row["id"])]
        old = (row["description"] or "").strip()
        if old and old != new:
            history = meta.get("history") if isinstance(meta.get("history"), list) else []
            history.append({"description": old, "archived_at": _now()})
            meta["history"] = history[-10:]
        return {"description": new}
    return _mark(db, g, fn)


def _do_keep(db, g: dict) -> dict:
    out = {"changed": [], "missing": []}
    for eid in g["ids"]:
        row = db.execute("SELECT id, name, entity_type FROM entities WHERE id = ?", (eid,)).fetchone()
        (out["changed"].append({"id": eid, "name": row["name"], "type": row["entity_type"]}) if row else out["missing"].append(eid))
    return out


_DO = {"drop": _do_drop, "merge": _do_merge, "time_bound": _do_time_bound, "private": _do_private,
       "rewrite": _do_rewrite, "keep": _do_keep}


def run_groups(db: sqlite3.Connection, groups: list[dict]) -> list[dict]:
    """Run the groups in plan order on `db` (the caller owns the transaction). Returns one report per group."""
    for stmt in ARCHIVE_DDL.split(";"):   # one by one: `executescript` would commit the caller's open transaction
        if stmt.strip():
            db.execute(stmt)
    reports = []
    for g in groups:
        res = _DO[g["action"]](db, g)
        reports.append({"id": g["id"], "title": g["title"], "action": g["action"],
                        "sensitive": bool(g.get("sensitive")), **res})
    return reports


# ------------------------------------------------------------------ report text

_VERB = {"drop": "arşive kaldırılacak", "merge": "birleştirilecek (ikizler arşive)", "time_bound": "o güne ait işaretlenecek",
         "private": "gizli işaretlenecek", "rewrite": "yeniden yazılacak", "keep": "değişmeyecek"}
_VERB_DONE = {"drop": "arşive kaldırıldı", "merge": "birleştirildi (ikizler arşive)", "time_bound": "o güne ait işaretlendi",
              "private": "gizli işaretlendi", "rewrite": "yeniden yazıldı", "keep": "değişmedi"}


def format_report(reports: list[dict], executed: bool = False) -> str:
    lines = []
    for r in reports:
        verb = (_VERB_DONE if executed else _VERB)[r["action"]]
        lines.append(f"[{r['id']}] {r['title']}")
        lines.append(f"    {len(r['changed'])} kayıt {verb}" + (f", {len(r['missing'])} kayıt yok (atlandı)" if r["missing"] else ""))
        for c in r["changed"]:
            extra = ""
            if r["action"] == "time_bound":
                extra = f"  -> o_gun, {c.get('valid_on')}"
            elif r["action"] in ("drop", "merge"):
                extra = f"  (ilişki {c['relations']}, kaynak {c['sources']})"
            elif r["action"] == "rewrite":
                extra = f"  -> {_cut(c.get('description'), 60)}"
            lines.append(f"      {c['id']:>4} {_cut(c['name'])}{extra}")
        if r.get("survivor"):
            lines.append(f"    kalan kayıt: {r['survivor']['id']} {_cut(r['survivor']['name'])}; ilişki taşınan "
                         f"{r['relations_moved']} (zaten vardı {r['relations_duplicate']}), kaynak taşınan {r['sources_moved']}")
        if r["missing"]:
            lines.append(f"    bulunamayan id: {', '.join(map(str, r['missing']))}")
        for w in r.get("warnings", []):
            lines.append(f"    UYARI: {w}")
    return "\n".join(lines)


# ------------------------------------------------------------------ commands

def cmd_show(args) -> int:
    plan = load_plan(args.plan)
    problems = validate_plan(plan)
    if problems:
        print("PLAN SORUNLU:\n  " + "\n  ".join(problems))
        return 1
    names: dict[int, tuple[str, str]] = {}
    if args.db and Path(args.db).exists():
        with closing(open_ro(args.db)) as db:
            names = {r[0]: (r[1], r[2]) for r in db.execute("SELECT id, name, entity_type FROM entities")}
    word = {"drop": "SİLİNSİN (arşive, geri alınabilir)", "merge": "BİRLEŞSİN", "time_bound": "O GÜNE AİT OLSUN (profilden çıkar)",
            "private": "GİZLİ İŞARETLENSİN", "rewrite": "YENİDEN YAZILSIN", "keep": "KALSIN (değişmez)"}
    sections = [("Önerilen gruplar (hepsi için 'all' ya da tek tek)", lambda g: not g.get("sensitive") and not g.get("needs_answer")),
                ("Hassas kayıtlar: her biri ayrı, 'all' bunları kapsamaz", lambda g: g.get("sensitive")),
                ("Eray'a soru: biri seçilir", lambda g: g.get("needs_answer"))]
    for head, pick in sections:
        print(f"\n== {head} ==")
        for g in plan["groups"]:
            if not pick(g):
                continue
            ids = g["ids"]
            present = [i for i in ids if i in names] if names else ids
            examples = ", ".join(_cut(names[i][0], 28) for i in present[:3] if i in names)
            more = f" (+{len(present) - 3} daha)" if len(present) > 3 else ""
            print(f"{g['id']:>4}  {word[g['action']]}: {g['title']}")
            print(f"      {len(present)} kayıt" + (f": {examples}{more}" if examples else ""))
    print("\nÖnce: python tools/memory_cleanup.py dry-run --groups D1,M1 ...   Sonra: apply --groups ...")
    return 0


def _checked_plan_and_groups(args):
    plan = load_plan(args.plan)
    problems = validate_plan(plan)
    if problems:
        raise Refused("plan is not valid: " + "; ".join(problems))
    return select_groups(plan, args.groups)


def dry_run(db_path: Path | str, groups: list[dict]) -> list[dict]:
    """Run the groups on a throw-away snapshot of the DB (read-only source): the report is what apply would do."""
    with tempfile.TemporaryDirectory() as tmp:
        snap = Path(tmp) / "snapshot.db"
        with closing(open_ro(db_path)) as src, closing(sqlite3.connect(snap)) as dst:
            src.backup(dst)
        db = open_rw(snap)
        try:
            db.execute("BEGIN")
            reports = run_groups(db, groups)
            db.rollback()
        finally:
            db.close()
    return reports


def cmd_dry_run(args) -> int:
    groups = _checked_plan_and_groups(args)
    reports = dry_run(args.db, groups)
    print(f"KURU ÇALIŞTIRMA ({args.db}): hiçbir şey değişmedi.\n")
    print(format_report(reports))
    print("\nToplam: " + ", ".join(f"{a} {sum(len(r['changed']) for r in reports if r['action'] == a)}"
                                    for a in ACTIONS if any(r["action"] == a for r in reports)))
    return 0


def make_backup(db_path: Path, backup_root: Path, stamp: str, groups: list[str]) -> Path:
    """Copy the DB (+ -wal/-shm) into `backup_root/memory_cleanup_<stamp>/`, verify the copy, write manifest.json."""
    db_path = Path(db_path)
    dest = Path(backup_root) / f"memory_cleanup_{stamp}"
    n = 1
    while dest.exists():   # two runs in the same second never share (or overwrite) a backup folder
        n += 1
        dest = Path(backup_root) / f"memory_cleanup_{stamp}_{n}"
    with closing(open_ro(db_path)) as src:
        counts = table_counts(src)
    dest.mkdir(parents=True)
    copied = []
    for suffix in ("", "-wal", "-shm"):
        f = Path(str(db_path) + suffix)
        if f.exists():
            shutil.copy2(f, dest / f.name)
            copied.append(f.name)
    copy = dest / db_path.name
    with closing(open_ro(copy)) as chk:
        verdict = chk.execute("PRAGMA integrity_check").fetchone()[0]
        got = table_counts(chk)
    if verdict != "ok" or got != counts:
        raise Refused(f"backup verification failed (integrity={verdict}, counts equal={got == counts}); nothing was changed")
    manifest = {"stamp": stamp, "source": str(db_path), "files": copied, "sha256": _sha256(copy), "counts": counts,
                "integrity": verdict, "groups": groups}
    (dest / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return dest


def cmd_apply(args) -> int:
    groups = _checked_plan_and_groups(args)
    require_idle()
    db_path = Path(args.db)
    if not db_path.exists():
        raise Refused(f"{db_path} does not exist")
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup = make_backup(db_path, Path(args.backup_root), stamp, [g["id"] for g in groups])
    print(f"Yedek hazır ve doğrulandı: {backup}")
    db = open_rw(db_path)
    try:
        db.execute("BEGIN IMMEDIATE")
        reports = run_groups(db, groups)
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
    with closing(open_ro(db_path)) as chk:
        verdict = chk.execute("PRAGMA integrity_check").fetchone()[0]
    print(format_report(reports, executed=True))
    print(f"\nUYGULANDI. integrity_check: {verdict}. Geri almak için: python tools/memory_cleanup.py restore --backup \"{backup}\"")
    return 0


def cmd_restore(args) -> int:
    require_idle()
    backup = Path(args.backup)
    manifest_path = backup / "manifest.json"
    if not manifest_path.exists():
        raise Refused(f"{backup} has no manifest.json: not a clean-up backup")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    db_path = Path(args.db)
    src = backup / db_path.name
    if not src.exists() or _sha256(src) != manifest["sha256"]:
        raise Refused("backup file is missing or its sha256 differs from the manifest")
    with closing(open_ro(src)) as chk:
        if chk.execute("PRAGMA integrity_check").fetchone()[0] != "ok" or table_counts(chk) != manifest["counts"]:
            raise Refused("backup does not verify (integrity or row counts)")
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    for suffix in ("", "-wal", "-shm"):   # the current state is kept aside, never overwritten blind
        cur = Path(str(db_path) + suffix)
        if cur.exists():
            cur.replace(Path(str(db_path) + suffix + f".before_restore_{stamp}"))
    for suffix in ("", "-wal", "-shm"):
        f = backup / (db_path.name + suffix)
        if f.exists():
            shutil.copy2(f, Path(str(db_path) + suffix))
    with closing(open_ro(db_path)) as chk:
        ok = chk.execute("PRAGMA integrity_check").fetchone()[0] == "ok" and table_counts(chk) == manifest["counts"]
    print(f"Geri yüklendi ({'doğrulandı' if ok else 'DOĞRULANAMADI'}). Önceki hâl: {db_path}.before_restore_{stamp}")
    return 0 if ok else 1


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(AttributeError, OSError, ValueError):
            stream.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--plan", default=str(PLAN_PATH))
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("show")
    p.add_argument("--db", default=str(LIVE_DB), help="read-only; used for example names")
    for name in ("dry-run", "apply"):
        p = sub.add_parser(name)
        p.add_argument("--groups", required=True, help="comma list, e.g. D1,M1,T8 (or all)")
        p.add_argument("--db", default=str(LIVE_DB))
        if name == "apply":
            p.add_argument("--backup-root", default=str(BACKUP_ROOT))
    p = sub.add_parser("restore")
    p.add_argument("--backup", required=True)
    p.add_argument("--db", default=str(LIVE_DB))
    args = ap.parse_args(argv)
    try:
        return {"show": cmd_show, "dry-run": cmd_dry_run, "apply": cmd_apply, "restore": cmd_restore}[args.cmd](args)
    except Refused as exc:
        print(f"REDDEDİLDİ: {exc}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
