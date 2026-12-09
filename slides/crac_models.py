#!/usr/bin/env python3
"""crac_models.py: original low-poly models for the CRAC slides, built from boxes and voxel pixel art.

  python3 slides/crac_models.py list
  python3 slides/crac_models.py export NAME [-o out.obj]   # open/edit in Blender, then use the .obj in deck.toml

Every model is a list of parts (mesh, ramp_name, flat). A mesh is (verts Nx3, tris Mx3, None) with
outward winding (cross(v1-v0, v2-v0) points outward), so pack it with preserve_winding=True.
Edit the pixel-art grids below to change the voxel models: one character per voxel.
"""
import argparse
import sys
from pathlib import Path

import numpy as np

# 5x7 glyphs (original), '#' = filled
FONT = {
    "A": [".###.", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"],
    "C": [".####", "#....", "#....", "#....", "#....", "#....", ".####"],
    "E": ["#####", "#....", "#....", "####.", "#....", "#....", "#####"],
    "G": [".####", "#....", "#....", "#.###", "#...#", "#...#", ".###."],
    "P": ["####.", "#...#", "#...#", "####.", "#....", "#....", "#...."],
    "R": ["####.", "#...#", "#...#", "####.", "#.#..", "#..#.", "#...#"],
    "U": ["#...#", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."],
    "Æ": [".####", "#.#..", "#.#..", "#####", "#.#..", "#.#..", "#.###"],
    "H": ["#...#", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"],
    "T": ["#####", "..#..", "..#..", "..#..", "..#..", "..#..", "..#.."],
    "4": ["...#.", "..##.", ".#.#.", "#..#.", "#####", "...#.", "...#."],
    "5": ["#####", "#....", "####.", "....#", "....#", "#...#", ".###."],
    "7": ["#####", "....#", "...#.", "..#..", ".#...", ".#...", ".#..."],
    "?": [".###.", "#...#", "....#", "...#.", "..#..", ".....", "..#.."],
    "!": ["..#..", "..#..", "..#..", "..#..", "..#..", ".....", "..#.."],
    " ": ["...", "...", "...", "...", "...", "...", "..."],
}

# CRAC croc mascot (original pixel art, side view facing right).
# G body, Y belly, T teeth, W eye (the gap next to W is the pupil, left empty on purpose)
CROC = [
    "                    GGG         ",
    "                   GW GG        ",
    "      G  G  G     GGGGGGGGGGGG  ",
    "     GGGGGGGGGGGGGGGGGGGGGGGGGG ",
    "GG  GGGGGGGGGGGGGGGGGGGTGTGTGTG ",
    " GGGGGGGGGGGGGGGGGGGGGG         ",
    "  GGGGGGGGGGGGGGGGGGGGGTGTGTGT  ",
    "    YYYYYYYYYYYYYYYYGGGGGGGGGG  ",
    "     GG       GG                ",
    "     GGG      GGG               ",
]
CROC_COLORS = {"G": "green", "Y": "gold", "T": "grey", "W": "grey"}


# ----------------------------------------------------------------------------------------------- meshes
class MeshBuilder:
    def __init__(self):
        self.v, self.t = [], []

    def quad(self, a, b, c, d, normal):
        """Quad a-b-c-d (any order around the loop); flips so the face points along normal."""
        n = len(self.v)
        self.v += [a, b, c, d]
        for tri in ((n, n + 1, n + 2), (n, n + 2, n + 3)):
            p = np.array([self.v[i] for i in tri], float)
            if np.dot(np.cross(p[1] - p[0], p[2] - p[0]), normal) < 0:
                tri = (tri[0], tri[2], tri[1])
            self.t.append(tri)

    def box(self, x0, y0, z0, x1, y1, z1):
        P = lambda x, y, z: (x, y, z)
        self.quad(P(x0, y0, z1), P(x1, y0, z1), P(x1, y1, z1), P(x0, y1, z1), (0, 0, 1))
        self.quad(P(x0, y0, z0), P(x0, y1, z0), P(x1, y1, z0), P(x1, y0, z0), (0, 0, -1))
        self.quad(P(x0, y1, z0), P(x0, y1, z1), P(x1, y1, z1), P(x1, y1, z0), (0, 1, 0))
        self.quad(P(x0, y0, z0), P(x1, y0, z0), P(x1, y0, z1), P(x0, y0, z1), (0, -1, 0))
        self.quad(P(x1, y0, z0), P(x1, y1, z0), P(x1, y1, z1), P(x1, y0, z1), (1, 0, 0))
        self.quad(P(x0, y0, z0), P(x0, y0, z1), P(x0, y1, z1), P(x0, y1, z0), (-1, 0, 0))

    def mesh(self):
        return np.array(self.v, float), np.array(self.t, int), None


def voxel_mesh(grid, depth=1.0, ch=None):
    """Extrude pixel art (list of strings, row 0 = top). Exposed faces only, merged into runs."""
    rows = len(grid)
    cols = max(len(r) for r in grid)
    filled = np.zeros((rows + 2, cols + 2), bool)
    for y, r in enumerate(grid):
        for x, c in enumerate(r):
            filled[y + 1, x + 1] = (c != " " and c != ".") if ch is None else (c == ch)
    mb = MeshBuilder()
    z0, z1 = -depth / 2, depth / 2
    Y = lambda y: rows - y          # grid row -> world y (up)

    def runs(mask):
        out, start = [], None
        for i, m in enumerate(list(mask) + [False]):
            if m and start is None:
                start = i
            elif not m and start is not None:
                out.append((start, i))
                start = None
        return out

    for y in range(1, rows + 1):
        row = filled[y, 1:cols + 1]
        for a, b in runs(row):                                       # front/back
            mb.quad((a, Y(y), z1), (b, Y(y), z1), (b, Y(y - 1), z1), (a, Y(y - 1), z1), (0, 0, 1))
            mb.quad((a, Y(y), z0), (a, Y(y - 1), z0), (b, Y(y - 1), z0), (b, Y(y), z0), (0, 0, -1))
        for a, b in runs(row & ~filled[y - 1, 1:cols + 1]):          # top
            mb.quad((a, Y(y - 1), z0), (a, Y(y - 1), z1), (b, Y(y - 1), z1), (b, Y(y - 1), z0), (0, 1, 0))
        for a, b in runs(row & ~filled[y + 1, 1:cols + 1]):          # bottom
            mb.quad((a, Y(y), z0), (b, Y(y), z0), (b, Y(y), z1), (a, Y(y), z1), (0, -1, 0))
    for x in range(1, cols + 1):
        col = filled[1:rows + 1, x]
        xl, xr = x - 1, x
        for a, b in runs(col & ~filled[1:rows + 1, x - 1]):          # left
            mb.quad((xl, Y(a + 1), z0), (xl, Y(a + 1), z1), (xl, Y(b + 1), z1), (xl, Y(b + 1), z0), (-1, 0, 0))
        for a, b in runs(col & ~filled[1:rows + 1, x + 1]):          # right
            mb.quad((xr, Y(a + 1), z0), (xr, Y(b + 1), z0), (xr, Y(b + 1), z1), (xr, Y(a + 1), z1), (1, 0, 0))
    # world rows: cell (gy, gx) spans y in [rows-gy-1, rows-gy]; fix the off-by-one of Y() above
    v, t, n = mb.mesh()
    v[:, 1] -= 1
    return v, t, n


def text_grid(text):
    rows = [""] * 7
    for k, chr_ in enumerate(text.upper()):
        g = FONT.get(chr_, FONT["?"])
        for i in range(7):
            rows[i] += g[i] + ("." if k < len(text) - 1 else "")
    return rows


def center_parts(parts):
    """Shift all parts together so the whole model is centred at the origin."""
    allv = np.concatenate([p[0][0] for p in parts])
    c = (allv.min(axis=0) + allv.max(axis=0)) / 2
    return [((m[0] - c, m[1], m[2]), ramp, flat) for m, ramp, flat in parts]


# ----------------------------------------------------------------------------------------------- models
def m_text(text="CRAC", ramp="gold", depth=2.0):
    return center_parts([(voxel_mesh(text_grid(text), depth), ramp, True)])


def m_croc(depth=4.0):
    parts = []
    for ch, ramp in CROC_COLORS.items():
        if any(ch in r for r in CROC):
            parts.append((voxel_mesh(CROC, depth if ch != "T" else depth * 0.8, ch=ch), ramp, True))
    return center_parts(parts)


def m_chip(pins=5):
    """QFN-style package: dark body, gold die window, grey pads around the edge."""
    body, die, pads = MeshBuilder(), MeshBuilder(), MeshBuilder()
    body.box(-1.5, -0.2, -1.5, 1.5, 0.2, 1.5)
    die.box(-0.8, 0.2, -0.8, 0.8, 0.32, 0.8)
    pitch = 2.4 / pins
    for i in range(pins):
        c = -1.2 + pitch * (i + 0.5)
        w = pitch * 0.28
        pads.box(c - w, -0.22, 1.5, c + w, 0.0, 1.75)
        pads.box(c - w, -0.22, -1.75, c + w, 0.0, -1.5)
        pads.box(1.5, -0.22, c - w, 1.75, 0.0, c + w)
        pads.box(-1.75, -0.22, c - w, -1.5, 0.0, c + w)
    return center_parts([(body.mesh(), "grey", True), (die.mesh(), "gold", True), (pads.mesh(), "grey", True)])


def m_psram():
    """SOIC-8 package with gull-wing leads and a pin-1 dot."""
    body, leads, dot = MeshBuilder(), MeshBuilder(), MeshBuilder()
    body.box(-1.0, -0.18, -0.6, 1.0, 0.18, 0.6)
    for i in range(4):
        x = -0.75 + 0.5 * i
        for s in (1, -1):
            leads.box(x - 0.09, 0.0, s * 0.6, x + 0.09, 0.06, s * 0.78)
            leads.box(x - 0.09, -0.3, s * 0.72, x + 0.09, 0.06, s * 0.78)
            leads.box(x - 0.09, -0.3, s * 0.72, x + 0.09, -0.24, s * 0.92)
    dot.box(-0.85, 0.18, 0.3, -0.65, 0.22, 0.5)
    return center_parts([(body.mesh(), "grey", True), (leads.mesh(), "gold", True), (dot.mesh(), "red", True)])


def m_die():
    """Generic floorplan (not your real placement): pad ring + colored blocks at different heights."""
    ring, a, b, c = MeshBuilder(), MeshBuilder(), MeshBuilder(), MeshBuilder()
    ring.box(-1.5, -0.1, -1.5, 1.5, 0.0, 1.5)
    a.box(-1.2, 0.0, -1.2, 0.1, 0.25, 0.2)     # raster
    b.box(0.25, 0.0, -1.2, 1.2, 0.18, 0.2)     # geometry
    c.box(-1.2, 0.0, 0.35, 1.2, 0.12, 1.2)     # memory + display
    return center_parts([(ring.mesh(), "grey", True), (a.mesh(), "blue", True),
                         (b.mesh(), "red", True), (c.mesh(), "gold", True)])


MODELS = {"chip": m_chip, "psram": m_psram, "croc": m_croc, "die": m_die}


def get(name):
    """'chip' | 'psram' | 'croc' | 'die' | 'text:CRAC' -> parts."""
    if name.startswith("text:"):
        return m_text(name[5:])
    if name not in MODELS:
        raise ValueError(f"unknown model {name!r}; choose {sorted(MODELS)} or text:WORD")
    return MODELS[name]()


def export_obj(parts, path):
    with open(path, "w") as f:
        f.write("# CRAC slide model (original). One object per part; the o-name ends in the ramp.\n")
        base = 1
        for k, ((v, t, _), ramp, flat) in enumerate(parts):
            f.write(f"o part{k}_{ramp}\n")
            for p in v:
                f.write(f"v {p[0]:.4f} {p[1]:.4f} {p[2]:.4f}\n")
            for a, b, c in t:
                f.write(f"f {a + base} {b + base} {c + base}\n")
            base += len(v)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["list", "export"])
    ap.add_argument("name", nargs="?")
    ap.add_argument("-o", "--out")
    a = ap.parse_args()
    if a.cmd == "list":
        for n in [*MODELS, "text:CRAC"]:
            parts = get(n)
            print(f"{n:10s} {sum(len(p[0][1]) for p in parts):4d} tris, parts: {[p[1] for p in parts]}")
    else:
        out = Path(a.out or f"{a.name.replace(':', '_')}.obj")
        export_obj(get(a.name), out)
        print(f"wrote {out}")
        sys.exit(0)
