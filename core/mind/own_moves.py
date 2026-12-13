"""Her own move library: the single writer of `data/lucy_moves/` (LucyClip files; format in `core/mind/move_clip.py`).

Layout under `data_dir("JARVIS_LUCY_MOVES_DIR", "lucy_moves")` (an automated run's `JARVIS_DATA_ROOT` redirects it):
  <id>.json          the latest KEPT revision        <id>.r<n>.json   every kept revision (history, immutable)
  _draft/<id>.json   the current draft (not yet kept; one per id)
  _trash/<id>__<ms>/ a deleted move with all its files (restorable; deleting is not a red line)

Revisions: `rev` is monotonic per id and never reused (a new draft is max(kept, draft, trashed) + 1), so the renderer's
per-URL cache (`lucyclip:<id>@<rev>`) can never serve stale content. A draft can be played by its own rev before `keep`.
Every write is validated first (`move_clip.validate`); nothing here talks to the body or to any model.

Results of the mutating calls are dicts with Turkish sentences she can read: {"ok": bool, "errors": [...], ...}.
"""
from __future__ import annotations

import json
import re
import shutil
import threading
import time
from builtins import list as _List   # this module exports a function named `list`; annotations use the alias
from pathlib import Path
from typing import Any

from core.data_paths import atomic_write_json, data_dir
from core.mind import move_clip

_LOCK = threading.RLock()
_ID = move_clip.ID_RE
_LATEST = re.compile(r"^(own_[a-z0-9_]{1,40})\.json$")
_REV = re.compile(r"^(own_[a-z0-9_]{1,40})\.r(\d+)\.json$")
_COMPILED: dict[tuple[str, str, int], dict] = {}
_DUMPS = {"separators": (",", ":")}


# ----------------------------------------------------------------------------- paths / io

def root() -> Path:
    d = data_dir("JARVIS_LUCY_MOVES_DIR", "lucy_moves")
    (d / "_draft").mkdir(parents=True, exist_ok=True)
    (d / "_trash").mkdir(parents=True, exist_ok=True)
    return d


def _read(p: Path) -> dict | None:
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return d if isinstance(d, dict) else None


def _bad_id(cid: Any) -> str | None:
    if not isinstance(cid, str) or not _ID.match(cid):
        return "Geçersiz hareket adı (id): own_ ile başlamalı, küçük harf/rakam/alt çizgi olmalı."
    return None


def _kept_revs(cid: str) -> set[int]:
    out: set[int] = set()
    for p in root().glob(f"{cid}.r*.json"):
        m = _REV.match(p.name)
        if m and m.group(1) == cid:
            out.add(int(m.group(2)))
    return out


def _trashed_dirs(cid: str) -> _List[Path]:
    return sorted(root().joinpath("_trash").glob(f"{cid}__*"), key=lambda p: p.name)


def _trashed_max_rev(cid: str) -> int:
    best = 0
    for d in _trashed_dirs(cid):
        for p in d.glob("*.json"):
            m = _REV.match(p.name)
            if m:
                best = max(best, int(m.group(2)))
        dr = _read(d / "_draft.json")
        if dr:
            best = max(best, int(dr.get("rev", 0) or 0))
    return best


def _next_rev(cid: str) -> int:
    best = max(_kept_revs(cid), default=0)
    dr = _read(root() / "_draft" / f"{cid}.json")
    if dr:
        best = max(best, int(dr.get("rev", 0) or 0))
    return max(best, _trashed_max_rev(cid)) + 1


def _latest_rev(cid: str) -> int | None:
    revs = _kept_revs(cid)
    return max(revs) if revs else None


# ----------------------------------------------------------------------------- write side

