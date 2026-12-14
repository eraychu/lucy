"""Memory clean-up tool (tools/memory_cleanup.py): a tiny synthetic DB built from the real schema (no real data). Dry-run
changes nothing; apply archives / marks / merges; the real retrieval (`profile_entities`, `retrieve_memory`) no longer
returns archived rows and reads the time-bound marks by validity; restore round-trips; apply refuses while Lucy's mutex
exists or a game runs; the shipped plan file is valid."""
from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import memory_cleanup as mc  # noqa: E402

RESULTS: list[str] = []
FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name} {detail}".rstrip()
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


def _today():
    from datetime import datetime
    return datetime.now().astimezone().date()


PLAN = {"groups": [
    {"id": "D", "action": "drop", "title": "junk", "ids": [], "_names": ["Zorp", "Eski proje"]},
    {"id": "M", "action": "merge", "title": "twins", "survivor": None, "ids": [], "_names": ["Kuzu", "Aşkım"], "_survivor": "Hitaplar",
     "new_name": "Hitaplar: Kuzu ve Aşkım", "new_description": "Eray sevgi sözcükleriyle hitap eder."},
    {"id": "T", "action": "time_bound", "title": "game rank", "valid_on": "2026-11-29", "ids": [], "_names": ["Gold 1"]},
    {"id": "P", "action": "private", "title": "private", "sensitive": True, "ids": [], "_names": ["Saglik"]},
    {"id": "R", "action": "rewrite", "title": "rewrite", "ids": [], "_names": ["Halac"], "rewrite": {}},
    {"id": "Q1", "action": "drop", "title": "alt 1", "needs_answer": True, "exclusive_with": ["Q2"], "ids": [9001]},
    {"id": "Q2", "action": "drop", "title": "alt 2", "needs_answer": True, "exclusive_with": ["Q1"], "ids": [9002]},
]}


def _build(folder: Path):
    """The real schema through the app's own initializer; returns (db_path, plan with real ids, ids by name)."""
    from memory import knowledge
    path = folder / "jarvis.db"
    with patch.object(knowledge, "DB_PATH", path):
        knowledge.initialize_knowledge()
        ids = {}
        ids["Eray"] = knowledge.upsert_entity("Eray", "person", "Ana kullanıcı.")
        ids["Zorp"] = knowledge.upsert_entity("Zorp", "person", "Bir kez söylenen isim.")
        ids["Eski proje"] = knowledge.upsert_entity("Eski proje", "project", "Eski geliştirme sohbeti brokoli.")
        ids["Kuzu"] = knowledge.upsert_entity("Kuzu", "relationship", "Eray Kuzu der.")
        ids["Aşkım"] = knowledge.upsert_entity("Aşkım", "relationship", "Eray Aşkım der.")
        ids["Hitaplar"] = knowledge.upsert_entity("Hitaplar", "relationship", "Hitaplar.")
        ids["Gold 1"] = knowledge.upsert_entity("Oyun rank", "habit", "Gold 1 rank oynuyor.")
        ids["Saglik"] = knowledge.upsert_entity("Saglik", "health", "Hassas kayıt.")
        ids["Halac"] = knowledge.upsert_entity("Halac", "person", "Tam adı X Y. Şu anda onun evinde.")
        ids["Kalici"] = knowledge.upsert_entity("Kitap sevgisi", "person", "Her zaman kitap okur.")
        with knowledge.connect() as db:
            def rel(a, b, t="related"):
                db.execute("INSERT INTO relations (source_entity_id, target_entity_id, relation_type) VALUES (?,?,?)",
                           (ids[a], ids[b], t))
            rel("Eray", "Zorp")
            rel("Eray", "Eski proje")
            rel("Eray", "Kuzu")
            rel("Eray", "Aşkım")
            rel("Eray", "Hitaplar")        # same pair as the twins' after the move: a duplicate must fold, not fail
            rel("Kuzu", "Aşkım")           # between twins: folds away
            rel("Eray", "Gold 1")
            for n, who in enumerate(("Zorp", "Kuzu", "Aşkım", "Eski proje")):
                db.execute("INSERT INTO sources (source_type, title) VALUES ('message', ?)", (f"m{n}",))
                sid = db.execute("SELECT MAX(id) FROM sources").fetchone()[0]
                db.execute("INSERT INTO entity_sources (entity_id, source_id, excerpt) VALUES (?,?,?)", (ids[who], sid, "x"))
            db.execute("INSERT INTO entity_embeddings (entity_id, model, dim, text_hash, vector) VALUES (?,?,?,?,?)",
                       (ids["Zorp"], "m", 1, "h", b"\x00\x00\x00\x00"))
        # old validity-less rows: everything read as active; the rank row is lasting by default
        plan = json.loads(json.dumps(PLAN))
        for g in plan["groups"]:
            names = g.pop("_names", None)
            surv = g.pop("_survivor", None)
            if names:
                g["ids"] = [ids[n] for n in names]
            if surv:
                g["survivor"] = ids[surv]
        plan["groups"][4]["rewrite"] = {str(ids["Halac"]): "Eray'ın arkadaşı Halac."}
    return path, plan, ids


