"""Offline simulation of "Aklına gelenler" (`core/mind/akil.py`): what a stretch of her own time would put in front of
her. No model call, no network, no tokens. The default pool is SYNTHETIC; `--real` reads her real stores (read-only) and
must be asked for explicitly.

    python tools/akil_sim.py                       # 17 hours, 12 looks/hour, synthetic pool
    python tools/akil_sim.py --looks-per-hour 6 --hours 8 --seed 3
    python tools/akil_sim.py --real                # her real stores, read-only

Prints: distinct keys surfaced, the share of each source, how many looks had a section, lines / characters per look,
and the repeat interval (time between two appearances of the same key) percentiles. The trace is committed after every
look, as the loop does after her look returned.
"""
from __future__ import annotations

import argparse
import math
import os
import random
import sys
import tempfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DAY = 86400.0


def _synthetic(now0: float, rng: random.Random) -> dict:
    """{source: reader(now) -> [Oge]} over a made-up past (ages grow with the simulated clock)."""
    from core.mind import akil

    def mk(prefix, kaynak, n, lo_days, hi_days, bas, strength=None):
        born = [now0 - rng.uniform(lo_days, hi_days) * DAY for _ in range(n)]
        w = [rng.choice((0.1, 0.3, 0.5, 0.9)) for _ in range(n)]

        def read(now):
            out = []
            for i, (b, wi) in enumerate(zip(born, w)):
                age = now - b
                if strength == "memory":
                    g = math.exp(-age / (172800.0 * (1.0 + 25.0 * wi ** 2)))
                    if g < 0.15:
                        continue
                    lw = math.log(g)
                else:
                    lw = akil._lw_owned(age)
                out.append(akil.Oge(f"{prefix}:{i}", kaynak, lw, f"{bas} ({akil._sure(age)} önce): ",
                                    f"bir şey numarası {i} ve biraz uzunca bir açıklama"))
            return out
        return read

    return {"hatira": mk("h", "hatira", 80, 0.5, 60, "Bir hatıran", "memory"),
            "ilgi": mk("i", "ilgi", 7, 2, 30, "Kapattığın bir merak"),
            "istek": mk("w", "istek", 6, 3, 25, "Sönen bir isteğin"),
            "hareket": mk("o", "hareket", 4, 5, 40, "Bir hareketin")}


def _pct(v: list[float], p: float) -> float:
    v = sorted(v)
    return v[min(len(v) - 1, int(p * len(v)))] if v else float("nan")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--hours", type=float, default=17.0)
    ap.add_argument("--looks-per-hour", type=float, default=12.0)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--real", action="store_true", help="read her real stores (read-only); default is a synthetic pool")
    a = ap.parse_args(argv)
    if not a.real:   # never touch data/ unless asked
        tmp = Path(tempfile.mkdtemp(prefix="akil_sim_"))
        os.environ.setdefault("JARVIS_DATA_ROOT", str(tmp / "root"))
    from core.mind import akil

    rng = random.Random(a.seed)
    t0 = 1_800_000_000.0
    readers = None if a.real else _synthetic(t0, rng)
    if a.real:
        t0 = __import__("time").time()
    akil.install_for_tests(readers)
    n = max(1, int(a.hours * a.looks_per_hour))
    gap = 3600.0 / a.looks_per_hour
    kaynak_of: dict[str, str] = {}
    last: dict[str, float] = {}
    repeats: list[float] = []
    per_source: Counter = Counter()
    sizes: list[int] = []
    lines: list[int] = []
    empty = 0
    t = t0
    for _ in range(n):
        t += gap * rng.uniform(0.5, 1.5)          # looks are not on a clock: jittered
        havuz = akil.havuz(t, readers)
        for ad, items in havuz.items():
            for o in items:
                kaynak_of[o.key] = ad
        c = akil.cek(t, "", rng, False, readers)
        if not c.keys:
            empty += 1
        sizes.append(len(c.text))
        lines.append(len(c.keys))
        for k in c.keys:
            per_source[kaynak_of.get(k, "?")] += 1
            if k in last:
                repeats.append((t - last[k]) / 60.0)
            last[k] = t
        akil.isle_goruldu(c.keys, t)
    akil.reset_for_tests()
    toplam = sum(per_source.values()) or 1
    print(f"looks: {n} over {a.hours:g} h at ~{a.looks_per_hour:g}/h ({'REAL stores' if a.real else 'synthetic pool'}, seed {a.seed})")
    print(f"looks with no section: {empty}; lines per look: mean {sum(lines) / n:.1f}; chars per look: mean "
          f"{sum(sizes) / n:.0f}, max {max(sizes)}")
    print(f"distinct keys surfaced: {len(last)} of {len(kaynak_of)} in the pool; lines shown: {toplam}")
    print("per-source share of lines: " + ", ".join(f"{k} {v / toplam:.0%} ({v})" for k, v in per_source.most_common()))
    if repeats:
        print(f"repeat interval of the same key (minutes): n={len(repeats)} min {min(repeats):.0f}, p10 {_pct(repeats, .1):.0f}, "
              f"p50 {_pct(repeats, .5):.0f}, p90 {_pct(repeats, .9):.0f}")
        print(f"repeats within one trace time ({akil.IZ_TAU_SN / 60:.0f} min): {sum(r < akil.IZ_TAU_SN / 60 for r in repeats) / len(repeats):.0%}")
    else:
        print("no key repeated")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
