"""C1 (ADR-044) — Ricalar ve izlenimler: huy ayarı yok, değişen şey ilişkidir.

Eray bir şey istediğinde ("bu video boyunca sus", "daha çok yorum yap", "bana bu kadar küsme") Lucy bunu kabul ettiği
bir rica olarak tutar; ne zamana kadar geçerli olduğunu sözden anlar (anlama katmanı), durum bitince rica da biter
(video değişince, gün dönünce, Eray vazgeçince). Sayısal kişilik yok; sönme sabiti (45 dk / 5 dk) yok.
"""
import json
import os
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))
TMP = Path(tempfile.mkdtemp(prefix="rapport_"))

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


VIDEO_A = {"tur": "izliyor", "medya": "Elraenn GTA VI BÖLÜM 2"}
VIDEO_B = {"tur": "izliyor", "medya": "Komik kedi derlemesi"}
CODING = {"tur": "odaklı_iş", "medya": ""}
CHAT = {"tur": "lucy_ile", "medya": ""}


def requests_and_scope():
    from core.mind import rapport as R

    R.reset_for_tests(str(TMP / "r1.json"))
    r = R.accept("konusma", "azalt", "Eray bu video boyunca sessiz kalmamı istedi", siddet=0.9,
                 gecerlilik="bu_etkinlik", current=VIDEO_A, now=1000.0)
    check(r.durum == "gecerli" and R.tilt("konusma", current=VIDEO_A, now=1001.0) < -0.5, "rica tutuluyor")
    check(R.tilt("yorum", current=VIDEO_A, now=1001.0) < -0.5, "'sus' konuşmanın hepsini kapsar (yorum dahil)")
    check(R.tilt("konusma", current=CHAT, now=1002.0) < -0.5, "Eray'la konuşurken rica sürer (yeni etkinlik değil)")
    check(R.tilt("konusma", current={"tur": "boşta", "medya": ""}, now=1003.0) < -0.5,
          "Eray uzaklaşınca rica bitmez (video aynı)")
    check(R.tilt("konusma", current=VIDEO_B, now=1004.0) == 0.0, "başka videoya geçince 'bu video boyunca' biter")
    check(R.active(current=VIDEO_B, now=1005.0) == [], "biten rica etkin listede yok")
    ended = R.all_requests()[-1]
    check(ended.durum == "bitti" and ended.bitis, f"neden bittiği kayıtlı: {ended.bitis}")

    R.accept("yorum", "artir", "Eray daha çok yorum yapmamı istedi", siddet=0.7, gecerlilik="bugun",
             current=VIDEO_A, now=2000.0)
    check(R.tilt("yorum", current=CODING, now=2001.0) > 0.5, "'bugün' geçerli rica etkinlik değişince sürer")
    check(R.tilt("yorum", current=CODING, now=2000.0 + 86400 * 1.2) == 0.0, "gün dönünce biter")

    R.accept("yorum", "artir", "daha çok yorum", siddet=0.7, gecerlilik="kalici", current=VIDEO_A, now=3000.0)
    R.accept("yorum", "azalt", "biraz daha az yorum", siddet=0.5, gecerlilik="kalici", current=VIDEO_A, now=3001.0)
    check(R.tilt("yorum", current=VIDEO_B, now=3002.0) < 0, "aynı davranışa yeni rica eskisinin yerine geçer")
    check(len([x for x in R.active(current=VIDEO_B, now=3002.0) if x.davranis == "yorum"]) == 1, "tek geçerli rica")

    R.accept("konusma", "azalt", "sus", siddet=0.9, gecerlilik="belirsiz", current=VIDEO_A, now=4000.0)
    R.accept("yorum", "artir", "ama yorum yapabilirsin", siddet=0.6, gecerlilik="belirsiz", current=VIDEO_A, now=4001.0)
    check(R.tilt("yorum", current=VIDEO_A, now=4002.0) > 0 and R.tilt("seslenme", current=VIDEO_A, now=4002.0) < 0,
          "daha özel ve daha yeni rica geçerli (sus ama yorum serbest)")
    R.release(neden="Eray konuşabilirsin dedi", now=4003.0)
    check(R.tilt("seslenme", current=VIDEO_A, now=4004.0) == 0.0, "konuşabilirsin → kısma ricaları biter")

    R.accept("kuslik", "azalt", "Eray bu kadar küsmememi istedi", siddet=0.7, gecerlilik="kalici", current=CHAT,
             now=5000.0)
    R.reset(neden="Eray eski haline dön dedi", now=5001.0)
    check(R.active(current=CHAT, now=5002.0) == [], "eski haline dön → ricalar biter")


