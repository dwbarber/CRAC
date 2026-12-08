#!/usr/bin/env python3
"""crac_vox.py: MagicaVoxel (.vox) reader, writer, face-culled mesher, and BVH2 bridge.

Reads standard MagicaVoxel v150 binary files (VOX header + MAIN, SIZE, XYZI, RGBA chunks),
performs neighbor face culling (only emitting faces adjacent to empty voxels; 2 CCW outward
triangles per exposed face = up to 12 triangles per isolated voxel), and outputs (verts, tris)
arrays directly compatible with tools/crac_bvh.py as well as OBJ/JSON exports.

Also provides a pure-Python .vox encoder/writer and original procedural test scenes
(pyramid, room, arch) so the .vox -> face-cull -> BVH2 -> ray-trace pipeline can be
exercised without any third-party assets.

Usage:
  crac_vox.py SCENE.vox [--obj OUT.obj] [--json OUT.json] [--bvh PREFIX] [--stats]
  crac_vox.py --gen pyramid|room|arch [--write-vox OUT.vox] [--obj OUT.obj] [--bvh PREFIX] [--stats]
"""
import argparse
import json
import struct
import sys
from pathlib import Path
from typing import NamedTuple
import numpy as np

VOX_MAGIC = b"VOX "
VOX_VERSION = 150

# 6 axis-aligned faces: (dx, dy, dz, (c0, c1, c2, c3)) with unit outward CCW winding.
_FACES = (
    (-1, 0, 0, ((0, 0, 0), (0, 0, 1), (0, 1, 1), (0, 1, 0))),
    ( 1, 0, 0, ((1, 0, 0), (1, 1, 0), (1, 1, 1), (1, 0, 1))),
    ( 0,-1, 0, ((0, 0, 0), (1, 0, 0), (1, 0, 1), (0, 0, 1))),
    ( 0, 1, 0, ((0, 1, 0), (0, 1, 1), (1, 1, 1), (1, 1, 0))),
    ( 0, 0,-1, ((0, 0, 0), (0, 1, 0), (1, 1, 0), (1, 0, 0))),
    ( 0, 0, 1, ((0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1))),
)


class VoxModel(NamedTuple):
    size: tuple           # (sx, sy, sz) uint32 dimensions
    voxels: np.ndarray    # (N, 4) uint8 rows: (x, y, z, color_index 1..255)


class VoxFile(NamedTuple):
    version: int
    models: list          # list[VoxModel]
    palette: np.ndarray   # (256, 4) uint8 RGBA; palette[color_index] for 1..255, palette[0] = 0


class VoxMesh(NamedTuple):
    verts: np.ndarray       # (V, 3) float64
    tris: np.ndarray        # (M, 3) int64
    tri_colors: np.ndarray  # (M,) uint8 (.vox color index per triangle)
    tri_normals: np.ndarray # (M, 3) float64 (unit outward face normal per triangle)
    palette: np.ndarray     # (256, 4) uint8 RGBA
    voxel_count: int        # unique occupied voxels


def default_palette() -> np.ndarray:
    """Deterministic 256-entry RGBA palette used when a .vox file has no RGBA chunk.
    Index 0 is empty (0,0,0,0); 1..216 is a 6x6x6 RGB cube; 217..255 is a grey ramp."""
    pal = np.zeros((256, 4), dtype=np.uint8)
    idx = 1
    levels = (0, 51, 102, 153, 204, 255)
    for r in levels:
        for g in levels:
            for b in levels:
                pal[idx] = (r, g, b, 255)
                idx += 1
    for i in range(idx, 256):
        v = int(round((i - idx) * 255.0 / max(255 - idx, 1)))
        pal[i] = (v, v, v, 255)
    return pal


# ---------------------------------------------------------------- .vox reader
def _iter_chunks(data: bytes, start: int, end: int):
    pos = start
    while pos < end:
        if pos + 12 > end:
            raise ValueError(f"truncated chunk header at byte {pos}")
        cid = data[pos:pos + 4]
        content_sz, child_sz = struct.unpack_from("<II", data, pos + 4)
        c_start = pos + 12
        c_end = c_start + content_sz
        ch_end = c_end + child_sz
        if ch_end > end:
            raise ValueError(f"chunk {cid!r} at {pos} extends past end ({ch_end} > {end})")
        yield cid, data[c_start:c_end], c_end, ch_end
        pos = ch_end


