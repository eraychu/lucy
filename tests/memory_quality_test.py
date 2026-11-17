"""Faz 8 / Dalga 4: bellek geri çağırma, saklama süresi, unutma, prompt sürümü, çevrimdışı eval kapısı."""
from __future__ import annotations

import sqlite3
import sys
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import os  # noqa: E402

os.environ.setdefault("JARVIS_LUCY_STATE_FILE", str(Path(tempfile.gettempdir()) / "lucy_state_memq_test.json"))

RESULTS: list[str] = []
FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name} {detail}".rstrip()
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


def test_offline_eval_gate() -> None:
    from tools import eval as E

    res = E.run_offline()
    for name, r in res.items():
        check(f"eval '{name}' tam puan (regresyon kapısı)", r.get("score") == 1.0,
              f"{r.get('score')} {r.get('fails') or r.get('error') or ''}")


def test_retrieval_never_blocks_on_sync() -> None:
    from memory import knowledge, retrieval as R

    tmp = Path(tempfile.mkdtemp()) / "k.db"
    slow_calls = []

    def slow_sync():
        slow_calls.append(1)
        time.sleep(1.5)
        return 0

    R._SYNC.update(running=False, next_ok=0.0, fails=0)
    with patch.object(knowledge, "DB_PATH", tmp), patch.object(R, "embed_query", lambda q: None), \
         patch.object(R, "sync_missing_embeddings", slow_sync):
        knowledge.initialize_knowledge()
        knowledge.upsert_entity("Pamuk", "pet", "Eray'ın beyaz kedisi")  # embedding'i yok
        t0 = time.perf_counter()
        names = [e["name"] for e in R.retrieve_memory("kedimin adı neydi")["entities"]]
        dt = time.perf_counter() - t0
        R.retrieve_memory("kedim nerede")  # ikinci tur: senkron zaten sürüyor → yeni iş yok
    check("eksik embedding sohbet turunu bloklamaz", dt < 0.5, f"{dt:.2f} sn")
    check("embedding yokken de leksikal bulur (kök: kedimin→kedi)", names == ["Pamuk"], str(names))
    time.sleep(0.05)
    check("arka plan senkronu tek iş (aynı anda ikinci başlamaz)", len(slow_calls) == 1, str(slow_calls))
    deadline = time.time() + 3
    while R.sync_status()["running"] and time.time() < deadline:
        time.sleep(0.05)
    st = R.sync_status()
    check("başarısız senkron sonrası geri çekilme (her tur denemez)", st["fails"] == 1 and st["next_in_sec"] > 30, str(st))
    check("geri çekilmede yeni senkron başlamaz", R.schedule_embedding_sync(lambda: 1) is False)
    R._SYNC.update(running=False, next_ok=0.0, fails=0)


def test_followup_context_in_semantic_query() -> None:
    from memory import knowledge, retrieval as R

    tmp = Path(tempfile.mkdtemp()) / "k.db"
    seen = []
    with patch.object(knowledge, "DB_PATH", tmp), patch.object(R, "embed_query", lambda q: seen.append(q)), \
         patch.object(R, "schedule_embedding_sync", lambda *a, **k: False):
        knowledge.initialize_knowledge()
        knowledge.upsert_entity("YKS", "goal", "Eray haziranda sınava girecek")
        R.retrieve_memory("peki ne zaman", context="sınavım hakkında konuşalım")
        R.retrieve_memory("bu uzun bir cümle ve önceki bağlama hiç ihtiyacı olmayan yeni bir konu", context="sınav")
    check("kısa devam sorusunda önceki mesaj anlamsal sorguya eklenir", seen and "sınavım" in seen[0], str(seen[:1]))
    check("uzun bağımsız soruda eklenmez", len(seen) > 1 and "sınav /" not in seen[1], str(seen[1:]))


def _make_db(path: Path) -> None:
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE messages (id INTEGER PRIMARY KEY, role TEXT, content TEXT, created_at TIMESTAMP)")
        db.execute("CREATE TABLE session_summaries (id INTEGER PRIMARY KEY, from_msg_id INT, to_msg_id INT, "
                   "summary TEXT, created_at TIMESTAMP)")
        db.execute("CREATE TABLE clipboard_history (id INTEGER PRIMARY KEY, kind TEXT, content TEXT, created_at TIMESTAMP)")
        db.execute("CREATE TABLE scheduled_jobs (id INTEGER PRIMARY KEY, title TEXT)")
        db.execute("CREATE TABLE entities (id INTEGER PRIMARY KEY, name TEXT)")
        for i in range(1, 7):  # 1-3 çok eski, 4-6 yeni
            age = "-400 days" if i <= 3 else "-1 days"
            db.execute("INSERT INTO messages VALUES (?, 'user', 'x', datetime('now', ?))", (i, age))
        db.execute("INSERT INTO session_summaries VALUES (1, 1, 2, 'özet', datetime('now'))")  # 3 özetlenmedi
        db.execute("INSERT INTO clipboard_history VALUES (1, 'text', 'şifre123', datetime('now', '-30 days'))")
        db.execute("INSERT INTO clipboard_history VALUES (2, 'text', 'yeni', datetime('now'))")
        db.execute("INSERT INTO scheduled_jobs VALUES (1, 'ilaç hatırlat')")
        db.execute("INSERT INTO entities VALUES (1, 'Pamuk')")


