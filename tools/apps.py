"""Installed-app name resolution and verified launch (Step 5 T6, spec S5.4 "Ad çözümleme, liste yok").

No app list: an index is built from what the OS itself knows —
- `Get-StartApps` (every Start menu entry: classic shortcuts, UWP AUMIDs, Steam games; launched via
  `shell:AppsFolder\\<AppID>`),
- App Paths registry keys (HKCU/HKLM `...\\CurrentVersion\\App Paths`),
- executables on PATH (the OS `PATHEXT` definition),
- protocol handlers (`URL Protocol` keys under HKCU/HKLM `Software\\Classes`; exact-name matches only).

`resolve(name)` ranks candidates by normalized similarity (formatting work, like path resolution — ADR-043: no word
list decides anything). `open_app(name)`: one clear candidate -> launched and verified (new window / new process /
the app's window in front); several or only weak candidates -> the candidates go back to the model and Lucy chooses by
meaning ("vs code" = Visual Studio Code) or asks Eray. A launch with no evidence says DOĞRULANAMADI.

The index is rebuilt when the Start menu folders change (directory mtimes) and once more on a miss when it is older
than `_MISS_REBUILD_SEC` (UWP installs do not touch those folders). Win32/OS access goes through small module
functions (`_start`, `_windows`, `_pids`, `_proc_names`, `_SOURCES`) so tests never touch the real desktop.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from core.jarvis_log import swallowed as _swallowed

VERIFY_SEC = 6.0             # engineering: how long a launch is watched for evidence (slow apps start late)
_POLL_SEC = 0.25             # engineering: evidence poll interval
_STARTAPPS_TIMEOUT = 20      # engineering: Get-StartApps subprocess limit
_MISS_REBUILD_SEC = 60.0     # engineering: a miss rebuilds the index at most this often (no rebuild loop)
MAX_ADAY = 8                 # engineering: candidates returned to the model (output size)
_STRONG = 0.9                # formatting: every query token is a prefix of a distinct name token
_ACRONYM = 0.8               # formatting: initials match ("vs code") — a candidate, below the strong band
_WEAK_MIN = 0.55             # formatting: below this a name is not offered as a candidate at all
_SUBSTR_MIN = 5              # formatting: shortest name token matched inside a title/process name as a substring

# Sources in preference order when one normalized name has several entries (the Start menu entry is what Eray sees).
_KAYNAK_SIRASI = {"baslat": 0, "app_paths": 1, "path": 2, "protokol": 3}

# OS-executable types outside PATHEXT that the default handler would still run or install (formatting/safety
# classification of file types, not a decision on Eray's words — ADR-043).
_EK_CALISTIRILABILIR = (".msi", ".msp", ".scr", ".cpl", ".lnk", ".pif", ".hta", ".reg", ".appref-ms", ".ps1")
_SCHEME_RE = re.compile(r"^([a-z][a-z0-9+.\-]{1,40}):", re.I)   # formatting only (ADR-043): URI scheme
_TOKEN_RE = re.compile(r"[0-9a-z]+")                           # formatting only (ADR-043): name tokens
_TR = str.maketrans("çğıöşüâîû", "cgiosuaiu")


@dataclass(frozen=True)
class Aday:
    ad: str          # display name (Start menu name, exe stem, protocol scheme)
    kaynak: str      # "baslat" | "app_paths" | "path" | "protokol"
    hedef: str       # AppID / exe path / "scheme:"
    puan: float = 0.0

    def etiket(self) -> str:
        return f"{self.ad} [{self.kaynak}]"


# ---------------------------------------------------------------- formatting helpers
def norm(text: str) -> str:
    """Casefold + Turkish ASCII fold + tokens joined by one space (formatting only)."""
    low = str(text or "").replace("İ", "i").replace("I", "ı").casefold().translate(_TR)
    return " ".join(_TOKEN_RE.findall(low))


def pathext() -> frozenset:
    raw = os.environ.get("PATHEXT") or ".COM;.EXE;.BAT;.CMD;.VBS;.VBE;.JS;.JSE;.WSF;.WSH;.MSC"
    return frozenset(e.strip().lower() for e in raw.split(";") if e.strip())


def uri_scheme(target: str) -> str:
    """URI scheme of `target` ("ms-settings", "spotify", "steam"), "" for plain names and drive paths (C:)."""
    m = _SCHEME_RE.match(str(target or "").strip())
    return m.group(1).lower() if m and len(m.group(1)) > 1 else ""


def executable_target(target: str) -> bool:
    """True when opening `target` would RUN something (OS PATHEXT + installer/script types): `open_target`'s effect
    class becomes `komut`. URLs open in a browser (False); `file:` URIs are judged by their path."""
    raw = str(target or "").strip().strip('"').strip()
    if not raw:
        return False
    m = _SCHEME_RE.match(raw)
    if m and len(m.group(1)) > 1:
        if m.group(1).lower() != "file":
            return False
        raw = raw[len(m.group(0)):].lstrip("/")
    parts = re.split(r"[\\/]", raw.rstrip("\\/"))
    ext = os.path.splitext(parts[-1])[1].lower()
    if ext == ".com" and len(parts) == 1:
        return False                    # "youtube.com" is a web address, not a DOS program
    return bool(ext) and (ext in pathext() or ext in _EK_CALISTIRILABILIR)


# ---------------------------------------------------------------- sources
def _startapps() -> list[Aday]:
    if sys.platform != "win32":
        return []
    cmd = ("[Console]::OutputEncoding=[System.Text.UTF8Encoding]::new($false); "
           "Get-StartApps | Select-Object Name,AppID | ConvertTo-Json -Compress")
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", cmd], capture_output=True,
                           timeout=_STARTAPPS_TIMEOUT, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        data = json.loads(r.stdout.decode("utf-8", errors="replace") or "[]")
    except (OSError, subprocess.SubprocessError, ValueError):
        _swallowed()
        return []
    if isinstance(data, dict):
        data = [data]
    out = []
    for row in data if isinstance(data, list) else []:
        if isinstance(row, dict) and row.get("Name") and row.get("AppID"):
            out.append(Aday(str(row["Name"]).strip(), "baslat", str(row["AppID"]).strip()))
    return out


def _app_paths() -> list[Aday]:
    if sys.platform != "win32":
        return []
    import winreg

    out = []
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            root = winreg.OpenKey(hive, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths")
        except OSError:
            continue
        with root:
            i = 0
            while True:
                try:
                    sub = winreg.EnumKey(root, i)
                except OSError:
                    break
                i += 1
                try:
                    with winreg.OpenKey(root, sub) as k:
                        val = str(winreg.QueryValueEx(k, "")[0] or "").strip().strip('"')
                except OSError:
                    continue
                if val:
                    out.append(Aday(Path(sub).stem, "app_paths", os.path.expandvars(val)))
    return out


def _path_exes() -> list[Aday]:
    exts = pathext() - {".js", ".jse", ".vbs", ".vbe", ".wsf", ".wsh"}   # scripts on PATH are not "apps"
    out, seen = [], set()
    for d in (os.environ.get("PATH") or "").split(os.pathsep):
        d = d.strip().strip('"')
        if not d:
            continue
        try:
            names = os.listdir(d)
        except OSError:
            continue
        for n in names:
            stem, ext = os.path.splitext(n)
            key = stem.casefold()
            if ext.lower() in exts and key not in seen:
                seen.add(key)
                out.append(Aday(stem, "path", os.path.join(d, n)))
    return out


def _protocols() -> list[Aday]:
    if sys.platform != "win32":
        return []
    import winreg

    out, seen = [], set()
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            root = winreg.OpenKey(hive, r"Software\Classes")
        except OSError:
            continue
        with root:
            i = 0
            while True:
                try:
                    sub = winreg.EnumKey(root, i)
                except OSError:
                    break
                i += 1
                if sub.startswith((".", "{")) or "." in sub or sub.casefold() in seen:
                    continue
                try:
                    with winreg.OpenKey(root, sub) as k:
                        winreg.QueryValueEx(k, "URL Protocol")
                except OSError:
                    continue
                seen.add(sub.casefold())
                out.append(Aday(sub, "protokol", sub + ":"))
    return out


_SOURCES = (_startapps, _app_paths, _path_exes, _protocols)


def _start_menu_dirs() -> list[Path]:
    dirs = []
    for env in ("APPDATA", "PROGRAMDATA"):
        base = os.environ.get(env)
        if base:
            dirs.append(Path(base) / "Microsoft" / "Windows" / "Start Menu" / "Programs")
    return dirs


def _signature() -> tuple:
    """Start menu folder mtimes (root + direct subfolders): changes when a shortcut is added or removed."""
    sig = []
    for d in _start_menu_dirs():
        try:
            sig.append((str(d), d.stat().st_mtime))
            for sub in d.iterdir():
                if sub.is_dir():
                    sig.append((sub.name, sub.stat().st_mtime))
        except OSError:
            continue
    return tuple(sig)


# ---------------------------------------------------------------- index
_LOCK = threading.Lock()
_S: dict = {"index": None, "sig": None, "built": 0.0}


def _build() -> list[Aday]:
    out: list[Aday] = []
    for src in _SOURCES:
        try:
            out.extend(src())
        except Exception:  # noqa: BLE001 — one broken OS source must not hide the others
            _swallowed()
    return out


def index(force: bool = False) -> list[Aday]:
    with _LOCK:
        sig = _signature()
        if force or _S["index"] is None or sig != _S["sig"]:
            _S["index"], _S["sig"], _S["built"] = _build(), sig, time.monotonic()
        return list(_S["index"])


def reset() -> None:
    with _LOCK:
        _S.update(index=None, sig=None, built=0.0)


def _score(q: str, name: str) -> float:
    """Similarity of two normalized names (formatting only): 1.0 exact, `_STRONG` when every query token is a prefix
    of a distinct name token, else a character ratio scaled below the strong band."""
    if not q or not name:
        return 0.0
    if q == name or q.replace(" ", "") == name.replace(" ", ""):
        return 1.0
    qt, nt = q.split(), name.split()
    free = list(nt)
    for t in qt:
        hit = next((x for x in free if x.startswith(t)), None)
        if hit is None:
            break
        free.remove(hit)
    else:
        return _STRONG
    if _acronym_match(qt, nt):
        return _ACRONYM                 # "vs code" ~ "visual studio code": offered, never opened alone
    from difflib import SequenceMatcher

    return 0.85 * SequenceMatcher(None, q.replace(" ", ""), name.replace(" ", "")).ratio()


def _acronym_match(qt: list, nt: list) -> bool:
    """Every query token is a prefix of the next name token or the initials of the next few name tokens."""
    i = 0
    for t in qt:
        if i < len(nt) and nt[i].startswith(t):
            i += 1
            continue
        k = len(t)
        if len(t) >= 2 and i + k <= len(nt) and "".join(x[0] for x in nt[i:i + k]) == t:
            i += k
            continue
        return False
    return True


def _rank(q: str, items: list[Aday]) -> list[Aday]:
    best: dict[str, Aday] = {}
    for a in items:
        n = norm(a.ad)
        s = _score(q, n)
        if a.kaynak == "protokol" and s < 1.0:
            continue                    # protocol schemes ("file", "ms-…") only by their exact name
        if s < _WEAK_MIN:
            continue
        cur = best.get(n)
        cand = Aday(a.ad, a.kaynak, a.hedef, round(s, 3))
        if cur is None or _KAYNAK_SIRASI.get(a.kaynak, 9) < _KAYNAK_SIRASI.get(cur.kaynak, 9):
            best[n] = cand
    return sorted(best.values(), key=lambda a: (-a.puan, _KAYNAK_SIRASI.get(a.kaynak, 9), len(a.ad), a.ad))


def resolve(name: str) -> list[Aday]:
    """Ranked candidates for an app name (one entry per normalized name). A miss rebuilds the index once."""
    q = norm(name)
    if not q:
        return []
    ranked = _rank(q, index())
    if not ranked or ranked[0].puan < _STRONG:
        with _LOCK:
            stale = time.monotonic() - _S["built"] >= _MISS_REBUILD_SEC
        if stale:
            ranked = _rank(q, index(force=True))
    return ranked


def clear_choice(cands: list[Aday]) -> Aday | None:
    """The single clear candidate: one exact name, or exactly one strong (all-tokens) match and no exact one.
    When an installed app and a URI protocol handler both score 1.0 (e.g. `mspaint [app_paths]` + `ms-paint [protokol]`),
    the single non-protocol app wins."""
    exact = [a for a in cands if a.puan >= 1.0]
    if exact:
        if len(exact) == 1:
            return exact[0]
        non_proto = [a for a in exact if a.kaynak != "protokol"]
        if len(non_proto) == 1:
            return non_proto[0]
        return None
    strong = [a for a in cands if a.puan >= _STRONG]
    return strong[0] if len(strong) == 1 else None


# ---------------------------------------------------------------- launch + evidence
def _start(a: Aday) -> None:
    kw = _startfile_kwargs()   # {} normally; show_cmd=SW_SHOWNOACTIVATE while a protected game runs (never steals focus)
    if a.kaynak == "baslat":
        os.startfile("shell:AppsFolder\\" + a.hedef, **kw)
    else:
        os.startfile(a.hedef, **kw)


_NOT_FRONTED = " Öne getirmedim: korumalı bir oyun açık, odak oyunda kalsın."


def _quiet() -> bool:
    """A kernel-anti-cheat-protected game is running (unreadable = no): a launch stays wanted but must not take the
    foreground (`tools/desk_home`)."""
    try:
        from tools import desk_home

        return desk_home.quiet_launch()
    except Exception:  # noqa: BLE001 — a launch is never worth failing on the sensor
        _swallowed()
        return False


def _startfile_kwargs() -> dict:
    try:
        from tools import desk_home

        return desk_home.startfile_kwargs()
    except Exception:  # noqa: BLE001
        _swallowed()
        return {}


def _foreground_before(quiet: bool, fg0: str):
    """The title in front before a quiet launch (None when the launch is not quiet: no note is added)."""
    return (fg0 or "") if quiet else None


def _focus_note(before) -> str:
    """What happened to the foreground during a quiet launch, read back ("" when the launch was not quiet)."""
    if before is None:
        return ""
    try:
        from tools import desk_home

        return desk_home.focus_note(before)
    except Exception:  # noqa: BLE001
        _swallowed()
        return ""


def _windows() -> dict:
    from tools.window_state import list_windows

    return list_windows()


def _foreground() -> str:
    from tools.window_state import foreground_title

    return foreground_title()


def _pids() -> set:
    try:
        import psutil

        return set(psutil.pids())
    except Exception:  # noqa: BLE001 — evidence is best effort; no pid list = window evidence only
        return set()


def _proc_names(pids) -> list[str]:
    try:
        import psutil
    except ImportError:
        return []
    out = []
    for p in pids:
        try:
            out.append(psutil.Process(p).name())
        except Exception:  # noqa: BLE001 — a short-lived process vanished between listing and reading
            continue
    return out


def _related(a: Aday, text: str) -> bool:
    """Window title / process name belongs to the launched app (normalized token overlap; formatting only)."""
    t = norm(text)
    if not t:
        return False
    keys = set(norm(a.ad).split())
    if a.kaynak in ("app_paths", "path"):
        keys |= set(norm(Path(a.hedef).stem).split())
    keys = {k for k in keys if len(k) >= 3}
    words, joined = t.split(), t.replace(" ", "")
    # Whole-token match; a substring only for longer keys ("not" must not match "Notion" / "notes.md").
    return any(k in words or (len(k) >= _SUBSTR_MIN and k in joined) for k in keys)


def _front(hwnd, title) -> str:
    """Bring the just-verified window to the front and report where it is (`tools/hands`); "" when unavailable."""
    try:
        from tools import hands

        return hands.bring_to_front(hwnd, title) if hwnd else ""
    except Exception:  # noqa: BLE001 — a report is never worth failing the open
        _swallowed()
        return ""


def _home(hwnd) -> str:
    """A NEW, verified window goes to Eray's requested monitor (`desk.home_monitor`, tools/desk_home); "" when no wish."""
    try:
        from tools import desk_home

        return desk_home.placed_line(hwnd) if hwnd else ""
    except Exception:  # noqa: BLE001 — placement is never worth failing the open
        _swallowed()
        return ""


