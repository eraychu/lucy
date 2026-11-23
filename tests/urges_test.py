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
    check(U.CHANNELS == ("yorum", "seslenme", "ic_ses", "anlatim", "kiskanclik", "oneri", "hareket", "merak", "haber",
                         "jest", "dalma"),
          "channels: merak (C4), haber (step 5 MM5), then jest and dalma (C5 G1) appended last")
    check(U.CHANNELS[:9] == ("yorum", "seslenme", "ic_ses", "anlatim", "kiskanclik", "oneri", "hareket", "merak",
                             "haber"), "earlier channels keep their order")
    check(U.SOZ_KANALLARI == ("yorum", "seslenme", "ic_ses", "anlatim", "kiskanclik", "oneri", "haber"),
          "söz kanalları (zemine tabi); hareket, merak and jest are silent channels (CT1 B9, C4, C5); haber speaks")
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
    import time as _time

    once = _time.strftime("%Y-%m-%d")
    tohum = U.params()["tohum"]
    sonra = _time.strftime("%Y-%m-%d")
    check(tohum in (once, sonra), "tohum = bugünün tarihi (gece yarısı geçişine dayanıklı)")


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


# ---------------------------------------------------------------- Y1 (ADR-058): yasam section, tatmin
# Golden values recorded BEFORE Y1 Task 2 (fixed raw, three seeds). The `yasam` section and `irade.amac_tau_sn` come
# from a separate drift stream merged in `_params()` (pre-flight D14): `_compute` output must stay byte-identical.
_HAM = {"gunluk_kayma": 0.15, "ozerklik": {"k": 0.0012}, "besleme": {"hareket_davet": 2.5}}
_GOLDEN = {
    "2026-11-21": ("3257608c6079693b0effa6ab2ef9bd4b4bbc0614c8a94f48b3ae74a966e80b25",
                   2.5775784823381342, 0.0011529171223378706),
    "a": ("b47c3647c76819dd6c1e95e26b03bd490c6b64081de078ed31200415d961998c",
          2.2513414812213717, 0.0011852160835256792),  # secret-scan: ignore (golden float, not a card number)
    "b": ("17a8626fc5cce7d6c3daaa50ffebcec7d01b419fdc9847061757f4a68e597860",
          2.6702444070630182, 0.0011807882131219976),
}


def _flat_repr(d, p=""):
    for k in sorted(d, key=str):
        v = d[k]
        if isinstance(v, dict):
            yield from _flat_repr(v, f"{p}{k}.")
        elif isinstance(v, (list, tuple)):
            yield f"{p}{k}", [repr(float(x)) for x in v]
        elif isinstance(v, float):
            yield f"{p}{k}", repr(v)
        else:
            yield f"{p}{k}", v


def _digest(out):
    import hashlib
    import json

    return hashlib.sha256(json.dumps(list(_flat_repr(out)), ensure_ascii=False).encode()).hexdigest()


