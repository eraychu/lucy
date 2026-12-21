"""Private data root for automated runs (2026-11-23 stability #4, root fix).

Claude's live harness runs (c5_slot desktop slots, `tools/lucy_drive.py`) used to start the real Lucy on Eray's real
`data/` and `memory/jarvis.db`: test lines, a 0.93 annoyance and test memories leaked into her persona. Now every
automated run launches Lucy with `JARVIS_DATA_ROOT` pointing at a fresh copy made by `seed()`, and `core.data_paths`
sends every persistent store there (see its module doc for the layout).

- `seed(root)`: copies Eray's current state into an empty `root` (data/*, memory DB via the SQLite backup API, the
  conversation tail, code-state files, the own-space tree) and writes the marker `LUCY_ISOLATED_ROOT.json`.
  Never copied: secrets (`.env`, `*token*`, `*secret*`, `*key*`), the browser profile (cookies), the acquaintance
  book (raw Eray lines, privacy rule of `state_backup`), the laugh samples (audio). Secrets stay where they are and
  are only read.
- `start_refusal()`: why Lucy must not start, or None. With the dev API on (`JARVIS_DEV_API=1`, harness only) an
  isolated root is mandatory; a root that is set must be a seeded one outside the real stores. Eray's normal start
  sets neither variable and is unaffected.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import time
from pathlib import Path

from core import data_paths

MARKER = "LUCY_ISOLATED_ROOT.json"
DEV_ENV = "JARVIS_DEV_API"
_SECRET_PARTS = ("token", "secret", "key")
_SKIP_DATA = {"browser_profile", "laugh_samples", "acquaintance.json"}
_SKIP_OWN = {"boing-env", "gpu-vision-env", "models"}
_CONFIG_FILES = (".code_state.json", "changelog_history.jsonl")


def _is_secret(name: str) -> bool:
    low = name.lower()
    return low == ".env" or any(p in low for p in _SECRET_PARTS)


def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _copy_verified(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
    if _sha(src) != _sha(dst):
        raise OSError(f"copy did not verify: {src}")


def _copy_db(src: Path, dst: Path) -> None:
    """Consistent copy of a live SQLite DB (backup API, read-only source) + integrity check of the copy."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    s = sqlite3.connect(f"file:{src.as_posix()}?mode=ro", uri=True, timeout=15)
    try:
        d = sqlite3.connect(str(dst))
        try:
            s.backup(d)
            ok = d.execute("PRAGMA integrity_check").fetchone()
        finally:
            d.close()
    finally:
        s.close()
    if not ok or ok[0] != "ok":
        raise OSError(f"db copy failed integrity_check: {ok}")


def _real_local() -> Path:
    return Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))


