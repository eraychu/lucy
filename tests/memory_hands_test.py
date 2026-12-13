"""Step 5 T6 — deliberate memory hands (`tools/memory_hands.py`, `core/arac/bellek.py`).

1. remember_fact: verified write + record id; same label updates the same record (old text kept in history); empty /
   oversized text refused; a failed write is never "kept" (DOĞRULANAMADI / HATA);
2. memory_lookup: finds conversation messages, session summaries and facts, Turkish-folded ("dogum gunu" finds
   "doğum günü"), source filter, unknown source refused, no hit = SONUÇ YOK (not success); read-only;
3. declarations: remember_fact = yerel_yazma + lucy_kendi, memory_lookup = okuma; brain channel only (no sub-agent
   "alt", no task-engine channel); appended in the 1300s; family `bellek` (tool lane) holds both; executors reach the
   implementation.
Temp DB (JARVIS_DB_PATH), no network, no embeddings (sync patched).
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import config.settings  # noqa: E402,F401 — loads .env with override=True; the test env is written AFTER this

_TMP = Path(tempfile.mkdtemp(prefix="jarvis_test_memory_hands_"))
os.environ["JARVIS_LOG_DIR"] = os.environ.get("JARVIS_LOG_DIR") or str(_TMP / "logs")
os.environ["JARVIS_TOOL_EFFECTS_FILE"] = str(_TMP / "tool_effects.json")
os.environ["JARVIS_DB_PATH"] = str(_TMP / "jarvis.db")

RESULTS: list[str] = []
FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name}" + (f" {detail}" if detail and not cond else "")
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


def test_remember() -> None:
    import json

    from core import tool_result
    from memory import knowledge
    from tools import memory_hands as M

    with patch.object(M, "_embed_sync", lambda: None):
        r = M.remember_fact("Annemin doğum günü 14 Mart.", "annemin doğum günü")
        check("doğrulanmış kayıt + kayıt numarası", r.startswith("BELLEĞE KAYDEDİLDİ (doğrulandı): kayıt #")
              and tool_result.verified(r, "remember_fact"), r)
        rid = int(r.split("#", 1)[1].split()[0])
        with knowledge.connect() as db:
            row = db.execute("SELECT name, entity_type, description, metadata_json FROM entities WHERE id=?",
                             (rid,)).fetchone()
            src = db.execute("SELECT COUNT(*) FROM entity_sources es JOIN sources s ON s.id = es.source_id "
                             "WHERE es.entity_id=? AND s.source_type='remember_fact'", (rid,)).fetchone()[0]
        check("kayıt gerçekten yazıldı (not türü, kaynak satırı)", row is not None and row["entity_type"] == "note"
              and row["description"] == "Annemin doğum günü 14 Mart." and src == 1, str(dict(row) if row else None))
        r2 = M.remember_fact("Annemin doğum günü 15 Mart (düzeltme).", "Annemin doğum günü")
        rid2 = int(r2.split("#", 1)[1].split()[0])
        with knowledge.connect() as db:
            row = db.execute("SELECT description, metadata_json FROM entities WHERE id=?", (rid2,)).fetchone()
        hist = json.loads(row["metadata_json"]).get("history") or []
        check("aynı etiket aynı kaydı günceller, eskisi geçmişte", rid2 == rid and "15 Mart" in row["description"]
              and any("14 Mart" in h.get("description", "") for h in hist), r2)
        r3 = M.remember_fact("Eray çayı şekersiz içer.")
        check("etiketsiz kayıt metinden ad alır", r3.startswith("BELLEĞE KAYDEDİLDİ") and "şekersiz" in r3, r3)
        check("boş metin reddedilir", M.remember_fact("   ").startswith("HATA"))
        long_r = M.remember_fact("x" * (M.MAX_METIN + 1))
        check("çok uzun metin dosyaya yönlendirilir", long_r.startswith("HATA") and "write_file" in long_r)
        with patch.object(knowledge, "upsert_entity", side_effect=OSError("disk dolu")):
            bad = M.remember_fact("bir şey")
        check("yazma hatası 'tuttum' sayılmaz", not tool_result.is_ok(bad, "remember_fact"), bad)
        with patch.object(knowledge, "upsert_entity", lambda *a, **k: 999999), \
                patch.object(knowledge, "link_entity_source", lambda *a, **k: None):
            bad = M.remember_fact("bir şey daha")
        check("geri okunamayan kayıt DOĞRULANAMADI", bad.startswith("DOĞRULANAMADI"), bad)


def test_lookup() -> None:
    from core import tool_result
    from memory import database, knowledge, sessions
    from tools import memory_hands as M

    database.initialize()
    database.save_message("user", "Lucy, geçen hafta konuştuğumuz kamp yerinin adı Kazdağları'ydı.")
    database.save_message("assistant", "Evet, Kazdağları'nda çadır kurmayı planlamıştık.")
    database.save_message("user", "Bugün hava çok güzel.")
    sessions.initialize_sessions()
    with knowledge.connect() as db:
        db.execute("INSERT INTO session_summaries (from_msg_id, to_msg_id, summary) VALUES (1, 3, ?)",
                   ("- Eray kamp planı yaptı (Kazdağları).",))
    r = M.memory_lookup("Kazdağları kamp")
    check("konuşma + özet bulunur", "konuşma #" in r and "oturum özeti #" in r and tool_result.is_ok(r), r)
    r = M.memory_lookup("dogum gunu")
    check("Türkçe katlama: 'dogum gunu' → 'doğum günü' bilgisi", "bilgi #" in r and "Mart" in r, r)
    r = M.memory_lookup("kamp", "konusmalar")
    check("kaynak süzgeci", "konuşma #" in r and "oturum özeti" not in r and "bilgi #" not in r, r)
    r = M.memory_lookup("kamp", "bilgiler")
    check("eşleşme yoksa SONUÇ YOK (başarı sayılmaz)", r.startswith("SONUÇ YOK")
          and not tool_result.is_ok(r, "memory_lookup"), r)
    check("bilinmeyen kaynak reddedilir", M.memory_lookup("kamp", "internet").startswith("HATA"))
    check("boş sorgu reddedilir", M.memory_lookup("  ").startswith("HATA"))
    with knowledge.connect() as db:
        n0 = db.execute("SELECT COUNT(*) FROM entities").fetchone()[0]
    M.memory_lookup("kamp")
    with knowledge.connect() as db:
        n1 = db.execute("SELECT COUNT(*) FROM entities").fetchone()[0]
    check("arama yalnız okur", n0 == n1)


def _vec(i: int):
    import numpy as np

    from memory.embeddings import EMBED_DIM

    v = np.zeros(EMBED_DIM, dtype=np.float32)
    v[i] = 1.0
    return v


def test_meaning_and_profile() -> None:
    """Audit 12-13 cause 3: "şehrim neresi" shares no word with "konumu: Hatay"; recall's stable facts lead [HAFIZA]."""
    import numpy as np

    from memory import knowledge, retrieval
    from memory.embeddings import EMBED_DIM, EMBED_MODEL
    from tools import memory_hands as M

    eray = knowledge.upsert_entity("Eray", "person", "Ana kullanıcı.")
    konum = knowledge.upsert_entity("Eray'ın konumu: Hatay, İskenderun", "other", "Eray İskenderun'da yaşıyor.")
    oyun = knowledge.upsert_entity("Valorant oynama", "habit", "Eray yeniden Valorant oynamaya başladı.")
    rank = knowledge.upsert_entity("Valorant rank", "other", "Gold 1.")
    almyra = knowledge.upsert_entity("Almyra", "person", "Eray'ın arkadaşı.")
    proje = knowledge.upsert_entity("Masaüstü düzeni", "project", "Simgeler.")
    knowledge.add_relation(eray, konum, "konum")
    knowledge.add_relation(oyun, rank, "ilgili")
    knowledge.add_relation(eray, proje, "geliştiriyor")
    with knowledge.connect() as db:
        for eid, i in ((konum, 0), (oyun, 1), (rank, 2), (almyra, 3), (proje, 4)):
            db.execute("INSERT OR REPLACE INTO entity_embeddings (entity_id, model, dim, text_hash, vector) "
                       "VALUES (?, ?, ?, 'h', ?)", (eid, EMBED_MODEL, EMBED_DIM, _vec(i).tobytes()))
    retrieval.invalidate_caches()
    near = (_vec(0) * 0.8 + _vec(4) * 0.6).astype(np.float32)   # the location first (0.8), the project far behind (0.6)
    asked = []
    with patch.object(retrieval, "embed_query", lambda q: asked.append(q) or near):
        r = M.memory_lookup("şehrim neresi")
    lines = r.splitlines()
    check("anlamca yakın bilgi başta: şehir sorusu konumu bulur", len(lines) > 1 and "Hatay" in lines[1]
          and "anlamca yakın" in lines[1] and asked == ["şehrim neresi"], r)
    check("bandın dışındaki uzak bilgi eklenmez", "Masaüstü düzeni" not in r, r)
    with patch.object(retrieval, "embed_query", lambda q: _vec(3)):
        r = M.memory_lookup("Almyra kim")
    check("sözcük eşleşmesi tam olan bilgi önce, aynı kayıt bir kez", r.count("bilgi #") == 1 and "Almyra" in r.splitlines()[1], r)
    with patch.object(retrieval, "embed_query", lambda q: None):
        r = M.memory_lookup("şehrim neresi", "bilgiler")
    check("sorgu vektörü yoksa dürüstçe SONUÇ YOK", r.startswith("SONUÇ YOK"), r)
    with patch.object(retrieval, "embed_query", lambda q: near):
        r = M.memory_lookup("şehrim neresi", "konusmalar")
    check("konuşma süzgecinde anlam araması yok", "anlamca" not in r, r)

    prof = [e["name"] for e in retrieval.profile_entities()]
    check("profil: ona bağlı bilgi, alışkanlık ve onun bilgisi, insanlar; iş kaydı yok",
          prof[0] == "Eray'ın konumu: Hatay, İskenderun" and set(prof[1:3]) == {"Valorant rank", "Valorant oynama"}
          and "Almyra" in prof and "Masaüstü düzeni" not in prof and prof[-1] == "Eray", str(prof))
    with patch.object(retrieval, "embed_query", lambda q: None), \
            patch.object(retrieval, "schedule_embedding_sync", lambda *a, **k: False):
        ctx = retrieval.format_memory_context("simgeleri düzenler misin masaüstü")
        check("selamlaşma hafıza istemez", retrieval.format_memory_context("selam") == "")
    body = ctx.splitlines()
    at = {k: next((i for i, line in enumerate(body) if line.startswith(f"- {k}")), 99) for k in
          ("Eray'ın konumu", "Valorant rank", "Almyra", "Masaüstü düzeni")}
    check("[HAFIZA] kalıcı bilgilerle başlar, sorunun kaydı ardından",
          max(at["Eray'ın konumu"], at["Valorant rank"], at["Almyra"]) < at["Masaüstü düzeni"] < 99, ctx)
    with patch.object(retrieval, "PROFILE_MAX_CHARS", 60), patch.object(retrieval, "embed_query", lambda q: None), \
            patch.object(retrieval, "schedule_embedding_sync", lambda *a, **k: False):
        small = retrieval.format_memory_context("simgeleri düzenler misin masaüstü")
    check("profil sınırlı; sorunun kaydı yine de girer", "Almyra" not in small and "Masaüstü düzeni" in small, small)


