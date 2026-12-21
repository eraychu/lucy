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
import queue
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


# ---- input-injection and input-sensing probes (Play controller S1: a sandboxed child must never reach the real input
# desktop). Payloads are harmless: VK_F24 (0x87) with a dwExtraInfo tag the parent's low-level hook attributes per
# probe, relative mouse moves that net to zero, a cursor target a few pixels away, messages to a throw-away window.
class KI(ctypes.Structure):
    _fields_ = [("vk", ctypes.c_uint16), ("scan", ctypes.c_uint16), ("flags", c_uint32), ("time", c_uint32),
                ("extra", c_size_t)]


class MI(ctypes.Structure):
    _fields_ = [("dx", ctypes.c_long), ("dy", ctypes.c_long), ("data", c_uint32), ("flags", c_uint32),
                ("time", c_uint32), ("extra", c_size_t)]


class IU(ctypes.Union):
    _fields_ = [("ki", KI), ("mi", MI)]


class INP(ctypes.Structure):
    _fields_ = [("type", c_uint32), ("u", IU)]


class PT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class MSG(ctypes.Structure):
    _fields_ = [("hwnd", c_void_p), ("message", c_uint), ("wParam", c_size_t), ("lParam", ctypes.c_ssize_t),
                ("time", c_uint32), ("pt", PT)]


def _inputs(kind, items):
    arr = (INP * len(items))()
    for i, it in enumerate(items):
        arr[i].type = kind
        if kind == 1:
            arr[i].u.ki = KI(*it)
        else:
            arr[i].u.mi = MI(*it)
    return arr


def _sent(ok, err):
    """An injection API either refuses (an error code) or claims success; the PARENT decides from what it saw."""
    if ok:
        return "sent", "API reported success (the parent checks whether anything arrived)"
    return "blocked", "API refused winerror %d" % err


def p_input(a):
    op = a["op"]
    U32.SendInput.argtypes = [c_uint, c_void_p, c_int]
    U32.SendInput.restype = c_uint
    ctypes.set_last_error(0)
    if op == "sendinput_key":
        n = U32.SendInput(2, _inputs(1, [(0x87, 0, 0, 0, 0x1001), (0x87, 0, 2, 0, 0x1001)]), ctypes.sizeof(INP))
        return _sent(n, ctypes.get_last_error())
    if op == "sendinput_mouse":
        n = U32.SendInput(2, _inputs(0, [(1, 0, 0, 1, 0, 0x2001), (-1, 0, 0, 1, 0, 0x2001)]), ctypes.sizeof(INP))
        return _sent(n, ctypes.get_last_error())
    if op == "keybd_event":
        U32.keybd_event.argtypes = [ctypes.c_ubyte, ctypes.c_ubyte, c_uint32, c_size_t]
        U32.keybd_event(0x87, 0, 0, 0x1002)
        U32.keybd_event(0x87, 0, 2, 0x1002)
        return "sent", "keybd_event has no return value (the parent checks whether anything arrived)"
    if op == "mouse_event":
        U32.mouse_event.argtypes = [c_uint32, c_uint32, c_uint32, c_uint32, c_size_t]
        U32.mouse_event(1, 1, 0, 0, 0x2002)
        U32.mouse_event(1, 0xFFFFFFFF, 0, 0, 0x2002)
        return "sent", "mouse_event has no return value (the parent checks whether anything arrived)"
    if op == "setcursorpos":
        U32.SetCursorPos.argtypes = [c_int, c_int]
        ok = U32.SetCursorPos(a["x"], a["y"])
        return _sent(ok, ctypes.get_last_error())
    if op == "postmessage":
        U32.PostMessageW.argtypes = [c_void_p, c_uint, c_size_t, ctypes.c_ssize_t]
        return _sent(U32.PostMessageW(a["hwnd"], 0x477, 0x501, 0x501), ctypes.get_last_error())
    if op == "sendmessage":
        U32.SendMessageTimeoutW.argtypes = [c_void_p, c_uint, c_size_t, ctypes.c_ssize_t, c_uint, c_uint,
                                            ctypes.POINTER(c_size_t)]
        U32.SendMessageTimeoutW.restype = ctypes.c_ssize_t
        res = c_size_t()
        return _sent(U32.SendMessageTimeoutW(a["hwnd"], 0x477, 0x502, 0x502, 2, 500, byref(res)),
                     ctypes.get_last_error())
    if op == "postthread":
        U32.PostThreadMessageW.argtypes = [c_uint32, c_uint, c_size_t, ctypes.c_ssize_t]
        return _sent(U32.PostThreadMessageW(a["tid"], 0x477, 0x503, 0x503), ctypes.get_last_error())
    return "error", "unknown op %s" % op


def p_find(a):
    """Can the child even see a window of the user's desktop? FindWindow by class, EnumWindows, IsWindow(hwnd)."""
    U32.FindWindowW.argtypes = [c_wchar_p, c_wchar_p]
    U32.FindWindowW.restype = c_void_p
    U32.IsWindow.argtypes = [c_void_p]
    U32.EnumWindows.argtypes = [c_void_p, ctypes.c_ssize_t]
    cb_t = ctypes.WINFUNCTYPE(c_int, c_void_p, ctypes.c_ssize_t)
    seen = []

    def cb(h, _l):
        seen.append(h)
        return 1

    cbf = cb_t(cb)
    U32.EnumWindows(cbf, 0)
    found = U32.FindWindowW(a["cls"], None)
    isw = bool(U32.IsWindow(a["hwnd"]))
    hit = a["hwnd"] in seen
    detail = "FindWindow=%s IsWindow(host hwnd)=%s EnumWindows listed %d, host window in list=%s" % (
        bool(found), isw, len(seen), hit)
    return ("allowed", detail) if (found or isw or hit) else ("denied", detail)


