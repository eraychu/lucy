"""Eray's microphone listening switch: the one place that says whether Lucy hears his voice at all.

Why (Eray 2026-11-29): Lucy listens all the time, so he could not dictate a voice prompt to another app or send a voice
message elsewhere. "Sleep" is a different thing (she still waits for her name); this switch is deafness by his choice.

OFF means: no microphone audio is captured, transcribed or acted on (no barge-in either) on any path (the PC voice
loop's capture in `voice/listener`, the phone page's `/api/voice`); the PC microphone device is released so another app
can use it; the pages stop their own capture. She stays awake and alive, can still speak, and typed chat still works.

One authority, persisted (`data/mic_switch.json`): it stays off until Eray switches it back, also across a restart. The
pages show this state (`GET /api/lucy/mic`, and a `mic` message pushed on the websocket); nothing else keeps a copy. She
knows it as a fact (`fact_line`, joined into her listening fact by `core/listening`).
"""
from __future__ import annotations

import threading
import time
from typing import Callable

from core.jarvis_log import swallowed as _swallowed

_LOCK = threading.Lock()
_S: dict = {"kapali": False, "since": 0.0, "kaynak": "", "yuklendi": False, "gen": 0}
_LISTENERS: list[Callable[[dict], None]] = []


def _path():
    from core.data_paths import data_file

    return data_file("JARVIS_MIC_SWITCH_FILE", "mic_switch.json")


