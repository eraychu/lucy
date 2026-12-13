"""Eray's rhythm — the only part of Lucy's old "life" record that survives one mind (ADR-065).

Single writer of `data/life.json` (env `JARVIS_LIFE_FILE`): what Eray does when (activity KIND + time only, never a
window title; closed vocabulary `ERAY_DURUMLARI`), kept as duration weights per (day, hour, kind) for ~two weeks;
consecutive same kinds merge. `soul/mood` reads it (`expected_liveliness`, `rhythm_confidence`) to pull her energy's
rest target lightly toward his usual liveliness at this hour; no data -> no effect. The clock is never a trigger.

Deleted 2026-11-29 (one mind): the hobby catalogue, liking / satiation / habit, experiences, encounters, acquired
interests and recall traces — they only fed the utility arbiter's scoring. What she likes is character prose in
`config/persona.yaml` (`identity`), what she wants lives in her notebook. Old keys in the file are dropped on the next
write (backup: `backups/pre-one-mind-2026-11-29-data/life.json`).

Persistence (rapport / will pattern): module `RLock`, atomic write (unique temp + `os.replace`); a transient read error
does not make the process read-only (the next access re-reads; nothing is overwritten until read). Parameters come
from `urges.params()["ritim"]` (persona `ic_dunya.ritim`), read before the lock.
"""
from __future__ import annotations

import datetime
import json
import math
import os
import threading
import time
import uuid
from pathlib import Path

from core.jarvis_log import swallowed as _swallowed

BASE_DIR = Path(__file__).resolve().parent.parent.parent
from core.data_paths import data_file  # noqa: E402
STORE = data_file("JARVIS_LIFE_FILE", "life.json")

# Kinds accepted in Eray's rhythm (closed vocabulary; format check, not a meaning decision): initiative.classify
# outputs and absence. A window title is never recorded.
ERAY_DURUMLARI = ("görüşme", "izliyor", "odaklı_iş", "geziniyor", "oyun", "lucy_ile", "boşta", "diğer", "yok")
# core/presence states: away -> yok, idle -> boşta; present only closes a yok / boşta piece (-> diğer).
_VARLIK = {"away": "yok", "idle": "boşta"}

# Engineering (not behaviour counts): retention, piece bound.
_SURUM = 2
_RITIM_SAKLA_SN = 14 * 86400.0      # ~two weeks
_RITIM_PARCA_SINIR_SN = 86400.0     # one piece counts at most a day (time while Lucy was off is not invented)

_LOCK = threading.RLock()


def _blank_data() -> dict:
    return {"surum": _SURUM, "ritim": {"kova": {}, "acik": None}}


_S: dict = {"loaded": False, "unread": False, "readonly": False, "data": _blank_data()}


def _log(msg: str) -> None:
    try:
        from core.system_log import system_log

        system_log("info", "ritim", msg, echo_console=False)
    except (ImportError, OSError):
        _swallowed()


def _now(now: float | None) -> float:
    return time.time() if now is None else float(now)


def _fin(value: object, fallback: float) -> float:
    try:
        x = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return fallback
    return x if math.isfinite(x) else fallback


def _unit(x: float) -> float:
    return max(0.0, min(1.0, x))


def _p() -> dict:
    from core.mind import urges

    return urges.params()["ritim"]


def _saat(t: float) -> float:
    lt = time.localtime(t)
    return lt.tm_hour + lt.tm_min / 60.0 + lt.tm_sec / 3600.0


def _cekirdek(h1: float, h2: float, sigma: float) -> float:
    d = abs(h1 - h2) % 24.0
    d = min(d, 24.0 - d)
    return math.exp(-(d * d) / (2.0 * sigma * sigma))


def _gun(t: float) -> int:
    return datetime.date.fromtimestamp(t).toordinal()


# ---------------------------------------------------------------- persistence
def _kova_gecerli(key: object, value: object) -> bool:
    """Bucket format `day|hour|kind` (format check): day ordinal, hour 0..23, kind in the closed vocabulary; value a
    finite positive duration (not a bool)."""
    if not isinstance(key, str) or isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    if not (math.isfinite(value) and value > 0):
        return False
    parts = key.split("|")
    if len(parts) != 3 or not all(x.isascii() and x.isdigit() for x in parts[:2]):
        return False
    return 0 <= int(parts[1]) <= 23 and parts[2] in ERAY_DURUMLARI


def _parse(raw: str, lossy: list) -> dict:
    try:
        data = json.loads(raw)
    except ValueError:
        data = None
        lossy.append("geçersiz JSON")
    if not isinstance(data, dict):
        if not lossy:
            lossy.append("kök sözlük değil")
        data = {}
    out = _blank_data()
    ritim = data.get("ritim")
    if isinstance(ritim, dict) and isinstance(ritim.get("kova"), dict):
        kova = {k: float(v) for k, v in ritim["kova"].items() if _kova_gecerli(k, v)}
        if len(kova) != len(ritim["kova"]):
            lossy.append("bozuk ritim kovası atlandı")
        out["ritim"]["kova"] = kova
    elif ritim is not None:
        lossy.append("ritim bozuk")
    # A new process: the previous process's open piece is unknown (what happened while Lucy was off is not invented).
    return out


def _backup(raw: str, lossy: list) -> None:
    bak = STORE.with_name(f"{STORE.name}.{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}.bak")
    try:
        bak.write_text(raw, encoding="utf-8")
        _log(f"ritim dosyası kayıpla okundu ({'; '.join(lossy)[:200]}); yedek: {bak.name}")
    except OSError:
        _S["readonly"] = True
        _swallowed()


