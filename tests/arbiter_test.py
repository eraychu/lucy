"""Y1 Task 3 (ADR-058) — the utility arbiter (`core/mind/arbiter.py`).

Gates (floor, ripeness, hand/G-SEC, executor), IAUS score, band choice, continuation, single flight (lock covers
snapshot/advertise/score/choose only; execution outside), executor errors, urge spending via the initiative API only
(D4: speech channels are spent by the VoiceGate), re-choose once on `engellendi` (D8), number-free reasons, event
queue, `YASAM_KARAR` published outside the lock, fuse `yasam.v1`. No network; hand-built `Durum` via the `_durum=`
hook; data isolation is fail-closed (every store must resolve under a temp dir or the test aborts).
"""
import inspect
import math
import os
import random
import re
import sys
import tempfile
import threading
from pathlib import Path
from types import MappingProxyType
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import config.settings  # noqa: E402,F401  (.env loads with override=True: env below is written AFTER it)

TMP = Path(tempfile.mkdtemp(prefix="arbiter_test_"))
os.environ.setdefault("JARVIS_LOG_DIR", str(TMP / "logs"))
os.environ["JARVIS_LIFE_FILE"] = str(TMP / "life.json")
os.environ["JARVIS_WILL_FILE"] = str(TMP / "will.json")
os.environ["JARVIS_RAPPORT_FILE"] = str(TMP / "rapport.json")
os.environ["JARVIS_COMMITMENTS_FILE"] = str(TMP / "commitments.json")
os.environ.pop("JARVIS_YASAM_V1", None)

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

from core.mind import arbiter as A  # noqa: E402
from core.mind import life  # noqa: E402

# Identity curves, fixed numbers: the arbiter's own math is tested, not the persona's tuning.
P = {"egriler": {}, "onem": {"hic": 1.0}, "taban_bant": 0.15, "kararsizlik": 1.0, "keskinlik": 2.0,
     "momentum": 0.5}


def _gorunum(sevgi=None, doyma=None):
    return life.Gorunum(etkinlikler=(), sevgi=MappingProxyType(dict(sevgi or {})),
                        doyma=MappingProxyType(dict(doyma or {})), aliskanlik=MappingProxyType({}))


def _durum(**kw):
    base = dict(now=1000.0, kaynak="tick", olgun=frozenset(), olaylar=(), ctx=None, duzey={}, alicilik={},
                beden_alicilik=1.0, zemin={"holder": "bos"}, varlik="present", duygu={"playful": 0.0}, sikilma=0.0,
                enerji=0.7, yorgunluk=0.0, eray_etkinlik="diğer", eray_tonu="", simdiki=None, yasam=_gorunum(),
                amaclar=(), ozerklik=False, gorev_motoru=False, bos_monitor=False, ses_caliyor=False)
    base.update(kw)
    if not isinstance(base["olgun"], frozenset):
        base["olgun"] = frozenset(base["olgun"])
    return A.Durum(**base)


def _ok(durum="yapildi", kanit=""):
    calls = []

    def yap(secim):
        calls.append(secim.secenek.ad)
        return A.Sonuc(durum, kanit)
    yap.calls = calls
    return yap


def _opt(ad, tur="ic", tetik=("x",), x=1.0, neden="", yap=None, **kw):
    bil = kw.pop("bilesenler", None)
    if bil is None:
        bil = (A.Bilesen("istek", x, "gerekli", neden),)
    return A.Secenek(ad=ad, tur=tur, tetik=frozenset(tetik), bilesenler=tuple(bil),
                     yap=yap if yap is not None else _ok(), **kw)


def _hic(x=0.3):
    return A.Secenek(ad="hic", tur="hic", tetik=frozenset(), bilesenler=(A.Bilesen("huzur", x, "gerekli", "içi rahat"),),
                     birlesim="veya", onem="hic", yap=_ok(), ipucu="hiçbir şey yapmamak")


def _fresh(*opts):
    A.reset_for_tests()
    with A._LOCK:
        A._S.reklamcilar.clear()
    if opts:
        A.register("test", lambda d: list(opts))


class _Rec:
    def __init__(self):
        self.satisfy, self.pass_over = [], []

    def __enter__(self):
        from core.mind import initiative

        self._p = [patch.object(initiative, "satisfy", lambda k, pay: self.satisfy.append((k, pay))),
                   patch.object(initiative, "pass_over", lambda k: self.pass_over.append(k)),
                   patch.object(A, "_yasam_p", lambda: P)]
        for p in self._p:
            p.start()
        return self

    def __exit__(self, *a):
        for p in self._p:
            p.stop()


def _many(n, d, seed="t"):
    rng = random.Random(seed)
    out = {}
    for _ in range(n):
        s = A.karar(_durum=d, rng=rng)
        k = s.secenek.ad if s else None
        out[k] = out.get(k, 0) + 1
    return out