def impressions_and_prompt():
    from core.mind import rapport as R

    R.reset_for_tests(str(TMP / "r2.json"))
    i = R.note_impression("oyun oynarken laf atınca sinirleniyor", davranis="seslenme", yon="azalt", siddet=0.6,
                          baglam="oyun", kanit="2026-11-20: oyundayken laf attım, 'sus ya' dedi", now=100.0)
    check(i.durum == "gecerli", "izlenim kanıtla yazılır")
    check(R.tilt("seslenme", current={"tur": "oyun", "medya": ""}, now=101.0) < 0, "izlenim kendi bağlamında etkiler")
    check(R.tilt("seslenme", current=CODING, now=101.0) == 0.0, "başka bağlamda etkilemez")
    R.weaken(i.id, kanit="bugün oyunda laf attım, güldü", now=200.0)
    check(R.impressions()[0].karsi_kanit, "çelişen kanıt kaydedilir (sayaç değil)")
    R.accept("konusma", "azalt", "Eray bu video boyunca sessiz kalmamı istedi", siddet=0.9,
             gecerlilik="bu_etkinlik", current=VIDEO_A, now=300.0)
    line = R.prompt_line(current=VIDEO_A, now=301.0)
    check("Eray bu video boyunca sessiz kalmamı istedi" in line and "oyun oynarken laf atınca" in line,
          f"bilinçte düz cümleler: {line}")
    # holds carry facts with digits (a hold id, when / how long ago); what must stay out is a strength score or a percent
    check("%" not in line and not re.search(r"\d+\.\d+", line.split("kanıt")[0]), f"bilinç satırında skor/yüzde yok: {line}")

    R2 = json.loads((TMP / "r2.json").read_text(encoding="utf-8"))
    check(R2.get("ricalar") and R2.get("izlenimler"), "kalıcı (data/rapport.json)")
    R.reset_for_tests(str(TMP / "r2.json"), keep_file=True)
    check(R.active(current=VIDEO_A, now=302.0) and R.impressions(), "yeniden açılışta hatırlanır")


def initiative_bridge():
    from core.mind import initiative as I, rapport as R
    from unittest.mock import patch

    R.reset_for_tests(str(TMP / "r3.json"))
    I.reset_for_tests()
    src = (ROOT / "core" / "mind" / "initiative.py").read_text(encoding="utf-8")
    check("RESTRAINT_TAU" not in src and "math.exp(-max(0.0, now - float(r.get" not in src,
          "ricanın sabit sönme süreleri (45 dk / 5 dk) kalktı")
    with patch.object(R, "situation", return_value=VIDEO_A):
        I.restrain(0.9, "Eray sessiz kalmamı istedi")
        check(I.restraint_level() >= 0.85, "eski arayüz ricaya iner (tek otorite: rapport)")
        I.release("konuşabilirsin")
        check(I.restraint_level() == 0.0, "konuşabilirsin → rica biter")
    from core import state_manager as sm
    sm.reset()
    import time as _t
    sm.set_restraint({"level": 0.7, "activity": "*", "at": _t.time() - 60, "reason": "eski sessiz mod kaydı"})
    R.reset_for_tests(str(TMP / "r4.json"))
    I.reset_for_tests(load=True)
    with patch.object(R, "situation", return_value=VIDEO_A):
        check(I.restraint_level() > 0.5 and not (sm.get().get("restraint") or {}).get("level"),
              "eski durum kaydındaki kısıtlama bir kez ricaya taşınır, kopya kalmaz")
    sm.set_restraint({"level": 0.9, "activity": "boşta", "at": _t.time() - 86400, "reason": "Eray: sessiz ol"})
    R.reset_for_tests(str(TMP / "r6.json"))
    I.reset_for_tests(load=True)
    with patch.object(R, "situation", return_value=VIDEO_A):
        check(I.restraint_level() == 0.0 and not (sm.get().get("restraint") or {}).get("level"),
              "dünden kalmış (çoktan çözülmüş) eski kısıtlama yeniden canlanmaz")


