"""RKAP klibi kemik analizi: hips yüksekliği ve bacak açıları.

Oturma klipleri arasında "sandalye/kenar oturması" (bacaklar aşağı) ile
"yerde bağdaş" pozunu ayırt etmek için kullanılır.

Kullanım:
    python tools/anim_pack_inspect.py "animations/.../Sitting_idle.vrma" ...
"""
from __future__ import annotations

import json
import math
import struct
import sys
from pathlib import Path

PACK = Path(__file__).resolve().parent.parent / "frontend" / "animations" / "animations.pak"
MAGIC = 0x50414B52
QUANT = 32767.0


def load(path: Path = PACK):
    raw = path.read_bytes()
    magic, _ver, _flags, json_len = struct.unpack_from("<IHHI", raw, 0)
    if magic != MAGIC:
        raise SystemExit("RKAP değil")
    index = json.loads(raw[12:12 + json_len].decode("utf-8"))
    base = (12 + json_len + 3) & ~3
    return raw, index, base


def times_of(raw: bytes, base: int, entry: list) -> list[float]:
    offset, count = entry
    return list(struct.unpack_from(f"<{count}f", raw, base + offset))


def hips_y(raw: bytes, base: int, clip: dict, hips_h: float) -> list[float]:
    if not clip.get("p"):
        return []
    times_index, offset = clip["p"]
    n = clip["t"][times_index][1]
    vals = struct.unpack_from(f"<{n * 3}f", raw, base + offset)
    scale = 1.0 / hips_h if hips_h else 1.0
    return [vals[i + 1] * scale for i in range(0, len(vals), 3)]


def quat_at(raw: bytes, base: int, clip: dict, bone: str, t: float):
    entry = clip["r"].get(bone)
    if not entry:
        return None
    times_index, offset = entry
    times = times_of(raw, base, clip["t"][times_index])
    n = len(times)
    vals = struct.unpack_from(f"<{n * 4}h", raw, base + offset)
    # t'ye en yakın örnek
    idx = min(range(n), key=lambda i: abs(times[i] - t))
    q = [vals[idx * 4 + k] / QUANT for k in range(4)]
    return q


def euler_deg(q):
    x, y, z, w = q
    # XYZ sırası (three.js varsayılanı)
    t0 = 2 * (w * x + y * z)
    t1 = 1 - 2 * (x * x + y * y)
    rx = math.atan2(t0, t1)
    t2 = 2 * (w * y - z * x)
    t2 = max(-1.0, min(1.0, t2))
    ry = math.asin(t2)
    t3 = 2 * (w * z + x * y)
    t4 = 1 - 2 * (y * y + z * z)
    rz = math.atan2(t3, t4)
    return tuple(round(math.degrees(v), 1) for v in (rx, ry, rz))


def main(argv: list[str]) -> int:
    raw, index, base = load()
    hips_h = float(index.get("hipsHeight") or 0.92)
    keys = argv or [k for k in index["clips"] if "sit" in k.lower()]
    for key in keys:
        clip = index["clips"].get(key)
        if not clip:
            print(f"YOK: {key}")
            continue
        dur = float(clip.get("d") or 0)
        ys = hips_y(raw, base, clip, hips_h)
        y_txt = f"{min(ys):.3f}..{max(ys):.3f} (start {ys[0]:.3f})" if ys else "yok"
        mid = dur * 0.5
        legs = {}
        for bone in ("leftUpperLeg", "leftLowerLeg", "leftFoot", "hips"):
            q = quat_at(raw, base, clip, bone, mid)
            if q:
                legs[bone] = euler_deg(q)
        print(f"\n{key}\n  süre={dur:.2f}s  hipsY(rest oranı)={y_txt}")
        for bone, e in legs.items():
            print(f"  {bone:14s} XYZ={e}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
