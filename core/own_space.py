"""Lucy's own space ("kendi alanı", Y2 / ADR-059): her diary, works, archive and notes on Eray's disk.

Single authority for the own-space index (D2). The index lives in Lucy's data dir
(`data_paths.data_file("JARVIS_LUCY_ALAN_INDEX", "lucy_alan_index.json")`), never inside the root: anything in the
root is free for Lucy's model to write, so the index there would have two writers (critic ORTA).

Root (D1): in Lucy's real process the existing red-line root `lucy_alani` (`%LOCALAPPDATA%\\Lucy`,
`core/redline/paths.real_roots`, one source) unless the env-only setting `alan.kok` names another folder. Real mode
fails closed: the root is used only while `core.redline.paths.owner(root\\x) == "lucy"` (a junction to Eray's folder
or a root outside a lucy-owned tree -> no own space). Tests and scratch processes get a per-process temp dir
(`JARVIS_LUCY_ALAN_DIR` or `data_paths.data_dir`), never the real root.

Data safety: own_space never deletes or overwrites a file. The diary is append-only; the index is written atomically.
Every path is realpath-checked under the root (no `..` / junction escape). `forget_diary` moves the diary folder to
the Recycle Bin (Eray's "her şeyi unut"), and clears the index only after a verified bin.
Privacy: `prompt_line` carries titles and status only, never file content.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from pathlib import Path
from typing import Callable

from core import data_paths
from core.jarvis_log import swallowed as _swallowed

# D6 + critic ORTA: distinctive, apostrophe-free names (perception matches them without COM; PowerShell quoting).
GUNLUK = "Lucy Günlüğü"
ESERLER = "Lucy Eserleri"
ARSIV = "Lucy Arşivi"
NOTLAR = "Lucy Notları"
# One mind (2026-11-29): her notebook, one page per goal/interest (`core/mind/notebook.py` is its only writer). Not in
# KLASORLER: the consciousness line and perception keep their current scope while the notebook runs in shadow.
DEFTER = "Lucy Defteri"
KLASORLER = (GUNLUK, ESERLER, ARSIV, NOTLAR)
ESER_ONEKI = "Lucy - "   # distinctive work-folder prefix (perception matches folder titles, never bare file names)
DIARY_RE = re.compile(r"^Lucy Günlüğü (\d{4}-\d{2}-\d{2})\.md$")
DURUMLAR = ("bitmedi", "bitti")

# Engineering bounds (prompt budget / memory), not behaviour (ADR-044).
_SATIR_MAX = 400      # prompt line characters (consciousness BLOCK_MAX is 3000)
_SON_ESER = 3         # newest works named in the prompt line; the rest are counted
_BASLIK_MAX = 40      # one title in the prompt line
_SELF_OPEN_MAX = 64   # remembered self-opened paths

_LOCK = threading.RLock()
_S: dict = {"kok": None, "anahtar": None, "ozet": None, "ozet_anahtar": None, "kuruldu": False,
       "virt_logged": False}
_SELF_OPEN: dict[str, float] = {}


def _log(level: str, msg: str) -> None:
    try:
        from core.system_log import system_log

        system_log(level, "own_space", msg)
    except (ImportError, OSError, ValueError, TypeError):
        _swallowed()


def enabled() -> bool:
    """Fuse `alan.v1` (default on). Off -> no prompt line, no diary write, no verbs/watcher; files stay."""
    try:
        from core import config

        return bool(config.get("alan.v1"))
    except (ImportError, KeyError, ValueError, TypeError):
        _swallowed()
        return False


# ---------------------------------------------------------------- root
def _real_mode() -> bool:
    return data_paths.real_data() and not data_paths.under_tests()


def _real_candidate() -> str:
    try:
        from core import config

        v = str(config.get("alan.kok") or "").strip()
    except (ImportError, KeyError, ValueError, TypeError):
        _swallowed()
        v = ""
    if v:
        return os.path.expandvars(os.path.expanduser(v))
    from core.redline import paths

    return str(paths.real_roots().get("lucy_alani") or "")


def _lucy_owned(root: str) -> bool:
    try:
        from core.redline import paths

        return paths.owner(os.path.join(root, "x")) == "lucy"
    except (ImportError, OSError, ValueError, TypeError):
        _swallowed()
        return False


def root() -> Path | None:
    """The own-space root, or None (real mode and the folder is not Lucy's -> fail closed). Not created here."""
    if not _real_mode():
        return data_paths.data_dir("JARVIS_LUCY_ALAN_DIR", "lucy_alan")
    cand = _real_candidate()
    if not cand or not os.path.isabs(cand):
        return None
    key = (os.path.normcase(cand), os.path.normcase(os.path.realpath(cand)))
    with _LOCK:
        if _S["anahtar"] != key:   # re-checked when the folder's real target changes (a junction planted later)
            _S["kok"] = Path(cand) if _lucy_owned(cand) else None
            _S["anahtar"] = key
            if _S["kok"] is None:
                _log("warning", "kendi alanı kökü Lucy'nin değil; alan kapalı (fail-closed)")
        return _S["kok"]


def _inside(p: Path | str, base: Path | None = None) -> bool:
    """`p` (after resolving `..`, junctions and links) lies strictly under the root (or under `base`)."""
    r = base if base is not None else root()
    if r is None:
        return False
    try:
        rr = os.path.normcase(os.path.realpath(str(r)))
        pp = os.path.normcase(os.path.realpath(str(p)))
        return pp != rr and os.path.commonpath([rr, pp]) == rr
    except (OSError, ValueError):
        return False


def inside(path: Path | str) -> bool:
    """Public form of the containment check (perception / self-open use it)."""
    return _inside(path)


def _folder(name: str, create: bool) -> Path | None:
    r = root()
    if r is None:
        return None
    d = r / name
    if not _inside(d, r):
        return None
    if create:
        d.mkdir(parents=True, exist_ok=True)
        if not _inside(d, r):   # created through a planted link: refuse
            return None
    return d


def diary_dir(create: bool = False) -> Path | None:
    return _folder(GUNLUK, create)


def works_dir(create: bool = False) -> Path | None:
    return _folder(ESERLER, create)


def archive_dir(create: bool = False) -> Path | None:
    return _folder(ARSIV, create)


def notes_dir(create: bool = False) -> Path | None:
    return _folder(NOTLAR, create)


def notebook_dir(create: bool = False) -> Path | None:
    return _folder(DEFTER, create)


def work_folder_name(ad: str) -> str:
    """Distinctive folder name for a work: `Lucy - <ad>` (path-safe; format work, not a decision)."""
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", str(ad or "")).strip().strip(".")
    s = re.sub(r"\s+", " ", s)[:60].strip() or "eser"
    return s if s.startswith(ESER_ONEKI) else ESER_ONEKI + s


# ---------------------------------------------------------------- index (single writer)
def index_path() -> Path:
    return data_paths.data_file("JARVIS_LUCY_ALAN_INDEX", "lucy_alan_index.json")


def _empty() -> dict:
    return {"v": 1, "gunluk": {}, "eserler": {}, "arsiv": []}


def _read() -> dict:
    p = index_path()
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return _empty()
    except (OSError, ValueError):
        _swallowed()
        return _empty()
    if not isinstance(d, dict):
        return _empty()
    out = _empty()
    for k in ("gunluk", "eserler"):
        if isinstance(d.get(k), dict):
            out[k] = d[k]
    if isinstance(d.get("arsiv"), list):
        out["arsiv"] = [str(x) for x in d["arsiv"]]
    return out


def _write(d: dict) -> None:
    data_paths.atomic_write_json(index_path(), d, indent=1)
    _S["ozet"] = None


def index() -> dict:
    """A copy of the index (read-only for callers)."""
    with _LOCK:
        return json.loads(json.dumps(_read()))


def invalidate() -> None:
    """Drop the cached prompt summary (own writes, `mark`, a finished mission)."""
    with _LOCK:
        _S["ozet"] = None


def _children(d: Path | None) -> list[os.DirEntry]:
    if d is None:
        return []
    try:
        return [e for e in os.scandir(d) if not e.name.startswith(".")]
    except OSError:
        return []


def scan() -> dict:
    """Reconcile the index with the disk: new works (no mission) are `bitti`, vanished ones leave; diary sizes.
    Returns the index copy. Never touches a file in the root."""
    with _LOCK:
        d = _read()
        before = json.dumps(d, sort_keys=True)
        eserler: dict = {}
        for e in _children(works_dir()):
            old = d["eserler"].get(e.name) if isinstance(d["eserler"].get(e.name), dict) else {}
            try:
                t = e.stat().st_mtime
            except OSError:
                t = time.time()
            ad = e.name if e.is_dir() else os.path.splitext(e.name)[0]
            if ad.startswith(ESER_ONEKI):
                ad = ad[len(ESER_ONEKI):] or ad
            eserler[e.name] = {"ad": str(old.get("ad") or ad), "klasor": e.name,
                               "basla": float(old.get("basla") or t),
                               "durum": old.get("durum") if old.get("durum") in DURUMLAR else "bitti",
                               "gorev": str(old.get("gorev") or "")}
        gunluk: dict = {}
        for e in _children(diary_dir()):
            m = DIARY_RE.match(e.name)
            if not m or not e.is_file():
                continue
            try:
                st = e.stat()
            except OSError:
                continue
            gunluk[m.group(1)] = {"boyut": int(st.st_size), "t": float(st.st_mtime)}
        d["eserler"], d["gunluk"] = eserler, gunluk
        d["arsiv"] = sorted(e.name for e in _children(archive_dir()))
        if json.dumps(d, sort_keys=True) != before:
            _write(d)
        return json.loads(json.dumps(d))


def mark(slug: str, durum: str, gorev: str = "") -> bool:
    """Set a work's status (`bitmedi` | `bitti`) and its mission id. Only for a work that exists on disk."""
    if durum not in DURUMLAR:
        raise ValueError(durum)
    w = works_dir()
    if w is None or not slug or not _inside(w / slug, w):
        return False
    with _LOCK:
        if not (w / slug).exists():
            return False
        scan()
        d = _read()
        e = d["eserler"].get(slug)
        if not isinstance(e, dict):
            return False
        e["durum"] = durum
        if gorev:
            e["gorev"] = str(gorev)
        _write(d)
    return True


# ---------------------------------------------------------------- diary (append-only)
def diary_file(now: float | None = None) -> Path | None:
    d = diary_dir()
    if d is None:
        return None
    return d / f"{GUNLUK} {time.strftime('%Y-%m-%d', time.localtime(now if now is not None else time.time()))}.md"


def write_diary(text: str, now: float | None = None, day_at: float | None = None) -> tuple[Path, int] | None:
    """Append `## HH:MM` + `text` (secrets redacted) to today's diary file. Returns (path, new size) or None.
    Never overwrites: the size is re-read under the lock and only an append is done. `day_at`: a moment of the day
    the entry belongs to (yesterday's page written the next day; its heading says when it was really written)."""
    if not enabled():
        return None
    try:
        from core import secret_filter

        body = secret_filter.redact(str(text or "")).strip()
    except ImportError:
        _swallowed()
        return None
    if not body:
        return None
    t = now if now is not None else time.time()
    with _LOCK:
        if diary_dir(create=True) is None:
            return None
        p = diary_file(t if day_at is None else day_at)
        if p is None or not _inside(p):
            return None
        baslik = time.strftime("%H:%M", time.localtime(t))
        if day_at is not None and time.strftime("%Y-%m-%d", time.localtime(day_at)) != time.strftime(
                "%Y-%m-%d", time.localtime(t)):
            baslik = f"ertesi gün {baslik}"
        try:
            was = os.path.getsize(p) if p.exists() else 0
            sep = "\n" if was else ""
            with open(p, "a", encoding="utf-8", newline="\n") as f:
                f.write(f"{sep}## {baslik}\n\n{body}\n")
            size = os.path.getsize(p)
        except OSError:
            _swallowed()
            return None
        if size <= was:
            return None
        d = _read()
        d["gunluk"][p.stem[len(GUNLUK) + 1:]] = {"boyut": size, "t": t}
        _write(d)
    try:
        from core.mind import own_writes

        own_writes.note(p, now=t)   # how she left her page
    except ImportError:
        _swallowed()
    return p, size


def last_diary_at() -> float:
    """Time of the last diary entry written (0.0 when none): the diary only has something new to say after it."""
    try:
        with _LOCK:
            rows = _read().get("gunluk") or {}
        return max((float(r.get("t") or 0.0) for r in rows.values() if isinstance(r, dict)), default=0.0)
    except (OSError, ValueError, TypeError, AttributeError):
        _swallowed()
        return 0.0


def _verified_bin(res: object) -> bool:
    return str(res or "").startswith("SİLİNDİ (doğrulandı)")


def forget_diary(recycle: Callable[[str], str] | None = None) -> str:
    """Eray's "her şeyi unut": the diary (derived from memories, D4) goes to the Recycle Bin; works stay.
    Returns `binned` | `unverified` | `none` | `skipped` (scratch process without an injected recycle function:
    never touches Eray's real Recycle Bin). The index diary map is cleared only after a verified bin."""
    with _LOCK:
        d = diary_dir()
        if d is None or not d.is_dir() or not _children(d):
            return "none"
        if recycle is None:
            if not _real_mode():
                return "skipped"
            from tools.local import delete_file as recycle
        try:
            res = recycle(str(d))
        except (OSError, ValueError, RuntimeError):
            _swallowed()
            res = ""
        if not _verified_bin(res):
            _log("warning", "günlük çöp kutusuna taşınamadı/doğrulanamadı")
            return "unverified"
        idx = _read()
        idx["gunluk"] = {}
        _write(idx)
    _log("info", "günlük Geri Dönüşüm Kutusu'nda (her şeyi unut)")
    return "binned"


# ---------------------------------------------------------------- self-open (T3 consumes)
def note_self_open(path: str) -> None:
    """Lucy opened this own-space path herself (tools/local.open_target): perception must not read it as Eray."""
    if not path or not _inside(path):
        return
    k = os.path.normcase(os.path.realpath(str(path)))
    with _LOCK:
        _SELF_OPEN[k] = time.time()
        while len(_SELF_OPEN) > _SELF_OPEN_MAX:
            _SELF_OPEN.pop(next(iter(_SELF_OPEN)))


def self_opened(path: str, consume: bool = True) -> bool:
    """Was `path` opened by Lucy herself (since the last consume)?"""
    try:
        k = os.path.normcase(os.path.realpath(str(path)))
    except (OSError, ValueError):
        return False
    with _LOCK:
        return (_SELF_OPEN.pop(k, None) if consume else _SELF_OPEN.get(k)) is not None


# ---------------------------------------------------------------- prompt
def _cache_key(r: Path) -> tuple:
    out = [index_path()]
    out += [r / n for n in KLASORLER]
    keys = []
    for p in [r, *out]:
        try:
            keys.append(os.stat(p).st_mtime_ns)
        except OSError:
            keys.append(None)
    for p in out[1:]:   # coarse dir mtime can miss a quick add: the entry count catches it
        try:
            keys.append(len(os.listdir(p)))
        except OSError:
            keys.append(None)
    return tuple(keys)


def _title(s: str) -> str:
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    return s if len(s) <= _BASLIK_MAX else s[:_BASLIK_MAX - 1] + "…"


def _summary(r: Path) -> str:
    d = scan()
    parts = []
    g = sorted(d["gunluk"])
    if g:
        parts.append(f"günlük {len(g)} gün (son {g[-1]})")
    es = sorted(d["eserler"].values(), key=lambda e: -float(e.get("basla") or 0))
    if es:
        named = [_title(e.get("ad")) + (" (bitmedi)" if e.get("durum") == "bitmedi" else "") for e in es[:_SON_ESER]]
        more = f" +{len(es) - _SON_ESER}" if len(es) > _SON_ESER else ""
        parts.append(f"eserler {len(es)}: " + ", ".join(named) + more)
    if d["arsiv"]:
        parts.append(f"arşiv {len(d['arsiv'])}")
    n = len(_children(notes_dir()))
    if n:
        parts.append(f"notlar {n}")
    # The folder names are a fact she needs to reach her own files without searching the disk (live 2026-12-08).
    head = (f"- Kendi alanın ({r}; klasörleri: {', '.join(KLASORLER)}; içindekileri paylaşmak senin seçimin, "
            "ne yaptığını saklamazsın)")
    line = head + (": " + "; ".join(parts) if parts else ": henüz boş")
    return line if len(line) <= _SATIR_MAX else line[:_SATIR_MAX - 1] + "…"


def prompt_line() -> str:
    """One bounded consciousness line: titles + status, never content. Empty when the fuse is off / no root."""
    if not enabled():
        return ""
    r = root()
    if r is None:
        return ""
    with _LOCK:
        key = _cache_key(r)
        if _S["ozet"] is None or _S["ozet_anahtar"] != key:
            _S["ozet"] = _summary(r)
            _S["ozet_anahtar"] = _cache_key(r)   # after scan(): its own index write must not invalidate at once
        line = _S["ozet"]
    return f"{line} ({v})" if line and (v := _redirect_fact()) else line


def _redirect_fact() -> str:
    """Real mode only: "your space sits at a redirected location" (MSIX file virtualization), else ""."""
    if not _real_mode():
        return ""
    try:
        return data_paths.virtualization_line()
    except (OSError, ValueError, TypeError):
        _swallowed()
        return ""


# ---------------------------------------------------------------- install
def install() -> None:
    """One hook (the first initiative tick, `initiative._kur`): the own-works status hook and the
    perception watcher (T3) once per process. Runtime checks of `alan.v1` live in those modules."""
    import importlib
    import importlib.util

    if not _S.get("virt_logged"):   # one startup line: where her space really is when the process is redirected
        _S["virt_logged"] = True
        fact = _redirect_fact()
        if fact:
            _log("warning", fact)

    for mod, once in (("core.mind.own_works", False), ("perception.own_space_watch", True)):
        if once and _S["kuruldu"]:
            continue
        try:
            if importlib.util.find_spec(mod) is None:
                continue
            importlib.import_module(mod).install()
        except (ImportError, AttributeError, OSError, ValueError, RuntimeError):
            _swallowed()
            continue
        if once:
            _S["kuruldu"] = True


def _reset_for_tests() -> None:
    with _LOCK:
        _S.update(kok=None, anahtar=None, ozet=None, ozet_anahtar=None, kuruldu=False, virt_logged=False)
        _SELF_OPEN.clear()