def save_draft(clip: dict, author: str) -> dict:
    """Validate `clip` and, when it is valid, store it as the draft of its id with a fresh revision number.
    -> the `validate` result plus "rev" (the draft's revision, playable as `lucyclip:<id>@<rev>` before keep). Nothing
    is stored when validation fails; the errors tell her what to change."""
    with _LOCK:
        res = move_clip.validate(clip, author)
        res["rev"] = None
        if not res["ok"]:
            return res
        c = res["clip"]
        cid = c["id"]
        c["rev"] = _next_rev(cid)
        prev = _read(root() / f"{cid}.json")
        c["created"] = int((prev or {}).get("created") or c.get("created") or time.time())
        atomic_write_json(root() / "_draft" / f"{cid}.json", c, **_DUMPS)
        res["rev"] = c["rev"]
        return res


def keep(cid: str) -> dict:
    """Make the draft of `cid` a kept revision (history file + the latest copy). The draft is validated again.
    -> {"ok", "rev", "errors"}."""
    with _LOCK:
        bad = _bad_id(cid)
        if bad:
            return {"ok": False, "rev": None, "errors": [bad]}
        dp = root() / "_draft" / f"{cid}.json"
        dr = _read(dp)
        if dr is None:
            return {"ok": False, "rev": None, "errors": [f"'{cid}' için taslak yok; önce hareketi oluştur (create_move)."]}
        res = move_clip.validate(dr, dr.get("author", "lucy"))
        if not res["ok"]:
            return {"ok": False, "rev": None, "errors": res["errors"]}
        c = res["clip"]
        c["rev"] = int(dr["rev"])
        if "created" in dr:
            c["created"] = dr["created"]
        if c["rev"] in _kept_revs(cid):
            return {"ok": False, "rev": None, "errors": [f"{cid} r{c['rev']} zaten saklı."]}
        root_ = root()
        atomic_write_json(root_ / f"{cid}.r{c['rev']}.json", c, **_DUMPS)
        atomic_write_json(root_ / f"{cid}.json", c, **_DUMPS)
        dp.unlink(missing_ok=True)
        return {"ok": True, "rev": c["rev"], "errors": []}


def delete(cid: str) -> dict:
    """Move a move (kept files and draft) to `_trash/`. Restorable with `restore`. -> {"ok", "errors"}."""
    with _LOCK:
        bad = _bad_id(cid)
        if bad:
            return {"ok": False, "errors": [bad]}
        r = root()
        files = [p for p in r.glob(f"{cid}.*json") if _LATEST.match(p.name) or _REV.match(p.name)]
        draft = r / "_draft" / f"{cid}.json"
        if not files and not draft.exists():
            return {"ok": False, "errors": [f"'{cid}' diye bir hareket yok."]}
        dest = r / "_trash" / f"{cid}__{int(time.time() * 1000)}"
        dest.mkdir(parents=True, exist_ok=True)
        for p in files:
            shutil.move(str(p), str(dest / p.name))
        if draft.exists():
            shutil.move(str(draft), str(dest / "_draft.json"))
        _drop_cache(cid)
        return {"ok": True, "errors": []}


def restore(cid: str) -> dict:
    """Bring a deleted `cid` back: the most recent trashed move that has kept files, else the most recent trashed
    draft. Refused when any file it would restore already exists (a move with that id is there now)."""
    with _LOCK:
        bad = _bad_id(cid)
        if bad:
            return {"ok": False, "errors": [bad]}
        r = root()
        dirs = _trashed_dirs(cid)
        if not dirs:
            return {"ok": False, "errors": [f"Çöpte '{cid}' yok."]}
        src = next((d for d in reversed(dirs) if (d / f"{cid}.json").exists()), dirs[-1])
        moves = [(p, r / "_draft" / f"{cid}.json" if p.name == "_draft.json" else r / p.name) for p in src.glob("*.json")]
        if any(dst.exists() for _p, dst in moves):
            return {"ok": False, "errors": [f"'{cid}' adında bir hareket şu an var; önce onu sil ya da başka ad ver."]}
        for p, dst in moves:
            shutil.move(str(p), str(dst))
        shutil.rmtree(src, ignore_errors=True)
        _drop_cache(cid)
        return {"ok": True, "errors": []}


