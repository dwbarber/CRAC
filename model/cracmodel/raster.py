"""Rasterizer golden model, bit-exact reference for rtl/raster/raster_top.sv.

Integer algorithm (matched bit-exact with the RTL):

  Vertices: X, Y s11.4 (1/16 px), Z u0.16, I u0.8. Pixel (x, y) has its centre at
  (16x+8, 16y+8). y points down.

  area2 = (X1-X0)(Y2-Y0) - (Y1-Y0)(X2-X0). If 0: drop. If < 0: drop when cull_back, else
  swap v1/v2. So area2 > 0, which is clockwise on screen.

  bbox: xmin = ceil((minX-8)/16) = (minX + 7) >> 4,  xmax = (maxX - 8) >> 4 (floor),
  clamped to the screen; empty -> drop.

  Edges a->b in (0->1, 1->2, 2->0):
    E(P) = (Xb-Xa)(Py-Ya) - (Yb-Ya)(Px-Xa) + bias
    bias = 0 for a top-left edge (dy < 0, or dy == 0 and dx > 0), else -1.
    Pixel inside iff all three E >= 0.

  Planes for A in {Z, I} (I constant when not gouraud):
    gx = sat32(tdiv(((A1-A0)(Y2-Y0) - (A2-A0)(Y1-Y0)) << (4 + F), area2))
    gy = sat32(tdiv(((A2-A0)(X1-X0) - (A1-A0)(X2-X0)) << (4 + F), area2))
    org = (A0 << F) + ((gx (Pcx0 - X0) + gy (Pcy0 - Y0)) >> 4)       (floor shift)
    A(x, y) = org + (x - xmin) gx + (y - ymin) gy,  F = 12
    Z16 = clamp(A >> F, 0, 65535), Z8 = Z16 >> 8;   I8 = clamp(A >> F, 0, 255)

  U/V slot (Stage B seam, raster UV_EN = 1 only): for has_uv records, U and V (u8.8) get
  planes exactly like Z; U16 = clamp(A >> F, 0, 65535) and the shader reads U16 >> 8. With
  UV_EN = 0, or without has_uv, the shader's u/v read 0.

  Per pixel: pass = !z_test || Z8 < zbuf. On pass: zbuf = Z8 (if z_write), color = shade.
  shade: L = 2^(ramp_log2+1), d = bayer4[y&3][x&3]*16 + 8 if dither else 128,
         level = min((I8*(L-1) + d) >> 8, L-1), index = (pal_base + level) & 15.
"""
import numpy as np
from . import record, shader, mipmap
from .frame import W, H

F = 12
BAYER4 = np.array([[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]], dtype=np.int64)
BAYER2 = np.array([[0, 2], [3, 1]], dtype=np.int64)
S32_MAX, S32_MIN = (1 << 31) - 1, -(1 << 31)

def s16(v):
    v &= 0xFFFF
    return v - 0x10000 if v & 0x8000 else v

def tdiv(n, d):
    """Signed division truncating toward zero (as the RTL's sign-magnitude divider)."""
    q = abs(n) // abs(d)
    return q if (n >= 0) == (d > 0) else -q

def sat32(v):
    return max(S32_MIN, min(S32_MAX, v))

def plane(a0, a1, a2, X, Y, area2, xmin, ymin):
    dX1, dY1, dX2, dY2 = X[1] - X[0], Y[1] - Y[0], X[2] - X[0], Y[2] - Y[0]
    dA1, dA2 = a1 - a0, a2 - a0
    gx = sat32(tdiv((dA1 * dY2 - dA2 * dY1) << (4 + F), area2))
    gy = sat32(tdiv((dA2 * dX1 - dA1 * dX2) << (4 + F), area2))
    pcx0, pcy0 = 16 * xmin + 8, 16 * ymin + 8
    org = (a0 << F) + ((gx * (pcx0 - X[0]) + gy * (pcy0 - Y[0])) >> 4)
    return org, gx, gy

