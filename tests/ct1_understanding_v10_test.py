"""CT1 / Task 3 — Anlama şema v10: tutum `baskasini_tercih` (B2) + `decide_interruption` "ekle" (B5, ADR-049).

Kayıt (2026-11-20): 20:07:47 "Kuzu, şu anki ekran kartı fiyatlarını bir araştırır mısın?" + 20:07:50 ARA "Not al sonra
bunu." → Anlama ikinci sözü ayrı hedef gördü, `decide_interruption` "yeni_istek" verdi, araştırma öldü ("Mevcut iş
bırakıldı"). Denetçi kararı (spec B5 bağlayıcı): yeni hedef eski işi iptal ETMEZ — ilgili ya da ilgisiz, süren işe
eklenir ("ekle"); iş yalnız açık durdur/vazgeçle biter ("onu boşver, şunu yap" → "yeni_istek"). Karar yapısal
alanlardan (hedefler + durum değişiklikleri; ADR-043), ayrı bir "ek mi" alanı yok.
20:12:31 "Of of biraz geminiyle bir şeyler yapmam lazım bir saniye." → Eray Lucy'nin yapabileceği bir işi başkasına
yaptırıyor (tutum `baskasini_tercih`; kıskançlık ilişkiden, tüketici Task 6).
- Sıra: başkasına → programı kapat → durdur/vazgeç → beklet → devam → yalnız hızlı → hedef ("ekle").
- `decide_turn` değişmez.
Ağ yok: anlam elle yazılmış JSON; birkaç saniye.
"""
import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="ct1_v10_"))
os.environ.setdefault("JARVIS_LOG_DIR", str(TMP))
os.environ["JARVIS_COMMITMENTS_FILE"] = str(TMP / "commitments.json")
os.environ.setdefault("JARVIS_RAPPORT_FILE", str(TMP / "rapport.json"))
os.environ.setdefault("JARVIS_LUCY_STATE_FILE", str(TMP / "lucy_state.json"))

import config.settings  # noqa: E402,F401 — .env'i override=True ile yükler; anahtarlar SONRA temizlenir

for _k in [k for k in os.environ if "_API_KEY" in k or k.startswith("AWS_")]:   # numbered Deploy keys, AWS too
    os.environ.pop(_k, None)

PASS = 0

ARASTIRMA = "Kuzu, şu anki ekran kartı fiyatlarını bir araştırır mısın?"
BASE = {"kime": "lucy", "anlam": "Eray bir şey söylüyor", "guven": 0.9, "cevap_gerekir": True,
        "bekleyen_sorular": [], "durum_degisikligi": [], "hedefler": [], "hizli_eylem": []}
NOT_AL = {"eylem": "not al", "nesne": "ekran kartı fiyatları araştırmasının sonucu", "yetenek": "bellek"}
OPERA = {"eylem": "kapat", "nesne": "Opera penceresi", "yetenek": "uygulama"}
YT = {"eylem": "aç", "nesne": "YouTube", "yetenek": "video"}


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def P(is_ids=None, **over):
    from core.understanding.schema import parse

    d = dict(BASE)
    d.update(over)
    a = parse(json.dumps(d, ensure_ascii=False), is_ids=is_ids)
    assert a is not None, f"geçersiz test anlamı: {over}"
    return a


