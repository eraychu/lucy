"""Aklına gelenler (`core/mind/akil.py`): weighted random recall of her own past things for the life-loop look.

Checks (offline; every store is a temp one, never `data/`): two-stage draw (a source with one old item is still drawn
as often as any other), salience inside a source, the cue (stem equality, tokens in over half the pool dropped), the
decaying trace (drops and recovers with an injected clock, seeded from journal keys), the budget (never over 360, never
a cut line), empty pool -> "", one broken reader removes only its items, facts-only wording, secrets redacted, the
real readers on temp stores (memory below `unutma_esigi` never appears, a move Eray made is not called hers,
`will.ended` / `interests.past` are read-only).

    python tests/akil_test.py          # run
    python tests/akil_test.py --show   # also print the section built from the fixtures
"""
import os
import random
import sys
import tempfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

TMP = Path(tempfile.mkdtemp(prefix="akil_test_"))
os.environ["JARVIS_DATA_ROOT"] = str(TMP / "root")           # BEFORE any project import: never `data/`
os.environ["JARVIS_DB_PATH"] = str(TMP / "t.db")
os.environ["JARVIS_WILL_FILE"] = str(TMP / "will.json")
os.environ["JARVIS_LOG_DIR"] = str(TMP / "logs")
os.environ.pop("JARVIS_LUCY_MOVES_DIR", None)

import config.settings  # noqa: E402,F401
from core.mind import akil, interests, notebook, own_moves, will  # noqa: E402
from memory import db, hatiralar  # noqa: E402

PASS = 0
T0 = 1_800_000_000.0
DAY = 86400.0
SHOW = "--show" in sys.argv


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def _o(key, kaynak="a", lw=0.0, govde="bir şey", bas="Bir hatıran (1 gün önce): ", son=""):
    return akil.Oge(key, kaynak, lw, bas, govde, son)


def _rd(**kaynaklar):
    return {ad: (lambda now, items=items: list(items)) for ad, items in kaynaklar.items()}


def two_stage_draw():
    old = _o("tek", "ozel", lw=-60.0)                       # one very old thing in its own source
    many = [_o(f"c{i}", "kalabalik", lw=0.0) for i in range(30)]
    rd = _rd(ozel=[old], kalabalik=many)
    rng = random.Random(7)
    n, hit = 1500, 0
    for _ in range(n):
        akil.reset_for_tests()
        _l, key = akil.dal(T0, "", rng, rd)
        hit += key == "tek"
    check(abs(hit / n - 0.5) < 0.06, f"a source with one old item is drawn about 1/len(sources): {hit / n:.3f}")
    # inside a source the salience weights the draw (relative)
    rd = _rd(a=[_o("agir", lw=0.0), _o("hafif", lw=-2.3)])   # 1.0 vs 0.1
    c = Counter(akil.dal(T0, "", rng, rd)[1] for _ in range(1500))
    check(0.86 < c["agir"] / 1500 < 0.96, f"salience inside a source: {c}")
    # a stronger source is not drawn more often than a weak one (no source crowds out another)
    rd = _rd(guclu=[_o("g", "guclu", lw=0.0)], zayif=[_o("z", "zayif", lw=-30.0)])
    c = Counter(akil.dal(T0, "", rng, rd)[1] for _ in range(1500))
    check(0.44 < c["g"] / 1500 < 0.56, f"sources are drawn evenly: {c}")
    # the section draws from every source before repeating one
    sec, keys = akil.bolum(T0, "", rng, _rd(a=[_o("a1")], b=[_o("b1")], c=[_o("c1")]))
    check(sorted(keys) == ["a1", "b1", "c1"] and sec.count("\n") == 2, f"one of each: {keys}")


