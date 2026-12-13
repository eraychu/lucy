"""Kernel anti-cheat sense: "a protected game is running right now" (PLAY_LOOP_DESIGN AM-1, a HARD LIMIT Eray set so his
account is never put at risk; not a decision about Lucy's behaviour).

Read-only. Two reads, and neither opens a handle to any game:
- the Service Control Manager's status of named services (`OpenSCManager` + `QueryServiceStatusEx`; the service is only
  asked for its state), and
- a toolhelp process snapshot (process names only).

Two tables (sensor data like a signature table, not a game list in her mind):
- ON-DEMAND services run only while their game runs (EasyAntiCheat, BattlEye, FACEIT ...): running = a protected game is
  running.
- ALWAYS-ON services run from boot (Riot Vanguard `vgc`) even with no game open: the service running AND one of the process
  names it guards (prefixes, case-insensitive) running = a protected game is running. `vgc` alone is NOT a game.
The built-in tables below are a floor: the config keys `play.kernel_ac_on_demand` / `play.kernel_ac_guarded` (JSON text)
can only ADD entries, so no setting or environment variable can switch the limit off (Eray loosens it by his own word,
in code, or not at all).

API
- `facts() -> dict`: plain names, see `_empty`. Never raises.
- `protected_game() -> str`: "" or the name that makes it true (the on-demand service, else the guarded process).
- `refusal() -> str`: "" or the fact line the input layers return instead of sending anything.
- Unknown / unreadable is reported as unknown (`facts()["unknown"]`) and is NOT blocking. Exception: an always-on service
  that could not be read while one of its guarded processes IS running counts as protected (the process is the read; a
  stopped service is a different, known answer).

Engineering: one reading is reused for `CACHE_SEC` (measured 2026-12-13: a fresh reading costs about 0.5 ms with 340
processes, but one per injected input EVENT is still wasteful; one second is far below the time a game needs to start).
The input layers read FRESH (`fresh=True`) at the start of every call and use the cached reading between the events of a
running call. Tests swap `_scm_reader` / `_proc_reader` / `_clock` and call `reset()`.
"""
from __future__ import annotations

import ctypes
import json
import re
import sys
import threading
import time

from core.jarvis_log import swallowed as _swallowed

_OK = sys.platform == "win32"

CACHE_SEC = 1.0   # engineering: how long one reading is reused (see the module docstring)

# The floor (AM-1 defaults). Config can add to these, never remove.
DEFAULT_ON_DEMAND = ("EasyAntiCheat", "EasyAntiCheat_EOS", "BEService", "FACEIT")
DEFAULT_GUARDED = {"vgc": ("VALORANT", "League of Legends", "LeagueClient")}

RUNNING, STOPPED, ABSENT, UNKNOWN = "running", "stopped", "absent", "unknown"

_ERROR_SERVICE_DOES_NOT_EXIST = 1060


# ----------------------------------------------------------------------------- tables
def _json(key: str):
    try:
        from core import config

        return json.loads(str(config.get(key) or "").strip() or "null")
    except Exception:  # noqa: BLE001 — a bad config text leaves the floor in force
        _swallowed()
        return None


def tables() -> tuple:
    """(on_demand service names, {always-on service: guarded process prefixes}) = the floor plus the config additions."""
    on_demand = list(DEFAULT_ON_DEMAND)
    extra = _json("play.kernel_ac_on_demand")
    if isinstance(extra, list):
        on_demand += [str(s).strip() for s in extra if str(s).strip() and str(s).strip() not in on_demand]
    guarded = {k: list(v) for k, v in DEFAULT_GUARDED.items()}
    more = _json("play.kernel_ac_guarded")
    if isinstance(more, dict):
        for svc, prefixes in more.items():
            if not str(svc).strip() or not isinstance(prefixes, (list, tuple)):
                continue
            have = guarded.setdefault(str(svc).strip(), [])
            have += [str(p).strip() for p in prefixes if str(p).strip() and str(p).strip().lower() not in
                     [h.lower() for h in have]]
    return tuple(on_demand), {k: tuple(v) for k, v in guarded.items()}


