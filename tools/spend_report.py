"""Where the money goes: Lucy's real use vs our development runs, and dollars per hour of real use (2026-12-14).

Reads only local records (no network):
- `data/usage.json` `days[*].maliyet` — every dollar her own process spent (plus merged journal lines);
- `data/usage_extern.jsonl` — dollars spent by other processes (evals, rehearsals, tools), tagged by source;
- `memory/jarvis.db` `messages` — when Eray actually talked to her (sessions split on a 45 min pause; a session's
  active time = first to last message + 5 min).

    python tools/spend_report.py [--since 2026-12-01]

Real use = her own process's cost minus the journal lines merged into it; development = the journal.
Before 2026-12-14 eval and rehearsal copies with a private log dir never wrote the journal (see core/metrics.py
`extern_writer`), so older development spend is UNDER-reported.
"""
from __future__ import annotations

import argparse
import collections
import json
import sqlite3
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from tools.replay_bench import split_sessions, utc_epoch  # noqa: E402

TAIL_SEC = 5 * 60


def real_minutes_by_day(db: Path, since: str) -> dict:
    with sqlite3.connect(db) as c:
        rows = c.execute("select id, role, created_at from messages where created_at >= ? order by id",
                         (since,)).fetchall()
    out = collections.defaultdict(float)
    for s in split_sessions(rows):
        if not any(r[1] == "user" for r in s):
            continue
        dur = utc_epoch(s[-1][2]) - utc_epoch(s[0][2]) + TAIL_SEC
        out[s[0][2][:10]] += dur / 60.0
    return out


def dev_by_day(journal: Path, since: str) -> tuple[dict, dict]:
    day, src = collections.defaultdict(float), collections.defaultdict(float)
    if journal.exists():
        for ln in journal.read_text(encoding="utf-8").splitlines():
            try:
                r = json.loads(ln)
            except ValueError:
                continue
            if r.get("gun", "") >= since:
                day[r["gun"]] += float(r.get("usd") or 0)
                src[str(r.get("kaynak") or "?")] += float(r.get("usd") or 0)
    return day, src


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--since", default="2026-11-28")
    a = ap.parse_args(argv)
    usage = json.loads((REPO / "data" / "usage.json").read_text(encoding="utf-8"))
    dev_day, dev_src = dev_by_day(REPO / "data" / "usage_extern.jsonl", a.since)
    mins = real_minutes_by_day(REPO / "memory" / "jarvis.db", a.since)
    sys.stdout.reconfigure(encoding="utf-8")
    print(f"{'day':10}  {'her process $':>13}  {'of it dev $':>11}  {'real use $':>10}  {'talk min':>8}  {'$/hour':>7}")
    tot_real = tot_min = tot_dev = 0.0
    for d in sorted(set(usage.get("days", {})) | set(dev_day) | set(mins)):
        if d < a.since:
            continue
        own = float(((usage.get("days", {}).get(d) or {}).get("maliyet") or {}).get("toplam_usd") or 0)
        dev = dev_day.get(d, 0.0)
        real = max(0.0, own - dev) if own >= dev else own   # journal lines merged into her ledger are dev, not use
        m = mins.get(d, 0.0)
        rate = f"{real / (m / 60):7.2f}" if m >= 5 else "      -"
        print(f"{d:10}  {own:13.2f}  {dev:11.2f}  {real:10.2f}  {m:8.0f}  {rate}")
        tot_real, tot_min, tot_dev = tot_real + real, tot_min + m, tot_dev + dev
    print(f"\nreal use ${tot_real:.2f} over {tot_min:.0f} talk minutes"
          + (f" = ${tot_real / (tot_min / 60):.2f} per hour" if tot_min >= 5 else ""))
    print(f"development (journal) ${tot_dev:.2f}; by source:")
    for k, v in sorted(dev_src.items(), key=lambda x: -x[1])[:10]:
        print(f"  {k:40} ${v:.2f}")
    print("note: eval/rehearsal copies before 2026-12-14 are missing from the journal (under-reported).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
