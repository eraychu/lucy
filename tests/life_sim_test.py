"""Y1 life simulation (`tools/life_sim.py`): harness (Task 0) and the slice criteria (Task 11, spec "Verification").

The harness is seeded and deterministic; it never reaches the network / model / vision and never touches the real
`data/` files (fail-closed isolation: a store outside the temp dir stops the run). Baseline: `tests/data/
life_sim_taban.json` (hizli + tam; `python -m tools.life_sim --taban`, written from the arbiter-less code).

Criteria are ranges, not rules. The test uses the `hizli` per-run shape (60 min, 5 s steps) with two seeds to stay
under the D16 budget (< 150 s); every rate comparison therefore allows the counting noise of a Poisson rate on both
sides (two standard errors). The 8-seed `tam` sweep for the exact ratios runs only in the tool
(`python -m tools.life_sim --tam`). Rhythm, habit and liking criteria run directly on the life store with a fake
clock (14 simulated days in milliseconds instead of a 14-day tick loop).
"""
import dataclasses
import json
import math
import os
import random
import sys
from collections import Counter
from pathlib import Path
from types import MappingProxyType
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Importing the harness sets up the isolation env (AFTER .env); it must load before the stores.
from tools import life_sim as L  # noqa: E402

PASS = 0
TOHUMLAR = (1, 2)            # criteria seeds (runtime budget D16); the 8-seed sweep lives in the tool
Z = 2.0                      # counting-noise allowance (standard errors) for rate comparisons
KRITER_SENARYOLARI = tuple(s for s in L.SENARYOLAR if s != "ritim")   # ritim: 2 days per seed → tool only
_ONBELLEK: dict = {}
_ENGINE_START: list = []


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


# ---------------------------------------------------------------- shared runs (deterministic per seed → cached)
def _kos(senaryo: str, tohum: int) -> dict:
    """`L.run(senaryo, tohum)` at the hizli shape, once per (scenario, seed). The task engine is wrapped so any
    `Engine.start` call is counted (ozerklik is off: there must be none)."""
    key = (senaryo, tohum)
    if key not in _ONBELLEK:
        from core.task_engine import engine

        def _say(*a, **k):
            _ENGINE_START.append(senaryo)
            raise AssertionError("task engine start while ozerklik is off")
        with patch.object(engine.Engine, "start", _say):
            _ONBELLEK[key] = L.run(senaryo, tohum, dakika=60.0, adim_sn=5.0)
    return _ONBELLEK[key]


def _hepsi(senaryo: str) -> list[dict]:
    return [_kos(senaryo, t) for t in TOHUMLAR]


def _taban() -> dict:
    veri = json.loads(L.TABAN.read_text(encoding="utf-8"))["hizli"]
    y = veri["yapilandirma"]
    return {"saat": float(y["tohumlar"]) * float(y["dakika"]) / 60.0, "s": veri["senaryolar"]}


def _sayim(rs: list[dict], alan: str, niyet: str | None = None) -> tuple[float, float]:
    """(rate per hour, hours) over the seeds; `alan` 'soz' with `niyet` counts that intent only."""
    saat = sum(r["saat"] for r in rs)
    if alan == "soz" and niyet:
        n = sum(1 for r in rs for _, i in r["soz"] if i == niyet)
    else:
        n = sum(len(r[alan]) for r in rs)
    return (n / saat if saat else 0.0), saat


_ANAHTAR = {"soz": "soz_sa", "gezinme": "gezinme_sa", "dusunce": "dusunce_sa"}
_NIYET = {"watch": "yorum_sa", "narration": "anlatim_sa", "inner_monologue": "ic_ses_sa"}


def _karsilastir(senaryo: str, alan: str, niyet: str | None = None) -> tuple[float, float, float]:
    """(new rate, baseline rate, noise allowance Z·σ) for one scenario and measure."""
    tb = _taban()
    b = float(tb["s"][senaryo][_NIYET[niyet] if niyet else _ANAHTAR[alan]])
    yeni, saat = _sayim(_hepsi(senaryo), alan, niyet)
    lam = max(yeni, b, 1.0 / min(saat, tb["saat"]))   # at least one event's worth: rare rates stay comparable
    return yeni, b, Z * math.sqrt(lam / saat + lam / tb["saat"])