# ----------------------------------------------------------------------------- readers (tests swap these)
class _SSP(ctypes.Structure):
    _fields_ = [(n, ctypes.c_uint32) for n in ("dwServiceType", "dwCurrentState", "dwControlsAccepted", "dwWin32ExitCode",
                                               "dwServiceSpecificExitCode", "dwCheckPoint", "dwWaitHint",
                                               "dwProcessId", "dwServiceFlags")]


def _real_scm_reader(names) -> dict:
    """{service: running | stopped | absent | unknown}. No process handle; the SCM is only asked for a status."""
    out = {n: UNKNOWN for n in names}
    if not _OK or not names:
        return out
    adv = ctypes.WinDLL("advapi32", use_last_error=True)
    vp = ctypes.c_void_p
    adv.OpenSCManagerW.restype = vp
    adv.OpenSCManagerW.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint32]
    adv.OpenServiceW.restype = vp
    adv.OpenServiceW.argtypes = [vp, ctypes.c_wchar_p, ctypes.c_uint32]
    adv.QueryServiceStatusEx.restype = ctypes.c_int
    adv.QueryServiceStatusEx.argtypes = [vp, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32,
                                         ctypes.POINTER(ctypes.c_uint32)]
    adv.CloseServiceHandle.restype = ctypes.c_int
    adv.CloseServiceHandle.argtypes = [vp]
    scm = adv.OpenSCManagerW(None, None, 0x0001)          # SC_MANAGER_CONNECT
    if not scm:
        return out
    try:
        for n in names:
            h = adv.OpenServiceW(scm, n, 0x0004)          # SERVICE_QUERY_STATUS
            if not h:
                out[n] = ABSENT if ctypes.get_last_error() == _ERROR_SERVICE_DOES_NOT_EXIST else UNKNOWN
                continue
            try:
                ssp, need = _SSP(), ctypes.c_uint32(0)
                if adv.QueryServiceStatusEx(h, 0, ctypes.byref(ssp), ctypes.sizeof(ssp), ctypes.byref(need)):   # SC_STATUS_PROCESS_INFO
                    # anything but SERVICE_STOPPED (1) counts as up: start / stop pending are a game starting or closing
                    out[n] = STOPPED if ssp.dwCurrentState == 1 else RUNNING
            finally:
                adv.CloseServiceHandle(h)
    finally:
        adv.CloseServiceHandle(scm)
    return out


def _real_proc_reader():
    """Executable names of the running processes (toolhelp snapshot), or None when it could not be read."""
    if not _OK:
        return None
    from ctypes import wintypes as w

    class PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [("dwSize", w.DWORD), ("cntUsage", w.DWORD), ("th32ProcessID", w.DWORD),
                    ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", w.DWORD), ("cntThreads", w.DWORD),
                    ("th32ParentProcessID", w.DWORD), ("pcPriClassBase", w.LONG), ("dwFlags", w.DWORD),
                    ("szExeFile", ctypes.c_wchar * 260)]

    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
    k.CreateToolhelp32Snapshot.argtypes = [w.DWORD, w.DWORD]
    k.Process32FirstW.restype = w.BOOL
    k.Process32FirstW.argtypes = [ctypes.c_void_p, ctypes.POINTER(PROCESSENTRY32W)]
    k.Process32NextW.restype = w.BOOL
    k.Process32NextW.argtypes = [ctypes.c_void_p, ctypes.POINTER(PROCESSENTRY32W)]
    k.CloseHandle.argtypes = [ctypes.c_void_p]
    snap = k.CreateToolhelp32Snapshot(0x00000002, 0)       # TH32CS_SNAPPROCESS
    if not snap or snap == ctypes.c_void_p(-1).value:
        return None
    names: list = []
    try:
        e = PROCESSENTRY32W()
        e.dwSize = ctypes.sizeof(e)
        ok = k.Process32FirstW(snap, ctypes.byref(e))
        while ok:
            names.append(e.szExeFile)
            ok = k.Process32NextW(snap, ctypes.byref(e))
    finally:
        k.CloseHandle(snap)
    return names


