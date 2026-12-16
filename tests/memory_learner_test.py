"""Memory writer (redesign 2026-12-15): the model decides per candidate what kind of thing it is; code writes only the
lasting kinds (kalici / tercih / olay / durum), checks that the evidence is his own words, merges into an existing record
(by the number it was shown, or by the same name in any type), gives a `durum` a horizon that lapses on its own, writes
her name as Lucy, never writes back what Eray withdrew, and deletes only through the reversible curation log. Private
facts only when he asked; lapsed records leave the profile. Fake model responses; a throw-away DB; no network."""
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


def _cand(name, kind="tercih", text="Eray kahveyi şekersiz içer.", evidence="Kahveyi şekersiz içerim", typ=None, **kw):
    d = {"kind": kind, "name": name, "type": typ or ("preference" if kind == "tercih" else "other"), "text": text,
         "evidence": evidence, "update_id": None, "date": _today().isoformat(), "confidence": 0.9,
         "private": False, "explicit": False}
    d.update(kw)
    return d


def _result(*cands, relations=(), archive=(), delete=()):
    return {"candidates": list(cands), "relations": list(relations), "archive": list(archive), "delete": list(delete)}


def _setup():
    from memory import knowledge
    tmp = Path(tempfile.mkdtemp()) / "k.db"
    return tmp, patch.object(knowledge, "DB_PATH", tmp)


def _meta(name):
    from memory import knowledge
    with knowledge.connect() as db:
        row = db.execute("SELECT description, metadata_json FROM entities WHERE name = ?", (name,)).fetchone()
    return (row["description"], json.loads(row["metadata_json"])) if row else (None, None)


def _count():
    from memory import knowledge
    with knowledge.connect() as db:
        return db.execute("SELECT COUNT(*) FROM entities").fetchone()[0]


def _learn(client, message="Kahveyi şekersiz içerim, bunu bil.", similar=None, **kw):
    from memory import learner
    with patch.object(learner, "sync_missing_embeddings", lambda *a, **k: 0), \
         patch.object(learner, "_similar_rows", lambda m, n: similar or []):
        return learner.learn_from_message(message, client=client, **kw)


def test_no_keyword_gate_model_decides() -> None:
    from memory import learner
    _, p = _setup()
    with p:
        c = _Client(_result())
        r = _learn(c, "Kuzu napıyo nasıl gidiyor bugün?")
        check("soru da modele gider, model boş döner", len(c.calls) == 1 and r["status"] == "no_new_info", str(r))
        c2 = _Client(_result())
        r = _learn(c2, "ok")
        check("yalnız biçim süzgeci: çok kısa metin modele gitmez", not c2.calls and r["status"] == "skipped_trivial", str(r))
        for name in ("TRIVIAL_MESSAGES", "_LEARN_HINTS", "_CHAT_REQUEST_RE", "_is_trivial_message"):
            check(f"kelime listesi kapısı kalktı: {name}", not hasattr(learner, name))


def test_prompt_wording() -> None:
    from memory.learner import LEARNING_PROMPT, _format_learning_input
    low = LEARNING_PROMPT.casefold()
    check("istem 'HEDEF MESAJ' demez (kayıtlara sızıyordu)", "hedef mesaj" not in low)
    check("istem eski adı anmaz", "jarvis" not in low)
    inp = _format_learning_input("selam", "", [], withdrawn_text="- Eski: x")
    check("girdi başlığı Eray'ın son mesajı", "ERAY'IN SON MESAJI" in inp and "HEDEF" not in inp and "BUGÜN:" in inp, inp)
    check("Eray'ın çıkardıkları girdide", "ERAY'IN ÇIKARDIĞI KAYITLAR" in inp and "- Eski: x" in inp)
    for want in ('"kalici"', '"tercih"', '"olay"', '"durum"', '"an"', '"is"', '"gelistirme"', '"onemsiz"', "update_id",
                 "evidence", "until", "yanlış duyulmuş", "tek bir rica, sitem", "private", "lucy"):
        check(f"istem söylüyor: {want}", want.casefold() in low)