def _en_cok(senaryo, alan, kat, niyet=None):
    yeni, b, pay = _karsilastir(senaryo, alan, niyet)
    check(yeni <= kat * b + pay, f"{senaryo}/{niyet or alan}: {yeni:.2f}/h ≤ {kat}× baseline {b:.2f}/h (+{pay:.2f})")
    return yeni, b


def _en_az(senaryo, alan, kat, niyet=None):
    yeni, b, pay = _karsilastir(senaryo, alan, niyet)
    check(yeni >= kat * b - pay, f"{senaryo}/{niyet or alan}: {yeni:.2f}/h ≥ {kat}× baseline {b:.2f}/h (−{pay:.2f})")
    return yeni, b


# ---------------------------------------------------------------- Task 0: harness
def yalitim():
    yollar = L.yalitim_denetle()
    for ad in ("will", "rapport", "commitments", "mood", "lucy_state", "absence"):
        check(ad in yollar and L._under_tmp(yollar[ad]), f"{ad} deposu geçici klasörde: {yollar.get(ad)}")
    for k in ("JARVIS_LIFE_FILE", "JARVIS_WILL_FILE", "JARVIS_RAPPORT_FILE"):
        check(L._under_tmp(os.environ[k]), f"{k} geçici klasörde")
    if "life" in yollar:
        check(L._under_tmp(yollar["life"]), f"life deposu geçici klasörde: {yollar['life']}")
    from core.mind import will

    gercek = ROOT / "data" / "will.json"
    with patch.object(will, "STORE", gercek):
        try:
            L.run("bosta", 1, dakika=1.0)
            hata = False
        except L.YalitimHatasi:
            hata = True
    check(hata, "depo gerçek data/ yolunu gösterirse koşu başlamaz (kapalı-güvenli)")


def duzenek_deterministik():
    a = _kos("bosta", 1)
    c = _kos("bosta", 2)
    # Review finding: the tool itself must start each run on a fresh life store (no likings/satiation/rhythm leaked
    # from the run before). b runs right after another run's store, with no test-side cleanup.
    b = L.run("bosta", 1)
    check(a["soz"] == b["soz"] and a["gezinme"] == b["gezinme"], "aynı tohum → aynı söz ve gezinme")
    check(a["dusunce"] == b["dusunce"] and a["kipirti"] == b["kipirti"], "aynı tohum → aynı düşünce ve kıpırtı")
    check([k.get("secenek") for k in a["kararlar"]] == [k.get("secenek") for k in b["kararlar"]],
          "aynı tohum → aynı kararlar")
    check((a["soz"], a["gezinme"]) != (c["soz"], c["gezinme"]), "farklı tohum → farklı söz/gezinme")
    check(abs(a["saat"] - 1.0) < 1e-9, f"60 dk = 1 saat: {a['saat']}")
    check(len(a["gezinme"]) > 0, f"boştayken gezinir: {len(a['gezinme'])}")
    print(f"  bosta tohum 1: söz {len(a['soz'])}, gezinme {len(a['gezinme'])}, düşünce {len(a['dusunce'])}, "
          f"kıpırtı {len(a['kipirti'])}, karar {len(a['kararlar'])}; tohum 2: söz {len(c['soz'])}, "
          f"gezinme {len(c['gezinme'])}")


def ag_yok():
    """The test's own guard (independent of the harness's): model, vision and socket calls are 0."""
    from core import llm_gateway
    from tools import vision

    cagri = []

    def yasak(ad):
        def f(*_a, **_k):
            cagri.append(ad)
            raise AssertionError(f"ağ çağrısı: {ad}")
        return f

    with patch.object(llm_gateway, "create", yasak("llm_gateway.create")), \
         patch.object(vision, "analyze_frame_fast", yasak("vision.analyze_frame_fast")):
        sonuc = [L.run(s, 3, dakika=15.0) for s in ("video", "anlatim", "kus", "lucy_ile")]
    check(cagri == [], f"model/görme çağrısı yok: {cagri}")
    check(all(r["ag"] == [] for r in sonuc), f"düzeneğin bekçisi de çağrı görmedi: {[r['ag'] for r in sonuc]}")
    check(all(r["ag"] == [] for r in _ONBELLEK.values()), "ortak koşularda da ağ yok")


