"""core/gelistirme S1 (sandbox_win + boot_src, ADR-056 S6.2): AppContainer profile create/derive/delete, capability
SIDs (`lucyExtRuntime`, `internetClient` only with `ag`), fresh-dir `(OI)(CI)` icacls grants (never `/T`) after a
link walk, the private desktop (one per process, DACL grants the capability SID, low label, no SWITCHDESKTOP),
CreateProcessW suspended + SECURITY_CAPABILITIES + HANDLE_LIST + lpDesktop, the Job (kill-on-close, no breakaway,
memory, ActiveProcessLimit >= 8, all eight UI restrictions), the whitelist environment and the AC/Temp pre-create,
fail-closed `KumHavuzuYok` on every API failure, non-Windows / G-SEC refusal, the test-profile sweeper, and the boot +
`lucy_ext` SDK protocol (run with the test's own interpreter from a temp dir OUTSIDE the Gelistirme root).
Offline: fake kernel32/advapi32/userenv/user32, temp roots only; no real AppContainer, profile, desktop or ACL change.
On Windows a few real Win32 calls that change no OS state check the ctypes prototypes and structure sizes (SID
derive/convert, token user, SDDL parse, an unnamed job's limits read back and closed)."""
from __future__ import annotations

import ctypes
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

_TMP = Path(tempfile.mkdtemp(prefix="sandbox_win_test_"))
os.environ["JARVIS_LUCY_GELISTIRME_DIR"] = str(_TMP / "gel")
os.environ["JARVIS_LUCY_YEDEK_DIR"] = str(_TMP / "yedek")
os.environ["JARVIS_DB_PATH"] = str(_TMP / "t.db")
os.environ["ANTHROPIC_API_KEY"] = "sk-ant-parent-only-marker"  # fake marker, never in the child; secret-scan: ignore
os.environ["LUCY_PARENT_MARKER"] = "parent-only"

from core import gelistirme  # noqa: E402
from core.gelistirme import boot_src, paths, sandbox_win as sw  # noqa: E402

FAILS: list[str] = []
WIN = sys.platform == "win32"
_LOCAL = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
REAL_GEL_EXISTED = os.path.exists(os.path.join(_LOCAL, "Lucy", "Gelistirme"))

AC_SID = "S-1-15-2-11-22-33-44-55-66-77"
CAP_SID = "S-1-15-3-1024-1-2-3-4-5-6-7-8"
USER_SID = "S-1-5-21-1-2-3-1001"


def check(name: str, cond: bool, detail: str = "") -> None:
    print(f"[{'PASS' if cond else 'FAIL'}] {name} {detail}".rstrip())
    if not cond:
        FAILS.append(name)


def _raises(fn, exc) -> bool:
    try:
        fn()
    except exc:
        return True
    except Exception as e:  # noqa: BLE001 - a test reports the wrong exception type
        print(f"    wrong exception: {type(e).__name__}: {e}")
        return False
    return False


def _junction(link: Path, target: Path) -> bool:
    if not WIN:
        try:
            os.symlink(target, link, target_is_directory=True)
            return True
        except OSError:
            return False
    r = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True)
    return r.returncode == 0 and link.exists()


# ---------------------------------------------------------------- fake Win32
class _Dll:
    def __init__(self, api: "FakeApi", impl: dict) -> None:
        self._api = api
        self._impl = impl

    def __getattr__(self, name: str):
        if name.startswith("_"):
            raise AttributeError(name)

        def call(*args):
            self._api.calls.append((name, args))
            fn = self._impl.get(name)
            return fn(*args) if fn else 1
        return call


class FakeApi:
    """Records every Win32 call; default return 1 (success). Out-parameters are written through `byref(x)._obj`."""

    def __init__(self, **over) -> None:
        self.calls: list[tuple[str, tuple]] = []
        self.seen: dict = {}
        self._h = 1000
        base = {
            "CreateJobObjectW": lambda *a: self._handle(),
            "SetInformationJobObject": self._set_job,
            "InitializeProcThreadAttributeList": self._init_attr,
            "UpdateProcThreadAttribute": self._update_attr,
            "CreateProcessW": self._create_process,
            "ResumeThread": lambda *a: 1,
            "WaitForSingleObject": lambda *a: 0,
            "GetExitCodeProcess": self._exit_code,
            "CreateDesktopW": self._create_desktop,
            "ConvertStringSecurityDescriptorToSecurityDescriptorW": self._sddl,
            "CreateAppContainerProfile": self._profile,
            "DeriveAppContainerSidFromAppContainerName": self._derive,
            "DeleteAppContainerProfile": lambda *a: 0,
            "LocalFree": lambda *a: 0,
        }
        base.update(over)
        self.k32 = _Dll(self, base)
        self.adv = _Dll(self, base)
        self.uenv = _Dll(self, base)
        self.kb = _Dll(self, base)
        self.u32 = _Dll(self, base)

    def err(self) -> int:
        return 5

    def _handle(self) -> int:
        self._h += 1
        return self._h

    def names(self) -> list[str]:
        return [c[0] for c in self.calls]

    def _set_job(self, h, cls, pinfo, size):
        o = pinfo._obj
        if cls == sw._JOB_EXTENDED:
            b = o.BasicLimitInformation
            self.seen["job"] = {"flags": b.LimitFlags, "active": b.ActiveProcessLimit,
                                "proc_mem": o.ProcessMemoryLimit, "job_mem": o.JobMemoryLimit}
        elif cls == sw._JOB_UI:
            self.seen["ui"] = o.UIRestrictionsClass
        elif cls == sw._JOB_CPU_RATE:
            self.seen["cpu"] = (o.ControlFlags, o.CpuRate)
        return 1

    def _init_attr(self, buf, count, flags, psize):
        if buf is None:
            psize._obj.value = 128
            return 0
        self.seen["attr_count"] = count
        return 1

    def _update_attr(self, buf, flags, attr, pval, size, prev, ret):
        o = pval._obj
        if attr == sw._ATTR_SECURITY_CAPABILITIES:
            caps = [(o.Capabilities[i].Sid, o.Capabilities[i].Attributes) for i in range(o.CapabilityCount)]
            self.seen["seccaps"] = {"ac": o.AppContainerSid, "caps": caps}
        elif attr == sw._ATTR_HANDLE_LIST:
            self.seen["handles"] = [int(x or 0) for x in o]
        self.seen.setdefault("attrs", []).append(attr)
        return 1

    def _create_process(self, app, cmd, pa, ta, inherit, flags, env, cwd, psi, ppi):
        si = psi._obj.StartupInfo
        self.seen["cp"] = {"app": app, "cmd": cmd.value, "inherit": inherit, "flags": flags, "cwd": cwd,
                           "env": env[:], "desktop": si.lpDesktop, "dwflags": si.dwFlags, "cb": si.cb,
                           "std": [int(si.hStdInput or 0), int(si.hStdOutput or 0), int(si.hStdError or 0)],
                           "attrlist": psi._obj.lpAttributeList}
        pi = ppi._obj
        pi.hProcess = self._handle()
        pi.hThread = self._handle()
        pi.dwProcessId = 4242
        return 1

    def _exit_code(self, h, pcode):
        pcode._obj.value = 7
        return 1

    def _create_desktop(self, name, dev, mode, flags, access, psa):
        self.seen.setdefault("desktops", []).append({"name": name, "access": access, "sd": psa._obj.lpSecurityDescriptor})
        return self._handle()

    def _sddl(self, sddl, rev, ppsd, psize):
        self.seen["sddl"] = sddl
        ppsd._obj.value = 0xD00D
        return 1

    def _profile(self, name, disp, desc, caps, n, ppsid):
        self.seen["profile"] = name
        ppsid._obj.value = 0xAC
        return 0

    def _derive(self, name, ppsid):
        ppsid._obj.value = 0xAD
        return 0


