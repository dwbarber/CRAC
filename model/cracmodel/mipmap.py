"""Bit-exact golden model for addon/16-mipmaps (per-triangle LOD + 4bpp mip chain)."""
from __future__ import annotations

import numpy as np

MIP_OFFSETS = (0x0000, 0x8000, 0xA000, 0xA800)
MIP_SIZES = (256, 128, 64, 32)
MIP_CHAIN_BYTES = 0xAA00  # 43,520 B (+32.8% over 32,768 B LOD 0)


def downsample_2x(img: np.ndarray) -> np.ndarray:
    """2x2 box average on 4-bit palette indices (rounded to nearest int in 0..15)."""
    h, w = img.shape
    blk = img.astype(np.int32).reshape(h // 2, 2, w // 2, 2)
    return ((blk.sum(axis=(1, 3)) + 2) // 4).astype(np.uint8) & 0xF


def pack_level_4bpp(img: np.ndarray, tiled: bool = False) -> bytes:
    """Pack an (S, S) 4bpp texture level linearly or in 4x4 tiles (8 B/tile)."""
    s = img.shape[0]
    assert img.shape == (s, s) and s % 4 == 0
    if not tiled:
        lo = img[:, 0::2] & 0xF
        hi = (img[:, 1::2] & 0xF) << 4
        return (lo | hi).astype(np.uint8).tobytes()
    out = bytearray((s * s) // 2)
    pos = 0
    for ty in range(0, s, 4):
        for tx in range(0, s, 4):
            for ry in range(4):
                row = img[ty + ry, tx : tx + 4]
                out[pos] = int((row[0] & 0xF) | ((row[1] & 0xF) << 4))
                out[pos + 1] = int((row[2] & 0xF) | ((row[3] & 0xF) << 4))
                pos += 2
    return bytes(out)


def build_mip_chain(tex256: np.ndarray, tiled: bool = False) -> tuple[bytes, list[np.ndarray]]:
    """Build 4-level (256, 128, 64, 32) packed 4bpp mip chain matching tex_fetch.sv offsets."""
    levels = [tex256.astype(np.uint8) & 0xF]
    for _ in range(3):
        levels.append(downsample_2x(levels[-1]))
    buf = bytearray(MIP_CHAIN_BYTES)
    for lod, lvl in enumerate(levels):
        packed = pack_level_4bpp(lvl, tiled=tiled)
        off = MIP_OFFSETS[lod]
        buf[off : off + len(packed)] = packed
    return bytes(buf), levels


def select_lod(gxu: int, gyu: int, gxv: int, gyv: int, max_lod: int = 3, lod_bias: int = 0) -> int:
    """Per-triangle mip LOD from raster_top plane derivatives (1 texel/px = 1<<20)."""
    rho = max(abs(gxu), abs(gyu), abs(gxv), abs(gyv))
    if rho >= (8 << 20):
        raw = 3
    elif rho >= (4 << 20):
        raw = 2
    elif rho >= (2 << 20):
        raw = 1
    else:
        raw = 0
    lod = raw + lod_bias
    return max(0, min(max_lod & 3, lod))


def sample_mip_chain(chain: bytes, u: int, v: int, lod: int, tiled: bool = False) -> int:
    """Bit-exact 4bpp texel fetch from packed mip chain matching tex_fetch.sv."""
    lod = max(0, min(3, lod))
    mu = (u & 0xFF) >> lod
    mv = (v & 0xFF) >> lod
    s = MIP_SIZES[lod]
    off = MIP_OFFSETS[lod]
    if not tiled:
        b = chain[off + mv * (s // 2) + (mu >> 1)]
        return (b >> 4) & 0xF if (mu & 1) else (b & 0xF)
    tx, ty = mu >> 2, mv >> 2
    lx, ly = mu & 3, mv & 3
    tile_idx = ty * (s // 4) + tx
    b = chain[off + tile_idx * 8 + ly * 2 + (lx >> 1)]
    return (b >> 4) & 0xF if (lx & 1) else (b & 0xF)


def checker_texture(period: int = 1, lo: int = 0, hi: int = 15) -> np.ndarray:
    """256x256 4bpp checkerboard with `period`-texel squares (high frequency for period=1)."""
    yy, xx = np.mgrid[0:256, 0:256]
    sel = ((xx // period) ^ (yy // period)) & 1
    return np.where(sel == 1, hi, lo).astype(np.uint8)


def receding_quad_records(z: float = 0.5):
    """Strongly foreshortened textured quad (far edge 60 px wide at y=16, near edge 300 px at
    y=200, UV 0..255 over the full quad) as two OP_TRI records: [far triangle, near triangle].
    Shared by the model tests and tb/mipmap so both render exactly the same scene."""
    from . import fixed, record
    def vtx(x, y, u, v):
        return record.Vertex(fixed.s11_4(x), fixed.s11_4(y), fixed.u0_16(z), 0, u, v)
    fl, fr = vtx(130, 16, 0x0000, 0x0000), vtx(190, 16, 0xFF00, 0x0000)
    nl, nr = vtx(10, 200, 0x0000, 0xFF00), vtx(310, 200, 0xFF00, 0xFF00)
    h_far = record.Header(pal_base=0, has_uv=True, shader=True, z_test=False, z_write=False, tri_id=1)
    h_near = record.Header(pal_base=0, has_uv=True, shader=True, z_test=False, z_write=False, tri_id=2)
    return [(h_far, [fl, fr, nl]), (h_near, [fr, nr, nl])]


TEXEL_PROG = bytes([0xC4, 0xC0])   # shader program: output the fetched texel (length 2)
