"""Y1 Task 4 (ADR-058) — verbs and built-in advertisers (`core/mind/advertisers.py`).

Options only for ripe channels / real triggers; catalog vs built-in fallback (D9: one `speak('callout')` option);
no option without a registered verb; hand gates (G-SEC, Eray away, ripe own work only); catalog `el` activity only
creates a wish (K9); `hatirla` from real (patched) session summaries, least-recalled first; `hic` strong in a game;
bounded inputs; executors (speech via `perform`, gate source never speaks, roam); number-free reasons; return report
(D11) not swallowed; source audit (ADR-044, D10, no redline/task_engine import); a decision with a stale `onerildi`
wish writes nothing. No network, no DB (summaries patched); data isolation is fail-closed.
"""
import inspect
import math
import os
import random
import re
import sys
import tempfile
from pathlib import Path
from types import MappingProxyType
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import config.settings  # noqa: E402,F401  (.env loads with override=True: env below is written AFTER it)

TMP = Path(tempfile.mkdtemp(prefix="advertisers_test_"))
os.environ.setdefault("JARVIS_LOG_DIR", str(TMP / "logs"))
os.environ["JARVIS_LIFE_FILE"] = str(TMP / "life.json")
os.environ["JARVIS_WILL_FILE"] = str(TMP / "will.json")
os.environ["JARVIS_RAPPORT_FILE"] = str(TMP / "rapport.json")
os.environ["JARVIS_COMMITMENTS_FILE"] = str(TMP / "commitments.json")
os.environ["JARVIS_ABSENCE_FILE"] = str(TMP / "absence.json")
os.environ["JARVIS_ACTIVITY_FILE"] = str(TMP / "activity.json")
os.environ["JARVIS_LUCY_STATE_FILE"] = str(TMP / "lucy_state.json")
for _k in [k for k in os.environ if k.endswith("_API_KEY") or k.endswith("_API_KEYS")]:
    os.environ.pop(_k, None)
os.environ.pop("JARVIS_YASAM_V1", None)
# G-SEC flags only in this process (defaults stay OFF); individual checks switch them off again.
os.environ["JARVIS_OZERKLIK_ENABLED"] = "1"
os.environ["JARVIS_TASK_ENGINE_ENABLED"] = "1"
os.environ["JARVIS_KIRMIZI_CIZGI_V1"] = "1"

PASS = 0


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def _under(path) -> bool:
    return TMP.resolve() in Path(path).resolve().parents


def _guard():
    from core.mind import commitments, life, rapport, will
    from soul import mood

    with mood._WRITE_LOCK:
        mood._PENDING = None
    mood.MOOD_PATH = TMP / "mood.json"
    commitments.reset_for_tests(str(TMP / "commitments.json"))
    for name, p in (("life", life.STORE), ("will", will.STORE), ("rapport", rapport.STORE),
                    ("mood", mood.MOOD_PATH), ("commitments", commitments.STORE)):
        if not _under(p):
            raise SystemExit(f"ABORT: {name} store not under temp dir: {p}")


_guard()

from core.mind import advertisers as AD  # noqa: E402
from core.mind import arbiter as A  # noqa: E402
from core.mind import initiative as I  # noqa: E402
from core.mind import life, urges, utility  # noqa: E402

T0 = 1_000_000.0


def _gorunum(katalog=True):
    if katalog:
        return life.view("diğer", now=T0)
    return life.Gorunum(etkinlikler=(), sevgi=MappingProxyType({}), doyma=MappingProxyType({}),
                        aliskanlik=MappingProxyType({}))


def _durum(**kw):
    base = dict(now=T0, kaynak="tick", olgun=frozenset(), olaylar=(), ctx=I.Context(idle_sec=30.0), duzey={},
                alicilik={}, beden_alicilik=0.8, zemin={"holder": "bos"}, varlik="present", duygu={"playful": 0.0},
                sikilma=0.4, enerji=0.7, yorgunluk=0.0, eray_etkinlik="diğer", eray_tonu="", simdiki=None,
                yasam=_gorunum(kw.pop("katalog", True)), amaclar=(), ozerklik=False, gorev_motoru=False,
                bos_monitor=False, ses_caliyor=False)
    base.update(kw)
    base["olgun"] = frozenset(base["olgun"])
    return A.Durum(**base)


def _secenekler(d):
    out = []
    for fn in AD._REKLAMCILAR.values():
        out += list(fn(d))
    return out


def _adlar(d):
    return [s.ad for s in _secenekler(d)]