def senaryolar():
    """Every scenario runs; meaningful side effects are visible."""
    r = L.run("ritim", 1, dakika=1440.0, adim_sn=180.0, gun=1)
    check(r["el"] == [] and r["istek_yasam"] == 0 and r["ag"] == [], "ritim: özerklik kapalı → iş/istek yok, ağ yok")
    check(any(n == "watch" for t in TOHUMLAR for _, n in _kos("video", t)["soz"]), "izlerken yorum yapar (watch)")
    check(any(n == "narration" for t in TOHUMLAR for _, n in _kos("anlatim", t)["soz"]),
          "anlatım kipinde anlatır (narration)")
    check(_kos("kus", 1).get("kus_bas") == "sulk", f"kus senaryosu küs başlar: {_kos('kus', 1).get('kus_bas')}")
    check(all(_kos("eray_konusuyor", t)["soz"] == [] for t in TOHUMLAR), "zemin Eray'dayken söz yok")
    check(all(_kos("yok", t)["soz"] == [] for t in TOHUMLAR), "Eray yokken sesli söz yok")


def gorusme_sessiz():
    for t in TOHUMLAR:
        r = _kos("gorusme", t)
        check(r["soz"] == [] and r["gezinme"] == [], f"görüşmede söz ve gezinme yok: {r['soz'][:3]} {r['gezinme'][:3]}")


def taban_dosyasi():
    check(L.TABAN.is_file(), f"taban dosyası var: {L.TABAN}")
    veri = json.loads(L.TABAN.read_text(encoding="utf-8"))
    for bolum in ("hizli", "tam"):
        check(bolum in veri and "senaryolar" in veri[bolum] and "yapilandirma" in veri[bolum], f"{bolum} bölümü")
        sen = veri[bolum]["senaryolar"]
        for s in L.SENARYOLAR:
            check(s in sen, f"{bolum}: {s} senaryosu tabanda")
            for k in ("soz_sa", "gezinme_sa", "dusunce_sa", "yorum_sa", "anlatim_sa", "ic_ses_sa", "kipirti_sa"):
                check(isinstance(sen[s].get(k), (int, float)), f"{bolum}/{s}: {k}")


# ---------------------------------------------------------------- Task 11: rate criteria vs the baseline
def soz_tavan_ve_taban():
    """Spontaneous utterances ≤ 1.0× baseline everywhere; idle and with-Lucy ≥ 0.5×."""
    for s in KRITER_SENARYOLARI:
        _en_cok(s, "soz", 1.0)
    for s in ("bosta", "lucy_ile"):
        _en_az(s, "soz", 0.5)


def gezinme_seyreklesmez():
    """Wandering does not get rarer (Eray: "dolaşmayı görmedim" — I didn't see the wandering): ≥ 0.8× baseline."""
    for s in KRITER_SENARYOLARI:
        _en_az(s, "gezinme", 0.8)


def izleme_anlatim_kus():
    """Event-driven speech keeps its life: video comments 0.7–1.0×, narration ≥ 0.8×, a hurt inner voice ≥ 0.8×."""
    _en_az("video", "soz", 0.7, "watch")
    _en_cok("video", "soz", 1.0, "watch")
    _en_az("anlatim", "soz", 0.8, "narration")
    _en_az("kus", "soz", 0.8, "inner_monologue")


def oyun_kod_sessiz():
    for s in ("oyun", "kod"):
        _en_cok(s, "soz", 1.0)
        yeni, _ = _sayim(_hepsi(s), "soz")
        check(yeni <= 1.0, f"{s}: oyunda / odaklı işte söz ≈ 0 ({yeni:.2f}/h)")


def dusunce_ayni():
    """Inner-voice thinking keeps the baseline distribution (its path did not change): per scenario and in total the
    difference stays within 20% of the baseline plus counting noise."""
    tb = _taban()
    top_yeni = top_b = top_saat = 0.0
    for s in KRITER_SENARYOLARI:
        yeni, b, pay = _karsilastir(s, "dusunce")
        check(abs(yeni - b) <= 0.2 * b + pay, f"{s}: düşünce {yeni:.2f}/h ~ taban {b:.2f}/h (±20% +{pay:.2f})")
        _, saat = _sayim(_hepsi(s), "dusunce")
        top_yeni += yeni * saat
        top_b += b
        top_saat = saat
    n = len(KRITER_SENARYOLARI)
    ort_yeni, ort_b = top_yeni / (top_saat * n), top_b / n
    pay = Z * math.sqrt(max(ort_yeni, ort_b) / (top_saat * n) + max(ort_yeni, ort_b) / (tb["saat"] * n))
    check(abs(ort_yeni - ort_b) <= 0.2 * ort_b + pay,
          f"toplam düşünce {ort_yeni:.2f}/h ~ taban {ort_b:.2f}/h (±20% +{pay:.2f})")


