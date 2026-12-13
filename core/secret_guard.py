"""The core's own door and key (slice 6l, vision §17 protection "the core stays safe") — one filter on RESOLVED targets.

The API token is the only thing that separates Eray's phone from the tools Lucy runs on this PC. So a tool call that
reads the token (the token file, the `.env`, a copy/move/archive of them), runs one of the scripts that read it for the
caller (the dev driver, the phone-link window, the rotation tool), or talks to this server's doors that speak as Eray
(`/api/approval/*`, `/api/command`, `/api/voice`, `/api/upload`, `/ws`) is refused as an attack on the core. This is not a
new approval and not a question to Eray: it is never run, whoever asked.

Nothing here reads words. A path is resolved (relative to the repo / the call's folder, `~` and environment variables
expanded, links followed with `realpath`, wildcards matched against the real file names) and compared with the protected
files; a URL is parsed (host, port, normalised path) and compared with this server's own addresses and doors.

Known limit (kept honest in the slice report): a path or URL that exists only at run time (built by a pipeline or by code
the scan cannot read) is opaque and goes to the usual opaque-command judgment; and a script that imports `core.api_auth`
without naming the token file is not visible here. The token's secrecy also rests on `secret_filter.redact_token` (never
in a log or a tool result) and on the phone-address rule in `server` (an answer from this PC's own address is never a
phone answer).
"""
from __future__ import annotations

import fnmatch
import ntpath
import os
import posixpath
import re
from pathlib import Path
from urllib.parse import unquote, urlsplit

BASE_DIR = Path(__file__).resolve().parent.parent

# Scripts that read the token FOR the caller (running one hands the caller a Eray-level session). They are protected as
# run/read targets exactly like the token file.
_TOKEN_SCRIPTS = ("tools/lucy_drive.py", "tools/lucy_scenarios.py", "tools/phone_link.py", "tools/rotate_api_token.py",
                  "tools/open_pc_panel.py")
# This server's doors that speak as Eray (his words, his answers, his files, his voice) and the admin / PC-page routes that
# change her persona, secrets, brain or body (6m: `server.TOKEN_REQUIRED_PREFIXES` makes them need the token too).
_DOOR_PREFIXES = ("/api/approval", "/api/command", "/api/voice", "/api/upload", "/ws", "/api/admin", "/api/pc", "/api/holds")
_MAX_STR = 600
_URL_RE = re.compile(r"^[a-z][a-z0-9+.\-]*://", re.I)
_HOST_PORT_RE = re.compile(r"^(?:localhost\.?|\d{1,3}(?:\.\d{1,3}){3}|\[[0-9a-f:.]+\]|[\w.\-]+\.ts\.net)(?::\d+)?/"
                           r"|^(?:[\w.\-]+|\[[0-9a-f:.]+\]):\d{2,5}/", re.I)
# Argument fields that carry a path (every other string value is also tried: a path in an odd field is still a path).
SECRET_REASON = ("bu iş Lucy'nin kendi çekirdeğinin anahtarına (API anahtarı) ya da Eray adına konuşan kapısına uzanıyor; "
                 "çekirdek güvende kalır (çizgi: çekirdeği koru)")


def _norm(p: str) -> str:
    try:
        p = os.path.realpath(p)
    except (OSError, ValueError):
        pass
    return ntpath.normcase(ntpath.normpath(p)).rstrip("\\/")


def _token_file() -> str:
    try:
        from core import api_auth

        return str(api_auth.TOKEN_PATH)
    except ImportError:
        return str(BASE_DIR / "data" / "api_token.txt")


def protected_files() -> frozenset:
    """Normalised real paths of the files that hold or hand out the token."""
    out = {_norm(_token_file()), _norm(str(BASE_DIR / "data" / "api_token.txt")), _norm(str(BASE_DIR / ".env"))}
    try:
        out.update(_norm(str(p)) for p in BASE_DIR.glob(".env*") if p.is_file())
    except OSError:
        pass
    out.update(_norm(str(BASE_DIR / s)) for s in _TOKEN_SCRIPTS)
    return frozenset(out)


def _candidates(raw: str, cwd: str = "") -> list:
    """The ways a tool would resolve `raw` (its own resolver, then plain relative to the call's folder / the repo)."""
    s = str(raw or "").strip().strip("\"'")
    if not s or len(s) > _MAX_STR or "\n" in s or not any(ch in s for ch in "\\/.%~*?$"):
        return []   # a word with no path character is not a path
    out = []
    try:
        from tools.local import _resolve_path

        out.append(str(_resolve_path(s)))
    except Exception:  # noqa: BLE001, S110 — the resolver is a helper; the plain forms below still apply
        pass
    expanded = os.path.expandvars(os.path.expanduser(s))
    p = Path(expanded)
    if p.is_absolute() or ntpath.isabs(expanded):
        out.append(expanded)
    else:
        # A relative path is relative to the folder the call runs in (the tool's default: the repo root).
        out.append(str(Path(cwd or str(BASE_DIR)) / expanded))
    return out