class _Env:
    """Patch the module so it runs against a FakeApi with pure-Python SID helpers."""

    def __init__(self, api: FakeApi) -> None:
        self.api = api
        self.p = []

    def __enter__(self):
        sw._reset_for_tests()
        ptrs = iter(range(0x5000, 0x6000))
        self.api.seen["sid_ptrs"] = {}

        def str_sid(api, s):
            p = next(ptrs)
            self.api.seen["sid_ptrs"][p] = s
            return ctypes.c_void_p(p)
        for target, val in (("_api", lambda: self.api), ("_windows", lambda: True),
                            ("_sid_str", lambda api, p: AC_SID), ("_str_sid", str_sid),
                            ("_derive_cap", lambda api, ad: CAP_SID), ("_kullanici_sid", lambda api: USER_SID),
                            ("_winsta_adi", lambda api: "WinSta0")):
            pp = patch.object(sw, target, val)
            pp.start()
            self.p.append(pp)
        return self.api

    def __exit__(self, *exc):
        for pp in reversed(self.p):
            pp.stop()
        sw._reset_for_tests()


def _layout() -> tuple[Path, Path, Path]:
    r = paths.ensure_layout()
    exe = r / "runtime" / "python312" / "python.exe"
    exe.parent.mkdir(parents=True, exist_ok=True)
    exe.write_bytes(b"MZ")
    cal = r / "calisma" / "say"
    cal.mkdir(parents=True, exist_ok=True)
    return r, exe, cal


# ---------------------------------------------------------------- tests
def test_refusals() -> None:
    api = FakeApi()
    with patch.object(sw, "_windows", lambda: False), patch.object(sw, "_api", lambda: api):
        sw._reset_for_tests()
        check("non-Windows: profile refused", _raises(lambda: sw.profil_ac("Lucy.Ext.say"), sw.KumHavuzuYok))
        check("non-Windows: grant refused", _raises(lambda: sw.izin_ver(_TMP, CAP_SID, "RX"), sw.KumHavuzuYok))
        check("non-Windows: desktop refused", _raises(sw.masaustu, sw.KumHavuzuYok))
        check("non-Windows: spawn refused",
              _raises(lambda: sw.spawn(["x"], profil=sw.Profil("Lucy.Ext.say", AC_SID), eid="say",
                                       calisma=_TMP), sw.KumHavuzuYok))
    check("non-Windows: no Win32 call made", api.calls == [])
    check("KumHavuzuYok is a GelistirmeHatasi", issubclass(sw.KumHavuzuYok, gelistirme.GelistirmeHatasi))
    api = FakeApi()
    with _Env(api), patch.object(paths, "_real_mode", return_value=True), \
            patch("core.mind.autonomy.enabled", return_value=False):
        check("G-SEC off in Lucy's process: profile -> GsecKapali",
              _raises(lambda: sw.profil_ac("Lucy.Ext.say"), gelistirme.GsecKapali))
        check("G-SEC off: spawn -> GsecKapali",
              _raises(lambda: sw.spawn(["x"], profil=sw.Profil("Lucy.Ext.say", AC_SID), eid="say",
                                       calisma=_TMP), gelistirme.GsecKapali))
        check("G-SEC off: desktop -> GsecKapali", _raises(sw.masaustu, gelistirme.GsecKapali))
    check("G-SEC off: no Win32 call made", api.calls == [])


def test_profiles() -> None:
    check("profile name from id", sw.profil_adi("say_kelime") == "Lucy.Ext.say_kelime")
    check("profile name: bad id refused", _raises(lambda: sw.profil_adi("Kötü id"), ValueError))
    t = sw.test_profil_adi()
    check("test profile name Lucy.ExtTest.<hex>", t.startswith("Lucy.ExtTest.") and len(t) > 21, t)
    check("test profile prefix cannot collide with a real id (test_x)",
          not sw.profil_adi("test_x").lower().startswith("lucy.exttest."))
    api = FakeApi()
    with _Env(api):
        p = sw.profil_ac("Lucy.Ext.say")
        check("profile created by name", api.seen.get("profile") == "Lucy.Ext.say" and p.sid == AC_SID, str(p))
        check("profile SID freed", "FreeSid" in api.names())
        check("profile: invalid name refused", _raises(lambda: sw.profil_ac("Other.App"), ValueError))
    with _Env(FakeApi()), patch.object(sw, "_derive_cap", lambda api, ad: sw.SID_INTERNET_CLIENT):
        check("capability SID not a derived custom SID -> KumHavuzuYok", _raises(sw.yetenek_sid, sw.KumHavuzuYok))
    api = FakeApi(CreateAppContainerProfile=lambda *a: -2147024713)        # HRESULT_FROM_WIN32(ERROR_ALREADY_EXISTS)
    with _Env(api):
        p = sw.profil_ac("Lucy.Ext.say")
        check("existing profile -> derived SID", "DeriveAppContainerSidFromAppContainerName" in api.names()
              and p.sid == AC_SID)
    api = FakeApi(CreateAppContainerProfile=lambda *a: -2147024891)        # E_ACCESSDENIED
    with _Env(api):
        check("profile API failure -> KumHavuzuYok", _raises(lambda: sw.profil_ac("Lucy.Ext.say"), sw.KumHavuzuYok))
    api = FakeApi()
    with _Env(api), patch.object(sw, "_sid_str", lambda a, p: "S-1-5-21-9"):
        check("profile SID not an AppContainer SID -> KumHavuzuYok",
              _raises(lambda: sw.profil_ac("Lucy.Ext.say"), sw.KumHavuzuYok))
    api = FakeApi()
    with _Env(api):
        check("delete profile ok", sw.profil_sil("Lucy.Ext.say") is True)
        check("delete: invalid name refused", _raises(lambda: sw.profil_sil("Microsoft.Edge"), ValueError))


