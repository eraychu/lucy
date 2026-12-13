"""Extension runner (ADR-056 S6.2): one sandboxed run of an extension, isolated from CORE (threat T-a).

`run_once(hedef, girdi, kip)` with kip ∈ {cagri (one tool call), test (the manifest's tests), saglik (import
check)}. Before anything is spawned: G-SEC (`GsecKapali` in Lucy's process unless `autonomy.enabled()`), the runtime
hash (`runtime.ensure_runtime`), the boot, the venv (`runtime.ensure_venv`) and the code tree hash (a version or a
tested snapshot must still match the hash the registry holds). Grants: the extension's container gets RX on its code
dir and M on its own `calisma/<id>/` before every spawn (dirs CORE created; `sandbox_win.izin_ver` walks them for
links first).

Every child failure (crash, hang, garbage, a closed pipe) is caught in the reader threads and the watchdog loop;
nothing an extension does raises into CORE. Watchdog (engineering limits, not behaviour caps, ADR-044): no progress
for the kip's window -> kill (protocol kips: any message; text kips: any output line); an absolute per-kip ceiling
(an endless printer still ends); `calisma/<id>/` (and a venv being built) size checked every tick. Logs are bounded
deques. Kill = the whole Job tree.

`Sonuc`: `ok`, `neden` and `olduruldu` are CORE-made; `deger`, `hata`, `log_tail`, `cikti` and the extension part of
`imza` were produced by the extension and are EXTERNAL DATA (S6 passes them through `provenance.note_content`; S7
shows only CORE-made labels). Execution rule (§1.7): this module never starts a process itself; it calls
`sandbox_win.spawn` (tests swap the `sistem()` facade for a fake).
"""
from __future__ import annotations

import os
import queue
import re
import stat as _stat
import threading
import time
from collections import deque
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

from core import gelistirme
from core.gelistirme import BaglantiVar, GecisHatasi, GelistirmeHatasi, GsecKapali, ManifestHatasi, ipc
from core.gelistirme import paths as gpaths
from core.gelistirme import sandbox_win as sw
from core.gelistirme.sandbox_win import KumHavuzuYok

KIPLER = ("cagri", "test", "saglik")
# Engineering limits per kip (seconds). `kurulum` = venv / pip / freeze runs (runtime module).
PENCERE_SN = {"cagri": 120.0, "test": 300.0, "saglik": 60.0, "kurulum": 600.0}    # no progress -> kill
TAVAN_SN = {"cagri": 3600.0, "test": 3600.0, "saglik": 300.0, "kurulum": 3600.0}   # absolute ceiling -> kill
DISK_MB = 2048                 # engineering: size of calisma/<id>/ during a run
LOG_SATIR = 200                # engineering: log lines kept per run
CIKTI_SATIR = 5000             # engineering: collected stdout lines of a text run (pip freeze)
TIK_SN = 0.2
DISK_TIK_SN = 1.0
DISK_GIRDI_MIN = 4096          # engineering: bytes counted per entry at least (a many-tiny-files bomb still ends)
KAPANIS_SN = 5.0               # wait for exit after `bitti` / EOF before killing
_IMZA_RE = re.compile(r"[^A-Za-z0-9_.:@-]")


# ---------------------------------------------------------------- OS facade (tests swap it)
class _Sistem:
    """The only door to the OS sandbox: profiles, grants, spawn (all in `sandbox_win`)."""

    def profil(self, eid: str) -> sw.Profil:
        return sw.profil_ac(sw.profil_adi(eid))

    def yetenek(self) -> str:
        return sw.yetenek_sid()

    def izin(self, dizin, sid: str, hak: str) -> None:
        sw.izin_ver(dizin, sid, hak)

    def izin_kaldir(self, dizin, sid: str) -> bool:
        return sw.izin_kaldir(dizin, sid)

    def spawn(self, argv: list, **kw):
        return sw.spawn(argv, **kw)


_LOCK = threading.Lock()
_S: dict = {}


def sistem():
    return _S.get("sistem") or _VARSAYILAN


_VARSAYILAN = _Sistem()


def _sistem_ayarla_for_tests(s) -> None:
    with _LOCK:
        _S.clear()
        if s is not None:
            _S["sistem"] = s


def profil(eid: str) -> sw.Profil:
    """The extension's AppContainer profile (created once, cached per process)."""
    gpaths.check_id(eid)
    with _LOCK:
        p = _S.setdefault("profil", {}).get(eid)
    if p is None:
        p = sistem().profil(eid)
        with _LOCK:
            _S["profil"][eid] = p
    return p


