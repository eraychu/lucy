"""Y1 Task 6 (ADR-058) — enjoyment and closing the experience.

`life.keyif` (pure math from evidence), the arbiter's open-experience tracking and its closings: a speech experience
closes on Eray's understood reaction (`soul/affect.appraise` with `tutum` → `arbiter.note_eray_reaction`, D13), as
unanswered when Lucy speaks again / the chat ends / Eray leaves, as cut off on a silence request
(`soul/self_control.apply_change`); an instant body/inner experience at the next decision; an ongoing own work on
`OZERK_IS bitti` (D3). Reflection boundaries call `life_review.maybe_review`. No network; measurements (boredom,
valence, playfulness) are patched; data isolation is fail-closed.
"""
import inspect
import os
import random
import sys
import tempfile
from pathlib import Path
from types import MappingProxyType, SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import config.settings  # noqa: E402,F401  (.env loads with override=True: env below is written AFTER it)

TMP = Path(tempfile.mkdtemp(prefix="life_keyif_test_"))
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
from core.mind import initiative, life, life_review  # noqa: E402
from soul import mood  # noqa: E402

P = {"egriler": {}, "onem": {"hic": 1.0}, "taban_bant": 0.15, "kararsizlik": 1.0, "keskinlik": 2.0,
     "momentum": 0.5}
_REAL_REVIEW = life_review.maybe_review
MEAS = {"sik": 0.5, "val": 0.1, "oyun": 0.2}
REVIEWS: list = []


def W() -> dict:
    return dict(life._y()["keyif"])


def _gorunum():
    return life.Gorunum(etkinlikler=(), sevgi=MappingProxyType({}), doyma=MappingProxyType({}),
                        aliskanlik=MappingProxyType({}))


def _durum(**kw):
    base = dict(now=1000.0, kaynak="tick", olgun=frozenset(), olaylar=(), ctx=None, duzey={}, alicilik={},
                beden_alicilik=1.0, zemin={"holder": "bos"}, varlik="present", duygu={"playful": 0.0}, sikilma=0.0,
                enerji=0.7, yorgunluk=0.0, eray_etkinlik="boşta", eray_tonu="", simdiki=None, yasam=_gorunum(),
                amaclar=(), ozerklik=True, gorev_motoru=True, bos_monitor=False, ses_caliyor=False)
    base.update(kw)
    base["olgun"] = frozenset(base["olgun"])
    return A.Durum(**base)


def _konus(intent="callout"):
    """Speech executor: the VoiceGate says the line and reports `spoke` before the executor returns (D4)."""
    def yap(secim):
        A.note_speech_outcome(intent, "spoke")
        return A.Sonuc("yapildi", "söylendi")
    return yap


def _takil():
    return A.Secenek(ad="hobi:erayla_ugrasmak", tur="soz", tetik=frozenset({"seslenme"}),
                     bilesenler=(A.Bilesen("istek", 1.0, "gerekli", "canın sıkıldı"),), etkinlik="erayla_ugrasmak",
                     kanal="seslenme", yap=_konus(), ipucu="Eray'la uğraşmak")


def _gez(durum="basladi"):
    return A.Secenek(ad="hobi:gezinmek", tur="beden", tetik=frozenset({"hareket"}),
                     bilesenler=(A.Bilesen("istek", 1.0, "gerekli", "kıpırdanmak istedin"),), etkinlik="gezinmek",
                     kanal="hareket", yap=lambda s: A.Sonuc(durum, "yürüyor"), ipucu="gezinmek")


def _hic():
    return A.Secenek(ad="hic", tur="hic", tetik=frozenset(), bilesenler=(A.Bilesen("huzur", 0.3, "gerekli", "rahat"),),
                     birlesim="veya", onem="hic", yap=lambda s: A.Sonuc("yapildi"), ipucu="hiçbir şey")


class _Env:
    """Patched measurements, urge API and reflection; fresh arbiter + life store per scenario."""

    def __init__(self, name):
        self.name = name

    def __enter__(self):
        life.reset_for_tests(str(TMP / f"life_{self.name}.json"))
        _guard()
        A.reset_for_tests()
        with A._LOCK:
            A._S.reklamcilar.clear()
        MEAS.update(sik=0.5, val=0.1, oyun=0.2)
        REVIEWS.clear()
        self._p = [
            patch.object(initiative, "satisfy", lambda k, pay: None),
            patch.object(initiative, "pass_over", lambda k: None),
            patch.object(initiative, "boredom", lambda now=None: MEAS["sik"]),
            patch.object(mood, "status", lambda: {"valence": MEAS["val"], "axes": {"playful": MEAS["oyun"]}}),
            patch.object(life_review, "maybe_review", lambda sinir, now=None: REVIEWS.append(sinir) or False),
            patch.object(A, "_yasam_p", lambda: P),
        ]
        for p in self._p:
            p.start()
        return self

    def __exit__(self, *a):
        for p in reversed(self._p):
            p.stop()


