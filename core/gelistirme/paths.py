"""Gelistirme layout authority (ADR-056 K6-1'): pinned root, backup root, containment, links, tree hash.

Root, in Lucy's real process: `%LOCALAPPDATA%\\Lucy\\Gelistirme`, pinned (independent of the own-space root, Y2 D1).
Backups: `%LOCALAPPDATA%\\LucyYedek\\eklentiler` (eray-owned, so red line 1 guards Lucy's deletes there).
Both fail closed (`None`) when the path is relative / UNC / a drive root, reached through a junction, under OneDrive
or a known folder (Desktop, Documents, ...), or not owned by the expected red-line owner (`lucy` / `eray`).
Tests and scratch processes get per-process temp dirs (`JARVIS_LUCY_GELISTIRME_DIR` / `JARVIS_LUCY_YEDEK_DIR` or
`data_paths.data_dir`), never the real roots.

Layout (created lazily by `ensure_layout`, never while G-SEC is off in Lucy's process):
  staging/<id>/<treehash>/  extensions/<id>/<ver>/  venvs/<depshash>/  runtime/  calisma/<id>/  dallar/<slug>/
  inceleme/<slug>.md
Links: only name-surrogate reparse points (junctions, symlinks) count as links; OneDrive cloud files are plain files
(critic N2). `tree_hash` refuses any link inside the tree.
"""
from __future__ import annotations

import hashlib
import os
import re
import stat as _stat
import threading
from pathlib import Path

from core import data_paths, gelistirme
from core.gelistirme import BaglantiVar, KokYok

LAYOUT = ("staging", "extensions", "venvs", "runtime", "calisma", "dallar", "inceleme")
PART = ".part"

ID_RE = re.compile(r"[a-z0-9_]{1,40}")
SURUM_RE = re.compile(r"(0|[1-9]\d{0,5})\.(0|[1-9]\d{0,5})\.(0|[1-9]\d{0,5})")
HASH_RE = re.compile(r"[0-9a-f]{16,64}")
SLUG_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")
# Win32 device names: `staging\nul` is the NUL device, not a folder (mkdir "succeeds", nothing exists).
_AYGIT = frozenset({"con", "prn", "aux", "nul", *(f"com{i}" for i in range(10)), *(f"lpt{i}" for i in range(10))})

_NAME_SURROGATE = 0x20000000          # IO_REPARSE_TAG bit shared by MOUNT_POINT (junction) and SYMLINK
_TAG_MOUNT_POINT = 0xA0000003
_TAG_SYMLINK = 0xA000000C
_HASH_CACHE_MAX = 50_000               # engineering: memory bound of the stat cache
_CHUNK = 1 << 20

_LOCK = threading.RLock()
_S: dict = {}
_HASH_CACHE: dict[tuple[str, str], tuple[int, int, str]] = {}


def _reset_for_tests() -> None:
    with _LOCK:
        _S.clear()
        _HASH_CACHE.clear()


def _log(level: str, msg: str) -> None:
    try:
        from core.system_log import system_log

        system_log(level, "gelistirme", msg)
    except (ImportError, OSError, ValueError, TypeError):
        pass


def _real_mode() -> bool:
    return gelistirme.gercek_mod()


# ---------------------------------------------------------------- root checks
def _norm(p: str) -> str:
    return os.path.normcase(os.path.normpath(p))


def _under_or_eq(p: str, base: str) -> bool:
    try:
        return os.path.commonpath([p, base]) == base
    except ValueError:
        return False


def _known_values(known: dict | None) -> list[str]:
    out: list[str] = []
    for v in (known or {}).values():
        for s in (v if isinstance(v, (list, tuple)) else [v]):
            if s and os.path.isabs(str(s)):
                out.append(str(s))
    return out


