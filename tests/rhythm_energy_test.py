"""Y1 Task 7 (ADR-058) — Eray's learned rhythm gently pulls Lucy's energy target (`soul/mood._ritim_hedef`).

No data / fuse off / read error -> exactly the base target. One-way dependency: mood reads life, life never imports mood.
Temp stores only; data isolation is fail-closed.
"""
import os
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="rhythm_energy_"))
os.environ.setdefault("JARVIS_LOG_DIR", str(TMP / "logs"))
os.environ["JARVIS_LIFE_FILE"] = str(TMP / "life.json")
os.environ["JARVIS_WILL_FILE"] = str(TMP / "will.json")
os.environ["JARVIS_RAPPORT_FILE"] = str(TMP / "rapport.json")

PASS = 0
DAY = 86400.0
BASE = time.mktime((2026, 11, 1, 0, 0, 0, 0, 0, -1))


def check(cond, msg):
    global PASS
    assert cond, msg
    PASS += 1


def _at(day, hour):
    return time.mktime((2026, 11, 1 + day, int(hour), 0, 0, 0, 0, -1))


def _setup():
    from core.mind import life
    from soul import mood

    mood.MOOD_PATH = TMP / "mood.json"
    if TMP.resolve() not in Path(life.STORE).resolve().parents or TMP.resolve() not in mood.MOOD_PATH.resolve().parents:
        raise SystemExit("ABORT: stores not under temp dir")
    life.reset_for_tests(str(TMP / f"life_{time.perf_counter_ns()}.json"))
    if TMP.resolve() not in Path(life.STORE).resolve().parents:
        raise SystemExit("ABORT: life.STORE not under temp dir")
    return life, mood


def _calendar(life, days):
    """Eray plays in the evening (20-24), idle in the morning (8-12), `days` days; ends at day `days` 00:00."""
    for d in range(days):
        life.note_eray_state("boşta", now=_at(d, 8))
        life.note_eray_state("oyun", now=_at(d, 20))
        life.note_eray_state("yok", now=_at(d + 1, 0))


def veri_yok_birebir():
    life, mood = _setup()
    seq = []
    for patched in (False, True):
        life.reset_for_tests(str(TMP / f"empty_{patched}.json"))
        mood.MOOD_PATH = TMP / f"mood_{patched}.json"
        mood.reset()
        out = []
        t = [BASE]

        def clock():
            return t[0]

        ctx = patch.object(mood, "_ritim_hedef", lambda taban, now: taban) if patched else patch.object(mood, "_ritim_hedef", mood._ritim_hedef)
        with patch("time.time", clock), ctx:
            for _ in range(24):
                t[0] += 300.0
                data = {"last_ts": t[0] - 300.0, "eray_ts": t[0] - 300.0, "axes": {"energy": 0.6}}
                mood._decay(data, eray=False)
                out.append(data["axes"]["energy"])
        seq.append(out)
    check(all(abs(a - b) < 1e-12 for a, b in zip(*seq)), "empty life: energy identical to base-target twin")
    life, mood = _setup()
    check(mood._ritim_hedef(0.45, BASE) == 0.45, "empty life -> exactly taban")


def aksam_hevesli():
    life, mood = _setup()
    _calendar(life, 14)
    ev = mood._ritim_hedef(0.45, _at(14, 22))
    sab = mood._ritim_hedef(0.45, _at(14, 10))
    check(ev > sab, f"evening target {ev:.3f} > morning {sab:.3f}")
    check(0.0 <= sab <= 1.0 and 0.0 <= ev <= 1.0, "within [0,1]")


def guven_kademeli():
    life, mood = _setup()
    _calendar(life, 1)
    one = abs(mood._ritim_hedef(0.45, _at(1, 22)) - 0.45)
    life, mood = _setup()
    _calendar(life, 14)
    many = abs(mood._ritim_hedef(0.45, _at(14, 22)) - 0.45)
    check(0.0 < one < many, f"1 day effect {one:.4f} < 14 day effect {many:.4f}")


def yasam_kapali_taban():
    life, mood = _setup()
    _calendar(life, 14)
    from core import config

    real = config.get
    with patch.object(config, "get", lambda k, d=None: False if k == "yasam.v1" else real(k, d)):
        # 2026-12-15: the rhythm is part of her mood, not of her own-life loop; switching the loop off keeps it.
        check(mood._ritim_hedef(0.45, _at(14, 22)) > 0.45, "yasam.v1 off -> the evening rhythm still lifts the target")


def okuma_hatasi_yutulur():
    life, mood = _setup()
    _calendar(life, 14)
    with patch.object(life, "expected_liveliness", side_effect=RuntimeError("boom")):
        check(mood._ritim_hedef(0.45, _at(14, 22)) == 0.45, "life read error -> taban, no raise")


def kilit_tek_yon():
    src = (ROOT / "core" / "mind" / "life.py").read_text(encoding="utf-8")
    check("soul.mood" not in src and "from soul import mood" not in src and "import mood" not in src,
          "life.py does not import mood (one-way)")


if __name__ == "__main__":
    for fn in (veri_yok_birebir, aksam_hevesli, guven_kademeli, yasam_kapali_taban, okuma_hatasi_yutulur, kilit_tek_yon):
        fn()
    print(f"rhythm_energy_test OK ({PASS} checks)")
