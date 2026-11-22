"""C4 curiosity simulation harness (`tools/curiosity_sim.py`, Task 0) and the pre-C4 baseline.

The harness is seeded and deterministic; it never reaches the network / model / vision and never touches the real
`data/` files. Baseline: `tests/data/curiosity_sim_taban.json` (`python -m tools.curiosity_sim --taban`, written from
the post-Y1, pre-C4 code). Task 5 C4 criteria: 8 seeds x 20 simulated minutes, range-based (statistical inner
state, never exact counts), run once in parallel worker processes and cached.

Tuned `ic_dunya` values (C4 T5, ADR-051) vs the T0 pre-C4 baseline (looks/h, 8-seed means at tuning time):
`kanallar.merak.k` 0.02 -> 0.11, `besleme.merak_akis` 0.02 -> 0.5, `merak.alisma_tau_sn` 240 -> 360.
guclu_anlar 84.5 -> ~68 (hemen 1.0 -> ~0.74), surekli_aksiyon 355.5 -> ~221 (timer gone, habituation),
sus_ricasi 75.5 -> ~67 (='sus' does not blind her), siradan_is 0 -> 0; watch speech guclu 15 -> ~15, surekli 55.5 -> ~67.
"""
import json
import os
import statistics
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Importing the harness sets up the isolation env (AFTER .env); it must load before the stores.
from tools import curiosity_sim as C  # noqa: E402
from tools import life_sim as LS  # noqa: E402

PASS = 0
TOHUMLAR = tuple(range(8))
DAKIKA = 20.0
_ONBELLEK: dict = {}
_SENARYOLAR = ("siradan_is", "guclu_anlar", "surekli_aksiyon", "yeni_sayfa", "sus_ricasi", "eray_konusuyor",
               "canli_sohbet", "yokluk", "mahremiyet", "gorusme", "sigorta")


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def _kos(senaryo: str, tohum: int) -> dict:
    key = (senaryo, tohum)
    if key not in _ONBELLEK:
        _ONBELLEK[key] = C.run(senaryo, tohum, minutes=DAKIKA)
    return _ONBELLEK[key]


def _hepsi(senaryo: str) -> list[dict]:
    return [_kos(senaryo, s) for s in TOHUMLAR]


def _kos_is(args):
    senaryo, tohum = args
    return C.run(senaryo, tohum, minutes=DAKIKA)


def _isci_bekcisi() -> None:
    """Pool-worker initializer: exit when the parent test process dies.

    run_all kills only this test process on TIMEOUT; on Windows the spawned workers then lived on for hours, kept
    logs/test/system.log open, and once it reached its rotation size every later test that logged hung (rollover
    fails while another process holds the file)."""
    import multiprocessing
    import threading

    parent = multiprocessing.parent_process()
    if parent is None:
        return

    def _bekle():
        parent.join()
        os._exit(1)

    threading.Thread(target=_bekle, name="parent-watch", daemon=True).start()


def _onceden_kos() -> None:
    """Fill the cache once, in parallel processes (each process has its own isolated temp stores)."""
    import tempfile

    isler = [(s, t) for s in _SENARYOLAR for t in TOHUMLAR]
    # Workers re-import everything at spawn: give them a private log dir so they never hold the suite's shared
    # logs/test files open.
    eski = os.environ.get("JARVIS_LOG_DIR")
    os.environ["JARVIS_LOG_DIR"] = tempfile.mkdtemp(prefix="jarvis_cursim_logs_")
    try:
        with ProcessPoolExecutor(max_workers=max(1, min(6, os.cpu_count() or 1)), initializer=_isci_bekcisi) as ex:
            for key, r in zip(isler, ex.map(_kos_is, isler)):
                _ONBELLEK[key] = r
    finally:
        if eski is None:
            os.environ.pop("JARVIS_LOG_DIR", None)
        else:
            os.environ["JARVIS_LOG_DIR"] = eski


def _sa(rs: list[dict], f=lambda r: len(r["bakislar"])) -> float:
    return sum(f(r) for r in rs) / sum(r["saat"] for r in rs)


