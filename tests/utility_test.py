"""Y1 / Task 1 (ADR-058) - fayda matematigi (`core/mind/utility.py`). Saf matematik; ag yok."""
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.mind import utility as U  # noqa: E402

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def egri_sinirlari():
    for e in (U.Egri("dogrusal", 0.8, 0.2), U.Egri("kuvvet", 0.5), U.Egri("lojistik", 8.0, 0.6),
              U.Egri("ters_lojistik", 8.0, 0.6)):
        check(U.uygula(e, -1) == U.uygula(e, 0), f"{e.tur} alt sinir")
        check(U.uygula(e, 2) == U.uygula(e, 1), f"{e.tur} ust sinir")
        for x in (0, 0.3, 0.7, 1):
            check(0.0 <= U.uygula(e, x) <= 1.0, f"{e.tur} [0,1]")
    check(U.uygula(U.Egri("dogrusal", 5.0, 3.0), 1) == 1.0, "dogrusal kirpilir")


def nan_sifir():
    check(U.uygula(U.Egri("dogrusal", 1.0), float("nan")) == 0.0, "nan -> 0")
    y = U.Egri("kuvvet", 0.5)
    check(U.egri({"tur": "x"}, y) is y, "bilinmeyen tur -> yedek")
    check(U.egri(None, y) is y, "None -> yedek")
    check(U.egri({"tur": "kuvvet"}, y) is y, "eksik parametre -> yedek")
    check(U.egri({"tur": "kuvvet", "a": float("inf")}, y) is y, "sonsuz -> yedek")
    check(U.egri({"tur": "kuvvet", "a": 0}, y) is y, "kuvvet a<=0 -> yedek")
    check(U.egri({"tur": "dogrusal", "a": 1, "b": 0.5}, y) == U.Egri("dogrusal", 1.0, 0.5), "gecerli tanim")


def ve_geometrik():
    check(U.birlestir([1.0, 0.25], "ve") == 0.5, "geometrik ortalama")
    check(U.birlestir([0.7, 0.0], "ve") == 0.0, "biri 0 -> 0")
    check(abs(U.birlestir([0.5] * 4, "ve") - 0.5) < 1e-12, "bilesen sayisi cezalandirmaz")
    check(U.birlestir([], "ve") == 0.0 and U.birlestir([], "veya") == 0.0, "bos -> 0")
    try:
        U.birlestir([0.5], "xor")
        check(False, "bilinmeyen kip ValueError")
    except ValueError:
        check(True, "bilinmeyen kip ValueError")


def veya():
    check(abs(U.birlestir([0.5, 0.5], "veya") - 0.75) < 1e-12, "veya")


def _say(adaylar, bant, keskinlik, n, seed=1):
    rng = random.Random(seed)
    sayac = {}
    for _ in range(n):
        p = U.sec(adaylar, bant, keskinlik, rng)
        sayac[p.ad] = sayac.get(p.ad, 0) + 1
    return sayac


def sec_bant_disi_hic():
    s = _say([U.Puanli("a", 1.0), U.Puanli("b", 0.5)], 0.2, 2.0, 10_000)
    check(s.get("b", 0) == 0, "bant disi hic secilmez")


def sec_cesitlilik():
    s = _say([U.Puanli("a", 1.0), U.Puanli("b", 0.95)], 0.1, 2.0, 10_000)
    check(s["a"] > 2_000 and s["b"] > 2_000, f"cesitlilik {s}")


def sec_deterministik():
    ad = [U.Puanli("a", 1.0), U.Puanli("b", 0.95), U.Puanli("c", 0.9)]
    r1, r2 = random.Random(7), random.Random(7)
    d1 = [U.sec(ad, 0.2, 2.0, r1).ad for _ in range(50)]
    d2 = [U.sec(ad, 0.2, 2.0, r2).ad for _ in range(50)]
    check(d1 == d2, "ayni tohum ayni dizi")
    check(U.sec([], 0.2, 2.0, random.Random(1)) is None, "bos -> None")
    check(U.sec([U.Puanli("a", 0.0)], 0.2, 2.0, random.Random(1)) is None, "E<=0 -> None")


def bant_sigortasi():
    s = _say([U.Puanli("a", 1.0), U.Puanli("b", 0.4)], 0.9, 1.0, 10_000)
    check(s.get("b", 0) == 0, "bant 0.5'e kirpilir")
    s = _say([U.Puanli("a", 1.0), U.Puanli("b", 0.55)], 0.9, 1.0, 2_000)
    check(s.get("b", 0) > 0, "0.5 bandinin icindeki secilebilir")


def katki_yardimcilari():
    p = U.Puanli("x", 0.5, (("istek", 0.9), ("sevgi", 0.2), ("doyma", 0.6)))
    check(U.en_cok_katki(p) == ["istek", "doyma"], "en cok katki")
    check(U.en_cok_katki(p, 1) == ["istek"], "n=1")
    check(U.en_zayif(p) == "sevgi", "en zayif")
    check(U.en_zayif(U.Puanli("y", 0.1)) is None, "katki yok -> None")


def kaynak_denetimi():
    src = (ROOT / "core" / "mind" / "utility.py").read_text(encoding="utf-8")
    low = src.casefold()
    check("import time" not in low, "import time yok")
    for bad in ("per_hour", "cooldown", "min_gap", "max_", "sleep(", ".hour", "interval"):
        check(bad not in low, f"utility.py icinde {bad} yok (ADR-044)")


def main():
    egri_sinirlari()
    nan_sifir()
    ve_geometrik()
    veya()
    sec_bant_disi_hic()
    sec_cesitlilik()
    sec_deterministik()
    bant_sigortasi()
    katki_yardimcilari()
    kaynak_denetimi()
    print(f"UTILITY TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
