"""Adım 3 / Task 1 (ADR-044, vizyon §8A) — Dürtü motoru ve konuşma zemini (`core/mind/urges.py`).

Lucy bir şeyi saat, kota ya da sayaç yüzünden değil, İSTEDİĞİ için yapar. Her kanalda bir dürtü düzeyi vardır: kaynak
olaylar besler, düzey sürekli söner, eylem olunca tüketilir; ateşleme olasılıklıdır. Tek kesin kural: zemin Eray'da ya
da Lucy'de iken yeni kendiliğinden söz başlamaz. Bu test saf matematiği ve 30 dakikalık tohumlu sahte akışı denetler
(ağ yok, iş parçacığı yok; birkaç saniye).
"""
import math
import os
import random
import statistics
import sys
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))

PASS = 0
T0 = 100_000.0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def _fresh():
    from core.mind import urges as U

    U.reset_for_tests()
    U.set_seed_for_tests("urges-test")
    return U


def birikme_sonme():
    U = _fresh()
    check(U.CHANNELS == ("yorum", "seslenme", "ic_ses", "anlatim", "kiskanclik", "oneri", "hareket"), "kanallar")
    check(U.SOZ_KANALLARI == ("yorum", "seslenme", "ic_ses", "anlatim", "kiskanclik", "oneri"),
          "söz kanalları (zemine tabi); hareket sessiz beden kanalı (CT1 B9)")
    check(U.level("yorum", now=T0) == 0.0, "başlangıçta dürtü yok")
    U.feed("yorum", 1.0, "güçlü an", now=T0)
    l0 = U.level("yorum", now=T0)
    check(abs(l0 - 1.0) < 1e-9, f"besleme düzeyi artırır: {l0}")
    l1 = U.level("yorum", now=T0 + 30)
    l2 = U.level("yorum", now=T0 + 300)
    check(0.0 < l2 < l1 < l0, f"düzey zamanla söner: {l0} > {l1} > {l2}")
    tau = U.params()["kanallar"]["yorum"]["tau_sn"]
    check(abs(l1 - math.exp(-30 / tau)) < 1e-9, "sönme üsteldir (tau_sn)")
    U.feed("yorum", 0.5, "bir an daha", now=T0 + 30)
    l3 = U.level("yorum", now=T0 + 30)
    check(abs(l3 - (l1 + 0.5)) < 1e-9, f"iki besleme toplanır: {l3}")
    check(U.level("seslenme", now=T0 + 30) == 0.0, "kanallar birbirinden bağımsız")
    U.feed("yorum", -3.0, "eksi besleme yok sayılır", now=T0 + 30)
    check(abs(U.level("yorum", now=T0 + 30) - l3) < 1e-9, "eksi besleme düzeyi bozmaz")
    for bad in (lambda: U.feed("yok", 1.0, now=T0), lambda: U.level("yok", now=T0)):
        try:
            bad()
            check(False, "bilinmeyen kanal hata vermeli")
        except ValueError:
            check(True, "bilinmeyen kanal reddedilir")
    snap = U.snapshot()
    check(set(snap["kanallar"]) == set(U.CHANNELS) and "zemin" in snap, "snapshot kanalları ve zemini içerir")
    check(snap["kanallar"]["yorum"]["neden"] == "bir an daha", "snapshot son nedeni taşır (bilinç: neden istiyorum)")


def tuketim():
    def after(outcome):
        U = _fresh()
        U.feed("yorum", 1.0, "an", now=T0)
        U.discharge("yorum", outcome, now=T0 + 1)
        return U.level("yorum", now=T0 + 1)

    U = _fresh()
    U.feed("yorum", 1.0, "an", now=T0)
    before = U.level("yorum", now=T0 + 1)
    spoke, silent, blocked = after("spoke"), after("silent"), after("blocked")
    check(spoke < silent < before, f"söz harcar, [SESSIZ] kısmen harcar: {spoke} < {silent} < {before}")
    check(abs(blocked - before) < 1e-9, "bloklanan dürtü harcanmaz (söz söylenmedi)")
    kismi = U.params()["kanallar"]["yorum"]["kismi_tuketim"]
    check(abs(silent - before * (1 - kismi)) < 1e-9, "[SESSIZ] kismi_tuketim kadar harcar")
    try:
        U.discharge("yorum", "belki")
        check(False, "bilinmeyen sonuç hata vermeli")
    except ValueError:
        check(True, "bilinmeyen sonuç reddedilir")


