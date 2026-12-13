"""Who really stopped a mission. The engine's old default stop label was "Eray durdurdu" even when the arbiter
cancelled the job because Lucy moved on (`autonomy.durdur`), so records M55-M61 lie. New cancels carry their real
actor/reason (`engine.cancel(mid, neden)`); for OLD bare labels this module cross-checks the stop lines that
`autonomy` writes to system.log and otherwise says honestly that the actor is not recorded. Records are never rewritten."""
from __future__ import annotations

import re
from pathlib import Path

LEGACY = "Eray durdurdu"   # the bare old default: carries no evidence
UNKNOWN = "durduruldu (kimin durdurduğu kayıtlı değil)"
_LUCY = re.compile(r"kendi işimi bıraktım \((M\d+)\): (.*)$")
_ERAY = re.compile(r"Eray kendi işimi durdurdu \((M\d+)\)")


def log_lines() -> dict[str, str]:
    """mission id -> truthful stop text from system.log (+ its rotation)."""
    out: dict[str, str] = {}
    try:
        from core.system_log import SYSLOG_FILE
    except ImportError:
        return out
    for p in (Path(str(SYSLOG_FILE) + ".1"), Path(SYSLOG_FILE)):
        try:
            with open(p, encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    m = _LUCY.search(line)
                    if m:
                        out[m.group(1)] = f"Lucy kendi işini bıraktı: {m.group(2).strip()}"
                        continue
                    m = _ERAY.search(line)
                    if m:
                        out[m.group(1)] = "Eray durdurdu (iş defterini kapattı)"
        except OSError:
            continue
    return out


def truthful(mid: str, reason: str, lines: dict[str, str] | None = None) -> str:
    """The stop reason a reader may assert. Reasons that carry evidence (quoted words, kill switch, budget, Lucy's own
    stop) pass through; the bare legacy label is resolved from the log or declared unknown."""
    r = str(reason or "").strip()
    if r != LEGACY:
        return r
    return (lines if lines is not None else log_lines()).get(str(mid or ""), UNKNOWN)