def setup(h, vs):
    """Return None (dropped) or a dict with everything the RTL computes in setup."""
    X = [s16(v.x) for v in vs]; Y = [s16(v.y) for v in vs]
    Z = [v.z & 0xFFFF for v in vs]; I = [v.i & 0xFF for v in vs]
    U = [v.u & 0xFFFF for v in vs]; V = [v.v & 0xFFFF for v in vs]
    area2 = (X[1] - X[0]) * (Y[2] - Y[0]) - (Y[1] - Y[0]) * (X[2] - X[0])
    if area2 == 0:
        return None
    if area2 < 0:
        if h.cull_back:
            return None
        for L in (X, Y, Z, I, U, V):
            L[1], L[2] = L[2], L[1]
        area2 = -area2
    xmin = max(0, (min(X) + 7) >> 4); xmax = min(W - 1, (max(X) - 8) >> 4)
    ymin = max(0, (min(Y) + 7) >> 4); ymax = min(H - 1, (max(Y) - 8) >> 4)
    if xmin > xmax or ymin > ymax:
        return None
    edges = []
    for a, b in ((0, 1), (1, 2), (2, 0)):
        dx, dy = X[b] - X[a], Y[b] - Y[a]
        bias = 0 if (dy < 0 or (dy == 0 and dx > 0)) else -1
        e0 = dx * (16 * ymin + 8 - Y[a]) - dy * (16 * xmin + 8 - X[a]) + bias
        edges.append((e0, -16 * dy, 16 * dx))          # value at (xmin,ymin), step x, step y
    z = plane(Z[0], Z[1], Z[2], X, Y, area2, xmin, ymin)
    i = plane(I[0], I[1], I[2], X, Y, area2, xmin, ymin) if h.gouraud else (I[0] << F, 0, 0)
    u = plane(U[0], U[1], U[2], X, Y, area2, xmin, ymin) if h.has_uv else (0, 0, 0)
    v = plane(V[0], V[1], V[2], X, Y, area2, xmin, ymin) if h.has_uv else (0, 0, 0)
    return dict(xmin=xmin, xmax=xmax, ymin=ymin, ymax=ymax, edges=edges, z=z, i=i, u=u, v=v, area2=area2)

def shade_index(h, i8, xs, ys, bayer2=False):
    L = 1 << (h.ramp_log2 + 1)
    if h.dither:
        d = BAYER2[ys & 1, xs & 1] * 64 + 32 if bayer2 else BAYER4[ys & 3, xs & 3] * 16 + 8
    else:
        d = 128
    level = np.minimum((i8 * (L - 1) + d) >> 8, L - 1)
    return (h.pal_base + level) & 15

def tile_texture_4bpp(linear_32k: bytes) -> bytes:
    """Convert linear 256x256 4bpp texture (v<<7 | u>>1) to 4x4 tiled layout (8 B/tile)."""
    src = np.frombuffer(linear_32k, dtype=np.uint8)
    out = bytearray(32768)
    for ty in range(64):
        for tx in range(64):
            dst_base = ((ty << 6) | tx) << 3
            for dy in range(4):
                v = (ty << 2) | dy
                u0 = tx << 2
                s_off = (v << 7) | (u0 >> 1)
                out[dst_base + dy * 2] = src[s_off]
                out[dst_base + dy * 2 + 1] = src[s_off + 1]
    return bytes(out)


def mip_lod(s, mip_cfg):
    """Per-triangle mip LOD (raster_top g_mip) from setup() planes and CSR_MIP_CTRL bits.
    mip_cfg: [0] mip_en, [2:1] max_lod, [5:3] lod_bias (signed 3-bit). mip_en=0 -> LOD 0."""
    mip_cfg = int(mip_cfg)
    if s is None or not (mip_cfg & 1):
        return 0
    bias = (mip_cfg >> 3) & 7
    bias = bias - 8 if bias & 4 else bias
    _, gxu, gyu = s["u"]
    _, gxv, gyv = s["v"]
    return mipmap.select_lod(gxu, gyu, gxv, gyv, max_lod=(mip_cfg >> 1) & 3, lod_bias=bias)


def tri_lod(h, vs, mip_cfg, uv_en=True):
    """LOD that draw() uses for this triangle (0 when untextured, UV_EN off or mip off)."""
    if not (uv_en and h.has_uv):
        return 0
    return mip_lod(setup(h, vs), mip_cfg)