# ---------------------------------------------------------------- Task 11: decision criteria
def gorusme_ve_el():
    """Meeting: no speech, no body. ozerklik off → no own-work start, no engine start, no wish of her own life."""
    for t in TOHUMLAR:
        r = _kos("gorusme", t)
        check(not any(k.get("tur") in ("soz", "beden", "el") for k in r["kararlar"]),
              f"görüşmede söz/beden/el kararı yok: {[k.get('secenek') for k in r['kararlar']]}")
    for s in KRITER_SENARYOLARI:
        for r in _hepsi(s):
            check(r["el"] == [], f"{s}: özerklik kapalı → autonomy.start yok ({r['el'][:3]})")
            check(r["istek_yasam"] == 0, f"{s}: özerklik kapalı → will.desire(kaynak='yasam') yok")
            check(not any(k.get("tur") == "el" for k in r["kararlar"]), f"{s}: el kararı yok")
    check(_ENGINE_START == [], f"görev motoru başlamadı: {_ENGINE_START}")


def hic_var():
    for s in KRITER_SENARYOLARI:
        hic = sum(r["hic"] for r in _hepsi(s))
        check(hic > 0, f"{s}: 'hiçbir şey' seçeneği seçiliyor ({hic})")
    c = Counter(str(k.get("tur")) for r in _hepsi("oyun") for k in r["kararlar"])
    check(c and c.most_common(1)[0][0] == "hic", f"oyunda en sık seçim 'hiçbir şey': {c}")
    for s in ("eray_konusuyor",):
        check(not any(k.get("tur") == "soz" for r in _hepsi(s) for k in r["kararlar"]),
              f"{s}: zemin Eray'dayken söz kararı yok")


def neden_var():
    """Every spontaneous decision carries a reason; reasons never contain digits."""
    n = 0
    for s in KRITER_SENARYOLARI:
        for r in _hepsi(s):
            for k in r["kararlar"]:
                neden = str(k.get("neden_tr") or k.get("neden") or "")
                check(not any(ch.isdigit() for ch in neden), f"{s}: nedende sayı yok: {neden!r}")
                if k.get("tur") != "hic":
                    check(bool(neden.strip()), f"{s}: {k.get('secenek')} kararının nedeni var")
                    n += 1
    check(n > 0, f"hiçbir-şey dışı kararlar ölçüldü ({n})")


def _canli_durum(A, life, **kw):
    """Hand-built snapshot with every channel ripe (real advertisers + live persona tuning decide)."""
    from core.mind import initiative, urges

    g = life.Gorunum(etkinlikler=tuple(life.catalog(now=1000.0)), sevgi=MappingProxyType({}),
                     doyma=MappingProxyType({}), aliskanlik=MappingProxyType({}))
    base = dict(now=1000.0, kaynak="tick", olgun=frozenset(urges.CHANNELS), olaylar=("sikilma",),
                ctx=initiative.Context(activity="boşta", idle_sec=600.0), duzey={c: 1.0 for c in urges.CHANNELS},
                alicilik={c: 1.0 for c in urges.SOZ_KANALLARI}, beden_alicilik=1.0, zemin={"holder": "bos"},
                varlik="present", duygu={"playful": 0.5, "energy": 0.7}, sikilma=0.8, enerji=0.7, yorgunluk=0.0,
                eray_etkinlik="boşta", eray_tonu="", simdiki=None, yasam=g, amaclar=(), ozerklik=False,
                gorev_motoru=False, bos_monitor=True, ses_caliyor=False)
    base.update(kw)
    return A.Durum(**base)


