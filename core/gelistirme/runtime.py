"""Sandbox Python runtime and extension venvs (ADR-056 S6.2, K6-3; critic KRITIK 1).

Execution rule (§1.7): nothing under the Gelistirme root is ever executed outside `sandbox_win.spawn`. This module
only COPIES files and HASHES them; every interpreter run (venv creation, pip, freeze) goes through `runner` into the
sandbox via the boot (`lucy_boot.py modul ...`, so the CVE-2024-4030 mkdir shim is active).

- Runtime `runtime/python/`: a copy of CORE's own base Python (`sys.base_prefix`: interpreter, DLLs, stdlib; no
  site-packages, tests, IDLE or Tk). The version comes from CORE's own `sys.version_info` and the `python3XY.dll` file
  (metadata, never by running the copy). Built in `python.part`, hashed, renamed; the tree hash is stored in the
  memory DB (`gelistirme_ortam`, outside Lucy's free-write files) and verified at every spawn (stat-cached). A
  mismatch -> `KumHavuzuYok` (spawn refused) until `onar()` rebuilds it from the source.
- Boot `runtime/boot/`: CORE-constant text (`boot_src`); its hash must equal `boot_src.ozet()`, else it is rewritten.
- One RX grant of the shared capability SID on `runtime/` and one on `venvs/` (inheritance; never per spawn).
- Venv `venvs/<depshash>/`: created fresh only, never upgraded in place. Steps, each in the sandbox of the requesting
  extension: `venv --without-pip` (M on the fresh dir for that container only), then pip from the runtime's bundled
  ensurepip wheel (CORE writes a `.pth` naming the wheel; `internetClient` for this install step only, wheels only,
  `--isolated` so a pip config the extension left in its own calisma cannot redirect the index for a venv other
  extensions share), then `pip freeze` -> `kilit.txt` (CORE stores the sandbox's output as text). M is removed, the
  tree is hashed and recorded; an unrecorded (aborted) or mismatched venv is deleted and rebuilt. The build holds the
  extension's container alone (`runner.kurulum_ozel`): no other process of it is alive while it has M on the venv.
CORE writes into a sandbox-made tree only after that sandbox's Job is closed and a link walk found no link.
G-SEC: every entry point raises `GsecKapali` in Lucy's process unless `autonomy.enabled()`.
"""
from __future__ import annotations

import os
import re
import shutil
import stat as _stat
import sys
import threading
import time
from pathlib import Path

from core import gelistirme
from core.gelistirme import BaglantiVar, GelistirmeHatasi, boot_src
from core.gelistirme import paths as gpaths
from core.gelistirme.sandbox_win import KumHavuzuYok

PYTHON = "python"
BOOT = "boot"
PTH_ADI = "_lucy_pip.pth"
KILIT = "kilit.txt"
VENV_MB = 4096                 # engineering: size ceiling of one venv while it is built
KILIT_SATIR_MAX = 2000         # engineering: lines kept from `pip freeze`
_KILIT_SATIR_UZUNLUK = 300
_TABLO = "gelistirme_ortam"
# Copied from the base Python: these top-level files and dirs only; under Lib/ these dirs are skipped.
_UST_DOSYA_RE = re.compile(r"(python[0-9w]*\.exe|python[0-9]*\.dll|vcruntime[0-9_]*\.dll)", re.IGNORECASE)
_UST_DIZIN = ("DLLs", "Lib")
_ATLA = frozenset({"lib/site-packages", "lib/test", "lib/idlelib", "lib/tkinter", "lib/turtledemo"})
_KONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")

_LOCK = threading.RLock()
_VENV_KILIT: dict[str, threading.Lock] = {}   # one lock per deps hash (a slow pip install blocks only its venv)


def _venv_kilidi(dh: str) -> threading.Lock:
    with _LOCK:
        return _VENV_KILIT.setdefault(dh, threading.Lock())


class KurulumHatasi(KumHavuzuYok):
    """A venv step failed in the sandbox; `log_tail` holds that run's output (external data)."""

    def __init__(self, neden: str, log_tail: list[str] | None = None) -> None:
        super().__init__(neden)
        self.log_tail = list(log_tail or [])