def _yap(*opts, **dk):
    with A._LOCK:
        A._S.reklamcilar.clear()
    A.register("test", lambda d: list(opts))
    s = A.karar(_durum=_durum(**dk), rng=random.Random(1))
    assert s is not None, "a decision was expected"
    return A.yurut_secim(s)


def _rec(did):
    life._load()
    return next(r for r in life._S["data"]["deneyimler"] if r["id"] == did)


def _tutum(*pairs):
    return [{"tur": t, "siddet": s} for t, s in pairs]


def _eray_der(*pairs, text="..."):
    from soul.affect import AffectEvent, appraise

    appraise(AffectEvent(kind="utterance", text=text, meta={"tutum": _tutum(*pairs)}))


# ---------------------------------------------------------------- pure math
def kanitsiz_none():
    with _Env("kanitsiz"):
        g = life.KeyifGirdisi(0.5, 0.5, 0.1, 0.1, 0.2, 0.2)
        check(life.keyif(g) is None, "unchanged input → None")
        once = life.sevgi("gezinmek")
        did = life.note_done("gezinmek", "boşta")
        check(life.note_outcome(did, life.keyif(g)), "closed")
        check(abs(life.sevgi("gezinmek") - once) < 1e-12, "no evidence: liking unchanged")
        check(_rec(did)["keyif"] is None, "stored without enjoyment")


def kirpma():
    with _Env("kirpma"):
        hi = life.keyif(life.KeyifGirdisi(1.0, 0.0, -1.0, 1.0, -1.0, 1.0, eray_arti=1.0, dogal_bitti=True))
        lo = life.keyif(life.KeyifGirdisi(0.0, 1.0, 1.0, -1.0, 1.0, -1.0, eray_eksi=1.0, kesildi=True,
                                          cevapsiz=True))
        check(hi == 1.0 and lo == -1.0, f"clipped exactly ({hi}, {lo})")
        w = W()
        k = life.keyif(life.KeyifGirdisi(0.8, 0.4, 0.0, 0.0, 0.0, 0.0))
        check(abs(k - w["sikilma"] * 0.4) < 1e-9, f"boredom term ({k})")
        k = life.keyif(life.KeyifGirdisi(0.5, 0.5, 0.0, 0.2, 0.0, 0.4))
        check(abs(k - w["duygu"] * 0.3) < 1e-9, f"emotion term = mean of Δvalence and Δplayful ({k})")


# ---------------------------------------------------------------- speech experiences
def takil_guldu():
    with _Env("guldu"):
        once = life.sevgi("erayla_ugrasmak")
        son, out = _yap(_takil(), olgun={"seslenme"})
        check(out.durum == "yapildi" and son.deneyim_id, "spoke: experience open")
        did = son.deneyim_id
        check(any(a["deneyim_id"] == did for a in A.acik_deneyimler()), "arbiter tracks it")
        MEAS["val"] = 0.2   # her joke lifted the mood a little
        _eray_der(("saka", 0.8), text="hahaha")
        initiative.note_user_chat()
        r = _rec(did)
        check(not r["acik"] and r["keyif"] is not None and r["keyif"] > 0, f"enjoyment > 0 ({r['keyif']})")
        check(life.sevgi("erayla_ugrasmak") > once, "liking rose")
        check(not A.acik_deneyimler(), "closed exactly once (no longer tracked)")


def takil_once_soz():
    """Eray's turn can arrive before Understanding finishes: the reaction still counts."""
    with _Env("once_soz"):
        son, _ = _yap(_takil(), olgun={"seslenme"})
        initiative.note_user_chat()
        check(_rec(son.deneyim_id)["acik"], "user turn alone does not close it")
        _eray_der(("sevgi", 0.7))
        check(_rec(son.deneyim_id)["keyif"] > 0, "reaction after the turn → enjoyment > 0")


