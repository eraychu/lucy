"""C4 Task 4c (ADR-051) - peak-moment receptivity for watch speech via a ContextVar moment. No network; seeded."""
import os
import sys
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("JARVIS_LOG_DIR", tempfile.mkdtemp(prefix="jarvis_test_logs_"))
TMP = Path(tempfile.mkdtemp(prefix="watch_peak_"))
import config.settings  # noqa: E402,F401  (.env loads with override=True: the env below is written AFTER it)

os.environ["JARVIS_RAPPORT_FILE"] = str(TMP / "rapport.json")
os.environ["JARVIS_LIFE_FILE"] = str(TMP / "life.json")
os.environ["JARVIS_WILL_FILE"] = str(TMP / "will.json")
os.environ["JARVIS_COMMITMENTS_FILE"] = str(TMP / "commitments.json")

from core import watch_react as WR  # noqa: E402
from core.mind import arbiter, initiative, rapport, urges  # noqa: E402

if TMP.resolve() not in Path(rapport.STORE).resolve().parents:
    raise SystemExit(f"ABORT: rapport store not under temp dir: {rapport.STORE}")

PASS = 0
GAME = initiative.Context(activity="oyun", since_chat=1e9)


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def fresh():
    urges.reset_for_tests()   # reset clears the seed: seed AFTER it (else the daily drift makes this date-dependent)
    urges.set_seed_for_tests("watch_peak")
    initiative.reset_for_tests()
    rapport.reset_for_tests()


def _rec(intent="watch", an=None):
    with patch("core.presence.audible_ok", return_value=(True, "")):
        return initiative.receptivity(intent, GAME, an_gucu=an) if an is not None else initiative.receptivity(intent, GAME)


def t_siradan_oyun_sessiz():
    fresh()
    base = _rec()
    check(base < 0.02, f"ordinary game is nearly deaf: {base}")
    check(_rec(an=0.2) < base + 0.1, "weak moment ~ base (peak >= 0.5 below; 0.05 sat on the daily-drift edge)")
    check(_rec(an=0.0) == base, "an=0 is the old path")


def t_tepe_an():
    fresh()
    check(_rec(an=1.0) >= 0.5, f"peak moment is heard: {_rec(an=1.0)}")
    check(_rec(an=0.9) > _rec(an=0.5) > _rec(an=0.2), "monotonic in strength")


def t_rica_once():
    fresh()
    free = _rec(an=1.0)
    rapport.accept("yorum", "azalt", "test", gecerlilik="kalici")
    sus = _rec(an=1.0)
    # the request scales receptivity by (1 - restraint) exactly as for any speech: the peak does not bypass it
    check(sus < 0.3 * free, f"'sus' request still cuts the peak: {sus} vs {free}")


def t_diger_kanallar_ayni():
    fresh()
    for intent in ("callout", "inner_monologue"):
        check(_rec(intent) == _rec(intent, an=1.0), f"{intent} ignores the moment")
    with patch("core.presence.audible_ok", return_value=(True, "")):
        check(initiative.receptivity("watch", initiative.Context(activity="görüşme"), an_gucu=1.0) == 0.0,
              "meeting stays 0 even at peak")


def t_odakli_iste_tepe_yok():
    fresh()
    work = initiative.Context(activity="odaklı_iş", since_chat=1e9)
    with patch("core.presence.audible_ok", return_value=(True, "")):
        base = initiative.receptivity("watch", work)
        peak = initiative.receptivity("watch", work, an_gucu=1.0)
        watching = initiative.receptivity("watch", initiative.Context(activity="izliyor", since_chat=1e9), an_gucu=1.0)
    check(abs(peak - base) < 1e-12, f"focused work: peak stays at base ({peak} vs {base})")
    check(watching >= 0.5, f"watching together still opens at a peak: {watching}")