def test_kinds_decide_what_is_written() -> None:
    _, p = _setup()
    with p:
        c = _Client(_result(
            _cand("Kahve tercihi"),
            _cand("Küfür", kind="an"),
            _cand("Ses kalitesi", kind="gelistirme"),
            _cand("Şarkı aç", kind="is"),
            _cand("Prizde", kind="onemsiz"),
            _cand("Tuhaf", kind="belki"),
        ))
        r = _learn(c)
        check("yalnız kalıcı türler yazılır", r["status"] == "saved" and r["entities"] == 1 and _count() == 1, str(r))
        kinds = sorted(d["kind"] for d in r["dropped"])
        check("bırakılanlar türüyle raporlanır", kinds == sorted(["an", "gelistirme", "is", "onemsiz", "tür yok"]), str(kinds))
        d, m = _meta("Kahve tercihi")
        check("kalıcı kayıt: kind/validity/valid_on/confidence/evidence",
              m["kind"] == "tercih" and m["validity"] == "kalici" and m["valid_on"] == _today().isoformat()
              and m["confidence"] == 0.9 and m["evidence"][0]["text"] == "Kahveyi şekersiz içerim"
              and m["status"] == "active" and "private" not in m and "until" not in m, str(m))
        from memory import knowledge
        with knowledge.connect() as db:
            ex = db.execute("SELECT excerpt FROM entity_sources").fetchone()["excerpt"]
        check("kaynak alıntısı Eray'ın kendi sözü", ex.startswith("Kahveyi şekersiz içerim"), ex)


def test_evidence_must_be_his_words() -> None:
    _, p = _setup()
    with p:
        c = _Client(_result(
            _cand("Uydurma", evidence="Ben İzmir'de doğdum"),
            _cand("Kanıtsız", evidence=""),
            _cand("Biraz farklı yazım", evidence="kahveyi  ŞEKERSİZ içerim!"),
            _cand("Emin değil", confidence=0.2),
        ))
        r = _learn(c)
        check("onun sözünde olmayan alıntı yazılmaz", _meta("Uydurma")[0] is None, str(r["dropped"]))
        check("alıntısız aday yazılmaz", _meta("Kanıtsız")[0] is None)
        check("büyük/küçük harf ve noktalama farkı sorun değil", _meta("Biraz farklı yazım")[0] is not None)
        check("modelin 'emin değilim' dediği yazılmaz", _meta("Emin değil")[0] is None)


def test_quote_boundaries_and_sources() -> None:
    from memory import knowledge
    _, p = _setup()
    with p:
        msg = "Vali ile değil, Ece ile çalışırım. Takviye kullanıyorum. Kahveyi, şekersiz içerim."
        c = _Client(_result(
            _cand("Parça", evidence="Ali"),
            _cand("Eksik olumsuzluk", evidence="Vali ile çalışırım"),
            _cand("Sıra", evidence="Ece çalışırım ile"),
            _cand("İsim değişikliği", evidence="Deniz ile çalışırım"),
            _cand("Özel", evidence="Takviye kullanıyorum", private=True),
            _cand("Kahve", evidence="KAHVEYİ şekersiz içerim!"),
            _cand("İş arkadaşı", kind="kalici", text="Eray Ece ile çalışır.", evidence="Ece ile çalışırım"),
        ))
        r = _learn(c, msg)
        check("alıntı tek parça, tam sözcüklerle ve aynı sırada olmalı",
              [rec["name"] for rec in r["records"]] == ["Kahve", "İş arkadaşı"], str(r))
        check("kanıt modelin yazımı yerine gerçek alıntıyı korur",
              _meta("Kahve")[1]["evidence"][0]["text"] == "Kahveyi, şekersiz içerim")
        with knowledge.connect() as db:
            rows = db.execute("SELECT e.name, s.title, es.excerpt FROM entity_sources es "
                              "JOIN sources s ON s.id = es.source_id JOIN entities e ON e.id = es.entity_id").fetchall()
        check("ortak kaynak başlığı elenen bilgiyi saklamaz", all("Takviye" not in row["title"] for row in rows))
        check("her kaydın kaynağında yalnız o kaydın sözü var", {row["name"]: row["excerpt"] for row in rows}
              == {"Kahve": "Kahveyi, şekersiz içerim", "İş arkadaşı": "Ece ile çalışırım"})
        check("kaynağın metni daraltılsa da aynı mesaj bir daha işlenmez", _learn(c, msg)["status"] == "already_saved")