# ---------------------------------------------------------------- gates
def kapilar_zemin():
    _fresh(_opt("konus:seslenme", "soz", ("seslenme",), kanal="seslenme"), _hic())
    with _Rec():
        for holder in ("eray", "lucy"):
            c = _many(1000, _durum(olgun={"seslenme"}, zemin={"holder": holder}))
            check(c.get("konus:seslenme", 0) == 0, f"floor {holder}: speech never chosen ({c})")
            check(c.get("hic", 0) == 1000, f"floor {holder}: hic chosen ({c})")
        c = _many(200, _durum(olgun={"seslenme"}, varlik="away"))
        check(c.get("konus:seslenme", 0) == 0, "Eray away: no speech")
        c = _many(200, _durum(olgun={"seslenme"}, ses_caliyor=True))
        check(c.get("konus:seslenme", 0) == 0, "Lucy's voice playing: no speech")
        c = _many(200, _durum(olgun={"seslenme"}))
        check(c.get("konus:seslenme", 0) > 0, "open floor + ripe: speech can be chosen")


def kapilar_olgun():
    _fresh(_opt("konus:yorum", "soz", ("yorum",), kanal="yorum"), _hic())
    with _Rec():
        c = _many(500, _durum(olgun={"seslenme"}))
    check(c.get("konus:yorum", 0) == 0, f"speech option whose channel is not ripe is no candidate ({c})")


def kapilar_el():
    _fresh(_opt("el:kendi_isi:w1", "el", ("ozerk",)), _hic())
    with _Rec():
        c = _many(300, _durum(olaylar=("ozerk",), ozerklik=False, gorev_motoru=True))
        check(c.get("el:kendi_isi:w1", 0) == 0, "ozerklik off: no el")
        c = _many(300, _durum(olaylar=("ozerk",), ozerklik=True, gorev_motoru=False))
        check(c.get("el:kendi_isi:w1", 0) == 0, "task engine off: no el")
        c = _many(300, _durum(olaylar=("ozerk",), ozerklik=True, gorev_motoru=True))
        check(c.get("el:kendi_isi:w1", 0) > 0, "both on: el possible")


def kapilar_beden():
    _fresh(_opt("beden:gez", "beden", ("hareket",)), _hic())
    with _Rec():
        c = _many(300, _durum(olgun={"hareket"}, beden_alicilik=0.0))
    check(c.get("beden:gez", 0) == 0, "body receptivity 0: no body option")


def yurutucusuz_yok():
    _fresh(A.Secenek(ad="guclu", tur="ic", tetik=frozenset({"x"}), bilesenler=(A.Bilesen("istek", 1.0),), yap=None),
           _hic(0.05))
    with _Rec():
        c = _many(500, _durum(olaylar=("x",)))
    check(c.get("guclu", 0) == 0, "option without executor never chosen")


def hic_her_zaman():
    _fresh(_hic())
    with _Rec():
        c = _many(100, _durum(olgun={"seslenme"}))
    check(c == {"hic": 100}, f"only hic advertiser → hic ({c})")


def saat_tetik_degil():
    """A strong 22:00 habit is context, never a trigger: no ripening, no event → no decision at all."""
    seen = []
    hobi = _opt("hobi:gece", "ic", ("x",), bilesenler=(A.Bilesen("istek", 1.0),
                                                         A.Bilesen("aliskanlik", 1.0, "katki", "bu saatlerde yapardın")))

    def rek(d):
        seen.append(1)
        return [hobi, _hic()]
    _fresh()
    A.register("gece", rek)
    with _Rec():
        for _ in range(50):
            check(A.karar(_durum=_durum(now=22 * 3600.0)) is None, "no ripening/event → no decision")
    check(not seen, "advertiser not even asked without a decision moment")
    check(not hobi.yap.calls, "habit executor called 0 times")


# ---------------------------------------------------------------- score and choice
def bant_ve_en_iyi():
    _fresh(_opt("A", x=1.0), _opt("C", x=0.95), _opt("B", x=0.4))
    with _Rec():
        c = _many(10_000, _durum(olaylar=("x",)), seed="bant")
    check(c.get("B", 0) == 0, f"option at E·0.4 never chosen ({c})")
    check(c.get("A", 0) > c.get("C", 0) > 0, f"strong option mostly, in-band one sometimes ({c})")


def katki_ceza_degil():
    d = _durum(olaylar=("x",))
    a = _opt("a", bilesenler=(A.Bilesen("istek", 0.7),))
    b = _opt("b", bilesenler=(A.Bilesen("istek", 0.7), A.Bilesen("aliskanlik", 0.0, "katki", "alışkanlık")))
    sa, sb = A._puanla(a, d, P).skor, A._puanla(b, d, P).skor
    check(math.isclose(sa, sb, rel_tol=0, abs_tol=1e-12), f"zero contribution is not a penalty ({sa} vs {sb})")
    c = _opt("c", bilesenler=(A.Bilesen("istek", 0.7), A.Bilesen("aliskanlik", 0.5, "katki", "alışkanlık")))
    check(A._puanla(c, d, P).skor > sa, "a contribution only raises")


