"""Bellek ölçümü — Aşama 6'nın ilk adımı (ADR-022: "depolama yerleşimi ölçümle karar verilir"). SALT OKUNUR.

Ölçer:
- `memory/jarvis.db`: tablo başına satır + yaklaşık bayt (`dbstat` yok → SUM(length)), güne göre büyüme (son 14 gün),
  yazma sıklığı (günlük ortalama), varlık türü dağılımı, gömme boyutu,
- dosya depoları: `data/*.json`, `memory/*.jsonl`, `logs/*.jsonl` → boyut, değişme zamanı, şema sürümü,
- hassas veri SEZGİSİ (`core/secret_filter` + e-posta/telefon): YALNIZ SAYI raporlanır, metin asla.

Kullanım:  python -m tools.memory_measure [--db memory/jarvis.db] [--no-save]
Rapor `logs/eval/memory_measure_<zaman>.json` (önceki raporla karşılaştırılır).
"""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

OUT_DIR = ROOT / "logs" / "eval"
TIME_COLS = ("created_at", "updated_at", "last_used", "run_at", "fired_at")
# Hassas veri taranacak metin sütunları (yalnız sayılır).
TEXT_COLS = {"messages": "content", "clipboard_history": "content", "entities": "description",
             "session_summaries": "summary"}
_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
_PHONE_RE = re.compile(r"(?:\+90|0)?\s?5\d{2}\s?\d{3}\s?\d{2}\s?\d{2}\b")
_PW_WORD_RE = re.compile(r"(?i)\b(şifre|sifre|parola|password)\b")


def _ro(db_path: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True, timeout=5.0)


