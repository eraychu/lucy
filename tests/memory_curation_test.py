"""Eray's memory page (`memory/curation.py`, `core/api_memory.py`, `forget_memory`): list / search / edit / delete / undo
over every store, the caches that could keep saying a deleted memory (recall, the hatiralar line, session context,
skills, impressions), Lucy's plain fact about it, the token guard and the bounds on external input.
Temp DB, temp rapport file, no network (embeddings patched)."""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

_TMP = Path(tempfile.mkdtemp(prefix="jarvis_test_curation_"))
os.environ["JARVIS_DB_PATH"] = str(_TMP / "jarvis.db")
os.environ["JARVIS_RAPPORT_FILE"] = str(_TMP / "rapport.json")
os.environ["JARVIS_LOG_DIR"] = os.environ.get("JARVIS_LOG_DIR") or str(_TMP / "logs")
os.environ["JARVIS_API_TOKEN"] = "tok-curation-test-0123456789"

import numpy as np  # noqa: E402

from core.mind import rapport  # noqa: E402
from memory import curation, hatiralar, knowledge, retrieval, sessions, skills  # noqa: E402

FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    print(f"[{'PASS' if cond else 'FAIL'}] {name} {'' if cond else detail}".rstrip())
    if not cond:
        FAILS.append(name)


def _vec(seed: float) -> np.ndarray:
    v = np.zeros(retrieval.EMBED_DIM, dtype=np.float32)
    v[0], v[1] = 1.0, seed
    return v / np.linalg.norm(v)


def _seed() -> dict:
    knowledge.initialize_knowledge()
    ids = {}
    ids["anne"] = knowledge.upsert_entity("annemin doğum günü", "note", "Annemin doğum günü 14 Mart.")
    ids["eray"] = knowledge.upsert_entity("Eray", "person", "Eray yazılım geliştiriyor.")
    knowledge.add_relation(ids["anne"], ids["eray"], "ilgili")
    sid = knowledge.add_source("remember_fact", "Annemin doğum günü", "h1")
    knowledge.link_entity_source(ids["anne"], sid, "Annemin doğum günü 14 Mart.")
    with knowledge.connect() as db:
        db.execute("INSERT INTO entity_embeddings (entity_id, model, dim, text_hash, vector) VALUES (?,?,?,?,?)",
                   (ids["anne"], retrieval.EMBED_MODEL, retrieval.EMBED_DIM, "x", _vec(0.1).tobytes()))
    sessions.initialize_sessions()
    with knowledge.connect() as db:
        db.execute("INSERT INTO session_summaries (from_msg_id, to_msg_id, summary) VALUES (1, 9, 'Dün Python projesini konuştuk.')")
        db.execute("INSERT INTO session_summaries (from_msg_id, to_msg_id, summary) VALUES (10, 20, 'Müzik zevkinden söz ettik.')")
    ids["hatira"] = hatiralar.add("Eray ile ilk ortak filmimizi izledik", ["film: Interstellar"], {"sevinc": 0.7}, 0.6,
                                  "tanima:test", "ev1:1")
    ids["skill"] = skills.save_skill("müzik aç", "müzik aç dediğinde", ["open_target", "media_control"], _vec(0.3))
    ids["izlenim"] = rapport.note_impression("Oyun oynarken laf atınca sinirleniyor", "yorum", "azalt", 0.8, "oyun",
                                             "e1:1 | gözlem").id
    return ids


def test_list_search() -> dict:
    ids = _seed()
    res = curation.list_items()
    kinds = {i["kind"] for i in res["items"]}
    check("all five kinds are listed", kinds == set(curation.KINDS), str(kinds))
    check("counts per kind", res["counts"]["bilgi"] == 2 and res["counts"]["ozet"] == 2 and res["counts"]["hatira"] == 1,
          str(res["counts"]))
    anne = next(i for i in res["items"] if i["kind"] == "bilgi" and i["id"] == str(ids["anne"]))
    check("item carries date, source and type", anne["at"] > 0 and anne["source"] == "kendi aklında tuttu"
          and anne["type"] == "note" and anne["editable"], str(anne))
    check("search folds Turkish letters (dogum -> doğum)", [i["id"] for i in curation.list_items(query="dogum gunu")["items"]
                                                            if i["kind"] == "bilgi"] == [str(ids["anne"])])
    check("search needs every word", curation.list_items(query="dogum zebra")["total"] == 0)
    check("one kind only", {i["kind"] for i in curation.list_items(kind="ozet")["items"]} == {"ozet"})
    try:
        curation.list_items(kind="nope")
        check("unknown kind refused", False)
    except curation.CurationError:
        check("unknown kind refused", True)
    check("skills are listed but not editable", next(i for i in res["items"] if i["kind"] == "beceri")["editable"] is False)
    return ids


