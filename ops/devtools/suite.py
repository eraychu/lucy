"""Run the full Lucy suite + lint in one worktree, one run at a time across all tracks.

Usage:
  python C:/Users/Eraychu/Jarvis-wt/suite.py <worktree_dir> [--no-lint] [--max-wait SECONDS]
  python C:/Users/Eraychu/Jarvis-wt/suite.py --exec <worktree_dir> [--max-wait SECONDS] -- <command...>
The lock is an OS byte-range lock (msvcrt.locking) on a file outside every worktree, so it is released
automatically if this process dies. Exit code 75 = lock not acquired within --max-wait (default 200 s): just run
the same command again. Suite mode: full output goes to Jarvis-wt/logs/<track>-<time>.log; stdout gets only the
summary, failing/timeout test lines and lint result lines. Exit code 0 = suite and lint both green.
--exec runs any command (e.g. a git commit, whose pre-commit hook runs quick tests) under the same lock.

Task flow (dependency-driven merge queue):
  python suite.py --new-wt NAME            -> worktree Jarvis-wt/NAME on new branch lucy/s5-NAME off current main
                                              (model/ junction + .env copy); prints the path. No lock needed.
  python suite.py --gate WT -m MSGFILE [--regen-golden] [--max-wait S]
     ONE lock hold: commit the STAGED changes with MSGFILE (pre-commit hook runs) -> rebase onto main
     -> [regen tool golden, commit if changed] -> full suite + lint -> git merge --ff-only into main.
     Exit: 0 merged | 1 suite/lint red (commit stays on the branch; fix, stage, run --gate again) |
     3 rebase conflict (rebase aborted; rebase yourself onto lucy/anayasa-2026-11-20, resolve, then --gate) |
     4 ff-merge into main failed | 6 commit refused (hook output printed) | 75 lock busy (run again).
"""
import msvcrt
import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
LOCK = HERE / ".suite.lock"
LOGS = HERE / "logs"
BUSY = 75


QUEUE = HERE / ".queue"
STALE_S = 300   # engineering: a queue ticket not refreshed for 5 min belongs to a waiter that gave up


def _ticket(key: str) -> Path:
    """FIFO ticket per worktree: kept across exit-75 retries (the waiter keeps its place), refreshed while waiting."""
    QUEUE.mkdir(exist_ok=True)
    for e in QUEUE.iterdir():
        if e.name.split("__", 1)[-1] == key:
            return e
    t = QUEUE / f"{time.time():.3f}__{key}"
    t.touch()
    return t


def _first_in_line(me: Path) -> bool:
    now = time.time()
    live = []
    for e in sorted(QUEUE.iterdir()):
        try:
            if e != me and now - e.stat().st_mtime > STALE_S:
                e.unlink(missing_ok=True)
                continue
        except OSError:
            continue
        live.append(e)
    return bool(live) and live[0] == me


def _acquire(max_wait: float, key: str = ""):
    fh = open(LOCK, "a+b")
    t0 = time.time()
    me = _ticket(key or f"pid{os.getpid()}")
    while True:
        with __import__("contextlib").suppress(OSError):
            os.utime(me)
        if _first_in_line(me):
            try:
                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
                me.unlink(missing_ok=True)
                return fh, time.time() - t0
            except OSError:
                pass
        if time.time() - t0 > max_wait:
            fh.close()
            return None, time.time() - t0   # ticket stays: the retry keeps its place
        time.sleep(3)


def _release(fh) -> None:
    fh.seek(0)
    msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
    fh.close()


MAIN = Path("C:/Users/Eraychu/Jarvis")
MAIN_BRANCH = "lucy/anayasa-2026-11-20"


