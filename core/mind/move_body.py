"""Her body as geometry: skeleton (from `config/move_skeleton.json`), forward kinematics, named landmarks, the
self-collision volumes and a plain-Turkish description of where the hands are. Pure stdlib, no VRM needed at runtime.

Space = VRM normalized space in METRES (rest rotation = identity = T-pose, she faces +Z, Y up, her right side is -X). A
pose is {bone: absolute local quaternion}; bones missing from it use the rest (idle) pose. The hips stand at the idle
height of the model; `dy` lowers or raises them (metres of the MODEL; clip `hips_y` keys are in pack metres, see
`pack_scale`). Landmarks are fixed to a bone (`local` = offset in that bone's own frame), so they follow lean, nod
and turn; the collision volumes (a head sphere and a torso capsule) are too.
"""
from __future__ import annotations

import json
import math
import threading
from pathlib import Path
from typing import Any

from core.mind.move_math import (
    IDENTITY, Quat, Vec, qconj, qmul, qnorm, rotate, vadd, vdot, vlen, vnorm, vscale, vsub,
)

ROOT = Path(__file__).resolve().parent.parent.parent
SKELETON_PATH = ROOT / "config" / "move_skeleton.json"
REST_PATH = ROOT / "config" / "move_rest_pose.json"
ARM_POINTS_R = 0.02    # how deep a forearm / hand point may sit inside a volume before it counts as a collision (m)

_LOCK = threading.Lock()
_CACHE: dict[str, Any] = {}


def _load(path: Path) -> dict:
    st = path.stat()
    sig = (st.st_mtime_ns, st.st_size)
    with _LOCK:
        got = _CACHE.get(str(path))
        if got and got[0] == sig:
            return got[1]
    data = json.loads(path.read_text(encoding="utf-8"))
    with _LOCK:
        _CACHE[str(path)] = (sig, data)
    return data


class Frames:
    """Lazy forward kinematics of one pose: `pos(bone)` / `rot(bone)` in world space."""

    def __init__(self, body: "Body", pose: dict[str, Quat], dy: float):
        self.b = body
        self.pose = pose
        self.dy = dy
        self._rot: dict[str, Quat] = {}
        self._pos: dict[str, Vec] = {}

    def rot(self, bone: str) -> Quat:
        got = self._rot.get(bone)
        if got is None:
            p = self.b.parent.get(bone)
            local = self.pose.get(bone) or self.b.rest[bone]
            got = local if p is None else qmul(self.rot(p), local)
            self._rot[bone] = got
        return got

    def pos(self, bone: str) -> Vec:
        got = self._pos.get(bone)
        if got is None:
            p = self.b.parent.get(bone)
            if p is None:
                o = self.b.offset[bone]
                got = (o[0], self.b.hips_idle_y + self.dy, o[2])
            else:
                got = vadd(self.pos(p), rotate(self.rot(p), self.b.offset[bone]))
            self._pos[bone] = got
        return got

    def attach(self, bone: str, local: Vec) -> Vec:
        """World position of a point fixed to `bone` (offset in the bone's own frame)."""
        return vadd(self.pos(bone), rotate(self.rot(bone), local))

    def landmark(self, name: str) -> Vec:
        lm = self.b.landmarks[name]
        return self.attach(lm["bone"], tuple(lm["local"]))

    def hand_point(self, side: str, along: float = 0.5) -> Vec:
        """Point on the hand: `along` = 0 is the wrist, 0.5 the palm centre, 1 the fingertip (of the middle finger)."""
        h = self.b.hands[side]
        return vadd(self.pos(f"{side}Hand"), rotate(self.rot(f"{side}Hand"), vscale(tuple(h["finger_axis"]),
                                                                                    h["to_fingertip"] * along)))


