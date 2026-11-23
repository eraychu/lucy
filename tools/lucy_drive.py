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
  python tools/lucy_drive.py act ACTION ['{json}']   # /api/debug/act: walk_to|look_at|gesture|say|state (beyni atlar)
  python tools/lucy_drive.py claudetest "metin" [bekle_sn]   # = say --test: Claude test mode (needs start --dev);
                                                     # will/affect skipped, red lines/G-SEC/quarantine NOT skipped
`start` always runs Lucy on a fresh private data root (`JARVIS_DATA_ROOT`, seeded under the live slots dir; a C5 slot
passes its own), never on Eray's real data/. `start` refuses (exit 3) while a C5 live-slot marker exists that this
process's LUCY_SLOT_TOKEN does not match, or
when the main checkout is detached.
"""
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOG = os.path.join(ROOT, "logs", "system.log")
# Durable (logs/ is gitignored); NOT %TEMP%, whose wipe once lost the pid (A8). LUCY_DRIVE_STATE overrides (tests).
STATE = os.environ.get("LUCY_DRIVE_STATE") or os.path.join(ROOT, "logs", "lucy_drive_state.json")
BASE = "http://127.0.0.1:8765"
KEEP = ("[stdout]", "[anlama]", "WARNING", "ERROR", "[observer]", "[llm]")
# C5 live slot (orchestrator's Jarvis-wt/live/c5_slot.py): while its marker exists, the main checkout may be detached
# on unreviewed branch code against Eray's real data/; only the slot's own process (env token) may start Lucy.
SLOT_MARKER = os.environ.get("LUCY_SLOT_MARKER") or "C:/Users/Eraychu/Jarvis-wt/live/.slot_active"
MAIN_CHECKOUT = os.environ.get("LUCY_MAIN_CHECKOUT") or "C:/Users/Eraychu/Jarvis"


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
    req = urllib.request.Request(BASE + path, method="POST" if payload is not None else "GET",
                                 data=json.dumps(payload).encode() if payload is not None else None,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def _show(lines) -> None:
    for ln in lines:
        if any(k in ln for k in KEEP):
            print(ln[12:600] if ln.startswith("[20") else ln[:600])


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


def start(dev: bool = False) -> None:
    why = _slot_guard()
    if why:
        print(f"refuse: {why}")
        sys.exit(3)
    d = {"off": _size()}
    env = dict(os.environ)
    if dev:
        env["JARVIS_DEV_API"] = "1"
        env["JARVIS_ALLOW_SELF_CAPTURE"] = "1"
    if not env.get("JARVIS_DATA_ROOT"):   # every driven run on a private copy, never Eray's data (stability #4)
        env["JARVIS_DATA_ROOT"] = _isolated_root()
        d["data_root"] = env["JARVIS_DATA_ROOT"]
    p = subprocess.Popen([sys.executable, "run_jarvis3d.py"], cwd=ROOT, env=env,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
    d["pid"] = p.pid
    _save(d)
    t0 = time.time()
    while time.time() - t0 < 90:
        lines, _ = _read_from(d["off"])
        if any("Sesli mod aktif" in ln for ln in lines):
            break
        time.sleep(1)
    time.sleep(8)  # açılış selamı
    lines, off = _read_from(d["off"])
    _show(lines)
    d["off"] = off
    _save(d)
    print(f"--- pid {p.pid}")


def say(text: str, wait: float = 60.0, test: bool = False) -> None:
    """`test`: Claude test mode channel flag (`core/claudetest`); the server honours it only with --dev + localhost."""
    d = _load()
    off = _size()
    print(_http("/api/command", {"text": text, "test": True} if test else {"text": text}))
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


def stop() -> None:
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
    if cmd == "start":
        start("--dev" in sys.argv[2:])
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