def seed(root: Path | str, *, src: Path | None = None, local: Path | None = None) -> dict:
    """Fill the empty `root` with a copy of the real state and mark it. Returns a small report. Raises on any
    failure (the caller must not start Lucy then). `src` / `local` exist for tests (default: the repo, the real
    %LOCALAPPDATA%)."""
    root = Path(root)
    base = Path(src) if src is not None else data_paths.BASE_DIR
    loc = Path(local) if local is not None else _real_local()
    why = _unsafe_location(root, base, loc)
    if why:
        raise ValueError(f"refuse to seed {root}: {why}")
    if root.exists() and any(root.iterdir()):
        raise ValueError(f"refuse to seed {root}: not empty (a root is seeded once, fresh)")
    root.mkdir(parents=True, exist_ok=True)
    rep = {"files": 0, "skipped": []}
    data = base / "data"
    if data.is_dir():
        for dirpath, dirs, files in os.walk(data):
            rel_dir = Path(dirpath).relative_to(data)
            if rel_dir == Path("."):
                rep["skipped"] += [d for d in dirs if d in _SKIP_DATA]
                dirs[:] = [d for d in dirs if d not in _SKIP_DATA]
            for f in files:
                rel = rel_dir / f
                if _is_secret(f) or (rel_dir == Path(".") and f in _SKIP_DATA) or f.endswith(".tmp"):
                    rep["skipped"].append(rel.as_posix())
                    continue
                _copy_verified(Path(dirpath) / f, root / "data" / rel)
                rep["files"] += 1
    (root / "data").mkdir(parents=True, exist_ok=True)
    mem = base / "memory"
    if (mem / "jarvis.db").is_file():
        _copy_db(mem / "jarvis.db", root / "memory" / "jarvis.db")
        rep["files"] += 1
    if (mem / "gist_tail.jsonl").is_file():
        _copy_verified(mem / "gist_tail.jsonl", root / "memory" / "gist_tail.jsonl")
        rep["files"] += 1
    for n in _CONFIG_FILES:
        if (base / "config" / n).is_file():
            _copy_verified(base / "config" / n, root / "config" / n)
            rep["files"] += 1
    own = loc / "Lucy"   # own space (Y2) + Gelistirme; LucyYedek (Eray's extension backups) is not copied
    if own.is_dir():
        for dirpath, dirs, files in os.walk(own):
            if Path(dirpath) == own:
                rep["skipped"] += [d for d in dirs if d in _SKIP_OWN]
                dirs[:] = [d for d in dirs if d not in _SKIP_OWN]
            for f in files:
                if _is_secret(f):
                    continue
                p = Path(dirpath) / f
                _copy_verified(p, root / "LocalAppData" / "Lucy" / p.relative_to(own))
                rep["files"] += 1
    (root / "LocalAppData").mkdir(exist_ok=True)
    info = {"purpose": "automated run (isolated copy; Eray's real data is never written)",
            "created": time.strftime("%Y-%m-%d %H:%M:%S"), "source": str(base), "files": rep["files"]}
    data_paths.atomic_write_json(root / MARKER, info, indent=1)
    return rep


def _under(p: Path, parent: Path) -> bool:
    try:
        p.relative_to(parent)
        return True
    except ValueError:
        return False


def _unsafe_location(root: Path, base: Path, local: Path) -> str | None:
    """Why `root` overlaps a real store (or the repo), or None."""
    try:
        r = Path(os.path.realpath(root))
        b = Path(os.path.realpath(base))
        reals = [b / "data", b / "memory", b / "config", Path(os.path.realpath(local)) / "Lucy",
                 Path(os.path.realpath(local)) / "LucyYedek"]
    except (OSError, ValueError) as e:
        return f"path not resolvable ({e.__class__.__name__})"
    if _under(r, b):
        return "inside the Lucy repo"
    for real in reals:
        if _under(r, real) or _under(real, r):
            return f"overlaps a real store ({real})"
    return None


def start_refusal(env: dict | None = None) -> str | None:
    """Reason Lucy must refuse to start, or None (Eray's normal start: no dev API, no root -> None)."""
    env = os.environ if env is None else env
    raw = (env.get(data_paths.ROOT_ENV) or "").strip()
    dev = env.get(DEV_ENV) == "1"
    if not raw:
        if dev:
            return (f"{DEV_ENV}=1 (otomatik çalıştırma) ama {data_paths.ROOT_ENV} yok: Lucy Eray'in gerçek verisiyle "
                    "açılmaz. c5_slot.py ya da tools/lucy_drive.py start ile başlat (yalıtılmış veri kökü kurar).")
        return None
    root = Path(raw)
    why = _unsafe_location(root, data_paths.BASE_DIR, _real_local())
    if why:
        return f"{data_paths.ROOT_ENV}={raw} gerçek veri değil olmalı: {why}"
    if not (root / MARKER).is_file():
        return f"{data_paths.ROOT_ENV}={raw} tohumlanmış bir kök değil ({MARKER} yok); core.data_isolation.seed kullan"
    return None


def refuse_unisolated_start() -> None:
    """Entry-point guard: print the reason and exit(4) when `start_refusal()` says so."""
    why = start_refusal()
    if why:
        print(f"[HATA] Lucy başlatılmadı: {why}", flush=True)
        raise SystemExit(4)
