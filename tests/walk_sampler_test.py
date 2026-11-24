"""tools/walk_sampler.summarize: saf istatistik (sentetik örneklerle). Windows/ekran tarafı test edilmez."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.walk_sampler import summarize  # noqa: E402

RESULTS: list[str] = []
FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name} {detail}".rstrip()
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


def even_16_7() -> None:
    s = [(i * 16.7, i * 2, 0) for i in range(121)]
    r = summarize(s)
    check("even: moves", r["moves"] == 120, str(r["moves"]))
    check("even: ~60 moves/s", abs(r["moves_per_s"] - 59.88) < 0.1, str(r["moves_per_s"]))
    check("even: p50 16.7", abs(r["interval_ms"]["p50"] - 16.7) < 0.01)
    check("even: jitter ~0", r["jitter_ms"] < 0.01, str(r["jitter_ms"]))
    check("even: all in 12-20 bucket", r["hist_ms"]["12-20"] == 120, str(r["hist_ms"]))
    check("even: step 2px x120", r["step_px_x"] == {"2": 120}, str(r["step_px_x"]))


def alternating_quantized() -> None:
    t, s = 0.0, [(0.0, 0, 0)]
    for i in range(1, 101):
        t += 15.6 if i % 2 else 31.2
        s.append((t, i, 0))
    r = summarize(s)
    check("quant: moves", r["moves"] == 100)
    check("quant: ~42.7 moves/s", abs(r["moves_per_s"] - 42.74) < 0.1, str(r["moves_per_s"]))
    check("quant: hist 50 in 12-20, 50 in 28-36", r["hist_ms"]["12-20"] == 50 and r["hist_ms"]["28-36"] == 50,
          str(r["hist_ms"]))
    check("quant: p95 31.2, max 31.2", r["interval_ms"]["p95"] == 31.2 and r["interval_ms"]["max"] == 31.2)
    check("quant: jitter ~7.8", abs(r["jitter_ms"] - 7.8) < 0.05, str(r["jitter_ms"]))


def pauses_and_empty() -> None:
    s = [(0.0, 0, 0), (16.0, 1, 0), (32.0, 2, 0), (5000.0, 3, 5), (5016.0, 4, 5)]
    r = summarize(s)
    check("pause: 5 s gap excluded", r["moves"] == 3 and r["moving_s"] == 0.048, str(r))
    check("pause: y step counted", r["step_px_y"] == {} and r["step_px_x"] == {"1": 3}, str(r["step_px_x"]))
    e = summarize([])
    check("empty: zeros", e["moves"] == 0 and e["moves_per_s"] == 0.0 and e["interval_ms"]["max"] == 0.0)


def main() -> int:
    for fn in (even_16_7, alternating_quantized, pauses_and_empty):
        try:
            fn()
        except Exception as exc:  # noqa: BLE001
            check(f"{fn.__name__} çöktü", False, f"{type(exc).__name__}: {exc}")
    print("\n".join(RESULTS))
    if FAILS:
        print(f"\n{len(FAILS)} TEST BAŞARISIZ.")
        return 1
    print(f"\nWALK_SAMPLER TESTLERİ GEÇTİ ({len(RESULTS)}/{len(RESULTS)}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
