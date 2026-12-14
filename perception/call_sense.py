"""Call sense: is Eray in a call with a communication app right now, also when its window is in the background?

A SENSE (ADR-073: it turns the world into a fact, nothing here decides): the Windows audio sessions are the evidence.
A communication app (Discord, Teams, Zoom, ...) holding an ACTIVE session is a call; the foreground window title
(`core/mind/initiative.ACTIVITY_PATTERNS`) cannot see that (live 2026-12-08: Discord call with a friend, a YouTube window
in front, the friend's voice only in the speakers).

What Core Audio shows (spike 2026-12-14, `IAudioSessionManager2` on every active endpoint, hand-defined comtypes
interfaces like `tools/desk_system.py` because pycaw is not installed; every COM object lives on the COM owner thread,
`core/com_owner.py`):
- CAPTURE sessions are visible: an app that has the microphone open owns one on the capture endpoint. This is the strong
  evidence (a call keeps its microphone stream open, also while muted or in push-to-talk).
- RENDER sessions are visible: an app that plays audio. Weaker (a message ping also plays), so render-only evidence has to
  be seen over `RENDER_MIN_SPAN_SEC` before it counts.
Both read the session `state` (1 = active). Never raises; off Windows / without comtypes it returns None.
"""
from __future__ import annotations

import logging
import os
import sys
import threading
import time
from dataclasses import dataclass

_LOG = logging.getLogger(__name__)

# Process name (lower, no .exe) -> name Lucy hears. A known-process table is a sense, not a decision.
COMM_APPS: dict[str, str] = {
    "discord": "Discord", "discordptb": "Discord", "discordcanary": "Discord",
    "teams": "Teams", "ms-teams": "Teams", "msteams": "Teams",
    "zoom": "Zoom", "cpthost": "Zoom",
    "whatsapp": "WhatsApp", "whatsapp.root": "WhatsApp",
    "telegram": "Telegram", "skype": "Skype", "slack": "Slack", "webex": "Webex", "atmgr": "Webex",
    "viber": "Viber", "signal": "Signal", "teamspeak": "TeamSpeak", "ts3client_win64": "TeamSpeak",
    "mumble": "Mumble", "lync": "Skype for Business", "line": "LINE", "facetime": "FaceTime",
}

CACHE_SEC = 4.0              # engineering: one Core Audio sweep per few seconds, however often it is asked
HOLD_SEC = 25.0              # engineering: silence between sentences must not end a call (streams idle briefly)
RENDER_MIN_SPAN_SEC = 6.0    # engineering: a ping plays 1-2 s; render-only evidence must span longer to be a call
_STATE_ACTIVE = 1            # AudioSessionStateActive


@dataclass(frozen=True)
class Call:
    app: str          # "Discord"
    evidence: str     # "mikrofon" (capture session active) | "ses" (render session active, sustained)


_LOCK = threading.Lock()
_S: dict = {"at": 0.0, "call": None, "render_since": {}, "last": {}, "reader": None}


def set_reader(fn) -> None:
    """Tests: `fn() -> list[dict(proc, flow, state)]` replaces the Core Audio read (None restores it)."""
    with _LOCK:
        _S["reader"] = fn
        _S["at"] = 0.0
        _S["call"] = None
        _S["render_since"] = {}
        _S["last"] = {}


