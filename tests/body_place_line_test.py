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
    stale_arrival_line()
    body_line_logged()
    pose_in_words()
    return 1 if FAILS else 0


def pose_in_words():
    """Audit 2026-12-13 (cause 5): `duruş=standing` was read as a field and spoken (`Duruş "standing" görünüyor`). The posture
    authority's value reaches her context as Turkish words, in the chat Beden line and in the reactive prompt's state line."""
    from core.posture.machine import SEATED
    for p in ("standing", "walking", "sitting", "ledge_sitting", "lying_side", "sleeping", "sulking"):
        check(f"{p}: Turkish words, not the enum", c.pose_tr(p) != p)
    check("every seated value has words", all(c.pose_tr(p) != p for p in SEATED))
    check("an unknown value passes through, empty stays empty", c.pose_tr("zz_new") == "zz_new" and c.pose_tr(None) == "")
    snap = c.ConsciousnessSnapshot(pose="standing", emotion_label="neutral")
    line = next((ln for ln in snap.prompt_block().splitlines() if ln.startswith("- Beden:")), "")
    check("the Beden line says ayakta, not standing", "duruş=ayakta" in line and "standing" not in line)


def stale_arrival_line():
    """L-X1: after a verified arrival the body was walked back to the other monitor; the walk line must not keep
    saying "vardın" (she answered "zaten sol ekrandayım" while on the primary)."""
    import time
    from unittest.mock import patch

    from core.mind import initiative as I
    where = {"screen": "sol monitör"}
    with patch.object(self_state, "get", lambda: {"place": dict(where)}):
        with I._LOCK:
            I._S.yuruyus = {"id": "t1", "hedef": "sol_ekran", "kaynak": "istek", "at": time.time(), "durum": "istendi",
                            "neden": ""}
            I._S.yuruyus_ev = None
        I.note_walk("t1", "vardi")
        check("arrival on the screen she is on: line says she arrived", "vardın" in I.yuruyus_satiri())
        where["screen"] = "sağ monitör (ana)"
        check("moved to another monitor since: the arrival line is dropped", I.yuruyus_satiri() == "")
        where["screen"] = ""
        check("place unknown: the shell-verified line stays", "vardın" in I.yuruyus_satiri())
    with I._LOCK:
        I._S.yuruyus = {}


def body_line_logged():
    """The chat turn's Beden line reaches the system log (live check reads the prompt, not her answer)."""
    from core import system_log
    seen = []
    with patch_attr(system_log, "system_log", lambda lvl, mod, msg, **k: seen.append((mod, msg))):
        block = c.prompt_block()
    line = next((ln for ln in block.splitlines() if ln.startswith("- Beden:")), "")
    check("Beden line logged as in the prompt", bool(line) and ("consciousness", "prompt " + line[2:]) in seen)


def patch_attr(obj, name, value):
    from unittest.mock import patch
    return patch.object(obj, name, value)


if __name__ == "__main__":
    sys.exit(main())
