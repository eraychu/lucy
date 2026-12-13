"""RL1 deletion audit: every EXECUTED deletion leaves a trace — the exact (secret-redacted) call, each target and its
item count read before the tool ran (`Karar.silinen`).

Live session 2 (2026-11-22): the %TEMP% purge left no record except Lucy's own process logs; system.log printed the
tool name only. The caller logs after the tool was dispatched (`core/brain_exec._redline_execute`); this module never
decides anything and never raises. Sinks: `logs/system.log` (module REDLINE) + `logs/events.jsonl` (`silme_yapildi`).
"""
from __future__ import annotations

import json
import os

from core.jarvis_log import swallowed as _swallowed

_ARGS_SINIRI = 800       # engineering: logged call text length
_SONUC_SINIRI = 160      # engineering: logged tool result head
_OLGU_SATIRI = 8         # engineering: targets spelled one by one in the result facts (the rest is counted)


def _redact(text: str) -> str:
    try:
        from core.secret_filter import redact

        return redact(text)
    except ImportError:
        _swallowed()
        return "[gizli: süzgeç yok]"


def _cut(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:limit - 1] + "…"


def kim_kanal() -> tuple[str, str]:
    """Who asked, from the turn / task that issued the call (existing facts only, this thread's provenance box):
    ("eray" | "self" | "unclear", door). "unclear" = the words that opened it were not clearly said to her (`provenance.unclear`)
    or no origin is known. Never raises."""
    try:
        from core.turn import provenance

        y = provenance.current()
        kaynak = str(getattr(y, "kaynak", "") or "")
        kanal = str(getattr(y, "kanal", "") or "")
        if provenance.unclear() or kaynak not in ("eray_istegi", "lucy_hedefi"):
            return "unclear", kanal
        return ("eray" if kaynak == "eray_istegi" else "self"), kanal
    except (ImportError, AttributeError, TypeError, RuntimeError):
        _swallowed()
        return "unclear", ""


def kayit(tool: str, args: dict | None, karar, sonuc=None, kim: str | None = None, kanal: str | None = None) -> dict | None:
    """The audit record of an executed call, or None when the call deletes nothing. `kim` / `kanal`: who asked (`kim_kanal`),
    written with the verdict; omitted when not given."""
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
    if kim is not None:
        rec["kim"] = str(kim)
        if kanal:
            rec["kanal"] = str(kanal)
    yargi = tuple(getattr(karar, "silme_yargisi", ()) or ())
    if len(yargi) == 4:   # judged deletion lifted the question: who judged, how sure, why (kept here, never in the reply)
        rec["yargic"] = {"karar": str(yargi[0]), "guven": round(float(yargi[1]), 2), "saglayici": _cut(str(yargi[2]), 80),
                         "gerekce": _cut(_redact(" ".join(str(yargi[3]).split())), 240)}
    return rec