def _log(level: str, msg: str) -> None:
    try:
        from core.system_log import system_log

        system_log(level, "gelistirme", msg)
    except (ImportError, OSError, ValueError, TypeError):
        return


def _gsec() -> None:
    gelistirme.gsec_kontrol(real=gpaths._real_mode())


# ---------------------------------------------------------------- records (memory DB)
_DDL = f"""CREATE TABLE IF NOT EXISTS {_TABLO}(
  tur TEXT NOT NULL, anahtar TEXT NOT NULL, tree_hash TEXT NOT NULL, surum TEXT NOT NULL DEFAULT '',
  kilit TEXT NOT NULL DEFAULT '', olusturma REAL NOT NULL, PRIMARY KEY(tur, anahtar));"""


def _db():
    from memory import db

    _gsec()
    p = db.default_path()

    def ddl() -> None:
        with db.connect(p) as c:
            c.executescript(_DDL)

    db.run_once("gelistirme.ortam.v1", p, ddl)
    return db.connect(rows=True)


def kayit(tur: str, anahtar: str) -> dict | None:
    with _db() as c:
        r = c.execute(f"SELECT * FROM {_TABLO} WHERE tur=? AND anahtar=?", (tur, anahtar)).fetchone()  # noqa: S608
        return dict(r) if r is not None else None


def _kaydet(tur: str, anahtar: str, h: str, surum: str, kilit: str = "") -> None:
    with _db() as c:
        c.execute(f"INSERT OR REPLACE INTO {_TABLO}(tur, anahtar, tree_hash, surum, kilit, olusturma) "  # noqa: S608
                  "VALUES (?, ?, ?, ?, ?, ?)", (tur, anahtar, h, surum, kilit, time.time()))


def _kayit_sil(tur: str, anahtar: str) -> None:
    with _db() as c:
        c.execute(f"DELETE FROM {_TABLO} WHERE tur=? AND anahtar=?", (tur, anahtar))  # noqa: S608


# ---------------------------------------------------------------- paths
def _kaynak() -> Path:
    """CORE's own base Python install (the copy source; never opened to the sandbox)."""
    return Path(sys.base_prefix)


def surum() -> str:
    """Version of the runtime copy from metadata: CORE's own `sys.version_info` (the copy source is CORE's base
    Python) cross-checked against the `python3XY.dll` file in the source. Never runs an interpreter."""
    v = sys.version_info
    if not (_kaynak() / f"python{v.major}{v.minor}.dll").is_file():
        raise KumHavuzuYok("kum havuzu kurulamadı: kaynak Python sürümü dosyadan doğrulanamadı")
    return f"{v.major}.{v.minor}.{v.micro}"


def python_dizini() -> Path:
    return gpaths.runtime_dir() / PYTHON


def boot_dizini() -> Path:
    return gpaths.runtime_dir() / BOOT


def yorumlayici() -> Path:
    return python_dizini() / "python.exe"


def venv_yorumlayici(d: Path) -> Path:
    return Path(d) / "Scripts" / "python.exe"


def _sil(p: Path) -> None:
    """Delete a CORE-made tree strictly under the root. A link (including a dangling junction) is removed as a link
    via `snapshot.sil` (never entered)."""
    from core.gelistirme import snapshot as gsnap

    r = gpaths.require_root()
    try:
        gsnap.sil(p, r)
    except GelistirmeHatasi as e:
        raise KumHavuzuYok(f"kum havuzu kurulamadı: {e}") from e


def _guvenli_dizin(d: Path) -> None:
    r = gpaths.require_root()
    if gpaths.is_link(d) or not d.is_dir() or not gpaths.inside(d, r):
        raise KumHavuzuYok("kum havuzu kurulamadı: klasör güvenli değil")
    linkler = gpaths.links_in(d)
    if linkler:
        raise KumHavuzuYok(f"kum havuzu kurulamadı: klasörde bağlantı var ({linkler[0]})")


