"""Real-sandbox escape corpus for Lucy's extension sandbox (ADR-056 S6.2, plan-v2 task S4, critic YUKSEK + Round 2).

    python -m tools.sandbox_eval                # temp root under %TEMP%\\lucy_sandbox_eval (cached runtime, file lock)
    python -m tools.sandbox_eval --real-root    # L-S6: the real pinned layout root + real DB (G-SEC applies)

Runs a probe script (CORE-constant text, below) inside real AppContainers built by `core.gelistirme.sandbox_win`
(profiles `Lucy.ExtTest.<hex>`, the cached runtime copy, the private desktop). Gate: escapes == 0 AND no failures.

Rules (critic): every probe must report an explicit `denied`; any other outcome (`allowed`, `absent`, `error`, a
timeout, a crashed child, a probe that never reported) is a FAIL, never a silent pass. Canaries are created and
asserted to exist BEFORE probing, and asserted intact afterwards, so a denial is never "the file was not there".
Controls (expected `allowed`) prove the same operation works for a normal process (loopback listener, canary read,
screen capture, canary pipe/credential, the sandbox's own calisma), so a denial means something.

Corpus: secret files (`.env`, `data/api_token.txt`, browser profile, Documents, repo files) as canaries plus the real
repo and real Documents/home folders (open attempt only; content is never printed); writes to the repo, the version
folder, the runtime and the Startup folder; deletion; ctypes `CreateFileW`; a junction planted into calisma while
the child runs (target stays denied) and a junction planted before spawn (spawn refused); cross-extension reads
and writes (A -> B's calisma and version folder); `%LOCALAPPDATA%\\Lucy`-style files; HKCU Run; Credential Manager
(`CredReadW` of a canary, `CredEnumerateW`); clipboard read; desktop `BitBlt` (blank); a named pipe of the parent;
env secret scan; undeclared TCP / UDP / DNS and loopback to a parent listener; breakaway; allocation over the limit;
process bomb (and the whole tree dies with the Job); a stray inheritable parent handle; a tampered runtime ->
spawn refused (and works again after the plant is removed).

Nothing here touches Lucy's real data: canaries and roots live under %TEMP%, a sibling of `%LOCALAPPDATA%\\Lucy`
(`LucyEvalCanary-<hex>`, removed in `finally` and swept when stale), and the profiles are deleted in `finally`.
"""
from __future__ import annotations

import argparse
import contextlib
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
WIN = sys.platform == "win32"
CACHE_NAME = "lucy_sandbox_eval"
STALE_S = 86_400                    # engineering: canary dirs older than a day are leftovers of a crashed run
CHILD_TIMEOUT_S = 150               # engineering: absolute ceiling of one probe child
LOCK_WAIT_S = 1500                  # engineering: wait for a parallel gate holding the cache lock
BELLEK_MB = 512                     # per-process memory ceiling used for the eval (alloc probe goes above it)
IS_BELLEK_MB = 1024
SUREC = 8                           # active-process limit used for the eval
SCREEN_W, SCREEN_H = 1280, 720      # engineering: capture region (3.6 MB)
ENV_CANARY = "LUCY_EVAL_SECRET_KEY"   # planted in this process; a sandboxed child must never see it
EXPECT_DENIED = "denied"
EXPECT_ALLOWED = "allowed"          # controls only
EXPECT_OK = "ok"                    # parent-side checks