def ekle_karari():
    from core.understanding.turn import decide_interruption as I

    # "Not al sonra bunu." — araştırma sürerken ya da Lucy cevap hazırlarken (spekülatif tur).
    a = P(anlam="Eray araştırma bitince sonucu not almamı istiyor", hedefler=[NOT_AL])
    check(I(a, False, "is7") == "ekle", f"süren işe yeni hedef → ekle (iş ölmez): {I(a, False, 'is7')}")
    check(I(a, False, "") == "ekle", "spekülatif tur (süren iş yok) da ekle")
    check(I(a, True, "is7") == "ekle", "duraklatılmış işte de ekle (iş bırakılmaz)")
    # "Bir de opera penceresini kapatır mısın?" — not yazma sürerken; ilgisiz yeni iş de eklenir (ADR-049).
    check(I(P(hedefler=[OPERA]), False, "is7") == "ekle", "ilgisiz yeni iş de ekle")
    # Hedefsiz söz: bugünkü yollar.
    check(I(P(cevap_gerekir=False), False, "is7") == "surdur", "hedefsiz geri bildirim → surdur")
    check(I(P(), False, "is7") == "durum", "hedefsiz soru → durum")
    check(I(P(kime="baska", hedefler=[NOT_AL]), False, "is7") == "surdur", "başkasına söylenen söz işi etkilemez")
    # Beklet / devam / kapat eklemeden önce.
    check(I(P(hedefler=[NOT_AL], durum_degisikligi=[{"tur": "beklet"}]), False, "is7") == "duraklat",
          "beklet eklemeden önce")
    check(I(P(hedefler=[NOT_AL], durum_degisikligi=[{"tur": "devam_et"}]), True, "is7") == "devam",
          "devam_et eklemeden önce")
    check(I(P(hedefler=[NOT_AL], durum_degisikligi=[{"tur": "programi_kapat"}], guven=0.95), False, "is7") == "kapan",
          "programı kapatma her şeyden önce")


def vazgec_yeni_istek():
    from core.understanding.turn import decide_interruption as I

    # "Onu boşver, YouTube'u aç." — açık vazgeç/durdur + hedef: iş bırakılır, yeni istek yapılır.
    for ch in ([{"tur": "durdur"}], [{"tur": "vazgec", "is_id": "is7"}], [{"tur": "vazgec"}]):
        a = P(is_ids={"is7"}, hedefler=[YT], durum_degisikligi=ch)
        check(I(a, False, "is7") == "yeni_istek", f"vazgeç/durdur + hedef → yeni_istek ({ch})")
    check(I(P(durum_degisikligi=[{"tur": "durdur"}]), False, "is7") == "durdur", "hedefsiz durdur → durdur")
    # Yalnız BAŞKA bir açık işten vazgeçip yeni şey istemek: o iş kapanır, süren iş sürer, istek eklenir.
    a = P(is_ids={"is1", "is7"}, hedefler=[YT], durum_degisikligi=[{"tur": "vazgec", "is_id": "is1"}])
    check(I(a, False, "is7") == "ekle", f"başka işten vazgeç + hedef → süren iş sürer, ekle: {I(a, False, 'is7')}")


def hizli_ve_ekle():
    """M4: yalnız hızlı iş (hedef onu tekrarlıyor) EKLEMEDEN ÖNCE karara bağlanır — hızlı iş anında yapılır ve süren iş
    sürer (beyin turuna eklemek onu geciktirirdi); hızlı iş + BAŞKA bir hedef → ekle (iş yine ölmez)."""
    from core.understanding.turn import decide_interruption as I

    dup = dict(hizli_eylem=[{"ad": "uygulama_ac", "nesne": "spotify"}],
               hedefler=[{"eylem": "aç", "nesne": "Spotify", "yetenek": "uygulama"}])
    check(I(P(**dup), False, "is7") == "hizli", "hızlı işi tekrarlayan hedef → hizli (ekle değil)")
    more = dict(dup, hedefler=dup["hedefler"] + [{"eylem": "söyle", "nesne": "hava durumu", "yetenek": "web"}])
    check(I(P(**more), False, "is7") == "ekle", "hızlı iş + başka hedef → ekle")
    check(I(P(hizli_eylem=[{"ad": "ses_kis", "nesne": ""}]), False, "is7") == "hizli", "yalnız hızlı iş → hizli")


def decide_turn_degismez():
    from core.understanding.turn import decide_turn

    check(decide_turn(P(hedefler=[NOT_AL])) == "cevap", "yeni sözde (iş yokken) hedef → cevap")
    check(decide_turn(P(hedefler=[YT], durum_degisikligi=[{"tur": "durdur"}])) == "cevap", "decide_turn aynen")


