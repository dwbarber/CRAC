"""Raster FIFO record, FROZEN. Must match rtl/pkg/crac_pkg.sv.

A triangle is 7 x 32-bit words (10 with U/V); the bake file is the same words, little-endian.
Vertex fields are passed already quantized (ints in the record's fixed-point formats).
"""
from dataclasses import dataclass, field
import struct

OP_NOP, OP_TRI, OP_END_FRAME, OP_END_ANIM = 0, 1, 2, 3

@dataclass
class Vertex:
    x: int          # s11.4 bit pattern (16 b)
    y: int          # s11.4
    z: int          # u0.16
    i: int          # u0.8
    u: int = 0      # u8.8
    v: int = 0      # u8.8

@dataclass
class Header:
    op: int = OP_TRI
    pal_base: int = 0
    ramp_log2: int = 0
    has_uv: bool = False
    gouraud: bool = False
    z_test: bool = True
    z_write: bool = True
    dither: bool = False
    shader: bool = False
    cull_back: bool = False
    tri_id: int = 0

    def word(self) -> int:
        f = [(self.op, 28, 4), (self.pal_base, 24, 4), (self.ramp_log2, 22, 2),
             (self.has_uv, 21, 1), (self.gouraud, 20, 1), (self.z_test, 19, 1),
             (self.z_write, 18, 1), (self.dither, 17, 1), (self.shader, 16, 1),
             (self.cull_back, 15, 1), (self.tri_id, 0, 12)]
        w = 0
        for val, lsb, width in f:
            val = int(val)
            if not 0 <= val < (1 << width):
                raise ValueError(f"field at bit {lsb} out of range: {val}")
            w |= val << lsb
        return w

    @staticmethod
    def from_word(w: int) -> "Header":
        b = lambda lsb, width=1: (w >> lsb) & ((1 << width) - 1)
        return Header(b(28, 4), b(24, 4), b(22, 2), bool(b(21)), bool(b(20)), bool(b(19)),
                      bool(b(18)), bool(b(17)), bool(b(16)), bool(b(15)), b(0, 12))

def tri_words(h: Header, v: list) -> list:
    if len(v) != 3:
        raise ValueError("need 3 vertices")
    words = [h.word()]
    for p in v:
        words.append(((p.y & 0xFFFF) << 16) | (p.x & 0xFFFF))
        words.append(((p.z & 0xFFFF) << 16) | ((p.i & 0xFF) << 8))
    if h.has_uv:
        words += [((p.v & 0xFFFF) << 16) | (p.u & 0xFFFF) for p in v]
    return words

def end_frame_word(present: bool = True) -> int:
    return Header(op=OP_END_FRAME, z_test=False, z_write=False, tri_id=int(present)).word()

def end_anim_word() -> int:
    return Header(op=OP_END_ANIM, z_test=False, z_write=False).word()

def parse(words: list) -> list:
    """Words -> list of (Header, [Vertex]*3) or (Header, None) for control records."""
    out, k = [], 0
    while k < len(words):
        h = Header.from_word(words[k]); k += 1
        if h.op != OP_TRI:
            out.append((h, None)); continue
        n = 9 if h.has_uv else 6
        body = words[k:k + n]; k += n
        if len(body) < n:
            raise ValueError("truncated triangle record")
        vs = []
        for j in range(3):
            xy, zi = body[2 * j], body[2 * j + 1]
            uv = body[6 + j] if h.has_uv else 0
            vs.append(Vertex(xy & 0xFFFF, xy >> 16, zi >> 16, (zi >> 8) & 0xFF, uv & 0xFFFF, uv >> 16))
        out.append((h, vs))
    return out

def to_bytes(words: list) -> bytes:
    return struct.pack(f"<{len(words)}I", *words)
