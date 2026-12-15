"""Lucy v2 "ink" variant: tattoos painted into her skin texture + small 3D piercings.

Called from build_lucy_v2.py (argv[3] == "ink") with that script's globals.
Tattoos (line art, dark ink, a crimson accent):
  - lace garter band around her left thigh just under the skirt hem, small bow + a heart charm (peeks when she moves)
  - cyber-sensual piece on her right shoulder + upper arm: drawn flat in design_shoulder.py, projected per texel
    (shoulder_decal); a thin data band echoing the thigh garter; neon crimson accents glow (emissive)
  - three tiny cat paw prints climbing the outer side of her right ankle
Piercings: two silver helix hoops + a red stud on her left ear, a small silver ring on her left cat ear.
Frame: Z up, she faces -Y, her left is +X.
"""
import math
import os

import bpy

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

    def polyline(rays, width=2.0, color=INK, alpha=0.9, glow=False):
        """rays: list of (origin, direction). Consecutive skin hits become segments. glow: also lights the line."""
        prev = None
        for o, d in rays:
            uv, m = uv_at(o, d)
            ok = uv is not None and "Body_00_SKIN" in m
            if ok and prev is not None:
                strokes.append(("seg", prev, uv, width, color, alpha, glow))
            prev = uv if ok else None

    def disc(o, d, r_px, color=INK, alpha=0.9, glow=False):
        uv, m = uv_at(o, d)
        if uv is not None and "Body_00_SKIN" in m:
            strokes.append(("disc", uv, r_px, color, alpha, glow))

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

    shoulder_band(G, polyline, log)
    log("ink shoulder band done, %d strokes" % len(strokes))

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
    decal = None
    for im in targets:
        if im is None or im.name in done:
            continue
        done.add(im.name)
        px, w, h = _pixels(im)
        orig = px.copy()
        shade = im is not targets[0]
        for st in strokes:
            if st[0] == "seg":
                _, A, B, wd, col, al, _g = st
                A = np.array((A.x * w, A.y * h))
                B = np.array((B.x * w, B.y * h))
                if np.linalg.norm(B - A) > 60:   # UV seam jump
                    continue
                _stamp_seg(px, A, B, wd * 0.5, col, al, shade)
            else:
                _, C, r, col, al, _g = st
                C = np.array((C.x * w, C.y * h))
                _stamp_seg(px, C, C, r, col, al, shade)
        if decal is None and im is targets[0]:
            decal = shoulder_decal(G, w, h, log)
        if decal is not None:
            rr, cc, ik, _gk = decal
            al = ik[:, 3:4] * 0.96
            px[rr, cc, :3] = px[rr, cc, :3] * (1 - al) + ik[:, :3] * (0.6 if shade else 1.0) * al
        changed = int((np.abs(px - orig).sum(-1) > 1e-3).sum())
        if not np.isfinite(px).all() or changed > 120000:
            raise RuntimeError("ink touched %d px on %s; refusing" % (changed, im.name))
        im.pixels.foreach_set(px.ravel())
        im.update()
        im.pack()
        log("ink painted on", im.name, "px changed", changed)

    # glow map: only the neon strokes, as the skin's MToon emissive texture (they light up regardless of shading)
    glows = [st for st in strokes if st[-1]]
    if glows or decal is not None:
        base = targets[0]
        w, h = base.size
        gim = bpy.data.images.new("V2_BodyGlow", w, h, alpha=True)
        px = np.zeros((h, w, 4), np.float32)
        px[..., 3] = 1.0
        for st in glows:
            if st[0] == "seg":
                A = np.array((st[1].x * w, st[1].y * h))
                B = np.array((st[2].x * w, st[2].y * h))
                if np.linalg.norm(B - A) > 60:
                    continue
                _stamp_seg(px, A, B, st[3] * 0.5 + 0.6, st[4], 1.0, False)
            else:
                C = np.array((st[1].x * w, st[1].y * h))
                _stamp_seg(px, C, C, st[2] + 0.6, st[3], 1.0, False)
        if decal is not None:
            rr, cc, _ik, gk = decal
            px[rr, cc, :3] = np.maximum(px[rr, cc, :3], gk[:, :3] * gk[:, 3:4])
        gim.pixels.foreach_set(px.ravel())
        gim.update()
        gim.pack()
        x.emissive_texture.index.source = gim
        x.emissive_factor = (1.0, 1.0, 1.0)
        log("ink glow map:", len(glows), "strokes, lit px", int((px[..., :3].sum(-1) > 0.05).sum()))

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


NEON = (0.98, 0.16, 0.42)


def _arm_frame(G):
    bone_head = G["bone_head"]
    j = bone_head("J_Bip_R_UpperArm")
    el = bone_head("J_Bip_R_LowerArm")
    a = (el - j).normalized()
    up = Vector((0, 0, 1))
    up = (up - a * up.dot(a)).normalized()
    fw = a.cross(up).normalized()
    if fw.y > 0:          # + th turns toward her front (-Y)
        fw = -fw
    return j, a, up, fw