def test_relation_evidence() -> None:
    from memory import knowledge
    _, p = _setup()
    with p:
        knowledge.initialize_knowledge()
        knowledge.upsert_entity("Eray", "person", "Ana kullanıcı.")
        knowledge.upsert_entity("Ece", "person", "Ece.")
        relation = {"source": "Eray", "target": "Ece", "type": "arkadaş"}
        c = _Client(_result(relations=[relation, dict(relation, evidence="Ece arkadaşım")]))
        r = _learn(c, "Ece sınıf arkadaşım değilmiş.")
        check("kanıtsız ilişki kalıcı olamaz", r["status"] == "no_new_info" and not knowledge.get_graph()["edges"], str(r))
        r = _learn(c, "Ece arkadaşım, evet.")
        check("alıntıyla desteklenen ilişki ayrı yazılabilir", r["relations"] == 1 and len(knowledge.get_graph()["edges"]) == 1)


def test_text_shape() -> None:
    _, p = _setup()
    with p:
        c = _Client(_result(
            _cand("JARVIS'e hitap", kind="kalici", text="Eray JARVIS'e ve Luci'ye kuzum der; Jarvis klasörü ayrı."),
            _cand("Artefakt", kind="kalici", text="Eray hedef mesajda bir monitörden söz etti."),
            _cand("Eray", kind="kalici", text="Eray bir şey."),
            _cand("Adı", kind="tercih", text="Lucy kendini Lucy diye tanıtır, JARVIS diye değil."),
            _cand("Altyazı", kind="tercih", text="Eray'ın mesajında 'altyazı MK' çıkarsa Lucy bunu dikkate almaz."),
        ))
        _learn(c)
        check("metin Lucy'yi zaten anıyorsa eski ad konu olarak kalır",
              _meta("Adı")[0] == "Lucy kendini Lucy diye tanıtır, JARVIS diye değil.", str(_meta("Adı")[0]))
        check("'onun mesajları' konu olabilir (yalnız çıkarıcının kendi çerçevesi yasak)", _meta("Altyazı")[0] is not None)
        d, _ = _meta("Lucy'ye hitap")
        check("eski adlar Lucy olur, ek uyar; klasör adı kalır",
              d == "Eray Lucy'ye ve Lucy'ye kuzum der; Jarvis klasörü ayrı.", str(d))
        check("mesaja gönderen metin yazılmaz", _meta("Artefakt")[0] is None)
        check("Eray kaydı yazıcı tarafından yeniden yazılmaz", _meta("Eray")[0] is None)


def test_durum_has_a_horizon() -> None:
    from memory import knowledge
    _, p = _setup()
    with p:
        today = _today()
        c = _Client(_result(
            _cand("Bugünkü yer", kind="durum", text="Eray bugün bir arkadaşının evinde.", until=today.isoformat()),
            _cand("Sınav haftası", kind="durum", text="Eray bu hafta sınavda.", until=(today + timedelta(days=5)).isoformat()),
            _cand("Ufuksuz", kind="durum", text="Eray şu sıralar bir şey yapıyor."),
            _cand("Gelecek günlü", kind="olay", text="Eray bir yere gitti.", date=(today + timedelta(days=3)).isoformat()),
        ))
        _learn(c)
        m = _meta("Bugünkü yer")[1]
        check("bugünlük durum: o_gun, until bugün", m["validity"] == "o_gun" and m["until"] == today.isoformat(), str(m))
        check("ertesi gün düşer", not knowledge.validity_lapsed(m, today=today)
              and knowledge.validity_lapsed(m, today=today + timedelta(days=1)))
        m = _meta("Sınav haftası")[1]
        check("haftalık durum: simdilik, kendi ufku",
              m["validity"] == "simdilik" and knowledge.validity_lapsed(m, today=today + timedelta(days=6))
              and not knowledge.validity_lapsed(m, today=today + timedelta(days=5)), str(m))
        m = _meta("Ufuksuz")[1]
        check("ufuksuz durum varsayılan ufku alır",
              m["until"] == (today + timedelta(days=knowledge.SIMDILIK_HORIZON_DAYS)).isoformat(), str(m))
        m = _meta("Gelecek günlü")[1]
        check("gelecekteki gün bugüne çekilir; olay kalıcı", m["valid_on"] == today.isoformat() and m["kind"] == "olay"
              and m["validity"] == "kalici" and not knowledge.validity_lapsed(m, today=today + timedelta(days=400)))


