"""Tested snapshots (ADR-056 S5, critic v1 YUKSEK "task-engine snapshot" + round-2 N2/N3): what gets tested is
exactly what gets promoted.

`al(eid, kaynak)` copies a source tree into `staging/<id>/<treehash>/` (CORE-made; the sandbox later gets RX on it,
scratch goes to `calisma/<id>/`) and records it in the registry. `kaynak` must lie, after resolving links, strictly
under exactly one of:
- `Gelistirme/staging` (Lucy's own drafts, e.g. the `olustur` skeleton at `staging/<id>/taslak/`), or
- `workspace.root()` inside the workspace of a mission whose owner is Lucy (`oncelik == "kendi"`, or a sub-agent of
  one). Eray's own task-engine projects are refused (N3: an extension must never get RX on his files).
Links: only name-surrogate reparse points (junction, symlink) and hard-linked files are refused; OneDrive cloud files
(IO_REPARSE_TAG_CLOUD_*) are plain files and are read normally (N2). Every file is opened and checked with
`fstat == lstat` (a link swapped in after the walk is caught). Size and file count are engineering caps.
Secret scan runs on the COPY at snapshot time, before any sandbox can get RX on it (N2), and again at `terfi`.
"""
from __future__ import annotations

import hashlib
import os
import re
import stat as _stat
import threading
import uuid
from pathlib import Path

from core import gelistirme
from core.gelistirme import BaglantiVar, GelistirmeHatasi, ManifestHatasi
from core.gelistirme import paths as gpaths

BOYUT_MAX = 64 * 1024 * 1024     # engineering: bytes copied into one snapshot
DOSYA_MAX = 5000                 # engineering: files in one snapshot
TASLAK = "taslak"
_ATLA_DIZIN = frozenset({"__pycache__"})
_CHUNK = 1 << 20
_GIZLI_UZANTI = (
    ".pem", ".key", ".pfx", ".p12", ".kdbx",
    ".sqlite", ".sqlite3", ".db",
    ".sqlite-wal", ".sqlite-shm", ".sqlite-journal",
    ".sqlite3-wal", ".sqlite3-shm", ".sqlite3-journal",
    ".db-wal", ".db-shm", ".db-journal",
)
_GIZLI_AD = frozenset({".env", "id_rsa", "id_dsa", "id_ecdsa", "id_ed25519", "api_token.txt", "jarvis.db",
                       "preferences.json", "credentials.json", ".netrc", ".pypirc", ".git-credentials"})
_GIZLI_TAM_YOL = frozenset({"data/api_token.txt", "data/preferences.json", "memory/jarvis.db"})
_PAROLA_YOKSAY = frozenset({"none", "null", "true", "false", "empty", "str", "int", "bool", "dict", "list", "any",
                            "optional", "pass", "placeholder", "example", "changeme"})
_SAHTE_YER_RE = re.compile(r"^[.*xX?<>_-]+$")
_STR_LIT_RE = re.compile(r'^(?:[bBrRfFuU]{1,2})?("""|\'\'\'|"|\')')
_PY_ATTR_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*\.[A-Za-z_][A-Za-z0-9_]*$")

_LOCK = threading.RLock()
_lstat = os.lstat     # indirection: tests simulate cloud / name-surrogate reparse tags


class KaynakHatasi(GelistirmeHatasi):
    """`kaynak` is outside Lucy's own areas, belongs to Eray, or is too big."""


class GizliBilgi(GelistirmeHatasi):
    """The tree holds a secret (only location + kind are reported, never the secret)."""

    def __init__(self, msg: str, bulgular: list | None = None) -> None:
        super().__init__(msg)
        self.bulgular = list(bulgular or [])


def _log(level: str, msg: str) -> None:
    try:
        from core.system_log import system_log

        system_log(level, "gelistirme", msg)
    except (ImportError, OSError, ValueError, TypeError):
        pass


