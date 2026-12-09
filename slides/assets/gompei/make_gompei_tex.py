#!/usr/bin/env python3
"""Low-poly Gompei mesh + 256x256 4bpp texture for the CRAC texture unit.

Input : the Thingiverse "WPI Gompei Logo" STL (thing 1611943, kylecorry31, CC BY).
Output: gompei_tex.bin   32 KiB, 128 B per row, even u in the low nibble
        gompei_tex.png   palette preview of the texture (1x and 4x)
        gompei_lowpoly.obj   positions + vt (vt = u/256, 1 - v/256)
        gompei_mesh.json     per-triangle vertices with u8.8 UVs, palette, ramps

Texel = ramp * 4 + shade (shade 3 = brightest). Ramps (change RAMP_* to remap):
  0 grey    white face, shadow band, chin tip
  1 free    (cream ramp left in the palette, unused by this texture)
  2 crimson horns, ears, outline, seams, chevron, "WPI", side walls
  3 free    (left for the scene, e.g. background)
Style: original flat two-colour graphic (not the WPI athletics logo).

Mapping is planar, clamp-to-edge, no repeat:
  front cap  -> rows 0..~189, letters from the model's own cut-outs
  back cap   -> a smaller copy in rows 192..255 without letters (no mirrored text)
  side walls -> one solid crimson patch (u,v = 212.5, 232.5), lit by Gouraud only
"""
import json, struct, sys
import numpy as np
from matplotlib.path import Path
from scipy import ndimage
from PIL import Image

N_OUTLINE = 33          # outline vertices; triangles = 4*N - 4 (128 at 33)
RAMP_GREY, RAMP_FUR, RAMP_RED = 0, 1, 2
SEED = 1611943
# RGB222 (r,g,b each 0..3), 4 ramps x 4 shades, shade 0 darkest
PALETTE = [
    (0, 0, 0), (1, 1, 1), (2, 2, 2), (3, 3, 3),      # ramp 0 grey
    (1, 1, 0), (2, 2, 1), (3, 3, 2), (3, 3, 3),      # ramp 1 cream fur
    (1, 0, 0), (2, 0, 0), (3, 0, 0), (3, 1, 1),      # ramp 2 crimson
    (0, 0, 1), (0, 1, 2), (1, 1, 2), (1, 2, 3),      # ramp 3 free (dusk blue)
]


# ---------- STL + outline ----------
def load_stl(p):
    b = open(p, 'rb').read()
    n = struct.unpack('<I', b[80:84])[0]
    a = np.frombuffer(b[84:84 + 50 * n], dtype=np.dtype(
        [('n', '<f4', 3), ('v', '<f4', (3, 3)), ('a', '<u2')]), count=n)
    return a['v'].astype(np.float64)


def cap_loops(T, ycap):
    from collections import defaultdict
    key = lambda p: (round(p[0], 4), round(p[2], 4))
    cnt, dirE = defaultdict(int), {}
    for t in T:
        if not np.allclose(t[:, 1], ycap):
            continue
        for i in range(3):
            a, b = key(t[i]), key(t[(i + 1) % 3])
            e = tuple(sorted([a, b])); cnt[e] += 1; dirE[e] = (a, b)
    nxt = defaultdict(list)
    bnd = [dirE[e] for e, c in cnt.items() if c == 1]
    for a, b in bnd:
        nxt[a].append(b)
    used, loops = set(), []
    for a, b in bnd:
        if (a, b) in used:
            continue
        loop, cur = [a], (a, b)
        while cur not in used:
            used.add(cur); loop.append(cur[1])
            c = [x for x in nxt[cur[1]] if (cur[1], x) not in used]
            if not c:
                break
            cur = (cur[1], c[0])
        loops.append(np.array(loop[:-1]))
    return loops


def area(P):
    x, y = P[:, 0], P[:, 1]
    return 0.5 * np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y)


