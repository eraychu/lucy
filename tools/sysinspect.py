"""Strictly read-only system inspection (K8): processes, services, startup entries,
disk/memory, installed apps, recent errors.

No writes, no network. Every string that may carry a secret (command lines, env-like
values, paths with tokens) goes through `scrub` before it leaves this module. Data
sources are injectable so tests never touch the real machine. No core/arac declaration
here (T12b declares the tool).
"""
from __future__ import annotations

import logging
import os
import re
import subprocess
import sys
from collections.abc import Callable, Iterable, Mapping
from typing import Any
from core import config

_LOG = logging.getLogger(__name__)

LIST_LIMIT = config.get("sysinspect.list_limit")          # engineering limit (ADR-044): output size, not behaviour
STR_LIMIT = config.get("sysinspect.str_limit")           # engineering limit (ADR-044)
EVENT_QUERY_TIMEOUT_S = config.get("sysinspect.event_query_timeout_sec")  # engineering limit (ADR-044)

_MASK = "[gizli]"

# formatting/redaction only (ADR-043): these regexes mask secret shapes, they never decide behaviour.
# Keys whose value is a secret. "Strong" keys may take their value after plain whitespace even in prose
# ("password hunter2"); weak ones (session, auth, cookie, sig...) only after = / : or as a --flag, so event
# text like "Session 0 terminated" stays readable.
_STRONG_KEYS = (
    r"pass(?:word|wd|phrase)?|pwd|secret|token|api[_-]?key|apikey|credential|private[_-]?key|access[_-]?key|"
    r"parola|şifre|sifre"
)
_KEYS = rf"{_STRONG_KEYS}|auth(?:orization)?|bearer|session|cookie|sig(?:nature)?|sas"
_VAL = r"(?!\[gizli)(\"[^\"]*\"|'[^']*'|[^\s\"']+)"  # never re-mask an existing mask
# key=value / key: value / "key": "value" (JSON) / /key:value
_KV_RE = re.compile(rf"(?i)((?:--?|/)?[\w.-]*(?:{_KEYS})[\w.-]*[\"']?)(\s*[=:]\s*){_VAL}")
# --key value / -key value (flag form; the next token is the value unless it is another flag)
_FLAG_RE = re.compile(rf"(?i)((?:--?|/)[\w.-]*(?:{_KEYS})[\w.-]*)(\s+)(?![-/]){_VAL}")
# strong key word followed by its value in prose
_PROSE_RE = re.compile(rf"(?i)(\b[\w.-]*(?:{_STRONG_KEYS})\b)(\s+)(?![-/]){_VAL}")
_BEARER_RE = re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/=-]{8,}")
_URL_CRED_RE = re.compile(r"(?i)\b([a-z][a-z0-9+.-]*://)([^/\s:@]+):([^\s@]+)@")
_URL_QUERY_RE = re.compile(rf"(?i)([?&#][\w.-]*(?:{_KEYS}|code|key)[\w.-]*=)(?!\[gizli)[^&#\s]+")
_LONG_TOKEN_RE = re.compile(r"\b(?=[A-Za-z0-9_-]*\d)(?=[A-Za-z0-9_-]*[A-Za-z])[A-Za-z0-9_-]{32,}\b")
_GUARD = " \x00"  # makes core redact skip its whole-text "looks like a password" guess (see _redact)


def _redact(t: str) -> str:
    """core.secret_filter.redact for in-text secrets (keys, JWT, IBAN, card, TC) WITHOUT its whole-text
    password heuristic, which would mask plain process names such as "RuntimeBroker.exe"."""
    try:
        from core.secret_filter import redact
    except Exception:  # noqa: BLE001 - own patterns below still apply
        return t
    out = redact(t + _GUARD)
    return out[: -len(_GUARD)] if out.endswith(_GUARD) else out.translate({0: None}).rstrip()


def scrub(text: Any, limit: int | None = STR_LIMIT) -> str:
    """Mask secret-looking spans and bound the length (`limit=None`: no bound). Always returns a str.
    The single scrub for sysinspect output and evidence notes."""
    t = str(text if text is not None else "")
    if not t:
        return ""
    t = _redact(t)
    t = _URL_CRED_RE.sub(lambda m: f"{m.group(1)}{_MASK}@", t)
    t = _URL_QUERY_RE.sub(lambda m: m.group(1) + _MASK, t)
    t = _BEARER_RE.sub(lambda m: f"{m.group(1)} {_MASK}", t)
    t = _KV_RE.sub(lambda m: f"{m.group(1)}{m.group(2)}{_MASK}", t)
    t = _FLAG_RE.sub(lambda m: f"{m.group(1)}{m.group(2)}{_MASK}", t)
    t = _PROSE_RE.sub(lambda m: f"{m.group(1)}{m.group(2)}{_MASK}", t)
    t = _LONG_TOKEN_RE.sub(_MASK, t)
    if limit is not None and len(t) > limit:
        t = t[:limit] + "..."
    return t


def scrub_path(path: Any) -> str:
    """Scrub a filesystem path (token-looking segments are masked; user name is kept: it is local info)."""
    return scrub(path)