# ---------------------------------------------------------------- safe file access (shared with promote/backup)
def sil(p: Path | str, base: Path | str) -> None:
    """Delete a CORE-made tree or file strictly under `base`. A link is removed as a link (never entered)."""
    p = Path(p)
    if not os.path.lexists(p):
        return
    if gpaths.is_link(p):
        if not gpaths.inside(p.parent, base) and not _ayni(p.parent, base):
            raise GelistirmeHatasi("silinecek bağlantı beklenen alanın dışında")
        st = os.lstat(p)
        dizin = bool(getattr(st, "st_file_attributes", 0) & 0x10) or _stat.S_ISDIR(st.st_mode)
        os.rmdir(p) if dizin else os.unlink(p)    # the link itself (a dangling junction is still a dir entry)
        return
    if not gpaths.inside(p, base):
        raise GelistirmeHatasi("silinecek yol beklenen alanın dışında")
    if p.is_dir():
        import shutil

        shutil.rmtree(p)
    else:
        p.unlink()


def _ayni(a: Path | str, b: Path | str) -> bool:
    try:
        return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))
    except (OSError, ValueError):
        return False


def guvenli_ac(path: str):
    """Open a regular, single-named, non-link file for binary reading; the opened handle must be the very file the
    walk saw (`fstat` == `lstat`), so a link swapped in meanwhile is refused (`BaglantiVar`)."""
    st = _lstat(path)
    if gpaths._st_is_link(st) or not _stat.S_ISREG(st.st_mode):
        raise BaglantiVar("dosya bir bağlantı ya da düzenli dosya değil")
    f = open(path, "rb")  # noqa: SIM115 - returned to the caller
    try:
        fs = os.fstat(f.fileno())
        if (fs.st_ino, fs.st_dev) != (st.st_ino, st.st_dev) or not _stat.S_ISREG(fs.st_mode) or fs.st_nlink > 1:
            raise BaglantiVar("dosya okunurken değişti ya da sabit bağlantılı")
    except BaseException:
        f.close()
        raise
    return f


def dosyalar(top: Path | str, *, atla: bool = False) -> list[tuple[str, str, int]]:
    """Sorted `(rel_posix, abspath, size)` of every regular file under `top`. A name-surrogate link, a hard-linked
    file or a device / other special entry anywhere -> `BaglantiVar`. Cloud placeholders are plain files.
    `atla=True` skips `__pycache__` dirs (generated noise of a source tree). Caps -> `KaynakHatasi`."""
    top = str(top)
    if gpaths.is_link(top):
        raise BaglantiVar("kaynak bir bağlantı (junction / sembolik bağ)")
    if not os.path.isdir(top):
        raise KaynakHatasi("kaynak bir klasör değil")
    out: list[tuple[str, str, int]] = []
    toplam = 0
    stack = [""]
    while stack:
        rel = stack.pop()
        with os.scandir(os.path.join(top, rel) if rel else top) as it:
            for e in it:
                r = f"{rel}/{e.name}" if rel else e.name
                st = _lstat(e.path)
                if gpaths._st_is_link(st):
                    raise BaglantiVar(f"kaynakta bağlantı var: {r}")
                if _stat.S_ISDIR(st.st_mode):
                    if not (atla and e.name in _ATLA_DIZIN):
                        stack.append(r)
                    continue
                if not _stat.S_ISREG(st.st_mode):
                    raise BaglantiVar(f"kaynakta düzenli olmayan dosya var: {r}")
                if st.st_nlink > 1:
                    raise BaglantiVar(f"kaynakta sabit bağlantılı dosya var: {r}")
                toplam += st.st_size
                out.append((r, e.path, st.st_size))
                if len(out) > DOSYA_MAX:
                    raise KaynakHatasi(f"kaynakta çok fazla dosya var (en çok {DOSYA_MAX})")
                if toplam > BOYUT_MAX:
                    raise KaynakHatasi(f"kaynak çok büyük (en çok {BOYUT_MAX // (1024 * 1024)} MB)")
    out.sort()
    return out


# ---------------------------------------------------------------- secret scan (shared with core_branch)
def _gizli_ad(rel: str) -> bool:
    low = str(rel or "").replace("\\", "/").lower()
    if low in _GIZLI_TAM_YOL:
        return True
    segs = [s for s in low.split("/") if s]
    if not segs:
        return False
    base = segs[-1]
    if base in _GIZLI_AD or base.endswith(_GIZLI_UZANTI):
        return True
    return any(s == ".env" or s.startswith(".env.") for s in segs)