def surdurme():
    a = _opt("hobi:a", "ic", ("x",), x=0.8, etkinlik="a", surer=True)
    b = _opt("hobi:b", "ic", ("x",), x=0.8, etkinlik="b")
    cur = A.Secim(id="cur", secenek=a, skor=0.8, neden_tr="", ikinci="", ikinci_engel="", olgun=frozenset(),
                  olaylar=(), kaynak="tick", at=0.0)
    _fresh(a, b)
    with _Rec():
        c = _many(2000, _durum(olaylar=("x",), simdiki=cur, yasam=_gorunum({"a": 1.0}, {"a": 0.0})), seed="sur")
    check(c.get("hobi:a", 0) > 0.6 * 2000, f"ongoing liked activity is kept (>60%) ({c})")
    # Sated: continuation fades, she breaks away on her own.
    with _Rec():
        c2 = _many(2000, _durum(olaylar=("x",), simdiki=cur, yasam=_gorunum({"a": 1.0}, {"a": 1.0})), seed="sur")
    check(c2.get("hobi:a", 0) < c.get("hobi:a", 0), f"satiation weakens continuation ({c2})")
    # Non-interruptible ongoing work closes the gate for others of the same type.
    w = _opt("beden:otur", "beden", ("x",), x=0.5, surer=True, bolunebilir=False)
    g = _opt("beden:gez", "beden", ("x",), x=1.0)
    curw = A.Secim(id="w", secenek=w, skor=0.5, neden_tr="", ikinci="", ikinci_engel="", olgun=frozenset(),
                   olaylar=(), kaynak="tick", at=0.0)
    _fresh(w, g)
    with _Rec():
        c3 = _many(500, _durum(olaylar=("x",), simdiki=curw))
    check(c3.get("beden:gez", 0) == 0, f"uninterruptible ongoing: same-type option is no candidate ({c3})")


def ikinci_engel():
    """An option whose required component clips to 0 is recorded as the runner-up's obstacle."""
    good = _opt("hobi:iyi", x=0.9, neden="canın istedi", ipucu="resim çizmek")
    bad = A.Secenek(ad="hobi:kotu", tur="ic", tetik=frozenset({"x"}), ipucu="şarkı söylemek",
                    bilesenler=(A.Bilesen("istek", 1.0, "gerekli", "çok istedin"),
                                A.Bilesen("duygu_uyumu", 0.0, "gerekli", "kırgındın")), yap=_ok())
    _fresh(good, bad)
    with _Rec():
        s = A.karar(_durum=_durum(olaylar=("x",)), rng=random.Random(1))
    check(s is not None and s.secenek.ad == "hobi:iyi", "zeroed option is not chosen")
    check(s.ikinci == "hobi:kotu" and s.ikinci_engel == "kırgındın", f"obstacle recorded ({s.ikinci}, {s.ikinci_engel})")
    rec = A.son_kararlar(1)[0]
    check(rec["ikinci_engel"] == "kırgındın", "obstacle in the decision ring")
    check("şarkı söylemek da aklından geçti ama kırgındın" in s.neden_tr, f"runner-up clause ({s.neden_tr})")


# ---------------------------------------------------------------- single flight and execution
def tek_ucus():
    inside, release = threading.Event(), threading.Event()

    def rek(d):
        inside.set()
        release.wait(5)
        return [_hic()]
    _fresh()
    A.register("yavas", rek)
    out = {}
    with _Rec():
        t = threading.Thread(target=lambda: out.setdefault("s", A.karar(_durum=_durum(olaylar=("x",)))))
        t.start()
        check(inside.wait(5), "first decision is inside the advertiser")
        check(A.karar(_durum=_durum(olaylar=("x",))) is None, "second decision while busy → None")
        release.set()
        t.join(5)
    check(out.get("s") is not None, "first decision finished")


def kapi_mesgul_yurutme():
    """A gate decision during a blocking executor is not 'busy' (execution runs outside the flight lock)."""
    started, release = threading.Event(), threading.Event()

    def yap(secim):
        started.set()
        release.wait(5)
        return A.Sonuc("yapildi")
    slow = _opt("yavas", yap=yap)
    _fresh(slow)
    with _Rec():
        s = A.karar(_durum=_durum(olaylar=("x",)))
        t = threading.Thread(target=lambda: A.yurut(s))
        t.start()
        check(started.wait(5), "executor running")
        s2 = A.karar(_durum=_durum(olaylar=("x",), kaynak="kapi:watch"))
        check(s2 is not None, "decision possible while an executor blocks")
        release.set()
        t.join(5)


def kilit_disi_cagri():
    def rek(d):
        A.son_kararlar()
        A.simdiki()
        A.olay_bildir("ic_olay")
        return [_hic()]
    _fresh()
    A.register("okur", rek)
    out = {}
    with _Rec():
        t = threading.Thread(target=lambda: out.setdefault("s", A.karar(_durum=_durum(olaylar=("x",)))), daemon=True)
        t.start()
        t.join(5)
    check(not t.is_alive() and out.get("s") is not None, "reading the arbiter from inside an advertiser: no deadlock")
    A.bekleyen_olaylar()


def yurutucu_istisnasi():
    def yap(secim):
        raise RuntimeError("kabuk düştü")
    boom = _opt("patlar", yap=yap)
    cur = A.Secim(id="eski", secenek=_opt("eski", surer=True), skor=1.0, neden_tr="", ikinci="", ikinci_engel="",
                  olgun=frozenset(), olaylar=(), kaynak="tick", at=0.0)
    _fresh(boom)
    with A._LOCK:
        A._S.simdiki = cur
    logs = []
    with _Rec() as r, patch.object(A, "_log", lambda lv, m: logs.append((lv, m))):
        s = A.karar(_durum=_durum(olgun={"seslenme"}, olaylar=("x",)))
        out = A.yurut(s)
    check(out.durum == "engellendi", f"executor error → engellendi ({out})")
    check(not r.satisfy and not r.pass_over, "no urge spent on executor error")
    check(A.simdiki() is cur, "ongoing activity unchanged")
    check(any(lv == "error" and "patlar" in m for lv, m in logs), "executor error logged")