def test_retention() -> None:
    from memory import retention

    db = Path(tempfile.mkdtemp()) / "m.db"
    _make_db(db)
    out = retention.apply(db_path=db, retention_days=180, clipboard_days=7)
    with sqlite3.connect(db) as c:
        ids = [r[0] for r in c.execute("SELECT id FROM messages ORDER BY id")]
        clip = [r[0] for r in c.execute("SELECT id FROM clipboard_history")]
        ents = c.execute("SELECT COUNT(*) FROM entities").fetchone()[0]
    check("yalnız ÖZETLENMİŞ eski mesajlar silinir (özetlenmemiş eski #3 kalır)", ids == [3, 4, 5, 6], str(ids))
    check("eski pano kaydı silinir", clip == [2], str(clip))
    check("bilgi grafiği süreyle silinmez", ents == 1)
    check("sayım raporu", out.get("messages") == 2 and out.get("clipboard") == 1, str(out))
    out0 = retention.apply(db_path=db, retention_days=0, clipboard_days=0)
    check("0 gün = sınırsız (hiçbir şey silinmez)", out0 == {"messages": 0, "clipboard": 0}, str(out0))


def test_forget_everything() -> None:
    from memory import retention

    db = Path(tempfile.mkdtemp()) / "m.db"
    _make_db(db)
    retention._reset_for_tests()
    with patch("core.memory_gist.clear") as gist_clear:
        ask = retention.handle_command("Lucy her şeyi unut", now=100.0, db_path=db)
        with sqlite3.connect(db) as c:
            before = c.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
        late = retention.handle_command("evet, hepsini unut", now=100.0 + 60, db_path=db)  # süre doldu
        retention.handle_command("her şeyi unut", now=200.0, db_path=db)
        done = retention.handle_command("evet, hepsini unut", now=210.0, db_path=db)
    with sqlite3.connect(db) as c:
        msgs = c.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
        ents = c.execute("SELECT COUNT(*) FROM entities").fetchone()[0]
        jobs = c.execute("SELECT COUNT(*) FROM scheduled_jobs").fetchone()[0]
    check("ilk komut yalnız onay ister, hiçbir şey silmez", "Emin misin" in (ask or "") and before == 6)
    check("onay penceresi geçince 'evet' silmez (yeniden sorar)", "unuttum" not in (late or "")
          and "Emin misin" in (late or ""), str(late))
    check("onayla: sohbet + bilgi grafiği silinir", msgs == 0 and ents == 0 and "unuttum" in (done or ""), str(done))
    check("zamanlanmış işler (hatırlatmalar) kalır", jobs == 1)
    check("son konuşma özeti de temizlenir", gist_clear.called)
    retention._reset_for_tests()


def test_self_control_routes_forget() -> None:
    from soul import self_control
    from memory import retention

    retention._reset_for_tests()
    with patch.object(retention, "forget_everything", lambda **k: {"messages": 1}):
        r1 = self_control.apply("Lucy her şeyi unut")
        r2 = self_control.apply("evet, hepsini unut")
    check("sesli komut LLM'e gitmeden yakalanır", r1 and r1["kind"] == "forget" and "Emin" in r1["reply"])
    check("onay sesli komutla tamamlanır", r2 and "unuttum" in r2["reply"], str(r2))
    check("'beni unutma' komut değildir", self_control.apply("beni unutma ne olur") is None
          or self_control.apply("beni unutma ne olur").get("kind") != "forget")
    retention._reset_for_tests()


def test_prompt_version() -> None:
    from core import brain as B
    from core import latency as L

    a, b = B.prompt_version("persona v1"), B.prompt_version("persona v2")
    check("prompt sürümü kararlı ve içerikle değişir", a == B.prompt_version("persona v1") and a != b and len(a) == 8)
    L._reset_for_tests()
    L.LOGS_DIR = Path(tempfile.mkdtemp())
    L.turn_start(src="ask")
    B._note_prompt_version("persona v1")
    L.finish(expect_audio=False)
    check("tur kaydı prompt sürümünü taşır", L._RECENT and L._RECENT[-1].get("prompt_v") == a, str(list(L._RECENT)))
    L._reset_for_tests()


def main() -> int:
    for fn in (test_offline_eval_gate, test_retrieval_never_blocks_on_sync, test_followup_context_in_semantic_query,
               test_retention, test_forget_everything, test_self_control_routes_forget, test_prompt_version):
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
    print(f"\nBELLEK/KALİTE TESTLERİ GEÇTİ ({len(RESULTS)}/{len(RESULTS)}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
