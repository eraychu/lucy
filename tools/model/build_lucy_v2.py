"""Blender: build Lucy v2 from the original VRM.

blender -b --python tools/model/build_lucy_v2.py -- <in.vrm> <out.vrm> <tex_dir>

- Deletes the flat painted bow cards (back waist bow, neck bow + choker rose, nape tie).
- Builds real 3D replacements: satin bows with folds, knot, V-cut tails, spiral roses,
  pearl strands with crystal drops; a 3D bow over the painted chest bow.
- Adds a fishbone hair clip (cat tail dropped on Eray's word 12-15),
  a band-aid with a paw print on her left knee, and a small healed scar on her left cheek.
- Adds the 52 ARKit (perfect-sync) face shape keys on Face, derived from the Fcl_* keys + small procedural ones.
- New chains get VRMC_springBone springs (names avoid "Skirt"/"Hair" so the Unity demo keeps them).
World frame after import: Z up, she faces -Y, her left is +X.
"""
import math
import os
import sys

import bmesh
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy
import numpy as np
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree
from mathutils.kdtree import KDTree

argv = sys.argv[sys.argv.index("--") + 1:]
SRC, OUT, TEX = argv[0], argv[1], argv[2]
INK = len(argv) > 3 and argv[3] == "ink"   # variant with tattoos + piercings (lucy_v2_ink.vrm)

for _o in list(bpy.data.objects):
    bpy.data.objects.remove(_o)
bpy.ops.import_scene.vrm(filepath=SRC)
ARM = next(o for o in bpy.data.objects if o.type == "ARMATURE")
BODY = bpy.data.objects["Body"]
FACE = bpy.data.objects["Face"]
HAIR = bpy.data.objects["Hair"]
LOG = []


def log(*a):
    s = " ".join(str(x) for x in a)
    LOG.append(s)
    print("V2", s)


# ----------------------------------------------------------------------------- delete flat cards
def delete_cards():
    bm = bmesh.new()
    bm.from_mesh(BODY.data)
    bm.faces.ensure_lookup_table()
    mats = [m.name for m in BODY.data.materials]
    seen, kill = set(), []
    for f in bm.faces:
        if f.index in seen:
            continue
        stack, comp = [f], []
        seen.add(f.index)
        while stack:
            c = stack.pop()
            comp.append(c)
            for e in c.edges:
                for nf in e.link_faces:
                    if nf.index not in seen:
                        seen.add(nf.index)
                        stack.append(nf)
        mat = mats[comp[0].material_index]
        zs = [(BODY.matrix_world @ v.co).z for fc in comp for v in fc.verts]
        zc = sum(zs) / len(zs)
        if "Tops_01_CLOTH_04" in mat:
            kill += comp
            log("delete back-bow card", len(comp), "faces")
        elif "N00_007_01_Tops_01_CLOTH" in mat and len(comp) <= 20 and 1.35 < zc < 1.46:
            kill += comp
            log("delete neck card", len(comp), "faces z=%.3f" % zc)
    bmesh.ops.delete(bm, geom=list({f for f in kill}), context="FACES")
    bm.to_mesh(BODY.data)
    bm.free()
    BODY.data.update()


delete_cards()

# ----------------------------------------------------------------------------- surface queries
dg = bpy.context.evaluated_depsgraph_get()


def bvh_of(obj):
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bm.transform(obj.matrix_world)
    t = BVHTree.FromBMesh(bm)
    return t, bm


BVH_BODY, BM_BODY = bvh_of(BODY)
BM_BODY.faces.ensure_lookup_table()
BVH_HAIR, _ = bvh_of(HAIR)
BVH_FACE, BM_FACE = bvh_of(FACE)
BM_FACE.faces.ensure_lookup_table()


def hit(bvh, origin, direction, dist=3.0):
    loc, nor, idx, d = bvh.ray_cast(Vector(origin), Vector(direction).normalized(), dist)
    if loc is None:
        raise RuntimeError("ray miss %s %s" % (tuple(origin), tuple(direction)))
    if nor.dot(Vector(direction)) > 0:
        nor = -nor
    return loc, nor.normalized(), idx


# Bone weights of body vertices, for skinning accessories like the nearest garment.
vg_names = {g.index: g.name for g in BODY.vertex_groups}
BODY_W = []
for v in BODY.data.vertices:
    BODY_W.append({vg_names[g.group]: g.weight for g in v.groups if g.weight > 0.001})
BODY_CO = [BODY.matrix_world @ v.co for v in BODY.data.vertices]


def _kd(pred):
    idx = [i for i, w in enumerate(BODY_W) if pred(w)]
    kd = KDTree(len(idx))
    for k, i in enumerate(idx):
        kd.insert(BODY_CO[i], k)
    kd.balance()
    return kd, idx


def _skirtish(w):
    return sum(x for b, x in w.items() if "Skirt" in b) > 0.05


KD_ALL = _kd(lambda w: True)
KD_NOSKIRT = _kd(lambda w: not _skirtish(w))


def weights_near(p, no_skirt=True, k=4):
    kd, idx = KD_NOSKIRT if no_skirt else KD_ALL
    acc, tot = {}, 0.0
    for co, j, d in kd.find_n(p, k):
        wt = 1.0 / max(d, 1e-4)
        for b, x in BODY_W[idx[j]].items():
            if no_skirt and "Skirt" in b:
                continue
            acc[b] = acc.get(b, 0) + x * wt
        tot += wt
    s = sum(acc.values()) or 1
    return {b: x / s for b, x in acc.items() if x / s > 0.02}


def bone_head(name):
    return ARM.matrix_world @ ARM.data.bones[name].head_local


# ----------------------------------------------------------------------------- materials
SRC_MAT = bpy.data.materials["N00_002_01_Tops_01_CLOTH_01 (Instance)"]


def img(name):
    path = os.path.join(TEX, name)
    im = bpy.data.images.load(path, check_existing=True)
    im.pack()
    return im


def mtoon(name, tex, outline=0.0012, toony=0.9, shift=-0.05, rim=None):
    m = SRC_MAT.copy()
    m.name = "V2_" + name
    e = m.vrm_addon_extension.mtoon1
    e.pbr_metallic_roughness.base_color_factor = (1, 1, 1, 1)
    e.pbr_metallic_roughness.base_color_texture.index.source = img(tex + ".png")
    x = e.extensions.vrmc_materials_mtoon
    x.shade_color_factor = (1, 1, 1)
    x.shade_multiply_texture.index.source = img(tex + "_shade.png")
    x.shading_toony_factor = toony
    x.shading_shift_factor = shift
    x.outline_width_factor = outline
    if rim:
        x.parametric_rim_color_factor = rim
        x.parametric_rim_fresnel_power_factor = 3.0
        x.parametric_rim_lift_factor = 0.1
    e.alpha_mode = "OPAQUE"
    e.double_sided = False
    return m


MAT = {
    "satin": mtoon("SatinBurgundy", "satin_burgundy", rim=(0.25, 0.05, 0.08)),
    "satin_black": mtoon("SatinBlack", "satin_black", rim=(0.18, 0.16, 0.22)),
    "satin_red": mtoon("SatinRed", "satin_red", rim=(0.3, 0.06, 0.1)),
    "rose": mtoon("Rose", "rose", outline=0.0006, rim=(0.25, 0.08, 0.12)),
    "pearl": mtoon("Pearl", "pearl", outline=0.0004, toony=0.6, rim=(0.6, 0.5, 0.55)),
    "crystal": mtoon("Crystal", "crystal", outline=0.0003, toony=0.95, rim=(0.7, 0.8, 0.95)),
    "gold": mtoon("Gold", "gold", outline=0.0004, toony=0.7, rim=(0.6, 0.45, 0.2)),
    "silver": mtoon("Silver", "silver", outline=0.0005, toony=0.7, rim=(0.6, 0.6, 0.7)),
    "enamel": mtoon("Enamel", "enamel", outline=0.0006, rim=(0.4, 0.1, 0.12)),
    "fur": mtoon("CatTail", "fur", outline=0.0015, toony=0.85, rim=(0.25, 0.18, 0.12)),
    "bandaid": mtoon("BandAid", "bandaid", outline=0.0004, toony=0.8),
}

# ----------------------------------------------------------------------------- geometry builders