def parse_vox(data: bytes) -> VoxFile:
    """Parse raw MagicaVoxel .vox bytes into a VoxFile."""
    if len(data) < 20 or data[:4] != VOX_MAGIC:
        raise ValueError("not a MagicaVoxel .vox file (missing 'VOX ' header)")
    (version,) = struct.unpack_from("<I", data, 4)
    roots = list(_iter_chunks(data, 8, len(data)))
    if not roots or roots[0][0] != b"MAIN":
        raise ValueError("missing root MAIN chunk")
    _, _, ch_start, ch_end = roots[0]

    models = []
    pending_size = None
    palette = default_palette()

    for cid, content, _, _ in _iter_chunks(data, ch_start, ch_end):
        if cid == b"SIZE":
            if len(content) != 12:
                raise ValueError(f"SIZE chunk must be 12 bytes, got {len(content)}")
            pending_size = struct.unpack("<III", content)
        elif cid == b"XYZI":
            if len(content) < 4:
                raise ValueError("truncated XYZI chunk")
            (n,) = struct.unpack_from("<I", content, 0)
            need = 4 + 4 * n
            if len(content) < need:
                raise ValueError(f"XYZI chunk truncated: need {need} B for {n} voxels, got {len(content)}")
            vox = np.frombuffer(content[4:need], dtype=np.uint8).reshape(n, 4).copy()
            if pending_size is None:
                size = tuple(int(vox[:, a].max()) + 1 for a in range(3)) if n else (0, 0, 0)
            else:
                size = pending_size
                pending_size = None
            models.append(VoxModel(size=size, voxels=vox))
        elif cid == b"RGBA":
            if len(content) != 1024:
                raise ValueError(f"RGBA chunk must be 1024 bytes, got {len(content)}")
            raw = np.frombuffer(content, dtype=np.uint8).reshape(256, 4)
            palette = np.zeros((256, 4), dtype=np.uint8)
            # Per MagicaVoxel spec, RGBA entries 0..254 map to color indices 1..255.
            palette[1:256] = raw[0:255]
        # Other standard chunks (PACK, nTRN, nGRP, nSHP, MATL, LAYR, rOBJ, etc.) are skipped.

    return VoxFile(version=version, models=models, palette=palette)


def read_vox(path) -> VoxFile:
    """Read a MagicaVoxel .vox file from disk."""
    return parse_vox(Path(path).read_bytes())


# ---------------------------------------------------------------- .vox writer
def _chunk(cid: bytes, content: bytes = b"", children: bytes = b"") -> bytes:
    assert len(cid) == 4
    return cid + struct.pack("<II", len(content), len(children)) + content + children


def encode_vox(voxels=None, size=None, palette=None, models=None) -> bytes:
    """Encode voxels (or a list of (size, voxels) models) into MagicaVoxel v150 .vox bytes."""
    if models is None:
        if voxels is None:
            raise ValueError("provide either voxels or models")
        arr = np.asarray(voxels, dtype=np.int64).reshape(-1, 4)
        if size is None:
            size = tuple(int(arr[:, a].max()) + 1 for a in range(3)) if len(arr) else (1, 1, 1)
        model_list = [(tuple(int(s) for s in size), arr)]
    else:
        model_list = [(tuple(int(s) for s in sz), np.asarray(vx, dtype=np.int64).reshape(-1, 4))
                      for sz, vx in models]

    children = bytearray()
    if len(model_list) > 1:
        children += _chunk(b"PACK", struct.pack("<I", len(model_list)))

    for sz, arr in model_list:
        sx, sy, szz = sz
        if not (0 <= sx <= 256 and 0 <= sy <= 256 and 0 <= szz <= 256):
            raise ValueError(f"model size {sz} exceeds MagicaVoxel uint8 coordinate range (<=256)")
        if len(arr):
            if (arr[:, :3] < 0).any() or (arr[:, 0] >= sx).any() or (arr[:, 1] >= sy).any() or (arr[:, 2] >= szz).any():
                raise ValueError(f"voxel coordinates out of bounds for size {sz}")
            if (arr[:, 3] < 1).any() or (arr[:, 3] > 255).any():
                raise ValueError("voxel color_index must be in 1..255")
        u8 = arr.astype(np.uint8)
        children += _chunk(b"SIZE", struct.pack("<III", sx, sy, szz))
        children += _chunk(b"XYZI", struct.pack("<I", len(u8)) + u8.tobytes())

    if palette is not None:
        pal = np.asarray(palette, dtype=np.uint8)
        if pal.shape != (256, 4):
            raise ValueError(f"palette must have shape (256, 4), got {pal.shape}")
        raw = np.zeros((256, 4), dtype=np.uint8)
        raw[0:255] = pal[1:256]
        children += _chunk(b"RGBA", raw.tobytes())

    return VOX_MAGIC + struct.pack("<I", VOX_VERSION) + _chunk(b"MAIN", b"", bytes(children))