def _cap(items: Iterable[Any], limit: int = LIST_LIMIT) -> list[Any]:
    out: list[Any] = []
    for it in items:
        if len(out) >= limit:
            break
        out.append(it)
    return out


def _safe(fn: Callable[[], Any], default: Any) -> Any:
    try:
        return fn()
    except Exception as exc:  # noqa: BLE001 - inspection must never raise to the caller
        _LOG.debug("sysinspect source failed: %s", exc)
        return default


# --------------------------------------------------------------------------- sources
def _src_processes() -> list[Mapping[str, Any]]:
    import psutil

    out: list[Mapping[str, Any]] = []
    for p in psutil.process_iter(["pid", "name", "exe", "cmdline", "ppid", "username", "create_time"]):
        try:
            out.append(dict(p.info))
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            continue
    return out


def _src_services() -> list[Mapping[str, Any]]:
    import psutil

    if not hasattr(psutil, "win_service_iter"):
        return []
    out: list[Mapping[str, Any]] = []
    for s in psutil.win_service_iter():
        try:
            d = s.as_dict()
            out.append({
                "name": d.get("name", ""), "display_name": d.get("display_name", ""),
                "status": d.get("status", ""), "start_type": d.get("start_type", ""),
                "binpath": d.get("binpath", ""),
            })
        except Exception:  # noqa: BLE001 - one broken service must not hide the rest
            continue
    return out