def _parola_degeri_gizli(line: str, pos: int) -> bool:
    """True when a `parola alanı` finding assigns a hardcoded non-placeholder literal (not `getpass()`, `None`, etc.)."""
    tail = line[pos:]
    m = re.search(r"([:=])\s*(.+)$", tail)
    if not m:
        return False
    sep, rhs = m.group(1), m.group(2).strip()
    if not rhs:
        return False
    mq = _STR_LIT_RE.match(rhs)
    if mq:
        prefix = rhs[:mq.start(1)].lower()
        q = mq.group(1)
        start = mq.end()
        end = rhs.find(q, start)
        val = (rhs[start:end] if end >= start else rhs[start:]).strip()
        if "f" in prefix and re.fullmatch(r"\{[^{}]+\}", val):
            return False
        return len(val) >= 6 and val.lower() not in _PAROLA_YOKSAY and not _SAHTE_YER_RE.fullmatch(val)
    val = rhs.split("#", 1)[0].strip().rstrip(",;)}]")
    if not val or "(" in val or "[" in val or val.startswith(("$", "{", "<")):
        return False
    if sep == "=" and _PY_ATTR_RE.fullmatch(val):
        return False
    min_len = 5 if "." in val else 6
    if len(val) < min_len:
        return False
    return val.lower() not in _PAROLA_YOKSAY and not _SAHTE_YER_RE.fullmatch(val)


def _decode_for_scan(raw: bytes) -> list[str]:
    """Decode `raw` as UTF-8 plus UTF-16LE/BE when a BOM or NUL-interleaved ASCII pattern is present."""
    texts = [raw.decode("utf-8", "replace")]
    if raw.startswith(b"\xff\xfe"):
        body = raw[2:]
        texts.append(body[:len(body) - (len(body) % 2)].decode("utf-16-le", "replace"))
    elif raw.startswith(b"\xfe\xff"):
        body = raw[2:]
        texts.append(body[:len(body) - (len(body) % 2)].decode("utf-16-be", "replace"))
    elif b"\x00" in raw and len(raw) >= 8:
        even_len = len(raw) - (len(raw) % 2)
        even_nul = raw[0:even_len:2].count(0)
        odd_nul = raw[1:even_len:2].count(0)
        half = even_len // 2
        if odd_nul >= 4 and odd_nul * 3 >= half:
            texts.append(raw[:even_len].decode("utf-16-le", "replace"))
        if even_nul >= 4 and even_nul * 3 >= half:
            texts.append(raw[:even_len].decode("utf-16-be", "replace"))
    return texts


def gizli_tara_dosya(rel: str, raw: bytes) -> list[dict]:
    """Hardened secret scan over one `(rel, raw_bytes)` pair (shared with `core_branch`): secret filenames,
    UTF-8/UTF-16 decoding, `core.secret_filter` + `tools.secret_scan.KINDS` without ignore/fake exemptions,
    and hardcoded password literals."""
    from core import secret_filter
    from tools import secret_scan

    if _gizli_ad(rel):
        return [{"where": rel, "line": 0, "kind": "gizli dosya adı"}]
    out: list[dict] = []
    seen_hits: set[tuple[int, str]] = set()
    for text in _decode_for_scan(raw):
        for lineno, line in enumerate(text.splitlines(), 1):
            for kind, pos in secret_filter.findings(line):
                if kind in secret_scan.KINDS or (kind == "parola alanı" and _parola_degeri_gizli(line, pos)):
                    key = (lineno, kind)
                    if key not in seen_hits:
                        seen_hits.add(key)
                        out.append({"where": rel, "line": lineno, "kind": kind})
    return out


def gizli_tara(top: Path | str) -> list[dict]:
    """Secret findings in a tree: `[{where, line, kind}]` (location + kind only). Secret-shaped file names count
    (format check, not intent). Every byte of every file is scanned with the shared hardened scanner
    (`gizli_tara_dosya`: UTF-8/UTF-16, password literals, `core.secret_filter` + `tools.secret_scan.KINDS`;
    no `secret-scan: ignore` or "looks fake" exemption)."""
    out: list[dict] = []
    for rel, ap, _size in dosyalar(top):
        if _gizli_ad(rel):
            out.append({"where": rel, "line": 0, "kind": "gizli dosya adı"})
            continue
        with guvenli_ac(ap) as f:
            raw = f.read()
        out.extend(gizli_tara_dosya(rel, raw))
    return out