def _fresh():
    from core import posture
    from core.mind import autonomy, pending, will

    AD.reset_for_tests()
    A.reset_for_tests()
    with A._LOCK:
        A._S.reklamcilar.clear()
    AD.install()
    urges.reset_for_tests()
    urges.set_seed_for_tests("advertisers")
    life.reset_for_tests(str(TMP / "life.json"))
    will.reset_for_tests(str(TMP / "will.json"))
    pending.reset_for_tests()
    autonomy.reset_for_tests()
    posture.reset_machine()
    _guard()


def _secim(s, kaynak="tick"):
    return A.Secim(id="t", secenek=s, skor=0.8, neden_tr="", ikinci="", ikinci_engel="", olgun=frozenset(),
                   olaylar=(), kaynak=kaynak, at=T0)


def _p():
    return urges.params()["yasam"]


def _skor(s, d):
    return A._puanla(s, d, _p()).skor


# ---------------------------------------------------------------- tests
def soz_yalniz_olgun():
    _fresh()
    d = _durum(olgun={"seslenme"}, duzey={"seslenme": 0.8}, alicilik={"seslenme": 0.7, "yorum": 0.7})
    adlar = _adlar(d)
    check("hobi:erayla_ugrasmak" in adlar, f"takil from the catalog: {adlar}")
    check("konus:seslenme" not in adlar, f"D9: catalog takil row → no konus:seslenme: {adlar}")
    check(sum(1 for s in _secenekler(d) if s.kanal == "seslenme" and s.tur == "soz") == 1, "exactly one callout option")
    check("konus:yorum" not in adlar and "oner" not in adlar, f"unripe channels give no option: {adlar}")
    d = _durum(olgun={"seslenme"}, duzey={"seslenme": 0.8}, katalog=False)
    check("konus:seslenme" in _adlar(d), "no catalog row → built-in konus:seslenme")
    d = _durum(olgun={"seslenme"}, duzey={"seslenme": 0.8}, kaynak="kapi:callout")
    adlar = _adlar(d)
    check("konus:seslenme" in adlar and "hobi:erayla_ugrasmak" not in adlar, f"gate: only the channel's konus: {adlar}")
    d = _durum(olgun={"yorum"}, duzey={"yorum": 0.6}, kaynak="kapi:watch")
    check("konus:yorum" in _adlar(d), "gate watch → konus:yorum")


def katalog_yerlesik_cakismaz():
    _fresh()
    d = _durum(olgun={"hareket"}, duzey={"hareket": 0.7}, bos_monitor=True)
    gez = [s.ad for s in _secenekler(d) if s.tur == "beden"]
    check(gez == ["hobi:gezinmek"], f"catalog gezinmek → the only gez option: {gez}")
    d = _durum(olgun={"hareket"}, duzey={"hareket": 0.7}, katalog=False)
    opts = {s.ad: s for s in _secenekler(d)}
    check("beden:gez" in opts, f"empty catalog → beden:gez: {list(opts)}")
    check(not any(b.ad == "sevgi" for b in opts["beden:gez"].bilesenler), "built-in fallback: liking is neutral")
    check(opts["beden:gez"].kanal == "hareket" and not dict(opts["beden:gez"].tatmin),
          "gez: kanal hareket, empty tatmin (executor spends via note_moved)")
    from core import posture

    posture.get_machine().base = "sitting"
    try:
        check("beden:gez" not in _adlar(d), "sitting → no gez (mirrors executor precondition, D8)")
    finally:
        posture.reset_machine()
    d = _durum(olgun={"hareket"}, duzey={"hareket": 0.7}, beden_alicilik=0.0, katalog=False)
    check("beden:gez" not in _adlar(d), "body receptivity 0 → no gez")
    with patch("memory.sessions.get_recent_summaries", lambda n=2: [{"id": 1, "summary": "eski", "created_at": ""}]):
        d = _durum(olaylar=("sohbet_bitti",))
        adlar = _adlar(d)
        check("hobi:anilarini_dusunmek" in adlar and "ic:hatirla" not in adlar, f"hatirla from the catalog: {adlar}")
        d = _durum(olaylar=("sohbet_bitti",), katalog=False)
        check("ic:hatirla" in _adlar(d), "no catalog row → ic:hatirla")


def yeteneksiz_fiil_yok():
    _fresh()
    d = _durum(olgun={"seslenme", "hareket"}, olaylar=("sikilma",), duzey={"seslenme": 0.5, "hareket": 0.5})
    adlar = _adlar(d)
    for key in ("imleci_kovalamak", "erayla_izlemek", "muzik_dinlemek", "bir_konuyu_kurcalamak"):
        check(f"hobi:{key}" not in adlar, f"unregistered verb → no option ({key})")


