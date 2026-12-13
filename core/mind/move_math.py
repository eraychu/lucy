"""Quaternion / Euler helpers and Turkish bone names of the move system (pure stdlib; shared by the pak reader, the
validator, the builder and the store).

Conventions (ONE place, used everywhere in `core/mind/move_*`):
  * quaternion = tuple (x, y, z, w), unit length, the three.js component order;
  * Euler = degrees (x, y, z), default order **'XYZ'** (the three.js default): R = Rx * Ry * Rz, i.e. a vector is
    rotated by Z first, then Y, then X. `euler_to_quat` / `quat_to_euler` mirror `THREE.Quaternion.setFromEuler` /
    `THREE.Euler.setFromQuaternion`; other orders exist only for the per-bone LIMIT decomposition (see move_limits);
  * composition: `qmul(a, b)` = "apply b first, then a" (Hamilton product, like `a.multiply(b)` in three.js).
"""
from __future__ import annotations

import math

Quat = tuple[float, float, float, float]
IDENTITY: Quat = (0.0, 0.0, 0.0, 1.0)


def qnorm(q) -> Quat:
    x, y, z, w = q
    n = math.sqrt(x * x + y * y + z * z + w * w)
    if n < 1e-12:
        return IDENTITY
    return (x / n, y / n, z / n, w / n)


def qmul(a, b) -> Quat:
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return (aw * bx + ax * bw + ay * bz - az * by,
            aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw,
            aw * bw - ax * bx - ay * by - az * bz)


def qconj(q) -> Quat:
    return (-q[0], -q[1], -q[2], q[3])


def qdot(a, b) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2] + a[3] * b[3]


def qangle(a, b) -> float:
    """Smallest rotation angle (radians) between two orientations (scale-invariant, exact for tiny angles)."""
    r = qmul(qconj(a), b)
    return 2.0 * math.atan2(math.sqrt(r[0] * r[0] + r[1] * r[1] + r[2] * r[2]), abs(r[3]))


def slerp(a, b, t: float) -> Quat:
    """Spherical interpolation along the SHORTEST arc (b is negated when needed)."""
    d = qdot(a, b)
    if d < 0.0:
        b = (-b[0], -b[1], -b[2], -b[3])
        d = -d
    if d > 0.9995:   # nearly parallel: lerp + normalise is exact enough
        return qnorm(tuple(a[i] + (b[i] - a[i]) * t for i in range(4)))
    th = math.acos(d)
    s = math.sin(th)
    wa = math.sin((1.0 - t) * th) / s
    wb = math.sin(t * th) / s
    return (a[0] * wa + b[0] * wb, a[1] * wa + b[1] * wb, a[2] * wa + b[2] * wb, a[3] * wa + b[3] * wb)


_AXIS = {"X": (1.0, 0.0, 0.0), "Y": (0.0, 1.0, 0.0), "Z": (0.0, 0.0, 1.0)}
ORDERS = ("XYZ", "XZY", "YXZ", "YZX", "ZXY", "ZYX")


def axis_angle(axis: str, deg: float) -> Quat:
    h = math.radians(deg) / 2.0
    s = math.sin(h)
    a = _AXIS[axis]
    return (a[0] * s, a[1] * s, a[2] * s, math.cos(h))


def euler_to_quat(x_deg: float, y_deg: float, z_deg: float, order: str = "XYZ") -> Quat:
    """Euler (degrees) -> quaternion, same as `THREE.Quaternion.setFromEuler(new Euler(x, y, z, order))`:
    the product of the three axis rotations in the letters' order (XYZ -> qx * qy * qz)."""
    ang = {"X": x_deg, "Y": y_deg, "Z": z_deg}
    q = IDENTITY
    for ch in order:
        q = qmul(q, axis_angle(ch, ang[ch]))
    return q