def duzenek_deterministik():
    a = C.run("guclu_anlar", 1, minutes=DAKIKA)
    b = _kos("guclu_anlar", 1)
    check(a["bakislar"] == b["bakislar"] and a["sozler"] == b["sozler"], "same seed -> same looks and speech")
    c = _kos("guclu_anlar", 0)
    check(a["bakislar"] != c["bakislar"], "different seed -> different looks")


def sema():
    r = _kos("guclu_anlar", 0)
    for k in ("bakislar", "gorme_cagrisi", "pencere", "kolaj", "sozler", "bosa", "istisna", "anlar", "ag"):
        check(k in r, f"result has key {k}")
    check(r["gorme_cagrisi"] == len(r["bakislar"]) == r["pencere"] + r["kolaj"], "every look is a collage or window look")
    check(abs(r["saat"] - DAKIKA / 60.0) < 1e-6, "fake clock advanced exactly the requested minutes")
    check(sorted(r["bakislar"]) == r["bakislar"], "look times are chronological")


def ag_yok():
    for s in ("guclu_anlar", "sigorta", "yokluk"):
        check(all(not r["ag"] for r in _hepsi(s)), f"{s}: no network / model / foreign vision call")
    check(len(C.SENARYOLAR) == len(set(C.SENARYOLAR)), "scenario names are unique")


def paired_worlds():
    """`sus_ricasi` shares the strong-moments world with `guclu_anlar`: the same moments, so a difference is Lucy's."""
    for s in TOHUMLAR:
        check(_kos("sus_ricasi", s)["anlar"] == _kos("guclu_anlar", s)["anlar"], f"seed {s}: same strong moments")


def taban_bugun():
    """Pre-C4 habits stay recorded in the baseline file; T3 retired them (ADR-044: no refresh timer, no collage-only gate).

    Live runs check only what C4 keeps, plus that the retired timer habit is gone (Task 5 criteria are below).
    """
    check(all(not r["bakislar"] for r in _hepsi("siradan_is")), "dull focused work -> no look")
    check(all(not r["sozler"] for r in _hepsi("siradan_is")), "no speech while Eray does focused work")
    ga = _hepsi("guclu_anlar")
    check(sum(len(r["bakislar"]) for r in ga) > 0, "strong moments get looks")
    sen = json.loads(C.TABAN.read_text(encoding="utf-8"))["senaryolar"]
    g0, s0, u0 = sen["guclu_anlar"], sen["surekli_aksiyon"], sen["sus_ricasi"]
    check(g0["kolaj_sa"] > 0 and g0["pencere_sa"] > 0, "baseline: pre-C4 had both collage and window looks")
    check(s0["pencere_sa"] > 3 * g0["pencere_sa"], "baseline: pre-C4 re-looked continuous action on a fixed timer")
    check(u0["kolaj_sa"] <= g0["kolaj_sa"] and u0["pencere_sa"] == g0["pencere_sa"],
          "baseline: pre-C4 'sus' gated only the collage look")
    sa = _hepsi("surekli_aksiyon")
    sa_sa = sum(len(r["bakislar"]) for r in sa) / sum(r["saat"] for r in sa)
    # Continuous action stays interesting, so curiosity looks often, but habituation keeps it under the old timer rate
    # (the timer's absence itself is a source audit in curiosity_test.kaynak_denetimi).
    check(sa_sa < s0["bakis_sa"], f"C4: continuous action looked at less than the pre-C4 timer ({sa_sa:.1f}/h)")