class Body:
    def __init__(self, skel: dict, rest: dict):
        self.skel = skel
        self.parent: dict[str, str | None] = {b: e["parent"] for b, e in skel["bones"].items()}
        self.offset: dict[str, Vec] = {b: tuple(e["offset"]) for b, e in skel["bones"].items()}
        self.rest: dict[str, Quat] = {b: tuple(q) for b, q in rest["bones"].items()}
        for b in self.offset:
            self.rest.setdefault(b, IDENTITY)
        self.landmarks: dict[str, dict] = skel["landmarks"]
        self.volumes: dict[str, dict] = skel["volumes"]
        self.hands: dict[str, dict] = skel["hands"]
        self.seg: dict[str, float] = skel["segments"]
        self.fingers: dict[str, dict] = skel.get("fingers", {})
        self.pack_scale = skel["hips_height_pack"] / skel["hips_height_model"]    # pack metres per model metre
        self.rest_hips_y: float = rest["hips_y"]          # the hips height (pack metres) this body rests at: `dy` is measured from it
        drop_pack = skel["hips_height_pack"] - rest["hips_y"]
        self.hips_idle_y = skel["hips_height_model"] - drop_pack / self.pack_scale

    def frames(self, pose: dict[str, Quat] | None = None, dy: float = 0.0) -> Frames:
        return Frames(self, pose or {}, dy)

    def arm_len(self, side: str) -> float:
        return self.seg[f"{side}_upper_arm"] + self.seg[f"{side}_forearm"]

    # ------------------------------------------------------------------------- collision
    def _vol(self, name: str, fr: Frames) -> tuple[str, Vec, Vec | None, float]:
        v = self.volumes[name]
        a = fr.attach(v["bone"], tuple(v["local"]))
        if v["kind"] == "capsule":
            return "capsule", a, fr.attach(v["bone_b"], tuple(v["local_b"])), v["r"]
        return "sphere", a, None, v["r"]

    def probe_points(self, fr: Frames, side: str) -> list[tuple[str, Vec]]:
        """Points of one forearm / hand that must stay outside the head and the torso (fingertips may touch the face)."""
        elbow, wrist = fr.pos(f"{side}LowerArm"), fr.pos(f"{side}Hand")
        return [("dirsek", elbow), ("ön kol", vlerp3(elbow, wrist, 0.5)), ("bilek", wrist),
                ("el", fr.hand_point(side, 0.5))]

    def collisions(self, fr: Frames, sides: tuple[str, ...] = ("right", "left"), tol: float = ARM_POINTS_R) -> list[dict]:
        """Forearm / hand points inside the head sphere or the torso capsule:
        [{side, point, volume, depth (m), at, normal}], worst first."""
        out: list[dict] = []
        vols = {n: self._vol(n, fr) for n in self.volumes}
        for side in sides:
            for pname, pt in self.probe_points(fr, side):
                for vname, (kind, a, b, r) in vols.items():
                    if kind == "capsule":
                        c = closest_on_segment(a, b, pt)
                    else:
                        c = a
                    d = vsub(pt, c)
                    dist = vlen(d)
                    depth = r - dist
                    if depth > ARM_POINTS_R:
                        out.append({"side": side, "point": pname, "volume": vname, "depth": depth, "at": pt,
                                    "normal": vnorm(d, (0.0, 0.0, 1.0)), "axis_pt": c})
        out.sort(key=lambda h: -h["depth"])
        return out

    def push_out(self, pt: Vec, fr: Frames, margin: float = 0.004) -> tuple[Vec, str | None]:
        """Move `pt` out of the volumes it is inside (to just outside the surface). -> (point, volume name | None)."""
        hit = None
        for vname in self.volumes:
            kind, a, b, r = self._vol(vname, fr)
            c = closest_on_segment(a, b, pt) if kind == "capsule" else a
            d = vsub(pt, c)
            dist = vlen(d)
            if dist < r:
                n = vnorm(d, (0.0, 0.0, 1.0))
                pt = vadd(c, vscale(n, r + margin))
                hit = vname
        return pt, hit


def vlerp3(a: Vec, b: Vec, u: float) -> Vec:
    return (a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u, a[2] + (b[2] - a[2]) * u)


def closest_on_segment(a: Vec, b: Vec | None, p: Vec) -> Vec:
    if b is None:
        return a
    ab = vsub(b, a)
    n2 = vdot(ab, ab)
    if n2 < 1e-12:
        return a
    u = max(0.0, min(1.0, vdot(vsub(p, a), ab) / n2))
    return vadd(a, vscale(ab, u))


_BODY: dict[str, Any] = {}


def body() -> Body:
    """The shared Body (re-read when either config file changes)."""
    sk, rs = _load(SKELETON_PATH), _load(REST_PATH)
    with _LOCK:
        got = _BODY.get("b")
        if got is not None and got[0] is sk and got[1] is rs:
            return got[2]
    b = Body(sk, rs)
    with _LOCK:
        _BODY["b"] = (sk, rs, b)
    return b


