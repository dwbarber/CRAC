"""Offline bake of screen-space triangle animations (tri_feeder input).

Each frame is the frozen raster records (7 words per triangle) followed by END_FRAME. An
animation ends with END_ANIM; [0]=1 marks the last animation (the feeder wraps to FEED_BASE).
Front faces are emitted clockwise on screen (area2 > 0) and back faces counter-clockwise,
with cull_back=1, which is the convention the geometry engine must follow too.
"""
import math
import numpy as np
from . import record, fixed

W, H = 320, 240

def cube():
    v = np.array([[x, y, z] for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)], float)
    quads = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    tris = []
    for a, b, c, d in quads:
        tris += [(a, b, c), (a, c, d)]
    return v, np.array(tris), None                       # flat: no vertex normals

def torus(R=1.0, r=0.42, nu=16, nv=8):
    verts, norms = [], []
    for i in range(nu):
        u = 2 * math.pi * i / nu
        for j in range(nv):
            w = 2 * math.pi * j / nv
            c = np.array([math.cos(u), math.sin(u), 0.0])
            n = np.array([math.cos(w) * c[0], math.cos(w) * c[1], math.sin(w)])
            verts.append(R * c + r * n); norms.append(n)
    tris = []
    for i in range(nu):
        for j in range(nv):
            a = i * nv + j; b = ((i + 1) % nu) * nv + j
            c = ((i + 1) % nu) * nv + (j + 1) % nv; d = i * nv + (j + 1) % nv
            tris += [(a, b, c), (a, c, d)]
    return np.array(verts), np.array(tris), np.array(norms)

def rot(ax, ay):
    cx, sx, cy, sy = math.cos(ax), math.sin(ax), math.cos(ay), math.sin(ay)
    rx = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]])
    ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
    return rx @ ry          # spin about y, then tilt about x (always shows several faces)

def bake(mesh, nframes, gouraud, pal_base, ramp_log2, dither, scale=1.0, dist=4.5, focal=260.0,
         light=(-0.5, 0.6, -0.65), near=2.0, far=7.0, last=True, shader=False):
    verts, tris, vnorm = mesh
    L = np.array(light, float); L /= np.linalg.norm(L)
    words = []
    for f in range(nframes):
        t = 2 * math.pi * f / nframes
        M = rot(0.5 + 0.7 * math.sin(t), t) * scale
        p = verts @ M.T + np.array([0, 0, dist])          # camera at origin looking +z
        nrm = vnorm @ rot(0.5 + 0.7 * math.sin(t), t).T if vnorm is not None else None
        sx = W / 2 + focal * p[:, 0] / p[:, 2]
        sy = H / 2 - focal * p[:, 1] / p[:, 2]
        zq = np.clip((p[:, 2] - near) / (far - near), 0, 1)
        for k, (a, b, c) in enumerate(tris):
            fn = np.cross(p[b] - p[a], p[c] - p[a]); fn /= np.linalg.norm(fn)
            centroid = (p[a] + p[b] + p[c]) / 3
            # orient outward (meshes aren't consistently wound): vertex normals if any, else
            # away from the object's centre
            out = (nrm[a] + nrm[b] + nrm[c]) if nrm is not None else (centroid - np.array([0, 0, dist]))
            if np.dot(fn, out) < 0:
                fn = -fn
            facing = np.dot(fn, -centroid) > 0
            idx = [a, b, c]
            X = [fixed.s11_4(sx[i]) for i in idx]; Y = [fixed.s11_4(sy[i]) for i in idx]
            xs = [fixed.from_fixed(v, 4, 16, True) for v in X]; ys = [fixed.from_fixed(v, 4, 16, True) for v in Y]
            area2 = (xs[1] - xs[0]) * (ys[2] - ys[0]) - (ys[1] - ys[0]) * (xs[2] - xs[0])
            if (area2 > 0) != facing:
                idx[1], idx[2] = idx[2], idx[1]
            def inten(n):                                     # L points toward the light
                return 0.18 + 0.82 * max(0.0, float(np.dot(n, L)))
            vs = []
            for i in idx:
                ii = inten(nrm[i]) if (gouraud and nrm is not None) else inten(fn)
                vs.append(record.Vertex(fixed.s11_4(sx[i]), fixed.s11_4(sy[i]), fixed.u0_16(zq[i]), fixed.u0_8(min(ii, 0.999))))
            h = record.Header(pal_base=pal_base, ramp_log2=ramp_log2, gouraud=gouraud, dither=dither,
                              cull_back=True, tri_id=k & 0xFFF, shader=shader)
            words += record.tri_words(h, vs)
        words.append(record.end_frame_word())
    words.append(record.Header(op=record.OP_END_ANIM, z_test=False, z_write=False, tri_id=int(last)).word())
    return words

def cube_anim(nframes=48):
    return bake(cube(), nframes, gouraud=False, pal_base=4, ramp_log2=1, dither=False, scale=1.1)

def torus_anim(nframes=48, shader=False):
    return bake(torus(), nframes, gouraud=True, pal_base=8, ramp_log2=1, dither=True, scale=1.25, shader=shader)
