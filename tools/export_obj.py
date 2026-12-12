#!/usr/bin/env python3
"""export_obj.py: write the built-in procedural CRAC models as Wavefront .obj files.

  python3 tools/export_obj.py                       # writes assets/models/<name>.obj for every model
  python3 tools/export_obj.py --out my_objs --only donut saturn

Then load them like any mesh:   python3 tools/load_model.py assets/models/donut.obj --color green

How colors survive the round trip: load_model reads .obj groups (o / usemtl) and gives the Nth group
the Nth ramp of the default palette: group 0 -> green (pal_base 8), 1 -> red (4), 2 -> blue (12), 3 -> grey (0).
The groups below are therefore named by ramp color, and empty groups are written before the first used one so
every color lands in the right slot. A model with a single group takes its color from --color instead.

Shading: smooth parts carry shared vertices with per-vertex normals (Gouraud); flat parts are written with
one set of vertices per face so they stay flat. The loader recenters the mesh and scales its largest radius
to --scale, so each file's header lists the --scale that matches the built-in model's size.
"""
import argparse
import math
import sys
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "model"))
from cracmodel import bake, image  # noqa: E402

SLOTS = ["green", "red", "blue", "grey"]            # loader ramp order: pal_base 8, 4, 12, 0
SLOT_OF_BASE = {8: "green", 4: "red", 12: "blue", 0: "grey"}


class Group:
    """Accumulates vertices/normals/faces of one color group (indices are local to the group)."""
    def __init__(self):
        self.v, self.n, self.f = [], [], []


def add_part(groups, base, mesh, scale=1.0, flat=False, preserve_winding=False):
    """Add one mesh the way image.model_bytes would see it: same outward winding, same normals."""
    verts, tris, vn = mesh
    verts = np.asarray(verts, float) * scale
    centre = verts.mean(axis=0)
    g = groups.setdefault(SLOT_OF_BASE[base], Group())
    shared = {}                                           # original vertex id -> index in group (smooth parts)
    for a, b, c in tris:
        p = verts[[a, b, c]]
        fn = np.cross(p[1] - p[0], p[2] - p[0])
        ln = float(np.linalg.norm(fn))
        if ln < 1e-12:
            continue
        fn /= ln
        idx = [a, b, c]
        if not preserve_winding:
            outward = (vn[a] + vn[b] + vn[c]) if vn is not None else (p.mean(axis=0) - centre)
            if np.dot(fn, outward) < 0:
                idx = [a, c, b]
                fn = -fn
        face = []
        for i in idx:
            if flat or vn is None:
                g.v.append(verts[i]); g.n.append(fn)
                face.append(len(g.v) - 1)
            else:
                if i not in shared:
                    nn = np.asarray(vn[i], float)
                    ln2 = float(np.linalg.norm(nn))
                    g.v.append(verts[i]); g.n.append(nn / ln2 if ln2 > 1e-12 else fn)
                    shared[i] = len(g.v) - 1
                face.append(shared[i])
        g.f.append(face)


def octahedron():
    return image.octahedron()


# ----------------------------------------------------------------------------- models (mirror model/cracmodel/image.py)
def m_donut():
    g = {}
    add_part(g, 8, bake.torus(nu=16, nv=8), scale=1.25)
    return g


def m_cube():
    g = {}
    add_part(g, 4, bake.cube(), scale=1.1, flat=True)
    return g


def m_icosphere():
    g = {}
    add_part(g, 12, image.icosphere_mesh(subdiv=2), scale=1.35)
    return g


def m_combo():
    g = {}
    add_part(g, 8, bake.torus(R=1.0, r=0.38, nu=16, nv=8), scale=1.15)
    cv, ct, _ = bake.cube()
    cv = (cv * 0.58) @ bake.rot(0.45, 0.65).T + np.array([0.35, 0.0, 0.0])
    add_part(g, 4, (cv, ct, None), flat=True)
    ov, ot, on = octahedron()
    add_part(g, 12, (ov * 0.45 + np.array([-1.15, 0.75, 0.35]), ot, on))
    return g


def m_rings():
    g = {}
    tv, tt, tn = bake.torus(R=1.0, r=0.22, nu=16, nv=4)
    rx = np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0]], float)
    ry = np.array([[0, 0, 1], [0, 1, 0], [-1, 0, 0]], float)
    add_part(g, 8, (tv, tt, tn), scale=1.25)
    add_part(g, 4, (tv @ rx.T, tt, tn @ rx.T), scale=1.25)
    add_part(g, 12, (tv @ ry.T, tt, tn @ ry.T), scale=1.25)
    return g


def m_saturn():
    g = {}
    add_part(g, 8, image.icosphere_mesh(subdiv=1), scale=0.72)
    segs, r_in, r_out = 24, 0.95, 1.55
    rv, rt = [], []
    for k in range(segs):
        a = 2 * math.pi * k / segs
        rv.append([r_in * math.cos(a), 0.0, r_in * math.sin(a)])
        rv.append([r_out * math.cos(a), 0.0, r_out * math.sin(a)])
        n = (k + 1) % segs
        i0, o0, i1, o1 = 2 * k, 2 * k + 1, 2 * n, 2 * n + 1
        rt += [(i0, o0, o1), (i0, o1, i1)]
    rv = np.array(rv, float) @ bake.rot(0.35, 0.2).T
    add_part(g, 4, (rv, np.array(rt), None), flat=True, preserve_winding=True)
    mv, mt, mn = image.icosphere_mesh(subdiv=1)
    add_part(g, 0, (mv * 0.22 + np.array([1.35, 0.45, -0.3]), mt, mn))
    return g


