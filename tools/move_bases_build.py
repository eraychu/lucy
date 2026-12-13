"""Builds `config/move_bases.json`: the still base pose of a seated / lying move, MEASURED from the stock hold clips.

Her move format can say `"base": "sit"` / `"lie"`: the move is solved and checked against the pose she really holds while
seated / lying instead of the standing rest pose. That pose is not typed by hand. For each base this tool takes the pak
clip the body plays as its posture base (`POSE_BASE` in frontend/js/avatar.js) and picks the MEDOID frame of its upper
body: the sampled moment whose pose is closest (summed bone angles) to all the other moments of the clip. That frame is
the "hold" the idle breathing orbits; `move_clip` / `move_script` read it back with `move_pak.pose_of("<key>@<t>")`.
Also recorded, as evidence: how far the hold frame sits from the standing rest pose per bone (what an own move written for
standing would snap over), and how far the clip's own frames wander from the hold frame (the breathing sway).

Usage:  python tools/move_bases_build.py            # writes config/move_bases.json
        python tools/move_bases_build.py --check    # exit 1 when the file is missing or stale (pak hash / selection)
"""
from __future__ import annotations

import argparse
import datetime
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.data_paths import atomic_write_text  # noqa: E402
from core.mind import move_pak  # noqa: E402
from core.mind.move_math import qangle  # noqa: E402

PATH = ROOT / "config" / "move_bases.json"
SAMPLE_HZ = 10
# the posture base clips of frontend/js/avatar.js POSE_BASE, and the postures (core/posture names) that play them
BASES = {
    "sit": {"pak": "animations/vrma_gen/mixamo/Sitting_idle.vrma", "postures": ["sitting", "ledge_sitting"]},
    "lie": {"pak": "animations/vrma_gen/mixamo/Laying Sleeping.vrma", "postures": ["lying_side", "sleeping"]},
}
# bones the hold frame is judged on: the whole upper body down to the hands (fingers and lower body are not a move's torso)
JUDGED = ("spine", "chest", "upperChest", "neck", "head", "leftShoulder", "rightShoulder", "leftUpperArm", "rightUpperArm",
          "leftLowerArm", "rightLowerArm", "leftHand", "rightHand")


def _frames(clip: move_pak.PakClip) -> list[tuple[float, dict]]:
    n = max(2, int(clip.duration * SAMPLE_HZ) + 1)
    return [(min(clip.duration, i / SAMPLE_HZ), clip.pose_at(min(clip.duration, i / SAMPLE_HZ))) for i in range(n)]


def _dist(a: dict, b: dict) -> float:
    return sum(qangle(a[k], b[k]) for k in JUDGED if k in a and k in b)


def build(pack: move_pak.Pack | None = None) -> dict:
    pk = pack or move_pak.load()
    rest = pk.clip(move_pak.IDLE_KEY).pose_at(0.0)
    out: dict = {}
    for name, spec in BASES.items():
        clip = pk.clip(spec["pak"])
        if clip is None:
            raise SystemExit(f"base clip not in the pack: {spec['pak']}")
        fr = _frames(clip)
        costs = [sum(_dist(p, q) for _t, q in fr) for _t, p in fr]
        i = min(range(len(fr)), key=lambda k: costs[k])
        t, hold = fr[i]
        per_bone_spread = {k: round(max(math.degrees(qangle(hold[k], q[k])) for _t, q in fr), 1) for k in JUDGED if k in hold}
        hy = clip.hips_y_at(t)
        out[name] = {
            "pak": spec["pak"], "t": round(t, 3), "hips_y": round(hy, 5) if hy is not None else None,
            "postures": spec["postures"],
            "sway_deg": per_bone_spread,
            "from_rest_deg": {k: round(math.degrees(qangle(rest[k], hold[k])), 1) for k in JUDGED if k in hold and k in rest},
        }
    return {
        "schema": "lucy_move_bases/1",
        "generated_from": {"pak_file": "frontend/animations/animations.pak", "pak_hash": move_pak.pack_hash(pk.path),
                           "rest_clip": move_pak.IDLE_KEY, "sample_hz": SAMPLE_HZ, "date": datetime.date.today().isoformat()},
        "note": ("Hold pose of a seated / lying move: the medoid frame (upper-body bone angles) of the stock posture base clip. "
                 "A move with base sit / lie is solved from `<pak>@<t>`. sway_deg = how far the clip's own frames wander "
                 "from the hold frame; from_rest_deg = hold frame vs the standing rest pose."),
        "bases": out,
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args(argv)
    data = build()
    text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    if args.check:
        try:
            old = json.loads(PATH.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            print("move_bases.json missing")
            return 1
        same = old.get("bases") == data["bases"] and old["generated_from"]["pak_hash"] == data["generated_from"]["pak_hash"]
        print("move_bases.json " + ("ok" if same else "STALE"))
        return 0 if same else 1
    atomic_write_text(PATH, text)
    print(f"wrote {PATH}")
    for k, v in data["bases"].items():
        print(k, v["pak"].split("/")[-1], "t=", v["t"], "hips_y=", v["hips_y"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