def takil_terslendi():
    with _Env("terslendi"):
        once = life.sevgi("erayla_ugrasmak")
        son, _ = _yap(_takil(), olgun={"seslenme"})
        _eray_der(("hakaret", 0.9), text="...")
        r = _rec(son.deneyim_id)
        check(r["keyif"] is not None and r["keyif"] < 0, f"enjoyment < 0 ({r['keyif']})")
        check(life.sevgi("erayla_ugrasmak") < once, "liking fell")


def cevapsiz():
    with _Env("cevapsiz"):
        s1, _ = _yap(_takil(), olgun={"seslenme"})
        _yap(_hic(), olaylar=("duygu",))
        check(_rec(s1.deneyim_id)["acik"], "a non-speech decision does not close a speech experience (D13)")
        s2, _ = _yap(_takil(), olgun={"seslenme"})
        k = _rec(s1.deneyim_id)["keyif"]
        w = W()
        check(k is not None and k < 0 and abs(k) <= w["cevapsiz"] + 1e-9, f"unanswered: small minus ({k})")
        check(_rec(s2.deneyim_id)["acik"], "the new speech experience is open")


def iki_cevapsiz_tek_ceza():
    with _Env("iki_cevapsiz"):
        calls = []
        orig = life.note_outcome

        def say(did, k, kanit="", now=None):
            calls.append(did)
            return orig(did, k, kanit=kanit, now=now)
        with patch.object(life, "note_outcome", say):
            s1, _ = _yap(_takil(), olgun={"seslenme"})
            s2, _ = _yap(_takil(), olgun={"seslenme"})
            A.olay_bildir("sohbet_bitti")
            A._on_presence(new="away", old="present")
            A.olay_bildir("sohbet_bitti")
        w = W()
        k1, k2 = _rec(s1.deneyim_id)["keyif"], _rec(s2.deneyim_id)["keyif"]
        check(calls.count(s1.deneyim_id) == 1 and calls.count(s2.deneyim_id) == 1,
              f"each experience closed exactly once ({calls})")
        check(abs(k1 + w["cevapsiz"]) < 1e-9 and abs(k2 + w["cevapsiz"]) < 1e-9,
              f"penalty applied once per experience, not stacked ({k1}, {k2})")


def cevaplanmis_sinirda():
    """Eray answered (turn) but Understanding gave no reaction (spoke to someone else): not unanswered."""
    with _Env("cevaplanmis"):
        s1, _ = _yap(_takil(), olgun={"seslenme"})
        initiative.note_user_chat()
        A.olay_bildir("sohbet_bitti")
        r = _rec(s1.deneyim_id)
        check(not r["acik"] and r["keyif"] is None, f"answered, no evidence → closed without enjoyment ({r})")


def sus_kesti():
    from soul import self_control

    with _Env("sus"):
        son, _ = _yap(_takil(), olgun={"seslenme"})
        ch = SimpleNamespace(tur="sessizlik", siddet=0.9, kapsam="", gecerlilik="belirsiz", ayrinti="")
        self_control.apply_change(ch, "sus")
        k = _rec(son.deneyim_id)["keyif"]
        check(k is not None and k <= -W()["kesilme"] / 2.0, f"silenced: enjoyment ≤ −half kesilme ({k})")
        son, _ = _yap(_takil(), olgun={"seslenme"})
        self_control.apply_change(SimpleNamespace(tur="anlatim_kapat"), "anlatma artık")
        check(_rec(son.deneyim_id)["keyif"] <= -W()["kesilme"] / 2.0, "anlatim_kapat also cuts it")
        son, _ = _yap(_takil(), olgun={"seslenme"})
        self_control.apply_change(SimpleNamespace(tur="gezinebilirsin"), "gezinebilirsin")
        check(_rec(son.deneyim_id)["acik"], "other changes (roam invite) do not cut a speech experience")


def kelime_yolu_sayilmaz():
    """D13: the old word path (no `tutum`) never reaches the enjoyment."""
    from soul.affect import AffectEvent, appraise

    with _Env("kelime"):
        once = life.sevgi("erayla_ugrasmak")
        son, _ = _yap(_takil(), olgun={"seslenme"})
        appraise(AffectEvent(kind="utterance", text="hahaha çok komiksin şaka şaka"))
        mood.on_user_message("hahaha şaka yaptım", signals=None)
        a = next(x for x in A.acik_deneyimler() if x["deneyim_id"] == son.deneyim_id)
        check(a["eray_arti"] == 0.0 and a["eray_eksi"] == 0.0 and _rec(son.deneyim_id)["acik"],
              "word path: no reaction recorded, experience still open")
        check(abs(life.sevgi("erayla_ugrasmak") - once) < 1e-12, "liking unchanged")