def cue_ranks_only():
    rng = random.Random(3)
    bir = _o("bir", govde="Rüzgâr türbininin gürültüsünü merak ettim")
    iki = _o("iki", govde="Sabah müziğini düzenlemek istedim")
    rd = _rd(a=[bir, iki])
    c0 = Counter(akil.dal(T0, "", rng, rd)[1] for _ in range(1000))
    c1 = Counter(akil.dal(T0, "türbin gürültü sesi", rng, rd)[1] for _ in range(1000))
    check(abs(c0["bir"] / 1000 - 0.5) < 0.07, f"no cue: even: {c0}")
    check(c1["bir"] / 1000 > 0.6 and c1["bir"] > c0["bir"], f"a shared stem raises the draw rate: {c1}")
    # stem EQUALITY: a 3-char stem is no match inside a longer word
    check(akil._ipucu_etkisi("ara", [_o("x", govde="araba yolculuğu"), _o("y", govde="deniz")]) == {},
          "substring is not a match")
    # a token that is in more than half of the pool says nothing about one item
    havuz = [_o(f"k{i}", govde="eray ile konuştuk " + w) for i, w in enumerate(("müzik", "film", "oyun", "kitap"))]
    check(akil._ipucu_etkisi("eray", havuz) == {}, "a token in every item is dropped")
    check(set(akil._ipucu_etkisi("eray müzik", havuz)) == {"k0"}, "only the rest of the cue ranks")
    # the cue never filters: every item stays drawable
    c2 = Counter(akil.dal(T0, "türbin", rng, rd)[1] for _ in range(1000))
    check(c2["iki"] > 0, "an item the cue does not match is still reachable")


def trace_drops_and_recovers():
    rng = random.Random(11)
    rd = _rd(a=[_o("x"), _o("y")])
    akil.reset_for_tests()
    akil.isle_goruldu(["x"], T0)
    def rate(dt):
        return sum(akil.dal(T0 + dt, "", rng, rd)[1] == "x" for _ in range(1200)) / 1200

    r10 = rate(10.0)
    r_tau = rate(akil.IZ_TAU_SN)
    r_far = rate(8 * akil.IZ_TAU_SN)
    check(r10 < 0.03, f"just surfaced: far less likely ({r10:.3f})")
    check(0.03 < r_tau < 0.45, f"after one tau it is coming back ({r_tau:.3f})")
    check(r_far > 0.45, f"much later it is back to even ({r_far:.3f})")
    # nothing is blocked: a pool of one item that just surfaced is simply not shown now, and comes back by itself
    akil.reset_for_tests()
    only = _rd(a=[_o("solo")])
    akil.isle_goruldu(["solo"], T0)
    check(akil.bolum(T0 + 5, "", rng, only) == ("", ()), "a thought that just crossed her mind does not come back now")
    sec, keys = akil.bolum(T0 + 4 * akil.IZ_TAU_SN, "", rng, only)
    check(keys == ("solo",) and "aklına gelmişti" in sec, f"... and it comes back with the passing time: {sec!r}")
    # a thought never surfaced (or seeded long ago) is always accepted
    akil.reset_for_tests()
    akil.tohumla([(T0 - 40 * akil.IZ_TAU_SN, ["solo"])])
    check(all(akil.bolum(T0, "", random.Random(i), only)[1] == ("solo",) for i in range(50)), "seeded long ago: shown")
    check(all(akil.bolum(T0, "", random.Random(i), _rd(a=[_o("yeni")]))[1] == ("yeni",) for i in range(50)),
          "never surfaced: always shown")
    # every pool item surfaced a moment ago: an EMPTY section, no key, nothing to commit; the wake detail gets nothing
    akil.reset_for_tests()
    havuz = [_o(f"p{i}", "a" if i % 2 else "b") for i in range(8)]
    rd2 = _rd(a=[o for o in havuz if o.kaynak == "a"], b=[o for o in havuz if o.kaynak == "b"])
    akil.isle_goruldu([o.key for o in havuz], T0)
    kosu = [akil.cek(T0 + 2, "", random.Random(i), True, rd2) for i in range(100)]
    check(all(c.text == "" and c.keys == () and c.dal_satir == "" for c in kosu), "all surfaced a moment ago -> empty, no key")
    # surfacing is probabilistic and the rate follows the trace (rate of a section line per candidate, injected clock)
    def sec_rate(dt):
        return sum(bool(akil.cek(T0 + dt, "", random.Random(i), False, rd2).keys) for i in range(400)) / 400

    r1, r2, r3 = sec_rate(60.0), sec_rate(akil.IZ_TAU_SN), sec_rate(10 * akil.IZ_TAU_SN)
    check(r1 < r2 <= r3 and r1 < 0.6 and r3 > 0.99, f"a short section just after, full again later: {r1:.2f} {r2:.2f} {r3:.2f}")
    # the draw commits nothing: not a rejected candidate, and not an accepted one either (only `isle_goruldu` writes)
    akil.reset_for_tests()
    akil.isle_goruldu([o.key for o in havuz], T0)
    sonuc = [akil.cek(T0 + 600, "", random.Random(i), True, rd2) for i in range(60)]
    kabul = {k for c in sonuc for k in c.keys}
    red = [o.key for o in havuz if o.key not in kabul]
    check(kabul and (red or len(kabul) == len(havuz)), f"some candidates were accepted ({len(kabul)}) at p~0.15")
    check(all(akil.iz_yasi(o.key, T0 + 600) == 600.0 for o in havuz),
          "neither a rejected nor an accepted candidate is written to the trace by the draw")
    # the note says how long ago, from the trace
    akil.reset_for_tests()
    akil.isle_goruldu(["x"], T0)
    line = next(l for l in (akil.dal(T0 + 11 * 60 + 5, "", random.Random(i), _rd(a=[_o("x")]))[0] for i in range(200)) if l)
    check(line.endswith("(11 dk önce de aklına gelmişti)"), f"the fact line: {line!r}")
    # drawing alone does not touch the trace (only a look that returned does)
    akil.reset_for_tests()
    akil.bolum(T0, "", rng, rd)
    akil.dal(T0, "", rng, rd)
    check(akil.iz_yasi("x", T0) is None and akil.iz_yasi("y", T0) is None, "a draw is not a commit")
    # seeded from the journal's keys: a restart does not replay what crossed her mind ten minutes ago
    akil.reset_for_tests()
    check(not akil.tohumlandi(), "not seeded yet")
    n = akil.tohumla([(T0 - 600, ["x"]), (T0 - 3000, ["x", "y"]), ("bozuk", ["z"])])
    check(akil.tohumlandi() and n == 3 and akil.iz_yasi("x", T0) == 600.0 and akil.iz_yasi("y", T0) == 3000.0,
          "the newest time per key is kept; a broken record is skipped")
    line = next(l for l in (akil.dal(T0, "", random.Random(i), _rd(a=[_o("x")]))[0] for i in range(200)) if l)
    check("(10 dk önce de aklına gelmişti)" in line, f"seeded trace speaks: {line!r}")