def el_kapilari():
    from core.mind import autonomy, will

    _fresh()
    d0 = will.desire("kendime küçük bir oyun yazmak", 0.9, is_tanimi="LucyProjeleri'nde oyun.py yaz")
    autonomy._S["olgun"].add(d0["id"])
    with patch("core.presence.is_away", lambda: True), patch("core.presence.state", lambda: "away"):
        ripe = autonomy.ripe()
        check([a["id"] for a in ripe] == [d0["id"]], f"ripe read API: {ripe}")
        d = _durum(olaylar=("kendi_isi",), ozerklik=False, gorev_motoru=False, varlik="away")
        check(not [a for a in _adlar(d) if a.startswith("el:")], "ozerklik off → no el option")
        d = _durum(olaylar=("kendi_isi",), ozerklik=True, gorev_motoru=True, varlik="away")
        el = [s for s in _secenekler(d) if s.ad.startswith("el:")]
        check([s.ad for s in el] == [f"el:kendi_isi:{d0['id']}"], f"away + G-SEC → own work option: {el}")
        check(el[0].surer and el[0].bitir is not None and el[0].tetik == frozenset({"kendi_isi"}),
              "own work: ongoing, stoppable, triggered by the ripe event")
        with patch.dict(os.environ, {"JARVIS_KIRMIZI_CIZGI_V1": "0"}):
            check(not [a for a in _adlar(d) if a.startswith("el:")], "kirmizi_cizgi.v1 off → 0 el options")
    d = _durum(olaylar=("kendi_isi",), olgun={"oneri"}, duzey={"oneri": 0.8}, alicilik={"oneri": 0.6},
               ozerklik=True, gorev_motoru=True, varlik="present")
    adlar = _adlar(d)
    check(not [a for a in adlar if a.startswith("el:")], f"Eray present → no el: {adlar}")
    check("oner" in adlar, f"present + ripe oneri + proposable wish → oner: {adlar}")


def el_hobi_istek_dogurur():
    _fresh()
    yapilan = []
    AD.register_fiil(AD.Fiil("kurcala", "el", frozenset({"merak"}), lambda d: True, lambda s: yapilan.append(s)))
    d = _durum(olaylar=("merak",), ozerklik=True, gorev_motoru=True)
    opt = next((s for s in _secenekler(d) if s.ad == "hobi:bir_konuyu_kurcalamak"), None)
    check(opt is not None and opt.tur == "el", f"catalog el activity option: {_adlar(d)}")
    dilekler = []
    with patch("core.mind.will.desire", lambda *a, **k: dilekler.append((a, k)) or {"id": "x"}), \
            patch.object(I, "perform", lambda *a: (_ for _ in ()).throw(AssertionError("tool called"))):
        out = opt.yap(_secim(opt))
    check(out.durum == "yapildi" and len(dilekler) == 1 and dilekler[0][1].get("kaynak") == "yasam"
          and dilekler[0][1].get("is_tanimi"), f"one wish, kaynak yasam: {dilekler} {out}")
    check(not yapilan, "the verb's own executor (a tool) was not called")
    d = _durum(olaylar=("merak",), ozerklik=False)
    check("hobi:bir_konuyu_kurcalamak" not in _adlar(d), "G-SEC off → no el hobby (no wish either)")


def hatirla():
    _fresh()
    with patch("memory.sessions.get_recent_summaries", lambda n=2: []):
        d = _durum(olaylar=("sohbet_bitti",))
        check(not [a for a in _adlar(d) if "hatirla" in a or "anilarini" in a], "no summary → no hatirla option")
    ozet = [{"id": 1, "summary": "birinci sohbet", "created_at": ""},
            {"id": 2, "summary": "ikinci sohbet", "created_at": ""}]
    life.note_recalled("oturum:2", now=None)
    calls = []
    with patch("memory.sessions.get_recent_summaries", lambda n=2: list(ozet)), \
            patch.object(I, "perform", lambda *a: calls.append(a) or "aklımdan geçti"):
        d = _durum(olaylar=("sikilma",))
        opt = next(s for s in _secenekler(d) if s.ad == "hobi:anilarini_dusunmek")
        out = opt.yap(_secim(opt))
    check(len(calls) == 1 and calls[0][0] == "recall" and "birinci sohbet" in calls[0][2],
          f"least recalled summary chosen: {calls}")
    check(out.durum == "yapildi" and life.recall_trace("oturum:1") > 0.0, f"trace refreshed: {out}")
    with patch("memory.sessions.get_recent_summaries", lambda n=2: list(ozet)), \
            patch.object(I, "perform", lambda *a: None):
        check(opt.yap(_secim(opt)).durum == "bos", "no thought → bos")
    d = _durum()
    with patch("memory.sessions.get_recent_summaries", side_effect=AssertionError("db read without trigger")):
        _adlar(d)
    check(True, "no event → summaries not read")