class Geo:
    """Accumulates verts/faces/uvs/material slots for one output object."""

    def __init__(self):
        self.v, self.f, self.uv, self.m, self.w = [], [], [], [], []
        self.mats = []

    def mat(self, key):
        if MAT[key] not in self.mats:
            self.mats.append(MAT[key])
        return self.mats.index(MAT[key])

    def add_grid(self, rows, uvs, key, weights=None, closed_u=False, closed_v=False):
        """rows: list (along) of list (across) of Vector; uvs same shape of (u,v)."""
        mi = self.mat(key)
        rows = [list(r) for r in rows]
        uvs = [list(u) for u in uvs]
        weights = [list(w) for w in weights] if weights else None
        if closed_u:  # duplicate the first column as a UV seam (merged later by position)
            for i in range(len(rows)):
                rows[i].append(rows[i][0])
                uvs[i].append((1.0, uvs[i][0][1]))
                if weights:
                    weights[i].append(weights[i][0])
        if closed_v:
            step = uvs[1][0][1] - uvs[0][0][1]
            rows.append(rows[0])
            uvs.append([(u, uvs[-1][0][1] + step) for u, _ in uvs[0]])
            if weights:
                weights.append(weights[0])
        base = len(self.v)
        n_a, n_c = len(rows), len(rows[0])
        for i, r in enumerate(rows):
            for j, p in enumerate(r):
                self.v.append(Vector(p))
                self.w.append(weights[i][j] if weights else None)
        for i in range(n_a - 1):
            for j in range(n_c - 1):
                a, b = base + i * n_c + j, base + i * n_c + j + 1
                c, d = base + (i + 1) * n_c + j + 1, base + (i + 1) * n_c + j
                self.f.append((a, b, c, d))
                self.uv.append((uvs[i][j], uvs[i][j + 1], uvs[i + 1][j + 1], uvs[i + 1][j]))
                self.m.append(mi)

    def add_mesh(self, verts, faces, uvs, key, weight=None):
        mi = self.mat(key)
        base = len(self.v)
        for p in verts:
            self.v.append(Vector(p))
            self.w.append(weight)
        for f, u in zip(faces, uvs):
            self.f.append(tuple(base + k for k in f))
            self.uv.append(u)
            self.m.append(mi)

    def build(self, name, thickness=0.0, default_w=None, smooth=True):
        me = bpy.data.meshes.new(name)
        me.from_pydata([tuple(p) for p in self.v], [], self.f)
        uvl = me.uv_layers.new(name="UVMap")
        li = 0
        for pi, poly in enumerate(me.polygons):
            for k in range(poly.loop_total):
                uvl.data[poly.loop_start + k].uv = self.uv[pi][k]
            poly.material_index = self.m[pi]
            poly.use_smooth = smooth
        for m in self.mats:
            me.materials.append(m)
        ob = bpy.data.objects.new(name, me)
        # weights live per vertex index; merge seams only after groups are written (below)
        bpy.context.scene.collection.objects.link(ob)
        groups = {}
        for i, w in enumerate(self.w):
            w = w or default_w
            for b, x in w.items():
                if b not in groups:
                    groups[b] = ob.vertex_groups.new(name=b)
                groups[b].add([i], x, "REPLACE")
        bm = bmesh.new()
        bm.from_mesh(me)
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-6)
        bm.to_mesh(me)
        bm.free()
        if thickness:
            sm = ob.modifiers.new("solid", "SOLIDIFY")
            sm.thickness = thickness
            sm.offset = 0.0
            sm.use_rim = True
            sm.use_even_offset = True
            apply_modifiers(ob)
        bm = bmesh.new()
        bm.from_mesh(ob.data)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(ob.data)
        bm.free()
        ob.parent = ARM
        am = ob.modifiers.new("Armature", "ARMATURE")
        am.object = ARM
        log("object", name, "verts", len(ob.data.vertices), "tris", sum(len(p.vertices) - 2 for p in ob.data.polygons))
        return ob


def apply_modifiers(ob):
    d = bpy.context.evaluated_depsgraph_get()
    ev = ob.evaluated_get(d)
    me = bpy.data.meshes.new_from_object(ev, preserve_all_data_layers=True, depsgraph=d)
    old = ob.data
    ob.modifiers.clear()
    ob.data = me
    bpy.data.meshes.remove(old)


def frame(origin, normal, up_hint=Vector((0, 0, 1))):
    """Local frame: X across (her left), Y = surface normal (out), Z = up along surface."""
    y = Vector(normal).normalized()
    z = (up_hint - y * up_hint.dot(y)).normalized()
    x = z.cross(y).normalized()
    # Ensure x points to her left (+X world) when looking at the surface from outside.
    m = Matrix((x, y, z)).transposed().to_4x4()
    m.translation = origin
    return m


def ribbon_rows(centers, binormals, widths, normals, n_across=9, fold_amp=0.0, fold_k=2.5,
                fold_env=None, puff=0.0, v_unit=0.08, notch=0.0, twist=None):
    rows, uvs = [], []
    arc = 0.0
    for i, c in enumerate(centers):
        if i:
            arc += (c - centers[i - 1]).length
        b = binormals[i].normalized()
        n = normals[i].normalized()
        if twist:
            ang = twist[i]
            b, n = (b * math.cos(ang) + n * math.sin(ang)), (n * math.cos(ang) - b * math.sin(ang))
        env = fold_env[i] if fold_env else 1.0
        r, ur = [], []
        for j in range(n_across):
            u = -1 + 2 * j / (n_across - 1)
            off = fold_amp * env * math.sin(math.pi * fold_k * u + 0.7) + puff * env * (1 - u * u)
            p = c + b * (u * widths[i] * 0.5) + n * off
            r.append(p)
            ur.append((j / (n_across - 1), arc / v_unit))
        rows.append(r)
        uvs.append(ur)
    if notch:
        # Dovetail (V-cut) end: the centre of the last row is pulled back along the ribbon.
        t = (centers[-1] - centers[-2]).normalized()
        last = rows[-1]
        for j in range(n_across):
            u = -1 + 2 * j / (n_across - 1)
            last[j] = last[j] - t * notch * (1 - abs(u))
    return rows, uvs


def bow(geo, M, L, Ww, Wk, D, key, tilt=14.0, folds=0.004, kx=None, weights=None, n_len=36):
    """Two puffy loops + a wrapped knot, in local frame M (X across, Y out, Z up)."""
    kx = kx if kx is not None else Wk * 0.45
    R = M.to_3x3()
    for s in (-1, 1):
        cs, bs, ws, ns, env = [], [], [], [], []
        th0 = 0.18
        ta = math.radians(tilt) * s
        for i in range(n_len):
            th = th0 + (2 * math.pi - 2 * th0) * i / (n_len - 1)
            r = (1 - math.cos(th)) / 2
            x = s * (kx + L * r)
            y = D * 0.5 * math.sin(th) + D * 0.5
            z = 0.0
            # tilt wings up
            xr, zr = x * math.cos(ta) - z * math.sin(ta), x * math.sin(ta) + z * math.cos(ta)
            p = Vector((xr, y, zr))
            cs.append(p)
            # pinched at the knot, widest near the tip, slightly rounded at the very end
            ws.append(Wk + (Ww - Wk) * (math.sin(min(1.0, r / 0.8) * math.pi / 2) ** 1.3) * (1 - 0.08 * max(0, r - 0.8) / 0.2))
            # gathered folds strongest at the knot, fading out along the wing
            env.append(0.25 + 1.4 * (1 - r) ** 3 + 0.15 * math.sin(math.pi * r))
            bs.append(Vector((-math.sin(ta), 0, math.cos(ta))))
        for i in range(n_len):
            t = (cs[min(i + 1, n_len - 1)] - cs[max(i - 1, 0)]).normalized()
            n = t.cross(bs[i]).normalized()
            mid = Vector((s * (kx + L * 0.5), D * 0.5, 0))
            if n.dot(cs[i] - mid) < 0:
                n = -n
            ns.append(n)
        # puff the layers apart in their middles
        rows, uvs = ribbon_rows(cs, bs, ws, ns, fold_amp=folds, fold_env=env, puff=D * 0.12,
                                v_unit=Ww * 1.6)
        rows = [[M @ p for p in r] for r in rows]
        geo.add_grid(rows, uvs, key, weights=None)
    # knot band
    cs, bs, ws, ns = [], [], [], []
    n_k = 24
    for i in range(n_k):
        a = 2 * math.pi * i / n_k
        p = Vector((kx * 1.25 * math.cos(a), D * 0.5 + (D * 0.5 + 0.0035) * math.sin(a), 0))
        cs.append(p)
        bs.append(Vector((0, 0, 1)))
        ws.append(Wk * 1.15)
    for i in range(n_k):
        t = (cs[(i + 1) % n_k] - cs[i - 1]).normalized()
        n = t.cross(bs[i]).normalized()
        if n.dot(cs[i] - Vector((0, D * 0.5, 0))) < 0:
            n = -n
        ns.append(n)
    rows, uvs = ribbon_rows(cs, bs, ws, ns, fold_amp=folds * 0.6, fold_k=3.0, v_unit=Wk * 2)
    rows = [[M @ p for p in r] for r in rows]
    geo.add_grid(rows, uvs, key, closed_v=True)