def _q(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def measure_db(db_path: Path | None = None) -> dict:
    """Read-only (`mode=ro`); `None` -> `memory.db.default_path()`."""
    if db_path is None:
        from memory import db as _db
        db_path = _db.default_path()
    if not db_path.exists():
        return {"error": "veritabanı yok"}
    try:
        db = _ro(db_path)
    except sqlite3.OperationalError as exc:
        return {"error": f"açılamadı: {exc}"}
    out: dict = {"file_bytes": db_path.stat().st_size, "tables": {}}
    with db:
        tables = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
        for t in sorted(tables):
            cols = [r[1] for r in db.execute(f"PRAGMA table_info({_q(t)})")]
            rows = db.execute(f"SELECT COUNT(*) FROM {_q(t)}").fetchone()[0]
            size_expr = " + ".join(f"COALESCE(length({_q(c)}),0)" for c in cols) or "0"
            approx = db.execute(f"SELECT COALESCE(SUM({size_expr}),0) FROM {_q(t)}").fetchone()[0]
            info: dict = {"rows": rows, "approx_bytes": int(approx)}
            tcol = next((c for c in TIME_COLS if c in cols), "")
            if tcol and rows:
                epoch = tcol in ("run_at", "fired_at")
                day = f"date({_q(tcol)}, 'unixepoch')" if epoch else f"date({_q(tcol)})"
                per_day = db.execute(f"SELECT {day} d, COUNT(*) FROM {_q(t)} WHERE {_q(tcol)} IS NOT NULL "
                                     f"GROUP BY d ORDER BY d").fetchall()
                per_day = [(d, n) for d, n in per_day if d]
                if per_day:
                    info["first_day"], info["last_day"] = per_day[0][0], per_day[-1][0]
                    info["active_days"] = len(per_day)
                    info["rows_per_active_day"] = round(sum(n for _, n in per_day) / len(per_day), 1)
                    info["last_14_days"] = dict(per_day[-14:])
            out["tables"][t] = info
        if "entities" in tables:
            cols = [r[1] for r in db.execute("PRAGMA table_info(entities)")]
            tcol = "entity_type" if "entity_type" in cols else ("type" if "type" in cols else "")
            if tcol:
                out["entity_types"] = dict(db.execute(f"SELECT {_q(tcol)}, COUNT(*) FROM entities GROUP BY 1 "
                                                      "ORDER BY 2 DESC LIMIT 12").fetchall())
        if "entity_embeddings" in tables:
            cols = [r[1] for r in db.execute("PRAGMA table_info(entity_embeddings)")]
            blob = next((c for c in cols if "vec" in c or "emb" in c), "")
            if blob:
                avg = db.execute(f"SELECT AVG(length({_q(blob)})) FROM entity_embeddings").fetchone()[0]
                out["embedding_avg_bytes"] = int(avg or 0)
        out["sensitive"] = _sensitive_counts(db, tables)
    return out


def _sensitive_counts(db: sqlite3.Connection, tables: list[str]) -> dict:
    """Tablo başına SAYI: gizli bilgi türleri, e-posta, telefon, parola sözcüğü. Metin döndürülmez."""
    from core import secret_filter

    res: dict = {}
    for t, col in TEXT_COLS.items():
        if t not in tables:
            continue
        counts: dict = {}
        for (text,) in db.execute(f"SELECT {_q(col)} FROM {_q(t)}"):
            s = str(text or "")
            for kind, _pos in secret_filter.findings(s):
                counts[kind] = counts.get(kind, 0) + 1
            for name, rx in (("e-posta", _EMAIL_RE), ("telefon", _PHONE_RE), ("parola sözcüğü", _PW_WORD_RE)):
                n = len(rx.findall(s))
                if n:
                    counts[name] = counts.get(name, 0) + n
        res[t] = counts
    return res


def measure_files() -> list[dict]:
    out = []
    for pattern in ("data/*.json", "memory/*.jsonl", "logs/*.jsonl"):
        for p in sorted(ROOT.glob(pattern)):
            if p.name == "api_token.txt":
                continue
            item = {"path": p.relative_to(ROOT).as_posix(), "bytes": p.stat().st_size,
                    "modified": datetime.fromtimestamp(p.stat().st_mtime).isoformat(timespec="seconds")}
            if p.suffix == ".json":
                try:
                    item["schema"] = json.loads(p.read_text(encoding="utf-8")).get("schema")
                except (OSError, ValueError, AttributeError):
                    item["schema"] = None
            out.append(item)
    return out


def recall_latency() -> dict:
    """Bellek ön-getirme süresi (logs/latency_*.jsonl; `memory_*_ms` alanları)."""
    vals: list[int] = []
    for p in sorted((ROOT / "logs").glob("latency_*.jsonl"))[-7:]:
        try:
            lines = p.read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        for line in lines:
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            for k, v in rec.items():
                if k.startswith("memory") and k.endswith("_ms") and isinstance(v, (int, float)):
                    vals.append(int(v))
    if not vals:
        return {"n": 0, "note": "latency kayıtlarında bellek süresi alanı yok — ölçüm noktası eklenmeli"}
    s = sorted(vals)
    return {"n": len(s), "p50": s[len(s) // 2], "p95": s[int(0.95 * (len(s) - 1))], "max": s[-1]}


def report(m: dict) -> None:
    db = m["db"]
    if db.get("error"):
        print(f"[memory_measure] {db['error']}")
    else:
        print(f"\nmemory/jarvis.db — {db['file_bytes'] / 1024:.0f} KB\n")
        print(f"  {'tablo':<22}{'satır':>8}{'~KB':>8}{'satır/gün':>11}  ilk → son gün")
        for t, i in db["tables"].items():
            print(f"  {t:<22}{i['rows']:>8}{i['approx_bytes'] / 1024:>8.0f}{i.get('rows_per_active_day', ''):>11}  "
                  f"{i.get('first_day', '')} → {i.get('last_day', '')}")
        if db.get("entity_types"):
            print(f"\n  varlık türleri: {db['entity_types']}")
        if db.get("embedding_avg_bytes"):
            print(f"  gömme ort. boyut: {db['embedding_avg_bytes']} bayt")
        sens = {t: c for t, c in db.get("sensitive", {}).items() if c}
        print(f"\n  hassas veri sezgisi (yalnız sayı): {sens or 'yok'}")
    print(f"\n  dosya depoları: {len(m['files'])} dosya, toplam {sum(f['bytes'] for f in m['files']) / 1024:.0f} KB")
    for f in sorted(m["files"], key=lambda x: -x["bytes"])[:8]:
        print(f"    {f['path']:<40}{f['bytes'] / 1024:>8.0f} KB  şema={f.get('schema', '-')}")
    lat = m["recall_latency"]
    lat_txt = f"n={lat['n']} p50={lat['p50']} ms p95={lat['p95']} ms" if lat["n"] else lat.get("note", "kayıt yok")
    print("\n  bellek ön-getirme: " + lat_txt)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=None, help="varsayılan: memory.db yol kuralı")
    ap.add_argument("--no-save", action="store_true")
    args = ap.parse_args(argv)
    m = {"ts": datetime.now().isoformat(timespec="seconds"), "db": measure_db(Path(args.db) if args.db else None),
         "files": measure_files(), "recall_latency": recall_latency()}
    report(m)
    if not args.no_save:
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        path = OUT_DIR / f"memory_measure_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        path.write_text(json.dumps(m, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"\nkayıt: {path}")
    return 0


if __name__ == "__main__":
    from memory import db as _memdb
    _memdb.opt_in_real_db()   # hand-run CLI: reads Eray's real DB (read-only), DB only
    raise SystemExit(main())
