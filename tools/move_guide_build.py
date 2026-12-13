"""Builds the data files of the move-creation system from the shipped animation pack and Lucy's VRM.

  config/move_rest_pose.json   the rest pose (the idle clip at t = 0) + hips height
  config/move_limits.json      per-bone absolute rotation ranges (union of the pack data and an anatomical ROM table)
                               and peak angular speeds seen in all pack clips
  config/move_pose_guide.json  what +/- x/y/z does to each bone from rest, in plain Turkish (forward kinematics on the
                               VRM skeleton; the rest pose is the idle pose)
  config/move_skeleton.json    bone offsets, segment lengths, landmarks, collision volumes and finger curl axes read from
                               the VRM, so forward / inverse kinematics run at runtime without the gitignored model

Everything is derived from data; nothing is hand-written except the Turkish phrase tables. Each file carries a
`generated_from` block (pack hash, clip count, date) so a changed pack makes the files detectably stale
(`--check` exits 1 when any file is stale or missing).

    python tools/move_guide_build.py            # rebuild the three files
    python tools/move_guide_build.py --check    # staleness check only
    python tools/move_guide_build.py --vrm PATH # skeleton source for the guide (default model/lucy.vrm)

Space and conventions: VRM 1.0 NORMALIZED space (rest = identity per bone, the character faces +Z, Y up, her right side
is -X); quaternions (x, y, z, w); Euler degrees, three.js 'XYZ' for authoring (see core/mind/move_math.py).
A clip key is a DELTA on the base: absolute = base * delta (delta in the bone's own local frame).
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import math
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.data_paths import atomic_write_text  # noqa: E402
from core.mind import move_pak  # noqa: E402
from core.mind.move_math import (  # noqa: E402
    IDENTITY, ORDERS, angle_deg_wrap, axis_angle, bone_tr, qangle, qmul, quat_to_euler, rotate,
)

CONFIG = ROOT / "config"
REST_PATH = CONFIG / "move_rest_pose.json"
LIMITS_PATH = CONFIG / "move_limits.json"
GUIDE_PATH = CONFIG / "move_pose_guide.json"
DEFAULT_VRM = ROOT / "model" / "lucy.vrm"

SAMPLE_HZ = 30                 # uniform resampling of every pack clip (time-weighted statistics)
RANGE_MARGIN_MIN_DEG = 8.0     # margin on each side of p1..p99: max(8 deg, 15 % of the p1..p99 span)
RANGE_MARGIN_FRAC = 0.15
SPEED_MARGIN = 1.5             # per-bone speed limit = p99.5 peak x 1.5 ...
SPEED_FLOOR = 4.0              # ... but at least 4 rad/s (slow bones such as the spine) ...
SPEED_CAP = 12.0               # ... and at most the global cap (design: no snaps over 12 rad/s)
ACCEL_MARGIN = 1.2            # accel_rad_s2 = p99.5 of the speed's rate of change x 1.2 ...
ACCEL_FLOOR = 25.0             # ... at least 25 rad/s^2
GIMBAL_DEG = 75.0              # |middle Euler axis| beyond this counts as gimbal exposure when choosing a bone's order
LOWER_BODY = {"hips", "leftUpperLeg", "leftLowerLeg", "leftFoot", "leftToes",
              "rightUpperLeg", "rightLowerLeg", "rightFoot", "rightToes"}   # mirrors clipUtils.js LOWER_BODY_BONES
SHAPE = {"fps": 30, "check_hz": 60, "min_duration_s": 0.3, "max_duration_s": 12.0, "max_file_bytes": 65536,
         "max_keys_per_track": 400, "max_keys_total": 8000}


# ----------------------------------------------------------------------------- small helpers

def _pct(values: list[float], p: float) -> float:
    v = sorted(values)
    if not v:
        return 0.0
    k = (len(v) - 1) * p / 100.0
    lo, hi = int(math.floor(k)), int(math.ceil(k))
    return v[lo] + (v[hi] - v[lo]) * (k - lo)


def _fmt(o, ind: int = 0) -> str:
    """JSON with inline number lists (readable diffs), two-space indent."""
    pad = "  " * ind
    if isinstance(o, dict):
        if not o:
            return "{}"
        items = [f'{pad}  {json.dumps(str(k), ensure_ascii=False)}: {_fmt(v, ind + 1)}' for k, v in o.items()]
        return "{\n" + ",\n".join(items) + "\n" + pad + "}"
    if isinstance(o, list):
        if all(not isinstance(v, (dict, list)) for v in o):
            return json.dumps(o, ensure_ascii=False)
        items = [f"{pad}  {_fmt(v, ind + 1)}" for v in o]
        return "[\n" + ",\n".join(items) + "\n" + pad + "]"
    return json.dumps(o, ensure_ascii=False)


def _stamp(pack: move_pak.Pack, extra: dict | None = None) -> dict:
    g = {"pak_file": "frontend/animations/animations.pak", "pak_hash": move_pak.pack_hash(pack.path),
         "clip_count": len(pack.keys), "rest_clip": move_pak.IDLE_KEY, "date": datetime.date.today().isoformat()}
    if extra:
        g.update(extra)
    return g


def _r(v: float, n: int = 1) -> float:
    return round(float(v), n)


# ----------------------------------------------------------------------------- rest pose

def build_rest(pack: move_pak.Pack) -> dict:
    clip = pack.clip(move_pak.IDLE_KEY)
    if clip is None:
        raise SystemExit(f"idle clip {move_pak.IDLE_KEY!r} is not in the pack")
    pose = clip.pose_at(0.0)
    return {
        "schema": "lucy_move_rest_pose/1",
        "generated_from": _stamp(pack),
        "note": "Rest pose = the idle clip at t=0 (the pose the body returns to). Quaternions (x,y,z,w) of each bone's "
                "ABSOLUTE local rotation in VRM normalized space (identity = T-pose). hips_y: hips height at t=0 in the "
                "pack's reference-model metres; hips_height: that reference model's standing height (pack scale).",
        "hips_y": _r(clip.hips_y_at(0.0) or 0.0, 5),
        "hips_height": _r(pack.hips_height, 5),
        "bones": {b: [round(c, 6) for c in q] for b, q in sorted(pose.items())},
    }


# ----------------------------------------------------------------------------- anatomical range of motion (source of truth)

# The pack only contains what the 87 mocap clips happen to do (an arm straight overhead is not in it). The limits are
# therefore the UNION of the data-derived box and an anatomical range-of-motion (ROM) box. Convention of this table:
#   * a bone's absolute local rotation = rotation from the T-pose (identity), the same quantity the limits file bounds;
#   * each entry lists (local axis, lo, hi) in DEGREES for the RIGHT side; the sample orientations are the product
#     R(axis1) * R(axis2) * R(axis3) in the listed order, over a grid of each range (corners included);
#   * the left side mirrors y and z (lo, hi -> -hi, -lo), x is unchanged (the guide's "sol ve sağ aynadır" rule);
#   * the TWIST about the bone's own axis is listed last (innermost), so swing angles are what the other axes mean
#     (the elbow is the exception: x first = the order the pack's forearm data and the authoring keys use, Rx * Ry).
# Axis meanings (right arm, bone axis -x): z - raises the arm (negative = up; -90 = straight overhead, +90 = hanging),
# y + swings it forward (90 = horizontal forward, >90 = across the chest). Right elbow: y + = flexion. Legs (bone axis -y):
# hip x - = flexion (thigh forward), z - = abduction (leg out); knee x + = flexion. Spine / neck / head (bone axis +y):
# x + = forward (nod), z + = lean / tilt to her right, y - = turn to her right. Values: standard clinical ROM
# (shoulder flexion 180 / extension 60 / abduction 180 / rotation +-90, elbow 0-150, forearm +-90, wrist 80 / 70,
# hip flexion 120 / extension 20, knee 0-140, neck flexion 45 / extension 55, rotation 80, trunk flexion 60 total ...)
# trimmed to the range a rigged body can show without poking through its own mesh.
ANATOMY: dict[str, list[tuple[str, float, float]]] = {
    "shoulder": [("z", -40, 18), ("y", -25, 25), ("x", -12, 12)],
    "upperArm": [("z", -100, 100), ("y", -60, 135), ("x", -90, 90)],
    "lowerArm": [("x", -90, 90), ("y", -5, 150)],   # x outermost = the authoring convention (twist before the hinge)
    "hand": [("z", -70, 80), ("y", -25, 35), ("x", -85, 85)],
    "hips": [("x", -35, 60), ("z", -30, 30), ("y", -45, 45)],
    "spine": [("x", -20, 40), ("z", -20, 20), ("y", -25, 25)],
    "chest": [("x", -15, 35), ("z", -15, 15), ("y", -25, 25)],
    "upperChest": [("x", -10, 25), ("z", -12, 12), ("y", -20, 20)],
    "neck": [("x", -30, 40), ("z", -30, 30), ("y", -45, 45)],
    "head": [("x", -45, 45), ("z", -35, 35), ("y", -70, 70)],
    "upperLeg": [("z", -45, 30), ("x", -125, 25), ("y", -40, 40)],
    "lowerLeg": [("x", -5, 145), ("y", -15, 15)],
    "foot": [("x", -35, 60), ("z", -25, 25), ("y", -25, 25)],
}
FINGER_DEG = {"Proximal": 85.0, "Intermediate": 105.0, "Distal": 75.0}      # curl range of a finger joint (0 = straight)
THUMB_DEG = {"Metacarpal": 35.0, "Proximal": 55.0, "Distal": 70.0}
ANAT_GRID = 7                  # samples per axis range
ANAT_GIMBAL_OK = 0.03          # an order is kept while at most this share of the anatomical samples is near its gimbal
ANAT_REACH_BALL = 2.0          # shoulder and hip are ball joints: every combination of their ranges is possible
BALL_JOINTS = {"upperArm", "upperLeg"}
ANAT_REACH = 1.2               # a sample is kept when the root of the sum of squared (angle / range edge) <= this
ANAT_MARGIN_DEG = 1.0
SOURCE_TOL_DEG = 0.05


def _mirror(side: str, axis: str, lo: float, hi: float) -> tuple[float, float]:
    return (-hi, -lo) if side == "left" and axis in "yz" else (lo, hi)


def _grid(lo: float, hi: float, n: int) -> list[float]:
    vals = [lo + (hi - lo) * i / (n - 1) for i in range(n)]
    if lo < 0 < hi and 0.0 not in vals:
        vals.append(0.0)
    return vals


def anatomy_samples(bone: str, fingers: dict | None = None) -> list:
    """Absolute local orientations covering the anatomical ROM of `bone` ([] when the table has no entry)."""
    side, part = _part_of(bone)
    spec: list[tuple[str, float, float]] | None = None
    if part in ANATOMY:
        spec = [(ax, *_mirror(side, ax, lo, hi)) for ax, lo, hi in ANATOMY[part]]
    elif fingers and bone in fingers:
        f = fingers[bone]
        spec = [(f["axis"], *sorted((0.0 - 8.0 * f["sign"], f["deg"] * f["sign"])))]   # curl range, 8 deg of hyperextension
    if not spec:
        return []
    reach = ANAT_REACH_BALL if part in BALL_JOINTS else ANAT_REACH
    grids = [_grid(lo, hi, ANAT_GRID if len(spec) < 3 or i < 2 else 5) for i, (_ax, lo, hi) in enumerate(spec)]
    out: list = []

    def rec(i: int, q, norm2: float) -> None:
        if i == len(spec):
            out.append(q)
            return
        for v in grids[i]:
            lo, hi = spec[i][1], spec[i][2]
            n = v / hi if v > 0 and hi > 0 else (v / lo if v < 0 and lo < 0 else 0.0)
            if norm2 + n * n <= reach ** 2:     # extremes of several axes at once are not anatomical
                rec(i + 1, qmul(q, axis_angle(spec[i][0].upper(), v)), norm2 + n * n)
    rec(0, IDENTITY, 0.0)
    return out


# ----------------------------------------------------------------------------- limits

def _unwrap(a: float, ref: float) -> float:
    return ref + angle_deg_wrap(a - ref)


def _decompose(q, order: str, rest_e: dict[str, float]) -> dict[str, float]:
    e = dict(zip("xyz", quat_to_euler(q, order)))
    outer = (order[0].lower(), order[2].lower())
    for ax in outer:
        e[ax] = _unwrap(e[ax], rest_e[ax])
    return e


def _accel(speeds: list[float]) -> list[float]:
    return [abs(b - a) * SAMPLE_HZ for a, b in zip(speeds, speeds[1:])]


def build_limits(pack: move_pak.Pack, rest: dict, fingers: dict | None = None) -> dict:
    frames: dict[str, list] = {}
    speeds: dict[str, list[float]] = {}
    accels: dict[str, list[float]] = {}
    hips_y: list[float] = []
    hips_v: list[float] = []
    for key in pack.keys:
        clip = pack.clip(key)
        n = int(clip.duration * SAMPLE_HZ) + 1
        for bone, (ts, qs) in clip.rot.items():
            prev = None
            fl = frames.setdefault(bone, [])
            sl = speeds.setdefault(bone, [])
            run: list[float] = []
            for i in range(n):
                q = clip.bone_quat(bone, min(i / SAMPLE_HZ, clip.duration))
                fl.append(q)
                if prev is not None:
                    v = qangle(prev, q) * SAMPLE_HZ
                    sl.append(v)
                    run.append(v)
                prev = q
            accels.setdefault(bone, []).extend(_accel(run))
        if clip.pos is not None:
            prev_y = None
            for i in range(n):
                y = clip.hips_y_at(min(i / SAMPLE_HZ, clip.duration))
                hips_y.append(y)
                if prev_y is not None:
                    hips_v.append(abs(y - prev_y) * SAMPLE_HZ)
                prev_y = y
    bones: dict[str, dict] = {}
    for bone in sorted(frames):
        qs = frames[bone]
        anat = anatomy_samples(bone, fingers)
        rq = tuple(rest["bones"].get(bone, IDENTITY))
        # 1. the order that keeps the DATA away from gimbal (the original rule) ...
        best: tuple[str, float] | None = None
        for order in ORDERS:
            mid_i = "xyz".index(order[1].lower())
            bad = sum(1 for q in qs if abs(quat_to_euler(q, order)[mid_i]) > GIMBAL_DEG) / len(qs)
            if best is None or bad < best[1] - 1e-9:
                best = (order, bad)
            if bad <= 0.002:
                break
        # 2. ... unless the anatomical poses sit in its gimbal zone: then the order with the tightest union box wins
        if anat:
            mid_i = "xyz".index(best[0][1].lower())
            exposed = sum(1 for q in anat if abs(quat_to_euler(q, best[0])[mid_i]) > GIMBAL_DEG) / len(anat)
            if exposed > ANAT_GIMBAL_OK:
                best = None
                for order in ORDERS:
                    re0 = dict(zip("xyz", quat_to_euler(rq, order)))
                    mid_ax = order[1].lower()
                    width = 0.0
                    for ax in "xyz":
                        vals = [_decompose(q, order, re0)[ax] for q in qs[::3]]
                        lo, hi = _pct(vals, 1), _pct(vals, 99)
                        m = max(RANGE_MARGIN_MIN_DEG, RANGE_MARGIN_FRAC * (hi - lo))
                        lo, hi = lo - m, hi + m
                        av = [_decompose(q, order, re0)[ax] for q in anat]
                        lo, hi = min(lo, min(av)), max(hi, max(av))
                        width += (min(hi, 89.0) - max(lo, -89.0)) if ax == mid_ax else (hi - lo)
                    if best is None or width < best[1] - 1e-9:
                        best = (order, width)
        order = best[0]
        re_ = dict(zip("xyz", quat_to_euler(rq, order)))
        mid = order[1].lower()
        ball = _part_of(bone)[1] == "upperArm"
        series ={ax: [] for ax in "xyz"}
        for q in qs:
            e = _decompose(q, order, re_)
            for ax in "xyz":
                series[ax].append(e[ax])
        aser = {ax: [] for ax in "xyz"}
        for q in anat:
            e = _decompose(q, order, re_)
            for ax in "xyz":
                aser[ax].append(e[ax])
        rng: dict[str, list[float]] = {}
        obs: dict[str, list[float]] = {}
        src: dict[str, list[str]] = {}
        anat_rng: dict[str, list[float]] = {}
        for ax in "xyz":
            p1, p99 = _pct(series[ax], 1), _pct(series[ax], 99)
            m = max(RANGE_MARGIN_MIN_DEG, RANGE_MARGIN_FRAC * (p99 - p1))
            lo, hi = p1 - m, p99 + m
            if ax == mid:
                lo, hi = max(lo, -89.0), min(hi, 89.0)
            slo = shi = "pak"
            if aser[ax]:
                alo, ahi = min(aser[ax]) - ANAT_MARGIN_DEG, max(aser[ax]) + ANAT_MARGIN_DEG
                if ax == mid:
                    alo, ahi = max(alo, -89.0), min(ahi, 89.0)
                anat_rng[ax] = [_r(alo), _r(ahi)]
                if alo < lo - SOURCE_TOL_DEG:
                    lo, slo = alo, "anatomy"
                elif abs(alo - lo) <= SOURCE_TOL_DEG:
                    slo = "both"
                if ahi > hi + SOURCE_TOL_DEG:
                    hi, shi = ahi, "anatomy"
                elif abs(ahi - hi) <= SOURCE_TOL_DEG:
                    shi = "both"
            if ball and ax != mid:      # a box cannot describe a ball joint: the outer axes stay open (+-181 round the rest, wider than the unwrap)
                lo, hi, slo, shi = re_[ax] - 181.0, re_[ax] + 181.0, "ball", "ball"
            rng[ax] = [_r(lo), _r(hi)]
            obs[ax] = [_r(p1), _r(p99)]
            src[ax] = [slo, shi]
        peak = _pct(speeds[bone], 99.5)
        acc = _pct(accels[bone], 99.5) if accels.get(bone) else 0.0
        bones[bone] = {
            "tr": bone_tr(bone), "order": order, "lower_body": bone in LOWER_BODY,
            "rest_deg": {ax: _r(re_[ax]) for ax in "xyz"},
            "range_deg": rng, "range_source": src, "observed_p1_p99_deg": obs,
            "speed_rad_s": _r(min(SPEED_CAP, max(SPEED_FLOOR, peak * SPEED_MARGIN)), 2),
            "observed_peak_p99_5_rad_s": _r(peak, 2),
            "accel_rad_s2": _r(max(ACCEL_FLOOR, acc * ACCEL_MARGIN), 1),
        }
        if anat_rng:
            bones[bone]["anatomy_deg"] = anat_rng
    y1, y99 = _pct(hips_y, 1), _pct(hips_y, 99)
    ym = max(0.03, 0.15 * (y99 - y1))
    vpk = _pct(hips_v, 99.5)
    return {
        "schema": "lucy_move_limits/1",
        "generated_from": _stamp(pack, {"sample_hz": SAMPLE_HZ}),
        "note": ("Limits of a bone's ABSOLUTE local rotation (rest + delta, VRM normalized space). range_deg is the UNION "
                 "of two boxes: the data box measured over all pack clips resampled at 30 Hz (`observed_p1_p99_deg` + "
                 "margin) and an anatomical range-of-motion box (`anatomy_deg`, from tools/move_guide_build.py ANATOMY, "
                 "which also documents the convention); `range_source` says per bound which one set it (pak | anatomy | "
                 "both). Each bone has its own Euler `order` chosen so the middle axis stays away from gimbal for the "
                 "data AND the anatomical poses; the two outer axes are unwrapped around `rest_deg` so a value never "
                 "jumps by 360. Authoring keys (euler_deg) stay in three.js 'XYZ'; only the limit check decomposes per "
                 "`order`. Speed limits are data-derived only."),
        "margin": {"range_deg": f"range = union(data [p1 - m, p99 + m], m = max({RANGE_MARGIN_MIN_DEG:g} deg, "
                                f"{RANGE_MARGIN_FRAC:.0%} of the p1..p99 span; anatomy box +-{ANAT_MARGIN_DEG:g} deg); "
                                "the middle axis is held within +-89",
                   "speed": f"speed_rad_s = clamp(p99.5 peak x {SPEED_MARGIN:g}, {SPEED_FLOOR:g}, {SPEED_CAP:g})",
                   "accel": f"accel_rad_s2 = max(p99.5 of d|omega|/dt x {ACCEL_MARGIN:g}, {ACCEL_FLOOR:g}) (script compiler only)"},
        "global": dict(SHAPE, max_speed_rad_s=SPEED_CAP),
        "hips_y": {"range_m": [_r(y1 - ym, 3), _r(y99 + ym, 3)], "speed_m_s": _r(max(0.6, vpk * SPEED_MARGIN), 2),
                   "observed_p1_p99_m": [_r(y1, 3), _r(y99, 3)], "observed_peak_p99_5_m_s": _r(vpk, 2)},
        "bones": bones,
    }


# ----------------------------------------------------------------------------- VRM skeleton (guide)

def read_vrm_skeleton(path: Path) -> tuple[dict[str, tuple[float, float, float]], dict[str, str | None]]:
    """(normalized offset of each humanoid bone from its parent bone, parent bone name) read from a VRM 1.0 file
    (glTF binary, stdlib only). Offsets are world rest-position differences, which is exactly what the normalized rig
    of three-vrm uses (identity rotations)."""
    raw = Path(path).read_bytes()
    magic, _ver, _total = struct.unpack_from("<4sII", raw, 0)
    if magic != b"glTF":
        raise ValueError("not a glb file")
    clen, ctype = struct.unpack_from("<I4s", raw, 12)
    if ctype != b"JSON":
        raise ValueError("first glb chunk is not JSON")
    gl = json.loads(raw[20:20 + clen].decode("utf-8"))
    nodes = gl["nodes"]
    ext = gl.get("extensions", {})
    if "VRMC_vrm" not in ext:
        raise ValueError("not a VRM 1.0 file (VRMC_vrm missing)")
    human = {name: b["node"] for name, b in ext["VRMC_vrm"]["humanoid"]["humanBones"].items()}
    parent_of: dict[int, int] = {}
    for i, nd in enumerate(nodes):
        for c in nd.get("children", []):
            parent_of[c] = i

    def local(nd):
        if "matrix" in nd:
            m = nd["matrix"]   # column-major
            a = [[m[0], m[4], m[8]], [m[1], m[5], m[9]], [m[2], m[6], m[10]]]
            return a, [m[12], m[13], m[14]]
        t = nd.get("translation", [0, 0, 0])
        x, y, z, w = nd.get("rotation", [0, 0, 0, 1])
        s = nd.get("scale", [1, 1, 1])
        r = [[1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)],
             [2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)],
             [2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)]]
        a = [[r[i][j] * s[j] for j in range(3)] for i in range(3)]
        return a, list(t)

    cache: dict[int, tuple[list, list]] = {}

    def world(i: int):
        if i in cache:
            return cache[i]
        a, t = local(nodes[i])
        if i in parent_of:
            pa, pt = world(parent_of[i])
            wa = [[sum(pa[r][k] * a[k][c] for k in range(3)) for c in range(3)] for r in range(3)]
            wt = [sum(pa[r][k] * t[k] for k in range(3)) + pt[r] for r in range(3)]
            cache[i] = (wa, wt)
        else:
            cache[i] = (a, t)
        return cache[i]

    node_to_bone = {n: b for b, n in human.items()}
    pos = {b: tuple(world(n)[1]) for b, n in human.items()}
    parent: dict[str, str | None] = {}
    for b, n in human.items():
        p = parent_of.get(n)
        while p is not None and p not in node_to_bone:
            p = parent_of.get(p)
        parent[b] = node_to_bone.get(p) if p is not None else None
    offset = {}
    for b, p in parent.items():
        pp = pos[p] if p else (0.0, 0.0, 0.0)
        offset[b] = tuple(pos[b][i] - pp[i] for i in range(3))
    return offset, parent


class Skeleton:
    def __init__(self, offset: dict, parent: dict):
        self.offset, self.parent = offset, parent

    def world_rot(self, bone: str, pose: dict, upto_parent: bool = False):
        """Cumulative world rotation of `bone` (its own local rotation included unless `upto_parent`)."""
        chain = []
        b = bone
        while b is not None:
            chain.append(b)
            b = self.parent.get(b)
        q = IDENTITY
        for b in reversed(chain):
            if upto_parent and b == bone:
                break
            q = qmul(q, pose.get(b, IDENTITY))
        return q


# ----------------------------------------------------------------------------- guide phrases

# bone -> bone whose origin is the distal point of its swing (None: a probe of fixed length straight "up")
DISTAL = {
    "hips": "spine", "spine": "chest", "chest": "upperChest", "upperChest": "neck", "neck": "head", "head": None,
    "shoulder": "upperArm", "upperArm": "lowerArm", "lowerArm": "hand", "hand": "middleProximal",
    "upperLeg": "lowerLeg", "lowerLeg": "foot", "foot": "toes",
}
TORSO = {"hips", "spine", "chest", "upperChest", "neck", "head"}
SUBJECT = {"hips": "gövde", "spine": "gövde", "chest": "göğüs", "upperChest": "göğüs", "neck": "boyun", "head": "baş",
           "shoulder": "omuz", "upperArm": "kol", "lowerArm": "ön kol", "hand": "el", "upperLeg": "bacak",
           "lowerLeg": "alt bacak", "foot": "ayak ucu"}
FRONT = {"hips": "karnı", "spine": "göğsü", "chest": "göğsü", "upperChest": "göğsü", "neck": "yüzü", "head": "yüzü",
         "shoulder": "omzun ön yüzü", "upperArm": "kolun ön yüzü", "lowerArm": "ön kolun ön yüzü",
         "hand": "elin sırtı", "upperLeg": "dizi", "lowerLeg": "ön yüzü", "foot": "ayağın üst yüzü"}
PROBE = {"hand": (0.0, 1.0, 0.0), "foot": (0.0, 1.0, 0.0)}   # twist probes other than the default +Z (forward)
ADV = {"up": "yukarı", "down": "aşağı", "fwd": "öne", "back": "arkaya", "out": "yana", "in": "içe",
       "right": "sağa", "left": "sola"}
SWING_VERB = {"up": "kalkar", "down": "iner", "fwd": "uzanır", "back": "geri gider", "out": "açılır", "in": "yaklaşır"}
TORSO_VERB = {"fwd": "öne eğilir", "back": "arkaya yatar", "right": "sağa yatar", "left": "sola yatar",
              "up": "yükselir", "down": "alçalır"}
TWIST_ADV = {"up": "yukarı", "down": "aşağı", "fwd": "öne", "back": "arkaya", "out": "dışa", "in": "içe",
             "right": "sağa", "left": "sola"}
PROBE_DEG = 30.0
TWIST_RATIO = 0.6      # the share of the bone's length perpendicular to the axis below this = a twist about its own axis


def _dirs(vec: tuple[float, float, float], side: str) -> list[str]:
    """Direction words of a world-space displacement (primary first; a secondary one when it is at least half as big)."""
    comp = []
    for ax, v in zip("xyz", vec):
        if ax == "y":
            comp.append(("up" if v > 0 else "down", abs(v)))
        elif ax == "z":
            comp.append(("fwd" if v > 0 else "back", abs(v)))
        else:   # +X is the character's LEFT (she faces +Z)
            if side == "right":
                comp.append(("in" if v > 0 else "out", abs(v)))
            elif side == "left":
                comp.append(("out" if v > 0 else "in", abs(v)))
            else:
                comp.append(("left" if v > 0 else "right", abs(v)))
    comp.sort(key=lambda c: -c[1])
    out = [comp[0][0]]
    if comp[0][1] > 1e-9 and comp[1][1] >= 0.5 * comp[0][1]:
        out.append(comp[1][0])
    return out


def _swing_text(part: str, dirs: list[str]) -> str:
    subj = SUBJECT[part]
    if part in TORSO:
        return f"{subj} {TORSO_VERB[dirs[0]]}"
    pri = dirs[0]
    head = f"{ADV[dirs[1]]} ve {ADV[pri]}" if len(dirs) > 1 else ADV[pri]
    return f"{subj} {head} {SWING_VERB[pri]}"


def _twist_text(part: str, dirs: list[str]) -> str:
    adv = " ve ".join(TWIST_ADV[d] for d in reversed(dirs[:2]))
    return f"{FRONT[part]} {adv} döner (kendi ekseninde dönüş)"


def _part_of(bone: str) -> tuple[str, str]:
    for side in ("left", "right"):
        if bone.startswith(side) and bone[len(side)].isupper():
            p = bone[len(side):]
            return side, p[0].lower() + p[1:]
    return "", bone


def _axis_effect(sk: Skeleton, rest_pose: dict, bone: str, side: str, part: str, axis: str, sign: int):
    """(text, displacement) of rotating `bone` by sign*30 deg about its local `axis` from the rest pose."""
    ch = DISTAL.get(part)
    if ch is None and part == "head":
        d = (0.0, 0.12, 0.0)
    else:
        child = (side + ch[0].upper() + ch[1:]) if side and ch else ch
        d = sk.offset.get(child)
        if d is None and part == "chest":
            d = sk.offset.get("neck")   # no upperChest in the skeleton
        if d is None:
            return None
    length = math.sqrt(sum(c * c for c in d))
    wp = sk.world_rot(bone, rest_pose, upto_parent=True)
    qb = rest_pose.get(bone, IDENTITY)
    delta = axis_angle(axis.upper(), sign * PROBE_DEG)

    def disp(vec):
        a = rotate(qmul(wp, qb), vec)
        b = rotate(qmul(wp, qmul(qb, delta)), vec)
        return tuple(b[i] - a[i] for i in range(3))

    axis_i = "xyz".index(axis)
    d_perp = math.sqrt(max(0.0, length * length - d[axis_i] ** 2))
    if d_perp >= TWIST_RATIO * length:   # the axis is clearly not along the bone: the far end swings
        dv = disp(d)
        return _swing_text(part, _dirs(dv, side)), dv
    probe = PROBE.get(part, (0.0, 0.0, 1.0))   # twist about the bone's own axis: watch a side point instead
    pv = disp(tuple(c * length for c in probe))
    if math.sqrt(sum(c * c for c in pv)) < 0.2 * length:
        return None
    return _twist_text(part, _dirs(pv, side)), pv


def _finger_effect(sk: Skeleton, rest_pose: dict, side: str, finger: str, axis: str, sign: int) -> str | None:
    bone = f"{side}{finger}Proximal"
    child = f"{side}{finger}Intermediate"
    if bone not in sk.offset or child not in sk.offset:
        return None
    d = sk.offset[child]
    wp = sk.world_rot(bone, rest_pose, upto_parent=True)
    qb = rest_pose.get(bone, IDENTITY)
    delta = axis_angle(axis.upper(), sign * PROBE_DEG)
    a = rotate(qmul(wp, qb), d)
    b = rotate(qmul(wp, qmul(qb, delta)), d)
    dv = tuple(b[i] - a[i] for i in range(3))
    mag = math.sqrt(sum(c * c for c in dv))
    if mag < 0.2 * math.sqrt(sum(c * c for c in d)):
        return None
    hand = f"{side}Hand"
    palm = rotate(qmul(sk.world_rot(hand, rest_pose, upto_parent=True), rest_pose.get(hand, IDENTITY)), (0.0, -1.0, 0.0))
    cos = sum(dv[i] * palm[i] for i in range(3)) / mag
    if cos > 0.5:
        return "parmak ucu avuç içine doğru kıvrılır"
    if cos < -0.5:
        return "parmak ucu el sırtına doğru geri açılır"
    return None


def _landmark(sk: Skeleton, rest_pose: dict, bone: str, side: str, part: str, axis: str, target, what: str):
    """Angle about the local `axis` (1 deg steps) that points the bone's distal vector closest to `target` (world)."""
    ch = side + DISTAL[part][0].upper() + DISTAL[part][1:]
    d = sk.offset[ch]
    wp = sk.world_rot(bone, rest_pose, upto_parent=True)
    qb = rest_pose.get(bone, IDENTITY)
    tn = math.sqrt(sum(c * c for c in target))
    dn = math.sqrt(sum(c * c for c in d))
    best = None
    for deg in range(-180, 181):
        v = rotate(qmul(wp, qmul(qb, axis_angle(axis.upper(), float(deg)))), d)
        cos = sum(v[i] * target[i] for i in range(3)) / (dn * tn)
        if best is None or cos > best[0]:
            best = (cos, deg)
    if best[0] < 0.97:
        return None
    e = {"x": 0, "y": 0, "z": 0}
    e[axis] = best[1]
    return {"bone": bone, "tr": bone_tr(bone), "euler_deg": [e["x"], e["y"], e["z"]], "what": what}