def test_delete_entity(ids: dict) -> None:
    from tools import memory_hands

    q = "annemin doğum günü ne zamandı"
    with patch.object(retrieval, "embed_query", lambda x: None), \
         patch.object(retrieval, "schedule_embedding_sync", lambda *a, **k: False):
        before = retrieval.format_memory_context(q)
        check("recall finds it before", "14 Mart" in before, before[:80])
        out = memory_hands.memory_lookup("doğum günü", "bilgiler")
        check("memory_lookup finds it before", "14 Mart" in out)
        r = curation.delete("bilgi", ids["anne"])
        after = retrieval.format_memory_context(q)
        check("recall no longer returns it (prompt builder)", "14 Mart" not in after, after[:200])
        check("memory_lookup no longer returns it", "14 Mart" not in memory_hands.memory_lookup("doğum günü", "bilgiler"))
        with knowledge.connect() as db:
            n = [db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in
                 ("entities", "relations", "entity_sources", "entity_embeddings")]
        check("entity, relation, source link and embedding are gone", n[0] == 1 and n[1] == 0 and n[2] == 0 and n[3] == 0, str(n))
        mat_ids, _m = retrieval._embedding_matrix(knowledge.connect())
        check("embedding matrix no longer holds it", ids["anne"] not in mat_ids)
        check("not listed", curation.get_item("bilgi", ids["anne"]) is None)
        check("delete is logged and undoable", any(c["change"] == r["change"] and c["can_undo"] for c in curation.changes()))
        curation.undo(r["change"])
        check("undo brings it back with the same id", curation.get_item("bilgi", ids["anne"]) is not None)
        back = retrieval.format_memory_context(q)
        check("recall finds it again after undo", "14 Mart" in back)
        with knowledge.connect() as db:
            n = [db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in
                 ("relations", "entity_sources", "entity_embeddings")]
        check("relation, source link and embedding restored", n == [1, 1, 1], str(n))
        try:
            curation.undo(r["change"])
            check("a change is undone only once", False)
        except curation.CurationError:
            check("a change is undone only once", True)


def test_edit_entity(ids: dict) -> None:
    q = "annemin doğum günü ne zamandı"
    with patch.object(retrieval, "embed_query", lambda x: None), \
         patch.object(retrieval, "schedule_embedding_sync", lambda *a, **k: False):
        retrieval.format_memory_context(q)   # primes the text memo
        r = curation.edit("bilgi", ids["anne"], "Annemin doğum günü 15 Mart.")
        after = retrieval.format_memory_context(q)
        check("corrected text is what recall says", "15 Mart" in after and "14 Mart." not in after.split("önceki kayıt")[0],
              after[:250])
        with knowledge.connect() as db:
            emb = db.execute("SELECT COUNT(*) FROM entity_embeddings WHERE entity_id=?", (ids["anne"],)).fetchone()[0]
        check("stale embedding dropped (re-embedded by the next sync)", emb == 0)
        check("edit is logged with the new text", any(c["change"] == r["change"] and c["text"].startswith("Annemin doğum günü 15")
                                                       for c in curation.changes()))
        curation.undo(r["change"])
        check("undo of an edit restores the old text", "14 Mart" in curation.get_item("bilgi", ids["anne"])["text"])
        for bad in ("", "   ", "x" * 5000):
            try:
                curation.edit("bilgi", ids["anne"], bad)
                check("empty / oversized text refused", False)
            except curation.CurationError:
                check("empty / oversized text refused: " + str(len(bad)), True)
        try:
            curation.edit("beceri", 1, "x")
            check("skills cannot be edited", False)
        except curation.CurationError:
            check("skills cannot be edited", True)