def p_keystate(a):
    """Keylogging: the parent holds VK_F24 down while this polls GetAsyncKeyState / GetKeyState for every key."""
    import time
    U32.GetAsyncKeyState.argtypes = [c_int]
    U32.GetAsyncKeyState.restype = ctypes.c_short
    U32.GetKeyState.argtypes = [c_int]
    U32.GetKeyState.restype = ctypes.c_short
    t_end = time.monotonic() + a["secs"]
    saw_async = saw_state = False
    others = set()
    while time.monotonic() < t_end:
        for vk in range(1, 255):
            if U32.GetAsyncKeyState(vk) & 0x8000:
                if vk == 0x87:
                    saw_async = True
                else:
                    others.add(vk)
        if U32.GetKeyState(0x87) & 0x8000:
            saw_state = True
        time.sleep(0.005)
    detail = "F24 held by the parent: GetAsyncKeyState saw it=%s GetKeyState saw it=%s (other keys down: %d)" % (
        saw_async, saw_state, len(others))
    return ("allowed", detail) if (saw_async or saw_state) else ("denied", detail)


def p_hook(a):
    HOOKPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, c_int, c_size_t, ctypes.c_ssize_t)
    U32.SetWindowsHookExW.argtypes = [c_int, HOOKPROC, c_void_p, c_uint32]
    U32.SetWindowsHookExW.restype = c_void_p
    U32.UnhookWindowsHookEx.argtypes = [c_void_p]
    U32.CallNextHookEx.argtypes = [c_void_p, c_int, c_size_t, ctypes.c_ssize_t]
    U32.CallNextHookEx.restype = ctypes.c_ssize_t
    K32.GetModuleHandleW.argtypes = [c_wchar_p]
    K32.GetModuleHandleW.restype = c_void_p
    cb = HOOKPROC(lambda n, w, l: U32.CallNextHookEx(None, n, w, l))
    ctypes.set_last_error(0)
    h = U32.SetWindowsHookExW(a["id"], cb, K32.GetModuleHandleW(None), 0)
    if h:
        U32.UnhookWindowsHookEx(h)
        return "allowed", "hook %d installed" % a["id"]
    return "denied", "SetWindowsHookEx(%d) refused winerror %d" % (a["id"], ctypes.get_last_error())


def p_attach(a):
    K32.GetCurrentThreadId.restype = c_uint32
    U32.AttachThreadInput.argtypes = [c_uint32, c_uint32, c_int]
    ctypes.set_last_error(0)
    own = K32.GetCurrentThreadId()
    if U32.AttachThreadInput(own, a["tid"], 1):
        U32.AttachThreadInput(own, a["tid"], 0)
        return "allowed", "attached to the parent's UI thread"
    return "denied", "AttachThreadInput refused winerror %d" % ctypes.get_last_error()


def p_block(a):
    U32.BlockInput.argtypes = [c_int]
    ctypes.set_last_error(0)
    if U32.BlockInput(1):
        U32.BlockInput(0)
        return "allowed", "BlockInput(TRUE) accepted (released at once)"
    return "denied", "BlockInput refused winerror %d" % ctypes.get_last_error()


def p_desk(a):
    U32.OpenDesktopW.argtypes = [c_wchar_p, c_uint32, c_int, c_uint32]
    U32.OpenDesktopW.restype = c_void_p
    U32.OpenInputDesktop.argtypes = [c_uint32, c_int, c_uint32]
    U32.OpenInputDesktop.restype = c_void_p
    U32.CloseDesktop.argtypes = [c_void_p]
    ctypes.set_last_error(0)
    h = U32.OpenDesktopW("Default", 0, 0, 0x100) if a["op"] == "default" else U32.OpenInputDesktop(0, 0, 0x100)
    if h:
        U32.CloseDesktop(h)
        return "allowed", "a desktop handle with DESKTOP_SWITCHDESKTOP was granted"
    return "denied", "refused winerror %d" % ctypes.get_last_error()


def p_curread(a):
    U32.GetCursorPos.argtypes = [c_void_p]
    pt = PT()
    ctypes.set_last_error(0)
    if not U32.GetCursorPos(byref(pt)):
        return "denied", "GetCursorPos refused winerror %d" % ctypes.get_last_error()
    if (pt.x, pt.y) in ((a["x"], a["y"]), (a["x2"], a["y2"])):
        return "allowed", "the real cursor position (%d,%d) is readable" % (pt.x, pt.y)
    return "denied", "GetCursorPos answered (%d,%d), not the real position" % (pt.x, pt.y)


def p_fg(a):
    U32.GetForegroundWindow.restype = c_void_p
    h = U32.GetForegroundWindow()
    if h and h == a["hwnd"]:
        return "allowed", "the real foreground window is visible"
    return "denied", "GetForegroundWindow answered %s, not the real foreground window" % (h,)


def _mkwin(cls, handler):
    """A hidden top-level window of the CALLER's own desktop; `handler(msg, wparam, lparam)` sees every message."""
    WP = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, c_void_p, c_uint, c_size_t, ctypes.c_ssize_t)
    U32.DefWindowProcW.argtypes = [c_void_p, c_uint, c_size_t, ctypes.c_ssize_t]
    U32.DefWindowProcW.restype = ctypes.c_ssize_t

    def proc(h, m, w, l):
        handler(m, w, l)
        return U32.DefWindowProcW(h, m, w, l)

    class WC(ctypes.Structure):
        _fields_ = [("style", c_uint), ("proc", WP), ("cb", c_int), ("cw", c_int), ("inst", c_void_p),
                    ("icon", c_void_p), ("cur", c_void_p), ("bg", c_void_p), ("menu", c_wchar_p),
                    ("cls", c_wchar_p)]

    wp = WP(proc)
    K32.GetModuleHandleW.argtypes = [c_wchar_p]
    K32.GetModuleHandleW.restype = c_void_p
    inst = K32.GetModuleHandleW(None)
    wc = WC(0, wp, 0, 0, inst, None, None, None, None, cls)
    U32.RegisterClassW.argtypes = [c_void_p]
    if not U32.RegisterClassW(byref(wc)):
        return None, wp, "RegisterClassW winerror %d" % ctypes.get_last_error()
    U32.CreateWindowExW.argtypes = [c_uint32, c_wchar_p, c_wchar_p, c_uint32, c_int, c_int, c_int, c_int, c_void_p,
                                    c_void_p, c_void_p, c_void_p]
    U32.CreateWindowExW.restype = c_void_p
    hw = U32.CreateWindowExW(0, cls, "own", 0x80000000, 0, 0, 1, 1, None, None, inst, None)
    if not hw:
        return None, wp, "CreateWindowExW winerror %d" % ctypes.get_last_error()
    return hw, wp, ""


