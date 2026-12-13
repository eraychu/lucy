"""Pure-Python reader of the RKAP animation pack (`frontend/animations/animations.pak`, 87 clips).

Layout (mirrors `frontend/js/vrm/animationPack.js`, the writer of record):
  0 'RKAP' u32 magic | 4 u16 version (1) | 6 u16 flags | 8 u32 index byte length | 12 index JSON (utf8) |
  payload at the next 4-byte aligned offset. Index: {"version", "hipsHeight", "clips": {key: {"n": name, "d": seconds,
  "t": [[offset, count], ...] shared time arrays (float32), "r": {bone: [timesIndex, offset]} int16 quaternions
  (x, y, z, w) / 32767 per time, "p": [timesIndex, offset] | null float32 hips (x, y, z)}}}.
Facts the move system relies on: tracks are named by VRM humanoid bone (camelCase, e.g. `rightUpperArm`); values are
ABSOLUTE local rotations in VRM 1.0 *normalized* space (rest = identity, the character faces +Z, her right side is -X);
clips were baked at mixed rates (mostly 30 fps, some 24 / 60; the time arrays are explicit, so nothing here assumes a rate); hips position is stored
at the reference model's scale (`hipsHeight`).

Read only. The pack hash here is a file-level hash used for staleness stamps; the catalogue's per-clip content hashes
live in `core/mind/gesture_catalog.py`.
"""
from __future__ import annotations

import bisect
import hashlib
import json
import struct
import threading
from pathlib import Path

from core.mind.move_math import IDENTITY, Quat, qnorm, slerp

ROOT = Path(__file__).resolve().parent.parent.parent
PACK_PATH = ROOT / "frontend" / "animations" / "animations.pak"
IDLE_KEY = "animations/vrma_gen/mixamo/Idle.vrma"   # `CLIPS.idle` in frontend/js/avatar.js: the base the body returns to
_MAGIC = 0x50414B52
_QUANT = 32767.0
_LOCK = threading.Lock()


class PakClip:
    """One decoded clip: `times` (shared list per track), `rot` {bone: (times, [quat, ...])}, `pos` (times, [(x, y, z)])."""

    def __init__(self, key: str, name: str, duration: float,
                 rot: dict[str, tuple[list[float], list[Quat]]],
                 pos: tuple[list[float], list[tuple[float, float, float]]] | None):
        self.key = key
        self.name = name
        self.duration = duration
        self.rot = rot
        self.pos = pos

    def bone_quat(self, bone: str, t: float) -> Quat | None:
        tr = self.rot.get(bone)
        if tr is None:
            return None
        return _sample(tr[0], tr[1], t)

    def pose_at(self, t: float) -> dict[str, Quat]:
        return {b: _sample(ts, qs, t) for b, (ts, qs) in self.rot.items()}

    def hips_y_at(self, t: float) -> float | None:
        """Hips height (reference-model metres) at `t`, None when the clip has no position track."""
        if self.pos is None:
            return None
        ts, ps = self.pos
        i, u = _locate(ts, t)
        a, b = ps[i], ps[min(i + 1, len(ps) - 1)]
        return a[1] + (b[1] - a[1]) * u


def _locate(times: list[float], t: float) -> tuple[int, float]:
    if t <= times[0]:
        return 0, 0.0
    if t >= times[-1]:
        return len(times) - 1, 0.0
    i = bisect.bisect_right(times, t) - 1
    span = times[i + 1] - times[i]
    return i, ((t - times[i]) / span if span > 1e-9 else 0.0)


def _sample(times: list[float], quats: list[Quat], t: float) -> Quat:
    i, u = _locate(times, t)
    if u <= 0.0 or i + 1 >= len(quats):
        return quats[i]
    return slerp(quats[i], quats[i + 1], u)


class Pack:
    def __init__(self, path: Path):
        self.path = path
        self.raw = path.read_bytes()
        magic, _ver, _flags, jlen = struct.unpack_from("<IHHI", self.raw, 0)
        if magic != _MAGIC:
            raise ValueError("not an RKAP pack")
        self.index = json.loads(self.raw[12:12 + jlen].decode("utf-8"))
        self._base = (12 + jlen + 3) & ~3
        self.hips_height = float(self.index.get("hipsHeight") or 0.0)
        self._clips: dict[str, PakClip] = {}

    @property
    def keys(self) -> list[str]:
        return list(self.index.get("clips", {}))

    def has(self, key: str) -> bool:
        return key in self.index.get("clips", {})

    def clip(self, key: str) -> PakClip | None:
        with _LOCK:
            got = self._clips.get(key)
            if got is not None:
                return got
            e = self.index.get("clips", {}).get(key)
            if e is None:
                return None
            got = self._decode(key, e)
            self._clips[key] = got
            return got

    def _decode(self, key: str, e: dict) -> PakClip:
        base, raw = self._base, self.raw
        times = [list(struct.unpack_from(f"<{n}f", raw, base + off)) for off, n in e["t"]]
        rot: dict[str, tuple[list[float], list[Quat]]] = {}
        for bone, (ti, off) in e["r"].items():
            ts = times[ti]
            vals = struct.unpack_from(f"<{4 * len(ts)}h", raw, base + off)
            rot[bone] = (ts, [qnorm((vals[i] / _QUANT, vals[i + 1] / _QUANT, vals[i + 2] / _QUANT, vals[i + 3] / _QUANT))
                              for i in range(0, len(vals), 4)])
        pos = None
        if e.get("p"):
            ti, off = e["p"]
            ts = times[ti]
            v = struct.unpack_from(f"<{3 * len(ts)}f", raw, base + off)
            pos = (ts, [(v[i], v[i + 1], v[i + 2]) for i in range(0, len(v), 3)])
        return PakClip(key, str(e.get("n", key)), float(e.get("d", 0.0)), rot, pos)


_PACKS: dict[tuple[str, int, int], Pack] = {}


def load(path: Path | str | None = None) -> Pack:
    """The pack at `path` (default: the shipped one), cached by path + size + mtime."""
    p = Path(path or PACK_PATH)
    st = p.stat()
    sig = (str(p), st.st_size, st.st_mtime_ns)
    with _LOCK:
        got = _PACKS.get(sig)
    if got is None:
        got = Pack(p)
        with _LOCK:
            _PACKS.clear()
            _PACKS[sig] = got
    return got


def pack_hash(path: Path | str | None = None) -> str:
    """sha256 (first 16 hex) of the whole pack file: the staleness stamp of the generated config files."""
    return hashlib.sha256(Path(path or PACK_PATH).read_bytes()).hexdigest()[:16]


def rest_pose(pack: Pack | None = None) -> dict[str, Quat]:
    """The rest pose: the idle clip's pose at t = 0 (the base the body returns to)."""
    pk = pack or load()
    c = pk.clip(IDLE_KEY)
    return c.pose_at(0.0) if c else {}


def pose_of(base: str, pack: Pack | None = None) -> dict[str, Quat] | None:
    """Pose of a base string: "rest" or "<pak key>@<t>". None when it cannot be resolved."""
    pk = pack or load()
    if base == "rest":
        return rest_pose(pk)
    key, sep, ts = base.rpartition("@")
    if not sep:
        return None
    try:
        t = float(ts)
    except ValueError:
        return None
    c = pk.clip(key)
    if c is None or not (0.0 <= t <= c.duration + 1e-6):
        return None
    return c.pose_at(t)


__all__ = ["IDENTITY", "IDLE_KEY", "PACK_PATH", "Pack", "PakClip", "load", "pack_hash", "pose_of", "rest_pose"]