def write_vox(path, voxels=None, size=None, palette=None, models=None) -> bytes:
    """Write a MagicaVoxel v150 .vox file to disk and return the encoded bytes."""
    blob = encode_vox(voxels=voxels, size=size, palette=palette, models=models)
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(blob)
    return blob


# ---------------------------------------------------------------- face-culled mesher
def vox_to_mesh(vox, model_index: int = 0, scale: float = 1.0,
                center: bool = False, y_up: bool = False) -> VoxMesh:
    """Convert a VoxFile, VoxModel, or (N, 4) voxel array into a face-culled VoxMesh.

    Only faces whose adjacent neighbor cell is empty are emitted (2 CCW outward triangles per
    exposed face, so an isolated voxel produces 12 triangles and 8 shared vertices).
    If model_index == -1 on a multi-model VoxFile, all models are merged into one occupancy grid.
    """
    if isinstance(vox, VoxFile):
        palette = vox.palette.copy()
        if not vox.models:
            return VoxMesh(np.zeros((0, 3), float), np.zeros((0, 3), np.int64),
                           np.zeros((0,), np.uint8), np.zeros((0, 3), float), palette, 0)
        if model_index == -1:
            size = tuple(max(m.size[a] for m in vox.models) for a in range(3))
            voxels = np.vstack([m.voxels for m in vox.models if len(m.voxels)]) \
                if any(len(m.voxels) for m in vox.models) else np.zeros((0, 4), np.uint8)
        else:
            if not 0 <= model_index < len(vox.models):
                raise IndexError(f"model_index {model_index} out of range (0..{len(vox.models) - 1})")
            m = vox.models[model_index]
            size, voxels = m.size, m.voxels
    elif isinstance(vox, VoxModel):
        palette = default_palette()
        size, voxels = vox.size, vox.voxels
    else:
        palette = default_palette()
        voxels = np.asarray(vox, dtype=np.int64).reshape(-1, 4)
        size = tuple(int(voxels[:, a].max()) + 1 for a in range(3)) if len(voxels) else (0, 0, 0)

    voxels = np.asarray(voxels, dtype=np.int64).reshape(-1, 4)
    # Ignore color_index == 0 if any malformed file contains empty markers.
    if len(voxels):
        voxels = voxels[voxels[:, 3] > 0]
    if not len(voxels):
        return VoxMesh(np.zeros((0, 3), float), np.zeros((0, 3), np.int64),
                       np.zeros((0,), np.uint8), np.zeros((0, 3), float), palette, 0)

    sx = max(int(size[0]), int(voxels[:, 0].max()) + 1)
    sy = max(int(size[1]), int(voxels[:, 1].max()) + 1)
    sz = max(int(size[2]), int(voxels[:, 2].max()) + 1)

    grid = np.zeros((sx + 2, sy + 2, sz + 2), dtype=np.uint8)
    grid[voxels[:, 0] + 1, voxels[:, 1] + 1, voxels[:, 2] + 1] = voxels[:, 3].astype(np.uint8)
    occ = grid[1:-1, 1:-1, 1:-1] > 0
    voxel_count = int(occ.sum())

    quad_corners = []
    quad_colors = []
    quad_normals = []

    for dx, dy, dz, corners in _FACES:
        nbr = grid[1 + dx:1 + dx + sx, 1 + dy:1 + dy + sy, 1 + dz:1 + dz + sz] > 0
        xs, ys, zs = np.nonzero(occ & ~nbr)
        nf = len(xs)
        if not nf:
            continue
        cols = grid[xs + 1, ys + 1, zs + 1]
        base = np.stack([xs, ys, zs], axis=1)                        # (nf, 3)
        c_arr = np.empty((nf, 4, 3), dtype=np.int64)
        for k, (ox, oy, oz) in enumerate(corners):
            c_arr[:, k, 0] = base[:, 0] + ox
            c_arr[:, k, 1] = base[:, 1] + oy
            c_arr[:, k, 2] = base[:, 2] + oz
        quad_corners.append(c_arr)
        quad_colors.append(cols)
        nrm = np.empty((nf, 3), dtype=np.float64)
        nrm[:, 0], nrm[:, 1], nrm[:, 2] = float(dx), float(dy), float(dz)
        quad_normals.append(nrm)

    all_corners = np.concatenate(quad_corners, axis=0)               # (F, 4, 3)
    all_colors = np.concatenate(quad_colors, axis=0)                 # (F,)
    all_normals = np.concatenate(quad_normals, axis=0)               # (F, 3)

    flat = all_corners.reshape(-1, 3)
    keys = (flat[:, 0] * (sy + 1) + flat[:, 1]) * (sz + 1) + flat[:, 2]
    uniq_keys, inv = np.unique(keys, return_inverse=True)
    vz = uniq_keys % (sz + 1)
    rem = uniq_keys // (sz + 1)
    vy = rem % (sy + 1)
    vx = rem // (sy + 1)
    verts = np.stack([vx, vy, vz], axis=1).astype(np.float64)

    qidx = inv.reshape(-1, 4)                                        # (F, 4)
    t0 = qidx[:, [0, 1, 2]]
    t1 = qidx[:, [0, 2, 3]]
    tris = np.empty((len(qidx) * 2, 3), dtype=np.int64)
    tris[0::2] = t0
    tris[1::2] = t1

    tri_colors = np.repeat(all_colors, 2)
    tri_normals = np.repeat(all_normals, 2, axis=0)

    if y_up:
        # Right-handed rotation: (x, y, z) -> (x, z, -y), det = +1 (preserves CCW outward normals).
        verts = np.stack([verts[:, 0], verts[:, 2], -verts[:, 1]], axis=1)
        tri_normals = np.stack([tri_normals[:, 0], tri_normals[:, 2], -tri_normals[:, 1]], axis=1)
    if scale != 1.0:
        verts = verts * float(scale)
    if center and len(verts):
        verts = verts - (verts.min(0) + verts.max(0)) * 0.5

    return VoxMesh(verts=verts, tris=tris, tri_colors=tri_colors,
                   tri_normals=tri_normals, palette=palette, voxel_count=voxel_count)


