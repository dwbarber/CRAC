#!/usr/bin/env python3
"""Goat texture from a side-view drawing (goat facing right, transparent background).

  python3 slides/tools/goat_tex_from_image.py slides/assets/incoming/goat_wpi.png

Each body part of slides/assets/goat/goat.obj (head toward -x, y up, pedestal below y = -0.756) is
mapped onto the matching part of the drawing, mirrored so the head lands on the head:
  legs  y -0.756..-0.15  -> drawing legs + hooves
  body  y -0.15..0.45    -> sweater, neck roll and tail
  head  y  0.45..0.86    -> face and beard
  horns y  > 0.86        -> grey ringed horns, with the hard hat as a cap on the crown
Texels are quantized to slot*4 + shade with the slide ramps grey (0), gold (1) and red (3); slot 2
stays free for Saturn's blue in the gallery. Faces on the side where the projection would mirror
the lettering use a u-flipped copy of the letter area, so "WPI" reads correctly from both sides.

Faces that do not face the sides (|n.z| < SIDE_COS) take one solid colour from the texel at their
centre instead of a smeared strip of the drawing.

Writes slides/assets/goat/goat_tex.{bin,png,obj} (same names as make_goat_tex.py).
"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image

GOAT = Path(__file__).resolve().parent.parent / "assets" / "goat"
N, K = 256, 0.5                    # texture size; u = 0.5 + x * K, v row = (0.5 - y * K) * 255
GREY, GOLD, RED = 0, 1, 3
SIDE_COS = 0.55                    # |n.z| above this: textured by the side projection
PED_Y = -0.756

# model y bands -> drawing boxes (x0, x1, y0, y1) in drawing pixels (1125 x 1125 source)
PARTS = [  # (name, model y0, model y1, drawing box)
    ("legs", PED_Y, -0.15, (175, 700, 745, 1025)),
    ("body", -0.15, 0.45, (160, 845, 300, 760)),
    ("head", 0.45, 0.86, (655, 975, 180, 472)),        # stop above the lettering (y 482)
    ("horns", 0.86, 1.01, (590, 955, 78, 292)),
]


def model_vertices():
    v, faces = [], []
    for raw in (GOAT / "goat.obj").read_text().splitlines():
        t = raw.split()
        if t and t[0] == "v":
            v.append([float(a) for a in t[1:4]])
        elif t and t[0] == "f":
            faces.append([int(p.split("/")[0]) - 1 for p in t[1:]])
    return np.array(v), faces


def classify(rgb, alpha):
    """Drawing pixels -> texel index (slot * 4 + shade), -1 where transparent."""
    r, g, b = (rgb[..., k].astype(int) for k in range(3))
    mx, mn = np.maximum(np.maximum(r, g), b), np.minimum(np.minimum(r, g), b)
    lum = 0.3 * r + 0.59 * g + 0.11 * b
    out = np.full(r.shape, -1, int)
    grey = GREY * 4 + np.digitize(lum, [60, 125, 190])
    out[:] = grey
    yellow = (r > 150) & (g > 130) & (b < r - 40)
    out[yellow] = GOLD * 4 + np.digitize(lum[yellow], [120, 175, 210])
    red = (r > 110) & (r > g + 60) & (r > b + 40)
    out[red] = RED * 4 + np.digitize(lum[red], [50, 90, 160])
    out[mx < 45] = GREY * 4                                   # outlines
    out[alpha < 128] = -1
    return out


def sample(cls, x, y, flip_letters=False, letters=None):
    """Texel index for model points (x, y) arrays."""
    res = np.full(x.shape, -1, int)
    w = cls.shape[1]
    for name, y0, y1, (bx0, bx1, by0, by1) in PARTS:
        m = (y >= y0) & (y < y1)
        if not m.any():
            continue
        # model x range of this band (from the mesh) -> drawing x range, head (-x) to the right end
        mx0, mx1 = BAND_X[name]
        tx = (x[m] - mx0) / (mx1 - mx0)                       # 0 at the head side
        px = bx1 - tx * (bx1 - bx0)                           # drawing faces right: head at bx1
        py = by0 + (y1 - y[m]) / (y1 - y0) * (by1 - by0)
        res[m] = cls[np.clip(py.astype(int), 0, cls.shape[0] - 1), np.clip(px.astype(int), 0, w - 1)]
    return res


def fill_holes(tex, valid):
    """Grow valid texels into the holes (4-neighbour dilation, numpy only)."""
    tex, valid = tex.copy(), valid.copy()
    while not valid.all():
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            sv = np.roll(valid, (dy, dx), (0, 1))
            st = np.roll(tex, (dy, dx), (0, 1))
            grow = ~valid & sv
            tex[grow] = st[grow]
            valid |= grow
    return tex


LETTERS_SRC = (360, 725, 468, 630)          # drawing box around "WPI"
LETTERS_DST = (-0.24, 0.42, -0.11, 0.18)      # model x0, x1, y0, y1 on the side of the body
SWATCHES = [("fur", GREY * 4 + 2), ("sweater", GOLD * 4 + 3), ("hoof", GREY * 4 + 1), ("ped", GREY * 4 + 2),
            ("hat", GOLD * 4 + 3), ("rib", GOLD * 4 + 2), ("horn", GREY * 4 + 1)]


def region(x, y):
    """Part of the goat at model (x, y) in the side view."""
    x, y = np.asarray(x, float), np.asarray(y, float)
    r = np.full(x.shape, "sweater", object)
    r[(y >= 0.40) & (y < 0.50)] = "rib"                                 # turtleneck
    r[(y >= -0.20) & (y < -0.14)] = "rib"                               # hem
    r[(y < -0.20)] = "fur"                                              # legs
    r[(y >= -0.26) & (y < -0.20) & (x < 0.05)] = "rib"                  # front cuffs
    r[(x > 0.42) & (y > -0.14) & (y < 0.32)] = "fur"                    # tail
    r[(y >= 0.50) | ((y >= 0.36) & (x < -0.40))] = "head"               # head, chin, beard
    r[(y >= 0.74) & (y < 0.86) & (x > -0.36)] = "hat"                  # hard hat on the crown
    r[y >= 0.86] = "horn"
    r[(y < -0.64)] = "hoof"
    r[y < PED_Y] = "ped"
    return r


def paste_letters(tex, cls, X, Y, reg):
    """The drawing's red WPI and its dark outline on the side of the sweater (head-left orientation)."""
    sx0, sx1, sy0, sy1 = LETTERS_SRC
    dx0, dx1, dy0, dy1 = LETTERS_DST
    m = (X >= dx0) & (X < dx1) & (Y >= dy0) & (Y < dy1) & (reg == "sweater")
    fx = (X[m] - dx0) / (dx1 - dx0)                 # 0 at the head side; the drawing faces right
    fy = (dy1 - Y[m]) / (dy1 - dy0)
    px = (sx1 - fx * (sx1 - sx0)).astype(int)
    py = (sy0 + fy * (sy1 - sy0)).astype(int)
    src = cls[py, px]
    keep = ((src >> 2) == RED) | (src == GREY * 4)   # letters and outline; the drawing's yellow -> our sweater
    vals = tex[m]
    vals[keep] = src[keep]
    tex[m] = vals
    return tex


