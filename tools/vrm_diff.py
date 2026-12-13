"""Compare VRM outfits without loading them in a browser: reads only each file's GLB JSON chunk (a few hundred KB,
never the 16 MB of textures) and prints what the animation / gaze / lip-sync code depends on.

    python tools/vrm_diff.py [model/a.vrm model/b.vrm ...]     (default: every model/*.vrm)

Compared: spec version (VRM 0.x `extensions.VRM` or 1.0 `VRMC_vrm`), humanoid bones, expression names (the ones
`frontend/js` uses are marked), look-at type, spring-bone chains/colliders, node/mesh/material/skin counts, height of
the humanoid hips/head nodes (when translations exist). Exit code 0 always; this is a report.
"""
from __future__ import annotations

import json
import struct
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent

# Expression names the frontend code drives (frontend/js/*: face.js, lip sync in avatar.js, gaze).
USED_EXPRESSIONS = ("aa", "ih", "ou", "ee", "oh", "blink", "blinkLeft", "blinkRight", "happy", "angry", "sad",
                    "relaxed", "surprised", "neutral", "lookUp", "lookDown", "lookLeft", "lookRight")
VRM0_PRESET = {"a": "aa", "i": "ih", "u": "ou", "e": "ee", "o": "oh", "blink": "blink", "blink_l": "blinkLeft",
               "blink_r": "blinkRight", "joy": "happy", "angry": "angry", "sorrow": "sad", "fun": "relaxed",
               "neutral": "neutral", "lookup": "lookUp", "lookdown": "lookDown", "lookleft": "lookLeft",
               "lookright": "lookRight"}


def read_glb_json(path: Path) -> dict:
    with open(path, "rb") as f:
        head = f.read(20)
        if len(head) < 20 or head[:4] != b"glTF":
            raise ValueError("not a GLB file")
        _magic, _ver, total = struct.unpack("<4sII", head[:12])
        clen, ctype = struct.unpack("<II", head[12:20])
        if ctype != 0x4E4F534A:   # "JSON"
            raise ValueError("first chunk is not JSON")
        if clen <= 0 or clen > 32 * 1024 * 1024:
            raise ValueError("implausible JSON chunk size")
        raw = f.read(clen)
        if len(raw) != clen:
            raise ValueError("truncated file")
    return json.loads(raw.decode("utf-8"))


def summarize(g: dict) -> dict:
    ext = g.get("extensions") or {}
    nodes = g.get("nodes") or []
    out = {"nodes": len(nodes), "meshes": len(g.get("meshes") or []), "materials": len(g.get("materials") or []),
           "skins": len(g.get("skins") or []), "textures": len(g.get("textures") or []),
           "images": len(g.get("images") or []), "extensions_used": sorted(g.get("extensionsUsed") or [])}
    if "VRMC_vrm" in ext:
        v = ext["VRMC_vrm"]
        out["spec"] = "1.0 (" + str(v.get("specVersion")) + ")"
        hb = (v.get("humanoid") or {}).get("humanBones") or {}
        out["bones"] = {k: (b or {}).get("node") for k, b in hb.items()}
        ex = v.get("expressions") or {}
        names = set((ex.get("preset") or {}).keys()) | set((ex.get("custom") or {}).keys())
        out["expressions"] = sorted(names)
        out["lookAt"] = (v.get("lookAt") or {}).get("type")
        sp = ext.get("VRMC_springBone") or {}
        out["spring_chains"] = len(sp.get("springs") or [])
        out["spring_colliders"] = len(sp.get("colliders") or [])
        out["spring_joints"] = sum(len(s.get("joints") or []) for s in sp.get("springs") or [])
    elif "VRM" in ext:
        v = ext["VRM"]
        out["spec"] = "0.x (" + str(v.get("specVersion")) + ")"
        hb = (v.get("humanoid") or {}).get("humanBones") or []
        out["bones"] = {b.get("bone"): b.get("node") for b in hb}
        groups = ((v.get("blendShapeMaster") or {}).get("blendShapeGroups")) or []
        names = set()
        for gr in groups:
            p = str(gr.get("presetName") or "").lower()
            names.add(VRM0_PRESET.get(p, gr.get("name") or p))
        out["expressions"] = sorted(n for n in names if n)
        out["lookAt"] = (v.get("firstPerson") or {}).get("lookAtTypeName")
        aa = v.get("secondaryAnimation") or {}
        out["spring_chains"] = len(aa.get("boneGroups") or [])
        out["spring_colliders"] = len(aa.get("colliderGroups") or [])
        out["spring_joints"] = sum(len(b.get("bones") or []) for b in aa.get("boneGroups") or [])
    else:
        out["spec"] = "none (not a VRM)"
        out["bones"] = {}
        out["expressions"] = []
    return out


def height_hint(g: dict, bones: dict) -> str:
    nodes = g.get("nodes") or []
    try:
        hips, head = nodes[bones["hips"]], nodes[bones["head"]]
        return f"hips.y={((hips.get('translation') or [0, 0, 0])[1]):.3f} head.y(local)={((head.get('translation') or [0, 0, 0])[1]):.3f}"
    except (KeyError, IndexError, TypeError):
        return "n/a"


def main(argv: list[str]) -> int:
    paths = [Path(a) for a in argv] or sorted((BASE / "model").glob("*.vrm"))
    rows = []
    for p in paths:
        try:
            g = read_glb_json(p)
            rows.append((p, g, summarize(g), None))
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            rows.append((p, None, None, str(exc)))
    for p, g, s, err in rows:
        print(f"== {p.name}  ({p.stat().st_size / 1e6:.1f} MB)" if p.exists() else f"== {p.name}  (missing)")
        if err:
            print("   UNREADABLE:", err)
            continue
        print(f"   spec={s['spec']} lookAt={s['lookAt']} bones={len(s['bones'])} expressions={len(s['expressions'])}"
              f" springs={s['spring_chains']} chains/{s['spring_joints']} joints/{s['spring_colliders']} colliders")
        print(f"   nodes={s['nodes']} meshes={s['meshes']} materials={s['materials']} skins={s['skins']}"
              f" textures={s['textures']} {height_hint(g, s['bones'])}")
        miss = [e for e in USED_EXPRESSIONS if e not in s["expressions"]]
        print("   expressions used by the frontend but missing:", miss or "none")
    ok = [r for r in rows if r[2]]
    for i in range(len(ok)):
        for j in range(i + 1, len(ok)):
            a, b = ok[i], ok[j]
            sa, sb = a[2], b[2]
            print(f"-- {a[0].name} vs {b[0].name}")
            print("   spec:", sa["spec"], "|", sb["spec"], "(same)" if sa["spec"] == sb["spec"] else "(DIFFERENT)")
            ba, bb = set(sa["bones"]), set(sb["bones"])
            print("   humanoid bones only in A:", sorted(ba - bb) or "none", "| only in B:", sorted(bb - ba) or "none")
            ea, eb = set(sa["expressions"]), set(sb["expressions"])
            print("   expressions only in A:", sorted(ea - eb) or "none", "| only in B:", sorted(eb - ea) or "none")
            for k in ("lookAt", "spring_chains", "spring_joints", "spring_colliders", "meshes", "materials", "skins"):
                mark = "" if sa[k] == sb[k] else "   <-- differs"
                print(f"   {k}: {sa[k]} | {sb[k]}{mark}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