# ---------------------------------------------------------------- procedural test scenes
def _scene_palette() -> np.ndarray:
    pal = default_palette()
    named = {
        1: (220, 210, 190, 255),  # warm limestone
        2: (190, 150, 100, 255),  # sandstone
        3: (175,  95,  65, 255),  # terracotta
        4: (230, 185,  60, 255),  # gold
        5: ( 60, 175, 115, 255),  # emerald
        6: (205,  55,  55, 255),  # red wall
        7: ( 55, 165,  75, 255),  # green wall
        8: ( 65, 115, 205, 255),  # cobalt blue
        9: (235, 235, 235, 255),  # white
        10: (110, 115, 125, 255), # slate grey
    }
    for k, rgba in named.items():
        pal[k] = rgba
    return pal


def scene_pyramid(base: int = 9):
    """Original stepped pyramid / ziggurat scene -> (voxels, size, palette)."""
    if base < 3 or base % 2 == 0:
        raise ValueError("pyramid base must be an odd integer >= 3")
    layers = (base + 1) // 2
    voxels = []
    for z in range(layers):
        c = min(1 + z, 5)
        for x in range(z, base - z):
            for y in range(z, base - z):
                voxels.append((x, y, z, c))
    return np.array(voxels, dtype=np.uint8), (base, base, layers), _scene_palette()