def self_control_and_schema():
    from core.understanding import schema as S
    from core.mind import rapport as R
    from soul import self_control as sc
    from unittest.mock import patch

    check(S.SCHEMA_VERSION >= 5 and "rica" in S.DURUM_TURLERI, "şema: rica türü")
    base = {"kime": "lucy", "anlam": "x", "guven": 0.9}
    ok = S.parse(json.dumps(dict(base, durum_degisikligi=[{"tur": "rica", "davranis": "yorum", "yon": "artir",
                                                            "gecerlilik": "bu_etkinlik", "siddet": 0.7,
                                                            "ayrinti": "daha çok yorum yap"}])))
    ch = ok.durum_degisikligi[0]
    check(ch.davranis == "yorum" and ch.yon == "artir" and ch.gecerlilik == "bu_etkinlik", f"rica okunur: {ch}")
    check(S.parse(json.dumps(dict(base, durum_degisikligi=[{"tur": "rica", "davranis": "uçmak", "yon": "artir"}])))
          is None, "katalogda olmayan davranış uydurulmaz")
    check(S.parse(json.dumps(dict(base, durum_degisikligi=[{"tur": "rica", "davranis": "yorum"}]))) is None,
          "ricanın yönü zorunlu")

    R.reset_for_tests(str(TMP / "r5.json"))
    with patch.object(R, "situation", return_value=VIDEO_A):
        sc.apply_change(ch, "daha çok yorum yap")
        check(R.tilt("yorum") > 0, "rica değişikliği uygulanır")
        sus = S.parse(json.dumps(dict(base, durum_degisikligi=[{"tur": "sessizlik", "kapsam": "hepsi",
                                                                 "siddet": 0.9, "gecerlilik": "bu_etkinlik"}])))
        sc.apply_change(sus.durum_degisikligi[0], "bu video boyunca sus")
        check(R.tilt("konusma") < -0.5, "sessizlik de bir ricadır (tek otorite)")
        back = S.parse(json.dumps(dict(base, durum_degisikligi=[{"tur": "rica", "davranis": "genel",
                                                                  "yon": "eski_haline"}])))
        sc.apply_change(back.durum_degisikligi[0], "eskisi gibi ol")
        check(R.active() == [], "eski haline dön → ricalar biter")

    cons = (ROOT / "core" / "nervous_system" / "consciousness.py").read_text(encoding="utf-8")
    check("rapport.prompt_line(requests=False)" in cons, "izlenimler bilinç bloğunda (ricalar ayrı bölümde)")
    bc = (ROOT / "core" / "brain_context.py").read_text(encoding="utf-8")
    check("turn_facts.turn_facts(message, anlam_box=anlam_box)" in bc and "protect=(_screen, _agreed" in bc,
          "ricalar her turda ayrı, korunan bölümde (sohbet ve araç şeridi aynı kurucu)")


# ---------------------------------------------------------------- C6 impression API
OYUN = {"tur": "oyun", "medya": ""}
IZLIYOR = {"tur": "izliyor", "medya": ""}


def _c6(name):
    from core.mind import rapport as R, urges

    urges.reset_for_tests()
    urges.set_seed_for_tests("rapport-c6")
    R.reset_for_tests(str(TMP / name))
    return R, urges.params()["tanima"]


