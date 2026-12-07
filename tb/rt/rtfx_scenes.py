"""Small RT scenes and cameras for the RT frame unit bench (model memory = chip A offsets)."""
import math
import random
import struct
from cracmodel import rt_unit as rt

# Chip A layout for the unit bench (all inside AW=20)
SA_BVH, SA_TRI = 0x8_0000, 0x8_0200          # 5-triangle scene from tb/rt/test_rt.py
LEG_RAY, LEG_HIT = 0x8_0800, 0x9_0000        # 16-ray legacy batch
RND_RAY, RND_HIT = 0x8_0C00, 0x9_0100        # 16 random mode-0 rays (fp_en=1)
SF_BVH, SF_TRI = 0x8_4000, 0x8_4200          # from_prim scene
SF_RAY = 0x8_4800
SC_BVH, SC_TRI = 0x8_6000, 0x8_7000          # comb BVH (stack overflow)
SC_RAY = 0x8_7800
CAM_BASE = 0xA_0000                          # cameras at CAM_BASE + 32*k


def norm_q14(vx, vy, vz):
    L = math.sqrt(vx * vx + vy * vy + vz * vz)
    return tuple(max(-16384, min(16384, int(round(c / L * 16384)))) for c in (vx, vy, vz))


SA2_BVH, SA2_TRI = 0x8_8000, 0x8_8200        # scene A geometry with HI_IDS
SF2_BVH, SF2_TRI, SF2_RAY = 0x8_8400, 0x8_8600, 0x8_8800
# Scene A ids remapped to tri_id >= 256 up to 0x7FFE, all with low byte 0xFE: a from_prim compare
# that ignored bits [14:8] would skip every occluder in the shadow pass.
HI_IDS = (0x7FFE, 0x00FE, 0x01FE, 0x3AFE, 0x55FE)


def build_scene_a(mem, bvh=SA_BVH, tri=SA_TRI, ids=(101, 102, 103, 104, 105)):
    """tb/rt/test_rt.py scene: two-level BVH2, 5 triangles (tri ids 101..105 by default)."""
    tris = [
        ((-600, -600, 1200), (200, -600, 1200), (-600, 400, 1200)),
        ((-200, -400, 2200), (600, -400, 2200), (200, 600, 2200)),
        ((100, -500, 1600), (900, -500, 1400), (400, 500, 1800)),
        ((-900, -900, 3200), (900, -900, 3200), (0, 900, 3200)),
        ((-400, -300, 900), (100, -300, 900), (-150, 200, 900)),
    ]
    for i, ((v0, v1, v2), tid) in enumerate(zip(tris, ids)):
        mem[tri + i * 32:tri + (i + 1) * 32] = rt.pack_tri(v0, v1, v2, tid)
    mem[bvh:bvh + 32] = rt.pack_bvh_node(
        (-600, -600, 900, 600, 600, 2200), (-900, -900, 1400, 900, 900, 3200),
        rt.make_inner_ref(1), rt.make_leaf_ref(2, 2))
    mem[bvh + 32:bvh + 64] = rt.pack_bvh_node(
        (-400, -300, 900, 100, 200, 900), (-600, -600, 1200, 600, 600, 2200),
        rt.make_leaf_ref(4, 1), rt.make_leaf_ref(0, 2))


def legacy_rays():
    """The 16-ray batch of tb/rt/test_rt.py (flags 0/1/2 only)."""
    n = norm_q14
    return [
        rt.pack_ray((-150, -100, 0), n(0, 0, 1), 6000, 0),
        rt.pack_ray((-450, -450, 0), n(0, 0, 1), 6000, 0),
        rt.pack_ray((350, 0, 0), n(0, 0, 1), 6000, 0),
        rt.pack_ray((0, 400, 0), n(0, 0, 1), 6000, 0),
        rt.pack_ray((1500, 1500, 0), n(0, 0, 1), 6000, 0),
        rt.pack_ray((0, 0, 0), n(0.25, -0.1, 1.0), 6000, 0),
        rt.pack_ray((0, 0, 0), n(-0.3, 0.1, 1.0), 6000, 0),
        rt.pack_ray((-100, -50, 0), n(0.05, 0.05, 1.0), 6000, 1),
        rt.pack_ray((0, 0, 4000), n(0, 0, -1), 6000, 0),
        rt.pack_ray((0, 0, 4000), n(0, 0, -1), 6000, 2),
        rt.pack_ray((-200, 0, 0), n(0.15, -0.15, 0.95), 6000, 0),
        rt.pack_ray((200, -200, 0), n(-0.1, 0.2, 0.97), 6000, 0),
        rt.pack_ray((0, 0, 0), n(0, 0, 1), 800, 0),
        rt.pack_ray((400, 400, 0), n(-0.2, -0.2, 0.96), 6000, 0),
        rt.pack_ray((-800, -800, 0), n(0.02, 0.02, 1.0), 6000, 0),
        rt.pack_ray((0, 0, 0), n(0.8, 0.6, 0.0), 6000, 0),
    ]