def budget_and_whole_lines():
    rng = random.Random(5)
    items = {f"k{i}": _o(f"k{i}", "a" if i % 2 else "b", lw=-i * 0.05,
                         govde="uzun bir şey " * (3 + i % 11), bas=f"Bir hatıran ({i} gün önce): ")
             for i in range(60)}
    tam = {akil._satir(o, T0) for o in items.values()}
    rd = _rd(a=[o for o in items.values() if o.kaynak == "a"], b=[o for o in items.values() if o.kaynak == "b"])
    for _ in range(40):
        sec, keys = akil.bolum(T0, "", rng, rd)
        satirlar = sec.split("\n")
        check(len(sec) <= akil.BOLUM_SINIRI, f"never over {akil.BOLUM_SINIRI}: {len(sec)}")
        check(all(s in tam and len(s) <= akil.SATIR_MAX for s in satirlar), "every line is whole and under the cap")
        check(len(satirlar) == len(keys) >= 1, "whole lines, one per key")
    # an over-long item is shortened by itself with an ellipsis, never cut mid-fact in the section
    uzun = akil._satir(_o("u", govde="x" * 600), T0)
    check(len(uzun) <= akil.SATIR_MAX and "…" in uzun, "one line is bounded")
    # empty pool, empty readers
    check(akil.bolum(T0, "", rng, _rd()) == ("", ()), "empty pool -> no section")
    check(akil.bolum(T0, "", rng, _rd(a=[])) == ("", ()), "an empty source -> no section")
    check(akil.dal(T0, "", rng, _rd()) == ("", ""), "empty pool -> no line")