def test_declarations() -> None:
    from core.arac import kayit
    from core.redline import effects
    from core.understanding import capabilities as c

    kayit.topla()
    rf, ml = kayit.get("remember_fact"), kayit.get("memory_lookup")
    check("iki araç kayıtlı, hatasız", rf is not None and ml is not None and not kayit.hatalar(), str(kayit.hatalar()))
    check("remember_fact: yerel_yazma + lucy_kendi", effects.of("remember_fact", {"metin": "x"}) == "yerel_yazma"
          and kayit.olgular("remember_fact").hedef == "lucy_kendi")
    check("memory_lookup: okuma", effects.of("memory_lookup", {"sorgu": "x"}) == "okuma")
    check("yazma yalnız beyin kanalında; okuma kendi yaşam döngüsünde de (alt ajan / görev motoru Lucy'nin belleğine yazamaz)",
          rf.kanallar == frozenset({"beyin"}) and ml.kanallar == frozenset({"beyin", "yasam"}))
    check("1300'lü yuvalar, eski önekten sonra", rf.sira == 1300 and ml.sira == 1310 and rf.grup == "yerlesik")
    y = c.CATALOG["bellek"]
    check("bellek ailesi araç şeridinde, iki el içinde", y.serit == "tool"
          and {"remember_fact", "memory_lookup"} <= set(y.araclar or ()), str(y))
    from tools import memory_hands as M

    calls = []
    with patch.object(M, "remember_fact", lambda m, e="": calls.append(("rf", m, e)) or "BELLEĞE KAYDEDİLDİ"), \
            patch.object(M, "memory_lookup", lambda s, k="hepsi": calls.append(("ml", s, k)) or "SONUÇ YOK"):
        rf.yurut({"metin": "a", "etiket": "b"}, kayit.Baglam())
        ml.yurut({"sorgu": "q"}, kayit.Baglam())
    check("yürütücüler uygulamaya doğru argümanla ulaşır", calls == [("rf", "a", "b"), ("ml", "q", "hepsi")], str(calls))


def main() -> int:
    for fn in (test_remember, test_lookup, test_meaning_and_profile, test_declarations):
        try:
            fn()
        except Exception as exc:  # noqa: BLE001 — a crashing test group is a failure, the others still run
            import traceback

            traceback.print_exc()
            check(f"{fn.__name__} çöktü", False, f"{type(exc).__name__}: {exc}")
    for line in RESULTS:
        print(line)
    print(f"\n{len(RESULTS) - len(FAILS)}/{len(RESULTS)} geçti")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
