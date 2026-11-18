"""Bilinç snapshot'ı + son 10 cümle tekrar yasağı testleri."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import consciousness

RESULTS: list[str] = []
FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name} {detail}".rstrip()
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


def main() -> int:
    base = "tekrar yasagi testi cumlesi "
    for i in range(12):
        consciousness.note_line(f"{base}{i}")

    lines = consciousness.recent_lines(10)
    check("recent_lines 10", len(lines) == 10, str(len(lines)))
    check("en yeni cümle sonda", lines[-1].endswith("11"), lines[-1] if lines else "")
    check("tekrar algılandı", consciousness.too_similar(f"{base}11"))
    check("farklı cümle serbest", not consciousness.too_similar("tamamen baska bir konu hakkinda konusuyorum"))

    snap = consciousness.snapshot()
    for key in ("pose", "label", "axes", "physical", "recent_lines"):
        check(f"snapshot: {key}", key in snap)
    block = consciousness.prompt_block()
    check("prompt bloğu", "LUCY BİLİNÇ" in block and "Son cümlelerin" in block, str(len(block)))
    check("prompt sınırı", len(block) <= 3000, str(len(block)))

    print("\n".join(RESULTS))
    if FAILS:
        print(f"\n{len(FAILS)} TEST BAŞARISIZ.")
        return 1
    print(f"\nBİLİNÇ TESTLERİ GEÇTİ ({len(RESULTS)}/{len(RESULTS)}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