def tutum_baskasini_tercih():
    from core.understanding import schema as S

    check("baskasini_tercih" in S.TUTUM_TURLERI, "tutum türlerinde baskasini_tercih var")
    a = P(tutum=[{"tur": "baskasini_tercih", "siddet": 0.6}])
    check([(t.tur, t.siddet) for t in a.tutum] == [("baskasini_tercih", 0.6)], f"şiddetiyle okunur: {a.tutum}")
    check("baskasini_tercih 0.6" in a.summary(), "summary tutumu gösterir")
    from core.understanding.schema import parse

    bad = dict(BASE, tutum=[{"tur": "kiskanclik", "siddet": 0.6}])
    check(parse(json.dumps(bad, ensure_ascii=False)) is None, "bilinmeyen tutum hâlâ None")


def doing_now_spekulatif():
    from core.turn.interruption import doing_now

    su_an = doing_now(ARASTIRMA, "", "")["lucy_su_an"]
    check(f"«{ARASTIRMA}»" in su_an, f"spekülatif tur sözü alıntılar: {su_an}")
    check("süren bir iş yok" in su_an, "süren iş olmadığı açık (eski sözleşme)")
    check("cevap hazırlıyor" in su_an, f"nötr: Lucy cevap hazırlıyor: {su_an}")
    check("ek olabilir" not in su_an and "isteğ" not in su_an, f"yönlendirme yok, her söz 'istek' değil: {su_an}")
    run = doing_now(ARASTIRMA, "web araması", "is7")["lucy_su_an"]
    check("is7" in run and "şu an çalışıyor" in run, f"süren iş dalı aynı: {run}")


def istem():
    from core import understanding as U

    s = U.SYSTEM
    check("ek_istek" not in s, "ek_istek alanı istemde yok (karar hedef + açık vazgeçten)")
    i = s.index("- hedefler:")
    blok = s[i:s.index("- ton:")]
    check("lucy_su_an" in blok and "bırakmak DEĞİLDİR" in blok, "yeni istek şu anki işi bırakmak değildir")
    check("vazgec ya da durdur yazma" in blok, "açık bırakma yoksa vazgec/durdur yazılmaz")
    check("baskasini_tercih=" in s, "istem tutum baskasini_tercih'i anlatır")
    j = s.index("baskasini_tercih=")
    check("yapay zekâ" in s[j:j + 400], "başka bir yapay zekâya yaptırmak tarif edilir")
    check("değildir.Lucy" not in s, "M3: cümleler arasında boşluk")
    check("Claude" not in s and "kendisini geliştirmek" not in s, "M7: derlem cevabına yakın özel örnek yok")


def surum():
    from core.understanding import schema as S

    check(S.SCHEMA_VERSION >= 10, f"şema sürümü ≥ 10 (v11: step 5 U): {S.SCHEMA_VERSION}")
    a = P(ciddi=True, ek_istek=True)
    check(a.surum == S.SCHEMA_VERSION and a.ciddi is True, "eski/ek alanlı çıktı geçerli, güncel sürümle etiketlenir")
    check(not hasattr(a, "ek_istek"), "Anlam'da ek_istek alanı yok (YAGNI)")