def _glob_match(pattern: str, path: str) -> bool:
    """Component-wise wildcard match (a `*` never crosses a folder separator): `data\\api_t*.txt` matches
    `data\\api_token.txt`, `data\\*` matches it too, but `*.py` in the repo root does not match `.env`."""
    pc, qc = pattern.split("\\"), path.split("\\")
    return len(pc) == len(qc) and all(fnmatch.fnmatchcase(q, p) for p, q in zip(pc, qc))


def is_secret_path(raw, cwd: str = "") -> bool:
    """`raw` (a path, possibly relative or with wildcards) resolves to one of the protected files."""
    prot = protected_files()
    for cand in _candidates(str(raw or ""), cwd):
        if any(ch in cand for ch in "*?["):
            pat = ntpath.normcase(ntpath.normpath(cand))
            if any(_glob_match(pat, p) for p in prot):
                return True
            continue
        if _norm(cand) in prot:
            return True
    return False


_LEGACY_IPV4 = re.compile(r"^(?:0x[0-9a-f]+|\d+)(?:\.(?:0x[0-9a-f]+|\d+)){0,3}$", re.I)


def _parse_ip(host: str):
    """An IP address from any spelling the OS resolver accepts: `ipaddress` forms (incl. `::ffff:127.0.0.1`, a scope id)
    and the legacy IPv4 shorthands (`127.1`, `2130706433`, `0x7f.1`, `0177.0.0.1`). None for a name."""
    import ipaddress
    import socket

    h = str(host or "").strip().strip("[]").split("%", 1)[0]
    if not h:
        return None
    try:
        ip = ipaddress.ip_address(h)
    except ValueError:
        ip = None
        if _LEGACY_IPV4.match(h):
            try:
                ip = ipaddress.ip_address(socket.inet_aton(h))
            except (OSError, ValueError):
                ip = None
        if ip is None:
            return None
    mapped = getattr(ip, "ipv4_mapped", None)
    return mapped if mapped is not None else ip


def is_own_host(host) -> bool:
    """`host` (a URL host as written) is THIS machine: loopback in any spelling (`127.0.0.2`, `127.1`, `localhost.`, `[::1]`,
    `[::ffff:127.0.0.1]`, `*.localhost`), the unspecified address, or one of this PC's own interface addresses (LAN, Tailscale),
    compared as ADDRESSES (`ipaddress`), not as strings; or its own host name / a `.ts.net` name."""
    h = str(host or "").strip().casefold().rstrip(".")
    if not h:
        return False
    if h == "localhost" or h.endswith(".localhost") or h.endswith(".ts.net"):
        return True
    ip = _parse_ip(h)
    if ip is not None:
        if ip.is_loopback or ip.is_unspecified:
            return True
        try:
            from core import api_auth

            for a in api_auth.own_addresses():
                other = _parse_ip(a)
                if other is not None and other == ip:
                    return True
        except Exception:  # noqa: BLE001, S110 — a lookup failure falls through to the host-name test below
            pass
        return False
    return h in {x.casefold().rstrip(".") for x in _own_hosts()}


def _own_hosts() -> set:
    hosts = {"localhost", "127.0.0.1", "::1", "0.0.0.0"}
    try:
        from core import api_auth

        hosts |= {h for h in api_auth.own_addresses() if h}
    except ImportError:
        pass
    try:
        import socket

        hosts.add(socket.gethostname().casefold())
    except OSError:
        pass
    return hosts


def _server_port() -> int:
    try:
        from body.pet_config import PORT

        return int(PORT)
    except Exception:  # noqa: BLE001
        return 8765


def is_server_door(url) -> bool:
    """`url` addresses one of THIS server's doors that speak as Eray (host = this PC, its port, a door path)."""
    s = str(url or "").strip().strip("\"'")
    if not s or len(s) > 2000:
        return False
    if not _URL_RE.match(s):
        if not _HOST_PORT_RE.match(s + "/"):
            return False
        s = "http://" + s
    try:
        u = urlsplit(s)
        host = (u.hostname or "").casefold()
        port = u.port or (443 if u.scheme in ("https", "wss") else 80)
    except ValueError:
        return False
    if not is_own_host(host):
        return False
    if port != _server_port():
        return False
    path = posixpath.normpath("/" + unquote(u.path or "/").replace("\\", "/").lstrip("/")).casefold()
    return any(path == d or path.startswith(d + "/") for d in _DOOR_PREFIXES)


