"""C5 C1: place line in the Beden block + single-mutation body telemetry."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import self_state
from core.mind import motion
from core.nervous_system import consciousness as c

FAILS: list[str] = []


def check(name, cond):
    print(f"[{'PASS' if cond else 'FAIL'}] {name}")
    if not cond:
        FAILS.append(name)


def main() -> int:
    motion.reset()
    s = c._body_place_suffix("standing", {"place": {"screen": "sağ monitör (ana)", "monitors": 2}}, False)
    check("screen + floor", "ekran=sağ monitör (ana)" in s and "yer=zemin" in s and "yorgun" not in s)
    s = c._body_place_suffix("ledge_sitting", {"place": {}}, True)
    check("on window: no floor, no screen", "zemin" not in s and "ekran" not in s)
    motion.note_effort("fall", 2.0)
    check("tired shown", "yorgun" in c._body_place_suffix("standing", {}, False))
    motion.reset()
    calls = []
    orig = self_state._update
    self_state._update = lambda m, *a, **k: (calls.append(1), m(d := {"position": {}}), calls.append(d))[0]
    try:
        self_state.record_body(5, 6, 7, 8, {"screen": "sol monitör", "monitors": 2})
    finally:
        self_state._update = orig
    d = calls[1]
    check("one mutation", calls[0] == 1 and len(calls) == 2)
    check("fields", d["screen"] == {"x": 5, "y": 6} and d["window"] == {"w": 7, "h": 8}
          and d["place"]["screen"] == "sol monitör" and d["position"]["x"] == 5.0)
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