def quat_to_euler(q, order: str = "XYZ") -> tuple[float, float, float]:
    """Quaternion -> Euler degrees (x, y, z) for `order`, same as `THREE.Euler.setFromQuaternion(q, order)`.
    The middle axis of the order is in [-90, 90]; the outer two in (-180, 180]."""
    x, y, z, w = qnorm(q)
    xx, yy, zz = x * x, y * y, z * z
    m11, m12, m13 = 1 - 2 * (yy + zz), 2 * (x * y - w * z), 2 * (x * z + w * y)
    m21, m22, m23 = 2 * (x * y + w * z), 1 - 2 * (xx + zz), 2 * (y * z - w * x)
    m31, m32, m33 = 2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (xx + yy)
    lim = 0.9999999
    ex = ey = ez = 0.0

    def cl(v: float) -> float:
        return max(-1.0, min(1.0, v))

    if order == "XYZ":
        ey = math.asin(cl(m13))
        if abs(m13) < lim:
            ex, ez = math.atan2(-m23, m33), math.atan2(-m12, m11)
        else:
            ex, ez = math.atan2(m32, m22), 0.0
    elif order == "YXZ":
        ex = math.asin(-cl(m23))
        if abs(m23) < lim:
            ey, ez = math.atan2(m13, m33), math.atan2(m21, m22)
        else:
            ey, ez = math.atan2(-m31, m11), 0.0
    elif order == "ZXY":
        ex = math.asin(cl(m32))
        if abs(m32) < lim:
            ey, ez = math.atan2(-m31, m33), math.atan2(-m12, m22)
        else:
            ey, ez = 0.0, math.atan2(m21, m11)
    elif order == "ZYX":
        ey = math.asin(-cl(m31))
        if abs(m31) < lim:
            ex, ez = math.atan2(m32, m33), math.atan2(m21, m11)
        else:
            ex, ez = 0.0, math.atan2(-m12, m22)
    elif order == "YZX":
        ez = math.asin(cl(m21))
        if abs(m21) < lim:
            ex, ey = math.atan2(-m23, m22), math.atan2(-m31, m11)
        else:
            ex, ey = 0.0, math.atan2(m13, m33)
    elif order == "XZY":
        ez = math.asin(-cl(m12))
        if abs(m12) < lim:
            ex, ey = math.atan2(m32, m22), math.atan2(m13, m11)
        else:
            ex, ey = math.atan2(-m23, m33), 0.0
    else:
        raise ValueError(f"unknown Euler order {order!r}")
    return (math.degrees(ex), math.degrees(ey), math.degrees(ez))


def rotate(q, v) -> tuple[float, float, float]:
    """Rotate the 3-vector `v` by the unit quaternion `q`."""
    qv = qmul(qmul(q, (v[0], v[1], v[2], 0.0)), qconj(q))
    return (qv[0], qv[1], qv[2])


def angle_deg_wrap(d: float) -> float:
    """Wrap an angle difference to (-180, 180]."""
    d = (d + 180.0) % 360.0 - 180.0
    return 180.0 if d == -180.0 else d


_SIDE_TR = {"left": "sol", "right": "sağ"}
_PART_TR = {
    "hips": "kalça", "spine": "bel", "chest": "göğüs", "upperChest": "üst göğüs", "neck": "boyun", "head": "baş",
    "shoulder": "omuz", "upperArm": "üst kol", "lowerArm": "ön kol (dirsek)", "hand": "el",
    "upperLeg": "uyluk", "lowerLeg": "alt bacak (diz)", "foot": "ayak", "toes": "ayak parmakları",
}
_FINGER_TR = {"Thumb": "başparmak", "Index": "işaret parmağı", "Middle": "orta parmak", "Ring": "yüzük parmağı",
              "Little": "serçe parmak"}
_JOINT_TR = {"Metacarpal": "kök eklem", "Proximal": "alt boğum", "Intermediate": "orta boğum", "Distal": "uç boğum"}