def build_guide(pack: move_pak.Pack, rest: dict, limits: dict, vrm: Path) -> dict:
    offset, parent = read_vrm_skeleton(vrm)
    sk = Skeleton(offset, parent)
    rest_pose = {b: tuple(q) for b, q in rest["bones"].items()}
    bones: dict[str, dict] = {}
    skipped: list[str] = []
    order = ["hips", "spine", "chest", "upperChest", "neck", "head"]
    for side in ("right", "left"):
        order += [side + p for p in ("Shoulder", "UpperArm", "LowerArm", "Hand", "UpperLeg", "LowerLeg", "Foot")]
    for bone in order:
        if bone not in offset or bone not in rest_pose:
            if bone in limits["bones"]:
                skipped.append(f"{bone}: not in the VRM humanoid map")
            continue
        side, part = _part_of(bone)
        entry = {"tr": bone_tr(bone)}
        for axis in "xyz":
            for sign, ch in ((1, "+"), (-1, "-")):
                got = _axis_effect(sk, rest_pose, bone, side, part, axis, sign)
                if got is None:
                    skipped.append(f"{bone} {axis}{ch}: no reliable direction")
                else:
                    entry[f"{axis}{ch}"] = got[0]
        if len(entry) > 1:
            bones[bone] = entry
    groups: dict[str, dict] = {}
    for side in ("right", "left"):
        for finger, tr in (("Index", "işaret"), ("Middle", "orta"), ("Ring", "yüzük"), ("Little", "serçe")):
            g = {"tr": f"{'sağ' if side == 'right' else 'sol'} {tr} parmağı (alt/orta/uç boğumlar aynı yönde döner)",
                 "bones": [f"{side}{finger}{j}" for j in ("Proximal", "Intermediate", "Distal")]}
            for axis in "xyz":
                for sign, ch in ((1, "+"), (-1, "-")):
                    t = _finger_effect(sk, rest_pose, side, finger, axis, sign)
                    if t:
                        g[f"{axis}{ch}"] = t
            if len(g) > 2:
                groups[f"{side}{finger}"] = g
            else:
                skipped.append(f"{side}{finger}: no reliable curl direction")
    skipped.append("thumbs (Metacarpal/Proximal/Distal): axes depend on the thumb's rest twist; left out, not guessed")
    skipped.append("toes, eyes, jaw: not described (eyes/jaw are not in the pack)")
    marks = []
    for side in ("right", "left"):
        out = (-1.0, 0.0, 0.0) if side == "right" else (1.0, 0.0, 0.0)
        for axis, target, what in (("z", out, "kol yana yatay (T duruşu)"), ("z", (0.0, 1.0, 0.0), "kol dümdüz yukarı"),
                                   ("y", (0.0, 0.0, 1.0), "kol öne yatay"), ("y", (0.0, 0.0, -1.0), "kol arkaya yatay")):
            bone = f"{side}UpperArm"
            if bone in offset and bone in rest_pose:
                m = _landmark(sk, rest_pose, bone, side, "upperArm", axis, target, what)
                if m:
                    marks.append(m)
    lines = []
    for bone, e in bones.items():
        parts = [f"{k}: {e[k]}" for k in ("x+", "x-", "y+", "y-", "z+", "z-") if k in e]
        lines.append(f"{e['tr']} ({bone}) — " + "; ".join(parts))
    for gk, g in groups.items():
        parts = [f"{k}: {g[k]}" for k in ("x+", "x-", "y+", "y-", "z+", "z-") if k in g]
        lines.append(f"{g['tr']} ({gk}*) — " + "; ".join(parts))
    return {
        "schema": "lucy_move_pose_guide/1",
        "generated_from": _stamp(pack, {"skeleton": Path(vrm).name,
                                        "skeleton_sha16": hashlib.sha256(Path(vrm).read_bytes()).hexdigest()[:16]}),
        "how_to_read": ("Açılar derece, three.js 'XYZ' Euler sırası (önce z, sonra y, sonra x döner). Bir anahtar "
                        "'dinlenme duruşuna (rest = Idle'ın ilk karesi, kollar aşağıda) eklenen DELTA'dır: mutlak = "
                        "taban * delta; delta kemiğin kendi yerel eksenlerindedir. Karakter +z'ye bakar, +y yukarı, "
                        "+x karakterin SOLUdur (sağ taraf -x). Her satır, o kemiği dinlenme duruşundan 30° "
                        "döndürünce ne olduğunu söyler; açıyı büyütünce aynı yönde devam eder. 'dışa/içe' "
                        "gövdeye göredir. Sol ve sağ kemiklerde y ve z işaretleri aynadır (x aynıdır): her tarafın "
                        "satırını ayrı oku. Birden çok eksen yazarsan sıra: önce z, sonra y, sonra x (sabit "
                        "eksenlerde) uygulanır; bu yüzden karışık anahtarlarda sonucu ölç, emin değilsen tek eksen "
                        "kullan."),
        "euler_order": "XYZ",
        "composition": "absolute = base * delta, delta in the bone's own local frame",
        "probe_deg": PROBE_DEG,
        "bones": bones,
        "groups": groups,
        "landmarks": marks,
        "lines": lines,
        "skipped": skipped,
    }


