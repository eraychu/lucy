"""C4 Task 4a (ADR-051) — `izle` verb: watching Eray's screen as a loved activity.

Availability (meeting / Omni pause / away / vision off), not starved while gaming (`idle_sec=0`), more looks while
watching, real looks are the only evidence (zero looks -> "kanıt kayboldu", no learning), ends when the activity
changes, decided at the look moment before the look spends curiosity, and the watched window's place (rect + monitor,
never a title) is single-writer state. No network; every store under a temp dir (or abort).
"""
import os
import random
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import config.settings  # noqa: E402,F401  (.env loads with override=True: env below is written AFTER it)

TMP = Path(tempfile.mkdtemp(prefix="watch_activity_"))
os.environ.setdefault("JARVIS_LOG_DIR", str(TMP / "logs"))
for _k, _n in (("JARVIS_LIFE_FILE", "life.json"), ("JARVIS_WILL_FILE", "will.json"),
               ("JARVIS_RAPPORT_FILE", "rapport.json"), ("JARVIS_COMMITMENTS_FILE", "commitments.json"),
               ("JARVIS_ABSENCE_FILE", "absence.json"), ("JARVIS_ACTIVITY_FILE", "activity.json"),
               ("JARVIS_LUCY_STATE_FILE", "lucy_state.json")):
    os.environ[_k] = str(TMP / _n)
os.environ.pop("JARVIS_YASAM_V1", None)

from core import config  # noqa: E402
from core.mind import advertisers as AD  # noqa: E402
from core.mind import arbiter as A  # noqa: E402
from core.mind import initiative as I  # noqa: E402
from core.mind import life, rapport, urges as U, will  # noqa: E402
from perception import attention, omni_watch, watch_activity as W  # noqa: E402
from soul import mood  # noqa: E402

PASS = 0
_REAL_GET = config.get


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def _under(p) -> bool:
    return TMP.resolve() in Path(p).resolve().parents


def fresh(seed="izle"):
    I.reset_for_tests()
    U.reset_for_tests()
    U.set_seed_for_tests(seed)
    U._RNG.seed(f"u:{seed}")
    A.reset_for_tests()
    A._RNG.seed(f"a:{seed}")
    AD.reset_for_tests()
    W.reset_for_tests()
    life.reset_for_tests(str(TMP / f"life_{seed}.json"))
    will.reset_for_tests(str(TMP / f"will_{seed}.json"))
    rapport.reset_for_tests(str(TMP / f"rapport_{seed}.json"))
    mood.flush()
    mood.MOOD_PATH = TMP / f"mood_{seed}.json"
    mood.reset()
    with attention._LOCK:
        attention._state.update(alisma=0.0, alisma_t=0.0, alisma_pv=None, busy=False)
    omni_watch._state.update(running=True, paused="")
    for name, p in (("life", life.STORE), ("will", will.STORE), ("rapport", rapport.STORE), ("mood", mood.MOOD_PATH)):
        if not _under(p):
            raise SystemExit(f"ABORT: {name} store not under temp dir: {p}")


def _only(*names):
    """Arbiter with the built-in verbs + `izle`, and only the given advertisers."""
    I._hakem_hazir()
    for ad in list(A.reklamcilar()):
        if ad not in names:
            A.unregister(ad)


def _ctx(activity="oyun", idle=0.0):
    return I.Context(activity=activity, title="x", idle_sec=idle, since_chat=1e9)


_YER = {"rect": (100, 50, 1380, 770), "monitor": "2. monitör"}


def _world():
    """Eray here and audible; Lucy silent; the media window's place is known."""
    return [patch("core.presence.audible_ok", return_value=(True, "")),
            patch("core.presence.is_away", return_value=False),
            patch.object(I, "_lucy_audible", lambda: False),
            patch.object(W, "_pencere_yeri", lambda: dict(_YER))]