def _gizli_hata(bulgular: list) -> GizliBilgi:
    yer = ", ".join(f"{b['where']}:{b['line']} ({b['kind']})" for b in bulgular[:5])
    return GizliBilgi(f"kodda gizli bilgi var, kullanılamaz: {yer}", bulgular)


# ---------------------------------------------------------------- kaynak
def taslak_dir(eid: str) -> Path:
    """Lucy's draft dir of an extension (`olustur` writes the skeleton here). Validated, not created."""
    return gpaths.require_root() / "staging" / gpaths.check_id(eid) / TASLAK


def _gorev_koku() -> Path:
    from core.task_engine import workspace

    return workspace.root()


def _gercek(p: str) -> str:
    return os.path.normcase(os.path.realpath(p))


def _lucy_gorevi(gercek: str, wr: str, depo=None) -> str | None:
    """Id of the mission whose workspace is the deepest one holding `gercek` (or being it), when that mission is
    Lucy's own (`oncelik == "kendi"`, or a sub-agent whose root mission is); else None. A workspace that is not
    strictly inside the workspace root `wr` (or is a link) never counts."""
    from core.task_engine.mission import MissionStore

    depo = depo if depo is not None else MissionStore()
    gorevler = {m.id: m for m in depo.all()}
    en_iyi, en_iyi_w = None, ""
    for m in gorevler.values():
        ws = str(getattr(m, "workspace", "") or "")
        if not ws or gpaths.is_link(ws):
            continue
        try:
            w = _gercek(ws)
            if not gpaths.inside(w, wr):
                continue
            if gercek != w and os.path.commonpath([w, gercek]) != w:
                continue
        except (OSError, ValueError):
            continue
        if len(w) > len(en_iyi_w):
            en_iyi, en_iyi_w = m, w
    if en_iyi is None:
        return None
    sahip, seen = en_iyi, set()
    while getattr(sahip, "oncelik", "") != "kendi":
        parent = str(getattr(sahip, "parent_id", "") or "")
        if not parent or parent in seen or parent not in gorevler:
            return None
        seen.add(parent)
        sahip = gorevler[parent]
    return en_iyi.id


def kaynak_coz(kaynak: str | Path, eid: str, *, depo=None) -> tuple[Path, str]:
    """Resolve `kaynak` to its real path and a CORE-made label (`staging:<rel>` / `gorev:<mid>`), or
    `KaynakHatasi`. Containment is exactly {Gelistirme/staging/<eid>/<draft>, workspace.root()/<Lucy's mission>}
    after link resolution; `staging/<eid>` itself and CORE's `.part` copies are refused."""
    gpaths.check_id(eid)
    s = str(kaynak or "").strip().strip('"')
    if not s or not os.path.isabs(s):
        raise KaynakHatasi("kaynak mutlak bir klasör yolu olmalı")
    try:
        gp = _gercek(s)
    except (OSError, ValueError):
        raise KaynakHatasi("kaynağın gerçek yolu çözülemedi") from None
    r = gpaths.require_root()
    stg = r / "staging"
    if gpaths.inside(gp, stg):
        ust = stg / eid
        rel = os.path.relpath(gp, _gercek(str(stg))).replace(os.sep, "/")
        if gpaths.is_link(stg) or gpaths.is_link(ust) or not gpaths.inside(gp, ust)                 or any(p.endswith(gpaths.PART) for p in rel.split("/")):
            raise KaynakHatasi(f"taslak alanında kaynak yalnız bu eklentinin bir taslak klasörü olabilir "
                               f"(staging/{eid}/...)")
        return Path(os.path.realpath(s)), f"staging:{rel}"
    try:
        wr = _gorev_koku()
        wr_g = _gercek(str(wr))
    except (ImportError, OSError, ValueError, KeyError):
        wr_g = None
    if wr_g is not None and gpaths.inside(gp, wr_g):
        mid = _lucy_gorevi(gp, wr_g, depo)
        if mid is None:
            raise KaynakHatasi("bu klasör benim kendi görevlerimden birinin değil (Eray'ın projesi kullanılamaz)")
        return Path(os.path.realpath(s)), f"gorev:{mid}"
    raise KaynakHatasi("kaynak yalnız kendi taslak alanımda ya da kendi görevimin klasöründe olabilir")


