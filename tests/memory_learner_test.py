"""Memory learner (2026-12-14 proposal, sections 1/4/5): the model decides what is worth keeping (no keyword gate), every new
record carries validity / the day it was true / confidence in `metadata_json`, private facts are stored only when he asked
and never reach the profile, lapsed records leave the profile (validity, not words), the learner sees the records most like
the message. Fake model responses; a throw-away DB; no network."""
from __future__ import annotations

import json
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

RESULTS: list[str] = []
FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name} {detail}".rstrip()
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


class _Client:
    """Fake model: returns the given JSON and remembers the prompt it was shown."""

    def __init__(self, result):
        self.result, self.calls = result, []
        outer = self

        class _Comp:
            @staticmethod
            def create(**kw):
                outer.calls.append(kw)
                return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(outer.result)))])

        self.chat = SimpleNamespace(completions=_Comp)


def _today():
    return datetime.now().astimezone().date()


def _ent(name, typ="preference", desc="Eray kahveyi şekersiz içer.", **kw):
    d = {"name": name, "type": typ, "description": desc, "validity": "kalici", "valid_on": _today().isoformat(),
         "confidence": 0.9, "private": False, "explicit": False}
    d.update(kw)
    return d


def _setup():
    from memory import knowledge
    tmp = Path(tempfile.mkdtemp()) / "k.db"
    return tmp, patch.object(knowledge, "DB_PATH", tmp)


def _meta(name):
    from memory import knowledge
    with knowledge.connect() as db:
        row = db.execute("SELECT description, metadata_json FROM entities WHERE name = ?", (name,)).fetchone()
    return (row["description"], json.loads(row["metadata_json"])) if row else (None, None)


def _learn(client, message="Kahveyi şekersiz içerim, bunu bil."):
    from memory import learner
    with patch.object(learner, "sync_missing_embeddings", lambda *a, **k: 0), \
         patch.object(learner, "_similar_rows", lambda m, n: []):
        return learner.learn_from_message(message, client=client)


def test_no_keyword_gate_model_decides() -> None:
    from memory import learner
    _, p = _setup()
    with p:
        # a question / chat request used to be skipped by regex; now the model sees it and says nothing to keep
        c = _Client({"entities": [], "relations": [], "archive": [], "delete": []})
        r = _learn(c, "Kuzu napıyo nasıl gidiyor bugün?")
        check("soru da modele gider, model boş döner", len(c.calls) == 1 and r["status"] == "no_new_info", str(r))
        c2 = _Client({"entities": [], "relations": [], "archive": [], "delete": []})
        r = _learn(c2, "ok")
        check("yalnız biçim süzgeci: çok kısa metin modele gitmez", not c2.calls and r["status"] == "skipped_trivial", str(r))
        for name in ("TRIVIAL_MESSAGES", "_LEARN_HINTS", "_CHAT_REQUEST_RE", "_is_trivial_message"):
            check(f"kelime listesi kapısı kalktı: {name}", not hasattr(learner, name))


def test_prompt_wording() -> None:
    from memory.learner import LEARNING_PROMPT, _format_learning_input
    low = LEARNING_PROMPT.casefold()
    check("istem 'HEDEF MESAJ' demez (kayıtlara sızıyordu)", "hedef mesaj" not in low)
    check("istem eski adı anmaz", "jarvis" not in low)
    inp = _format_learning_input("selam", "", [])
    check("girdi başlığı Eray'ın son mesajı", "ERAY'IN SON MESAJI" in inp and "HEDEF" not in inp and "BUGÜN:" in inp, inp)
    for want in ("bir kez geçen ad", "şaka", "küfür", "geliştirme sohbeti", "private", "kalici", "simdilik", "o_gun",
                 "tüm listeleri boş"):
        check(f"istem söylüyor: {want}", want.casefold() in low)