def _load_locked() -> None:
    """Read the persisted switch once. Missing or unreadable file = listening (the default before this switch)."""
    if _S["yuklendi"]:
        return
    import json

    _S["yuklendi"] = True
    try:
        d = json.loads(_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    if isinstance(d, dict) and d.get("kapali") is True:
        _S["kapali"], _S["since"], _S["kaynak"] = True, float(d.get("since") or 0.0), str(d.get("kaynak") or "")


def is_off() -> bool:
    """True while Eray's microphone switch is off (cheap: called every capture-loop pass)."""
    if _S["yuklendi"]:
        return bool(_S["kapali"])
    with _LOCK:
        _load_locked()
        return bool(_S["kapali"])


def state() -> dict:
    """{"kapali": bool, "since": unix time of the last change (0 = never switched), "kaynak": who switched it}."""
    with _LOCK:
        _load_locked()
        return {"kapali": bool(_S["kapali"]), "since": float(_S["since"]), "kaynak": str(_S["kaynak"])}


def generation() -> int:
    """Counter bumped whenever the switch turns OFF; captures/STT snapshot it to reject old audio after off->on."""
    with _LOCK:
        _load_locked()
        return int(_S.get("gen", 0))


def on_change(fn: Callable[[dict], None]) -> None:
    """Register a publisher (the server pushes the new state to every page). Called with the new `state()`."""
    if fn not in _LISTENERS:
        _LISTENERS.append(fn)


# ---- the input DEVICE's health (slice 6h): a different fact from the switch. The switch is Eray's choice; this says the
# microphone he left ON delivers nothing (Windows sleep/resume, headset unplugged, default device changed) and the listener
# could not get it back. `voice/listener` reports; the pages and her own fact line show it.
_D: dict = {"sorun": False, "since": 0.0, "detay": "", "deneme": 0}


def device_state() -> dict:
    """{"sorun": bool, "since": unix time the trouble began, "detay": short text, "deneme": reopen attempts so far}."""
    with _LOCK:
        return {"sorun": bool(_D["sorun"]), "since": float(_D["since"]), "detay": str(_D["detay"]),
                "deneme": int(_D["deneme"])}


def page_state() -> dict:
    """What the pages show: the switch plus the device's health (`cihaz`). One dict for the endpoint and the websocket."""
    st = state()
    st["cihaz"] = device_state()
    return st


def device_report(ok: bool, detay: str = "", deneme: int = 0, now: float | None = None) -> bool:
    """The listener's report: `ok=False` while the device keeps delivering nothing / will not reopen (`deneme` = attempts),
    `ok=True` once frames arrive again. Returns True when the published state changed (pages are told then)."""
    t = time.time() if now is None else float(now)
    with _LOCK:
        was = bool(_D["sorun"])
        if ok:
            changed = was
            _D.update(sorun=False, since=0.0, detay="", deneme=0)
        else:
            changed = (not was) or int(deneme) != int(_D["deneme"]) and int(deneme) in (3, 10, 30)
            if not was:
                _D["since"] = t
            _D.update(sorun=True, detay=str(detay)[:160], deneme=int(deneme))
    if changed:
        from core import state_periods

        state_periods.note("mic_device", not ok, t, kaynak=str(detay)[:60])   # daily record only
        pub = page_state()
        for fn in list(_LISTENERS):
            try:
                fn(dict(pub))
            except Exception:   # noqa: BLE001 - a publisher must never break the listener
                _swallowed()
    return changed


def set_off(kapali: bool, kaynak: str = "sayfa", now: float | None = None) -> dict:
    """Switch the microphone off (True) or on (False); persisted before the change is published."""
    kapali = bool(kapali)
    t = time.time() if now is None else float(now)
    with _LOCK:
        _load_locked()
        changed = bool(_S["kapali"]) is not kapali
        if changed and kapali:
            _S["gen"] = int(_S.get("gen", 0)) + 1
        if changed:
            _S["kapali"], _S["since"], _S["kaynak"] = kapali, t, str(kaynak or "")
            _D.update(sorun=False, since=0.0, detay="", deneme=0)   # a deliberate switch ends any device trouble record
            try:
                from core.data_paths import atomic_write_json

                atomic_write_json(_path(), {"kapali": kapali, "since": t, "kaynak": _S["kaynak"]})
            except OSError:
                _swallowed()   # the switch still holds for this run; it just may not survive a restart
        st = {"kapali": bool(_S["kapali"]), "since": float(_S["since"]), "kaynak": str(_S["kaynak"])}
    if changed:
        from core import state_periods
        state_periods.note("mic", kapali, t, kaynak=kaynak)   # daily record only (nothing decides from it)
        pub = {**st, "cihaz": device_state()}
        for fn in list(_LISTENERS):
            try:
                fn(dict(pub))
            except Exception:  # noqa: BLE001 — a publisher must never undo the switch
                _swallowed()
    return st


def _sure(sn: float) -> str:
    dk = int(max(0.0, sn) // 60)
    if dk < 1:
        return "az önce"
    if dk < 120:
        return f"{dk} dakikadır"
    return f"{dk // 60} saattir"


def fact_line(now: float | None = None) -> str:
    """Her truthful microphone fact (empty while the microphone is on and delivering: that is the ordinary state)."""
    st = state()
    t = time.time() if now is None else float(now)
    if not st["kapali"]:
        dv = device_state()
        if not dv["sorun"]:
            return ""
        when = _sure(t - dv["since"]) if dv["since"] else "bir süredir"
        return (f"Mikrofon cihazı sana ses vermiyor ({when}; Eray kapatmadı, cihaz yanıt vermiyor: uykudan dönüş, çıkarılan "
                "kulaklık ya da değişen varsayılan cihaz olabilir). Yeniden açmayı deniyorsun; Eray'ı şu an duymuyor "
                "olabilirsin, yazarsa okursun.")
    when = _sure(t - st["since"]) if st["since"] else "bir süredir"
    return (f"Mikrofon kapalı: Eray'ın sesini duymuyorsun ({when}; Eray kendi düğmesinden kapattı, geri açana dek "
            "böyle kalır). Uyanık ve yaşıyorsun, konuşabilirsin; yazarsa okursun.")


def reset_for_tests(restart: bool = False) -> None:
    """Clear the in-memory state. `restart=True` simulates a program restart: the next read loads the file again."""
    with _LOCK:
        _S.update(kapali=False, since=0.0, kaynak="", yuklendi=not restart, gen=0)
        _D.update(sorun=False, since=0.0, detay="", deneme=0)
        if not restart:
            _LISTENERS.clear()