def surface_path(bvh, pts_xz, out_dir, offset, start=None):
    """Project points onto the outer surface along out_dir (cast from outside inward)."""
    res = []
    for p in pts_xz:
        o = Vector(p) + out_dir * 1.0
        loc, nor, _ = hit(bvh, o, -out_dir)
        res.append((loc + nor * offset, nor))
    return res


def tail_ribbon(geo, pts, normals, w0, w1, key, notch, weights_fn, folds=0.0025, n_across=7, twist_amt=0.25):
    n = len(pts)
    bs, ws, tw = [], [], []
    for i in range(n):
        t = (pts[min(i + 1, n - 1)] - pts[max(i - 1, 0)]).normalized()
        b = normals[i].cross(t).normalized()
        bs.append(b)
        ws.append(w0 + (w1 - w0) * i / (n - 1))
        tw.append(twist_amt * math.sin(math.pi * i / (n - 1)))
    env = [0.3 + 0.7 * (i / (n - 1)) for i in range(n)]
    rows, uvs = ribbon_rows(pts, bs, ws, normals, n_across=n_across, fold_amp=folds, fold_k=1.5,
                            fold_env=env, v_unit=w0 * 1.6, notch=notch, twist=tw)
    # by row: the old comprehension read the stale loop 'i' (= n-1), so every vertex went 100% to the LAST chain bone
    # and the tails swung as rigid planks (12-15)
    wts = [[weights_fn(ri / (len(rows) - 1)) for _ in r] for ri, r in enumerate(rows)]
    geo.add_grid(rows, uvs, key, weights=wts)


def rose(geo, M, radius, key="rose", petals=17, seed=3):
    """Spiral rose: cupped petals, tight bud in the centre, outer petals open and curl back."""
    rng = np.random.default_rng(seed)
    golden = math.radians(137.5)
    for k in range(petals):
        f = (k + 1) / petals
        ang = k * golden + rng.normal(0, 0.15)
        ring = radius * 0.62 * f ** 0.8
        size = radius * (0.38 + 0.62 * f ** 0.7)
        open_ = 0.12 + 0.85 * f ** 1.7          # tilt outward (rad)
        cup = 0.6 * (1 - 0.5 * f)
        curl = 0.7 * f ** 2
        nu, nv = 9, 8
        rows, uvs = [], []
        dirv = Vector((math.cos(ang), math.sin(ang), 0))   # radial in rose plane (rose plane = local XZ? use XY then map)
        side = Vector((-math.sin(ang), math.cos(ang), 0))
        for i in range(nv):
            v = i / (nv - 1)
            width = size * 0.55 * math.sin(math.pi * (0.18 + 0.82 * v)) * (1.0 + 0.25 * v)
            # petal spine: rises along +h (rose axis), tilts outward by open_, curls at rim
            tilt = open_ + curl * v ** 2
            h = size * v
            r_out = ring + math.sin(tilt) * h * 0.9
            z = math.cos(tilt) * h * 0.7 - (0.0 if f < 0.5 else size * 0.15 * f)
            row, ur = [], []
            for j in range(nu):
                u = -1 + 2 * j / (nu - 1)
                cupoff = -cup * size * 0.25 * (1 - u * u)  # cup inward
                p = dirv * (r_out + cupoff * math.cos(tilt)) + side * (u * width) + Vector((0, 0, z - cupoff * math.sin(tilt) * 0.3))
                row.append(p)
                ur.append(((u + 1) / 2, v))
            rows.append(row)
            uvs.append(ur)
        # rose axis = local Y (out of surface): map (x, y, z_axis) -> (x, z_axis, y)
        rows = [[M @ Vector((p.x, p.z, p.y)) for p in r] for r in rows]
        geo.add_grid(rows, uvs, key)
    # centre bud
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=10, v_segments=6, radius=radius * 0.22)
    verts = [M @ Vector((v.co.x, v.co.y * 1.3 + radius * 0.25, v.co.z)) for v in bm.verts]
    faces = [[v.index for v in f.verts] for f in bm.faces]
    geo.add_mesh(verts, faces, [[(0.5, 0.2)] * len(f) for f in faces], key)
    bm.free()


def sphere(geo, c, r, key, seg=(12, 8), scale=(1, 1, 1), basis=None):
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=seg[0], v_segments=seg[1], radius=r)
    B = basis or Matrix.Identity(3)
    verts = [Vector(c) + B @ Vector((v.co.x * scale[0], v.co.y * scale[1], v.co.z * scale[2])) for v in bm.verts]
    faces = [[v.index for v in f.verts] for f in bm.faces]
    uvs = [[(0.5 + 0.5 * v.co.x / r, 0.5 + 0.5 * v.co.z / r) for v in f.verts] for f in bm.faces]
    geo.add_mesh(verts, faces, uvs, key)
    bm.free()


def crystal_drop(geo, top, length, r, key="crystal"):
    """Faceted teardrop hanging down from top, with a tiny gold cap."""
    n = 8
    verts = [Vector(top)]
    for k in range(n):
        a = 2 * math.pi * k / n
        verts.append(Vector(top) + Vector((math.cos(a) * r, math.sin(a) * r, -length * 0.35)))
    verts.append(Vector(top) + Vector((0, 0, -length)))
    faces, uvs = [], []
    for k in range(n):
        a, b = 1 + k, 1 + (k + 1) % n
        faces += [(0, b, a), (a, b, n + 1)]
        uvs += [[(0.5, 0.5)] * 3] * 2
    geo.add_mesh(verts, faces, uvs, key)
    sphere(geo, Vector(top) + Vector((0, 0, r * 0.2)), r * 0.55, "gold", seg=(8, 5))


def catenary(a, b, sag, n):
    pts = []
    for i in range(n):
        t = i / (n - 1)
        p = a.lerp(b, t)
        p = p + Vector((0, 0, -sag * 4 * t * (1 - t)))
        pts.append(p)
    return pts


def tube(geo, pts, radius_fn, key, n_around=12, fluff=None, weights_fn=None, v_unit=0.1):
    """Tube along pts with parallel-transport frames. radius_fn(t, phi) -> r."""
    n = len(pts)
    ts = [(pts[min(i + 1, n - 1)] - pts[max(i - 1, 0)]).normalized() for i in range(n)]
    ref = Vector((0, 0, 1)) if abs(ts[0].z) < 0.9 else Vector((1, 0, 0))
    nrm = (ref - ts[0] * ref.dot(ts[0])).normalized()
    rows, uvs, wts = [], [], []
    arc = 0.0
    for i in range(n):
        if i:
            arc += (pts[i] - pts[i - 1]).length
            # parallel transport
            axis = ts[i - 1].cross(ts[i])
            if axis.length > 1e-6:
                ang = ts[i - 1].angle(ts[i])
                nrm = Matrix.Rotation(ang, 3, axis.normalized()) @ nrm
        bi = ts[i].cross(nrm)
        t = i / (n - 1)
        row, ur = [], []
        for j in range(n_around):
            phi = 2 * math.pi * j / n_around
            r = radius_fn(t, phi)
            row.append(pts[i] + (nrm * math.cos(phi) + bi * math.sin(phi)) * r)
            ur.append((j / n_around, arc / v_unit))
        rows.append(row)
        uvs.append(ur)
        if weights_fn:
            wts.append([weights_fn(t)] * n_around)
    geo.add_grid(rows, uvs, key, weights=wts if weights_fn else None, closed_u=True)
    # caps: start cap fan, end point
    return rows


def catmull(points, samples):
    P = [Vector(p) for p in points]
    P = [P[0] + (P[0] - P[1])] + P + [P[-1] + (P[-1] - P[-2])]
    out = []
    segs = len(P) - 3
    for s in range(segs):
        p0, p1, p2, p3 = P[s:s + 4]
        for k in range(samples):
            t = k / samples
            t2, t3 = t * t, t * t * t
            out.append(0.5 * ((2 * p1) + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t2 + (-p0 + 3 * p1 - 3 * p2 + p3) * t3))
    out.append(P[-2])
    return out


def resample(pts, n):
    L = [0.0]
    for i in range(1, len(pts)):
        L.append(L[-1] + (pts[i] - pts[i - 1]).length)
    out = []
    for k in range(n):
        target = L[-1] * k / (n - 1)
        i = max(1, min(len(L) - 1, next((q for q in range(1, len(L)) if L[q] >= target), len(L) - 1)))
        seg = (target - L[i - 1]) / max(L[i] - L[i - 1], 1e-9)
        out.append(pts[i - 1].lerp(pts[i], seg))
    return out, L[-1]


# ----------------------------------------------------------------------------- bones + springs
NEW_BONES = []