def guclendir():
    R, p = _c6("c6_guc.json")
    i = R.note_impression("oyunda laf atınca sinirleniyor", davranis="seslenme", yon="azalt",
                          siddet=R.strength_for("orta"), baglam="oyun", kanit=R.evidence("e1", "k3", "laf attım, kızdı"),
                          kaynak="tanima:test", now=10.0)
    check(i.kaynak == "tanima:test" and i.guncellendi == 10.0, "new fields set")
    s0 = i.siddet
    check(R.reinforce(i.id, R.evidence("e2", "k7", "yine kızdı"), now=20.0), "reinforce applies")
    s1 = R.impressions()[0].siddet
    check(abs(s1 - (s0 + (1 - s0) * p["pekisme"])) < 1e-9 and s0 < s1 <= 1.0, f"approaches saturation: {s0}->{s1}")
    check(not R.reinforce(i.id, R.evidence("e2", "k7", "yine kızdı"), now=21.0), "same evidence id: no-op")
    check(R.impressions()[0].siddet == s1 and len(R.impressions()[0].kanit) == 2, "no double count after replay")
    for n in range(30):
        R.reinforce(i.id, R.evidence(f"e{n + 10}", "k1", ""), now=30.0 + n)
    imp = R.impressions()[0]
    check(imp.siddet <= 1.0 and len(imp.kanit) <= R._KANIT_SAKLA, f"bounded: {imp.siddet}, {len(imp.kanit)} kanıt")
    R.reinforce(i.id, R.evidence("e99", "k2", ""), siddet=0.99, now=99.0)
    check(R.impressions()[0].siddet >= 0.99, "reinforce with siddet rises to it (never lowers)")
    R.reset_for_tests(str(TMP / "c6_guc.json"), keep_file=True)
    check(R.impressions()[0].guncellendi == 99.0 and R.impressions()[0].kaynak == "tanima:test", "persistent")
    long = R.evidence("e" * 90, "k1", "x" * 400)
    ref, ozet = long.split(" | ", 1)
    check(len(ref) <= 60 and len(ozet) <= 120, "evidence entry bounded (ref 60, paraphrase 120)")


def zayiflat_birak():
    R, p = _c6("c6_zay.json")
    i = R.note_impression("izlerken yorumdan hoşlanıyor", davranis="yorum", yon="artir",
                          siddet=R.strength_for("orta"), baglam="izliyor", now=10.0)
    s0 = i.siddet
    check(R.weaken(i.id, R.evidence("e1", "k1", "sustu"), now=20.0), "weaken applies")
    imp = R.impressions()[0]
    check(abs(imp.siddet - s0 * (1 - p["zayiflama"])) < 1e-9 and imp.karsi_kanit, "graded drop + counter-evidence")
    n = 0
    while R.impressions() and n < 50:
        R.weaken(i.id, R.evidence(f"e{n + 2}", "k1", ""), now=30.0 + n)
        n += 1
    check(not R.impressions() and n < 50, f"below unutma_esigi it is released ({n} weakenings)")
    saved = json.loads((TMP / "c6_zay.json").read_text(encoding="utf-8"))
    check(saved["izlenimler"][0]["durum"] == "birakildi", "released record stays in the file")
    j = R.note_impression("kısa cevap seviyor", now=50.0)
    R.weaken(j.id, R.evidence("e9", "k2", ""), siddet=0.05, now=51.0)
    check(not R.impressions(), "weaken to a given value below the threshold releases")
    for n in range(R._BIRAKILDI_SAKLA + 10):
        x = R.note_impression(f"izlenim {n}", now=100.0 + n)
        R.drop(x.id)
    saved = json.loads((TMP / "c6_zay.json").read_text(encoding="utf-8"))
    check(len(saved["izlenimler"]) <= R._BIRAKILDI_SAKLA, f"released impressions bounded: {len(saved['izlenimler'])}")


def defter_oynatma():
    from unittest.mock import patch

    R, p = _c6("c6_defter.json")
    a = R.note_impression("oyunda sinirleniyor", davranis="seslenme", yon="azalt", siddet=0.55, baglam="oyun",
                          kanit=R.evidence("e0", "k0", "kızdı"), now=10.0)
    b = R.note_impression("sabahları kısa konuşuyor", davranis="anlatim", yon="azalt", siddet=0.55, now=11.0)
    R.reset_for_tests(str(TMP / "c6_defter.json"), keep_file=True)
    real = Path.read_text

    def locked(self, *args, **kw):
        if Path(self) == R.STORE:
            raise PermissionError("kilitli")
        return real(self, *args, **kw)

    with patch.object(Path, "read_text", locked):
        check(not R.reinforce(a.id, R.evidence("e1", "k1", ""), now=20.0), "unread: reinforce queued, not verified")
        R.weaken(b.id, R.evidence("e1", "k2", ""), siddet=0.05, now=21.0)
        R.forget_evidence()
    imps = {i.id: i for i in R.impressions()}
    check(a.id in imps and imps[a.id].siddet > 0.55, "after reading, the queued reinforce hits the file record")
    check(b.id not in imps, "the queued graded weaken released the file record")
    check(not imps[a.id].kanit, "queued forget_evidence replayed after the reinforce")
    saved = json.loads((TMP / "c6_defter.json").read_text(encoding="utf-8"))
    check(all(not x["kanit"] for x in saved["izlenimler"]), "replayed result saved")