def _count(path, sql, *a):
    import sqlite3
    from contextlib import closing
    with closing(sqlite3.connect(path)) as db:
        return db.execute(sql, a).fetchone()[0]


def _run_cli(argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        rc = mc.main(argv)
    return rc, out.getvalue()


def _idle():
    return patch.multiple(mc, lucy_running=lambda: False, valorant_running=lambda: False)


def test_dry_run_changes_nothing() -> None:
    tmp = Path(tempfile.mkdtemp())
    path, plan, ids = _build(tmp)
    plan_file = tmp / "plan.json"
    plan_file.write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
    before = mc._sha256(path)
    groups = mc.select_groups(plan, "D,M,T,R")
    reports = mc.dry_run(path, groups)
    check("kuru çalışma: DB dosyası bayt bayt aynı", mc._sha256(path) == before)
    check("kuru çalışma: rapor 2 silme, 2 birleşme, 1 işaret, 1 yeniden yazma sayar",
          [len(r["changed"]) for r in reports] == [2, 2, 1, 1], str([len(r["changed"]) for r in reports]))
    rc, text = _run_cli(["--plan", str(plan_file), "dry-run", "--groups", "D,M", "--db", str(path)])
    check("dry-run komutu çıkış 0, yazı Türkçe, id ve ad var", rc == 0 and "Zorp" in text and "hiçbir şey değişmedi" in text, text[:200])
    check("dry-run sonrası da dosya aynı", mc._sha256(path) == before)
    check("dry-run arşiv tablosu açmadı", _count(path, "SELECT COUNT(*) FROM sqlite_master WHERE name = 'entities_archive'") == 0)


def test_apply_archives_marks_merges_and_retrieval_follows() -> None:
    from memory import knowledge, retrieval as R
    tmp = Path(tempfile.mkdtemp())
    path, plan, ids = _build(tmp)
    plan_file = tmp / "plan.json"
    plan_file.write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
    broot = tmp / "backups"
    with patch.object(knowledge, "DB_PATH", path), _idle(), \
            patch.object(R, "embed_query", lambda q: None), patch.object(R, "schedule_embedding_sync", lambda *a, **k: False):
        R.invalidate_caches()
        names_before = {e["name"] for e in R.profile_entities()}
        got_before = {e["name"] for e in R.retrieve_memory("brokoli geliştirme sohbeti")["entities"]}
        check("önce: eski proje aramada bulunur, 'Oyun rank' profilde", "Eski proje" in got_before and "Oyun rank" in names_before)
        rc, text = _run_cli(["--plan", str(plan_file), "apply", "--groups", "D,M,T,R", "--db", str(path), "--backup-root", str(broot)])
        check("apply çıkış 0 ve yedek yolu yazıldı", rc == 0 and "Yedek hazır" in text and "UYGULANDI" in text, text[-300:])
        R.invalidate_caches()
        left = {e["name"] for e in R.profile_entities()}
        found = {e["name"] for e in R.retrieve_memory("brokoli geliştirme sohbeti")["entities"]}
        found_zorp = {e["name"] for e in R.retrieve_memory("Zorp bir kez söylenen isim")["entities"]}
        check("arşivlenen kayıtlar aramada dönmüyor", "Eski proje" not in found and "Zorp" not in found_zorp)
        check("arşivlenen 'Zorp' profilde yok", "Zorp" not in left)
        check("o_gun işaretli 'Oyun rank' profilden çıktı, kalıcı kayıt kaldı",
              "Oyun rank" not in left and "Kitap sevgisi" in left and "Eray" in left, str(left))
        meta = json.loads(_row(path, "Oyun rank")["metadata_json"])
        check("time-bound: validity o_gun + valid_on yazıldı, status active", meta["validity"] == "o_gun"
              and meta["valid_on"] == "2026-11-29" and meta["status"] == "active", str(meta))
        check("time-bound kayıt silinmedi (geçmiş olarak duruyor)", _row(path, "Oyun rank") is not None)
        check("rewrite: yeni açıklama, eskisi history'de", _row(path, "Halac")["description"] == "Eray'ın arkadaşı Halac."
              and "Şu anda" in json.dumps(json.loads(_row(path, "Halac")["metadata_json"])["history"], ensure_ascii=False))
        check("birleşme: ikizler gitti, kalan yeniden adlandı", _row(path, "Kuzu") is None and _row(path, "Aşkım") is None
              and _row(path, "Hitaplar: Kuzu ve Aşkım") is not None)
    sid = ids["Hitaplar"]
    check("birleşme: Eray ilişkisi kalanda tek (kopya katlandı), ikizler arası ilişki yok",
          _count(path, "SELECT COUNT(*) FROM relations WHERE source_entity_id = ? AND target_entity_id = ?", ids["Eray"], sid) == 1
          and _count(path, "SELECT COUNT(*) FROM relations WHERE source_entity_id = target_entity_id") == 0)
    check("birleşme: iki ikizin kaynakları kalana taşındı", _count(path, "SELECT COUNT(*) FROM entity_sources WHERE entity_id = ?", sid) == 2)
    check("drop: ilişki/kaynak/embedding arşive taşındı, canlıda kalıntı yok",
          _count(path, "SELECT COUNT(*) FROM entities_archive") == 4
          and _count(path, "SELECT COUNT(*) FROM relations WHERE source_entity_id = ? OR target_entity_id = ?", ids["Zorp"], ids["Zorp"]) == 0
          and _count(path, "SELECT COUNT(*) FROM relations_archive WHERE source_entity_id = ? OR target_entity_id = ?", ids["Zorp"], ids["Zorp"]) == 1
          and _count(path, "SELECT COUNT(*) FROM entity_sources WHERE entity_id = ?", ids["Zorp"]) == 0
          and _count(path, "SELECT COUNT(*) FROM entity_sources_archive WHERE entity_id = ?", ids["Zorp"]) == 1
          and _count(path, "SELECT COUNT(*) FROM entity_embeddings_archive WHERE entity_id = ?", ids["Zorp"]) == 1)
    check("integrity_check ok", _count(path, "PRAGMA integrity_check") == "ok")
    check("idempotent: ikinci apply 'bulunamadı' der, çökmez", _second_apply_ok(tmp, plan_file, path, broot))


def _second_apply_ok(tmp, plan_file, path, broot) -> bool:
    with _idle():
        rc, text = _run_cli(["--plan", str(plan_file), "apply", "--groups", "D", "--db", str(path), "--backup-root", str(broot)])
    return rc == 0 and "bulunamayan id" in text


def _row(path, name):
    import sqlite3
    from contextlib import closing
    with closing(sqlite3.connect(path)) as db:
        db.row_factory = sqlite3.Row
        return db.execute("SELECT * FROM entities WHERE name = ?", (name,)).fetchone()


def test_private_and_time_bound_follow_validity() -> None:
    """A new `o_gun` mark leaves the profile the next day, today it stays: the tool writes what the learner writes."""
    from memory import knowledge, retrieval as R
    tmp = Path(tempfile.mkdtemp())
    path, plan, ids = _build(tmp)
    today = _today()
    plan["groups"][2]["valid_on"] = today.isoformat()
    with _idle(), patch.object(knowledge, "DB_PATH", path):
        rc, _ = _run_cli(["--plan", _write(tmp, plan), "apply", "--groups", "T,P", "--db", str(path), "--backup-root", str(tmp / "b")])
        R.invalidate_caches()
        names = {e["name"] for e in R.profile_entities()}
        check("o_gun bugün işaretlendi: bugün profilde kalır", rc == 0 and "Oyun rank" in names)
        check("private kayıt profilde yok, silinmedi", "Saglik" not in names and _row(path, "Saglik") is not None)
        meta = json.loads(_row(path, "Oyun rank")["metadata_json"])
        check("bugün işaretli o_gun kaydı bugün dolmamış, ertesi gün dolmuş (validity_lapsed)",
              knowledge.validity_lapsed(meta, None, today=today) is False
              and knowledge.validity_lapsed(meta, None, today=today + timedelta(days=1)) is True)


def _write(tmp, plan) -> str:
    f = tmp / "plan.json"
    f.write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
    return str(f)


def test_restore_round_trips() -> None:
    tmp = Path(tempfile.mkdtemp())
    path, plan, ids = _build(tmp)
    original = mc._sha256(path)
    broot = tmp / "backups"
    with _idle():
        rc, text = _run_cli(["--plan", _write(tmp, plan), "apply", "--groups", "D,M,T,R", "--db", str(path), "--backup-root", str(broot)])
        applied = mc._sha256(path)
        backups = sorted(broot.glob("memory_cleanup_*"))
        check("apply değiştirdi, tek yedek klasörü var, manifest ve sha256 var", rc == 0 and applied != original and len(backups) == 1
              and json.loads((backups[0] / "manifest.json").read_text(encoding="utf-8"))["sha256"] == original)
        rc2, text2 = _run_cli(["restore", "--backup", str(backups[0]), "--db", str(path)])
    check("restore: çıkış 0, DB baytları orijinal", rc2 == 0 and mc._sha256(path) == original, text2[-200:])
    check("restore: kayıtlar geri (Zorp, Kuzu), arşiv tablosu yok", _row(path, "Zorp") is not None and _row(path, "Kuzu") is not None
          and _count(path, "SELECT COUNT(*) FROM sqlite_master WHERE name = 'entities_archive'") == 0)
    check("restore: önceki hâl yan dosyada saklandı", len(list(tmp.glob("jarvis.db.before_restore_*"))) == 1)
    # a damaged backup is refused, the live DB stays
    (backups[0] / "jarvis.db").write_bytes(b"not a database")
    with _idle():
        rc3, text3 = _run_cli(["restore", "--backup", str(backups[0]), "--db", str(path)])
    check("bozuk yedekten geri yükleme reddedilir", rc3 == 2 and mc._sha256(path) == original, text3[:120])


def test_refusals() -> None:
    import ctypes
    tmp = Path(tempfile.mkdtemp())
    path, plan, ids = _build(tmp)
    before = mc._sha256(path)
    broot = tmp / "backups"
    pf = _write(tmp, plan)
    name = r"Local\LucyCleanupTest_" + tmp.name
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateMutexW.restype = ctypes.c_void_p
    with patch.object(mc, "MUTEX_NAME", name):
        check("kilit yokken lucy_running False", mc.lucy_running() is False)
        handle = k32.CreateMutexW(None, False, name)   # what run_jarvis3d does while Lucy runs
        try:
            check("kilit varken lucy_running True", mc.lucy_running() is True)
            with patch.object(mc, "valorant_running", lambda: False):
                rc, text = _run_cli(["--plan", pf, "apply", "--groups", "D", "--db", str(path), "--backup-root", str(broot)])
                check("Lucy çalışırken apply reddedilir, DB aynı, yedek klasörü açılmadı",
                      rc == 2 and "Lucy is running" in text and mc._sha256(path) == before and not broot.exists(), text[:150])
                rc, text = _run_cli(["restore", "--backup", str(tmp), "--db", str(path)])
                check("Lucy çalışırken restore da reddedilir", rc == 2 and "Lucy is running" in text)
        finally:
            k32.CloseHandle(ctypes.c_void_p(handle))
        check("kilit bırakılınca tekrar False", mc.lucy_running() is False)
    with patch.object(mc, "lucy_running", lambda: False), patch.object(mc, "valorant_running", lambda: True):
        rc, text = _run_cli(["--plan", pf, "apply", "--groups", "D", "--db", str(path), "--backup-root", str(broot)])
        check("VALORANT çalışırken apply reddedilir", rc == 2 and "VALORANT" in text and mc._sha256(path) == before and not broot.exists())
    with _idle():
        rc, text = _run_cli(["--plan", pf, "apply", "--groups", "Q1,Q2", "--db", str(path), "--backup-root", str(broot)])
        check("iki alternatif birlikte reddedilir", rc == 2 and "alternatives" in text and mc._sha256(path) == before)
        rc, text = _run_cli(["--plan", pf, "apply", "--groups", "NOPE", "--db", str(path), "--backup-root", str(broot)])
        check("bilinmeyen grup reddedilir", rc == 2 and "unknown" in text)
        with patch.object(mc, "table_counts", side_effect=[{"entities": 1}, {"entities": 2}]):
            rc, text = _run_cli(["--plan", pf, "apply", "--groups", "D", "--db", str(path), "--backup-root", str(tmp / "b2")])
        check("yedek doğrulanamazsa DB'ye dokunulmaz", rc == 2 and "verification failed" in text and mc._sha256(path) == before)


def test_all_excludes_sensitive_and_real_plan_is_valid() -> None:
    sel = mc.select_groups(PLAN, "all")
    check("'all' hassas ve soru gruplarını kapsamaz", {g["id"] for g in sel} == {"D", "M", "T", "R"}, str([g["id"] for g in sel]))
    named = mc.select_groups(PLAN, "p")
    check("hassas grup ismen seçilebilir", [g["id"] for g in named] == ["P"])
    plan = mc.load_plan()
    problems = mc.validate_plan(plan)
    check("gerçek plan dosyası geçerli", problems == [], str(problems))
    ids = {g["id"] for g in plan["groups"]}
    check("plan: her hassas kayıt kendi grubunda ve varsayılan 'all' dışında",
          all(g.get("sensitive") or g.get("needs_answer") or not g["id"].startswith(("S", "Q")) for g in plan["groups"])
          and {"S1", "S11", "Q1", "Q2", "D1", "X1", "M1", "T8"} <= ids)
    allsel = {g["id"] for g in mc.select_groups(plan, "all")}
    check("plan: 'all' hiçbir S/Q grubu içermez", not any(i.startswith(("S", "Q")) for i in allsel))
    bad = json.loads(json.dumps(plan))
    bad["groups"][1]["ids"] = bad["groups"][0]["ids"][:1]
    check("aynı kayıt iki grupta olursa plan sorunlu", mc.validate_plan(bad) != [])
    rc, text = _run_cli(["show", "--db", str(Path(tempfile.mkdtemp()) / "none.db")])
    check("show çalışır ve Türkçe başlıkları yazar", rc == 0 and "Hassas kayıtlar" in text and "S1" in text)


def main() -> int:
    for fn in (test_dry_run_changes_nothing, test_apply_archives_marks_merges_and_retrieval_follows,
               test_private_and_time_bound_follow_validity, test_restore_round_trips, test_refusals,
               test_all_excludes_sensitive_and_real_plan_is_valid):
        try:
            fn()
        except Exception as exc:
            import traceback
            traceback.print_exc()
            check(f"{fn.__name__} çöktü", False, f"{type(exc).__name__}: {exc}")
    print("\n".join(RESULTS))
    if FAILS:
        print(f"\n{len(FAILS)} TEST BAŞARISIZ.")
        return 1
    print(f"\nBELLEK TEMİZLİK TESTLERİ GEÇTİ ({len(RESULTS)}/{len(RESULTS)}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