def add_chain(prefix, pts, parent, count):
    """Bones along the polyline pts; returns names. Bone k spans fraction k/count..(k+1)/count."""
    path, _ = resample(pts, count + 1)
    bpy.context.view_layer.objects.active = ARM
    bpy.ops.object.mode_set(mode="EDIT")
    eb = ARM.data.edit_bones
    inv = ARM.matrix_world.inverted()
    names, prev = [], eb[parent]
    for k in range(count):
        nm = "%s_%02d" % (prefix, k + 1)
        b = eb.new(nm)
        b.head = inv @ path[k]
        b.tail = inv @ path[k + 1]
        b.parent = prev
        b.use_connect = k > 0
        names.append(nm)
        prev = b
    bpy.ops.object.mode_set(mode="OBJECT")
    NEW_BONES.extend(names)
    return names


def densify(pts, nrs, n):
    """Resample a surface path (points + normals) to n rows by arc length, so a long chain of bones can bend the
    ribbon smoothly (14 rows under 8 bones bent in visible kinks)."""
    L = [0.0]
    for i in range(1, len(pts)):
        L.append(L[-1] + (pts[i] - pts[i - 1]).length)
    P, N = [], []
    for k in range(n):
        target = L[-1] * k / (n - 1)
        i = max(1, next((q for q in range(1, len(L)) if L[q] >= target), len(L) - 1))
        f = (target - L[i - 1]) / max(L[i] - L[i - 1], 1e-9)
        P.append(pts[i - 1].lerp(pts[i], f))
        N.append(nrs[i - 1].lerp(nrs[i], f).normalized())
    return P, N


def chain_weights(names, root_w):
    n = len(names)

    def fn(t):
        x = t * n - 0.5
        if x <= 0:
            # first half-bone blends from the root into bone 1
            a = max(0.0, min(1.0, t * n * 2))
            w = {k: v * (1 - a) for k, v in root_w.items()}
            w[names[0]] = w.get(names[0], 0) + a
            return w
        i = min(int(x), n - 1)
        f = x - i
        if i >= n - 1:
            return {names[-1]: 1.0}
        return {names[i]: 1 - f, names[i + 1]: f}
    return fn


SB = ARM.data.vrm_addon_extension.spring_bone1
CG = {g.vrm_name: g.uuid for g in SB.collider_groups}


def add_spring(name, bones, stiff, drag, grav, radius, groups):
    s = SB.springs.add()
    s.vrm_name = name
    for b in bones:
        j = s.joints.add()
        j.node.bone_name = b
        j.stiffness = stiff
        j.drag_force = drag
        j.gravity_power = grav
        j.gravity_dir = (0, 0, -1)
        j.hit_radius = radius
    for g in groups:
        if g in CG:
            r = s.collider_groups.add()
            r.collider_group_uuid = CG[g]
    log("spring", name, len(bones), "joints, colliders", [g for g in groups if g in CG])


# ============================================================================= 1. back waist bow
def back_bow():
    zk = 1.075
    loc, nor, _ = hit(BVH_BODY, (0, 1.0, zk), (0, -1, 0))
    nor = Vector((0, nor.y, nor.z * 0.5)).normalized()
    M = frame(loc + nor * 0.004, nor)
    rigid = weights_near(loc)
    log("back bow at", tuple(round(c, 3) for c in loc), "weights", {k: round(v, 2) for k, v in rigid.items()})
    D, L, Ww, Wk = 0.036, 0.135, 0.1, 0.036
    g = Geo()
    bow(g, M, L=L, Ww=Ww, Wk=Wk, D=D, key="satin", tilt=18, folds=0.0045, n_len=44)
    # rose on the knot, pearls draped under it, crystal drops
    rose(g, M @ Matrix.Translation((0, D + 0.006, 0.004)), 0.036)
    out = M.to_3x3() @ Vector((0, 1, 0))
    pa = M @ Vector((-0.075, D * 0.9, -0.025))
    pb = M @ Vector((0.075, D * 0.9, -0.025))
    pts = catenary(pa, pb, 0.034, 15)
    for i, p in enumerate(pts):
        sphere(g, p + out * 0.004 * math.sin(math.pi * i / 14), 0.0058, "pearl", seg=(10, 6))
    for k in (3, 7, 11):
        crystal_drop(g, pts[k] + Vector((0, 0, -0.009)), 0.028 if k == 7 else 0.022, 0.0055)
    ob = g.build("V2_BackBow", thickness=0.0016, default_w=rigid)
    # two long V-cut tails, following the skirt surface, on spring chains
    root_bone = max(rigid, key=rigid.get)
    tails = Geo()
    for s in (-1, 1):
        xz = []
        for i in range(14):
            t = i / 13
            # 12-15: 27 cm tails flew out over the skirt in a twirl and hid it ("her şey boka sardı"): short tails,
            # the way real lolita bows hang
            x = s * (0.016 + 0.03 * t + 0.012 * math.sin(t * 2.2))
            z = zk - 0.02 - 0.15 * t
            xz.append(Vector((x, 0, z)))
        sp = surface_path(BVH_BODY, xz, Vector((0, 1, 0)), 0.012)
        pts = [p for p, _ in sp]
        nrs = [n for _, n in sp]
        # start tucked under the knot
        pts[0] = M @ Vector((s * 0.012, D * 0.25, -0.008))
        # 6 bones over 15 cm (4 bones made planks), mesh rows to match
        pts, nrs = densify(pts, nrs, 31)
        names = add_chain("J_Sec_%s_BowTail" % ("L" if s > 0 else "R"), pts, root_bone, 6)
        tail_ribbon(tails, pts, nrs, 0.04, 0.05, "satin", notch=0.022, weights_fn=chain_weights(names, rigid),
                    folds=0.0012, twist_amt=0.12)
        add_spring("BowTail_" + ("L" if s > 0 else "R"), names, 0.9, 0.45, 0.25, 0.012,
                   ["J_Bip_L_UpperLeg", "J_Bip_R_UpperLeg"])
    tails.build("V2_BackBowTails", thickness=0.0014)
    return loc, nor


BACK_LOC, BACK_NOR = back_bow()


# ============================================================================= 2. neck bow + choker rose
def neck_bow():
    zk = 1.392
    loc, nor, _ = hit(BVH_BODY, (0, -1.0, zk), (0, 1, 0))
    M = frame(loc + nor * 0.003, nor)
    rigid = weights_near(loc)
    log("neck bow at", tuple(round(c, 3) for c in loc), {k: round(v, 2) for k, v in rigid.items()})
    D = 0.016
    g = Geo()
    bow(g, M, L=0.034, Ww=0.03, Wk=0.016, D=D, key="satin", tilt=12, folds=0.0018)
    rose(g, M @ Matrix.Translation((0, D + 0.003, 0.001)), 0.0125, petals=13, seed=5)
    # short tails under the bow (rigid)
    for s in (-1, 1):
        pts = [M @ Vector((s * (0.004 + 0.012 * t), D * 0.35 + 0.002 * t, -0.006 - 0.042 * t)) for t in np.linspace(0, 1, 6)]
        nrs = [M.to_3x3() @ Vector((0, 1, 0))] * 6
        tail_ribbon(g, pts, nrs, 0.014, 0.017, "satin", notch=0.007, weights_fn=lambda t: rigid, folds=0.0008, n_across=5)
    # three pearl strands with crystal drops, like the painted original
    for x, n in ((-0.009, 3), (0.0, 4), (0.009, 3)):
        top = M @ Vector((x, D * 0.75, -0.008))
        for k in range(n):
            sphere(g, top + Vector((0, 0, -0.0055 * k)), 0.0026, "pearl", seg=(8, 5))
        crystal_drop(g, top + Vector((0, 0, -0.0055 * n - 0.001)), 0.012 if x == 0 else 0.009, 0.0026)
    g.build("V2_NeckBow", thickness=0.0009, default_w=rigid)
    # choker front rose (replaces the painted choker card)
    loc2, nor2, _ = hit(BVH_BODY, (0, -1.0, 1.425), (0, 1, 0))
    g2 = Geo()
    rose(g2, frame(loc2 + nor2 * 0.002, nor2) @ Matrix.Translation((0, 0.002, 0)), 0.0105, petals=11, seed=9)
    g2.build("V2_ChokerRose", default_w=weights_near(loc2))


neck_bow()


# ============================================================================= 3. chest bow (over the painted one)
def uv_to_world(mat_sub, uv):
    """World point on Body whose UV (in material containing mat_sub) equals uv."""
    me = BODY.data
    uvl = me.uv_layers.active.data
    mi = [i for i, m in enumerate(me.materials) if mat_sub in m.name]
    U = Vector((uv[0], uv[1], 0))
    for poly in me.polygons:
        if poly.material_index not in mi:
            continue
        ls = list(range(poly.loop_start, poly.loop_start + poly.loop_total))
        for k in range(1, len(ls) - 1):
            tri = (ls[0], ls[k], ls[k + 1])
            a, b, c = (Vector((uvl[l].uv.x, uvl[l].uv.y, 0)) for l in tri)
            v0, v1, v2 = b - a, c - a, U - a
            d00, d01, d11, d20, d21 = v0.dot(v0), v0.dot(v1), v1.dot(v1), v2.dot(v0), v2.dot(v1)
            den = d00 * d11 - d01 * d01
            if abs(den) < 1e-14:
                continue
            bv = (d11 * d20 - d01 * d21) / den
            bw = (d00 * d21 - d01 * d20) / den
            ba = 1 - bv - bw
            if min(ba, bv, bw) >= -1e-4:
                vs = [BODY.matrix_world @ me.vertices[me.loops[l].vertex_index].co for l in tri]
                return vs[0] * ba + vs[1] * bv + vs[2] * bw
    return None