def _ifaces() -> dict:
    """IAudioSessionManager2 and friends (hand-defined; vtable order is the documented one). Built once."""
    cache = _ifaces.__dict__.setdefault("c", {})
    if cache:
        return cache
    from ctypes import HRESULT, POINTER, c_int, c_uint
    from ctypes import wintypes as w

    from comtypes import COMMETHOD, GUID, IUnknown

    class IAudioSessionControl(IUnknown):
        _iid_ = GUID("{F4B1A599-7266-4319-A8CA-E70ACB11E8CD}")
        _methods_ = (   # type: ignore[assignment]
            COMMETHOD([], HRESULT, "GetState", (["out"], POINTER(c_int), "pRetVal")),
            COMMETHOD([], HRESULT, "GetDisplayName", (["out"], POINTER(w.LPWSTR), "pRetVal")),
            COMMETHOD([], HRESULT, "SetDisplayName", (["in"], w.LPCWSTR, "Value"), (["in"], POINTER(GUID), "ctx")),
            COMMETHOD([], HRESULT, "GetIconPath", (["out"], POINTER(w.LPWSTR), "pRetVal")),
            COMMETHOD([], HRESULT, "SetIconPath", (["in"], w.LPCWSTR, "Value"), (["in"], POINTER(GUID), "ctx")),
            COMMETHOD([], HRESULT, "GetGroupingParam", (["out"], POINTER(GUID), "pRetVal")),
            COMMETHOD([], HRESULT, "SetGroupingParam", (["in"], POINTER(GUID), "Override"), (["in"], POINTER(GUID), "ctx")),
            COMMETHOD([], HRESULT, "RegisterAudioSessionNotification", (["in"], w.LPVOID, "n")),
            COMMETHOD([], HRESULT, "UnregisterAudioSessionNotification", (["in"], w.LPVOID, "n")),
        )

    class IAudioSessionControl2(IAudioSessionControl):
        _iid_ = GUID("{BFB7FF88-7239-4FC9-8FA2-07C950BE9C6D}")
        _methods_ = (   # type: ignore[assignment]
            COMMETHOD([], HRESULT, "GetSessionIdentifier", (["out"], POINTER(w.LPWSTR), "pRetVal")),
            COMMETHOD([], HRESULT, "GetSessionInstanceIdentifier", (["out"], POINTER(w.LPWSTR), "pRetVal")),
            COMMETHOD([], HRESULT, "GetProcessId", (["out"], POINTER(w.DWORD), "pRetVal")),
            COMMETHOD([], HRESULT, "IsSystemSoundsSession"),
            COMMETHOD([], HRESULT, "SetDuckingPreference", (["in"], c_int, "optOut")),
        )

    class IAudioSessionEnumerator(IUnknown):
        _iid_ = GUID("{E2F5BB11-0570-40CA-ACDD-3AA01277DEE8}")
        _methods_ = (   # type: ignore[assignment]
            COMMETHOD([], HRESULT, "GetCount", (["out"], POINTER(c_int), "SessionCount")),
            COMMETHOD([], HRESULT, "GetSession", (["in"], c_int, "SessionCount"),
                      (["out"], POINTER(POINTER(IAudioSessionControl)), "Session")),
        )

    class IAudioSessionManager2(IUnknown):
        _iid_ = GUID("{77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F}")
        _methods_ = (   # type: ignore[assignment]
            COMMETHOD([], HRESULT, "GetAudioSessionControl"),     # IAudioSessionManager slots keep the positions
            COMMETHOD([], HRESULT, "GetSimpleAudioVolume"),
            COMMETHOD([], HRESULT, "GetSessionEnumerator", (["out"], POINTER(POINTER(IAudioSessionEnumerator)), "SessionEnum")),
            COMMETHOD([], HRESULT, "RegisterSessionNotification", (["in"], w.LPVOID, "n")),
            COMMETHOD([], HRESULT, "UnregisterSessionNotification", (["in"], w.LPVOID, "n")),
            COMMETHOD([], HRESULT, "RegisterDuckNotification", (["in"], w.LPCWSTR, "id"), (["in"], w.LPVOID, "n")),
            COMMETHOD([], HRESULT, "UnregisterDuckNotification", (["in"], w.LPVOID, "n")),
        )

    cache.update(c2=IAudioSessionControl2, mgr=IAudioSessionManager2, count=c_uint)
    return cache


