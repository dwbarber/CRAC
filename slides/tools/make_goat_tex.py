#!/usr/bin/env python3
"""Goat texture: side-view (x, y) projection painted as a Toggenburg goat, 256x256 4 bpp.

Input : slides/assets/goat/goat.obj (head toward -x, y up, pedestal at the bottom).
Output: slides/assets/goat/goat_tex.obj   same mesh + vt (u = 0.5 + x * K, v from y)
        slides/assets/goat/goat_tex.bin   32 KiB, 128 B per row, even u in the low nibble
        slides/assets/goat/goat_tex.png   palette preview (4x)

Texel = slot * 4 + shade (shade 3 brightest). Slots: 0 grey (white fur, horns, hooves, stone base),
3 brown (coat, beard). Slots 1 and 2 stay free for the other gallery models (Saturn uses 0-2).
"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent.parent / "assets" / "goat"
GREY, BROWN = 0, 3
N = 256
K = 0.5                      # texels per unit / N: y in [-1, 1] fills v 0..255, x keeps the same scale

# Ramps used for the preview only (the slide palette decides the real colours)
PREVIEW = {GREY: [(0, 0, 0), (1, 1, 1), (2, 2, 2), (3, 3, 3)],
           BROWN: [(1, 0, 0), (2, 1, 0), (3, 2, 1), (3, 2, 2)]}


def texel_xy(n=N):
    """Model-space (x, y) at each texel centre."""
    c = (np.arange(n) + 0.5) / n
    u, v = np.meshgrid(c, c)
    return (u - 0.5) / K, (0.5 - v) / K          # v = 0 at the top (y = +1)


def paint(seed=1):
    rng = np.random.default_rng(seed)
    x, y = texel_xy()
    noise = rng.random((N, N))
    slot = np.full((N, N), BROWN)
    shade = np.where(noise < 0.3, 0, 1)                        # coat: dark brown, darker flecks

    def put(mask, s, sh):
        slot[mask] = s
        shade[mask] = sh[mask] if isinstance(sh, np.ndarray) else sh

    fur_white = np.where(noise < 0.2, 2, 3)
    # lower legs and belly white (Toggenburg points)
    put((y < -0.38) & (y >= -0.62), GREY, fur_white)
    # white rump patch under the tail
    put((x > 0.33) & (y > -0.15) & (y < 0.15), GREY, fur_white)
    # head: two white stripes down the face, white muzzle
    head = (y > 0.45) & (x < -0.12)
    stripe = head & (np.abs((y - 0.62) - 0.9 * (x + 0.28)) < 0.045)
    put(stripe, GREY, fur_white)
    put(head & (x < -0.36) & (y < 0.68), GREY, fur_white)       # muzzle
    # beard: dark brown under the chin
    put((x < -0.38) & (y > 0.30) & (y < 0.52), BROWN, np.where(noise < 0.5, 0, 1))
    # eye: dark spot
    put(((x + 0.26) ** 2 + ((y - 0.74) / 0.8) ** 2) < 0.03 ** 2, GREY, 0)
    # horns: grey with darker rings
    horn = y > 0.80
    put(horn, GREY, np.where((np.floor(y * 40) % 2) == 0, 1, 2))
    # hooves: dark grey
    put((y < -0.62) & (y >= -0.76), GREY, np.where(noise < 0.5, 0, 1))
    # stone pedestal: speckled grey
    put(y < -0.76, GREY, np.where(noise < 0.3, 1, 2))
    return (slot * 4 + shade).astype(np.uint8)


def pack(tex):
    return bytes((tex[:, 0::2] | (tex[:, 1::2] << 4)).astype(np.uint8).ravel())


def write_obj(src, dst):
    lines, nv = [], 0
    vs = []
    for raw in src.read_text().splitlines():
        t = raw.split()
        if t and t[0] == "v":
            vs.append((float(t[1]), float(t[2])))
    out = ["# goat with side-projection UVs (slides/tools/make_goat_tex.py)"]
    for raw in src.read_text().splitlines():
        t = raw.split()
        if not t or t[0] in ("vt", "#"):
            continue
        if t[0] == "f":
            idx = [int(p.split("/")[0]) for p in t[1:]]
            out.append("f " + " ".join(f"{i}/{i}" for i in idx))
        else:
            out.append(raw)
    vt = [f"vt {min(max(0.5 + x * K, 0.0), 1.0):.5f} {min(max(0.5 + y * K, 0.0), 1.0):.5f}" for x, y in vs]
    first_f = next(i for i, l in enumerate(out) if l.startswith("f "))
    dst.write_text("\n".join(out[:first_f] + vt + out[first_f:]) + "\n")


def main():
    tex = paint()
    (HERE / "goat_tex.bin").write_bytes(pack(tex))
    lut = np.zeros((16, 3), np.uint8)
    for s, ramp in PREVIEW.items():
        for k, c in enumerate(ramp):
            lut[s * 4 + k] = [ch * 85 for ch in c]
    Image.fromarray(lut[tex]).resize((N * 2, N * 2), Image.NEAREST).save(HERE / "goat_tex.png")
    write_obj(HERE / "goat.obj", HERE / "goat_tex.obj")
    print("goat_tex.bin / goat_tex.obj / goat_tex.png written")
    return 0


if __name__ == "__main__":
    sys.exit(main())
