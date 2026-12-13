"""Windows sandbox for Lucy's extensions (ADR-056 S6.2, K6-2/K6-3): AppContainer + Job Object, pure ctypes, no admin.

Execution rule (§1.7): nothing under the Gelistirme root runs outside `spawn`. `spawn` runs only an interpreter that
lives under the root (the runtime copy or a venv built from it), never system Python, and every failure of any
step raises `KumHavuzuYok` (no weak mode, no unsandboxed fallback).

Per child:
- AppContainer token of the extension's profile `Lucy.Ext.<id>` (tests: `Lucy.ExtTest.<hex>`, cannot collide with
  the id regex) + capability SIDs: `lucyExtRuntime` (derived from the name; every container holds it, so ONE RX grant
  on the runtime and one desktop ACE cover all extensions) and `internetClient` only when the manifest declares `ag`.
  No `privateNetworkClientServer`: loopback stays blocked (IPC = inherited anonymous pipes only).
- CreateProcessW suspended with STARTUPINFOEX: SECURITY_CAPABILITIES + HANDLE_LIST (exactly the three std pipe ends,
  so no stray parent handle is inherited) + a private desktop (`lpDesktop`).
- Job: KILL_ON_JOB_CLOSE, DIE_ON_UNHANDLED_EXCEPTION, process + job memory (allocation refused, the runner's
  watchdog handles a stuck child; no IOCP kill), ActiveProcessLimit >= 8 (venv redirector + pip), no breakaway, and
  all eight BASIC_UI_RESTRICTIONS (clipboard read/write, USER handles, global atoms, desktop switch/create,
  system parameters, exit Windows, display settings). Assigned before the first instruction runs, then resumed.
  The `kontrol` boot mode (Lucy's own controller code inside a play session) asks for `tek_surec` (ActiveProcessLimit
  1: the interpreter itself, nothing else) and `cpu_yuzde` (a hard CPU-rate cap, percent of ONE core); the venv/pip
  modes keep the >= 8 floor. Input injection and sensing from inside the box (SendInput, keybd_event, mouse_event,
  SetCursorPos, PostMessage/SendMessage, GetAsyncKeyState, low-level hooks, AttachThreadInput, BlockInput, desktop
  handles) is probed from OUTSIDE by `tools/sandbox_eval` (input phase): nothing may reach the user's desktop.
- Whitelist environment (nothing from Lucy's environment: no API keys); profile folders point into `calisma/<id>/`;
  Windows forces TEMP/TMP to `%LOCALAPPDATA%\\Packages\\<profile lowercased>\\AC\\Temp` (probe), so that folder is
  pre-created under `calisma/<id>/localappdata`.

Private desktop: one per Lucy process (created lazily, reused, closed at exit; one per spawn could exhaust the
session's desktop heap). Its DACL grants Lucy's user and SYSTEM full access and the capability SID only the rights a
process needs to start (no SWITCHDESKTOP, hooks, WRITE_DAC, WRITE_OWNER, DELETE); a Low mandatory label lets the Low-IL
child connect. Screen capture inside the sandbox sees this blank desktop (S4 asserts BitBlt is blank).

ACLs: `izin_ver` grants a SID RX or M on a directory under the root with `icacls /grant:r *SID:(OI)(CI)(..)`, never
recursive: inheritance carries it to children. Before any grant the whole target is walked; a junction, symlink or
hard-linked file anywhere (`paths.links_in`; OneDrive cloud files are plain files) -> `KumHavuzuYok`, so a planted
link can never steer a grant onto Eray's folders. Callers grant only directories CORE itself created.

G-SEC: in Lucy's process every entry point raises `GsecKapali` unless `autonomy.enabled()`.
Unit tests replace the Win32 layer (`_api`) with fakes; the real-sandbox escape corpus is S4 (`tools/sandbox_eval`).
"""
from __future__ import annotations

import atexit
import ctypes
import os
import re
import secrets
import stat as _stat
import subprocess
import sys
import threading
from dataclasses import dataclass
from pathlib import Path

from core import gelistirme
from core.gelistirme import GelistirmeHatasi, paths


class KumHavuzuYok(GelistirmeHatasi):
    """The sandbox could not be set up (not Windows, an API failure, an unsafe path or a link): nothing runs."""


# ---------------------------------------------------------------- names and limits
CAP_RUNTIME = "lucyExtRuntime"
SID_INTERNET_CLIENT = "S-1-15-3-1"
PROFIL_ON = "Lucy.Ext."
TEST_ON = "Lucy.ExtTest."
_PROFIL_RE = re.compile(r"Lucy\.(?:Ext\.[a-z0-9_]{1,40}|ExtTest\.[0-9a-f]{8,32})")
_TEST_KLASOR_RE = re.compile(r"lucy\.exttest\.([0-9a-f]{8,32})")
# Exact shapes: a package SID has 7 sub-authorities, a name-derived capability SID is 1024 + 8. Well-known SIDs
# (ALL APPLICATION PACKAGES S-1-15-2-1, internetClient S-1-15-3-1, ...) never match, so no grant reaches other apps.
_AC_SID_RE = re.compile(r"S-1-15-2(?:-\d{1,10}){7}")
_CAP_SID_RE = re.compile(r"S-1-15-3-1024(?:-\d{1,10}){8}")
_EK_ORTAM_RE = re.compile(r"(?:LUCY|PIP)_[A-Z0-9_]{1,40}")
_EK_ORTAM_YASAK = frozenset({"LUCY_EXT_ID", "LUCY_SANDBOX"})
HAKLAR = {"RX": "(OI)(CI)(RX)", "M": "(OI)(CI)(M)"}

SUREC_SINIRI_MIN = 8        # engineering: venv redirector (2 processes) + pip / test subprocesses (probe)
SUREC_SINIRI_MAX = 64       # engineering: fork-bomb bound
BELLEK_MB = 2048            # engineering default: per-process memory ceiling (allocation refused above it)
IS_BELLEK_MB = 4096         # engineering default: whole-job memory ceiling
_ICACLS_SN = 300            # engineering: icacls wait (inheritance propagation over the ~2.6k-file runtime)
_EK_DEGER_MAX = 4096        # engineering: length of one extra environment value