def hatirla_not_locked():
    """REV: a recall resets the memory's strength to the top; the next hatirla must not deterministically pick it
    again, and session summaries stay reachable while memories exist."""
    _fresh()
    mems = [{"id": "a", "ozet": "birlikte güldük", "guc": 0.95}, {"id": "b", "ozet": "maç gecesi", "guc": 0.4}]
    ozet = [{"id": 9, "summary": "eski bir oturum", "created_at": ""}]
    sec = type("S", (), {"secenek": None, "neden_tr": "", "skor": 0.5})()
    seen: list = []
    with patch.object(AD, "_hatiralar", lambda: [dict(m) for m in mems]), patch.object(AD, "_ozetler", lambda: ozet), \
            patch.object(I, "perform", lambda *a: "aklımdan geçti"), patch("memory.hatiralar.note_recalled"):
        random.seed(7)
        for _ in range(60):
            seen.append(AD._hatirla_yap(sec).kanit)
    check(all(x != y for x, y in zip(seen, seen[1:])), f"the moment just recalled is not picked again next: {seen}")
    check({"hatira:a", "hatira:b", "oturum:9"} <= set(seen), f"memories and the summary all come to mind: {set(seen)}")
    _fresh()
    with patch.object(AD, "_hatiralar", lambda: [dict(mems[0])]), patch.object(AD, "_ozetler", lambda: []), \
            patch.object(I, "perform", lambda *a: "aklımdan geçti"), patch("memory.hatiralar.note_recalled"):
        twice = [AD._hatirla_yap(sec).kanit for _ in range(2)]
    check(twice == ["hatira:a", "hatira:a"], f"a single memory may come back: {twice}")


def hic_oyunda_guclu():
    _fresh()
    d = _durum(olgun={"seslenme"}, duzey={"seslenme": 0.8}, alicilik={"seslenme": 0.003}, eray_etkinlik="oyun",
               katalog=False)
    opts = {s.ad: s for s in _secenekler(d)}
    check(_skor(opts["hic"], d) > _skor(opts["konus:seslenme"], d),
          f"game: hic {_skor(opts['hic'], d):.3f} > konus {_skor(opts['konus:seslenme'], d):.3f}")


def girdiler_sinirli():
    _fresh()
    rng = random.Random("sinir")
    kotu = [float("nan"), float("inf"), -1.0, 2.5]

    def v():
        return rng.choice(kotu) if rng.random() < 0.3 else rng.random()

    with patch("memory.sessions.get_recent_summaries", lambda n=2: [{"id": 1, "summary": "x", "created_at": ""}]):
        for _ in range(200):
            kanallar = {ch: v() for ch in urges.CHANNELS}
            d = _durum(olgun=set(rng.sample(list(urges.CHANNELS), 3)), olaylar=("sikilma",), duzey=kanallar,
                       alicilik={ch: v() for ch in urges.SOZ_KANALLARI}, beden_alicilik=v(), sikilma=v(), enerji=v(),
                       yorgunluk=v(), duygu={"playful": v(), "anger": v(), "hurt": v()}, ctx=I.Context(idle_sec=v()))
            for s in _secenekler(d):
                for b in s.bilesenler:
                    check(math.isfinite(b.x) and 0.0 <= b.x <= 1.0, f"{s.ad}.{b.ad} = {b.x}")
                check(math.isfinite(_skor(s, d)), f"finite score {s.ad}")