def fetch_texels(u8, v8, passed, tex_mem, tex_base=0, tex_bpp=4, tex_cache=0,
                 cache_scope="span", cache_tags=None, tex_tiled=False, lod=0):
    """Fetch 256x256 indexed texels for Z-passing pixels in 16-px hardware span order.
    Returns (texels_array, pixel_count, psram_byte_misses, cache_tags).
    4 bpp linear layout: 32 KiB, byte offset = (v << 7) | (u >> 1), even u = low nibble.
    4 bpp tiled layout (tex_tiled=True): 64x64 4x4 tiles x 8 B/tile, tile_id = (v>>2)<<6 | (u>>2).
    2 bpp layout: 16 KiB, byte offset = (v << 6) | (u >> 2), shift = (u & 3) * 2.
    lod (4 bpp only, addon/16-mipmaps): read mip level lod of the chain at tex_base
    (offsets mipmap.MIP_OFFSETS, size S = 256 >> lod, coords mu = u >> lod, mv = v >> lod;
    linear row stride S/2, tiled (S/4) tiles per row). The 4x4 tile cache tag includes lod.
    lod = 0 is the parent addressing exactly.
    """
    h, w = passed.shape
    tex = np.zeros((h, w), dtype=np.int64)
    lod = int(lod)
    if not 0 <= lod <= 3:
        raise ValueError(f"lod={lod} out of range 0..3")
    if tex_bpp == 4:
        mu, mv = u8 >> lod, v8 >> lod
        lsh = 8 - lod                               # log2 of the level size S
        lbase = tex_base + mipmap.MIP_OFFSETS[lod]
        if tex_tiled:
            tile_id = ((mv >> 2) << (lsh - 2)) | (mu >> 2)
            in_byte = ((mv & 3) << 1) | ((mu >> 1) & 1)
            baddr = lbase + (tile_id << 3) + in_byte
        else:
            baddr = lbase + ((mv << (lsh - 1)) | (mu >> 1))
        shift = (mu & 1) * 4
        mask = 0xF
    elif tex_bpp == 2:
        if lod:
            raise ValueError("mip LOD > 0 is only defined for 4 bpp textures")
        baddr = tex_base + ((v8 << 6) | (u8 >> 2))
        shift = (u8 & 3) * 2
        mask = 0x3
    else:
        raise ValueError(f"unsupported tex_bpp={tex_bpp} (use 2 or 4)")

    if not passed.any():
        return tex, 0, 0, cache_tags

    # Vectorized exact texel lookup (identical whether cached or uncached)
    raw_arr = (
        np.frombuffer(tex_mem, dtype=np.uint8)
        if isinstance(tex_mem, (bytes, bytearray, memoryview))
        else np.asarray(tex_mem, dtype=np.uint8)
    )
    mem_len = len(raw_arr)
    tex_vals = (raw_arr[baddr % mem_len].astype(np.int64) >> shift) & mask
    tex = np.where(passed, tex_vals, 0)

    # Walk exact 16-px hardware spans along covered pixels to count PSRAM byte/tile misses
    npx = int(passed.sum())
    if tex_tiled:
        # 4-entry direct-mapped 4x4 tile cache with 2D-XOR slot index ((u>>2) ^ (v>>2)) & 3
        tags = list(cache_tags) if (cache_tags is not None and len(cache_tags) == 4) else [-1] * 4
        misses = 0
        for ry in range(h):
            for cx in range(w):
                if not passed[ry, cx]:
                    continue
                u, v = int(u8[ry, cx]) >> lod, int(v8[ry, cx]) >> lod
                slot = ((u >> 2) ^ (v >> 2)) & 3
                tag = (lod << 10) | ((v >> 2) << 4) | (u >> 4)   # tex_fetch: {lod, mv[7:2], mu[7:4]}
                if tags[slot] != tag:
                    tags[slot] = tag
                    misses += 1
        return tex, npx, misses, tags

    if tex_cache <= 0:
        return tex, npx, npx, cache_tags

    if cache_tags is None or len(cache_tags) != tex_cache:
        tags = [-1] * tex_cache
    else:
        tags = cache_tags
    misses = 0
    for ry in range(h):
        span_len = 0
        for cx in range(w):
            if not passed[ry, cx]:
                if span_len > 0:
                    span_len = 0
                continue
            if span_len == 0 and cache_scope == "span":
                tags = [-1] * tex_cache
            addr = int(baddr[ry, cx])
            slot = addr % tex_cache
            if tags[slot] != addr:
                tags[slot] = addr
                misses += 1
            span_len += 1
            if span_len == 16:
                span_len = 0
    return tex, npx, misses, (tags if cache_scope == "frame" else None)