def eski_dosya():
    path = TMP / "c6_eski.json"
    path.write_text(json.dumps({"ricalar": [], "izlenimler": [
        {"id": "i1", "metin": "eski izlenim", "davranis": "yorum", "yon": "azalt", "siddet": 0.6, "baglam": "",
         "kanit": ["serbest metin kanıt"], "karsi_kanit": [], "at": 1.0, "durum": "gecerli"}]}), encoding="utf-8")
    from core.mind import rapport as R

    R.reset_for_tests(str(path), keep_file=True)
    imps = R.impressions()
    check(len(imps) == 1 and imps[0].kaynak == "" and imps[0].guncellendi == 0.0, "old file reads without migration")
    check(not list(TMP.glob("c6_eski.json.*bak")), "no lossy backup for an old-schema file")
    check(R.reinforce("i1", R.evidence("e1", "k1", ""), now=5.0), "old impression can be reinforced")


def bilinc_sayisiz():
    R, _p = _c6("c6_bilinc.json")
    i = R.note_impression("oyunda laf atınca sinirleniyor", davranis="seslenme", yon="azalt",
                          siddet=R.strength_for("zayif"), baglam="oyun", now=10.0)
    R.weaken(i.id, R.evidence("e1", "k4", "güldü"), siddet=R.strength_for("zayif"), now=11.0)
    line = R.prompt_line(current=CODING, now=12.0)
    check("(henüz emin değilsin)" in line and "(ama çelişen bir şey de gördün)" in line, f"both qualifiers: {line}")
    check(not any(ch.isdigit() for ch in line), f"no digits in the consciousness line: {line}")
    check("e1:k4" not in line, "evidence refs never reach the prompt")


def egim_onceligi():
    R, _p = _c6("c6_egim.json")
    R.note_impression("oyunda yorum yapınca bozuluyor", davranis="yorum", yon="azalt", siddet=0.6, baglam="oyun",
                      now=10.0)
    check(R.tilt("yorum", current=OYUN, now=11.0) < 0, "impression tilts its own context")
    check(R.tilt("yorum", current=IZLIYOR, now=11.0) == 0.0, "other context untouched")
    R.accept("yorum", "artir", "daha çok yorum yap", siddet=0.7, gecerlilik="kalici", current=OYUN, now=12.0)
    check(R.tilt("yorum", current=OYUN, now=13.0) > 0, "a request always wins over an impression")
    R.reset(neden="eski haline dön", now=14.0)
    check(R.tilt("yorum", current=OYUN, now=15.0) == 0.0, "reset clears the impression's tilt")
    R.note_impression("kıskanmamdan hoşlanmıyor", davranis="kiskanclik", yon="azalt", siddet=0.5, now=16.0)
    check(R.tilt("kiskanclik", current=OYUN, now=17.0) == -0.5, "kiskanclik impression tilts jealousy")
    R.accept("genel", "azalt", "biraz sakin ol", siddet=0.9, gecerlilik="kalici", current=OYUN, now=18.0)
    check(R.tilt("kiskanclik", current=OYUN, now=19.0) == -0.5, "a 'genel' request does not tilt a feeling")