def bone_tr(bone: str) -> str:
    """Plain Turkish name of a VRM humanoid bone ("rightUpperArm" -> "sağ üst kol"); the bone id itself when unknown."""
    side = ""
    rest = bone
    for en, tr in _SIDE_TR.items():
        if bone.startswith(en) and len(bone) > len(en) and bone[len(en)].isupper():
            side, rest = tr + " ", bone[len(en):]
            rest = rest[0].lower() + rest[1:]
            break
    if rest in _PART_TR:
        return side + _PART_TR[rest]
    for fe, ft in _FINGER_TR.items():
        if rest.lower().startswith(fe.lower()):
            joint = rest[len(fe):]
            if joint in _JOINT_TR:
                return f"{side}{ft} {_JOINT_TR[joint]}"
    return bone


# ----------------------------------------------------------------------------- vectors / frames (IK, FK, collision)

Vec = tuple[float, float, float]


def vadd(a, b) -> Vec:
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def vsub(a, b) -> Vec:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def vscale(a, k: float) -> Vec:
    return (a[0] * k, a[1] * k, a[2] * k)


def vdot(a, b) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def vcross(a, b) -> Vec:
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def vlen(a) -> float:
    return math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])


def vnorm(a, fallback: Vec = (0.0, 1.0, 0.0)) -> Vec:
    n = vlen(a)
    if n < 1e-9:
        return fallback
    return (a[0] / n, a[1] / n, a[2] / n)


def vlerp(a, b, u: float) -> Vec:
    return (a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u, a[2] + (b[2] - a[2]) * u)


def mat_to_quat(c0, c1, c2) -> Quat:
    """Rotation matrix given by its COLUMNS (the images of x, y, z) -> unit quaternion."""
    m00, m10, m20 = c0
    m01, m11, m21 = c1
    m02, m12, m22 = c2
    tr = m00 + m11 + m22
    if tr > 0:
        s = math.sqrt(tr + 1.0) * 2.0
        q = ((m21 - m12) / s, (m02 - m20) / s, (m10 - m01) / s, 0.25 * s)
    elif m00 > m11 and m00 > m22:
        s = math.sqrt(1.0 + m00 - m11 - m22) * 2.0
        q = (0.25 * s, (m01 + m10) / s, (m02 + m20) / s, (m21 - m12) / s)
    elif m11 > m22:
        s = math.sqrt(1.0 + m11 - m00 - m22) * 2.0
        q = ((m01 + m10) / s, 0.25 * s, (m12 + m21) / s, (m02 - m20) / s)
    else:
        s = math.sqrt(1.0 + m22 - m00 - m11) * 2.0
        q = ((m02 + m20) / s, (m12 + m21) / s, 0.25 * s, (m10 - m01) / s)
    return qnorm(q)


def frame_quat(a, b) -> Quat:
    """Rotation whose columns are the orthonormal frame (a, b', a x b'); `b` is made perpendicular to `a` first."""
    a = vnorm(a, (1.0, 0.0, 0.0))
    b = vsub(b, vscale(a, vdot(a, b)))
    if vlen(b) < 1e-6:   # b parallel to a: any perpendicular will do
        b = vcross(a, (0.0, 1.0, 0.0)) if abs(a[1]) < 0.9 else vcross(a, (1.0, 0.0, 0.0))
    b = vnorm(b)
    return mat_to_quat(a, b, vcross(a, b))


def axis_angle_vec(axis, rad: float) -> Quat:
    a = vnorm(axis)
    s = math.sin(rad / 2.0)
    return (a[0] * s, a[1] * s, a[2] * s, math.cos(rad / 2.0))


def swing_twist_angle(q, axis) -> float:
    """Twist (radians, -pi..pi) of `q` about the unit `axis` (swing-twist decomposition)."""
    p = vscale(axis, vdot((q[0], q[1], q[2]), axis))
    tw = qnorm((p[0], p[1], p[2], q[3]))
    ang = 2.0 * math.atan2(vdot((tw[0], tw[1], tw[2]), axis), tw[3])
    return (ang + math.pi) % (2 * math.pi) - math.pi