def chest_bow():
    c = uv_to_world("Tops_01_CLOTH_02", (0.5, 0.606))
    l = uv_to_world("Tops_01_CLOTH_02", (0.449, 0.603))
    r = uv_to_world("Tops_01_CLOTH_02", (0.551, 0.603))
    if c is None or l is None or r is None:
        log("chest bow: UV lookup failed", c, l, r)
        return
    half = (r - l).length / 2
    loc, nor, _ = hit(BVH_BODY, c + Vector((0, -0.3, 0)), Vector((0, 1, 0)))
    M = frame(loc + nor * 0.002, nor)
    rigid = weights_near(loc)
    log("chest bow at", tuple(round(x, 3) for x in loc), "half-width %.3f" % half, {k: round(v, 2) for k, v in rigid.items()})
    D = 0.018
    g = Geo()
    bow(g, M, L=half * 0.95, Ww=half * 0.8, Wk=half * 0.4, D=D, key="satin", tilt=10, folds=0.002)
    rose(g, M @ Matrix.Translation((0, D + 0.003, 0.001)), half * 0.42, petals=13, seed=11)
    g.build("V2_ChestBow", thickness=0.001, default_w=rigid)


chest_bow()


# ============================================================================= 4. nape ribbon (black satin, long tails)
def nape_ribbon():
    zk = 1.408
    loc, nor, _ = hit(BVH_BODY, (0, 1.0, zk), (0, -1, 0))
    nor = Vector((0, nor.y, 0)).normalized()
    M = frame(loc + nor * 0.004, nor)
    rigid = weights_near(loc)
    log("nape ribbon at", tuple(round(c, 3) for c in loc), {k: round(v, 2) for k, v in rigid.items()})
    g = Geo()
    # small: bigger wings poked out past the neck as black boxes in the front view
    bow(g, M, L=0.022, Ww=0.017, Wk=0.009, D=0.01, key="satin_black", tilt=-12, folds=0.0008, n_len=30)
    g.build("V2_NapeBow", thickness=0.0008, default_w=rigid)
    root = max(rigid, key=rigid.get)
    t = Geo()
    for s in (-1, 1):
        xz = [Vector((s * (0.006 + 0.022 * u + 0.006 * math.sin(u * 5)), 0, zk - 0.01 - 0.15 * u)) for u in np.linspace(0, 1, 12)]
        sp = surface_path(BVH_BODY, xz, Vector((0, 1, 0)), 0.004)
        pts = [p for p, _ in sp]
        nrs = [n for _, n in sp]
        pts[0] = M @ Vector((s * 0.004, 0.003, -0.003))
        pts, nrs = densify(pts, nrs, 25)
        names = add_chain("J_Sec_%s_NapeRibbon" % ("L" if s > 0 else "R"), pts, root, 6)
        tail_ribbon(t, pts, nrs, 0.013, 0.015, "satin_black", notch=0.008, weights_fn=chain_weights(names, rigid),
                    folds=0.0002, n_across=5, twist_amt=0.25)
        add_spring("NapeRibbon_" + ("L" if s > 0 else "R"), names, 0.7, 0.4, 0.2, 0.006,
                   ["J_Bip_C_UpperChest", "J_Bip_C_Spine", "J_Bip_C_Neck"])
    t.build("V2_NapeRibbonTails", thickness=0.0007)


nape_ribbon()


# ============================================================================= 5. cat tail
def cat_tail():
    ze = 0.88
    exit_loc, exit_nor, _ = hit(BVH_BODY, (0, 1.0, ze), (0, -1, 0))
    hips = bone_head("J_Bip_C_Hips")
    base = Vector((0, exit_loc.y - 0.06, ze + 0.025))
    # out from under the bow, swinging to her left so it shows from the front, tip curled up
    ctrl = [
        base,
        exit_loc + exit_nor * 0.03,
        exit_loc + Vector((0.03, 0.12, -0.05)),
        exit_loc + Vector((0.09, 0.20, -0.15)),
        exit_loc + Vector((0.16, 0.24, -0.28)),
        exit_loc + Vector((0.22, 0.22, -0.38)),
        exit_loc + Vector((0.26, 0.17, -0.40)),
        exit_loc + Vector((0.28, 0.13, -0.35)),
        exit_loc + Vector((0.28, 0.11, -0.30)),
    ]
    pts = catmull(ctrl, 10)
    pts, length = resample(pts, 64)
    log("cat tail exit", tuple(round(c, 3) for c in exit_loc), "length %.2f m" % length)
    rng = np.random.default_rng(21)
    # fur tufts: smoothed random field over (ring, around) so the silhouette is ruffled, not ringed
    G = rng.random((64, 14))
    G = (G + np.roll(G, 1, 1) * 0.5 + np.roll(G, -1, 1) * 0.5) / 2.0
    G = (G + np.roll(G, 1, 0) * 0.6 + np.roll(G, -1, 0) * 0.6) / 2.2

    def radius(t, phi):
        r = 0.016 + 0.013 * min(1.0, t / 0.55) ** 0.8
        if t > 0.72:
            r *= max(0.0, (1 - t) / 0.28) ** 0.75
        i = min(63, int(round(t * 63)))
        j = int(round(phi / (2 * math.pi) * 14)) % 14
        fl = G[i, j] ** 3
        return max(0.0006, r * (1 + 0.28 * fl * min(1, t * 6)))

    names = add_chain("J_Sec_Tail", pts, "J_Bip_C_Hips", 8)
    hip_w = {"J_Bip_C_Hips": 1.0}
    g = Geo()
    rows = tube(g, pts, radius, "fur", n_around=14, weights_fn=chain_weights(names, hip_w), v_unit=0.12)
    # spiky tip tufts
    tip = pts[-1]
    tdir = (pts[-1] - pts[-3]).normalized()
    for k in range(5):
        a = 2 * math.pi * k / 5
        side = tdir.orthogonal().normalized()
        side = Matrix.Rotation(a, 3, tdir) @ side
        a0 = rows[-4][k * 2 % 14]
        verts = [a0, rows[-4][(k * 2 + 3) % 14], tip + tdir * 0.022 + side * 0.006]
        g.add_mesh(verts, [(0, 1, 2)], [[(0.5, 0.9), (0.6, 0.9), (0.55, 1.0)]], "fur", weight={names[-1]: 1.0})
    g.build("V2_CatTail", default_w=hip_w)
    # J_Sec_Tail_01 is left to the Unity TailLife script (sway); the spring starts at 02 so the rest follows with lag
    add_spring("CatTail", names[1:], 1.3, 0.3, 0.04, 0.02, ["J_Bip_L_UpperLeg", "J_Bip_R_UpperLeg", "J_Bip_C_Spine"])

    # red bow + gold bell tied on the tail, rigid to the bone there
    tb = 0.2
    i = int(tb * 63)
    p = pts[i]
    t = (pts[i + 1] - pts[i - 1]).normalized()
    up = Vector((0, 0, 1))
    out = (Vector((0, 1, 0)) - t * Vector((0, 1, 0)).dot(t)).normalized()
    w = chain_weights(names, hip_w)(i / 63)
    rb = Geo()
    # band around the tail
    r0 = radius(tb, 0) * 0.95 + 0.002
    ring = []
    side = t.cross(out).normalized()
    for k in range(20):
        a = 2 * math.pi * k / 20
        ring.append(p + (out * math.cos(a) + side * math.sin(a)) * r0)
    cs = ring
    bs = [t] * 20
    ns = [(c - p).normalized() for c in cs]
    rows_, uvs_ = ribbon_rows(cs, bs, [0.012] * 20, ns, n_across=5, v_unit=0.02)
    rb.add_grid(rows_, uvs_, "satin_red", closed_v=True)
    M = Matrix((side, out, (side.cross(out)).normalized())).transposed().to_4x4()
    M = Matrix((side, out, -t)).transposed().to_4x4()
    M.translation = p + out * (r0 + 0.002)
    bow(rb, M, L=0.028, Ww=0.02, Wk=0.01, D=0.011, key="satin_red", tilt=18, folds=0.0012, n_len=28)
    for s in (-1, 1):
        tp = [M @ Vector((s * (0.003 + 0.01 * u), 0.004, -0.004 - 0.03 * u)) for u in np.linspace(0, 1, 6)]
        tail_ribbon(rb, tp, [M.to_3x3() @ Vector((0, 1, 0))] * 6, 0.009, 0.011, "satin_red", notch=0.005,
                    weights_fn=lambda _t: w, folds=0.0005, n_across=5)
    bell_c = M @ Vector((0, 0.012, -0.016))
    sphere(rb, bell_c, 0.0085, "gold", seg=(14, 9))
    # slit + clapper ball under the bell
    sphere(rb, bell_c + (M.to_3x3() @ Vector((0, 0.0075, -0.003))), 0.0022, "silver", seg=(8, 5))
    sphere(rb, bell_c + Vector((0, 0, 0.0085)), 0.0022, "gold", seg=(8, 5))  # loop on top
    rb.build("V2_TailBow", thickness=0.0008, default_w=w)