def _log(level: str, msg: str) -> None:
    try:
        from core.system_log import system_log

        system_log(level, "gelistirme", msg)
    except (ImportError, OSError, ValueError, TypeError):
        return


# ---------------------------------------------------------------- per-extension run gate
# A venv is shared by every extension with the same deps; it is built in the requesting extension's container (M
# on the fresh dir). No other process of that container may be alive meanwhile, or it could plant code in a venv
# another extension later runs (and write after the grant is removed through a handle it opened during the build).
# Runs of one extension share the gate; a venv build holds it alone (its own runs in the building thread pass).
_GATE = threading.Condition()
_AKTIF: dict[str, int] = {}
_KURAN: dict[str, int] = {}


@contextmanager
def _calisiyor(eid: str):
    me = threading.get_ident()
    with _GATE:
        while _KURAN.get(eid, me) != me:
            _GATE.wait()
        _AKTIF[eid] = _AKTIF.get(eid, 0) + 1
    try:
        yield
    finally:
        with _GATE:
            _AKTIF[eid] -= 1
            if not _AKTIF[eid]:
                del _AKTIF[eid]
            _GATE.notify_all()


@contextmanager
def kurulum_ozel(eid: str):
    """Exclusive use of `eid`'s container for a venv build: waits until no run of `eid` is alive and holds new
    ones back (runs started by this thread, i.e. the build's own steps, pass)."""
    me = threading.get_ident()
    with _GATE:
        while _AKTIF.get(eid) or _KURAN.get(eid, me) != me:
            _GATE.wait()
        ic = eid in _KURAN
        _KURAN[eid] = me
    try:
        yield
    finally:
        if not ic:
            with _GATE:
                _KURAN.pop(eid, None)
                _GATE.notify_all()


# ---------------------------------------------------------------- targets and results
@dataclass(frozen=True)
class Hedef:
    """What to run: an extension's code dir and the tree hash it must still have."""

    eid: str
    kod: Path
    tree_hash: str
    tur: str = "surum"

    @classmethod
    def surum(cls, eid: str, surum: str | None = None) -> "Hedef":
        from core.gelistirme import registry

        e = registry.eklenti(eid)
        if e is None:
            raise GecisHatasi(f"eklenti yok: {eid}")
        surum = surum or e.get("aktif_surum")
        row = next((r for r in registry.surumler(eid) if r["surum"] == surum), None) if surum else None
        if row is None:
            raise GecisHatasi(f"{eid}: çalıştırılacak sürüm yok")
        return cls(eid, gpaths.version_dir(eid, surum), row["tree_hash"], "surum")

    @classmethod
    def snapshot(cls, sid: int) -> "Hedef":
        from core.gelistirme import registry

        r = registry.snapshot(sid)
        if r is None:
            raise GecisHatasi(f"anlık kopya yok: {sid}")
        return cls(r["eklenti"], gpaths.staging_dir(r["eklenti"], r["tree_hash"]), r["tree_hash"], "snapshot")


@dataclass
class Sonuc:
    ok: bool
    neden: str = ""
    deger: object = None
    hata: dict | None = None
    imza: str | None = None
    log_tail: list = field(default_factory=list)
    cikti: list = field(default_factory=list)
    olduruldu: bool = False
    cikis_kodu: int | None = None
    sure_sn: float = 0.0


def _imza(*parca) -> str:
    return _IMZA_RE.sub("_", ":".join(str(p) for p in parca if p not in (None, "")))[:160]


def _boyut_asti(dizinler, sinir: int) -> bool:
    """True when the dirs together exceed `sinir` bytes (links not followed; stops early)."""
    toplam = 0
    for top in dizinler:
        stack = [str(top)]
        while stack:
            d = stack.pop()
            try:
                with os.scandir(d) as it:
                    for e in it:
                        try:
                            st = e.stat(follow_symlinks=False)
                        except OSError:
                            continue
                        if gpaths._st_is_link(st):
                            continue
                        if _stat.S_ISDIR(st.st_mode):
                            stack.append(e.path)
                        toplam += max(st.st_size, DISK_GIRDI_MIN)
                        if toplam > sinir:
                            return True
            except OSError:
                continue
    return False


# ---------------------------------------------------------------- the run loop
def _yaz(kum, veri: bytes) -> bool:
    try:
        kum.stdin.write(veri)
        kum.stdin.flush()
        return True
    except (OSError, ValueError):
        return False


def _kapat_stdin(kum) -> None:
    try:
        kum.stdin.close()
    except (OSError, ValueError):
        pass


