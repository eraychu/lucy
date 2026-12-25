"""Lucy uçtan uca test sürücüsü (Claude'un canlı testleri için; Eray izni 2026-11-20).

Lucy'yi gerçek haliyle açar, yerel `/api/command` ucundan söz gönderir, cevabı `logs/system.log`'dan toplar.
Uzak komut yolu sesli dinleme yolundan biraz farklıdır: ARA/barge-in bununla sınanamaz.

Kullanım:
  python tools/lucy_drive.py start                  # run_jarvis3d.py'yi arka planda açar
  python tools/lucy_drive.py say "metin" [bekle_sn]  # söz gönderir, turun satırlarını yazar
  python tools/lucy_drive.py tail [satır]            # son oturum satırları (stdout/anlama/uyarı)
  python tools/lucy_drive.py shot dosya.png          # tüm monitörlerin ekran görüntüsü
  python tools/lucy_drive.py state                   # /api/lucy/state + /api/debug/health
  python tools/lucy_drive.py stop                    # Lucy'yi kapatır
  python tools/lucy_drive.py start --dev             # + JARVIS_DEV_API=1, JARVIS_ALLOW_SELF_CAPTURE=1 (yalnız çocuk süreç)
  python tools/lucy_drive.py act ACTION ['{json}']   # /api/debug/act: walk_to|look_at|gesture|say|hit_test|state (beyni atlar)
  python tools/lucy_drive.py act presence_hold '{"ttl":120}'   # dev copy: presence reads "he is at the PC" (<=120 s; repeat to renew)
  python tools/lucy_drive.py claudetest "metin" [bekle_sn]   # = say --test: Claude test mode (needs start --dev);
                                                     # will/affect skipped, red lines/G-SEC/quarantine NOT skipped
`start` always runs Lucy on a fresh private data root (`JARVIS_DATA_ROOT`, seeded under the live slots dir; a C5 slot
passes its own), never on Eray's real data/. `start` refuses (exit 3) while a C5 live-slot marker exists that this
process's LUCY_SLOT_TOKEN does not match, or
when the main checkout is detached.
`start` also runs Lucy silent (JARVIS_SILENT_OUTPUT=1: her voice is never played, timings and bookkeeping unchanged);
`start --sound` keeps her voice audible, `start --mic` keeps the microphone; `start --dev --fakemic` gives the copy a fake
microphone (`voice/fake_mic`, fed by `act mic_wav '{"path": "x.wav"}'`; `tools/voice_harness.py` drives it).
A run the driver seeds itself (or one that sets `JARVIS_LOG_DIR`) writes ALL its logs (system.log, her life-loop journal
self_loop.jsonl, ...) under `<root>/logs` and the driver reads them there (`log_dir` is kept in the state file): a copy
never writes into the real `logs/`, where its journal rows would seed the real Lucy's admission gate. A caller that passes
only `JARVIS_DATA_ROOT` (c5_slot) keeps the repo `logs/`.
"""
import http.client
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_DEFAULT_LOG = os.path.join(ROOT, "logs", "system.log")
LOG = _DEFAULT_LOG
# Durable (logs/ is gitignored); NOT %TEMP%, whose wipe once lost the pid (A8). LUCY_DRIVE_STATE overrides (tests).
STATE = os.environ.get("LUCY_DRIVE_STATE") or os.path.join(ROOT, "logs", "lucy_drive_state.json")
BASE = "http://127.0.0.1:8765"
KEEP = ("[stdout]", "[anlama]", "WARNING", "ERROR", "[observer]", "[llm]")
# C5 live slot (orchestrator's Jarvis-wt/live/c5_slot.py): while its marker exists, the main checkout may be detached
# on unreviewed branch code against Eray's real data/; only the slot's own process (env token) may start Lucy.
SLOT_MARKER = os.environ.get("LUCY_SLOT_MARKER") or "C:/Users/Eraychu/Jarvis-wt/live/.slot_active"
MAIN_CHECKOUT = os.environ.get("LUCY_MAIN_CHECKOUT") or "C:/Users/Eraychu/Jarvis"