def yurutuculer():
    _fresh()
    d = _durum(olgun={"seslenme"}, duzey={"seslenme": 0.8}, katalog=False)
    opt = next(s for s in _secenekler(d) if s.ad == "konus:seslenme")
    calls = []
    side = []
    with patch.object(I, "perform", lambda *a: calls.append(a) or True), \
            patch.object(I, "note_callout_unanswered", lambda *a: side.append("unanswered")), \
            patch.object(I, "engaged", lambda w=1.0: side.append(("engaged", w))):
        out = opt.yap(_secim(opt))
    check(out.durum == "yapildi" and len(calls) == 1 and calls[0][:2] == ("speak", "callout"), f"{calls} {out}")
    check("unanswered" in side and any(isinstance(x, tuple) for x in side), f"callout side effects: {side}")
    with patch.object(I, "perform", lambda *a: False):
        check(opt.yap(_secim(opt)).durum == "engellendi", "speak False → engellendi")
    calls.clear()
    with patch.object(I, "perform", lambda *a: calls.append(a) or True):
        out = opt.yap(_secim(opt, kaynak="kapi:callout"))
    check(out.durum == "basladi" and not calls, "gate source: permission only, perform never called")
    d = _durum(olgun={"seslenme"}, duzey={"seslenme": 0.8})
    takil = next(s for s in _secenekler(d) if s.ad == "hobi:erayla_ugrasmak")
    calls.clear()
    with patch.object(I, "perform", lambda *a: calls.append(a) or True), \
            patch.object(I, "note_callout_unanswered", lambda *a: None), patch.object(I, "engaged", lambda w=1.0: None):
        out = takil.yap(_secim(takil))
    check(out.durum == "yapildi" and calls[0][:2] == ("speak", "callout") and AD._TAKIL_IPUCU in calls[0][2],
          f"takil = callout + teasing hint: {calls}")
    d = _durum(olgun={"hareket"}, duzey={"hareket": 0.7}, katalog=False)
    gez = next(s for s in _secenekler(d) if s.ad == "beden:gez")
    calls.clear()
    moved = []
    with patch.object(I, "perform", lambda *a: calls.append(a) or True), \
            patch.object(I, "note_moved", lambda k, o: moved.append((k, o))), patch.object(I, "engaged", lambda w=1.0: None):
        out = gez.yap(_secim(gez))
    check(calls == [("roam", {"niyet": "kesif"})] and out.durum == "basladi" and moved == [("hareket", "moved")],
          f"gez → roam kesif: {calls} {moved} {out}")
    moved.clear()
    with patch.object(I, "perform", lambda *a: False), patch.object(I, "note_moved", lambda k, o: moved.append((k, o))):
        out = gez.yap(_secim(gez))
    check(out.durum == "engellendi" and moved == [("hareket", "blocked")], "roam refused → blocked, engellendi")
    hic = next(s for s in _secenekler(d) if s.ad == "hic")
    check(hic.yap(_secim(hic)).durum == "yapildi" and hic.birlesim == "veya", "hic")


def yurutucu_istisnasi():
    _fresh()
    d = _durum(olgun={"seslenme"}, duzey={"seslenme": 0.9}, alicilik={"seslenme": 0.9}, katalog=False)
    with patch.object(I, "perform", side_effect=RuntimeError("kabuk")), \
            patch.object(I, "satisfy", lambda *a: (_ for _ in ()).throw(AssertionError("satisfy"))), \
            patch.object(I, "pass_over", lambda *a: (_ for _ in ()).throw(AssertionError("pass_over"))):
        with A._LOCK:
            A._S.reklamcilar.clear()
        A.register("soz", AD._reklam_soz)
        sec = A.karar(_durum=d)
        out = A.yurut(sec)
    check(out.durum == "engellendi", f"executor error → engellendi, nothing spent: {out}")


def neden_sozleri():
    _fresh()
    p = _p()
    with patch("memory.sessions.get_recent_summaries", lambda n=2: [{"id": 1, "summary": "x", "created_at": ""}]):
        for d in (_durum(olgun={"seslenme", "hareket", "oneri", "ic_ses"}, olaylar=("sikilma",),
                         duzey={"seslenme": 0.6, "hareket": 0.6, "oneri": 0.2, "ic_ses": 0.4},
                         alicilik={"seslenme": 0.6, "ic_ses": 0.2, "oneri": 0.4}, bos_monitor=True),
                  _durum(olgun={"seslenme"}, duzey={"seslenme": 0.2}, alicilik={"seslenme": 0.05},
                         eray_etkinlik="odaklı_iş", enerji=0.2, katalog=False)):
            for s in _secenekler(d):
                for b in s.bilesenler:
                    u = utility.uygula(utility.egri((p.get("egriler") or {}).get(b.ad), A._YEDEK_EGRI), b.x)
                    if u > 0.0:
                        check(b.neden and not re.search(r"\d", b.neden), f"{s.ad}.{b.ad} reason: {b.neden!r}")
    _fresh()
    d = _durum(olgun={"seslenme"}, duzey={"seslenme": 0.5}, alicilik={"seslenme": 0.1}, eray_etkinlik="odaklı_iş",
               katalog=False)
    sec = A.karar(_durum=d, rng=random.Random(1))
    check(sec is not None and sec.neden_tr and not re.search(r"\d", sec.neden_tr), f"decision reason: {sec}")