def seslen_gez_sonra_saka():
    with _Env("seslen_gez"):
        once = life.sevgi("erayla_ugrasmak")
        s1, _ = _yap(_takil(), olgun={"seslenme"})
        s2, out = _yap(_gez(), olgun={"hareket"})
        check(out.durum == "basladi" and s2.deneyim_id, "roam started next tick")
        check(_rec(s1.deneyim_id)["acik"], "speech experience survives the body decision")
        _eray_der(("saka", 0.6))
        k = _rec(s1.deneyim_id)["keyif"]
        check(k is not None and k > 0 and life.sevgi("erayla_ugrasmak") > once, f"joke → enjoyment > 0 ({k})")
        check(_rec(s2.deneyim_id)["acik"], "Eray's reaction does not close the roam (not social speech)")


# ---------------------------------------------------------------- instant and ongoing experiences
def gez_sikilma_dustu():
    with _Env("gez"):
        once = life.sevgi("gezinmek")
        # The drop must be large: liking rises only when (keyif + 1) / 2 > prior (gezinmek 0.6 → keyif > 0.2), and the
        # sikilma weight drifts daily (±gunluk_kayma). 0.8 → 0.4 sat on that edge and flipped with the date.
        MEAS["sik"] = 0.95
        s1, _ = _yap(_gez(), olgun={"hareket"})
        check(_rec(s1.deneyim_id)["acik"], "instant experience open until the next decision")
        MEAS["sik"] = 0.1
        _yap(_hic(), olaylar=("duygu",))
        k = _rec(s1.deneyim_id)["keyif"]
        check(k is not None and k > 2.0 * once - 1.0, f"boredom 0.95 → 0.1: enjoyment above the prior's point ({k})")
        check(life.sevgi("gezinmek") > once, "liking rose")


def kendi_isi_bitti():
    from core import bus

    with _Env("kendi_isi"):
        isi = A.Secenek(ad="el:kendi_isi:w7", tur="el", tetik=frozenset({"kendi_isi"}),
                        bilesenler=(A.Bilesen("istek", 1.0, "gerekli", "aklına geldi"),), etkinlik="bir_sey_uretmek",
                        surer=True, yap=lambda s: A.Sonuc("basladi", "görev g1"), ipucu="kendi işi")
        son, out = _yap(isi, olaylar=("kendi_isi",), varlik="away")
        check(out.durum == "basladi" and A.simdiki() is son and son.deneyim_id, "ongoing own work, experience open")
        bus.publish(bus.OZERK_IS, v=1, durum="suruyor", gorev="g1", is_id="", will_id="w7", hedef="", sonuc="",
                    varlik="away")
        check(_rec(son.deneyim_id)["acik"], "non-final OZERK_IS leaves it open")
        bus.publish(bus.OZERK_IS, v=1, durum="bitti", gorev="g1", is_id="", will_id="w7", hedef="", sonuc="tamam",
                    varlik="away")
        k = _rec(son.deneyim_id)["keyif"]
        check(A.simdiki() is None, "OZERK_IS bitti ends the ongoing option (D3)")
        check(k is not None and abs(k - W()["dogal_bitis"]) < 1e-9, f"natural end: small plus ({k})")
        check("etkinlik_bitti" in REVIEWS, "ongoing end is a reflection boundary")
        check("etkinlik_bitti" in A.bekleyen_olaylar(), "end queued as an event")
        # The arbiter let go of it first (another ongoing choice): the later end is not natural.
        son, _ = _yap(isi, olaylar=("kendi_isi",), varlik="away")
        diger = A.Secenek(ad="hobi:bir_konuyu_kurcalamak", tur="ic", tetik=frozenset({"x"}),
                          bilesenler=(A.Bilesen("istek", 1.0, "gerekli", "merak"),), etkinlik="bir_konuyu_kurcalamak",
                          surer=True, yap=lambda s: A.Sonuc("basladi"), ipucu="kurcalamak")
        _yap(diger, olaylar=("x",), simdiki=son)
        bus.publish(bus.OZERK_IS, v=1, durum="bitti", gorev="g1", is_id="", will_id="w7", hedef="", sonuc="durdu",
                    varlik="away")
        r = _rec(son.deneyim_id)
        check(not r["acik"] and r["keyif"] is None, f"let go by the arbiter: closed, no invented enjoyment ({r})")
        bus.publish(bus.OZERK_IS, v=1, durum="bitti", gorev="g9", is_id="", will_id="baska", hedef="", sonuc="",
                    varlik="present")   # Eray-accepted work (not an arbiter choice): nothing to close


