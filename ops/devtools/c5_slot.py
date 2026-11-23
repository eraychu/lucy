"""C5 live desktop slot (orchestrator tool, task LS; lives outside the repo and is never committed).

One slot = one serial run of Lucy on Eray's real desktop, on main (+ one task branch merged into a throw-away
detached commit), under the suite lock (plan-v2 s1; critic Round 2 R2-1/R2-2 folded).
Data (stability #4, 2026-11-23): Lucy runs on a PRIVATE copy of Eray's state, seeded at slot start into
<run>/data (`core.data_isolation.seed`, `JARVIS_DATA_ROOT`); Eray's real data/, memory/jarvis.db and own space are
never written. The PRE/POST manifest of the real files stays as a tripwire: any change = ISOLATION BREACH in the log.
The launched Lucy also gets JARVIS_BODY_TELEMETRY=1 (sub-0.3 s GUI/render stalls logged as slot evidence).

  python c5_slot.py --slot L0 --branch none            # run a slot (RUN IT IN THE BACKGROUND, never foreground)
  python c5_slot.py --slot L-X1 --branch lucy/s5-x1    # main + that branch (merge --no-ff into detached main)
        [--no-lucy] [--hold SEC] [--probe-data]          # dry-run aids: no Lucy / sleep after merge / probe files
  python c5_slot.py --status                            # marker + main HEAD + Lucy processes
  python c5_slot.py --recover [--no-lock]               # idempotent cleanup after a killed slot (takes the lock)
  python c5_slot.py --restore-slot L0 [--apply]         # put back only files that slot changed (dry run by default)
  python c5_slot.py --analyze L0                        # outside the lock: analyze + contact sheet per clip
  python c5_slot.py --slot PERF --branch <b>            # capture-free perf run (idle 60 s, cross, walk-stop, sit)

Exit codes: 0 ok | 2 refused (dirty main, foreign Lucy, schema-touching branch, merge conflict, unknown branch) |
5 cleanup incomplete (marker kept: Lucy not dead or main not back on its branch) | 75 lock busy.
Slot run data (PRE copies, manifests, diff): Jarvis-wt/live/slots/<slot>-<stamp>/. Clips + reports:
<main>/.superpowers/sdd/2026-11-22-c5-beden/live/<slot>/ (git-ignored ledger).
"""
from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import traceback
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
SUITE = HERE.parent / "suite.py"
MAIN = Path("C:/Users/Eraychu/Jarvis")
BRANCH = "lucy/anayasa-2026-11-20"
MARKER = HERE / ".slot_active"
SLOTS_DIR = HERE / "slots"
LEDGER = MAIN / ".superpowers" / "sdd" / "2026-11-22-c5-beden" / "live"
GIT_ID = ["-c", "user.name=Eraychu", "-c", "user.email=eraychu@local"]
PY = sys.executable
SECRET_PARTS = ("token", "secret", "key", "account", ".env")
SCHEMA_RE = re.compile(r"state_schema|schema[ _]?version|SCHEMA_VERSION|migrat", re.I)
CODE_EXT = (".py", ".js", ".json", ".yaml", ".yml", ".sql")
PROBE_FILES = ("_c5ls_probe_a.json", "_c5ls_probe_b.json")


def log(*a) -> None:
    print(f"[slot {time.strftime('%H:%M:%S')}]", *a, flush=True)


# ---------------- git ----------------
def git(*args: str, check: bool = False) -> subprocess.CompletedProcess:
    r = subprocess.run(["git", "-C", str(MAIN), *GIT_ID, *args], capture_output=True, text=True, encoding="utf-8",
                       errors="replace")
    if check and r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {(r.stderr or r.stdout).strip()[-600:]}")
    return r


def on_branch() -> str:
    return git("symbolic-ref", "-q", "--short", "HEAD").stdout.strip()


def merge_open() -> bool:
    return (MAIN / ".git" / "MERGE_HEAD").exists()


def dirty() -> str:
    """Tracked changes + untracked non-ignored files in the main checkout (Eray's state under data/ and memory/
    is covered by the PRE/POST manifest, not by this code check)."""
    rows = git("status", "--porcelain").stdout.splitlines()
    return "\n".join(r for r in rows if not r[3:].strip('"').startswith(("data/", "memory/"))).strip()