def broken_reader_removes_only_its_items():
    def boom(now):
        raise RuntimeError("store down")

    rd = dict(_rd(a=[_o("a1")]), b=boom, c=lambda now: None, d=lambda now: ["bozuk", 3])
    sec, keys = akil.bolum(T0, "", random.Random(1), rd)
    check(keys == ("a1",) and sec, f"the others stay: {keys}")


def wording_is_facts_only():
    # every line the real readers build, over a temp pool of all four kinds, carries none of a suggestion's words
    _fixture_stores()
    rng = random.Random(2)
    asil = []
    for _ in range(30):
        c = akil.cek(T0, "", rng, True)
        asil += c.text.split("\n") + [c.dal_satir]
    asil = [s for s in asil if s]
    check(len(asil) > 20, "the real readers produced lines")
    kotu = ("istersen", "yapabilirsin", "bakabilirsin", "bakmalısın", "yapmalısın", "denemelisin", "önerim")
    check(not any(w in s.lower() for s in asil for w in kotu), "no suggestion in any built line")
    for s in (akil._satir(_o("t", govde="g"), T0), akil._satir(_o("t", govde="g", son=" — saklı"), T0)):
        check(not any(w in s.lower() for w in kotu), f"nor in a fixture line: {s}")


def secrets_are_redacted():
    sir = "sk-ant-api03-abcdefghijklmnopqrstuvwxyz0123456789"
    rd = akil._VARSAYILAN
    will.reset_for_tests(TMP / "will_secret.json")
    d = will.desire(f"şu anahtarı sakla {sir}", 0.6, now=T0 - 20 * DAY)
    r = next(r for r in will._S["istekler"] if r.id == d["id"])
    r.durum, r.son, r.kapanis = "sondu", T0 - 10 * DAY, "söndü"
    satirlar = [akil._satir(o, T0) for o in rd["istek"](T0)]
    check(satirlar and not any(sir in s for s in satirlar) and any("gizli" in s for s in satirlar),
          f"the wish text is redacted: {satirlar}")


def _fixture_stores():
    """Temp stores with one or two things of every kind (returns {kind: key})."""
    out = {}
    # memories: a fresh strong one, an old weak one (below the forgetting threshold), an old strong one
    with db.connect() as c:
        c.execute("DROP TABLE IF EXISTS hatiralar")
    db.reset_once_for_tests()
    hatiralar.invalidate_cache()
    out["taze"] = hatiralar.add("Eray gece fan sesinden yakındı", ["sessiz bir kasa bakarım dedi"], {"a": 1}, 0.8,
                                "t:1", "ev1:an", now=T0 - 3 * DAY)
    out["silik"] = hatiralar.add("Hava durumu konuşuldu", ["yağmur"], {"a": 1}, 0.1, "t:2", "ev2:an", now=T0 - 90 * DAY)
    out["eski_guclu"] = hatiralar.add("İlk kez birlikte film izledik", ["komedi"], {"a": 1}, 0.9, "t:3", "ev3:an",
                                      now=T0 - 40 * DAY)
    # curiosities / things
    interests.reset_for_tests(TMP / "ilgi" / "_ilgiler.json")
    interests.merak("VRM'de kemik adları neden değişiyor", "modeller uyumsuz", "gordugum", now=T0 - 9 * DAY)
    interests.kapat("m1", "okudum, anladım", now=T0 - 5 * DAY)
    for i in range(5):
        interests.yaz(f"Küçük şey {i}", "bir not", "neden", now=T0 - (20 - i) * DAY)
        interests.karar(f"s{i + 1}", True, "güzel", "orta", now=T0 - (19 - i) * DAY)
    interests.yaz("Kötü fikir", "bir not", "neden", now=T0 - 8 * DAY)
    interests.karar("s6", False, "gereksizdi", now=T0 - 7 * DAY)
    for i in range(1, 5):                                   # shown: 4 of the 5 kept ones; the oldest 1 is past
        interests.gosterildi(f"s{i}", f"göstereyim {i}", now=T0 - (15 - i) * DAY)
    # wishes
    will.reset_for_tests(TMP / "will_fx.json")
    d = will.desire("müzik ve görsel arşivini düzenlemek", 0.6, now=T0 - 30 * DAY)
    r = next(r for r in will._S["istekler"] if r.id == d["id"])
    r.durum, r.son, r.kapanis = "sondu", T0 - 13 * DAY, "istek kendiliğinden söndü"
    d2 = will.desire("Eray bana daha çok yazsın", 0.8, now=T0 - 2 * 3600)
    r2 = next(r for r in will._S["istekler"] if r.id == d2["id"])
    r2.durum, r2.ukde, r2.ukde_siddet, r2.ukde_at = "ukde", "Eray bana daha çok yazsın", 0.9, T0 - 2 * 3600
    # moves
    kok = own_moves.root()
    c1 = {"schema": "lucyclip/1", "id": "own_selamlama", "rev": 1, "title": "Selam",
          "meaning": {"does": "El sallar.", "short": "kısa bir el sallama"}, "duration_s": 1.0, "layer": "upper",
          "base": "rest", "tracks": {"bones": {"head": [{"t": 0.0, "euler_deg": [0, 0, 0]}, {"t": 1.0, "euler_deg": [10, 0, 0]}]}}}
    check(own_moves.save_draft(dict(c1), "lucy")["ok"], "draft saved")
    c2 = dict(c1, id="own_eray_yapti", title="Eray'ın", meaning={"does": "Eğilir.", "short": "eğilme"})
    check(own_moves.save_draft(c2, "eray")["ok"] and own_moves.keep("own_eray_yapti")["ok"], "his move kept")
    os.utime(kok / "_draft" / "own_selamlama.json", (T0 - 12 * DAY, T0 - 12 * DAY))
    os.utime(kok / "own_eray_yapti.json", (T0 - 4 * DAY, T0 - 4 * DAY))
    return out