def log_executed(tool: str, args: dict | None, karar, sonuc=None) -> dict | None:
    """Log an executed deletion (no-op for calls that delete nothing). Returns the record (tests)."""
    try:
        kim, kanal = kim_kanal()
        rec = kayit(tool, args, karar, sonuc, kim=kim, kanal=kanal)
        if rec is None:
            return None
        parcalar = [f"{h['yol']} (öğe={h['oge'] if h['oge'] is not None else '?'}, "
                    f"{'kalıcı' if h['kalici'] else 'çöpe'})" for h in rec["hedefler"]]
        yargic = rec.get("yargic")
        yargi_metni = (f" judged={yargic['karar']} confidence={yargic['guven']} provider={yargic['saglayici']} "
                       f"reason={yargic['gerekce']}" if yargic else "")
        satir = (f"DELETION executed: tool={rec['arac']} asked_by={rec.get('kim', '?')} "
                 f"decision={rec['eylem']}/{rec['cizgi']}{yargi_metni} "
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


_YONTEM_KALICI = "kalıcı silme (Geri Dönüşüm Kutusu'na gitmedi)"
_YONTEM_COP = "Geri Dönüşüm Kutusu'na taşıma"
# Fixed guide texts (core's own words; only the target path is data). Each states ONLY what is true of that kind of target.
_OLGU_VAR = ": çağrıdan sonra bakıldı, hâlâ var; silme yolu: "
_OLGU_YOK = ": çağrıdan sonra bakıldı, yok; silme yolu: "
_OLGU_JOKER = (": bu klasörün altındaki bir desene uyan öğeler hedeflendi, klasörün kendisi hedef değil; "
               "klasörün durumu silmenin sonucu değildir; silme yolu: ")
_OLGU_SURUYOR = ": komut hâlâ çalışıyor (arka plana devredildi), şimdiki durumu belirtilmiyor; silme yolu: "


def _canli_devir(sonuc) -> bool:
    """Is the tool result a live hand-off (the command still runs)? True when the raw text starts with the core's
    "[SÜRÜYOR" header, OR the structured result (`Parcali`) has a guide (non-data) part that starts with it, e.g. the first
    guide part after a leading data part (secfix6 LOW 3). Fails toward True: when either reading says "running", nothing
    is stated about the targets."""
    if str(sonuc if sonuc is not None else "").lstrip().startswith("[SÜRÜYOR"):
        return True
    for parca in (getattr(sonuc, "parcalar", None) or ()):
        try:
            veri, metin = parca
        except (TypeError, ValueError):
            return True                  # an unreadable structure: state nothing
        if not veri and str(metin).lstrip().startswith("[SÜRÜYOR"):
            return True
    return False


def sonuc_olgulari(karar, sonuc=None):
    """Facts for the tool result after an executed deletion (rehearsal 2026-12-08: she tried to PROVE a delete with a
    Recycle-Bin scan that hung): for each resolved target, looked at right now (after the call) — is it still there — and the
    way the gate read the removal (permanent, or a move to the Recycle Bin). Facts only, no instruction. Targets without a
    real path (unresolved, "Lucy'nin belleği", the bin itself) are left out; "" when nothing can be stated. Never raises.

    Only what is TRUE is stated (security fix 5): a wildcard target is recorded under the PARENT folder of the pattern
    (`Karar.silinen_joker`), which is not what was deleted — no existence claim for it; and when the result is a live
    hand-off (`sonuc` starts with the core's "[SÜRÜYOR" header: the command still runs) nothing is claimed about any target.
    The list is cut to `_OLGU_SATIRI` BEFORE any stat (an offline network path must not stall the facts). The result is a
    `Parcali`: the paths (screen-read names may be among them) are data, the wording is the core's guide text."""
    try:
        from core.redline.icerik import Parcali

        hedefler = []
        for y, _n, kalici in tuple(getattr(karar, "silinen", ()) or ()):
            yol = str(y or "").strip()
            if yol and os.path.isabs(yol):
                hedefler.append((yol, kalici))
        if not hedefler:
            return ""
        joker = {str(x) for x in (getattr(karar, "silinen_joker", ()) or ())}
        suruyor = _canli_devir(sonuc)
        parcalar = [(False, "[SİLME OLGULARI]")]
        for yol, kalici in hedefler[:_OLGU_SATIRI]:
            if suruyor:
                durum = _OLGU_SURUYOR
            elif yol in joker:
                durum = _OLGU_JOKER
            else:
                durum = _OLGU_VAR if os.path.lexists(yol) else _OLGU_YOK
            parcalar += [(False, "\n"), (True, f"«{yol}»"), (False, durum + (_YONTEM_KALICI if kalici else _YONTEM_COP))]
        kalan = len(hedefler) - _OLGU_SATIRI
        if kalan > 0:
            parcalar.append((False, f"\n… ve {kalan} hedef daha"))
        return Parcali(tuple(parcalar))
    except (OSError, ValueError, TypeError, AttributeError, ImportError):
        _swallowed()
        return ""