def _process_name(pid: int) -> str:
    if not pid:
        return ""
    try:
        import psutil

        return psutil.Process(int(pid)).name().lower().removesuffix(".exe")
    except Exception:   # noqa: BLE001 — gone / access denied: an unnamed session is simply not evidence
        return ""


def _read_core_audio() -> list[dict]:
    """[{proc, flow: render|capture, state}] over every active endpoint. On the COM owner thread; plain values out."""
    from tools import desk_system

    def work() -> list[dict]:
        from comtypes import CLSCTX_ALL, CoCreateInstance

        base = desk_system._audio_ifaces()
        mine = _ifaces()
        enum = CoCreateInstance(base["clsid_enum"], base["enum"], CLSCTX_ALL)
        out: list[dict] = []
        for flow, name in ((0, "render"), (1, "capture")):
            coll = enum.EnumAudioEndpoints(flow, 1)   # DEVICE_STATE_ACTIVE
            for i in range(coll.GetCount()):
                dev = coll.Item(i)
                try:
                    mgr = dev.Activate(mine["mgr"]._iid_, CLSCTX_ALL, None).QueryInterface(mine["mgr"])
                    sessions = mgr.GetSessionEnumerator()
                    for j in range(sessions.GetCount()):
                        ctl = sessions.GetSession(j).QueryInterface(mine["c2"])
                        out.append({"proc": _process_name(int(ctl.GetProcessId())), "flow": name,
                                    "state": int(ctl.GetState())})
                except Exception:   # noqa: BLE001 — one endpoint that refuses must not hide the others
                    _LOG.debug("call_sense: endpoint %s unreadable", i, exc_info=True)
        return out

    from core import com_owner

    return com_owner.run(work, timeout=4.0)


def _read() -> list[dict] | None:
    with _LOCK:
        reader = _S["reader"]
    if reader is not None:
        return list(reader())
    if sys.platform != "win32" or os.environ.get("JARVIS_CALL_SENSE", "1") == "0":   # =0: tests / headless
        return None
    return _read_core_audio()


def _evaluate(rows: list[dict], now: float) -> Call | None:
    """Pure over the session rows + the render-evidence memory in `_S`; the hold keeps the last call alive briefly."""
    mic: dict[str, float] = {}
    render: set[str] = set()
    for r in rows:
        app = COMM_APPS.get(str(r.get("proc") or "").lower())
        if not app or int(r.get("state", 0)) != _STATE_ACTIVE:
            continue
        if r.get("flow") == "capture":
            mic[app] = now
        else:
            render.add(app)
    since = _S["render_since"]
    for app in list(since):
        if app not in render:
            del since[app]
    for app in render:
        since.setdefault(app, now)
    found: tuple[str, str] | None = None
    if mic:
        found = (sorted(mic)[0], "mikrofon")
    else:
        sustained = sorted(a for a in render if now - since[a] >= RENDER_MIN_SPAN_SEC)
        if sustained:
            found = (sustained[0], "ses")
    last = _S["last"]
    if found:
        last.update(app=found[0], evidence=found[1], at=now)
        return Call(*found)
    if last and now - last.get("at", -1e9) < HOLD_SEC:
        return Call(last["app"], last["evidence"])
    last.clear()
    return None


def current(now: float | None = None) -> Call | None:
    """The call Eray is in (app + which evidence), or None. Cached `CACHE_SEC`; never raises; None headless/off Windows."""
    now = time.monotonic() if now is None else now
    with _LOCK:
        if _S["at"] and 0.0 <= now - _S["at"] < CACHE_SEC:
            return _S["call"]
    try:
        rows = _read()
    except Exception:   # noqa: BLE001 — a sense that cannot read says nothing (a stale cache would be a false fact)
        _LOG.debug("call_sense: read failed", exc_info=True)
        rows = None
    with _LOCK:
        _S["at"] = now
        _S["call"] = _evaluate(rows, now) if rows is not None else None
        return _S["call"]


def app_name(now: float | None = None) -> str:
    c = current(now)
    return c.app if c else ""