def test_merge_not_twin() -> None:
    from memory import knowledge
    _, p = _setup()
    with p:
        knowledge.initialize_knowledge()
        pet = knowledge.upsert_entity("Eray'ın Lucy'ye hitapları", "relationship", "Eray Lucy'ye aşkım, kuzum der.")
        game = knowledge.upsert_entity("Valorant", "habit", "Eray Valorant oynuyor.")
        before = _count()
        c = _Client(_result(
            _cand("Lucy'ye yeni hitap", kind="kalici", text="Eray Lucy'ye aşkım, kuzum, tatlım der.",
                  evidence="tatlım", update_id=pet),
            _cand("valorant", kind="kalici", typ="other", text="Eray Valorant oynuyor; en sevdiği ajan Sova.",
                  evidence="en sevdiğim ajan Sova"),
            _cand("Yanlış numara", kind="kalici", text="Eray bir şey.", evidence="tatlım", update_id=99999),
        ))
        r = _learn(c, "Tatlım nasılsın, bu arada en sevdiğim ajan Sova")
        d, m = _meta("Eray'ın Lucy'ye hitapları")
        check("update_id ile aynı kayıt güncellendi", d == "Eray Lucy'ye aşkım, kuzum, tatlım der."
              and m["history"][-1]["description"] == "Eray Lucy'ye aşkım, kuzum der.", str(m))
        check("aynı ad, başka tür: ikiz açılmaz", _meta("Valorant")[0].endswith("Sova.") and _meta("valorant")[0] is None)
        check("bilinmeyen numara yeni kayıt olur", _meta("Yanlış numara")[0] is not None)
        lasting = _meta("Valorant")[1]
        c2 = _Client(_result(_cand("Valorant", kind="durum", text="Eray bu hafta Valorant turnuvasında.",
                                   evidence="turnuvadayım", update_id=game)))
        r2 = _learn(c2, "Bu hafta turnuvadayım")
        check("durum, kalıcı kayda birleşip ona ufuk koymaz",
              _meta("Valorant")[1].get("until") is None and _meta("Valorant")[0].endswith("Sova.")
              and lasting["kind"] == "kalici" and r2["records"] and not r2["records"][0]["merged"], str(r2))
        check("yalnız bir yeni kayıt (+ tarihli durum kaydı)", _count() == before + 2, str(r))
        check("birleşmeler raporlanır", [x["merged"] for x in r["records"]] == [True, True, False], str(r["records"]))
        # the model is shown the records with their numbers
        shown = c.calls[0]["messages"][1]["content"]
        check("model kayıtları numarasıyla görür", f"[#{pet}] Eray'ın Lucy'ye hitapları" in shown, shown[:400])


def test_legacy_validity() -> None:
    from memory import knowledge
    _, p = _setup()
    with p:
        knowledge.initialize_knowledge()
        old = knowledge.upsert_entity("Okul", "other", "Eray öğrenci.", extra_meta={"validity": "kalici"})
        knowledge.upsert_entity("Kahve", "note", "Kahve notu.")
        active = knowledge.upsert_entity("Proje", "project", "Eski proje.", extra_meta={"validity": "simdilik"})
        c = _Client(_result(
            _cand("Okul", kind="durum", text="Bu hafta okul tatil.", evidence="Okul tatil", update_id=old),
            _cand("Kahve", kind="durum", text="Bugün kahve bitti.", evidence="kahve bitti"),
            _cand("Proje", kind="durum", text="Proje sürüyor.", evidence="proje sürüyor"),
            _cand("Çelişki", kind="kalici", until=_today().isoformat(), evidence="Okul tatil"),
        ))
        r = _learn(c, "Okul tatil, kahve bitti, proje sürüyor.")
        check("eski kalıcı kaydın ve özel notun yerini geçici durum almaz",
              _meta("Okul")[0] == "Eray öğrenci." and _meta("Kahve")[0] == "Kahve notu.", str(r))
        check("eski geçici durum güncellenebilir", _meta("Proje")[0] == "Proje sürüyor."
              and any(x["id"] == active and x["merged"] for x in r["records"]))
        check("bitiş tarihli aday kalıcı gerçeğe çevrilmez", _meta("Çelişki")[0] is None)


