#!/usr/bin/env python3
"""Convert binary or ASCII STL to a welded, centered OBJ using vertex clustering."""

import argparse
from pathlib import Path
import struct

import numpy as np


def read_stl(path):
    data = path.read_bytes()
    if len(data) >= 84:
        count = struct.unpack_from("<I", data, 80)[0]
        if len(data) == 84 + count * 50:
            record = np.dtype([("normal", "<f4", 3), ("vertices", "<f4", (3, 3)), ("attr", "<u2")])
            return np.frombuffer(data, record, offset=84)["vertices"].astype(float)
    vertices = [line.split()[1:] for line in data.decode("ascii").splitlines()
                if line.lstrip().startswith("vertex ")]
    return np.asarray(vertices, dtype=float).reshape(-1, 3, 3)


def clean(vertices, faces, minimum):
    triangles = vertices[faces]
    normals = np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0])
    faces = faces[np.any(normals != 0, axis=1)]
    _, first = np.unique(np.sort(faces, axis=1), axis=0, return_index=True)
    faces = faces[np.sort(first)]
    parent = list(range(len(vertices)))

    def root(index):
        while index != parent[index]:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    for a, b, c in faces:
        a, b, c = root(a), root(b), root(c)
        parent[b] = a
        parent[c] = a
    labels = np.array([root(face[0]) for face in faces], dtype=int)
    counts = np.bincount(labels, minlength=len(vertices))
    faces = faces[counts[labels] >= minimum]
    used, remap = np.unique(faces, return_inverse=True)
    return vertices[used], remap.reshape(-1, 3)


def simplify(triangles, budget, minimum=8, quadric=False):
    if not triangles.size or not np.isfinite(triangles).all():
        raise ValueError("STL must contain finite triangle coordinates")
    points = triangles.reshape(-1, 3)
    lo, hi = points.min(axis=0), points.max(axis=0)
    span = (hi - lo).max()
    if span == 0:
        raise ValueError("STL has zero extent")
    points = (points - lo) / span
    vertices, inverse = np.unique(points.round(6), axis=0, return_inverse=True)
    vertices, faces = clean(vertices, inverse.reshape(-1, 3), minimum)
    if len(faces) <= budget:
        return vertices, faces

    if quadric:
        import pyfqmr

        simplifier = pyfqmr.Simplify()
        simplifier.setMesh(vertices, faces)
        simplifier.simplify_mesh(target_count=budget, aggressiveness=5, preserve_border=True, verbose=False)
        vertices, faces, _ = simplifier.getMesh()
        vertices, faces = clean(vertices, faces, minimum)
        if len(faces) > budget:
            raise ValueError("quadric simplification could not reach the requested budget")
        return vertices, faces

    # Merge vertices in progressively coarser cells, placing each at its centroid.
    best = None
    low, high = 1, 1024
    while low <= high:
        resolution = (low + high) // 2
        _, groups = np.unique(np.floor(vertices * resolution + 0.5), axis=0, return_inverse=True)
        counts = np.bincount(groups)
        centroids = np.column_stack([np.bincount(groups, weights=axis) / counts for axis in vertices.T])
        candidate = clean(centroids, groups[faces], minimum)
        if len(candidate[1]) <= budget:
            if len(candidate[1]) and (best is None or len(candidate[1]) > len(best[1])):
                best = candidate
            low = resolution + 1
        else:
            high = resolution - 1
    if best is None:
        raise ValueError("triangle budget too small for this mesh and component threshold")
    return best


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--triangles", type=int, required=True)
    parser.add_argument("--min-component", type=int, default=8)
    parser.add_argument("--scale", type=float, default=2.0, help="longest dimension of the output")
    parser.add_argument("--quadric", action="store_true", help="use quadric edge collapse (requires pyfqmr)")
    parser.add_argument("--pose", choices=("stl", "z-up", "a320neo"), default="stl",
                        help="orient a Z-up mesh or align the A320neo for the slide renderer")
    args = parser.parse_args()
    if min(args.triangles, args.min_component, args.scale) <= 0:
        parser.error("triangle budget, component threshold and scale must be positive")
    triangles = read_stl(args.input)
    vertices, faces = simplify(triangles, args.triangles, args.min_component, args.quadric)
    if not len(faces):
        parser.error("no faces survived cleanup")
    lo, hi = vertices.min(axis=0), vertices.max(axis=0)
    vertices = (vertices - (lo + hi) / 2) * (args.scale / (hi - lo).max())
    if args.pose == "z-up":
        vertices = vertices[:, [0, 2, 1]] * [1, 1, -1]
    elif args.pose == "a320neo":
        vertices = vertices[:, [1, 2, 0]]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w") as out:
        for x, y, z in vertices:
            out.write(f"v {x:.8f} {y:.8f} {z:.8f}\n")
        for a, b, c in faces + 1:
            out.write(f"f {a} {b} {c}\n")
    print(f"{args.output.name}: {len(triangles)} -> {len(faces)} triangles")


if __name__ == "__main__":
    main()
