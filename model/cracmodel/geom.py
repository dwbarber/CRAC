"""Geometry engine golden model, bit-exact reference for rtl/geom/geom_engine.sv.
Transform & lighting. All integer, all shifts are floor
(Python >> == Verilog >>> on signed values).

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
import struct
from dataclasses import dataclass
from . import record
from .near_clip import ViewVert, clip_triangle_near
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

def _view_vertex(M, L, dist, v, n, pos=(0, 0, 0), scale=256, uv=(0, 0), obj_mode=False) -> ViewVert:
    t = [(M[i][0] * v[0] + M[i][1] * v[1] + M[i][2] * v[2]) >> 14 for i in range(3)]
    if obj_mode:
        tx = ((t[0] * scale) >> 8) + pos[0]
        ty = ((t[1] * scale) >> 8) + pos[1]
        tz = ((t[2] * scale) >> 8) + pos[2] + dist
    else:
        tx, ty, tz = t[0], t[1], t[2] + dist
    r = [(M[i][0] * n[0] + M[i][1] * n[1] + M[i][2] * n[2]) >> 7 for i in range(3)]
    dot = (r[0] * L[0] + r[1] * L[1] + r[2] * L[2]) >> 14
    inten = min(255, 46 + ((max(dot, 0) * 209) >> 14))
    return ViewVert(tx, ty, tz, inten, uv[0] & 0xFFFF, uv[1] & 0xFFFF)

def _project_view_vert(vv: ViewVert) -> record.Vertex:
    sx = clamp(2560 + tdiv(vv.x * 4160, vv.z), -32768, 32767)
    sy = clamp(1920 - tdiv(vv.y * 4160, vv.z), -32768, 32767)
    z = clamp((vv.z - 512) * 64, 0, 65535)
    return record.Vertex(sx & 0xFFFF, sy & 0xFFFF, z, vv.i, u=vv.u & 0xFFFF, v=vv.v & 0xFFFF)

def vertex(M, L, dist, v, n):
    vv = _view_vertex(M, L, dist, v, n)
    if vv.z < 256:
        return None
    return _project_view_vert(vv)

def tri_record(M, L, dist, tri: bytes, idx: int, near_clip: bool = False, z_near: int = 0x0100):
    """32-byte model triangle -> 7 (or 14 when near_clip splits) record words, or None (reject)."""
    a0, a1 = tri[27], tri[28]
    h = record.Header(pal_base=a0 & 15, ramp_log2=(a0 >> 4) & 3, gouraud=bool(a0 & 0x40),
                      dither=bool(a0 & 0x80), shader=bool(a1 & 1), cull_back=not (a1 & 2),
                      tri_id=idx & 0xFFF)
    if near_clip:
        vvs = []
        for k in range(3):
            v = [s16le(tri, 6 * k + 2 * j) for j in range(3)]
            n = [s8(tri[18 + 3 * k + j]) for j in range(3)]
            vvs.append(_view_vertex(M, L, dist, v, n))
        clipped = clip_triangle_near((vvs[0], vvs[1], vvs[2]), z_near=z_near)
        if not clipped:
            return None
        words = []
        for ct in clipped:
            words += record.tri_words(h, [_project_view_vert(cv) for cv in ct])
        return words
    vs = []
    for k in range(3):
        v = [s16le(tri, 6 * k + 2 * j) for j in range(3)]
        n = [s8(tri[18 + 3 * k + j]) for j in range(3)]
        p = vertex(M, L, dist, v, n)
        if p is None:
            return None
        vs.append(p)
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

def frame_words(model: bytes, ntri: int, pose: Pose, near_clip: bool = False, z_near: int = 0x0100):
    """One geometry frame (pose already updated): records + END_FRAME, and the reject count."""
    M, L = matrix(pose.ax, pose.ay), light(pose.al)
    words, rej = [], 0
    for k in range(ntri):
        w = tri_record(M, L, pose.dist, model[32 * k:32 * k + 32], k, near_clip=near_clip, z_near=z_near)
        if w is None:
            rej += 1
        else:
            words += w
    words.append(record.end_frame_word())
    return words, rej

def run(model: bytes, ntri: int, nframes: int, pose: Pose = None, pads=None,
        near_clip: bool = False, z_near: int = 0x0100):
    """Frames as the engine emits them; pads[f] = (buttons, present) sampled for frame f."""
    pose = pose or Pose()
    out = []
    for f in range(nframes):
        bt, pr = pads[f] if pads else (0, False)
        pose.update(bt, pr)
        out.append(frame_words(model, ntri, pose, near_clip=near_clip, z_near=z_near)[0])
    return out


# ---------------------------------------------------------------- Stage B object block (phased plan §2.1)
OBJ_FLAG_VISIBLE  = 1 << 0
OBJ_FLAG_PAD      = 1 << 1
OBJ_FLAG_SPIN     = 1 << 2
OBJ_FLAG_GOURAUD  = 1 << 3
OBJ_FLAG_TEXTURED = 1 << 4
OBJ_FLAG_PAL_OVR  = 1 << 5


@dataclass
class ObjEntry:
    """32 B object table entry / register block layout (phased plan §2.1)."""
    model_base: int = 0x1040000
    ntri: int = 0
    flags: int = OBJ_FLAG_VISIBLE
    pal_offset: int = 0
    pos: tuple = (0, 0, 0)          # (x, y, z) s16 Q8.8
    scale: int = 0x0100             # u16 Q8.8 (256 = 1.0)
    ax: int = AX0
    ay: int = AY0
    az: int = 0
    sp_ax: int = 1                  # s8 per frame
    sp_ay: int = 3
    sp_az: int = 0
    tex_base_u16: int = 0           # RAM B offset >> 7 (unit = 128 B; slot * 256 = 32 KiB)
    shader_sel: int = 0

    def pack(self) -> bytes:
        w0 = self.model_base & 0x01FFFFFF
        w1 = (self.ntri & 0xFFF) | ((self.flags & 0xFF) << 16) | ((self.pal_offset & 0xFF) << 24)
        px, py, pz = (int(c) & 0xFFFF for c in self.pos)
        w2 = px | (py << 16)
        w3 = pz | ((self.scale & 0xFFFF) << 16)
        w4 = (self.ax & 0xFF) | ((self.ay & 0xFF) << 8) | ((self.az & 0xFF) << 16) | ((self.sp_ax & 0xFF) << 24)
        w5 = (self.sp_ay & 0xFF) | ((self.sp_az & 0xFF) << 8) | ((self.tex_base_u16 & 0xFFFF) << 16)
        w6 = self.shader_sel & 0xFF
        w7 = 0
        return struct.pack("<8I", w0, w1, w2, w3, w4, w5, w6, w7)

    @staticmethod
    def unpack(data: bytes) -> "ObjEntry":
        w0, w1, w2, w3, w4, w5, w6, _ = struct.unpack_from("<8I", data, 0)
        return ObjEntry(
            model_base=w0 & 0x01FFFFFF,
            ntri=w1 & 0xFFF,
            flags=(w1 >> 16) & 0xFF,
            pal_offset=(w1 >> 24) & 0xFF,
            pos=(s16_val(w2 & 0xFFFF), s16_val(w2 >> 16), s16_val(w3 & 0xFFFF)),
            scale=(w3 >> 16) & 0xFFFF,
            ax=w4 & 0xFF,
            ay=(w4 >> 8) & 0xFF,
            az=(w4 >> 16) & 0xFF,
            sp_ax=(w4 >> 24) & 0xFF,
            sp_ay=w5 & 0xFF,
            sp_az=(w5 >> 8) & 0xFF,
            tex_base_u16=(w5 >> 16) & 0xFFFF,
            shader_sel=w6 & 0xFF,
        )


def s16_val(v: int) -> int:
    v &= 0xFFFF
    return v - 0x10000 if v & 0x8000 else v


def u16le(b, o):
    return b[o] | (b[o + 1] << 8)


def vertex_obj(M, L, dist, v, n, pos=(0, 0, 0), scale=256, uv=(0, 0)):
    """Stage B transform: rotate -> scale (u16 Q8.8) -> object translate -> camera dist -> project."""
    t = [(M[i][0] * v[0] + M[i][1] * v[1] + M[i][2] * v[2]) >> 14 for i in range(3)]
    tx = ((t[0] * scale) >> 8) + pos[0]
    ty = ((t[1] * scale) >> 8) + pos[1]
    tz = ((t[2] * scale) >> 8) + pos[2] + dist
    r = [(M[i][0] * n[0] + M[i][1] * n[1] + M[i][2] * n[2]) >> 7 for i in range(3)]
    dot = (r[0] * L[0] + r[1] * L[1] + r[2] * L[2]) >> 14
    inten = min(255, 46 + ((max(dot, 0) * 209) >> 14))
    if tz < 256:
        return None
    sx = clamp(2560 + tdiv(tx * 4160, tz), -32768, 32767)
    sy = clamp(1920 - tdiv(ty * 4160, tz), -32768, 32767)
    z = clamp((tz - 512) * 64, 0, 65535)
    return record.Vertex(sx & 0xFFFF, sy & 0xFFFF, z, inten, u=uv[0] & 0xFFFF, v=uv[1] & 0xFFFF)


def obj_tri_record(M, L, dist, tri: bytes, idx: int, obj: ObjEntry,
                   near_clip: bool = False, z_near: int = 0x0100):
    textured = bool(obj.flags & OBJ_FLAG_TEXTURED)
    a0, a1 = tri[27], tri[28]
    pal_base = (obj.pal_offset & 15) if (obj.flags & OBJ_FLAG_PAL_OVR) else (a0 & 15)
    ramp_log2 = ((obj.pal_offset >> 4) & 3) if (obj.flags & OBJ_FLAG_PAL_OVR) else ((a0 >> 4) & 3)
    gouraud = bool(obj.flags & OBJ_FLAG_GOURAUD) or bool(a0 & 0x40)
    h = record.Header(
        pal_base=pal_base,
        ramp_log2=ramp_log2,
        has_uv=textured,
        gouraud=gouraud,
        dither=bool(a0 & 0x80),
        shader=bool(a1 & 1) or textured,
        cull_back=not (a1 & 2),
        tri_id=idx & 0xFFF,
    )
    if near_clip:
        vvs = []
        for k in range(3):
            v = [s16le(tri, 6 * k + 2 * j) for j in range(3)]
            n = [s8(tri[18 + 3 * k + j]) for j in range(3)]
            uv = (u16le(tri, 32 + 4 * k), u16le(tri, 34 + 4 * k)) if textured else (0, 0)
            vvs.append(_view_vertex(M, L, dist, v, n, pos=obj.pos, scale=obj.scale, uv=uv, obj_mode=True))
        clipped = clip_triangle_near((vvs[0], vvs[1], vvs[2]), z_near=z_near)
        if not clipped:
            return None
        words = []
        for ct in clipped:
            words += record.tri_words(h, [_project_view_vert(cv) for cv in ct])
        return words
    vs = []
    for k in range(3):
        v = [s16le(tri, 6 * k + 2 * j) for j in range(3)]
        n = [s8(tri[18 + 3 * k + j]) for j in range(3)]
        uv = (u16le(tri, 32 + 4 * k), u16le(tri, 34 + 4 * k)) if textured else (0, 0)
        p = vertex_obj(M, L, dist, v, n, pos=obj.pos, scale=obj.scale, uv=uv)
        if p is None:
            return None
        vs.append(p)
    return record.tri_words(h, vs)


def run_scene(objs, models_by_base, nframes: int, dist: int = DIST0, pads=None,
              spin_en: bool = True, pad_en: bool = True, single_obj_mode: bool = False,
              return_per_obj: bool = False, near_clip: bool = False, z_near: int = 0x0100):
    """Mirror Stage B obj_reg_block + obj_walker + geom_engine across nframes."""
    spin_tick = 0
    pad_ax = 0
    pad_ay = 0
    al = AL0
    prev_sel = 0
    cur_spin = spin_en
    out = []
    for f in range(nframes):
        bt, pr = pads[f] if pads else (0, False)
        b = bt if (pad_en and pr) else 0
        p = lambda k: (b >> k) & 1
        cur_spin = cur_spin ^ bool(p(SELECT) and not prev_sel)
        prev_sel = p(SELECT)
        if p(START):
            pad_ax = 0; pad_ay = 0; al = AL0
            spin_tick = 1 if cur_spin else 0
        else:
            pad_ax = (pad_ax + 2 * (p(DOWN) - p(UP))) & 0xFF
            pad_ay = (pad_ay + 2 * (p(RIGHT) - p(LEFT))) & 0xFF
            al = (al + 3 * (p(R_BTN) - p(L_BTN))) & 0xFF
            if cur_spin:
                spin_tick = (spin_tick + 1) & 0xFF
        if p(A) and not p(B):
            dist = max(DIST_MIN, dist - 16)
        if p(B) and not p(A):
            dist = min(DIST_MAX, dist + 16)

        L = light(al)
        words = []
        per_obj = []
        active_objs = objs[:1] if single_obj_mode else objs
        for obj in active_objs:
            if not (obj.flags & OBJ_FLAG_VISIBLE):
                continue
            do_spin = bool(obj.flags & OBJ_FLAG_SPIN)
            do_pad = bool(obj.flags & OBJ_FLAG_PAD)
            eff_ax = (obj.ax + ((spin_tick * obj.sp_ax) if do_spin else 0) + (pad_ax if do_pad else 0)) & 0xFF
            eff_ay = (obj.ay + ((spin_tick * obj.sp_ay) if do_spin else 0) + (pad_ay if do_pad else 0)) & 0xFF
            M = matrix(eff_ax, eff_ay)
            m = models_by_base[obj.model_base]
            stride = 48 if (obj.flags & OBJ_FLAG_TEXTURED) else 32
            obj_words = []
            for k in range(obj.ntri):
                w = obj_tri_record(M, L, dist, m[stride * k:stride * k + stride], k, obj,
                                   near_clip=near_clip, z_near=z_near)
                if w is not None:
                    obj_words += w
            words += obj_words
            per_obj.append((obj, obj_words))
        words.append(record.end_frame_word())
        out.append(per_obj if return_per_obj else words)
    return out