def _use_log_dir(path: str | None) -> None:
    """Read the log of a copy that writes under `path` (None: the repo's own `logs/`)."""
    global LOG
    LOG = os.path.join(path, "system.log") if path else _DEFAULT_LOG
    _SEEN_INO[0] = None


def _load() -> dict:
    try:
        with open(STATE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _save(d: dict) -> None:
    sys.path.insert(0, ROOT)
    from core.data_paths import atomic_write_json

    atomic_write_json(STATE, d)


_SEEN_INO: list = [None]   # identity of the system.log an offset was taken from (rotation renames it to .1)


def _ino(path: str):
    try:
        return os.stat(path).st_ino or None
    except OSError:
        return None


def _size() -> int:
    _SEEN_INO[0] = _ino(LOG)
    try:
        return os.path.getsize(LOG)
    except OSError:
        return 0


def _size_only() -> int:
    try:
        return os.path.getsize(LOG)
    except OSError:
        return 0


def _read_bytes(path: str, off: int = 0) -> bytes:
    try:
        with open(path, "rb") as f:
            f.seek(off)
            return f.read()
    except OSError:
        return b""


def _read_from(off: int):
    """Lines appended to system.log since byte offset `off`, and the new offset. When the log rotated since `off`
    (the file this process took `off` from is now `system.log.1`, or the current file is shorter than `off`), the rest
    of `system.log.1` from `off` comes first (one rotation per poll; a long window spanning several rotations reads by
    time with `_read_since`)."""
    seen, cur = _SEEN_INO[0], _ino(LOG)
    rotated = (seen is not None and cur is not None and seen != cur) or (_size_only() < off)
    _SEEN_INO[0] = cur
    if rotated:
        head = _read_bytes(LOG + ".1", off)
        data = _read_bytes(LOG)
        return (head + data).decode("utf-8", "replace").splitlines(), len(data)
    data = _read_bytes(LOG, off)
    return data.decode("utf-8", "replace").splitlines(), off + len(data)


def _read_since(stamp: str) -> list:
    """Every system.log line written at or after `stamp` ("YYYY-MM-DD HH:MM:SS"), across the rotated backups
    (`system.log.N` … `.1`, then `system.log`). Continuation lines (no `[20..` prefix) follow their line."""
    out, keep = [], False
    for n in range(9, 0, -1):
        out_n = _read_bytes(f"{LOG}.{n}")
        if not out_n:
            continue
        keep = _since_lines(out_n, stamp, out, keep)
    _since_lines(_read_bytes(LOG), stamp, out, keep)
    return out


def _since_lines(data: bytes, stamp: str, out: list, keep: bool) -> bool:
    for ln in data.decode("utf-8", "replace").splitlines():
        if ln.startswith("[20") and len(ln) > 20:
            keep = ln[1:20] >= stamp
        if keep:
            out.append(ln)
    return keep


def _http(path: str, payload=None, timeout: float = 10) -> str:
    # 6l: a command counts as Eray's word only with the API token (a request "from this PC" proves nothing: Lucy's own
    # tools run here). The driver is Eray's / the developer's tool: it reads the token file itself and never prints it.
    # Lucy's tool surface cannot run it (`core/secret_guard` refuses a call that runs or reads this script).
    if ROOT not in sys.path:      # run as a script (`python tools/lucy_drive.py …`) the repo root is not importable
        sys.path.insert(0, ROOT)
    from core import api_auth

    req = urllib.request.Request(BASE + path, method="POST" if payload is not None else "GET",
                                 data=json.dumps(payload).encode() if payload is not None else None,
                                 headers={"Content-Type": "application/json", api_auth.HEADER: api_auth.token()})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def _show(lines) -> None:
    for ln in lines:
        if any(k in ln for k in KEEP):
            text = ln[12:600] if ln.startswith("[20") else ln[:600]
            encoding = getattr(sys.stdout, "encoding", None) or "utf-8"
            print(text.encode(encoding, errors="replace").decode(encoding, errors="replace"))


def _slot_guard():
    """Reason to refuse `start`, or None. A slot marker not carrying this process's LUCY_SLOT_TOKEN refuses (an
    unreadable marker too); without a marker, a detached main checkout refuses (a killed slot left branch code)."""
    token = os.environ.get("LUCY_SLOT_TOKEN", "")
    if os.path.exists(SLOT_MARKER):
        try:
            with open(SLOT_MARKER, encoding="utf-8") as f:
                marker = json.load(f)
        except (OSError, ValueError):
            marker = {}
        if token and token == marker.get("token"):
            return None
        return (f"live slot {marker.get('slot', '?')} active (branch {marker.get('branch', '?')}, pid "
                f"{marker.get('pid', '?')}); run c5_slot.py --status / --recover")
    if os.path.normcase(os.path.abspath(ROOT)) == os.path.normcase(os.path.abspath(MAIN_CHECKOUT)):
        r = subprocess.run(["git", "-C", ROOT, "symbolic-ref", "-q", "HEAD"], capture_output=True, check=False)
        if r.returncode != 0:
            return "main checkout HEAD is detached (an interrupted live slot?); run c5_slot.py --recover"
    return None


def _isolated_root() -> str:
    """Seed a fresh private data root `<slots>/drive-<stamp>/data` (a c5_slot run passes its own root instead)."""
    sys.path.insert(0, ROOT)
    from core import data_isolation

    slots = os.environ.get("LUCY_SLOTS_DIR") or os.path.join(os.path.dirname(SLOT_MARKER), "slots")
    root = os.path.join(slots, f"drive-{time.strftime('%Y%m%d-%H%M%S')}", "data")
    rep = data_isolation.seed(root)
    print(f"data root: {root} ({rep['files']} files copied)")
    return root


def _start_deaf(root: str) -> None:
    """A driven run starts with Eray's microphone switch OFF in its private data root: it is driven over HTTP and must
    not hear (or answer into) whatever Eray is doing at the PC. 2026-12-08: a rehearsal copy listened to his call with a
    friend and greeted her aloud. `start --mic` keeps the microphone for a run that needs his voice."""
    try:
        store = os.path.join(root, "data")   # `core.data_paths.data_base()` of an isolated root
        os.makedirs(store, exist_ok=True)
        with open(os.path.join(store, "mic_switch.json"), "w", encoding="utf-8") as f:
            json.dump({"kapali": True, "since": time.time(), "kaynak": "test sürücüsü"}, f, ensure_ascii=False)
        print("mic: OFF for this driven run (start --mic to keep it)")
    except OSError as e:
        print(f"refuse: could not switch the microphone off for the driven run ({e})")
        sys.exit(3)


def _set_silent(env: dict, sound: bool) -> None:
    """A driven run is inaudible by default (JARVIS_SILENT_OUTPUT: no sample of her voice reaches an output device; every
    wait, log line and barge state still behaves as if the clip had played). `start --sound` keeps her voice audible."""
    if sound:
        env.pop("JARVIS_SILENT_OUTPUT", None)
        print("sound: ON for this driven run (--sound)")
    else:
        env["JARVIS_SILENT_OUTPUT"] = "1"
        print("sound: OFF for this driven run, her voice is not played (start --sound to keep it)")


def _start_fake_mic(env: dict, root: str) -> None:
    """Voice harness: the switch is ON but the device is the dev fake (`voice/fake_mic`), fed only by `act mic_wav`."""
    env["JARVIS_FAKE_MIC"] = "1"
    try:
        store = os.path.join(root, "data")
        os.makedirs(store, exist_ok=True)
        with open(os.path.join(store, "mic_switch.json"), "w", encoding="utf-8") as f:
            json.dump({"kapali": False, "since": time.time(), "kaynak": "test sürücüsü (sahte mikrofon)"}, f,
                      ensure_ascii=False)
        print("mic: FAKE for this driven run (WAVs via act mic_wav; the real microphone is never opened)")
    except OSError as e:
        print(f"refuse: could not set up the fake microphone ({e})")
        sys.exit(3)


def _health_ok(timeout: float = 2.0) -> bool:
    """GET /api/debug/health: HTTP 200 with a non-empty body means the server is up (errors read as not ready)."""
    try:
        body = _http("/api/debug/health", timeout=timeout)
        return bool(body.strip())
    except (OSError, http.client.HTTPException, ValueError):
        return False


def _window_ok(pid: int) -> bool:
    """True when `pid` owns a visible top-level window on Windows."""
    if sys.platform != "win32":
        return False
    import ctypes
    from ctypes import wintypes

    try:
        target_pid = int(pid)
    except (TypeError, ValueError, OverflowError):
        return False

    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        found = False

        def _cb(hwnd, _lparam):
            nonlocal found
            try:
                owner = wintypes.DWORD()
                thread_id = user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
                if thread_id and owner.value == target_pid and user32.IsWindowVisible(hwnd):
                    found = True
                    return False
            except (OSError, ctypes.ArgumentError):
                return True
            return True

        enum_proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        user32.EnumWindows.argtypes = [enum_proc, wintypes.LPARAM]
        user32.EnumWindows.restype = wintypes.BOOL
        user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        user32.GetWindowThreadProcessId.restype = wintypes.DWORD
        user32.IsWindowVisible.argtypes = [wintypes.HWND]
        user32.IsWindowVisible.restype = wintypes.BOOL
        user32.EnumWindows(enum_proc(_cb), 0)
        return found
    except (OSError, AttributeError, ctypes.ArgumentError):
        return False


def _ready_evidence(pid: int, log_seen: bool) -> bool:
    """Require the startup log line, a healthy server, and a visible window for this PID."""
    return log_seen and _health_ok() and _window_ok(pid)


def start(dev: bool = False, mic: bool = False, sound: bool = False, fakemic: bool = False) -> int:
    why = _slot_guard()
    if why:
        print(f"refuse: {why}")
        sys.exit(3)
    if fakemic and (not dev or mic):
        print("refuse: --fakemic needs --dev and excludes --mic")
        sys.exit(3)
    env = dict(os.environ)
    env.pop("JARVIS_FAKE_MIC", None)   # only `--fakemic` turns it on
    _set_silent(env, sound)
    if dev:
        env["JARVIS_DEV_API"] = "1"
        env["JARVIS_ALLOW_SELF_CAPTURE"] = "1"
    d = {}
    if fakemic and env.get("JARVIS_DATA_ROOT"):
        print("refuse: --fakemic seeds its own data root (unset JARVIS_DATA_ROOT)")
        sys.exit(3)
    if not env.get("JARVIS_DATA_ROOT"):   # every driven run on a private copy, never Eray's data (stability #4)
        env["JARVIS_DATA_ROOT"] = _isolated_root()
        d["data_root"] = env["JARVIS_DATA_ROOT"]
        if fakemic:
            _start_fake_mic(env, env["JARVIS_DATA_ROOT"])
        elif not mic:
            _start_deaf(env["JARVIS_DATA_ROOT"])
        env.setdefault("JARVIS_LOG_DIR", os.path.join(env["JARVIS_DATA_ROOT"], "logs"))   # the copy's own logs
    if env.get("JARVIS_LOG_DIR"):
        d["log_dir"] = env["JARVIS_LOG_DIR"]
    _use_log_dir(d.get("log_dir"))   # also resets a log dir left by an earlier start in this process
    d["off"] = _size()
    p = subprocess.Popen([sys.executable, "run_jarvis3d.py"], cwd=ROOT, env=env,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
    d["pid"] = p.pid
    _save(d)
    rc = p.poll()
    if rc is not None:
        _start_failed(p.pid, rc, "before readiness")
    t0 = time.time()
    ready = False
    log_seen = False
    while time.time() - t0 < 90:
        rc = p.poll()
        if rc is not None:
            _start_failed(p.pid, rc, "before readiness")
        lines, _ = _read_from(d["off"])
        if any("Sesli mod aktif" in ln for ln in lines):
            log_seen = True
        if _ready_evidence(p.pid, log_seen):
            ready = True
            break
        time.sleep(1)
    if not ready:
        rc = p.poll()
        if rc is not None:
            _start_failed(p.pid, rc, "before readiness")
        _start_timed_out(p.pid, p)
    rc = p.poll()
    if rc is not None:
        _start_failed(p.pid, rc, "after readiness was seen")
    greet_end = time.time() + 8  # açılış selamı
    while True:
        rc = p.poll()
        if rc is not None:
            _start_failed(p.pid, rc, "during the 8s opening greeting window")
        remaining = greet_end - time.time()
        if remaining <= 0:
            break
        time.sleep(min(1.0, remaining))
    rc = p.poll()
    if rc is not None:
        _start_failed(p.pid, rc, "at the end of the 8s opening greeting window")
    lines, off = _read_from(d["off"])
    rc = p.poll()
    if rc is not None:
        _start_failed(p.pid, rc, "at the end of the 8s opening greeting window")
    _show(lines)
    d["off"] = off
    _save(d)
    print(f"--- pid {p.pid}")
    return p.pid


def _start_failed(pid: int, rc: int, phase: str) -> None:
    code = rc & 0xFFFFFFFF
    print(f"start failed: pid {pid} exit code {rc} (0x{code:08X}) {phase}")
    sys.exit(1)


def _stop_child(p: subprocess.Popen) -> bool:
    """Terminate a child started by `start()` and report whether its exit was confirmed."""
    try:
        p.terminate()
    except OSError as exc:
        print(f"start cleanup: terminate failed ({type(exc).__name__})")
    try:
        p.wait(timeout=5)
    except (OSError, subprocess.TimeoutExpired) as exc:
        print(f"start cleanup: initial wait failed ({type(exc).__name__}), trying kill")
    else:
        return True
    try:
        p.kill()
    except OSError as exc:
        print(f"start cleanup: kill failed ({type(exc).__name__})")
    try:
        p.wait(timeout=5)
    except (OSError, subprocess.TimeoutExpired) as exc:
        print(f"start cleanup: final wait failed ({type(exc).__name__})")
        return False
    return True


def _clear_state_pid(pid: int) -> None:
    d = _load()
    if d.get("pid") == pid:
        d.pop("pid", None)
        _save(d)


def _start_timed_out(pid: int, proc: subprocess.Popen) -> None:
    stopped = _stop_child(proc)
    if stopped:
        _clear_state_pid(pid)
    status = "process stopped" if stopped else "process exit unconfirmed, PID kept in state"
    print(f"start failed: pid {pid} timeout after 90s without readiness "
          f"(Sesli mod aktif, health, window), {status}")
    sys.exit(1)


def say(text: str, wait: float = 60.0, test: bool = False) -> None:
    """`test`: Claude test mode channel flag (`core/claudetest`); the server honours it only with --dev + localhost."""
    d = _load()
    off = _size()
    # `driver`: this is the test driver, not Eray (presence ignores it; her own facts say a test spoke).
    print(_http("/api/command", {"text": text, "test": True, "driver": True} if test else {"text": text, "driver": True}))
    t0 = time.time()
    quiet_since = None
    seen = 0
    while time.time() - t0 < wait:
        time.sleep(1.5)
        lines, _ = _read_from(off)
        done = any("[SÜRE]" in ln for ln in lines)
        if len(lines) != seen:
            seen, quiet_since = len(lines), time.time()
        if done and quiet_since and time.time() - quiet_since > 6:
            break
    lines, off2 = _read_from(off)
    _show(lines)
    d["off"] = off2
    _save(d)
    print(f"--- {time.time() - t0:.1f} sn")


def tail(n: int = 60) -> None:
    d = _load()
    lines, _ = _read_from(d.get("off", max(0, _size() - 20000)))
    sel = [ln for ln in lines if any(k in ln for k in KEEP)]
    _show(sel[-int(n):])


def shot(path: str) -> None:
    from PIL import ImageGrab

    img = ImageGrab.grab(all_screens=True, include_layered_windows=True)  # Lucy şeffaf katmanlı pencere
    w, h = img.size
    if w > 2400:
        img = img.resize((w // 2, h // 2))
    img.save(path)
    print(path, img.size)


def state() -> None:
    for p in ("/api/lucy/state", "/api/debug/health"):
        try:
            print(p, _http(p)[:1500])
        except (OSError, urllib.error.URLError) as e:
            print(p, "HATA", e)


def act(action: str, args: dict | None = None, timeout: float = 15) -> dict:
    """POST /api/debug/act (Lucy `--dev` ile açıldıysa). Dönüş: {"ok", "detail"}; 404 -> ok False."""
    body = dict(args or {})
    body["action"] = action
    try:
        return json.loads(_http("/api/debug/act", body, timeout=timeout))
    except urllib.error.HTTPError as e:
        return {"ok": False, "detail": f"HTTP {e.code} (Lucy --dev ile açık mı?)"}
    except (OSError, urllib.error.URLError, ValueError) as e:
        return {"ok": False, "detail": f"hata: {e}"}


def _pid_alive(pid) -> bool:
    import psutil

    try:
        return psutil.pid_exists(int(pid))
    except (TypeError, ValueError):
        return False


def _find_lucy_pids() -> list[int]:
    """Running Lucy processes found by command line (`run_jarvis3d.py`), excluding this process."""
    import psutil

    found = []
    for pr in psutil.process_iter(["pid", "cmdline"]):
        try:
            cmd = pr.info.get("cmdline") or []
            if pr.info["pid"] != os.getpid() and any(os.path.basename(str(a)) == "run_jarvis3d.py" for a in cmd):
                found.append(pr.info["pid"])
        except (psutil.Error, OSError):
            continue
    return found


def stop(pid: int | None = None) -> None:
    if pid is not None:
        if _pid_alive(pid):
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, check=False)
        return
    pid = _load().get("pid")
    if pid and _pid_alive(pid):
        pids = [pid]
    else:
        pids = _find_lucy_pids()   # state lost or stale: locate Lucy by command line
        if pids:
            print(f"state pid missing/dead; found Lucy by cmdline: {pids}")
    for p in pids:
        subprocess.run(["taskkill", "/PID", str(p), "/T", "/F"], capture_output=True, check=False)
        print("durdu", p)


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd != "start":
        _use_log_dir(_load().get("log_dir"))   # a driven copy's logs live under its own root
    if cmd == "start":
        start("--dev" in sys.argv[2:], mic="--mic" in sys.argv[2:], sound="--sound" in sys.argv[2:],
              fakemic="--fakemic" in sys.argv[2:])
    elif cmd == "act":
        print(json.dumps(act(sys.argv[2], json.loads(sys.argv[3]) if len(sys.argv) > 3 else {}),
                         ensure_ascii=False))
    elif cmd in ("say", "claudetest"):
        rest = [a for a in sys.argv[2:] if a != "--test"]
        say(rest[0], float(rest[1]) if len(rest) > 1 else 60.0, test=cmd == "claudetest" or "--test" in sys.argv[2:])
    elif cmd == "tail":
        tail(int(sys.argv[2]) if len(sys.argv) > 2 else 60)
    elif cmd == "shot":
        shot(sys.argv[2])
    elif cmd == "state":
        state()
    elif cmd == "stop":
        stop()