def test_withdrawn_not_written_back() -> None:
    from memory import curation, knowledge
    _, p = _setup()
    with p:
        knowledge.initialize_knowledge()
        eid = knowledge.upsert_entity("Göbek adı", "other", "Eray'ın göbek adı Batın.")
        curation.delete("bilgi", eid, actor="eray")
        c = _Client(_result(_cand("Göbek adı", kind="kalici", text="Eray'ın göbek adı Batın.", evidence="batın")))
        r = _learn(c, "Batın kası çalıştık bugün")
        shown = c.calls[0]["messages"][1]["content"]
        check("Eray'ın çıkardığı kayıt modele gösterilir", "ERAY'IN ÇIKARDIĞI KAYITLAR" in shown and "Göbek adı" in shown,
              shown[-300:])
        check("aynı adla geri yazılmaz", _meta("Göbek adı")[0] is None and r["dropped"][0]["kind"] == "eray çıkarmıştı",
              str(r))
        c2 = _Client(_result(_cand("Göbek adı", kind="kalici", text="Eray'ın göbek adı Batın.",
                                   evidence="göbek adım Batın", explicit=True)))
        _learn(c2, "Göbek adım Batın, bunu unutma")
        check("açıkça isterse yazılır", _meta("Göbek adı")[0] is not None)


def test_delete_is_reversible() -> None:
    from memory import curation, knowledge
    _, p = _setup()
    with p:
        knowledge.initialize_knowledge()
        eray = knowledge.upsert_entity("Eray", "person", "Lucy'yi yapan kişi.")
        eid = knowledge.upsert_entity("Eski hobi", "habit", "Eray satranç oynar.")
        c = _Client(_result(delete=[eid, eray, "Eray"]))
        r = _learn(c, "Satranç kaydını unut artık")
        check("açık silme: yalnız istenen kayıt gider, Eray kalır", r["deleted"] == 1 and _meta("Eski hobi")[0] is None
              and _meta("Eray")[0] is not None, str(r))
        log = curation.changes()
        check("silme geri alınabilir kayıtla, aktör lucy", log and log[0].get("actor") == "lucy", str(log[:1]))
        curation.undo(log[0]["change"])
        check("geri alınınca yerine döner", _meta("Eski hobi")[0] == "Eray satranç oynar.")


def test_private_only_when_asked() -> None:
    _, p = _setup()
    with p:
        msg = "Annem ameliyat olacak, bunu aklında tut. Bir de takviye kullanıyorum."
        c = _Client(_result(
            _cand("Takviye planı", kind="kalici", typ="health", text="Eray takviye kullanıyor.",
                  evidence="takviye kullanıyorum", private=True),
            _cand("Annemin sağlığı", kind="durum", typ="health", text="Eray'ın annesi ameliyat olacak.",
                  evidence="Annem ameliyat olacak", private=True, explicit=True),
        ))
        r = _learn(c, msg)
        check("özel + istenmemiş: hiç saklanmaz", _meta("Takviye planı")[0] is None, str(r))
        d, m = _meta("Annemin sağlığı")
        check("özel + 'hatırla' dendi: saklanır, private işaretli", m and m["private"] is True, str(m))
        c2 = _Client(_result(_cand("Annemin sağlığı", kind="kalici", typ="health", text="Eray'ın annesi iyileşti.",
                                   evidence="Annem iyileşti", private=False)))
        _learn(c2, "Annem iyileşti artık, çok şükür.")
        d, m = _meta("Annemin sağlığı")
        check("bir kez özel olan kayıt güncellemeyle açığa çıkmaz", m["private"] is True)
        check("güncel açıklama yazıldı, eski ufuk silindi", d == "Eray'ın annesi iyileşti." and "until" not in m, str(m))