def test_summaries(ids: dict) -> None:
    ctx0 = sessions.format_session_context(5)
    check("summaries reach the prompt", "Python projesini" in ctx0)
    sid = next(i["id"] for i in curation.list_items(kind="ozet")["items"] if "Python" in i["text"])
    with knowledge.connect() as db:
        covered = db.execute("SELECT MAX(to_msg_id) FROM session_summaries").fetchone()[0]
    r = curation.delete("ozet", sid)
    check("deleted summary is not in the session context", "Python projesini" not in sessions.format_session_context(5))
    check("deleted summary is not found by memory_lookup", __import__("tools.memory_hands", fromlist=["x"])
          .memory_lookup("Python projesini", "ozetler").startswith("SONUÇ YOK"))
    with knowledge.connect() as db:
        rows = db.execute("SELECT COUNT(*), MAX(to_msg_id) FROM session_summaries").fetchone()
    check("the row stays (the summarizer's coverage mark does not move)", tuple(rows) == (2, covered), str(tuple(rows)))
    curation.undo(r["change"])
    check("undo restores the summary", "Python projesini" in sessions.format_session_context(5))
    r2 = curation.edit("ozet", sid, "Python projesi hakkında kısa konuştuk.")
    check("edited summary reaches the prompt", "kısa konuştuk" in sessions.format_session_context(5))
    curation.undo(r2["change"])


def test_hatira(ids: dict) -> None:
    line0 = hatiralar.prompt_section()
    check("memory line carries it (cache primed)", "Interstellar" in line0 or "ortak filmimizi" in line0, line0)
    r = curation.delete("hatira", ids["hatira"])
    check("deleted memory is gone from the cached prompt line at once", "ortak filmimizi" not in hatiralar.prompt_section())
    check("the same evidence does not write it again", hatiralar.add("Aynı anı yeniden", [], {}, 0.5, "tanima:test", "ev1:1") == "")
    curation.undo(r["change"])
    check("undo puts it back (line returns)", "ortak filmimizi" in hatiralar.prompt_section())
    check("after undo the evidence is not blocked", hatiralar.add("Aynı anı", [], {}, 0.5, "tanima:test", "ev1:1") == ids["hatira"])
    r2 = curation.edit("hatira", ids["hatira"], "İlk ortak filmimizi birlikte izledik")
    check("edited memory shows in the line", "birlikte izledik" in hatiralar.prompt_section())
    curation.undo(r2["change"])


def test_rapport_and_skills(ids: dict) -> None:
    check("impression is in her prompt line", "laf atınca" in rapport.prompt_line())
    r = curation.delete("izlenim", ids["izlenim"])
    check("withdrawn impression is gone from her prompt line", "laf atınca" not in rapport.prompt_line())
    curation.undo(r["change"])
    check("undo: impression is back", "laf atınca" in rapport.prompt_line())
    r2 = curation.edit("izlenim", ids["izlenim"], "Oyun sırasında sessizliği seviyor")
    check("edited impression", "sessizliği" in rapport.prompt_line() and "laf atınca" not in rapport.prompt_line())
    curation.undo(r2["change"])
    check("silme (judge) facts are never listed", all(i["id"] != "" for i in curation.list_items(kind="izlenim")["items"]))
    q = _vec(0.3)
    check("skill is retrieved by meaning", skills.retrieve_relevant_skills("x", query_vec=q))
    r3 = curation.delete("beceri", ids["skill"])
    check("deleted skill is no longer retrieved", not skills.retrieve_relevant_skills("x", query_vec=q))
    curation.undo(r3["change"])
    check("undo: skill retrieved again", skills.retrieve_relevant_skills("x", query_vec=q))