def shoulder_band(G, polyline, log):
    """Thin data band where the shoulder piece ends on the upper arm (echo of the thigh garter), full ring."""
    j, a, up, fw = _arm_frame(G)

    def R(s, th):
        return (j + a * s, up * math.cos(th) + fw * math.sin(th))
    for sb in (0.158, 0.165):
        polyline([R(sb, 2 * math.pi * i / 160) for i in range(161)], width=1.6, color=(0.08, 0.05, 0.08))
    for i in range(40):
        th = 2 * math.pi * i / 40
        polyline([R(0.1615, th), R(0.1615, th + 0.07)], width=2.0, color=NEON if i % 5 == 0 else (0.08, 0.05, 0.08),
                 alpha=0.9, glow=(i % 5 == 0))


# design canvas (tools/model/design_shoulder.py): the right upper arm unrolled
DECAL_TH0, DECAL_R0 = 0.6, 0.045      # canvas centre angle (front-outer), unroll radius (m)
DECAL_SX, DECAL_SY, DECAL_S0 = 0.16, 0.24, -0.07


def shoulder_decal(G, w, h, log):
    """Project shoulder_ink.png / shoulder_glow.png onto the right shoulder + upper arm skin, per texture pixel:
    every skin texel near the shoulder gets its 3D position, which is unrolled around the arm axis into canvas
    coordinates. Returns (rows, cols, ink_rgba, glow_rgba) for the texels the design touches."""
    BM = G["BM_BODY"]
    BODY = G["BODY"]
    j, a, up, fw = _arm_frame(G)

    def load(name):
        im = bpy.data.images.load(os.path.join(G["TEX"], name), check_existing=True)
        W, H = im.size
        px = np.empty(W * H * 4, np.float32)
        im.pixels.foreach_get(px)
        return px.reshape(H, W, 4)[::-1].copy(), W, H      # top-down like the canvas
    INKD, W, H = load("shoulder_ink.png")
    GLOWD, _, _ = load("shoulder_glow.png")
    uvl = BM.loops.layers.uv.active
    mats = [m.name for m in BODY.data.materials]
    J = np.array(j)
    A, UP, FW = np.array(a), np.array(up), np.array(fw)
    rows, cols, inks, glows = [], [], [], []
    for f in BM.faces:
        if "Body_00_SKIN" not in mats[f.material_index]:
            continue
        c = f.calc_center_median()
        if c.x > -0.03 or (c - j).length > 0.32:
            continue
        ls = f.loops
        P3 = [np.array(l.vert.co) for l in ls]
        UV = [np.array((l[uvl].uv.x * w, l[uvl].uv.y * h)) for l in ls]
        for k in range(1, len(ls) - 1):
            p0, p1, p2 = P3[0], P3[k], P3[k + 1]
            t0, t1, t2 = UV[0], UV[k], UV[k + 1]
            x0, x1 = int(math.floor(min(t0[0], t1[0], t2[0]))), int(math.ceil(max(t0[0], t1[0], t2[0])))
            y0, y1 = int(math.floor(min(t0[1], t1[1], t2[1]))), int(math.ceil(max(t0[1], t1[1], t2[1])))
            if x1 - x0 > 400 or y1 - y0 > 400:
                continue
            ys, xs = np.mgrid[y0:y1 + 1, x0:x1 + 1]
            Q = np.stack([xs + 0.5, ys + 0.5], -1).reshape(-1, 2)
            v0, v1 = t1 - t0, t2 - t0
            den = v0[0] * v1[1] - v1[0] * v0[1]
            if abs(den) < 1e-12:
                continue
            d = Q - t0
            b1 = (d[:, 0] * v1[1] - v1[0] * d[:, 1]) / den
            b2 = (v0[0] * d[:, 1] - d[:, 0] * v0[1]) / den
            b0 = 1 - b1 - b2
            inside = (b0 >= -1e-4) & (b1 >= -1e-4) & (b2 >= -1e-4)
            if not inside.any():
                continue
            Q, b0, b1, b2 = Q[inside], b0[inside], b1[inside], b2[inside]
            P = b0[:, None] * p0 + b1[:, None] * p1 + b2[:, None] * p2
            s = (P - J) @ A
            rv = P - J - s[:, None] * A
            th = np.arctan2(rv @ FW, rv @ UP)
            dx = ((th - DECAL_TH0) * DECAL_R0 + DECAL_SX / 2) / DECAL_SX * W
            dy = (s - DECAL_S0) / DECAL_SY * H
            ok = (dx >= 0) & (dx < W - 1) & (dy >= 0) & (dy < H - 1)
            if not ok.any():
                continue
            ix, iy = dx[ok].astype(int), dy[ok].astype(int)
            ik, gk = INKD[iy, ix], GLOWD[iy, ix]
            keep = (ik[:, 3] > 0.01) | (gk[:, 3] > 0.01)
            if not keep.any():
                continue
            q = Q[ok][keep]
            rows.append(q[:, 1].astype(int))
            cols.append(q[:, 0].astype(int))
            inks.append(ik[keep])
            glows.append(gk[keep])
    if not rows:
        log("shoulder decal: no texels")
        return None
    out = tuple(np.concatenate(x) for x in (rows, cols, inks, glows))
    log("shoulder decal: %d texels" % len(out[0]))
    return out