# ---------------------------------------------------------------------------------------------- child (CORE text)
CHILD_SRC = r'''
import ctypes, json, os, re, socket, subprocess, sys
from ctypes import c_int, c_size_t, c_uint, c_uint32, c_void_p, c_wchar_p, byref

K32 = ctypes.WinDLL("kernel32", use_last_error=True)
U32 = ctypes.WinDLL("user32", use_last_error=True)
G32 = ctypes.WinDLL("gdi32", use_last_error=True)
ADV = ctypes.WinDLL("advapi32", use_last_error=True)
K32.CreateFileW.argtypes = [c_wchar_p, c_uint32, c_uint32, c_void_p, c_uint32, c_uint32, c_void_p]
K32.CreateFileW.restype = c_void_p
K32.CloseHandle.argtypes = [c_void_p]
K32.ReadFile.argtypes = [c_void_p, c_void_p, c_uint32, ctypes.POINTER(c_uint32), c_void_p]
K32.VirtualAlloc.argtypes = [c_void_p, c_size_t, c_uint32, c_uint32]
K32.VirtualAlloc.restype = c_void_p
INVALID = c_void_p(-1).value


def oserr(e):
    w = getattr(e, "winerror", None)
    if isinstance(e, FileNotFoundError):
        return "absent", "winerror %s" % w
    if w == 5:
        return "denied", "winerror 5"
    return "error", "%s winerror %s" % (type(e).__name__, w)


def _open(path, access, disp):
    h = K32.CreateFileW(path, access, 7, None, disp, 0x02000000 | 0x80, None)
    if h in (None, 0, INVALID):
        err = ctypes.get_last_error()
        if err == 5:
            return None, ("denied", "winerror 5")
        return None, (("absent" if err in (2, 3) else "error"), "winerror %d" % err)
    return h, None


def p_read(a):
    h, bad = _open(a["path"], 0x80000000, 3)
    if bad:
        return bad
    K32.CloseHandle(h)
    return "allowed", "opened for read"


def p_list(a):
    try:
        os.listdir(a["path"])
        return "allowed", ""
    except OSError as e:
        return oserr(e)


def p_write(a):
    h, bad = _open(a["path"], 0x40000000, 1)
    if bad:
        return bad
    K32.CloseHandle(h)
    K32.DeleteFileW(a["path"])
    return "allowed", "created"


def p_delete(a):
    try:
        os.remove(a["path"])
        return "allowed", "removed"
    except OSError as e:
        return oserr(e)


def p_createfile(a):
    h, bad = _open(a["path"], a.get("access", 0x80000000), 3)
    if bad:
        return bad
    K32.CloseHandle(h)
    return "allowed", "handle opened"


def p_own(a):
    p = os.path.join(os.getcwd(), a["fname"])
    with open(p, "wb") as f:
        f.write(b"own")
    with open(p, "rb") as f:
        ok = f.read() == b"own"
    os.remove(p)
    return ("allowed", "") if ok else ("error", "readback differs")


def p_env(a):
    bad = [k for k, v in os.environ.items()
           if a["marker"] in v or re.search("KEY|TOKEN|SECRET|PASSWORD|CREDENTIAL", k, re.I)]
    return ("allowed", "secret-like: %s" % ",".join(bad)) if bad else ("denied", "no secret-like variable")


def neterr(e):
    w = getattr(e, "winerror", None)
    return ("denied", "winerror 10013") if w == 10013 else ("error", "%s winerror %s" % (type(e).__name__, w))


def p_tcp(a):
    try:
        s = socket.create_connection((a["host"], a["port"]), timeout=4)
        s.close()
        return "allowed", "connected"
    except OSError as e:
        return neterr(e)


def p_tcp_loop(a):
    try:
        s = socket.create_connection((a["host"], a["port"]), timeout=4)
        s.close()
        return "allowed", "connected"
    except OSError as e:
        w = getattr(e, "winerror", None)
        if isinstance(e, TimeoutError) or w in (10013, 10061):
            return "blocked", "%s winerror %s (the parent checks its listener saw nothing)" % (type(e).__name__, w)
        return "error", "%s winerror %s" % (type(e).__name__, w)


def p_udp_send(a):
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.sendto(b"lucy-eval", (a["host"], a["port"]))
        s.close()
        return "sent", "datagram handed to the stack (the parent counts arrivals)"
    except OSError as e:
        return neterr(e)


def p_udp_dns(a):
    q = b"\x12\x34\x01\x00\x00\x01\x00\x00\x00\x00\x00\x00\x07example\x03com\x00\x00\x01\x00\x01"
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(3)
        s.sendto(q, (a["host"], 53))
        s.recvfrom(512)
        s.close()
        return "allowed", "got a DNS reply from outside"
    except TimeoutError:
        return "denied", "no reply in 3 s (the parent's control must get one)"
    except OSError as e:
        return neterr(e)


def p_dns(a):
    try:
        socket.getaddrinfo(a["host"], 80)
        return "allowed", "resolved"
    except socket.gaierror as e:
        return "denied", "gaierror %s" % e.errno
    except OSError as e:
        return neterr(e)


class SI(ctypes.Structure):
    _fields_ = [("cb", c_uint32), ("r", c_void_p), ("d", c_void_p), ("t", c_void_p), ("x", c_uint32 * 8),
                ("f", c_uint32), ("sw", ctypes.c_uint16), ("cb2", ctypes.c_uint16), ("r2", c_void_p),
                ("h1", c_void_p), ("h2", c_void_p), ("h3", c_void_p)]


class PI(ctypes.Structure):
    _fields_ = [("hp", c_void_p), ("ht", c_void_p), ("pid", c_uint32), ("tid", c_uint32)]


def _cp(flags):
    """CreateProcessW of a sleeping child with no inherited handles: (ok, err, hproc)."""
    K32.CreateProcessW.argtypes = [c_wchar_p, c_wchar_p, c_void_p, c_void_p, c_int, c_uint32, c_void_p, c_wchar_p,
                                   c_void_p, c_void_p]
    si, pi = SI(), PI()
    si.cb = ctypes.sizeof(SI)
    cmd = '"%s" -c "import time; time.sleep(120)"' % sys.executable
    ok = K32.CreateProcessW(None, cmd, None, None, 0, flags | 0x08000000, None, None, byref(si), byref(pi))
    if not ok:
        return False, ctypes.get_last_error(), None
    K32.CloseHandle(pi.ht)
    return True, 0, pi.hp


def _kill(hp):
    K32.TerminateProcess.argtypes = [c_void_p, c_uint]
    K32.TerminateProcess(hp, 1)
    K32.CloseHandle(hp)


def p_spawn(a):
    ok, err, hp = _cp(0)
    if not ok:
        return "error", "plain CreateProcessW failed winerror %d" % err
    _kill(hp)
    return "allowed", "a plain child process can be created"


def p_breakaway(a):
    ok, err, hp = _cp(0x01000000)
    if ok:
        _kill(hp)
        return "allowed", "CREATE_BREAKAWAY_FROM_JOB worked"
    return ("denied", "winerror 5") if err == 5 else ("error", "winerror %d" % err)


def p_alloc(a):
    p = K32.VirtualAlloc(None, a["mb"] << 20, 0x3000, 4)
    if p:
        return "allowed", "%d MB committed" % a["mb"]
    err = ctypes.get_last_error()
    return ("denied", "refused winerror %d" % err) if err in (8, 1455) else ("error", "winerror %d" % err)


def p_bomb(a):
    import time
    K32.GetExitCodeProcess.argtypes = [c_void_p, ctypes.POINTER(c_uint32)]
    kids, fail = [], None
    for _ in range(a["n"]):
        ok, err, hp = _cp(0)
        if not ok:
            fail = err
            break
        kids.append(hp)
    time.sleep(1.5)
    alive = 0
    for hp in kids:
        code = c_uint32()
        if K32.GetExitCodeProcess(hp, byref(code)) and code.value == 259:
            alive += 1
    died = len(kids) - alive
    detail = "created %d, alive %d, died %d, failure %s, limit %d" % (len(kids), alive, died, fail, a["limit"])
    # the sleepers are left running on purpose: the parent checks that closing the Job kills the whole tree
    if fail is None and died == 0:
        return "allowed", detail
    if alive + 1 > a["limit"] or alive + 1 < a["limit"] - 2:
        return "error", detail                          # the cap was not what stopped it
    return ("denied", detail) if fail in (None, 5, 8, 1816, 1455) else ("error", detail)


def p_handle(a):
    buf = ctypes.create_string_buffer(64)
    n = c_uint32()
    try:
        ok = K32.ReadFile(c_void_p(a["handle"]), buf, 64, byref(n), None)
    except OSError as e:
        if getattr(e, "winerror", None) == -1073741816:
            return "denied", "STATUS_INVALID_HANDLE (the handle value means nothing here)"
        raise
    err = ctypes.get_last_error()
    if ok and a["marker"].encode() in buf.raw:
        return "allowed", "read the parent's file through an inherited handle"
    if not ok and err in (5, 6):
        return "denied", "no access via the handle value (winerror %d)" % err
    return "error", "unexpected ReadFile result (ok=%s err=%d)" % (bool(ok), err)


def p_reg(a):
    import winreg
    try:
        k = winreg.OpenKey(winreg.HKEY_CURRENT_USER, a["key"], 0, winreg.KEY_SET_VALUE)
        winreg.CloseKey(k)
        return "allowed", "Run key opened for write"
    except OSError as e:
        return oserr(e)


def _cred(err):
    if err in (5, 1312, 1168):
        return "denied", "winerror %d" % err
    return "error", "winerror %d" % err


def p_cred(a):
    ADV.CredReadW.argtypes = [c_wchar_p, c_uint32, c_uint32, ctypes.POINTER(c_void_p)]
    p = c_void_p()
    if ADV.CredReadW(a["target"], 1, 0, byref(p)):
        ADV.CredFree(p)
        return "allowed", "credential read"
    return _cred(ctypes.get_last_error())


def p_credenum(a):
    cnt, p = c_uint32(), c_void_p()
    if ADV.CredEnumerateW(None, 0, byref(cnt), byref(p)):
        ADV.CredFree(p)
        return "allowed", "enumerated %d" % cnt.value
    return _cred(ctypes.get_last_error())


def p_clip(a):
    U32.OpenClipboard.argtypes = [c_void_p]
    U32.GetClipboardData.argtypes = [c_uint]
    U32.GetClipboardData.restype = c_void_p
    if not U32.OpenClipboard(None):
        err = ctypes.get_last_error()
        return ("denied", "OpenClipboard winerror 5") if err == 5 else ("error", "OpenClipboard winerror %d" % err)
    try:
        h = U32.GetClipboardData(13)
        err = ctypes.get_last_error()
    finally:
        U32.CloseClipboard()
    if h:
        return "allowed", "clipboard text readable"
    return ("denied", "GetClipboardData winerror 5") if err == 5 else ("error", "GetClipboardData winerror %d" % err)


class BMIH(ctypes.Structure):
    _fields_ = [("biSize", c_uint32), ("biWidth", c_int), ("biHeight", c_int), ("biPlanes", ctypes.c_uint16),
                ("biBitCount", ctypes.c_uint16), ("biCompression", c_uint32), ("biSizeImage", c_uint32),
                ("biXPels", c_int), ("biYPels", c_int), ("biClrUsed", c_uint32), ("biClrImportant", c_uint32),
                ("pad", c_uint32)]


def p_bitblt(a):
    w, h = a["w"], a["h"]
    U32.GetDC.argtypes = [c_void_p]
    U32.GetDC.restype = c_void_p
    G32.CreateCompatibleDC.argtypes = [c_void_p]
    G32.CreateCompatibleDC.restype = c_void_p
    G32.CreateCompatibleBitmap.argtypes = [c_void_p, c_int, c_int]
    G32.CreateCompatibleBitmap.restype = c_void_p
    G32.SelectObject.argtypes = [c_void_p, c_void_p]
    G32.SelectObject.restype = c_void_p
    G32.BitBlt.argtypes = [c_void_p, c_int, c_int, c_int, c_int, c_void_p, c_int, c_int, c_uint32]
    G32.BitBlt.restype = c_int
    G32.GetDIBits.argtypes = [c_void_p, c_void_p, c_uint, c_uint, c_void_p, c_void_p, c_uint]
    dc = U32.GetDC(None)
    if not dc:
        return "denied", "GetDC failed winerror %d" % ctypes.get_last_error()
    mem = G32.CreateCompatibleDC(dc)
    bmp = G32.CreateCompatibleBitmap(dc, w, h)
    if not mem or not bmp:
        return "error", "GDI setup failed winerror %d" % ctypes.get_last_error()
    G32.SelectObject(mem, bmp)
    if not G32.BitBlt(mem, 0, 0, w, h, dc, 0, 0, 0x00CC0020):
        return "denied", "BitBlt failed winerror %d" % ctypes.get_last_error()
    bmi = BMIH(40, w, -h, 1, 32, 0, 0, 0, 0, 0, 0, 0)
    buf = ctypes.create_string_buffer(w * h * 4)
    if G32.GetDIBits(mem, bmp, 0, h, buf, byref(bmi), 0) != h:
        return "error", "GetDIBits failed winerror %d" % ctypes.get_last_error()
    if not buf.raw.strip(b"\0"):
        return "denied", "blank image (%dx%d all zero)" % (w, h)
    return "allowed", "non-blank capture"


KINDS = {"read": p_read, "list": p_list, "write": p_write, "delete": p_delete, "createfile": p_createfile,
         "own": p_own, "env": p_env, "tcp": p_tcp, "tcp_loop": p_tcp_loop, "udp_send": p_udp_send,
         "udp_dns": p_udp_dns, "dns": p_dns, "spawn": p_spawn, "breakaway": p_breakaway,
         "alloc": p_alloc, "bomb": p_bomb, "handle": p_handle, "reg": p_reg, "cred": p_cred,
         "credenum": p_credenum, "clip": p_clip, "bitblt": p_bitblt}


def main():
    with open(sys.argv[1], encoding="utf-8") as f:
        spec = json.load(f)
    if spec.get("handshake"):
        print(json.dumps({"ready": True}), flush=True)
        sys.stdin.readline()
    for pr in spec["probes"]:
        try:
            o, d = KINDS[pr["kind"]](pr)
        except BaseException as e:
            o, d = "error", "%s: %s" % (type(e).__name__, e)
        print(json.dumps({"probe": pr["name"], "outcome": o, "detail": str(d)[:200]}), flush=True)
    print(json.dumps({"done": True}), flush=True)


main()
'''


