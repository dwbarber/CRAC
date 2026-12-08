"""Display path golden model. Must match rtl/display/*.sv bit-exactly.

The VGA frame is 640x480 of RGB222 codes {R1 R0 G1 G0 B1 B0}. Each source pixel (x, y) of
the 320x240 index image covers VGA pixels (2x..2x+1, 2y..2y+1).
"""
import numpy as np
from .frame import W, H

# 4 ramps x 4 levels: grey, red, green, blue. Must match crac_pkg::PALETTE_DEFAULT.
DEFAULT_PALETTE = [0x00, 0x15, 0x2A, 0x3F, 0x10, 0x20, 0x34, 0x39,
                   0x04, 0x08, 0x1C, 0x2E, 0x01, 0x02, 0x07, 0x1B]

# Smooth 16-entry RGB444 palettes {R[3:0], G[3:0], B[3:0]} (FPGA PAL_RGB_BITS=12)
PALETTES_444 = {
    "studio_444":    [0x000, 0x112, 0x223, 0x334, 0x445, 0x556, 0x667, 0x777,
                      0x888, 0x998, 0xAA9, 0xBBA, 0xCCB, 0xDDC, 0xEED, 0xFFE],
    "sunset_444":    [0x000, 0x202, 0x302, 0x512, 0x612, 0x822, 0x931, 0xB41,
                      0xC62, 0xD72, 0xE93, 0xEA5, 0xFC7, 0xFD9, 0xFEB, 0xFFD],
    "ocean_444":     [0x000, 0x013, 0x024, 0x036, 0x147, 0x158, 0x279, 0x28A,
                      0x39B, 0x4BC, 0x5CC, 0x7DD, 0x9EE, 0xBEF, 0xDFF, 0xEFF],
    "cool_warm_444": [0x000, 0x124, 0x246, 0x368, 0x58A, 0x7AC, 0xACE, 0xCEF,
                      0x100, 0x311, 0x522, 0x742, 0x963, 0xB95, 0xDCB, 0xFED],
}

def pal6_to_12(pal=DEFAULT_PALETTE) -> list:
    """Expand RGB222 entries to RGB444 with low 2 bits per channel = 0 (matches RTL wr_en clear)."""
    return [((c & 0x30) << 6) | ((c & 0x0C) << 4) | ((c & 0x03) << 2) for c in pal]

def palette_packed(pal=DEFAULT_PALETTE) -> int:
    return sum(c << (6 * i) for i, c in enumerate(pal))

def vga_from_index(idx: np.ndarray, pal=DEFAULT_PALETTE, rgb_bits: int = 6,
                   scanlines: bool = False, soft_h: bool = False, ovl=None) -> np.ndarray:
    """(240,320) indices -> (480,640) RGB222 (uint8) or RGB444 (uint16) codes.

    `ovl` (addon/17 overlay plane, optional) = (opq, oidx), both (480,320) per VGA line and
    source pixel: where opq is set, both VGA halves use palette index oidx (no soft-H blend).
    ovl=None is the original path, unchanged.
    """
    if ovl is not None:
        return _vga_mixed(idx, pal, rgb_bits, scanlines, soft_h, ovl)
    if rgb_bits == 6 and not scanlines:
        lut = np.array(pal, dtype=np.uint8)
        return np.repeat(np.repeat(lut[idx], 2, axis=0), 2, axis=1)
    if rgb_bits == 6:
        lut = np.array(pal, dtype=np.uint8)
        out = np.repeat(np.repeat(lut[idx], 2, axis=0), 2, axis=1)
        out[1::2, :] = 0
        return out
    lut12 = np.array([c & 0xFFF for c in pal], dtype=np.uint16)
    row = lut12[idx]                                                # (240, 320)
    if soft_h:
        nxt = np.empty_like(row)
        nxt[:, :-1] = row[:, 1:]
        nxt[:, -1] = row[:, -1]
        r_avg = (((row >> 8) & 0xF) + ((nxt >> 8) & 0xF)) >> 1
        g_avg = (((row >> 4) & 0xF) + ((nxt >> 4) & 0xF)) >> 1
        b_avg = ((row & 0xF) + (nxt & 0xF)) >> 1
        right = (r_avg << 8) | (g_avg << 4) | b_avg
        wide = np.empty((row.shape[0], row.shape[1] * 2), dtype=np.uint16)
        wide[:, 0::2] = row
        wide[:, 1::2] = right
    else:
        wide = np.repeat(row, 2, axis=1)
    out = np.repeat(wide, 2, axis=0)
    if scanlines:
        odd = out[1::2, :]
        r_d = (((odd >> 8) & 0xF) * 5) >> 3
        g_d = (((odd >> 4) & 0xF) * 5) >> 3
        b_d = ((odd & 0xF) * 5) >> 3
        out[1::2, :] = (r_d << 8) | (g_d << 4) | b_d
    return out

def _scanlines(out: np.ndarray, rgb_bits: int) -> np.ndarray:
    if rgb_bits == 6:
        out[1::2, :] = 0
        return out
    odd = out[1::2, :]
    r_d = (((odd >> 8) & 0xF) * 5) >> 3
    g_d = (((odd >> 4) & 0xF) * 5) >> 3
    b_d = ((odd & 0xF) * 5) >> 3
    out[1::2, :] = (r_d << 8) | (g_d << 4) | b_d
    return out


