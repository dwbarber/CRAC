"""Framebuffer I/O. Tests compare the 4-bit palette-index image bit-exact."""
import numpy as np
from PIL import Image

W, H = 320, 240

def save_index_png(idx: np.ndarray, path: str) -> None:
    """Save a (240, 320) uint8 array of palette indices 0..15, lossless."""
    if idx.shape != (H, W) or idx.max(initial=0) > 15:
        raise ValueError("expected (240,320) indices 0..15")
    Image.fromarray(idx.astype(np.uint8), mode="L").save(path)

def load_index_png(path: str) -> np.ndarray:
    return np.asarray(Image.open(path), dtype=np.uint8)

def rgb222_to_rgb888(c: int) -> tuple:
    """Palette entry {R1 R0 G1 G0 B1 B0} -> 8-bit RGB as the Basys 3 DAC shows it (top 2 bits of 4)."""
    # 2-bit value v drives DAC bits [3:2], low bits 0 -> 4-bit level 4*v of 15 -> 8-bit 68*v
    return tuple(((c >> s) & 3) * 68 for s in (4, 2, 0))

def save_rgb_preview(idx: np.ndarray, palette: list, path: str) -> None:
    lut = np.array([rgb222_to_rgb888(c) for c in palette], dtype=np.uint8)
    Image.fromarray(lut[idx], mode="RGB").save(path)

def pack_fb(idx: np.ndarray) -> bytes:
    """Index image -> PSRAM color buffer bytes, stride 256 B, 2 px/byte (§8).
    Nibble order: even x in the LOW nibble. Freeze together with scanout in M1.1."""
    out = bytearray(H * 256)
    for y in range(H):
        row = idx[y]
        out[y * 256: y * 256 + W // 2] = bytes((row[0::2] | (row[1::2] << 4)).astype(np.uint8))
    return bytes(out)
