#!/usr/bin/env python3
"""Build the slide crocodile from the supplied Z-up source STL."""

import argparse
from pathlib import Path

import numpy as np

from stl_to_obj import read_stl, simplify


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()

    triangles = read_stl(args.source)
    lo = triangles.min(axis=(0, 1))
    hi = triangles.max(axis=(0, 1))
    vertices, faces = simplify(triangles, budget=2200, minimum=30)
    vertices = vertices * (hi - lo).max() + lo
    positions = vertices[faces]
    x, y, z = positions.mean(axis=1).T
    normals = np.cross(positions[:, 1] - positions[:, 0], positions[:, 2] - positions[:, 0])
    normals /= np.linalg.norm(normals, axis=1)[:, None]

    # Body and feet stay green. The gold band follows the central underside.
    belly = (np.abs(x) < 4.0) & (-15 < y) & (y < 15) & (z < -2.3) & (normals[:, 2] < -0.25)
    # Paint short alternating teeth along the inner edges of the open jaws.
    upper_edge = 0.07 - 0.12 * (y + 25)
    lower_edge = -2.15 + 0.06 * (y + 25)
    alternating = np.floor((y + 29) / 0.8).astype(int) % 2 == 0
    upper = alternating & (np.abs(z - upper_edge) < 0.45) & (normals[:, 2] < -0.25)
    lower = ~alternating & (np.abs(z - lower_edge) < 0.45) & (normals[:, 2] > 0.25)
    teeth = (-29 < y) & (y < -19) & (np.abs(x) > 0.6) & (upper | lower)
    band = (np.floor(y * 1.1).astype(int) % 3 == 0) & (normals[:, 2] > 0.35)
    texels = np.where(teeth, 3, np.where(belly, 11, np.where(band, 13, 15)))

    # Four constant swatches keep UV bleed from moving a color onto another face.
    swatches = (3, 11, 13, 15)
    texture = bytes(texel | (texel << 4) for texel in swatches for _ in range(8192))
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "croc_tex.bin").write_bytes(texture)
    vx, vy, vz = (vertices - (lo + hi) / 2).T
    with (args.output / "croc_lowpoly.obj").open("w") as obj:
        for vertex in zip(-vy, vz, -vx):
            obj.write("v %.6f %.6f %.6f\n" % vertex)
        for i in range(len(swatches)):
            obj.write(f"vt 0.5 {1 - (i * 64 + 32) / 255:.6f}\n")
        for (a, b, c), texel in zip(faces + 1, texels):
            uv = swatches.index(texel) + 1
            obj.write(f"f {a}/{uv} {b}/{uv} {c}/{uv}\n")
    print(f"{len(faces)} triangles, {int(teeth.sum())} tooth faces")


if __name__ == "__main__":
    main()
