"""Bit-exact golden model for rtl/rt/rt_unit.sv (BVH2 + fixed-point Moller-Trumbore).

Matches Track M layouts (.claude/work/reports/models/rt.md):
- BVH2 node: 32 B (2 x 6 x s16 AABBs + 2 x u32 refs)
- Triangle:  32 B stride, 20 B active (v0, e1, e2 as s16 + tri_id u16)
- Ray in:    16 B (ox,oy,oz s16; dx,dy,dz s16 Q1.14; t_max u16; flags u16)
- Hit out:    8 B (t u16 grid, tri_id u16, u u16 Q0.16, v u16 Q0.16; 0xFFFF=miss)
"""
from __future__ import annotations

import struct
from dataclasses import dataclass

EMPTY_REF = 0xFFFFFFFF

# Ray-in flags (16 B ray record, bytes 14-15)
FLAG_ANY_HIT = 1 << 0
FLAG_CULL_BACK = 1 << 1
FLAG_FP_SHIFT = 2            # flags[15:2] = from_prim + 1 when CTRL.fp_en (RT_FRAME_EN only)

# CSR_RT_CTRL (0x380) bits; [15:3] exist only with RT_FRAME_EN=1
CTRL_GO = 1 << 0
CTRL_BUSY = 1 << 1
CTRL_DONE = 1 << 2
CTRL_MODE_SHIFT = 3          # [4:3]
CTRL_MODE_MASK = 0x3 << CTRL_MODE_SHIFT
CTRL_FP_EN = 1 << 5
CTRL_RG_ANY_HIT = 1 << 6
CTRL_RG_CULL_BACK = 1 << 7
CTRL_OVF_SHIFT = 8           # [15:8] ovf_cnt, RO, saturating
CTRL_TMIN_SHIFT = 16

MODE_RAYBUF = 0              # parent behaviour: ray buffer in, hits out
MODE_RAYGEN = 1              # primary rays generated from the camera record over RT_SPAN
MODE_SHADOW = 2              # shadow pass over RT_SPAN, rewrites hit bytes 2-3
MODE_RESERVED = 3            # immediate done, no memory traffic

CAM_BYTES = 32
HIT_BYTES = 8
SHADOW_BIT = 0x8000          # tri_field = {occluded, tri_id[14:0]} after the shadow pass
MISS = 0xFFFF


def pack_bvh_node(box0, box1, ref0: int, ref1: int) -> bytes:
    """Pack one 32 B BVH2 node. box = (minx,miny,minz, maxx,maxy,maxz) s16."""
    return struct.pack("<6h6hII", *box0, *box1, ref0 & 0xFFFFFFFF, ref1 & 0xFFFFFFFF)


def make_leaf_ref(first_tri: int, count: int) -> int:
    assert 1 <= count <= 16
    return (1 << 31) | (((count - 1) & 0xF) << 27) | (first_tri & 0x07FFFFFF)


def make_inner_ref(node_idx: int) -> int:
    return node_idx & 0x07FFFFFF


def pack_tri(v0, v1, v2, tri_id: int) -> bytes:
    """Pack one 32 B triangle record (20 B active + 12 B padding)."""
    e1 = (v1[0] - v0[0], v1[1] - v0[1], v1[2] - v0[2])
    e2 = (v2[0] - v0[0], v2[1] - v0[1], v2[2] - v0[2])
    return struct.pack("<3h3h3hH", *v0, *e1, *e2, tri_id & 0xFFFF) + bytes(12)


def pack_ray(origin, direction_q14, t_max: int = 32767, flags: int = 0) -> bytes:
    """Pack one 16 B ray record."""
    return struct.pack("<3h3hHH", *origin, *direction_q14, t_max & 0xFFFF, flags & 0xFFFF)


def unpack_hit(raw: bytes) -> tuple[int, int, int, int]:
    """Unpack one 8 B hit record -> (t_grid, tri_id, u16, v16)."""
    return struct.unpack("<4H", raw[:8])


def _clamp(v: int, lo: int, hi: int) -> int:
    return lo if v < lo else (hi if v > hi else v)


