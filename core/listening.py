"""Is Lucy listening to Eray's voice right now, or asleep (waiting for her name)? The one place that says it.

The voice loop (`mind/dialog_loop.run_voice_mode`, locked B) owns the state: it falls asleep after a quiet stretch or on
Eray's "uyu", and wakes when he says her name. It reports the state here each loop pass (`note`) and takes a pending
request from Eray's page (`request` -> `take`), so the page's sleep button shows the loop's real state and asks the
same loop to change it (no second state, no guess in the page).
"""
from __future__ import annotations

import threading
import time
from collections import deque

_DONEM_MAX = 12          # engineering: finished periods kept in memory (what she was doing in the last hours)
_LOCK = threading.Lock()
_S: dict = {"uyuyor": None, "since": 0.0, "istek": None, "istek_t": 0.0, "neden": "", "neden_bekleyen": "",
            "neden_t": 0.0, "donemler": deque(maxlen=_DONEM_MAX)}
_NEDEN_TAZE_SN = 120.0   # engineering: a reason noted this recently explains the next change of state
_UYKU_TAZE_SN = 600.0    # engineering: a sleep that ended this recently is still part of "now" (she just woke up)


def note_reason(neden: str, now: float | None = None) -> None:
    """Why the next change of state happens (understanding read Eray's "uyu", the page asked, ...): her mind is told
    who asked, as a fact."""
    with _LOCK:
        _S["neden_bekleyen"], _S["neden_t"] = str(neden or ""), (time.time() if now is None else float(now))


def note(uyuyor: bool, now: float | None = None) -> None:
    """The voice loop's current state (called every pass; only a change moves `since`)."""
    t = time.time() if now is None else float(now)
    with _LOCK:
        if _S["uyuyor"] is not bool(uyuyor):
            onceki = _S["uyuyor"]
            if onceki is not None:   # the period that just ended is a fact she may need (how long did I sleep?)
                _S["donemler"].append({"uyuyor": bool(onceki), "bas": float(_S["since"] or t), "son": t,
                                       "neden": str(_S["neden"] or "")})
            taze = _S["neden_bekleyen"] if t - float(_S["neden_t"] or 0.0) <= _NEDEN_TAZE_SN else ""
            if uyuyor:
                neden = taze or "kendiliğinden (Eray istemeden)"
            else:
                neden = taze or ("program açıldı" if onceki is None else "adını duydun ya da sana yazıldı")
            _S["uyuyor"], _S["since"], _S["neden"], _S["neden_bekleyen"] = bool(uyuyor), t, neden, ""
            if onceki is not None:   # the first report at start is not a change worth a record line
                from core import state_periods
                state_periods.note("sleep", bool(uyuyor), t, neden=neden)


def sleep_overlap(t0: float, t1: float, now: float | None = None) -> tuple[float, str, bool]:
    """How long she was asleep inside [t0, t1]: (seconds, the reason the (first) overlapping sleep began, known). `known`
    is False when the voice loop was not reporting at all during that window (it started later: nothing can be said, and
    "I was awake" must not be claimed)."""
    t = time.time() if now is None else float(now)
    with _LOCK:
        pieces = [(d["uyuyor"], d["bas"], d["son"], d["neden"]) for d in _S["donemler"]]
        if _S["uyuyor"] is not None:
            pieces.append((bool(_S["uyuyor"]), float(_S["since"] or t), t, str(_S["neden"] or "")))
    if not pieces:
        return 0.0, "", False
    known = min(p[1] for p in pieces) <= float(t0)
    total, neden = 0.0, ""
    for uyuyor, bas, son, why in pieces:
        if not uyuyor:
            continue
        ov = min(son, float(t1)) - max(bas, float(t0))
        if ov > 0:
            total += ov
            neden = neden or why
    return total, neden, known


def request(uyu: bool, now: float | None = None) -> None:
    """Eray asked from a page: sleep (True) or listen again (False). The voice loop applies it on its next pass."""
    with _LOCK:
        _S["istek"], _S["istek_t"] = bool(uyu), (time.time() if now is None else float(now))


def take() -> bool | None:
    """The voice loop takes the pending request (None = nothing asked)."""
    with _LOCK:
        r, _S["istek"] = _S["istek"], None
        if r is not None:
            _S["neden_bekleyen"], _S["neden_t"] = "Eray sayfadan istedi", time.time()
        return r


def state() -> dict:
    """{"uyuyor": bool|None (None = the voice loop is not running), "since", "bekleyen": request not yet applied,
    "neden": why the current state began}."""
    with _LOCK:
        return {"uyuyor": _S["uyuyor"], "since": _S["since"], "bekleyen": _S["istek"], "neden": _S["neden"]}


def _dur(sn: float) -> str:
    dk = int(max(0.0, sn) // 60)
    if dk < 1:
        return "bir dakikadan az"
    if dk < 60:
        return f"{dk} dk"
    s, d = divmod(dk, 60)
    return f"{s} sa {d} dk" if d else f"{s} sa"


def fact_line(now: float | None = None) -> str:
    """Her truthful listening state for her mind (a fact; no advice). Eray's microphone switch (core/mic_switch) comes
    first: while it is off she hears nothing, whatever the sleep state says."""
    t = time.time() if now is None else float(now)
    try:
        from core import mic_switch

        mic = mic_switch.fact_line(t)
    except ImportError:
        mic = ""
    st = state()
    if mic:
        return mic + (" Ayrıca uyuyorsun; sana yazılınca uyanırsın." if st["uyuyor"] is True else "")
    if st["uyuyor"] is None:
        return ""
    dk = int(max(0.0, t - float(st["since"] or t)) // 60)
    sure = "az önce" if dk < 1 else f"{dk} dakikadır"
    if st["uyuyor"]:
        return (f"Şu an uyuyorsun ({sure}; {st['neden']}): Eray'ın sesini dinlemiyorsun; adını duyunca, sana "
                "yazılınca ya da sayfadan istenince uyanırsın.")
    line = f"Uyanıksın ve Eray'ın sesini dinliyorsun ({sure}; {st['neden']})."
    with _LOCK:
        son_uyku = next((d for d in reversed(_S["donemler"]) if d["uyuyor"]), None)
    if son_uyku is not None and 0.0 <= t - float(son_uyku["son"]) <= _UYKU_TAZE_SN:
        line += (f" Uyanmadan önce {_dur(float(son_uyku['son']) - float(son_uyku['bas']))} Uyku modundaydın "
                 f"({son_uyku['neden']}).")
    return line


def reset_for_tests() -> None:
    with _LOCK:
        _S.update(uyuyor=None, since=0.0, istek=None, istek_t=0.0, neden="", neden_bekleyen="", neden_t=0.0)
        _S["donemler"].clear()