def t_baglam_degiskeni():
    fresh()
    check(initiative._WATCH_MOMENT.get() == 0.0, "default 0")
    with initiative.watch_moment(0.9):
        check(initiative._WATCH_MOMENT.get() == 0.9, "set inside")
        with initiative.watch_moment(float("nan")):
            check(initiative._WATCH_MOMENT.get() == 0.0, "garbage -> 0")
        check(initiative._WATCH_MOMENT.get() == 0.9, "inner reset restores outer")
    check(initiative._WATCH_MOMENT.get() == 0.0, "reset after the block")
    try:
        with initiative.watch_moment(1.0):
            raise RuntimeError("boom")
    except RuntimeError:
        pass
    check(initiative._WATCH_MOMENT.get() == 0.0, "reset even on error")
    seen = []
    with initiative.watch_moment(1.0):
        t = threading.Thread(target=lambda: seen.append(initiative._WATCH_MOMENT.get()))
        t.start()
        t.join()
    check(seen == [0.0], "a fresh thread does not inherit the moment")


def _gate_seen(an_for_other=None):
    """Run `_allows_speech` for an intent and capture the an_gucu that reaches receptivity."""
    got = {}

    def fake_rec(intent, ctx=None, an_gucu=0.0):
        got[intent] = an_gucu
        return 0.0

    with patch.object(initiative, "receptivity", fake_rec), patch.object(initiative, "_soz_kapisi", return_value=""), \
            patch.object(initiative, "_yasam_acik", return_value=True), \
            patch.object(urges, "level", return_value=1.0):
        for intent in ("watch", "callout"):
            initiative.allows_speech(intent, GAME)
    return got


def t_kapida_an_gucu_gecer():
    fresh()
    check(_gate_seen() == {"watch": 0.0, "callout": 0.0}, "no moment -> 0 everywhere")
    with initiative.watch_moment(0.8):
        got = _gate_seen()
    check(got["watch"] == 0.8, f"watch sees the moment: {got}")
    check(got["callout"] == 0.0, f"other speech cannot steal the peak: {got}")
    check(_gate_seen()["watch"] == 0.0, "no stale peak after the block")


def t_kapida_hakem_an_gucu():
    fresh()
    calls = []

    def fake_karar(*a, **k):
        calls.append(k.get("an_gucu"))
        return None

    with patch.object(arbiter, "karar", fake_karar):
        initiative._kapida_karar("watch", "yorum", GAME, 0.7)
        initiative._kapida_karar("watch", "yorum", GAME)
    check(calls == [0.7, None], f"arbiter gets an_gucu only when there is a moment: {calls}")


def t_watch_react_kurar_ve_geri_alir():
    fresh()
    seen = []

    def fake_say(intent, context, scene, diff, sv, note_unspoken=True, felt=None):
        seen.append(initiative._WATCH_MOMENT.get())
        return None

    with patch.object(WR, "_say_and_note", fake_say), patch.object(WR, "is_chat_active", return_value=False), \
            patch.object(WR, "_busy", return_value=False), patch.object(WR, "has_handler", return_value=True), \
            patch.object(WR, "_cfg", lambda k, d=None: d):
        WR._react_live("yeni sahne bir", "", 0.5, "", "", False, None, 0.9)
        WR._react_live("yeni sahne iki", "", 0.5, "", "", False, None, None)
        WR._react_live("yeni sahne üç", "", 0.1, "", "", True, None, None)
    check(abs(seen[0] - 0.9) < 1e-9, f"omni interest carried: {seen}")
    check(abs(seen[1] - 0.25) < 1e-9, f"diff^2 carried: {seen}")
    check(seen[2] == 1.0, f"spike is full: {seen}")
    check(initiative._WATCH_MOMENT.get() == 0.0, "reset after the reaction")


def main():
    t0 = time.time()
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn()
    print(f"watch_peak_test: {PASS} checks passed ({time.time() - t0:.1f}s)")


if __name__ == "__main__":
    main()