def _cevapla(broker, m: dict, q: queue.Queue) -> None:
    """Broker thread: always answers (a broker failure becomes an error reply, never a hung request)."""
    try:
        body = broker.cevapla(m)
    except (GelistirmeHatasi, OSError, ValueError, TypeError, RuntimeError, KeyError, AttributeError) as e:
        body = {"istek_id": m.get("istek_id"), "hata": f"aracı hatası ({type(e).__name__})"}
    q.put(("llm_cevap", body))


class _Yazici(threading.Thread):
    """Writes CORE -> extension lines off the watchdog loop: a child that never reads stdin blocks only this
    thread (the pipe buffer is small), never the kill. A failed write puts ("boru", None)."""

    def __init__(self, kum, q: queue.Queue) -> None:
        super().__init__(daemon=True, name="gelistirme-yazici")
        self._kum = kum
        self._q = q
        self.kuyruk: queue.Queue = queue.Queue()

    def run(self) -> None:
        while True:
            veri = self.kuyruk.get()
            if veri is None:
                _kapat_stdin(self._kum)
                return
            if not _yaz(self._kum, veri):
                self._q.put(("boru", None))
                return


class KodDegisti(GecisHatasi):
    """The code dir no longer matches the tree hash that was tested / promoted."""


def _kos(argv: list, *, eid: str, **kw) -> Sonuc:
    """Spawn `argv` in the sandbox and supervise it to the end. Spawn failures raise `KumHavuzuYok`; everything
    after the spawn is returned in the `Sonuc`."""
    with _calisiyor(eid):
        return _kos_ic(argv, eid=eid, **kw)


def _kos_ic(argv: list, *, eid: str, prof, kip: str, ag: bool = False, protokol: bool = True,
            cagri: bytes | None = None, broker=None, disk=(), path_dirs=(), cikti_topla: bool = False) -> Sonuc:
    cal = gpaths.calisma_dir(eid)
    loglar: deque = deque(maxlen=LOG_SATIR)
    cikti: deque = deque(maxlen=CIKTI_SATIR)
    q: queue.Queue = queue.Queue()
    t0 = time.monotonic()
    son = [t0]

    def ilerledi() -> None:
        son[0] = time.monotonic()

    cal.mkdir(parents=True, exist_ok=True)
    sistem().izin(cal, prof.sid, "M")               # the container's own scratch (incl. its forced AC/Temp)
    kum = sistem().spawn(argv, profil=prof, eid=eid, calisma=cal, cwd=cal, ag=bool(ag), path_dirs=path_dirs)
    out = Sonuc(ok=False)
    olcu = [(cal, DISK_MB), *disk]
    okuyucular: list[threading.Thread] = []
    yazici = _Yazici(kum, q)
    try:
        okuyucular.append(ipc.MetinOkuyucu(kum.stderr, loglar, None if protokol else ilerledi))
        if protokol:
            okuyucular.append(ipc.ProtokolOkuyucu(kum.stdout, q))
        else:
            okuyucular.append(ipc.MetinOkuyucu(kum.stdout, cikti if cikti_topla else loglar, ilerledi, q))
            _kapat_stdin(kum)
        for t in okuyucular:
            t.start()
        if protokol:
            yazici.start()
        merhaba = sonuc = bitti = bekleyen = False
        neden = kod = None
        son_disk = t0
        while True:
            try:
                tur, m = q.get(timeout=TIK_SN)
            except queue.Empty:
                tur, m = None, None
            if tur == "mesaj":
                ilerledi()
                t = m["tur"]
                if not merhaba and t != "merhaba":
                    neden, kod = "protokol hatası: ilk mesaj merhaba değil", "protokol"
                elif t == "merhaba":
                    if merhaba:
                        neden, kod = "protokol hatası: ikinci merhaba", "protokol"
                    merhaba = True
                    if cagri is not None:
                        yazici.kuyruk.put(cagri)
                elif t == "log":
                    loglar.append(m["metin"])
                elif t == "llm":
                    if broker is None or bekleyen:
                        neden, kod = "protokol hatası: beklenmeyen llm isteği", "protokol"
                    else:
                        bekleyen = True
                        threading.Thread(target=_cevapla, args=(broker, m, q), daemon=True,
                                         name="gelistirme-broker").start()
                elif t == "api":                    # only the `kontrol` mode speaks `api`; its host is core/play
                    neden, kod = "protokol hatası: beklenmeyen api isteği", "protokol"
                elif t == "sonuc":
                    if sonuc:
                        neden, kod = "protokol hatası: ikinci sonuç", "protokol"
                    sonuc, out.deger = True, m.get("deger")
                elif t == "hata":
                    out.hata = {"tip": m["tip"], "metin": m["metin"], "iz": m["iz"]}
                elif t == "bitti":
                    bitti = True
                    yazici.kuyruk.put(None)
                    break
            elif tur == "llm_cevap":
                bekleyen = False
                ilerledi()
                try:
                    veri = ipc.kodla("cevap", **m)
                except (ValueError, TypeError):
                    veri = ipc.kodla("cevap", istek_id=m.get("istek_id"), hata="model cevabı satır sınırını aşıyor")
                yazici.kuyruk.put(veri)
            elif tur == "boru":
                neden, kod = "eklentiye ileti yazılamadı", "boru"
            elif tur == "protokol":
                neden, kod = f"protokol hatası: {m}", "protokol"
            elif tur == "eof":
                break
            now = time.monotonic()
            if neden is None:
                if now - t0 > TAVAN_SN[kip]:
                    neden, kod = "mutlak süre sınırı aşıldı", "sure"
                elif not bekleyen and now - son[0] > PENCERE_SN[kip]:
                    neden, kod = "ilerleme yok (takıldı)", "ilerleme"
                elif now - son_disk >= DISK_TIK_SN:
                    son_disk = now
                    for d, mb in olcu:
                        if _boyut_asti([d], int(mb) << 20):
                            neden, kod = "disk sınırı aşıldı", "disk"
                            break
            if neden is not None:
                kum.kill()
                out.olduruldu = True
                break
        if not out.olduruldu:
            rc = kum.wait(KAPANIS_SN)
            if rc is None:
                kum.kill()
                rc = kum.wait(1.0)
            out.cikis_kodu = rc
        else:
            out.cikis_kodu = kum.wait(1.0)
        out.neden = neden or ""
        if out.olduruldu:
            out.imza = _imza("olduruldu", kod)
        elif protokol:
            out.ok = bitti and sonuc and out.hata is None
            if out.hata is not None:
                out.neden = "eklenti hata verdi"
                out.imza = _imza(out.hata.get("tip"), out.hata.get("iz"))
            elif not out.ok:
                out.neden = f"eklenti sonuç vermeden kapandı (çıkış kodu {out.cikis_kodu})"
                out.imza = _imza("cikis", out.cikis_kodu)
        else:
            out.ok = out.cikis_kodu == 0
            if not out.ok:
                out.neden = f"çıkış kodu {out.cikis_kodu}"
                out.imza = _imza("cikis", out.cikis_kodu)
    finally:
        kum.kill()          # the whole Job tree first: a leftover child holding a pipe end cannot block close()
        kum.close()
        if yazici.ident is not None:
            yazici.kuyruk.put(None)
        for t in okuyucular:
            t.join(2.0)
        if yazici.ident is not None:
            yazici.join(2.0)
    out.log_tail = list(loglar)
    out.cikti = list(cikti)
    out.sure_sn = round(time.monotonic() - t0, 3)
    return out