# ---------------------------------------------------------------- Win32 constants
_CREATE_SUSPENDED = 0x00000004
_CREATE_UNICODE_ENVIRONMENT = 0x00000400
_EXTENDED_STARTUPINFO_PRESENT = 0x00080000
_CREATE_NO_WINDOW = 0x08000000
_STARTF_USESTDHANDLES = 0x00000100
_ATTR_HANDLE_LIST = 0x00020002
_ATTR_SECURITY_CAPABILITIES = 0x00020009
_SE_GROUP_ENABLED = 0x00000004

_JOB_BASIC_PROCESS_ID_LIST = 3
_JOB_UI = 4                                  # JobObjectBasicUIRestrictions
_JOB_CPU_RATE = 15                           # JobObjectCpuRateControlInformation
_CPU_RATE_ENABLE = 0x1
_CPU_RATE_HARD_CAP = 0x4
_JOB_EXTENDED = 9                            # JobObjectExtendedLimitInformation
_LIMIT_ACTIVE_PROCESS = 0x00000008
_LIMIT_PROCESS_MEMORY = 0x00000100
_LIMIT_JOB_MEMORY = 0x00000200
_DIE_ON_UNHANDLED = 0x00000400
_KILL_ON_JOB_CLOSE = 0x00002000
_UI_ALL = 0xFF                               # HANDLES|READCLIPBOARD|WRITECLIPBOARD|SYSTEMPARAMETERS|
#                                              DISPLAYSETTINGS|GLOBALATOMS|DESKTOP|EXITWINDOWS

_HR_EXISTS = 0x800700B7                      # HRESULT_FROM_WIN32(ERROR_ALREADY_EXISTS)
_HR_NOT_FOUND = (0x80070002, 0x80070490)     # FILE_NOT_FOUND, ERROR_NOT_FOUND
_WAIT_OBJECT_0 = 0
_WAIT_TIMEOUT = 0x102
_INFINITE = 0xFFFFFFFF
_STILL_ACTIVE = 259
_TOKEN_QUERY = 0x0008
_TOKEN_USER = 1
_UOI_NAME = 2
_SDDL_REVISION_1 = 1
_PID_LIST_MAX = 512                          # engineering: job pid-list buffer

_DESK_USER = 0x000F01FF                      # DESKTOP_ALL_ACCESS (Lucy's user, SYSTEM)
# Capability: READOBJECTS|CREATEWINDOW|CREATEMENU|ENUMERATE|WRITEOBJECTS + READ_CONTROL (what user32 init and an
# ordinary window need). Not SWITCHDESKTOP (0x100), DELETE, WRITE_DAC, WRITE_OWNER, and not HOOKCONTROL /
# JOURNALRECORD / JOURNALPLAYBACK (0x8|0x10|0x20): all extensions share this desktop, so one must not hook another.
# A lowbox token gets the intersection of the user ACE and this ACE.
_DESK_CAP = 0x000200C7
_DESK_ERISIM = 0x10000000                    # GENERIC_ALL for Lucy's own handle

# ---------------------------------------------------------------- structures
_DW = ctypes.c_uint32
_H = ctypes.c_void_p


class _SidAttr(ctypes.Structure):
    _fields_ = [("Sid", ctypes.c_void_p), ("Attributes", _DW)]


class _SecCaps(ctypes.Structure):
    _fields_ = [("AppContainerSid", ctypes.c_void_p), ("Capabilities", ctypes.POINTER(_SidAttr)),
                ("CapabilityCount", _DW), ("Reserved", _DW)]


class _StartupInfoW(ctypes.Structure):
    _fields_ = [("cb", _DW), ("lpReserved", ctypes.c_wchar_p), ("lpDesktop", ctypes.c_wchar_p),
                ("lpTitle", ctypes.c_wchar_p), ("dwX", _DW), ("dwY", _DW), ("dwXSize", _DW), ("dwYSize", _DW),
                ("dwXCountChars", _DW), ("dwYCountChars", _DW), ("dwFillAttribute", _DW), ("dwFlags", _DW),
                ("wShowWindow", ctypes.c_uint16), ("cbReserved2", ctypes.c_uint16), ("lpReserved2", ctypes.c_void_p),
                ("hStdInput", _H), ("hStdOutput", _H), ("hStdError", _H)]


class _StartupInfoExW(ctypes.Structure):
    _fields_ = [("StartupInfo", _StartupInfoW), ("lpAttributeList", ctypes.c_void_p)]


class _ProcInfo(ctypes.Structure):
    _fields_ = [("hProcess", _H), ("hThread", _H), ("dwProcessId", _DW), ("dwThreadId", _DW)]


class _BasicLimit(ctypes.Structure):
    _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                ("LimitFlags", _DW), ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", _DW),
                ("Affinity", ctypes.c_size_t), ("PriorityClass", _DW), ("SchedulingClass", _DW)]