def zemin_kesin_kural():
    for holder in ("eray", "lucy"):
        U = _fresh()
        U.feed("yorum", 1000.0, "çok güçlü an", now=T0)
        U.floor_set(holder)
        check(U.floor_state()["holder"] == holder, f"zemin {holder}")
        rng = random.Random(7)
        fired = sum(U.should_fire("yorum", 10.0, 1.0, rng=rng, now=T0) for _ in range(10_000))
        check(fired == 0, f"zemin {holder} iken 10.000 denemede 0 ateşleme (oldu: {fired})")
        check(U.floor_blocks(1e9) is True, f"zemin {holder} iken en güçlü dürtü de bloklanır")
        U.floor_set("bos")
        fired = sum(U.should_fire("yorum", 10.0, 1.0, rng=rng, now=T0) for _ in range(100))
        check(fired > 0, "zemin boşalınca aynı dürtü ateşlenebilir")
    try:
        U.floor_set("kimse")
        check(False, "bilinmeyen zemin sahibi hata vermeli")
    except ValueError:
        check(True, "bilinmeyen zemin sahibi reddedilir")


def zemin_canli_sohbet():
    U = _fresh()
    check(U.floor_state(now=T0)["liveliness"] == 0.0, "başta sohbet canlılığı yok")
    check(U.floor_blocks(0.05, now=T0) is False, "sessiz ortamda zayıf dürtü bekletilmez")
    for i, who in enumerate(("eray", "lucy", "eray", "lucy")):
        U.floor_note_turn(who, now=T0 + i * 3)
    st = U.floor_state(now=T0 + 10)
    check(st["holder"] == "bos" and st["liveliness"] > 0.5, f"söz alışverişi canlılığı yükseltir: {st}")
    check(st["liveliness"] <= 1.0, "canlılık doygunlaşır (sınırsız büyümez)")
    check(U.floor_blocks(0.05, now=T0 + 10) is True, "canlı sohbette zayıf dürtü bekler")
    check(U.floor_blocks(50.0, now=T0 + 10) is False, "çok güçlü an canlı sohbete girebilir")
    # Kanal eşiğiyle: zayıf yorum dürtüsü canlı sohbette hiç ateşlenmez, çok güçlü olan ateşlenebilir.
    U.feed("yorum", 0.05, "sıradan", now=T0 + 10)
    rng = random.Random(3)
    check(sum(U.should_fire("yorum", 1.0, 1.0, rng=rng, now=T0 + 10) for _ in range(2000)) == 0,
          "canlı sohbette zayıf dürtü ateşlenmez")
    U.feed("yorum", 50.0, "çok güçlü an", now=T0 + 10)
    check(sum(U.should_fire("yorum", 1.0, 1.0, rng=rng, now=T0 + 10) for _ in range(200)) > 0,
          "çok güçlü an canlı sohbette ateşlenebilir")
    l_late = U.floor_state(now=T0 + 1800)["liveliness"]
    check(l_late < 0.01, f"canlılık zamanla söner: {l_late}")
    check(U.floor_blocks(0.05, now=T0 + 1800) is False, "sohbet sönünce zayıf dürtü yine geçebilir")
    try:
        U.floor_note_turn("kimse")
        check(False, "bilinmeyen konuşan hata vermeli")
    except ValueError:
        check(True, "bilinmeyen konuşan reddedilir")


# ---------------------------------------------------------------- tohumlu 30 dk sahte izleme akışı
def _sim(seed: int, receptivity: float = 1.0, strong: bool = True, sure: int = 1800, strong_at=()):
    """1 sn adımlı sahte izleme: sıradan ekran olayları düşük besler, nadir güçlü anlar yüksek besler.
    Ateşlenince söz söylenir (spoke). Ateşleme anlarını (sn) döndürür."""
    U = _fresh()
    ev = random.Random(seed)
    fire_rng = random.Random(seed * 7919 + 1)
    fires = []
    for s in range(sure):
        now = T0 + s
        if ev.random() < 0.1:
            U.feed("yorum", ev.uniform(0.002, 0.012), "sıradan ekran olayı", now=now)
        if (strong and ev.random() < 1 / 240) or s in strong_at:
            U.feed("yorum", ev.uniform(1.0, 2.0), "güçlü an", now=now)
        if U.should_fire("yorum", receptivity, 1.0, rng=fire_rng, now=now):
            fires.append(s)
            U.discharge("yorum", "spoke", now=now)
    return fires


def _gaps(fires):
    return [b - a for a, b in zip(fires, fires[1:])]