def kayma_dizisi_korunur():
    U = _fresh()
    ekli = {**_HAM, "yasam": {"momentum": 0.9, "onem": {"konus": 2.0}}, "irade": {"amac_tau_sn": 99.0}}
    for seed, (digest, davet, ozk) in _GOLDEN.items():
        out = U._compute(_HAM, seed)
        # Step 5 MM5: `haber` is computed LAST in _compute; every earlier value keeps its drift (digest without it).
        check(set(out["kanallar"].pop("haber")) == {"tau_sn", "k", "kismi_tuketim", "zemin_esigi"},
              f"haber channel appended at the end of _compute ({seed})")
        check(_digest(out) == digest, f"_compute drift sequence unchanged ({seed})")
        ek = U._compute(ekli, seed)
        ek["kanallar"].pop("haber")
        check(_digest(ek) == digest, f"yasam/amac_tau_sn in raw do not touch _compute ({seed})")
        check(out["besleme"]["hareket_davet"] == davet, f"besleme.hareket_davet byte-equal ({seed})")
        check(U._ozerklik(_HAM, seed)["k"] == ozk, f"ozerklik stream byte-equal ({seed})")
        # Live persona: params() minus the new keys is exactly _compute + the ozerklik stream.
        U.set_seed_for_tests(seed)
        p = U.params()
        raw = U._raw()
        check(p.pop("ozerklik") == U._ozerklik(raw, seed), f"params()['ozerklik'] unchanged ({seed})")
        check("yasam" in p and "amac_tau_sn" in p["irade"], "new keys present")
        p.pop("yasam")
        p["irade"].pop("amac_tau_sn")
        # C4: the merak stream (separate drift, pre-flight B1) is merged in params(); _compute stays untouched.
        mk = U._merak(raw, seed)
        check(p["kanallar"].pop("merak") == mk["kanallar"]["merak"], f"params() merak channel from _merak ({seed})")
        check(p.pop("merak") == mk["merak"], f"params()['merak'] from _merak ({seed})")
        check(p["duygu"].pop("sahne") == mk["duygu"]["sahne"], f"params() duygu.sahne from _merak ({seed})")
        for key in mk["besleme"]:
            check(p["besleme"].pop(key) == mk["besleme"][key], f"params() besleme.{key} from _merak ({seed})")
        # C6: tanima / hatira streams (separate drift) are merged in params(); _compute stays untouched.
        tn = U._tanima(raw, seed)
        check(p.pop("tanima") == tn["tanima"], f"params()['tanima'] from _tanima ({seed})")
        for key in tn["besleme"]:
            check(p["besleme"].pop(key) == tn["besleme"][key], f"params() besleme.{key} from _tanima ({seed})")
        check(p.pop("hatira") == U._hatira(raw, seed)["hatira"], f"params()['hatira'] from _hatira ({seed})")
        # Y2 T1: the kurcalama stream (separate drift) is merged in params(); _compute stays untouched.
        kr = U._kurcalama(raw, seed)
        for key in kr["duygu"]:
            check(p["duygu"].pop(key) == kr["duygu"][key], f"params() duygu.{key} from _kurcalama ({seed})")
        for key in kr["besleme"]:
            check(p["besleme"].pop(key) == kr["besleme"][key], f"params() besleme.{key} from _kurcalama ({seed})")
        # C5 G1: the jest stream (separate drift) is merged in params(); _compute stays untouched.
        js = U._jest(raw, seed)
        check(p["kanallar"].pop("jest") == js["kanallar"]["jest"], f"params() jest channel from _jest ({seed})")
        check(p.pop("jest") == js["jest"], f"params()['jest'] from _jest ({seed})")
        for key in js["besleme"]:
            check(p["besleme"].pop(key) == js["besleme"][key], f"params() besleme.{key} from _jest ({seed})")
        check("jest" not in out["kanallar"] and "jest" not in out, f"_compute has no jest keys ({seed})")
        # C5 G1: the dalma stream (separate drift) is merged in params(); _compute stays untouched.
        dm = U._dalma(raw, seed)
        check(p["kanallar"].pop("dalma") == dm["kanallar"]["dalma"], f"params() dalma channel from _dalma ({seed})")
        for key in dm["besleme"]:
            check(p["besleme"].pop(key) == dm["besleme"][key], f"params() besleme.{key} from _dalma ({seed})")
        check("dalma" not in out["kanallar"], f"_compute has no dalma keys ({seed})")
        check(p == U._compute(raw, seed), f"params() old keys == _compute(raw) ({seed})")


