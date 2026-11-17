"""Tur başına gecikme ölçümü: neyin yavaşlattığını veriyle gösterir.

Riko'nun `server/latency.py` dosyasının uyarlaması. Tur başına tek JSON satırı
`logs/latency_<YYYY-MM-DD>.jsonl` dosyasına yazar. Saat, `turn_start()` ile
başlar (kullanıcı konuşmayı bitirince / tur başında).

    from core import latency
    latency.turn_start()
    with latency.span("llm"):
        ...
    latency.mark_once("first_token")
    latency.flush(model="...", total_ms=1234)

Oku: `python -m core.latency [YYYY-MM-DD]`
"""
from __future__ import annotations

import json
import statistics
import threading
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
LOGS_DIR = BASE_DIR / "logs"

_LOCK = threading.Lock()
_t0: float | None = None
_marks: dict = {}
_turn = 0


def turn_start() -> None:
    global _t0, _turn
    _t0 = time.perf_counter()
    _marks.clear()
    _turn += 1


def mark_once(name: str) -> None:
    """`<name>_at_ms` = tur başından bu yana ms. Tekrar çağrılar yok sayılır."""
    if _t0 is None:
        return
    key = f"{name}_at_ms"
    if key in _marks:
        return
    _marks[key] = round((time.perf_counter() - _t0) * 1000)


def record(name: str, ms: float) -> None:
    """`<name>_ms` = açık süre (ms)."""
    _marks[f"{name}_ms"] = round(ms)


@contextmanager
def span(name: str):
    t = time.perf_counter()
    try:
        yield
    finally:
        record(name, (time.perf_counter() - t) * 1000)


def log_path(day: str | None = None) -> Path:
    return LOGS_DIR / f"latency_{day or datetime.now().strftime('%Y-%m-%d')}.jsonl"


def flush(**extra) -> str | None:
    global _t0
    if _t0 is None:
        return None
    rec = {"ts": datetime.now().isoformat(timespec="seconds"), "turn": _turn, **_marks}
    rec.update({k: v for k, v in extra.items() if v is not None})
    if _t0 is not None:
        rec.setdefault("total_ms", round((time.perf_counter() - _t0) * 1000))
    _marks.clear()
    _t0 = None
    try:
        LOGS_DIR.mkdir(parents=True, exist_ok=True)
        with open(log_path(), "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        try:
            from core.system_log import system_log
            system_log("info", "latency", " ".join(f"{k}={v}" for k, v in rec.items() if k.endswith("_ms")))
        except Exception:
            pass
        return str(log_path())
    except Exception:
        return None


def report(day: str | None = None) -> None:
    path = log_path(day)
    if not path.exists():
        print(f"[latency] log yok: {path}")
        return
    rows = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]
    rows = [r for r in rows if not r.get("selfcheck")]
    if not rows:
        print(f"[latency] {path} boş")
        return
    keys = [k for k in dict.fromkeys(k for r in rows for k in r) if k.endswith("_ms")]
    print(f"\n{path} — {len(rows)} tur\n")
    print(f"  {'':<26}{'tur 1 (soğuk)':>15}{'medyan':>12}{'en kötü':>10}")
    for k in keys:
        vals = [r[k] for r in rows[1:] if k in r] or [r[k] for r in rows if k in r]
        med = f"{statistics.median(vals):.0f}" if vals else "-"
        allv = [r[k] for r in rows if k in r]
        print(f"  {k:<26}{str(rows[0].get(k, '-')):>15}{med:>12}{max(allv):>10}")


if __name__ == "__main__":
    import sys
    turn_start()
    with span("asr"):
        time.sleep(0.02)
    record("llm_first", 640)
    mark_once("first_token")
    mark_once("first_token")   # yok sayılmalı
    with span("tts"):
        time.sleep(0.01)
    p = flush(model="selftest", selfcheck=True)
    print("wrote:", p)
    report(sys.argv[1] if len(sys.argv) > 1 else None)