def test_sweeper() -> None:
    pk = _TMP / "Packages"
    for n in ("lucy.exttest.0123abcd", "lucy.ext.test_x", "lucy.exttest.zz", "microsoft.windows", "lucy.exttest.89ef0123aa"):
        (pk / n).mkdir(parents=True, exist_ok=True)
    api = FakeApi()
    with _Env(api):
        gone = sw.test_profillerini_supur(pk)
    deleted = [c[1][0] for c in api.calls if c[0] == "DeleteAppContainerProfile"]
    check("sweeper deletes only Lucy.ExtTest.<hex>",
          sorted(deleted) == ["Lucy.ExtTest.0123abcd", "Lucy.ExtTest.89ef0123aa"] and len(gone) == 2, str(deleted))


def test_grants() -> None:
    r, exe, cal = _layout()
    runs: list[list[str]] = []

    def fake_run(argv):
        runs.append(list(argv))
        return 0, ""
    api = FakeApi()
    with _Env(api), patch.object(sw, "_run", fake_run):
        d = r / "runtime"
        sw.izin_ver(d, CAP_SID, "RX")
        check("grant argv: icacls by SID, (OI)(CI)(RX), no /T",
              len(runs) == 1 and runs[0][0].lower().endswith("icacls.exe")
              and runs[0][2:4] == ["/grant:r", f"*{CAP_SID}:(OI)(CI)(RX)"] and "/T" not in runs[0]
              and os.path.normcase(runs[0][1]) == os.path.normcase(os.path.realpath(d)), str(runs))
        sw.izin_ver(d, CAP_SID, "RX")
        check("grant cached in-process (no second icacls)", len(runs) == 1)
        sw.izin_ver(cal, AC_SID, "M")
        check("grant M on calisma", runs[-1][3] == f"*{AC_SID}:(OI)(CI)(M)")
        check("grant: unknown right refused", _raises(lambda: sw.izin_ver(cal, AC_SID, "F"), ValueError))
        check("grant: non-AppContainer SID refused", _raises(lambda: sw.izin_ver(cal, USER_SID, "RX"), ValueError))
        for wk, what in (("S-1-15-2-1", "ALL APPLICATION PACKAGES"), ("S-1-15-2-2", "ALL RESTRICTED PACKAGES"),
                         (sw.SID_INTERNET_CLIENT, "internetClient (every networked app)")):
            check(f"grant: well-known {what} refused", _raises(lambda w=wk: sw.izin_ver(cal, w, "RX"), ValueError))
        check("grant: M through the shared capability SID refused (cross-extension write)",
              _raises(lambda: sw.izin_ver(cal, CAP_SID, "M"), ValueError))
        check("grant: a capability SID this module did not derive refused",
              _raises(lambda: sw.izin_ver(cal, "S-1-15-3-1024-9-9-9-9-9-9-9-9", "RX"), ValueError))
        n0 = len(runs)
        sub = cal / "kilitli"
        sub.mkdir(exist_ok=True)
        real_scandir = os.scandir

        def deny(p):
            if os.path.normcase(str(p)) == os.path.normcase(str(sub)):
                raise PermissionError(5, "Access is denied", str(p))
            return real_scandir(p)
        with patch.object(sw.os, "scandir", deny):
            check("grant: an unreadable folder inside -> KumHavuzuYok (walk fails closed)",
                  _raises(lambda: sw.izin_ver(cal, AC_SID, "RX"), sw.KumHavuzuYok))
        check("grant: no icacls run when the walk failed", len(runs) == n0)
        os.rmdir(sub)
        check("grant: outside the root refused", _raises(lambda: sw.izin_ver(_TMP, CAP_SID, "RX"), sw.KumHavuzuYok))
        check("grant: the root itself refused", _raises(lambda: sw.izin_ver(r, CAP_SID, "RX"), sw.KumHavuzuYok))
        check("grant: a file refused", _raises(lambda: sw.izin_ver(exe, CAP_SID, "RX"), sw.KumHavuzuYok))
        n = len(runs)
        bad = r / "calisma" / "planted"
        bad.mkdir(parents=True, exist_ok=True)
        outside = _TMP / "eray_belgeler"
        outside.mkdir(exist_ok=True)
        if _junction(bad / "j", outside):
            check("grant: junction inside the target -> KumHavuzuYok",
                  _raises(lambda: sw.izin_ver(bad, AC_SID, "M"), sw.KumHavuzuYok))
            check("grant: the target itself a junction -> KumHavuzuYok",
                  _raises(lambda: sw.izin_ver(bad / "j", AC_SID, "M"), sw.KumHavuzuYok))
            check("grant: no icacls run on a linked tree", len(runs) == n)
            os.rmdir(bad / "j")
        hl = r / "calisma" / "hard"
        hl.mkdir(exist_ok=True)
        secret = _TMP / "secret.txt"
        secret.write_text("x")
        try:
            os.link(secret, hl / "s.txt")
            check("grant: hard-linked file inside -> KumHavuzuYok",
                  _raises(lambda: sw.izin_ver(hl, AC_SID, "M"), sw.KumHavuzuYok))
        except OSError:
            print("    (hard links unsupported here; skipped)")
        sw.izin_kaldir(cal, AC_SID)
        check("revoke argv: /remove:g by SID, no /T", runs[-1][2:4] == ["/remove:g", f"*{AC_SID}"]
              and "/T" not in runs[-1])
        sw.izin_ver(cal, AC_SID, "M")
        check("revoke clears the grant cache", runs[-1][2] == "/grant:r")
    with _Env(FakeApi()), patch.object(sw, "_run", lambda argv: (5, "Access is denied.")):
        check("icacls failure -> KumHavuzuYok", _raises(lambda: sw.izin_ver(cal, AC_SID, "M"), sw.KumHavuzuYok))
    src = (ROOT / "core" / "gelistirme" / "sandbox_win.py").read_text(encoding="utf-8")
    check("source: icacls never recursive", '"/T"' not in src and "'/T'" not in src)


