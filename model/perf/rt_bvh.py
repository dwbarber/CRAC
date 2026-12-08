"""RT study helpers: test scenes, 16-bit scene quantization, SAH BVH2 build, packed layouts.

Scene coordinates are integers on a 16-bit grid (the converter maps the scene bounding box
into +-G grid units, G <= 16383, so triangle edges v1-v0, v2-v0 also fit in s16).
Because every vertex sits on the grid, AABBs built from the vertices are exact in s16 and
no conservative rounding is needed for them.
"""
import math
import struct
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[2]


# ----------------------------------------------------------------------------- scenes
def _mesh_tris(verts, tris):
    v = np.asarray(verts, float)
    return v[np.asarray(tris, int)]                      # (N, 3, 3)


def icosphere(subdiv=2):
    import sys
    sys.path.insert(0, str(REPO / "model"))
    from cracmodel import image
    v, t, _ = image.icosphere_mesh(subdiv)
    return _mesh_tris(v, t)


def torus(R=1.0, r=0.42, nu=24, nv=12):
    import sys
    sys.path.insert(0, str(REPO / "model"))
    from cracmodel import bake
    v, t, _ = bake.torus(R, r, nu, nv)
    return _mesh_tris(v, t)


def obj_mesh(name):
    import sys
    sys.path.insert(0, str(REPO / "model"))
    from cracmodel import image
    v, t, _, _ = image.load_obj(REPO / "assets" / "models" / name)
    return _mesh_tris(v, t)


def box(c0, c1):
    """Axis-aligned box as 12 triangles."""
    (x0, y0, z0), (x1, y1, z1) = c0, c1
    p = np.array([[x, y, z] for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)], float)
    quads = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    t = []
    for a, b, c, d in quads:
        t += [(a, b, c), (a, c, d)]
    return _mesh_tris(p, t)


def normalize(tris, radius=1.0):
    lo, hi = tris.reshape(-1, 3).min(0), tris.reshape(-1, 3).max(0)
    c = 0.5 * (lo + hi)
    s = radius / max(np.abs(tris.reshape(-1, 3) - c).max(), 1e-12)
    return (tris - c) * s


def room_scene():
    """Ground plane + back wall + torus + icosphere + box: primary and shadow rays."""
    parts = [
        box((-1.0, -0.62, -1.0), (1.0, -0.60, 1.0)),                 # floor slab
        box((-1.0, -0.60, 0.95), (1.0, 0.8, 1.0)),                   # back wall
        normalize(torus(nu=24, nv=12), 0.32) + np.array([-0.45, -0.25, 0.1]),
        normalize(icosphere(2), 0.25) + np.array([0.35, -0.35, 0.3]),
        box((0.05, -0.60, -0.35), (0.3, -0.2, -0.1)),
    ]
    return np.concatenate(parts)


SCENES = {
    "suzanne": lambda: normalize(obj_mesh("suzanne.obj")),
    "mario": lambda: normalize(obj_mesh("mario_body.obj")),
    "room": room_scene,
}


def quantize(tris, G=16383):
    """Float scene -> int grid (N,3,3) with max |coord| = G; returns (qtris, scale grid/unit)."""
    m = np.abs(tris).max()
    s = G / m
    return np.rint(tris * s).astype(np.int64), s


