"""Test, promotion and rollback of Lucy's own extensions (ADR-056 S5, K6-6': promotion without a question).

- `test_et(sid)`: snapshot -> `test_ediliyor` -> the manifest's tests in the sandbox (`runner.run_once`, kip
  `test`) -> `gecti` / `kaldi`. A crash leaves `test_ediliyor` for `registry.reconcile` (-> `aday`).
- `terfi(sid)`: only a `gecti` snapshot whose folder still hashes to the tested tree; secret scan; smoke (kip
  `saglik`, callable tools only); VERIFIED ZIP (`backup.yedekle`) before anything else changes; copy to `<ver>.part`
  -> tree hash -> `os.replace` -> pointer flip in ONE registry transaction; post-install smoke on the installed
  folder; failure -> rollback to the previous version (else the extension is disabled). Then old zips are pruned
  (never the active or previous one). Eray away -> one `lucy_eseri` absence record (CORE-made labels only).
- `geri_al(eid)`: flip back to the previous (or a named) version; a missing / changed target folder is first
  rebuilt from its verified zip; a target that cannot be rebuilt is never activated.
Every returned text is CORE-made (`Sonuc.neden` is CORE-made per runner); the only extension output passed on is the
test names, and those only when they match a strict identifier pattern (at most 50).
"""
from __future__ import annotations

import os
import re
import threading

from core import gelistirme
from core.gelistirme import BaglantiVar, GecisHatasi, GelistirmeHatasi, GsecKapali, ManifestHatasi
from core.gelistirme import backup as gbackup
from core.gelistirme import paths as gpaths
from core.gelistirme import snapshot as gsnap

_LOCK = threading.RLock()
# Test names come from the extension's own output (external data): only a strict identifier shape reaches the model.
_TEST_AD_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_./\[\]-]{0,80}")      # `/`: the manifest lists test paths (`tests/test_a.py`)
_TEST_SAYI_MAX = 50


def _log(level: str, msg: str) -> None:
    try:
        from core.system_log import system_log

        system_log(level, "gelistirme", msg)
    except (ImportError, OSError, ValueError, TypeError):
        pass


def _run(hedef, kip: str):
    from core.gelistirme import runner

    return runner.run_once(hedef, None, kip)


def _hedef_snapshot(sid: int):
    from core.gelistirme.runner import Hedef

    return Hedef.snapshot(sid)


def _hedef_surum(eid: str, surum: str):
    from core.gelistirme.runner import Hedef

    return Hedef.surum(eid, surum)


def _snapshot_saglam(s: dict) -> bool:
    try:
        d = gpaths.staging_dir(s["eklenti"], s["tree_hash"])
        return d.is_dir() and not gpaths.is_link(d) and gpaths.tree_hash(d, cache=False) == s["tree_hash"]
    except (OSError, ValueError, BaglantiVar, GelistirmeHatasi):
        return False


# ---------------------------------------------------------------- test
def test_et(sid: int) -> dict:
    """Run the snapshot's tests in the sandbox. Returns `{gecti, neden, testler}` (CORE-made)."""
    from core.gelistirme import registry

    gelistirme.gsec_kontrol(real=gpaths._real_mode())
    with _LOCK:
        s = registry.snapshot(sid)
        if s is None:
            raise GecisHatasi(f"anlık kopya yok: {sid}")
        if s["durum"] in ("supheli", "terfi_edildi", "test_ediliyor"):
            raise GecisHatasi(f"bu anlık kopya test edilemez (durum: {s['durum']})")
        if not _snapshot_saglam(s):
            raise GecisHatasi("anlık kopya değişmiş ya da yok; yeniden kopya al")
        registry.snapshot_durum(sid, "test_ediliyor")
        try:
            r = _run(_hedef_snapshot(sid), "test")
        except BaseException:
            registry.snapshot_durum(sid, "aday", neden="test yarıda kaldı")
            raise
        testler, daha = [], 0
        if isinstance(r.deger, dict) and isinstance(r.deger.get("testler"), list):
            ham = [t for t in r.deger["testler"] if isinstance(t, dict)]
            daha = max(0, len(ham) - _TEST_SAYI_MAX)
            for t in ham[:_TEST_SAYI_MAX]:
                ad = t.get("test")
                testler.append({"test": ad if isinstance(ad, str) and _TEST_AD_RE.fullmatch(ad) else "(geçersiz test adı)",
                                "gecti": bool(t.get("gecti"))})
        neden = "" if r.ok else (r.neden or "test geçmedi")
        registry.snapshot_durum(sid, "gecti" if r.ok else "kaldi", neden=neden)
    return {"gecti": bool(r.ok), "neden": neden, "testler": testler, "test_daha": daha, "snapshot_id": sid}


