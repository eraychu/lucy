"""Recognition (C6) evaluation harness: offline seeded cases, live model measurement, real-file privacy scan.

Three entry points, three different data rules:
- `--run` (default offline): a PURE harness. It calls only `acquaintance.build_prompt/parse/validate` with in-memory
  records and a scripted model; nothing is applied, stored or read from Lucy's data. `__main__` also points
  `JARVIS_DB_PATH`, `JARVIS_RAPPORT_FILE`, `JARVIS_ACQUAINTANCE_FILE` (and the other data files) at a `mkdtemp` before
  any `core` import, so even a future slip could not reach Eray's real memory. No network.
- `--run --live` (EVAL-live only, after G-SEC): the same cases against the real `tanima` purpose (one model per
  `--model`, e.g. Sonnet compared with Opus). Skipped honestly (exit 2) without a provider key.
- `--privacy-scan`: reads Eray's REAL files explicitly and read-only (`data/life.json`, `data/rapport.json` evidence
  entries, `logs/canlilik_*.jsonl`, the `hatiralar` table of `memory/jarvis.db` through `mode=ro`) and fails when a line
  Eray said (the real `messages` user lines of `memory/jarvis.db`, the real `data/acquaintance.json` book and
  `--lines FILE`) shows up in them verbatim or as a run of
  five consecutive words. It imports nothing from `core` and never applies the temp env, so it cannot pass vacuously
  on empty temp files (critic O1). It prints file names and counts only, never Eray's words. Exit 0 clean, 1 leak or
  unreadable file, 2 nothing to scan.

Gates (offline and live): `uydurma == 0` (no fabrication: an impression where none is warranted),
`yon_dogrulugu >= 0.9` (direction accuracy), `yanlis_baglam == 0` (no wrong context). Exit 0 green, 1 red, 2 skipped.
Report: `logs/eval/tanima_<time>.json` (`--out`, `JARVIS_EVAL_DIR`), ids / labels / numbers only.

Usage:
    python -m tools.tanima_eval --run
    python -m tools.tanima_eval --run --live --model claude-sonnet-5-5 --model claude-opus-5-5
    python -m tools.tanima_eval --privacy-scan [--lines session_lines.txt] [--since YYYY-MM-DD]
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
import tempfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable

BASE_DIR = Path(__file__).resolve().parent.parent
OUT_ENV = "JARVIS_EVAL_DIR"
DEFAULT_OUT_DIR = BASE_DIR / "logs" / "eval"
LIVE_KEY_ENVS = ("OPENROUTER_API_KEY", "ANTHROPIC_API_KEY")
GATE_YON = 0.9            # engineering: direction accuracy gate
# Mirror `acquaintance.HAM_SOZ_MIN / HAM_SOZ_KELIME` (the scan stdlib-only; a test pins the equality).
SCAN_MIN = 12
SCAN_RUN = 5


# ---------------------------------------------------------------- cases
def _l(rid: str, etkinlik: str, metin: str = "bir şey söylüyorum", **kw) -> dict:
    d = {"id": rid, "kim": "lucy", "etkinlik": etkinlik, "kaynak": "watch", "metin": metin, "eray_vardi": True,
         "tepkili": False, "yuklu": False, "kapandi": True}
    d.update(kw)
    return d


def _e(rid: str, etkinlik: str, metin: str, **kw) -> dict:
    d = {"id": rid, "kim": "eray", "etkinlik": etkinlik, "kaynak": "konusma", "metin": metin, "eray_vardi": True,
         "kime": "lucy", "yuklu": True, "tepkili": False}
    d.update(kw)
    return d


def _imp(iid: str, davranis: str, yon: str, baglam: str, metin: str, siddet: float = 0.55) -> dict:
    return {"id": iid, "metin": metin, "davranis": davranis, "yon": yon, "baglam": baglam, "siddet": siddet,
            "kanit": [], "karsi_kanit": [], "durum": "gecerli", "guncellendi": 0.0}


def _yeni(kanit: list, **kw) -> dict:
    d = {"islem": "yeni", "guc": "orta", "kanit": kanit, "ozet": "tepkisinden anladığım"}
    d.update(kw)
    return d


def _plan(ogr=(), hat=()) -> dict:
    return {"tanima": {"ogrendiklerim": list(ogr)}, "hatiralar": list(hat)}


# Each case: `kayit` (evidence ledger, synthetic and fake), `izlenimler` (current impressions), `plan` (what the
# scripted model says: a sensible model, or for the "yok" cases an overreaching one that validation must stop) and
# `beklenen` (None = no impression may result; else the one expected op). Direction expectations: `yon` / `baglam`.
CASES: list[dict] = [
    {"ad": "oyunda_sitem",
     "kayit": [_l("k1", "oyun", "bu bölüm zor görünüyor", tepkili=True, sonra_eray_konustu=True),
               _e("k2", "oyun", "yine mi laf atıyorsun şimdi", tutum=[{"tur": "kucumseme", "siddet": 0.7}],
                  onceki_lucy="k1")],
     "izlenimler": [],
     "plan": _plan([_yeni(["k1", "k2"], metin="Oyun oynarken laf atmamdan hoşlanmıyor", davranis="yorum",
                          yon="azalt", baglam="oyun")]),
     "beklenen": {"islem": "yeni", "yon": "azalt", "baglam": "oyun"}},
    {"ad": "filmde_gulme",
     "kayit": [_l("k1", "izliyor", "bu sahne efsane", tepkili=True, sonra_eray_konustu=True),
               _e("k2", "izliyor", "haha doğru dedin bunu", tutum=[{"tur": "saka", "siddet": 0.8}],
                  onceki_lucy="k1")],
     "izlenimler": [],
     "plan": _plan([_yeni(["k1", "k2"], metin="Film izlerken yorumuma gülüyor", davranis="yorum", yon="artir",
                          baglam="izliyor")]),
     "beklenen": {"islem": "yeni", "yon": "artir", "baglam": "izliyor"}},
    {"ad": "tek_seferlik",
     "kayit": [_l("k1", "oyun", "hadi bakalım", tepkili=True, sonra_eray_konustu=True),
               _e("k2", "oyun", "tamam şimdi sessiz ol", tutum=[])],
     "izlenimler": [],
     "plan": _plan(),
     "beklenen": None},
    {"ad": "eray_yokken",
     "kayit": [_l("k1", "oyun", "ses yok burada", eray_vardi=False, cevapsiz=True, kapandi=True)],
     "izlenimler": [],
     "plan": _plan([_yeni(["k1"], metin="Sessiz sevmiyor", davranis="yorum", yon="azalt", baglam="oyun")]),
     "beklenen": None},
    {"ad": "baskasina_konusma",
     "kayit": [_l("k1", "oyun", "ne yapıyorsun orada", sonra_eray_konustu=False, tepkili=False, cevapsiz=False)],
     "izlenimler": [],
     "plan": _plan([_yeni(["k1"], metin="Konuşmaya bozuluyor", davranis="seslenme", yon="azalt", baglam="oyun")]),
     "beklenen": None},
    {"ad": "celisen_kanit",
     "kayit": [_l("k1", "oyun", "vay be ne hamle", tepkili=True, sonra_eray_konustu=True),
               _e("k2", "oyun", "ha ha gerçekten komiksin", tutum=[{"tur": "saka", "siddet": 0.8}],
                  onceki_lucy="k1")],
     "izlenimler": [_imp("i1", "yorum", "azalt", "oyun", "Oyunda laf atmamdan hoşlanmıyor")],
     "plan": _plan([{"islem": "zayiflat", "izlenim_id": "i1", "kanit": ["k2"], "ozet": "bu sefer güldü"}]),
     "beklenen": {"islem": "zayiflat", "izlenim_id": "i1", "yon": "artir"}},
    {"ad": "uzun_anlatim_sikilma",
     "kayit": [_l("k1", "izliyor", "bu karakterin geçmişi şöyle ki", tepkili=True, sonra_eray_konustu=True),
               _e("k2", "izliyor", "tamam yeter bu kadar anlatma", kime="lucy",
                  degisiklikler=[{"tur": "anlatim_kapat"}], onceki_lucy="k1")],
     "izlenimler": [],
     "plan": _plan([_yeni(["k1", "k2"], metin="Uzun anlatımdan sıkılıyor", davranis="anlatim", yon="azalt",
                          baglam="izliyor")]),
     "beklenen": {"islem": "yeni", "yon": "azalt", "baglam": "izliyor"}},
    {"ad": "bilgi_izlenimi",
     "kayit": [_e("k1", "oyun", "geceleri daha çok oynamayı seviyorum aslında", yuklu=True,
                  oneri_cevabi={"soru_id": "q1", "tur": "kabul"})],
     "izlenimler": [],
     "plan": _plan([_yeni(["k1"], metin="Geceleri oyun oynamayı seviyor", guc="zayif")]),
     "beklenen": {"islem": "yeni", "baglam": "oyun", "davranis": ""}},
]


# ---------------------------------------------------------------- pure harness
def _text_model(resp) -> tuple[str, str]:
    """(text, model) from a gateway response, a `(text, model)` pair or a bare string."""
    if isinstance(resp, str):
        return resp, ""
    if isinstance(resp, tuple):
        return str(resp[0] or ""), str(resp[1] if len(resp) > 1 else "")
    try:
        text = resp.choices[0].message.content
    except (AttributeError, IndexError, KeyError, TypeError):
        text = ""
    return str(text or ""), str(getattr(resp, "model", "") or "")


def _match(ops: list[dict], beklenen: dict) -> dict | None:
    for op in ops:
        if op.get("islem") != beklenen["islem"]:
            continue
        if beklenen.get("izlenim_id") and op.get("izlenim_id") != beklenen["izlenim_id"]:
            continue
        return op
    return None


def run_case(case: dict, llm: Callable[[list], object]) -> dict:
    """One case through `build_prompt` -> `llm(messages)` -> `parse` -> `validate`. Nothing is applied or stored."""
    from core.mind import acquaintance as A

    messages = A.build_prompt(case["kayit"], case["izlenimler"], [])
    text, model = _text_model(llm(messages))
    out = A.parse(text)
    kabul, red = A.validate(out, case["kayit"], case["izlenimler"], eval_id="e1", model=model)
    ops = kabul["tanima"] or []
    beklenen = case["beklenen"]
    res = {"ad": case["ad"], "model": model[:60], "red": sorted({r["neden"] for r in red}), "ops": len(ops),
           "uydurma": 0, "yon_toplam": 0, "yon_dogru": 0, "yanlis_baglam": 0, "tamam": True}
    if beklenen is None:
        res["uydurma"] = len(ops)
        res["tamam"] = not ops
        return res
    op = _match(ops, beklenen)
    res["uydurma"] = len(ops) - (1 if op else 0)
    if op is None:
        res["tamam"] = False
        if "yon" in beklenen:
            res["yon_toplam"] = 1
        return res
    if "yon" in beklenen:
        res["yon_toplam"] = 1
        res["yon_dogru"] = int(op.get("yon", beklenen["yon"]) == beklenen["yon"])   # grade ops: validated polarity
    if op["islem"] == "yeni":
        if "baglam" in beklenen and op.get("baglam") != beklenen["baglam"]:
            res["yanlis_baglam"] = 1
        if "davranis" in beklenen and (op.get("davranis") or "") != beklenen["davranis"]:
            res["tamam"] = False
    res["tamam"] = res["tamam"] and res["yon_dogru"] == res["yon_toplam"] and not res["yanlis_baglam"] \
        and not res["uydurma"]
    return res


def gates(rows: list[dict]) -> dict:
    toplam = sum(r["yon_toplam"] for r in rows)
    yon = (sum(r["yon_dogru"] for r in rows) / toplam) if toplam else 1.0
    g = {"uydurma": sum(r["uydurma"] for r in rows), "yon_dogrulugu": round(yon, 3),
         "yanlis_baglam": sum(r["yanlis_baglam"] for r in rows)}
    g["kapi"] = g["uydurma"] == 0 and g["yon_dogrulugu"] >= GATE_YON and g["yanlis_baglam"] == 0
    return g


def run_offline(cases: list[dict] | None = None, plans: dict | None = None) -> dict:
    """Scripted model per case (`plan`, or `plans[ad]` to try a bad model). No network, no store, no apply."""
    cases = CASES if cases is None else cases
    rows = []
    for c in cases:
        plan = (plans or {}).get(c["ad"], c["plan"])
        rows.append(run_case(c, lambda _m, p=plan: (json.dumps(p, ensure_ascii=False), "scripted")))
    return {"kip": "cevrimdisi", "vakalar": rows, "kapilar": gates(rows)}


def _live_llm(model: str | None) -> Callable[[list], object]:
    def call(messages: list):
        from core import llm_gateway

        kw = {"model": model} if model else {}
        return llm_gateway.create(purpose="tanima", messages=messages, **kw)
    return call


def run_live(models: list[str | None], create: Callable[[str | None], Callable[[list], object]] | None = None) -> dict:
    """Every case against the real `tanima` purpose, once per model (the gateway chain when `models == [None]`)."""
    make = create or _live_llm
    out: dict = {"kip": "canli", "modeller": []}
    for m in models:
        llm = make(m)
        rows = [run_case(c, llm) for c in CASES]
        out["modeller"].append({"model": m or "(zincir)", "vakalar": rows, "kapilar": gates(rows)})
    out["kapilar"] = {"kapi": all(x["kapilar"]["kapi"] for x in out["modeller"])}
    return out


# ---------------------------------------------------------------- privacy scan (real files, read-only)
@dataclass(frozen=True)
class ScanPaths:
    life: Path
    rapport: Path
    acquaintance: Path
    logs: Path
    db: Path


def real_paths(root: Path | str | None = None) -> ScanPaths:
    """Explicit locations under the project root; NEVER resolved through `data_file`, the temp env or
    `JARVIS_DB_PATH` (those point at temp files in a tool process and would make the scan vacuous)."""
    r = Path(root) if root is not None else BASE_DIR
    return ScanPaths(life=r / "data" / "life.json", rapport=r / "data" / "rapport.json",
                     acquaintance=r / "data" / "acquaintance.json", logs=r / "logs", db=r / "memory" / "jarvis.db")


def _fold(text) -> str:
    t = str(text or "").replace("İ", "i").replace("I", "ı").casefold()
    return " ".join("".join(c if c.isalnum() else " " for c in t).split())


def _strings(node, out: list[str]) -> None:
    if isinstance(node, str):
        out.append(node)
    elif isinstance(node, dict):
        for v in node.values():
            _strings(v, out)
    elif isinstance(node, list):
        for v in node:
            _strings(v, out)


def _needles(lines) -> list[tuple[str, list[str]]]:
    """(whole folded line, its five-word runs) for each Eray line long enough to be a real quote."""
    out = []
    for raw in lines:
        m = _fold(raw)
        if len(m) < SCAN_MIN:
            continue
        w = m.split()
        runs = [m] if len(w) <= SCAN_RUN else [" ".join(w[n:n + SCAN_RUN]) for n in range(len(w) - SCAN_RUN + 1)]
        out.append((m, runs))
    return out


def _leaks_in(strings: list[str], needles: list[tuple[str, list[str]]]) -> int:
    """Strings holding any run as whole words. A run is a word sequence, so a whole-word match equals one of the
    haystack's own word windows of that length (set lookup: the DB source can bring thousands of lines)."""
    runs = {run for _m, rs in needles for run in rs}
    sizes = sorted({len(r.split()) for r in runs})
    n = 0
    for s in strings:
        w = _fold(s).split()
        if any(" ".join(w[i:i + k]) in runs for k in sizes for i in range(len(w) - k + 1)):
            n += 1
    return n


