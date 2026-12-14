"""tools/replay_bench.py pure helpers: sessions, request split, variants, blind sheet and decoding (no network)."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import replay_bench as RB  # noqa: E402

RESULTS: list[str] = []
FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name} {detail}".rstrip()
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


rows = [(1, "user", "2026-12-08 08:00:00"), (2, "assistant", "2026-12-08 08:00:05"),
        (3, "user", "2026-12-08 09:30:00"), (4, "assistant", "2026-12-08 09:30:04")]
ss = RB.split_sessions(rows)
check("sessions split on a long gap", [s[0][0] for s in ss] == [1, 3], str([s[0][0] for s in ss]))

req = {"system": [{"type": "text", "text": "PERSONA"}, {"type": "text", "text": "LANE"}],
       "messages": [{"role": "user", "content": "(devam)"},
                    {"role": "assistant", "content": [{"type": "text", "text": "selam"}]},
                    {"role": "user", "content": "naber"},
                    {"role": "system", "content": "[HAFIZA — x]\n- a\n\n[ŞU AN]: saat\n\n[ÖNCEKİ KONUŞMALARIN ÖZETİ]\n- b"}]}
p = RB.split_request(req)
check("system parts joined", p["system"] == "PERSONA\n\nLANE")
check("conversation flattened, filler dropped", p["conv"] == "Lucy: selam\nEray: naber", repr(p["conv"]))
check("per-turn block found", p["dynamic"].startswith("[HAFIZA"))
nm = RB.variant_prompt("no_memory", p)
check("no_memory drops memory and summary blocks", "[HAFIZA" not in nm and "ÖZETİ" not in nm and "[ŞU AN]" in nm)
check("persona has no per-turn block", "[ŞU AN]" not in RB.variant_prompt("persona", p))
check("bare is the short persona", RB.variant_prompt("bare", p) == RB.BARE)
try:
    RB.variant_prompt("nope", p)
    check("unknown variant refused", False)
except ValueError:
    check("unknown variant refused", True)

check("tags stripped", RB.strip_tags("[anim: nod, ifade: mutlu] Tamam [pause] gel") == "Tamam gel")
md, key = RB.make_sheet([{"turn": 5, "text": "selam", "prev": None, "answers": {"full": "a", "bare": "b", "x": ""}}], 7)
check("sheet hides empty answers", len(key["1"]) == 2 and "C)" not in md)
check("sheet key covers variants", set(key["1"].values()) == {"full", "bare"})
letter_full = next(L for L, v in key["1"].items() if v == "full")
check("decode single pick", RB.decode(f"1{letter_full}", key) == {"1": ["full"]})
check("decode two picks with 've'", RB.decode("1A ve B", key)["1"] == [key["1"]["A"], key["1"]["B"]])
check("decode unknown letter marked", RB.decode("1Z", key) == {"1": ["?Z"]})

for line in RESULTS:
    print(line)
print(f"\nreplay_bench_test: {len(RESULTS) - len(FAILS)}/{len(RESULTS)} PASS")
sys.exit(1 if FAILS else 0)