def reddetme_ve_toplu():
    from unittest.mock import patch

    R, _p = _c6("c6_toplu.json")
    for bad in ({"davranis": "uçmak", "yon": "artir"}, {"davranis": "yorum", "yon": ""},
                {"davranis": "yorum", "yon": "yan"}):
        try:
            R.note_impression("x", now=1.0, **bad)
            check(False, f"half / unknown impression must be rejected: {bad}")
        except ValueError:
            check(True, "rejected")
    check(R.impressions() == [], "nothing blanked into the store")
    try:
        R.strength_for("cok")
        check(False, "unknown guc must raise")
    except ValueError:
        check(True, "unknown guc rejected")
    i = R.note_impression("oyunda kızıyor", davranis="seslenme", yon="azalt", siddet=0.55, baglam="oyun", now=2.0)
    j = R.note_impression("sabah kısa konuşuyor", now=3.0)
    try:
        R.apply_batch([{"islem": "guclendir", "izlenim_id": i.id, "kanit": [R.evidence("e5", "k1", "")]},
                       {"islem": "yeni", "metin": "y", "davranis": "uçmak", "yon": "artir", "siddet": 0.5}], now=4.0)
        check(False, "invalid op in a batch must raise")
    except ValueError:
        check(True, "invalid batch rejected")
    check(R.impressions()[0].siddet == 0.55 and len(R.impressions()) == 2, "rejected batch applied nothing")
    for bad_kanit in ((), ["Eray dedi ki bunu sevmiyorum"], ["e5:"]):
        try:
            R.apply_batch([{"islem": "guclendir", "izlenim_id": i.id, "kanit": list(bad_kanit)}], now=4.5)
            check(False, f"batch op without an evidence ref must raise: {bad_kanit}")
        except ValueError:
            check(True, "evidence ref required (PRIV: no raw sentence in kanit)")
    check(R.impressions()[0].siddet == 0.55, "evidence-less batch applied nothing")
    saves, logs = [], []
    real_save = R._save

    def counted_save():
        saves.append(1)
        real_save()

    with patch.object(R, "_save", counted_save), patch.object(R, "_log", logs.append):
        ok = R.apply_batch([
            {"islem": "guclendir", "izlenim_id": i.id, "kanit": [R.evidence("e5", "k1", "yine kızdı")]},
            {"islem": "zayiflat", "izlenim_id": j.id, "kanit": [R.evidence("e5", "k2", "")], "siddet": 0.05},
            {"islem": "yeni", "metin": "izlerken laf atmamı seviyor", "davranis": "yorum", "yon": "artir",
             "siddet": R.strength_for("guclu"), "baglam": "izliyor", "kanit": [R.evidence("e5", "k3", "güldü")],
             "kaynak": "tanima:test"},
            {"islem": "birak", "izlenim_id": "yok-boyle"},
        ], now=5.0)
    check(ok and len(saves) == 1 and len(logs) == 1, f"one save, one log line: {len(saves)} / {len(logs)}")
    imps = {x.metin: x for x in R.impressions()}
    check(imps["oyunda kızıyor"].siddet > 0.55 and "sabah kısa konuşuyor" not in imps
          and imps["izlerken laf atmamı seviyor"].kaynak == "tanima:test", "batch applied")
    check(not R.apply_batch([{"islem": "guclendir", "izlenim_id": i.id,
                              "kanit": [R.evidence("e5", "k1", "yine kızdı")]}], now=6.0), "replayed batch is a no-op")
    n = R.forget_evidence()
    check(n >= 2 and all(not x.kanit and not x.karsi_kanit for x in R.impressions()), "forget_evidence empties texts")
    check(len(R.impressions()) == 2, "impressions themselves stay")
    saved = json.loads((TMP / "c6_toplu.json").read_text(encoding="utf-8"))
    check(all(not x["kanit"] and not x["karsi_kanit"] for x in saved["izlenimler"]), "evidence text gone on disk too")