def test_environment() -> None:
    r, exe, cal = _layout()
    prof = "Lucy.Ext.say"
    env = sw.ortam(prof, cal, "say", [exe.parent])
    allowed = {"SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "PATH", "USERPROFILE", "HOME", "APPDATA", "LOCALAPPDATA",
               "TEMP", "TMP", "PYTHONNOUSERSITE", "PYTHONSAFEPATH", "PYTHONDONTWRITEBYTECODE", "PYTHONUTF8",
               "PYTHONIOENCODING", "LUCY_EXT_ID", "LUCY_SANDBOX"}
    check("env: whitelist keys only", set(env) == allowed, str(sorted(set(env) - allowed)))
    check("env: parent secrets/markers absent", "sk-ant-parent-only-marker" not in json.dumps(env)  # secret-scan: ignore
          and "parent-only" not in json.dumps(env))
    temp = cal / "localappdata" / "Packages" / "lucy.ext.say" / "AC" / "Temp"
    check("env: TEMP = the AC/Temp path Windows computes", env["TEMP"] == str(temp) == env["TMP"], env["TEMP"])
    check("env: profile dirs under calisma", all(env[k].startswith(str(cal)) for k in
                                                 ("USERPROFILE", "HOME", "APPDATA", "LOCALAPPDATA")))
    check("env: PATH = given dirs + System32", env["PATH"].split(";")[0] == str(exe.parent)
          and env["PATH"].lower().endswith("system32"))
    check("env: LUCY_EXT_ID / LUCY_SANDBOX", env["LUCY_EXT_ID"] == "say" and env["LUCY_SANDBOX"] == "1")
    env2 = sw.ortam(prof, cal, "say", [], {"PIP_NO_INDEX": "1", "LUCY_KIP": "test"})
    check("env: extra PIP_/LUCY_ keys allowed", env2["PIP_NO_INDEX"] == "1" and env2["LUCY_KIP"] == "test")
    for bad in ({"ANTHROPIC_API_KEY": "x"}, {"PATH": "C:\\"}, {"LUCY_SANDBOX": "0"}, {"LUCY_EXT_ID": "b"},
                {"PIP_X": "a\0b"}, {"pip_lower": "1"}):
        check(f"env: extra {list(bad)[0]!r} refused", _raises(lambda b=bad: sw.ortam(prof, cal, "say", [], b), ValueError))
    for bad_id in ("a\0LUCY_SANDBOX=0", "x=y", "Kötü", ""):
        check(f"env: bad extension id {bad_id!r} refused", _raises(lambda b=bad_id: sw.ortam(prof, cal, b), ValueError))
    blk = sw._env_block({"b": "2", "A": "1"})
    check("env block sorted, NUL-separated, double-NUL end", blk == "A=1\0b=2\0\0")


def test_desktop() -> None:
    api = FakeApi()
    with _Env(api):
        d1 = sw.masaustu()
        d2 = sw.masaustu()
        ds = api.seen.get("desktops", [])
        check("desktop: one per process (reused)", len(ds) == 1 and d1 == d2, str(ds))
        check("desktop: lpDesktop WinSta0\\LucyExt-<pid>-<hex>",
              d1.startswith(f"WinSta0\\LucyExt-{os.getpid()}-"), d1)
        sddl = api.seen.get("sddl", "")
        check("desktop DACL protected, grants the capability SID", sddl.startswith("D:P")
              and f";;;{CAP_SID})" in sddl and f";;;{USER_SID})" in sddl, sddl)
        cap_ace = ([a for a in sddl.split("(") if f";;;{CAP_SID})" in a] or ["A;;0x1ff;;;x)"])[0]
        mask = int(cap_ace.split(";")[2], 16)
        check("desktop: capability gets no SWITCHDESKTOP / WRITE_DAC / WRITE_OWNER / DELETE",
              not mask & (0x100 | 0x40000 | 0x80000 | 0x10000) and mask & 0x2, hex(mask))
        check("desktop: capability gets no HOOKCONTROL / JOURNALRECORD / JOURNALPLAYBACK (shared by extensions)",
              not mask & (0x8 | 0x10 | 0x20), hex(mask))
        check("desktop: capability can read + write objects (user32 init)", mask & 0x81 == 0x81, hex(mask))
        user_ace = ([a for a in sddl.split("(") if f";;;{USER_SID})" in a] or ["A;;0x0;;;x)"])[0]
        check("desktop: Lucy's user keeps full access", int(user_ace.split(";")[2], 16) == 0xF01FF)
        check("desktop: low mandatory label (NW)", "S:(ML;;NW;;;LW)" in sddl)
        check("desktop: SD handed to CreateDesktopW and freed", bool(ds) and ds[0]["sd"] == 0xD00D
              and "LocalFree" in api.names())
        sw._masaustu_kapat()
        check("desktop closed at exit", "CloseDesktop" in api.names())
    regs: list = []
    api = FakeApi()
    with _Env(api), patch.object(sw.atexit, "register", lambda f: regs.append(f)):
        sw.masaustu()
        sw.masaustu()
        check("desktop: close registered at exit exactly once", regs == [sw._masaustu_kapat], str(regs))
        sw._S["desk"]["pid"] = -1                                     # a handle inherited by another process
        n = len(api.seen.get("desktops", []))
        sw._masaustu_kapat()
        check("desktop: another process's handle is never closed here", "CloseDesktop" not in api.names())
        check("desktop: no new desktop while closing", len(api.seen.get("desktops", [])) == n)
    api = FakeApi(CreateDesktopW=lambda *a: 0)
    with _Env(api):
        check("desktop failure -> KumHavuzuYok (no weak mode)", _raises(sw.masaustu, sw.KumHavuzuYok))