def main(argv):
    src = Path(argv[1]) if len(argv) > 1 else GOAT.parent / "incoming" / "goat_wpi.png"
    img = Image.open(src).convert("RGBA").resize((1125, 1125), Image.LANCZOS)
    a = np.array(img)
    cls = classify(a[..., :3], a[..., 3])
    v, faces = model_vertices()
    global BAND_X
    BAND_X = {}
    for name, y0, y1, _ in PARTS:
        sel = v[(v[:, 1] >= y0) & (v[:, 1] < y1)][:, 0]
        BAND_X[name] = (sel.min(), sel.max())

    c = (np.arange(N) + 0.5) / N
    U, V = np.meshgrid(c, c)
    X, Y = (U - 0.5) / K, (0.5 - V) / K
    # majority of 3x3 sub-samples per texel keeps the fur colour and drops 1-px outline aliasing
    votes = []
    for du in (-1 / 3, 0, 1 / 3):
        for dv in (-1 / 3, 0, 1 / 3):
            votes.append(sample(cls, X + du / N / K, Y - dv / N / K))
    votes = np.stack(votes)
    tex = np.full((N, N), -1, int)
    for k in range(N):
        for j in range(N):
            col = votes[:, k, j]
            col = col[col >= 0]
            if len(col):
                vals, cnt = np.unique(col, return_counts=True)
                tex[k, j] = vals[cnt.argmax()]
    valid = tex >= 0
    drawing = fill_holes(np.where(valid, tex, 0), valid)     # head and hard hat come from here
    rng = np.random.default_rng(1)
    noise = rng.random((N, N))
    reg = region(X, Y)
    fur = GREY * 4 + np.where(noise < 0.2, 1, np.where(noise > 0.9, 3, 2))
    sweater = GOLD * 4 + np.where(noise < 0.12, 2, 3)
    rib = GOLD * 4 + 2 + ((np.arange(N)[None, :] // 2) % 2).repeat(N, 0)   # vertical ribbing
    hat = GOLD * 4 + np.where((np.arange(N)[:, None] % 6 == 0).repeat(N, 1), 2, 3)   # brim lines
    horn = GREY * 4 + 1 + ((np.arange(N)[:, None] // 2) % 2).repeat(N, 1)             # ringed
    tex = np.select([reg == "ped", reg == "hoof", reg == "fur", reg == "sweater", reg == "rib", reg == "hat",
                     reg == "horn"],
                    [GREY * 4 + np.where(noise < 0.3, 1, 2), GREY * 4 + np.where(noise < 0.5, 0, 1), fur, sweater, rib,
                     hat, horn], drawing)
    head = reg == "head"
    tex[head & ((drawing >> 2) == GOLD)] = fur[head & ((drawing >> 2) == GOLD)]   # no sweater bits on the face
    tex = paste_letters(tex, cls, X, Y, reg)
    for k, (name, col) in enumerate(SWATCHES):              # solid colours for faces that do not face sideways
        tex[16 * k:16 * k + 16, 0:16] = col
    tex = tex.astype(np.uint8)

    # letters: box of the red lettering in texel space (mirrored on one side of the goat)
    ry, rx = np.nonzero(((tex >> 2) == RED) & (Y > -0.2) & (Y < 0.4))
    lu0, lu1, lv0, lv1 = rx.min() - 2, rx.max() + 3, ry.min() - 2, ry.max() + 3
    letters = (lu0, lu1, lv0, lv1)

    (GOAT / "goat_tex.bin").write_bytes(bytes((tex[:, 0::2] | (tex[:, 1::2] << 4)).astype(np.uint8).ravel()))
    ramps = {GREY: [(0, 0, 0), (1, 1, 1), (2, 2, 2), (3, 3, 3)], GOLD: [(1, 1, 0), (2, 2, 0), (3, 3, 0), (3, 3, 2)],
             2: [(0, 0, 1), (0, 1, 2), (0, 2, 3), (1, 3, 3)], RED: [(1, 0, 0), (2, 0, 0), (3, 0, 0), (3, 1, 1)]}
    lut = np.array([[ch * 85 for ch in ramps[s][k]] for s in range(4) for k in range(4)], np.uint8)
    Image.fromarray(lut[tex]).resize((N * 2, N * 2), Image.NEAREST).save(GOAT / "goat_tex.png")
    write_obj(v, faces, letters)
    print(f"goat_tex.bin / goat_tex.obj / goat_tex.png written; letters at u {lu0}..{lu1}, v {lv0}..{lv1}")
    return 0


def write_obj(v, faces, letters):
    """Per-face UVs: side projection; faces seen from -z (head on the left of the screen) whose
    centre sits in or near the letter box use u mirrored about the box centre, so WPI is not reversed."""
    lu0, lu1, lv0, lv1 = letters
    cu = (lu0 + lu1) / 2 / 255
    vt, fl = [], []
    for f in faces:
        p = v[f]
        n = np.cross(p[1] - p[0], p[2] - p[0])
        nz = n[2]
        uv = [(min(max(0.5 + x * K, 0.0), 1.0), min(max(0.5 + y * K, 0.0), 1.0)) for x, y, _ in p]
        if abs(nz) < SIDE_COS * (np.linalg.norm(n) + 1e-12):
            # not facing sideways: the side projection would smear along this face, so give it the one
            # colour found at its centre (all three corners on the same texel)
            part = region(p[:, 0].mean(), p[:, 1].mean()).item()
            if part == "head":
                part = "fur"
            k = [s for s, _ in SWATCHES].index(part)
            uv = [(8 / 255, 1 - (16 * k + 8) / 255)] * 3
        cu_f = sum(u for u, _ in uv) / 3 * 255
        cv_f = sum(1 - w for _, w in uv) / 3 * 255
        in_box = lu0 - 6 <= cu_f <= lu1 + 6 and lv0 - 6 <= cv_f <= lv1 + 6      # face centre near the letters
        if nz < 0 and in_box:
            uv = [(2 * cu - u, w) for u, w in uv]
        ids = []
        for u, w in uv:
            vt.append(f"vt {u:.5f} {w:.5f}")
            ids.append(len(vt))
        fl.append("f " + " ".join(f"{a + 1}/{t}" for a, t in zip(f, ids)))
    out = ["# goat, texture from a side-view drawing (slides/tools/goat_tex_from_image.py)"]
    out += [f"v {x:.8f} {y:.8f} {z:.8f}" for x, y, z in v] + vt + fl
    (GOAT / "goat_tex.obj").write_text("\n".join(out) + "\n")


if __name__ == "__main__":
    sys.exit(main(sys.argv))
