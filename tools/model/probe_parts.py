"""Blender: list loose parts of each mesh with material, bbox and UV bbox.

blender -b --python tools/model/probe_parts.py -- <in.vrm>
"""
import sys
from collections import defaultdict

import bmesh
import bpy

src = sys.argv[sys.argv.index("--") + 1]
for _o in list(bpy.data.objects):
    bpy.data.objects.remove(_o)
bpy.ops.import_scene.vrm(filepath=src)

for o in bpy.data.objects:
    if o.type != "MESH" or o.name == "Hair":
        continue
    bm = bmesh.new()
    bm.from_mesh(o.data)
    bm.faces.ensure_lookup_table()
    uvl = bm.loops.layers.uv.active
    seen = set()
    parts = []
    for f in bm.faces:
        if f.index in seen:
            continue
        stack, comp = [f], []
        seen.add(f.index)
        while stack:
            cur = stack.pop()
            comp.append(cur)
            for e in cur.edges:
                for nf in e.link_faces:
                    if nf.index not in seen:
                        seen.add(nf.index)
                        stack.append(nf)
        parts.append(comp)
    for comp in parts:
        mats = defaultdict(int)
        xs, ys, zs, us, vs = [], [], [], [], []
        for f in comp:
            mats[o.data.materials[f.material_index].name.split(" (")[0]] += 1
            for lp in f.loops:
                co = o.matrix_world @ lp.vert.co
                xs.append(co.x); ys.append(co.y); zs.append(co.z)
                uv = lp[uvl].uv
                us.append(uv.x); vs.append(uv.y)
        print("PART %s faces=%d mats=%s x[%.3f,%.3f] y[%.3f,%.3f] z[%.3f,%.3f] uv[%.3f-%.3f, %.3f-%.3f]" % (
            o.name, len(comp), dict(mats), min(xs), max(xs), min(ys), max(ys), min(zs), max(zs),
            min(us), max(us), min(vs), max(vs)))
    bm.free()