def check_root(cand: str, beklenen: str, *, owner_fn=None, known: dict | None = None,
               real: bool = True) -> str | None:
    """None when `cand` is a usable root owned by `beklenen`; otherwise the (Turkish) reason. `real=False` skips
    the on-disk link check (pure computation for tests)."""
    cand = str(cand or "")
    if not cand or not os.path.isabs(cand):
        return "kök mutlak bir yol değil"
    if cand.startswith(("\\\\", "//")):
        return "kök bir ağ yolu (UNC)"
    drive, rest = os.path.splitdrive(cand)
    if not drive or rest.strip("\\/") == "":
        return "kök bir sürücü kökü"
    norm = _norm(cand)
    forms = [norm]
    if real:
        try:
            rp = _norm(os.path.realpath(cand))
        except (OSError, ValueError):
            return "kökün gerçek yolu çözülemedi"
        if rp != norm:
            return "kök bir bağlantı (junction) üstünden"
        forms.append(rp)
    for f in forms:
        if any(part.startswith("onedrive") for part in Path(f).parts):
            return "kök OneDrive altında"
    for k in _known_values(known):
        kn = _norm(k)
        kforms = {kn}
        if real:
            try:
                kforms.add(_norm(os.path.realpath(k)))
            except (OSError, ValueError):
                pass
        for f in forms:
            for kf in kforms:
                if _under_or_eq(f, kf) or _under_or_eq(kf, f):
                    return "kök bilinen bir klasörün (Masaüstü, Belgeler, OneDrive...) içinde ya da onu kapsıyor"
    if owner_fn is None:
        from core.redline import paths as rpaths

        owner_fn = rpaths.owner
    try:
        sahip = owner_fn(os.path.join(cand, "x"))
    except (OSError, ValueError, TypeError):
        return "kökün sahibi belirlenemedi"
    if sahip != beklenen:
        return f"kökün sahibi {sahip!r}, beklenen {beklenen!r}"
    return None


def _local() -> str:
    return str(data_paths.local_appdata())   # `<root>/LocalAppData` under an isolated root (automated run)


def _pinned(kind: str) -> str:
    if kind == "kok":
        return os.path.join(_local(), "Lucy", "Gelistirme")
    return os.path.join(_local(), "LucyYedek", "eklentiler")


def _resolve(kind: str, beklenen: str) -> Path | None:
    cand = _pinned(kind)
    try:
        key = (_norm(cand), _norm(os.path.realpath(cand)))
    except (OSError, ValueError):
        return None
    with _LOCK:
        hit = _S.get(kind)
        if hit is not None and hit[0] == key:
            return hit[1]
        from core.redline import paths as rpaths

        try:
            known = rpaths.real_known()
        except (ImportError, OSError, ValueError):
            known = None
        neden = None if known is not None else "bilinen klasörler okunamadı"
        if neden is None:
            neden = check_root(cand, beklenen, owner_fn=rpaths.owner, known=known, real=True)
        got = Path(cand) if neden is None else None
        if got is None:
            _log("warning", f"gelistirme {kind} kullanılamıyor (fail-closed): {neden}")
        _S[kind] = (key, got)
        return got


def root() -> Path | None:
    """The Gelistirme root, or None (real mode and the pinned folder is unusable -> fail closed). Not created."""
    if not _real_mode():
        return data_paths.data_dir("JARVIS_LUCY_GELISTIRME_DIR", "lucy_gelistirme")
    return _resolve("kok", "lucy")


def backup_root() -> Path | None:
    """The extension backup root (eray-owned in real mode), or None. Not created in real mode."""
    if not _real_mode():
        return data_paths.data_dir("JARVIS_LUCY_YEDEK_DIR", "lucy_yedek_eklentiler")
    return _resolve("yedek", "eray")


def require_root() -> Path:
    r = root()
    if r is None:
        raise KokYok("geliştirme alanı kullanılamıyor (kök Lucy'nin değil ya da güvenli değil)")
    return r


