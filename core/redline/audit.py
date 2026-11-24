"""RL1 deletion audit: every EXECUTED deletion leaves a trace — the exact (secret-redacted) call, each target and its
item count read before the tool ran (`Karar.silinen`).

Live session 2 (2026-11-22): the %TEMP% purge left no record except Lucy's own process logs; system.log printed the
tool name only. The caller logs after the tool was dispatched (`core/brain_exec._redline_execute`); this module never
decides anything and never raises. Sinks: `logs/system.log` (module REDLINE) + `logs/events.jsonl` (`silme_yapildi`).
"""
from __future__ import annotations

import json

from core.jarvis_log import swallowed as _swallowed

_ARGS_SINIRI = 800       # engineering: logged call text length
_SONUC_SINIRI = 160      # engineering: logged tool result head


def _redact(text: str) -> str:
    try:
        from core.secret_filter import redact

        return redact(text)
    except ImportError:
        _swallowed()
        return "[gizli: süzgeç yok]"


def _cut(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:limit - 1] + "…"


def kayit(tool: str, args: dict | None, karar, sonuc=None) -> dict | None:
    """The audit record of an executed call, or None when the call deletes nothing."""
    silinen = tuple(getattr(karar, "silinen", ()) or ())
    if not silinen:
        return None
    a = {k: v for k, v in (args or {}).items() if k != "_gerekce"} if isinstance(args, dict) else {}
    try:
        metin = json.dumps(a, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        metin = str(a)
    hedefler = [{"yol": _redact(str(y or "")) or "(çözülemedi)", "oge": n, "kalici": bool(k)}
                for y, n, k in silinen]
    rec = {"arac": str(tool or ""), "cagri": _cut(_redact(metin), _ARGS_SINIRI), "hedefler": hedefler,
           "eylem": str(getattr(karar, "eylem", "") or ""), "cizgi": getattr(karar, "cizgi", None),
           "sonuc": _cut(_redact(" ".join(str(sonuc if sonuc is not None else "").split())), _SONUC_SINIRI)}
    yargi = tuple(getattr(karar, "silme_yargisi", ()) or ())
    if len(yargi) == 4:   # judged deletion lifted the question: who judged, how sure, why (kept here, never in the reply)
        rec["yargic"] = {"karar": str(yargi[0]), "guven": round(float(yargi[1]), 2), "saglayici": _cut(str(yargi[2]), 80),
                         "gerekce": _cut(_redact(" ".join(str(yargi[3]).split())), 240)}
    return rec


def log_executed(tool: str, args: dict | None, karar, sonuc=None) -> dict | None:
    """Log an executed deletion (no-op for calls that delete nothing). Returns the record (tests)."""
    try:
        rec = kayit(tool, args, karar, sonuc)
        if rec is None:
            return None
        parcalar = [f"{h['yol']} (öğe={h['oge'] if h['oge'] is not None else '?'}, "
                    f"{'kalıcı' if h['kalici'] else 'çöpe'})" for h in rec["hedefler"]]
        yargic = rec.get("yargic")
        yargi_metni = (f" judged={yargic['karar']} confidence={yargic['guven']} provider={yargic['saglayici']} "
                       f"reason={yargic['gerekce']}" if yargic else "")
        satir = (f"DELETION executed: tool={rec['arac']} decision={rec['eylem']}/{rec['cizgi']}{yargi_metni} "
                 f"targets=[{'; '.join(parcalar)}] call={rec['cagri']} result={rec['sonuc']}")
        from core.system_log import system_log

        kalici = any(h["kalici"] for h in rec["hedefler"])
        system_log("WARNING" if kalici else "INFO", "REDLINE", satir, echo_console=False)
        from core.jarvis_log import log_event

        log_event("silme_yapildi", **rec)
        return rec
    except (ImportError, OSError, ValueError, TypeError, KeyError, AttributeError, RuntimeError):
        _swallowed()             # the audit never breaks the tool result
        return None