def _git(wt: Path, *args: str, check: bool = False) -> subprocess.CompletedProcess:
    r = subprocess.run(["git", "-C", str(wt), "-c", "user.name=Eraychu", "-c", "user.email=eraychu@local", *args],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if check and r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {r.stderr.strip()[-600:]}")
    return r


def new_wt(name: str) -> int:
    wt = HERE / name
    br = f"lucy/s5-{name}"
    if wt.exists():
        print(f"[wt] exists: {wt} (branch {_git(wt, 'branch', '--show-current').stdout.strip()})")
        return 0
    _git(MAIN, "worktree", "add", str(wt), "-b", br, MAIN_BRANCH, check=True)
    subprocess.run(["cmd", "/c", "mklink", "/J", str(wt / "model"), str(MAIN / "model")], capture_output=True)
    if (MAIN / ".env").exists():
        (wt / ".env").write_bytes((MAIN / ".env").read_bytes())
    print(f"[wt] created {wt} on {br} at {_git(MAIN, 'rev-parse', '--short', MAIN_BRANCH).stdout.strip()}")
    return 0


def rm_wt(name: str) -> int:
    """Remove a task worktree safely: unlink the model/ junction FIRST (never follow it), then the worktree;
    delete the branch only if it is merged into main."""
    wt = HERE / name
    j = wt / "model"
    if j.exists() or os.path.islink(j):
        subprocess.run(["cmd", "/c", "rmdir", str(j)], capture_output=True)   # rmdir on a junction removes the link only
    if j.exists():
        print(f"[wt] refuse: could not unlink junction {j}")
        return 2
    br = _git(wt, "branch", "--show-current").stdout.strip() if wt.exists() else f"lucy/s5-{name}"
    _git(MAIN, "worktree", "remove", "--force", str(wt))
    merged = br in _git(MAIN, "branch", "--merged", MAIN_BRANCH).stdout.split()
    if br and merged:
        _git(MAIN, "branch", "-d", br)
    print(f"[wt] removed {wt}; branch {br} {'deleted (merged)' if merged else 'kept (not merged)'}")
    return 0


def _suite(wt: Path, env: dict) -> tuple[int, Path]:
    LOGS.mkdir(exist_ok=True)
    log = LOGS / f"{wt.name}-{time.strftime('%H%M%S')}.log"
    rc = 0
    with open(log, "w", encoding="utf-8") as out:
        r = subprocess.run([sys.executable, "tests/run_all.py", "-j", "6"], cwd=wt, stdout=out,
                           stderr=subprocess.STDOUT, env=env)
        rc |= r.returncode
        out.write("\n===== LINT =====\n")
        out.flush()
        r2 = subprocess.run([sys.executable, "tools/lint.py"], cwd=wt, stdout=out, stderr=subprocess.STDOUT, env=env)
        rc |= r2.returncode
    return rc, log


def _summary(log: Path) -> None:
    keep = ("FAIL", "TIMEOUT", "PASS ", "HATA", "[OK ]", "LINT", "Traceback", "Error")
    for line in log.read_text(encoding="utf-8", errors="replace").splitlines():
        s = line.strip()
        if s.startswith("[PASS") or s.startswith("[SKIP"):
            continue
        if any(k in s for k in keep):
            print(s[:300])


def gate(wt: Path, msg: Path | None, regen: bool, env: dict) -> int:
    br = _git(wt, "branch", "--show-current").stdout.strip()
    if not br or br == MAIN_BRANCH:
        print(f"[gate] refuse: {wt} is on '{br}'")
        return 2
    slot_marker = HERE / "live" / ".slot_active"
    if slot_marker.exists() or (MAIN / ".git" / "MERGE_HEAD").exists():
        # we hold the lock, so no live slot is running: a marker here belongs to a killed slot (R2-1) -> recover
        rec = subprocess.run([sys.executable, str(HERE / "live" / "c5_slot.py"), "--recover", "--no-lock"])
        if rec.returncode != 0 or slot_marker.exists():
            print(f"[gate] refuse: C5 live-slot recovery failed (rc {rec.returncode}); see c5_slot.py --status")
            return 4
    main_on = _git(MAIN, "branch", "--show-current").stdout.strip()
    if main_on != MAIN_BRANCH:   # a C5 live slot left (or holds) the main checkout detached: never ff-merge there
        print(f"[gate] refuse: main checkout is on '{main_on or 'DETACHED'}', not {MAIN_BRANCH}")
        return 4
    staged = _git(wt, "diff", "--cached", "--name-only").stdout.split()
    if staged:
        if not msg or not msg.exists():
            print("[gate] staged changes but no -m MSGFILE")
            return 2
        c = subprocess.run(["git", "-C", str(wt), "-c", "user.name=Eraychu", "-c", "user.email=eraychu@local",
                            "commit", "-q", "-F", str(msg)], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", env=env)
        if c.returncode != 0:
            print("[gate] commit refused:\n" + "\n".join(
                ln for ln in (c.stdout + c.stderr).splitlines() if not ln.startswith("[PASS"))[-3000:])
            return 6
        print(f"[gate] committed {len(staged)} files")
    unstaged = _git(wt, "status", "--porcelain").stdout.strip()
    if unstaged:
        print(f"[gate] note: uncommitted changes left out of the merge:\n{unstaged[:800]}")
    r = _git(wt, "rebase", MAIN_BRANCH)
    if r.returncode != 0:
        conflicts = _git(wt, "diff", "--name-only", "--diff-filter=U").stdout.split()
        _git(wt, "rebase", "--abort")
        print(f"[gate] rebase conflict in: {conflicts or r.stderr.strip()[-400:]}")
        return 3
    if regen:
        g = subprocess.run([sys.executable, "tools/regen_tool_golden.py"], cwd=wt, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", env=env)
        print(f"[gate] {g.stdout.strip()}")
        if _git(wt, "status", "--porcelain", "tests/fixtures/tool_defs_golden.json").stdout.strip():
            _git(wt, "add", "tests/fixtures/tool_defs_golden.json", check=True)
            c = subprocess.run(["git", "-C", str(wt), "-c", "user.name=Eraychu", "-c", "user.email=eraychu@local",
                                "commit", "-q", "-m", "Regenerate tool golden after rebase\n\n"
                                "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"],
                               capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
            if c.returncode != 0:
                print("[gate] golden commit refused:\n" + (c.stdout + c.stderr)[-2000:])
                return 6
    ahead = _git(wt, "rev-list", "--count", f"{MAIN_BRANCH}..HEAD").stdout.strip()
    if ahead == "0":
        print("[gate] nothing to merge (branch has no commits beyond main)")
        return 0
    rc, log = _suite(wt, env)
    _summary(log)
    if rc != 0:
        print(f"[gate] RED - not merged. log={log}")
        return 1
    m = _git(MAIN, "merge", "--ff-only", br)
    if m.returncode != 0:
        print(f"[gate] ff-merge failed: {m.stderr.strip()[-600:]}")
        return 4
    print(f"[gate] MERGED {br} -> {MAIN_BRANCH} at {_git(MAIN, 'rev-parse', '--short', 'HEAD').stdout.strip()} "
          f"(+{ahead} commits). log={log}")
    return 0


def main() -> int:
    argv = sys.argv[1:]
    if argv[:1] == ["--new-wt"]:
        return new_wt(argv[1])
    if argv[:1] == ["--rm-wt"]:
        return rm_wt(argv[1])
    cmd: list[str] = []
    if "--" in argv:
        i = argv.index("--")
        argv, cmd = argv[:i], argv[i + 1:]
    exec_mode = "--exec" in argv
    gate_mode = "--gate" in argv
    max_wait = 200.0
    if "--max-wait" in argv:
        max_wait = float(argv[argv.index("--max-wait") + 1])
    msg = Path(argv[argv.index("-m") + 1]) if "-m" in argv else None
    pos = [a for j, a in enumerate(argv)
           if not a.startswith("-") and (j == 0 or argv[j - 1] not in ("--max-wait", "-m"))]
    wt = Path(pos[0]).resolve()
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    env.pop("JARVIS_REAL_DATA", None)

    fh, waited = _acquire(max_wait, wt.name)
    if fh is None:
        print(f"[suite] lock busy for {waited:.0f}s (another track's suite is running) - run the same command again")
        return BUSY
    print(f"[suite] lock acquired for {wt.name} after {waited:.0f}s", flush=True)

    try:
        if exec_mode:
            return subprocess.run(cmd, cwd=wt, env=env).returncode
        if gate_mode:
            return gate(wt, msg, "--regen-golden" in argv, env)
        rc, log = _suite(wt, env)
    finally:
        _release(fh)
    _summary(log)
    print(f"[suite] {wt.name} rc={rc} log={log}")
    return rc


if __name__ == "__main__":
    sys.exit(main())