def test_lucy_knows(ids: dict) -> None:
    with knowledge.connect() as db:
        db.execute("DELETE FROM memory_curation")
    check("empty log: no line", curation.prompt_line() == "")
    r = curation.delete("bilgi", ids["anne"])
    line = curation.prompt_line()
    check("Eray's deletion is a plain fact in her block", "Eray belleğini" in line and "sildi" in line, line)
    check("the deleted content is NOT repeated (only the topic label)", "14 Mart" not in line, line)
    curation.undo(r["change"])
    check("an undone change is not stated", curation.prompt_line() == "", curation.prompt_line())
    curation.edit("bilgi", ids["anne"], "Annemin doğum günü 16 Mart.")
    check("a correction states the new text", "16 Mart" in curation.prompt_line() and "düzeltti" in curation.prompt_line())
    curation.delete("bilgi", ids["anne"], actor="lucy")
    check("her own forgets are not 'Eray changed it'", "sildi" not in curation.prompt_line(), curation.prompt_line())
    from core.nervous_system import consciousness

    check("the consciousness block hook exists", "curation.prompt_line" in (ROOT / "core/nervous_system/consciousness.py").read_text(encoding="utf-8"))
    del consciousness


def test_forget_memory_tool(ids: dict) -> None:
    from tools import memory_hands as M

    kid = knowledge.upsert_entity("kahve tercihi", "preference", "Eray kahveyi şekersiz içer.")
    out = M.forget_memory(sorgu="kahve")
    check("a description only LISTS candidates (nothing deleted)", "HİÇBİR ŞEY UNUTULMADI" in out and f"bilgi #{kid}" in out
          and curation.get_item("bilgi", kid) is not None, out)
    check("no hit = SONUÇ YOK", M.forget_memory(sorgu="zebra yok böyle").startswith("SONUÇ YOK"))
    check("number without type refused", M.forget_memory(numara=str(kid)).startswith("HATA"))
    check("unknown type refused", M.forget_memory(tur="x", numara="1").startswith("HATA"))
    check("missing record is not 'forgotten'", M.forget_memory(tur="bilgi", numara="99999").startswith("SONUÇ YOK"))
    out = M.forget_memory(tur="bilgi", numara=str(kid))
    check("verified forget", out.startswith("UNUTULDU (doğrulandı)") and curation.get_item("bilgi", kid) is None, out)
    check("it is logged as hers and is undoable from the page", any(c["actor"] == "lucy" and c["can_undo"] for c in curation.changes()))
    eray = next(i["id"] for i in curation.list_items(kind="bilgi")["items"] if i["title"] == "Eray")
    check("the main 'Eray' record is protected from her hand", M.forget_memory(tur="bilgi", numara=eray).startswith("UNUTMA HATASI")
          and curation.get_item("bilgi", eray) is not None)
    from core.arac import kayit

    a = kayit.get("forget_memory")
    check("declared: reversible write into her own store, family bellek, brain channel only",
          a is not None and a.etki == "yerel_yazma" and a.olgular.hedef == "lucy_kendi" and "bellek" in a.aileler
          and a.kanallar == frozenset({"beyin"}))
    check("forget_all_memory stays the irreversible class", kayit.get("forget_all_memory").etki == "bellek_silme")
    check("executor reaches the implementation", a.yurut({"tur": "bilgi", "numara": "99999"}, None).startswith("SONUÇ YOK"))