def schema_hits(branch: str) -> list[str]:
    names = git("diff", "--name-only", f"{BRANCH}...{branch}").stdout.split()
    hits = [f"file: {n}" for n in names if "state_schema" in n.lower() or "migrat" in n.lower()]
    code = [n for n in names if n.lower().endswith(CODE_EXT)]
    if code:
        diff = git("diff", "-U0", f"{BRANCH}...{branch}", "--", *code).stdout.splitlines()
        hits += [f"line: {ln[:160]}" for ln in diff
                 if ln[:1] in "+-" and not ln.startswith(("+++", "---")) and SCHEMA_RE.search(ln)]
    return hits


# ---------------- processes ----------------
def lucy_procs() -> list:
    """Running Lucy shells (python ... run_jarvis3d.py), any checkout: [(pid, cwd)]."""
    import psutil
    out = []
    for p in psutil.process_iter(["pid", "name", "cmdline"]):
        try:
            cl = " ".join(p.info["cmdline"] or [])
            if "python" in (p.info["name"] or "").lower() and "run_jarvis3d" in cl:
                try:
                    cwd = p.cwd()
                except Exception:  # noqa: BLE001
                    cwd = "?"
                out.append((p.info["pid"], cwd))
        except Exception:  # noqa: BLE001 - process vanished / access denied
            continue
    return out


def pid_alive(pid) -> bool:
    import psutil
    try:
        return bool(pid) and psutil.pid_exists(int(pid)) and psutil.Process(int(pid)).status() != "zombie"
    except Exception:  # noqa: BLE001
        return False


def kill_tree(pid) -> None:
    subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, check=False)


def kill_lucy(extra_pids=()) -> bool:
    """Kill every Lucy shell (+ given trees) and verify none is left. True = all gone."""
    for _ in range(4):
        targets = [pid for pid, _ in lucy_procs()] + [p for p in extra_pids if pid_alive(p)]
        if not targets:
            return True
        for pid in targets:
            kill_tree(pid)
        time.sleep(3)
    left = lucy_procs()
    if left:
        log("Lucy still running after kill attempts:", left)
    return not left