def donus_raporu():
    """D11: seslenme fed by the return report → konus:seslenme (own reason), not takil/hic/gez."""
    _fresh()
    urges.feed("seslenme", 1.0, reason="donus", now=T0)
    d = _durum(olgun={"seslenme", "hareket"}, duzey={"seslenme": urges.level("seslenme", now=T0), "hareket": 0.8},
               alicilik={"seslenme": 0.9}, beden_alicilik=0.6, bos_monitor=True)
    opts = {s.ad: s for s in _secenekler(d)}
    check("konus:seslenme" in opts and "hobi:erayla_ugrasmak" not in opts, f"return report → konus: {list(opts)}")
    check(any("döndü" in b.neden for b in opts["konus:seslenme"].bilesenler), "return report has its own reason")
    rng = random.Random("donus")
    secilen = [A.karar(_durum=d, rng=rng).secenek.ad for _ in range(300)]
    check(all(s == "konus:seslenme" for s in secilen), f"never swallowed: {set(secilen)}")


def oner_yazmaz():
    """A decision with a stale `onerildi` wish leaves will.json untouched (advertisers read `will.view` only)."""
    from core.mind import pending, will

    _fresh()
    w = will.desire("Eray'la film izlemek", 0.8, now=time_now())
    will.propose(w["id"], now=time_now())
    pending.reset_for_tests()   # the question is gone: the wish is stale `onerildi`
    st = will.STORE.stat()
    raw = will.STORE.read_bytes()
    d = _durum(now=time_now() + 60, olgun={"oneri"}, duzey={"oneri": 0.8}, alicilik={"oneri": 0.7})
    sec = A.karar(_durum=d, rng=random.Random(2))
    check(sec is not None, "a decision was made")
    check(will.STORE.stat().st_mtime_ns == st.st_mtime_ns and will.STORE.read_bytes() == raw,
          "will.json unchanged by the decision")


def time_now():
    import time

    return time.time()


def kaynak_denetimi():
    src = (ROOT / "core" / "mind" / "advertisers.py").read_text(encoding="utf-8")
    for bad in ("per_hour", "cooldown", "min_gap", "MAX_", "sleep(", ".hour", "interval"):
        check(bad not in src, f"ADR-044: '{bad}' not in advertisers.py")
    check(not re.search(r"^\s*import re\s*$", src, re.M), "ADR-043: no regex")
    imp = re.compile(r"^\s*(from\s+core\.(redline|task_engine)|import\s+core\.(redline|task_engine)|"
                     r"from\s+core\s+import\s+.*(redline|task_engine))", re.M)
    check(not imp.search(src), "no core.redline / core.task_engine import (hand work only via autonomy.start)")
    check("autonomy.start(" in src, "the only path to tool work is autonomy.start")
    saf = [AD._reklam_soz, AD._reklam_katalog, AD._reklam_beden, AD._reklam_ic, AD._reklam_el, AD._reklam_hic,
           AD._hobi_secenegi, AD._onerilebilir, AD._gez_uygun, AD._hatirla_uygun, AD._takil_uygun, AD._oner_uygun,
           AD._kendi_isi_uygun, AD._seslenme_donus]
    for fn in saf:
        s = inspect.getsource(fn)
        for bad in ("next_proposal", "open_items", "decay(", ".propose(", ".desire(", "perform(", ".start("):
            check(bad not in s, f"D10: advertiser {fn.__name__} is a pure read ({bad})")
    asrc = (ROOT / "core" / "mind" / "autonomy.py").read_text(encoding="utf-8")
    for bad in ("per_hour", "cooldown", "min_gap", "sleep(", ".hour", "interval"):
        check(bad not in asrc, f"ADR-044: '{bad}' not in autonomy.py")


def install_tekrar():
    _fresh()
    AD.install()
    AD.install()
    check(set(AD.fiiller()) >= {"takil", "oner", "gez", "hatirla", "kendi_isi"}, "built-in verbs")
    with A._LOCK:
        names = set(A._S.reklamcilar)
    check(names == set(AD._REKLAMCILAR), f"advertisers registered once: {names}")
    try:
        AD.register_fiil(AD.Fiil("x", "yok", frozenset(), lambda d: True, lambda s: None))
        check(False, "invalid type accepted")
    except TypeError:
        check(True, "invalid verb rejected")