def acik_bitti_elle():
    """Explicit keyif keeps the Task 3 contract; omitted keyif is computed from evidence."""
    with _Env("elle"):
        isi = A.Secenek(ad="hobi:resim", tur="ic", tetik=frozenset({"x"}),
                        bilesenler=(A.Bilesen("istek", 1.0, "gerekli", "canın istedi"),), etkinlik="bir_sey_uretmek",
                        surer=True, yap=lambda s: A.Sonuc("basladi"), ipucu="resim")
        son, _ = _yap(isi, olaylar=("x",))
        A.bitti(son.id, keyif=0.5, kanit="bitti")
        check(abs(_rec(son.deneyim_id)["keyif"] - 0.5) < 1e-12 and not A.acik_deneyimler(), "explicit keyif")


# ---------------------------------------------------------------- reflection boundaries
def yansima_sinirlari():
    with _Env("yansima"):
        for _ in range(50):
            initiative.note_user_chat()
            A.note_user_turn()
        check(REVIEWS == [], f"no reflection per turn ({REVIEWS})")
        A.olay_bildir("sohbet_bitti")
        A._on_presence(new="away", old="present")
        A._on_presence(new="present", old="away")
        check(REVIEWS == ["sohbet_bitti", "varlik_yok"], f"chat end and away are boundaries ({REVIEWS})")


def yansima_arka_planda():
    """The real maybe_review: no input → no thread, no call (fuse/thread are life_review's)."""
    from core import llm_gateway

    with _Env("arka"):
        n = []
        with patch.object(life_review, "maybe_review", _REAL_REVIEW), \
                patch.object(llm_gateway, "create", lambda *a, **k: n.append(1)):
            A.olay_bildir("sohbet_bitti")
            life_review.bekle(5)
        check(n == [], "no input → no model call")


# ---------------------------------------------------------------- source audit
def kaynak_denetimi():
    from soul import self_control
    import soul.affect as affect

    check(not inspect.signature(A.note_silenced).parameters, "note_silenced takes no text")
    import ast
    import textwrap

    adlar = set()
    for fn in (A.note_silenced, self_control._deneyimi_kes, A._kapat, A._al):
        for n in ast.walk(ast.parse(textwrap.dedent(inspect.getsource(fn)))):
            if isinstance(n, ast.Name):
                adlar.add(n.id)
            elif isinstance(n, ast.Attribute):
                adlar.add(n.attr)
            elif isinstance(n, ast.arg):
                adlar.add(n.arg)
    for bad in ("utterance", "text", "metin", "why", "change"):
        check(bad not in adlar, f"silence path does not touch {bad!r}")
    check("arbiter.note_silenced()" in inspect.getsource(self_control._deneyimi_kes), "called with no arguments")
    ap = inspect.getsource(affect.appraise)
    check(ap.index('"tutum" not in event.meta') < ap.index("_eray_tepkisi"), "reaction only on the Understanding path")
    asrc = (ROOT / "core" / "mind" / "arbiter.py").read_text(encoding="utf-8")
    for bad in ("per_hour", "cooldown", "min_gap", "MAX_", "sleep(", ".hour", "interval"):
        check(bad not in asrc, f"arbiter.py has no {bad!r}")
    check("AFFECT_CHANGED, _on_affect" in asrc and "note_eray_reaction" not in inspect.getsource(A._on_affect),
          "bus AFFECT_CHANGED kinds are not mapped to enjoyment (D13)")
    check("_invite_roam" not in inspect.getsource(self_control._deneyimi_kes), "_invite_roam untouched")


def main():
    kanitsiz_none()
    kirpma()
    takil_guldu()
    takil_once_soz()
    takil_terslendi()
    cevapsiz()
    iki_cevapsiz_tek_ceza()
    cevaplanmis_sinirda()
    sus_kesti()
    kelime_yolu_sayilmaz()
    seslen_gez_sonra_saka()
    gez_sikilma_dustu()
    kendi_isi_bitti()
    acik_bitti_elle()
    yansima_sinirlari()
    yansima_arka_planda()
    kaynak_denetimi()
    _guard()
    print(f"LIFE KEYIF TESTI GECTI ({PASS} kontrol)")


if __name__ == "__main__":
    main()