def test_router() -> None:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from core import api_memory

    app = FastAPI()
    app.include_router(api_memory.router)
    tok = {"x-jarvis-token": os.environ["JARVIS_API_TOKEN"]}
    c = TestClient(app)   # "testclient" is a local host: local must not be enough
    for method, path in (("get", "/api/admin/memory"), ("get", "/api/admin/memory/changes"),
                         ("post", "/api/admin/memory/delete"), ("post", "/api/admin/memory/edit"),
                         ("post", "/api/admin/memory/undo")):
        r = getattr(c, method)(path) if method == "get" else getattr(c, method)(path, json={})
        check(f"no token -> 401 ({method} {path})", r.status_code == 401, str(r.status_code))
    check("wrong token -> 401", c.get("/api/admin/memory", headers={"x-jarvis-token": "nope"}).status_code == 401)
    check("a token in the query string works too", c.get("/api/admin/memory?token=" + tok["x-jarvis-token"]).status_code == 200)
    check("the page shell needs no token and holds no data", c.get("/memory").status_code == 200
          and "Lucy'nin hatırladıkları" in c.get("/memory").text and "14 Mart" not in c.get("/memory").text)
    r = c.get("/api/admin/memory", headers=tok)
    body = r.json()
    check("list with token", r.status_code == 200 and body["ok"] and body["kinds"] and body["total"] >= 1)
    check("search through the API", c.get("/api/admin/memory", params={"q": "muzik"}, headers=tok).json()["total"] >= 1)
    check("unknown kind -> 400", c.get("/api/admin/memory?kind=zz", headers=tok).status_code == 400)
    check("limit is clamped", c.get("/api/admin/memory?limit=100000", headers=tok).status_code == 200)
    check("long query is cut, not an error", c.get("/api/admin/memory", params={"q": "a" * 5000}, headers=tok).status_code == 200)
    item = next(i for i in body["items"] if i["kind"] == "bilgi" and i["title"] == "Eray")
    check("bad id -> 400", c.post("/api/admin/memory/delete", json={"kind": "bilgi", "id": "1;DROP TABLE x"}, headers=tok).status_code == 400)
    check("bad kind -> 400", c.post("/api/admin/memory/delete", json={"kind": "x", "id": "1"}, headers=tok).status_code == 400)
    check("non-object body -> 400", c.post("/api/admin/memory/delete", content=b"[1,2]", headers=tok).status_code == 400)
    check("garbage body -> 400", c.post("/api/admin/memory/edit", content=b"\xff\xfe{", headers=tok).status_code == 400)
    big = c.post("/api/admin/memory/edit", content=json.dumps({"kind": "bilgi", "id": item["id"], "text": "x" * 40000}).encode(),
                 headers={**tok, "content-type": "application/json"})
    check("oversized body refused", big.status_code == 400, str(big.status_code))
    r = c.post("/api/admin/memory/edit", json={"kind": "bilgi", "id": item["id"], "text": "Eray yazılım ve müzik yapıyor."}, headers=tok)
    check("edit through the API", r.status_code == 200 and r.json()["ok"], r.text)
    chg = r.json()["change"]
    check("the correction is stored", "müzik yapıyor" in curation.get_item("bilgi", item["id"])["text"])
    r = c.post("/api/admin/memory/undo", json={"change": chg}, headers=tok)
    check("undo through the API", r.status_code == 200 and "müzik yapıyor" not in curation.get_item("bilgi", item["id"])["text"])
    check("undo twice -> 409", c.post("/api/admin/memory/undo", json={"change": chg}, headers=tok).status_code == 409)
    check("undo with a non-number -> 400", c.post("/api/admin/memory/undo", json={"change": "abc"}, headers=tok).status_code == 400)
    r = c.post("/api/admin/memory/delete", json={"kind": "ozet", "id": 999999}, headers=tok)
    check("missing record -> 409 with a plain message", r.status_code == 409 and "Böyle bir kayıt yok" in r.json()["detail"])
    ch = c.get("/api/admin/memory/changes", headers=tok).json()
    check("changes list", ch["ok"] and len(ch["changes"]) >= 1 and "before_json" not in json.dumps(ch))
    # the real server wires the same router behind its own Host / Origin guard
    import server

    real = TestClient(server.app)
    check("server serves the page", real.get("/memory").status_code == 200)
    check("server: no token -> refused", real.get("/api/admin/memory").status_code == 401)
    check("server: token works", real.get("/api/admin/memory", headers=tok).status_code == 200)


def test_forget_all_wipes_log() -> None:
    from memory import retention

    check("forget_all_memory also wipes the curation snapshots", "memory_curation" in retention.FORGET_TABLES)


def main() -> int:
    ids = test_list_search()
    test_delete_entity(ids)
    test_edit_entity(ids)
    test_summaries(ids)
    test_hatira(ids)
    test_rapport_and_skills(ids)
    test_lucy_knows(ids)
    test_forget_memory_tool(ids)
    test_router()
    test_forget_all_wipes_log()
    print(f"\n{'FAIL: ' + str(len(FAILS)) if FAILS else 'ALL PASS'}")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