def _path_dirs(yorumlayici: Path) -> list[Path]:
    from core.gelistirme import runtime

    dirs = [Path(yorumlayici).parent]
    if runtime.python_dizini() not in dirs:
        dirs.append(runtime.python_dizini())
    return dirs


def modul_calistir(eid: str, yorumlayici: Path, args: list, *, ag: bool = False, disk=(), cikti_topla: bool = False,
                   kip: str = "kurulum") -> Sonuc:
    """`<yorumlayici> -I -B lucy_boot.py modul <args>` in the extension's sandbox (venv, pip, unittest)."""
    gelistirme.gsec_kontrol(real=gpaths._real_mode())
    from core.gelistirme import runtime

    argv = [str(yorumlayici), "-I", "-B", str(runtime.boot()), "modul", *(str(a) for a in args)]
    return _kos(argv, eid=eid, prof=profil(eid), kip=kip, ag=ag, protokol=False, disk=disk,
                path_dirs=_path_dirs(yorumlayici), cikti_topla=cikti_topla)


# ---------------------------------------------------------------- run_once
def _hazirla(hedef: Hedef):
    """Integrity checks + grants. Returns (manifest, interpreter, boot)."""
    from core.gelistirme import manifest, registry, runtime

    e = registry.eklenti(hedef.eid)
    if e is not None and e.get("durum") == "supheli":
        raise GecisHatasi("bu eklenti şüpheli olarak işaretli; çalıştırılmaz")
    py = runtime.ensure_runtime()
    boot = runtime.boot()
    kod = Path(hedef.kod)
    r = gpaths.require_root()
    if gpaths.is_link(kod) or not kod.is_dir() or not gpaths.inside(kod, r):
        raise KumHavuzuYok("kum havuzu kurulamadı: eklenti klasörü yok ya da güvenli değil")
    if gpaths.tree_hash(kod, cache=True) != hedef.tree_hash:
        raise KodDegisti("eklenti kodu test edilen ya da terfi edilen hâliyle aynı değil (değişmiş)")
    m = manifest.load(kod)
    if m.id != hedef.eid:
        raise ManifestHatasi("manifest kimliği eklentiyle uyuşmuyor")
    vd = runtime.ensure_venv(m, hedef.eid)
    yorumlayici = runtime.venv_yorumlayici(vd) if vd is not None else py
    prof = profil(hedef.eid)
    sistem().izin(kod, prof.sid, "RX")
    return m, yorumlayici, boot, prof