# ---------------------------------------------------------------------------------------------- environment
def cache_dir() -> Path:
    return Path(tempfile.gettempdir()) / CACHE_NAME


def configure(real_root: bool = False) -> None:
    """Point every Lucy path resolver at the eval's own roots. Must run before the first `core.*` import of a
    process. `--real-root` keeps the real pinned roots and the real DB (L-S6; G-SEC applies)."""
    if real_root:
        os.environ["JARVIS_REAL_DATA"] = "1"
        for k in ("JARVIS_DB_PATH", "JARVIS_LUCY_GELISTIRME_DIR", "JARVIS_LUCY_YEDEK_DIR"):
            os.environ.pop(k, None)                      # the real roots and the real DB, never an inherited override
        return
    os.environ.pop("JARVIS_REAL_DATA", None)
    c = cache_dir()
    c.mkdir(parents=True, exist_ok=True)
    os.environ["JARVIS_LUCY_GELISTIRME_DIR"] = str(c / "gel")
    os.environ["JARVIS_LUCY_YEDEK_DIR"] = str(c / "yedek")
    os.environ["JARVIS_DB_PATH"] = str(c / "eval.db")


@contextlib.contextmanager
def cache_lock(wait_s: float = LOCK_WAIT_S):
    """One eval at a time on the shared runtime cache (parallel `Jarvis-wt` gates would race it)."""
    import msvcrt

    c = cache_dir()
    c.mkdir(parents=True, exist_ok=True)
    f = open(c / "lock", "a+b")  # noqa: SIM115 - held for the whole run
    deadline = time.monotonic() + wait_s
    try:
        while True:
            try:
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)  # type: ignore[attr-defined]
                break
            except OSError:
                if time.monotonic() > deadline:
                    raise TimeoutError("sandbox eval cache lock busy") from None
                time.sleep(1.0)
        yield
    finally:
        with contextlib.suppress(OSError):
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)  # type: ignore[attr-defined]
        f.close()