def y1_kizgin_takilmaz():
    """Gemini #8: tam öfke ya da C3 küslüğü sevgiyle takılmayı (hobi:erayla_ugrasmak) sıfırlar; hafif his az kısar."""
    from soul import mood

    _fresh()
    kw = dict(olgun={"seslenme"}, duzey={"seslenme": 0.8}, alicilik={"seslenme": 0.9})

    def takil_skor(duygu, kus=False, kus_duzey=0.0):
        with patch.object(mood, "is_sulking", lambda: kus), patch.object(mood, "kus_level", lambda now=None: kus_duzey):
            d = _durum(duygu=duygu, **kw)
            t = next(s for s in _secenekler(d) if s.ad == "hobi:erayla_ugrasmak")
            uyum = next(b.x for b in t.bilesenler if b.ad == "duygu_uyumu")
            return uyum, _skor(t, d)

    sakin = takil_skor({"playful": 0.0})
    check(sakin[0] == 0.5 and sakin[1] > 0.0, f"neutral: {sakin}")
    check(takil_skor({"playful": 0.0, "anger": 1.0}) == (0.0, 0.0), "furious → teasing zeroed")
    check(takil_skor({"playful": 0.0}, kus=True) == (0.0, 0.0), "C3 sulking → teasing zeroed")
    hafif = takil_skor({"playful": 0.0, "hurt": 0.2})
    check(0.0 < hafif[0] < 0.5, f"mild hurt only dampens: {hafif}")
    check(takil_skor({"playful": 0.0}, kus_duzey=0.4)[0] < 0.5, "decaying sulk level counts as hurt")


def y1_hic_yokken_gorgu_yok():
    """Gemini #9: Eray yok/boştayken görgü baskısı yoktur; olayla gelen olgun kendi işi huzuru azaltır."""
    from core.mind import autonomy, will

    _fresh()
    for varlik in ("away", "idle"):
        d = _durum(varlik=varlik, alicilik={"seslenme": 0.0, "oneri": 0.0})
        hic = next(s for s in _secenekler(d) if s.ad == "hic")
        b = next(x for x in hic.bilesenler if x.ad == "gorgu_baskisi")
        check(b.x == 0.0, f"{varlik}: no etiquette pressure ({b.x})")
    d = _durum(varlik="present", alicilik={"seslenme": 0.0})
    hic = next(s for s in _secenekler(d) if s.ad == "hic")
    check(next(x for x in hic.bilesenler if x.ad == "gorgu_baskisi").x == 1.0, "present + closed → pressure")
    d0 = will.desire("kendime küçük bir oyun yazmak", 0.9, is_tanimi="LucyProjeleri'nde oyun.py yaz")
    autonomy._S["olgun"].add(d0["id"])
    with patch("core.presence.is_away", lambda: True), patch("core.presence.state", lambda: "away"):
        d = _durum(olaylar=("kendi_isi",), ozerklik=True, gorev_motoru=True, varlik="away", enerji=1.0)
        opts = {s.ad: s for s in _secenekler(d)}
        huzur = next(x for x in opts["hic"].bilesenler if x.ad == "huzur").x
        check(huzur < 0.5, f"ripe own work is a desire: huzur {huzur}")
        el = opts[f"el:kendi_isi:{d0['id']}"]
        check(_skor(el, d) > _skor(opts["hic"], d),
              f"away own work beats hic: {_skor(el, d):.3f} vs {_skor(opts['hic'], d):.3f}")


