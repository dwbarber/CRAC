"""Geometry engine golden model, bit-exact reference for rtl/geom/geom_engine.sv.
Transform & lighting: all integer, all shifts are floor (Python >> == Verilog >>> on signed values).

Model triangle in PSRAM: 32 B, little-endian
  0..17   v0, v1, v2: x, y, z  s16 Q8.8 (model units)
  18..26  n0, n1, n2: x, y, z  s8 Q1.7 (unit normal * 127)
  27      attr0: [3:0] pal_base  [5:4] ramp_log2  [6] gouraud  [7] dither
  28      attr1: [0] shader  [1] two_sided
  29..31  reserved (0)
A front face has cross(v1-v0, v2-v0) along its outward normal; it then projects clockwise
on screen (area2 > 0), which is what the raster's cull_back expects.

Angles are 8 bit (256 = full turn). sin/cos come from a 65-entry quarter-wave table, Q1.14.
  M = Rx(ax) Ry(ay) =
      [ cy           0    sy          ]
      [ (sx sy)>>14  cx   -((sx cy)>>14) ]
      [ -((cx sy)>>14) sx  (cx cy)>>14  ]
  t_i  = (M_i0 x + M_i1 y + M_i2 z) >> 14            (Q8.8),  tz += dist
  reject the triangle if any tz < 256 (near plane at 1.0 unit)
  sx = clamp16(2560 + tdiv(tx*4160, tz)),  sy = clamp16(1920 - tdiv(ty*4160, tz))   (s11.4, focal 260 px)
  z  = clamp((tz - 512) * 64, 0, 65535)              (u0.16: 2.0 .. 6.0 units)
  r_i = (M_i0 nx + M_i1 ny + M_i2 nz) >> 7           (Q1.14)
  L  = ((sin(al)*13107)>>14, 9830, -((cos(al)*13107)>>14))   (|L| = 1, elevation 0.6)
  dot = (r0 Lx + r1 Ly + r2 Lz) >> 14
  I  = min(255, 46 + ((max(dot, 0) * 209) >> 14))   (ambient 0.18)
Every vertex gets its own I; flat meshes store the face normal in n0..n2.
"""
import math
from . import record
from .raster import tdiv

QSIN = [int(round(16384 * math.sin(math.pi / 2 * k / 64))) for k in range(65)]   # quarter wave

def sin8(a: int) -> int:
    a &= 0xFF
    q, k = a >> 6, a & 63
    v = QSIN[k] if q in (0, 2) else QSIN[64 - k]
    return v if q < 2 else -v

def cos8(a: int) -> int:
    return sin8(a + 64)

def clamp(v, lo, hi):
    return max(lo, min(hi, v))

def matrix(ax, ay):
    sx, cx, sy, cy = sin8(ax), cos8(ax), sin8(ay), cos8(ay)
    return [[cy, 0, sy],
            [(sx * sy) >> 14, cx, -((sx * cy) >> 14)],
            [-((cx * sy) >> 14), sx, (cx * cy) >> 14]]

def light(al):
    return ((sin8(al) * 13107) >> 14, 9830, -((cos8(al) * 13107) >> 14))

def s8(b):  return b - 256 if b & 0x80 else b
def s16le(b, o):
    v = b[o] | (b[o + 1] << 8)
    return v - 0x10000 if v & 0x8000 else v

def vertex(M, L, dist, v, n):
    t = [(M[i][0] * v[0] + M[i][1] * v[1] + M[i][2] * v[2]) >> 14 for i in range(3)]
    tx, ty, tz = t[0], t[1], t[2] + dist
    r = [(M[i][0] * n[0] + M[i][1] * n[1] + M[i][2] * n[2]) >> 7 for i in range(3)]
    dot = (r[0] * L[0] + r[1] * L[1] + r[2] * L[2]) >> 14
    inten = min(255, 46 + ((max(dot, 0) * 209) >> 14))
    if tz < 256:
        return None
    sx = clamp(2560 + tdiv(tx * 4160, tz), -32768, 32767)
    sy = clamp(1920 - tdiv(ty * 4160, tz), -32768, 32767)
    z = clamp((tz - 512) * 64, 0, 65535)
    return record.Vertex(sx & 0xFFFF, sy & 0xFFFF, z, inten)