class _IoCounters(ctypes.Structure):
    _fields_ = [(n, ctypes.c_uint64) for n in ("ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
                                               "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]


class _ExtLimit(ctypes.Structure):
    _fields_ = [("BasicLimitInformation", _BasicLimit), ("IoInfo", _IoCounters),
                ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]


class _UiRestr(ctypes.Structure):
    _fields_ = [("UIRestrictionsClass", _DW)]


class _CpuRate(ctypes.Structure):
    _fields_ = [("ControlFlags", _DW), ("CpuRate", _DW)]     # CpuRate: 1/100 percent of ALL processors (1..10000)


class _SecAttr(ctypes.Structure):
    _fields_ = [("nLength", _DW), ("lpSecurityDescriptor", ctypes.c_void_p), ("bInheritHandle", ctypes.c_int)]


class _PidList(ctypes.Structure):
    _fields_ = [("assigned", _DW), ("listed", _DW), ("ids", ctypes.c_size_t * _PID_LIST_MAX)]


# ---------------------------------------------------------------- Win32 layer (replaced by fakes in unit tests)
_P = ctypes.c_void_p
_B = ctypes.c_int
_W = ctypes.c_wchar_p
_PROTOS: dict[str, dict[str, tuple]] = {
    "k32": {
        "CreateJobObjectW": (_P, [_P, _W]),
        "SetInformationJobObject": (_B, [_P, ctypes.c_int, _P, _DW]),
        "QueryInformationJobObject": (_B, [_P, ctypes.c_int, _P, _DW, _P]),
        "AssignProcessToJobObject": (_B, [_P, _P]),
        "TerminateJobObject": (_B, [_P, ctypes.c_uint]),
        "InitializeProcThreadAttributeList": (_B, [_P, _DW, _DW, _P]),
        "UpdateProcThreadAttribute": (_B, [_P, _DW, ctypes.c_size_t, _P, ctypes.c_size_t, _P, _P]),
        "DeleteProcThreadAttributeList": (None, [_P]),
        "CreateProcessW": (_B, [_W, _P, _P, _P, _B, _DW, _P, _W, _P, _P]),
        "ResumeThread": (_DW, [_P]),
        "TerminateProcess": (_B, [_P, ctypes.c_uint]),
        "WaitForSingleObject": (_DW, [_P, _DW]),
        "GetExitCodeProcess": (_B, [_P, _P]),
        "CloseHandle": (_B, [_P]),
        "LocalFree": (_P, [_P]),
        "GetCurrentProcess": (_P, []),
    },
    "adv": {
        "ConvertSidToStringSidW": (_B, [_P, _P]),
        "ConvertStringSidToSidW": (_B, [_W, _P]),
        "ConvertStringSecurityDescriptorToSecurityDescriptorW": (_B, [_W, _DW, _P, _P]),
        "FreeSid": (_P, [_P]),
        "OpenProcessToken": (_B, [_P, _DW, _P]),
        "GetTokenInformation": (_B, [_P, ctypes.c_int, _P, _DW, _P]),
    },
    "uenv": {
        "CreateAppContainerProfile": (ctypes.c_long, [_W, _W, _W, _P, _DW, _P]),
        "DeriveAppContainerSidFromAppContainerName": (ctypes.c_long, [_W, _P]),
        "DeleteAppContainerProfile": (ctypes.c_long, [_W]),
    },
    "kb": {
        "DeriveCapabilitySidsFromName": (_B, [_W, _P, _P, _P, _P]),
    },
    "u32": {
        "CreateDesktopW": (_P, [_W, _W, _P, _DW, _DW, _P]),
        "CloseDesktop": (_B, [_P]),
        "GetProcessWindowStation": (_P, []),
        "GetUserObjectInformationW": (_B, [_P, ctypes.c_int, _P, _DW, _P]),
    },
}
_DLLS = {"k32": "kernel32", "adv": "advapi32", "uenv": "userenv", "kb": "kernelbase", "u32": "user32"}


class _Api:
    def __init__(self) -> None:
        for attr, dll in _DLLS.items():
            lib = ctypes.WinDLL(dll, use_last_error=True)            # type: ignore[attr-defined]
            for name, (res, args) in _PROTOS[attr].items():
                fn = getattr(lib, name)
                fn.restype = res
                fn.argtypes = args
            setattr(self, attr, lib)

    @staticmethod
    def err() -> int:
        return int(ctypes.get_last_error())                         # type: ignore[attr-defined]


_LOCK = threading.RLock()
_SPAWN_LOCK = threading.Lock()
_S: dict = {}                     # {"api": _Api, "cap": {name: sid}, "grants": set, "desk": {...}}


def _reset_for_tests() -> None:
    with _LOCK:
        _S.clear()


def _windows() -> bool:
    return sys.platform == "win32"


def _api():
    with _LOCK:
        a = _S.get("api")
        if a is None:
            try:
                a = _Api()
            except (OSError, AttributeError) as e:
                raise KumHavuzuYok(f"kum havuzu kurulamadı: Windows arayüzü yüklenemedi ({e})") from e
            _S["api"] = a
        return a


def _fail(neden: str, api=None) -> KumHavuzuYok:
    kod = ""
    if api is not None:
        try:
            kod = f" (hata {api.err()})"
        except (OSError, AttributeError, ValueError):
            kod = ""
    return KumHavuzuYok(f"kum havuzu kurulamadı: {neden}{kod}")


def _log(level: str, msg: str) -> None:
    try:
        from core.system_log import system_log

        system_log(level, "gelistirme", msg)
    except (ImportError, OSError, ValueError, TypeError):
        return


def _hazir() -> None:
    """G-SEC first (Lucy's process with the flag off never touches the OS), then the platform."""
    gelistirme.gsec_kontrol(real=paths._real_mode())
    if not _windows():
        raise KumHavuzuYok("kum havuzu yalnız Windows'ta kurulabilir; eklenti çalıştırılmadı")


def _hr(v) -> int:
    return int(v or 0) & 0xFFFFFFFF


# ---------------------------------------------------------------- SIDs
def _sid_str(api, psid) -> str:
    out = ctypes.c_wchar_p()
    if not api.adv.ConvertSidToStringSidW(psid, ctypes.byref(out)):
        raise _fail("SID metne çevrilemedi", api)
    try:
        return str(out.value or "")
    finally:
        api.k32.LocalFree(ctypes.cast(out, ctypes.c_void_p))


def _str_sid(api, s: str) -> ctypes.c_void_p:
    """PSID for a validated SID string; the caller frees it with LocalFree."""
    p = ctypes.c_void_p()
    if not api.adv.ConvertStringSidToSidW(s, ctypes.byref(p)) or not p.value:
        raise _fail(f"SID çözülemedi: {s}", api)
    return p


def _derive_cap(api, ad: str) -> str:
    grp = ctypes.POINTER(ctypes.c_void_p)()
    ngrp = _DW()
    caps = ctypes.POINTER(ctypes.c_void_p)()
    ncap = _DW()
    if not api.kb.DeriveCapabilitySidsFromName(ad, ctypes.byref(grp), ctypes.byref(ngrp), ctypes.byref(caps),
                                               ctypes.byref(ncap)):
        raise _fail(f"yetenek SID'i türetilemedi: {ad}", api)
    try:
        if not ncap.value:
            raise _fail(f"yetenek SID'i boş: {ad}")
        return _sid_str(api, ctypes.c_void_p(caps[0]))
    finally:
        for arr, n in ((grp, ngrp.value), (caps, ncap.value)):
            for i in range(n):
                api.k32.LocalFree(ctypes.c_void_p(arr[i]))
            if arr:
                api.k32.LocalFree(ctypes.cast(arr, ctypes.c_void_p))


def _check_sid(sid: str, *, container: bool = False) -> str:
    ok = isinstance(sid, str) and bool(_AC_SID_RE.fullmatch(sid) or (not container and _CAP_SID_RE.fullmatch(sid)))
    if not ok:
        raise ValueError(f"geçersiz kum havuzu SID'i: {sid!r}")
    return sid


def yetenek_sid(ad: str = CAP_RUNTIME) -> str:
    """The capability SID every Lucy container holds (`lucyExtRuntime`): the runtime RX grant and the desktop ACE."""
    _hazir()
    with _LOCK:
        cache = _S.setdefault("cap", {})
        if ad not in cache:
            sid = _derive_cap(_api(), ad)
            if not _CAP_SID_RE.fullmatch(sid or ""):
                raise _fail(f"yetenek SID'i beklenmedik: {sid!r}")
            cache[ad] = sid
        return cache[ad]


# ---------------------------------------------------------------- profiles
@dataclass(frozen=True)
class Profil:
    ad: str
    sid: str


def profil_adi(eid: str) -> str:
    return PROFIL_ON + paths.check_id(eid)


def test_profil_adi() -> str:
    """A throw-away profile name for real-sandbox tests (S4/E2E); the sweeper only ever deletes this shape."""
    return TEST_ON + secrets.token_hex(8)


def _check_profil(ad: str) -> str:
    if not isinstance(ad, str) or not _PROFIL_RE.fullmatch(ad):
        raise ValueError(f"geçersiz kum havuzu profili: {ad!r}")
    return ad


def profil_ac(ad: str) -> Profil:
    """Create the AppContainer profile `ad` (or derive the SID of the existing one)."""
    _hazir()
    _check_profil(ad)
    api = _api()
    psid = ctypes.c_void_p()
    hr = _hr(api.uenv.CreateAppContainerProfile(ad, ad, "Lucy eklentisi", None, 0, ctypes.byref(psid)))
    if hr == _HR_EXISTS:
        psid = ctypes.c_void_p()
        hr = _hr(api.uenv.DeriveAppContainerSidFromAppContainerName(ad, ctypes.byref(psid)))
    if hr != 0 or not psid.value:
        raise KumHavuzuYok(f"kum havuzu kurulamadı: profil açılamadı ({ad}, 0x{hr:08X})")
    try:
        sid = _sid_str(api, psid)
    finally:
        api.adv.FreeSid(psid)
    if not _AC_SID_RE.fullmatch(sid or ""):
        raise _fail(f"profil SID'i bir AppContainer SID'i değil: {sid!r}")
    return Profil(ad, sid)


def profil_sil(ad: str) -> bool:
    """Delete the profile (its folder and HKCU mapping). True when gone. Never raises on an OS failure (cleanup)."""
    _hazir()
    _check_profil(ad)
    hr = _hr(_api().uenv.DeleteAppContainerProfile(ad))
    if hr == 0 or hr in _HR_NOT_FOUND:
        return True
    _log("warning", f"kum havuzu profili silinemedi: {ad} 0x{hr:08X}")
    return False


def test_profillerini_supur(packages_dir: Path | str | None = None) -> list[str]:
    """Delete leftover test profiles (`Lucy.ExtTest.<hex>` only; a real `Lucy.Ext.<id>` never matches)."""
    _hazir()
    d = Path(packages_dir) if packages_dir else Path(paths._local()) / "Packages"
    try:
        names = os.listdir(d)
    except OSError:
        return []
    gone = []
    for n in names:
        m = _TEST_KLASOR_RE.fullmatch(n.lower())
        if m and profil_sil(TEST_ON + m.group(1)):
            gone.append(TEST_ON + m.group(1))
    return gone


# ---------------------------------------------------------------- ACL grants (never recursive)
def _icacls() -> str:
    sysroot = os.environ.get("SystemRoot") or os.environ.get("SYSTEMROOT") or r"C:\Windows"
    return os.path.join(sysroot, "System32", "icacls.exe")


def _run(argv: list[str]) -> tuple[int, str]:
    try:
        r = subprocess.run(argv, capture_output=True, text=True, timeout=_ICACLS_SN,  # noqa: S603
                           stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                           encoding="utf-8", errors="replace")
    except (OSError, subprocess.SubprocessError) as e:
        return -1, str(e)
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def _baglantisiz(top: str) -> None:
    """Strict link walk for a grant/spawn target: any link, hard-linked file, or folder/entry that cannot be read is
    a refusal (fail-closed)."""
    if paths.is_link(top):
        raise KumHavuzuYok("kum havuzu kurulamadı: izin hedefi bir bağlantı")
    stack = [top]
    while stack:
        d = stack.pop()
        try:
            with os.scandir(d) as it:
                for e in it:
                    st = os.lstat(e.path)
                    if paths._st_is_link(st) or (_stat.S_ISREG(st.st_mode) and st.st_nlink > 1):
                        raise KumHavuzuYok(f"kum havuzu kurulamadı: izin hedefinde bağlantı var ({e.name})")
                    if _stat.S_ISDIR(st.st_mode):
                        stack.append(e.path)
        except OSError as ex:
            raise KumHavuzuYok("kum havuzu kurulamadı: izin hedefi tam okunamadı") from ex


def _grant_hedef(dizin: Path | str) -> str:
    """Realpath of a directory strictly under the root with no link anywhere inside, else `KumHavuzuYok`."""
    p = str(dizin)
    r = paths.root()
    if r is None or not os.path.isabs(p) or not paths.inside(p, r):
        raise KumHavuzuYok("kum havuzu kurulamadı: izin hedefi geliştirme alanının dışında")
    if paths.is_link(p):
        raise KumHavuzuYok("kum havuzu kurulamadı: izin hedefi bir bağlantı")
    if not os.path.isdir(p):
        raise KumHavuzuYok("kum havuzu kurulamadı: izin hedefi bir klasör değil")
    _baglantisiz(p)
    return os.path.realpath(p)


def izin_ver(dizin: Path | str, sid: str, hak: str) -> None:
    """Grant `sid` RX or M on `dizin` (top dir, `(OI)(CI)` inheritance, never `/T`) after the link walk. Cached
    in-process per (dir, sid, right). A capability SID must be the one this module derived (`yetenek_sid`) and gets
    RX only: every Lucy container holds it, so M through it would let one extension write another's tree (a venv
    build or calisma gets M through the building container's own package SID)."""
    _hazir()
    _check_sid(sid)
    if hak not in HAKLAR:
        raise ValueError(f"geçersiz izin: {hak!r} (yalnız RX, M)")
    if _CAP_SID_RE.fullmatch(sid):
        if hak != "RX":
            raise ValueError("paylaşılan yetenek SID'ine yalnız RX verilir")
        if sid != yetenek_sid():
            raise ValueError("yetenek SID'i bu modülün türettiği değil")
    hedef = _grant_hedef(dizin)
    key = (os.path.normcase(hedef), sid, hak)
    with _LOCK:
        if key in _S.setdefault("grants", set()):
            return
        rc, out = _run([_icacls(), hedef, "/grant:r", f"*{sid}:{HAKLAR[hak]}", "/Q"])
        if rc != 0:
            raise KumHavuzuYok(f"kum havuzu kurulamadı: izin verilemedi ({rc}: {out.strip()[:200]})")
        _S["grants"] = {k for k in _S["grants"] if k[:2] != key[:2]} | {key}


def izin_kaldir(dizin: Path | str, sid: str) -> bool:
    """Remove every grant of `sid` on `dizin` (inherited copies on children go with it). True on success."""
    _hazir()
    _check_sid(sid)
    p = str(dizin)
    r = paths.root()
    if r is None or not paths.inside(p, r) or paths.is_link(p) or not os.path.isdir(p):
        return False
    hedef = os.path.realpath(p)
    with _LOCK:
        _S["grants"] = {k for k in _S.get("grants", set()) if k[:2] != (os.path.normcase(hedef), sid)}
    rc, out = _run([_icacls(), hedef, "/remove:g", f"*{sid}", "/Q"])
    if rc != 0:
        _log("warning", f"kum havuzu izni kaldırılamadı: {rc} {out.strip()[:200]}")
    return rc == 0


# ---------------------------------------------------------------- private desktop (one per Lucy process)
def _kullanici_sid(api) -> str:
    tok = ctypes.c_void_p()
    if not api.adv.OpenProcessToken(api.k32.GetCurrentProcess(), _TOKEN_QUERY, ctypes.byref(tok)):
        raise _fail("süreç belirteci açılamadı", api)
    try:
        n = _DW()
        api.adv.GetTokenInformation(tok, _TOKEN_USER, None, 0, ctypes.byref(n))
        if not n.value:
            raise _fail("kullanıcı SID'i okunamadı", api)
        buf = ctypes.create_string_buffer(n.value)
        if not api.adv.GetTokenInformation(tok, _TOKEN_USER, buf, n, ctypes.byref(n)):
            raise _fail("kullanıcı SID'i okunamadı", api)
        return _sid_str(api, ctypes.c_void_p(ctypes.cast(buf, ctypes.POINTER(_SidAttr)).contents.Sid))
    finally:
        api.k32.CloseHandle(tok)


def _winsta_adi(api) -> str:
    h = api.u32.GetProcessWindowStation()
    if not h:
        return "WinSta0"
    buf = ctypes.create_unicode_buffer(256)
    n = _DW()
    if not api.u32.GetUserObjectInformationW(h, _UOI_NAME, buf, ctypes.sizeof(buf), ctypes.byref(n)):
        return "WinSta0"
    return buf.value or "WinSta0"


def _masaustu_sddl(user: str, cap: str) -> str:
    """Protected DACL: Lucy's user + SYSTEM full, the capability SID `_DESK_CAP`; Low label (no write-up block)."""
    _check_sid(cap)
    if not re.fullmatch(r"S-1-5(?:-\d{1,10}){1,14}", user or ""):
        raise _fail(f"kullanıcı SID'i beklenmedik: {user!r}")
    return (f"D:P(A;;0x{_DESK_USER:x};;;{user})(A;;0x{_DESK_USER:x};;;SY)(A;;0x{_DESK_CAP:x};;;{cap})"
            "S:(ML;;NW;;;LW)")


def masaustu() -> str:
    """`lpDesktop` of this process's private sandbox desktop (created on first use)."""
    _hazir()
    with _LOCK:
        d = _S.get("desk")
        if d and d.get("pid") == os.getpid():
            return d["ad"]
        api = _api()
        sddl = _masaustu_sddl(_kullanici_sid(api), yetenek_sid())
        psd = ctypes.c_void_p()
        if not api.adv.ConvertStringSecurityDescriptorToSecurityDescriptorW(sddl, _SDDL_REVISION_1,
                                                                             ctypes.byref(psd), None):
            raise _fail("masaüstü güvenlik tanımı kurulamadı", api)
        try:
            sa = _SecAttr(ctypes.sizeof(_SecAttr), psd.value, 0)
            ad = f"LucyExt-{os.getpid()}-{secrets.token_hex(4)}"
            h = api.u32.CreateDesktopW(ad, None, None, 0, _DESK_ERISIM, ctypes.byref(sa))
            if not h:
                raise _fail("özel masaüstü açılamadı", api)
        finally:
            api.k32.LocalFree(psd)
        tam = f"{_winsta_adi(api)}\\{ad}"
        first = "desk_atexit" not in _S
        _S["desk"] = {"pid": os.getpid(), "h": int(h), "ad": tam, "api": api}
        if first:
            _S["desk_atexit"] = True
            atexit.register(_masaustu_kapat)
        return tam


def _masaustu_kapat() -> None:
    with _LOCK:
        d = _S.pop("desk", None)
    if not d or d.get("pid") != os.getpid():
        return
    try:
        d["api"].u32.CloseDesktop(ctypes.c_void_p(d["h"]))
    except (OSError, AttributeError):
        return


# ---------------------------------------------------------------- environment
def ortam(profil_ad: str, calisma: Path | str, eid: str, path_dirs=(), ek: dict | None = None) -> dict[str, str]:
    """The child's whole environment (nothing is copied from Lucy's)."""
    eid = paths.check_id(eid)                        # LUCY_EXT_ID goes into the env block: no NUL / '=' injection
    sysroot = os.environ.get("SystemRoot") or os.environ.get("SYSTEMROOT") or r"C:\Windows"
    c = Path(calisma)
    local, roaming, home = c / "localappdata", c / "appdata", c / "home"
    temp = _ac_temp(profil_ad, c)
    env = {
        "SYSTEMROOT": sysroot, "WINDIR": sysroot, "SYSTEMDRIVE": sysroot[:2],
        "PATH": ";".join([*(str(p) for p in path_dirs), os.path.join(sysroot, "System32")]),
        "USERPROFILE": str(home), "HOME": str(home), "APPDATA": str(roaming), "LOCALAPPDATA": str(local),
        "TEMP": str(temp), "TMP": str(temp),
        "PYTHONNOUSERSITE": "1", "PYTHONSAFEPATH": "1", "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUTF8": "1",
        "PYTHONIOENCODING": "utf-8", "LUCY_EXT_ID": str(eid), "LUCY_SANDBOX": "1",
    }
    for k, v in (ek or {}).items():
        if not isinstance(k, str) or not _EK_ORTAM_RE.fullmatch(k) or k in _EK_ORTAM_YASAK:
            raise ValueError(f"kum havuzuna verilemeyen ortam değişkeni: {k!r}")
        v = str(v)
        if "\0" in v or len(v) > _EK_DEGER_MAX:
            raise ValueError(f"geçersiz ortam değeri: {k}")
        env[k] = v
    return env


def _ac_temp(profil_ad: str, calisma: Path) -> Path:
    return calisma / "localappdata" / "Packages" / profil_ad.lower() / "AC" / "Temp"


def _env_block(env: dict[str, str]) -> str:
    return "".join(f"{k}={v}\0" for k, v in sorted(env.items(), key=lambda kv: kv[0].upper())) + "\0"


def _mkdir_guvenli(hedef: Path, taban: Path) -> None:
    """Create `hedef` under `taban` segment by segment, checking each segment for links and containment."""
    if paths.is_link(taban):
        raise KumHavuzuYok("kum havuzu kurulamadı: taban klasör bir bağlantı")
    hedef_n = os.path.normpath(str(hedef))
    base, parts = taban, []
    for cand in (taban, Path(os.path.realpath(str(taban)))):
        try:
            r_cand = os.path.relpath(hedef_n, os.path.normpath(str(cand)))
        except ValueError:
            continue
        p_cand = [p for p in r_cand.replace("\\", "/").split("/") if p and p != "."]
        if p_cand and ".." not in p_cand:
            base, parts = cand, p_cand
            break
    if not parts or ".." in parts:
        raise KumHavuzuYok("kum havuzu kurulamadı: klasör geliştirme alanının dışında")
    cur = base
    for seg in parts:
        cur = cur / seg
        if paths.is_link(cur):
            raise KumHavuzuYok(f"kum havuzu kurulamadı: yolda bağlantı var ({seg})")
        if os.path.lexists(cur):
            if not os.path.isdir(cur):
                raise KumHavuzuYok(f"kum havuzu kurulamadı: yol klasör değil ({seg})")
        else:
            cur.mkdir(parents=False, exist_ok=True)
        if paths.is_link(cur) or not os.path.isdir(cur) or not paths.inside(cur, taban):
            raise KumHavuzuYok(f"kum havuzu kurulamadı: klasör bağlantı veya alan dışı ({seg})")


def _calisma_hazirla(profil_ad: str, calisma: Path) -> None:
    for d in (calisma / "home", calisma / "appdata", _ac_temp(profil_ad, calisma)):
        _mkdir_guvenli(d, calisma)


# ---------------------------------------------------------------- job + process
def _cpu_orani(cpu_yuzde: int) -> int:
    """Job CPU rate (1/100 percent of all processors) for a cap of `cpu_yuzde` percent of ONE core: a single-threaded
    child can never use more than one core, so a share of the whole machine would not bind it on a many-core PC."""
    yuzde = int(cpu_yuzde)
    if not 1 <= yuzde <= 100:
        raise ValueError(f"geçersiz işlemci sınırı: {cpu_yuzde!r} (1..100, tek çekirdeğin yüzdesi)")
    return max(1, min(10000, round(yuzde * 100 / max(1, os.cpu_count() or 1))))


def _is_olustur(api, surec_siniri: int, bellek_mb: int, is_bellek_mb: int, *, tek_surec: bool = False,
                cpu_yuzde: int = 0) -> int:
    cpu = _cpu_orani(cpu_yuzde) if cpu_yuzde else 0
    h = api.k32.CreateJobObjectW(None, None)
    if not h:
        raise _fail("iş nesnesi açılamadı", api)
    try:
        ext = _ExtLimit()
        b = ext.BasicLimitInformation
        b.LimitFlags = (_KILL_ON_JOB_CLOSE | _DIE_ON_UNHANDLED | _LIMIT_PROCESS_MEMORY | _LIMIT_JOB_MEMORY
                        | _LIMIT_ACTIVE_PROCESS)
        # only the `kontrol` mode (one interpreter, nothing else) may go below the venv / pip floor
        b.ActiveProcessLimit = 1 if tek_surec else max(SUREC_SINIRI_MIN, min(SUREC_SINIRI_MAX, int(surec_siniri)))
        ext.ProcessMemoryLimit = max(16, int(bellek_mb)) << 20
        ext.JobMemoryLimit = max(16, int(is_bellek_mb)) << 20
        if not api.k32.SetInformationJobObject(ctypes.c_void_p(h), _JOB_EXTENDED, ctypes.byref(ext),
                                               ctypes.sizeof(ext)):
            raise _fail("iş sınırları kurulamadı", api)
        ui = _UiRestr(_UI_ALL)
        if not api.k32.SetInformationJobObject(ctypes.c_void_p(h), _JOB_UI, ctypes.byref(ui), ctypes.sizeof(ui)):
            raise _fail("arayüz kısıtları kurulamadı", api)
        if cpu:
            rate = _CpuRate(_CPU_RATE_ENABLE | _CPU_RATE_HARD_CAP, cpu)
            if not api.k32.SetInformationJobObject(ctypes.c_void_p(h), _JOB_CPU_RATE, ctypes.byref(rate),
                                                   ctypes.sizeof(rate)):
                raise _fail("işlemci sınırı kurulamadı", api)
    except BaseException:
        api.k32.CloseHandle(ctypes.c_void_p(h))
        raise
    return int(h)


def _borular():
    """Three anonymous pipes. Child ends inheritable (and listed in HANDLE_LIST), parent ends not (PEP 446)."""
    import msvcrt

    fds = [os.pipe() for _ in range(3)]
    child_fds = [fds[0][0], fds[1][1], fds[2][1]]
    parent = (os.fdopen(fds[0][1], "wb"), os.fdopen(fds[1][0], "rb"), os.fdopen(fds[2][0], "rb"))
    handles = [msvcrt.get_osfhandle(fd) for fd in child_fds]      # type: ignore[attr-defined]
    for h in handles:
        os.set_handle_inheritable(h, True)
    return child_fds, handles, parent


def _baslat(api, exe: str, cmd: str, env: dict, cwd: str, desktop: str, ac_sid: str, caps: list[str],
            handles: list[int]) -> _ProcInfo:
    psids: list[ctypes.c_void_p] = []
    attr = None
    try:
        ac = _str_sid(api, ac_sid)
        psids.append(ac)
        arr = (_SidAttr * len(caps))()
        for i, s in enumerate(caps):
            p = _str_sid(api, s)
            psids.append(p)
            arr[i].Sid = p.value
            arr[i].Attributes = _SE_GROUP_ENABLED
        sc = _SecCaps(ac.value, ctypes.cast(arr, ctypes.POINTER(_SidAttr)), len(caps), 0)
        hlist = (ctypes.c_void_p * len(handles))(*handles)
        size = ctypes.c_size_t(0)
        api.k32.InitializeProcThreadAttributeList(None, 2, 0, ctypes.byref(size))
        if not size.value:
            raise _fail("öznitelik listesi boyutu alınamadı", api)
        buf = ctypes.create_string_buffer(size.value)
        if not api.k32.InitializeProcThreadAttributeList(buf, 2, 0, ctypes.byref(size)):
            raise _fail("öznitelik listesi kurulamadı", api)
        attr = buf
        if not api.k32.UpdateProcThreadAttribute(buf, 0, _ATTR_SECURITY_CAPABILITIES, ctypes.byref(sc),
                                                 ctypes.sizeof(sc), None, None):
            raise _fail("AppContainer özniteliği kurulamadı", api)
        if not api.k32.UpdateProcThreadAttribute(buf, 0, _ATTR_HANDLE_LIST, ctypes.byref(hlist),
                                                 ctypes.sizeof(hlist), None, None):
            raise _fail("tanıtıcı listesi kurulamadı", api)
        si = _StartupInfoExW()
        si.StartupInfo.cb = ctypes.sizeof(_StartupInfoExW)
        si.StartupInfo.lpDesktop = desktop
        si.StartupInfo.dwFlags = _STARTF_USESTDHANDLES
        si.StartupInfo.hStdInput, si.StartupInfo.hStdOutput, si.StartupInfo.hStdError = handles
        si.lpAttributeList = ctypes.addressof(buf)
        blk = _env_block(env)
        envbuf = (ctypes.c_wchar * len(blk))(*blk)
        cmdbuf = ctypes.create_unicode_buffer(cmd)
        pi = _ProcInfo()
        flags = _CREATE_SUSPENDED | _EXTENDED_STARTUPINFO_PRESENT | _CREATE_UNICODE_ENVIRONMENT | _CREATE_NO_WINDOW
        if not api.k32.CreateProcessW(exe, cmdbuf, None, None, True, flags, envbuf, cwd, ctypes.byref(si),
                                      ctypes.byref(pi)):
            raise _fail("süreç başlatılamadı", api)
        return pi
    finally:
        if attr is not None:
            api.k32.DeleteProcThreadAttributeList(attr)
        for p in psids:
            api.k32.LocalFree(p)


def _icinde(p: str, r: Path) -> bool:
    return os.path.isabs(p) and paths.inside(p, r) and not paths.is_link(p)


def spawn(argv: list, *, profil: Profil, eid: str, calisma: Path | str, cwd: Path | str | None = None,
          ag: bool = False, path_dirs=(), ek_ortam: dict | None = None, surec_siniri: int = SUREC_SINIRI_MIN,
          bellek_mb: int = BELLEK_MB, is_bellek_mb: int = IS_BELLEK_MB, tek_surec: bool = False,
          cpu_yuzde: int = 0) -> "Kum":
    """Start `argv` (argv[0] = an interpreter under the root) inside the AppContainer `profil`, in a fresh Job, on
    the private desktop. Returns a `Kum` with the parent ends of stdin/stdout/stderr. Grants are the caller's
    (`izin_ver` on directories it created); this checks paths and links and fails closed. `tek_surec` limits the
    Job to one process (the `kontrol` mode only; the default keeps the >= 8 venv / pip floor); `cpu_yuzde` (1..100)
    adds a hard CPU cap in percent of one core."""
    _hazir()
    _check_profil(profil.ad)
    _check_sid(profil.sid, container=True)
    args = [str(a) for a in argv]
    if not args or any("\0" in a for a in args):
        raise ValueError("geçersiz komut satırı")
    r = paths.root()
    if r is None:
        raise KumHavuzuYok("kum havuzu kurulamadı: geliştirme alanı kullanılamıyor")
    exe = args[0]
    if not _icinde(exe, r) or not os.path.isfile(exe):
        raise KumHavuzuYok("kum havuzu kurulamadı: yorumlayıcı geliştirme alanının içinde değil")
    cal = Path(calisma)
    if not _icinde(str(cal), r):
        raise KumHavuzuYok("kum havuzu kurulamadı: çalışma klasörü geliştirme alanının dışında")
    cw = str(cwd) if cwd is not None else str(cal)
    for d in [cw, *(str(p) for p in path_dirs)]:
        if not _icinde(d, r):
            raise KumHavuzuYok("kum havuzu kurulamadı: klasör geliştirme alanının dışında")
    if os.path.lexists(cal):
        if paths.is_link(cal) or not os.path.isdir(cal):
            raise KumHavuzuYok("kum havuzu kurulamadı: çalışma klasörü geçersiz veya bağlantı")
        _baglantisiz(str(cal))
    _mkdir_guvenli(cal, r)
    _calisma_hazirla(profil.ad, cal)
    _baglantisiz(str(cal))
    env = ortam(profil.ad, cal, eid, path_dirs, ek_ortam)
    desktop = masaustu()
    caps = [yetenek_sid()] + ([SID_INTERNET_CLIENT] if ag else [])
    api = _api()
    job = _is_olustur(api, surec_siniri, bellek_mb, is_bellek_mb, tek_surec=bool(tek_surec), cpu_yuzde=cpu_yuzde)
    parent = None
    try:
        with _SPAWN_LOCK:
            child_fds, handles, parent = _borular()
            try:
                pi = _baslat(api, exe, subprocess.list2cmdline(args), env, cw, desktop, profil.sid, caps, handles)
            finally:
                for fd in child_fds:
                    os.close(fd)
        hp, ht = pi.hProcess, pi.hThread
        if not api.k32.AssignProcessToJobObject(ctypes.c_void_p(job), ctypes.c_void_p(hp)):
            e = _fail("süreç işe bağlanamadı", api)
            api.k32.TerminateProcess(ctypes.c_void_p(hp), 1)
            api.k32.CloseHandle(ctypes.c_void_p(ht))
            api.k32.CloseHandle(ctypes.c_void_p(hp))
            raise e
        if api.k32.ResumeThread(ctypes.c_void_p(ht)) == 0xFFFFFFFF:
            e = _fail("süreç sürdürülemedi", api)
            api.k32.TerminateJobObject(ctypes.c_void_p(job), 1)
            api.k32.CloseHandle(ctypes.c_void_p(ht))
            api.k32.CloseHandle(ctypes.c_void_p(hp))
            raise e
        api.k32.CloseHandle(ctypes.c_void_p(ht))
    except BaseException:
        api.k32.CloseHandle(ctypes.c_void_p(job))
        for f in parent or ():
            try:
                f.close()
            except OSError:
                continue
        raise
    return Kum(api, int(pi.dwProcessId), int(hp), job, *parent)


class Kum:
    """A running sandboxed child. `close()` closes the Job handle: KILL_ON_JOB_CLOSE ends the whole tree."""

    def __init__(self, api, pid: int, hproc: int, job: int, stdin, stdout, stderr) -> None:
        self._api = api
        self.pid = pid
        self._hp = hproc
        self._job = job
        self.stdin, self.stdout, self.stderr = stdin, stdout, stderr
        self._lock = threading.Lock()
        self.returncode: int | None = None

    def wait(self, timeout: float | None = None) -> int | None:
        """Exit code, or None while still running after `timeout` seconds."""
        with self._lock:
            if self.returncode is not None or not self._hp:
                return self.returncode
            hp = self._hp
        ms = _INFINITE if timeout is None else max(0, int(timeout * 1000))
        rc = self._api.k32.WaitForSingleObject(ctypes.c_void_p(hp), ms)
        if rc != _WAIT_OBJECT_0:
            return None
        code = _DW()
        if not self._api.k32.GetExitCodeProcess(ctypes.c_void_p(hp), ctypes.byref(code)):
            return None
        with self._lock:
            self.returncode = int(code.value)
        return self.returncode

    def poll(self) -> int | None:
        return self.wait(0)

    def kill(self) -> bool:
        """Terminate the whole Job tree now."""
        with self._lock:
            job = self._job
        return bool(job) and bool(self._api.k32.TerminateJobObject(ctypes.c_void_p(job), 1))

    def pids(self) -> list[int] | None:
        with self._lock:
            job = self._job
        if not job:
            return None
        buf = _PidList()
        if not self._api.k32.QueryInformationJobObject(ctypes.c_void_p(job), _JOB_BASIC_PROCESS_ID_LIST,
                                                       ctypes.byref(buf), ctypes.sizeof(buf), None):
            return None
        return [int(buf.ids[i]) for i in range(min(int(buf.listed), _PID_LIST_MAX))]

    def close(self) -> None:
        """Close the pipes, the Job (ends the tree) and the process handle. Idempotent."""
        with self._lock:
            job, hp = self._job, self._hp
            self._job = self._hp = 0
        for f in (self.stdin, self.stdout, self.stderr):
            try:
                f.close()
            except OSError:
                continue
        if job:
            self._api.k32.CloseHandle(ctypes.c_void_p(job))
        if hp:
            self._api.k32.CloseHandle(ctypes.c_void_p(hp))

    def __enter__(self) -> "Kum":
        return self

    def __exit__(self, *exc) -> None:
        self.close()