# ---------------------------------------------------------------- runtime copy
def _atla(rel: str) -> bool:
    low = rel.lower()
    return low.rsplit("/", 1)[-1] == "__pycache__" or low in _ATLA


def _kopyala(src: Path, dst: Path) -> int:
    """Copy the interpreter, DLLs and stdlib (data only; ACLs come from inheritance). Links in the source are
    skipped, never followed. Returns the number of files."""
    n = 0
    for e in os.scandir(src):
        if e.is_file(follow_symlinks=False) and _UST_DOSYA_RE.fullmatch(e.name) and not gpaths.is_link(e.path):
            shutil.copyfile(e.path, dst / e.name)
            n += 1
    for top in _UST_DIZIN:
        stack = [top]
        while stack:
            rel = stack.pop()
            s = src / rel
            if gpaths.is_link(s) or not s.is_dir():
                continue
            hedef = dst / rel
            hedef.mkdir(exist_ok=True)
            if gpaths.is_link(hedef):
                raise KumHavuzuYok("kum havuzu kurulamadı: çalışma ortamı kopyasında bağlantı var")
            with os.scandir(s) as it:
                for e in it:
                    r = f"{rel}/{e.name}"
                    if gpaths.is_link(e.path):
                        _log("warning", f"çalışma ortamı kopyası: bağlantı atlandı ({r})")
                        continue
                    if e.is_dir(follow_symlinks=False):
                        if not _atla(r):
                            stack.append(r)
                    elif e.is_file(follow_symlinks=False):
                        shutil.copyfile(e.path, hedef / e.name)
                        n += 1
    return n


def _kur_runtime(py: Path) -> None:
    rt = gpaths.runtime_dir()
    part = rt / (PYTHON + gpaths.PART)
    _sil(part)
    _sil(py)
    src = _kaynak()
    if not (src / "python.exe").is_file():
        raise KumHavuzuYok("kum havuzu kurulamadı: kaynak Python bulunamadı")
    sv = surum()
    part.mkdir()
    t0 = time.monotonic()
    n = _kopyala(src, part)
    h = gpaths.tree_hash(part)
    os.replace(part, py)
    _kaydet("runtime", PYTHON, h, sv)
    _log("info", f"kum havuzu çalışma ortamı kuruldu: Python {sv}, {n} dosya, {time.monotonic() - t0:.1f} sn")


def boot() -> Path:
    """`runtime/boot/lucy_boot.py`, verified against the CORE constant (rewritten when it differs)."""
    _gsec()
    bd = boot_dizini()
    with _LOCK:
        try:
            ok = bd.is_dir() and not gpaths.is_link(bd) and gpaths.tree_hash(bd, cache=True) == boot_src.ozet()
        except (BaglantiVar, OSError):
            ok = False
        if not ok:
            if os.path.lexists(bd):
                _log("warning", "kum havuzu boot dosyaları değişmiş; yeniden yazılıyor")
                _sil(bd)
            boot_src.yaz(bd)
            if gpaths.tree_hash(bd) != boot_src.ozet():
                raise KumHavuzuYok("kum havuzu kurulamadı: boot dosyaları doğrulanamadı")
    return bd / boot_src.BOOT_ADI


def ensure_runtime() -> Path:
    """The runtime interpreter path, after the capability grant, the hash check (or a first build) and the boot
    check. A runtime whose tree no longer matches its stored hash -> `KumHavuzuYok` (nothing is spawned)."""
    _gsec()
    gpaths.ensure_layout()
    from core.gelistirme import runner

    s = runner.sistem()
    rt = gpaths.runtime_dir()
    with _LOCK:
        s.izin(rt, s.yetenek(), "RX")
        py = python_dizini()
        rec = kayit("runtime", PYTHON)
        if rec is not None and py.is_dir() and not gpaths.is_link(py):
            try:
                h = gpaths.tree_hash(py, cache=True)
            except (BaglantiVar, OSError):
                h = None
            if h != rec["tree_hash"]:
                _log("warning", "kum havuzu çalışma ortamı kaydedilen özetle uyuşmuyor; çalıştırma reddedildi")
                raise KumHavuzuYok("kum havuzu kurulamadı: çalışma ortamı (Python kopyası) değişmiş; onarılmalı")
        else:
            _kur_runtime(py)
        boot()
    return yorumlayici()