def odakli_is_az_soz():
    """C4 criterion: she speaks little while Eray does focused work; looks/hour stay within 2x the T0 baseline.

    The look ceiling is a TEST criterion over the sim report, never a runtime cap (ADR-044).
    """
    sen = json.loads(C.TABAN.read_text(encoding="utf-8"))["senaryolar"]
    rs = _hepsi("siradan_is")
    saat = sum(r["saat"] for r in rs)
    soz_sa = sum(len(r["sozler"]) for r in rs) / saat
    check(soz_sa <= sen["siradan_is"]["soz_sa"] + 1e-9, f"focused work: speech/h {soz_sa:.1f} not above baseline")
    check(soz_sa <= 1.0, "focused work: she speaks (almost) nothing")
    for ad in ("siradan_is", "guclu_anlar", "surekli_aksiyon", "yeni_sayfa", "sus_ricasi"):
        rr = _hepsi(ad)
        bakis_sa = sum(len(r["bakislar"]) for r in rr) / sum(r["saat"] for r in rr)
        print(f"  {ad}: looks/h {bakis_sa:.1f} (baseline {sen[ad]['bakis_sa']:.1f})")
        check(bakis_sa <= 2.0 * sen[ad]["bakis_sa"] + 1e-9, f"{ad}: looks/h {bakis_sa:.1f} <= 2x baseline")


def eray_konusuyor_sessiz():
    check(all(not r["sozler"] for r in _hepsi("eray_konusuyor")), "Eray talking -> Lucy never speaks")


def gizlilik_sifir():
    for s in ("yokluk", "mahremiyet", "gorusme"):
        check(all(r["gorme_cagrisi"] == 0 for r in _hepsi(s)), f"{s}: zero vision calls")


def sigorta_calisir():
    rs = _hepsi("sigorta")
    check(all(r["gorme_cagrisi"] > 0 for r in rs), "fuse scenario: looks are attempted")
    check(all(r["kolaj"] == 0 and r["pencere"] == 0 for r in rs), "fuse scenario: no successful look")


def sayfa_degisimi():
    rs = _hepsi("yeni_sayfa")
    check(all(len(r["sayfa_degisimi"]) == 1 for r in rs), "new-page scenario switches the page once")


def taban_dosyasi():
    p = C.TABAN
    check(p.exists(), "baseline file exists (python -m tools.curiosity_sim --taban)")
    d = json.loads(p.read_text(encoding="utf-8"))
    sen = d["senaryolar"]
    check(set(sen) == set(C.SENARYOLAR), "baseline has every scenario")
    for ad, satir in sen.items():
        for k in ("bakis_sa", "kolaj_sa", "pencere_sa", "soz_sa", "watch_soz_sa", "bosa_sa", "en_uzun_bakissiz_sn"):
            check(k in satir and satir[k] >= 0, f"baseline {ad}.{k}")
    check(sen["siradan_is"]["bakis_sa"] == 0.0 and sen["siradan_is"]["soz_sa"] == 0.0,
          "baseline: focused work has no looks and no speech")
    check(all(sen[s]["bakis_sa"] == 0.0 for s in ("yokluk", "mahremiyet", "gorusme")), "baseline: privacy -> 0 looks")
    check(sen["surekli_aksiyon"]["bakis_sa"] > sen["guclu_anlar"]["bakis_sa"], "baseline: continuous action looked at most")
    check("not" in d, "baseline is annotated")


# ---------------------------------------------------------------- C4 Task 5 criteria (8 seeds, ranges)
def siradan_dakikalarca():
    rs = _hepsi("siradan_is")
    check(all(C.pencere_bakissiz(r["bakislar"], r["saat"] * 3600) >= 300 for r in rs),
          "dull focused work: every seed has a >= 5 min stretch without a look")
    check(_sa(rs) < _sa(_hepsi("guclu_anlar")), "dull work is looked at less than strong moments")


def guclu_an_hemen():
    oran = statistics.mean(C._hemen(r) for r in _hepsi("guclu_anlar"))
    print(f"  guclu_anlar: share of strong moments looked at within 15 s = {oran:.2f}")
    check(oran >= 0.6, f"strong moments are mostly looked at within 15 s: {oran:.2f}")


def art_arda_mumkun():
    rs = _hepsi("guclu_anlar") + _hepsi("surekli_aksiyon")
    en_kisa = min(b - a for r in rs for a, b in zip(r["bakislar"], r["bakislar"][1:]))
    check(en_kisa < 5.0, f"two looks can come back to back (no fixed floor): {en_kisa}")