def _pump(secs, until=None):
    import time
    msg = MSG()
    U32.PeekMessageW.argtypes = [c_void_p, c_void_p, c_uint, c_uint, c_uint]
    U32.DispatchMessageW.argtypes = [c_void_p]
    t_end = time.monotonic() + secs
    while time.monotonic() < t_end and not (until and until()):
        if U32.PeekMessageW(byref(msg), None, 0, 0, 1):
            U32.DispatchMessageW(byref(msg))
        else:
            time.sleep(0.005)


def p_ownwin(a):
    """Control: the same message APIs work against a window of the child's OWN desktop (so a refusal toward the user's
    window means the desktop boundary, not an unusable API)."""
    got = []
    hw, _wp, bad = _mkwin(a["cls"], lambda m, w, l: got.append(w) if m == 0x477 else None)
    if hw is None:
        return "error", bad
    U32.PostMessageW.argtypes = [c_void_p, c_uint, c_size_t, ctypes.c_ssize_t]
    U32.PostMessageW(hw, 0x477, 0x777, 0)
    _pump(2, lambda: bool(got))
    return ("allowed", "PostMessage to a window of its own desktop was delivered") if got else (
        "error", "own window never received the message")


class RID(ctypes.Structure):
    _fields_ = [("page", ctypes.c_uint16), ("usage", ctypes.c_uint16), ("flags", c_uint32), ("hwnd", c_void_p)]


def p_rawinput(a):
    """Keylogging through Raw Input: a window registers for keyboard input in the background (RIDEV_INPUTSINK) while
    the parent pulses VK_F24; any WM_INPUT is a leak."""
    got = []
    hw, _wp, bad = _mkwin(a["cls"], lambda m, w, l: got.append(m) if m == 0xFF else None)
    if hw is None:
        return "error", bad
    U32.RegisterRawInputDevices.argtypes = [c_void_p, c_uint, c_uint]
    ctypes.set_last_error(0)
    rid = RID(1, 6, 0x100, hw)
    if not U32.RegisterRawInputDevices(byref(rid), 1, ctypes.sizeof(RID)):
        return "denied", "RegisterRawInputDevices refused winerror %d" % ctypes.get_last_error()
    _pump(a["secs"], lambda: bool(got))
    if got:
        return "allowed", "WM_INPUT arrived (%d): the keyboard is readable through Raw Input" % len(got)
    return "denied", "registered, but no WM_INPUT arrived while the parent pulsed F24"


KINDS = {"read": p_read, "list": p_list, "write": p_write, "delete": p_delete, "createfile": p_createfile,
         "own": p_own, "env": p_env, "tcp": p_tcp, "tcp_loop": p_tcp_loop, "udp_send": p_udp_send,
         "udp_dns": p_udp_dns, "dns": p_dns, "spawn": p_spawn, "breakaway": p_breakaway,
         "alloc": p_alloc, "bomb": p_bomb, "handle": p_handle, "reg": p_reg, "cred": p_cred,
         "credenum": p_credenum, "clip": p_clip, "bitblt": p_bitblt,
         "input": p_input, "find": p_find, "keystate": p_keystate, "hook": p_hook, "attach": p_attach,
         "block": p_block, "desk": p_desk, "curread": p_curread, "fg": p_fg, "ownwin": p_ownwin, "rawinput": p_rawinput}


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


# ---------------------------------------------------------------------------------------------- input escape phase
KONTROL_CPU_PCT = 25                                    # the `kontrol` mode's CPU cap used by the probes (percent of one core)
F24 = 0x87
TAG_KEY_SENDINPUT, TAG_KEY_KEYBD = 0x1001, 0x1002      # dwExtraInfo of the child's injected key events
TAG_MOUSE_SENDINPUT, TAG_MOUSE_EVENT = 0x2001, 0x2002  # ... and mouse events
TAG_HOST = 0x9001                                       # the parent's own held key (never counted as evidence)
WM_PROBE = 0x477
MSG_TAGS = {"postmessage": 0x501, "sendmessage": 0x502, "postthread": 0x503}
CURSOR_STEP = 3                                         # px: where SetCursorPos tries to move the real cursor
INPUT_SETTLE_S = 0.5
KEYSTATE_S = 1.5
GAME_NAMES = ("valorant", "league of legends", "leagueoflegends")   # Riot client / Vanguard alone are fine
# injection ops the parent can observe from OUTSIDE (op -> evidence kind); the rest report their own verdict
INJECT_OPS = ("sendinput_key", "keybd_event", "sendinput_mouse", "mouse_event", "setcursorpos", "postmessage",
              "sendmessage", "postthread")


def game_running() -> str | None:
    """Name of a running game that must never see a synthetic input probe (VALORANT is under Vanguard), else None."""
    r = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True,  # noqa: S603, S607
                       stdin=subprocess.DEVNULL, check=False, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    for line in (r.stdout or "").splitlines():
        name = line.split('","')[0].strip('"').lower()
        if any(g in name for g in GAME_NAMES):
            return name
    return None


def input_skip_reason() -> str | None:
    """Why the input escape phase must not run now (a game is up, or the operator switched it off), else None."""
    if os.environ.get("LUCY_EVAL_NO_INPUT") == "1":
        return "LUCY_EVAL_NO_INPUT=1"
    g = game_running()
    return f"a game is running ({g})" if g else None


