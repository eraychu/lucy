"""Evidence vault - verified evidence frames/notes that missions can cite (plain query API, no wiring).

Frames come from `perception.frame_ring` (or are handed in), are stored under `data/evidence/<mission>/`, and are
indexed in one atomic JSON file. Every entry carries a sha256 so `verify()` can prove the bytes are still the ones
captured (a claim of evidence is not evidence).

Privacy (red line: external data / Eray's privacy):
- Frames whose window title is sensitive or a call/meeting are NEVER stored (`sensitive_fn`, default = the omni_watch
  shield; fails closed when the shield cannot load or raises). A frame with no window title is refused too: an
  unknown window cannot be checked. The refusal is silent about content: only the reason is returned. UIA IsPassword
  is not visible here (the vault sees titles only); callers that know more pass a stricter `sensitive_fn`.
- Text notes and titles are scrubbed with the shared `tools.sysinspect.scrub` (formatting/redaction only, ADR-043).
- Nothing here publishes events, calls will/initiative, or starts a thread; it is a passive store.

Disk: total size is capped (engineering limit, ADR-044); when over, the oldest entries are evicted first. An entry
larger than the whole cap is refused before it is written. On load, index entries whose path escapes the root or whose
file is gone are dropped, and evidence files the index does not list (crash leftovers) are deleted, so the cap covers
everything on disk. Every save also writes `index.json.bak`; a corrupt index recovers from it, and when both are lost
the index is rebuilt from the files on disk (evidence is never deleted without a trustworthy listing). An index that
exists but cannot be read (transient lock) opens the vault degraded for the run: no sweep, no store, no save.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import threading
import time
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass
from pathlib import Path

from core.data_paths import atomic_write_json, data_file
from core import config
from tools.sysinspect import scrub as _shared_scrub

DISK_CAP_BYTES = config.get("kanit.disk_tavani_mb") * 1024 * 1024   # engineering limit (ADR-044)
INDEX_READ_TRIES = config.get("kanit.index_read_tries")  # engineering limit (ADR-044): reads of a transiently locked index
INDEX_READ_RETRY_SN = config.get("kanit.index_read_retry_sec")  # engineering limit (ADR-044)
_LOG = logging.getLogger(__name__)
_ID_RE = re.compile(r"[^A-Za-z0-9_-]")  # formatting only (ADR-043): path-safe mission id
_EXTS = (".jpg", ".txt", ".part")


@dataclass(frozen=True)
class Evidence:
    id: str
    mission: str
    kind: str          # "frame" | "note"
    ts: float
    path: str          # relative to the vault root
    sha256: str
    size: int
    title: str = ""
    note: str = ""


def scrub(text: str) -> str:
    """Mask secret-looking spans (redaction only; the shared sysinspect scrub, unbounded)."""
    return _shared_scrub(text or "", limit=None)


def _default_sensitive(title: str) -> str:
    """Reason string when the window must not be stored ('' = fine). Fail closed if the shield is unavailable."""
    try:
        from perception.omni_watch import _sensitive_reason
        return _sensitive_reason(title) or ""
    except Exception:  # noqa: BLE001 - shield missing: refuse rather than store unchecked
        return "gizlilik kalkani yok"


def _mid(mission: str) -> str:
    return _ID_RE.sub("_", str(mission or ""))[:64] or "_"


class EvidenceVault:
    def __init__(
        self,
        root: Path | str | None = None,
        cap_bytes: int = DISK_CAP_BYTES,
        clock: Callable[[], float] = time.time,
        sensitive_fn: Callable[[str], str] | None = None,
    ) -> None:
        self._root = Path(root) if root is not None else data_file("JARVIS_EVIDENCE_DIR", "evidence")
        self._cap = max(0, int(cap_bytes))
        self._clock = clock
        self._sensitive = sensitive_fn or _default_sensitive
        self._lock = threading.RLock()
        self._items: list[Evidence] = []
        self._degraded = False          # index present but unreadable this run: read-only, no sweep, no store
        with self._lock:
            self._items = self._load_locked()
            self._evict_locked()
        self._seq = len(self._items)

    # ---- persistence -------------------------------------------------
    @property
    def root(self) -> Path:
        return self._root

    def _index(self) -> Path:
        return self._root / "index.json"

    def _inside(self, rel: str) -> Path | None:
        """Absolute path of `rel` if it stays inside the root (a tampered index cannot reach other files)."""
        try:
            root = self._root.resolve()
            full = (root / rel).resolve()
        except (OSError, ValueError):
            return None
        return full if root in full.parents else None

    def _bak(self) -> Path:
        return self._root / "index.json.bak"

    def _read_index(self, path: Path) -> list[Evidence]:
        """Parse one index file. FileNotFoundError / ValueError-family = missing / corrupt; any other OSError (AV or
        indexer lock, a read racing a writer's os.replace) is retried briefly, then re-raised as transient."""
        text = ""
        for attempt in range(INDEX_READ_TRIES):
            try:
                text = path.read_text(encoding="utf-8")
                break
            except FileNotFoundError:
                raise
            except OSError:
                if attempt + 1 >= INDEX_READ_TRIES:
                    raise
                time.sleep(INDEX_READ_RETRY_SN)
        raw = json.loads(text)
        return [Evidence(**e) for e in raw.get("items", [])]

    def _load_locked(self) -> list[Evidence]:
        """Index -> .bak -> rebuild from disk. Files are swept only when the listing is trustworthy (index or .bak
        read); an index that exists but cannot be read (transient OSError) opens the vault degraded: no sweep, no
        writes."""
        items: list[Evidence] | None = None
        try:
            items = self._read_index(self._index())
        except FileNotFoundError:
            pass
        except (ValueError, TypeError, AttributeError):
            _LOG.warning("evidence index corrupt; trying the .bak copy")
            try:
                self._index().replace(self._index().with_suffix(".corrupt"))
            except OSError:
                pass
        except OSError:
            _LOG.warning("evidence index unreadable (transient?); vault degraded for this run", exc_info=True)
            self._degraded = True
            return []
        recovered = False
        if items is None:
            try:
                items = self._read_index(self._bak())
                recovered = True
            except FileNotFoundError:
                pass
            except (ValueError, TypeError, AttributeError):
                _LOG.warning("evidence .bak corrupt too; rebuilding the index from disk")
            except OSError:
                _LOG.warning("evidence .bak unreadable; vault degraded for this run", exc_info=True)
                self._degraded = True
                return []
        rebuilt = items is None
        kept: list[Evidence] = []
        known: set[str] = set()
        for e in items or []:
            p = self._inside(e.path)
            if p is not None and p.is_file():
                kept.append(e)
                known.add(str(p))
        if rebuilt:
            kept.extend(self._adopt_unlisted(known))   # no trustworthy listing: keep the files, never delete evidence
        self._sweep_orphans(known, parts_only=rebuilt)
        if (rebuilt and kept) or recovered or len(kept) != len(items or []):
            self._items = kept
            self._save_locked()
        return kept

    def _adopt_unlisted(self, known: set[str]) -> list[Evidence]:
        """Entries for evidence files no listing names (index and .bak both lost). The sha256 is computed now, so
        verify() proves the bytes unchanged since this rebuild, not since capture; the note says so."""
        out: list[Evidence] = []
        if not self._root.is_dir():
            return out
        for sub in sorted(self._root.iterdir()):
            if not sub.is_dir():
                continue
            for f in sorted(sub.iterdir()):
                if not f.is_file() or f.suffix not in (".jpg", ".txt") or str(f.resolve()) in known:
                    continue
                try:
                    data = f.read_bytes()
                    ts = f.stat().st_mtime
                except OSError:
                    continue
                kind = "frame" if f.suffix == ".jpg" else "note"
                out.append(Evidence(f.stem, sub.name, kind, float(ts), f"{sub.name}/{f.name}",
                                    hashlib.sha256(data).hexdigest(), len(data), "", "index rebuilt"))
                known.add(str(f.resolve()))
        return out

    def _sweep_orphans(self, known: set[str], parts_only: bool = False) -> None:
        """Delete evidence files the index does not list (they would escape the disk cap); `.part` crash leftovers
        always go."""
        if not self._root.is_dir():
            return
        for sub in self._root.iterdir():
            if not sub.is_dir():
                continue
            for f in sub.iterdir():
                if not f.is_file() or f.suffix not in _EXTS or str(f.resolve()) in known:
                    continue
                if parts_only and f.suffix != ".part":
                    continue
                try:
                    f.unlink()
                except OSError:
                    pass

    def _save_locked(self) -> None:
        if self._degraded:
            return                      # the on-disk index was unreadable: never overwrite it with a partial view
        self._root.mkdir(parents=True, exist_ok=True)
        payload = {"v": 1, "items": [asdict(e) for e in self._items]}
        atomic_write_json(self._index(), payload)
        try:
            atomic_write_json(self._bak(), payload)   # last good copy for corrupt-index recovery (guard E.6)
        except OSError:
            _LOG.warning("evidence .bak write failed", exc_info=True)

    def _evict_locked(self) -> bool:
        total = sum(e.size for e in self._items)
        evicted = False
        while self._items and total > self._cap:
            old = min(self._items, key=lambda e: e.ts)
            self._items.remove(old)
            total -= old.size
            evicted = True
            p = self._inside(old.path)
            if p is not None:
                try:
                    p.unlink()
                except OSError:
                    pass
        return evicted

    def _store_locked(
        self, mission: str, kind: str, ts: float, data: bytes, ext: str, title: str, note: str,
    ) -> Evidence | None:
        """Write one entry; None when it alone exceeds the disk cap. Re-storing identical bytes for the same
        mission at the same time returns the existing entry (capture_window over an overlapping range)."""
        if len(data) > self._cap or self._degraded:
            return None
        mid = _mid(mission)
        digest = hashlib.sha256(data).hexdigest()
        for e in self._items:
            if e.mission == mid and e.kind == kind and e.ts == float(ts) and e.sha256 == digest:
                return e
        ids = {e.id for e in self._items}
        while True:
            self._seq += 1
            eid = f"{mid}-{int(ts * 1000)}-{self._seq}"
            if eid not in ids:
                break
        rel = f"{mid}/{eid}.{ext}"
        full = self._root / rel
        full.parent.mkdir(parents=True, exist_ok=True)
        part = full.with_name(f"{full.stem}.{os.getpid()}.part")
        part.write_bytes(data)
        os.replace(part, full)
        ev = Evidence(eid, mid, kind, float(ts), rel, digest, len(data), scrub(title)[:200], scrub(note)[:500])
        self._items.append(ev)
        self._evict_locked()
        self._save_locked()
        return ev if ev in self._items else None

    # ---- capture -----------------------------------------------------
    def add_frame(self, mission: str, frame, note: str = "") -> tuple[Evidence | None, str]:
        """Store one Frame. Returns (entry, "") or (None, reason) when refused (sensitive/untitled/empty/too big)."""
        jpeg = getattr(frame, "jpeg", b"") or b""
        if not jpeg:
            return None, "bos kare"
        title = (getattr(frame, "title", "") or "").strip()
        if not title:
            return None, "pencere bilinmiyor"
        try:
            reason = self._sensitive(title)
        except Exception:  # noqa: BLE001 - a broken shield refuses (fail closed)
            reason = "gizlilik kalkani hatasi"
        if reason:
            return None, reason
        with self._lock:
            ev = self._store_locked(mission, "frame", float(frame.ts), jpeg, "jpg", title, note)
        if ev is None:
            return None, ("kanit dizini okunamadi" if self._degraded else "disk tavani")
        return ev, ""

    def capture_window(self, mission: str, t0: float, t1: float, frames=None, note: str = "") -> list[Evidence]:
        """Store every non-sensitive frame of `frames` (default RING) in [t0, t1]; sensitive ones are skipped."""
        if frames is None:
            from perception.frame_ring import RING
            frames = RING
        out: list[Evidence] = []
        for f in frames.between(t0, t1):
            ev, _ = self.add_frame(mission, f, note)
            if ev is not None:
                out.append(ev)
        return out

    def add_note(self, mission: str, text: str, title: str = "") -> Evidence | None:
        """Store a scrubbed text note (e.g. a command output excerpt) as evidence; None if over the disk cap."""
        body = scrub(text or "").encode("utf-8")
        with self._lock:
            return self._store_locked(mission, "note", self._clock(), body, "txt", title, "")

    # ---- queries -----------------------------------------------------
    def items(self, mission: str | None = None, kind: str | None = None) -> list[Evidence]:
        mid = _mid(mission) if mission is not None else None
        with self._lock:
            return [e for e in self._items
                    if (mid is None or e.mission == mid) and (kind is None or e.kind == kind)]

    def get(self, eid: str) -> Evidence | None:
        with self._lock:
            return next((e for e in self._items if e.id == eid), None)

    def read_bytes(self, eid: str) -> bytes | None:
        ev = self.get(eid)
        p = self._inside(ev.path) if ev is not None else None
        if p is None:
            return None
        try:
            return p.read_bytes()
        except OSError:
            return None

    def verify(self, eid: str) -> bool:
        """True only if the stored bytes still match the recorded sha256 and size."""
        ev = self.get(eid)
        data = self.read_bytes(eid) if ev else None
        return bool(ev and data is not None and len(data) == ev.size and hashlib.sha256(data).hexdigest() == ev.sha256)

    def verified(self, mission: str) -> list[Evidence]:
        return [e for e in self.items(mission) if self.verify(e.id)]

    def usage_bytes(self) -> int:
        with self._lock:
            return sum(e.size for e in self._items)

    # ---- removal -----------------------------------------------------
    def drop_mission(self, mission: str) -> int:
        """Delete a mission's evidence (files + index entries); returns entries removed."""
        mid = _mid(mission)
        with self._lock:
            gone = [e for e in self._items if e.mission == mid]
            if not gone or self._degraded:
                return 0
            self._items = [e for e in self._items if e.mission != mid]
            shutil.rmtree(self._root / mid, ignore_errors=True)
            self._save_locked()
            return len(gone)

    def clear(self) -> None:
        with self._lock:
            if self._degraded:
                return
            self._items = []
            shutil.rmtree(self._root, ignore_errors=True)


def scrub_all(texts: Iterable[str]) -> list[str]:
    return [scrub(t) for t in texts]
