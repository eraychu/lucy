"""Liveliness observation log (C6 T0): engineering record of what Lucy's own systems did.

One JSONL file per local day, `canlilik_<YYYY-MM-DD>.jsonl`; each row is `{"t", "kind", ...}`.
Kinds: `say` (VoiceGate outcome), `karar` (her life loop's executed decision via `yasam.karar`), `degerlendirme` (C6 T3 summary).
Rows carry only ids, labels, numbers and Lucy-side reasons: never Eray's words, window titles or raw text.

Directory rule (critic H2): Lucy's own process (`data_paths.real_data()`) → `jarvis_log.LOG_DIR` (`logs/` unless
`JARVIS_LOG_DIR` overrides); else `JARVIS_LOG_DIR` (run_all sets it per test); else a per-pid temp dir, so a
standalone test or tool run never touches the real `logs/`.
Privacy: nothing is recorded during a meeting (`görüşme`) or while Omni-Watch is paused.
Errors (disk, permission) are swallowed and logged once; a caller is never stopped.
"""
from __future__ import annotations

import json
import logging
import os
import sys
import threading
import time
from datetime import date, datetime, timedelta
from pathlib import Path

from core import data_paths
from core.jarvis_log import swallowed as _swallowed

RETENTION_DAYS = 14          # engineering: day files older than this are pruned
MAX_STR = 200                # engineering: raw strings capped (PRIV)
_PREFIX = "canlilik_"
_BANNED_KEYS = frozenset({"metin", "soz", "söz", "text", "pencere", "baslik", "başlık", "title"})

_LOCK = threading.Lock()
_PRUNED: set[tuple[str, str]] = set()   # (dir, day) already pruned in this process
_WARNED = [False]
_log = logging.getLogger(__name__)


def log_dir() -> Path:
    """Resolved at call time: tests set the env after import."""
    if data_paths.real_data():
        from core import jarvis_log

        return Path(jarvis_log.LOG_DIR)
    env = os.getenv("JARVIS_LOG_DIR")
    if env:
        return Path(env)
    return data_paths._pid_dir() / "logs"


def _warn_once(exc: BaseException) -> None:
    if not _WARNED[0]:
        _WARNED[0] = True
        _log.warning("observation_log write failed (further failures silent): %s: %s", type(exc).__name__, exc)


def _private() -> bool:
    """Meeting or Omni pause → no record. Only reads modules already loaded (never imports perception here)."""
    ini = sys.modules.get("core.mind.initiative")
    try:
        meeting = ini is not None and ini.current_activity() == "görüşme"
    except (AttributeError, RuntimeError, TypeError):
        meeting = False
    if meeting:
        return True
    omni = sys.modules.get("perception.omni_watch")
    try:
        return bool(omni is not None and omni._state.get("paused"))
    except (AttributeError, TypeError):
        return False


def _cap(s: object) -> str:
    return str(s if s is not None else "")[:MAX_STR]


def _clean(v: object, depth: int = 0) -> object:
    """Keep numbers, bools, capped strings and nested lists/dicts of those; drop banned keys at any depth."""
    if isinstance(v, bool) or v is None or isinstance(v, (int, float)):
        return v
    if isinstance(v, str):
        return _cap(v)
    if depth >= 4:   # engineering: bounded nesting
        return None
    if isinstance(v, dict):
        return {str(k): _clean(x, depth + 1) for k, x in v.items() if str(k).lower() not in _BANNED_KEYS}
    if isinstance(v, (list, tuple)):
        return [_clean(x, depth + 1) for x in v]
    return _cap(v)


def _day(now: float) -> str:
    return datetime.fromtimestamp(now).strftime("%Y-%m-%d")


def _prune(d: Path, today: str) -> None:
    key = (str(d), today)
    if key in _PRUNED:
        return
    _PRUNED.add(key)
    cutoff = (date.fromisoformat(today) - timedelta(days=RETENTION_DAYS)).isoformat()
    for p in d.glob(f"{_PREFIX}*.jsonl"):
        day = p.stem[len(_PREFIX):]
        if len(day) == 10 and day < cutoff:
            try:
                p.unlink()
            except OSError as exc:
                _warn_once(exc)


def _write(kind: str, fields: dict, now: float | None) -> None:
    try:
        if _private():
            return
        t = time.time() if now is None else float(now)
        cleaned = _clean(fields)
        row: dict = {"t": round(t, 3), "kind": kind}
        if data_paths.automated_tag():
            row["auto"] = data_paths.automated_tag()   # automated run on an isolated root
        if isinstance(cleaned, dict):
            row.update({k: v for k, v in cleaned.items() if k not in row})   # caller fields never override the frame
        line = json.dumps(row, ensure_ascii=False)
        d = log_dir()
        day = _day(t)
        with _LOCK:
            d.mkdir(parents=True, exist_ok=True)
            _prune(d, day)
            with open(d / f"{_PREFIX}{day}.jsonl", "a", encoding="utf-8") as fh:
                fh.write(line + "\n")
    except (OSError, ValueError, TypeError, OverflowError) as exc:
        _warn_once(exc)


def note_say(intent: str, spoken: bool, reason: str, attempts: int, now: float | None = None, *,
             reactive: bool | None = None) -> None:
    """One VoiceGate outcome. `reactive` defaults to the `interaction:*` intent convention (user-initiated)."""
    it = str(intent or "")
    rx = it.startswith("interaction:") if reactive is None else bool(reactive)
    why = str(reason or "").split(" '", 1)[0]   # format: drop a quoted fragment of the line ("aynı açılış '...'")
    _write("say", {"intent": it, "spoken": bool(spoken), "reason": _cap(why), "attempts": int(attempts),
                   "reactive": rx}, now)


def note_decision(secenek: str, tur: str, neden: str, now: float | None = None, *,
                  sonuc: str = "", kaynak: str = "") -> None:
    """One executed decision of her life loop (`yasam.karar`). `neden` is Lucy's own reason label, capped."""
    _write("karar", {"secenek": _cap(secenek), "tur": _cap(tur), "neden": _cap(neden), "sonuc": _cap(sonuc),
                     "kaynak": _cap(kaynak)}, now)


def note_evaluation(summary: dict, now: float | None = None) -> None:
    """One C6 evaluation summary (T3): ids, labels and numbers only; text-like keys are dropped."""
    _write("degerlendirme", dict(summary or {}), now)


def read(kind: str, since: str | None = None, base: Path | None = None) -> list[dict]:
    """Rows of `kind` ("" = all) from day files dated >= `since` (YYYY-MM-DD), oldest first. Bad lines skipped."""
    d = Path(base) if base is not None else log_dir()
    out: list[dict] = []
    try:
        files = sorted(d.glob(f"{_PREFIX}*.jsonl"))
    except OSError:
        return out
    for p in files:
        day = p.stem[len(_PREFIX):]
        if since and day < since:
            continue
        try:
            lines = p.read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        for ln in lines:
            try:
                row = json.loads(ln)
            except ValueError:
                continue
            if isinstance(row, dict) and (not kind or row.get("kind") == kind):
                out.append(row)
    return out


def _on_karar(**payload) -> None:
    note_decision(payload.get("secenek") or "", payload.get("tur") or "", payload.get("neden") or "",
                  sonuc=payload.get("sonuc") or "", kaynak=payload.get("kaynak") or "")


try:
    from core import bus as _bus

    _bus.subscribe(_bus.YASAM_KARAR, _on_karar, module="observation_log")
except (ImportError, AttributeError, ValueError):
    _swallowed()