# ---------------------------------------------------------------- containment and links
def _st_is_link(st: os.stat_result) -> bool:
    if _stat.S_ISLNK(st.st_mode):
        return True
    tag = int(getattr(st, "st_reparse_tag", 0) or 0)
    return tag in (_TAG_MOUNT_POINT, _TAG_SYMLINK) or bool(tag & _NAME_SURROGATE)


def is_link(p: Path | str) -> bool:
    """`p` itself is a junction / symlink (name-surrogate reparse point). Cloud (OneDrive) files are not links."""
    try:
        return _st_is_link(os.lstat(str(p)))
    except (OSError, ValueError):
        return False


def inside(p: Path | str, base: Path | str | None = None) -> bool:
    """`p` (after resolving `..`, junctions and links) lies strictly under `base` (default: the root)."""
    b = base if base is not None else root()
    if b is None:
        return False
    try:
        bb = os.path.normcase(os.path.realpath(str(b)))
        pp = os.path.normcase(os.path.realpath(str(p)))
        return pp != bb and os.path.commonpath([bb, pp]) == bb
    except (OSError, ValueError):
        return False


def _hardlinked(path: str) -> bool:
    """A regular file with more than one name. A hard link shares the file object, hence its DACL: an inheritable
    grant propagated onto a tree holding one would reach the original file (e.g. a secret elsewhere), and a copy
    would read it. `DirEntry.stat()` reports `st_nlink` 0 on Windows, so this is an `lstat`."""
    try:
        return os.lstat(path).st_nlink > 1
    except (OSError, ValueError):
        return False


def links_in(top: Path | str) -> list[str]:
    """Relative (posix) paths of every link (or unreadable entry: fail-closed) in the tree under `top` (`.` when
    `top` itself is one): junctions, symlinks and hard-linked files. Links are not followed."""
    top = str(top)
    try:
        top_st = os.lstat(top)
    except (OSError, ValueError):
        return ["."]
    if _st_is_link(top_st):
        return ["."]
    out: list[str] = []
    stack = [""]
    while stack:
        rel = stack.pop()
        try:
            it = os.scandir(os.path.join(top, rel) if rel else top)
        except OSError:
            out.append(rel or ".")
            continue
        with it:
            for e in it:
                r = f"{rel}/{e.name}" if rel else e.name
                try:
                    st = os.lstat(e.path)
                except (OSError, ValueError):
                    out.append(r)
                    continue
                if _st_is_link(st) or (_stat.S_ISREG(st.st_mode) and st.st_nlink > 1):
                    out.append(r)
                elif _stat.S_ISDIR(st.st_mode):
                    stack.append(r)
    return sorted(out)


def ensure_layout() -> Path:
    """Create the root and its layout dirs (idempotent). G-SEC gated in Lucy's process; a link at the root or at a
    layout dir -> `KokYok` (nothing is created through it)."""
    gelistirme.gsec_kontrol(real=_real_mode())
    r = require_root()
    with _LOCK:
        if is_link(r):
            raise KokYok("geliştirme kökü bir bağlantı")
        r.mkdir(parents=True, exist_ok=True)
        if _real_mode():
            _S.pop("kok", None)
            if root() != r:
                raise KokYok("geliştirme kökü oluşturulduktan sonra güvenli değil")
        for name in LAYOUT:
            d = r / name
            if is_link(d):
                raise KokYok(f"geliştirme alanında bağlantı var: {name}")
            d.mkdir(exist_ok=True)
            if is_link(d) or not inside(d, r):
                raise KokYok(f"geliştirme alanında bağlantı var: {name}")
    return r


# ---------------------------------------------------------------- sub-paths (validated, not created)
def _check(rx: re.Pattern, v: str, what: str) -> str:
    if not isinstance(v, str) or not rx.fullmatch(v) or v in _AYGIT:
        raise ValueError(f"geçersiz {what}: {v!r}")
    return v


def check_id(v: str) -> str:
    return _check(ID_RE, v, "eklenti kimliği")