_BASE_BODIES: dict[tuple, Body] = {}


def base_body(name: str, pose: dict[str, Quat], hips_y: float) -> Body:
    """The same skeleton RESTING IN A BASE POSE (seated / lying): its `rest` is the base pose and its idle hips stand at the
    base's height, so a move's hands / head / torso are solved, checked and described against that pose. The hips turn so that the
    chest's world rotation equals the standing rest's ("unrolled"): the move's own words (up / front / side, zones, tilts) then
    mean the same thing lying down as standing (up = towards her head), and every bone below the hips is the base's own local
    rotation. Cached per base."""
    sk, rs = _load(SKELETON_PATH), _load(REST_PATH)
    key = (name, id(sk), id(rs), round(float(hips_y), 5))
    with _LOCK:
        got = _BASE_BODIES.get(key)
    if got is not None:
        return got
    plain = Body(sk, rs)
    merged = {b: tuple(q) for b, q in rs["bones"].items()}
    merged.update({b: tuple(q) for b, q in pose.items()})
    free = dict(merged)
    free["hips"] = IDENTITY
    chain = Frames(plain, free, 0.0).rot("chest")
    merged["hips"] = qnorm(qmul(plain.frames({}, 0.0).rot("chest"), qconj(chain)))
    b = Body(sk, {"bones": merged, "hips_y": float(hips_y)})
    with _LOCK:
        if len(_BASE_BODIES) > 16:
            _BASE_BODIES.clear()
        _BASE_BODIES[key] = b
    return b


def body_for(base: object) -> Body:
    """The body a clip's `base` ("rest" / "sit" / "lie" / "<pak key>@<t>") is judged on."""
    if not base or base == "rest":
        return body()
    from core.mind import move_clip
    got = move_clip.base_pose(base)
    if got is None:
        return body()
    return base_body(str(base), got[0], got[1])


def _pose_of_compiled(bd: Body, comp: dict, k: int) -> dict[str, Quat]:
    """Absolute local rotations of frame `k` of a compiled clip (an additive clip carries deltas: put them on the body's rest)."""
    add = comp.get("blend") == "additive"
    out: dict[str, Quat] = {}
    for bone, f in comp["bones"].items():
        q = (f[4 * k], f[4 * k + 1], f[4 * k + 2], f[4 * k + 3])
        out[bone] = qnorm(qmul(bd.rest[bone], q)) if add and bone in bd.rest else q
    return out


# ----------------------------------------------------------------------------- describe

TOUCH_TR = {"chin": "çene", "mouth": "ağız", "nose": "burun", "forehead": "alın", "cheek_r": "sağ yanak",
            "cheek_l": "sol yanak", "ear_r": "sağ kulak", "ear_l": "sol kulak", "eye_r": "sağ göz", "eye_l": "sol göz",
            "top_of_head": "baş tepesi", "back_of_head": "ense", "chest": "göğüs", "heart": "kalp üstü",
            "throat": "boğaz", "waist": "bel", "belly": "karın", "hip_r": "sağ kalça", "hip_l": "sol kalça",
            "back": "sırt"}


def _zone(fr: Frames, y: float) -> str:
    lm = fr.landmark
    top, eyes, chin = lm("head_top")[1], lm("eyes")[1], lm("chin")[1]
    neck, chest = lm("throat")[1], lm("chest")[1]
    waist, hips = lm("waist")[1], fr.pos("hips")[1]
    if y >= top - 0.02:
        return "başın üstünde"
    if y >= eyes - 0.01:
        return "baş hizasında"
    if y >= chin - 0.03:
        return "yüz hizasında"
    if y >= neck - 0.04:
        return "boyun hizasında"
    if y >= chest - 0.06:
        return "göğüs hizasında"
    if y >= waist - 0.05:
        return "karın hizasında"
    if y >= hips - 0.07:
        return "kalça hizasında"
    return "kalçanın altında"