def screendoor_keep(h, xs, ys, csr):
    """Per-pixel keep mask (True = draw, False = skip) for CSR_SCREENDOOR.

    csr layout: [15:0] sd_mask (bit 4*(y&3) + (x&3), 1 = skip),
                [19:16] sd_pal, [20] sd_pal_match (1 = only hdr.pal_base == sd_pal).
    """
    sd_mask = int(csr) & 0xFFFF
    sd_pal = (int(csr) >> 16) & 0xF
    sd_match = (int(csr) >> 20) & 1
    sel = (sd_mask != 0) and ((not sd_match) or (h.pal_base == sd_pal))
    if not sel:
        return np.ones(np.broadcast_shapes(np.shape(xs), np.shape(ys)), dtype=bool)
    bit_idx = ((ys & 3) << 2) | (xs & 3)
    return ((sd_mask >> bit_idx) & 1) == 0


def span_requests(h, vs, zbuf, screendoor=0, bb=0x10000, zb=0x20000):
    """Return exact RTL P1 memory requests [(we, addr, req_len), ...] for one triangle.

    Updates zbuf (H, W) uint8 in place when h.z_write is set, matching raster_top.sv.
    req_len is the RTL wire value (nbytes - 1).
    """
    s = setup(h, vs)
    if s is None:
        return []
    sd_mask = int(screendoor) & 0xFFFF
    sd_pal = (int(screendoor) >> 16) & 0xF
    sd_match = (int(screendoor) >> 20) & 1
    sd_tri = (sd_mask != 0) and ((not sd_match) or (h.pal_base == sd_pal))

    xs = np.arange(s["xmin"], s["xmax"] + 1, dtype=np.int64)[None, :]
    ys = np.arange(s["ymin"], s["ymax"] + 1, dtype=np.int64)[:, None]
    dx, dy = xs - s["xmin"], ys - s["ymin"]
    inside = np.ones((ys.shape[0], xs.shape[1]), bool)
    for e0, sx, sy in s["edges"]:
        inside &= (e0 + dx * sx + dy * sy) >= 0
    if not inside.any():
        return []
    zo, zgx, zgy = s["z"]
    z16 = np.clip((zo + dx * zgx + dy * zgy) >> F, 0, 65535)
    z8 = (z16 >> 8).astype(np.int64)

    reqs = []
    xmin, xmax = s["xmin"], s["xmax"]
    ymin, ymax = s["ymin"], s["ymax"]
    for ry, y in enumerate(range(ymin, ymax + 1)):
        row_cov = inside[ry]
        cnt = 0
        xl = 0
        for cx in range(xmax - xmin + 1):
            x = xmin + cx
            cov = bool(row_cov[cx])
            if cov:
                if cnt == 0:
                    xl = x
                cnt += 1
            if (cov and cnt == 16) or ((not cov) and cnt != 0) or (x == xmax):
                if cov or cnt != 0:
                    sw = cnt
                    row4 = (sd_mask >> ((y & 3) << 2)) & 0xF
                    live = [
                        (i < sw) and not (sd_tri and bool((row4 >> ((xl + i) & 3)) & 1))
                        for i in range(16)
                    ]
                    sd_none = sd_tri and not any(live)
                    if not sd_none:
                        zrd = h.z_test or (sd_tri and h.z_write)
                        if zrd:
                            reqs.append((0, zb + (y << 9) + xl, sw - 1))
                        zold = [int(zbuf[y, xl + i]) for i in range(sw)]
                        z8n = [int(z8[ry, (xl - xmin) + i]) for i in range(sw)]
                        passed = [
                            live[i] and ((not h.z_test) or (z8n[i] < zold[i]))
                            for i in range(sw)
                        ]
                        if any(passed):
                            pl = next(i for i in range(sw) if passed[i])
                            pr = max(i for i in range(sw) if passed[i])
                            holes = any(not passed[i] for i in range(pl, pr + 1))
                            need_cr = holes or bool((xl ^ pl) & 1) or (not bool((xl ^ pr) & 1))
                            bx0 = (xl + pl) >> 1
                            nb = ((xl + pr) >> 1) - bx0
                            if need_cr:
                                reqs.append((0, bb + (y << 8) + bx0, nb))
                            if h.z_write:
                                reqs.append((1, zb + (y << 9) + xl + pl, pr - pl))
                                for i in range(pl, pr + 1):
                                    if passed[i]:
                                        zbuf[y, xl + i] = z8n[i]
                            reqs.append((1, bb + (y << 8) + bx0, nb))
                    cnt = 0
                    if not (cov and sw == 16 and x != xmax):
                        break
    return reqs


