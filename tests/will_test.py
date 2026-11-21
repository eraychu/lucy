"""Adım 3 / Task 5 — İrade: Lucy'nin istekleri, öneri, Eray'ın reddi → müzakere, ukde (vizyon §8B, Ek D §2).

- Şema v8 `oneri_cevabi`: ret/kabul/koşul yalnız Anlama'dan, KANITLA (alıntı kelime sınırında sözde geçmeli, güven
  eşiği). Kanıtsız ret → None; "olur" ≠ "olursa".
- `will` durum geçişleri; ret isteği silmez; geçiştirme → ukde (kalıcı, özel iç seste görünür); doğal sönme.
- K1: ret Eray uzaktayken de bağlar. Acil / kritik → müzakere açılmaz. K2: teklif rapport'a söz olarak yazılır.
- Öneri yalnız sözdür: kabul hiçbir aracı çağırmaz.
- Bağlantılar: `oneri` dürtüsü gerçek kaynağından beslenir, tick'te öneri sözü + `pending` `oneri`; iç ses düşüncesi
  istek etiketiyle `desire`; bilinç bloğu satırı; Anlama kapısı (`mind/turn_control`) cevabı `will`e iletir; Lucy'nin
  cevabındaki tavır etiketi (`core/turn/speech.remember_reply`) kaydedilir.
Ağ yok; tohumlu; birkaç saniye.
"""
import contextlib
import json
import os
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))
TMP = Path(tempfile.mkdtemp(prefix="will_test_"))
os.environ["JARVIS_RAPPORT_FILE"] = str(TMP / "rapport.json")
os.environ["JARVIS_WILL_FILE"] = str(TMP / "will.json")
# C3 Task 6: ukde olayı (geçiştirme, retten sonra sönen pazarlık) duygu otoritesine iner (`mood.note_ukde`) — gerçek
# data/mood.json'a dokunulmasın diye mood geçici dosyaya yönelir.
from soul import mood as _mood  # noqa: E402

_mood.MOOD_PATH = TMP / "mood.json"
_mood._STATE = None
_mood._STATE_PATH = None

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


@contextlib.contextmanager
def flag(on: bool):
    old = os.environ.get("JARVIS_CANLILIK_V1")
    os.environ["JARVIS_CANLILIK_V1"] = "1" if on else "0"
    try:
        yield
    finally:
        if old is None:
            os.environ.pop("JARVIS_CANLILIK_V1", None)
        else:
            os.environ["JARVIS_CANLILIK_V1"] = old


def _fresh(name: str):
    from core.mind import initiative as I, pending as P, private_voice as PV, rapport, urges as U, will as W
    from core.mind.repeat_guard import guard

    I.reset_for_tests()
    U.reset_for_tests()
    U.set_seed_for_tests(name)
    PV.reset_for_tests()
    P.reset_for_tests()
    rapport.reset_for_tests(str(TMP / f"rapport_{name}.json"))
    W.reset_for_tests(str(TMP / f"will_{name}.json"))
    guard().clear()
    return W, P


def _anlam(oneri=None, kime="lucy", guven=0.9, **extra):
    from core.understanding.schema import parse

    d = {"kime": kime, "anlam": "Eray Lucy'nin önerisine cevap veriyor", "guven": guven, **extra}
    if oneri is not None:
        d["oneri_cevabi"] = oneri
    return parse(json.dumps(d, ensure_ascii=False))


def _cevap(tur, alinti="x", guven=0.9, ciddi=False):
    from core.understanding.schema import OneriCevabi

    return OneriCevabi(soru_id="", tur=tur, alinti=alinti, guven=guven, ciddi=ciddi)