_scm_reader = _real_scm_reader
_proc_reader = _real_proc_reader
_clock = time.monotonic

_LOCK = threading.Lock()
_cache: dict = {"at": None, "facts": None}


def reset() -> None:
    """Drop the cached reading (tests; and the start of a play session)."""
    with _LOCK:
        _cache["at"] = None
        _cache["facts"] = None


# ----------------------------------------------------------------------------- the sense
def _empty() -> dict:
    return {"on_demand_running": [], "always_on_running": [], "guarded_processes": [], "unknown": [], "protected": ""}


def _read() -> dict:
    on_demand, guarded = tables()
    f = _empty()
    names = list(on_demand) + [s for s in guarded if s not in on_demand]
    try:
        state = dict(_scm_reader(names) or {})
    except Exception:  # noqa: BLE001 — the SCM could not be read: unknown, not blocking
        _swallowed()
        state = {}
    for s in names:
        if state.get(s, UNKNOWN) == UNKNOWN:
            f["unknown"].append(f"hizmet:{s}")
    f["on_demand_running"] = [s for s in on_demand if state.get(s) == RUNNING]
    f["always_on_running"] = [s for s in guarded if state.get(s) == RUNNING]
    # processes: needed only when an always-on service is up or could not be read (a stopped / absent service cannot guard)
    need_procs = [s for s in guarded if state.get(s, UNKNOWN) in (RUNNING, UNKNOWN)]
    procs = None
    if need_procs:
        try:
            procs = _proc_reader()
        except Exception:  # noqa: BLE001
            _swallowed()
            procs = None
        if procs is None:
            f["unknown"].append("süreçler")
    unreadable_guard = ""
    if procs is not None:
        for svc in need_procs:
            hits = sorted({p for p in procs for pre in guarded[svc] if str(p).lower().startswith(pre.lower())})
            f["guarded_processes"] += [h for h in hits if h not in f["guarded_processes"]]
            if hits and state.get(svc, UNKNOWN) == UNKNOWN and not unreadable_guard:
                unreadable_guard = hits[0]    # the service was unreadable but its game process is running
    if f["on_demand_running"]:
        f["protected"] = f["on_demand_running"][0]
    else:
        for svc in f["always_on_running"]:
            hits = [p for p in f["guarded_processes"] if any(p.lower().startswith(pre.lower()) for pre in guarded[svc])]
            if hits:
                f["protected"] = hits[0]
                break
        if not f["protected"] and unreadable_guard:
            f["protected"] = unreadable_guard
    return f


def facts(fresh: bool = False) -> dict:
    """The current reading (cached `CACHE_SEC`, `fresh` reads again): which on-demand / always-on services run, which
    guarded processes run, what could not be read, and `protected` (see `protected_game`). A copy; never raises."""
    try:
        with _LOCK:
            now = _clock()
            at = _cache["at"]
            if fresh or at is None or now - at >= CACHE_SEC or now < at:
                _cache["facts"] = _read()
                _cache["at"] = now
            f = _cache["facts"]
        return {k: (list(v) if isinstance(v, list) else v) for k, v in f.items()}
    except Exception:  # noqa: BLE001 — unreadable = not blocking
        _swallowed()
        out = _empty()
        out["unknown"].append("okuma hatası")
        return out


def protected_game(fresh: bool = False) -> str:
    """"" when no kernel-anti-cheat-protected game is running (or it could not be read), else the name that makes it true."""
    return str(facts(fresh).get("protected") or "")


def refusal_line(name: str, why: str = "") -> str:
    """The fact line. `why` (optional) is one short sentence naming what in this call was refused."""
    line = f"YAPILMADI — çekirdek hile korumalı bir oyun açık ({name}); fare ve klavye girdisi gönderilmez."
    return f"{line} {why}".rstrip() if why else line


def refusal(fresh: bool = False) -> str:
    """"" or the fact line an input layer returns INSTEAD of sending anything. No override exists."""
    name = protected_game(fresh)
    return refusal_line(name) if name else ""


