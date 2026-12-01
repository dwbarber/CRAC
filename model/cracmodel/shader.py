"""Pixel shader golden model (M1.8), bit-exact reference for rtl/raster/shader_core.sv.

ISA = TinyGPU v3 shader_core (third_party/ttsky26a_TinyGPU_v3/src/shader_core.v:144-330,
Apache-2.0), run scalar (one pixel at a time) instead of 4-lane SIMD. 4 x 8-bit registers r0..r3
and a 1-bit mask, all cleared per pixel. a = instr[1:0], b = instr[3:2]. Programs are up to 32
bytes, and SHADER_LEN bytes are executed. The output color starts as the incoming shade index
(CRAC); 'color = r[a]' overrides it.

  00_00_xxxx nop                      00_01_iiii r0[3:0] = imm      00_10_iiii r0[7:4] = imm
  00_11_00aa r[a] = z8          (CRAC: fog-by-Z)
  00_11_01aa r[a] = r[a] >> 4   (CRAC)
  00_11_1xxx nop
  01_00_bbaa r[a] = mask ? r[a] : r[b]    01_01 r[a] = r[b]    01_10 r[a] += r[b]   01_11 r[a] &= r[b]
  10_00_bbaa r[a] |= r[b]                  10_01 r[a] = ~r[b]   10_10 r[a] ^= r[b]
  10_11_bbaa r[a] -= r[b]       (CRAC; free slot in TinyGPU)
  11_0000_aa color = r[a][3:0]  11_0001 r[a][3:0] = texel (0)   11_0010 r[a] = frame
  11_0011 r[a] = tri_id[7:0]    11_0100 r[a][3:0] = shade       11_0101 r[a] = x[7:0]
  11_0110 r[a] = y[7:0]         11_0111 r[a] = u[15:8]          11_1000 r[a] = v[15:8]  (0 unless UV_EN)
  11_1001 r[a] <<= 1            11_1010 r[a] >>= 1              11_1011 r[a] = 0
  11_1100 mask = r[a] == r0     11_1101 mask = r[a] != r0       11_1110 mask = r[a] >= r0
  11_1111 mask = r[a] <  r0
"""
import numpy as np

def run(prog: bytes, n: int, shade, x, y, z8, tri_id: int, frame: int, u=0, v=0, texel=0):
    """Vectorized over pixels: shade/x/y/z8/u/v/texel are equal-shape int arrays (or scalars).
    Stage B enables texel input (default 0 preserves Stage A bit-exactness). Returns color array."""
    shape = np.shape(shade)
    r = [np.zeros(shape, np.int64) for _ in range(4)]
    mask = np.zeros(shape, bool)
    color = np.array(shade, np.int64) & 15
    x = np.asarray(x, np.int64) & 0xFF; y = np.asarray(y, np.int64) & 0xFF
    z8 = np.asarray(z8, np.int64) & 0xFF; shade = np.asarray(shade, np.int64) & 15
    u = np.broadcast_to(np.asarray(u, np.int64) & 0xFF, shape); v = np.broadcast_to(np.asarray(v, np.int64) & 0xFF, shape)
    texel = np.broadcast_to(np.asarray(texel, np.int64) & 15, shape)
    for k in range(n):
        ins = prog[k]
        a, b, imm = ins & 3, (ins >> 2) & 3, ins & 15
        top2, mid2 = ins >> 6, (ins >> 4) & 3
        if top2 == 0:
            if mid2 == 1: r[0] = (r[0] & 0xF0) | imm
            elif mid2 == 2: r[0] = (r[0] & 0x0F) | (imm << 4)
            elif mid2 == 3:
                if (ins >> 2) & 3 == 0: r[a] = z8.copy()
                elif (ins >> 2) & 3 == 1: r[a] = r[a] >> 4
        elif top2 in (1, 2):
            op = (top2 - 1) * 4 + mid2
            if op == 0:   r[a] = np.where(mask, r[a], r[b])
            elif op == 1: r[a] = r[b].copy()
            elif op == 2: r[a] = (r[a] + r[b]) & 0xFF
            elif op == 3: r[a] = r[a] & r[b]
            elif op == 4: r[a] = r[a] | r[b]
            elif op == 5: r[a] = (~r[b]) & 0xFF
            elif op == 6: r[a] = r[a] ^ r[b]
            elif op == 7: r[a] = (r[a] - r[b]) & 0xFF
        else:
            f = (ins >> 2) & 15
            if f == 0:    color = r[a] & 15
            elif f == 1:  r[a] = (r[a] & 0xF0) | texel            # Stage B texel (0 in Stage A)
            elif f == 2:  r[a] = np.full(shape, frame & 0xFF, np.int64)
            elif f == 3:  r[a] = np.full(shape, tri_id & 0xFF, np.int64)
            elif f == 4:  r[a] = (r[a] & 0xF0) | shade
            elif f == 5:  r[a] = x.copy()
            elif f == 6:  r[a] = y.copy()
            elif f == 7:  r[a] = u.copy()                        # U/V slot (0 unless UV_EN)
            elif f == 8:  r[a] = v.copy()
            elif f == 9:  r[a] = (r[a] << 1) & 0xFF
            elif f == 10: r[a] = r[a] >> 1
            elif f == 11: r[a] = np.zeros(shape, np.int64)
            elif f == 12: mask = r[a] == r[0]
            elif f == 13: mask = r[a] != r[0]
            elif f == 14: mask = r[a] >= r[0]
            else:         mask = r[a] < r[0]
    return color.astype(np.uint8)