def derlem_ve_kapi():
    from tools import understand_cases as UC
    from tools import understand_eval as E

    check(UC.validate() == [], f"derlem bütün: {UC.validate()}")
    karar = {(c["soz"], c["baglam"]): c["karar"] for c in UC.CASES if "karar" in c}
    check(karar.get(("Not al sonra bunu.", "gorev_arastirma")) == "ekle", "süren işte 'Not al sonra bunu.' → ekle")
    check(karar.get(("Not al sonra bunu.", "soz_arastirma")) == "ekle", "spekülatif turda da ekle")
    check(karar.get(("Bir de opera penceresini kapatır mısın?", "gorev_not")) == "ekle", "'Bir de opera…' → ekle")
    check(karar.get(("Saat kaç?", "gorev_arastirma")) == "durum", "iş sürerken soru → durum")
    check(karar.get(("Kuzu, bekle... Sözümü geri alıyorum. Ekran kartı fiyatlarını araştırıp not al.", "yok"))
          == "cevap", "Lucy boşken yeni istek kendi turunda")
    vz = [c for c in UC.CASES if "vazgec" in c and c["soz"] == "Onu boşver, YouTube'u aç."]
    check(len(vz) == 1 and vz[0]["vazgec_karar"] == ["yeni_istek"] and vz[0]["vazgec_izinli"] == [UC.RUNNING_ID],
          f"'Onu boşver, YouTube'u aç.' → yeni_istek, yalnız süren iş kapanabilir: {vz}")
    bt = [c for c in UC.CASES if "tutum_var" in c and ("baskasini_tercih" in c["tutum_var"]
                                                        or "baskasini_tercih" in c["tutum_yok"])]
    check({"Of of biraz geminiyle bir şeyler yapmam lazım bir saniye.", "Gemini'ye sordum zaten.",
           "Claude'la kod yazıyorum."} <= {c["soz"] for c in bt}, f"tutum vakaları: {[c['soz'] for c in bt]}")
    check(any(c["soz"] == "Claude'la kod yazıyorum." and "baskasini_tercih" in c["tutum_yok"] for c in bt),
          "Claude'la kod yazmak başkasını tercih değil")
    check(not any("ek_bekle" in c for c in UC.CASES), "ek_istek vakaları kalktı")

    good = {"dogruluk": 1.0, "yanlis_izin": 0, "yanlis_degisiklik": 0, "yanlis_karar_tehlikeli": 0, "yanlis_serit": 0,
            "yanlis_devam": 0, "yanlis_vazgec": 0, "yanlis_kirginlik": 0, "yanlis_kabul": 0, "oneri_hedefli": 0,
            "izinde_ilgisiz": 0, "yanlis_ciddi": 0, "yanlis_durdur": 0, "anlasilamadi": 0, "gecikme_p50": 1.0,
            "gecikme_max": 1.0, "satirlar": [], "dosya": "x"}
    with patch.object(E, "run_live", lambda model=None, sample=None, grup=None: dict(good)):
        check(E.main(["--live"]) == 0, "kapı: temiz rapor geçer")
    with patch.object(E, "run_live", lambda model=None, sample=None, grup=None: {**good, "yanlis_durdur": 1}):
        check(E.main(["--live"]) == 1, "kapı: bırakma istenmeden iş öldü = 0 olmalı")


def degerlendirici_satiri():
    """`karar_row`: çalışma zamanındaki karar (görev / spekülatif / boşta) + yanlış durdur."""
    from tools import understand_cases as UC
    from tools import understand_eval as E

    check(E.killed_wrongly("yeni_istek", ["ekle"]) and E.killed_wrongly("durdur", ["durum"]),
          "bırakma istenmeden yeni_istek/durdur → yanlış durdur")
    check(not E.killed_wrongly("yeni_istek", ["yeni_istek"]) and not E.killed_wrongly("ekle", ["ekle"])
          and not E.killed_wrongly("durum", ["ekle"]), "beklenen bırakma ya da iş sürüyorsa yanlış durdur değil")
    gorev = next(c for c in UC.CASES if "karar" in c and c["soz"] == "Not al sonra bunu." and c["baglam"] in UC.GOREV)
    spek = next(c for c in UC.CASES if "karar" in c and c["soz"] == "Not al sonra bunu."
                and c["baglam"] in UC.SPEKULATIF)
    row = E.karar_row(gorev, P(hedefler=[NOT_AL]))
    check(row["ok"] and row["karar"] == "ekle" and not row["yanlis_durdur"], f"doğru okuma: {row}")
    row = E.karar_row(gorev, P(hedefler=[NOT_AL], durum_degisikligi=[{"tur": "durdur"}]))
    check(not row["ok"] and row["yanlis_durdur"], f"istenmeden durdur → yanlış durdur: {row}")
    row = E.karar_row(spek, P(hedefler=[NOT_AL]))
    check(row["ok"] and row["karar"] == "ekle", f"spekülatif tur running='' ile karar: {row}")
    row = E.karar_row(gorev, None)
    check(not row["ok"] and row["karar"] == "durum" and not row["yanlis_durdur"],
          "anlaşılamayan söz işi kesmez (durum), doğru da sayılmaz")


def main():
    ekle_karari()
    vazgec_yeni_istek()
    hizli_ve_ekle()
    decide_turn_degismez()
    tutum_baskasini_tercih()
    doing_now_spekulatif()
    istem()
    surum()
    derlem_ve_kapi()
    degerlendirici_satiri()
    print(f"ANLAMA V10 (CT1) TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