def test_real_readonly() -> None:
    """Real Win32 calls that change no OS state: the ctypes prototypes and structure sizes are right (a wrong
    size fails SetInformationJobObject with ERROR_BAD_LENGTH), the capability SID derives, the desktop SDDL parses.
    No profile, desktop, ACL or process is created; the unnamed job is closed at once."""
    if not WIN:
        print("    (real Win32 checks skipped off Windows)")
        return
    sw._reset_for_tests()
    try:
        api = sw._Api()
    except OSError as e:
        check("real: Win32 layer loads", False, str(e))
        return
    check("real: Win32 layer loads (all prototypes resolved)", all(hasattr(api, a) for a in sw._DLLS))
    cap = sw._derive_cap(api, sw.CAP_RUNTIME)
    check("real: lucyExtRuntime -> custom capability SID S-1-15-3-1024-...",
          cap.startswith("S-1-15-3-1024-") and bool(sw._CAP_SID_RE.fullmatch(cap)), cap)
    check("real: capability SID deterministic", sw._derive_cap(api, sw.CAP_RUNTIME) == cap)
    check("real: other name -> other SID", sw._derive_cap(api, "lucyExtBaska") != cap)
    p = sw._str_sid(api, cap)
    try:
        check("real: SID string round trip", sw._sid_str(api, p) == cap)
    finally:
        api.k32.LocalFree(p)
    p = sw._str_sid(api, sw.SID_INTERNET_CLIENT)
    check("real: internetClient SID parses", bool(p.value))
    api.k32.LocalFree(p)
    check("real: bad SID string -> KumHavuzuYok", _raises(lambda: sw._str_sid(api, "S-1-x"), sw.KumHavuzuYok))
    user = sw._kullanici_sid(api)
    check("real: Lucy's user SID read from the token", user.startswith("S-1-5-"), user)
    check("real: window station name", bool(sw._winsta_adi(api)))
    psd = ctypes.c_void_p()
    ok = api.adv.ConvertStringSecurityDescriptorToSecurityDescriptorW(sw._masaustu_sddl(user, cap),
                                                                      sw._SDDL_REVISION_1, ctypes.byref(psd), None)
    check("real: desktop SDDL parses", bool(ok) and bool(psd.value), f"err {api.err()}")
    if psd.value:
        api.k32.LocalFree(psd)
    job = sw._is_olustur(api, 3, 256, 512)
    try:
        ext = sw._ExtLimit()
        got = api.k32.QueryInformationJobObject(ctypes.c_void_p(job), sw._JOB_EXTENDED, ctypes.byref(ext),
                                                ctypes.sizeof(ext), None)
        b = ext.BasicLimitInformation
        need = sw._KILL_ON_JOB_CLOSE | sw._DIE_ON_UNHANDLED | sw._LIMIT_PROCESS_MEMORY | sw._LIMIT_JOB_MEMORY |             sw._LIMIT_ACTIVE_PROCESS
        check("real job: limits read back", bool(got) and b.LimitFlags & need == need
              and b.ActiveProcessLimit >= 8 and ext.ProcessMemoryLimit == 256 << 20
              and ext.JobMemoryLimit == 512 << 20, f"{hex(b.LimitFlags)} {b.ActiveProcessLimit}")
        check("real job: no breakaway", not b.LimitFlags & (0x800 | 0x1000))
        ui = sw._UiRestr()
        got = api.k32.QueryInformationJobObject(ctypes.c_void_p(job), sw._JOB_UI, ctypes.byref(ui),
                                                ctypes.sizeof(ui), None)
        check("real job: all eight UI restrictions read back", bool(got) and ui.UIRestrictionsClass == 0xFF,
              hex(ui.UIRestrictionsClass))
    finally:
        api.k32.CloseHandle(ctypes.c_void_p(job))
    job = sw._is_olustur(api, 3, 256, 512, tek_surec=True, cpu_yuzde=25)
    try:
        ext = sw._ExtLimit()
        api.k32.QueryInformationJobObject(ctypes.c_void_p(job), sw._JOB_EXTENDED, ctypes.byref(ext),
                                          ctypes.sizeof(ext), None)
        check("real kontrol job: ActiveProcessLimit == 1", ext.BasicLimitInformation.ActiveProcessLimit == 1,
              str(ext.BasicLimitInformation.ActiveProcessLimit))
        rate = sw._CpuRate()
        got = api.k32.QueryInformationJobObject(ctypes.c_void_p(job), sw._JOB_CPU_RATE, ctypes.byref(rate),
                                                ctypes.sizeof(rate), None)
        check("real kontrol job: hard CPU cap read back", bool(got) and rate.ControlFlags & sw._CPU_RATE_HARD_CAP
              and rate.CpuRate == sw._cpu_orani(25), f"{got} {rate.ControlFlags} {rate.CpuRate}")
        ui = sw._UiRestr()
        api.k32.QueryInformationJobObject(ctypes.c_void_p(job), sw._JOB_UI, ctypes.byref(ui), ctypes.sizeof(ui), None)
        check("real kontrol job: all eight UI restrictions still set", ui.UIRestrictionsClass == 0xFF)
    finally:
        api.k32.CloseHandle(ctypes.c_void_p(job))
    size = ctypes.c_size_t(0)
    api.k32.InitializeProcThreadAttributeList(None, 2, 0, ctypes.byref(size))
    check("real: attribute list size for two attributes", size.value > 0, str(size.value))
    sw._reset_for_tests()


def _spawn(api, **kw):
    r, exe, cal = _layout()
    args = {"profil": sw.Profil("Lucy.Ext.say", AC_SID), "eid": "say", "calisma": cal, "path_dirs": [exe.parent]}
    args.update(kw)
    return sw.spawn([str(exe), "-I", "-B", "boot.py", "a b"], **args)