def tatmin_ve_kismi():
    body = _opt("beden:x", "beden", ("hareket",), tatmin={"hareket": 1.0})
    _fresh(body)
    with _Rec() as r:
        s = A.karar(_durum=_durum(olgun={"seslenme", "hareket"}))
        A.yurut(s)
    check(r.satisfy == [("hareket", 1.0)], f"non-VoiceGate channel satisfied ({r.satisfy})")
    check(r.pass_over == ["seslenme"], f"unchosen ripe channel partly spent ({r.pass_over})")
    speech = _opt("konus:seslenme", "soz", ("seslenme",), kanal="seslenme", tatmin={"seslenme": 1.0})
    _fresh(speech)
    with _Rec() as r:
        s = A.karar(_durum=_durum(olgun={"seslenme", "hareket"}))
        A.yurut(s)
    check(r.satisfy == [], f"speech channel is not spent by the arbiter (D4) ({r.satisfy})")
    check(r.pass_over == ["hareket"], f"only the other ripe channel partly spent ({r.pass_over})")


def engellendi_harcamaz():
    _fresh(_opt("engel", "beden", ("hareket",), yap=_ok("engellendi"), tatmin={"hareket": 1.0}))
    with _Rec() as r:
        s = A.karar(_durum=_durum(olgun={"seslenme", "hareket"}))
        out = A.yurut(s)
    check(out.durum == "engellendi" and not r.satisfy and not r.pass_over, "engellendi → no calls at all")


def bos_kismi():
    _fresh(_opt("bos", "beden", ("hareket",), yap=_ok("bos"), tatmin={"hareket": 1.0}))
    with _Rec() as r:
        s = A.karar(_durum=_durum(olgun={"seslenme", "hareket"}))
        A.yurut(s)
    check(not r.satisfy and sorted(r.pass_over) == ["hareket", "seslenme"], f"bos → only pass_over ({r.pass_over})")
    _fresh(_opt("konus:seslenme", "soz", ("seslenme",), kanal="seslenme", yap=_ok("bos")))
    with _Rec() as r:
        s = A.karar(_durum=_durum(olgun={"seslenme", "hareket"}))
        A.yurut(s)
    check(r.pass_over == ["hareket"], f"bos speech: the chosen speech channel is left to the VoiceGate ({r.pass_over})")


def yeniden_secim():
    """D8: executor refuses → re-choose once among the remaining in-band candidates in the same decision."""
    a = _opt("A", x=1.0, yap=_ok("engellendi"))
    b = _opt("B", x=0.95, yap=_ok("yapildi"))
    far = _opt("Z", x=0.1, yap=_ok("yapildi"))
    _fresh(a, b, far)
    with _Rec():
        s = A.karar(_durum=_durum(olaylar=("x",)), rng=random.Random(3))
        while s.secenek.ad != "A":
            s = A.karar(_durum=_durum(olaylar=("x",)))
        out = A.yurut(s)
    check(out.durum == "yapildi" and b.yap.calls == ["B"], f"refused → in-band B executed ({out}, {b.yap.calls})")
    check(not far.yap.calls, "out-of-band option never executed")
    rec = A.son_kararlar(2)
    check(rec[0]["secilen"] == "A" and rec[0]["sonuc"] == "engellendi" and rec[1]["secilen"] == "B",
          f"both recorded ({[(r['secilen'], r['sonuc']) for r in rec]})")
    # Both refuse → engellendi, still only one re-choice.
    a2 = _opt("A", x=1.0, yap=_ok("engellendi"))
    b2 = _opt("B", x=0.95, yap=_ok("engellendi"))
    c2 = _opt("C", x=0.95, yap=_ok("engellendi"))
    _fresh(a2, b2, c2)
    with _Rec() as r:
        s = A.karar(_durum=_durum(olaylar=("x",)))
        out = A.yurut(s)
    check(out.durum == "engellendi", "all refuse → engellendi")
    check(len(a2.yap.calls) + len(b2.yap.calls) + len(c2.yap.calls) == 2, "exactly one re-choice")
    check(not r.satisfy and not r.pass_over, "nothing spent")


def reklamci_istisnasi():
    def kotu(d):
        raise ValueError("bozuk katalog")
    _fresh()
    A.register("kotu", kotu)
    A.register("iyi", lambda d: [_hic()])
    logs = []
    with _Rec(), patch.object(A, "_log", lambda lv, m: logs.append((lv, m))):
        s = A.karar(_durum=_durum(olaylar=("x",)))
    check(s is not None and s.secenek.ad == "hic", "a raising advertiser drops only its own options")
    check(any(lv == "error" and "kotu" in m for lv, m in logs), "advertiser error logged")