# ----------------------------------------------------------------------------- skeleton file (FK / IK at runtime)

SKELETON_PATH = CONFIG / "move_skeleton.json"
PALM_FROM_WRIST_FRAC = 0.5      # the "hand point" (palm centre) = wrist + 0.5 x (wrist -> middle fingertip)
FACE_GAP_M = 0.012              # a landmark on the face / chest sits this far off the collision volume's surface
HEAD_R_FRAC = 0.465             # head sphere radius / (eye height -> top of the head)
TORSO_R_FRAC = 0.86             # torso capsule radius / shoulder half width
FACE = {                        # landmark -> direction from the eyes, in units of f = eye height -> head top (her right = -x)
    "chin": (0.0, -0.40, 0.21), "mouth": (0.0, -0.25, 0.26), "nose": (0.0, -0.10, 0.35), "forehead": (0.0, 0.33, 0.28),
    "cheek_r": (-0.30, -0.18, 0.16), "cheek_l": (0.30, -0.18, 0.16), "ear_r": (-0.45, 0.0, -0.21), "ear_l": (0.45, 0.0, -0.21),
    "eye_r": (-0.16, 0.02, 0.32), "eye_l": (0.16, 0.02, 0.32),
    "back_of_head": (0.0, 0.0, -1.0),
}