def _cv(xs: list[float]) -> float:
    iv = [b - a for a, b in zip(xs, xs[1:])]
    if len(iv) < 2:
        return 0.0
    m = statistics.mean(iv)
    return statistics.pstdev(iv) / m if m else 0.0


def duzensiz():
    cv = statistics.mean(_cv(r["bakislar"]) for r in _hepsi("guclu_anlar"))
    check(cv > 0.5, f"look intervals are irregular (CV {cv:.2f} > 0.5)")


def alisma_azaltir():
    ucte = DAKIKA * 60.0 / 3.0
    rs = _hepsi("surekli_aksiyon")
    ilk = sum(sum(1 for b in r["bakislar"] if b < ucte) for r in rs)
    son = sum(sum(1 for b in r["bakislar"] if b >= 2 * ucte) for r in rs)
    check(son < ilk, f"continuous action: habituation thins looks (first third {ilk} > last third {son})")
    once = sonra = 0
    for r in _hepsi("yeni_sayfa"):
        c = r["sayfa_degisimi"][0]
        once += sum(1 for b in r["bakislar"] if c - 300 <= b < c)
        sonra += sum(1 for b in r["bakislar"] if c <= b < c + 300)
    check(sonra > once, f"a new page refreshes curiosity (5 min after {sonra} > before {once})")


def sus_bakisi_degistirmez():
    g, u = _hepsi("guclu_anlar"), _hepsi("sus_ricasi")
    gb, ub = _sa(g), _sa(u)
    check(ub > 0 and abs(ub - gb) <= 0.2 * gb, f"'sus' request does not change looking: {ub:.1f} vs {gb:.1f}")
    gs, us = _sa(g, lambda r: len(r["sozler"])), _sa(u, lambda r: len(r["sozler"]))
    check(us < 0.5 * gs, f"'sus' request cuts speech: {us:.1f} < half of {gs:.1f}")


def eray_konusurken():
    rs = _hepsi("eray_konusuyor")
    check(_sa(rs) > 0, "Eray talking: she still looks")
    check(all(not r["sozler"] for r in rs), "Eray talking: no speech")


def sohbette_az():
    check(_sa(_hepsi("canli_sohbet")) < _sa(_hepsi("guclu_anlar")), "live chat: fewer looks than the same world quiet")


def sigorta_yagmursuz():
    rs = _hepsi("sigorta")
    check(all(r["istisna"] == 0 for r in rs), "fuse: no exception leaks")
    gaps = [b - a for r in rs for a, b in zip(r["bakislar"], r["bakislar"][1:])]
    pay = sum(g >= 2.0 for g in gaps) / max(1, len(gaps))
    check(pay >= 0.5, f"fuse: partial spend slows retries (>= 2 steps apart in {pay:.2f} of gaps)")


def izleme_yorum():
    """K4: the look result feeds the comment urge, so watching together turns into comments."""
    for ad in ("guclu_anlar", "surekli_aksiyon"):
        w = _sa(_hepsi(ad), lambda r: len(r["watch_sozleri"]))
        print(f"  {ad}: watch speech/h {w:.1f}")
        check(w > 0, f"{ad}: watch comments come from looks ({w:.1f}/h)")


def main():
    once = LS.veri_damgasi()
    _onceden_kos()
    for t in (duzenek_deterministik, sema, ag_yok, paired_worlds, taban_bugun, odakli_is_az_soz, eray_konusuyor_sessiz, gizlilik_sifir,
              sigorta_calisir, sayfa_degisimi, taban_dosyasi, siradan_dakikalarca, guclu_an_hemen, art_arda_mumkun,
              duzensiz, alisma_azaltir, sus_bakisi_degistirmez, eray_konusurken, sohbette_az, sigorta_yagmursuz,
              izleme_yorum):
        print(f"- {t.__name__}")
        t()
    check(LS.veri_damgasi() == once, "real data/*.json files untouched")
    print(f"curiosity_sim_test: {PASS} checks passed")


if __name__ == "__main__":
    main()