# ---------------------------------------------------------------- reasons, prompt, flag, events
def neden_sayisiz():
    o = _opt("hobi:x", "ic", ("x",), ipucu="pencereden bakmak", bilesenler=(
        A.Bilesen("istek", 0.9, "gerekli", "sıkılmıştın"),
        A.Bilesen("gorgu", 0.6, "gerekli", "Eray boştaydı"),
        A.Bilesen("bos_alan", 0.8, "katki", "sol ekran boştu"),
        A.Bilesen("enerji_uyumu", 0.95, "gerekli", "enerjin 3 birimdi")))
    _fresh(o, _hic(0.05))
    with _Rec():
        s = A.karar(_durum=_durum(olaylar=("x",)), rng=random.Random(2))
        A.yurut(s)
    check(s.secenek.ad == "hobi:x", "strong option chosen")
    check(s.neden_tr and re.search(r"\d", s.neden_tr) is None, f"reason not empty, no digits ({s.neden_tr!r})")
    check("sıkılmıştın" in s.neden_tr, "strongest reason present")
    line = A.prompt_line(now=s.at + 1.0)
    check(line and re.search(r"\d", line) is None and "pencereden bakmak" in line and line.startswith("Az önce"),
          f"prompt line ({line!r})")
    check(A.prompt_line(now=s.at + 1e6) == "", "old decision leaves the prompt")


def prompt_soz_kanitla():
    _fresh(_opt("konus:seslenme", "soz", ("seslenme",), kanal="seslenme", ipucu="Eray'a seslenmek",
                neden="sıkılmıştın"))
    with _Rec():
        s = A.karar(_durum=_durum(olgun={"seslenme"}))
        A.yurut(s)
    check(A.prompt_line(now=s.at) == "", "speech not yet spoken: not in the prompt")
    A.note_speech_outcome("callout", "spoke")
    check("Eray'a seslenmek" in A.prompt_line(now=s.at), "after 'spoke' it is")


def bayrak_kapali():
    seen = []
    _fresh()
    A.register("say", lambda d: seen.append(1) or [_hic()])
    os.environ["JARVIS_YASAM_V1"] = "0"
    try:
        with _Rec():
            check(A.karar(_durum=_durum(olgun={"seslenme"}, olaylar=("x",))) is None, "fuse off → None")
            check(A.karar(olgun=("seslenme",)) is None, "fuse off (live path) → None")
    finally:
        os.environ.pop("JARVIS_YASAM_V1", None)
    check(not seen, "fuse off: advertisers not asked")


def olay_kuyrugu():
    _fresh()
    for t in ("sohbet_bitti", "etkinlik", "varlik"):
        A.olay_bildir(t)
    check(A.bekleyen_olaylar() == ("sohbet_bitti", "etkinlik", "varlik"), "three events")
    check(A.bekleyen_olaylar() == (), "then empty")


def olay_yayini():
    from core import bus

    got, free = [], []

    def h(**p):
        got.append(p)
        res = {}

        def probe():
            ok = A._LOCK.acquire(timeout=1)
            if ok:
                A._LOCK.release()
            res["ok"] = ok
        th = threading.Thread(target=probe)
        th.start()
        th.join(2)
        free.append(res.get("ok"))
    unsub = bus.subscribe(bus.YASAM_KARAR, h, module="arbiter_test")
    try:
        _fresh(_opt("hobi:y", neden="canın istedi"))
        with _Rec():
            s = A.karar(_durum=_durum(olaylar=("x",), kaynak="tick"))
            A.yurut(s)
    finally:
        unsub()
    check(len(got) == 1, f"one YASAM_KARAR per yurut ({len(got)})")
    p = got[0]
    check(p.get("secenek") == "hobi:y" and p.get("neden") == s.neden_tr and p.get("kaynak") == "tick"
          and p.get("v") == A.SURUM and "tur" in p and "etkinlik" in p, f"payload ({p})")
    check(free == [True], "published outside the arbiter lock")


# ---------------------------------------------------------------- experiences and ongoing work
def deneyimler():
    life.reset_for_tests(str(TMP / "life_deneyim.json"))
    _guard()
    _fresh(_opt("hobi:resim", "ic", ("x",), etkinlik="resim", surer=True, yap=_ok("basladi")))
    with _Rec():
        s = A.karar(_durum=_durum(olaylar=("x",), eray_etkinlik="boşta"))
        A.yurut(s)
    check(s.deneyim_id and A.simdiki() is s, "non-speech started: experience open, ongoing")
    check(any(e["id"] == s.deneyim_id for e in life.open_experiences()), "experience in the life store")
    A.bitti(s.id, keyif=0.5, kanit="bitti")
    check(A.simdiki() is None, "natural end clears ongoing")
    check(not any(e["id"] == s.deneyim_id for e in life.open_experiences()), "experience closed")
    check("etkinlik_bitti" in A.bekleyen_olaylar(), "end queued as an event")
    # Speech: experience only after the VoiceGate reports 'spoke'.
    _fresh(_opt("konus:yorum", "soz", ("yorum",), kanal="yorum", etkinlik="yorum_yapmak"))
    with _Rec():
        s = A.karar(_durum=_durum(olgun={"yorum"}, kaynak="kapi:watch"))
        A.yurut(s)
    check(not s.deneyim_id, "speech: no experience before evidence")
    A.note_speech_outcome("watch", "blocked")
    check(not s.deneyim_id, "blocked: still waiting")
    A.note_speech_outcome("watch", "spoke")
    check(s.deneyim_id, "spoke: experience opened")
    _fresh(_opt("konus:yorum", "soz", ("yorum",), kanal="yorum", etkinlik="yorum_yapmak"))
    with _Rec():
        s = A.karar(_durum=_durum(olgun={"yorum"}))
        A.yurut(s)
    A.note_speech_outcome("yorum", "silent")
    A.note_speech_outcome("yorum", "spoke")
    check(not s.deneyim_id, "silent drops the pending experience")