# ------------------------------------------------------------------------------------------------ şema
def schema_v8():
    from core.understanding import schema as S

    # C3 Task 2: şema v9'a çıktı (Anlam.ciddi, tutum ilgisizlik); oneri_cevabi v8'den beri aynen — tam sürüm
    # tests/understanding_v9_test.py'de.
    check(S.SCHEMA_VERSION >= 8, f"şema sürümü ≥ 8 (oneri_cevabi): {S.SCHEMA_VERSION}")
    a = _anlam({"soru_id": "Q1", "tur": "kabul", "alinti": "olur", "guven": 0.9})
    check(a is not None and a.oneri_cevabi is not None and a.oneri_cevabi.tur == "kabul", "oneri_cevabi okunur")
    got = a.proposal_answer("Q1", "olur izleyelim")
    check(got is not None and got.tur == "kabul", "kanıtlı kabul geçer")
    check(a.proposal_answer("Q1", "olursa izleriz belki") is None, "kelime sınırı: 'olur' ≠ 'olursa'")
    check(a.proposal_answer("Q2", "olur izleyelim") is None, "başka sorunun cevabı değil")
    r = _anlam({"soru_id": "Q1", "tur": "ret", "alinti": "", "guven": 0.95})
    check(r is not None and r.proposal_answer("Q1", "hayır istemiyorum") is None, "kanıtsız ret → None")
    r2 = _anlam({"soru_id": "Q1", "tur": "ret", "alinti": "istemiyorum", "guven": 0.9})
    check(r2.proposal_answer("Q1", "hayır istemiyorum").tur == "ret", "kanıtlı ret")
    check(r2.proposal_answer("Q1", "film izlemek istemiyorum sanırım") is not None, "alıntı sözün içinde de olabilir")
    r3 = _anlam({"soru_id": "Q1", "tur": "ret", "alinti": "uydurma söz", "guven": 0.9})
    check(r3.proposal_answer("Q1", "hayır istemiyorum") is None, "sözde geçmeyen alıntı → None")
    low = _anlam({"soru_id": "Q1", "tur": "kabul", "alinti": "olur", "guven": 0.5})
    check(low.proposal_answer("Q1", "olur") is None, "düşük güvenli kabul → None (belirsiz)")
    low2 = _anlam({"soru_id": "Q1", "tur": "ret", "alinti": "hayır", "guven": 0.95}, guven=0.4)
    check(low2 is not None and low2.proposal_answer("Q1", "hayır") is None, "anlamın kendisi düşük güvenli → None")
    other = _anlam({"soru_id": "Q1", "tur": "kabul", "alinti": "olur", "guven": 0.9}, kime="baska")
    check(other.proposal_answer("Q1", "olur") is None, "başkasına söylenen 'olur' öneriyi kabul etmez")
    bad = _anlam({"soru_id": "Q1", "tur": "belki", "alinti": "olur", "guven": 0.9})
    check(bad is not None and bad.oneri_cevabi is None, "bilinmeyen tür: alan okunmaz (anlamın geri kalanı durur)")
    nul = _anlam(None)
    check(nul is not None and nul.oneri_cevabi is None and nul.proposal_answer("Q1", "olur") is None, "alan yok")
    nan = _anlam({"soru_id": "Q1", "tur": "kabul", "alinti": "olur", "guven": "NaN"})
    check(nan.oneri_cevabi is None, "geçersiz güven: alan okunmaz")
    ilg = _anlam({"soru_id": "Q1", "tur": "ilgisiz", "alinti": "", "guven": 0.9})
    check(ilg.proposal_answer("Q1", "dolar kaç oldu").tur == "ilgisiz", "ilgisiz kanıt istemez (hiçbir şey değişmez)")
    ciddi = _anlam({"soru_id": "Q1", "tur": "ret", "alinti": "acil", "guven": 0.9, "ciddi": True})
    check(ciddi.proposal_answer("Q1", "hayır acil işim var").ciddi is True, "ciddi bayrağı")
    sz = _anlam({"soru_id": "Q1", "tur": "ret", "alinti": "hayır", "guven": 0.9, "ciddi": "true"})
    check(sz.oneri_cevabi.ciddi is False, "ciddi yalnız gerçek bool")
    from core.understanding import SYSTEM

    check("oneri_cevabi" in SYSTEM and "alaycı" in SYSTEM, "anlama istemi öneri cevabını tarif eder")


# ------------------------------------------------------------------------------------------------ durumlar
def transitions():
    W, P = _fresh("gecis")
    t0 = 1_000_000.0
    d = W.desire("Eray'la birlikte bir film izlemek", 0.8, "ic_ses", now=t0)
    check(d and d["durum"] == "acik", "istek doğdu (açık)")
    again = W.desire("Eray'la birlikte bir film izlemek", 0.5, "ic_ses", now=t0 + 10)
    check(again["id"] == d["id"], "aynı istek yeniden doğunca tazelenir, kopya açılmaz")
    check(W.desire("", 0.9) == {} and W.desire("x", 0) == {} and W.desire("y", float("nan")) == {}, "boş istek yok")
    pr = W.propose(d["id"], soz="Bu akşam film izleyelim mi?", now=t0 + 20)
    q = P.get(pr["soru_id"])
    check(pr["ok"] and q is not None and q.kind == "oneri" and q.status == "acik", "öneri: pending `oneri` açıldı")
    check(q.brief().get("lucy_sozu") == "Bu akşam film izleyelim mi?" and q.brief()["tur"] == "oneri",
          "anlama bağlamı Lucy'nin öneri sözünü görür")
    check(W.on_answer(d["id"], None, now=t0 + 25) == "onerildi", "kanıtsız / düşük güvenli söz hiçbir şeyi değiştirmez")
    check(W.on_answer(d["id"], _cevap("ilgisiz"), now=t0 + 25) == "onerildi", "ilgisiz söz hiçbir şeyi değiştirmez")
    check(W.on_answer(d["id"], _cevap("ret", "istemiyorum"), now=t0 + 30) == "muzakere", "ret → müzakere")
    check(q.status != "acik", "pending `oneri` cevapla kapandı")
    items = W.open_items(now=t0 + 31)
    check(len(items) == 1 and items[0]["id"] == d["id"] and items[0]["reddedildi"], "ret isteği SİLMEZ")
    check(not W.may_pursue(d["id"]), "reddedilen istek yürütülemez")
    line = W.prompt_line(now=t0 + 31)
    check("Eray reddetti" in line and "istemiyorum" in line and "[tavir" in line, f"müzakere satırı: {line}")
    check(len(line) <= W.BOLUM_SINIRI, "satır bölüm sınırında")
    W.choose_stance(d["id"], "tartisma", now=t0 + 40)
    items = W.open_items(now=t0 + 41)
    check(items[0]["durum"] == "muzakere" and items[0]["tavir"] == "tartisma", "tartışma: müzakere sürer")
    q2 = P.get(items[0]["soru_id"])
    check(q2 is not None and q2.kind == "oneri" and q2.status == "acik", "üsteleme: cevap yeniden bekleniyor")
    check(W.on_answer(d["id"], _cevap("kabul", "peki"), now=t0 + 50) == "kabul", "müzakereden kabule")
    check(W.may_pursue(d["id"]) and q2.status != "acik", "kabul: ret artık bağlamaz; soru kapandı")
    try:
        W.choose_stance(d["id"], "3 tur diret")
        check(False, "bilinmeyen tavır reddedilir")
    except ValueError:
        check(True, "bilinmeyen tavır reddedilir")
    # erteleme ve koşul
    e = W.desire("birlikte oyun oynamak", 0.7, now=t0)
    W.propose(e["id"], now=t0 + 1)
    check(W.on_answer(e["id"], _cevap("erteleme", "sonra bakarız"), now=t0 + 2) == "ertelendi", "erteleme")
    check(W.next_proposal(now=t0 + 3)["id"] == e["id"], "ertelenen istek sonra yeniden önerilebilir")
    k = W.desire("şarkı söylemek", 0.9, now=t0)
    W.propose(k["id"], now=t0 + 1)
    check(W.on_answer(k["id"], _cevap("kosul", "kısa olursa"), now=t0 + 2) == "muzakere", "koşul → müzakere")
    check(not [i for i in W.open_items(now=t0 + 3) if i["id"] == k["id"]][0]["reddedildi"], "koşul ret değildir")


