"""character-state POST'unun RAM'de hızlı kaldığını ve disk yazımının debounce olduğunu ölçer."""
from __future__ import annotations

import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient

from core import self_state
from server import app

RESULTS: list[str] = []
FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    line = f"[{'PASS' if cond else 'FAIL'}] {name} {detail}".rstrip()
    RESULTS.append(line)
    if not cond:
        FAILS.append(line)


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="lucy_perf_"))
    old_path = self_state.STATE_PATH
    old_cache = self_state._CACHE
    old_cache_path = self_state._CACHE_PATH
    self_state.STATE_PATH = tmp / "character_state.json"
    self_state._CACHE = None
    self_state._CACHE_PATH = None
    try:
        client = TestClient(app)
        n = 50
        t0 = time.perf_counter()
        codes = []
        for i in range(n):
            r = client.post("/api/character-state", json={"wind": 0.1, "pose": "standing"})
            codes.append(r.status_code)
        elapsed_ms = (time.perf_counter() - t0) * 1000
        avg_ms = elapsed_ms / n
        check("50 POST 200", all(c == 200 for c in codes), str(set(codes)))
        check("ortalama POST < 20 ms", avg_ms < 20.0, f"{avg_ms:.2f} ms")

        t1 = time.perf_counter()
        r = client.get("/api/character-state")
        get_ms = (time.perf_counter() - t1) * 1000
        check("GET RAM < 20 ms", r.status_code == 200 and get_ms < 20.0, f"{get_ms:.2f} ms")

        # POST sırasında dosya henüz yazılmamış olabilir; debounce sonrası yazılır.
        self_state.flush_now()
        check("flush sonrası dosya", self_state.STATE_PATH.is_file())
    finally:
        self_state.STATE_PATH = old_path
        self_state._CACHE = old_cache
        self_state._CACHE_PATH = old_cache_path

    print("\n".join(RESULTS))
    if FAILS:
        print(f"\n{len(FAILS)} TEST BAŞARISIZ.")
        return 1
    print(f"\nSTATE PERFORMANS TESTİ GEÇTİ ({len(RESULTS)}/{len(RESULTS)}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