def _slab_test(o, inv_d, d_zero, box, t_min: int, t_best_grid: int) -> tuple[bool, int]:
    """Exact conservative integer slab test matching rt_unit.sv."""
    tn = t_min
    tf = t_best_grid
    for a in range(3):
        bmin, bmax = box[a], box[a + 3]
        if d_zero[a]:
            if o[a] < bmin or o[a] > bmax:
                return False, 0xFFFF
        else:
            p0 = _clamp(((bmin - o[a]) * inv_d[a]) >> 10, -65536, 65535)
            p1 = _clamp(((bmax - o[a]) * inv_d[a]) >> 10, -65536, 65535)
            lo = min(p0, p1) - 2
            hi = max(p0, p1) + 2
            if lo > tn:
                tn = lo
            if hi < tf:
                tf = hi
    hit = (tn <= tf) and (tf >= t_min) and (tn <= t_best_grid)
    t_near = 0 if tn < 0 else min(tn, 0xFFFF)
    return hit, t_near


def _cross(a, b):
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _dot(a, b) -> int:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def trace_ray_ex(
    mem,
    bvh_base: int,
    tri_base: int,
    o,
    d,
    t_max: int,
    t_min: int = 8,
    any_hit: bool = False,
    cull_back: bool = False,
    from_prim: int | None = None,
) -> tuple[tuple[int, int, int, int], bool]:
    """Trace one ray bit-exact with rt_unit.sv. Returns ((t, tri_id, u16, v16), ovf).

    `from_prim`: triangle whose tri_id equals it is skipped before MT (R4, spec 3.6).
    `ovf`: at least one BVH stack push was dropped (R8). The RTL policy is normative:
    two inner children hit with sp >= 15 drops both; one inner child with sp == 16 drops it.
    """
    o = (int(o[0]), int(o[1]), int(o[2]))
    d = (int(d[0]), int(d[1]), int(d[2]))
    inv_d = [0, 0, 0]
    d_zero = [False, False, False]
    for a in range(3):
        da = d[a]
        if abs(da) < 16:
            d_zero[a] = True
            inv_d[a] = 0
        else:
            q = (1 << 24) // abs(da)
            inv_d[a] = -q if da < 0 else q

    t_min_q = t_min << 4
    t_best_q = (t_max & 0xFFFF) << 4
    best_hit = False
    best_tri = 0xFFFF
    best_det = 1
    best_un = 0
    best_vn = 0
    ovf = False

    def test_leaf(ref: int) -> bool:
        nonlocal t_best_q, best_hit, best_tri, best_det, best_un, best_vn
        cnt = ((ref >> 27) & 0xF) + 1
        first = ref & 0x07FFFFFF
        for k in range(cnt):
            off = tri_base + (first + k) * 32
            v0x, v0y, v0z, e1x, e1y, e1z, e2x, e2y, e2z, tid = struct.unpack_from("<3h3h3hH", mem, off)
            if from_prim is not None and tid == from_prim:
                continue
            v0 = (v0x, v0y, v0z)
            e1 = (e1x, e1y, e1z)
            e2 = (e2x, e2y, e2z)
            T = (o[0] - v0[0], o[1] - v0[1], o[2] - v0[2])
            P = tuple(c >> 7 for c in _cross(d, e2))
            Q = tuple(c >> 8 for c in _cross(T, e1))
            det = _dot(e1, P)
            u_n = _dot(T, P)
            v_n = _dot(d, Q)
            t_n = _dot(e2, Q)
            if det < 0:
                if cull_back:
                    continue
                det, u_n, v_n, t_n = -det, -u_n, -v_n, -t_n
            if det <= 0 or u_n < 0 or v_n < 0 or (u_n + (v_n << 1)) > det or t_n <= 0:
                continue
            tq = (t_n << 19) // det
            if tq > 0x1FFFFF:
                tq = 0x1FFFFF
            if tq > t_min_q and tq < t_best_q:
                t_best_q = tq
                best_hit = True
                best_tri = tid
                best_det = det
                best_un = u_n
                best_vn = v_n
                if any_hit:
                    return True
        return False

    # Stack entries: (node_idx, t_near)
    stack: list[tuple[int, int]] = [(0, 0)]
    while stack:
        node_idx, tn_entry = stack.pop()
        t_best_grid = t_best_q >> 4
        if tn_entry > t_best_grid:
            continue
        vals = struct.unpack_from("<6h6hII", mem, bvh_base + node_idx * 32)
        box0 = vals[0:6]
        box1 = vals[6:12]
        ref0, ref1 = vals[12], vals[13]

        h0, tn0 = (False, 0xFFFF) if ref0 == EMPTY_REF else _slab_test(o, inv_d, d_zero, box0, t_min, t_best_grid)
        h1, tn1 = (False, 0xFFFF) if ref1 == EMPTY_REF else _slab_test(o, inv_d, d_zero, box1, t_min, t_best_grid)

        # Near child first (a = near, b = far); swap only when both hit and child 1 is strictly nearer
        order = [(h0, tn0, ref0), (h1, tn1, ref1)]
        if h0 and h1 and tn1 < tn0:
            order = [(h1, tn1, ref1), (h0, tn0, ref0)]

        # S_NODE_DEC: inner pushes happen before the leaf tests (far first so near is on top)
        inners = [(ref & 0x07FFFFFF, tn) for h, tn, ref in order if h and not (ref & (1 << 31))]
        if len(inners) == 2:
            if len(stack) < 15:
                stack.append(inners[1])
                stack.append(inners[0])
            else:
                ovf = True
        elif len(inners) == 1:
            if len(stack) < 16:
                stack.append(inners[0])
            else:
                ovf = True

        # Leaves tested near-first; an any_hit accept clears the stack (stk_sp <= 0)
        for h, tn, ref in order:
            if h and (ref & (1 << 31)):
                if test_leaf(ref):
                    stack.clear()
                    break

    if not best_hit:
        return (0xFFFF, 0xFFFF, 0, 0), ovf
    t_out = min(0xFFFE, t_best_q >> 4)
    u16 = min(0xFFFF, (best_un << 16) // best_det)
    v16 = min(0xFFFF, (best_vn << 17) // best_det)
    return (t_out, best_tri, u16, v16), ovf


def trace_ray(
    mem: bytearray,
    bvh_base: int,
    tri_base: int,
    ray_bytes: bytes,
    t_min: int = 8,
) -> tuple[int, int, int, int]:
    """Trace one 16 B ray through BVH2 bit-exact with rt_unit.sv. Returns (t, tri_id, u16, v16)."""
    ox, oy, oz, dx, dy, dz, t_max, flags = struct.unpack("<3h3hHH", ray_bytes[:16])
    hit, _ = trace_ray_ex(
        mem, bvh_base, tri_base, (ox, oy, oz), (dx, dy, dz), t_max, t_min=t_min,
        any_hit=bool(flags & FLAG_ANY_HIT), cull_back=bool(flags & FLAG_CULL_BACK),
    )
    return hit


def trace_batch(
    mem: bytearray,
    bvh_base: int,
    tri_base: int,
    ray_base: int,
    hit_base: int,
    count: int,
    t_min: int = 8,
    fp_en: bool = False,
) -> int:
    """Mode 0: trace `count` rays from `ray_base` and write 8 B hits to `hit_base`.

    `fp_en` (CTRL[5], RT_FRAME_EN only): ray flags[15:2] = from_prim + 1 (0 = none).
    Returns the CTRL[15:8] ovf_cnt this go would leave (rays with a dropped push, sat 255).
    """
    ovf_cnt = 0
    for i in range(count):
        ox, oy, oz, dx, dy, dz, t_max, flags = struct.unpack_from("<3h3hHH", mem, ray_base + i * 16)
        fp = (flags >> FLAG_FP_SHIFT) & 0x3FFF if fp_en else 0
        hit, ovf = trace_ray_ex(
            mem, bvh_base, tri_base, (ox, oy, oz), (dx, dy, dz), t_max, t_min=t_min,
            any_hit=bool(flags & FLAG_ANY_HIT), cull_back=bool(flags & FLAG_CULL_BACK),
            from_prim=(fp - 1) if fp else None,
        )
        struct.pack_into("<4H", mem, hit_base + i * 8, *hit)
        if ovf:
            ovf_cnt = min(255, ovf_cnt + 1)
    return ovf_cnt


# ---------------------------------------------------------------------------
# RT_FRAME_EN: camera record, span, raygen (R6), shadow pass
# ---------------------------------------------------------------------------

def _s16_ok(v: int) -> bool:
    return -32768 <= v <= 32767


def _sat_s16(v: int) -> int:
    return _clamp(v, -32768, 32767)


@dataclass
class CameraRecord:
    """32 B camera record at CSR_RT_CAM_BASE (spec 3.1).

    pos:   s16 grid ray origin          blc: s16 Q1.14 direction to pixel (0,0)
    rh/rv: s16 Q1.22 step per +x / +y   light: s16 grid point light
    t_max_p: u16 grid t_max for primary rays
    """
    pos: tuple[int, int, int]
    blc: tuple[int, int, int]
    rh: tuple[int, int, int]
    rv: tuple[int, int, int]
    light: tuple[int, int, int]
    t_max_p: int = 0xFFFF

    def pack(self) -> bytes:
        vals = (*self.pos, *self.blc, *self.rh, *self.rv, *self.light)
        assert all(_s16_ok(int(v)) for v in vals), "camera field out of s16 range"
        assert 0 <= self.t_max_p <= 0xFFFF
        return struct.pack("<15hH", *(int(v) for v in vals), int(self.t_max_p))

    @classmethod
    def unpack(cls, raw: bytes) -> "CameraRecord":
        v = struct.unpack("<15hH", bytes(raw[:CAM_BYTES]))
        return cls(tuple(v[0:3]), tuple(v[3:6]), tuple(v[6:9]), tuple(v[9:12]), tuple(v[12:15]), v[15])


def pack_camera(pos, blc, rh, rv, light, t_max_p: int = 0xFFFF) -> bytes:
    return CameraRecord(tuple(pos), tuple(blc), tuple(rh), tuple(rv), tuple(light), t_max_p).pack()


def _as_cam(cam) -> CameraRecord:
    return cam if isinstance(cam, CameraRecord) else CameraRecord.unpack(cam)


@dataclass
class Span:
    """RT_SPAN (0x39C): x0 and w are even (stored halved)."""
    x0: int
    y0: int
    w: int
    h: int

    def pack(self) -> int:
        return pack_span(self.x0, self.y0, self.w, self.h)


def pack_span(x0: int, y0: int, w: int, h: int) -> int:
    """CSR_RT_SPAN word: [7:0] x0/2, [15:8] y0, [23:16] w/2, [31:24] h."""
    assert x0 % 2 == 0 and w % 2 == 0, "x0 and w must be even"
    assert 0 <= x0 // 2 <= 255 and 0 <= y0 <= 255 and 0 <= w // 2 <= 255 and 0 <= h <= 255
    return (x0 // 2) | (y0 << 8) | ((w // 2) << 16) | (h << 24)


def unpack_span(word: int) -> Span:
    return Span(2 * (word & 0xFF), (word >> 8) & 0xFF, 2 * ((word >> 16) & 0xFF), (word >> 24) & 0xFF)


def _as_span(span) -> Span:
    if isinstance(span, Span):
        return span
    if isinstance(span, int):
        return unpack_span(span)
    return Span(*span)


def ctrl_word(mode: int, t_min: int = 8, go: bool = True, fp_en: bool = False,
              rg_any_hit: bool = False, rg_cull_back: bool = False) -> int:
    """CSR_RT_CTRL write value (mode written together with go)."""
    return ((t_min & 0xFFFF) << CTRL_TMIN_SHIFT) | ((mode & 3) << CTRL_MODE_SHIFT) \
        | (CTRL_FP_EN if fp_en else 0) | (CTRL_RG_ANY_HIT if rg_any_hit else 0) \
        | (CTRL_RG_CULL_BACK if rg_cull_back else 0) | (CTRL_GO if go else 0)


def raygen_dir(cam, x: int, y: int) -> tuple[int, int, int]:
    """Primary direction for absolute pixel (x, y) (spec 3.2): clamp((blc<<8 + x*rh + y*rv) >> 8, +-16384)."""
    cam = _as_cam(cam)
    return tuple(
        _clamp(((cam.blc[c] << 8) + x * cam.rh[c] + y * cam.rv[c]) >> 8, -16384, 16384) for c in range(3)
    )


def span_pixels(span):
    """Row-major (x fastest) iteration: yields (idx, x, y) with absolute pixel coordinates."""
    sp = _as_span(span)
    idx = 0
    for yr in range(sp.h):
        for xr in range(sp.w):
            yield idx, sp.x0 + xr, sp.y0 + yr
            idx += 1


def raygen_rays(cam, span, any_hit: bool = False, cull_back: bool = False) -> list[bytes]:
    """The 16 B ray records mode 1 generates for `span`, in scan order (pixel idx order).

    Tracing these in mode 0 gives the same hits as mode 1 (no from_prim, flags from the CTRL bits).
    """
    cam = _as_cam(cam)
    flags = (FLAG_ANY_HIT if any_hit else 0) | (FLAG_CULL_BACK if cull_back else 0)
    return [pack_ray(cam.pos, raygen_dir(cam, x, y), cam.t_max_p, flags) for _, x, y in span_pixels(span)]


def raygen_span(mem, bvh_base: int, tri_base: int, cam, span, hit_base: int, t_min: int = 8,
                any_hit: bool = False, cull_back: bool = False) -> int:
    """Mode 1: primary rays over `span`, 8 B hits at hit_base + 8*idx. Returns ovf_cnt (sat 255)."""
    cam = _as_cam(cam)
    ovf_cnt = 0
    for idx, x, y in span_pixels(span):
        hit, ovf = trace_ray_ex(mem, bvh_base, tri_base, cam.pos, raygen_dir(cam, x, y), cam.t_max_p,
                                t_min=t_min, any_hit=any_hit, cull_back=cull_back)
        struct.pack_into("<4H", mem, hit_base + HIT_BYTES * idx, *hit)
        if ovf:
            ovf_cnt = min(255, ovf_cnt + 1)
    return ovf_cnt


def shadow_setup(cam, t: int, d) -> tuple[tuple[int, int, int], tuple[int, int, int], int, int]:
    """Shadow ray for a primary hit at t along d (spec 3.5 steps 3-7). Returns (P, ds, t_max_s, n).

    n == 0 means the light is at P: no trace, occluded = 0 (ds = 0, t_max_s = 1 then).
    """
    cam = _as_cam(cam)
    P = tuple(_sat_s16(cam.pos[c] + ((t * d[c]) >> 14)) for c in range(3))
    L = tuple(cam.light[c] - P[c] for c in range(3))
    m = max(abs(L[0]), abs(L[1]), abs(L[2]))
    n = m.bit_length()
    if n == 0:
        return P, (0, 0, 0), 1, 0
    ds = tuple((L[c] * (1 << (17 - n))) >> 3 for c in range(3))
    t_max_s = 0xFFFF if n >= 16 else (1 << n)
    return P, ds, t_max_s, n


def shadow_span(mem, bvh_base: int, tri_base: int, cam, span, hit_base: int, t_min: int = 8) -> int:
    """Mode 2: shadow pass over `span`; rewrites bytes 2-3 of hit pixels to {occluded, tri_id[14:0]}.

    Miss records (tri_field 0xFFFF) are untouched. Returns ovf_cnt (sat 255).
    """
    cam = _as_cam(cam)
    ovf_cnt = 0
    for idx, x, y in span_pixels(span):
        a = hit_base + HIT_BYTES * idx
        t, tri_field = struct.unpack_from("<HH", mem, a)
        if tri_field == MISS:
            continue
        tri15 = tri_field & 0x7FFF
        P, ds, t_max_s, n = shadow_setup(cam, t, raygen_dir(cam, x, y))
        occ = False
        if n != 0:
            hit, ovf = trace_ray_ex(mem, bvh_base, tri_base, P, ds, t_max_s, t_min=t_min,
                                    any_hit=True, cull_back=False, from_prim=tri15)
            occ = hit[1] != MISS
            if ovf:
                ovf_cnt = min(255, ovf_cnt + 1)
        struct.pack_into("<H", mem, a + 2, (SHADOW_BIT if occ else 0) | tri15)
    return ovf_cnt


shadow_pass = shadow_span


T_MIN_RESET = 8               # CTRL[31:16] reset value


def effective_t_min(ctrl: int, t_min_prev: int = T_MIN_RESET) -> int:
    """t_min the unit holds after a CTRL write while idle: a t_min field of 0 keeps the old value."""
    t_min = (ctrl >> CTRL_TMIN_SHIFT) & 0xFFFF
    return t_min if t_min else t_min_prev


def run_go(mem, ctrl: int, bvh_base: int, tri_base: int, ray_base: int = 0, hit_base: int = 0,
           count: int = 0, cam_base: int = 0, span=0, t_min_prev: int = T_MIN_RESET) -> int:
    """One CSR_RT_CTRL go with RT_FRAME_EN=1, dispatched on mode. Returns ovf_cnt for CTRL[15:8].

    `mem` is indexed by the same addresses the CSRs hold (the caller picks the offset space).
    `t_min_prev` is the t_min the unit held before this write (used when CTRL[31:16] == 0).
    """
    mode = (ctrl & CTRL_MODE_MASK) >> CTRL_MODE_SHIFT
    t_min = effective_t_min(ctrl, t_min_prev)
    if mode == MODE_RAYBUF:
        return trace_batch(mem, bvh_base, tri_base, ray_base, hit_base, count, t_min=t_min,
                           fp_en=bool(ctrl & CTRL_FP_EN))
    if mode == MODE_RESERVED:
        return 0
    sp = _as_span(span)
    if sp.w == 0 or sp.h == 0:
        return 0
    cam = CameraRecord.unpack(bytes(mem[cam_base:cam_base + CAM_BYTES]))
    if mode == MODE_RAYGEN:
        return raygen_span(mem, bvh_base, tri_base, cam, sp, hit_base, t_min,
                           any_hit=bool(ctrl & CTRL_RG_ANY_HIT), cull_back=bool(ctrl & CTRL_RG_CULL_BACK))
    return shadow_span(mem, bvh_base, tri_base, cam, sp, hit_base, t_min)