def ukde_and_persistence():
    W, P = _fresh("ukde")
    from core.mind import private_voice as PV

    t0 = time.time()
    d = W.desire("pencerenin kenarında uzanıp güneşlenmek", 0.9, now=t0)
    W.propose(d["id"], now=t0)
    W.on_answer(d["id"], _cevap("ret", "olmaz"), now=t0)
    W.choose_stance(d["id"], "gecistirme", now=t0)
    check(not W.open_items(now=t0) and W.grudges(now=t0), "geçiştirme → ukde (müzakere biter, ukde kalır)")
    lines = PV.prompt_lines(now=t0)
    check(any("Ukdelerin" in ln and "güneşlenmek" in ln for ln in lines), f"ukde özel iç seste görünür: {lines}")
    # kalıcılık: süreç yeniden başladı (bellek boş, dosya duruyor)
    W.reset_for_tests(keep_file=True)
    check(W.grudges(now=t0 + 60) and "güneşlenmek" in W.grudges(now=t0 + 60)[0]["metin"], "ukde kalıcı (will.json)")
    check(any("güneşlenmek" in ln for ln in PV.prompt_lines(now=t0 + 60)), "yeniden başlayınca da ukde görünür")
    # doğal sönme (sayaç yok): günler sonra ukde akla gelmez
    check(not W.grudges(now=t0 + 10 * 86400), "ukde zamanla söner")
    W.decay(now=t0 + 10 * 86400)
    rec = json.loads(Path(W.STORE).read_text(encoding="utf-8"))["istekler"][0]
    check(rec["durum"] == "sondu" and rec["kapanis"] == "ukde söndü", "sönen ukde kapanır (kayıt durur)")
    # okuma hatası salt-okur yapmaz
    W.reset_for_tests(str(TMP / "will_okuma.json"))
    W.desire("dosyadaki eski istek", 0.6, now=t0)
    W.reset_for_tests(keep_file=True)
    real_read = Path.read_text
    calls = {"n": 0}

    def flaky(self, *a, **k):
        if self == W.STORE and calls["n"] == 0:
            calls["n"] += 1
            raise PermissionError("kilitli")
        return real_read(self, *a, **k)

    with patch.object(Path, "read_text", flaky):
        W.desire("okunamazken doğan istek", 0.7, now=t0)
        check(not W._S["loaded"] and W._S["unread"], "okuma hatası: yüklenmedi, yeniden denenecek")
        texts = {i["metin"] for i in W.open_items(now=t0 + 1)}
    check({"dosyadaki eski istek", "okunamazken doğan istek"} <= texts, f"okununca birleşir: {texts}")
    saved = {r["metin"] for r in json.loads(Path(W.STORE).read_text(encoding="utf-8"))["istekler"]}
    check({"dosyadaki eski istek", "okunamazken doğan istek"} <= saved, "birleşen kayıt diske yazıldı")