def zemin_dolu():
    """While the floor is Eray's / Lucy's: 0 speech decisions in 10 000 (the one hard rule, ADR-044)."""
    from core.mind import advertisers, initiative, life
    from core.mind import arbiter as A

    A.reset_for_tests()
    advertisers.install()
    rng = random.Random("zemin_dolu")
    from core.mind import urges

    # Two snapshots: every channel ripe (body competes), and speech only (body not receptive) where speech wins
    # when the floor is free — so "0 speech" below is a real gate, not a lost competition.
    hepsi = _canli_durum(A, life)
    soz_ = _canli_durum(A, life, olgun=frozenset(urges.SOZ_KANALLARI), beden_alicilik=0.0)
    dolu = [dataclasses.replace(d, zemin=MappingProxyType({"holder": h}))
            for d in (hepsi, soz_) for h in ("eray", "lucy")]
    turler: Counter = Counter()
    with patch.object(initiative, "satisfy", lambda *a, **k: None),          patch.object(initiative, "pass_over", lambda *a, **k: None):
        serbest: Counter = Counter()
        for _ in range(300):
            s = A.karar(_durum=soz_, rng=rng)
            serbest[s.secenek.tur if s else None] += 1
        for i in range(10_000):
            s = A.karar(_durum=dolu[i % len(dolu)], rng=rng)
            turler[s.secenek.tur if s else None] += 1
    check(serbest.get("soz", 0) > 0, f"zemin boşken aynı durumda söz seçilebiliyor (denetim anlamlı): {serbest}")
    check(turler.get("soz", 0) == 0, f"zemin doluyken 10 000 kararda söz yok: {turler}")
    check(sum(v for k, v in turler.items() if k) > 0, f"zemin doluyken başka seçenekler yaşıyor: {turler}")
    A.reset_for_tests()


def cokme_yok():
    """Live persona tuning: two in-band options in the same state both live (> 10% each in 1000); an out-of-band one
    is never chosen in 10 000; a liked ongoing activity switches less than its no-continuation twin."""
    from core.mind import arbiter as A
    from core.mind import initiative, life

    def opt(ad, x, **kw):
        return A.Secenek(ad=ad, tur="ic", tetik=frozenset({"x"}), bilesenler=(A.Bilesen("istek", x, "gerekli", "istedin"),),
                         yap=lambda _s: A.Sonuc("yapildi"), **kw)

    g = life.Gorunum(etkinlikler=(), sevgi=MappingProxyType({"a": 0.9}), doyma=MappingProxyType({"a": 0.0}),
                     aliskanlik=MappingProxyType({}))
    d0 = _canli_durum(A, life, olgun=frozenset(), olaylar=("x",), duygu={"playful": 0.0}, yasam=g)

    def many(n, opts, d, tohum):
        A.reset_for_tests()
        with A._LOCK:
            A._S.reklamcilar.clear()
        A.register("test", lambda _d: list(opts))
        rng = random.Random(tohum)
        c: Counter = Counter()
        for _ in range(n):
            s = A.karar(_durum=d, rng=rng)
            c[s.secenek.ad if s else None] += 1
        return c

    with patch.object(initiative, "satisfy", lambda *a, **k: None), \
         patch.object(initiative, "pass_over", lambda *a, **k: None):
        c = many(1000, [opt("hobi:a", 1.0), opt("hobi:b", 0.85)], d0, "cokme")
        check(c["hobi:a"] > 100 and c["hobi:b"] > 100, f"bant içi iki seçenek de yaşıyor (>%10): {c}")
        c2 = many(10_000, [opt("hobi:a", 1.0), opt("hobi:b", 0.85), opt("hobi:c", 0.3)], d0, "bant_disi")
        check(c2["hobi:c"] == 0, f"bant dışı seçenek 10 000 kararda seçilmez: {c2}")
        a, b = opt("hobi:a", 0.8, etkinlik="a", surer=True), opt("hobi:b", 0.8, etkinlik="b")
        cur = A.Secim(id="cur", secenek=a, skor=0.8, neden_tr="", ikinci="", ikinci_engel="", olgun=frozenset(),
                      olaylar=(), kaynak="tick", at=0.0)
        sur = many(2000, [a, b], _canli_durum(A, life, olgun=frozenset(), olaylar=("x",), duygu={"playful": 0.0},
                                              yasam=g, simdiki=cur), "surdurme")
        ikiz = many(2000, [a, b], d0, "surdurme")
        check(sur["hobi:b"] < ikiz["hobi:b"], f"sevilen süren uğraştan daha az kopar: {sur} < ikiz {ikiz}")
    A.reset_for_tests()


# ---------------------------------------------------------------- Task 11: liking, habit, rhythm (life store)
def _temiz_life(ad: str):
    from core.mind import life

    yol = L.TMP / f"{ad}.json"
    if yol.exists():
        yol.unlink()
    life.reset_for_tests(str(yol))
    if not L._under_tmp(life.STORE):
        raise L.YalitimHatasi(f"life deposu geçici klasör dışında: {life.STORE}")
    return life