def test_spawn() -> None:
    if not WIN:
        print("    (spawn fake tests need msvcrt; skipped off Windows)")
        return
    api = FakeApi()
    with _Env(api):
        k = _spawn(api, surec_siniri=3, bellek_mb=256, is_bellek_mb=512)
        cp = api.seen["cp"]
        r, exe, cal = _layout()
        want = sw._CREATE_SUSPENDED | sw._EXTENDED_STARTUPINFO_PRESENT | sw._CREATE_UNICODE_ENVIRONMENT | \
            sw._CREATE_NO_WINDOW
        check("CreateProcessW flags: suspended + extended SI + unicode env + no window", cp["flags"] == want,
              hex(cp["flags"]))
        check("CreateProcessW: no breakaway flag", not cp["flags"] & 0x01000000)
        check("CreateProcessW: application name = argv[0]", cp["app"] == str(exe))
        check("CreateProcessW: command line quoted", cp["cmd"].endswith('boot.py "a b"'), cp["cmd"])
        check("CreateProcessW: inherit handles (HANDLE_LIST restricts)", bool(cp["inherit"]))
        check("CreateProcessW: STARTUPINFOEX size + STARTF_USESTDHANDLES",
              cp["cb"] == ctypes.sizeof(sw._StartupInfoExW) and cp["dwflags"] & 0x100)
        check("CreateProcessW: private desktop", cp["desktop"].startswith("WinSta0\\LucyExt-"), str(cp["desktop"]))
        check("CreateProcessW: cwd = calisma", cp["cwd"] == str(cal))
        env = dict(x.split("=", 1) for x in cp["env"].split("\0") if x)
        check("child env: whitelist only, no parent secret", "ANTHROPIC_API_KEY" not in env
              and "LUCY_PARENT_MARKER" not in env and env.get("LUCY_EXT_ID") == "say")
        check("attribute list: 2 attributes (security capabilities, handle list)",
              api.seen.get("attr_count") == 2 and api.seen.get("attrs") ==
              [sw._ATTR_SECURITY_CAPABILITIES, sw._ATTR_HANDLE_LIST])
        sc = api.seen["seccaps"]
        sids = api.seen["sid_ptrs"]
        check("SECURITY_CAPABILITIES: AppContainer SID", sids.get(sc["ac"]) == AC_SID)
        check("capabilities: lucyExtRuntime only (no ag), enabled",
              [sids.get(s) for s, _a in sc["caps"]] == [CAP_SID] and all(a == 4 for _s, a in sc["caps"]))
        check("HANDLE_LIST = exactly the 3 std pipe ends", sorted(api.seen["handles"]) == sorted(cp["std"])
              and len(set(api.seen["handles"])) == 3 and all(api.seen["handles"]))
        job = api.seen["job"]
        need = sw._KILL_ON_JOB_CLOSE | sw._DIE_ON_UNHANDLED | sw._LIMIT_PROCESS_MEMORY | sw._LIMIT_JOB_MEMORY | \
            sw._LIMIT_ACTIVE_PROCESS
        check("job: kill-on-close, die-on-unhandled, memory, active-process", job["flags"] & need == need,
              hex(job["flags"]))
        check("job: no breakaway allowed", not job["flags"] & (0x800 | 0x1000))
        check("job: ActiveProcessLimit >= 8 even when asked 3", job["active"] >= 8, str(job["active"]))
        check("job: memory limits", job["proc_mem"] == 256 << 20 and job["job_mem"] == 512 << 20)
        check("job: all eight UI restrictions", api.seen.get("ui") == 0xFF, str(api.seen.get("ui")))
        n = api.names()
        check("order: job limits -> create suspended -> assign -> resume",
              n.index("SetInformationJobObject") < n.index("CreateProcessW") < n.index("AssignProcessToJobObject")
              < n.index("ResumeThread"))
        check("attribute list deleted, SIDs freed", "DeleteProcThreadAttributeList" in n
              and sum(1 for c in api.calls if c[0] == "LocalFree") >= 2)
        temp = cal / "localappdata" / "Packages" / "lucy.ext.say" / "AC" / "Temp"
        check("AC/Temp pre-created", temp.is_dir())
        check("Kum handle: pid", k.pid == 4242)
        check("Kum.wait -> exit code", k.wait(1.0) == 7)
        k.close()
        check("Kum.close closes the job handle (kill-on-close)", "CloseHandle" in api.names())
        k.close()
    api = FakeApi()
    with _Env(api):
        _spawn(api, ag=True).close()
        sids = api.seen["sid_ptrs"]
        check("ag -> internetClient capability added",
              [sids.get(s) for s, _a in api.seen["seccaps"]["caps"]] == [CAP_SID, sw.SID_INTERNET_CLIENT])
    # the `kontrol` mode: one process, a hard CPU cap in percent of one core; the default keeps the venv/pip floor
    api = FakeApi()
    with _Env(api):
        _spawn(api).close()
        check("default spawn: no CPU cap is set and the process floor stays >= 8",
              "cpu" not in api.seen and api.seen["job"]["active"] >= 8)
    api = FakeApi()
    with _Env(api):
        _spawn(api, tek_surec=True, cpu_yuzde=25).close()
        flags, rate = api.seen["cpu"]
        want = max(1, min(10000, round(2500 / max(1, os.cpu_count() or 1))))
        check("kontrol spawn: ActiveProcessLimit is exactly 1", api.seen["job"]["active"] == 1,
              str(api.seen["job"]["active"]))
        check("kontrol spawn: CPU rate control = enable + hard cap, 25 % of one core scaled to all processors",
              flags == (sw._CPU_RATE_ENABLE | sw._CPU_RATE_HARD_CAP) and rate == want, f"{flags} {rate} {want}")
        check("kontrol spawn: every other job limit is unchanged (kill-on-close, memory, 8 UI restrictions)",
              api.seen["job"]["flags"] & (sw._KILL_ON_JOB_CLOSE | sw._LIMIT_PROCESS_MEMORY) and api.seen["ui"] == 0xFF)
        check("CPU rate is set before the child exists", api.names().index("CreateProcessW") > 0
              and [c[0] for c in api.calls].count("SetInformationJobObject") == 3)
    api = FakeApi()
    with _Env(api):
        _spawn(api, surec_siniri=3, tek_surec=False).close()
        check("tek_surec=False: a small request is still clamped to >= 8 (venv / pip)", api.seen["job"]["active"] >= 8)
    for bad in (0.5, -1, 101, 1000, "x"):
        api = FakeApi()
        with _Env(api):
            check(f"invalid cpu_yuzde {bad!r} -> refused before any process exists",
                  _raises(lambda b=bad: _spawn(api, cpu_yuzde=b), (ValueError, TypeError)) and "CreateProcessW" not in api.names())
    check("_cpu_orani: 100 % of one core on N cores = 10000/N, never 0", all(
        sw._cpu_orani(y) >= 1 for y in (1, 25, 100)) and sw._cpu_orani(100) <= 10000)
    calls = []

    def cpu_fail(h, cls, pinfo, size):
        calls.append(cls)
        return 0 if cls == sw._JOB_CPU_RATE else 1
    api = FakeApi(SetInformationJobObject=cpu_fail)
    with _Env(api):
        check("CPU cap refused by the OS -> KumHavuzuYok (no uncapped fallback), job closed",
              _raises(lambda: _spawn(api, tek_surec=True, cpu_yuzde=25), sw.KumHavuzuYok)
              and "CreateProcessW" not in api.names() and "CloseHandle" in api.names(), str(calls))
    api = FakeApi(AssignProcessToJobObject=lambda *a: 0)
    with _Env(api):
        check("assign failure -> KumHavuzuYok", _raises(lambda: _spawn(api), sw.KumHavuzuYok))
        check("assign failure: child terminated, never resumed", "TerminateProcess" in api.names()
              and "ResumeThread" not in api.names())
    api = FakeApi(CreateProcessW=lambda *a: 0)
    with _Env(api):
        check("CreateProcessW failure -> KumHavuzuYok", _raises(lambda: _spawn(api), sw.KumHavuzuYok))
        check("CreateProcessW failure: job closed", "CloseHandle" in api.names())
    for fn in ("SetInformationJobObject", "UpdateProcThreadAttribute", "ResumeThread"):
        api = FakeApi(**{fn: (lambda *a: 0xFFFFFFFF) if fn == "ResumeThread" else (lambda *a: 0)})
        with _Env(api):
            check(f"{fn} failure -> KumHavuzuYok", _raises(lambda a=api: _spawn(a), sw.KumHavuzuYok))
    api = FakeApi()
    with _Env(api):
        r, exe, cal = _layout()
        prof = sw.Profil("Lucy.Ext.say", AC_SID)
        outside = _TMP / "dis.exe"
        outside.write_bytes(b"MZ")
        check("spawn: interpreter outside the root refused",
              _raises(lambda: sw.spawn([str(outside)], profil=prof, eid="say", calisma=cal), sw.KumHavuzuYok))
        check("spawn: system Python refused",
              _raises(lambda: sw.spawn([sys.executable], profil=prof, eid="say", calisma=cal), sw.KumHavuzuYok))
        check("spawn: relative argv[0] refused",
              _raises(lambda: sw.spawn(["python.exe"], profil=prof, eid="say", calisma=cal), sw.KumHavuzuYok))
        check("spawn: calisma outside the root refused",
              _raises(lambda: sw.spawn([str(exe)], profil=prof, eid="say", calisma=_TMP), sw.KumHavuzuYok))
        check("spawn: PATH dir outside the root refused",
              _raises(lambda: sw.spawn([str(exe)], profil=prof, eid="say", calisma=cal, path_dirs=[_TMP]),
                      sw.KumHavuzuYok))
        check("spawn: bad profile SID refused",
              _raises(lambda: sw.spawn([str(exe)], profil=sw.Profil("Lucy.Ext.say", USER_SID), eid="say",
                                       calisma=cal), ValueError))
        check("spawn: NUL in an argument refused",
              _raises(lambda: sw.spawn([str(exe), "a\0b"], profil=prof, eid="say", calisma=cal), ValueError))
        outside = _TMP / "eray_belgeler2"
        outside.mkdir(exist_ok=True)
        if _junction(cal / "kacis", outside):
            check("spawn: junction planted in calisma -> KumHavuzuYok",
                  _raises(lambda: sw.spawn([str(exe)], profil=prof, eid="say", calisma=cal), sw.KumHavuzuYok))
            os.rmdir(cal / "kacis")
        # Junction at calisma/localappdata must be caught BEFORE mkdirs (nothing created inside outside)
        cal2 = r / "calisma" / "say_j"
        cal2.mkdir(parents=True, exist_ok=True)
        outside2 = _TMP / "eray_belgeler3"
        outside2.mkdir(exist_ok=True)
        if _junction(cal2 / "localappdata", outside2):
            check("spawn: junction at calisma/localappdata -> KumHavuzuYok before mkdirs",
                  _raises(lambda: sw.spawn([str(exe)], profil=prof, eid="say", calisma=cal2), sw.KumHavuzuYok))
            check("spawn: nothing created through the junction before refusal", list(outside2.iterdir()) == [])
            os.rmdir(cal2 / "localappdata")
        check("spawn: nothing created by the refusals", "CreateProcessW" not in api.names())