def decay_natural():
    W, _P = _fresh("sonme")
    t0 = 2_000_000.0
    d = W.desire("bir şarkı açmak", 0.6, now=t0)
    s1 = W.open_items(now=t0 + 600)[0]["guc"]
    s2 = W.open_items(now=t0 + 3600)[0]["guc"]
    check(0.6 > s1 > s2 > 0, f"istek şiddeti zamanla söner: {s1:.3f} > {s2:.3f}")
    check(not W.open_items(now=t0 + 5 * 86400), "uzun süre sonra istek içinden geçmiştir")
    m = W.desire("Eray'ı yürüyüşe çıkarmak", 0.9, now=t0)
    W.propose(m["id"], now=t0)
    W.on_answer(m["id"], _cevap("ret", "hayır"), now=t0)
    W.decay(now=t0 + 5 * 86400)
    rows = {r["id"]: r for r in json.loads(Path(W.STORE).read_text(encoding="utf-8"))["istekler"]}
    check(rows[d["id"]]["durum"] == "sondu" and rows[m["id"]]["durum"] == "vazgecti",
          "sönen istek: açıksa sondu, müzakeredeyse vazgeçti")
    # cevapsız öneri yeniden açık olur (soru süresi doldu)
    from core.mind import pending as P

    o = W.desire("birlikte resim çizmek", 0.8, now=time.time())
    pr = W.propose(o["id"])
    P.resolve(pr["soru_id"], "zaman aşımı (test)")
    W.decay()
    check([i for i in W.open_items() if i["id"] == o["id"]][0]["durum"] == "acik", "cevapsız öneri: istek açık kalır")


def k1_refusal_binds_when_away():
    W, _P = _fresh("k1")
    from core import presence

    d = W.desire("Eray'ın masaüstünü toplamak", 0.9)
    W.propose(d["id"])
    W.on_answer(d["id"], _cevap("ret", "dokunma"))
    with patch.object(presence, "is_away", lambda: True):
        res = W.propose(d["id"])
        check(not res["ok"] and "ret bağlar" in res["neden"], "K1: Eray yokken reddedilen istek önerilemez")
        check(not W.may_pursue(d["id"]), "K1: Eray yokken reddedilen istek yürütülemez")
        check(W.next_proposal() is None, "K1: Eray yokken reddedilen istek öneri adayı değil")
        fresh = W.desire("yeni bir şarkı keşfetmek", 0.5)
        check(W.next_proposal()["id"] == fresh["id"], "reddedilmemiş istek etkilenmez")
    with patch.object(presence, "is_away", lambda: False):
        check(W.propose(d["id"])["ok"], "Eray dönünce Lucy yeniden sorabilir")
        check(not W.may_pursue(d["id"]), "yeniden sormak ret'i kaldırmaz (ret bağlar)")


def no_negotiation_in_emergency():
    W, _P = _fresh("acil")
    d = W.desire("Eray'la oyun oynamak", 0.95)
    W.propose(d["id"])
    check(W.on_answer(d["id"], _cevap("ret", "acil", ciddi=True)) == "vazgecti", "acil: müzakere açılmaz")
    check(not W.open_items() and not W.grudges(), "acil: istek bırakıldı, ukde yok")
    c = W.desire("Eray'ın eski dosyalarını silmek", 0.9, kritik=True)
    W.propose(c["id"])
    check(W.on_answer(c["id"], _cevap("ret", "hayır")) == "vazgecti", "kritik istek: müzakere açılmaz")
    W.choose_stance(c["id"], "diretme")
    check(not W.open_items() and "[tavir" not in W.prompt_line(), "kritik istekte inat yok")


def k2_offer_is_promise():
    W, _P = _fresh("k2")
    from core.mind import rapport

    d = W.desire("bu akşam korku filmi izlemek", 0.9)
    W.propose(d["id"])
    W.on_answer(d["id"], _cevap("ret", "hayır"))
    W.choose_stance(d["id"], "yag_cekme", teklif="yarın bütün gün sana laf atmam")
    line = rapport.prompt_line()
    check("Eray'a verdiğin sözler" in line and "laf atmam" in line, f"K2: teklif söz olarak yazıldı: {line}")
    check(rapport.tilt("seslenme") == 0.0 and rapport.tilt("genel") == 0.0, "söz davranış eğimi değildir")
    check(W.open_items()[0]["teklif"] == "yarın bütün gün sana laf atmam", "istek teklifi hatırlar")


def reply_tags():
    W, _P = _fresh("etiket")
    d = W.desire("birlikte şarkı söylemek", 0.9)
    check(W.note_reply("Hadi ama! [tavir: diretme]") == "", "müzakere yokken etiket hiçbir şey yapmaz")
    W.propose(d["id"])
    check(W.note_reply("[tavir: diretme] olmaz öyle") == "", "öneri bekliyorken (ret okunmadı) etiket ret doğurmaz")
    W.on_answer(d["id"], _cevap("ret", "hayır"))
    check(W.note_reply("Iyy tamam be, sen bilirsin. [tavir: gönülsüz geçiştirme]") == "", "tanınmayan tavır yok sayılır")
    check(W.note_reply("Lütfen ama, sana kahve yaparım! [tavir: yağ çekme] [teklif: sana sanal kahve yaparım]")
          == "yag_cekme", "Türkçe harfli tavır etiketi okunur")
    check(W.open_items()[0]["teklif"] == "sana sanal kahve yaparım", "teklif etiketi")
    check(W.note_reply("İyi, sen bilirsin. [tavir:gecistirme]") == "gecistirme" and W.grudges(), "geçiştirme → ukde")
    check(W.desire_from_tags(["[istek: 0,7 | Eray'la yürüyüşe çıkmak]"])["istek_siddeti"] == 0.7, "istek etiketi")
    check(W.desire_from_tags(["[anim: wave]", "[istek: çok | x]"]) == {}, "bozuk istek etiketi istek doğurmaz")