# ---------------------------------------------------------------- install
def _kur(eid: str, surum: str, kaynak, h: str):
    """Copy the tested snapshot to `<ver>.part` -> hash -> `os.replace` into `extensions/<id>/<ver>/`. An orphan
    version folder (no registry row: a crash before the pointer flip) is reused when it matches, else rebuilt."""
    r = gpaths.ensure_layout()          # layout dirs checked for links before anything is created under them
    ust = gpaths.extension_dir(eid)
    if gpaths.is_link(ust):
        raise BaglantiVar("eklenti klasörü bir bağlantı")
    ust.mkdir(exist_ok=True)
    if gpaths.is_link(ust) or not gpaths.inside(ust, r):
        raise BaglantiVar("eklenti klasörü geliştirme alanının dışında")
    vd = gpaths.version_dir(eid, surum)
    if gbackup.klasor_saglam(eid, surum, h):
        return vd
    part = gpaths.part_dir(eid, surum)
    gsnap.sil(part, ust)
    try:
        gsnap.kopyala(kaynak, part)
        if gpaths.tree_hash(part, cache=False) != h:
            raise GecisHatasi("kurulan kopya test edilenle aynı değil")
        if os.path.lexists(vd):
            gsnap.sil(vd, ust)          # orphan (no registry row; checked by the caller): CORE's own stale copy
        os.replace(part, vd)
    except BaseException:
        try:
            gsnap.sil(part, ust)
        except (OSError, GelistirmeHatasi):
            pass
        raise
    return vd


def _away() -> bool:
    try:
        from core import presence

        return bool(presence.is_away())
    except (ImportError, AttributeError, OSError, ValueError):
        return False


def _yokluk(eid: str, surum: str, vd, zip_yolu, smoke: bool) -> None:
    if not _away():
        return
    try:
        from core.presence import absence

        kanit = ["testler kum havuzunda geçti"]
        if smoke:
            kanit.append("kurulumdan sonra sağlık denetimi geçti")
        kanit.append(f"doğrulanmış yedek: {os.path.basename(str(zip_yolu))}")
        absence.record("lucy_eseri", f"Kendime yeni bir araç kurdum: {eid} {surum}", kanit=kanit, ref=str(vd))
    except (ImportError, ValueError, OSError, TypeError) as e:
        _log("warning", f"yokluk kaydı yazılamadı: {type(e).__name__}")