def devralma():
    ended = []
    a = _opt("hobi:a", "ic", ("x",), surer=True, x=1.0, bitir=lambda s: ended.append(s.secenek.ad))
    b = _opt("hobi:b", "ic", ("y",), surer=True, x=1.0)
    _fresh(a)
    with _Rec():
        sa = A.karar(_durum=_durum(olaylar=("x",)))
        A.yurut(sa)
        _fresh(b)
        with A._LOCK:
            A._S.simdiki = sa
        sb = A.karar(_durum=_durum(olaylar=("y",), simdiki=sa))
        A.yurut(sb)
    check(ended == ["hobi:a"] and A.simdiki() is sb, f"new ongoing option lets go of the old one ({ended})")


def _swap(*opts):
    with A._LOCK:
        A._S.reklamcilar.clear()
    A.register("test", lambda d: list(opts))


def _acik_ids():
    return {e["id"] for e in life.open_experiences()}


def surer_erken_bitis():
    """Review b3: an ongoing job that finishes before `simdiki` is set is closed, not left stuck/open."""
    life.reset_for_tests(str(TMP / "life_erken.json"))
    _guard()

    def yap(secim):
        A._on_ozerk_is(durum="bitti", will_id="w1")   # job ends while the executor is still returning
        return A.Sonuc("basladi", "görev")
    _fresh(_opt("el:kendi_isi:w1", "ic", ("x",), etkinlik="kod", surer=True, yap=yap))
    with _Rec():
        s = A.karar(_durum=_durum(olaylar=("x",)))
        A.yurut(s)
    check(A.simdiki() is None, "finished-while-starting job is not left as ongoing")
    check(s.deneyim_id and s.deneyim_id not in _acik_ids() and not A.acik_deneyimler(),
          "its experience is closed (not leaked open)")
    check(not A._S.baslatiliyor and not A._S.erken_bitti, "start bookkeeping cleared")


def surer_devam():
    """Review b4a: re-selecting the active ongoing option continues it (no re-run, no second experience)."""
    life.reset_for_tests(str(TMP / "life_devam.json"))
    _guard()
    a = _opt("hobi:resim", "ic", ("x",), etkinlik="resim", surer=True, yap=_ok("basladi"))
    _fresh(a)
    with _Rec():
        s1 = A.karar(_durum=_durum(olaylar=("x",)))
        A.yurut(s1)
        s2 = A.karar(_durum=_durum(olaylar=("x",), simdiki=s1))
        out = A.yurut(s2)
    check(out.durum == "yapildi" and a.yap.calls == ["hobi:resim"], f"continuation does not re-run ({a.yap.calls})")
    check(A.simdiki() is s1, "ongoing choice kept (its open experience stays reachable)")
    resim = [e for e in life.open_experiences() if e["anahtar"] == "resim"]
    check(len(resim) == 1 and resim[0]["id"] == s1.deneyim_id, f"one experience only ({len(resim)})")


def surer_halka_disi():
    """Review b4b: a displaced ongoing job outliving the decision ring still closes its experience."""
    life.reset_for_tests(str(TMP / "life_halka.json"))
    _guard()
    a = _opt("el:kendi_isi:w2", "ic", ("x",), etkinlik="kod", surer=True, yap=_ok("basladi"))
    b = _opt("hobi:b", "ic", ("y",), etkinlik="b", surer=True, yap=_ok("basladi"))
    _fresh(a)
    with _Rec():
        sa = A.karar(_durum=_durum(olaylar=("x",)))
        A.yurut(sa)
        _swap(b)   # keep the arbiter state (open experiences); only the advertised options change
        A.yurut(A.karar(_durum=_durum(olaylar=("y",), simdiki=sa)))
        _swap(_hic())
        for _ in range(A._HALKA + 4):
            A.yurut(A.karar(_durum=_durum(olaylar=("z",))))
    check(sa.id not in {r["id"] for r in A.son_kararlar(A._HALKA)}, "the job's decision rotated out of the ring")
    check(sa.deneyim_id in _acik_ids(), "displaced job's experience still open before it ends")
    A._on_ozerk_is(durum="bitti", will_id="w2")
    check(sa.deneyim_id not in _acik_ids(), "its end closes the experience beyond the ring")


def olcum_once():
    """Review b6: the opening measurement is taken before the executor relieves boredom."""
    life.reset_for_tests(str(TMP / "life_olcum.json"))
    _guard()
    hal = {"sik": 0.8}

    def yap(secim):
        hal["sik"] = 0.2   # e.g. roam's own `engaged` relief
        return A.Sonuc("basladi", "gezindi")
    _fresh(_opt("hobi:gezinmek", "beden", ("x",), etkinlik="gezinmek", yap=yap))
    with _Rec(), patch.object(A, "_olc", lambda: (hal["sik"], 0.0, 0.0)):
        A.yurut(A.karar(_durum=_durum(olaylar=("x",))))
        acik = A.acik_deneyimler()
    check(len(acik) == 1 and acik[0]["sikilma"] == 0.8, f"opening boredom is the pre-executor value ({acik})")