def read_vrm_bbox(path: Path) -> tuple[list[float], list[float]]:
    """Axis-aligned bounding box of all mesh POSITION accessors of a glb (the accessors carry min / max)."""
    raw = Path(path).read_bytes()
    clen, _t = struct.unpack_from("<I4s", raw, 12)
    gl = json.loads(raw[20:20 + clen].decode("utf-8"))
    mn, mx = [1e9] * 3, [-1e9] * 3
    for m in gl.get("meshes", []):
        for pr in m.get("primitives", []):
            a = gl["accessors"][pr["attributes"]["POSITION"]]
            if "min" in a and "max" in a:
                mn = [min(mn[i], a["min"][i]) for i in range(3)]
                mx = [max(mx[i], a["max"][i]) for i in range(3)]
    return mn, mx


def _wpos(sk: Skeleton, pose: dict, bone: str) -> tuple[float, float, float]:
    chain = []
    b = bone
    while b is not None:
        chain.append(b)
        b = sk.parent.get(b)
    p = (0.0, 0.0, 0.0)
    q = IDENTITY
    for b in reversed(chain):
        o = sk.offset[b]
        r = rotate(q, o)
        p = (p[0] + r[0], p[1] + r[1], p[2] + r[2])
        q = qmul(q, pose.get(b, IDENTITY))
    return p


