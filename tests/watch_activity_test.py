"""Watching together (C4, ADR-051; one mind ADR-065): her life loop's `izle` starts it (`watch_activity.basla`).

Availability (meeting / Omni pause / away / vision off / Eray not watching or playing), more looks while watching,
real looks are the only evidence, ends when the activity changes / privacy / no look within the curiosity urge's
lifetime (the tick wakes her loop with the end), talking to Lucy does not end it, and the watched window's place
(rect + monitor, never a title) is single-writer state. No network; every store under a temp dir (or abort).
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
    """Start watching the way her decision does (`self_act._izle` -> `basla`)."""
    return W.basla(activity, now=time.time() if now is None else now)


# ---------------------------------------------------------------- tests
def t_uygunluk():
    fresh()
    with _World():
        check(not W.basla("görüşme")[0] and not W.basla("diğer")[0], "only while Eray watches / plays")
        ok, why = W.basla("oyun")
        check(ok and W.aktif()["baglam"] == "oyun" and W.aktif()["bakis"] == 0, f"starts in a game: {why}")
        check(not W.basla("oyun")[0], "already watching: no second start")
    fresh()
    with patch("core.presence.is_away", return_value=True):
        check(not W.basla("izliyor")[0], "away -> unavailable")
    fresh()
    with _World():
        omni_watch._state["paused"] = "hassas pencere"
        check(not W.basla("izliyor")[0], "Omni paused -> unavailable")
        omni_watch._state.update(paused="", running=False)
        check(not W.basla("izliyor")[0], "Omni not running -> unavailable")
        omni_watch._state["running"] = True
        with patch.object(config, "get",
                          lambda k, dflt=None: False if k == "screen.vision_on_change" else _REAL_GET(k, dflt)):
            ok, why = W.basla("izliyor")
            check(not ok and "göremiyorsun" in why, f"vision off -> unavailable, said honestly: {why}")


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
        check(neden == "dikkati dağıldı" and W.aktif() is None, "no look within the urge's lifetime -> ends")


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
        check(W.izlenen() is None, "place cleared")


def t_mahremiyet_biter():
    fresh()
    with _World():
        t0 = time.time()
        _start("oyun", now=t0)
        W.note_look("looked", now=t0 + 1)
        omni_watch._state["paused"] = "toplantı"
        check(W.tick(_ctx("oyun"), t0 + 2) == "görüşme ya da mahremiyet" and W.aktif() is None,
              "Omni pause ends watching")


def t_tick_baglantisi():
    from core.mind import self_loop as SL

    fresh()
    with _World():
        _start("oyun")
        wakes = []
        with patch.object(I, "sense", lambda: _ctx("diğer")), patch.object(I, "_call", lambda *a: False), \
                patch.object(SL, "uyandir", lambda olay, ayrinti="", durtu="", now=None: wakes.append((olay, ayrinti))):
            I.tick()
        check(W.aktif() is None, "initiative tick ends watching when the activity changed")
        check(("etkinlik_bitti", "Eray'la birlikte izlemen bitti") in wakes, f"the end wakes her loop: {wakes}")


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