# cat_tail()  # Eray 12-15: no tail ("siktir et kuyruğu"); kept for reference, not built


# ============================================================================= 6. fishbone hair clip
def hair_clip():
    head = bone_head("J_Bip_C_Head")
    target = head + Vector((0.0, 0.0, 0.11))
    origin = target + Vector((0.4, -0.12, 0.04))
    loc, nor, _ = hit(BVH_HAIR, origin, target - origin)
    log("hair clip at", tuple(round(c, 3) for c in loc))
    # spine runs front-down along the side of the head
    d = Vector((0.0, -1.0, -0.55))
    d = (d - nor * d.dot(nor)).normalized()
    side = nor.cross(d).normalized()
    base = loc + nor * 0.004
    hw = {"J_Bip_C_Head": 1.0}
    g = Geo()
    Lf = 0.046

    def P(a, b, h=0.0):
        return base + d * a + side * b + nor * h

    rod = lambda r: (lambda t, phi: r)
    tube(g, [P(-Lf * 0.5 + Lf * k / 11, 0, 0.0005 * math.sin(k)) for k in range(12)], rod(0.0013), "silver", n_around=6)
    for k in range(4):
        a = -Lf * 0.28 + k * Lf * 0.17
        ln = 0.0085 - k * 0.0012
        for s in (-1, 1):
            tube(g, [P(a, 0), P(a - 0.003, s * ln * 0.6, 0.0004), P(a - 0.006, s * ln, 0.0)], rod(0.0009), "silver", n_around=5)
    # head (front end) and tail fin (back end)
    B = Matrix((d, side, nor)).transposed()  # local x = along spine, y = across, z = out of hair
    sphere(g, P(Lf * 0.5 + 0.0045, 0, 0.0004), 0.0056, "silver", seg=(12, 7), scale=(1.15, 0.8, 0.4), basis=B)
    sphere(g, P(Lf * 0.5 + 0.0062, 0.0021, 0.0021), 0.0011, "enamel", seg=(6, 4))  # little red eye
    for s in (-1, 1):
        tube(g, [P(-Lf * 0.5, 0), P(-Lf * 0.5 - 0.009, s * 0.0065, 0)], rod(0.0011), "silver", n_around=5)
    # crimson enamel snap clip underneath, crossing the fish
    e = (d * math.cos(0.5) + side * math.sin(0.5)).normalized()
    tube(g, [base - nor * 0.0015 + e * (0.026 * (k / 8 - 0.5)) for k in range(9)],
         lambda t, phi: 0.0024 * (0.6 + 0.4 * math.sin(math.pi * t)), "enamel", n_around=8)
    g.build("V2_HairClip", default_w=hw)


hair_clip()


# ============================================================================= 7. band-aid on her left knee
def band_aid():
    knee = bone_head("J_Bip_L_LowerLeg")
    ang = math.radians(-22)
    pts, rows = [], []
    nu, nv = 9, 4
    W, H = 0.05, 0.018
    for i in range(nv):
        row = []
        for j in range(nu):
            a = (j / (nu - 1) - 0.5) * W
            b = (i / (nv - 1) - 0.5) * H
            x = knee.x + a * math.cos(ang) - b * math.sin(ang)
            z = knee.z - 0.035 + a * math.sin(ang) + b * math.cos(ang)
            loc, nor, _ = hit(BVH_BODY, (x, -1.0, z), (0, 1, 0))
            row.append(loc + nor * 0.0012)
        rows.append(row)
    uvs = [[(j / (nu - 1), i / (nv - 1)) for j in range(nu)] for i in range(nv)]
    wts = [[weights_near(p, k=3) for p in r] for r in rows]
    g = Geo()
    g.add_grid(rows, uvs, "bandaid", weights=wts)
    g.build("V2_BandAid", thickness=0.0006)
    log("band-aid at", tuple(round(c, 3) for c in rows[1][4]))


band_aid()


# ============================================================================= 8. scar through her left eyebrow
# A healed cut across the outer third of the brow: a slit in the brow + a pale line on the skin above and below.
def face_uv(pt_world, mat_sub):
    """UV on the Face mesh under pt (seen from the front), on the first layer whose material contains mat_sub."""
    o = Vector(pt_world) + Vector((0, -0.3, 0))
    d = Vector((0, 1, 0))
    uvl = BM_FACE.loops.layers.uv.active
    for _ in range(6):
        loc, nor, idx, dist = BVH_FACE.ray_cast(o, d, 1.0)
        if loc is None:
            return None, None
        f = BM_FACE.faces[idx]
        mat = FACE.data.materials[f.material_index].name
        if mat_sub in mat:
            ls = f.loops
            for k in range(1, len(ls) - 1):
                a, b, c = ls[0].vert.co, ls[k].vert.co, ls[k + 1].vert.co
                v0, v1, v2 = b - a, c - a, loc - a
                d00, d01, d11, d20, d21 = v0.dot(v0), v0.dot(v1), v1.dot(v1), v2.dot(v0), v2.dot(v1)
                den = d00 * d11 - d01 * d01
                if abs(den) < 1e-14:
                    continue
                bv = (d11 * d20 - d01 * d21) / den
                bw = (d00 * d21 - d01 * d20) / den
                ba = 1 - bv - bw
                if min(ba, bv, bw) >= -1e-3:
                    return ls[0][uvl].uv * ba + ls[k][uvl].uv * bv + ls[k + 1][uvl].uv * bw, mat
        o = loc + d * 1e-4
    return None, None


def _pixels(im):
    w, h = im.size
    px = np.empty(w * h * 4, np.float32)
    im.pixels.foreach_get(px)
    return px.reshape(h, w, 4), w, h


def _seg_dist(P, A, B):
    AB = B - A
    t = np.clip(((P - A) @ AB) / max(AB @ AB, 1e-9), 0, 1)
    return np.linalg.norm(P - (A + t[..., None] * AB), axis=-1), t