def merak_kanali():
    """C4 T1: merak is a silent channel; its parameters come from a separate drift stream."""
    U = _fresh()
    check("merak" in U.SESSIZ_KANALLAR and "merak" not in U.SOZ_KANALLARI, "merak is silent")
    U.set_seed_for_tests("a")
    pa = U.params()
    k = pa["kanallar"]["merak"]
    check(all(key in k for key in ("tau_sn", "k", "kismi_tuketim", "zemin_esigi")), "merak channel row complete")
    for key in ("sohbet_dikkati", "sikilma_merak", "alisma_artis", "alisma_tau_sn", "izleme_dikkati",
                "ilgi_varsayilan", "tepki_us"):
        check(isinstance(pa["merak"].get(key), float) and pa["merak"][key] > 0.0, f"merak.{key} present")
    check("ilgi" not in pa["merak"], "no fixed ilgi table (liking comes from Y1 life.sevgi)")
    check(pa["besleme"]["merak_akis"] > 0 and pa["besleme"]["bilinmeyen_sayfa"] > 0, "merak feed amounts present")
    for key in ("heyecan", "sinir", "saskinlik", "uzuntu", "keyif"):
        check(isinstance(pa["duygu"]["sahne"].get(key), dict), f"duygu.sahne.{key} axis effects present")
    check(pa["duygu"]["sahne"]["sinir"].get("kirginlik") is None, "sinir never touches the Eray grievance")
    for key in ("sohbet_dikkati", "izleme_dikkati", "ilgi_varsayilan"):
        check(0.0 <= pa["merak"][key] <= 1.0, f"merak.{key} within 0..1")
    U.set_seed_for_tests("b")
    check(U.params()["merak"]["alisma_tau_sn"] != pa["merak"]["alisma_tau_sn"], "alisma_tau_sn drifts between seeds")
    # Silent: fires while the floor is held by Eray or Lucy; yorum does not.
    U = _fresh()
    U.feed("merak", 3.0, "test", now=T0)
    U.feed("yorum", 3.0, "test", now=T0)
    U.floor_set("eray", now=T0)
    rng = random.Random(1)
    n_merak = sum(U.should_fire("merak", 1.0, 5.0, rng=rng, now=T0) for _ in range(2000))
    n_yorum = sum(U.should_fire("yorum", 1.0, 5.0, rng=rng, now=T0) for _ in range(2000))
    check(n_merak > 0 and n_yorum == 0, f"merak fires under floor=eray ({n_merak}), yorum never ({n_yorum})")
    U.floor_set("lucy", now=T0)
    check(sum(U.should_fire("merak", 1.0, 5.0, rng=rng, now=T0) for _ in range(2000)) > 0, "merak fires under floor=lucy")
    try:
        U.try_claim("merak", now=T0)
        check(False, "try_claim(merak) must raise")
    except ValueError:
        check(True, "merak takes no floor claim")
    check(U.floor_state(now=T0)["holder"] == "lucy", "floor holder unchanged by the merak claim attempt")
    check(not U.floor_blocks(2.0, channel="merak", now=T0), "floor never blocks merak")


def merak_yedek():
    """Unreadable/broken persona -> fallbacks, no crash."""
    U = _fresh()
    out = U._merak({}, "x")
    check(out["kanallar"]["merak"]["tau_sn"] > 0 and out["merak"]["alisma_tau_sn"] > 0, "fallback merak values")
    check(out["besleme"]["merak_akis"] > 0, "fallback besleme")
    check(set(out["duygu"]["sahne"]) >= {"heyecan", "sinir", "saskinlik", "uzuntu", "keyif"}, "fallback sahne axes")
    bozuk = U._merak({"gunluk_kayma": 0.15, "merak": {"sohbet_dikkati": "x", "izleme_dikkati": 9.0, "tepki_us": -1},
                      "kanallar": {"merak": 3}, "duygu": {"sahne": {"sinir": 5}}}, "x")
    check(isinstance(bozuk["merak"]["sohbet_dikkati"], float), "broken value -> fallback")
    check(bozuk["merak"]["izleme_dikkati"] <= 1.0, "izleme_dikkati capped at 1")
    check(bozuk["merak"]["tepki_us"] > 0, "negative tepki_us -> fallback")
    check(isinstance(bozuk["duygu"]["sahne"]["sinir"], dict), "broken sahne axis -> fallback")