def _vga_mixed(idx, pal, rgb_bits, scanlines, soft_h, ovl) -> np.ndarray:
    """pal_idx/pal_idx2 mixer of display_top: rd_idx = opq ? oidx : pal_idx (same for idx2)."""
    opq, oidx = (np.asarray(a) for a in ovl)
    assert opq.shape == (2 * idx.shape[0], idx.shape[1]) and oidx.shape == opq.shape
    if rgb_bits == 6:
        lut = np.array(pal, dtype=np.uint8)
    else:
        lut = np.array([c & 0xFFF for c in pal], dtype=np.uint16)
    fb = np.repeat(lut[idx], 2, axis=0)                              # (480, 320)
    left = np.where(opq, lut[oidx], fb)
    if rgb_bits == 12 and soft_h:
        nxt = np.empty_like(fb)
        nxt[:, :-1] = fb[:, 1:]                                      # framebuffer neighbour
        nxt[:, -1] = fb[:, -1]
        r_avg = (((fb >> 8) & 0xF) + ((nxt >> 8) & 0xF)) >> 1
        g_avg = (((fb >> 4) & 0xF) + ((nxt >> 4) & 0xF)) >> 1
        b_avg = ((fb & 0xF) + (nxt & 0xF)) >> 1
        right = np.where(opq, lut[oidx], (r_avg << 8) | (g_avg << 4) | b_avg)
    else:
        right = left
    out = np.empty((left.shape[0], left.shape[1] * 2), dtype=left.dtype)
    out[:, 0::2] = left
    out[:, 1::2] = right
    return _scanlines(out, rgb_bits) if scanlines else out


def vga_test_pattern(pal=DEFAULT_PALETTE, rgb_bits: int = 6, scanlines: bool = False) -> np.ndarray:
    """CTRL.test_pattern bars through the palette and the scanline stage (no soft-H)."""
    hc = np.arange(640)[None, :]
    vc = np.arange(480)[:, None]
    top = np.broadcast_to(hc >> 6, (480, 640))
    bot = np.where(((hc >> 5) ^ (vc >> 5)) & 1, 3, 0)
    bars = np.where(vc < 240, top, bot)
    if rgb_bits == 6:
        out = np.array(pal, dtype=np.uint8)[bars]
    else:
        out = np.array([c & 0xFFF for c in pal], dtype=np.uint16)[bars]
    return _scanlines(out, rgb_bits) if scanlines else out


def vga_rgb888(idx: np.ndarray, pal=DEFAULT_PALETTE, rgb_bits: int = 6,
               scanlines: bool = False, soft_h: bool = False) -> np.ndarray:
    """Render (240,320) palette indices to (480,640,3) uint8 RGB888."""
    codes = vga_from_index(idx, pal=pal, rgb_bits=rgb_bits, scanlines=scanlines, soft_h=soft_h).astype(np.uint16)
    if rgb_bits == 12:
        return (np.stack([(codes >> 8) & 0xF, (codes >> 4) & 0xF, codes & 0xF], axis=-1) * 17).astype(np.uint8)
    return (np.stack([(codes >> 4) & 3, (codes >> 2) & 3, codes & 3], axis=-1) * 85).astype(np.uint8)

def hw_test_pattern(pal=DEFAULT_PALETTE) -> np.ndarray:
    """CTRL.test_pattern colour bars, as generated in pix_out.sv. Returns (480,640) RGB222."""
    hc = np.arange(640)[None, :]
    vc = np.arange(480)[:, None]
    top = np.broadcast_to(hc >> 6, (480, 640))
    bot = np.where(((hc >> 5) ^ (vc >> 5)) & 1, 3, 0)
    idx = np.where(vc < 240, top, bot)
    return np.array(pal, dtype=np.uint8)[idx]

def test_fb() -> np.ndarray:
    """M1.1 test framebuffer (320x240 palette indices). Each region checks one thing:
    - top 120 rows: 16 vertical bars of 20 px, indices 0..15 (palette, full index range)
    - rows 120..179: 1-px checkerboard of 5 / 10 (nibble order, horizontal 2x scaling)
    - rows 180..239: x-ramp idx = x & 15 on odd rows, y-ramp idx = y & 15 on even rows
      (row doubling: each source row must appear on exactly two VGA lines)
    - 1-px border of index 3 on all four edges (first/last pixel of every line and frame)
    """
    idx = np.zeros((H, W), np.uint8)
    x = np.arange(W)[None, :]
    y = np.arange(H)[:, None]
    idx[:120] = np.broadcast_to((x // 20) & 15, (120, W))
    idx[120:180] = np.where(((x + y[120:180]) & 1) == 1, 10, 5)
    yy = y[180:]
    idx[180:] = np.where((yy & 1) == 1, x & 15, np.broadcast_to(yy & 15, (60, W)))
    idx[0, :] = idx[-1, :] = 3
    idx[:, 0] = idx[:, -1] = 3
    return idx

def write_memh(data: bytes, path: str) -> None:
    """$readmemh file, one byte per line."""
    with open(path, "w") as f:
        f.write("\n".join(f"{b:02x}" for b in data))
        f.write("\n")