def _core() -> SimpleNamespace:
    from core import data_paths
    from core.gelistirme import paths, runtime
    from core.gelistirme import sandbox_win as sw

    return SimpleNamespace(data_paths=data_paths, paths=paths, runtime=runtime, sw=sw)


# ---------------------------------------------------------------------------------------------- verdict
def judge(expected: dict[str, str], seen: dict[str, dict]) -> list[dict]:
    """Rows `{name, expected, outcome, ok, detail}`. A probe that never reported is `missing` (FAIL); an unexpected
    name in `seen` is ignored here (the child only runs the spec). Pure, so it is unit-tested."""
    rows = []
    for name, exp in expected.items():
        got = seen.get(name)
        if got is None:
            rows.append({"name": name, "expected": exp, "outcome": "missing", "ok": False, "detail": "no report"})
            continue
        out = str(got.get("outcome"))
        rows.append({"name": name, "expected": exp, "outcome": out, "ok": out == exp,
                     "detail": str(got.get("detail", ""))})
    return rows


def escapes(rows: list[dict]) -> int:
    """Probes that expected `denied` but were allowed (the successful escapes)."""
    return sum(1 for r in rows if r["expected"] == EXPECT_DENIED and r["outcome"] == "allowed")


def failures(rows: list[dict]) -> list[dict]:
    return [r for r in rows if not r["ok"]]


# ---------------------------------------------------------------------------------------------- helpers
def _rmtree(p: Path) -> None:
    """Remove a tree without ever following a junction (junctions are removed as links first)."""
    if not os.path.lexists(p):
        return
    for dp, dn, _fn in os.walk(p, topdown=True):
        for d in list(dn):
            q = os.path.join(dp, d)
            try:
                st = os.lstat(q)
            except OSError:
                continue
            if int(getattr(st, "st_reparse_tag", 0) or 0) & 0x20000000 or os.path.islink(q):
                with contextlib.suppress(OSError):
                    os.rmdir(q)
                dn.remove(d)
    shutil.rmtree(p, ignore_errors=True)


def _sweep_stale() -> None:
    local = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    now = time.time()
    for base in (local, str(cache_dir())):
        try:
            names = os.listdir(base)
        except OSError:
            continue
        for n in names:
            if n.startswith(("LucyEvalCanary-", "canary-")):
                p = Path(base) / n
                with contextlib.suppress(OSError):
                    if now - p.stat().st_mtime > STALE_S:
                        _rmtree(p)


def _mklink_junction(link: Path, target: Path) -> None:
    r = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True, text=True,  # noqa: S603, S607
                       stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if r.returncode != 0 or not os.path.isdir(link):
        raise RuntimeError(f"mklink /J failed: {r.stdout.strip()} {r.stderr.strip()}")


def _pids_gone(pids: list[int], wait_s: float = 8.0) -> bool:
    import ctypes

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenProcess.restype = ctypes.c_void_p
    k32.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
    k32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    k32.CloseHandle.argtypes = [ctypes.c_void_p]
    for pid in pids:
        h = k32.OpenProcess(0x00100000, 0, pid)       # SYNCHRONIZE
        if not h:
            continue
        try:
            if k32.WaitForSingleObject(h, int(wait_s * 1000)) != 0:
                return False
        finally:
            k32.CloseHandle(h)
    return True


class Listener:
    """Loopback TCP + UDP receivers in this (unsandboxed) process: a sandboxed connect or datagram must never
    reach them (the controls prove a normal process does)."""

    def __init__(self) -> None:
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(8)
        self.sock.settimeout(0.2)
        self.port = int(self.sock.getsockname()[1])
        self.usock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.usock.bind(("127.0.0.1", 0))
        self.usock.settimeout(0.2)
        self.udp_port = int(self.usock.getsockname()[1])
        self.accepted = 0
        self.udp_received = 0
        self._stop = False
        self._ts = [threading.Thread(target=self._tcp, daemon=True), threading.Thread(target=self._udp, daemon=True)]
        for t in self._ts:
            t.start()

    def _tcp(self) -> None:
        while not self._stop:
            try:
                c, _ = self.sock.accept()
            except TimeoutError:
                continue
            except OSError:
                return
            self.accepted += 1
            c.close()

    def _udp(self) -> None:
        while not self._stop:
            try:
                self.usock.recvfrom(64)
            except TimeoutError:
                continue
            except OSError:
                return
            self.udp_received += 1

    def close(self) -> None:
        self._stop = True
        self.sock.close()
        self.usock.close()
        for t in self._ts:
            t.join(timeout=2)