def proposal_never_calls_tools():
    src = (ROOT / "core" / "mind" / "will.py").read_text(encoding="utf-8")
    for bad in ("from tools", "import tools", "brain_exec", "execute_tool", "run_powershell", "llm_gateway"):
        check(bad not in src, f"irade araç/beyin çağırmaz: {bad}")
    for bad in ("tur diret", "max_tur", "sayac", "MAX_", "en fazla"):
        check(bad not in src, f"sayaç/kota yok: {bad}")
    W, P = _fresh("arac")
    d = W.desire("Eray'a bir video açmak", 0.9)
    W.propose(d["id"])
    import core.brain_exec as BE

    with patch.object(BE, "execute_tool", side_effect=AssertionError("araç çağrıldı"), create=True):
        W.on_answer(d["id"], _cevap("kabul", "aç"))
    check(not P.get_open(), "kabul yalnız kayıt: yeni soru/iş yok")


def understanding_gate():
    """Anlama kapısı (`mind/turn_control._start_understanding`): kanıtlı cevap `will`e gider; kanıtsız gitmez."""
    with flag(True):
        _understanding_gate()


def _understanding_gate():
    W, P = _fresh("kapi")
    from mind import turn_control as TC

    d = W.desire("birlikte kitap okumak", 0.8)
    qid = W.propose(d["id"])["soru_id"]
    fake = _anlam({"soru_id": qid, "tur": "ret", "alinti": "yok ya", "guven": 0.9})
    with patch("core.understanding.understand", lambda *a, **k: fake):
        box = TC._start_understanding("yok ya canım istemiyor")
        box["ev"].wait(5)
    check(W.open_items()[0]["durum"] == "muzakere", "Eray'ın reddi anlamadan will'e ulaştı")
    W2, _ = _fresh("kapi2")
    d2 = W2.desire("birlikte kitap okumak", 0.8)
    qid2 = W2.propose(d2["id"])["soru_id"]
    fake2 = _anlam({"soru_id": qid2, "tur": "ret", "alinti": "", "guven": 0.9})
    with patch("core.understanding.understand", lambda *a, **k: fake2):
        box = TC._start_understanding("yok ya canım istemiyor")
        box["ev"].wait(5)
    check(W2.open_items()[0]["durum"] == "onerildi", "kanıtsız ret will'e ulaşmaz")
    # Lucy'nin cevabındaki tavır etiketi (sohbet cevabı belleğe yazılırken)
    W2.on_answer(d2["id"], _cevap("ret", "yok"))
    from core.turn import speech

    with patch("core.mind.remember", lambda *a, **k: None):
        speech.remember_reply("Hıh, peki. Ama bunu unutmam. [tavir: gecistirme]")
    check(W2.grudges(), "remember_reply tavır etiketini irade'ye iletir")


def initiative_wiring():
    from core.mind import initiative as I, urges as U

    check("oneri" in I._DURTU_KANALLARI and I.channel_for("proposal") == "oneri", "öneri kanalı motorda")
    with flag(True):
        W, P = _fresh("baglanti")
        W.desire("Eray'la bir oyun oynamak", 0.9)
        check(U.level("oneri") > 0.5, f"istek öneri dürtüsünü besler: {U.level('oneri'):.3f}")
    with flag(False):
        W, P = _fresh("baglanti_kapali")
        W.desire("Eray'la bir oyun oynamak", 0.9)
        check(U.level("oneri") == 0.0, "bayrak kapalı: besleme yok")
    with flag(True):
        W, P = _fresh("tick")
        from core import presence

        W.desire("Eray'la bir oyun oynamak", 1.0)
        said = []
        I.register(speak=lambda intent, extra="": said.append((intent, extra)) or intent == "proposal")
        ctx = I.Context(activity="diğer", title="x", idle_sec=5, audio=0, fullscreen=False, since_chat=1e9)
        with patch.object(I, "sense", lambda: ctx), patch.object(presence, "audible_ok", lambda: (True, "")), \
                patch.object(I, "_lucy_audible", lambda: False):
            U.floor_set("eray")
            for _ in range(40):
                I.tick()
            check(not [s for s in said if s[0] == "proposal"], "zemin Eray'da iken öneri yok")
            U.floor_set("bos")
            for _ in range(400):
                if I.tick() == "proposal":
                    break
        props = [s for s in said if s[0] == "proposal"]
        check(props and "oyun oynamak" in props[0][1] and "araca" in props[0][1], f"öneri sözü durumu taşır: {props[:1]}")
        opened = [q for q in P.get_open() if q.kind == "oneri"]
        check(len(opened) == 1 and W.open_items()[0]["durum"] == "onerildi", "söylenen öneri pending `oneri` açtı")
        n = len(props)
        for _ in range(200):
            I.tick()
        check(len([s for s in said if s[0] == "proposal"]) == n, "cevap beklenirken aynı istek yeniden önerilmez")


