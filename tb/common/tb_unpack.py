"""Framebuffer dump (Icarus $writememh of a 240 x 256 B color buffer) -> (240, 320) indices."""
import numpy as np

def unpack_fb(path):
    toks = []
    for line in path.read_text().splitlines():          # Icarus adds "// 0x..." address comments
        line = line.split("//")[0].strip()
        if line and not line.startswith("@"):
            toks += line.split()
    b = np.array([-1 if "x" in t.lower() else int(t, 16) for t in toks], dtype=np.int16)
    b = b.reshape(240, 256)[:, :160]        # bytes 160..255 of a row are stride padding
    assert (b >= 0).all(), "uninitialized (X) byte inside the visible framebuffer"
    b = b.astype(np.uint8)
    img = np.zeros((240, 320), np.uint8)
    img[:, 0::2] = b & 15; img[:, 1::2] = b >> 4
    return img