def _testler(hedef: Hedef, m, yorumlayici: Path) -> Sonuc:
    kod = Path(hedef.kod)
    sonuclar, loglar = [], deque(maxlen=LOG_SATIR)
    ok, toplam_sure = True, 0.0
    son: Sonuc | None = None
    for t in m.testler:
        p = kod / t
        args = ["unittest", "discover", "-v", "-s", str(p if p.is_dir() else p.parent), "-t", str(kod)]
        if not p.is_dir():
            args += ["-p", p.name]
        son = modul_calistir(hedef.eid, yorumlayici, args, ag=bool(m.izinler.get("ag")), kip="test")
        sonuclar.append({"test": t, "gecti": son.ok, "cikis": son.cikis_kodu})
        loglar.extend(son.log_tail)
        toplam_sure += son.sure_sn
        ok = ok and son.ok
        if son.olduruldu:
            break
    out = Sonuc(ok=ok, deger={"testler": sonuclar}, log_tail=list(loglar), sure_sn=round(toplam_sure, 3))
    if not ok and son is not None:
        kalan = [s["test"] for s in sonuclar if not s["gecti"]]
        out.neden = son.neden if son.olduruldu else f"geçmeyen test: {', '.join(kalan)}"
        out.olduruldu, out.imza, out.cikis_kodu = son.olduruldu, son.imza, son.cikis_kodu
    return out


def run_once(hedef: Hedef, girdi=None, kip: str = "cagri", *, arac: str | None = None) -> Sonuc:
    """One sandboxed run of `hedef`. Refusals and child failures come back as `Sonuc(ok=False, neden=...)`;
    only `GsecKapali` raises (self-improvement is off in Lucy's process)."""
    gelistirme.gsec_kontrol(real=gpaths._real_mode())
    if kip not in KIPLER:
        raise ValueError(f"geçersiz kip: {kip!r}")
    gpaths.check_id(hedef.eid)
    try:
        m, yorumlayici, boot, prof = _hazirla(hedef)
        if kip == "test":
            return _testler(hedef, m, yorumlayici)
        if m.tur != "arac" or not m.giris:
            return Sonuc(ok=False, neden="bu eklenti çağrılabilir bir araç değil")
        cagri = None
        if kip == "cagri":
            adlar = [a.ad for a in m.araclar]
            arac = arac or adlar[0]
            if arac not in adlar:
                return Sonuc(ok=False, neden=f"eklentide böyle bir araç yok: {arac}")
            try:
                cagri = ipc.kodla("cagri", arac=arac, args=girdi if girdi is not None else {})
            except (ValueError, TypeError):
                return Sonuc(ok=False, neden="çağrı girdisi JSON değil ya da çok büyük")
        from core.gelistirme.broker import Broker

        argv = [str(yorumlayici), "-I", "-B", str(boot), kip, str(hedef.kod), m.giris]
        return _kos(argv, eid=hedef.eid, prof=prof, kip=kip, ag=bool(m.izinler.get("ag")) and kip == "cagri",
                    protokol=True, cagri=cagri, broker=Broker(hedef.eid, m.izinler),
                    path_dirs=_path_dirs(yorumlayici))
    except GsecKapali:
        raise
    except KumHavuzuYok as e:
        _log("warning", f"eklenti {hedef.eid} çalıştırılmadı: {e}")
        return Sonuc(ok=False, neden=str(e), imza=_imza("kum_havuzu"), log_tail=list(getattr(e, "log_tail", [])))
    except (BaglantiVar, GelistirmeHatasi, OSError, ValueError) as e:
        _log("warning", f"eklenti {hedef.eid} çalıştırılmadı: {type(e).__name__}: {e}")
        return Sonuc(ok=False, neden=str(e) or type(e).__name__, imza=_imza("hazirlik", type(e).__name__))