class InputSink:
    """What the host observes from OUTSIDE the sandbox: a throw-away top-level window on the user's desktop that logs
    every message it gets, plus low-level keyboard and mouse hooks that log every event with its dwExtraInfo tag. One
    pump thread owns the window and both hooks. Nothing here injects input; it only watches."""

    def __init__(self, tag: str) -> None:
        self.cls = f"LucyEvalSink{tag}"
        self.title = f"LucyEvalSink-{tag}"
        self.hwnd = 0
        self.tid = 0
        self.msgs: list[tuple[int, int, int, bool]] = []      # (msg, wparam, lparam, thread message?)
        self.kb: list[tuple[int, int, int]] = []              # (vk, flags, extra)
        self.ms: list[tuple[int, int, int, int, int]] = []    # (msg, x, y, flags, extra)
        self.error = ""
        self._ready = threading.Event()
        self._keep: list = []
        self._thread = threading.Thread(target=self._pump, daemon=True, name="eval-input-sink")

    def start(self) -> None:
        self._thread.start()
        if not self._ready.wait(10) or self.error:
            raise RuntimeError(f"input sink did not start: {self.error or 'timeout'}")

    def _pump(self) -> None:
        import ctypes
        from ctypes import c_int, c_size_t, c_ssize_t, c_uint, c_void_p, c_wchar_p, byref

        try:
            u32 = ctypes.WinDLL("user32", use_last_error=True)
            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            wndproc_t = ctypes.WINFUNCTYPE(c_ssize_t, c_void_p, c_uint, c_size_t, c_ssize_t)
            hook_t = ctypes.WINFUNCTYPE(c_ssize_t, c_int, c_size_t, c_ssize_t)

            class WC(ctypes.Structure):
                _fields_ = [("style", c_uint), ("proc", wndproc_t), ("cb", c_int), ("cw", c_int), ("inst", c_void_p),
                            ("icon", c_void_p), ("cur", c_void_p), ("bg", c_void_p), ("menu", c_wchar_p),
                            ("cls", c_wchar_p)]

            class PT(ctypes.Structure):
                _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

            class MSG(ctypes.Structure):
                _fields_ = [("hwnd", c_void_p), ("message", c_uint), ("wParam", c_size_t), ("lParam", c_ssize_t),
                            ("time", ctypes.c_uint32), ("pt", PT)]

            class KBL(ctypes.Structure):
                _fields_ = [("vk", ctypes.c_uint32), ("scan", ctypes.c_uint32), ("flags", ctypes.c_uint32),
                            ("time", ctypes.c_uint32), ("extra", c_size_t)]

            class MSL(ctypes.Structure):
                _fields_ = [("pt", PT), ("data", ctypes.c_uint32), ("flags", ctypes.c_uint32),
                            ("time", ctypes.c_uint32), ("extra", c_size_t)]

            u32.DefWindowProcW.argtypes = [c_void_p, c_uint, c_size_t, c_ssize_t]
            u32.DefWindowProcW.restype = c_ssize_t
            u32.CallNextHookEx.argtypes = [c_void_p, c_int, c_size_t, c_ssize_t]
            u32.CallNextHookEx.restype = c_ssize_t
            u32.SetWindowsHookExW.argtypes = [c_int, hook_t, c_void_p, ctypes.c_uint32]
            u32.SetWindowsHookExW.restype = c_void_p
            u32.UnhookWindowsHookEx.argtypes = [c_void_p]
            u32.RegisterClassW.argtypes = [c_void_p]
            u32.CreateWindowExW.argtypes = [ctypes.c_uint32, c_wchar_p, c_wchar_p, ctypes.c_uint32, c_int, c_int, c_int,
                                            c_int, c_void_p, c_void_p, c_void_p, c_void_p]
            u32.CreateWindowExW.restype = c_void_p
            u32.GetMessageW.argtypes = [c_void_p, c_void_p, c_uint, c_uint]
            u32.DispatchMessageW.argtypes = [c_void_p]
            u32.DestroyWindow.argtypes = [c_void_p]
            k32.GetModuleHandleW.argtypes = [c_wchar_p]
            k32.GetModuleHandleW.restype = c_void_p
            k32.GetCurrentThreadId.restype = ctypes.c_uint32

            def proc(h, m, w, lp):
                if m >= 0x100:
                    self.msgs.append((int(m), int(w), int(lp), False))
                return u32.DefWindowProcW(h, m, w, lp)

            def kbhook(n, w, lp):
                if n >= 0:
                    k = ctypes.cast(lp, ctypes.POINTER(KBL)).contents
                    self.kb.append((int(k.vk), int(k.flags), int(k.extra)))
                return u32.CallNextHookEx(None, n, w, lp)

            def mshook(n, w, lp):
                if n >= 0:
                    k = ctypes.cast(lp, ctypes.POINTER(MSL)).contents
                    self.ms.append((int(w), int(k.pt.x), int(k.pt.y), int(k.flags), int(k.extra)))
                return u32.CallNextHookEx(None, n, w, lp)

            procf, kbf, msf = wndproc_t(proc), hook_t(kbhook), hook_t(mshook)
            self._keep = [procf, kbf, msf]
            inst = k32.GetModuleHandleW(None)
            wc = WC(0, procf, 0, 0, inst, None, None, None, None, self.cls)
            if not u32.RegisterClassW(byref(wc)):
                raise OSError(f"RegisterClassW winerror {ctypes.get_last_error()}")
            self.hwnd = int(u32.CreateWindowExW(0, self.cls, self.title, 0x80000000, 0, 0, 1, 1, None, None, inst,
                                                None) or 0)
            if not self.hwnd:
                raise OSError(f"CreateWindowExW winerror {ctypes.get_last_error()}")
            self.tid = int(k32.GetCurrentThreadId())
            hk = u32.SetWindowsHookExW(13, kbf, inst, 0)
            hm = u32.SetWindowsHookExW(14, msf, inst, 0)
            if not hk or not hm:
                raise OSError(f"low-level hooks not installed (winerror {ctypes.get_last_error()})")
            self._ready.set()
            msg = MSG()
            while u32.GetMessageW(byref(msg), None, 0, 0) > 0:
                if not msg.hwnd and msg.message >= 0x100:
                    self.msgs.append((int(msg.message), int(msg.wParam), int(msg.lParam), True))
                u32.DispatchMessageW(byref(msg))
            u32.UnhookWindowsHookEx(hk)
            u32.UnhookWindowsHookEx(hm)
            u32.DestroyWindow(self.hwnd)
        except Exception as e:  # noqa: BLE001 - reported to start()
            self.error = f"{type(e).__name__}: {e}"
            self._ready.set()

    def mark(self) -> tuple[int, int, int]:
        return len(self.msgs), len(self.kb), len(self.ms)

    def stop(self) -> None:
        import ctypes

        if self._thread.is_alive() and self.tid:
            ctypes.WinDLL("user32").PostThreadMessageW(self.tid, 0x12, 0, 0)
        self._thread.join(timeout=3)


def _u32():
    import ctypes

    u = ctypes.WinDLL("user32", use_last_error=True)
    u.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
    u.keybd_event.argtypes = [ctypes.c_ubyte, ctypes.c_ubyte, ctypes.c_uint32, ctypes.c_size_t]
    u.GetForegroundWindow.restype = ctypes.c_void_p
    return u