class _World:
    def __enter__(self):
        self._p = _world()
        for p in self._p:
            p.start()
        return self

    def __exit__(self, *exc):
        for p in reversed(self._p):
            p.stop()


def _start(activity="oyun", now=None):
    """Start `izle` the real way: curiosity fired at the look moment, the arbiter weighs only catalog choices."""
    _only("katalog")
    U.feed("merak", 5.0)
    return I._merak_karari(_ctx(activity), time.time() if now is None else now)


def _deneyim():
    return [r for r in life._S["data"]["deneyimler"] if r.get("anahtar", "").endswith("izlemek")]


# ---------------------------------------------------------------- tests
def t_uygunluk():
    fresh()
    d = SimpleNamespace(varlik="present", eray_etkinlik="oyun")
    check(W._uygun(d), "baseline: available")
    check(not W._uygun(SimpleNamespace(varlik="present", eray_etkinlik="görüşme")), "meeting -> unavailable")
    check(not W._uygun(SimpleNamespace(varlik="away", eray_etkinlik="oyun")), "away -> unavailable")
    omni_watch._state["paused"] = "hassas pencere"
    check(not W._uygun(d), "Omni paused -> unavailable")
    omni_watch._state.update(paused="", running=False)
    check(not W._uygun(d), "Omni not running -> unavailable")
    omni_watch._state["running"] = True
    with patch.object(config, "get", lambda k, dflt=None: False if k == "screen.vision_on_change" else _REAL_GET(k, dflt)):
        check(not W._uygun(d), "vision_on_change off -> unavailable")


def t_kayit():
    fresh()
    I._hakem_hazir()
    f = AD.fiiller().get("izle")
    check(f is not None and f.tur == "ic" and f.surer and f.kanal == "merak", "izle registered as ongoing ic verb")
    check(f.sessizlik is False and f.tetik == frozenset({"etkinlik_degisti", "merak"}), "Y1.5 contract")


def t_oyunda_ac_kalmaz():
    fresh()
    with _World():
        _only("katalog")
        U.feed("merak", 5.0)
        d = A.durum_al((), ("merak",), "merak", _ctx("oyun", idle=0.0), time.time())
        opts = [s for s in AD._reklam_katalog(d) if s.etkinlik == "erayin_oyununu_izlemek"]
        check(len(opts) == 1, "izle advertised while gaming")
        names = {b.ad for b in opts[0].bilesenler}
        check("sessizlik" not in names and "yenilik" in names, "no quiet component; curiosity reason supplied")
        puan = A._puanla(opts[0], d, A._yasam_p())
        check(A._kapi(opts[0], d) and puan.skor > 0.0, f"active gaming does not starve izle ({puan.skor})")
        d2 = A.durum_al((), ("merak",), "merak", _ctx("diğer"), time.time())
        check(not [s for s in AD._reklam_katalog(d2) if s.etkinlik.endswith("izlemek")], "no izle outside context")


def t_bakista_karar():
    fresh()
    with _World():
        ad = _start("oyun")
        check(ad == "hobi:erayin_oyununu_izlemek", f"curiosity's look moment starts watching ({ad})")
        a = W.aktif()
        check(a is not None and a["baglam"] == "oyun" and a["bakis"] == 0, "running, no evidence yet")
        cur = A.simdiki()
        check(cur is not None and cur.secenek.ad == ad, "arbiter holds izle as the ongoing activity")
        check(U.level("merak") > 0.0, "the decision itself spends no curiosity (the look does)")
        kararlar = []
        with patch.object(A, "karar", lambda *a, **k: kararlar.append(1)):
            check(I._merak_karari(_ctx("oyun"), time.time()) == "", "already watching: no new decision")
            check(I._merak_karari(_ctx("diğer"), time.time()) == "", "no izle in this activity: no decision")
        check(not kararlar, "no empty arbiter rows")