def aim_camera(pos, center_dir_q14, cx, cy, rh, rv, light, t_max_p=6000):
    """Camera whose direction at pixel (cx, cy) is center_dir (Q1.14); rh/rv in Q1.22."""
    blc = tuple(center_dir_q14[c] - ((cx * rh[c] + cy * rv[c]) >> 8) for c in range(3))
    return rt.CameraRecord(tuple(pos), blc, tuple(rh), tuple(rv), tuple(light), t_max_p)


# Span 8x8 at (100, 60); center pixel (104, 64) aims at the 105/101 corner region.
SPAN_A = rt.Span(100, 60, 8, 8)
CAM_A = aim_camera((-150, -50, 0), (2700, -4300, 16384), 104, 64,
                   (32000, 0, 0), (0, 32000, 0), (500, 1000, -2000))
# Clamping camera: d_x clamps to +16384 for x > 104, d_y to -16384 for y > 64 (inside the span)
CAM_CLAMP = rt.CameraRecord((-1500, 1200, 0), (3072, -8192, 16000), (32767, 0, 1000),
                            (0, -32767, 0), (0, 0, 0), 6000)


def random_camera(r: random.Random):
    """Seeded camera + span (4x4) aimed into scene A; all fields within s16."""
    x0 = 2 * r.randrange(0, 154)
    y0 = r.randrange(0, 236)
    cx, cy = x0 + 2, y0 + 2
    lim_h = min(32000, 12000 * 256 // max(cx, 1))
    lim_v = min(32000, 12000 * 256 // max(cy, 1))
    rh = (r.randint(lim_h // 4, lim_h) * r.choice((-1, 1)), r.randint(-lim_h // 8, lim_h // 8), r.randint(-lim_h // 8, lim_h // 8))
    rv = (r.randint(-lim_v // 8, lim_v // 8), r.randint(lim_v // 4, lim_v) * r.choice((-1, 1)), r.randint(-lim_v // 8, lim_v // 8))
    pos = (r.randint(-300, 300), r.randint(-300, 300), r.randint(-300, 300))
    cen = r.choice(((-150, -133, 900), (-333, -267, 1200), (200, -67, 2200), (467, -167, 1600)))
    tgt = (cen[0] + r.randint(-60, 60), cen[1] + r.randint(-60, 60), cen[2])
    cd = norm_q14(*(tgt[c] - pos[c] for c in range(3)))
    light = r.choice(((r.randint(-3000, 3000), r.randint(-3000, 3000), r.randint(-3000, 0)),
                      (r.choice((-30000, 30000)), r.randint(-30000, 30000), -30000)))  # n >= 16
    return aim_camera(pos, cd, cx, cy, rh, rv, light, r.choice((6000, 0xFFFF))), rt.Span(x0, y0, 4, 4)


def random_rays(r: random.Random, n=16):
    """Seeded mode-0 rays into scene A with random any_hit/cull_back and from_prim+1 in flags[15:2]."""
    out = []
    for _ in range(n):
        o = (r.randint(-300, 300), r.randint(-300, 300), r.choice((0, 0, 0, r.randint(-500, 4000))))
        tgt = (r.randint(-500, 500), r.randint(-500, 500), r.choice((900, 1200, 1600, 2200, 3200)))
        d = norm_q14(*(tgt[c] - o[c] for c in range(3)))
        fp = r.choice((0, 0, 101, 102, 103, 104, 105, r.randrange(0, 0x3FFE)))
        flags = r.randrange(4) | ((fp + 1 if fp else 0) << 2)
        out.append(rt.pack_ray(o, d, r.choice((6000, 0xFFFF, 1500)), flags))
    return out


def build_scene_f(mem):
    """from_prim scene: tri 7 at z=1000 in front of tri 9 at z=2000, both covering the axis."""
    big = lambda z, tid: rt.pack_tri((-800, -800, z), (800, -800, z), (0, 800, z), tid)
    mem[SF_TRI:SF_TRI + 32] = big(1000, 7)
    mem[SF_TRI + 32:SF_TRI + 64] = big(2000, 9)
    mem[SF_BVH:SF_BVH + 32] = rt.pack_bvh_node(
        (-800, -800, 1000, 800, 800, 2000), (-800, -800, 1000, 800, 800, 2000),
        rt.make_leaf_ref(0, 2), rt.EMPTY_REF)


def from_prim_rays():
    """(origin, dir, t_max, flags) rays: from_prim = none, 7, 9, other, plus any_hit and cull bits."""
    d = norm_q14(0.05, 0.02, 1.0)
    fl = lambda fp, low=0: ((fp + 1) << 2) | low if fp is not None else low
    return [
        rt.pack_ray((0, 0, 0), d, 6000, fl(None)),
        rt.pack_ray((0, 0, 0), d, 6000, fl(7)),        # skip 7 -> hits 9
        rt.pack_ray((0, 0, 0), d, 6000, fl(9)),        # skip 9 -> still 7
        rt.pack_ray((0, 0, 0), d, 6000, fl(1234)),
        rt.pack_ray((0, 0, 0), d, 6000, fl(7, 1)),     # any_hit + skip 7
        rt.pack_ray((0, 0, 0), d, 1500, fl(7)),        # skip 7, t_max before 9 -> miss
        rt.pack_ray((100, 50, 1000), d, 6000, fl(7)),  # self ray from tri 7's plane
        rt.pack_ray((100, 50, 1000), d, 6000, fl(None)),
    ]


COMB_DEPTH = 22


def build_scene_comb(mem):
    """Comb BVH: spine S_k (node k) with child0 = S_{k+1} (near) and child1 = E_k (node 32+k, far).

    A ray down the axis pushes one E per level, so the stack exceeds 16 entries and pushes drop.
    The deepest spine node holds the near target (tri id 500); E_k leaves hold tri 200+k at z=4000+10k.
    """
    D = COMB_DEPTH
    for k in range(D):
        mem[SC_TRI + k * 32:SC_TRI + (k + 1) * 32] = rt.pack_tri(
            (-800, -800, 4000 + 10 * k), (800, -800, 4000 + 10 * k), (0, 800, 4000 + 10 * k), 200 + k)
    mem[SC_TRI + D * 32:SC_TRI + (D + 1) * 32] = rt.pack_tri(
        (-800, -800, 2000), (800, -800, 2000), (0, 800, 2000), 500)
    for k in range(D):
        if k + 1 < D:
            near = ((-800, -800, 100 + k), (800, 800, 2000))
            ref0 = rt.make_inner_ref(k + 1)
        else:
            near = ((-800, -800, 1900), (800, 800, 2100))
            ref0 = rt.make_leaf_ref(D, 1)
        node = rt.pack_bvh_node((*near[0], *near[1]), (-800, -800, 3000 + k, 800, 800, 4000 + 10 * k),
                                ref0, rt.make_inner_ref(32 + k))
        mem[SC_BVH + k * 32:SC_BVH + (k + 1) * 32] = node
        mem[SC_BVH + (32 + k) * 32:SC_BVH + (33 + k) * 32] = rt.pack_bvh_node(
            (-800, -800, 4000 + 10 * k, 800, 800, 4000 + 10 * k), (0, 0, 0, 0, 0, 0),
            rt.make_leaf_ref(k, 1), rt.EMPTY_REF)


def comb_rays():
    d = norm_q14(0.01, 0.01, 1.0)
    return [
        rt.pack_ray((0, 0, 0), d, 0xFFFF, 0),          # overflows
        rt.pack_ray((5000, 5000, 0), d, 0xFFFF, 0),    # misses the root boxes
        rt.pack_ray((-100, 50, 0), d, 0xFFFF, 0),      # overflows
        rt.pack_ray((0, 0, 0), d, 0xFFFF, 1),          # any_hit, overflows
    ]


def put(mem, off, data):
    mem[off:off + len(data)] = data


def hits(raw: bytes):
    return [struct.unpack_from("<4H", raw, i) for i in range(0, len(raw) - len(raw) % 8, 8)]


# ---- high tri ids (bits [14:8]) ---------------------------------------------------------------

SF2_IDS = (0x3E07, 0x3FFE, 0x0007)   # z = 1000, 1500, 2000; 0x3FFE is the largest skippable id


def build_scene_f2(mem):
    """Three stacked planes on the axis in one leaf with tri ids >= 256 (two share the low byte)."""
    for i, (tid, z) in enumerate(zip(SF2_IDS, (1000, 1500, 2000))):
        mem[SF2_TRI + 32 * i:SF2_TRI + 32 * (i + 1)] = rt.pack_tri((-800, -800, z), (800, -800, z), (0, 800, z), tid)
    mem[SF2_BVH:SF2_BVH + 32] = rt.pack_bvh_node(
        (-800, -800, 1000, 800, 800, 2000), (-800, -800, 1000, 800, 800, 2000),
        rt.make_leaf_ref(0, 3), rt.EMPTY_REF)


def from_prim_hi_rays():
    """from_prim = none, each id, a low-byte alias (0x0107), and the max 0x3FFE (flags 0xFFFC|x)."""
    d = norm_q14(0.05, 0.02, 1.0)
    fl = lambda fp, low=0: ((fp + 1) << 2) | low if fp is not None else low  # noqa: E731
    return [
        rt.pack_ray((0, 0, 0), d, 6000, fl(None)),
        rt.pack_ray((0, 0, 0), d, 6000, fl(0x3E07)),   # -> 0x3FFE
        rt.pack_ray((0, 0, 0), d, 6000, fl(0x0007)),   # -> 0x3E07 (low byte alias not skipped)
        rt.pack_ray((0, 0, 0), d, 6000, fl(0x0107)),   # -> 0x3E07
        rt.pack_ray((0, 0, 1200), d, 6000, fl(0x3FFE)),  # skips 0x3FFE -> 0x0007
        rt.pack_ray((0, 0, 1200), d, 6000, fl(0x3FFE, 1)),
        rt.pack_ray((0, 0, 1200), d, 6000, fl(0x00FE)),  # -> 0x3FFE
        rt.pack_ray((0, 0, 0), d, 1800, fl(0x3E07)),   # -> 0x3FFE within t_max
    ]


# ---- shadow corner cases ---------------------------------------------------------------------

def camera_light_at_p(mem):
    """2x2 span at (100, 60) over scene A where pixel (100, 60)'s hit point P equals the light (n == 0).

    The light is placed by the model: trace the primary ray, then P from shadow_setup.
    """
    cam = aim_camera((-150, -50, 0), (0, 0, 16384), 100, 60, (32000, 0, 0), (0, 32000, 0), (0, 0, 0))
    d = rt.raygen_dir(cam, 100, 60)
    hit, _ = rt.trace_ray_ex(mem, SA_BVH, SA_TRI, cam.pos, d, cam.t_max_p)
    assert hit[1] != rt.MISS
    P, _, _, _ = rt.shadow_setup(cam, hit[0], d)
    cam.light = P
    return cam, rt.Span(100, 60, 2, 2)


# P saturation: synthetic hit records (host-written, no mode 1) along directions with |d_c| = 1.0
CAM_SAT = rt.CameraRecord((20000, -20000, 0), (16384, -16384, 8000), (0, 0, 0), (0, 0, 0),
                          (-100, 100, 1000), 6000)
SPAN_SAT = rt.Span(0, 0, 2, 2)


def sat_records():
    """t, tri_field per pixel: P saturates on x/y (both signs), miss untouched, mixed shadow bits."""
    recs = [(0xFFFF, 0x7FFE, 0x1111, 0x2222), (0x8000, 0x80FE, 0x3333, 0x4444),
            (0x1234, rt.MISS, 0x5555, 0x6666), (1000, 0x01FE, 0x7777, 0x8888)]
    return b"".join(struct.pack("<4H", *r) for r in recs)


# Span ending at x = 319 (and y = 239)
SPAN_EDGE = rt.Span(312, 238, 8, 2)
CAM_EDGE = aim_camera((-150, -50, 0), (2450, -4550, 16384), 316, 239, (24000, 0, 0), (0, 24000, 0), (500, 1000, -2000))

# ovf_cnt saturation: 16x16 identical any_hit rays down the comb (each drops pushes once)
SPAN_OVF = rt.Span(0, 0, 16, 16)
CAM_COMB = rt.CameraRecord((0, 0, 0), norm_q14(0.01, 0.01, 1.0), (0, 0, 0), (0, 0, 0), (0, 0, 0), 0xFFFF)
SPAN_HI = rt.Span(100, 60, 8, 3)      # CAM_A rows 60-62: shadowed, miss and lit pixels