def draw(h, vs, color, zbuf, sh=None, uv_en=False, tex_mem=None, tex_base=0,
         tex_bpp=4, tex_cache=0, cache_scope="span", tex_stats=None, bayer2=False,
         tex_jitter=False, screendoor=0, tex_tiled=False, mip_cfg=0):
    """Rasterize one triangle into color (H,W) uint8 and zbuf (H,W) uint8, in place.
    sh = (program bytes, length, frame number): runs the M1.8 pixel shader when h.shader.
    mip_cfg = CSR_MIP_CTRL[5:0]; with bit 0 set, texels come from mip level mip_lod()."""
    s = setup(h, vs)
    if s is None:
        return 0
    xs = np.arange(s["xmin"], s["xmax"] + 1, dtype=np.int64)[None, :]
    ys = np.arange(s["ymin"], s["ymax"] + 1, dtype=np.int64)[:, None]
    dx, dy = xs - s["xmin"], ys - s["ymin"]
    inside = np.ones((ys.shape[0], xs.shape[1]), bool)
    for e0, sx, sy in s["edges"]:
        inside &= (e0 + dx * sx + dy * sy) >= 0
    if not inside.any():
        return 0
    zo, zgx, zgy = s["z"]; io, igx, igy = s["i"]
    z16 = np.clip((zo + dx * zgx + dy * zgy) >> F, 0, 65535)
    z8 = (z16 >> 8).astype(np.int64)
    i8 = np.clip((io + dx * igx + dy * igy) >> F, 0, 255)
    ys_b, xs_b = np.broadcast_to(ys, inside.shape), np.broadcast_to(xs, inside.shape)
    sl = (slice(s["ymin"], s["ymax"] + 1), slice(s["xmin"], s["xmax"] + 1))
    zold = zbuf[sl].astype(np.int64)
    keep = screendoor_keep(h, xs_b, ys_b, screendoor)
    passed = inside & keep & ((z8 < zold) if h.z_test else True)
    idx = shade_index(h, i8, xs_b, ys_b, bayer2=bayer2)
    if h.shader and sh is not None and sh[1] > 0:
        uv = [0, 0]
        tex = 0
        if uv_en and h.has_uv:
            for k, key in enumerate(("u", "v")):
                o, gx, gy = s[key]
                q16 = np.clip((o + dx * gx + dy * gy) >> F, 0, 65535)
                if tex_jitter:
                    bx = (xs_b & 3) ^ (1 if k else 0)
                    by = (ys_b & 3) ^ (2 if k else 0)
                    q16 = np.clip(q16 + BAYER4[by, bx] * 16 + 8 - 128, 0, 65535)
                uv[k] = q16 >> 8
            if tex_mem is not None:
                prev_tags = tex_stats.get("cache_tags") if tex_stats is not None else None
                tex, npx, misses, next_tags = fetch_texels(
                    uv[0], uv[1], passed, tex_mem, tex_base=tex_base, tex_bpp=tex_bpp,
                    tex_cache=tex_cache, cache_scope=cache_scope, cache_tags=prev_tags,
                    tex_tiled=tex_tiled, lod=mip_lod(s, mip_cfg),
                )
                if tex_stats is not None:
                    tex_stats["tex_pixels"] = tex_stats.get("tex_pixels", 0) + npx
                    tex_stats["tex_misses"] = tex_stats.get("tex_misses", 0) + misses
                    if next_tags is not None:
                        tex_stats["cache_tags"] = next_tags
        idx = shader.run(sh[0], sh[1], idx, xs_b, ys_b, z8, h.tri_id, sh[2], uv[0], uv[1], tex)
    color[sl] = np.where(passed, idx, color[sl]).astype(np.uint8)
    if h.z_write:
        zbuf[sl] = np.where(passed, z8, zold).astype(np.uint8)
    return int(inside.sum())

