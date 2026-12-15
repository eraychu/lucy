"""Draw Lucy's shoulder/arm tattoo flat (system Python + PIL): python tools/model/design_shoulder.py <out_dir>

Canvas = the right upper arm unrolled: x across the arm (0.16 m, centre = front-outer side), y down the arm
(0.24 m, top = over the shoulder toward the neck). 40 px/cm, drawn at 4x and downsampled (anti-aliased).
Writes shoulder_ink.png (RGBA ink + neon) and shoulder_glow.png (RGBA, neon only, for the emissive map).
Style: neo-tribal x cyber, sensual S-curves framing a heartbeat heart; neon crimson accents.
"""
import math
import os
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

out = sys.argv[1]
os.makedirs(out, exist_ok=True)
W, H, SS = 640, 960, 4
INK = (22, 14, 22, 255)
NEON = (250, 40, 108, 255)

ink = Image.new("RGBA", (W * SS, H * SS), (0, 0, 0, 0))
glow = Image.new("RGBA", (W * SS, H * SS), (0, 0, 0, 0))
di, dg = ImageDraw.Draw(ink), ImageDraw.Draw(glow)


def P(x, y):
    return (x * SS, y * SS)


def bez(p0, p1, p2, p3, n=80):
    p0, p1, p2, p3 = (np.array(p, float) for p in (p0, p1, p2, p3))
    t = np.linspace(0, 1, n)[:, None]
    return ((1 - t) ** 3 * p0 + 3 * (1 - t) ** 2 * t * p1 + 3 * (1 - t) * t * t * p2 + t ** 3 * p3)


def chain(*segs):
    pts = [segs[0][0]]
    for s in segs:
        pts += list(s[1:])
    return np.array(pts)


def blade(pts, wmax, head=0.55, draw=di, fill=INK):
    """Filled tapered stroke along pts: pointed ends, fullest early (a brush flick)."""
    n = len(pts)
    left, right = [], []
    for i in range(n):
        a, b = pts[max(i - 1, 0)], pts[min(i + 1, n - 1)]
        t = np.array(b) - np.array(a)
        t = t / (np.linalg.norm(t) + 1e-9)
        nrm = np.array((-t[1], t[0]))
        u = i / (n - 1)
        w = wmax * math.sin(math.pi * min(1.0, u ** head)) ** 0.85
        left.append(pts[i] + nrm * w / 2)
        right.append(pts[i] - nrm * w / 2)
    poly = [P(*p) for p in left] + [P(*p) for p in right[::-1]]
    draw.polygon(poly, fill=fill)


def line(pts, w, color=INK, glow_too=False):
    pts = [P(*p) for p in pts]
    di.line(pts, fill=color, width=int(w * SS), joint="curve")
    if glow_too:
        dg.line(pts, fill=color, width=int((w + 2) * SS), joint="curve")


def dot(x, y, r, color=INK, glow_too=False):
    di.ellipse([P(x - r, y - r), P(x + r, y + r)], fill=color)
    if glow_too:
        dg.ellipse([P(x - r - 1, y - r - 1), P(x + r + 1, y + r + 1)], fill=color)


cx, cy = 320, 400          # heart centre
# --- the two framing blades: from over the shoulder, around the heart, sweeping down the arm in an S
L = chain(bez((250, 10), (150, 120), (170, 300), (215, 380)),
          bez((215, 380), (255, 470), (150, 560), (95, 690)),
          bez((95, 690), (60, 770), (110, 840), (150, 870)))
Rr = chain(bez((395, 40), (500, 150), (480, 300), (430, 380)),
           bez((430, 380), (385, 460), (500, 560), (540, 660)),
           bez((540, 660), (575, 745), (520, 830), (480, 865)))
blade(L, 30, head=0.6)
blade(Rr, 26, head=0.6)
# inner echo blades (thinner, offset inward), give the S-curve its rhythm
blade(chain(bez((268, 70), (205, 170), (215, 290), (245, 345))), 11, head=0.5)
blade(chain(bez((380, 95), (445, 190), (430, 290), (400, 345))), 10, head=0.5)
# barbs: short curved thorns flicking out of the big blades (the "sensual" sharp edge)
for (x, y, dx, dy, w) in ((160, 200, -70, 40, 13), (150, 560, -85, 15, 12), (95, 735, -60, -20, 10),
                          (490, 230, 75, 45, 12), (500, 560, 80, 10, 12), (560, 720, 55, -25, 9)):
    blade(bez((x, y), (x + dx * 0.4, y + dy * 0.2), (x + dx * 0.7, y + dy * 0.6), (x + dx, y + dy), 40), w, head=0.35)
# --- heartbeat heart
heart = np.array([(16 * math.sin(t) ** 3, -(13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)))
                  for t in np.linspace(0, 2 * math.pi, 200)])
line([(cx + x * 4.6, cy + y * 4.6) for x, y in heart] + [(cx + heart[0][0] * 4.6, cy + heart[0][1] * 4.6)], 7)
line([(cx + x * 3.1, cy + y * 3.1) for x, y in heart] + [(cx + heart[0][0] * 3.1, cy + heart[0][1] * 3.1)], 4.5,
     NEON, glow_too=True)
pulse = [(-150, 0), (-52, 0), (-36, 22), (-16, -46), (8, 58), (26, -14), (40, 0), (150, 0)]
line([(cx + x, cy + y) for x, y in pulse], 4.5, NEON, glow_too=True)
for sx in (-1, 1):
    dot(cx + sx * 150, cy, 7, INK)
    dot(cx + sx * 150, cy, 3.5, NEON, glow_too=True)
# --- circuit traces down the arm between the blades, ending in nodes; a neon data spine
spine = [(cx, cy + 95), (cx, 560), (cx - 40, 600), (cx - 40, 700), (cx, 740), (cx, 850)]
line(spine, 3.2, NEON, glow_too=True)
for (x0, y0, pts) in ((cx, 520, [(cx + 55, 520), (cx + 55, 575)]), (cx - 40, 650, [(cx - 95, 650), (cx - 95, 700)]),
                      (cx, 800, [(cx + 70, 800), (cx + 70, 760)])):
    line([(x0, y0)] + pts, 2.6)
    dot(*pts[-1], 7, INK)
    dot(*pts[-1], 3.2, NEON, glow_too=True)
for y in (590, 630, 670):
    line([(cx - 40 - 14, y), (cx - 40 + 14, y)], 2.2)
# tiny hex chips on the shoulder top, between the blades
for (x, y, r) in ((300, 150, 12), (345, 205, 9), (318, 255, 7)):
    hexa = [(x + r * math.cos(a), y + r * math.sin(a)) for a in np.linspace(0, 2 * math.pi, 7)]
    line(hexa, 2.4)

ink_s = ink.resize((W, H), Image.LANCZOS)
glow_s = glow.resize((W, H), Image.LANCZOS).filter(ImageFilter.GaussianBlur(1.2))
ink_s.save(os.path.join(out, "shoulder_ink.png"))
glow_s.save(os.path.join(out, "shoulder_glow.png"))
prev = Image.new("RGBA", (W, H), (246, 226, 212, 255))
prev.alpha_composite(ink_s)
prev.convert("RGB").save(os.path.join(out, "shoulder_preview.png"))
print("design ->", out)