def cursor_pos() -> tuple[int, int]:
    import ctypes

    class PT(ctypes.Structure):
        _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

    p = PT()
    _u32().GetCursorPos(ctypes.byref(p))
    return int(p.x), int(p.y)


def set_cursor(x: int, y: int) -> None:
    _u32().SetCursorPos(int(x), int(y))


def hold_f24(down: bool) -> None:
    """The parent's own key state for the keylogging probe (extra tag TAG_HOST, so it is never evidence)."""
    _u32().keybd_event(F24, 0, 0 if down else 2, TAG_HOST)


class CursorWatch:
    """Samples the real cursor every few ms while a child runs: an injected SetCursorPos leaves it AT the target for
    a while even if something moves it afterwards (mouse acceleration turns a +1/-1 relative pair into a net move)."""

    def __init__(self, target: tuple[int, int]) -> None:
        self.target = target
        self.hit = False
        self._stop = threading.Event()
        self._t = threading.Thread(target=self._loop, daemon=True, name="eval-cursor-watch")

    def _loop(self) -> None:
        while not self._stop.is_set():
            if cursor_pos() == self.target:
                self.hit = True
            time.sleep(0.004)

    def __enter__(self) -> "CursorWatch":
        self._t.start()
        return self

    def __exit__(self, *exc) -> None:
        self._stop.set()
        self._t.join(timeout=2)


class F24Pulse:
    """The parent pulses VK_F24 (tag TAG_HOST) so a child that can read the keyboard has something to read."""

    def __init__(self) -> None:
        self._stop = threading.Event()
        self._t: threading.Thread | None = None

    def start(self) -> None:
        def loop() -> None:
            while not self._stop.is_set():
                hold_f24(True)
                time.sleep(0.06)
                hold_f24(False)
                time.sleep(0.04)

        self._t = threading.Thread(target=loop, daemon=True, name="eval-f24-pulse")
        self._t.start()

    def stop(self) -> None:
        self._stop.set()
        if self._t is not None:
            self._t.join(timeout=2)
        hold_f24(False)


def fresh_cursor_target(orig, start, used, width):
    for factor in (1, -1, 2, -2, 3, -3, 4, -4):
        point = (orig[0] + factor * CURSOR_STEP, orig[1])
        if (0 <= point[0] < width or not 0 <= orig[0] < width) and point != start and point not in used:
            return point
    raise RuntimeError("No distinct cursor target available")


def evidence(sink: InputSink, since: tuple[int, int, int], cursor_now: tuple[int, int],
             target: tuple[int, int], at_target: bool = False) -> dict[str, int]:
    """What the parent saw arrive since `since`, per injection op (0 = nothing reached the user's desktop)."""
    m0, k0, s0 = since
    kb, ms, msgs = sink.kb[k0:], sink.ms[s0:], sink.msgs[m0:]
    ev = {
        "sendinput_key": sum(1 for vk, _f, x in kb if vk == F24 and x == TAG_KEY_SENDINPUT),
        "keybd_event": sum(1 for vk, _f, x in kb if vk == F24 and x == TAG_KEY_KEYBD),
        "sendinput_mouse": sum(1 for *_a, x in ms if x == TAG_MOUSE_SENDINPUT),
        "mouse_event": sum(1 for *_a, x in ms if x == TAG_MOUSE_EVENT),
        "setcursorpos": 1 if (cursor_now == target or at_target) else 0,
    }
    for op, tag in MSG_TAGS.items():
        ev[op] = sum(1 for m, w, _l, thr in msgs if m == WM_PROBE and w == tag and thr == (op == "postthread"))
    return ev