def tri_record(M, L, dist, tri: bytes, idx: int):
    """32-byte model triangle -> 7 record words, or None (near-plane reject)."""
    vs = []
    for k in range(3):
        v = [s16le(tri, 6 * k + 2 * j) for j in range(3)]
        n = [s8(tri[18 + 3 * k + j]) for j in range(3)]
        p = vertex(M, L, dist, v, n)
        if p is None:
            return None
        vs.append(p)
    a0, a1 = tri[27], tri[28]
    h = record.Header(pal_base=a0 & 15, ramp_log2=(a0 >> 4) & 3, gouraud=bool(a0 & 0x40),
                      dither=bool(a0 & 0x80), shader=bool(a1 & 1), cull_back=not (a1 & 2),
                      tri_id=idx & 0xFFF)
    return record.tri_words(h, vs)

# ---------------------------------------------------------------- pose (per frame)
# SNES button bits (1 = pressed), in shift order
B, Y, SELECT, START, UP, DOWN, LEFT, RIGHT, A, X, L_BTN, R_BTN = range(12)
AX0, AY0, AL0 = 24, 0, 229
DIST0, DIST_MIN, DIST_MAX = 1152, 640, 4096

class Pose:
    """Mirrors geom_engine's per-frame update: pad first, then auto-spin."""
    def __init__(self, ax=AX0, ay=AY0, al=AL0, dist=DIST0, spin=(1, 3, 0), spin_en=True, pad_en=True):
        self.ax, self.ay, self.al, self.dist = ax, ay, al, dist
        self.spin, self.spin_en, self.pad_en = spin, spin_en, pad_en       # spin = (ax, ay, al) s8
        self.prev = 0

    def update(self, buttons=0, present=False):
        b = buttons if (self.pad_en and present) else 0
        p = lambda k: (b >> k) & 1
        if p(START):
            self.ax, self.ay, self.al = AX0, AY0, AL0
        self.ay = (self.ay + 2 * (p(RIGHT) - p(LEFT))) & 0xFF
        self.ax = (self.ax + 2 * (p(DOWN) - p(UP))) & 0xFF
        self.al = (self.al + 3 * (p(R_BTN) - p(L_BTN))) & 0xFF
        if p(A) and not p(B): self.dist = max(DIST_MIN, self.dist - 16)     # A zooms in
        if p(B) and not p(A): self.dist = min(DIST_MAX, self.dist + 16)     # B zooms out
        if p(SELECT) and not ((self.prev >> SELECT) & 1):
            self.spin_en = not self.spin_en
        self.prev = b
        if self.spin_en:
            self.ax = (self.ax + self.spin[0]) & 0xFF
            self.ay = (self.ay + self.spin[1]) & 0xFF
            self.al = (self.al + self.spin[2]) & 0xFF

def frame_words(model: bytes, ntri: int, pose: Pose):
    """One geometry frame (pose already updated): records + END_FRAME, and the reject count."""
    M, L = matrix(pose.ax, pose.ay), light(pose.al)
    words, rej = [], 0
    for k in range(ntri):
        w = tri_record(M, L, pose.dist, model[32 * k:32 * k + 32], k)
        if w is None:
            rej += 1
        else:
            words += w
    words.append(record.end_frame_word())
    return words, rej

def run(model: bytes, ntri: int, nframes: int, pose: Pose = None, pads=None):
    """Frames as the engine emits them; pads[f] = (buttons, present) sampled for frame f."""
    pose = pose or Pose()
    out = []
    for f in range(nframes):
        bt, pr = pads[f] if pads else (0, False)
        pose.update(bt, pr)
        out.append(frame_words(model, ntri, pose)[0])
    return out