def real_readers():
    ids = _fixture_stores()
    # memories: only at or above her forgetting threshold; strength = her own `guc`
    items = akil._oku_hatira(T0)
    keys = {o.key for o in items}
    check(f"h:{ids['taze']}" in keys and f"h:{ids['eski_guclu']}" in keys and f"h:{ids['silik']}" not in keys,
          f"a memory below unutma_esigi is not in the pool: {keys}")
    rng = random.Random(9)
    seen = set()
    for _ in range(300):
        seen |= set(akil.cek(T0, "", rng, True).keys)
    check(f"h:{ids['silik']}" not in seen, "and it never comes to mind unprompted")
    taze = next(o for o in items if o.key == f"h:{ids['taze']}")
    check(abs(taze.lw - __import__("math").log(hatiralar._guc(
        next(r for r in hatiralar.list_all() if r["id"] == ids["taze"]), T0, hatiralar._params()))) < 1e-9,
          "salience of a memory = its own strength")
    check(taze.bas.startswith("Bir hatıran (3 gün önce)") and "fan sesinden" in taze.govde, f"memory line: {taze}")
    # interests: closed curiosity, dropped thing, shown thing beyond the last 3 (the rest are in `ilgiler`)
    ilgi = {o.key: o for o in akil._oku_ilgi(T0)}
    check({"i:m1", "i:s6", "i:s1"} <= set(ilgi) and "i:s2" not in ilgi and "i:s4" not in ilgi,
          f"only what `ilgiler` no longer shows: {sorted(ilgi)}")
    check("kapatırken" in ilgi["i:m1"].govde and "bırakırken" in ilgi["i:s6"].govde and "kez gösterdin" in ilgi["i:s1"].son,
          "state facts of the three kinds")
    # the section the look already carries is not repeated
    snap = interests.snapshot(T0)
    check("Küçük şey 3" in snap and "Küçük şey 0" not in snap, "snapshot shows the last three shown things")
    # will: ended wishes + live grudges; read-only
    before = [(r.id, r.durum, r.son) for r in will._S["istekler"]]
    mtime = will.STORE.stat().st_mtime if will.STORE.exists() else None
    ended = will.ended(10)
    check(len(ended) == 1 and ended[0]["durum"] == "sondu" and ended[0]["kapanis"] == "istek kendiliğinden söndü",
          f"will.ended lists ended wishes only: {ended}")
    check(before == [(r.id, r.durum, r.son) for r in will._S["istekler"]]
          and (will.STORE.stat().st_mtime if will.STORE.exists() else None) == mtime, "will.ended writes nothing")
    istek = {o.key: o for o in akil._oku_istek(T0)}
    check(len(istek) == 2 and any(k.startswith("u:") for k in istek) and any(k.startswith("w:") for k in istek),
          f"a wish and a grudge: {sorted(istek)}")
    ukde = next(o for o in istek.values() if o.key.startswith("u:"))
    check(abs(ukde.lw - __import__("math").log(will.grudges(T0)[0]["guc"])) < 1e-9, "a grudge is weighed by its own `guc`")
    check(ukde.bas.startswith("Bir ukden (2 saat önce)"), f"grudge line: {ukde.bas}")
    # moves: hers is hers; a move Eray made is not called hers
    hr = {o.key: o for o in akil._oku_hareket(T0)}
    check(hr["o:own_selamlama"].bas.startswith("Bir hareketin (12 gün önce)") and "taslak (saklanmamış)" in hr["o:own_selamlama"].son,
          f"her move: {hr['o:own_selamlama']}")
    check("Bir hareketin" not in hr["o:own_eray_yapti"].bas and "Eray'ın yaptığı" in hr["o:own_eray_yapti"].bas,
          f"his move is not called hers: {hr['o:own_eray_yapti'].bas}")
    # no session summaries, no notebook pages: the pool has exactly the four sources
    check(set(akil._VARSAYILAN) == {"hatira", "ilgi", "istek", "hareket"}, "four sources, no summaries or pages")
    notebook.reset_for_tests(TMP / "defter_ak")
    notebook.yaz("Bir sayfa", neden="x", sirada="y", now=T0 - 5 * DAY)
    notebook.kapat("Bir sayfa", "bitti")
    check(not any("Bir sayfa" in o.govde for items in akil.havuz(T0).values() for o in items), "closed pages are not drawn")
    # the whole section from the real readers
    sec, keys = akil.bolum(T0, "", random.Random(4))
    check(sec and len(sec) <= akil.BOLUM_SINIRI and len(sec.split("\n")) == len(keys), "the real section is whole lines")
    if SHOW:
        print("### Aklına gelenler")
        print(sec)
        for kw in ("hatira", "ilgi", "istek", "hareket"):
            print(f"[{kw}]", [akil._satir(o, T0) for o in akil.havuz(T0)[kw]][:2])