# ---------------------------------------------------------------- copy
def kopyala(src: Path | str, dst: Path | str, *, atla: bool = False) -> int:
    """Copy the regular files of `src` into the NEW dir `dst` (must not exist); returns bytes copied. Every file is
    opened with `guvenli_ac`; the caps hold while copying, too."""
    dst = Path(dst)
    dst.mkdir(parents=False, exist_ok=False)
    toplam = 0
    for rel, ap, _size in dosyalar(src, atla=atla):
        hedef = dst.joinpath(*rel.split("/"))
        hedef.parent.mkdir(parents=True, exist_ok=True)
        with guvenli_ac(ap) as fi, open(hedef, "xb") as fo:
            while True:
                b = fi.read(_CHUNK)
                if not b:
                    break
                toplam += len(b)
                if toplam > BOYUT_MAX:
                    raise KaynakHatasi(f"kaynak çok büyük (en çok {BOYUT_MAX // (1024 * 1024)} MB)")
                fo.write(b)
    return toplam


def al(eid: str, kaynak: str | Path, *, depo=None) -> dict:
    """Snapshot `kaynak` for extension `eid`: copy -> secret scan of the copy -> manifest (id must match) -> tree
    hash -> `staging/<id>/<hash>/` -> registry row (same tree returns the same row). Returns
    `{snapshot_id, tree_hash, boyut, kaynak, yol, durum}` (CORE-made values only)."""
    from core.gelistirme import manifest, registry

    gelistirme.gsec_kontrol(real=gpaths._real_mode())
    gpaths.check_id(eid)
    src, label = kaynak_coz(kaynak, eid, depo=depo)
    with _LOCK:
        r = gpaths.ensure_layout()
        ust = r / "staging" / eid
        if gpaths.is_link(ust):
            raise BaglantiVar("taslak alanında bağlantı var")
        ust.mkdir(exist_ok=True)
        if not gpaths.inside(ust, r):
            raise BaglantiVar("taslak alanında bağlantı var")
        part = ust / f"{uuid.uuid4().hex}{gpaths.PART}"
        try:
            boyut = kopyala(src, part, atla=True)
            bulgular = gizli_tara(part)
            if bulgular:
                raise _gizli_hata(bulgular)
            m = manifest.load(part)
            if m.id != eid:
                raise ManifestHatasi(f"manifest kimliği ({m.id}) eklentiyle ({eid}) uyuşmuyor")
            h = gpaths.tree_hash(part, cache=False)
            dst = gpaths.staging_dir(eid, h)
            if os.path.lexists(dst):
                ok = False
                if not gpaths.is_link(dst) and dst.is_dir():
                    try:
                        ok = gpaths.tree_hash(dst, cache=False) == h
                    except (BaglantiVar, OSError):
                        ok = False
                if ok:
                    sil(part, ust)
                else:
                    sil(dst, ust)     # a changed copy under a hash name is CORE's own stale tree: rebuilt
                    os.replace(part, dst)
            else:
                os.replace(part, dst)
        except BaseException:
            try:
                sil(part, ust)
            except (OSError, GelistirmeHatasi) as e:
                _log("warning", f"anlık kopya artığı silinemedi: {type(e).__name__}")
            raise
        registry.eklenti_ekle(eid, kaynak="lucy")
        sid = registry.snapshot_ekle(eid, h, kaynak=label, boyut=boyut)
        row = registry.snapshot(sid) or {}
    _log("info", f"anlık kopya: {eid} #{sid} {h[:12]} ({label})")
    return {"snapshot_id": sid, "tree_hash": h, "boyut": boyut, "kaynak": label, "yol": str(dst),
            "durum": row.get("durum", "aday")}


def ozet_dosya(p: str) -> str:
    """sha256 of one file (backup zips)."""
    h = hashlib.sha256()
    with open(p, "rb") as f:
        while True:
            b = f.read(_CHUNK)
            if not b:
                break
            h.update(b)
    return h.hexdigest()
