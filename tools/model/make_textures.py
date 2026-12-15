"""Paint the textures for Lucy v2 accessories (system Python + PIL + numpy).

python tools/model/make_textures.py <out_dir>
Ribbon textures: u = across width (0..1), v = along length (tiles).
"""
import math
import os
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

out = sys.argv[1]
os.makedirs(out, exist_ok=True)
rng = np.random.default_rng(7)


def save(arr, name):
    Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8)).save(os.path.join(out, name))


def satin(base, light, dark, edge, size=512, name="satin.png"):
    """Toon satin: soft lengthwise sheen bands, darker borders, a thin stitched piping at both edges."""
    h = w = size
    u = np.linspace(0, 1, w)[None, :].repeat(h, 0)
    v = np.linspace(0, 1, h)[:, None].repeat(w, 1)
    base, light, dark, edge = (np.array(c, float) for c in (base, light, dark, edge))
    # Two sheen bands that wander slowly along the length (satin catches light in streaks).
    c1 = 0.36 + 0.012 * np.sin(v * 2 * math.pi)
    c2 = 0.68 + 0.01 * np.sin(v * 2 * math.pi * 2 + 1.0)
    sheen = np.exp(-((u - c1) / 0.09) ** 2) * 0.85 + np.exp(-((u - c2) / 0.05) ** 2) * 0.55
    border = np.clip(1 - np.minimum(u, 1 - u) / 0.12, 0, 1) ** 2
    col = base[None, None] * (1 - sheen[..., None]) + light[None, None] * sheen[..., None]
    col = col * (1 - border[..., None] * 0.55) + dark[None, None] * border[..., None] * 0.55
    # Fine weave grain.
    grain = rng.normal(0, 3.0, (h, w))
    col += grain[..., None]
    # Piping line + tiny stitches near both edges.
    for e in (0.035, 0.965):
        line = np.exp(-((u - e) / 0.008) ** 2)
        col = col * (1 - line[..., None]) + edge[None, None] * line[..., None]
        stitch_u = e + (0.03 if e < 0.5 else -0.03)
        st = (np.abs(u - stitch_u) < 0.004) & ((v * 64) % 1.0 < 0.55)
        col[st] = col[st] * 0.4 + edge * 0.6
    a = np.full((h, w, 1), 255.0)
    save(np.concatenate([col, a], 2), name)
    # Shade texture: same pattern, darker and redder.
    shade = col * 0.55
    save(np.concatenate([shade, a], 2), name.replace(".png", "_shade.png"))


satin(base=(108, 18, 34), light=(196, 72, 92), dark=(46, 6, 14), edge=(30, 4, 10), name="satin_burgundy.png")
satin(base=(22, 20, 24), light=(92, 88, 102), dark=(6, 6, 8), edge=(120, 20, 36), name="satin_black.png")
satin(base=(150, 22, 38), light=(232, 98, 116), dark=(70, 8, 18), edge=(250, 220, 200), name="satin_red.png")

# Rose petal: v = 0 base (deep crimson) -> 1 rim (rose pink, light edge). u across petal.
h = w = 256
u = np.linspace(0, 1, w)[None, :].repeat(h, 0)
v = np.linspace(0, 1, h)[::-1, None].repeat(w, 1)  # image top = petal rim
base = np.array((92, 10, 28), float)
mid = np.array((176, 52, 78), float)
rim = np.array((236, 132, 150), float)
t = np.clip(v, 0, 1)
col = np.where(t[..., None] < 0.6,
               base + (mid - base) * (t[..., None] / 0.6),
               mid + (rim - mid) * ((t[..., None] - 0.6) / 0.4))
veins = (np.sin(u * math.pi * 14 + v * 2) * 0.5 + 0.5) ** 6 * (1 - t) * 18
col -= veins[..., None]
edge = np.exp(-((1 - t) / 0.04) ** 2) * 0.5
col = col * (1 - edge[..., None]) + np.array((252, 196, 204)) * edge[..., None]
a = np.full((h, w, 1), 255.0)
save(np.concatenate([col, a], 2), "rose.png")
save(np.concatenate([col * 0.5 + np.array((10, 0, 8)), a], 2), "rose_shade.png")

# Cat tail fur: lengthwise strands, black-brown with warm sheen like her hair. v along tail, u around.
h, w = 512, 256
u = np.linspace(0, 1, w)[None, :].repeat(h, 0)
v = np.linspace(0, 1, h)[:, None].repeat(w, 1)
strands = rng.random(w)
strand_img = np.repeat(strands[None, :], h, 0)
strand_img = np.array(Image.fromarray((strand_img * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.6))) / 255.0
base = np.array((18, 14, 13), float)
sheen = np.array((108, 76, 48), float)
band = np.exp(-((u - 0.5) / 0.16) ** 2) * (0.55 + 0.45 * np.sin(v * math.pi * 3) ** 2)
s = band * (0.45 + 0.55 * strand_img)
col = base * (1 - s[..., None]) + sheen * s[..., None]
col *= (0.75 + 0.25 * strand_img)[..., None]
a = np.full((h, w, 1), 255.0)
save(np.concatenate([col, a], 2), "fur.png")
save(np.concatenate([col * 0.45, a], 2), "fur_shade.png")

# Flat colour swatches (4x4) for small hard parts.
for name, c in {
    "pearl": (246, 236, 236), "pearl_shade": (198, 170, 186),
    "crystal": (226, 236, 246), "crystal_shade": (150, 166, 196),
    "gold": (232, 186, 92), "gold_shade": (150, 96, 40),
    "silver": (226, 228, 236), "silver_shade": (120, 122, 140),
    "enamel": (196, 26, 46), "enamel_shade": (104, 8, 24),
}.items():
    save(np.tile(np.array(c + (255,), float), (8, 8, 1)), name + ".png")

# Band-aid: beige with a pink paw print in the pad and tiny vent dots.
W, H = 256, 96
im = Image.new("RGBA", (W, H), (236, 200, 166, 255))
d = ImageDraw.Draw(im)
for x in range(8, W - 8, 14):
    for y in (12, H - 14):
        if not (W * 0.33 < x < W * 0.67):
            d.ellipse((x - 2, y - 2, x + 2, y + 2), fill=(214, 172, 136, 255))
d.rounded_rectangle((W * 0.33, 14, W * 0.67, H - 14), radius=10, fill=(250, 238, 226, 255))
cx, cy = W / 2, H / 2 + 6
d.ellipse((cx - 13, cy - 8, cx + 13, cy + 12), fill=(240, 120, 150, 255))
for dx, dy in ((-16, -12), (-6, -20), (6, -20), (16, -12)):
    d.ellipse((cx + dx - 5, cy + dy - 5, cx + dx + 5, cy + dy + 5), fill=(240, 120, 150, 255))
im.save(os.path.join(out, "bandaid.png"))
Image.eval(im.convert("RGB"), lambda p: int(p * 0.62)).convert("RGBA").save(os.path.join(out, "bandaid_shade.png"))
print("textures ->", out)