def scene_room(size: int = 10):
    """Original open-front Cornell-style voxel room with two interior blocks -> (voxels, size, palette)."""
    if size < 6:
        raise ValueError("room size must be >= 6")
    voxels = []
    # Floor (z=0), ceiling (z=size-1), back wall (y=size-1), left wall (x=0, red), right wall (x=size-1, green)
    for x in range(size):
        for y in range(size):
            voxels.append((x, y, 0, 9))
            voxels.append((x, y, size - 1, 9))
    for x in range(size):
        for z in range(1, size - 1):
            voxels.append((x, size - 1, z, 9))
    for y in range(size - 1):
        for z in range(1, size - 1):
            voxels.append((0, y, z, 6))
            voxels.append((size - 1, y, z, 7))
    # Tall pillar on left-back + short pedestal on right-front
    for x in range(2, 4):
        for y in range(size - 4, size - 2):
            for z in range(1, size - 3):
                voxels.append((x, y, z, 8))
    for x in range(size - 4, size - 2):
        for y in range(2, 4):
            for z in range(1, 3):
                voxels.append((x, y, z, 4))
    return np.array(voxels, dtype=np.uint8), (size, size, size), _scene_palette()


def scene_arch(width: int = 9, depth: int = 3, height: int = 7):
    """Original hollow stone archway with open central passage -> (voxels, size, palette)."""
    if width < 5 or depth < 1 or height < 5:
        raise ValueError("arch dimensions must be at least (5, 1, 5)")
    voxels = []
    for y in range(depth):
        # Stepped base plinth
        for x in range(width):
            voxels.append((x, y, 0, 10))
        # Two vertical columns (2 voxels wide on each side when width >= 7, else 1)
        col_w = 2 if width >= 7 else 1
        for z in range(1, height - 2):
            for x in range(col_w):
                voxels.append((x, y, z, 1))
                voxels.append((width - 1 - x, y, z, 1))
        # Inner corbel stones at z = height - 3
        if width - 2 * col_w >= 3:
            voxels.append((col_w, y, height - 3, 2))
            voxels.append((width - 1 - col_w, y, height - 3, 2))
        # Spanning lintel and capstone crown
        for x in range(width):
            voxels.append((x, y, height - 2, 2))
        for x in range(1, width - 1):
            voxels.append((x, y, height - 1, 4 if x == width // 2 else 3))
    return np.array(voxels, dtype=np.uint8), (width, depth, height), _scene_palette()


SCENES = {
    "pyramid": scene_pyramid,
    "room": scene_room,
    "arch": scene_arch,
}


# ---------------------------------------------------------------- exporters & BVH bridge
def write_obj(path, verts, tris) -> None:
    """Write a face-culled mesh as Wavefront OBJ (1-based vertex indices, readable by crac_bvh.py)."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w") as f:
        f.write("# Generated by tools/crac_vox.py\n")
        for x, y, z in verts:
            f.write(f"v {x:.6g} {y:.6g} {z:.6g}\n")
        for a, b, c in tris:
            f.write(f"f {int(a) + 1} {int(b) + 1} {int(c) + 1}\n")


def write_json(path, mesh: VoxMesh) -> None:
    """Write mesh geometry, per-triangle color indices, and used palette RGBA entries to JSON."""
    used = sorted(set(int(c) for c in mesh.tri_colors.tolist()))
    doc = {
        "voxel_count": mesh.voxel_count,
        "verts": mesh.verts.tolist(),
        "tris": mesh.tris.tolist(),
        "tri_colors": mesh.tri_colors.tolist(),
        "tri_normals": mesh.tri_normals.tolist(),
        "palette": {str(c): mesh.palette[c].tolist() for c in used},
    }
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(doc))


def build_bvh(mesh: VoxMesh, max_leaf: int = 4, bins: int = 16):
    """Build and validate a quantized BVH2 using tools/crac_bvh.py."""
    tools_dir = str(Path(__file__).resolve().parent)
    if tools_dir not in sys.path:
        sys.path.insert(0, tools_dir)
    import crac_bvh
    bvh = crac_bvh.build(mesh.verts, mesh.tris, max_leaf=max_leaf, bins=bins)
    quant = crac_bvh.quantize(bvh, *crac_bvh.fit_grid(mesh.verts))
    depth = crac_bvh.validate(bvh, mesh.verts, mesh.tris, quant, max_leaf=max_leaf, max_depth=1 << 30)
    return bvh, quant, depth


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("input", nargs="?", help="input MagicaVoxel .vox file")
    ap.add_argument("--gen", choices=sorted(SCENES), help="generate an original procedural voxel scene")
    ap.add_argument("--write-vox", type=Path, help="write the scene as a .vox file")
    ap.add_argument("--model", type=int, default=0, help="model index for multi-model .vox (-1 = merge all)")
    ap.add_argument("--scale", type=float, default=1.0, help="voxel edge length (default 1.0)")
    ap.add_argument("--center", action="store_true", help="center mesh bounding box around origin")
    ap.add_argument("--y-up", action="store_true", help="convert Z-up (.vox) to Y-up (x, z, -y)")
    ap.add_argument("--obj", type=Path, help="export face-culled mesh as Wavefront OBJ")
    ap.add_argument("--json", type=Path, help="export mesh and colors as JSON")
    ap.add_argument("--bvh", help="write PREFIX.nodes / PREFIX.tris using crac_bvh (provisional layout)")
    ap.add_argument("--max-leaf", type=int, default=4, help="BVH max triangles per leaf (default 4)")
    ap.add_argument("--bins", type=int, default=16, help="BVH SAH bin count (default 16)")
    ap.add_argument("--stats", action="store_true", help="build BVH2 and trace primary rays from +z")
    ap.add_argument("--res", type=int, default=32, help="ray grid size for --stats (default 32)")
    a = ap.parse_args(argv)

    if bool(a.input) == bool(a.gen):
        print("crac_vox: specify either an input .vox file or --gen NAME", file=sys.stderr)
        return 1

    try:
        if a.gen:
            voxels, size, pal = SCENES[a.gen]()
            blob = encode_vox(voxels, size=size, palette=pal)
            if a.write_vox:
                a.write_vox.parent.mkdir(parents=True, exist_ok=True)
                a.write_vox.write_bytes(blob)
            vox = parse_vox(blob)
            label = f"gen:{a.gen}"
        else:
            vox = read_vox(a.input)
            if a.write_vox:
                write_vox(a.write_vox, models=[(m.size, m.voxels) for m in vox.models], palette=vox.palette)
            label = a.input
        mesh = vox_to_mesh(vox, model_index=a.model, scale=a.scale, center=a.center, y_up=a.y_up)
    except (OSError, ValueError, IndexError) as e:
        print(f"crac_vox: {e}", file=sys.stderr)
        return 1

    naive_tris = mesh.voxel_count * 12
    culled_pct = (100.0 * (naive_tris - len(mesh.tris)) / naive_tris) if naive_tris else 0.0
    print(f"{label}: {mesh.voxel_count} voxels -> {len(mesh.verts)} verts, {len(mesh.tris)} tris "
          f"(culled {culled_pct:.1f}% of {naive_tris})")

    if a.obj:
        write_obj(a.obj, mesh.verts, mesh.tris)
    if a.json:
        write_json(a.json, mesh)

    if a.bvh or a.stats:
        tools_dir = str(Path(__file__).resolve().parent)
        if tools_dir not in sys.path:
            sys.path.insert(0, tools_dir)
        import crac_bvh
        bvh, quant, depth = build_bvh(mesh, max_leaf=a.max_leaf, bins=a.bins)
        print(f"BVH2: {len(bvh.nodes)} nodes ({len(bvh.nodes) * 32} B), depth {depth}, "
              f"SAH cost {crac_bvh.sah_cost(bvh):.2f}")
        if a.bvh:
            nb, tb = crac_bvh.serialize(bvh, quant, mesh.verts, mesh.tris)
            Path(a.bvh + ".nodes").write_bytes(nb)
            Path(a.bvh + ".tris").write_bytes(tb)
        if a.stats and len(mesh.tris):
            nv = nt = nh = 0
            for o, dr in crac_bvh.camera_rays(mesh.verts, a.res):
                h, v, t = crac_bvh.trace(bvh, mesh.verts, mesh.tris, o, dr)
                nv, nt, nh = nv + v, nt + t, nh + (h is not None)
            r = a.res * a.res
            print(f"{r} primary rays: {nh} hits, avg {nv / r:.2f} nodes, avg {nt / r:.2f} tri tests")
    return 0


if __name__ == "__main__":
    sys.exit(main())
