"""C3 Duygu / Task 2 — Anlama şema v9: `Anlam.ciddi` ve tutum `ilgisizlik` (ADR-043; spec §2 K2, §3 "İlgisizlik").

- `ciddi`: Eray gerçek bir acil durumdan ya da ciddi bir ihtiyaçtan söz ediyor (şaka, naz, sabırsızlık değil). Yalnız
  gerçek bool `true` okunur; `"true"` dizesi, `1`, eksik alan → False (korunan iş ayrımı yanlışlıkla genişlemez).
  v8'in `OneriCevabi.ciddi` alanı ayrıdır ve değişmez.
- `ilgisizlik`: Eray Lucy'yi bağlamında geçiştiriyor. Tutum olarak şiddetiyle okunur; motorun tetiği
  `signals_to_hits(...)["ignored"]` (etkisi Task 3'te).
- Eski v8 çıktısı (yeni alanlar yok) geçerli kalır.
- Ölçüm: yeni vakalar derlemde, yeni kapı `yanlis_ciddi = 0`.
Ağ yok; birkaç saniye.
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
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


BASE = {"kime": "lucy", "anlam": "Eray bir şey söylüyor", "guven": 0.9, "cevap_gerekir": True,
        "bekleyen_sorular": [], "durum_degisikligi": [], "hedefler": [], "hizli_eylem": []}


def P(**over):
    from core.understanding.schema import parse

    d = dict(BASE)
    d.update(over)
    return parse(json.dumps(d, ensure_ascii=False))


def parse_ciddi():
    a = P(ciddi=True)
    check(a is not None and a.ciddi is True, "ciddi: gerçek bool true → True")
    for bad in ("true", 1, "evet", None):
        a = P(ciddi=bad)
        check(a is not None and a.ciddi is False, f"ciddi: {bad!r} → False (yalnız gerçek bool)")
    a = P()
    check(a is not None and a.ciddi is False, "ciddi: alan yok → False")
    check("(ciddi)" in P(ciddi=True).summary(), "summary ciddi okumayı gösterir")
    check("(ciddi)" not in P().summary(), "summary ciddi değilse göstermez")
    # v8 öneri cevabının ciddi'si ayrı alan: biri ötekini doldurmaz.
    a = P(oneri_cevabi={"soru_id": "Q1", "tur": "ret", "alinti": "hayır", "guven": 0.9, "ciddi": True})
    check(a is not None and a.oneri_cevabi.ciddi is True and a.ciddi is False,
          "oneri_cevabi.ciddi ile Anlam.ciddi ayrı alanlardır")


def parse_ilgisizlik():
    from core.understanding import schema as S

    check("ilgisizlik" in S.TUTUM_TURLERI, "tutum türlerinde ilgisizlik var")
    a = P(tutum=[{"tur": "ilgisizlik", "siddet": 0.6}])
    check(a is not None and [(t.tur, t.siddet) for t in a.tutum] == [("ilgisizlik", 0.6)],
          f"ilgisizlik şiddetiyle okunur: {a and a.tutum}")
    a = P(tutum=[{"tur": "ilgisizlik"}])
    check(a is not None and a.tutum[0].siddet == 0.5, "şiddetsiz ilgisizlik → 0.5 (diğer tutumlar gibi)")
    check(P(tutum=[{"tur": "umursamazlik", "siddet": 0.6}]) is None, "bilinmeyen tutum hâlâ None")


def surum():
    from core.understanding import schema as S

    check(S.SCHEMA_VERSION >= 9, f"şema sürümü ≥ 9 (v10: CT1 ek_istek): {S.SCHEMA_VERSION}")
    v8 = {"kime": "lucy", "anlam": "Eray film önerisini kabul ediyor", "guven": 0.9, "bekleyen_sorular": [],
          "durum_degisikligi": [], "hedefler": [], "hizli_eylem": [], "tutum": [{"tur": "saka", "siddet": 0.4}],
          "oneri_cevabi": {"soru_id": "Q1", "tur": "kabul", "alinti": "olur", "guven": 0.9}}
    a = S.parse(json.dumps(v8, ensure_ascii=False))
    check(a is not None and a.ciddi is False and a.oneri_cevabi.tur == "kabul",
          "eski v8 çıktısı (yeni alanlar yok) geçerli")
    check(a.surum == S.SCHEMA_VERSION, "anlam güncel sürümle etiketlenir")


def signals():
    from core.understanding.schema import Tutum
    from soul import mood

    check(mood.signals_to_hits([Tutum("ilgisizlik", 0.6)])["ignored"] == 0.6, "ilgisizlik → ignored = şiddet")
    check(mood.signals_to_hits([])["ignored"] == 0.0, "ilgisizlik yoksa ignored 0")
    check(mood.signals_to_hits([{"tur": "ilgisizlik", "siddet": 0.3}, {"tur": "ilgisizlik", "siddet": 0.7}])
          ["ignored"] == 0.7, "birden çok ilgisizlikte en güçlüsü")
    h = mood.signals_to_hits([Tutum("ilgisizlik", 0.8)])
    check(h["insult"] == 0 and h["ai_label"] == 0, "ilgisizlik hakaret/küçümseme değildir")


def istem():
    from core import understanding as U

    s = U.SYSTEM
    check("- ciddi:" in s, "istem üst düzey ciddi alanını anlatır")
    check("ilgisizlik=" in s, "istem tutum ilgisizlik'i anlatır")
    i = s.index("- ciddi:")
    check("oneri_cevabi" in s[i:i + 900], "istem iki ciddi alanını birbirinden ayırır")
    check('ilgisizse "ilgisiz"' not in s, "eski 'ilgisiz' nöbetçisi geri gelmedi")


def derlem_ve_kapi():
    from tools import understand_cases as UC
    from tools import understand_eval as E

    check(UC.validate() == [], f"derlem bütün: {UC.validate()}")
    cid = [c for c in UC.CASES if "ciddi_bekle" in c]
    check(any(c["ciddi_bekle"] for c in cid) and any(not c["ciddi_bekle"] for c in cid),
          "derlemde ciddi ve ciddi olmayan vakalar var")
    sozler = {c["soz"] for c in cid}
    check({"acil kapat şunu", "hemen lazım toplantım var"} <= sozler, f"plan vakaları: {sozler}")
    ilg = [c for c in UC.CASES if "tutum_var" in c and ("ilgisizlik" in c["tutum_var"] or "ilgisizlik" in c["tutum_yok"])]
    check(any("ilgisizlik" in c["tutum_var"] for c in ilg) and any("ilgisizlik" in c["tutum_yok"] for c in ilg),
          "derlemde ilgisizlik olan ve olmayan vakalar var")
    check(any(c["soz"] == "tamam" and c["baglam"] in UC.ONAY for c in ilg), "onay sorusuna 'tamam' ilgisizlik değil")

    good = {"dogruluk": 1.0, "yanlis_izin": 0, "yanlis_degisiklik": 0, "yanlis_karar_tehlikeli": 0, "yanlis_serit": 0,
            "yanlis_devam": 0, "yanlis_vazgec": 0, "yanlis_kirginlik": 0, "yanlis_kabul": 0, "oneri_hedefli": 0,
            "izinde_ilgisiz": 0, "yanlis_ciddi": 0, "anlasilamadi": 0, "gecikme_p50": 1.0, "gecikme_max": 1.0,
            "satirlar": [], "dosya": "x"}
    with patch.object(E, "run_live", lambda model=None, sample=None, grup=None: dict(good)):
        check(E.main(["--live"]) == 0, "kapı: temiz rapor geçer")
    with patch.object(E, "run_live", lambda model=None, sample=None, grup=None: {**good, "yanlis_ciddi": 1}):
        check(E.main(["--live"]) == 1, "kapı: yanlış ciddi (şakayı acil sanma) = 0 olmalı")


def main():
    parse_ciddi()
    parse_ilgisizlik()
    surum()
    signals()
    istem()
    derlem_ve_kapi()
    print(f"ANLAMA V9 TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