# ---------------------------------------------------------------- example programs
# Fog by Z: pixels with Z8 >= 0x90 drop to the darkest entry of their 4-level ramp.
FOG = bytes([
    0b00_11_00_01,   # r1 = z8
    0b00_10_1001,    # r0 = 0x90
    0b11_1111_01,    # mask = r1 < r0   (near)
    0b11_0100_10,    # r2 = shade
    0b11_0100_11,    # r3 = shade
    0b00_01_1100,    # r0 = 0x9C        (low nibble 1100 = ramp-base mask)
    0b01_11_00_11,   # r3 &= r0         (ramp base)
    0b01_00_11_10,   # r2 = mask ? r2 : r3
    0b11_0000_10,    # color = r2
])
# Pattern: shade XOR a 4-px checker (bit 2 of x ^ y)
PATTERN = bytes([
    0b11_0101_01,    # r1 = x
    0b11_0110_10,    # r2 = y
    0b10_10_10_01,   # r1 ^= r2
    0b11_1010_01, 0b11_1010_01,   # r1 >>= 2
    0b00_01_0001,    # r0 = 1
    0b01_11_00_01,   # r1 &= r0
    0b11_0100_11,    # r3 = shade
    0b10_10_01_11,   # r3 ^= r1
    0b11_0000_11,    # color = r3
])
# Wave: scrolling diagonal stripes ((x + y + frame) >> 3) & 1 XORed onto shade
WAVE = bytes([
    0b11_0101_01,    # r1 = x
    0b11_0110_10,    # r2 = y
    0b01_10_10_01,   # r1 += r2
    0b11_0010_10,    # r2 = frame
    0b01_10_10_01,   # r1 += r2
    0b11_1010_01, 0b11_1010_01, 0b11_1010_01,   # r1 >>= 3
    0b00_01_0001,    # r0 = 1
    0b01_11_00_01,   # r1 &= r0
    0b11_0100_11,    # r3 = shade
    0b10_10_01_11,   # r3 ^= r1
    0b11_0000_11,    # color = r3
])
# Z-bands: animated Z-buffer depth contours ((z8 + frame) >> 4) & 1 XORed onto shade
Z_BANDS = bytes([
    0b00_11_00_01,   # r1 = z8
    0b11_0010_10,    # r2 = frame
    0b01_10_10_01,   # r1 += r2
    0b00_11_01_01,   # r1 = r1 >> 4
    0b00_01_0001,    # r0 = 1
    0b01_11_00_01,   # r1 &= r0
    0b11_0100_11,    # r3 = shade
    0b10_10_01_11,   # r3 ^= r1
    0b11_0000_11,    # color = r3
])
SHADERS = {"fog": FOG, "pattern": PATTERN, "wave": WAVE, "zbands": Z_BANDS, "off": b""}

# ---------------------------------------------------------------- Stage B texture shaders (B0 evaluation)
# 2 bpp texel picks the 4-level palette ramp (texel[1:0] << 2); 2-bit Gouraud shade picks brightness.
TEX_2BPP_SHADE = bytes([
    0b11_0001_01,   # r1[3:0] = texel
    0b11_1001_01,   # r1 <<= 1
    0b11_1001_01,   # r1 <<= 1            (texel[1:0] << 2)
    0b11_0100_10,   # r2[3:0] = shade
    0b00_01_0011,   # r0 = 0x03
    0b01_11_00_10,  # r2 &= r0            (shade[1:0])
    0b10_00_10_01,  # r1 |= r2
    0b11_0000_01,   # color = r1
])

# Unlit 4 bpp texel passthrough: palette index = texel[3:0].
TEX_4BPP_RAW = bytes([
    0b11_0001_01,   # r1[3:0] = texel
    0b11_0000_01,   # color = r1
])

# 4 bpp texel shaded by Gouraud: keep ramp (texel[3:2]), blend brightness ((texel[1:0] + shade[1:0]) >> 1).
TEX_4BPP_SHADE = bytes([
    0b11_0001_01,   # r1[3:0] = texel
    0b01_01_01_10,  # r2 = r1
    0b00_01_1100,   # r0 = 0x0C           (ramp mask)
    0b01_11_00_10,  # r2 &= r0            (texel & 0xC)
    0b00_01_0011,   # r0 = 0x03           (level mask)
    0b01_11_00_01,  # r1 &= r0            (texel & 3)
    0b11_0100_11,   # r3[3:0] = shade
    0b01_11_00_11,  # r3 &= r0            (shade & 3)
    0b01_10_11_01,  # r1 += r3            (0..6)
    0b11_1010_01,   # r1 >>= 1            (0..3)
    0b10_00_01_10,  # r2 |= r1
    0b11_0000_10,   # color = r2
])

STAGE_B_SHADERS = {
    "tex_2bpp_shade": TEX_2BPP_SHADE,
    "tex_4bpp_raw":   TEX_4BPP_RAW,
    "tex_4bpp_shade": TEX_4BPP_SHADE,
}
SHADERS.update(STAGE_B_SHADERS)