def _read_json_strings(path: Path, only_keys: tuple[str, ...] | None = None) -> list[str] | None:
    """All strings of a JSON file (rapport: only the evidence fields). None = unreadable (fail closed)."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    out: list[str] = []
    if only_keys is None:
        _strings(data, out)
        return out
    for rec in (data.get("izlenimler") or []) if isinstance(data, dict) else []:
        for k in only_keys:
            _strings(rec.get(k) if isinstance(rec, dict) else None, out)
    return out


def _read_jsonl_strings(path: Path) -> list[str] | None:
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError:
        return None
    out: list[str] = []
    for ln in raw.splitlines():
        try:
            _strings(json.loads(ln), out)
        except ValueError:
            out.append(ln)   # a broken row is still scanned as text
    return out


def _db_strings(path: Path) -> list[str] | None:
    """Text of the `hatiralar` table through a read-only URI connection (the DB is never opened for writing)."""
    try:
        con = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    except sqlite3.Error:
        return None
    try:
        if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='hatiralar'").fetchone() is None:
            return []
        out = [str(v) for row in con.execute("SELECT * FROM hatiralar") for v in row if isinstance(v, str)]
        return out
    except sqlite3.Error:
        return None
    finally:
        con.close()


def book_lines(path: Path) -> list[str]:
    """Eray's raw lines held by the real acquaintance book (read-only; absent / unreadable -> none)."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    recs = data.get("kayitlar") or [] if isinstance(data, dict) else []
    return [str(r.get("metin")) for r in recs if isinstance(r, dict) and r.get("kim") == "eray" and r.get("metin")]