def onar() -> Path:
    """Rebuild the runtime copy from the source (after a mismatch). Venvs keep working (same `home`)."""
    _gsec()
    with _LOCK:
        _kayit_sil("runtime", PYTHON)
        return ensure_runtime()


# ---------------------------------------------------------------- venvs
def pip_tekerlegi() -> Path:
    """The pip wheel bundled with the runtime copy (`Lib/ensurepip/_bundled/pip-*.whl`)."""
    d = python_dizini() / "Lib" / "ensurepip" / "_bundled"
    adaylar = sorted(p for p in d.glob("pip-*.whl") if p.is_file() and not gpaths.is_link(p))
    if not adaylar:
        raise KumHavuzuYok("kum havuzu kurulamadı: çalışma ortamında pip paketi yok")
    return adaylar[-1]


def _kilit(satirlar) -> str:
    out = []
    for s in satirlar:
        s = _KONTROL_RE.sub("", str(s)).strip()
        if s and not s.startswith("#"):
            out.append(s[:_KILIT_SATIR_UZUNLUK])
        if len(out) >= KILIT_SATIR_MAX:
            break
    return "\n".join(out) + ("\n" if out else "")


def _yaz_yeni(p: Path, metin: str) -> None:
    """Create a new file in a checked dir (exclusive: never through an existing name)."""
    if gpaths.is_link(p.parent) or not gpaths.inside(p.parent, gpaths.require_root()):
        raise KumHavuzuYok("kum havuzu kurulamadı: yazılacak klasör güvenli değil")
    with open(p, "x", encoding="utf-8", newline="\n") as f:
        f.write(metin)


def _temiz_yenile(d: Path) -> None:
    """Copy `d` as CORE into a fresh `.part` dir (inheriting clean `venvs/` RX ACLs, dropping any explicit DACLs the
    sandboxed builder could have set) and atomically replace `d`."""
    from core.gelistirme import snapshot as gsnap

    part = d.parent / (d.name + gpaths.PART)
    _sil(part)
    part.mkdir(parents=False, exist_ok=False)
    try:
        stack = [""]
        while stack:
            rel = stack.pop()
            cur = d / rel if rel else d
            with os.scandir(cur) as it:
                for e in it:
                    r = f"{rel}/{e.name}" if rel else e.name
                    st = os.lstat(e.path)
                    if gpaths._st_is_link(st):
                        raise KumHavuzuYok(f"kum havuzu kurulamadı: sanal ortamda bağlantı var ({r})")
                    hedef = part.joinpath(*r.split("/"))
                    if _stat.S_ISDIR(st.st_mode):
                        hedef.mkdir(parents=False, exist_ok=False)
                        stack.append(r)
                    elif _stat.S_ISREG(st.st_mode):
                        if st.st_nlink > 1:
                            raise KumHavuzuYok(f"kum havuzu kurulamadı: sanal ortamda sabit bağlantı var ({r})")
                        with gsnap.guvenli_ac(e.path) as fi, open(hedef, "xb") as fo:
                            shutil.copyfileobj(fi, fo, length=1 << 20)
                    else:
                        raise KumHavuzuYok(f"kum havuzu kurulamadı: sanal ortamda düzenli olmayan dosya var ({r})")
        _sil(d)
        os.replace(part, d)
    except BaseException:
        try:
            _sil(part)
        except (OSError, GelistirmeHatasi) as ex:
            _log("warning", f"sanal ortam kopya artığı silinemedi: {type(ex).__name__}")
        raise