def tanima_kaymasi():
    """C6: impression / memory flow values drift daily from their own streams; persona is the single place."""
    import yaml

    U = _fresh()
    raw = yaml.safe_load((ROOT / "config" / "persona.yaml").read_text(encoding="utf-8"))["ic_dunya"]
    for key in ("pekisme", "zayiflama", "unutma_esigi"):
        check(isinstance(raw["tanima"][key], (int, float)), f"persona ic_dunya.tanima.{key}")
    for key in ("zayif", "orta", "guclu"):
        check(isinstance(raw["tanima"]["guc"][key], (int, float)), f"persona ic_dunya.tanima.guc.{key}")
        check(isinstance(raw["hatira"]["onem"][key], (int, float)), f"persona ic_dunya.hatira.onem.{key}")
    for key in ("taban_tau_sn", "duygu_carpani", "ayrinti_us", "unutma_esigi", "anilma_artis"):
        check(isinstance(raw["hatira"][key], (int, float)), f"persona ic_dunya.hatira.{key}")
    check(isinstance(raw["besleme"]["geri_cevrilme"], (int, float)), "persona besleme.geri_cevrilme")
    drift = float(raw["gunluk_kayma"])
    pa = U.params()
    t, h = pa["tanima"], pa["hatira"]
    for key in ("pekisme", "zayiflama", "unutma_esigi"):
        base = float(raw["tanima"][key])
        check(base * (1 - drift) - 1e-9 <= t[key] <= min(1.0, base * (1 + drift)) + 1e-9, f"tanima.{key} drifts a bit")
    g = t["guc"]
    check(0.0 < g["zayif"] < g["orta"] < g["guclu"] <= 1.0, f"tanima.guc ordered within 0..1: {g}")
    check(h["taban_tau_sn"] > 0 and h["duygu_carpani"] > 0 and 0 < h["unutma_esigi"] <= 1.0, "hatira values")
    check(pa["besleme"]["geri_cevrilme"] > 0, "share-refusal feed amount present")
    U.set_seed_for_tests("baska-gun")
    pb = U.params()
    check(pb["tanima"] != pa["tanima"] and pb["hatira"] != pa["hatira"], "another day, another small drift")
    U.set_seed_for_tests("urges-test")
    check(U.params()["tanima"] == pa["tanima"], "same day, same drift")
    out = U._tanima({}, "x")
    check(out["tanima"]["guc"]["orta"] > 0 and out["besleme"]["geri_cevrilme"] > 0, "fallback tanima values")
    bozuk = U._tanima({"gunluk_kayma": 0.15, "tanima": {"pekisme": "x", "unutma_esigi": 7.0, "guc": 3}}, "x")
    check(isinstance(bozuk["tanima"]["pekisme"], float) and bozuk["tanima"]["unutma_esigi"] <= 1.0,
          "broken tanima value -> fallback / capped")
    check(U._hatira({"hatira": {"onem": {"guclu": 5}}}, "x")["hatira"]["onem"]["guclu"] <= 1.0, "hatira.onem capped")


def yasam_bolumu():
    U = _fresh()
    U.set_seed_for_tests("a")
    pa = U.params()
    y = pa["yasam"]
    for key in ("onem", "momentum", "taban_bant", "kararsizlik", "keskinlik", "efor", "egriler", "sevgi", "doyma",
                "aliskanlik", "ritim", "keyif", "merak"):
        check(key in y, f"params()['yasam'] has {key}")
    check(y["egriler"]["istek"]["tur"] == "kuvvet", "curve type kept as string")
    check("hareketlilik" in y["ritim"] and "canlilik" not in y["ritim"], "rhythm table key is hareketlilik")
    check(pa["irade"]["amac_tau_sn"] > 0, "irade.amac_tau_sn present")
    U.set_seed_for_tests("b")
    check(U.params()["yasam"]["momentum"] != y["momentum"], "momentum drifts between seeds")
    check(0.0 < y["taban_bant"] <= 0.5, "band fuse")
    check(all(0.0 <= v <= 1.0 for v in y["ritim"]["hareketlilik"].values()), "liveliness table within 0..1")
    check(y["ritim"]["alt"] <= y["ritim"]["ust"], "rhythm alt <= ust")