def y15_fiil_bilesenler():
    """Y1.5 (vision audit P4): a verb brings its own components; `sessizlik` is optional (default only for `ic`)."""
    _fresh()
    ozel = A.Bilesen("odak", 0.4, "katki", "Eray oyuna dalmıştı")
    AD.register_fiil(AD.Fiil("izle", "ic", frozenset({"merak"}), lambda d: True, lambda s: A.Sonuc("yapildi"),
                             bilesenler=lambda d, e: [ozel, "çöp"], sessizlik=False))
    d = _durum(olaylar=("merak",), eray_etkinlik="oyun")
    opt = next((s for s in _secenekler(d) if s.ad == "hobi:erayin_oyununu_izlemek"), None)
    check(opt is not None, f"izle catalog option in a game: {_adlar(d)}")
    adlar = [b.ad for b in opt.bilesenler]
    check("odak" in adlar and "sessizlik" not in adlar, f"own component added, sessizlik off: {adlar}")
    check(all(isinstance(b, A.Bilesen) for b in opt.bilesenler), "non-Bilesen hook output dropped")
    # default: an `ic` verb without the flag still needs Eray's silence (old behaviour)
    d = _durum(olaylar=("sikilma",), katalog=True)
    with patch("memory.sessions.get_recent_summaries", lambda n=2: [{"id": 1, "summary": "x", "created_at": ""}]),             patch.object(AD, "_ozetler", lambda: [{"id": 1, "summary": "x"}]),             patch.object(AD, "_dusunce_bu_an", lambda: False):
        hat = next((s for s in _secenekler(d) if s.ad == "hobi:anilarini_dusunmek"), None)
    check(hat is not None and "sessizlik" in [b.ad for b in hat.bilesenler], "ic default keeps sessizlik")
    # a non-ic verb may opt in
    AD.register_fiil(AD.Fiil("izle", "beden", frozenset({"merak"}), lambda d: True, lambda s: A.Sonuc("yapildi"),
                             sessizlik=True))
    d = _durum(olaylar=("merak",), eray_etkinlik="oyun")
    opt = next((s for s in _secenekler(d) if s.ad == "hobi:erayin_oyununu_izlemek"), None)
    check(opt is not None and "sessizlik" in [b.ad for b in opt.bilesenler], "opt-in sessizlik on a beden verb")

    def bozuk(d, e):
        raise ValueError("bozuk bileşen")
    AD.register_fiil(AD.Fiil("izle", "ic", frozenset({"merak"}), lambda d: True, lambda s: A.Sonuc("yapildi"),
                             bilesenler=bozuk))
    d = _durum(olaylar=("merak",), eray_etkinlik="oyun")
    check("hobi:erayin_oyununu_izlemek" not in _adlar(d), "a failing hook drops only that verb's option")
    check("hic" in _adlar(d), "other options unaffected")


def y1_davet_bilesenleri():
    """§2.16: Eray's own invitation — no etiquette question; invitation is a plus; staying is Lucy's own state."""
    _fresh()
    d = _durum(kaynak="davet:hareket", olgun={"hareket"}, duzey={"hareket": 1.0}, beden_alicilik=1.0,
               alicilik={"seslenme": 0.0, "yorum": 0.0}, eray_etkinlik="video")
    opts = {s.ad: s for s in _secenekler(d)}
    gez = opts.get("hobi:gezinmek")
    check(gez is not None, f"gez option on invitation: {sorted(opts)}")
    b = {x.ad: x for x in gez.bilesenler}
    check("davet" not in b, f"no extra invitation bonus (staying is her own state): {b}")
    check(b["gorgu"].x == 1.0 and "çağırdı" in b["gorgu"].neden, f"gorgu from the invitation: {b['gorgu']}")
    hic = {x.ad: x for x in opts["hic"].bilesenler}
    check(hic["gorgu_baskisi"].x == 0.0, f"no etiquette pressure on invitation: {hic['gorgu_baskisi']}")
    check(_skor(gez, d) > _skor(opts["hic"], d), f"rested + invited: gez {_skor(gez, d):.3f} > hic")
    tired = _durum(kaynak="davet:hareket", olgun={"hareket"}, duzey={"hareket": 1.0}, beden_alicilik=1.0,
                   enerji=0.02, yorgunluk=0.95, eray_etkinlik="video")
    o2 = {s.ad: s for s in _secenekler(tired)}
    check(_skor(o2["hic"], tired) > 0.0, "tired: staying stays possible (declining is fine)")
    tick = _durum(olgun={"hareket"}, duzey={"hareket": 1.0}, beden_alicilik=1.0, eray_etkinlik="video")
    o3 = {s.ad: s for s in _secenekler(tick)}
    g3 = {x.ad: x for x in o3["hobi:gezinmek"].bilesenler} if "hobi:gezinmek" in o3 else {}
    check(not g3 or "çağırdı" not in g3["gorgu"].neden, "ordinary tick: etiquette is the activity's, not an invitation")


def main():
    for fn in (soz_yalniz_olgun, katalog_yerlesik_cakismaz, yeteneksiz_fiil_yok, el_kapilari, el_hobi_istek_dogurur,
               hatirla, hatirla_not_locked, hic_oyunda_guclu, girdiler_sinirli, yurutuculer, yurutucu_istisnasi, neden_sozleri,
               donus_raporu, oner_yazmaz, kaynak_denetimi, install_tekrar, y1_kizgin_takilmaz,
               y1_hic_yokken_gorgu_yok, y15_fiil_bilesenler, y1_davet_bilesenleri):
        fn()
        print(f"ok {fn.__name__}")
    print(f"advertisers_test: {PASS} checks PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