def _drop_cache(cid: str) -> None:
    for k in [k for k in _COMPILED if k[1] == cid]:
        _COMPILED.pop(k, None)


# ----------------------------------------------------------------------------- read side

def draft(cid: str) -> dict | None:
    """The current draft of `cid`, or None."""
    with _LOCK:
        return None if _bad_id(cid) else _read(root() / "_draft" / f"{cid}.json")


def get(cid: str, rev: int | None = None) -> dict | None:
    """A kept revision (latest when `rev` is None). A given `rev` that is not kept resolves to the draft when the
    draft carries that revision (so a draft can be tried before keep). None when nothing matches."""
    with _LOCK:
        if _bad_id(cid):
            return None
        r = root()
        if rev is None:
            return _read(r / f"{cid}.json")
        got = _read(r / f"{cid}.r{int(rev)}.json")
        if got is not None:
            return got
        dr = _read(r / "_draft" / f"{cid}.json")
        return dr if dr and dr.get("rev") == int(rev) else None


def _rows() -> _List[dict]:
    r = root()
    rows: _List[dict] = []
    seen: set[str] = set()
    for p in sorted(r.glob("own_*.json")):
        m = _LATEST.match(p.name)
        c = _read(p) if m else None
        if c is None:
            continue
        seen.add(c["id"])
        rows.append(_row(c, True, (r / "_draft" / f"{c['id']}.json").exists()))
    for p in sorted((r / "_draft").glob("own_*.json")):
        c = _read(p)
        if c is not None and c.get("id") not in seen:
            rows.append(_row(c, False, True))
    return rows


def _row(c: dict, kept: bool, has_draft: bool) -> dict:
    return {"id": c["id"], "rev": c.get("rev"), "title": c.get("title", ""),
            "meaning": {"short": (c.get("meaning") or {}).get("short", "")},
            "duration_s": c.get("duration_s"), "layer": c.get("layer"), "author": c.get("author"),
            "kept": kept, "has_draft": has_draft}


def list() -> _List[dict]:
    """One row per move: the kept ones (latest revision), then draft-only ones (kept False). Row keys: id, rev, title,
    meaning.short, duration_s, layer, author, kept (+ has_draft)."""
    with _LOCK:
        return _rows()


def trash_list() -> _List[dict]:
    """One row per trashed move (the most recent trash entry of an id), same row keys as `list` -> restorable with
    `restore`. Rows carry ids and titles only, never filesystem paths."""
    with _LOCK:
        latest: dict[str, Path] = {}
        for d in sorted(root().joinpath("_trash").glob("own_*__*"), key=lambda p: p.name):
            cid = d.name.rsplit("__", 1)[0]
            if _ID.match(cid):
                latest[cid] = d                    # later directories overwrite earlier ones
        rows: _List[dict] = []
        for cid, d in sorted(latest.items()):
            kept = (d / f"{cid}.json").exists()
            c = _read(d / f"{cid}.json") if kept else _read(d / "_draft.json")
            if c is not None and c.get("id") == cid:
                rows.append(_row(c, kept, kept and (d / "_draft.json").exists()))
        return rows


def compiled(cid: str, rev: int | None = None) -> dict | None:
    """The compiled (renderer) form of a kept revision or of the draft carrying `rev`; cached by (id, rev)."""
    with _LOCK:
        if _bad_id(cid):
            return None
        if rev is None:
            rev = _latest_rev(cid)
            if rev is None:
                return None
        key = (str(root()), cid, int(rev))
        got = _COMPILED.get(key)
        if got is not None:
            return got
        c = get(cid, int(rev))
        if c is None:
            return None
        try:
            out = move_clip.compile(c)
        except ValueError:
            return None
        _COMPILED[key] = out
        return out