def test_profile_excludes_private_and_lapsed() -> None:
    from memory import knowledge, retrieval as R
    _, p = _setup()
    with p:
        knowledge.initialize_knowledge()
        today = _today()
        old = (today - timedelta(days=30)).isoformat()
        week = (today - timedelta(days=3)).isoformat()
        yday = (today - timedelta(days=1)).isoformat()
        knowledge.upsert_entity("Eray", "person", "Ana kullanıcı.")
        knowledge.upsert_entity("Annesi", "person", "Eray'ın annesi.", extra_meta={"validity": "kalici", "valid_on": old})
        knowledge.upsert_entity("Eski satır", "person", "Doğrulamasız eski kayıt.")   # no validity field
        knowledge.upsert_entity("Gizli", "person", "Özel kişi.", extra_meta={"validity": "kalici", "private": True})
        knowledge.upsert_entity("Bu hafta", "habit", "Bu hafta bir oyun.", extra_meta={"validity": "simdilik", "valid_on": week})
        knowledge.upsert_entity("Eski rank", "habit", "Gold 1.", extra_meta={"validity": "simdilik", "valid_on": old})
        knowledge.upsert_entity("Dünkü yorgunluk", "person", "Dün yorgundu.",
                                extra_meta={"validity": "o_gun", "valid_on": yday})
        knowledge.upsert_entity("Bugünkü plan", "person", "Bugün şunu yapıyor.",
                                extra_meta={"validity": "o_gun", "valid_on": today.isoformat()})
        knowledge.upsert_entity("Sınav haftası", "person", "Eray bu hafta sınavda.",
                                extra_meta={"kind": "durum", "validity": "simdilik", "valid_on": week,
                                            "until": (today + timedelta(days=2)).isoformat()})
        knowledge.upsert_entity("Biten durum", "person", "Eray geçen hafta hastaydı.",
                                extra_meta={"kind": "durum", "validity": "simdilik", "valid_on": old, "until": yday})
        knowledge.upsert_entity("Adana yolculuğu", "person", "Eray 26.11'de Adana'ya gitti.",
                                extra_meta={"kind": "olay", "validity": "kalici", "valid_on": old})
        names = {e["name"] for e in R.profile_entities()}
        check("kalıcı + doğrulamasız eski satır + bu hafta + bugün + süren durum + olay profilde",
              {"Annesi", "Eski satır", "Bu hafta", "Bugünkü plan", "Eray", "Sınav haftası", "Adana yolculuğu"} <= names,
              str(names))
        check("özel kayıt profilde yok", "Gizli" not in names)
        check("süresi dolan 'şimdilik' (ufkundan eski) profilde yok", "Eski rank" not in names)
        check("dünün 'o_gun' kaydı profilde yok", "Dünkü yorgunluk" not in names)
        check("ufku geçmiş durum profilde yok", "Biten durum" not in names)
        card = R.profile_card()
        check("Eray kartı da aynı süzgeçten geçer", "Gizli" not in card and "Eski rank" not in card
              and "Dünkü yorgunluk" not in card and "Annesi" in card, card)
        check("kart kim olduğudur: durum ve olay karta girmez", "Sınav haftası" not in card and "Adana" not in card, card)
        with patch.object(R, "embed_query", lambda q: None), patch.object(R, "schedule_embedding_sync", lambda *a, **k: False):
            got = R.retrieve_memory("dünkü yorgunluk neydi")["entities"]
            txt = R.format_memory_context("dünkü yorgunluk neydi")
            txt2 = R.format_memory_context("sınav haftası ne zaman bitiyor")
        check("kayıt silinmedi: sorulursa bulunur", any(e["name"] == "Dünkü yorgunluk" for e in got))
        check("süresi geçen kayıt satırında bu yazar", "süresi geçmiş" in txt, txt)
        check("süren durumun bitişi yazar", "tarihine kadar geçerli" in txt2, txt2)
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
        check("mesaja en yakın kayıt da gösterilir (ikiz açılmasın)", f"- [#{old_id}] Kuzu (relationship, kalici)" in text
              and emap.get("kuzu") == old_id and etypes.get("kuzu") == "relationship", text)
        check("en yeniler de duruyor", "Dolgu 11" in text)


