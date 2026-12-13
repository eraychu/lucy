"""Change log of her quiet states (microphone switched off by Eray, asleep), for the daily record only.

Each state has one authority (`core/mic_switch`, `core/listening`); they only keep the CURRENT state. This appends one
line per change to `logs/state_periods.jsonl` so `tools/day_digest.py` can say "microphone off 14:10-15:02" afterwards.
Nothing reads it to decide anything. Never raises. Size-bounded (`core/log_rotate`).
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from core.jarvis_log import swallowed as _swallowed

MAX_BYTES = 1_000_000


def _file() -> Path:
    from core import jarvis_log

    return Path(jarvis_log.LOG_DIR) / "state_periods.jsonl"


def note(kind: str, on: bool, now: float | None = None, **fields) -> None:
    """`kind`: "mic" (on = switched off) | "sleep" (on = asleep). Call on a CHANGE only."""
    try:
        t = time.time() if now is None else float(now)
        p = _file()
        p.parent.mkdir(parents=True, exist_ok=True)
        try:
            from core import log_rotate

            log_rotate.rotate_if_big(p, MAX_BYTES, keep=1)
        except Exception:   # noqa: BLE001 - rotation is housekeeping
            _swallowed()
        rec = {"t": round(t, 1), "ts": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t)), "kind": str(kind),
               "on": bool(on)}
        rec.update({k: str(v)[:80] for k, v in fields.items()})
        with open(p, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception:   # noqa: BLE001
        _swallowed()


def _last_row(kind: str) -> dict | None:
    """The newest line of `kind` in the file (None = none / unreadable)."""
    try:
        for ln in reversed(_file().read_text(encoding="utf-8").splitlines()):
            try:
                r = json.loads(ln)
            except ValueError:
                continue
            if isinstance(r, dict) and r.get("kind") == kind:
                return r
    except OSError:
        pass
    return None


def close_open(kind: str, ended_at: float | None, source: str, run_started: float = 0.0) -> str:
    """A period of `kind` still open when a run ended (nothing writes the closing line when the process just ends):
    close it at the time the run record says it ended (`source` = "bitis" end mark | "nabiz" last heartbeat), as a fact.
    Unknown end (no record, or the period began before that run / after its last heartbeat) -> a closing line marked
    `son_bilinmiyor`, never a guessed time. Returns "" (nothing open) | "kapandi" | "bilinmiyor". Never raises."""
    try:
        last = _last_row(kind)
        if not last or not last.get("on"):
            return ""
        t0 = float(last.get("t") or 0.0)
        if ended_at is not None and float(ended_at) >= t0 and t0 >= float(run_started or 0.0):
            note(kind, False, float(ended_at), neden="uygulama kapandı", kaynak=source)
            return "kapandi"
        note(kind, False, t0, son_bilinmiyor="1", neden="uygulama kapandı, bitiş kaydı yok")
        return "bilinmiyor"
    except Exception:   # noqa: BLE001
        _swallowed()
        return ""