_RUN_KEYS = (
    ("HKCU", r"Software\Microsoft\Windows\CurrentVersion\Run"),
    ("HKLM", r"Software\Microsoft\Windows\CurrentVersion\Run"),
    ("HKLM", r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Run"),
)
_UNINSTALL_KEYS = (
    ("HKLM", r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
    ("HKLM", r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
    ("HKCU", r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
)


def _src_startup() -> list[Mapping[str, Any]]:
    out: list[Mapping[str, Any]] = []
    if sys.platform == "win32":
        import winreg

        for hive, sub in _RUN_KEYS:
            root = winreg.HKEY_CURRENT_USER if hive == "HKCU" else winreg.HKEY_LOCAL_MACHINE
            try:
                with winreg.OpenKey(root, sub, 0, winreg.KEY_READ) as k:
                    i = 0
                    while True:
                        try:
                            name, val, _t = winreg.EnumValue(k, i)
                        except OSError:
                            break
                        out.append({"source": f"{hive}\\Run", "name": name, "command": str(val)})
                        i += 1
            except OSError:
                continue
        folders = [
            os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs\Startup"),
            os.path.join(os.environ.get("PROGRAMDATA", ""), r"Microsoft\Windows\Start Menu\Programs\StartUp"),
        ]
        for fo in folders:
            if fo and os.path.isdir(fo):
                for fn in os.listdir(fo):
                    out.append({"source": "startup-folder", "name": fn, "command": os.path.join(fo, fn)})
    return out


def _src_apps() -> list[Mapping[str, Any]]:
    out: list[Mapping[str, Any]] = []
    if sys.platform != "win32":
        return out
    import winreg

    for hive, sub in _UNINSTALL_KEYS:
        root = winreg.HKEY_CURRENT_USER if hive == "HKCU" else winreg.HKEY_LOCAL_MACHINE
        try:
            with winreg.OpenKey(root, sub, 0, winreg.KEY_READ) as k:
                n = winreg.QueryInfoKey(k)[0]
                for i in range(n):
                    try:
                        with winreg.OpenKey(k, winreg.EnumKey(k, i)) as sk:
                            def val(v: str, _sk: Any = sk) -> str:
                                try:
                                    return str(winreg.QueryValueEx(_sk, v)[0])
                                except OSError:
                                    return ""
                            name = val("DisplayName")
                            if name:
                                out.append({"name": name, "version": val("DisplayVersion"),
                                            "publisher": val("Publisher")})
                    except OSError:
                        continue
        except OSError:
            continue
    return out


def _src_disks() -> list[Mapping[str, Any]]:
    import psutil

    out: list[Mapping[str, Any]] = []
    for part in psutil.disk_partitions(all=False):
        try:
            u = psutil.disk_usage(part.mountpoint)
        except (OSError, PermissionError):
            continue
        out.append({"mount": part.mountpoint, "fstype": part.fstype, "total": u.total,
                    "used": u.used, "free": u.free, "percent": u.percent})
    return out


def _src_memory() -> Mapping[str, Any]:
    import psutil

    v, s = psutil.virtual_memory(), psutil.swap_memory()
    return {"total": v.total, "available": v.available, "percent": v.percent,
            "swap_total": s.total, "swap_used": s.used}


def _src_errors(limit: int) -> list[Mapping[str, Any]]:
    """Recent Windows System/Application errors via wevtutil (read-only query, local)."""
    if sys.platform != "win32":
        return []
    out: list[Mapping[str, Any]] = []
    for log in ("System", "Application"):
        proc = subprocess.run(  # noqa: S603 - fixed argv, read-only query
            ["wevtutil", "qe", log, f"/c:{int(limit)}", "/rd:true", "/f:text",
             "/q:*[System[(Level=1 or Level=2)]]"],
            capture_output=True, text=True, timeout=EVENT_QUERY_TIMEOUT_S, check=False,
        )
        out.extend(_parse_wevtutil(proc.stdout or "", log))
    return out


def _parse_wevtutil(text: str, log: str) -> list[Mapping[str, Any]]:
    events: list[dict[str, Any]] = []
    cur: dict[str, Any] | None = None
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("Event["):
            cur = {"log": log, "source": "", "date": "", "message": ""}
            events.append(cur)
        elif cur is not None:
            if s.startswith("Source:"):
                cur["source"] = s[7:].strip()
            elif s.startswith("Date:"):
                cur["date"] = s[5:].strip()
            elif s.startswith("Description:"):
                cur["message"] = ""
                cur["_in_desc"] = True
            elif cur.get("_in_desc") and s:
                cur["message"] = (cur["message"] + " " + s).strip()
    for e in events:
        e.pop("_in_desc", None)
    return list(events)


# --------------------------------------------------------------------------- public API
class SysInspect:
    """Read-only inspector. Pass fakes in `sources` to test: keys processes, services,
    startup, apps, disks, memory, errors (callable taking `limit`)."""

    def __init__(self, sources: Mapping[str, Callable[..., Any]] | None = None) -> None:
        self._src: dict[str, Callable[..., Any]] = {
            "processes": _src_processes, "services": _src_services, "startup": _src_startup,
            "apps": _src_apps, "disks": _src_disks, "memory": _src_memory, "errors": _src_errors,
        }
        if sources:
            self._src.update(sources)

    def processes(self, name_filter: str = "", limit: int = LIST_LIMIT) -> list[dict[str, Any]]:
        raw = _safe(self._src["processes"], [])
        nf = name_filter.lower()
        rows = []
        for p in raw:
            name = str(p.get("name") or "")
            if nf and nf not in name.lower():
                continue
            cmd = p.get("cmdline")
            cmdline = " ".join(str(c) for c in cmd) if isinstance(cmd, (list, tuple)) else str(cmd or "")
            rows.append({
                "pid": p.get("pid"), "name": scrub(name), "exe": scrub_path(p.get("exe") or ""),
                "cmdline": scrub(cmdline), "ppid": p.get("ppid"), "user": scrub(p.get("username") or ""),
            })
        return _cap(rows, limit)

    def services(self, state: str = "", limit: int = LIST_LIMIT) -> list[dict[str, Any]]:
        raw = _safe(self._src["services"], [])
        st = state.lower()
        rows = [{
            "name": scrub(s.get("name")), "display_name": scrub(s.get("display_name")),
            "status": str(s.get("status") or ""), "start_type": str(s.get("start_type") or ""),
            "binpath": scrub(s.get("binpath") or ""),
        } for s in raw if not st or st == str(s.get("status") or "").lower()]
        return _cap(rows, limit)

    def startup_entries(self, limit: int = LIST_LIMIT) -> list[dict[str, str]]:
        raw = _safe(self._src["startup"], [])
        return _cap(({"source": str(e.get("source") or ""), "name": scrub(e.get("name")),
                      "command": scrub(e.get("command"))} for e in raw), limit)

    def installed_apps(self, name_filter: str = "", limit: int = LIST_LIMIT) -> list[dict[str, str]]:
        raw = _safe(self._src["apps"], [])
        nf = name_filter.lower()
        seen: set[tuple[str, str]] = set()
        rows = []
        for a in raw:
            name, ver = str(a.get("name") or ""), str(a.get("version") or "")
            if (nf and nf not in name.lower()) or (name, ver) in seen:
                continue
            seen.add((name, ver))
            rows.append({"name": scrub(name), "version": scrub(ver), "publisher": scrub(a.get("publisher") or "")})
        rows.sort(key=lambda r: r["name"].lower())
        return _cap(rows, limit)

    def disk(self) -> list[dict[str, Any]]:
        return [dict(d) for d in _safe(self._src["disks"], [])]

    def memory(self) -> dict[str, Any]:
        return dict(_safe(self._src["memory"], {}))

    def recent_errors(self, limit: int = 20) -> list[dict[str, str]]:
        raw = _safe(lambda: self._src["errors"](limit), [])
        return _cap(({"log": str(e.get("log") or ""), "source": scrub(e.get("source")),
                      "date": str(e.get("date") or ""), "message": scrub(e.get("message"))}
                     for e in raw), limit)

    def summary(self) -> dict[str, Any]:
        """One-shot overview (counts + disk/memory + a few top errors); never raises."""
        return {
            "process_count": len(self.processes(limit=10**6)),
            "service_count": len(self.services(limit=10**6)),
            "startup_count": len(self.startup_entries(limit=10**6)),
            "app_count": len(self.installed_apps(limit=10**6)),
            "disk": self.disk(), "memory": self.memory(), "errors": self.recent_errors(5),
        }
