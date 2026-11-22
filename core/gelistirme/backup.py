"""Verified extension backups (ADR-056 S5, critic v1 YUKSEK "crash consistency"; red line 1).

Root: `paths.backup_root()` = `%LOCALAPPDATA%\\LucyYedek\\eklentiler` in Lucy's process (eray-owned, so Lucy's own
delete tools need Eray there; temp dirs under tests). One zip per promoted version: `<id>-<ver>-<ts>.zip`.
- `yedekle`: zip the tree to `<name>.part` while hashing what was read, fsync, reopen and verify (CRC + the tree
  hash re-derived from the zip entries = a restore rehearsal in memory), then `os.replace` to the final name. A
  promotion flips its pointer only after this returned (data-loss rule).
- `restore_version` / `restore`: rebuild version FOLDERS only (extract to `<ver>.part` -> tree hash must equal the
  registry row -> swap in; a changed folder is kept aside as `<ver>.eski-<ts>`, never deleted). Registry rows are
  never overwritten from a backup; only the state of a row whose folder now matches its hash is re-derived.
- `prune(eid)`: removes only files matching the strict zip name of a registered extension inside the resolved
  backup dir, never the zip of the active or the previous version, never a zip younger than `YENI_SN`, and nothing
  while the extension has no active version.
"""
from __future__ import annotations

import hashlib
import os
import re
import threading
import time
import zipfile
from pathlib import Path

from core import gelistirme
from core.gelistirme import BaglantiVar, GelistirmeHatasi, GsecKapali, KokYok
from core.gelistirme import paths as gpaths
from core.gelistirme import snapshot as gsnap

ZIP_RE = re.compile(r"(?P<id>[a-z0-9_]{1,40})-(?P<ver>\d{1,6}\.\d{1,6}\.\d{1,6})-(?P<ts>\d{8}T\d{6}-\d{6})\.zip")
YENI_SN = 600.0        # engineering: a zip this young may belong to a promotion in flight; prune leaves it
ZIP_GIRDI_MAX = gsnap.DOSYA_MAX
ZIP_ACIK_MAX = gsnap.BOYUT_MAX
_CHUNK = 1 << 20

_LOCK = threading.RLock()
_SON_TS = [0]


class YedekHatasi(GelistirmeHatasi):
    """A backup could not be written or did not verify."""


def _log(level: str, msg: str) -> None:
    try:
        from core.system_log import system_log

        system_log(level, "gelistirme", msg)
    except (ImportError, OSError, ValueError, TypeError):
        pass


def agac_ozeti(rows) -> str:
    """The `paths.tree_hash` formula over `(rel, size, sha256)` rows."""
    h = hashlib.sha256()
    for r, size, digest in sorted(rows):
        h.update(f"{r}\0{size}\0{digest}\n".encode())
    return h.hexdigest()


def kok() -> Path:
    """The backup dir (created when missing, one level at a time, never through a link), or `KokYok`. G-SEC
    gated in Lucy's process."""
    gelistirme.gsec_kontrol(real=gpaths._real_mode())
    b = gpaths.backup_root()
    if b is None:
        raise KokYok("yedek alanı kullanılamıyor (kök Eray'ın değil ya da güvenli değil)")
    for d in (b.parent, b):
        if gpaths.is_link(d):
            raise KokYok("yedek kökü bir bağlantı")
        if not d.is_dir():
            if not d.parent.is_dir():
                raise KokYok("yedek kökünün üst klasörü yok")
            d.mkdir(exist_ok=True)
    if gpaths.is_link(b) or os.path.normcase(os.path.realpath(b)) != os.path.normcase(os.path.abspath(b)):
        raise KokYok("yedek kökü bir bağlantı üstünden")
    return b