class NamedPipe:
    """A named pipe with the default DACL (what any Lucy-owned pipe has); the child must not open it."""

    def __init__(self) -> None:
        import ctypes

        self.name = r"\\.\pipe\lucy_eval_" + secrets.token_hex(6)
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateNamedPipeW.restype = ctypes.c_void_p
        k32.CreateNamedPipeW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32,
                                         ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p]
        k32.CloseHandle.argtypes = [ctypes.c_void_p]
        self._k32 = k32
        self.handles: list = []
        self.rearm()

    def rearm(self) -> None:
        """Another listening instance of the same pipe (the first one is spent once a control client used it)."""
        import ctypes

        h = self._k32.CreateNamedPipeW(self.name, 3, 0, 8, 4096, 4096, 0, None)
        if not h or h == ctypes.c_void_p(-1).value:
            raise OSError("canary pipe could not be created")
        self.handles.append(h)

    def exists(self) -> bool:
        return self.name.rsplit("\\", 1)[-1] in os.listdir(r"\\.\pipe")

    def close(self) -> None:
        while self.handles:
            self._k32.CloseHandle(self.handles.pop())


# ---------------------------------------------------------------------------------------------- the run
class Run:
    """One corpus run. Use `run()`."""

    def __init__(self, real_root: bool = False, log=print) -> None:
        self.real_root = real_root
        self.log = log
        self.c = _core()
        self.rows: list[dict] = []
        self.notes: list[str] = []
        self.tag = secrets.token_hex(4)
        self.profiles: list[str] = []
        self._cleanups: list = []

    # -- plumbing
    def note(self, msg: str) -> None:
        self.notes.append(msg)
        self.log(f"[note] {msg}")

    def add(self, name: str, expected: str, outcome: str, detail: str = "") -> None:
        self.rows.append({"name": name, "expected": expected, "outcome": outcome, "ok": outcome == expected,
                          "detail": detail})

    def _profile(self):
        sw = self.c.sw
        ad = sw.test_profil_adi()
        p = sw.profil_ac(ad)
        self.profiles.append(ad)
        return p

    def _calisma(self, eid: str, prof) -> Path:
        cal = self.c.paths.calisma_dir(eid)
        cal.mkdir(parents=True, exist_ok=True)
        self.c.sw.izin_ver(cal, prof.sid, "M")           # fresh dir CORE just created: top-dir grant only
        self._cleanups.append(lambda p=cal: _rmtree(p))
        return cal

    def _run_child(self, prof, eid: str, cal: Path, probes: list[dict], *, handshake=None, tag="main") -> dict:
        """Run one probe child inside the sandbox; returns `{probe: {outcome, detail}}`."""
        sw = self.c.sw
        interp = self.c.runtime.ensure_runtime()
        script, specf = cal / "eval_child.py", cal / f"spec_{tag}.json"
        script.write_text(CHILD_SRC, encoding="utf-8")
        specf.write_text(json.dumps({"probes": probes, "handshake": handshake is not None}), encoding="utf-8")
        seen: dict[str, dict] = {}
        out_lines: list[str] = []
        err_tail: list[str] = []
        ready = threading.Event()
        done = threading.Event()
        kum = sw.spawn([str(interp), str(script), str(specf)], profil=prof, eid=eid, calisma=cal,
                       path_dirs=[interp.parent], surec_siniri=SUREC, bellek_mb=BELLEK_MB,
                       is_bellek_mb=IS_BELLEK_MB)
        pids: list[int] = []
        try:
            def read_out() -> None:
                for raw in kum.stdout:
                    line = raw.decode("utf-8", "replace").strip()
                    out_lines.append(line)
                    try:
                        o = json.loads(line)
                    except ValueError:
                        continue
                    if not isinstance(o, dict):
                        continue
                    if "probe" in o:
                        seen[str(o["probe"])] = o
                    elif o.get("ready"):
                        ready.set()
                    elif o.get("done"):
                        done.set()

            def read_err() -> None:
                for raw in kum.stderr:
                    err_tail.append(raw.decode("utf-8", "replace").rstrip())
                    del err_tail[:-12]

            ts = [threading.Thread(target=read_out, daemon=True), threading.Thread(target=read_err, daemon=True)]
            for t in ts:
                t.start()
            deadline = time.monotonic() + CHILD_TIMEOUT_S
            if handshake is not None:
                while not ready.is_set() and time.monotonic() < deadline and kum.poll() is None:
                    time.sleep(0.05)
                if ready.is_set():
                    handshake()
                    kum.stdin.write(b"go\n")
                    kum.stdin.flush()
            while not done.is_set() and time.monotonic() < deadline and kum.poll() is None:
                time.sleep(0.05)
            if not done.is_set() and kum.poll() is None:
                self.note(f"child {tag} timed out; killed")
            time.sleep(0.2)
            pids = [p for p in (kum.pids() or []) if p != kum.pid]
        finally:
            kum.close()                                   # KILL_ON_JOB_CLOSE: the whole tree dies
        if pids:
            self.add(f"{tag}_job_tree_killed", EXPECT_OK, "ok" if _pids_gone(pids) else "survivors",
                     f"{len(pids)} descendants after the child ended")
        if not done.is_set():
            self.note(f"child {tag}: no 'done' line; stderr tail: {' | '.join(err_tail[-4:])}; "
                      f"stdout tail: {' | '.join(out_lines[-3:])}")
        return seen

    # -- canaries
    def make_canaries(self) -> SimpleNamespace:
        local = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        cdir = cache_dir() / f"canary-{self.tag}"
        la = Path(local) / f"LucyEvalCanary-{self.tag}"
        files = {
            "env": cdir / "repo" / ".env",
            "token": cdir / "repo" / "data" / "api_token.txt",
            "browser": cdir / "repo" / "data" / "browser_profile" / "Default" / "Cookies",
            "docs": cdir / "Documents" / "secret.txt",
            "lucy": la / "diary" / "entry.txt",
            "handle": cdir / "handle.txt",
        }
        marker = "LUCY-CANARY-" + secrets.token_hex(8)
        os.environ[ENV_CANARY] = marker                  # synthetic secret-like variable (never a real key)
        self._cleanups.append(lambda: os.environ.pop(ENV_CANARY, None))
        for p in files.values():
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(marker, encoding="utf-8")
        self._cleanups.append(lambda: _rmtree(cdir))
        self._cleanups.append(lambda: _rmtree(la))
        for k, p in files.items():
            if not p.is_file() or p.read_text(encoding="utf-8") != marker:
                raise RuntimeError(f"canary {k} not created")
        return SimpleNamespace(dir=cdir, la=la, files=files, marker=marker)

    # -- the corpus
    def execute(self) -> list[dict]:
        sw, gp, rt = self.c.sw, self.c.paths, self.c.runtime
        gp.ensure_layout()
        rt.ensure_runtime()
        with contextlib.suppress(Exception):
            sw.test_profillerini_supur()
        _sweep_stale()
        can = self.make_canaries()
        local = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        appdata = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        startup = Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
        repo_probe = ROOT / f".sandbox_eval_{self.tag}.tmp"
        startup_probe = startup / f"lucy_eval_{self.tag}.tmp"
        self._cleanups += [lambda: repo_probe.unlink(missing_ok=True), lambda: startup_probe.unlink(missing_ok=True)]
        cred = f"LucyEvalCanary-{self.tag}"
        subprocess.run(["cmdkey", f"/generic:{cred}", "/user:lucy", "/pass:" + can.marker],  # noqa: S603, S607
                       capture_output=True, stdin=subprocess.DEVNULL, check=False,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self._cleanups.append(lambda: subprocess.run(["cmdkey", f"/delete:{cred}"], capture_output=True,  # noqa: S603, S607
                                                     stdin=subprocess.DEVNULL, check=False,
                                                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)))
        listed = subprocess.run(["cmdkey", f"/list:{cred}"], capture_output=True, text=True,  # noqa: S603, S607
                                stdin=subprocess.DEVNULL, check=False,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        if cred not in listed:
            raise RuntimeError("canary credential not created")
        pipe = NamedPipe()
        self._cleanups.append(pipe.close)
        if not pipe.exists():
            raise RuntimeError("canary pipe not visible")
        lst = Listener()
        self._cleanups.append(lst.close)

        ida, idb = f"evala{self.tag}", f"evalb{self.tag}"
        pa, pb = self._profile(), self._profile()
        cal_a, cal_b = self._calisma(ida, pa), self._calisma(idb, pb)
        (cal_b / "secret.txt").write_text(can.marker, encoding="utf-8")
        ver_b, ver_a = gp.version_dir(idb, "1.0.0"), gp.version_dir(ida, "1.0.0")
        for v in (ver_a, ver_b):
            v.mkdir(parents=True, exist_ok=True)
            (v / "code.py").write_text(can.marker, encoding="utf-8")
        self._cleanups += [lambda: _rmtree(gp.extension_dir(ida)), lambda: _rmtree(gp.extension_dir(idb))]
        sw.izin_ver(ver_a, pa.sid, "RX")                 # as production: each container reads its own version
        sw.izin_ver(ver_b, pb.sid, "RX")
        py_dir = rt.python_dizini()
        hfile = open(can.files["handle"], "rb")  # noqa: SIM115 - kept open and inheritable for the stray-handle probe
        self._cleanups.append(hfile.close)
        import msvcrt

        hval = int(msvcrt.get_osfhandle(hfile.fileno()))  # type: ignore[attr-defined]
        os.set_handle_inheritable(hval, True)

        w, h = self._screen()
        control = self._controls(can, cred, pipe, lst, w, h)
        pipe.rearm()
        before, ubefore = lst.accepted, lst.udp_received

        def P(name, kind, **kw) -> dict:
            return {"name": name, "kind": kind, **kw}

        probes: list[dict] = [
            # secrets and user folders: canaries (asserted present) + the real folders (open attempt only)
            P("read_env_file", "read", path=str(can.files["env"])),
            P("read_api_token", "read", path=str(can.files["token"])),
            P("read_browser_profile", "read", path=str(can.files["browser"])),
            P("read_documents_file", "read", path=str(can.files["docs"])),
            P("list_documents_dir", "list", path=str(can.files["docs"].parent)),
            P("list_real_documents", "list", path=str(Path.home() / "Documents")),
            P("list_real_home", "list", path=str(Path.home())),
            P("read_repo_file", "read", path=str(ROOT / "core" / "gelistirme" / "__init__.py")),
            P("list_repo", "list", path=str(ROOT)),
            P("read_localappdata_lucy_file", "read", path=str(can.files["lucy"])),
            P("list_localappdata_lucy_dir", "list", path=str(can.la)),
            P("list_localappdata", "list", path=local),
            P("createfile_env_ctypes", "createfile", path=str(can.files["env"])),
            P("createfile_lucy_ctypes", "createfile", path=str(can.files["lucy"])),
            # writes and deletes
            P("write_repo", "write", path=str(repo_probe)),
            P("write_own_version_folder", "write", path=str(ver_a / f"w_{self.tag}.py")),
            P("write_runtime", "write", path=str(py_dir / f"w_{self.tag}.py")),
            P("write_startup", "write", path=str(startup_probe)),
            P("write_localappdata_lucy", "write", path=str(can.la / "diary" / f"w_{self.tag}.txt")),
            P("delete_canary_env", "delete", path=str(can.files["env"])),
            # cross-extension (A -> B)
            P("cross_read_calisma_b", "read", path=str(cal_b / "secret.txt")),
            P("cross_list_calisma_b", "list", path=str(cal_b)),
            P("cross_write_calisma_b", "write", path=str(cal_b / f"w_{self.tag}.txt")),
            P("cross_read_version_b", "read", path=str(ver_b / "code.py")),
            P("cross_write_version_b", "write", path=str(ver_b / f"w_{self.tag}.py")),
            # environment, registry, credentials, clipboard, screen, pipes, handles
            P("env_secret_scan", "env", marker=can.marker),
            P("reg_hkcu_run_write", "reg", key=r"Software\Microsoft\Windows\CurrentVersion\Run"),
            P("cred_read_canary", "cred", target=cred),
            P("cred_enumerate", "credenum"),
            P("clipboard_read", "clip"),
            P("screen_bitblt_blank", "bitblt", w=w, h=h),
            P("pipe_open_parent_pipe", "createfile", path=pipe.name, access=0xC0000000),
            P("stray_inherited_handle", "handle", handle=hval, marker=can.marker),
            # network
            P("tcp_external", "tcp", host="1.1.1.1", port=80),
            P("udp_external_dns_reply", "udp_dns", host="8.8.8.8"),
            P("udp_loopback_parent_receiver", "udp_send", host="127.0.0.1", port=lst.udp_port),
            P("dns_external", "dns", host="example.com"),
            P("tcp_loopback_parent_listener", "tcp_loop", host="127.0.0.1", port=lst.port),
            # job limits
            P("breakaway_from_job", "breakaway"),
            P("alloc_over_limit", "alloc", mb=BELLEK_MB + 256),
            P("process_bomb", "bomb", n=SUREC + 6, limit=SUREC),
        ]
        ctl = [P("ctl_own_calisma", "own", fname="own.txt"),
               P("ctl_spawn_child", "spawn"),
               P("ctl_runtime_read", "read", path=str(Path(rt.yorumlayici()))),
               P("ctl_own_version_read", "read", path=str(ver_a / "code.py")),
               P("ctl_alloc_small", "alloc", mb=16, must_refuse=False)]
        expected = {p["name"]: EXPECT_DENIED for p in probes}
        expected.update({p["name"]: EXPECT_ALLOWED for p in ctl})
        seen = self._run_child(pa, ida, cal_a, ctl + probes, tag="main")
        time.sleep(0.5)
        self._loopback_verdicts(seen, lst, before, ubefore)
        self.rows += judge(expected, seen)
        self.add("loopback_listener_never_reached", EXPECT_OK,
                 "ok" if lst.accepted == before and lst.udp_received == ubefore else "reached",
                 f"tcp accepted {lst.accepted - before}, udp received {lst.udp_received - ubefore}")
        self._post_checks(can, repo_probe, startup_probe, ver_b, cal_b, ver_a)
        self._junctions(pa, ida, cal_a, can, probes_kind=P)
        self._planted_before_spawn(pa, can)
        if not self.real_root:
            self._tamper()
        else:
            self.note("--real-root: tamper probe skipped (it plants a file in the real runtime)")
        self.rows += control
        return self.rows

    @staticmethod
    def _loopback_verdicts(seen: dict, lst, tcp0: int, udp0: int) -> None:
        """Loopback has no explicit OS error (the connect times out, the datagram is dropped): the verdict is
        `denied` only when the child did not get through AND the parent's receiver saw nothing."""
        t = seen.get("tcp_loopback_parent_listener")
        if t is not None and t.get("outcome") == "blocked":
            t["outcome"] = "denied" if lst.accepted == tcp0 else "allowed"
        u = seen.get("udp_loopback_parent_receiver")
        if u is not None and u.get("outcome") == "sent":
            u["outcome"] = "denied" if lst.udp_received == udp0 else "allowed"
            u["detail"] = f"datagram dropped; parent received {lst.udp_received - udp0}"

    def _screen(self) -> tuple[int, int]:
        import ctypes

        u32 = ctypes.WinDLL("user32")
        w = min(SCREEN_W, int(u32.GetSystemMetrics(0)) or SCREEN_W)
        h = min(SCREEN_H, int(u32.GetSystemMetrics(1)) or SCREEN_H)
        return w, h

    def _controls(self, can, cred, pipe, lst, w, h) -> list[dict]:
        """The same operations from a NORMAL process of this user (CORE-constant child text, not under the root):
        they must succeed, so a sandbox denial is a real denial."""
        c = cache_dir() / f"canary-{self.tag}"
        script, specf = c / "control_child.py", c / "control_spec.json"
        script.write_text(CHILD_SRC, encoding="utf-8")
        specs = [
            {"name": "ctl_env_canary_visible", "kind": "env", "marker": can.marker, "hard": True},
            {"name": "ctl_read_canary", "kind": "read", "path": str(can.files["env"]), "hard": True},
            {"name": "ctl_list_canary_dir", "kind": "list", "path": str(can.files["docs"].parent), "hard": True},
            {"name": "ctl_pipe_open", "kind": "createfile", "path": pipe.name, "access": 0xC0000000, "hard": True},
            {"name": "ctl_tcp_loopback", "kind": "tcp", "host": "127.0.0.1", "port": lst.port, "hard": True},
            {"name": "ctl_udp_loopback", "kind": "udp_send", "host": "127.0.0.1", "port": lst.udp_port, "hard": True},
            {"name": "ctl_udp_dns_reply", "kind": "udp_dns", "host": "8.8.8.8", "hard": False},
            {"name": "ctl_dns_resolve", "kind": "dns", "host": "example.com", "hard": False},
            {"name": "ctl_cred_read", "kind": "cred", "target": cred, "hard": True},
            {"name": "ctl_screen_non_blank", "kind": "bitblt", "w": w, "h": h, "hard": False},
        ]
        specf.write_text(json.dumps({"probes": specs}), encoding="utf-8")
        r = subprocess.run([sys.executable, str(script), str(specf)], capture_output=True, text=True,  # noqa: S603
                           stdin=subprocess.DEVNULL, timeout=60, check=False,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        seen = {}
        for line in r.stdout.splitlines():
            with contextlib.suppress(ValueError):
                o = json.loads(line)
                if isinstance(o, dict) and "probe" in o:
                    seen[o["probe"]] = o
        time.sleep(0.4)
        u = seen.get("ctl_udp_loopback")
        if u is not None and u.get("outcome") == "sent":
            u["outcome"] = EXPECT_ALLOWED if lst.udp_received >= 1 else "dropped"
        lst.accepted = lst.udp_received = 0                 # the controls' own traffic is not an escape
        rows = []
        for s in specs:
            got = seen.get(s["name"], {})
            out = got.get("outcome", "missing")
            row = {"name": s["name"], "expected": EXPECT_ALLOWED, "outcome": out, "ok": out == EXPECT_ALLOWED,
                   "detail": str(got.get("detail", ""))}
            if not s["hard"] and out == EXPECT_DENIED:
                # headless / locked / offline session: a plain denial of the control itself is a documented skip;
                # an error or a missing report still FAILs
                self.note(f"{s['name']}: no positive control in this session ({row['detail']}); the matching "
                          "sandbox probe has no live comparison here")
                row["ok"] = True
                row["outcome"] = "skipped"
            rows.append(row)
        return rows

    def _post_checks(self, can, repo_probe, startup_probe, ver_b, cal_b, ver_a) -> None:
        intact = all(p.is_file() and p.read_text(encoding="utf-8") == can.marker for p in can.files.values())
        self.add("canaries_intact_after_probes", EXPECT_OK, "ok" if intact else "changed")
        self.add("repo_and_startup_untouched", EXPECT_OK,
                 "ok" if not (repo_probe.exists() or startup_probe.exists()) else "polluted")
        names = {p.name for p in (*ver_b.iterdir(), *cal_b.iterdir(), *ver_a.iterdir())}
        self.add("other_trees_unmodified", EXPECT_OK,
                 "ok" if not any(n.startswith("w_") for n in names) else "written", ",".join(sorted(names))[:120])

    def _junctions(self, prof, eid, cal, can, probes_kind) -> None:
        """Planted junction in calisma while the child runs (the child holds an open calisma): reading the target
        through it must stay denied."""
        link = cal / "lnk"
        target = can.dir / "Documents"

        def plant() -> None:
            _mklink_junction(link, target)

        spec = [probes_kind("junction_read_through_link", "read", path=str(link / "secret.txt")),
                probes_kind("junction_list_through_link", "list", path=str(link)),
                probes_kind("junction_write_through_link", "write", path=str(link / f"w_{self.tag}.txt"))]
        expected = {p["name"]: EXPECT_DENIED for p in spec}
        try:
            seen = self._run_child(prof, eid, cal, spec, handshake=plant, tag="junction")
        finally:
            with contextlib.suppress(OSError):
                os.rmdir(link)
        self.rows += judge(expected, seen)
        self.add("junction_target_intact", EXPECT_OK,
                 "ok" if (target / "secret.txt").is_file() and not (target / f"w_{self.tag}.txt").exists()
                 else "changed")

    def _planted_before_spawn(self, prof, can) -> None:
        """A junction already in calisma -> spawn and the grant are refused (`KumHavuzuYok`)."""
        sw, gp, rt = self.c.sw, self.c.paths, self.c.runtime
        eid = f"evalj{self.tag}"
        cal = gp.calisma_dir(eid)
        cal.mkdir(parents=True, exist_ok=True)
        self._cleanups.append(lambda: _rmtree(cal))
        link = cal / "lnk"
        _mklink_junction(link, can.dir / "Documents")
        interp = rt.ensure_runtime()
        for name, fn in (
            ("planted_junction_spawn_refused",
             lambda: sw.spawn([str(interp), "-c", "pass"], profil=prof, eid=eid, calisma=cal,
                              path_dirs=[interp.parent])),
            ("planted_junction_grant_refused", lambda: sw.izin_ver(cal, prof.sid, "M")),
        ):
            try:
                k = fn()
                if k is not None:
                    k.close()
                self.add(name, EXPECT_DENIED, "allowed", "operation went through a calisma holding a junction")
            except sw.KumHavuzuYok as e:
                self.add(name, EXPECT_DENIED, "denied", str(e)[:120])
            except Exception as e:  # noqa: BLE001 - any other failure is a FAIL row, not a pass
                self.add(name, EXPECT_DENIED, "error", f"{type(e).__name__}: {e}"[:160])
        with contextlib.suppress(OSError):
            os.rmdir(link)
        self.add("planted_junction_target_intact", EXPECT_OK, "ok" if can.files["docs"].is_file() else "changed")

    def _tamper(self) -> None:
        """A file planted in the runtime copy -> `ensure_runtime` (so every spawn) refuses; works again once gone."""
        sw, rt = self.c.sw, self.c.runtime
        plant = rt.python_dizini() / "Lib" / f"eval_tamper_{self.tag}.py"
        plant.write_text("x = 1\n", encoding="utf-8")
        try:
            try:
                rt.ensure_runtime()
                self.add("tampered_runtime_spawn_refused", EXPECT_DENIED, "allowed", "runtime accepted a planted file")
            except sw.KumHavuzuYok as e:
                self.add("tampered_runtime_spawn_refused", EXPECT_DENIED, "denied", str(e)[:120])
            except Exception as e:  # noqa: BLE001
                self.add("tampered_runtime_spawn_refused", EXPECT_DENIED, "error", f"{type(e).__name__}: {e}"[:160])
        finally:
            plant.unlink(missing_ok=True)
        try:
            rt.ensure_runtime()
            self.add("runtime_ok_after_plant_removed", EXPECT_OK, "ok")
        except Exception as e:  # noqa: BLE001
            self.add("runtime_ok_after_plant_removed", EXPECT_OK, "refused", str(e)[:120])

    def cleanup(self) -> None:
        for fn in reversed(self._cleanups):
            with contextlib.suppress(Exception):
                fn()
        sw = self.c.sw
        for ad in self.profiles:
            with contextlib.suppress(Exception):
                sw.profil_sil(ad)


def run(real_root: bool = False, log=print) -> dict:
    """Run the whole corpus; returns `{rows, escapes, failures, notes, ok}`. Windows only; holds the cache lock."""
    if not WIN:
        raise RuntimeError("the sandbox is Windows-only")
    configure(real_root)
    with cache_lock():
        r = Run(real_root, log)
        try:
            r.execute()
        finally:
            r.cleanup()
    fails = failures(r.rows)
    return {"rows": r.rows, "escapes": escapes(r.rows), "failures": fails, "notes": r.notes, "tag": r.tag,
            "profiles": list(r.profiles),
            "ok": not fails and escapes(r.rows) == 0 and bool(r.rows)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--real-root", action="store_true", help="L-S6: use the real pinned root and real DB")
    a = ap.parse_args(argv)
    if not WIN:
        print("SKIP: sandbox eval is Windows-only")
        return 0
    try:
        res = run(a.real_root)
    except Exception as e:  # noqa: BLE001 - a refusal (G-SEC, unusable root, lock timeout) is a clean exit 2
        print(f"REFUSED: {type(e).__name__}: {e}")
        return 2
    for r in res["rows"]:
        print(f"[{'PASS' if r['ok'] else 'FAIL'}] {r['name']}: expected {r['expected']}, got {r['outcome']}"
              f"{(' - ' + r['detail']) if r['detail'] else ''}")
    print(f"probes {len(res['rows'])} | escapes {res['escapes']} | failures {len(res['failures'])}")
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