def terfi(sid: int) -> dict:
    """Promote a tested snapshot. Refusals before any change -> `GecisHatasi` / `ManifestHatasi` (Lucy-facing).
    Returns `{ok, eklenti, surum, yedek, neden, geri_donulen, devre_disi}`."""
    from core.gelistirme import manifest, registry

    gelistirme.gsec_kontrol(real=gpaths._real_mode())
    with _LOCK:
        s = registry.snapshot(sid)
        if s is None:
            raise GecisHatasi(f"anlık kopya yok: {sid}")
        eid, h = s["eklenti"], s["tree_hash"]
        e = registry.eklenti(eid)
        if e is None or e["durum"] == "supheli":
            raise GecisHatasi("bu eklenti şüpheli olarak işaretli; terfi edilmez")
        if s["durum"] != "gecti":
            raise GecisHatasi(f"yalnız testi geçmiş anlık kopya terfi eder (durum: {s['durum']})")
        if not _snapshot_saglam(s):
            raise GecisHatasi("test edilen ile terfi edilecek aynı değil (anlık kopya değişmiş); yeniden test et")
        stg = gpaths.staging_dir(eid, h)
        m = manifest.load(stg)
        if m.id != eid:
            raise ManifestHatasi("manifest kimliği eklentiyle uyuşmuyor")
        surum = m.surum
        if any(v["surum"] == surum for v in registry.surumler(eid)):
            raise GecisHatasi(f"sürüm {surum} zaten var; manifestte sürümü yükselt")
        bulgular = gsnap.gizli_tara(stg)
        if bulgular:
            registry.snapshot_durum(sid, "supheli", neden="kodda gizli bilgi bulundu")
            raise gsnap._gizli_hata(bulgular)
        cagrilabilir = m.tur == "arac" and bool(m.giris)
        if cagrilabilir:
            r = _run(_hedef_snapshot(sid), "saglik")
            if not r.ok:
                raise GecisHatasi(f"terfi öncesi sağlık denetimi geçmedi: {r.neden or 'bilinmeyen neden'}")
        zip_yolu, zip_hash = gbackup.yedekle(eid, surum, stg, h)     # verified zip BEFORE any pointer flip
        if not gbackup.dogrula(zip_yolu, eid=eid, surum=surum, tree_hash=h, yedek_hash=zip_hash):
            raise GecisHatasi("yedek doğrulanamadı; terfi yapılmadı")
        vd = _kur(eid, surum, stg, h)
        registry.terfi_isaretle(eid, surum, sid, h, yedek_yolu=str(zip_yolu), yedek_hash=zip_hash)
        out = {"ok": True, "eklenti": eid, "surum": surum, "yedek": os.path.basename(str(zip_yolu)), "neden": "",
               "geri_donulen": None, "devre_disi": False}
        if cagrilabilir:
            try:
                r2 = _run(_hedef_surum(eid, surum), "saglik")
                ok2, neden2 = bool(r2.ok), r2.neden
            except GsecKapali:
                raise
            except (GelistirmeHatasi, OSError, ValueError) as ex:
                ok2, neden2 = False, type(ex).__name__
            if not ok2:
                neden = f"kurulumdan sonra sağlık denetimi geçmedi: {neden2 or 'bilinmeyen neden'}"
                yeni = _geri_al_ic(eid, neden=neden, hedef=None, bozuk=True)
                out.update(ok=False, neden=neden, geri_donulen=yeni, devre_disi=yeni is None)
                _log("warning", f"terfi geri alındı: {eid} {surum} -> {yeni or 'devre dışı'}")
                return out
        try:
            gbackup.prune(eid)
        except (OSError, GelistirmeHatasi, ValueError) as ex:
            _log("warning", f"eski yedekler temizlenemedi: {eid}: {type(ex).__name__}")
        _yokluk(eid, surum, vd, zip_yolu, cagrilabilir)
    _log("info", f"terfi: {eid} {surum} (#{sid})")
    return out


# ---------------------------------------------------------------- rollback
def _hedef_hazir(eid: str, row: dict) -> bool:
    if gbackup.klasor_saglam(eid, row["surum"], row["tree_hash"]):
        return True
    return gbackup.restore_version(eid, row["surum"], row.get("yedek_yolu"), row.get("yedek_hash")) and \
        gbackup.klasor_saglam(eid, row["surum"], row["tree_hash"])


def _geri_al_ic(eid: str, *, neden: str, hedef: str | None, bozuk: bool) -> str | None:
    from core.gelistirme import registry

    e = registry.eklenti(eid)
    if e is None:
        raise GecisHatasi(f"eklenti yok: {eid}")
    if e["durum"] not in ("etkin", "devre_disi"):
        raise GecisHatasi(f"eklenti {e['durum']}: geri alınamaz")
    satirlar = {v["surum"]: v for v in registry.surumler(eid)}
    hedef_v = hedef or e.get("onceki_surum")
    row = satirlar.get(hedef_v) if hedef_v else None
    if hedef:
        if row is None or row["durum"] not in ("pasif", "geri_alindi") or hedef == e.get("aktif_surum"):
            raise GecisHatasi(f"geri dönülecek sürüm kullanılamaz: {hedef}")
        if not _hedef_hazir(eid, row):
            raise GecisHatasi(f"{hedef} sürümünün klasörü bozuk ve yedekten geri yüklenemedi")
    elif row is not None and row["durum"] in ("pasif", "geri_alindi") and not _hedef_hazir(eid, row):
        # never activate a folder that cannot be verified: mark it so `registry.geri_al` disables instead
        yeni = "elle_degisti" if row["durum"] == "pasif" else "emekli"
        registry.surum_durum(eid, row["surum"], yeni, neden="klasör bozuk ve yedekten geri yüklenemedi")
    return registry.geri_al(eid, neden=neden, hedef=hedef, bozuk=bozuk)


def geri_al(eid: str, *, hedef: str | None = None, neden: str = "Lucy önceki sürüme döndü") -> dict:
    """Return to the previous (or `hedef`) version. `{eklenti, aktif, devre_disi}`."""
    gelistirme.gsec_kontrol(real=gpaths._real_mode())
    gpaths.check_id(eid)
    if hedef is not None:
        gpaths.check_surum(hedef)
    with _LOCK:
        yeni = _geri_al_ic(eid, neden=neden, hedef=hedef, bozuk=False)
    return {"eklenti": eid, "aktif": yeni, "devre_disi": yeni is None}