def istatistik_30dk():
    seeds = range(1, 9)
    runs = {sd: _sim(sd) for sd in seeds}
    gaps = [g for f in runs.values() for g in _gaps(f)]
    check(len(gaps) >= 30, f"yeterli ateşleme var: {len(gaps)} aralık")
    cv = statistics.pstdev(gaps) / statistics.mean(gaps)
    check(cv > 0.5, f"aralıklar düzensiz (değişim katsayısı {cv:.2f} > 0.5)")
    per_seed_cv = [statistics.pstdev(_gaps(f)) / statistics.mean(_gaps(f)) for f in runs.values() if len(f) > 3]
    check(statistics.median(per_seed_cv) > 0.5, f"tek tek akışlarda da düzensiz: {per_seed_cv}")
    check(min(gaps) <= 10, f"en az aralık için sabit taban yok (en kısa aralık {min(gaps)} sn)")
    short = sorted(gaps)[: max(1, len(gaps) // 10)]
    check(len(set(short)) > 1, f"kısa aralıklar tek bir tabana yığılmıyor: {short}")

    # İki güçlü an art arda → iki söz 30 sn içinde mümkün (en az bir tohumda).
    pairs = 0
    for sd in range(1, 21):
        f = _sim(sd, strong=False, sure=200, strong_at=(100, 112))
        if len([x for x in f if 100 <= x < 130]) >= 2:
            pairs += 1
    check(pairs >= 1, f"iki güçlü an → 30 sn içinde iki söz (20 tohumdan {pairs})")

    # Sıradan akışta (düşük besleme) dakikalarca sessizlik: 5 dk ateşlemesiz pencere.
    quiet_runs = 0
    plain = {sd: _sim(sd, strong=False) for sd in seeds}
    for f in plain.values():
        edges = [0, *f, 1800]
        if max(b - a for a, b in zip(edges, edges[1:])) >= 300:
            quiet_runs += 1
    check(quiet_runs >= len(seeds) // 2, f"sıradan akışta 5 dk sessiz pencere ({quiet_runs}/{len(seeds)} akış)")
    ordinary = sum(len(f) for f in plain.values()) / len(seeds)
    check(ordinary >= 1, f"sıradan akışta da Lucy hiç susmuş kalmaz (ortalama {ordinary:.1f} söz / 30 dk)")

    # Rica: alıcılık iki katına çıkınca ("daha çok") ateşleme artar, yarıya inince ("sakin ol") azalır.
    n1 = sum(len(f) for f in runs.values())
    n2 = sum(len(_sim(sd, 2.0)) for sd in seeds)
    nh = sum(len(_sim(sd, 0.5)) for sd in seeds)
    check(nh < n1 < n2, f"alıcılık eğimi: yarım {nh} < normal {n1} < iki kat {n2}")
    print(f"  istatistik: {len(gaps)} aralık, CV {cv:.2f}, en kısa {min(gaps)} sn, en uzun {max(gaps)} sn; "
          f"güçlü çift {pairs}/20; sessiz pencere {quiet_runs}/{len(seeds)}; sıradan ort. {ordinary:.1f}/30dk; "
          f"alıcılık 0.5/1/2 = {nh}/{n1}/{n2} (8 tohum)")


def parametreler():
    U = _fresh()
    import yaml

    raw = yaml.safe_load((ROOT / "config" / "persona.yaml").read_text(encoding="utf-8"))["ic_dunya"]
    for ch in U.CHANNELS:
        for key in ("tau_sn", "k", "kismi_tuketim", "zemin_esigi"):
            check(isinstance(raw["kanallar"][ch][key], (int, float)), f"persona.yaml ic_dunya {ch}.{key} tek yerde")
    p1 = U.params()
    p1b = U.params()
    check(p1 == p1b, "aynı gün aynı kayma (tohum sabit)")
    drift = float(raw["gunluk_kayma"])
    for ch in U.CHANNELS:
        for key in ("tau_sn", "k", "zemin_esigi"):
            base, got = float(raw["kanallar"][ch][key]), p1["kanallar"][ch][key]
            check(base * (1 - drift) - 1e-9 <= got <= base * (1 + drift) + 1e-9, f"kayma küçük: {ch}.{key}")
        check(0.0 <= p1["kanallar"][ch]["kismi_tuketim"] <= 1.0, "kısmi tüketim 0..1")
    U.set_seed_for_tests("baska-gun")
    p2 = U.params()
    check(p2 != p1, "başka gün başka küçük kayma")
    U.set_seed_for_tests(None)
    check(U.params()["tohum"] == __import__("time").strftime("%Y-%m-%d"), "tohum = bugünün tarihi")


def is_parcacigi():
    U = _fresh()

    def worker():
        for _ in range(500):
            U.feed("ic_ses", 0.001, "düşünce", now=T0)

    th = [threading.Thread(target=worker) for _ in range(8)]
    for t in th:
        t.start()
    for t in th:
        t.join()
    check(abs(U.level("ic_ses", now=T0) - 4.0) < 1e-6, "eşzamanlı beslemeler kaybolmaz (RLock)")


def kaynak_denetimi():
    src = (ROOT / "core" / "mind" / "urges.py").read_text(encoding="utf-8")
    low = src.casefold()
    for bad in ("max_per_hour", "min_gap", "per_hour"):
        check(bad not in low, f"urges.py içinde {bad} yok (ADR-044)")


def main():
    birikme_sonme()
    tuketim()
    zemin_kesin_kural()
    zemin_canli_sohbet()
    istatistik_30dk()
    parametreler()
    is_parcacigi()
    kaynak_denetimi()
    print(f"DURTU MOTORU TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