def amac_baglantisi():
    """Review b7: the experience carries the goal the option served (`life.note_done(amac_id=...)`)."""
    life.reset_for_tests(str(TMP / "life_amac.json"))
    _guard()
    bil = (A.Bilesen("istek", 0.8, "gerekli", ""), A.Bilesen("amac", 0.7, "katki", "bir amacına yarıyordu"))
    amaclar = ({"id": "w9", "ilgili": ["resim"], "guc": 0.7}, {"id": "w8", "ilgili": ["muzik"], "guc": 0.9})
    _fresh(_opt("hobi:resim", "beden", ("x",), etkinlik="resim", bilesenler=bil))
    with _Rec():
        s = A.karar(_durum=_durum(olaylar=("x",), amaclar=amaclar))
        A.yurut(s)
    rec = next(e for e in life.open_experiences() if e["id"] == s.deneyim_id)
    check(s.amac_id == "w9" and rec["amac_id"] == "w9", f"goal id reaches the life store ({rec['amac_id']!r})")
    _fresh(_opt("hobi:resim", "beden", ("x",), etkinlik="resim"))
    with _Rec():
        s = A.karar(_durum=_durum(olaylar=("x",), amaclar=amaclar))
    check(s.amac_id == "", "no goal component → no goal link")
    _fresh(_opt("hobi:resim", "beden", ("x",), etkinlik="resim", amac_id="w7"))
    with _Rec():
        s = A.karar(_durum=_durum(olaylar=("x",)))
    check(s.amac_id == "w7", "advertiser-given goal id wins")


def yeniden_secim_zari():
    """Review b13: the re-choice uses the decision's own rng, not the module-global one."""
    class _Yasak:
        def __getattr__(self, ad):
            raise AssertionError("global _RNG used")
    _fresh(_opt("A", x=1.0, yap=_ok("engellendi")), _opt("B", x=0.95), _opt("C", x=0.95))
    with _Rec(), patch.object(A, "_RNG", _Yasak()):
        zar = random.Random(5)
        s = A.karar(_durum=_durum(olaylar=("x",)), rng=zar)
        while s.secenek.ad != "A":
            s = A.karar(_durum=_durum(olaylar=("x",)), rng=zar)
        son, out = A.yurut_secim(s)
    check(son.secenek.ad in ("B", "C") and out.durum == "yapildi", "re-choice ran on the passed rng")


def durum_duman():
    from core.mind import initiative

    initiative.reset_for_tests(load=False)
    _guard()
    d = A.durum_al(olgun=("seslenme",), olaylar=("x",), kaynak="tick", now=5000.0)
    check(isinstance(d, A.Durum) and d.olgun == frozenset({"seslenme"}) and d.kaynak == "tick", "live snapshot")
    check(set(d.alicilik) <= {"yorum", "seslenme", "ic_ses", "anlatim", "kiskanclik", "oneri", "haber"},
          "speech receptivities (+ haber, step 5 MM5)")
    check(isinstance(d.ozerklik, bool) and d.gorev_motoru == d.ozerklik, "hand gate from autonomy.enabled (D2)")
    _guard()


def life_view_yayinsiz():
    from core import bus

    n = []
    with patch.object(bus, "publish", lambda *a, **k: n.append(a) or 0):
        life.view("boşta")
    check(not n, "life.view publishes nothing")


# ---------------------------------------------------------------- source audits
def kaynak_denetimi():
    from core.mind import initiative

    src = (ROOT / "core" / "mind" / "arbiter.py").read_text(encoding="utf-8")
    for bad in ("per_hour", "cooldown", "min_gap", "MAX_", "sleep(", ".hour", "interval"):
        check(bad not in src, f"arbiter.py has no {bad!r}")
    imp = re.compile(r"(?:from|import)\s+core\.(?:redline|task_engine)|from\s+core\s+import\s+[^\n]*\b(?:redline|task_engine)\b")
    check(not imp.search(src), "arbiter imports neither core.redline nor core.task_engine")
    for fn in (initiative.satisfy, initiative.pass_over, initiative.perform, initiative.lucy_audible):
        s = inspect.getsource(fn)
        for bad in ("per_hour", "cooldown", "min_gap", "MAX_", "sleep(", ".hour", "interval"):
            check(bad not in s, f"initiative.{fn.__name__} has no {bad!r}")
    # Only urges provides `onem`; nobody else reads or adjusts it at runtime (Eray's wishes act via receptivity).
    pat = re.compile(r"""["']yasam["']\s*\]\s*(?:\[\s*["']onem["']|\.get\(\s*["']onem["'])""")
    for base in ("core", "soul"):
        for f in (ROOT / base).rglob("*.py"):
            if f.name in ("urges.py", "arbiter.py"):
                continue
            check(not pat.search(f.read_text(encoding="utf-8", errors="replace")), f"{f.name} does not read onem")