# ---------------- marker ----------------
def read_marker():
    try:
        return json.loads(MARKER.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        return {"corrupt": True}


def write_marker(m: dict) -> None:
    tmp = MARKER.with_suffix(".tmp")
    tmp.write_text(json.dumps(m, indent=1), encoding="utf-8")
    os.replace(tmp, MARKER)


# ---------------- data manifest / backup (R2-2) ----------------
def _is_secret(rel: str) -> bool:
    low = rel.lower().rsplit("/", 1)[-1]
    return any(p in low for p in SECRET_PARTS)


def _data_files():
    data = MAIN / "data"
    for root, dirs, files in os.walk(data):
        dirs[:] = [d for d in dirs if d != "browser_profile"]
        for f in files:
            yield Path(root) / f
    mem = MAIN / "memory"
    for n in ("jarvis.db", "jarvis.db-wal", "jarvis.db-shm"):
        if (mem / n).is_file():
            yield mem / n


def sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def manifest() -> dict:
    out = {}
    for p in _data_files():
        rel = p.relative_to(MAIN).as_posix()
        try:
            out[rel] = {"size": p.stat().st_size, "sha": sha(p)}
        except OSError as e:
            out[rel] = {"size": -1, "sha": f"unreadable:{e.__class__.__name__}"}
    return out


def backup_pre(run: Path, man: dict) -> dict:
    """Copy every non-secret manifest file to run/pre and verify each copy by hash."""
    pre = run / "pre"
    copied, bad = 0, []
    for rel, info in man.items():
        if _is_secret(rel):
            continue
        dst = pre / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(MAIN / rel, dst)
        if sha(dst) != info["sha"]:
            bad.append(rel)
        copied += 1
    return {"copied": copied, "secrets_skipped": sum(1 for r in man if _is_secret(r)), "hash_mismatch": bad}


def diff_manifests(pre: dict, post: dict) -> dict:
    return {"added": sorted(set(post) - set(pre)), "removed": sorted(set(pre) - set(post)),
            "changed": sorted(r for r in set(pre) & set(post) if pre[r]["sha"] != post[r]["sha"])}


def seed_data_root(run: Path) -> tuple[Path, str]:
    """Seed <run>/data from Eray's current state with the checked-out (merged) code's seeder. Raises on failure."""
    root = run / "data"
    env = {k: v for k, v in os.environ.items() if k not in ("JARVIS_DATA_ROOT", "JARVIS_REAL_DATA", "JARVIS_DB_PATH")}
    env["PYTHONIOENCODING"] = "utf-8"
    r = subprocess.run([PY, "-c", "import json, sys; from core import data_isolation as d; "
                        "print(json.dumps(d.seed(sys.argv[1])))", str(root)],
                       cwd=str(MAIN), env=env, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=300)
    if r.returncode != 0:
        raise RuntimeError(f"data root seed failed: {(r.stderr or r.stdout).strip()[-600:]}")
    return root, r.stdout.strip()[-300:]


def finish_post(run: Path) -> dict | None:
    """POST manifest + diff report for a run dir (Lucy must be stopped). Idempotent."""
    if not (run / "pre.json").exists():
        return None
    if (run / "diff.json").exists():
        return json.loads((run / "diff.json").read_text(encoding="utf-8"))
    pre = json.loads((run / "pre.json").read_text(encoding="utf-8"))
    post = manifest()
    (run / "post.json").write_text(json.dumps(post, indent=1), encoding="utf-8")
    d = diff_manifests(pre, post)
    d["secrets_touched"] = [r for r in d["added"] + d["removed"] + d["changed"] if _is_secret(r)]
    (run / "diff.json").write_text(json.dumps(d, indent=1), encoding="utf-8")
    log(f"data diff: +{len(d['added'])} -{len(d['removed'])} ~{len(d['changed'])} -> {run / 'diff.json'}")
    return d


# ---------------- recover / status ----------------
def recover() -> int:
    """Idempotent: kill a leftover slot + Lucy, abort a merge, switch main back, write POST, drop the marker.
    Caller holds the suite lock."""
    m = read_marker()
    detached = not on_branch()
    if m is None and not detached and not merge_open():
        return 0
    log(f"recover: marker={'yes' if m else 'no'} head={'DETACHED' if detached else on_branch()} merge={merge_open()}")
    me = os.getpid()
    if m and m.get("pid") and m.get("pid") != me and pid_alive(m["pid"]):
        log("recover: killing the old slot process tree", m["pid"])
        kill_tree(m["pid"])
    if not kill_lucy([m.get("lucy_pid")] if m else []):
        log("recover: REFUSE to switch while Lucy is alive; marker kept")
        return 5
    if merge_open():
        git("merge", "--abort")
    if on_branch() != BRANCH:
        if git("status", "--porcelain", "--untracked-files=no").stdout.strip():
            r = git("stash", "push", "-m", f"c5_slot leftovers {m.get('slot') if m else '?'} {time.strftime('%H%M%S')}")
            log("recover: tracked leftovers stashed:", r.stdout.strip()[:200])
        r = git("switch", BRANCH)
        if r.returncode != 0:
            log("recover: switch failed:", r.stderr.strip()[-400:])
    if on_branch() != BRANCH or merge_open():
        log(f"recover: main still not clean on {BRANCH} (head={on_branch() or 'DETACHED'}); marker kept")
        return 5
    if m and m.get("run_dir"):
        try:
            finish_post(Path(m["run_dir"]))
        except Exception as e:  # noqa: BLE001
            log("recover: POST manifest failed:", repr(e))
    MARKER.unlink(missing_ok=True)
    log(f"recover: done; main on {BRANCH} at {git('rev-parse', '--short', 'HEAD').stdout.strip()}; marker removed")
    return 0


def status() -> int:
    m = read_marker()
    print("marker:", json.dumps({k: v for k, v in (m or {}).items() if k != "token"}) if m else "none")
    print(f"main: {'on ' + on_branch() if on_branch() else 'DETACHED'} at "
          f"{git('rev-parse', '--short', 'HEAD').stdout.strip()}; branch tip "
          f"{git('rev-parse', '--short', BRANCH).stdout.strip()}; merge open: {merge_open()}")
    d = dirty()
    print("dirty:", d.replace("\n", " | ")[:400] if d else "no")
    print("lucy processes:", lucy_procs() or "none")
    return 0


# ---------------- scenarios ----------------
class Ctx:
    def __init__(self, out: Path, token: str):
        self.out, self.token = out, token
        sys.path.insert(0, str(MAIN / "tools"))
        for mod in ("lucy_drive", "lucy_scenarios"):   # the checked-out (merged) versions, never cached ones
            sys.modules.pop(mod, None)
        self.drive = importlib.import_module("lucy_drive")
        self.sc = importlib.import_module("lucy_scenarios")

    def mon(self, st=None):
        st = st or self.sc.state()
        mons = sorted(st.get("monitors") or [], key=lambda m: m["x"])
        return st, mons, self.sc.monitor_index(st)

    def center_x(self, st):
        scr, win = st.get("screen") or {}, st.get("window") or {}
        return float(scr.get("x", 0)) + float((win.get("w") if isinstance(win, dict) else 0) or 0) / 2.0


def s_cross(c: Ctx, name: str) -> dict:
    st, mons, _ = c.mon()
    tgt = c.sc.other_monitor(st)
    if tgt is None:
        return {"status": "SKIP", "notes": ["need >=2 monitors and a readable window position"]}
    clip = c.sc.Clip(str(c.out), name, 24)
    time.sleep(2)
    m = mons[tgt]
    r = c.drive.act("walk_to", {"x": int(m["x"] + m["w"] / 2)})
    ok, dt, _ = c.sc.wait_monitor(tgt, 18) if r.get("ok") else (False, 0.0, {})
    an = clip.finish()
    return {"status": "PASS" if ok else "FAIL", "clip": clip.mp4, "analysis": an,
            "notes": [f"walk_to -> {r}", f"reached monitor {tgt}={ok} in {dt:.1f}s"]}


def s_walk_stop(c: Ctx, name: str) -> dict:
    st, mons, cur = c.mon()
    if cur is None:
        return {"status": "SKIP", "notes": ["window position unreadable"]}
    m, cx = mons[cur], c.center_x(st)
    tx = max((m["x"] + 0.25 * m["w"], m["x"] + 0.72 * m["w"]), key=lambda x: abs(x - cx))
    clip = c.sc.Clip(str(c.out), name, 16)
    time.sleep(2)
    r = c.drive.act("walk_to", {"x": int(tx)})
    t0, last, still_since = time.time(), cx, None
    while time.time() - t0 < 11:          # wait until she has stopped (centre unchanged for ~1.5 s)
        st2 = c.sc.state()
        x2 = c.center_x(st2) if st2 else last
        if abs(x2 - last) < 2:
            still_since = still_since or time.time()
            if time.time() - still_since > 1.5 and abs(x2 - cx) > 5:
                break
        else:
            still_since = None
        last = x2
        time.sleep(0.3)
    an = clip.finish()
    covered = abs(last - cx) / max(abs(tx - cx), 1)
    # L0 calibration: main stops ~65 px short of a 488 px walk_to target (arrival tolerance), so >= 0.8 is "arrived"
    return {"status": "PASS" if covered >= 0.8 else "FAIL", "clip": clip.mp4, "analysis": an,
            "notes": [f"walk_to x={int(tx)} from centre {int(cx)} -> {r}",
                      f"stopped at centre {int(last)} ({covered:.0%} of the distance, {abs(tx - last):.0f}px short)"]}


def s_idle(c: Ctx, name: str, secs: float = 30) -> dict:
    clip = c.sc.Clip(str(c.out), name, secs)
    an = clip.finish()
    return {"status": "PASS", "clip": clip.mp4, "analysis": an, "notes": [f"{secs:.0f}s untouched idle"]}


TALK = "Bugün biraz dolaştım, ekranları tek tek inceledim; sağdaki biraz daha aydınlık, orası hoşuma gidiyor."


def s_idle_talk(c: Ctx, name: str) -> dict:
    clip = c.sc.Clip(str(c.out), name, 18)
    time.sleep(1.5)
    r = c.drive.act("say", {"text": TALK})
    an = clip.finish()
    return {"status": "PASS" if r.get("ok") else "FAIL", "clip": clip.mp4, "analysis": an, "notes": [f"say -> {r}"]}


def s_look_at4(c: Ctx, name: str) -> dict:
    st, mons, cur = c.mon()
    if cur is None:
        return {"status": "SKIP", "notes": ["window position unreadable"]}
    m = mons[cur]
    pts = [(m["x"] + m["w"] * fx, m["y"] + m["h"] * fy) for fx, fy in ((.1, .15), (.9, .15), (.9, .85), (.1, .85))]
    probe = c.drive.act("look_at", {"x": int(pts[0][0]), "y": int(pts[0][1])})
    if not probe.get("ok"):
        return {"status": "SKIP", "notes": [f"look_at unsupported here: {probe.get('detail')}"]}
    clip = c.sc.Clip(str(c.out), name, 22)
    notes = []
    for x, y in pts:
        notes.append(f"look_at ({int(x)},{int(y)}) -> {c.drive.act('look_at', {'x': int(x), 'y': int(y)})}")
        time.sleep(4.5)
    c.drive.act("look_at", {"clear": True})
    an = clip.finish()
    return {"status": "PASS", "clip": clip.mp4, "analysis": an, "notes": notes}


def s_watch(c: Ctx, name: str, fullscreen: bool) -> dict:
    st, mons, cur = c.mon()
    if cur is None:
        return {"status": "SKIP", "notes": ["window position unreadable"]}
    m = mons[cur]
    rect = ([m["x"], m["y"], m["x"] + m["w"], m["y"] + m["h"]] if fullscreen else
            [int(m["x"] + m["w"] * .3), int(m["y"] + m["h"] * .25), int(m["x"] + m["w"] * .7), int(m["y"] + m["h"] * .6)])
    probe = c.drive.act("watch_start", {"rect": rect, "fullscreen": fullscreen})
    if not probe.get("ok"):
        return {"status": "SKIP", "notes": [f"watch_start unsupported here: {probe.get('detail')}"]}
    clip = c.sc.Clip(str(c.out), name, 120)
    an = clip.finish()
    c.drive.act("watch_stop", {})
    return {"status": "PASS", "clip": clip.mp4, "analysis": an, "notes": [f"watch_start {rect} -> {probe}"]}


def s_sit_window(c: Ctx, name: str) -> dict:
    return {"status": "SKIP", "notes": ["sit_window needs the H1 harness ledge window (not on this checkout)"]}


# ---- PERF (S5 perf slice, Track B): capture-free scenarios (no Clip = no ffmpeg load polluting frame numbers).
# Each note carries the wall-clock window [HH:MM:SS-HH:MM:SS] so the `perf` lines in lucy.log can be cut per scenario.
def _win(t0: float) -> str:
    return f"window {time.strftime('%H:%M:%S', time.localtime(t0))}-{time.strftime('%H:%M:%S')}"


def p_idle(c: Ctx, name: str, secs: float = 60) -> dict:
    t0 = time.time()
    time.sleep(secs)
    return {"status": "PASS", "notes": [_win(t0), f"{secs:.0f}s untouched idle (no capture)"]}


def p_cross(c: Ctx, name: str) -> dict:
    st, mons, _ = c.mon()
    tgt = c.sc.other_monitor(st)
    if tgt is None:
        return {"status": "SKIP", "notes": ["need >=2 monitors and a readable window position"]}
    t0 = time.time()
    m = mons[tgt]
    r = c.drive.act("walk_to", {"x": int(m["x"] + m["w"] / 2)})
    ok, dt, _ = c.sc.wait_monitor(tgt, 18) if r.get("ok") else (False, 0.0, {})
    time.sleep(3)
    return {"status": "PASS" if ok else "FAIL", "notes": [_win(t0), f"walk_to -> {r}", f"reached {tgt}={ok} {dt:.1f}s"]}


def p_walk_stop(c: Ctx, name: str) -> dict:
    st, mons, cur = c.mon()
    if cur is None:
        return {"status": "SKIP", "notes": ["window position unreadable"]}
    m = mons[cur]
    c.drive.act("walk_to", {"x": int(m["x"] + m["w"] * 0.2)})
    time.sleep(6)
    t0 = time.time()
    c.drive.act("walk_to", {"x": int(m["x"] + m["w"] * 0.8)})
    time.sleep(2.0)
    r = c.drive.act("stop")
    time.sleep(5)
    return {"status": "PASS" if r.get("ok") else "FAIL", "notes": [_win(t0), f"walk 0.2->0.8, stop after 2 s -> {r}"]}


def p_sit_window(c: Ctx, name: str) -> dict:
    hw = getattr(c.sc, "HarnessWindow", None)
    if hw is None:
        return {"status": "SKIP", "notes": ["no HarnessWindow in this checkout"]}
    st = c.sc.state()
    here = c.sc.primary_origin(st)
    mons = sorted(st.get("monitors") or [], key=lambda m: m["x"])
    mon = next((m for m in mons if m["x"] != here["x"]), here)
    with hw("LucyHarnessLedge", 560, 300, int(mon["x"] + mon["w"] * 0.5), int(mon["y"] + mon["h"] - 330)):
        t0 = time.time()
        r = c.drive.act("gesture", {"name": "sit_on_window"})
        time.sleep(37)
        st2 = c.sc.state()
        win = _win(t0)
    return {"status": "PASS" if r.get("ok") else "FAIL",
            "notes": [win, f"gesture sit_on_window -> {r}", f"posture={st2.get('posture')} pose={st2.get('pose')}"]}


# (label, H1 scenario name preferred when the checkout has it, builtin fallback, kwargs)
X = [("cross_rl", "cross_rl", s_cross, {}), ("cross_lr", "cross_lr", s_cross, {})]
SLOTS = {
    "L0": [("cross_1", None, s_cross, {}), ("cross_2", None, s_cross, {}), ("walk_stop", None, s_walk_stop, {}),
           ("idle", None, s_idle, {"secs": 30}), ("idle_talk", None, s_idle_talk, {}),
           ("look_at4", None, s_look_at4, {}), ("watch_probe", None, s_watch, {"fullscreen": False})],
    "L-X1": X * 3 + [("walk_stop", "walk_stop", s_walk_stop, {})] + X + [("cross_n3", "cross_rl", s_cross, {})],
    "L-S1": [("sit_window_1", "sit_window", s_sit_window, {}), ("sit_window_2", "sit_window", s_sit_window, {})],
    "L-UPPER": [("idle_talk_1", "idle_talk", s_idle_talk, {}), ("idle_talk_2", "idle_talk", s_idle_talk, {}),
                ("walk_stop", "walk_stop", s_walk_stop, {}), ("idle", None, s_idle, {"secs": 30})],
    "L-V1": [("look_at4", "look_at4", s_look_at4, {}), ("watch_windowed", None, s_watch, {"fullscreen": False}),
             ("watch_fullscreen", None, s_watch, {"fullscreen": True})],
    "PERF": [("idle_60", None, p_idle, {"secs": 60}), ("cross", None, p_cross, {}),
             ("walk_stop", None, p_walk_stop, {}), ("sit_window", None, p_sit_window, {})],
    "L-END": X + [("walk_stop", "walk_stop", s_walk_stop, {}), ("idle", None, s_idle, {"secs": 30}),
                  ("idle_talk", "idle_talk", s_idle_talk, {}), ("sit_window", "sit_window", s_sit_window, {}),
                  ("look_at4", "look_at4", s_look_at4, {}), ("watch_windowed", None, s_watch, {"fullscreen": False})],
}


def run_lucy(slot: str, out: Path, token: str) -> list:
    os.environ["LUCY_SLOT_TOKEN"] = token
    os.environ["JARVIS_ALLOW_SELF_CAPTURE"] = "1"
    c = Ctx(out, token)
    since = time.strftime("%Y-%m-%d %H:%M:%S")   # the slot's lucy.log is read by time: system.log may rotate mid-slot
    results = []
    try:
        try:
            c.drive.start(dev=True)
        except SystemExit as e:
            raise RuntimeError(f"lucy_drive start refused (exit {e.code})") from None
        lp = c.drive._load().get("pid")
        m = read_marker() or {}
        m["lucy_pid"] = lp
        write_marker(m)
        log("Lucy pid", lp)
        time.sleep(4)
        if not c.sc.state():
            log("WARNING: /api/debug/act state empty (not --dev?)")
        ns = argparse.Namespace(out=str(out), only=None, review=False, no_review=True)
        for label, h1, fn, kw in SLOTS[slot]:
            if (read_marker() or {}).get("token") != token:
                log("marker no longer ours (recovered from outside?) - stopping scenarios")
                break
            log("==", label)
            try:
                if h1 and h1 in getattr(c.sc, "SCENARIOS", {}):
                    res = c.sc.SCENARIOS[h1](str(out), ns)
                    res["via"] = f"lucy_scenarios.{h1}"
                else:
                    res = fn(c, label, **kw)
                    res["via"] = f"builtin {fn.__name__}"
            except Exception as exc:  # noqa: BLE001 - one step failing must not stop the slot
                res = {"status": "FAIL", "notes": [f"exception: {exc!r}", traceback.format_exc()[-600:]]}
            res["label"] = label
            log("  ", res["status"], "|", "; ".join(str(n) for n in res.get("notes", []))[:300])
            results.append(res)
    finally:
        try:
            lines = c.drive._read_since(since)
            (out / "lucy.log").write_text("\n".join(lines), encoding="utf-8")
        except OSError:
            pass
        c.drive.stop()
    return results


# ---------------- slot ----------------
def inner(a) -> int:
    rc = recover()
    if rc:
        return rc
    slot, branch = a.slot, (None if a.branch in (None, "none") else a.branch)
    if slot not in SLOTS:
        log("unknown slot", slot, "known:", list(SLOTS))
        return 2
    d = dirty()
    if d or on_branch() != BRANCH:
        log(f"REFUSE: main checkout not clean on {BRANCH}: head={on_branch() or 'DETACHED'} dirty={d[:300]!r}")
        return 2
    if lucy_procs():
        log("REFUSE: a Lucy this slot did not start is running:", lucy_procs())
        return 2
    bsha = None
    if branch:
        r = git("rev-parse", "--verify", "--quiet", branch)
        if r.returncode != 0:
            log("REFUSE: unknown branch", branch)
            return 2
        bsha = r.stdout.strip()
        hits = schema_hits(branch)
        if hits:
            log("REFUSE: branch touches state schema / migrations:", *hits[:8])
            return 2
    stamp = time.strftime("%Y%m%d-%H%M%S")
    run = SLOTS_DIR / f"{slot}-{stamp}"
    run.mkdir(parents=True)
    (SLOTS_DIR / f"{slot}.latest").write_text(run.name, encoding="utf-8")
    out = LEDGER / slot
    out.mkdir(parents=True, exist_ok=True)
    token = uuid.uuid4().hex
    write_marker({"slot": slot, "branch": branch or "none", "branch_sha": bsha, "pid": os.getpid(),
                  "start": time.strftime("%Y-%m-%d %H:%M:%S"), "orig_branch": BRANCH,
                  "orig_sha": git("rev-parse", "HEAD").stdout.strip(), "lucy_pid": None, "run_dir": str(run),
                  "out": str(out), "token": token})
    report = {"slot": slot, "branch": branch or "none", "branch_sha": bsha, "run_dir": str(run), "steps": []}
    refused = False
    try:
        if branch:
            git("switch", "--detach", BRANCH, check=True)
            r = git("merge", "--no-edit", "--no-ff", branch)
            if r.returncode != 0:
                conflicts = git("diff", "--name-only", "--diff-filter=U").stdout.split()
                git("merge", "--abort")
                log("REFUSE: merge conflict, rebase the task branch first:", conflicts or r.stdout[-300:])
                refused = True
                return 2
            report["merged_head"] = git("rev-parse", "HEAD").stdout.strip()
            log("merged", branch, "->", report["merged_head"][:9], "(detached)")
        pre = manifest()
        (run / "pre.json").write_text(json.dumps(pre, indent=1), encoding="utf-8")
        report["pre_backup"] = backup_pre(run, pre)
        log("PRE:", len(pre), "files;", report["pre_backup"])
        if report["pre_backup"]["hash_mismatch"]:
            log("REFUSE: PRE backup did not verify:", report["pre_backup"]["hash_mismatch"][:5])
            refused = True
            return 2
        if not a.no_lucy:
            root, seeded = seed_data_root(run)
            report["data_root"] = str(root)
            report["data_root_seed"] = seeded
            os.environ["JARVIS_DATA_ROOT"] = str(root)    # lucy_drive.start passes os.environ to Lucy
            os.environ["JARVIS_BODY_TELEMETRY"] = "1"     # sub-0.3 s GUI/render stalls logged (slot evidence)
            log("data root:", root, seeded)
        if a.probe_data:
            for n in PROBE_FILES:
                (MAIN / "data" / n).write_text('{"c5ls": "probe"}', encoding="utf-8")
        if a.hold:
            log(f"holding {a.hold}s (dry-run kill window)")
            time.sleep(a.hold)
        if not a.no_lucy:
            report["steps"] = run_lucy(slot, out, token)
        return 0
    except Exception as exc:  # noqa: BLE001
        log("slot error:", repr(exc))
        report["error"] = traceback.format_exc()[-1500:]
        return 1
    finally:
        rc_clean = recover()   # stops Lucy (verified), aborts merge, switches back, POST + diff, drops marker
        report["cleanup_rc"] = rc_clean
        report["data_diff"] = finish_post(run)
        dd = report["data_diff"] or {}
        if not a.no_lucy and not a.probe_data and (dd.get("added") or dd.get("removed") or dd.get("changed")):
            log("ISOLATION BREACH: Eray's real data changed during the slot:",
                (dd.get("added", []) + dd.get("removed", []) + dd.get("changed", []))[:10])
        report["main_after"] = f"{on_branch() or 'DETACHED'} {git('rev-parse', '--short', 'HEAD').stdout.strip()}"
        report["refused"] = refused
        for s in report["steps"]:
            s.pop("analysis_raw", None)
        (out / f"slot_report-{stamp}.json").write_text(json.dumps(report, indent=1, ensure_ascii=False),
                                                         encoding="utf-8")
        (run / "slot_report.json").write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")
        log(f"slot {slot} done: cleanup_rc={rc_clean} main={report['main_after']} report={out}")
        if rc_clean:
            sys.exit(5)


def with_lock(args: list[str], max_wait: int) -> int:
    cmd = [PY, str(SUITE), "--exec", str(MAIN), "--max-wait", str(max_wait), "--", PY, str(Path(__file__)), *args]
    return subprocess.run(cmd).returncode


# ---------------- restore / analyze ----------------
def restore_slot(slot: str, apply: bool) -> int:
    try:
        run = SLOTS_DIR / (SLOTS_DIR / f"{slot}.latest").read_text(encoding="utf-8").strip()
    except OSError:
        log("no run recorded for slot", slot)
        return 2
    if read_marker() or lucy_procs():
        log("REFUSE: a slot marker or a running Lucy exists; stop it first")
        return 2
    pre_p, post_p = run / "pre.json", run / "post.json"
    if not (pre_p.exists() and post_p.exists()):
        log("REFUSE: run has no PRE/POST manifest:", run)
        return 2
    pre, post = (json.loads(p.read_text(encoding="utf-8")) for p in (pre_p, post_p))
    d = diff_manifests(pre, post)
    now = manifest()
    trash = run / "restore_trash" / time.strftime("%H%M%S")
    for rel in d["changed"] + d["removed"] + d["added"]:
        cur = now.get(rel, {}).get("sha")
        if cur != post.get(rel, {}).get("sha"):
            print(f"skip   {rel}: changed again after the slot (Eray's later change is kept)")
            continue
        if rel in pre and _is_secret(rel):
            print(f"skip   {rel}: secret file, never copied; restore it by hand")
            continue
        if rel in pre:
            print(f"{'restore' if apply else 'would restore'} {rel} (slot changed it)")
            if apply:
                (MAIN / rel).parent.mkdir(parents=True, exist_ok=True)
                if (MAIN / rel).exists():
                    (trash / rel).parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(MAIN / rel, trash / rel)
                shutil.copy2(run / "pre" / rel, MAIN / rel)
                if sha(MAIN / rel) != pre[rel]["sha"]:
                    print(f"  ! {rel}: restored copy does not match PRE hash")
        else:
            print(f"{'remove' if apply else 'would remove'}  {rel} (the slot created it; moved to {trash})")
            if apply:
                (trash / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(MAIN / rel), str(trash / rel))
    if not apply:
        print("(dry run; add --apply)")
    return 0


def analyze(slot: str) -> int:
    out = LEDGER / slot
    video = MAIN / "tools" / "lucy_video.py"
    lines = [f"# {slot} clip analysis ({time.strftime('%Y-%m-%d %H:%M')})", ""]
    for mp4 in sorted(out.glob("*.mp4")):
        if mp4.stem.endswith("_slow"):
            continue
        js = mp4.with_suffix(".json")
        an = subprocess.run([PY, str(video), "analyze", str(js)], capture_output=True, text=True, encoding="utf-8",
                            errors="replace").stdout if js.exists() else "no json"
        sh = subprocess.run([PY, str(video), "sheet", str(mp4), str(out / f"{mp4.stem}_sheet.png"), "--n", "12"],
                            capture_output=True, text=True, encoding="utf-8", errors="replace").stdout.strip()
        valid = "?"
        mt = re.search(r"p95 ([\d.]+)ms", an)
        if mt and js.exists():
            fps = json.loads(js.read_text(encoding="utf-8")).get("fps", 30)
            valid = "VALID" if float(mt.group(1)) <= 2 * 1000 / fps else "INVALID (frame-time p95 > 2x period)"
        lines += [f"## {mp4.stem} - {valid}", "", "```", an.strip(), "```", f"sheet: {sh}", ""]
    (out / "analysis.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description="C5 live desktop slot")
    p.add_argument("--slot")
    p.add_argument("--branch", default="none")
    p.add_argument("--no-lucy", action="store_true")
    p.add_argument("--hold", type=float, default=0)
    p.add_argument("--probe-data", action="store_true")
    p.add_argument("--inner", action="store_true")
    p.add_argument("--status", action="store_true")
    p.add_argument("--recover", action="store_true")
    p.add_argument("--no-lock", action="store_true")
    p.add_argument("--restore-slot")
    p.add_argument("--apply", action="store_true")
    p.add_argument("--analyze")
    a = p.parse_args()
    if a.status:
        return status()
    if a.recover:
        return recover() if a.no_lock else with_lock(["--recover", "--no-lock"], 900)
    if a.restore_slot:
        return restore_slot(a.restore_slot, a.apply)
    if a.analyze:
        return analyze(a.analyze)
    if not a.slot:
        p.error("--slot required")
    if a.inner:
        return inner(a)
    args = ["--inner", "--slot", a.slot, "--branch", a.branch]
    args += ["--no-lucy"] * a.no_lucy + ["--probe-data"] * a.probe_data + (["--hold", str(a.hold)] if a.hold else [])
    return with_lock(args, 3600)


if __name__ == "__main__":
    sys.exit(main())