def _window_of(a: Aday, w0: dict, p0: set) -> tuple:
    """(hwnd, title) of the window a launch just produced: a NEW window named like the app, else one owned by a NEW
    process; waits briefly for it (process evidence comes before the window exists). (0, "") when none appears."""
    end = time.monotonic() + min(2.0, VERIFY_SEC)
    while True:
        fresh = {h: t for h, t in _windows().items() if h not in w0}
        for h, t in fresh.items():
            if _related(a, t):
                return h, t
        new_pids = _pids() - p0 if p0 else set()
        for h, t in fresh.items():
            pid = _owner_pid(h)
            if pid and (pid in new_pids or any(_related(a, Path(n).stem) for n in _proc_names({pid}))):
                return h, t
        if time.monotonic() >= end:
            return 0, ""
        time.sleep(_POLL_SEC)


def _owner_pid(hwnd) -> int:
    try:
        from tools import hands

        return int(hands.BACKEND.pid(hwnd)) if hands.BACKEND.is_window(hwnd) else 0
    except Exception:  # noqa: BLE001
        _swallowed()
        return 0


def launch_verified(a: Aday, starter=None) -> str:
    """Start `a` and look for evidence: a new top-level window, a new related process, or the app's window brought to
    the front (single-instance apps). Result text is for Lucy's honest speech."""
    w0, p0, fg0 = _windows(), _pids(), _foreground()
    quiet = _quiet()   # HARD LIMIT: a protected game runs -> still launched, but never fronted (no SetForegroundWindow)
    before = _foreground_before(quiet, fg0)
    try:
        (starter or _start)(a)
    except OSError as exc:
        return f"AÇMA HATASI: {a.ad} başlatılamadı ({exc})."

    def front(h, t) -> str:
        return _NOT_FRONTED if quiet else _front(h, t)

    def done(text: str) -> str:
        return text + _focus_note(before)
    deadline = time.monotonic() + VERIFY_SEC
    other = ""                     # a new window whose title does not name the app (kept as weaker evidence)
    while True:
        now_w = _windows()
        new_w = [t for h, t in now_w.items() if h not in w0]
        rel_w = [t for t in new_w if _related(a, t)]
        if rel_w:
            # Hands: the new window is brought to the front and VERIFIED there (or the refusal is told); a command
            # that opens a window behind the one Eray/Lucy is using is not "open".
            h_new = next((h for h, t in now_w.items() if h not in w0 and t == rel_w[0]), 0)
            home = _home(h_new)
            return done(f"Uygulama açıldı (doğrulandı: yeni pencere «{rel_w[0][:80]}»): {a.ad}"
                        + front(h_new, rel_w[0]) + home)
        other = other or (new_w[0] if new_w else "")
        new_p = _proc_names(_pids() - p0) if p0 else []
        rel = [n for n in new_p if _related(a, Path(n).stem)]
        if rel:
            h_new, t_new = _window_of(a, w0, p0)
            home = _home(h_new)
            return done(f"Uygulama başlatıldı (doğrulandı: yeni süreç {rel[0]}): {a.ad}" + front(h_new, t_new) + home)
        fg = _foreground()
        if fg and fg != fg0 and _related(a, fg):      # a window already in front before the launch is no evidence
            return done(f"Uygulama öne geldi (doğrulandı: pencere «{fg[:80]}»): {a.ad}")
        if time.monotonic() >= deadline:
            if fg and fg == fg0 and _related(a, fg):
                return done(f"Uygulama zaten açık ve önde (doğrulandı: pencere «{fg[:80]}»): {a.ad}")
            if other:
                return done(f"DOĞRULANAMADI: {a.ad} başlatıldı ve yeni bir pencere belirdi («{other[:80]}») ama başlığı "
                            f"uygulama adıyla eşleşmedi; emin değilsen ekrana bak.")
            return done(f"DOĞRULANAMADI: {a.ad} başlatma komutu verildi ama {VERIFY_SEC:.0f} sn içinde yeni pencere ya da "
                        f"süreç görülmedi. 'Açtım' deme.")
        time.sleep(_POLL_SEC)


def candidates_text(name: str, cands: list[Aday]) -> str:
    if not cands:
        return (f"BULUNAMADI: '{name}' adında kurulu bir uygulama bulunamadı (Başlat menüsü, App Paths, PATH, protokol "
                f"işleyicileri). Adı farklı olabilir; Eray'a sor ya da tam yolu ver.")
    rows = "; ".join(a.etiket() for a in cands[:MAX_ADAY])
    return (f"BULUNAMADI: '{name}' için tek açık eşleşme yok. Kurulu adaylar: {rows}. Hangisi kastedildiyse "
            f"open_target'ı o TAM adla yeniden çağır; emin değilsen Eray'a sor.")


def open_app(name: str) -> str:
    """Resolve and launch an installed app by name (one clear candidate), else return the candidates."""
    q = str(name or "").strip()
    if executable_target(q) and not re.search(r"[\\/]", q):
        q = os.path.splitext(q)[0]          # "notepad.exe" names the app "notepad"
    cands = resolve(q)
    pick = clear_choice(cands)
    if pick is None:
        return candidates_text(name, cands)
    return launch_verified(pick)