def m_pyramid():
    g = {}
    t1 = np.array([(1, 1, 1), (1, -1, -1), (-1, 1, -1), (-1, -1, 1)], float) * 0.85
    tf = np.array([(0, 1, 2), (0, 2, 3), (0, 3, 1), (1, 3, 2)])
    ov, ot, _ = octahedron()
    add_part(g, 4, (t1, tf, None), flat=True)
    add_part(g, 12, (-t1, tf, None), flat=True)
    add_part(g, 0, (ov * 0.55, ot, None), flat=True)
    return g


def m_helix():
    g = {}
    ov, ot, on = octahedron()
    for k in range(10):
        ang = k * (math.pi / 4.0)
        y = -1.25 + 2.5 * k / 9
        ca, sa = math.cos(ang), math.sin(ang)
        p1 = np.array([0.85 * ca, y, 0.85 * sa])
        p2 = np.array([-0.85 * ca, y, -0.85 * sa])
        add_part(g, 4, (ov * 0.22 + p1, ot, on))
        add_part(g, 12, (ov * 0.22 + p2, ot, on))
        bv, bt, _ = image._box_mesh((-0.78, -0.06, -0.06), (0.78, 0.06, 0.06))
        ry = np.array([[ca, 0, sa], [0, 1, 0], [-sa, 0, ca]], float)
        add_part(g, 8, (bv @ ry.T + np.array([0.0, y, 0.0]), bt, None), flat=True)
    return g


def m_city():
    g = {}
    bv, bt, _ = image._box_mesh((-1.35, -0.82, -1.35), (1.35, -0.70, 1.35))
    add_part(g, 0, (bv, bt, None), flat=True)
    heights = [[0.55, 1.15, 0.45, 0.85], [1.45, 0.70, 1.70, 0.60], [0.80, 1.35, 0.65, 1.10]]
    xs, zs, pal_seq, idx = [-1.05, -0.35, 0.35, 1.05], [-0.85, 0.0, 0.85], [4, 8, 12, 0], 0
    for r, z in enumerate(zs):
        for c, x in enumerate(xs):
            h = heights[r][c]
            bv, bt, _ = image._box_mesh((x - 0.24, -0.70, z - 0.24), (x + 0.24, -0.70 + h, z + 0.24))
            add_part(g, pal_seq[idx % 4], (bv, bt, None), flat=True)
            idx += 1
    return g


# name -> (builder, built-in name it mirrors, extra load_model flags)
MODELS = {
    "donut":     (m_donut,     "torus",     ""),
    "cube":      (m_cube,      "cube",      "--color red"),
    "icosphere": (m_icosphere, "icosphere", "--color blue"),
    "combo":     (m_combo,     "combo",     ""),
    "rings":     (m_rings,     "rings",     ""),
    "saturn":    (m_saturn,    "saturn",    "--palette saturn --two-sided"),
    "pyramid":   (m_pyramid,   "pyramid",   ""),
    "helix":     (m_helix,     "helix",     ""),
    "city":      (m_city,      "city",      ""),
}


def radius_after_centering(groups):
    allv = np.array([v for g in groups.values() for v in g.v])
    c = 0.5 * (allv.min(axis=0) + allv.max(axis=0))
    return float(np.linalg.norm(allv - c, axis=1).max())


def write_obj(path: Path, name, groups, flags):
    used = [s for s in SLOTS if s in groups]
    upto = max(SLOTS.index(s) for s in used)
    ntri = sum(len(g.f) for g in groups.values())
    rad = radius_after_centering(groups)
    lines = [f"# CRAC model '{name}' exported by tools/export_obj.py ({ntri} triangles)",
             f"# load with: python3 tools/load_model.py {path.name} --scale {rad:.2f} {flags}".rstrip(),
             "# groups are named by ramp color; empty groups keep each color in its loader slot (green, red, blue, grey)"]
    voff = 1
    for slot in SLOTS[:upto + 1]:
        g = groups.get(slot)
        lines += [f"o {slot}", f"usemtl {slot}"]
        if g is None:
            continue
        lines += [f"v {x:.6f} {y:.6f} {z:.6f}" for x, y, z in g.v]
        lines += [f"vn {x:.6f} {y:.6f} {z:.6f}" for x, y, z in g.n]
        lines += ["f " + " ".join(f"{i + voff}//{i + voff}" for i in f) for f in g.f]
        voff += len(g.v)
    path.write_text("\n".join(lines) + "\n")
    return ntri, rad


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=REPO / "assets" / "models")
    ap.add_argument("--only", nargs="+", choices=list(MODELS), default=list(MODELS))
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    for name in a.only:
        build, _, flags = MODELS[name]
        ntri, rad = write_obj(a.out / f"{name}.obj", name, build(), flags)
        print(f"{name:10s} {ntri:4d} tris  --scale {rad:.2f}  {flags}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