def paint_scar():
    # brow verts on her left (+X)
    me = FACE.data
    brow_mi = [i for i, m in enumerate(me.materials) if "FaceBrow" in m.name]
    pts = [FACE.matrix_world @ me.vertices[v].co for p in me.polygons if p.material_index in brow_mi for v in p.vertices]
    pts = [p for p in pts if p.x > 0.004]
    if not pts:
        log("scar: no brow verts")
        return
    xmin, xmax = min(p.x for p in pts), max(p.x for p in pts)
    xc = xmin + 0.70 * (xmax - xmin)
    near = [p for p in pts if abs(p.x - xc) < 0.004]
    zc = sum(p.z for p in near) / len(near)
    top = Vector((xc + 0.0025, 0, zc + 0.012))
    bot = Vector((xc - 0.0030, 0, zc - 0.014))
    samples = [top.lerp(bot, k / 24) for k in range(25)]
    skin = [face_uv(p, "Face_00_SKIN") for p in samples]
    brow = [face_uv(p, "FaceBrow") for p in samples]
    skin_uv = [u for u, m in skin if u is not None]
    brow_uv = [u for u, m in brow if u is not None]
    log("scar brow x[%.3f,%.3f] cross at (%.3f, %.3f)" % (xmin, xmax, xc, zc), "skin samples", len(skin_uv), "brow samples", len(brow_uv))
    if len(skin_uv) < 6:
        log("scar: skin UV lookup failed, skipped")
        return
    skin_mat = next(m for u, m in skin if u is not None)
    x = bpy.data.materials[skin_mat].vrm_addon_extension.mtoon1
    targets = [(x.pbr_metallic_roughness.base_color_texture.index.source, (0.98, 0.86, 0.84), (0.78, 0.50, 0.52)),
               (x.extensions.vrmc_materials_mtoon.shade_multiply_texture.index.source, (0.92, 0.74, 0.74), (0.66, 0.38, 0.42))]
    done = set()
    for im, core, rim in targets:
        if im is None or im.name in done:
            continue
        done.add(im.name)
        px, w, h = _pixels(im)
        ys, xs = np.mgrid[0:h, 0:w]
        P = np.stack([xs, ys], -1).astype(np.float32)
        poly = [np.array((u.x * w, u.y * h)) for u in skin_uv]
        n = len(poly)
        best = np.full((h, w), 1e9, np.float32)
        tpos = np.zeros((h, w), np.float32)
        for i in range(n - 1):
            dd, t = _seg_dist(P, poly[i], poly[i + 1])
            m = dd < best
            best[m] = dd[m]
            tpos[m] = (i + t[m]) / (n - 1)
        # clip before the root: sin(pi * 1.0000001) < 0 gives NaN, which turned half the face black
        taper = np.sqrt(np.clip(np.sin(np.pi * np.clip(tpos, 0, 1)), 0, 1))
        width = 2.2 * taper + 0.4
        near = best < 8.0
        core_a = np.where(near, np.clip(1 - best / width, 0, 1) * 0.95, 0)
        rim_a = np.where(near, np.clip(1 - np.abs(best - width * 1.35) / 1.2, 0, 1) * 0.55 * taper, 0)
        core_a, rim_a = np.nan_to_num(core_a), np.nan_to_num(rim_a)
        for c, al in ((rim, rim_a), (core, core_a)):
            for ch in range(3):
                px[..., ch] = px[..., ch] * (1 - al) + c[ch] * al
        changed = int((np.abs(px - _pixels(im)[0]).sum(-1) > 1e-3).sum())
        if not np.isfinite(px).all() or changed > 4000:
            raise RuntimeError("scar paint touched %d px (NaN=%s); refusing to write" % (changed, not np.isfinite(px).all()))
        im.pixels.foreach_set(px.ravel())
        im.update()
        im.pack()
        log("scar painted on", im.name, "px changed", changed, "from", poly[0].round(1), "to", poly[-1].round(1))
    if len(brow_uv) >= 2:
        bmat = next(m for u, m in brow if u is not None)
        bim = bpy.data.materials[bmat].vrm_addon_extension.mtoon1.pbr_metallic_roughness.base_color_texture.index.source
        px, w, h = _pixels(bim)
        ys, xs = np.mgrid[0:h, 0:w]
        P = np.stack([xs, ys], -1).astype(np.float32)
        A = np.array((brow_uv[0].x * w, brow_uv[0].y * h))
        B = np.array((brow_uv[-1].x * w, brow_uv[-1].y * h))
        AB = (B - A) / max(np.linalg.norm(B - A), 1e-6)
        A, B = A - AB * 12, B + AB * 12   # run the slit fully through the brow stroke
        dd, _ = _seg_dist(P, A, B)
        cut = np.clip((dd - 2.0) / 1.5, 0, 1)   # ~4 px clean gap, soft edge
        px[..., 3] *= cut
        bim.pixels.foreach_set(px.ravel())
        bim.update()
        bim.pack()
        log("brow slit on", bim.name, A.round(1), B.round(1))


paint_scar()

if INK:
    import ink_lucy
    ink_lucy.run(globals())

# ----------------------------------------------------------------------------- ARKit face keys
# The 52 ARKit blendshape names (perfect-sync), added on top of the VRoid Fcl_* keys so a face layer can drive
# fine, asymmetric expressions. Left/Right are HER left/right (+X / -X), like VRoid's _L/_R.
# Every delta is a function of the rest position (or of an existing Fcl delta), so split/duplicate seam vertices
# get the same offset and nothing tears. At value 0 a key changes nothing; the Fcl keys are left untouched.
ARKIT_NAMES = [
    "eyeBlinkLeft", "eyeLookDownLeft", "eyeLookInLeft", "eyeLookOutLeft", "eyeLookUpLeft", "eyeSquintLeft",
    "eyeWideLeft", "eyeBlinkRight", "eyeLookDownRight", "eyeLookInRight", "eyeLookOutRight", "eyeLookUpRight",
    "eyeSquintRight", "eyeWideRight", "jawForward", "jawLeft", "jawRight", "jawOpen", "mouthClose", "mouthFunnel",
    "mouthPucker", "mouthLeft", "mouthRight", "mouthSmileLeft", "mouthSmileRight", "mouthFrownLeft",
    "mouthFrownRight", "mouthDimpleLeft", "mouthDimpleRight", "mouthStretchLeft", "mouthStretchRight",
    "mouthRollLower", "mouthRollUpper", "mouthShrugLower", "mouthShrugUpper", "mouthPressLeft", "mouthPressRight",
    "mouthLowerDownLeft", "mouthLowerDownRight", "mouthUpperUpLeft", "mouthUpperUpRight", "browDownLeft",
    "browDownRight", "browInnerUp", "browOuterUpLeft", "browOuterUpRight", "cheekPuff", "cheekSquintLeft",
    "cheekSquintRight", "noseSneerLeft", "noseSneerRight", "tongueOut",
]