def _ts() -> str:
    """UTC stamp, unique and increasing within the process (coarse clocks and DST never repeat a name)."""
    with _LOCK:
        us = max(int(time.time() * 1_000_000), _SON_TS[0] + 1)
        _SON_TS[0] = us
    return time.strftime("%Y%m%dT%H%M%S", time.gmtime(us // 1_000_000)) + f"-{us % 1_000_000:06d}"


def _guvenli_ad(name: str) -> str | None:
    """A zip entry name -> a safe relative posix path, or None (absolute, drive, `..`, device name, backslash)."""
    if not name or "\\" in name or name.startswith("/") or ":" in name or "\0" in name:
        return None
    parts = name.split("/")
    if any(p in ("", ".", "..") for p in parts):
        return None
    if any(p.split(".", 1)[0].lower() in gpaths._AYGIT for p in parts):
        return None
    return name


def yedekle(eid: str, surum: str, kaynak_dir: Path | str, tree_hash: str) -> tuple[Path, str]:
    """Write and verify `<id>-<ver>-<ts>.zip` of `kaynak_dir`, whose content must hash to `tree_hash`. Returns
    `(zip path, sha256 of the zip file)`; any mismatch -> `YedekHatasi` and no zip is left behind."""
    gpaths.check_id(eid)
    gpaths.check_surum(surum)
    gpaths.check_hash(tree_hash)
    with _LOCK:
        b = kok()
        ad = f"{eid}-{surum}-{_ts()}.zip"
        son = b / ad
        tmp = b / (ad + gpaths.PART)
        if os.path.lexists(son) or os.path.lexists(tmp):
            raise YedekHatasi("aynı adlı yedek zaten var")
        try:
            rows = []
            with zipfile.ZipFile(tmp, "x", compression=zipfile.ZIP_DEFLATED) as zf:
                for rel, ap, _size in gsnap.dosyalar(kaynak_dir):
                    h = hashlib.sha256()
                    n = 0
                    zi = zipfile.ZipInfo(rel, date_time=(1980, 1, 1, 0, 0, 0))
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    with gsnap.guvenli_ac(ap) as fi, zf.open(zi, "w") as fo:
                        while True:
                            chunk = fi.read(_CHUNK)
                            if not chunk:
                                break
                            h.update(chunk)
                            n += len(chunk)
                            fo.write(chunk)
                    rows.append((rel, n, h.hexdigest()))
            if agac_ozeti(rows) != tree_hash:
                raise YedekHatasi("yedeklenen içerik beklenen özetle uyuşmuyor (kod değişmiş)")
            with open(tmp, "rb+") as f:
                os.fsync(f.fileno())
            if zip_ozeti(tmp) != tree_hash:
                raise YedekHatasi("yedek doğrulanamadı")
            os.replace(tmp, son)
            zh = gsnap.ozet_dosya(str(son))
            if not dogrula(son, eid=eid, surum=surum, tree_hash=tree_hash, yedek_hash=zh):
                raise YedekHatasi("yedek yazıldıktan sonra doğrulanamadı")
        except GsecKapali:
            raise
        except (OSError, zipfile.BadZipFile, ValueError, BaglantiVar, GelistirmeHatasi) as e:
            for p in (tmp, son):
                try:
                    if os.path.lexists(p) and not gpaths.is_link(p):
                        os.unlink(p)
                except OSError:
                    pass
            if isinstance(e, YedekHatasi):
                raise
            raise YedekHatasi(f"yedek yazılamadı: {type(e).__name__}") from None
    _log("info", f"yedek: {ad}")
    return son, zh


def zip_ozeti(yol: Path | str) -> str | None:
    """Tree hash re-derived from a zip's entries (reads and CRC-checks every byte), or None when the zip is broken,
    holds an unsafe or duplicate name, or exceeds the caps."""
    rows, seen, toplam = [], set(), 0
    try:
        with zipfile.ZipFile(yol, "r") as zf:
            infos = zf.infolist()
            if len(infos) > ZIP_GIRDI_MAX:
                return None
            for zi in infos:
                if zi.is_dir():
                    continue
                ad = _guvenli_ad(zi.filename)
                if ad is None or ad.lower() in seen:
                    return None
                seen.add(ad.lower())
                h = hashlib.sha256()
                n = 0
                with zf.open(zi, "r") as f:
                    while True:
                        chunk = f.read(_CHUNK)
                        if not chunk:
                            break
                        n += len(chunk)
                        toplam += len(chunk)
                        if toplam > ZIP_ACIK_MAX:
                            return None
                        h.update(chunk)
                rows.append((ad, n, h.hexdigest()))
    except (OSError, zipfile.BadZipFile, ValueError, RuntimeError, EOFError):
        return None
    return agac_ozeti(rows)


def _icinde(yol: Path | str) -> Path | None:
    """`yol` as a regular file directly inside the backup dir (after resolving links), else None."""
    try:
        b = kok()
        p = Path(str(yol))
        if gpaths.is_link(p) or not p.is_file():
            return None
        rp = os.path.normcase(os.path.realpath(p))
        if os.path.dirname(rp) != os.path.normcase(os.path.realpath(b)):
            return None
        return p
    except (OSError, ValueError, KokYok):
        return None


def dogrula(yol: Path | str, *, eid: str, surum: str, tree_hash: str, yedek_hash: str | None = None) -> bool:
    """The zip is ours (strict name for `eid`/`surum`, inside the backup dir), its file hash matches (when given)
    and its content re-derives `tree_hash`."""
    p = _icinde(yol)
    if p is None:
        return False
    m = ZIP_RE.fullmatch(p.name)
    if m is None or m["id"] != eid or m["ver"] != surum:
        return False
    if yedek_hash and gsnap.ozet_dosya(str(p)) != yedek_hash:
        return False
    return zip_ozeti(p) == tree_hash


def _surum_satiri(eid: str, surum: str) -> dict | None:
    from core.gelistirme import registry

    return next((r for r in registry.surumler(eid) if r["surum"] == surum), None)


def _cikar(yol: Path, hedef: Path) -> None:
    """Extract into the NEW dir `hedef` with the same caps and name rules as `zip_ozeti` (the caller verifies the
    resulting tree hash against the registry row)."""
    hedef.mkdir(parents=False, exist_ok=False)
    seen, toplam = set(), 0
    with zipfile.ZipFile(yol, "r") as zf:
        infos = zf.infolist()
        if len(infos) > ZIP_GIRDI_MAX:
            raise YedekHatasi("yedekte çok fazla dosya var")
        for zi in infos:
            if zi.is_dir():
                continue
            ad = _guvenli_ad(zi.filename)
            if ad is None or ad.lower() in seen:
                raise YedekHatasi("yedekte güvenli olmayan ya da yinelenen bir ad var")
            seen.add(ad.lower())
            out = hedef.joinpath(*ad.split("/"))
            out.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(zi, "r") as fi, open(out, "xb") as fo:
                while True:
                    chunk = fi.read(_CHUNK)
                    if not chunk:
                        break
                    toplam += len(chunk)
                    if toplam > ZIP_ACIK_MAX:
                        raise YedekHatasi("yedek açıldığında çok büyük")
                    fo.write(chunk)


def restore_version(eid: str, surum: str, yedek_yolu: str | None, yedek_hash: str | None) -> bool:
    """Rebuild `extensions/<id>/<ver>/` from its verified zip. The tree hash comes from the registry row (never from
    the zip). A folder already there and different is kept aside (`<ver>.eski-<ts>`), never deleted. True when the
    folder now hashes to the row's tree hash."""
    try:
        gpaths.check_id(eid)
        gpaths.check_surum(surum)
    except ValueError:
        return False
    row = _surum_satiri(eid, surum)
    if row is None or not yedek_yolu:
        return False
    h = row["tree_hash"]
    with _LOCK:
        if not dogrula(yedek_yolu, eid=eid, surum=surum, tree_hash=h, yedek_hash=yedek_hash or None):
            _log("warning", f"geri yükleme: yedek doğrulanamadı: {eid} {surum}")
            return False
        try:
            r = gpaths.ensure_layout()
        except (KokYok, OSError):
            return False
        ust = gpaths.extension_dir(eid)
        if gpaths.is_link(ust):
            return False
        ust.mkdir(exist_ok=True)
        if gpaths.is_link(ust) or not gpaths.inside(ust, r):
            return False
        part = gpaths.part_dir(eid, surum)
        vd = gpaths.version_dir(eid, surum)
        try:
            gsnap.sil(part, ust)
            _cikar(Path(yedek_yolu), part)
            if gpaths.tree_hash(part, cache=False) != h:
                raise YedekHatasi("geri yüklenen klasör özetle uyuşmuyor")
            if os.path.lexists(vd):
                if gpaths.is_link(vd):
                    gsnap.sil(vd, ust)
                else:
                    os.replace(vd, ust / f"{surum}.eski-{_ts()}")     # Lucy's changed folder kept aside
            os.replace(part, vd)
        except (OSError, zipfile.BadZipFile, ValueError, BaglantiVar, GelistirmeHatasi) as e:
            _log("warning", f"geri yükleme başarısız: {eid} {surum}: {type(e).__name__}")
            try:
                gsnap.sil(part, ust)
            except (OSError, GelistirmeHatasi):
                pass
            return False
        try:
            return gpaths.tree_hash(vd, cache=False) == h
        except (OSError, BaglantiVar):
            return False


def klasor_saglam(eid: str, surum: str, h: str) -> bool:
    try:
        d = gpaths.version_dir(eid, surum)
        return d.is_dir() and not gpaths.is_link(d) and gpaths.tree_hash(d, cache=False) == h
    except (OSError, ValueError, BaglantiVar, GelistirmeHatasi):
        return False


def restore(eid: str | None = None) -> dict:
    """Rebuild every non-retired version folder (of `eid`, or of all extensions) that is missing or changed. Rows
    are not overwritten: an `elle_degisti` row whose folder matches again becomes `geri_yuklendi` (active) or
    `pasif`."""
    from core.gelistirme import registry

    out = {"saglam": 0, "geri_yuklendi": 0, "basarisiz": 0}
    hedefler = [registry.eklenti(eid)] if eid else registry.eklentiler()
    for e in [x for x in hedefler if x]:
        for s in registry.surumler(e["id"]):
            if s["durum"] in ("emekli",):
                continue
            if klasor_saglam(e["id"], s["surum"], s["tree_hash"]):
                out["saglam"] += 1
            elif restore_version(e["id"], s["surum"], s.get("yedek_yolu"), s.get("yedek_hash")):
                out["geri_yuklendi"] += 1
            else:
                out["basarisiz"] += 1
                continue
            if s["durum"] == "elle_degisti":
                yeni = "geri_yuklendi" if e.get("aktif_surum") == s["surum"] else "pasif"
                try:
                    registry.surum_durum(e["id"], s["surum"], yeni, neden="klasör yedekten geri yüklendi")
                except GelistirmeHatasi:
                    pass
    return out


def prune(eid: str, *, now: float | None = None) -> int:
    """Remove old zips of `eid`; keeps the active and the previous version's zip, every zip younger than `YENI_SN`,
    and everything while `eid` has no active version or is not registered. Returns the number removed."""
    from core.gelistirme import registry

    gpaths.check_id(eid)
    t = time.time() if now is None else now
    n = 0
    with _LOCK:
        b = kok()
        e = registry.eklenti(eid)
        if e is None or not e.get("aktif_surum"):
            return 0
        satirlar = {s["surum"]: s for s in registry.surumler(eid)}
        aktif = satirlar.get(e["aktif_surum"])
        if aktif is None or not aktif.get("yedek_yolu") or _icinde(aktif["yedek_yolu"]) is None:
            return 0                # the active version has no zip on disk: nothing is pruned
        koru_surum = {v for v in (e.get("aktif_surum"), e.get("onceki_surum")) if v}
        for p in sorted(b.iterdir()):
            m = ZIP_RE.fullmatch(p.name)
            if m is None or m["id"] != eid or m["ver"] in koru_surum:
                continue
            if _icinde(p) is None:
                continue
            try:
                if t - os.lstat(p).st_mtime < YENI_SN:
                    continue
                os.unlink(p)
                n += 1
            except OSError as ex:
                _log("warning", f"eski yedek silinemedi: {p.name}: {type(ex).__name__}")
    if n:
        _log("info", f"eski yedekler temizlendi: {eid} ({n})")
    return n