def dp(P, eps):
    i1 = int(np.argmax(np.linalg.norm(P - P[0], axis=1)))
    def rec(Q):
        if len(Q) < 3:
            return list(range(len(Q)))
        a, b = Q[0], Q[-1]; d = b - a; L = np.linalg.norm(d) + 1e-12
        dist = np.abs(d[0] * (Q[:, 1] - a[1]) - d[1] * (Q[:, 0] - a[0])) / L
        k = int(np.argmax(dist))
        if dist[k] > eps:
            l, r = rec(Q[:k + 1]), rec(Q[k:])
            return l[:-1] + [x + k for x in r]
        return [0, len(Q) - 1]
    ia = rec(P[:i1 + 1]); ib = rec(np.vstack([P[i1:], P[:1]]))
    return P[[x for x in ia[:-1]] + [i1 + x for x in ib[:-1]]]


def simplify(P, n):
    lo, hi = 1e-4, 10.0
    for _ in range(60):
        m = (lo + hi) / 2
        lo, hi = (m, hi) if len(dp(P, m)) > n else (lo, m)
    return dp(P, hi)


def earclip(P):
    """P counter-clockwise. Takes the ear with the largest minimum angle each step."""
    def cr(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    def minang(a, b, c):
        out = []
        for o, x, y in ((a, b, c), (b, c, a), (c, a, b)):
            u, v = x - o, y - o
            out.append(np.arccos(np.clip(u @ v / np.linalg.norm(u) / np.linalg.norm(v), -1, 1)))
        return min(out)
    idx, tris = list(range(len(P))), []
    while len(idx) > 3:
        best = None
        for k in range(len(idx)):
            i0, i1, i2 = idx[k - 1], idx[k], idx[(k + 1) % len(idx)]
            a, b, c = P[i0], P[i1], P[i2]
            if cr(a, b, c) <= 1e-12:
                continue
            if any(cr(a, b, P[j]) >= 0 and cr(b, c, P[j]) >= 0 and cr(c, a, P[j]) >= 0
                   for j in idx if j not in (i0, i1, i2)):
                continue
            s = minang(a, b, c)
            if best is None or s > best[0]:
                best = (s, k, (i0, i1, i2))
        tris.append(best[2]); del idx[best[1]]
    tris.append(tuple(idx))
    return tris


# ---------- texture painting ----------
def inside(poly, W, H, to_tex):
    yy, xx = np.mgrid[0:H, 0:W]
    pts = np.c_[xx.ravel() + 0.5, yy.ravel() + 0.5]
    return Path(to_tex(poly)).contains_points(pts).reshape(H, W)


def fur(mask, rng, reach):
    """Shade 1..3: darker toward the silhouette, soft vertical streaks inside."""
    H, W = mask.shape
    d = ndimage.distance_transform_edt(mask)
    streak = ndimage.gaussian_filter(rng.standard_normal((H, W)), sigma=(5.0, 1.2))
    streak /= streak.std() + 1e-12
    level = 1.55 + 1.9 * np.clip(d / reach, 0, 1) + 0.33 * streak
    return np.clip(np.floor(level), 1, 3).astype(np.uint8)


def paint(tex, reg, X, Y, cx, letters, outline):
    """Flat two-colour goat: crimson horns and ears, white face, dark crimson
    outline and seams, crimson chevron, grey chin tip, hard-edged shadow band.
    X, Y are model coordinates (mm, front view) of every texel centre."""
    R, G = RAMP_RED * 4, RAMP_GREY * 4
    dx = np.abs(X - cx)
    seam = -9.8 - 1.4 * np.clip((dx - 3.0) / 5.0, 0, 1)
    horn = (Y > seam) & (dx > 2.6)
    ear = (dx > 8.8 - 0.35 * (-11.4 - Y)) & (Y < -11.4) & (Y > -19.0)
    red = horn | ear
    # horn rings: lighter crimson bands across the horns, spaced outward
    ring = horn & (dx > 6.5) & (np.mod(dx + 0.35 * (Y + 7), 2.6) < 0.42)
    # chevron under the lettering and a grey chin tip
    t = np.abs(X - cx)
    chev = (t < 5.2) & (np.abs((Y + 24.6) - 0.95 * t) < 0.75)
    chin = Y < -29.4 + 0.45 * t
    body = np.where(red, R + 2, G + 3).astype(np.uint8)
    body[ring] = R + 3
    body[chev & ~red] = R + 2
    body[chin & ~red] = G + 2
    # hard shadow band just inside the outline on the white areas
    d = ndimage.distance_transform_edt(reg)
    white = (body == G + 3)
    body[white & (d <= outline + 3)] = G + 2
    # seams: 1-texel dark crimson line wherever red meets white
    redm = (body >> 2) == RAMP_RED
    edge = redm ^ np.roll(redm, 1, 0) | redm ^ np.roll(redm, 1, 1)
    body[edge & reg] = R + 0
    if letters is not None:
        body[letters] = R + 2
        sh = letters & ~(np.roll(letters, 1, 0) & np.roll(letters, 1, 1))
        body[sh] = R + 0
    body[reg & (d <= outline)] = R + 0              # outline
    tex[reg] = body[reg]


def main(stl, outdir='.'):
    T = load_stl(stl)
    ytop = T[:, :, 1].max()
    loops = cap_loops(T, ytop)
    loops.sort(key=lambda l: -abs(area(l)))
    # front view: X = -x (so the cut-out letters read WPI), Y = z
    to2 = lambda L: np.c_[-L[:, 0], L[:, 1]]
    outer = to2(loops[0]); letters = [to2(l) for l in loops[1:]]
    if area(outer) < 0:
        outer = outer[::-1]
    S = simplify(outer, N_OUTLINE)
    if area(S) < 0:
        S = S[::-1]
    n = len(S)

    xmin, ymin = outer.min(0); xmax, ymax = outer.max(0)
    M = 3.0
    sf = (256 - 2 * M) / (xmax - xmin)                     # front texels per mm
    Hf = int(np.ceil((ymax - ymin) * sf + 2 * M))
    sb = (64 - 4.0) / max(ymax - ymin, (xmax - xmin) * 60 / 252)  # back map scale
    front_uv = lambda P: np.c_[M + (P[:, 0] - xmin) * sf, M + (ymax - P[:, 1]) * sf]
    back_uv = lambda P: np.c_[2 + (P[:, 0] - xmin) * sb, 192 + 2 + (ymax - P[:, 1]) * sb]
    assert Hf <= 190, Hf

    cx = (S[:, 0].min() + S[:, 0].max()) / 2
    tex = np.zeros((256, 256), np.uint8)
    tex[:] = RAMP_RED * 4 + 1                    # outside: side walls read dark crimson
    yy, xx = np.mgrid[0:256, 0:256] + 0.5
    # front map
    reg = np.zeros((256, 256), bool); reg[:Hf] = inside(S, 256, Hf, front_uv)
    lm = np.zeros((256, 256), bool)
    lsub = np.zeros((Hf, 256), bool)
    for L in letters:                            # even-odd: the P counter stays white
        lsub ^= inside(L, 256, Hf, front_uv)
    lm[:Hf] = lsub
    paint(tex, reg, xmin + (xx - M) / sf, ymax - (yy - M) / sf, cx, lm, outline=3)
    # back map (smaller, no letters so nothing reads mirrored)
    breg = Path(back_uv(S)).contains_points(np.c_[xx.ravel(), yy.ravel()]).reshape(256, 256)
    breg[:192] = False
    paint(tex, breg, xmin + (xx - 2) / sb, ymax - (yy - 194) / sb, cx, None, outline=1)

    # solid patch for the side walls: one UV for all side vertices, so no stripes
    SIDE_UV = np.array([[212.5, 232.5]])
    tex[216:250, 180:246] = RAMP_RED * 4 + 2

    # ---------- mesh ----------
    caps = earclip(S)
    d = ytop - T[:, :, 1].min()
    cx, cy = (S[:, 0].min() + S[:, 0].max()) / 2, (S[:, 1].min() + S[:, 1].max()) / 2
    P3 = lambda p, z: [float(p[0] - cx), float(p[1] - cy), float(z)]
    fu, bu = front_uv(S), back_uv(S)
    q = lambda uv: [int(np.clip(round(uv[0] * 256), 0, 0xFFFF)), int(np.clip(round(uv[1] * 256), 0, 0xFFFF))]
    tris = []
    for a, b, c in caps:                                   # front, CCW seen from +Z
        tris.append(('front', [(P3(S[i], d / 2), q(fu[i])) for i in (a, b, c)]))
    for a, b, c in caps:                                   # back, CCW seen from -Z
        tris.append(('back', [(P3(S[i], -d / 2), q(bu[i])) for i in (a, c, b)]))
    for i in range(n):                                     # side walls, outward
        j = (i + 1) % n
        su = q(SIDE_UV[0])
        A, B = (P3(S[i], d / 2), su), (P3(S[j], d / 2), su)
        C, D = (P3(S[i], -d / 2), su), (P3(S[j], -d / 2), su)
        tris.append(('side', [A, C, D])); tris.append(('side', [A, D, B]))

    # ---------- write ----------
    flat = tex.reshape(256, 128, 2)
    packed = (flat[:, :, 0] & 0xF) | ((flat[:, :, 1] & 0xF) << 4)
    open(f'{outdir}/gompei_tex.bin', 'wb').write(packed.astype(np.uint8).tobytes())
    rgb = np.array([[c * 85 for c in p] for p in PALETTE], np.uint8)
    img = Image.fromarray(rgb[tex])
    img.save(f'{outdir}/gompei_tex.png')
    img.resize((1024, 1024), Image.NEAREST).save(f'{outdir}/gompei_tex_4x.png')

    with open(f'{outdir}/gompei_lowpoly.obj', 'w') as f:
        f.write('# Low-poly WPI Gompei logo, from thing:1611943 by kylecorry31 (CC BY)\n')
        f.write('# units mm, +Z = front (WPI side); vt = (u/256, 1 - v/256)\n')
        k = 1
        for _, vs in tris:
            for p, uv in vs:
                f.write('v %.4f %.4f %.4f\n' % tuple(p))
                f.write('vt %.6f %.6f\n' % (uv[0] / 65536, 1 - uv[1] / 65536))
            f.write('f %d/%d %d/%d %d/%d\n' % (k, k, k + 1, k + 1, k + 2, k + 2)); k += 3
    json.dump({
        'source': 'thing:1611943 WPI Gompei Logo by kylecorry31, CC BY',
        'units': 'mm', 'front': '+Z', 'winding': 'CCW seen from outside',
        'texture': {'file': 'gompei_tex.bin', 'size': [256, 256], 'bpp': 4,
                    'layout': 'row-major, 128 B per row, even u = low nibble',
                    'texel': 'ramp*4 + shade', 'addressing': 'clamp-to-edge'},
        'ramps': {'grey': RAMP_GREY, 'fur': RAMP_FUR, 'crimson': RAMP_RED, 'free': 3},
        'palette_rgb222': [(r << 4) | (g << 2) | b for r, g, b in PALETTE],
        'triangles': [{'part': part, 'v': [{'pos': p, 'uv_u8_8': uv} for p, uv in vs]}
                      for part, vs in tris],
    }, open(f'{outdir}/gompei_mesh.json', 'w'), indent=1)
    print(f'outline {n} verts, {len(tris)} triangles; front map {Hf} rows, '
          f'{sf:.2f} texels/mm; back map {sb:.2f} texels/mm')
    return tex, tris


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else '.')