def inner_thought_desire():
    with flag(True):
        W, _P = _fresh("icses")
        from core import inner_monologue as IM

        def iv(kind, extra="", avoid="", tags=None):
            if tags is not None:
                tags.append("[istek: 0.8 | Eray'la birlikte bir oyun oynamak]")
            return "Eray epeydir aynı sayfada, sıkıldım."

        with patch.dict(IM._state, {"brain": SimpleNamespace(inner_voice=iv)}), \
                patch.object(IM, "_busy", lambda: False):
            out = IM.think("test")
        check(out and "[istek" not in out, "düşünce etiketsiz")
        items = W.open_items()
        check(items and items[0]["metin"] == "Eray'la birlikte bir oyun oynamak" and items[0]["kaynak"] == "ic_ses",
              "iç ses düşüncesinin istek alanı will.desire'a gider")
        W2, _ = _fresh("icses2")
        with patch.dict(IM._state, {"brain": SimpleNamespace(inner_voice=lambda *a, **k: "Sakin bir gün.")}), \
                patch.object(IM, "_busy", lambda: False):
            IM.think("test")
        check(not W2.open_items(), "istek etiketi yoksa istek yok (kelimeyle istek çıkarılmaz)")


def consciousness_line():
    with flag(True):
        W, _P = _fresh("bilinc")
        from core.nervous_system import consciousness as C

        d = W.desire("Eray'la bir film izlemek " + "çok " * 40, 0.9)
        W.propose(d["id"])
        W.on_answer(d["id"], _cevap("ret", "hayır"))
        for i in range(8):
            x = W.desire(f"başka bir istek {i} " + "uzun " * 30, 0.5)
            W.propose(x["id"])
        block = C.snapshot().prompt_block()
        check("Açık isteğin" in block and "Eray reddetti" in block, "bilinç bloğunda müzakere satırı")
        check(len(block) <= C.BLOCK_MAX and "Son cümlelerin" in block, "irade satırı bloğu şişirmez")
    with flag(False):
        block = C.snapshot().prompt_block()
        check("Açık isteğin" not in block, "bayrak kapalı: satır yok")


def persona_rules():
    import yaml

    raw = yaml.safe_load((ROOT / "config" / "persona.yaml").read_text(encoding="utf-8"))
    ident = raw["irade"]   # final-review I-4: irade tarifi ayrı anahtarda, yalnız bayrak açıkken kimliğe girer
    for word in ("Yağ çekme", "tartışma", "diretme", "geçiştirme", "Sayaç yok", "acil", "teklif", "[tavir"):
        check(word.casefold() in ident.casefold(), f"persona irade tarifi: {word}")
    ir = raw["ic_dunya"]["irade"]
    check(ir["istek_tau_sn"] > 0 and 0 < ir["unutma_esigi"] < 1, "irade sönme değerleri ic_dunya'da")
    check(raw["ic_dunya"]["besleme"]["istek"] > 0 and raw["ic_dunya"]["besleme"]["istek_surekli"] > 0, "öneri beslemesi")


# ------------------------------------------------------------------------------------------------ fix round 1
_LONG_OFFER = ("[teklif: karşılığında bu akşam sana hiç laf atmam, sessizce yanında oturur, istediğin diziyi açarım. "
               "Söz! Gerçekten!]")


def _chunks(text):
    for piece in text.split(" "):
        yield SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content=piece + " "))])


def _spoken_through_pipeline(text):
    """Gerçek akış bölücüsü (`Jarvis._stream_completion`) + `_wrap_directives` + `clean_text_for_speech`: TTS'e ne gider?"""
    from core.brain import Jarvis
    from core.turn.speech import _wrap_directives
    from voice.speaker import clean_text_for_speech

    heard = []
    wrapped = _wrap_directives(lambda s: heard.append(clean_text_for_speech(s)))
    fake = SimpleNamespace(client=SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(
        create=lambda **kw: _chunks(text)))))
    with patch("jarvis_bridge.set_emotion", lambda *a, **k: None):
        raw =Jarvis._stream_completion(fake, [], wrapped, None)
    return " ".join(h for h in heard if h), raw


def fix1_tags_never_spoken():
    samples = [
        "Hadi ama bir bölüm daha! [tavir: diretme]",
        "Peki ama bir bölüm. [tavir: yağ çekme] " + _LONG_OFFER,
        "Peki, sen bilirsin. [tavir: gecistirme] [teklif: bugün sana laf atmam]",
        "Bir bölüm daha izlesek mi? [tavir: yag_cekme][teklif: karşılığında sessiz dururum. Söz!]",
        "Tamam ya. [tavir:diretme",
        "Bir şey diyeceğim. [istek: 0.7 | dışarı çıkmak. Hemen!]",
    ]
    for s in samples:
        said, raw = _spoken_through_pipeline(s)
        low = said.casefold()
        check(not any(k in low for k in ("tavir", "tavır", "teklif", "istek", "söz!", "diziyi", "sessiz dururum",
                                           "dışarı", "çekme", "diretme", "gecistirme")), f"etiket sesli okunmaz: {said!r}")
        check(said.strip(), f"etiketten önceki söz okunur: {s!r} → {said!r}")
        check("[" in raw, "ham cevap etiketi taşır (note_reply için)")
    from core.lucy_presence import parse_directives
    from voice.speaker import clean_text_for_speech

    for s in ("Peki. " + _LONG_OFFER, "Hadi ya [tavir: diretme]", "Olmaz [teklif: yarım kalmış bir teklif"):
        check("teklif" not in parse_directives(s)[0] and "tavir" not in parse_directives(s)[0], f"parse_directives: {s}")
        for fish in (False, True):
            out = clean_text_for_speech(s, fish_tags=fish)
            check("teklif" not in out and "tavir" not in out and "laf atmam" not in out, f"TTS temizliği: {out!r}")
    from core.mind import will as W

    check(W._TEKLIF_RE.pattern.count("80") == 1, "teklif etiketi en çok 80 karakter")
    ident = (ROOT / "config" / "persona.yaml").read_text(encoding="utf-8")
    check("teklifini kısa" in ident, "persona: teklif kısa")