def check_surum(v: str) -> str:
    return _check(SURUM_RE, v, "sürüm")


def check_hash(v: str) -> str:
    return _check(HASH_RE, v, "özet")


def check_slug(v: str) -> str:
    return _check(SLUG_RE, v, "öneri adı")


def _sub(*parts: str) -> Path:
    r = require_root()
    p = r.joinpath(*parts)
    if os.path.commonpath([_norm(str(r)), _norm(str(p))]) != _norm(str(r)):
        raise ValueError("yol geliştirme alanının dışında")
    return p


def staging_dir(eid: str, treehash: str) -> Path:
    return _sub("staging", check_id(eid), check_hash(treehash))


def extension_dir(eid: str) -> Path:
    return _sub("extensions", check_id(eid))


def version_dir(eid: str, surum: str) -> Path:
    return _sub("extensions", check_id(eid), check_surum(surum))


def part_dir(eid: str, surum: str) -> Path:
    return _sub("extensions", check_id(eid), check_surum(surum) + PART)


def venv_dir(depshash: str) -> Path:
    return _sub("venvs", check_hash(depshash))


def runtime_dir() -> Path:
    return _sub("runtime")


def calisma_dir(eid: str) -> Path:
    return _sub("calisma", check_id(eid))


def dal_dir(slug: str) -> Path:
    return _sub("dallar", check_slug(slug))


def inceleme_file(slug: str) -> Path:
    return _sub("inceleme", check_slug(slug) + ".md")


# ---------------------------------------------------------------- tree hash
def _file_digest(p: str) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        while True:
            b = f.read(_CHUNK)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def tree_hash(top: Path | str, *, cache: bool = False) -> str:
    """sha256 over sorted `(rel, size, sha256(file))` of every regular file under `top` (empty dirs ignored).
    Any link inside (junction, symlink, hard-linked file) -> `BaglantiVar`; missing `top` -> `FileNotFoundError`.
    Default `cache=False` rehashes every file (promotion, reconcile, integrity). `cache=True` reuses a digest while
    its (size, mtime_ns) is unchanged: opt-in for the spawn-time check only (P2); mtime can be reset by a writer."""
    top_s = str(top)
    if is_link(top_s):
        raise BaglantiVar("kök bir bağlantı")
    if not os.path.isdir(top_s):
        raise FileNotFoundError(top_s)
    base_key = _norm(os.path.abspath(top_s))
    rows: list[tuple[str, int, str]] = []
    stack = [""]
    while stack:
        rel = stack.pop()
        with os.scandir(os.path.join(top_s, rel) if rel else top_s) as it:
            for e in it:
                r = f"{rel}/{e.name}" if rel else e.name
                st = e.stat(follow_symlinks=False)
                if _st_is_link(st):
                    raise BaglantiVar(f"ağaçta bağlantı var: {r}")
                if _stat.S_ISDIR(st.st_mode):
                    stack.append(r)
                    continue
                if not _stat.S_ISREG(st.st_mode):
                    raise BaglantiVar(f"ağaçta düzenli olmayan dosya var: {r}")
                if _hardlinked(e.path):
                    raise BaglantiVar(f"ağaçta sabit bağlantılı dosya var: {r}")
                key = (base_key, r)
                hit = _HASH_CACHE.get(key) if cache else None
                if hit is not None and hit[0] == st.st_size and hit[1] == st.st_mtime_ns:
                    digest = hit[2]
                else:
                    digest = _file_digest(e.path)
                    with _LOCK:
                        if len(_HASH_CACHE) >= _HASH_CACHE_MAX:
                            _HASH_CACHE.clear()
                        _HASH_CACHE[key] = (st.st_size, st.st_mtime_ns, digest)
                rows.append((r, st.st_size, digest))
    rows.sort()
    h = hashlib.sha256()
    for r, size, digest in rows:
        h.update(f"{r}\0{size}\0{digest}\n".encode())
    return h.hexdigest()