def _dot(a, b) -> float:
    return sum(x * y for x, y in zip(a, b))


def _unit(v):
    n = math.sqrt(_dot(v, v))
    return tuple(c / n for c in v) if n > 1e-12 else (0.0, 0.0, 0.0)


def build_fingers(sk: Skeleton, rest_pose: dict) -> tuple[dict, dict]:
    """(finger curl / spread axes, reliability report). Curl axis of a bone = the local axis and sign whose +-30 deg
    rotation moves the next joint towards the side the palm faces (forward kinematics at the rest pose); a bone gets
    an entry only when the best direction agrees with the palm side by cos >= 0.6, so nothing is guessed."""
    fingers: dict[str, dict] = {}
    report: dict[str, float] = {}
    for side in ("right", "left"):
        hand = f"{side}Hand"
        if hand not in sk.offset:
            continue
        palm = rotate(sk.world_rot(hand, rest_pose), (0.0, -1.0, 0.0))     # T-pose: palms face down
        for finger, joints in (("Thumb", THUMB_DEG), ("Index", FINGER_DEG), ("Middle", FINGER_DEG), ("Ring", FINGER_DEG),
                               ("Little", FINGER_DEG)):
            names = list(joints)
            for i, joint in enumerate(names):
                bone = f"{side}{finger}{joint}"
                if bone not in sk.offset:
                    continue
                nxt = f"{side}{finger}{names[i + 1]}" if i + 1 < len(names) else None
                child = sk.offset[nxt] if nxt in sk.offset else tuple(c * 0.8 for c in sk.offset[bone])
                wp = sk.world_rot(bone, rest_pose, upto_parent=True)
                qb = rest_pose.get(bone, IDENTITY)
                base = rotate(qmul(wp, qb), child)
                best = None
                for ax in "xyz":
                    for sg in (1, -1):
                        v = rotate(qmul(wp, qmul(qb, axis_angle(ax.upper(), sg * PROBE_DEG))), child)
                        dv = tuple(v[k] - base[k] for k in range(3))
                        n = math.sqrt(_dot(dv, dv))
                        if n < 1e-9:
                            continue
                        c = _dot(dv, palm) / n
                        if best is None or c > best[0]:
                            best = (c, ax, sg)
                if best is not None:
                    report[bone] = round(best[0], 2)
                    if best[0] >= 0.6:
                        fingers[bone] = {"axis": best[1], "sign": best[2], "deg": joints[joint]}
    # spread: proximal bones of index / ring / little away from the middle finger
    for side in ("right", "left"):
        mid = f"{side}MiddleProximal"
        if mid not in sk.offset:
            continue
        mp = _wpos(sk, rest_pose, mid)
        for finger in ("Index", "Ring", "Little"):
            bone = f"{side}{finger}Proximal"
            nxt = f"{side}{finger}Intermediate"
            if bone not in sk.offset or nxt not in sk.offset or bone not in fingers:
                continue
            away = _unit(tuple(a - b for a, b in zip(_wpos(sk, rest_pose, bone), mp)))
            wp = sk.world_rot(bone, rest_pose, upto_parent=True)
            qb = rest_pose.get(bone, IDENTITY)
            base = rotate(qmul(wp, qb), sk.offset[nxt])
            best = None
            for ax in "xyz":
                if ax == fingers[bone]["axis"]:
                    continue
                for sg in (1, -1):
                    v = rotate(qmul(wp, qmul(qb, axis_angle(ax.upper(), sg * 15.0))), sk.offset[nxt])
                    dv = tuple(v[k] - base[k] for k in range(3))
                    n = math.sqrt(_dot(dv, dv))
                    if n > 1e-9 and (best is None or _dot(dv, away) / n > best[0]):
                        best = (_dot(dv, away) / n, ax, sg)
            if best and best[0] >= 0.6:
                fingers[bone]["spread_axis"] = best[1]
                fingers[bone]["spread_sign"] = best[2]
    return fingers, report