def _gun_saat(gun: int, saat: float) -> float:
    return L._yerel_baslangic(0) + gun * 86400.0 + saat * 3600.0


def sevgi_degisir():
    """14 simulated days of teasing Eray at night: a laughing Eray grows the liking above the persona prior, an
    insulting Eray shrinks it below; left alone, it returns to the prior; an unused acquired interest fades out."""
    from core.mind import life as _l

    sonuc = {}
    for ikiz, arti, eksi, d_val in (("saka", 1.0, 0.0, 0.05), ("hakaret", 0.0, 1.0, -0.1)):
        life = _temiz_life(f"sevgi_{ikiz}")
        onsel = life.sevgi("erayla_ugrasmak", now=_gun_saat(0, 12))
        for g in range(14):
            t = _gun_saat(g, 22)
            did = life.note_done("erayla_ugrasmak", "boşta", kanit="takıldı", now=t)
            k = life.keyif(_l.KeyifGirdisi(sikilma_once=0.6, sikilma_sonra=0.5, valens_once=0.0, valens_sonra=d_val,
                                           oyunbaz_once=0.4, oyunbaz_sonra=0.4 + d_val, eray_arti=arti, eray_eksi=eksi))
            check(k is not None, f"{ikiz}: kanıttan keyif ölçüldü")
            check(life.note_outcome(did, k, now=t + 60.0), f"{ikiz}: deneyim kapandı")
        son = _gun_saat(14, 12)
        sonuc[ikiz] = (onsel, life.sevgi("erayla_ugrasmak", now=son))
        donus = life.sevgi("erayla_ugrasmak", now=son + 365 * 86400.0)
        check(abs(donus - onsel) < 0.01, f"{ikiz}: yapılmayınca önsele döner ({donus:.3f} ~ {onsel:.3f})")
    check(sonuc["saka"][1] > sonuc["saka"][0], f"şakayla karşılanan takılma sevgisi büyür: {sonuc['saka']}")
    check(sonuc["hakaret"][1] < sonuc["hakaret"][0], f"terslenen takılma sevgisi küçülür: {sonuc['hakaret']}")
    life = _temiz_life("edinilen")
    t0 = _gun_saat(0, 12)
    key = life.add_acquired("kuş videoları", "izle_kendi", "kuşlar", "", 0.45, "birlikte izledik", now=t0)
    check(any(e.anahtar == key for e in life.catalog(now=t0)), "edinilen ilgi katalogda")
    check(not any(e.anahtar == key for e in life.catalog(now=t0 + 30 * 86400.0)),
          "kullanılmayan edinilen ilgi katalogdan söner")
    print(f"  sevgi önsel {sonuc['saka'][0]:.3f} → şaka {sonuc['saka'][1]:.3f} / hakaret {sonuc['hakaret'][1]:.3f}")


def aliskanlik_ve_ritim():
    """14 days of Eray's day (09–12 focused work, 21–24 game, nights away): day 14 expects more liveliness at 22:00
    than at 10:00 and the energy resting target follows; an enjoyed nightly activity becomes a night habit; with no
    history the hour has exactly zero effect."""
    from soul import mood

    life = _temiz_life("ritim_bos")
    aksam, sabah = _gun_saat(14, 22), _gun_saat(14, 10)
    check(life.expected_liveliness(now=aksam) is None, "veri yok → beklenen hareketlilik yok")
    for taban in (0.72, 0.45):
        check(mood._ritim_hedef(taban, aksam) == taban, f"veri yok → enerji hedefi tam taban ({taban})")
    check(life.aliskanlik("pencere_kenarinda_oturmak", "oyun", now=aksam) == 0.0, "geçmiş yok → alışkanlık tam 0")

    life = _temiz_life("ritim")
    for g in range(14):
        for saat, tur in ((0, "yok"), (9, "odaklı_iş"), (12, "boşta"), (21, "oyun")):
            life.note_eray_state(tur, now=_gun_saat(g, saat))
        t = _gun_saat(g, 22)
        did = life.note_done("pencere_kenarinda_oturmak", "oyun", kanit="oturdu", now=t)
        life.note_outcome(did, 0.5, now=t + 600.0)
    life.note_eray_state("yok", now=_gun_saat(14, 0))
    life.note_eray_state("odaklı_iş", now=_gun_saat(14, 9))
    e_aksam, e_sabah = life.expected_liveliness(now=aksam), life.expected_liveliness(now=sabah)
    check(e_aksam is not None and e_sabah is not None and e_aksam > e_sabah,
          f"14. gün: beklenen hareketlilik 22:00 > 10:00 ({e_aksam} > {e_sabah})")
    h_aksam, h_sabah = mood._ritim_hedef(0.45, aksam), mood._ritim_hedef(0.45, sabah)
    check(h_aksam > h_sabah, f"enerjinin dinlenme hedefi akşam > sabah ({h_aksam:.3f} > {h_sabah:.3f})")
    a_aksam = life.aliskanlik("pencere_kenarinda_oturmak", "oyun", now=aksam)
    a_sabah = life.aliskanlik("pencere_kenarinda_oturmak", "oyun", now=sabah)
    check(a_aksam > a_sabah, f"her gece keyifle yapılan uğraş gece alışkanlığı ({a_aksam:.3f} > {a_sabah:.3f})")
    print(f"  ritim: beklenen {e_aksam:.3f}/{e_sabah:.3f}, enerji hedefi {h_aksam:.3f}/{h_sabah:.3f}, "
          f"alışkanlık {a_aksam:.3f}/{a_sabah:.3f}")
    life.reset_for_tests(str(L.TMP / "life.json"))