def where_is(bd: Body, fr: Frames, side: str) -> str:
    """Plain-Turkish place of a hand centre ("başın üstünde, sağda", "çeneye dokunuyor", ...)."""
    pt = fr.hand_point(side, 0.5)
    arm = bd.arm_len(side)
    best, bd_d = None, 1e9
    for name in TOUCH_TR:
        if name in bd.landmarks:
            d = vlen(vsub(pt, fr.landmark(name)))
            if d < bd_d:
                best, bd_d = name, d
    mid_x = fr.pos("hips")[0]
    dx = -(pt[0] - mid_x)                       # + = her right
    shoulder = bd.seg["shoulder_half_width"]
    front = fr.landmark("chest")[2]
    parts = []
    if best is not None and bd_d < 0.06:
        parts.append(f"{TOUCH_TR[best]} yanında/üstünde")
    parts.append(_zone(fr, pt[1]))
    if abs(dx) < 0.045:
        parts.append("ortada")
    elif abs(dx) > shoulder + 0.65 * arm:
        parts.append("yana açık " + ("sağda" if dx > 0 else "solda"))
    else:
        parts.append("sağda" if dx > 0 else "solda")
    ahead = pt[2] - front
    if ahead > 0.55 * arm:
        parts.append("önde, kol uzanmış")
    elif ahead > 0.18 * arm:
        parts.append("önde")
    elif ahead < -0.08:
        parts.append("arkada")
    return ", ".join(parts)


def describe(clip: dict, step_s: float = 0.25) -> list[str]:
    """Where each hand is, every `step_s` seconds, for a compiled clip or a lucyclip (compiled on the way)."""
    from core.mind import move_clip
    comp = clip
    if "tracks" in clip:
        comp = move_clip.compile(clip)
    bd = body_for(comp.get("base"))
    fps = comp.get("fps", 30)
    n = len(next(iter(comp["bones"].values()))) // 4 if comp["bones"] else int(round(comp["duration_s"] * fps)) + 1
    hips_y = comp.get("hips_y")
    lines = [f"{comp['id']}: {comp['duration_s']:.2f} sn, katman {comp['layer']}, {len(comp['bones'])} kemik izi"]
    t = 0.0
    last = (n - 1) / fps
    while t <= last + 1e-9:
        k = min(n - 1, int(round(t * fps)))
        pose = _pose_of_compiled(bd, comp, k)
        dy = 0.0
        if hips_y:
            dy = (hips_y[k] - bd.rest_hips_y) / bd.pack_scale
        fr = bd.frames(pose, dy)
        lines.append(f"{t:5.2f} sn — sağ el: {where_is(bd, fr, 'right')} | sol el: {where_is(bd, fr, 'left')}")
        t += step_s
    return lines


# ----------------------------------------------------------------------------- mechanical facts of a solved pose

FACE_HALF_W_M = 0.07         # the face as seen from the front: half width / chin-to-forehead box
PALM_HALF_W_M = 0.04         # half width of a hand seen from the front (the hand is a thick segment wrist -> fingertip)
FACE_GRID = 9
REST_NEAR_M = 0.03           # a hand this close to its idle place counts as resting


def _face_cover(bd: Body, fr: Frames, side: str) -> float:
    """Share (0..1) of the face box covered by the hand when she is seen from the front (camera on +z looking at her)."""
    lm = fr.landmark
    eyes, chin, fore = lm("eyes"), lm("chin"), lm("forehead")
    cx, cy = eyes[0], (chin[1] + fore[1]) / 2.0
    hh = (fore[1] - chin[1]) / 2.0
    w, tip = fr.pos(f"{side}Hand"), fr.hand_point(side, 1.0)
    ab = (tip[0] - w[0], tip[1] - w[1])
    n2 = ab[0] * ab[0] + ab[1] * ab[1]
    n = FACE_GRID
    inside = covered = 0
    for i in range(n):
        for j in range(n):
            u, v = (i + 0.5) / n * 2 - 1, (j + 0.5) / n * 2 - 1
            if u * u + v * v > 1.0:
                continue
            inside += 1
            px, py = cx + u * FACE_HALF_W_M, cy + v * hh
            t = 0.0 if n2 < 1e-9 else max(0.0, min(1.0, ((px - w[0]) * ab[0] + (py - w[1]) * ab[1]) / n2))
            qx, qy = w[0] + ab[0] * t, w[1] + ab[1] * t
            if (px - qx) ** 2 + (py - qy) ** 2 <= PALM_HALF_W_M ** 2 and (w[2] + (tip[2] - w[2]) * t) > eyes[2] - 0.01:
                covered += 1
    return covered / inside if inside else 0.0