def build_skeleton(pack: move_pak.Pack, rest: dict, vrm: Path, sk: Skeleton, fingers: dict, finger_report: dict) -> dict:
    off = sk.offset
    tp = {b: _wpos(sk, {}, b) for b in off}
    mn, mx = read_vrm_bbox(vrm)
    ex = ((tp["leftEye"][i] + tp["rightEye"][i]) / 2 for i in range(3)) if "leftEye" in tp else None
    eyes = tuple(ex) if ex else (0.0, tp["head"][1] + 0.06, tp["head"][2] + 0.02)
    head_top = mx[1]
    f = head_top - eyes[1]
    r_head = HEAD_R_FRAC * f
    centre = (eyes[0], eyes[1], eyes[2] - 0.19 * f)
    shoulder_half = abs(tp["rightUpperArm"][0])
    r_torso = TORSO_R_FRAC * shoulder_half
    lm: dict[str, dict] = {}

    def put(name: str, bone: str, pos) -> None:
        lm[name] = {"bone": bone, "local": [round(pos[i] - tp[bone][i], 5) for i in range(3)]}

    put("head_center", "head", centre)
    put("eyes", "head", eyes)
    put("head_top", "head", (eyes[0], head_top, centre[2]))
    for name, d in FACE.items():
        v = _unit((eyes[0] + d[0] * f - centre[0], eyes[1] + d[1] * f - centre[1], eyes[2] + d[2] * f - centre[2]))
        put(name, "head", tuple(centre[i] + v[i] * (r_head + FACE_GAP_M) for i in range(3)))
    put("top_of_head", "head", (eyes[0], head_top - 0.01, centre[2]))      # hair top: outside the skull sphere
    axis_z = (tp["hips"][2] + tp["upperChest"][2]) / 2
    gap = r_torso + FACE_GAP_M
    put("chest", "upperChest", (0.0, tp["upperChest"][1] + 0.01, axis_z + gap))
    put("heart", "upperChest", (0.45 * shoulder_half, tp["upperChest"][1] + 0.03, axis_z + gap))
    put("throat", "neck", (0.0, tp["neck"][1] - 0.03, tp["neck"][2] + 0.7 * r_torso + FACE_GAP_M))
    put("waist", "spine", (0.0, tp["spine"][1] + 0.01, axis_z + gap))
    put("belly", "hips", (0.0, tp["hips"][1] + 0.03, axis_z + gap))
    put("hip_r", "hips", (-1.45 * abs(tp["rightUpperLeg"][0]) - 0.02, tp["hips"][1], tp["hips"][2] + 0.01))
    put("hip_l", "hips", (1.45 * abs(tp["rightUpperLeg"][0]) + 0.02, tp["hips"][1], tp["hips"][2] + 0.01))
    put("back", "spine", (0.0, tp["spine"][1] + 0.1, axis_z - gap - 0.02))
    put("neck_base", "neck", tp["neck"])
    lengths = {}
    for side in ("right", "left"):
        lengths[f"{side}_upper_arm"] = round(math.sqrt(_dot(off[f"{side}LowerArm"], off[f"{side}LowerArm"])), 5)
        lengths[f"{side}_forearm"] = round(math.sqrt(_dot(off[f"{side}Hand"], off[f"{side}Hand"])), 5)
        lengths[f"{side}_thigh"] = round(math.sqrt(_dot(off[f"{side}LowerLeg"], off[f"{side}LowerLeg"])), 5)
        lengths[f"{side}_shin"] = round(math.sqrt(_dot(off[f"{side}Foot"], off[f"{side}Foot"])), 5)
    hand_len = {}
    for side in ("right", "left"):
        mp, mi, md = (off[f"{side}Middle{j}"] for j in ("Proximal", "Intermediate", "Distal"))
        tip = math.sqrt(_dot(mp, mp)) + math.sqrt(_dot(mi, mi)) + math.sqrt(_dot(md, md)) * 1.6
        hand_len[side] = {"to_fingertip": round(tip, 5), "palm_centre": round(PALM_FROM_WRIST_FRAC * tip, 5),
                          "finger_axis": [round(c, 5) for c in _unit(mp)], "palm_normal": [0.0, -1.0, 0.0],
                          "thumb_axis": [0.0, 0.0, 1.0]}
    rest_h = rest.get("hips_y", 0.0)
    return {
        "schema": "lucy_move_skeleton/1",
        "generated_from": _stamp(pack, {"skeleton": Path(vrm).name,
                                        "skeleton_sha16": hashlib.sha256(Path(vrm).read_bytes()).hexdigest()[:16]}),
        "note": ("Bone offsets (metres, VRM normalized space: the T-pose positions are the cumulative offsets; rest "
                 "rotation = identity) read from the VRM so FK / IK work at runtime without the gitignored model. "
                 "`landmarks`: points fixed to a bone (`local` = offset from that bone's T-pose position, in the bone's "
                 "frame); face and chest points sit FACE_GAP_M off the collision volumes. `volumes`: head sphere and "
                 "torso capsule used by the self-collision guard. `hips_height_model` is the model's T-pose hips height; "
                 "the pack's reference model is `hips_height_pack` (hips_y keys are in pack metres)."),
        "hips_height_model": round(tp["hips"][1], 5),
        "hips_height_pack": rest.get("hips_height"),
        "hips_rest_pack": rest_h,
        "head_top": round(head_top, 5), "eye_to_top": round(f, 5),
        "segments": dict(lengths, shoulder_half_width=round(shoulder_half, 5), torso_radius=round(r_torso, 5),
                         head_radius=round(r_head, 5)),
        "hands": hand_len,
        "bones": {b: {"parent": sk.parent[b], "offset": [round(c, 5) for c in off[b]]} for b in sorted(off)},
        "landmarks": lm,
        "volumes": {
            "head": {"kind": "sphere", "bone": "head", "local": lm["head_center"]["local"], "r": round(r_head, 5)},
            "torso": {"kind": "capsule", "bone": "hips", "local": [0.0, 0.0, round(axis_z - tp["hips"][2], 5)],
                      "bone_b": "upperChest", "local_b": [0.0, 0.02, round(axis_z - tp["upperChest"][2], 5)],
                      "r": round(r_torso, 5)},
        },
        "fingers": fingers,
        "fingers_curl_agreement": finger_report,
    }