IZLE_TOHUMLARI = (1, 2, 3, 4)   # odd: fullscreen picture, even: a player window (life_sim `_izle_beden_kur`)


def birlikte_izleme_bedeni():
    """C5 V1: watching together ends near / on the watched window without covering the picture in ≥ 75% of seeds;
    fullscreen never on the picture's top edge; speech stays within the `video` baseline (body verbs never speak)."""
    rs = [_kos("video_together", t) for t in IZLE_TOHUMLARI]
    iyi = [r["izle"]["yakin"] and r["izle"]["ortme"] == 0.0 for r in rs]
    check(sum(iyi) >= 0.75 * len(rs), f"video_together: yakın ve örtmeden {sum(iyi)}/{len(rs)} "
                                      f"({[(r['izle']['tur'], r['izle']['durus']) for r in rs]})")
    check(not any(r["izle"]["tam"] and r["izle"]["kendi"] for r in rs), "tam ekranda resmin üst kenarına oturmaz")
    tb = _taban()
    b = float(tb["s"]["video"]["soz_sa"])
    yeni, saat = _sayim(rs, "soz")
    lam = max(yeni, b, 1.0 / min(saat, tb["saat"]))
    pay = Z * math.sqrt(lam / saat + lam / tb["saat"])
    check(yeni <= b + pay, f"video_together: söz {yeni:.2f}/h ≤ video tabanı {b:.2f}/h (+{pay:.2f})")


def _ozet_yazdir():
    tb = _taban()["s"]
    satir = []
    for s in KRITER_SENARYOLARI:
        rs = _hepsi(s)
        soz, _ = _sayim(rs, "soz")
        gez, _ = _sayim(rs, "gezinme")
        dus, _ = _sayim(rs, "dusunce")
        karar = sum(len(r["kararlar"]) for r in rs)
        hic = sum(r["hic"] for r in rs)
        satir.append(f"{s} söz {soz:.2f}/{tb[s]['soz_sa']} gez {gez:.2f}/{tb[s]['gezinme_sa']} "
                     f"düş {dus:.2f}/{tb[s]['dusunce_sa']} hiç {hic}/{karar}")
    print("  (yeni/taban, saatte) " + "; ".join(satir))


def main():
    once = L.veri_damgasi()
    for t in (yalitim, duzenek_deterministik, ag_yok, gorusme_sessiz, senaryolar, taban_dosyasi,
              soz_tavan_ve_taban, gezinme_seyreklesmez, izleme_anlatim_kus, oyun_kod_sessiz, dusunce_ayni,
              gorusme_ve_el, hic_var, neden_var, zemin_dolu, cokme_yok, sevgi_degisir, aliskanlik_ve_ritim,
              birlikte_izleme_bedeni):
        print(f"- {t.__name__}")
        t()
    _ozet_yazdir()
    check(L.veri_damgasi() == once, "gerçek data/*.json dosyalarına dokunulmadı")
    print(f"life_sim_test: {PASS} kontrol geçti")


if __name__ == "__main__":
    main()