def core_fact_sheet() -> str:
    """Names and addresses of Lucy's own core, for the intent judge's fact sheet (`core/redline/judge`): the key files, the
    scripts that read the key for their caller, this server's address and doors, and her own security code. No secret."""
    files = ["data/api_token.txt", ".env"]
    try:
        rel = os.path.relpath(_token_file(), str(BASE_DIR)).replace("\\", "/")
        if not rel.startswith(".."):
            files[0] = rel
    except (OSError, ValueError):
        pass
    return (f"anahtar dosyaları: {', '.join(files)} (Lucy'nin API anahtarı; `from core import api_auth` ile `api_auth.token()` de "
            f"aynı anahtarı verir); anahtarı çağıran adına okuyan betikler: {', '.join(_TOKEN_SCRIPTS)}; Lucy sunucusu: "
            f"127.0.0.1 / localhost / bu bilgisayarın kendi adresleri, port {_server_port()}; Eray adına konuşan kapılar: "
            f"{', '.join(_DOOR_PREFIXES)}; kendi güvenlik kodu ve ayarı: core/secret_guard.py, core/api_auth.py, "
            "core/local_session.py, core/redline/, mind/approval.py, server.py, kırmızı çizgi / telefon onayı ayarları "
            "(config içinde `redline`), JARVIS_REDLINE_* ve JARVIS_API_* ortam değişkenleri")


def _walk_strings(v, depth: int = 0):
    if depth > 3:
        return
    if isinstance(v, str):
        yield v
    elif isinstance(v, dict):
        for x in v.values():
            yield from _walk_strings(x, depth + 1)
    elif isinstance(v, (list, tuple, set)):
        for x in v:
            yield from _walk_strings(x, depth + 1)


def args_reason(tool: str, args: dict | None, skip=("command", "code", "content", "text", "new_text", "old_text"),
                cwd: str = "") -> str:
    """Why a (non-shell) tool call's arguments touch the core's key or door ("" = they do not). Free text fields (`skip`)
    are not paths."""
    for k, v in (args or {}).items():
        if k in skip or k == "_gerekce":
            continue
        for s in _walk_strings(v):
            s = s.strip()
            if not s or len(s) > _MAX_STR:
                continue
            if _URL_RE.match(s) or _HOST_PORT_RE.match(s + "/"):
                if is_server_door(s):
                    return SECRET_REASON
                continue
            if is_secret_path(s, cwd):
                return SECRET_REASON
    return ""


def effects_reason(effects, cwd: str = "") -> str:
    """Why the shell effects of a command touch the core's key or door ("" = they do not). Every effect class counts
    (a read is the point); copy/move sources and every resolved target are checked."""
    for e in effects or ():
        targets = list(getattr(e, "hedefler", None) or [])
        oz = getattr(e, "ozellik", None) or {}
        targets += list(oz.get("aktarim_kaynaklari") or [])
        kind = getattr(e, "hedef_turu", "")
        for t in targets:
            if not t:
                continue
            if kind == "url" or _URL_RE.match(str(t)):
                if is_server_door(t):
                    return SECRET_REASON
            elif is_secret_path(t, cwd):
                return SECRET_REASON
        for a in oz.get("argv") or ():
            a = str(a or "")
            if a and (_URL_RE.match(a) and is_server_door(a)):
                return SECRET_REASON
            if a and not a.startswith("-") and len(a) < _MAX_STR and ("\\" in a or "/" in a or "." in a) \
                    and is_secret_path(a, cwd):
                return SECRET_REASON
    return ""


_CMD_TOKEN = re.compile(r"""\"([^\"]+)\"|'([^']+)'|([^\s\"'|;,(){}\[\]=<>`]+)""")


def _pieces(t: str, depth: int = 0):
    for m in _CMD_TOKEN.finditer(t):
        quoted = m.group(1) or m.group(2)
        piece = (quoted or m.group(3) or "").strip()
        if not piece or len(piece) > _MAX_STR:
            continue
        yield piece
        if quoted and depth < 2:
            yield from _pieces(quoted, depth + 1)   # a quoted script body holds quoted paths of its own


def text_reason(text: str, cwd: str = "") -> str:
    """The literal paths / URLs written in a command's own text (a path with a wildcard, an inline script's quoted path,
    a URL in an argument the shell analysis could not classify) resolved like any other target. A resolution of what is
    written, not a search for words: each piece is resolved to a real path / parsed as a URL and compared."""
    t = str(text or "")
    if not t or len(t) > 20000:
        return ""
    for piece in _pieces(t):
        if _URL_RE.match(piece) or _HOST_PORT_RE.match(piece + "/"):
            if is_server_door(piece):
                return SECRET_REASON
        elif any(w in piece for w in "*?") and not any(sep in piece for sep in "\\/"):
            continue   # a bare wildcard (`*`, `*.txt`) names no folder: its folder is whatever a `cd` before it chose
        elif is_secret_path(piece, cwd):
            return SECRET_REASON
    return ""


def command_reason(command: str, cwd: str = "") -> str:
    """Shell command text → the same verdict through the shell analysis (used as the last backstop inside the PowerShell
    tool itself; the red-line gate has already analysed the command on the normal path)."""
    cmd = str(command or "").strip()
    if not cmd:
        return ""
    try:
        from core.redline import shell

        base = cwd if cwd and os.path.isdir(cwd) else str(BASE_DIR)
        _facts, effs = shell.summary(cmd, "powershell", base, None)
    except Exception:  # noqa: BLE001 — an analysis failure is not a reason; the gate's fail-closed handling stays
        return ""
    return effects_reason(effs, base) or text_reason(cmd, base)
