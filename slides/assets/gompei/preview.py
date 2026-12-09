#!/usr/bin/env python3
"""Approximate CRAC preview: 320x240, affine (screen-space) UVs, nearest texel,
clamp-to-edge, Z buffer, back-face cull. Uses the repo's TEX_4BPP_SHADE rule
ramp*4 + ((level + light) >> 1); the light level (0..3, flat per face, ambient 0)
is a stand-in for the chip's Gouraud value. Not the golden model."""
import json, sys
import numpy as np
from PIL import Image

W, H = 320, 240


def load(outdir):
    m = json.load(open(f'{outdir}/gompei_mesh.json'))
    raw = np.frombuffer(open(f'{outdir}/gompei_tex.bin', 'rb').read(), np.uint8).reshape(256, 128)
    tex = np.empty((256, 256), np.uint8); tex[:, 0::2] = raw & 0xF; tex[:, 1::2] = raw >> 4
    pal = np.array([[((c >> 4) & 3) * 85, ((c >> 2) & 3) * 85, (c & 3) * 85] for c in m['palette_rgb222']], np.uint8)
    return m, tex, pal


def rot(yaw, pitch):
    cy, sy, cp, sp = np.cos(yaw), np.sin(yaw), np.cos(pitch), np.sin(pitch)
    Ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
    Rx = np.array([[1, 0, 0], [0, cp, -sp], [0, sp, cp]])
    return Rx @ Ry


def render(m, tex, yaw, pitch, bg=12, dist=70.0, f=300.0):
    img = np.full((H, W), bg, np.uint8)
    zb = np.full((H, W), np.inf)
    R = rot(yaw, pitch)
    Ld = np.array([-0.4, 0.5, 0.75]); Ld /= np.linalg.norm(Ld)
    yy, xx = np.mgrid[0:H, 0:W]
    for t in m['triangles']:
        P = np.array([v['pos'] for v in t['v']]) @ R.T
        UV = np.array([v['uv_u8_8'] for v in t['v']], float) / 256.0
        nrm = np.cross(P[1] - P[0], P[2] - P[0]); nrm /= np.linalg.norm(nrm)
        z = dist - P[:, 2]
        sx = W / 2 + f * P[:, 0] / z; sy = H / 2 - f * P[:, 1] / z
        area = (sx[1] - sx[0]) * (sy[2] - sy[0]) - (sx[2] - sx[0]) * (sy[1] - sy[0])
        if area >= 0:            # CCW in world -> CW on screen (y down): keep negative
            continue
        x0, x1 = int(max(0, np.floor(sx.min()))), int(min(W - 1, np.ceil(sx.max())))
        y0, y1 = int(max(0, np.floor(sy.min()))), int(min(H - 1, np.ceil(sy.max())))
        if x0 > x1 or y0 > y1:
            continue
        px = xx[y0:y1 + 1, x0:x1 + 1] + 0.5; py = yy[y0:y1 + 1, x0:x1 + 1] + 0.5
        w0 = ((sx[1] - px) * (sy[2] - py) - (sx[2] - px) * (sy[1] - py)) / area
        w1 = ((sx[2] - px) * (sy[0] - py) - (sx[0] - px) * (sy[2] - py)) / area
        w2 = 1 - w0 - w1
        cov = (w0 >= 0) & (w1 >= 0) & (w2 >= 0)
        zz = w0 * z[0] + w1 * z[1] + w2 * z[2]
        zt = zb[y0:y1 + 1, x0:x1 + 1]
        vis = cov & (zz < zt)
        u = np.clip(w0 * UV[0, 0] + w1 * UV[1, 0] + w2 * UV[2, 0], 0, 255.996)
        v = np.clip(w0 * UV[0, 1] + w1 * UV[1, 1] + w2 * UV[2, 1], 0, 255.996)
        tx = tex[v.astype(int), u.astype(int)]
        light = min(3, int(4 * max(0.0, float(nrm @ Ld)) + 0.6))
        shade = (((tx & 3) + light) >> 1).astype(np.uint8)
        out = (tx & 0xC) | shade
        zt[vis] = zz[vis]
        img[y0:y1 + 1, x0:x1 + 1][vis] = out[vis]
    return img


if __name__ == '__main__':
    outdir = sys.argv[1]
    m, tex, pal = load(outdir)
    still = render(m, tex, np.radians(-22), np.radians(10))
    Image.fromarray(pal[still]).resize((640, 480), Image.NEAREST).save(f'{outdir}/gompei_preview.png')
    frames = []
    for k in range(48):
        a = np.sin(2 * np.pi * k / 48)
        fr = render(m, tex, np.radians(50) * a, np.radians(10 + 6 * np.cos(2 * np.pi * k / 48)))
        frames.append(Image.fromarray(pal[fr]).resize((640, 480), Image.NEAREST))
    frames[0].save(f'{outdir}/gompei_preview.gif', save_all=True, append_images=frames[1:], duration=50, loop=0)
    # back view check
    back = render(m, tex, np.radians(160), np.radians(10))
    Image.fromarray(pal[back]).resize((640, 480), Image.NEAREST).save(f'{outdir}/back_check.png')