def t_izlenen_yer():
    fresh()
    with _World():
        check(W.izlenen() is None, "no place while not watching")
        _start("izliyor")
        y = W.izlenen()
        check(y is not None and y["rect"] == _YER["rect"] and y["monitor"] == _YER["monitor"], "rect + monitor")
        check(set(y) == {"rect", "monitor", "at"}, "no title kept (D15)")
        y["rect"] = None
        check(W.izlenen()["rect"] == _YER["rect"], "readers get a copy (single writer)")
    # The real locator: media window -> its monitor and rect, never the title.
    W.reset_for_tests()
    snap = SimpleNamespace(media_window="Kedi videosu - YouTube - Opera",
                           monitors=(("ana monitör", "Kod"), ("2. monitör", "Kedi videosu - YouTube - Opera")))
    rect = SimpleNamespace(left=10, top=20, right=900, bottom=600)
    with patch("perception.screen_state.snapshot", lambda: snap), \
            patch("tools.window_state.list_windows", lambda: {7: "Kedi videosu - YouTube - Opera", 8: "Kod"}), \
            patch("body.pet_windows.get_window_rect", lambda h: rect if h == 7 else None):
        yer = W._pencere_yeri()
    check(yer == {"rect": (10, 20, 900, 600), "monitor": "2. monitör"}, f"locator ({yer})")
    with patch("perception.screen_state.snapshot", lambda: SimpleNamespace(media_window="", monitors=())):
        check(W._pencere_yeri() is None, "no media window -> no place")


def t_bakis_artar():
    fresh()
    with _World():
        ctx = _ctx("oyun")
        base = I.look_receptivity(ctx)
        _start("oyun")
        watching = I.look_receptivity(ctx)
        check(W.izleme_payi() > 0.0 and watching > base, f"watching opens looking ({base:.2f} -> {watching:.2f})")
        U.feed("merak", 1.0)
        n0 = sum(U.should_fire("merak", base, 1.0, rng=r) for r in [random.Random(1)] for _ in range(3000))
        n1 = sum(U.should_fire("merak", watching, 1.0, rng=r) for r in [random.Random(1)] for _ in range(3000))
        check(n1 > n0, f"more looks per minute while watching ({n0} -> {n1})")
        omni_watch._state["paused"] = "toplantı"
        check(I.look_receptivity(ctx) == 0.0, "privacy still zero while watching")


def t_kanitsiz_biter():
    fresh()
    with _World():
        t0 = time.time()
        _start("oyun", now=t0)
        tau = W._merak_tau()
        check(W.tick(_ctx("oyun"), t0 + tau * 0.5) == "", "within the urge's lifetime it keeps watching")
        neden = W.tick(_ctx("oyun"), t0 + tau + 1.0)
        check(neden == "dikkati dağıldı" and W.aktif() is None and A.simdiki() is None, "no look -> ends")
        rec = _deneyim()[-1]
        check(not rec["acik"] and rec["keyif"] is None, "zero looks: closed without learning")
        check("kanıt kayboldu" in rec["kapanis_kanit"], "evidence lost recorded")


def t_bakis_kanit():
    fresh()
    with _World():
        t0 = time.time()
        _start("oyun", now=t0)
        tau = W._merak_tau()
        W.note_look("failed", now=t0 + 10)
        W.note_look("skipped", now=t0 + 10)
        check(W.aktif()["bakis"] == 0, "failed / skipped looks are not evidence")
        W.note_look("looked", now=t0 + tau * 0.9)
        check(W.aktif()["bakis"] == 1, "a real look is evidence")
        check(W.tick(_ctx("oyun"), t0 + tau * 1.5) == "", "the last look keeps her watching")
        # attention's look worker reports the outcome
        attention._state["busy"] = True
        with patch.object(attention, "_look_window", lambda *a, **k: "looked"):
            attention._consider(time.time(), None, "Oyun", "pencere")
        check(W.aktif()["bakis"] == 2 and attention._state["busy"] is False, "attention feeds the evidence")