def yasam_yedek():
    U = _fresh()
    out = U._yasam({}, "x")
    check(out["yasam"]["egriler"]["istek"]["tur"] == "kuvvet", "fallback curves")
    check(out["yasam"]["taban_bant"] <= 0.5, "fallback band fuse")
    check(out["irade"]["amac_tau_sn"] > 0, "fallback amac_tau_sn")
    bozuk = U._yasam({"gunluk_kayma": 0.15, "yasam": {"taban_bant": 9.0, "momentum": "x", "egriler": {"istek": 3},
                                                       "ritim": {"alt": 0.9, "ust": 0.2}}}, "x")
    check(bozuk["yasam"]["taban_bant"] <= 0.5, "band fuse holds on broken persona")
    check(isinstance(bozuk["yasam"]["momentum"], float), "broken value → fallback")
    check(bozuk["yasam"]["egriler"]["istek"]["tur"] == "kuvvet", "broken curve → fallback")
    check(bozuk["yasam"]["ritim"]["alt"] <= bozuk["yasam"]["ritim"]["ust"], "alt <= ust on broken persona")
    from soul import persona

    old = persona.PERSONA_PATH
    try:
        persona.PERSONA_PATH = ROOT / "config" / "__yok__.yaml"
        U.reset_for_tests()
        U.set_seed_for_tests("x")
        p = U.params()
        check(p["yasam"]["taban_bant"] <= 0.5 and p["yasam"]["egriler"]["istek"]["tur"] == "kuvvet",
              "persona unreadable → fallback, no crash")
        check(persona.yasam() == {"etkinlikler": {}}, "persona.yasam() empty catalog when unreadable")
    finally:
        persona.PERSONA_PATH = old
        U.reset_for_tests()


def tatmin():
    U = _fresh()
    U.feed("hareket", 1.0, "x", now=T0)
    U.tatmin("hareket", 0.4, now=T0)
    check(abs(U.level("hareket", now=T0) - 0.6) < 1e-12, "tatmin 0.4 → level 0.6")
    U.tatmin("hareket", 1.5, now=T0)
    check(U.level("hareket", now=T0) == 0.0, "share clamped to 1 → 0")
    U.feed("yorum", 1.0, "x", now=T0)
    U.tatmin("yorum", float("nan"), now=T0)
    check(abs(U.level("yorum", now=T0) - 1.0) < 1e-12, "nan share ignored")
    U.tatmin("yorum", -0.5, now=T0)
    check(abs(U.level("yorum", now=T0) - 1.0) < 1e-12, "negative share clamps to 0")
    try:
        U.tatmin("yok", 0.5)
        check(False, "unknown channel must raise")
    except ValueError:
        check(True, "unknown channel rejected")


def jest_kanali():
    """C5 G1: jest is a silent body channel; its parameters come from a separate drift stream."""
    U = _fresh()
    check(U.CHANNELS[-2:] == ("jest", "dalma"), "kanal_sirasi: jest, then dalma, appended last")
    check("jest" in U.SESSIZ_KANALLAR and "jest" not in U.SOZ_KANALLARI, "jest is silent")
    check(U.BEDEN_KANALLARI == frozenset({"jest", "hareket"}), "body channels: jest + hareket")
    U.set_seed_for_tests("a")
    pa = U.params()
    k = pa["kanallar"]["jest"]
    check(all(key in k for key in ("tau_sn", "k", "kismi_tuketim", "zemin_esigi")), "jest channel row complete")
    for key in ("varsayilan", "dinleme_payi", "dramatik_uyum"):
        check(0.0 < pa["jest"][key] <= 1.0, f"jest.{key} within 0..1")
    check(isinstance(pa["jest"]["gorgu"], dict) and pa["jest"]["gorgu"].get("oyun", 1.0) < pa["jest"]["gorgu"]["lucy_ile"],
          "jest manners table from persona (game < chatting)")
    for key in ("jest_duygu", "jest_oneri", "jest_ilginc"):
        check(pa["besleme"][key] > 0.0, f"besleme.{key} present")
    U.set_seed_for_tests("b")
    check(U.params()["kanallar"]["jest"]["k"] != k["k"], "beden_kaymasi: jest drifts between seeds")
    # beden_zemine_tabi_degil / beden_talep_almaz: fires under any floor holder, takes no claim.
    U = _fresh()
    U.feed("jest", 3.0, "test", now=T0)
    rng = random.Random(2)
    for holder in ("eray", "lucy"):
        U.floor_set(holder, now=T0)
        check(sum(U.should_fire("jest", 1.0, 5.0, rng=rng, now=T0) for _ in range(500)) > 0,
              f"jest fires under floor={holder}")
    try:
        U.try_claim("jest", now=T0)
        check(False, "try_claim(jest) must raise")
    except ValueError:
        check(True, "jest takes no floor claim")
    # zemin_ortalamasi_degismedi: the channel-less floor average reads speech channels only.
    U = _fresh()
    U.feed("yorum", 1.0, "test", now=T0)
    before = U.floor_blocks(1.0, now=T0)
    U.feed("jest", 50.0, "test", now=T0)
    check(U.floor_blocks(1.0, now=T0) == before, "a strong jest urge does not move the floor average")
    # Fallback: broken persona values fall back, the engine does not crash.
    js = U._jest({"kanallar": {"jest": {"k": "x", "tau_sn": -1}}, "jest": {"dinleme_payi": 7}}, "a")
    check(js["kanallar"]["jest"]["k"] == U._YEDEK_KANAL["k"] and js["jest"]["dinleme_payi"] <= 1.0,
          "broken jest values fall back / clamp")