def _tilt(fr: Frames, bone: str) -> tuple[float, float]:
    """(forward, to-her-right) tilt of a bone's up axis, degrees from vertical (world)."""
    u = rotate(fr.rot(bone), (0.0, 1.0, 0.0))
    return math.degrees(math.atan2(u[2], u[1])), math.degrees(math.atan2(-u[0], u[1]))


def pose_facts(bd: Body, fr: Frames, rest: Frames | None = None) -> dict:
    """Numbers of one solved pose, measured on the skeleton (no judgement): per hand its place relative to the head centre
    (out = away from her midline, up, forward; cm), the shoulder distance and the elbow bend, whether it rests, how much of
    the face it covers from the front; the upper-torso / hips / head tilt against the idle pose, the hips' drop."""
    rest = rest or bd.frames({}, 0.0)
    hc = fr.landmark("head_center")
    out: dict = {"hands": {}}
    for side in ("right", "left"):
        hp = fr.hand_point(side, 0.5)
        sh, el, wr = fr.pos(f"{side}UpperArm"), fr.pos(f"{side}LowerArm"), fr.pos(f"{side}Hand")
        a, b = vlen(vsub(el, sh)), vlen(vsub(wr, el))
        c = vlen(vsub(wr, sh))
        cosv = (a * a + b * b - c * c) / (2 * a * b) if a > 1e-6 and b > 1e-6 else -1.0
        bend = 180.0 - math.degrees(math.acos(max(-1.0, min(1.0, cosv))))
        out["hands"][side] = {
            "rest": vlen(vsub(hp, rest.hand_point(side, 0.5))) < REST_NEAR_M,
            "out_cm": ((hc[0] - hp[0]) if side == "right" else (hp[0] - hc[0])) * 100.0,      # her right is -x
            "up_cm": (hp[1] - hc[1]) * 100.0, "fwd_cm": (hp[2] - hc[2]) * 100.0,
            "shoulder_cm": vlen(vsub(hp, sh)) * 100.0, "elbow_bend_deg": bend,
            "above_hip_cm": (hp[1] - fr.pos("hips")[1]) * 100.0, "zone": _zone(fr, hp[1]),
            "face_cover": _face_cover(bd, fr, side),
            # the palm centre inside the head's outline (head radius + half a hand) seen from the front
            "in_outline": math.hypot(hp[0] - hc[0], hp[1] - hc[1]) < bd.seg["head_radius"] + PALM_HALF_W_M}
    f0, s0 = _tilt(rest, "upperChest")
    f1, s1 = _tilt(fr, "upperChest")
    out["torso_fwd_deg"], out["torso_side_deg"] = f1 - f0, s1 - s0          # the upper torso (shoulder line) against the idle pose
    out["hips_fwd_deg"] = _tilt(fr, "hips")[0] - _tilt(rest, "hips")[0]
    out["head_fwd_deg"] = _tilt(fr, "head")[0] - _tilt(rest, "head")[0]
    face = rotate(fr.rot("head"), (0.0, 0.0, 1.0))
    face0 = rotate(rest.rot("head"), (0.0, 0.0, 1.0))
    out["head_turn_deg"] = math.degrees(math.atan2(-face[0], face[2])) - math.degrees(math.atan2(-face0[0], face0[2]))
    out["hips_drop_cm"] = -fr.dy * 100.0
    return out


def _cm(v: float) -> str:
    return f"{abs(v):.0f}"


def _hand_line(tr: str, h: dict) -> str:
    if h["rest"]:
        return f"{tr} dinlenme konumunda"
    o, u, f = h["out_cm"], h["up_cm"], h["fwd_cm"]
    parts = [f"{_cm(o)} cm " + ("dışarıda (yanda)" if o >= 0 else "karşı yanda"),
             f"{_cm(u)} cm " + ("yukarıda" if u >= 0 else "aşağıda"), f"{_cm(f)} cm " + ("önde" if f >= 0 else "arkada")]
    txt = f"{tr} {h['zone']}: baş merkezinden {', '.join(parts)}"
    txt += f"; omuzdan {_cm(h['shoulder_cm'])} cm, dirsek {h['elbow_bend_deg']:.0f}° bükük"
    cov = h["face_cover"]
    if cov >= 0.05:
        txt += f"; önden bakınca yüzün yaklaşık %{round(cov * 100 / 5) * 5} kadarını örtüyor"
    else:
        txt += "; önden bakınca yüzü örtmüyor" + (" ama başın dış çizgisiyle çakışıyor" if h["in_outline"] else "")
    return txt