# ----------------------------------------------------------------------------- the game's own process
def is_game_process(proc: str, fresh: bool = False) -> bool:
    """True when `proc` (an executable name, any case) is a process of the running protected game: a guarded process of an
    always-on service that is up (VALORANT-Win64-Shipping.exe ...) or the protected name itself. An on-demand service
    (EasyAntiCheat ...) names no process, so a game it protects is not recognised by name here. Never raises."""
    try:
        p = str(proc or "").strip().lower()
        if not p:
            return False
        f = facts(fresh)
        if not f.get("protected"):
            return False
        if p == str(f["protected"]).lower() or p in [str(g).lower() for g in f.get("guarded_processes", [])]:
            return True
        _, guarded = tables()
        return any(p.startswith(pre.lower()) for svc in f.get("always_on_running", []) for pre in guarded.get(svc, ()))
    except Exception:  # noqa: BLE001 — unreadable = not recognised
        _swallowed()
        return False


# ----------------------------------------------------------------------------- scripts that would send input
# Format / safety work on the TEXT of a script (like a secret scan), not an understanding decision: a script that names a
# synthetic-input, cursor or foreground-grab API cannot run while a protected game is up. Compared on a squashed copy
# (lower case, no whitespace, quotes, backticks, "+" or "^"), so `Send` + `Keys`, `S`endKeys and "Send Keys" all match.
_SCRIPT_MARKERS = (
    "sendkeys", "appactivate", "sendinput", "keybd_event", "mouse_event", "setcursorpos", "setphysicalcursorpos",
    "clipcursor", "cursor]::position", "cursor]::clip", "forms.cursor", "setforegroundwindow", "switchtothiswindow",
    "allowsetforegroundwindow", "bringwindowtotop", "setactivewindow", "attachthreadinput", "nircmd", "autohotkey",
    ".ahk", "pyautogui", "pydirectinput", "pyn" "put",   # split: the injection-site scan must not read data as a call
)
_MSG_MARKERS = ("postmessage", "sendmessage")   # only with a key / char / mouse message named next to them
_MSG_KINDS = ("wm_key", "wm_char", "wm_mouse", "wm_lbutton", "wm_rbutton", "wm_mbutton", "wm_syskey", "0x100", "0x101",
              "0x102", "0x200", "0x201", "0x202", "0x204", "0x205")
_ENCODED = re.compile(r"(?:^|\s)[-/]e(?:c|n[a-z]*)?\s+[a-z0-9+/=]{24,}")   # -e, -ec, -en.. -encodedcommand (any prefix)
_DECODE_RUN = re.compile(r"\b(?:iex|invoke-expression)\b")


def script_input_marker(text: str) -> str:
    """"" or the first thing in the script text that would send input / move the cursor / force the foreground (or hides
    the script from this scan). Pure text; no game is read."""
    low = str(text or "").lower()
    if not low.strip():
        return ""
    sq = re.sub(r"[`'\"+^\s]", "", low)
    for m in _SCRIPT_MARKERS:
        if m in sq:
            return m
    if any(m in sq for m in _MSG_MARKERS):
        kind = next((k for k in _MSG_KINDS if k in sq), "")
        if kind:
            return "postmessage/sendmessage + " + kind
    if _ENCODED.search(low):
        return "encoded command (cannot be read)"
    if "frombase64string" in sq and _DECODE_RUN.search(low):
        return "decoded text run as a script (cannot be read)"
    return ""


def script_refusal(text: str, fresh: bool = True) -> str:
    """"" or the refusal line (with the reason) for a script that would send input while a protected game runs. The text
    is scanned first (cheap); the game is read only when it matched. Scripts without a marker are never refused here."""
    marker = script_input_marker(text)
    if not marker:
        return ""
    name = protected_game(fresh)
    if not name:
        return ""
    return refusal_line(name, f"Bu betik girdi/imleç/ön plan işlemi içeriyor ({marker}); çalıştırılmadı. "
                              "Girdi göndermeyen komutlar çalışır.")