def dalma_kanali():
    """C5 G1: dalma (mind-wandering urge) is a silent, non-body channel from its own drift stream; persona values."""
    U = _fresh()
    check("dalma" in U.SESSIZ_KANALLAR and "dalma" not in U.SOZ_KANALLARI and "dalma" not in U.BEDEN_KANALLARI,
          "dalma is silent, not speech, not body")
    U.set_seed_for_tests("a")
    pa = U.params()
    k = pa["kanallar"]["dalma"]
    check(all(key in k for key in ("tau_sn", "k", "kismi_tuketim", "zemin_esigi")) and 0.0 < k["kismi_tuketim"] < 1.0,
          "dalma channel row complete, partial consumption")
    check(pa["besleme"]["dalma_sikilma"] > 0.0, "besleme.dalma_sikilma present")
    U.set_seed_for_tests("b")
    check(U.params()["kanallar"]["dalma"]["k"] != k["k"], "dalma drifts between seeds")
    U = _fresh()
    U.feed("dalma", 3.0, "test", now=T0)
    U.floor_set("eray", now=T0)
    rng = random.Random(3)
    check(sum(U.should_fire("dalma", 1.0, 5.0, rng=rng, now=T0) for _ in range(500)) > 0,
          "dalma is not floor-bound (the thought gate weighs Eray's talk)")
    U.discharge("dalma", "silent", now=T0)
    check(0.0 < U.level("dalma", now=T0) < 3.0, "a born thought spends part of the urge")
    dm = U._dalma({"kanallar": {"dalma": {"k": "x"}}, "besleme": {"dalma_sikilma": -2}}, "a")
    check(dm["kanallar"]["dalma"]["k"] == U._YEDEK_KANAL["k"] and dm["besleme"]["dalma_sikilma"] > 0.0,
          "broken dalma values fall back")


def persona_katalog():
    from soul import persona

    cat = persona.yasam()
    check(isinstance(cat, dict) and isinstance(cat.get("etkinlikler"), dict), "persona.yasam() shape")
    g = cat["etkinlikler"].get("gezinmek") or {}
    check(g.get("fiil") == "gez" and abs(float(g.get("sevgi")) - 0.6) < 1e-12, "gezinmek row from persona")
    check("yasam" in persona.DEFAULTS, "yasam in persona.DEFAULTS")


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
    kayma_dizisi_korunur()
    merak_kanali()
    merak_yedek()
    tanima_kaymasi()
    yasam_bolumu()
    yasam_yedek()
    tatmin()
    jest_kanali()
    dalma_kanali()
    persona_katalog()
    kaynak_denetimi()
    print(f"DURTU MOTORU TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