def _kur_venv(d: Path, m, eid: str) -> str:
    from core.gelistirme import runner

    s = runner.sistem()
    prof = runner.profil(eid)
    d.mkdir()
    _guvenli_dizin(d)
    s.izin(d, prof.sid, "M")
    disk = ((d, VENV_MB),)
    kaldirdi = False
    try:
        k = runner.modul_calistir(eid, yorumlayici(), ["venv", "--without-pip", str(d)], disk=disk)
        if not k.ok:
            raise KurulumHatasi(f"kum havuzu kurulamadı: sanal ortam oluşturulamadı ({k.neden})", k.log_tail)
        _guvenli_dizin(d)
        vpy = venv_yorumlayici(d)
        sp = d / "Lib" / "site-packages"
        if not vpy.is_file() or not (d / "pyvenv.cfg").is_file() or not sp.is_dir() or gpaths.is_link(sp):
            raise KumHavuzuYok("kum havuzu kurulamadı: sanal ortam eksik oluştu")
        _yaz_yeni(sp / PTH_ADI, str(pip_tekerlegi()) + "\n")
        k = runner.modul_calistir(eid, vpy, ["pip", "--isolated", "install", "--no-input",
                                             "--disable-pip-version-check", "--no-cache-dir", "--only-binary=:all:",
                                             "--no-warn-script-location", *m.bagimliliklar], ag=True, disk=disk)
        if not k.ok:
            raise KurulumHatasi(f"kum havuzu kurulamadı: bağımlılıklar kurulamadı ({k.neden}; yalnız hazır "
                                "paketler (wheel) kurulabilir)", k.log_tail)
        _guvenli_dizin(d)
        kaldirdi = True
        if not s.izin_kaldir(d, prof.sid):
            raise KumHavuzuYok("kum havuzu kurulamadı: sanal ortam yazma izni kaldırılamadı")
        _temiz_yenile(d)
        k = runner.modul_calistir(eid, vpy, ["pip", "--isolated", "freeze", "--disable-pip-version-check"],
                                  cikti_topla=True)
        if not k.ok:
            raise KurulumHatasi(f"kum havuzu kurulamadı: bağımlılık kilidi alınamadı ({k.neden})", k.log_tail)
        _guvenli_dizin(d)
        kilit = _kilit(k.cikti)
        _yaz_yeni(d / KILIT, kilit)
    finally:
        if not kaldirdi and not s.izin_kaldir(d, prof.sid):
            _log("warning", f"sanal ortam yazma izni kaldırılamadı ({d.name[:12]})")
    return kilit


def ensure_venv(m, eid: str) -> Path | None:
    """The venv dir for the manifest's pinned deps (None when there are none: the runtime itself is used).
    A recorded venv is hash-checked; an unrecorded or mismatched one is deleted and created fresh."""
    _gsec()
    if not m.bagimliliklar:
        return None
    gpaths.check_id(eid)
    gpaths.ensure_layout()
    from core.gelistirme import runner

    s = runner.sistem()
    dh = m.deps_hash()
    d = gpaths.venv_dir(dh)
    s.izin(d.parent, s.yetenek(), "RX")
    with _venv_kilidi(dh):
        rec = kayit("venv", dh)
        if rec is not None and d.is_dir() and not gpaths.is_link(d):
            try:
                if gpaths.tree_hash(d, cache=True) == rec["tree_hash"]:
                    return d
            except (BaglantiVar, OSError):
                pass
            _log("warning", f"sanal ortam {dh[:12]} kaydedilen özetle uyuşmuyor; yeniden kuruluyor")
        if rec is not None:
            _kayit_sil("venv", dh)
        _sil(d)
        try:
            with runner.kurulum_ozel(eid):
                kilit = _kur_venv(d, m, eid)
                h = gpaths.tree_hash(d)
        except (GelistirmeHatasi, OSError, ValueError):
            try:
                _sil(d)
            except (OSError, GelistirmeHatasi) as e:
                _log("warning", f"yarım sanal ortam silinemedi: {type(e).__name__}")
            raise
        _kaydet("venv", dh, h, surum(), kilit)
        _log("info", f"sanal ortam kuruldu: {dh[:12]} ({len(m.bagimliliklar)} bağımlılık)")
    return d
