#!/usr/bin/env python3
"""Procedural low-poly 3D model generator & exporter for CRAC presentations.

Usage:
  python3 slides/crac_models.py list
  python3 slides/crac_models.py export chip -o chip.obj
  python3 slides/crac_models.py export text:CRAC -o crac_logo.obj
"""
import argparse
import math
import sys
from pathlib import Path
import numpy as np

REPO = Path(__file__).resolve().parents[1]
if str(REPO / "model") not in sys.path:
    sys.path.insert(0, str(REPO / "model"))

TAU = 2.0 * math.pi


class Mesh:
    """Minimal Y-up triangulated mesh builder with outward winding."""

    def __init__(self):
        self.vertices = []
        self.faces = []

    def v(self, p):
        self.vertices.append((float(p[0]), float(p[1]), float(p[2])))
        return len(self.vertices) - 1

    def tri(self, ids, outward=None):
        a, b, c = int(ids[0]), int(ids[1]), int(ids[2])
        if outward is not None:
            pa, pb, pc = np.array(self.vertices[a]), np.array(self.vertices[b]), np.array(self.vertices[c])
            if np.dot(np.cross(pb - pa, pc - pa), outward) < 0:
                b, c = c, b
        self.faces.append((a, b, c))

    def quad(self, pts, outward):
        ids = [self.v(p) for p in pts]
        self.tri((ids[0], ids[1], ids[2]), outward)
        self.tri((ids[0], ids[2], ids[3]), outward)

    def box(self, lo, hi):
        x, y, z = lo
        X, Y, Z = hi
        for pts, n in [
            ([(x, y, z), (x, Y, z), (X, Y, z), (X, y, z)], (0, 0, -1)),
            ([(x, y, Z), (X, y, Z), (X, Y, Z), (x, Y, Z)], (0, 0, 1)),
            ([(x, y, z), (x, y, Z), (x, Y, Z), (x, Y, z)], (-1, 0, 0)),
            ([(X, y, z), (X, Y, z), (X, Y, Z), (X, y, Z)], (1, 0, 0)),
            ([(x, y, z), (X, y, z), (X, y, Z), (x, y, Z)], (0, -1, 0)),
            ([(x, Y, z), (x, Y, Z), (X, Y, Z), (X, Y, z)], (0, 1, 0)),
        ]:
            self.quad(pts, n)

    def as_arrays(self):
        v = np.array(self.vertices, dtype=float)
        t = np.array(self.faces, dtype=np.int32)
        # Compute area-weighted vertex normals for Gouraud shading
        vn = np.zeros_like(v)
        p0, p1, p2 = v[t[:, 0]], v[t[:, 1]], v[t[:, 2]]
        fn = np.cross(p1 - p0, p2 - p0)
        for k in range(3):
            np.add.at(vn, t[:, k], fn)
        nrm = np.linalg.norm(vn, axis=1, keepdims=True)
        vn = np.divide(vn, np.where(nrm > 1e-12, nrm, 1.0))
        return v, t, vn

    def write_obj(self, path: Path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w") as f:
            f.write("# CRAC procedural low-poly model (Y-up, outward-wound triangles)\n")
            for p in self.vertices:
                f.write(f"v {p[0]:.6f} {p[1]:.6f} {p[2]:.6f}\n")
            for a, b, c in self.faces:
                f.write(f"f {a + 1} {b + 1} {c + 1}\n")


def make_chip() -> Mesh:
    """QFP-style ASIC package (CRAC TSMC 180 nm 2x2 mm package)."""
    m = Mesh()
    # Main dark body + raised beveled lid + pin-1 notch marker
    m.box((-0.78, -0.16, -0.78), (0.78, 0.16, 0.78))
    m.box((-0.64, 0.16, -0.64), (0.64, 0.23, 0.64))
    m.box((-0.55, 0.23, -0.55), (-0.38, 0.27, -0.38))
    # 5 gull-wing leads per side (20 leads = 240 tris total with body: keep 4/side = 192+36=228 tris)
    for side in range(4):
        for k in range(4):
            u = -0.54 + k * 0.36
            if side == 0:
                m.box((u - 0.06, -0.12, 0.78), (u + 0.06, -0.02, 1.08))
            elif side == 1:
                m.box((u - 0.06, -0.12, -1.08), (u + 0.06, -0.02, -0.78))
            elif side == 2:
                m.box((0.78, -0.12, u - 0.06), (1.08, -0.02, u + 0.06))
            else:
                m.box((-1.08, -0.12, u - 0.06), (-0.78, -0.02, u + 0.06))
    return m


def make_psram() -> Mesh:
    """SOIC-8 QSPI PSRAM (APS6404L) chip package."""
    m = Mesh()
    m.box((-0.75, -0.18, -0.52), (0.75, 0.18, 0.52))
    m.box((-0.60, 0.18, -0.36), (-0.42, 0.22, -0.18))
    for k in range(4):
        x = -0.54 + k * 0.36
        m.box((x - 0.07, -0.16, 0.52), (x + 0.07, -0.04, 0.84))
        m.box((x - 0.07, -0.16, -0.84), (x + 0.07, -0.04, -0.52))
    return m


def make_die() -> Mesh:
    """CRAC silicon die: substrate + pad ring + major GPU functional blocks."""
    m = Mesh()
    # Silicon substrate slab
    m.box((-1.0, -0.08, -1.0), (1.0, 0.06, 1.0))
    # Pad ring strips (4 edges)
    m.box((-0.96, 0.06, -0.96), (0.96, 0.12, -0.82))
    m.box((-0.96, 0.06, 0.82), (0.96, 0.12, 0.96))
    m.box((-0.96, 0.06, -0.82), (-0.82, 0.12, 0.82))
    m.box((0.82, 0.06, -0.82), (0.96, 0.12, 0.82))
    # Macro blocks (geom, raster, shader, psram_ctrl, display, csr/boot)
    m.box((-0.72, 0.06, -0.72), (-0.06, 0.28, -0.06))   # geom_engine
    m.box((0.06, 0.06, -0.72), (0.72, 0.32, 0.10))      # raster_top + shader
    m.box((-0.72, 0.06, 0.06), (-0.06, 0.24, 0.72))     # psram_ctrl + boot
    m.box((0.06, 0.06, 0.22), (0.72, 0.22, 0.72))       # display + csr
    return m


def make_croc() -> Mesh:
    """Low-poly stylized Crocodile mascot (original procedural geometry)."""
    m = Mesh()
    # Torso, tail segments, snout, lower jaw, eyes, 4 legs, dorsal ridge plates
    m.box((-0.55, -0.22, -0.34), (0.35, 0.26, 0.34))      # body
    m.box((0.35, -0.14, -0.26), (0.92, 0.22, 0.26))       # head
    m.box((0.92, -0.04, -0.21), (1.42, 0.14, 0.21))       # upper snout
    m.box((0.88, -0.16, -0.19), (1.36, -0.05, 0.19))      # lower jaw
    m.box((0.46, 0.22, -0.22), (0.64, 0.36, -0.06))       # left eye ridge
    m.box((0.46, 0.22, 0.06), (0.64, 0.36, 0.22))         # right eye ridge
    m.box((-1.05, -0.18, -0.22), (-0.55, 0.14, 0.22))     # tail 1
    m.box((-1.48, -0.14, -0.12), (-1.05, 0.06, 0.12))     # tail 2
    for lx in (-0.38, 0.12):
        for lz in (-0.48, 0.26):
            m.box((lx, -0.44, lz), (lx + 0.22, -0.12, lz + 0.22))
    for rx in (-0.85, -0.42, -0.08, 0.20):
        m.box((rx, 0.24, -0.07), (rx + 0.14, 0.36, 0.07))
    return m


def make_pcb() -> Mesh:
    """Basys 3 + QSPI Pmod board silhouette (low-poly)."""
    m = Mesh()
    m.box((-1.15, -0.06, -0.75), (1.15, 0.04, 0.75))      # PCB
    m.box((-0.34, 0.04, -0.34), (0.34, 0.18, 0.34))       # Artix-7 FPGA
    m.box((-1.15, 0.04, -0.28), (-0.86, 0.24, 0.28))      # VGA DB15 connector
    m.box((0.82, 0.04, -0.24), (1.28, 0.16, 0.24))        # QSPI Pmod JB
    m.box((-0.72, 0.04, 0.44), (0.72, 0.14, 0.66))        # slide switches bank
    m.box((-0.55, 0.04, -0.68), (0.55, 0.14, -0.48))      # 7-seg display
    return m


def make_cube() -> Mesh:
    m = Mesh()
    m.box((-0.8, -0.8, -0.8), (0.8, 0.8, 0.8))
    return m


def make_octahedron() -> Mesh:
    m = Mesh()
    pts = [(1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)]
    ids = [m.v(p) for p in pts]
    for f in [
        (0, 2, 4), (4, 2, 1), (1, 2, 5), (5, 2, 0),
        (4, 3, 0), (1, 3, 4), (5, 3, 1), (0, 3, 5),
    ]:
        n = np.mean([pts[i] for i in f], axis=0)
        m.tri([ids[i] for i in f], n)
    return m


def make_torus(nu=16, nv=8, R=0.72, r=0.30) -> Mesh:
    m = Mesh()
    grid = []
    for i in range(nu):
        u = TAU * i / nu
        cu, su = math.cos(u), math.sin(u)
        ring = []
        for j in range(nv):
            v = TAU * j / nv
            cv, sv = math.cos(v), math.sin(v)
            ring.append(m.v(((R + r * cv) * cu, r * sv, (R + r * cv) * su)))
        grid.append(ring)
    for i in range(nu):
        ni = (i + 1) % nu
        u = TAU * (i + 0.5) / nu
        c_mid = np.array((R * math.cos(u), 0.0, R * math.sin(u)))
        for j in range(nv):
            nj = (j + 1) % nv
            quad = [grid[i][j], grid[ni][j], grid[ni][nj], grid[i][nj]]
            n = np.mean([m.vertices[k] for k in quad], axis=0) - c_mid
            m.tri((quad[0], quad[1], quad[2]), n)
            m.tri((quad[0], quad[2], quad[3]), n)
    return m


def make_icosphere(subdiv=1) -> Mesh:
    """Procedural subdivided icosphere (subdiv=1 -> 80 tris, subdiv=2 -> 320 tris)."""
    phi = (1.0 + math.sqrt(5.0)) / 2.0
    raw_v = [
        (-1, phi, 0), (1, phi, 0), (-1, -phi, 0), (1, -phi, 0),
        (0, -1, phi), (0, 1, phi), (0, -1, -phi), (0, 1, -phi),
        (phi, 0, -1), (phi, 0, 1), (-phi, 0, -1), (-phi, 0, 1),
    ]
    verts = [tuple(np.array(p, float) / np.linalg.norm(p)) for p in raw_v]
    faces = [
        (0, 11, 5), (0, 5, 1), (0, 1, 7), (0, 7, 10), (0, 10, 11),
        (1, 5, 9), (5, 11, 4), (11, 10, 2), (10, 7, 6), (7, 1, 8),
        (3, 9, 4), (3, 4, 2), (3, 2, 6), (3, 6, 8), (3, 8, 9),
        (4, 9, 5), (2, 4, 11), (6, 2, 10), (8, 6, 7), (9, 8, 1),
    ]
    for _ in range(subdiv):
        mid_cache = {}
        def midpoint(a, b):
            key = (min(a, b), max(a, b))
            if key not in mid_cache:
                p = np.array(verts[a]) + np.array(verts[b])
                p /= np.linalg.norm(p)
                mid_cache[key] = len(verts)
                verts.append(tuple(p))
            return mid_cache[key]
        new_faces = []
        for a, b, c in faces:
            ab, bc, ca = midpoint(a, b), midpoint(b, c), midpoint(c, a)
            new_faces.extend([(a, ab, ca), (b, bc, ab), (c, ca, bc), (ab, bc, ca)])
        faces = new_faces
    m = Mesh()
    for p in verts:
        m.v(p)
    for f in faces:
        n = np.mean([verts[i] for i in f], axis=0)
        m.tri(f, n)
    return m


# 3x5 compact pixel-block glyph bitmaps for extruded 3D text:WORD logos
_GLYPHS = {
    "A": ["010", "101", "111", "101", "101"],
    "B": ["110", "101", "110", "101", "110"],
    "C": ["011", "100", "100", "100", "011"],
    "D": ["110", "101", "101", "101", "110"],
    "E": ["111", "100", "110", "100", "111"],
    "F": ["111", "100", "110", "100", "100"],
    "G": ["011", "100", "101", "101", "011"],
    "H": ["101", "101", "111", "101", "101"],
    "I": ["111", "010", "010", "010", "111"],
    "J": ["001", "001", "001", "101", "010"],
    "K": ["101", "101", "110", "101", "101"],
    "L": ["100", "100", "100", "100", "111"],
    "M": ["101", "111", "111", "101", "101"],
    "N": ["110", "101", "101", "101", "101"],
    "O": ["010", "101", "101", "101", "010"],
    "P": ["110", "101", "110", "100", "100"],
    "Q": ["010", "101", "101", "011", "001"],
    "R": ["110", "101", "110", "101", "101"],
    "S": ["011", "100", "010", "001", "110"],
    "T": ["111", "010", "010", "010", "010"],
    "U": ["101", "101", "101", "101", "111"],
    "V": ["101", "101", "101", "101", "010"],
    "W": ["101", "101", "111", "111", "101"],
    "X": ["101", "101", "010", "101", "101"],
    "Y": ["101", "101", "010", "010", "010"],
    "Z": ["111", "001", "010", "100", "111"],
    "0": ["111", "101", "101", "101", "111"],
    "1": ["010", "110", "010", "010", "111"],
    "2": ["110", "001", "010", "100", "111"],
    "3": ["110", "001", "010", "001", "110"],
    "4": ["101", "101", "111", "001", "001"],
    "5": ["111", "100", "110", "001", "110"],
    "6": ["011", "100", "111", "101", "111"],
    "7": ["111", "001", "010", "010", "010"],
    "8": ["111", "101", "111", "101", "111"],
    "9": ["111", "101", "111", "001", "110"],
    "-": ["000", "000", "111", "000", "000"],
    " ": ["000", "000", "000", "000", "000"],
}


def make_text_logo(word: str) -> Mesh:
    """Extruded 3D voxel-merged block text logo (keeps triangle count low via horizontal run merging)."""
    word = (word or "CRAC").upper()[:8]
    grid = []
    for row in range(5):
        line = ""
        for ch in word:
            g = _GLYPHS.get(ch, _GLYPHS[" "])
            line += g[row] + "0"
        grid.append(line[:-1] if line else "")
    w = len(grid[0]) if grid else 1
    h = len(grid)
    m = Mesh()
    depth = 0.75
    cx, cy = w / 2.0, h / 2.0
    for r in range(h):
        c = 0
        while c < w:
            if grid[r][c] != "1":
                c += 1
                continue
            c0 = c
            while c < w and grid[r][c] == "1":
                c += 1
            x0, x1 = c0 - cx, c - cx
            y1, y0 = cy - r, cy - (r + 1)
            m.box((x0, y0, -depth), (x1, y1, depth))
    if not m.faces:
        m.box((-1, -1, -1), (1, 1, 1))
    return m


BUILTINS = {
    "chip": (make_chip, "QFP ASIC chip package"),
    "psram": (make_psram, "SOIC-8 QSPI PSRAM package"),
    "die": (make_die, "Silicon die with pad ring and GPU blocks"),
    "croc": (make_croc, "Low-poly stylized crocodile mascot"),
    "pcb": (make_pcb, "Basys 3 + QSPI Pmod board silhouette"),
    "torus": (make_torus, "Procedural torus (256 tris)"),
    "icosphere": (make_icosphere, "Subdivided icosphere (80 tris)"),
    "cube": (make_cube, "Unit cube (12 tris)"),
    "octahedron": (make_octahedron, "Octahedron (8 tris)"),
}


def get_mesh(spec: str):
    """Resolve a built-in name, `text:WORD`, or model name -> (verts, tris, vn)."""
    if spec.startswith("text:"):
        return make_text_logo(spec[5:]).as_arrays()
    key = spec.lower()
    if key in BUILTINS:
        return BUILTINS[key][0]().as_arrays()
    from cracmodel import image as crac_img
    if key in crac_img.BUILTIN_MODELS:
        return crac_img.builtin_mesh(key)
    raise KeyError(f"Unknown built-in model: {spec}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list", help="List available built-in procedural models")
    ex = sub.add_parser("export", help="Export a procedural model to OBJ")
    ex.add_argument("name", help="Model name (e.g. chip, croc, die, text:CRAC)")
    ex.add_argument("-o", "--output", type=Path, required=True, help="Output .obj path")
    a = ap.parse_args(argv)
    if a.cmd == "list":
        print(f"{'Name':14s} {'Tris':>5s}  Description")
        for k, (fn, desc) in BUILTINS.items():
            m = fn()
            print(f"{k:14s} {len(m.faces):5d}  {desc}")
        print(f"{'text:<WORD>':14s} {'var':>5s}  Extruded 3D block text logo (e.g. text:CRAC)")
        return 0
    if a.name.startswith("text:"):
        m = make_text_logo(a.name[5:])
    elif a.name.lower() in BUILTINS:
        m = BUILTINS[a.name.lower()][0]()
    else:
        ap.error(f"Unknown model {a.name!r}; run 'list'")
    m.write_obj(a.output)
    print(f"wrote {a.output} ({len(m.vertices)} verts, {len(m.faces)} tris)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