# ----------------------------------------------------------------------------- describe (what a clip does, in words)

def describe_main(path: str) -> int:
    from core.mind import move_body
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    for line in move_body.describe(data):
        print(line)
    return 0


# ----------------------------------------------------------------------------- driver

def _write(path: Path, obj: dict) -> None:
    atomic_write_text(path, _fmt(obj) + "\n")


def stale_report(pack: move_pak.Pack) -> list[str]:
    """Names of generated files that are missing or were built from a different pack."""
    cur = move_pak.pack_hash(pack.path)
    out = []
    for p in (REST_PATH, LIMITS_PATH, GUIDE_PATH, SKELETON_PATH):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            out.append(f"{p.name}: missing or unreadable")
            continue
        if d.get("generated_from", {}).get("pak_hash") != cur:
            out.append(f"{p.name}: built from another pack")
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--pak", default=str(move_pak.PACK_PATH))
    ap.add_argument("--vrm", default=str(DEFAULT_VRM))
    ap.add_argument("--check", action="store_true", help="only report stale / missing files (exit 1)")
    ap.add_argument("--describe", metavar="CLIP.json",
                    help="print, per 0.25 s, where each hand is relative to the body landmarks (lucyclip or compiled json)")
    a = ap.parse_args(argv)
    if a.describe:
        return describe_main(a.describe)
    pack = move_pak.load(a.pak)
    if a.check:
        bad = stale_report(pack)
        for b in bad:
            print("STALE", b)
        return 1 if bad else 0
    rest = build_rest(pack)
    _write(REST_PATH, rest)
    print(f"wrote {REST_PATH.relative_to(ROOT)} ({len(rest['bones'])} bones)")
    vrm = Path(a.vrm)
    fingers: dict = {}
    report: dict = {}
    sk = None
    if vrm.is_file():
        offset, parent = read_vrm_skeleton(vrm)
        sk = Skeleton(offset, parent)
        fingers, report = build_fingers(sk, {})   # curl axes are measured from the T-pose (absolute rotation = rotation from T)
    limits = build_limits(pack, rest, fingers)
    _write(LIMITS_PATH, limits)
    print(f"wrote {LIMITS_PATH.relative_to(ROOT)} ({len(limits['bones'])} bones)")
    if sk is None:
        print(f"VRM not found: {vrm} (use --vrm); pose guide and skeleton NOT rebuilt", file=sys.stderr)
        return 2
    guide = build_guide(pack, rest, limits, vrm)
    _write(GUIDE_PATH, guide)
    print(f"wrote {GUIDE_PATH.relative_to(ROOT)} ({len(guide['bones'])} bones, {len(guide['groups'])} finger groups, "
          f"{len(guide['landmarks'])} landmarks)")
    for s in guide["skipped"]:
        print("  left out:", s)
    skel = build_skeleton(pack, rest, vrm, sk, fingers, report)
    _write(SKELETON_PATH, skel)
    weak = sorted(b for b in report if b not in fingers)
    print(f"wrote {SKELETON_PATH.relative_to(ROOT)} ({len(skel['bones'])} bones, {len(skel['landmarks'])} landmarks, "
          f"{len(fingers)} finger joints with a curl axis)")
    if weak:
        print("  no reliable curl axis (left out, not guessed):", ", ".join(weak))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
