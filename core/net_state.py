"""Does she have the internet? One authority, a plain fact (2026-11-29, slice 6h: week-long run, network lost for minutes or hours).

Why: with the network gone every model call fails; she used to learn it only as a string of failed calls (and 18 log lines
per attempt) and did not KNOW she was offline. This module checks reachability itself, with no model call and no cost: a
TCP connect to a few well-known endpoints (`PROBES`), every `interval_sec()` (slow when all is well, quick right after a
loss, then backing off so a day without network is not a day of probes). Two failed checks in a row = offline (one lost
packet is not an outage); one success = online again.

It only records the fact: `fact_line()` joins her self-knowledge snapshot (she knows she is offline and since when, and that
local work still runs), `state()` serves any page, a change is logged once and written to the daily record
(`core/state_periods`, kind "net"). It decides nothing about her behaviour and sends nothing anywhere but a TCP SYN.
`offline()` is there for callers that would rather not start a model call that cannot succeed.
"""
from __future__ import annotations

import socket
import threading
import time

from core.jarvis_log import swallowed as _swallowed

PROBES = (("api.anthropic.com", 443), ("1.1.1.1", 443), ("8.8.8.8", 443))
CONNECT_TIMEOUT = 4.0       # engineering: per endpoint
ONLINE_EVERY_SEC = 120.0    # engineering: while everything works
OFFLINE_FIRST_SEC = 20.0    # ... right after a failed check (confirm quickly, notice the return quickly)
OFFLINE_MAX_SEC = 300.0     # ... and the back-off while it stays down
CONFIRM_FAILS = 2

_LOCK = threading.RLock()
_S: dict = {"online": True, "since": 0.0, "fails": 0, "checks": 0, "last_check": 0.0, "thread": None}
_PROBE = None   # tests: callable() -> bool
_STOP = threading.Event()


def probe(connect=socket.create_connection, timeout: float = CONNECT_TIMEOUT) -> bool:
    """True when any endpoint accepts a TCP connection. No data is sent."""
    for host, port in PROBES:
        try:
            s = connect((host, port), timeout=timeout)
        except OSError:
            continue
        try:
            s.close()
        except OSError:
            _swallowed()
        return True
    return False


def check(now: float | None = None) -> dict:
    """One reachability check; updates the state and logs/records a change. Returns `state()`."""
    t = time.time() if now is None else float(now)
    ok = bool(_PROBE()) if _PROBE is not None else probe()
    changed = None
    with _LOCK:
        _S["checks"] += 1
        _S["last_check"] = t
        if ok:
            _S["fails"] = 0
            if not _S["online"]:
                changed = ("online", _S["since"])
                _S["online"], _S["since"] = True, t
            elif not _S["since"]:
                _S["since"] = t
        else:
            _S["fails"] += 1
            if _S["online"] and _S["fails"] >= CONFIRM_FAILS:
                changed = ("offline", _S["since"])
                _S["online"], _S["since"] = False, t
    if changed:
        _announce(changed[0], t, changed[1])
    return state()


def _announce(kind: str, t: float, prev_since: float) -> None:
    """Once per change: the system log (readable afterwards) and the daily record."""
    try:
        from core.system_log import system_log

        if kind == "offline":
            system_log("warning", "net", "internete ulaşılamıyor (iki ardışık yoklama başarısız); model çağrıları ve ağ işleri "
                                         "başarısız olur, bağlantı gelince kendiliğinden devam eder")
        else:
            gap = f"{round((t - prev_since) / 60)} dk" if prev_since else "?"
            system_log("info", "net", f"internet geri geldi (kesinti ≈ {gap})")
    except Exception:  # noqa: BLE001
        _swallowed()
    try:
        from core import state_periods

        state_periods.note("net", kind == "offline", t)
    except Exception:  # noqa: BLE001
        _swallowed()


def state() -> dict:
    with _LOCK:
        return {"online": bool(_S["online"]), "since": float(_S["since"]), "fails": int(_S["fails"]),
                "checks": int(_S["checks"])}


def offline() -> bool:
    """True once the network is confirmed down (not on a single failed check)."""
    with _LOCK:
        return not _S["online"]


def interval_sec() -> float:
    with _LOCK:
        if _S["online"] and _S["fails"] == 0:
            return ONLINE_EVERY_SEC
        if _S["online"]:
            return OFFLINE_FIRST_SEC
        return min(OFFLINE_MAX_SEC, OFFLINE_FIRST_SEC * (2 ** min(6, max(0, _S["fails"] - CONFIRM_FAILS))))


def fact_line(now: float | None = None) -> str:
    """Her truthful network fact (empty while online: the ordinary state)."""
    with _LOCK:
        if _S["online"]:
            return ""
        since = float(_S["since"])
    t = time.time() if now is None else float(now)
    dk = max(0, int((t - since) // 60)) if since else 0
    sure = "az önce" if dk < 1 else f"{dk} dakikadır" if dk < 120 else f"{dk // 60} saattir"
    return (f"İnternete ulaşamıyorsun ({sure}): model çağrıları, ses sentezi ve ağ gerektiren işler şu an başarısız olur; "
            "bilgisayardaki yerel işler çalışır. Bağlantı gelince kendiliğinden devam edersin.")


def _loop() -> None:
    while not _STOP.is_set():
        try:
            check()
        except Exception:  # noqa: BLE001 - the monitor never dies
            _swallowed()
        if _STOP.wait(interval_sec()):
            return


def start() -> None:
    """Start the background monitor once (run_jarvis3d). A daemon thread; no model call."""
    with _LOCK:
        th = _S["thread"]
        if th is not None and th.is_alive():
            return
        _STOP.clear()
        th = threading.Thread(target=_loop, name="net-watch", daemon=True)
        _S["thread"] = th
    th.start()


def reset_for_tests() -> None:
    global _PROBE
    _STOP.set()
    with _LOCK:
        _S.update(online=True, since=0.0, fails=0, checks=0, last_check=0.0, thread=None)
    _PROBE = None