def facts_text(pf: dict) -> str:
    """One plain-Turkish line for a `pose_facts` result (facts only)."""
    bits = [_hand_line("sağ el", pf["hands"]["right"]), _hand_line("sol el", pf["hands"]["left"])]
    body = []
    if abs(pf["torso_fwd_deg"]) >= 3.0:
        hip = f" (kalça {abs(pf['hips_fwd_deg']):.0f}°)" if abs(pf["hips_fwd_deg"]) >= 3.0 else ""
        body.append(f"üst gövde {abs(pf['torso_fwd_deg']):.0f}° " + ("öne" if pf["torso_fwd_deg"] > 0 else "arkaya") + " eğik" + hip)
    if abs(pf["torso_side_deg"]) >= 6.0:
        body.append(f"üst gövde {abs(pf['torso_side_deg']):.0f}° " + ("sağa" if pf["torso_side_deg"] > 0 else "sola") + " yatık")
    if abs(pf["head_fwd_deg"]) >= 4.0:
        body.append(f"baş dünyaya göre {abs(pf['head_fwd_deg']):.0f}° " + ("öne" if pf["head_fwd_deg"] > 0 else "arkaya") + " eğik")
    if abs(pf["head_turn_deg"]) >= 4.0:
        body.append(f"baş {abs(pf['head_turn_deg']):.0f}° " + ("sağa" if pf["head_turn_deg"] > 0 else "sola") + " dönük")
    if pf["hips_drop_cm"] >= 2.0:
        body.append(f"kalça {pf['hips_drop_cm']:.0f} cm alçalmış")
    if body:
        bits.append(", ".join(body))
    return " | ".join(bits)


def _sig(pf: dict) -> tuple:
    h = pf["hands"]
    return (*(round(h[s][k]) for s in ("right", "left") for k in ("out_cm", "up_cm", "fwd_cm")), round(pf["torso_fwd_deg"] / 5),
            round(pf["head_fwd_deg"] / 8), round(pf["head_turn_deg"] / 10), round(pf["hips_drop_cm"] / 3))


def _differs(a: tuple, b: tuple) -> bool:
    return any(abs(x - y) >= 3 for x, y in zip(a[:6], b[:6])) or any(x != y for x, y in zip(a[6:], b[6:]))


def beat_facts(comp: dict, times: list[tuple[float, str]] | None = None, max_lines: int = 10) -> list[str]:
    """Mechanical facts of a COMPILED clip at chosen moments: `times` = [(second, label)]; None = every 0.5 s. Moments whose
    facts hardly differ from the one before are dropped; at most `max_lines` lines (first and last kept)."""
    from core.mind import move_clip
    if "tracks" in comp:
        comp = move_clip.compile(comp)
    bd = body_for(comp.get("base"))
    fps = comp.get("fps", 30)
    n = len(next(iter(comp["bones"].values()))) // 4 if comp["bones"] else 0
    if n < 2:
        return []
    last = (n - 1) / fps
    if times is None:
        times, t = [], 0.0
        while t <= last + 1e-9:
            times.append((t, ""))
            t += 0.5
    rest = bd.frames({}, 0.0)
    hips_y = comp.get("hips_y")
    rows: list[tuple[float, str, dict]] = []
    for t, label in times:
        k = min(n - 1, max(0, int(round(t * fps))))
        pose = _pose_of_compiled(bd, comp, k)
        dy = (hips_y[k] - bd.rest_hips_y) / bd.pack_scale if hips_y else 0.0
        rows.append((k / fps, label, pose_facts(bd, bd.frames(pose, dy), rest)))
    keep: list[int] = []
    for i, (_t, _l, pf) in enumerate(rows):
        if not keep or _differs(_sig(rows[keep[-1]][2]), _sig(pf)):
            keep.append(i)
    if len(keep) > max_lines:
        step = (len(keep) - 1) / (max_lines - 1)
        keep = [keep[round(i * step)] for i in range(max_lines)]
    return [f"{(lb + ', ') if lb else ''}{t:.2f} sn: {facts_text(pf)}" for t, lb, pf in (rows[i] for i in keep)]


__all__ = ["Body", "Frames", "body", "base_body", "body_for", "describe", "where_is", "closest_on_segment", "pose_facts",
           "facts_text", "beat_facts"]