def provenance_and_wording():
    """Review fixes: job wishes show only their code-made head; imported moves only their id; redact BEFORE trimming;
    a thing written on a look with outside content is marked `dis`; unusable times are skipped; wording."""
    from unittest.mock import patch

    _fixture_stores()
    sir = "sk-ant-api03-" + "a" * 40
    # job wishes: the task engine's text (it may have read pages) never reaches the section
    for durum, kapanis, bas in (("yapildi", "bitti, doğrulandı: SAYFADAN_GELEN_IŞARET orada yazıyordu", "bitti, doğrulandı"),
                                ("vazgecti", "başarısız: SAYFADAN_GELEN_IŞARET", "başarısız"),
                                ("yapildi", "bir kısmı Eray'ın onayını bekliyor (kendiliğinden yeniden başlamaz)", "onayını bekliyor")):
        will.reset_for_tests(TMP / "will_job.json")
        d = will.desire("Türbin sayfası", 1.0, kaynak="alan:eser", now=T0 - 3 * DAY)
        r = next(r for r in will._S["istekler"] if r.id == d["id"])
        r.durum, r.son, r.kapanis = durum, T0 - DAY, kapanis
        sat = [akil._satir(o, T0) for o in akil._oku_istek(T0)]
        check(len(sat) == 1 and "SAYFADAN_GELEN_IŞARET" not in sat[0] and bas in sat[0] and sat[0].startswith("Bir isteğin"),
              f"job wish: head only, neutral label: {sat}")
    # a plain wish keeps its own closing words and label; secrets are redacted BEFORE the trim
    will.reset_for_tests(TMP / "will_plain.json")
    d = will.desire("x" * 70 + " anahtar " + sir, 0.6, now=T0 - 20 * DAY)
    r = next(r for r in will._S["istekler"] if r.id == d["id"])
    r.durum, r.son, r.kapanis = "yapildi", T0 - 10 * DAY, "yaptım"
    sat = akil._satir(akil._oku_istek(T0)[0], T0)
    check(sat.startswith("Gerçekleşen bir isteğin") and "sk-ant" not in sat and "yaptım" in sat, f"redacted before trimming: {sat}")
    # will.ended leaves out old goal records
    d = will.desire("eski amaç kaydı", 0.5, now=T0 - 30 * DAY)
    r = next(r for r in will._S["istekler"] if r.id == d["id"])
    r.tur, r.durum, r.son = "amac", "sondu", T0 - 20 * DAY
    check(all(x["id"] != d["id"] for x in will.ended(50)), "will.ended skips tur == 'amac'")
    # unusable times are skipped (no "20 000 gün önce")
    r.tur, r.son = "istek", 0.0
    check(all(o.key != f"w:{d['id']}" for o in akil._oku_istek(T0)), "a wish without a time is skipped")
    # imported moves: only the id; hers / his / imported are labelled truthfully
    _fixture_stores()
    satir = {"import": {"id": "own_selamlama", "kept": False, "author": "import", "meaning": {"short": "DIŞ DOSYA METNİ"}}}
    with patch.object(own_moves, "list", lambda: [satir["import"]]):
        o = akil._oku_hareket(T0)[0]
    check("DIŞ DOSYA METNİ" not in akil._satir(o, T0) and "«own_selamlama»" in o.govde
          and o.bas.startswith("Kitaplığına sonradan eklenmiş bir hareket (senin değil,"), f"imported move: {o}")
    # a thing written on a look with outside content: `dis` on the item, the look carries the text
    interests.reset_for_tests(TMP / "ilgi_dis" / "_ilgiler.json")
    interests.merak("sayfadan gelen şey", "okudum", "okudugum", now=T0 - 9 * DAY, kirli=True)
    interests.kapat("m1", "tamam", now=T0 - 5 * DAY)
    interests.merak("kendi şeyim", "merak", "defterim", now=T0 - 9 * DAY)
    interests.kapat("m2", "tamam", now=T0 - 5 * DAY)
    items = {o.key: o for o in akil._oku_ilgi(T0)}
    check(items["i:m1"].dis and not items["i:m2"].dis, "the mark travels to the item (an unmarked record is clean)")
    c = akil.cek(T0, "", random.Random(1), False, {"a": lambda now: list(items.values())})
    check("sayfadan gelen şey" in c.dis_metin and "kendi şeyim" not in c.dis_metin, f"dis_metin: {c.dis_metin!r}")
    c = akil.cek(T0, "", random.Random(1), False, {"a": lambda now: [items["i:m2"]]})
    check(c.dis_metin == "", "a clean draw is clean")
    # wording: no reproach, no suggestion
    check(" — taslak (saklanmamış)" in akil._satir(next(o for o in akil._oku_hareket(T0) if o.key == "o:own_selamlama"), T0),
          "state fact without reproach")
    _fixture_stores()
    tum = [akil._satir(o, T0) for items in akil.havuz(T0).values() for o in items]
    check(tum and not any("saklamadın" in x or "senin yapmadığın" in x for x in tum), "no reproach in any built line")


def main() -> int:
    for fn in (two_stage_draw, cue_ranks_only, trace_drops_and_recovers, budget_and_whole_lines,
               broken_reader_removes_only_its_items, secrets_are_redacted, real_readers, wording_is_facts_only, provenance_and_wording):
        akil.reset_for_tests()
        fn()
    akil.reset_for_tests()
    import shutil

    shutil.rmtree(TMP, ignore_errors=True)
    print(f"AKIL TESTS PASSED ({PASS} checks)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