# ---------------------------------------------------------------- boot + SDK (own interpreter, temp dir outside root)
def _boot_dir() -> Path:
    d = _TMP / "bootcopy"
    if not d.exists():
        for rel, text in boot_src.dosyalar().items():
            p = d / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, encoding="utf-8")
        ext = _TMP / "extkod" / "say"
        ext.mkdir(parents=True)
        (ext / "__init__.py").write_text("")
        (ext / "arac.py").write_text(
            "import os, tempfile, lucy_ext\n"
            "def say(metin=''):\n"
            "    print('stray print')\n"
            "    lucy_ext.ilerleme('sayiyorum')\n"
            "    lucy_ext.log('x' * 100000)\n"
            "    t = tempfile.mkdtemp(); open(os.path.join(t, 'a'), 'w').close()\n"
            "    return {'n': len(metin.split()), 'arac': lucy_ext.arac(), 'shim': os.mkdir.__name__}\n"
            "def patla():\n"
            "    raise ValueError('bozuk girdi')\n"
            "def sor(soru=''):\n"
            "    return lucy_ext.llm(soru)\n"
            "def buyuk():\n"
            "    return 'y' * (2 << 20)\n", encoding="utf-8")
    return d


def _run_boot(args: list[str], lines: list[dict] | None = None, reply=None) -> tuple[int, list[dict], str]:
    d = _boot_dir()
    p = subprocess.Popen([sys.executable, "-I", "-B", str(d / boot_src.BOOT_ADI), *args], cwd=str(_TMP),
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    out: list[dict] = []
    try:
        for m in lines or []:
            p.stdin.write((json.dumps(m) + "\n").encode())
        p.stdin.flush()
        if reply is None:
            p.stdin.close()
        while True:
            raw = p.stdout.readline()
            if not raw:
                break
            m = json.loads(raw)
            out.append(m)
            if m.get("tur") == "llm" and reply is not None:
                p.stdin.write((json.dumps(reply(m)) + "\n").encode())
                p.stdin.close()
        err = p.stderr.read().decode("utf-8", "replace")
        rc = p.wait(30)
    finally:
        if p.poll() is None:
            p.kill()
    return rc, out, err


def test_boot() -> None:
    for rel, text in boot_src.dosyalar().items():
        try:
            compile(text, rel, "exec")
            ok = True
        except SyntaxError as e:
            ok = False
            print(f"    {e}")
        check(f"boot source compiles: {rel}", ok)
    check("boot files: lucy_boot.py + lucy_ext package", set(boot_src.dosyalar()) ==
          {boot_src.BOOT_ADI, "lucy_ext/__init__.py"})
    check("boot hash stable", boot_src.ozet() == boot_src.ozet() and len(boot_src.ozet()) == 64)
    kod = str(_TMP / "extkod")
    rc, out, err = _run_boot(["saglik", kod, "say.arac:say"])
    check("saglik: merhaba v1 -> sonuc ok -> bitti", rc == 0 and [m["tur"] for m in out] ==
          ["merhaba", "sonuc", "bitti"] and out[0].get("surum") == boot_src.PROTOKOL, str(out) + err[-300:])
    rc, out, err = _run_boot(["cagri", kod, "say.arac:say"],
                             [{"tur": "cagri", "arac": "kelime_say", "args": {"metin": "bir iki uc"}}])
    turs = [m["tur"] for m in out]
    son = next((m for m in out if m["tur"] == "sonuc"), {})
    check("cagri: result returned", rc == 0 and son.get("deger", {}).get("n") == 3, str(out)[:300] + err[-300:])
    check("cagri: tool name visible to the extension", son.get("deger", {}).get("arac") == "kelime_say")
    check("cagri: os.mkdir 0o700 shim active (mkdtemp works)", son.get("deger", {}).get("shim") == "_mkdir")
    check("cagri: progress + log lines", "ilerleme" in turs and "log" in turs and turs[-1] == "bitti")
    log = next(m for m in out if m["tur"] == "log")
    check("cagri: SDK caps log text", len(log["metin"]) <= boot_src.METIN_SINIRI)
    check("cagri: stray print goes to stderr, never the protocol", "stray print" in err
          and all("stray" not in json.dumps(m) for m in out))
    rc, out, err = _run_boot(["cagri", kod, "say.arac:patla"], [{"tur": "cagri", "arac": "p", "args": {}}])
    h = next((m for m in out if m["tur"] == "hata"), {})
    check("cagri: exception -> hata with type + last frame, exit 1", rc == 1 and h.get("tip") == "ValueError"
          and "bozuk girdi" in h.get("metin", "") and "patla" in h.get("iz", ""), str(out))
    rc, out, err = _run_boot(["cagri", kod, "say.arac:sor"], [{"tur": "cagri", "arac": "s", "args": {"soru": "neden?"}}],
                             reply=lambda m: {"tur": "cevap", "istek_id": m["istek_id"], "deger": "cunku"})
    llm = next((m for m in out if m["tur"] == "llm"), {})
    son = next((m for m in out if m["tur"] == "sonuc"), {})
    check("llm: request through CORE, answer returned", rc == 0 and son.get("deger") == "cunku"
          and llm.get("mesajlar") == [{"role": "user", "content": "neden?"}], str(out))
    rc, out, err = _run_boot(["cagri", kod, "say.arac:sor"], [{"tur": "cagri", "arac": "s", "args": {"soru": "x"}}],
                             reply=lambda m: {"tur": "cevap", "istek_id": m["istek_id"], "hata": "izin yok"})
    check("llm: refused by CORE -> extension error", rc == 1 and any(m["tur"] == "hata" and "izin yok" in m["metin"]
                                                                   for m in out), str(out))
    rc, out, err = _run_boot(["cagri", kod, "say.arac:buyuk"], [{"tur": "cagri", "arac": "b", "args": {}}])
    check("oversized result -> hata, no oversized line", rc == 1 and any(m["tur"] == "hata" for m in out)
          and all(len(json.dumps(m)) <= boot_src.SATIR_SINIRI for m in out))
    rc, out, err = _run_boot(["cagri", kod, "say.arac:say"], [{"tur": "mesaj"}])
    check("first message not cagri -> hata, no call", rc == 1 and any(m["tur"] == "hata" for m in out)
          and not any(m["tur"] == "sonuc" for m in out), str(out))
    rc, out, err = _run_boot(["cagri", kod, "say.arac:say"], [{"tur": "dur"}])
    check("dur -> clean exit, no call", rc == 0 and not any(m["tur"] == "sonuc" for m in out), str(out))
    rc, out, err = _run_boot(["cagri", kod, "say.arac:say"], [])
    check("CORE closed the pipe -> exit, no call", rc != 0 and not any(m["tur"] == "sonuc" for m in out))
    rc, out, err = _run_boot(["cagri", kod, "yok.modul:f"], [{"tur": "cagri", "arac": "x", "args": {}}])
    check("missing entry point -> hata", rc == 1 and any(m["tur"] == "hata" for m in out))
    d = _boot_dir()
    p = subprocess.run([sys.executable, "-I", "-B", str(d / boot_src.BOOT_ADI), "modul", "json.tool"],
                       input=b'{"a": 1}', capture_output=True, timeout=30, cwd=str(_TMP))
    check("modul: runs a stdlib module through the boot", p.returncode == 0 and b'"a": 1' in p.stdout,
          p.stderr.decode()[-200:])
    rc, out, err = _run_boot(["bilinmeyen"])
    check("unknown kip -> exit 2", rc == 2)


def test_boot_write() -> None:
    r = paths.ensure_layout()
    hedef = r / "runtime" / "boot"
    boot = boot_src.yaz(hedef)
    check("yaz: boot written under the root", boot == hedef / boot_src.BOOT_ADI and boot.is_file()
          and (hedef / "lucy_ext" / "__init__.py").is_file())
    check("yaz: written tree hash = ozet()", paths.tree_hash(hedef) == boot_src.ozet())
    check("yaz: outside the root refused", _raises(lambda: boot_src.yaz(_TMP / "elsewhere"), ValueError))
    with patch.object(paths, "_real_mode", return_value=True), \
            patch("core.mind.autonomy.enabled", return_value=False):
        check("yaz: G-SEC off in Lucy's process -> GsecKapali",
              _raises(lambda: boot_src.yaz(hedef), gelistirme.GsecKapali))


def main() -> int:
    try:
        for t in (test_refusals, test_profiles, test_sweeper, test_grants, test_environment, test_desktop,
                  test_real_readonly, test_spawn, test_boot, test_boot_write):
            t()
        check("real Gelistirme root untouched",
              os.path.exists(os.path.join(_LOCAL, "Lucy", "Gelistirme")) == REAL_GEL_EXISTED)
    finally:
        shutil.rmtree(_TMP, ignore_errors=True)
    print(f"{'OK' if not FAILS else 'FAIL'}: sandbox_win_test ({len(FAILS)} fail)")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