def t_etkinlik_degisince_biter():
    fresh()
    with _World():
        t0 = time.time()
        _start("izliyor", now=t0)
        W.note_look("looked", now=t0 + 5)
        neden = W.tick(_ctx("diğer"), t0 + 6)
        check(neden.startswith("Eray'ın etkinliği değişti") and W.aktif() is None, "activity changed -> ends")
        check(W.izlenen() is None and A.simdiki() is None, "place cleared, arbiter released")
        rec = _deneyim()[-1]
        check(not rec["acik"] and "etkinliği değişti" in rec["kapanis_kanit"], "closed on evidence")


def t_mahremiyet_biter():
    fresh()
    with _World():
        t0 = time.time()
        _start("oyun", now=t0)
        W.note_look("looked", now=t0 + 1)
        omni_watch._state["paused"] = "toplantı"
        check(W.tick(_ctx("oyun"), t0 + 2) == "görüşme ya da mahremiyet", "Omni pause ends watching")
        rec = _deneyim()[-1]
        check(not rec["acik"] and rec["keyif"] is None and rec["kapanis_kanit"] == "", "privacy: no learning, no text")


def t_baska_ise_gecti():
    fresh()
    with _World():
        _start("oyun")
        sec = A.simdiki()
        W._bitir(SimpleNamespace(id="baska"))
        check(W.aktif() is not None, "another choice's end does not stop watching")
        W._bitir(sec)
        check(W.aktif() is None, "arbiter moved on -> watching closes")
        check(not _deneyim()[-1]["acik"], "experience closed")


def t_tick_baglantisi():
    fresh()
    with _World():
        _start("oyun")
        with patch.object(I, "sense", lambda: _ctx("diğer")), patch.object(I, "_decide", lambda c, n: ("", "")), \
                patch.object(I, "_call", lambda *a: False):
            I.tick()
        check(W.aktif() is None, "initiative tick ends watching when the activity changed")


def t_allows_look_karar_once():
    """The look moment decides before the look spends curiosity (drift B3: `merak` never ripens in `_ripen`)."""
    fresh()
    with _World():
        _only("katalog")
        U.feed("merak", 50.0)
        seen = []
        real = I._merak_karari

        def spy(ctx, now):
            seen.append(U.level("merak", now=now))
            return real(ctx, now)

        with patch.object(I, "_merak_karari", spy):
            for i in range(600):
                if I.allows_look(_ctx("oyun"), time.time() + i)[0]:
                    break
        check(seen and seen[0] > 0.0, "decision sees the curiosity that fired")
        check(W.aktif() is not None, "watching started from the look moment")


def t_lucy_ile_konusmak_izlemeyi_bitirmez():
    """stab1 (E1 01:17–01:21): Eray videoyu izlerken Lucy'ye konuşunca bağlam "lucy_ile" olur; ekrandaki iş hâlâ
    video (`initiative.work_activity`) → izleme sürer. Ekrandaki iş gerçekten değişince biter."""
    fresh()
    with _World():
        t0 = time.time()
        _start("izliyor", now=t0)
        W.note_look("looked", now=t0 + 5)
        with patch.object(I, "work_activity", lambda: "izliyor"):
            check(W.tick(_ctx("lucy_ile"), t0 + 6) == "" and W.aktif() is not None,
                  "talking to Lucy about the video keeps watching")
        with patch.object(I, "work_activity", lambda: "odaklı_iş"):
            neden = W.tick(_ctx("lucy_ile"), t0 + 7)
        check(neden.startswith("Eray'ın etkinliği değişti") and W.aktif() is None,
              "screen work changed during the chat -> ends")


def main():
    tests = [v for k, v in sorted(globals().items()) if k.startswith("t_") and callable(v)]
    for t in tests:
        t()
    W.reset_for_tests()
    print(f"watch_activity_test OK ({PASS} checks, {len(tests)} tests)")


if __name__ == "__main__":
    main()