def fix1_tags_not_stored():
    """Sohbet paneli / konsol / DB / bellek temiz metni görür; ham metin yalnız note_reply'a gider."""
    from core import brain as B
    from core import brain_context as BC
    import queue
    import threading

    with flag(True):
        W, _P = _fresh("fix1_kayit")
        d = W.desire("bir bölüm daha izlemek", 0.9)
        W.propose(d["id"])
        W.on_answer(d["id"], _cevap("ret", "hayır"))
        j = object.__new__(B.Jarvis)
        j._agent_local = threading.local()
        j._session_min_id = 0
        j._learn_queue = queue.Queue()
        j.available_tools, j.mcp_tool_names, j.tool_definitions = [], set(), []
        j.scheduler = SimpleNamespace(list_jobs=lambda limit=6: [])
        j.tasks = SimpleNamespace(list_tasks=lambda: [])
        j._wants_job_management = lambda message: False
        reply = "Ama çok istiyorum! [tavir: yag_cekme] " + _LONG_OFFER
        fake = SimpleNamespace(client=SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(
            create=lambda **kw: _chunks(reply)))))
        j._stream_completion = lambda m, s, c=None: B.Jarvis._stream_completion(fake, m, s, c)
        saved, remembered, spoken = [], [], []
        with patch.object(B, "get_history", return_value=[]), \
                patch.object(B, "save_message", lambda role, text, *a, **k: saved.append((role, text))), \
                patch.object(B, "format_memory_context", return_value=""), \
                patch.object(BC, "format_self_awareness_context", return_value=""), \
                patch.object(BC, "get_runtime_summary", return_value=""), \
                patch.object(B._mood, "tick_turn"), patch.object(B._mood, "on_user_message", return_value={}), \
                patch.object(B._mood, "emotion_axes", return_value={}), patch.object(B._mood, "on_lucy_reply"), \
                patch("core.emotion_sync.push"), patch("core.jealousy_guard.mark_activity"), \
                patch("core.inner_monologue.note_user_activity"), patch("core.repair_loop.after_user_message"), \
                patch("core.mind.remember", lambda text, *a, **k: remembered.append(text)), \
                patch("jarvis_bridge.set_emotion", lambda *a, **k: None):
            out = j.ask("hayır dedim ya", on_sentence=spoken.append, fast_lane=True)
        for where, text in (("dönüş", out), ("DB", " ".join(t for r, t in saved if r == "assistant")),
                            ("bellek", " ".join(remembered)), ("ses", " ".join(spoken))):
            check(text and "[" not in text and "teklif" not in text and "laf atmam" not in text,
                  f"{where} etiket görmez: {text!r}")
        check("Ama çok istiyorum!" in out, f"söz korunur: {out!r}")
        item = W.open_items()[0]
        check(item["tavir"] == "yag_cekme", "ham etiket yine de irade'ye ulaştı (note_reply)")


def fix1_race_both_orders():
    """Sesli kipte anlama Lucy'nin cevabından SONRA bitebilir: tavır kaybolmaz. İki sıra da aynı sonuç."""
    with flag(True):
        # 1) önce anlama (müzakere), sonra cevap
        W, _P = _fresh("yaris1")
        d = W.desire("birlikte şarkı söylemek", 0.9)
        W.propose(d["id"])
        W.on_answer(d["id"], _cevap("ret", "hayır"))
        W.note_reply("Ama lütfen! [tavir: diretme] [teklif: sonra sana sessiz dururum]")
        a = W.open_items()[0]
        # 2) önce cevap (etiket bekler), sonra anlama
        W2, _ = _fresh("yaris2")
        d2 = W2.desire("birlikte şarkı söylemek", 0.9)
        W2.propose(d2["id"])
        check(W2.note_reply("Ama lütfen! [tavir: diretme] [teklif: sonra sana sessiz dururum]") == "",
              "müzakere yok: etiket şimdilik bir şey yapmaz")
        check(W2.open_items()[0]["durum"] == "onerildi", "etiket tek başına ret doğurmaz")
        W2.on_answer(d2["id"], _cevap("ret", "hayır"))
        b = W2.open_items()[0]
        check(a["durum"] == b["durum"] == "muzakere" and a["tavir"] == b["tavir"] == "diretme"
              and a["teklif"] == b["teklif"] == "sonra sana sessiz dururum", f"iki sıra aynı: {a['tavir']}/{b['tavir']}")
        # geçiştirme bekleyen etiketle de ukde olur
        W3, _ = _fresh("yaris3")
        d3 = W3.desire("pencerede oturmak", 0.8)
        W3.propose(d3["id"])
        W3.note_reply("Peki. [tavir: gecistirme]")
        W3.on_answer(d3["id"], _cevap("ret", "hayır"))
        check(W3.grudges() and not W3.open_items(), "bekleyen geçiştirme ret okununca ukde olur")
        # kabul okunursa bekleyen etiket düşer
        W4, _ = _fresh("yaris4")
        d4 = W4.desire("pencerede oturmak", 0.8)
        W4.propose(d4["id"])
        W4.note_reply("Hadi ama. [tavir: diretme]")
        check(W4.on_answer(d4["id"], _cevap("kabul", "olur")) == "kabul" and not W4.open_items(),
              "kabulde bekleyen tavır uygulanmaz")
        # anlama kanıtsız döndüyse bekleyen etiket düşer (sonraki bir ret eski tavrı almaz)
        W5, P5 = _fresh("yaris5")
        d5 = W5.desire("pencerede oturmak", 0.8)
        qid = W5.propose(d5["id"])["soru_id"]
        W5.note_reply("Hadi ama. [tavir: diretme]")
        W5.handle_understanding(_anlam(None), "hmm")
        W5.on_answer(d5["id"], _cevap("ret", "hayır"))
        check(W5.open_items()[0]["tavir"] == "", "kanıtsız anlamadan sonra bayat tavır uygulanmaz")
        check(P5.get(qid) is not None, "soru kaydı duruyor")