def test_semantic_edge_cases() -> None:
    """Four offline semantic edge-cases: (a) durum vs lasting update_id, (b) trivial fragment quote,
    (c) duplicate pet-name/personal-info merging, (d) isolated dev/test DB & system framing guard."""
    import os
    from datetime import date
    from core import data_paths
    from memory import db as mdb
    from memory import knowledge

    _, p = _setup()
    with p:
        knowledge.initialize_knowledge()
        today = date(2026, 12, 16)
        # (a) "Şu anda / bugün" durum with update_id pointing to a kalici record must NOT overwrite the lasting fact
        perm_id = knowledge.upsert_entity(
            "Uyku düzeni", "routine", "Eray geceleri 01:00 civarı uyur.",
            extra_meta={"kind": "kalici", "validity": "kalici", "valid_on": "2026-12-01"},
        )
        msg_a = "Normalde 1'de uyurum ama bugün çok yorgunum, şimdi yatacağım."
        resp_a = {"candidates": [{
            "kind": "durum", "name": "Uyku düzeni", "type": "state",
            "text": "Eray bugün çok yorgun ve şimdi yatacak.",
            "evidence": "bugün çok yorgunum, şimdi yatacağım",
            "until": "2026-12-16", "update_id": perm_id, "confidence": 0.9,
        }]}
        res_a = _learn(_Client(resp_a), msg_a, today=today)
        check("(a) durum never overwrites lasting fact even with update_id",
              res_a["status"] == "saved" and res_a["records"][0]["merged"] is False
              and _meta("Uyku düzeni")[0] == "Eray geceleri 01:00 civarı uyur.")

        # (b) Trivial 1-word fragment (<5 chars) passing literal quote check is rejected
        msg_b = "Bugün çok yorgunum ama yarın erken kalkacağım."
        resp_b = {"candidates": [{
            "kind": "kalici", "name": "Alakasız", "type": "other",
            "text": "Eray erken kalkar.", "evidence": "ama", "confidence": 0.9,
        }]}
        res_b = _learn(_Client(resp_b), msg_b, today=today)
        check("(b) trivial fragment quote rejected",
              res_b["status"] == "no_new_info" and any(d["kind"] == "kanıt yetersiz" for d in res_b["dropped"]))

        # (c) Duplicate/conflicting pet-name candidates merge into one record
        pet_id = knowledge.upsert_entity(
            "Hitaplar", "relationship", "Eray Lucy'ye aşkım ve kuzum der.",
            extra_meta={"kind": "kalici", "validity": "kalici", "valid_on": "2026-12-01"},
        )
        msg_c = "Bundan sonra sana bebişim de diyeceğim, aşkım."
        resp_c = {"candidates": [
            {"kind": "kalici", "name": "Hitaplar", "type": "relationship",
             "text": "Eray Lucy'ye aşkım, kuzum ve bebişim der.",
             "evidence": "sana bebişim de diyeceğim", "update_id": pet_id, "confidence": 0.95},
            {"kind": "kalici", "name": "Hitaplar", "type": "relationship",
             "text": "Eray Lucy'ye aşkım, kuzum, bebişim ve kedim der.",
             "evidence": "sana bebişim de diyeceğim, aşkım", "confidence": 0.95},
        ]}
        res_c = _learn(_Client(resp_c), msg_c, today=today)
        with knowledge.connect() as con:
            cnt = con.execute("SELECT COUNT(*) FROM entities WHERE LOWER(name) LIKE 'hitaplar%'").fetchone()[0]
        check("(c) duplicate pet-name records merge into one",
              res_c["status"] == "saved" and all(r["merged"] for r in res_c["records"]) and cnt == 1,
              f"cnt={cnt} res={res_c}")

    # (d) Isolated dev/test root never resolves to the real repo jarvis.db
    old_db_env = os.environ.pop(mdb.ENV, None)
    old_root_env = os.environ.get(data_paths.ROOT_ENV)
    try:
        iso_root = Path(tempfile.gettempdir()) / "lucy_iso_mem_check"
        os.environ[data_paths.ROOT_ENV] = str(iso_root)
        with patch.object(data_paths, "under_tests", lambda: False):
            p_iso = mdb.default_path()
        real_repo_db = (data_paths.BASE_DIR / "memory" / "jarvis.db").resolve()
        check("(d) isolated root DB stays inside JARVIS_DATA_ROOT",
              p_iso.resolve() == (iso_root / "memory" / "jarvis.db").resolve() and p_iso.resolve() != real_repo_db,
              str(p_iso))
    finally:
        if old_db_env is not None:
            os.environ[mdb.ENV] = old_db_env
        if old_root_env is not None:
            os.environ[data_paths.ROOT_ENV] = old_root_env
        else:
            os.environ.pop(data_paths.ROOT_ENV, None)


def main() -> int:
    for fn in (test_no_keyword_gate_model_decides, test_prompt_wording, test_kinds_decide_what_is_written,
               test_evidence_must_be_his_words, test_quote_boundaries_and_sources, test_relation_evidence,
               test_text_shape, test_durum_has_a_horizon, test_merge_not_twin, test_legacy_validity,
               test_withdrawn_not_written_back, test_delete_is_reversible, test_private_only_when_asked,
               test_profile_excludes_private_and_lapsed, test_learner_sees_similar_records,
               test_semantic_edge_cases):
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