def _load() -> None:
    if _S["loaded"]:
        return
    try:
        raw = STORE.read_text(encoding="utf-8")
    except FileNotFoundError:
        _S["loaded"], _S["unread"] = True, False
        return
    except OSError as exc:
        if not _S["unread"]:
            _log(f"ritim dosyası okunamadı, yeniden denenecek ({type(exc).__name__}: {exc})"[:300])
        _S["unread"] = True
        _swallowed()
        return
    was_unread = bool(_S["unread"])
    _S["loaded"], _S["unread"] = True, False
    lossy: list = []
    data = _parse(raw, lossy)
    if lossy:
        _backup(raw, lossy)
    if was_unread:   # pieces written while the file was unreadable are merged in
        kova = data["ritim"]["kova"]
        for key, sec in _S["data"]["ritim"]["kova"].items():
            kova[key] = kova.get(key, 0.0) + sec
        if _S["data"]["ritim"].get("acik"):
            data["ritim"]["acik"] = _S["data"]["ritim"]["acik"]
    _S["data"] = data


def _save() -> None:
    if _S["readonly"] or _S["unread"]:
        return
    tmp = STORE.with_name(f"{STORE.name}.{uuid.uuid4().hex}.tmp")
    try:
        STORE.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps(_S["data"], ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        os.replace(tmp, STORE)
    except OSError:
        _swallowed()
        try:
            tmp.unlink()
        except OSError:
            pass


# ---------------------------------------------------------------- Eray's rhythm (kind + time)
def _fold(kova: dict, tur: str, start: float, end: float) -> None:
    """Fold [start, end) into (day, hour slot, kind) duration weights."""
    end = min(end, start + _RITIM_PARCA_SINIR_SN)
    start = max(start, end - _RITIM_SAKLA_SN)
    s = start
    while s < end:
        lt = time.localtime(s)
        into = lt.tm_min * 60 + lt.tm_sec + (s - math.floor(s))
        nxt = min(end, s + 3600.0 - into)
        if nxt <= s:
            nxt = min(end, s + 1.0)
        key = f"{_gun(s)}|{lt.tm_hour}|{tur}"
        kova[key] = kova.get(key, 0.0) + (nxt - s)
        s = nxt


def _prune(kova: dict, t: float) -> None:
    today = _gun(t)
    oldest = _gun(t - _RITIM_SAKLA_SN)
    for key in [k for k in kova if not oldest <= int(k.split("|", 1)[0]) <= today + 1]:
        del kova[key]


def _rhythm_buckets(t: float) -> dict:
    ritim = _S["data"]["ritim"]
    kova = dict(ritim["kova"])
    acik = ritim.get("acik")
    if acik and t > acik["at"]:
        _fold(kova, acik["tur"], acik["at"], t)
    _prune(kova, t)
    return kova


def note_eray_state(tur: str, now: float | None = None) -> None:
    """Eray's activity / presence changed (kind + time only; never a title). Input outside the closed vocabulary is
    refused. The same kind again writes nothing (consecutive kinds merge)."""
    if not isinstance(tur, str):
        return
    if tur in _VARLIK:
        tur = _VARLIK[tur]
    elif tur != "present" and tur not in ERAY_DURUMLARI:
        return
    t = _now(now)
    with _LOCK:
        _load()
        ritim = _S["data"]["ritim"]
        acik = ritim.get("acik")
        if tur == "present":
            if not acik or acik["tur"] not in ("yok", "boşta"):
                return
            tur = "diğer"
        if acik and acik["tur"] == tur:
            return
        if acik:
            _fold(ritim["kova"], acik["tur"], acik["at"], t)
        ritim["acik"] = {"tur": tur, "at": t}
        _prune(ritim["kova"], t)
        _save()


def expected_liveliness(now: float | None = None) -> float | None:
    """How lively Eray usually is around this hour (0..1): duration-weighted mean under a circular hour kernel. No
    data -> None. Not a trigger; `soul/mood` pulls the energy target lightly toward it."""
    t, p = _now(now), _p()
    tablo = p["hareketlilik"]
    sigma = p["genislik_sa"]
    with _LOCK:
        _load()
        kova = _rhythm_buckets(t)
    if not kova:
        return None
    h = _saat(t)
    num = den = 0.0
    for key, sec in kova.items():
        _, slot, tur = key.split("|", 2)
        w = _cekirdek(int(slot) + 0.5, h, sigma) * sec
        num += w * _unit(_fin(tablo.get(tur, tablo.get("diğer", 0.5)), 0.5))
        den += w
    return _unit(num / den) if den > 0.0 else None


def rhythm_confidence(now: float | None = None) -> float:
    """Confidence in the rhythm: `1 − exp(−data_days / guven_tau_gun)`. No data -> exactly 0."""
    t, p = _now(now), _p()
    with _LOCK:
        _load()
        kova = _rhythm_buckets(t)
    days = len({k.split("|", 1)[0] for k in kova})
    return 1.0 - math.exp(-days / p["guven_tau_gun"])


# ---------------------------------------------------------------- tests
def reset_for_tests(path: str | None = None) -> None:
    """Reset the in-memory state (a new process); the file is untouched. `path` moves the store there."""
    global STORE
    with _LOCK:
        if path:
            STORE = Path(path)
        _S.update(loaded=False, unread=False, readonly=False, data=_blank_data())
