"""Display path golden model. Must match rtl/display/*.sv bit-exactly.

The VGA frame is 640x480 of RGB222 codes {R1 R0 G1 G0 B1 B0}. Each source pixel (x, y) of
the 320x240 index image covers VGA pixels (2x..2x+1, 2y..2y+1).
"""
import numpy as np
from .frame import W, H

# 4 ramps x 4 levels: grey, red, green, blue. Must match crac_pkg::PALETTE_DEFAULT.
DEFAULT_PALETTE = [0x00, 0x15, 0x2A, 0x3F, 0x10, 0x20, 0x34, 0x39,
                   0x04, 0x08, 0x1C, 0x2E, 0x01, 0x02, 0x07, 0x1B]

def palette_packed(pal=DEFAULT_PALETTE) -> int:
    return sum(c << (6 * i) for i, c in enumerate(pal))

def vga_from_index(idx: np.ndarray, pal=DEFAULT_PALETTE) -> np.ndarray:
    """(240,320) indices -> (480,640) RGB222 codes, as scanout shows them."""
    lut = np.array(pal, dtype=np.uint8)
    return np.repeat(np.repeat(lut[idx], 2, axis=0), 2, axis=1)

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