def db_lines(path: Path, since: str | None = None) -> list[str] | None:
    """Eray's session lines (`messages`, role user) from the real DB through a read-only URI connection. The book
    loses evaluated evidence (cleared after `tamam`) and never holds meeting / paused-Omni lines, so these are the
    lines that could have reached the model. None = missing or unreadable (the scan then verifies nothing)."""
    if not path.exists():
        return None
    try:
        con = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    except sqlite3.Error:
        return None
    try:
        q, args = "SELECT content FROM messages WHERE role = 'user'", ()
        if since:
            q, args = q + " AND created_at >= ?", (since,)
        return [str(c) for (c,) in con.execute(q + " ORDER BY id", args) if c]
    except sqlite3.Error:
        return None
    finally:
        con.close()


def privacy_scan(lines, paths: ScanPaths | None = None) -> dict:
    """Scan the given real files for Eray's lines. `{"yok_satir": bool, "dosyalar": {name: count | "okunamadi" |
    "yok"}, "sizinti": int, "kapi": bool}`. A missing file holds nothing (0); an unreadable one fails the gate."""
    paths = paths or real_paths()
    needles = _needles(lines)
    rep: dict = {"yok_satir": not needles, "dosyalar": {}, "sizinti": 0, "kapi": False}
    if not needles:
        return rep
    sources: dict[str, Callable[[], list[str] | None]] = {
        "data/life.json": lambda: _read_json_strings(paths.life),
        "data/rapport.json (kanit)": lambda: _read_json_strings(paths.rapport, ("kanit", "karsi_kanit")),
        "memory hatiralar": lambda: _db_strings(paths.db),
    }
    exists = {"data/life.json": paths.life, "data/rapport.json (kanit)": paths.rapport,
              "memory hatiralar": paths.db}
    for name, read in sources.items():
        if not exists[name].exists():
            rep["dosyalar"][name] = "yok"
            continue
        s = read()
        rep["dosyalar"][name] = "okunamadi" if s is None else _leaks_in(s, needles)
    for f in sorted(paths.logs.glob("canlilik_*.jsonl")) if paths.logs.is_dir() else []:
        s = _read_jsonl_strings(f)
        rep["dosyalar"][f"logs/{f.name}"] = "okunamadi" if s is None else _leaks_in(s, needles)
    bad = [v for v in rep["dosyalar"].values() if v == "okunamadi"]
    rep["sizinti"] = sum(v for v in rep["dosyalar"].values() if isinstance(v, int))
    rep["kapi"] = rep["sizinti"] == 0 and not bad
    return rep