def add_arkit_keys():
    me = FACE.data
    kb = me.shape_keys.key_blocks
    basis_kb = me.shape_keys.reference_key
    n = len(me.vertices)
    B = np.empty(n * 3, np.float32)
    basis_kb.data.foreach_get("co", B)
    B = B.reshape(n, 3).astype(np.float64)
    X, Y, Z = B[:, 0], B[:, 1], B[:, 2]

    def fcl(name):
        k = kb.get(name)
        if k is None:
            log("arkit: missing source", name)
            return np.zeros((n, 3))
        a = np.empty(n * 3, np.float32)
        k.data.foreach_get("co", a)
        return a.reshape(n, 3) - B

    def sstep(e0, e1, v):
        t = np.clip((v - e0) / (e1 - e0), 0.0, 1.0)
        return t * t * (3 - 2 * t)

    def blob(c, r):
        """Smooth ellipsoid falloff: 1 at c, 0 at the ellipsoid surface (C1 at the edge)."""
        d2 = ((X - c[0]) / r[0]) ** 2 + ((Y - c[1]) / r[1]) ** 2 + ((Z - c[2]) / r[2]) ** 2
        return np.clip(1 - d2, 0, 1) ** 2

    SIDE_W = 0.003   # 6 mm blend across the midline
    sideL = sstep(-SIDE_W, SIDE_W, X)[:, None]
    sideR = 1 - sideL
    sides = {"Left": sideL, "Right": sideR}
    sgn = {"Left": 1.0, "Right": -1.0}   # her left is +X

    # face landmarks (rest pose, measured on the VRoid head; mouth slit x +-0.012, z 1.4745)
    skin = np.zeros(n, bool)
    mat_of = np.zeros(n, int)
    for p in me.polygons:
        for v in p.vertices:
            mat_of[v] = p.material_index
    mats = [m.name if m else "" for m in me.materials]
    for v in range(n):
        skin[v] = "_SKIN" in mats[mat_of[v]]
    mouth_c = np.array((0.0, -0.0747, 1.4745))
    mouth_hw = 0.012

    D = {}
    A = fcl("Fcl_MTH_A")
    dzA = A[:, 2]
    up_w = np.clip(dzA / max(dzA.max(), 1e-6), 0, 1)[:, None]          # upper lip / upper teeth (move up in A)
    lo_w = np.clip(-dzA / max(-dzA.min(), 1e-6), 0, 1)[:, None]        # lower lip / jaw part (move down in A)
    near_mouth = blob(mouth_c, (0.026, 0.05, 0.016))[:, None]

    # --- eyes
    close = fcl("Fcl_EYE_Close")        # Close_L also bends the mouth in this model, so split the clean both-eyes key
    joy = fcl("Fcl_EYE_Joy")
    spread = fcl("Fcl_EYE_Spread")
    for s in ("Left", "Right"):
        D["eyeBlink" + s] = close * sides[s]
        D["eyeSquint" + s] = 0.4 * joy * sides[s]
        D["eyeWide" + s] = spread * sides[s]

    # eye look: rotate iris + highlight about the eye bone, like the VRM bone look-at does
    ext = ARM.data.vrm_addon_extension.vrm1.look_at
    ang = {"Out": ext.range_map_horizontal_outer.output_scale, "In": ext.range_map_horizontal_inner.output_scale,
           "Up": ext.range_map_vertical_up.output_scale, "Down": ext.range_map_vertical_down.output_scale}
    for k in ang:
        if not 3.0 < ang[k] < 30.0:
            ang[k] = 12.0
    # her iris nearly fills the eye white (3.7 of 4.3 cm tall), so a full ARKit look uses ~60% of the bone range
    # sideways and ~50% up/down; more pushes the iris under the lids
    ang = {"Out": ang["Out"] * 0.6, "In": ang["In"] * 0.6, "Up": ang["Up"] * 0.5, "Down": ang["Down"] * 0.5}
    eye_mats = {i for i, m in enumerate(mats) if "EyeIris" in m or "EyeHighlight" in m}
    inv = FACE.matrix_world.inverted()
    for s, bn in (("Left", "J_Adj_L_FaceEye"), ("Right", "J_Adj_R_FaceEye")):
        grp = FACE.vertex_groups.get(bn)
        w = np.zeros(n)
        if grp is not None:
            gi = grp.index
            for v in me.vertices:
                if mat_of[v.index] in eye_mats:
                    for g in v.groups:
                        if g.group == gi:
                            w[v.index] = g.weight
        piv = np.array(inv @ (ARM.matrix_world @ ARM.data.bones[bn].head_local))
        rel = B - piv
        for d, axis, a in (("Out", "Z", sgn[s] * ang["Out"]), ("In", "Z", -sgn[s] * ang["In"]),
                           ("Up", "X", -ang["Up"]), ("Down", "X", ang["Down"])):
            R = np.array(Matrix.Rotation(math.radians(a), 3, axis))
            D["eyeLook%s%s" % (d, s)] = (rel @ R.T - rel) * w[:, None]
        log("arkit eye", s, "verts", int((w > 0).sum()), "angles", {k: round(v, 1) for k, v in ang.items()})

    # --- jaw
    D["jawOpen"] = A
    D["jawForward"] = lo_w * np.array((0, -0.004, 0))
    D["jawLeft"] = lo_w * np.array((0.004, 0, 0))
    D["jawRight"] = lo_w * np.array((-0.004, 0, 0))
    # mouthClose is only meaningful on top of jawOpen (ARKit keeps it <= jawOpen): it cancels the lip opening
    ell = np.sqrt((X / 0.03) ** 2 + ((Y - mouth_c[1]) / 0.06) ** 2 + ((Z - mouth_c[2]) / 0.022) ** 2)
    D["mouthClose"] = -A * (1 - sstep(0.8, 1.3, ell))[:, None]

    # --- mouth shapes from VRoid sources
    D["mouthFunnel"] = fcl("Fcl_MTH_U")
    D["mouthPucker"] = fcl("Fcl_MTH_Small") + near_mouth * np.array((0, -0.0025, 0))
    fun, angry, large, mclose = fcl("Fcl_MTH_Fun"), fcl("Fcl_MTH_Angry"), fcl("Fcl_MTH_Large"), fcl("Fcl_MTH_Close")
    for s in ("Left", "Right"):
        m = sides[s]
        D["mouthSmile" + s] = fun * m
        D["mouthFrown" + s] = angry * m
        D["mouthStretch" + s] = large * m + blob(mouth_c + (sgn[s] * mouth_hw, 0, 0), (0.012, 0.05, 0.01))[:, None] * np.array((0, 0, -0.0012))
        D["mouthPress" + s] = mclose * m + blob(mouth_c + (sgn[s] * 0.006, 0, 0), (0.012, 0.05, 0.006))[:, None] * np.array((0, 0.0006, 0))
        corner = blob(mouth_c + (sgn[s] * mouth_hw, 0.002, 0), (0.009, 0.05, 0.008))[:, None]
        D["mouthDimple" + s] = corner * np.array((sgn[s] * 0.0012, 0.0025, 0))
        lipband = (blob(mouth_c + (sgn[s] * 0.007, 0, 0), (0.013, 0.05, 0.012)) * sstep(-sgn[s] * 0.008, sgn[s] * 0.006, X))[:, None]
        D["mouthUpperUp" + s] = up_w * lipband * np.array((0, 0, 0.003))
        D["mouthLowerDown" + s] = lo_w * lipband * np.array((0, 0, -0.003))
    mshift = blob(mouth_c, (0.03, 0.05, 0.016))[:, None]
    D["mouthLeft"] = mshift * np.array((0.005, 0, 0))
    D["mouthRight"] = mshift * np.array((-0.005, 0, 0))
    roll = blob(mouth_c, (0.016, 0.05, 0.006))[:, None]
    D["mouthRollUpper"] = roll * up_w * np.array((0, 0.0015, -0.0008))
    D["mouthRollLower"] = roll * lo_w * np.array((0, 0.0015, 0.0008))
    D["mouthShrugUpper"] = blob(mouth_c + (0, 0, 0.002), (0.022, 0.05, 0.012))[:, None] * np.array((0, -0.0008, 0.0012))
    chin = blob(mouth_c + (0, 0, -0.012), (0.024, 0.05, 0.02))[:, None]
    D["mouthShrugLower"] = chin * np.array((0, -0.0015, 0.0025))

    # --- brows
    bangry, bsor, bsur = fcl("Fcl_BRW_Angry"), fcl("Fcl_BRW_Sorrow"), fcl("Fcl_BRW_Surprised")
    inner = sstep(0.055, 0.02, np.abs(X))[:, None]
    outer = sstep(0.028, 0.045, np.abs(X))[:, None]
    D["browInnerUp"] = bsor * inner
    for s in ("Left", "Right"):
        D["browDown" + s] = bangry * sides[s]
        D["browOuterUp" + s] = bsur * outer * sides[s]

    # --- cheeks / nose (procedural, outward = away from the head's vertical axis)
    out_dir = np.stack([X, Y + 0.005, np.zeros(n)], 1)
    out_dir /= np.maximum(np.linalg.norm(out_dir, axis=1, keepdims=True), 1e-6)
    puff = blob((0.03, -0.065, 1.478), (0.024, 0.04, 0.022)) + blob((-0.03, -0.065, 1.478), (0.024, 0.04, 0.022))
    D["cheekPuff"] = np.clip(puff, 0, 1)[:, None] * out_dir * 0.0055
    for s in ("Left", "Right"):
        cs = blob((sgn[s] * 0.04, -0.06, 1.494), (0.02, 0.04, 0.014))[:, None] * (1 - sstep(1.503, 1.509, Z))[:, None]
        D["cheekSquint" + s] = cs * np.array((0, -0.0008, 0.003))
        ns = blob((sgn[s] * 0.006, -0.088, 1.497), (0.011, 0.04, 0.01))[:, None]
        D["noseSneer" + s] = ns * np.array((sgn[s] * 0.0005, 0, 0.002))

    # --- tongue: the mouth-interior parts that are neither teeth (Fcl_HA_Hide) nor the cavity
    tongue = np.zeros(n)
    hide = np.linalg.norm(fcl("Fcl_HA_Hide"), axis=1) > 1e-5
    bmf = bmesh.new()
    bmf.from_mesh(me)
    bmf.verts.ensure_lookup_table()
    seen, comps = set(), []
    for v0 in bmf.verts:
        if v0.index in seen or "FaceMouth" not in mats[mat_of[v0.index]]:
            continue
        st, comp = [v0], []
        seen.add(v0.index)
        while st:
            c = st.pop()
            comp.append(c.index)
            for e in c.link_edges:
                o = e.other_vert(c)
                if o.index not in seen:
                    seen.add(o.index)
                    st.append(o)
        comps.append(comp)
    bmf.free()
    cand = [c for c in comps if not hide[c].any()]
    cand.sort(key=len)
    tongue_parts = cand[:-1] if len(cand) > 1 else []   # the biggest non-teeth part is the mouth cavity
    for c in tongue_parts:
        tongue[c] = 1.0
    if tongue.any():
        ty = Y[tongue > 0]
        tip = sstep(ty.max(), ty.min(), Y) * tongue   # 0 at the back, 1 at the tip
        D["tongueOut"] = tip[:, None] * np.array((0, -0.011, -0.003))
    else:
        D["tongueOut"] = np.zeros((n, 3))
    log("arkit tongue parts", [len(c) for c in tongue_parts], "of", [len(c) for c in comps])

    made = []
    for name in ARKIT_NAMES:
        d = D.get(name)
        if d is None:
            d = np.zeros((n, 3))
        d = np.nan_to_num(np.asarray(d, np.float64))
        if name in kb:
            FACE.shape_key_remove(kb[name])
        k = FACE.shape_key_add(name=name, from_mix=False)
        k.relative_key = basis_kb
        k.value = 0.0
        k.slider_min, k.slider_max = 0.0, 1.0
        k.data.foreach_set("co", (B + d).astype(np.float32).ravel())
        mx = float(np.linalg.norm(d, axis=1).max())
        made.append((name, round(mx * 1000, 2)))
    me.update()
    log("arkit keys", len(made), "max mm", made)


add_arkit_keys()

# ----------------------------------------------------------------------------- export
bpy.context.view_layer.update()
os.makedirs(os.path.dirname(OUT), exist_ok=True)
res = bpy.ops.export_scene.vrm(filepath=OUT, ignore_warning=True)
log("export", res, OUT)
with open(os.path.splitext(OUT)[0] + "_build.log", "w", encoding="utf-8") as fh:
    fh.write("\n".join(LOG) + "\n")