class Renderer:
    """Double-buffered frame renderer, mirroring raster_top's frame flow."""
    def __init__(self, clear_color=0, clear_z=0xFF, clear_color_en=True, clear_z_en=True, prog=b"", plen=0,
                 uv_en=False, tex_mem=None, tex_base=0, tex_bpp=4, tex_cache=0, cache_scope="span",
                 tex_stats=None, bayer2=False, tex_jitter=False, screendoor=0, tex_tiled=False,
                 mip_cfg=0):
        self.mip_cfg = mip_cfg             # CSR_MIP_CTRL[5:0] (0 = mip off, the parent behaviour)
        self.uv_en = uv_en                 # raster_top UV_EN: the U/V interpolator slot
        self.bayer2 = bayer2
        self.tex_jitter = tex_jitter
        self.screendoor = screendoor
        self.tex_tiled = tex_tiled
        self.tex_mem = tex_mem
        self.tex_base = tex_base
        self.tex_bpp = tex_bpp
        self.tex_cache = tex_cache
        self.cache_scope = cache_scope
        self.tex_stats = tex_stats
        self.fb = [np.zeros((H, W), np.uint8), np.zeros((H, W), np.uint8)]
        self.z = np.zeros((H, W), np.uint8)
        self.back = 1                      # FB0 is displayed first, so render into FB1
        self.prog, self.plen, self.nframe = bytes(prog).ljust(32, b"\0"), plen, 0   # FRAME_COUNT
        self.cc, self.cz, self.cce, self.cze = clear_color, clear_z, clear_color_en, clear_z_en

    def frame(self, records, tex_mem=None, tex_base=None):
        """records: (Header, verts) list for one frame (END_FRAME excluded). Returns the image."""
        col = self.fb[self.back]
        if self.cce:
            col[:] = self.cc
        if self.cze:
            self.z[:] = self.cz
        if self.tex_stats is not None:
            self.tex_stats.pop("cache_tags", None)
        t_mem = self.tex_mem if tex_mem is None else tex_mem
        t_base = self.tex_base if tex_base is None else tex_base
        frags = 0
        for h, vs in records:
            if h.op == record.OP_TRI:
                frags += draw(
                    h, vs, col, self.z, (self.prog, self.plen, self.nframe), self.uv_en,
                    tex_mem=t_mem, tex_base=t_base, tex_bpp=self.tex_bpp,
                    tex_cache=self.tex_cache, cache_scope=self.cache_scope,
                    tex_stats=self.tex_stats, bayer2=self.bayer2, tex_jitter=self.tex_jitter,
                    screendoor=self.screendoor, tex_tiled=self.tex_tiled,
                    mip_cfg=self.mip_cfg,
                )
        img = col.copy()
        self.back ^= 1
        self.nframe += 1
        return img, frags

def split_frames(words):
    """Bake word list -> list of frames (each a list of (Header, verts)); stops at END_ANIM."""
    frames, cur = [], []
    for h, vs in record.parse(words):
        if h.op == record.OP_END_FRAME:
            frames.append(cur); cur = []
        elif h.op == record.OP_END_ANIM:
            break
        elif h.op == record.OP_TRI:
            cur.append((h, vs))
    return frames