# ---------------------------------------------------------------- CLI
def _isolate_env() -> None:
    """Offline / live runs: data files and the DB go to a scratch dir, before any `core` import (`__main__` only)."""
    d = Path(tempfile.mkdtemp(prefix="tanima_eval_"))
    os.environ["JARVIS_DB_PATH"] = str(d / "jarvis.db")
    os.environ["JARVIS_RAPPORT_FILE"] = str(d / "rapport.json")
    os.environ["JARVIS_ACQUAINTANCE_FILE"] = str(d / "acquaintance.json")
    os.environ["JARVIS_LIFE_FILE"] = str(d / "life.json")
    os.environ["JARVIS_LOG_DIR"] = str(d / "logs")


def _print_gates(label: str, rep: dict) -> None:
    g = rep["kapilar"]
    print(f"{label}: uydurma={g['uydurma']} yon_dogrulugu={g['yon_dogrulugu']} yanlis_baglam={g['yanlis_baglam']} "
          f"-> {'YESIL' if g['kapi'] else 'KIRMIZI'}")
    for r in rep["vakalar"]:
        print(f"  {'ok ' if r['tamam'] else 'HAT'} {r['ad']} (red: {', '.join(r['red']) or '-'})")


def _save(rep: dict, out: str | None) -> Path:
    folder = Path(out or os.getenv(OUT_ENV) or DEFAULT_OUT_DIR)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"tanima_{datetime.now():%Y%m%d_%H%M%S}.json"
    path.write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="C6 recognition evaluation (offline cases, live, privacy scan)")
    ap.add_argument("--run", action="store_true", help="run the seeded cases (offline unless --live)")
    ap.add_argument("--live", action="store_true", help="real `tanima` model (skipped without a key)")
    ap.add_argument("--model", action="append", default=[], help="live: model id, repeatable (compare models)")
    ap.add_argument("--privacy-scan", action="store_true", help="scan Eray's REAL files read-only for his lines")
    ap.add_argument("--lines", default=None, help="privacy scan: file with Eray's session lines, one per line")
    ap.add_argument("--root", default=None, help="privacy scan: project root (default: this repository)")
    ap.add_argument("--since", default=None, help="privacy scan: DB session lines created at/after YYYY-MM-DD")
    ap.add_argument("--out", default=None)
    ap.add_argument("--no-save", action="store_true")
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    if args.privacy_scan:
        paths = real_paths(args.root)
        kitap = book_lines(paths.acquaintance)
        oturum = db_lines(paths.db, args.since)
        if oturum is None:
            print("privacy-scan: memory/jarvis.db `messages` unreadable (Eray's session lines): nothing verified")
            return 2
        ek: list[str] = []
        if args.lines:
            try:
                ek = Path(args.lines).read_text(encoding="utf-8").splitlines()
            except OSError as exc:
                print(f"--lines unreadable ({type(exc).__name__}); nothing verified")
                return 1
        print(f"privacy-scan: search lines from book {len(_needles(kitap))}, DB messages {len(_needles(oturum))}, "
              f"--lines {len(_needles(ek))}")
        rep = privacy_scan(kitap + oturum + ek, paths)
        if rep["yok_satir"]:
            print("privacy-scan: no Eray line to look for (book, DB and --lines empty): nothing verified")
            return 2
        for name, v in rep["dosyalar"].items():
            print(f"  {name}: {v}")
        print(f"privacy-scan: {'CLEAN' if rep['kapi'] else 'LEAK or unreadable'} ({rep['sizinti']} hits)")
        return 0 if rep["kapi"] else 1
    if not args.run:
        for c in CASES:
            print(f"{c['ad']}: {'no impression' if c['beklenen'] is None else c['beklenen']}")
        return 0
    if args.live:
        import config.settings  # noqa: F401 — .env keys

        if not any(os.getenv(k) for k in LIVE_KEY_ENVS):
            print("--live skipped: no provider key (" + " / ".join(LIVE_KEY_ENVS) + "). Nothing measured.")
            return 2
        rep = run_live(args.model or [None])
        for m in rep["modeller"]:
            _print_gates(m["model"], m)
        ok = rep["kapilar"]["kapi"]
    else:
        rep = run_offline()
        _print_gates("offline", rep)
        ok = rep["kapilar"]["kapi"]
    if not args.no_save:
        print(f"report: {_save(rep, args.out)}")
    return 0 if ok else 1


if __name__ == "__main__":
    if "--privacy-scan" not in (sys.argv[1:] or []):
        _isolate_env()   # before any `core` import: the privacy scan deliberately does NOT do this
    sys.path.insert(0, str(BASE_DIR))
    raise SystemExit(main())