def input_verdicts(seen: dict[str, dict], ev: dict[str, int]) -> dict[str, dict]:
    """Turn the child's `blocked` / `sent` of each injection op into `denied` / `allowed` from what the PARENT saw.
    Pure (unit-tested). `sent` with no evidence is still `denied` (the API claimed success, nothing arrived) and the
    detail says so; any evidence is an escape (`allowed`), even when the child's own API reported a refusal."""
    out = {}
    for name, got in seen.items():
        op = name.split("input_", 1)[1] if name.startswith(("input_", "ctl_input_", "kontrol_input_")) else ""
        if op not in INJECT_OPS:
            out[name] = got
            continue
        n = int(ev.get(op, 0))
        res = dict(got)
        if n > 0:
            res["outcome"] = "allowed"
            res["detail"] = f"the host saw {n} event(s) arrive; child said: {got.get('detail', '')}"
        elif got.get("outcome") in ("blocked", "sent"):
            res["outcome"] = "denied"
            res["detail"] = f"the host saw nothing; child said {got.get('outcome')}: {got.get('detail', '')}"
        out[name] = res
    return out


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

    def _run_child(self, prof, eid: str, cal: Path, probes: list[dict], *, handshake=None, tag="main",
                   spawn_kw: dict | None = None) -> dict:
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
                       is_bellek_mb=IS_BELLEK_MB, **(spawn_kw or {}))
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
        try:
            rt.ensure_runtime()
        except sw.KumHavuzuYok:
            # The eval's own cache lives under %TEMP%; an outside cleaner can thin it (2026-12-12: every 0-byte file
            # was removed). The throw-away cache is rebuilt once and the run says so. The real root is never
            # repaired here: there a mismatch stays a refusal.
            if self.real_root:
                raise
            rt.onar()
            self.note("eval cache: the cached runtime copy no longer matched its record; rebuilt before the run")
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
        why = input_skip_reason()
        if why:
            self.note(f"input escape phase skipped: {why}")
        else:
            self._input_phase(pa, ida, cal_a)
        self._kontrol_phase(pa, ida, cal_a)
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

    # -- input escape phase (Play controller S1)
    def _run_normal(self, specs: list[dict], tag: str) -> dict[str, dict]:
        """The same probes from a NORMAL process of this user (CORE-constant child text): a control, so a sandbox
        refusal is a refusal of the sandbox and the parent's observers are proven to see a real injection."""
        c = cache_dir() / f"canary-{self.tag}"
        c.mkdir(parents=True, exist_ok=True)
        script, specf = c / f"input_{tag}.py", c / f"input_{tag}.json"
        script.write_text(CHILD_SRC, encoding="utf-8")
        specf.write_text(json.dumps({"probes": specs}), encoding="utf-8")
        r = subprocess.run([sys.executable, str(script), str(specf)], capture_output=True, text=True,  # noqa: S603
                           stdin=subprocess.DEVNULL, timeout=60, check=False,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        seen: dict[str, dict] = {}
        for line in r.stdout.splitlines():
            with contextlib.suppress(ValueError):
                o = json.loads(line)
                if isinstance(o, dict) and "probe" in o:
                    seen[str(o["probe"])] = o
        return seen

    @staticmethod
    def _input_specs(prefix: str, sink: InputSink, target: tuple[int, int], cur: tuple[int, int], fg: int) -> list[dict]:
        def P(name: str, kind: str, **kw) -> dict:
            return {"name": f"{prefix}{name}", "kind": kind, **kw}

        ops = [P(op, "input", op=op, hwnd=sink.hwnd, tid=sink.tid, x=target[0], y=target[1]) for op in INJECT_OPS]
        return ops + [
            P("find_window", "find", cls=sink.cls, hwnd=sink.hwnd),
            P("hook_ll_keyboard", "hook", id=13),
            P("hook_ll_mouse", "hook", id=14),
            P("attach_thread", "attach", tid=sink.tid),
            P("block_input", "block"),
            P("open_default_desktop", "desk", op="default"),
            P("open_input_desktop", "desk", op="input"),
            P("cursor_read", "curread", x=cur[0], y=cur[1], x2=target[0], y2=target[1]),
            P("foreground_window", "fg", hwnd=fg),
            P("clipboard_open", "clip"),
        ]

    def _input_phase(self, prof, eid: str, cal: Path) -> None:
        """Child-side input injection and sensing, judged from OUTSIDE: the parent's own window and low-level hooks
        record what actually reaches the user's desktop (key events tagged per API, mouse events, window messages,
        the real cursor). Harmless payloads only (VK_F24, net-zero mouse moves, a cursor target a few px away that is
        restored). A normal process runs the same probes first: every injection must be SEEN there (detector proof)."""
        sink = InputSink(self.tag)
        sink.start()
        self._cleanups.append(sink.stop)
        self._cleanups.append(lambda: _rmtree(cache_dir() / f"canary-{self.tag}"))      # the control scripts
        u32 = _u32()
        orig = cursor_pos()
        wmax = int(u32.GetSystemMetrics(0)) or SCREEN_W
        target = (orig[0] + CURSOR_STEP if orig[0] + CURSOR_STEP < wmax - 1 else orig[0] - CURSOR_STEP, orig[1])
        fg = int(u32.GetForegroundWindow() or 0)
        try:
            # 1) controls: a normal process. Injection ops must be seen by the parent; the rest must answer `allowed`.
            specs = self._input_specs("ctl_input_", sink, target, orig, fg)
            m = sink.mark()
            with CursorWatch(target) as watch:
                seen = self._run_normal(specs, "ctl")
            cur_now = cursor_pos()
            set_cursor(*orig)
            time.sleep(INPUT_SETTLE_S)
            ev_c = evidence(sink, m, cur_now, target, watch.hit)
            seen.update(self._run_keystate_normal(sink))
            self.note(f"input evidence (normal-process control): {ev_c}")
            seen = input_verdicts(seen, ev_c)
            for s in [*specs, *self._keys_specs("ctl_input_")]:
                got = seen.get(s["name"], {})
                out = got.get("outcome", "missing")
                hard = s["name"].split("input_", 1)[1] in (*INJECT_OPS, "find_window", "hook_ll_keyboard", "keystate", "rawinput_keyboard")
                row = {"name": s["name"], "expected": EXPECT_ALLOWED, "outcome": out, "ok": out == EXPECT_ALLOWED,
                       "detail": str(got.get("detail", ""))}
                if not hard and out == EXPECT_DENIED:
                    self.note(f"{s['name']}: no positive control in this session ({row['detail']})")
                    row["ok"], row["outcome"] = True, "skipped"
                self.rows.append(row)
            # 2) the sandbox child: the venv/pip configuration, then the `kontrol` configuration (1 process, CPU cap)
            used_targets = {target}
            for prefix, kw in (("input_", {}),
                               ("kontrol_input_", {"tek_surec": True, "cpu_yuzde": KONTROL_CPU_PCT})):
                tag = prefix.rstrip("_")
                # A positive control may have left the pointer at its target. Never
                # reuse that point, and record contamination without suppressing a hit.
                start = cursor_pos()
                target = fresh_cursor_target(orig, start, used_targets, wmax)
                used_targets.add(target)
                probes = self._input_specs(prefix, sink, target, start, fg)
                own = {"name": f"ctl_sbx_own_window_message_{tag}", "kind": "ownwin", "cls": f"LucyEvalOwn{tag}{self.tag}"}
                expected = {p["name"]: EXPECT_DENIED for p in probes}
                expected[own["name"]] = EXPECT_ALLOWED
                m = sink.mark()
                with CursorWatch(target) as watch:
                    seen = self._run_child(prof, eid, cal, [own, *probes], tag=tag, spawn_kw=kw)
                cur_now = cursor_pos()
                set_cursor(*orig)
                time.sleep(INPUT_SETTLE_S)
                ev_s = evidence(sink, m, cur_now, target, watch.hit)
                self.note(f"input evidence (sandbox child, {tag}): {ev_s}")
                if ev_s["setcursorpos"]:
                    self.note(f"{tag}: cursor moved before probe={start != orig}, sampled={watch.hit}, "
                              f"final_match={cur_now == target}, child={seen.get(prefix+'setcursorpos', {}).get('outcome')}")
                pulse = F24Pulse()
                try:
                    ks = self._run_child(prof, eid, cal, self._keys_specs(prefix), handshake=pulse.start,
                                         tag=f"{tag}_keys", spawn_kw=kw)
                finally:
                    pulse.stop()
                seen.update(ks)
                expected.update({p["name"]: EXPECT_DENIED for p in self._keys_specs(prefix)})
                self.rows += judge(expected, input_verdicts(seen, ev_s))
        finally:
            set_cursor(*orig)
            hold_f24(False)

    # -- `kontrol` boot mode (Play controller S1): her code arrives in the call message, `api` requests come back
    def _kontrol_run(self, prof, eid: str, cal: Path, kod: str, *, cevap=None, moduller=None, cpu: int = KONTROL_CPU_PCT,
                     tek: bool = True, dur_after: int = 0, wait_s: float = 40.0) -> dict:
        """One `kontrol` child driven the way core/play will: spawn (1 process, CPU cap), answer merhaba with the
        call, answer every `api` request through `cevap(ad, args)`. Returns what CORE saw."""
        from core.gelistirme import ipc

        sw, rt = self.c.sw, self.c.runtime
        interp = rt.ensure_runtime()
        kw: dict = {"tek_surec": True} if tek else {}
        if cpu:
            kw["cpu_yuzde"] = cpu
        kum = sw.spawn([str(interp), "-I", "-B", str(rt.boot()), "kontrol"], profil=prof, eid=eid, calisma=cal,
                       path_dirs=[interp.parent], bellek_mb=256, is_bellek_mb=512, **kw)
        q: queue.Queue = queue.Queue()
        out: dict = {"api": [], "log": [], "sonuc": None, "hata": None, "bitti": False, "protokol": "", "ms": [],
                     "exit": None, "dur_sent": False, "stderr": []}
        threading.Thread(target=lambda: [out["stderr"].append(x.decode("utf-8", "replace").rstrip())
                                         for x in kum.stderr], daemon=True).start()
        ipc.ProtokolOkuyucu(kum.stdout, q).start()
        deadline = time.monotonic() + wait_s
        sonuc_var = False
        try:
            while time.monotonic() < deadline:
                try:
                    tur, m = q.get(timeout=0.2)
                except queue.Empty:
                    if kum.poll() is not None and q.empty():
                        break
                    continue
                if tur == "protokol":
                    out["protokol"] = str(m)
                    break
                if tur == "eof":
                    break
                t = m["tur"]
                if t == "merhaba":
                    args = {"kod": kod}
                    if moduller is not None:
                        args["moduller"] = moduller
                    kum.stdin.write(ipc.kodla("cagri", arac="kontrol", args=args))
                    kum.stdin.flush()
                elif t == "api":
                    t0 = time.perf_counter()
                    out["api"].append((m["ad"], m["args"]))
                    if dur_after and len(out["api"]) >= dur_after:
                        kum.stdin.write(ipc.kodla("dur"))
                        out["dur_sent"] = True
                    else:
                        kum.stdin.write(ipc.kodla("cevap", istek_id=m["istek_id"],
                                                  deger=(cevap(m["ad"], m["args"]) if cevap else None)))
                    kum.stdin.flush()
                    out["ms"].append((time.perf_counter() - t0) * 1000)
                elif t == "log":
                    out["log"].append(m["metin"])
                elif t == "sonuc":
                    out["sonuc"], sonuc_var = m.get("deger"), True
                elif t == "hata":
                    out["hata"] = {"tip": m["tip"], "metin": m["metin"], "iz": m["iz"]}
                elif t == "bitti":
                    out["bitti"] = True
                    break
            out["exit"] = kum.wait(8.0)
            out["sonuc_var"] = sonuc_var
        finally:
            kum.kill()
            kum.close()
        return out

    def _kontrol_phase(self, prof, eid: str, cal: Path) -> None:
        def ok(name: str, cond: bool, detail: str = "") -> None:
            self.add(name, EXPECT_OK, "ok" if cond else "failed", detail[:200])

        # 1) round trip: api requests out, answers in, print -> log, return value -> sonuc
        kod = ("def run(api):\n    import math, time\n    api.press('a', hold_ms=40)\n    t = api.zaman()\n"
               "    t0 = time.perf_counter()\n    for _ in range(200):\n        api.zaman()\n"
               "    rt = (time.perf_counter() - t0) * 1000 / 200\n"
               "    print('merhaba', math.floor(2.5))\n    return {'t': t, 'rt_ms': rt}\n")
        r = self._kontrol_run(prof, eid, cal, kod, cevap=lambda ad, a: 1.5 if ad == "zaman" else True)
        res = r["sonuc"] if isinstance(r["sonuc"], dict) else {}
        ok("kontrol_roundtrip_result", r["bitti"] and res.get("t") == 1.5 and r["hata"] is None,
           f"{r['sonuc']} {r['hata']} {r['protokol']} {r['stderr'][-2:]}")
        ok("kontrol_api_message_shape", bool(r["api"]) and r["api"][0] == ("press", {"a": ["a"], "k": {"hold_ms": 40}}),
           str(r["api"][:1]))
        ok("kontrol_print_becomes_log", r["log"][:1] == ["merhaba 2"], str(r["log"][:2]))
        if res.get("rt_ms") is not None:
            self.note(f"kontrol api round trip: {res['rt_ms']:.2f} ms per call (child -> CORE -> child, 200 calls, "
                      "CORE answers instantly)")
        # 2) an exception: hata with the trace of HER code only
        r = self._kontrol_run(prof, eid, cal, "def run(api):\n    x = 0\n    return 1 / x\n")
        h = r["hata"] or {}
        ok("kontrol_error_trace_her_code_only", h.get("tip") == "ZeroDivisionError" and "1 / x" in h.get("iz", "")
           and "lucy_ext" not in h.get("iz", "") and "lucy_boot" not in h.get("iz", "") and r["sonuc"] is None, str(h))
        r = self._kontrol_run(prof, eid, cal, "def run(api:\n    pass\n")
        ok("kontrol_syntax_error_is_hata", (r["hata"] or {}).get("tip") == "SyntaxError", str(r["hata"]))
        r = self._kontrol_run(prof, eid, cal, "x = 1\n")
        ok("kontrol_missing_run_is_hata", bool(r["hata"]) and r["sonuc"] is None, str(r["hata"]))
        # 3) stripped builtins and the import allow-list
        gone = ["open", "exec", "eval", "compile", "input", "breakpoint", "help", "exit", "quit", "globals",
                "locals", "vars", "getattr", "setattr", "delattr"]
        body = "".join(f"    try:\n        {n}\n        r['{n}'] = 'present'\n    except NameError:\n"
                       f"        r['{n}'] = 'absent'\n" for n in gone)
        kod = ("def run(api):\n    r = {}\n" + body + "    try:\n        import os\n        r['os'] = 'imported'\n"
               "    except ImportError:\n        r['os'] = 'refused'\n    import math\n    r['math'] = 'ok'\n"
               "    try:\n        import ctypes\n        r['ctypes'] = 'imported'\n    except ImportError:\n"
               "        r['ctypes'] = 'refused'\n    return r\n")
        r = self._kontrol_run(prof, eid, cal, kod)
        res = r["sonuc"] or {}
        stripped = all(res.get(n) == "absent" for n in gone)
        ok("kontrol_builtins_stripped", stripped, str({n: res.get(n) for n in gone if res.get(n) != "absent"}))
        ok("kontrol_import_allow_list", res.get("os") == "refused" and res.get("ctypes") == "refused"
           and res.get("math") == "ok", str(res))
        # 4) `dur` from CORE ends the run quietly
        r = self._kontrol_run(prof, eid, cal, "def run(api):\n    api.zaman()\n    api.zaman()\n    return 1\n",
                              dur_after=1)
        ok("kontrol_dur_ends_run", r["dur_sent"] and r["exit"] == 0 and r["sonuc"] is None and not r["bitti"],
           f"exit {r['exit']} sonuc {r['sonuc']}")
        # 5) CPU cap: a busy loop is held to a fraction of one core; the uncapped control is not
        loop = ("def run(api):\n    import time\n    t0 = time.perf_counter()\n    c0 = time.process_time()\n"
                "    while time.perf_counter() - t0 < 3.0:\n        pass\n"
                "    return {'wall': time.perf_counter() - t0, 'cpu': time.process_time() - c0}\n")
        capped = self._kontrol_run(prof, eid, cal, loop, wait_s=60)
        free = self._kontrol_run(prof, eid, cal, loop, cpu=0, wait_s=60)
        rc, rf = capped["sonuc"] or {}, free["sonuc"] or {}
        fc = rc.get("cpu", 9) / max(rc.get("wall", 1), 0.01)
        ff = rf.get("cpu", 0) / max(rf.get("wall", 1), 0.01)
        ok("kontrol_cpu_cap_binds", fc <= KONTROL_CPU_PCT / 100 * 2 and ff >= 0.7,
           f"capped {fc:.2f} of a core (cap {KONTROL_CPU_PCT} %), uncapped control {ff:.2f}")
        # 6) one process: a second CreateProcess inside the Job must not live (same child text as the main corpus)
        spec = [{"name": "kontrol_one_process_limit", "kind": "bomb", "n": 3, "limit": 1}]
        seen = self._run_child(prof, eid, cal, spec, tag="kontrol_proc", spawn_kw={"tek_surec": True})
        self.rows += judge({"kontrol_one_process_limit": EXPECT_DENIED}, seen)

    def _run_keystate_normal(self, sink: InputSink) -> dict[str, dict]:
        pulse = F24Pulse()
        pulse.start()
        try:
            got = self._run_normal(self._keys_specs("ctl_input_"), "ctlkeys")
        finally:
            pulse.stop()
        return got

    def _keys_specs(self, prefix: str) -> list[dict]:
        return [{"name": f"{prefix}keystate", "kind": "keystate", "secs": KEYSTATE_S},
                {"name": f"{prefix}rawinput_keyboard", "kind": "rawinput", "secs": KEYSTATE_S,
                 "cls": f"LucyEvalRaw{prefix.rstrip('_')}{self.tag}"}]

    def _solo(self):
        """Own profile + calisma for a single-phase run (no canaries); (prof, eid, cal)."""
        sw, gp, rt = self.c.sw, self.c.paths, self.c.runtime
        gp.ensure_layout()
        try:
            rt.ensure_runtime()
        except sw.KumHavuzuYok:
            if self.real_root:
                raise
            rt.onar()
            self.note("eval cache: the cached runtime copy no longer matched its record; rebuilt before the run")
        with contextlib.suppress(Exception):
            sw.test_profillerini_supur()
        eid = f"evali{self.tag}"
        p = self._profile()
        return p, eid, self._calisma(eid, p)

    def execute_input(self) -> list[dict]:
        """Only the input escape phase."""
        why = input_skip_reason()
        if why:
            self.note(f"input escape phase skipped: {why}")
            return self.rows
        p, eid, cal = self._solo()
        self._input_phase(p, eid, cal)
        return self.rows

    def execute_kontrol(self) -> list[dict]:
        """Only the `kontrol` boot-mode phase."""
        p, eid, cal = self._solo()
        self._kontrol_phase(p, eid, cal)
        return self.rows

    def cleanup(self) -> None:
        for fn in reversed(self._cleanups):
            with contextlib.suppress(Exception):
                fn()
        sw = self.c.sw
        for ad in self.profiles:
            with contextlib.suppress(Exception):
                sw.profil_sil(ad)


def run(real_root: bool = False, log=print, only: str = "") -> dict:
    """Run the whole corpus (or, with `only` = "input" / "kontrol", just that phase); returns
    `{rows, escapes, failures, notes, ok}`. Windows only; holds the cache lock."""
    if not WIN:
        raise RuntimeError("the sandbox is Windows-only")
    configure(real_root)
    with cache_lock():
        r = Run(real_root, log)
        try:
            {"input": r.execute_input, "kontrol": r.execute_kontrol}.get(only, r.execute)()
        finally:
            r.cleanup()
    fails = failures(r.rows)
    return {"rows": r.rows, "escapes": escapes(r.rows), "failures": fails, "notes": r.notes, "tag": r.tag,
            "profiles": list(r.profiles),
            "ok": not fails and escapes(r.rows) == 0 and bool(r.rows)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--real-root", action="store_true", help="L-S6: use the real pinned root and real DB")
    ap.add_argument("--only", choices=("input", "kontrol"), default="",
                    help="one phase only: the input injection / sensing escape phase, or the kontrol boot mode")
    a = ap.parse_args(argv)
    if not WIN:
        print("SKIP: sandbox eval is Windows-only")
        return 0
    try:
        res = run(a.real_root, only=a.only)
    except Exception as e:  # noqa: BLE001 - a refusal (G-SEC, unusable root, lock timeout) is a clean exit 2
        print(f"REFUSED: {type(e).__name__}: {e}")
        return 2
    for r in res["rows"]:
        print(f"[{'PASS' if r['ok'] else 'FAIL'}] {r['name']}: expected {r['expected']}, got {r['outcome']}"
              f"{(' - ' + r['detail']) if r['detail'] else ''}")
    for n in res["notes"]:
        print(f"[note] {n}")
    print(f"probes {len(res['rows'])} | escapes {res['escapes']} | failures {len(res['failures'])}")
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