# ---------------------------------------------------------------- Y1.5 contract patch (vision audit P4)
def y15_ifade_kapisi():
    yuz = _opt("ifade:goz_kirp", "ifade", ("x",))
    _fresh(yuz, _hic(0.01))
    with _Rec():
        s = A.karar(_durum=_durum(olaylar=("x",)))
    check(s is not None and s.secenek.ad == "ifade:goz_kirp", "present: expression may be chosen")
    for kw in ({"varlik": "away"}, {"varlik": "idle"}, {"eray_etkinlik": "görüşme"}):
        _fresh(yuz, _hic(0.01))
        with _Rec():
            s = A.karar(_durum=_durum(olaylar=("x",), **kw))
        check(s is not None and s.secenek.ad == "hic", f"ifade gated ({kw}): {s.secenek.ad if s else None}")


def y15_durum_alanlari():
    from core.mind import initiative

    d = _durum()
    check(d.beden_yorgunlugu == 0.0 and d.an_gucu == 0.0 and d.eray_tonlari == (), "new Durum fields default")
    initiative.reset_for_tests(load=False)
    _guard()
    got = []
    real = initiative.receptivity

    def rec(intent, ctx=None, **kw):
        got.append(kw)
        return real(intent, ctx, **kw)
    with patch.object(initiative, "receptivity", rec), patch.object(A, "_eray_tonu", lambda *_a: "şakacı, yorgun / şakacı"):
        d = A.durum_al(olgun=("yorum",), kaynak="kapi:watch", now=5000.0, an_gucu=0.8)
        check(d.an_gucu == 0.8 and got and all(k.get("an_gucu") == 0.8 for k in got), f"an_gucu passed: {got}")
        check(d.eray_tonlari == ("şakacı", "yorgun") and d.eray_tonu.startswith("şakacı"), f"tone labels {d.eray_tonlari}")
        got.clear()
        d = A.durum_al(olgun=("yorum",), now=5000.0)
        check(got and all("an_gucu" not in k for k in got), "no an_gucu → old 2-arg call (monkeypatch-safe)")
    check(d.beden_yorgunlugu == 0.0 and d.yorgunluk == float(d.duygu.get("speech_fatigue", 0.0)),
          "body fatigue separate from speech fatigue (0 until C5 motion exists)")
    with patch.object(initiative, "invite_receptivity", lambda ctx=None: 0.77),             patch.object(initiative, "body_receptivity", lambda k, ctx=None: 0.01):
        check(A.durum_al(olgun=("hareket",), kaynak="davet:hareket", now=5000.0).beden_alicilik == 0.77,
              "davet source reads invite receptivity")
        check(A.durum_al(olgun=("hareket",), kaynak="tick", now=5000.0).beden_alicilik == 0.01, "tick reads body")
    _guard()


def y15_yayin_deneyim_id():
    from core import bus

    life.reset_for_tests(str(TMP / "life_y15.json"))
    _guard()
    got = []
    unsub = bus.subscribe(bus.YASAM_KARAR, lambda **p: got.append(p), module="arbiter_test")
    try:
        _fresh(_opt("hobi:resim", "ic", ("x",), etkinlik="resim"))
        with _Rec():
            s = A.karar(_durum=_durum(olaylar=("x",)))
            A.yurut(s)
    finally:
        unsub()
    check(len(got) == 1 and got[0].get("deneyim_id") == s.deneyim_id and s.deneyim_id, f"deneyim_id emitted: {got}")
    check(got[0].get("secim_id") == s.id, "secim_id emitted")


def y15_bitti_yansima():
    life.reset_for_tests(str(TMP / "life_y15b.json"))
    _guard()
    for tur, yansitir, beklenen in (("beden", None, False), ("ifade", None, False), ("ic", None, True),
                                    ("beden", True, True), ("ic", False, False)):
        _fresh(_opt(f"hobi:{tur}", tur, ("x",), etkinlik=f"e_{tur}", surer=True, yap=_ok("basladi"),
                    yansitir=yansitir))
        seen = []
        with _Rec(), patch.object(A, "_yansima", lambda sinir: seen.append(sinir)):
            s = A.karar(_durum=_durum(olaylar=("x",)))
            A.yurut(s)
            A.bitti(s.id)
            # late finish (arbiter already moved on): resolved through the ring record
            A.bitti(s.id)
        check(bool(seen) == beklenen, f"bitti reflection {tur}/{yansitir}: {seen}")


def main():
    kapilar_zemin()
    kapilar_olgun()
    kapilar_el()
    kapilar_beden()
    yurutucusuz_yok()
    hic_her_zaman()
    saat_tetik_degil()
    bant_ve_en_iyi()
    katki_ceza_degil()
    surdurme()
    ikinci_engel()
    tek_ucus()
    kapi_mesgul_yurutme()
    kilit_disi_cagri()
    yurutucu_istisnasi()
    tatmin_ve_kismi()
    engellendi_harcamaz()
    bos_kismi()
    yeniden_secim()
    reklamci_istisnasi()
    neden_sayisiz()
    prompt_soz_kanitla()
    bayrak_kapali()
    olay_kuyrugu()
    olay_yayini()
    deneyimler()
    devralma()
    surer_erken_bitis()
    surer_devam()
    surer_halka_disi()
    olcum_once()
    amac_baglantisi()
    yeniden_secim_zari()
    durum_duman()
    life_view_yayinsiz()
    kaynak_denetimi()
    y15_ifade_kapisi()
    y15_durum_alanlari()
    y15_yayin_deneyim_id()
    y15_bitti_yansima()
    _guard()
    print(f"ARBITER TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