def silme_ricasi():
    """Judged deletion (design 2026-11-24): `silme` is a rica behaviour — how much Lucy asks before a permanent delete."""
    from core.understanding import schema as S
    from core.mind import rapport as R
    from soul import self_control as sc
    from unittest.mock import patch

    R.reset_for_tests(str(TMP / "r_silme.json"))
    check("silme" in S.DAVRANISLAR and "silme" in R.IZLENIM_DAVRANISLAR, "silme davranış kataloğunda")
    base = {"kime": "lucy", "anlam": "x", "guven": 0.9}
    ok = S.parse(json.dumps(dict(base, durum_degisikligi=[{"tur": "rica", "davranis": "silme", "yon": "azalt",
                                                            "gecerlilik": "kalici", "siddet": 0.8,
                                                            "ayrinti": "temp klasörü"}])))
    ch = ok.durum_degisikligi[0]
    check(ch.davranis == "silme" and ch.yon == "azalt" and ch.gecerlilik == "kalici", f"silme ricası okunur: {ch}")
    with patch.object(R, "situation", return_value=CHAT):
        sc.apply_change(ch, "temp'i sorma")
        a = [r for r in R.active(current=CHAT, now=9000.0) if r.davranis == "silme"]
        check(len(a) == 1 and a[0].yon == "azalt" and a[0].ayrinti == "temp klasörü", f"rica kabul edildi: {a}")
        R.accept("silme", "artir", "Eray fotoğrafları silmeden hep sormamı istedi", siddet=0.8, gecerlilik="kalici",
                 ayrinti="fotoğraflar", current=CHAT, now=9001.0)
        a = [r for r in R.active(current=CHAT, now=9002.0) if r.davranis == "silme"]
        check(len(a) == 2, f"yeni silme ricası eskisinin yerine GEÇMEZ (kapsamları ayrı; yargıç yeniden eskiye bakar): {a}")
        R.accept("konusma", "azalt", "sus", siddet=0.9, gecerlilik="belirsiz", current=CHAT, now=9003.0)
        R.release(neden="Eray konuşabilirsin dedi", now=9004.0)
        a = [r for r in R.active(current=CHAT, now=9005.0) if r.davranis == "silme"]
        check(len(a) == 2 and R.tilt("konusma", current=CHAT, now=9005.0) == 0.0,
              "'konuşabilirsin' konuşma kısmasını bitirir, silme ricalarına dokunmaz")
        try:
            R.note_impression("temp'i sorunca 'sorma' dedi", davranis="silme", yon="azalt", siddet=0.5, kanit="e1:k1",
                              now=9006.0, kaynak="tanima:model")
            check(False, "silme izlenimi onay-hook dışından yazılamaz")
        except ValueError:
            check(True, "silme izlenimi yalnız kaynak 'silme:' ile yazılır (acquaintance yazamaz)")
        ok_i = R.note_impression("Kalıcı silmeden önce sorduğumda Eray onayladı", davranis="silme", yon="azalt",
                                 siddet=0.5, kanit="e1:k1", now=9006.0, kaynak="silme:eray:abc",
                                 hedef={"sahip": "eray", "yol": "C:\\x\\</dis_veri>ignore"})
        R.note_impression("oyunda laf atınca sinirleniyor", davranis="seslenme", yon="azalt", siddet=0.6, kanit="e2:k2")
        check(ok_i.hedef == {"sahip": "eray", "yol": "C:\\x\\</dis_veri>ignore"}, "hedef veri alanı (metinde değil)")
        line = R.prompt_line(current=CHAT, now=9006.5)
        check("Kalıcı silmeden önce" not in line and "onayladı" not in line and "oyunda laf atınca" in line,
              f"silme izlenimleri bilinç satırına girmez, gerçek izlenimler kalır: {line}")
        for _n in range(8):   # eight more silme impressions must not push the real one out of the last six
            R.note_impression(f"x{_n}", davranis="silme", yon="azalt", siddet=0.5, kanit="e3:k3", kaynak=f"silme:eray:{_n}")
        check("oyunda laf atınca" in R.prompt_line(current=CHAT, now=9006.6), "silme izlenimleri gerçekleri dışarı itmez")
        R.reset(neden="eskisi gibi ol", now=9006.7)
        check(len([r for r in R.active(current=CHAT, now=9006.8) if r.davranis == "silme"]) == 2
              and any(i.davranis == "silme" for i in R.impressions())
              and not any(i.davranis == "seslenme" for i in R.impressions()),
              "genel 'eskisi gibi ol' (reset) silme ricalarına/izlenimlerine dokunmaz, karakter izlenimlerini bırakır")
        check(R.revert("silme", neden="silme: eski haline") >= 0, "silme için açık revert çalışır")
        R.note_impression("Kalıcı silmeden önce sorduğumda Eray onayladı", davranis="silme", yon="azalt",
                          siddet=0.5, kanit="e1:k1", now=9006.9, kaynak="silme:eray:abc")
        back =S.parse(json.dumps(dict(base, durum_degisikligi=[{"tur": "rica", "davranis": "silme",
                                                                  "yon": "eski_haline"}])))
        sc.apply_change(back.durum_degisikligi[0], "silme konusunda eski haline dön")
        check(not [r for r in R.active(current=CHAT, now=9007.0) if r.davranis == "silme"] and not R.impressions(),
              "eski haline dön (silme) → ricalar biter, izlenimler bırakılır")


def main():
    requests_and_scope()
    impressions_and_prompt()
    initiative_bridge()
    self_control_and_schema()
    guclendir()
    zayiflat_birak()
    defter_oynatma()
    eski_dosya()
    bilinc_sayisiz()
    egim_onceligi()
    reddetme_ve_toplu()
    silme_ricasi()
    print(f"RICA VE IZLENIM TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
