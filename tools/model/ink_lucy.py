"""Lucy v2 "ink" variant: tattoos painted into her skin texture + small 3D piercings.

Called from build_lucy_v2.py (argv[3] == "ink") with that script's globals.
Tattoos (line art, dark ink, a crimson accent):
  - lace garter band around her left thigh just under the skirt hem, small bow + a heart charm (peeks when she moves)
  - thorn vine with leaves and a rosebud along her right collarbone
  - three tiny cat paw prints climbing the outer side of her right ankle
Piercings: two silver helix hoops + a red stud on her left ear, a small silver ring on her left cat ear.
Frame: Z up, she faces -Y, her left is +X.
"""
import math

import numpy as np
from mathutils import Vector
from mathutils.kdtree import KDTree

INK = (0.09, 0.06, 0.09)
RED = (0.55, 0.06, 0.14)


def run(G):
    BODY, HAIR, FACE = G["BODY"], G["HAIR"], G["FACE"]
    BVH_BODY, BM_BODY, BVH_HAIR = G["BVH_BODY"], G["BM_BODY"], G["BVH_HAIR"]
    log, bone_head, _pixels = G["log"], G["bone_head"], G["_pixels"]
    uvl = BM_BODY.loops.layers.uv.active
    mats = [m.name for m in BODY.data.materials]

    # ------------------------------------------------------------------ surface -> UV
    def uv_at(origin, direction):
        """First Body hit along the ray -> (uv, material name) or (None, None)."""
        loc, nor, idx, d = BVH_BODY.ray_cast(Vector(origin), Vector(direction).normalized(), 2.0)
        if loc is None:
            return None, None
        f = BM_BODY.faces[idx]
        ls = f.loops
        for k in range(1, len(ls) - 1):
            a, b, c = ls[0].vert.co, ls[k].vert.co, ls[k + 1].vert.co
            v0, v1, v2 = b - a, c - a, loc - a
            d00, d01, d11, d20, d21 = v0.dot(v0), v0.dot(v1), v1.dot(v1), v2.dot(v0), v2.dot(v1)
            den = d00 * d11 - d01 * d01
            if abs(den) < 1e-16:
                continue
            bv = (d11 * d20 - d01 * d21) / den
            bw = (d00 * d21 - d01 * d20) / den
            ba = 1 - bv - bw
            if min(ba, bv, bw) >= -1e-3:
                return ls[0][uvl].uv * ba + ls[k][uvl].uv * bv + ls[k + 1][uvl].uv * bw, mats[f.material_index]
        return None, None

    strokes = []   # ("seg", uvA, uvB, width_px, color, alpha) | ("disc", uv, radius_px, color, alpha)

    def polyline(rays, width=2.0, color=INK, alpha=0.9):
        """rays: list of (origin, direction). Consecutive skin hits become segments."""
        prev = None
        for o, d in rays:
            uv, m = uv_at(o, d)
            ok = uv is not None and "Body_00_SKIN" in m
            if ok and prev is not None:
                strokes.append(("seg", prev, uv, width, color, alpha))
            prev = uv if ok else None

    def disc(o, d, r_px, color=INK, alpha=0.9):
        uv, m = uv_at(o, d)
        if uv is not None and "Body_00_SKIN" in m:
            strokes.append(("disc", uv, r_px, color, alpha))

    # ------------------------------------------------------------------ 1. garter lace on the left thigh
    top = bone_head("J_Bip_L_UpperLeg")
    knee = bone_head("J_Bip_L_LowerLeg")
    axis = (knee - top).normalized()
    z_band = 0.645   # top edge of the band; hem is ~0.67-0.70

    def axis_at(z):
        t = (top.z - z) / (top.z - knee.z)
        return top.lerp(knee, t)

    def thigh_ray(s_m, h_m, r_est=0.075):
        """s_m: metres along the circumference from the outer side (+X) toward the front; h_m: metres below z_band."""
        th = s_m / r_est
        c = axis_at(z_band - h_m)
        out = Vector((math.cos(th), -math.sin(th), 0))
        return (c, out)

    circ = 2 * math.pi * 0.075
    n = 260
    # bottom border (double line) and scalloped top edge
    polyline([thigh_ray(circ * i / n, 0.017) for i in range(n + 1)], width=2.2)
    polyline([thigh_ray(circ * i / n, 0.0195) for i in range(n + 1)], width=1.2)
    scallops = 34
    polyline([thigh_ray(circ * i / (n * 2), 0.002 + 0.0045 * abs(math.sin(math.pi * scallops * i / (n * 2))))
              for i in range(n * 2 + 1)], width=2.0)
    # lace: a little ring in every scallop, tick marks between, dotted mid line
    for k in range(scallops):
        s0 = circ * (k + 0.5) / scallops
        ring = [thigh_ray(s0 + 0.0016 * math.cos(a), 0.0085 + 0.0016 * math.sin(a))
                for a in np.linspace(0, 2 * math.pi, 13)]
        polyline(ring, width=1.3)
        s1 = circ * k / scallops
        polyline([thigh_ray(s1, 0.006), thigh_ray(s1, 0.016)], width=1.0)
        for j in range(3):
            o, d = thigh_ray(s1 + circ / scallops * (j + 1) / 4, 0.0135)
            disc(o, d, 1.1)
    # bow on the outer side below the band, two tails, a heart charm on a short chain
    def bow_ray(x, y):   # local mm: x along circumference, y down from the band bottom (drawn 1.5x)
        return thigh_ray(x * 1.5 / 1000.0, 0.017 + y * 1.5 / 1000.0)
    for s in (-1, 1):
        loop = [bow_ray(s * (9 * (1 - math.cos(a)) / 2), 4 * math.sin(a) + 1.5)
                for a in np.linspace(0.15, 2 * math.pi - 0.15, 24)]
        polyline(loop, width=1.8)
        polyline([bow_ray(s * 1.5, 3.5), bow_ray(s * 4.5, 10), bow_ray(s * 6.5, 15)], width=1.8)
        polyline([bow_ray(s * 4.0, 3.5), bow_ray(s * 7.0, 9), bow_ray(s * 9.0, 13.5)], width=1.4)
    polyline([bow_ray(2.0 * math.cos(a), 1.5 + 2.0 * math.sin(a)) for a in np.linspace(0, 2 * math.pi, 13)], width=1.8)
    for j in range(5):
        o, d = bow_ray(0, 5.5 + j * 2.2)
        disc(o, d, 0.9)
    # heart (crimson fill, ink outline)
    hy = 19.0
    heart = [(16 * math.sin(t) ** 3 / 5.0, -(13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)) / 5.0)
             for t in np.linspace(0, 2 * math.pi, 40)]
    for fx in np.linspace(-2.6, 2.6, 9):
        for fy in np.linspace(-2.4, 3.0, 9):
            if (fx * fx + (fy - 0.4) ** 2 < 7.2 and abs(fx) < 3.2 - max(0, fy) * 0.9):
                o, d = bow_ray(fx, hy + fy)
                disc(o, d, 2.2, RED, 0.85)
    polyline([bow_ray(x, hy + y) for x, y in heart], width=1.6)
    log("ink garter: band top z=%.3f, %d strokes so far" % (z_band, len(strokes)))

    # ------------------------------------------------------------------ 2. thorn vine on the right collarbone
    pts = []
    for i in range(60):
        u = i / 59
        x = -(0.058 + 0.07 * u)
        z = 1.381 - 0.006 * u + 0.003 * math.sin(u * math.pi * 3.0)
        pts.append((x, z))
    front = Vector((0, 1, 0))
    vine = [(Vector((x, -1.0, z)), front) for x, z in pts]
    polyline(vine, width=2.0)
    for i in range(4, 56, 6):
        x, z = pts[i]
        x2, z2 = pts[i + 1]
        tx, tz = x2 - x, z2 - z
        L = math.hypot(tx, tz)
        nx, nz = -tz / L, tx / L
        sgn = 1 if (i // 6) % 2 else -1
        tip = (x + nx * sgn * 0.0028 + tx / L * 0.0012, z + nz * sgn * 0.0028 + tz / L * 0.0012)
        polyline([(Vector((x - tx / L * 0.0011, -1, z - tz / L * 0.0011)), front),
                  (Vector((tip[0], -1, tip[1])), front),
                  (Vector((x + tx / L * 0.0011, -1, z + tz / L * 0.0011)), front)], width=1.5)
    for i, sgn in ((14, 1), (33, -1), (47, 1)):   # leaves
        x, z = pts[i]
        leaf = []
        for a in np.linspace(0, math.pi, 9):
            leaf.append((x + 0.0025 * math.sin(a) * 0.6 * sgn + 0.005 * (a / math.pi) * 0.5, z + sgn * 0.0045 * (a / math.pi)))
        for a in np.linspace(math.pi, 0, 9):
            leaf.append((x - 0.0012 * math.sin(a) * sgn + 0.005 * (a / math.pi) * 0.5, z + sgn * 0.0045 * (a / math.pi)))
        polyline([(Vector((lx, -1, lz)), front) for lx, lz in leaf], width=1.3)
    bx, bz = pts[-1]
    spiral = [(bx - 0.003 + 0.0032 * (1 - k / 30) * math.cos(k * 0.55), bz + 0.0032 * (1 - k / 30) * math.sin(k * 0.55))
              for k in range(31)]
    polyline([(Vector((sx, -1, sz)), front) for sx, sz in spiral], width=1.5, color=RED)
    log("ink vine done, %d strokes" % len(strokes))

    # ------------------------------------------------------------------ 3. paw prints, outer right ankle
    foot = bone_head("J_Bip_R_Foot")
    side = Vector((1, 0, 0))
    for k, (dy, z) in enumerate(((0.006, 0.150), (-0.004, 0.185), (0.007, 0.222))):
        c = Vector((-1.0, foot.y + dy, z))
        disc(c, side, 4.2, INK, 0.88)
        for tx, tz in ((-0.0036, 0.0042), (-0.0013, 0.0058), (0.0013, 0.0058), (0.0036, 0.0042)):
            disc(Vector((-1.0, foot.y + dy + tx, z + tz)), side, 1.8, INK, 0.88)
    log("ink paws done, %d strokes" % len(strokes))

    # ------------------------------------------------------------------ paint all strokes
    skin_mat = next(m for m in BODY.data.materials if "Body_00_SKIN" in m.name)
    x = skin_mat.vrm_addon_extension.mtoon1
    targets = [x.pbr_metallic_roughness.base_color_texture.index.source,
               x.extensions.vrmc_materials_mtoon.shade_multiply_texture.index.source]
    done = set()
    for im in targets:
        if im is None or im.name in done:
            continue
        done.add(im.name)
        px, w, h = _pixels(im)
        orig = px.copy()
        shade = im is not targets[0]
        for st in strokes:
            if st[0] == "seg":
                _, A, B, wd, col, al = st
                A = np.array((A.x * w, A.y * h))
                B = np.array((B.x * w, B.y * h))
                if np.linalg.norm(B - A) > 60:   # UV seam jump
                    continue
                _stamp_seg(px, A, B, wd * 0.5, col, al, shade)
            else:
                _, C, r, col, al = st
                C = np.array((C.x * w, C.y * h))
                _stamp_seg(px, C, C, r, col, al, shade)
        changed = int((np.abs(px - orig).sum(-1) > 1e-3).sum())
        if not np.isfinite(px).all() or changed > 120000:
            raise RuntimeError("ink touched %d px on %s; refusing" % (changed, im.name))
        im.pixels.foreach_set(px.ravel())
        im.update()
        im.pack()
        log("ink painted on", im.name, "px changed", changed)

    # ------------------------------------------------------------------ piercings (3D)
    Geo, sphere = G["Geo"], G["sphere"]

    def torus(geo, c, axis_v, R, r, key, n=18, m=6):
        a = Vector(axis_v).normalized()
        e1 = a.orthogonal().normalized()
        e2 = a.cross(e1).normalized()
        rows, uvs = [], []
        for i in range(n):
            t = 2 * math.pi * i / n
            radial = e1 * math.cos(t) + e2 * math.sin(t)
            ring, ur = [], []
            for j in range(m):
                p = 2 * math.pi * j / m
                ring.append(c + radial * (R + r * math.cos(p)) + a * (r * math.sin(p)))
                ur.append((j / m, i / n))
            rows.append(ring)
            uvs.append(ur)
        geo.add_grid(rows, uvs, key, closed_u=True, closed_v=True)

    # her left ear: skin verts of Body/Face on the +X side at ear height
    head = bone_head("J_Bip_C_Head")
    cand = []
    for ob in (BODY, FACE):
        mw = ob.matrix_world
        skin_idx = {i for i, mt in enumerate(ob.data.materials) if "SKIN" in mt.name}
        vset = set()
        for poly in ob.data.polygons:
            if poly.material_index in skin_idx:
                vset.update(poly.vertices)
        for vi in vset:
            p = mw @ ob.data.vertices[vi].co
            if p.x > 0.055 and head.z - 0.02 < p.z < head.z + 0.11 and head.y - 0.04 < p.y < head.y + 0.06:
                cand.append((p, ob, vi))
    if cand:
        xmax = max(p.x for p, _, _ in cand)
        rim = [c for c in cand if c[0].x > xmax - 0.012]
        ear_top = max(rim, key=lambda c: c[0].z)[0]
        ear_low = min(rim, key=lambda c: c[0].z)[0]
        log("ear: x max %.3f top %s low %s (%d verts)" % (xmax, tuple(round(v, 3) for v in ear_top),
                                                        tuple(round(v, 3) for v in ear_low), len(rim)))
        g = Geo()
        hw = {"J_Bip_C_Head": 1.0}

        def rim_at(z):
            near = [c[0] for c in rim if abs(c[0].z - z) < 0.003]
            return max(near, key=lambda p: p.x) if near else None
        # the top of her ear is under her hair: lobe hoop + red stud and a small hoop on the visible lower rim
        lobe = ear_low + Vector((0.0008, 0.0, 0.0015))
        torus(g, lobe + Vector((0.0, 0.0, -0.0032)), Vector((0, 1, 0.1)), 0.0036, 0.00055, "silver")
        stud_p = rim_at(ear_low.z + 0.008) or (ear_low + Vector((0, 0, 0.008)))
        sphere(g, stud_p + Vector((0.001, 0.0, 0.0)), 0.0015, "enamel", seg=(10, 6))
        rim_p = rim_at(ear_low.z + 0.016)
        if rim_p is not None:
            torus(g, rim_p + Vector((0.0006, 0.0, 0.0)), Vector((0, 1, 0.1)), 0.0028, 0.0005, "silver")
        g.build("V2_EarPiercings", default_w=hw)
    else:
        log("ear: no candidate verts, ear piercings skipped")

    # left cat ear ring: hair verts on +X, highest = tip; ring on the outer edge a bit below the tip
    hv = [(HAIR.matrix_world @ v.co, v.index) for v in HAIR.data.vertices]
    left = [(p, i) for p, i in hv if p.x > 0.03]
    tip_p, _ = max(left, key=lambda c: c[0].z)
    band = [(p, i) for p, i in left if tip_p.z - 0.06 < p.z < tip_p.z - 0.045]
    if band:
        edge_p, edge_i = max(band, key=lambda c: c[0].x)
        names = {gr.index: gr.name for gr in HAIR.vertex_groups}
        kd = KDTree(len(HAIR.data.vertices))
        for p, i in hv:
            kd.insert(p, i)
        kd.balance()
        acc = {}
        for co, i, dist in kd.find_n(edge_p, 3):
            for gw in HAIR.data.vertices[i].groups:
                acc[names[gw.group]] = acc.get(names[gw.group], 0) + gw.weight
        s = sum(acc.values()) or 1
        rw = {b: v / s for b, v in acc.items() if v / s > 0.02} or {"J_Bip_C_Head": 1.0}
        g = Geo()
        # ring centre just inside the edge so the hoop goes through the ear, not beside it
        torus(g, edge_p + Vector((-0.0018, 0, 0)), Vector((0, 1, 0)), 0.0042, 0.0006, "silver")
        sphere(g, edge_p + Vector((-0.0018, 0, -0.0042)), 0.0011, "enamel", seg=(8, 5))
        g.build("V2_CatEarRing", default_w=rw)
        log("cat ear ring at", tuple(round(v, 3) for v in edge_p), {k: round(v, 2) for k, v in rw.items()})


def _stamp_seg(px, A, B, rad, col, al, shade):
    """Anti-aliased capsule from A to B (pixels) blended into px (h, w, 4) in a local window."""
    h, w = px.shape[:2]
    x0 = int(max(0, math.floor(min(A[0], B[0]) - rad - 2)))
    x1 = int(min(w, math.ceil(max(A[0], B[0]) + rad + 3)))
    y0 = int(max(0, math.floor(min(A[1], B[1]) - rad - 2)))
    y1 = int(min(h, math.ceil(max(A[1], B[1]) + rad + 3)))
    if x1 <= x0 or y1 <= y0:
        return
    ys, xs = np.mgrid[y0:y1, x0:x1]
    P = np.stack([xs + 0.5, ys + 0.5], -1)
    AB = B - A
    L2 = float(AB @ AB)
    t = np.clip(((P - A) @ AB) / L2, 0, 1) if L2 > 1e-9 else np.zeros(P.shape[:2])
    d = np.linalg.norm(P - (A + t[..., None] * AB), axis=-1)
    a = np.clip(rad + 0.5 - d, 0, 1) * al
    c = np.array(col) * (0.6 if shade else 1.0)
    win = px[y0:y1, x0:x1]
    for ch in range(3):
        win[..., ch] = win[..., ch] * (1 - a) + c[ch] * a