def test_new_record_carries_validity() -> None:
    _, p = _setup()
    with p:
        c = _Client({"entities": [
            _ent("Kahve tercihi"),
            _ent("Yorgunluk", "other", "Eray bugün çok yorgun.", validity="o_gun"),
            _ent("Bilinmeyen ömür", "other", "Eray bir şey söyledi.", validity="alakasiz", confidence="x", valid_on="bozuk"),
            _ent("Gelecek günlü", "other", "Eray yarın bir şey yapacak.", validity="simdilik",
                 valid_on=(_today() + timedelta(days=3)).isoformat()),
            _ent("Emin değil", "other", "Eray belki kediyi sever.", confidence=0.2),
        ], "relations": [], "archive": [], "delete": []})
        r = _learn(c)
        check("kayıtlar yazıldı, kararsız olan yazılmadı", r["status"] == "saved" and r["entities"] == 4, str(r))
        d, m = _meta("Kahve tercihi")
        check("kalıcı kayıt: validity/valid_on/confidence metadata_json'da",
              m["validity"] == "kalici" and m["valid_on"] == _today().isoformat() and m["confidence"] == 0.9
              and m["status"] == "active" and "private" not in m, str(m))
        check("o_gun kaydı", _meta("Yorgunluk")[1]["validity"] == "o_gun")
        m = _meta("Bilinmeyen ömür")[1]
        check("bozuk alanlar: kısa ömürlü varsayılır, bugün, güven yok",
              m["validity"] == "simdilik" and m["valid_on"] == _today().isoformat() and "confidence" not in m, str(m))
        check("gelecekteki gün bugüne çekilir", _meta("Gelecek günlü")[1]["valid_on"] == _today().isoformat())
        check("modelin 'emin değilim' dediği saklanmaz", _meta("Emin değil")[0] is None)
        from memory import knowledge
        with knowledge.connect() as db:
            ex = db.execute("SELECT excerpt FROM entity_sources").fetchone()["excerpt"]
        check("kaynak alıntısı Eray'ın kendi sözü", ex.startswith("Kahveyi şekersiz içerim"), ex)


def test_private_only_when_asked() -> None:
    _, p = _setup()
    with p:
        c = _Client({"entities": [
            _ent("Takviye planı", "health", "Eray bir takviye planı yapıyor.", private=True),
            _ent("Annemin sağlığı", "health", "Annesi ameliyat olacak.", private=True, explicit=True),
        ], "relations": [], "archive": [], "delete": []})
        r = _learn(c, "Annem ameliyat olacak, bunu aklında tut. Bir de takviye kullanıyorum.")
        check("özel + istenmemiş: hiç saklanmaz", _meta("Takviye planı")[0] is None, str(r))
        d, m = _meta("Annemin sağlığı")
        check("özel + 'hatırla' dendi: saklanır, private işaretli", m and m["private"] is True, str(m))
        c2 = _Client({"entities": [_ent("Annemin sağlığı", "health", "Annesi iyileşti.", private=False)],
                      "relations": [], "archive": [], "delete": []})
        _learn(c2, "Annem iyileşti artık, çok şükür.")
        check("bir kez özel olan kayıt güncellemeyle açığa çıkmaz", _meta("Annemin sağlığı")[1]["private"] is True)
        check("güncel açıklama yazıldı", _meta("Annemin sağlığı")[0] == "Annesi iyileşti.")


def test_profile_excludes_private_and_lapsed() -> None:
    from memory import knowledge, retrieval as R
    _, p = _setup()
    with p:
        knowledge.initialize_knowledge()
        today = _today()
        old = (today - timedelta(days=30)).isoformat()
        week = (today - timedelta(days=3)).isoformat()
        yday = (today - timedelta(days=1)).isoformat()
        ids = {}
        ids["eray"] = knowledge.upsert_entity("Eray", "person", "Ana kullanıcı.")
        ids["lasting"] = knowledge.upsert_entity("Annesi", "person", "Eray'ın annesi.",
                                                 extra_meta={"validity": "kalici", "valid_on": old})
        ids["oldrow"] = knowledge.upsert_entity("Eski satır", "person", "Doğrulamasız eski kayıt.")   # no validity field
        ids["priv"] = knowledge.upsert_entity("Gizli", "person", "Özel kişi.", extra_meta={"validity": "kalici", "private": True})
        ids["now_ok"] = knowledge.upsert_entity("Bu hafta", "habit", "Bu hafta bir oyun.",
                                                extra_meta={"validity": "simdilik", "valid_on": week})
        ids["now_old"] = knowledge.upsert_entity("Eski rank", "habit", "Gold 1.",
                                                 extra_meta={"validity": "simdilik", "valid_on": old})
        ids["day_old"] = knowledge.upsert_entity("Dünkü yorgunluk", "person", "Dün yorgundu.",
                                                 extra_meta={"validity": "o_gun", "valid_on": yday})
        ids["day_today"] = knowledge.upsert_entity("Bugünkü plan", "person", "Bugün şunu yapıyor.",
                                                   extra_meta={"validity": "o_gun", "valid_on": today.isoformat()})
        names = {e["name"] for e in R.profile_entities()}
        check("kalıcı + doğrulamasız eski satır + bu hafta + bugün profilde",
              {"Annesi", "Eski satır", "Bu hafta", "Bugünkü plan", "Eray"} <= names, str(names))
        check("özel kayıt profilde yok", "Gizli" not in names)
        check("süresi dolan 'şimdilik' (ufkundan eski) profilde yok", "Eski rank" not in names)
        check("dünün 'o_gun' kaydı profilde yok", "Dünkü yorgunluk" not in names)
        card = R.profile_card()
        check("Eray kartı da aynı süzgeçten geçer", "Gizli" not in card and "Eski rank" not in card
              and "Dünkü yorgunluk" not in card and "Annesi" in card, card)
        # the record is not deleted: retrieval by relevance still finds it, with its note
        with patch.object(R, "embed_query", lambda q: None), patch.object(R, "schedule_embedding_sync", lambda *a, **k: False):
            got = R.retrieve_memory("dünkü yorgunluk neydi")["entities"]
            txt = R.format_memory_context("dünkü yorgunluk neydi")
        check("kayıt silinmedi: sorulursa bulunur", any(e["name"] == "Dünkü yorgunluk" for e in got))
        check("geçici kayıt satırında 'yalnız o günün bilgisi' yazar", "yalnız o günün bilgisi" in txt, txt)
        # the lapse rule itself, with an explicit clock
        meta = {"validity": "simdilik", "valid_on": week}
        check("ufuk: simdilik 3 gün önce geçerli, 40 gün sonra değil",
              not knowledge.validity_lapsed(meta, today=today)
              and knowledge.validity_lapsed(meta, today=today + timedelta(days=40)))
        check("bilinmeyen ömür asla düşmez", not knowledge.validity_lapsed({}, "2020-01-01 00:00:00", today=today))
        check("valid_on yoksa yazıldığı gün sayılır",
              knowledge.validity_lapsed({"validity": "o_gun"}, "2020-01-01 00:00:00", today=today))


