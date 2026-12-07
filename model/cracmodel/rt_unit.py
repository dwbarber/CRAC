"""Bit-exact golden model for rtl/rt/rt_unit.sv (BVH2 + fixed-point Moller-Trumbore).

Matches Track M layouts (.claude/work/reports/models/rt.md):
- BVH2 node: 32 B (2 x 6 x s16 AABBs + 2 x u32 refs)
- Triangle:  32 B stride, 20 B active (v0, e1, e2 as s16 + tri_id u16)
- Ray in:    16 B (ox,oy,oz s16; dx,dy,dz s16 Q1.14; t_max u16; flags u16)
- Hit out:    8 B (t u16 grid, tri_id u16, u u16 Q0.16, v u16 Q0.16; 0xFFFF=miss)
"""
from __future__ import annotations

import struct

EMPTY_REF = 0xFFFFFFFF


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


def trace_ray(
    mem: bytearray,
    bvh_base: int,
    tri_base: int,
    ray_bytes: bytes,
    t_min: int = 8,
) -> tuple[int, int, int, int]:
    """Trace one 16 B ray through BVH2 bit-exact with rt_unit.sv. Returns (t, tri_id, u16, v16)."""
    ox, oy, oz, dx, dy, dz, t_max, flags = struct.unpack("<3h3hHH", ray_bytes[:16])
    o = (ox, oy, oz)
    d = (dx, dy, dz)
    any_hit = bool(flags & 1)
    cull_back = bool(flags & 2)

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
    t_best_q = t_max << 4
    best_hit = False
    best_tri = 0xFFFF
    best_det = 1
    best_un = 0
    best_vn = 0

    def test_leaf(ref: int) -> bool:
        nonlocal t_best_q, best_hit, best_tri, best_det, best_un, best_vn
        cnt = ((ref >> 27) & 0xF) + 1
        first = ref & 0x07FFFFFF
        for k in range(cnt):
            off = tri_base + (first + k) * 32
            v0x, v0y, v0z, e1x, e1y, e1z, e2x, e2y, e2z, tid = struct.unpack_from("<3h3h3hH", mem, off)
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

        # Visit near child first (test leaves immediately, push inner nodes so near is popped first)
        order = [(h0, tn0, ref0), (h1, tn1, ref1)]
        if h0 and h1 and tn1 < tn0:
            order = [(h1, tn1, ref1), (h0, tn0, ref0)]

        # Leaves tested immediately in near-first order; inner nodes pushed far-first so near is on top
        inners = []
        for h, tn, ref in order:
            if not h:
                continue
            if ref & (1 << 31):
                if test_leaf(ref):
                    stack.clear()
                    inners.clear()
                    break
            else:
                inners.append((ref & 0x07FFFFFF, tn))
        for item in reversed(inners):
            if len(stack) < 16:
                stack.append(item)

    if not best_hit:
        return (0xFFFF, 0xFFFF, 0, 0)
    t_out = min(0xFFFE, t_best_q >> 4)
    u16 = min(0xFFFF, (best_un << 16) // best_det)
    v16 = min(0xFFFF, (best_vn << 17) // best_det)
    return (t_out, best_tri, u16, v16)


def trace_batch(
    mem: bytearray,
    bvh_base: int,
    tri_base: int,
    ray_base: int,
    hit_base: int,
    count: int,
    t_min: int = 8,
) -> None:
    """Trace `count` rays from `ray_base` and write 8 B hits to `hit_base`."""
    for i in range(count):
        rb = bytes(mem[ray_base + i * 16 : ray_base + (i + 1) * 16])
        hit = trace_ray(mem, bvh_base, tri_base, rb, t_min=t_min)
        struct.pack_into("<4H", mem, hit_base + i * 8, *hit)