def fix1_tags_only_reply():
    """Yalnız `[tavir: …]` olan cevap (Lucy bir şey demeden tavır seçti) yine irade'ye ulaşır; söz sayılmaz."""
    from core import brain as B
    from core import brain_context as BC
    import queue
    import threading

    with flag(True):
        W, _P = _fresh("yalniz_etiket")
        d = W.desire("bir oyun oynamak", 0.9)
        W.propose(d["id"])
        W.on_answer(d["id"], _cevap("ret", "hayır"))
        j = object.__new__(B.Jarvis)
        j._agent_local = threading.local()
        j._session_min_id = 0
        j._learn_queue = queue.Queue()
        j.available_tools, j.mcp_tool_names, j.tool_definitions = [], set(), []
        j.scheduler = SimpleNamespace(list_jobs=lambda limit=6: [])
        j.tasks = SimpleNamespace(list_tasks=lambda: [])
        j._wants_job_management = lambda message: False
        j._stream_completion = lambda *a, **k: "[tavir: gecistirme]"
        saved = []
        with patch.object(B, "get_history", return_value=[]), \
                patch.object(B, "save_message", lambda role, text, *a, **k: saved.append((role, text))), \
                patch.object(B, "format_memory_context", return_value=""), \
                patch.object(BC, "format_self_awareness_context", return_value=""), \
                patch.object(BC, "get_runtime_summary", return_value=""), \
                patch.object(B._mood, "tick_turn"), patch.object(B._mood, "on_user_message", return_value={}), \
                patch.object(B._mood, "emotion_axes", return_value={}), patch.object(B._mood, "on_lucy_reply"), \
                patch("core.emotion_sync.push"), patch("core.jealousy_guard.mark_activity"), \
                patch("core.inner_monologue.note_user_activity"), patch("core.repair_loop.after_user_message"), \
                patch("core.mind.remember", lambda *a, **k: None):
            out = j.ask("hayır", on_sentence=lambda s: None, fast_lane=True)
        check(out == "" and not [t for r, t in saved if r == "assistant"], "yalnız etiket: söz yok, kayıt yok")
        check(W.grudges(), "yalnız etiket cevabı yine irade'ye ulaştı (ukde)")


def fix1_flag_off_unchanged():
    with flag(False):
        W, _P = _fresh("kapali")
        d = W.desire("bir oyun oynamak", 0.9)
        W.propose(d["id"])
        W.on_answer(d["id"], _cevap("ret", "hayır"))
        from core.turn import speech
        from mind import turn_control as TC

        with patch("core.mind.remember", lambda *a, **k: None):
            speech.remember_reply("Peki. [tavir: gecistirme]")
        check(not W.grudges() and W.open_items()[0]["tavir"] == "", "bayrak kapalı: note_reply çalışmaz")
        W2, _ = _fresh("kapali2")
        d2 = W2.desire("bir oyun oynamak", 0.9)
        qid = W2.propose(d2["id"])["soru_id"]
        TC._apply_will(_anlam({"soru_id": qid, "tur": "ret", "alinti": "hayır", "guven": 0.9}), "hayır")
        check(W2.open_items()[0]["durum"] == "onerildi", "bayrak kapalı: _apply_will çalışmaz")


def main():
    for fn in (fix1_tags_never_spoken, fix1_tags_not_stored, fix1_race_both_orders, fix1_tags_only_reply,
               fix1_flag_off_unchanged, schema_v8, transitions, ukde_and_persistence, decay_natural, k1_refusal_binds_when_away,
               no_negotiation_in_emergency, k2_offer_is_promise, reply_tags, proposal_never_calls_tools,
               understanding_gate, initiative_wiring, inner_thought_desire, consciousness_line, persona_rules):
        fn()
    print(f"IRADE TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