def test_learner_sees_similar_records() -> None:
    from memory import knowledge, learner
    _, p = _setup()
    with p:
        knowledge.initialize_knowledge()
        old_id = knowledge.upsert_entity("Kuzu", "relationship", "Eray'ın Lucy'ye hitabı.")
        for i in range(12):   # newer records push "Kuzu" out of the newest 10
            knowledge.upsert_entity(f"Dolgu {i}", "other", f"Alakasız kayıt {i}.")
        with knowledge.connect() as db:
            db.execute("UPDATE entities SET updated_at = '2026-01-01 00:00:00' WHERE id = ?", (old_id,))
        _, _, text_newest = learner._load_existing_entities("", 10, 0)
        check("yalnız en yeniler: eski 'Kuzu' görünmez", "Kuzu" not in text_newest.replace("Dolgu", ""))
        similar = [{"id": old_id, "name": "Kuzu", "entity_type": "relationship", "description": "Eray'ın Lucy'ye hitabı.",
                    "metadata_json": json.dumps({"status": "active", "validity": "kalici"})}]
        with patch.object(learner, "_similar_rows", lambda m, n: similar):
            emap, etypes, text = learner._load_existing_entities("Sana Kuzu diyeceğim", 10, 30)
        check("mesaja en yakın kayıt da gösterilir (ikiz açılmasın)", "- Kuzu [relationship, active, kalici]" in text
              and emap.get("kuzu") == old_id and etypes.get("kuzu") == "relationship", text)
        check("en yeniler de duruyor", "Dolgu 11" in text)
        # the same record updated, not twinned
        c = _Client({"entities": [_ent("Kuzu", "relationship", "Eray Lucy'ye Kuzu diye hitap eder.")], "relations": [],
                     "archive": [], "delete": []})
        with patch.object(learner, "sync_missing_embeddings", lambda *a, **k: 0), \
             patch.object(learner, "_similar_rows", lambda m, n: similar):
            learner.learn_from_message("Sana yine Kuzu diyeceğim", client=c)
        with knowledge.connect() as db:
            n = db.execute("SELECT COUNT(*) FROM entities WHERE name = 'Kuzu' COLLATE NOCASE").fetchone()[0]
        shown = c.calls[0]["messages"][1]["content"]
        check("model eski kaydı gördü, tek kayıt güncellendi", n == 1 and "- Kuzu [relationship" in shown, shown[:300])
        check("tarih ve geçerlilik güncellendi", _meta("Kuzu")[1]["validity"] == "kalici")


def main() -> int:
    for fn in (test_no_keyword_gate_model_decides, test_prompt_wording, test_new_record_carries_validity,
               test_private_only_when_asked, test_profile_excludes_private_and_lapsed, test_learner_sees_similar_records):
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
    print(f"\nBELLEK ÖĞRENİCİ TESTLERİ GEÇTİ ({len(RESULTS)}/{len(RESULTS)}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