# ----------------------------------------------------------------------------- BVH
class BVH:
    """BVH2 with leaves of <= leaf_max triangles; triangles reordered into leaf order.

    nodes[i] = (box0 (6,), box1 (6,), ref0, ref1); ref = ('L', first, count) or ('N', idx).
    Node 0 is the root. A scene with <= leaf_max triangles still gets one root node.
    """

    def __init__(self, qtris, leaf_max=4, bins=16):
        self.leaf_max = leaf_max
        n = len(qtris)
        lo = qtris.min(1)
        hi = qtris.max(1)
        cen = 0.5 * (lo + hi)
        order = []
        self.nodes = []

        def area(l, h):
            d = np.maximum(h - l, 0).astype(float)
            return d[0] * d[1] + d[1] * d[2] + d[2] * d[0]

        def make_leaf(idx):
            first = len(order)
            order.extend(idx.tolist())
            return ("L", first, len(idx))

        def split(idx):
            if len(idx) <= 1:
                return None
            c = cen[idx]
            best = None
            for ax in range(3):
                cmin, cmax = c[:, ax].min(), c[:, ax].max()
                if cmax - cmin <= 0:
                    continue
                b = np.minimum(((c[:, ax] - cmin) / (cmax - cmin) * bins).astype(int), bins - 1)
                for k in range(1, bins):
                    L, R = idx[b < k], idx[b >= k]
                    if len(L) == 0 or len(R) == 0:
                        continue
                    cost = area(lo[L].min(0), hi[L].max(0)) * len(L) + area(lo[R].min(0), hi[R].max(0)) * len(R)
                    if best is None or cost < best[0]:
                        best = (cost, L, R)
            if best is None:                               # identical centroids: median split
                h = len(idx) // 2
                return idx[:h], idx[h:]
            return best[1], best[2]

        def child(idx):
            if len(idx) <= leaf_max:
                return make_leaf(idx)
            return ("N", build(idx))

        def build(idx):
            me = len(self.nodes)
            self.nodes.append(None)
            L, R = split(idx)
            r0, r1 = child(L), child(R)
            self.nodes[me] = (np.concatenate([lo[L].min(0), hi[L].max(0)]),
                              np.concatenate([lo[R].min(0), hi[R].max(0)]), r0, r1)
            return me

        if n <= leaf_max:                                  # single leaf + empty sibling
            r0 = make_leaf(np.arange(n))
            self.nodes.append((np.concatenate([lo.min(0), hi.max(0)]), np.array([1, 1, 1, 0, 0, 0]), r0, ("L", 0, 0)))
        else:
            build(np.arange(n))
        self.order = np.array(order, int)
        self.tris = qtris[self.order]

    # --------------------------------------------------------------- packed layouts (32 B each)
    @staticmethod
    def pack_ref(r):
        if r[0] == "L":
            assert 1 <= r[2] <= 16 or r[2] == 0
            return (1 << 31) | ((max(r[2], 1) - 1) << 27) | r[1] if r[2] else 0xFFFF_FFFF
        return r[1]

    def pack_nodes(self):
        out = bytearray()
        for b0, b1, r0, r1 in self.nodes:
            out += struct.pack("<6h6hII", *[int(x) for x in b0], *[int(x) for x in b1],
                               self.pack_ref(r0), self.pack_ref(r1))
        return bytes(out)

    def pack_tris(self, tri_ids=None):
        out = bytearray()
        for k, t in enumerate(self.tris):
            v0, e1, e2 = t[0], t[1] - t[0], t[2] - t[0]
            tid = int(self.order[k] if tri_ids is None else tri_ids[k])
            out += struct.pack("<3h3h3hH12x", *map(int, v0), *map(int, e1), *map(int, e2), tid)
        return bytes(out)


# ----------------------------------------------------------------------------- cameras
def camera_rays(w, h, eye, look, fov_deg=40.0):
    eye, look = np.asarray(eye, float), np.asarray(look, float)
    f = look - eye
    f /= np.linalg.norm(f)
    r = np.cross(f, [0.0, 1.0, 0.0])
    r /= np.linalg.norm(r)
    u = np.cross(r, f)
    k = math.tan(math.radians(fov_deg) / 2)
    xs = (np.arange(w) + 0.5) / w * 2 - 1
    ys = 1 - (np.arange(h) + 0.5) / h * 2
    X, Y = np.meshgrid(xs * k * w / h, ys * k)
    d = f[None, None] + X[..., None] * r + Y[..., None] * u
    d = d.reshape(-1, 3)
    d /= np.linalg.norm(d, axis=1, keepdims=True)
    return np.broadcast_to(eye, d.shape).copy(), d
