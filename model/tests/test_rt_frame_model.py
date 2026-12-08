"""Golden-model tests for the RT frame path (addon/16b): raygen, any_hit, from_prim, overflow policy,
shadow pass, shade kernel, full 320x240 frame."""
import os
import random
import struct

import numpy as np

from cracmodel import compute as cm
from cracmodel import rt_frame as rf
from cracmodel import rt_unit as rt

BIG = (-1000, -1000, -1000, 1000, 1000, 3000)


def _cam(**kw):
    d = dict(pos=(0, 0, 0), blc=(0, 0, 16384), rh=(0, 0, 0), rv=(0, 0, 0), light=(0, 0, 0), t_max_p=30000)
    d.update(kw)
    return rt.CameraRecord(**d)


def test_camera_and_span_pack():
    cam = _cam(pos=(1, -2, 3), blc=(4, -5, 6), rh=(7, 8, -9), rv=(10, 11, 12), light=(-13, 14, 15), t_max_p=0xFFFE)
    raw = cam.pack()
    assert len(raw) == 32 and raw[30:32] == b"\xfe\xff" and raw[0:2] == b"\x01\x00"
    assert rt.CameraRecord.unpack(raw) == cam
    w = rt.pack_span(100, 60, 8, 8)
    assert w == (50 | (60 << 8) | (4 << 16) | (8 << 24))
    assert rt.unpack_span(w) == rt.Span(100, 60, 8, 8)
    assert rt.ctrl_word(rt.MODE_SHADOW, t_min=8) == (8 << 16) | (2 << 3) | 1


def test_raygen_dir_formula():
    cam = _cam(blc=(100, -200, 16000), rh=(300, 0, -5), rv=(0, -300, 7))
    # acc_x = 25600 + 3000 = 28600 -> 111; acc_y = -51200 - 900 = -52100 -> floor(-203.5) = -204
    # acc_z = 4096000 - 50 + 21 = 4095971 -> 15999
    assert rt.raygen_dir(cam, 10, 3) == (111, -204, 15999)
    assert rt.raygen_dir(cam, 0, 0) == (100, -200, 16000)
    clamp = _cam(blc=(16384, -16384, 0), rh=(300, -300, 0), rv=(0, 0, 0))
    assert rt.raygen_dir(clamp, 100, 0) == (16384, -16384, 0)
    # span order: row-major, x fastest, absolute x = x0 + x_rel
    rays = rt.raygen_rays(cam, (10, 3, 2, 2))
    assert len(rays) == 4
    assert struct.unpack("<3h", rays[0][6:12]) == (111, -204, 15999)
    assert struct.unpack("<3h", rays[1][6:12]) == rt.raygen_dir(cam, 11, 3)
    assert struct.unpack("<3h", rays[2][6:12]) == rt.raygen_dir(cam, 10, 4)


def test_shadow_setup_cases():
    # P = sat_s16(pos + ((t*d) >> 14)), floor
    cam = _cam(pos=(10, 20, 30), light=(1010, -480, 30))
    P, ds, tm, n = rt.shadow_setup(cam, 1000, (16384, -8192, -3))
    assert P == (1010, -480, 29) and n == 1 and ds == (0, 0, 8192) and tm == 2
    # n = 0: light at P
    cam0 = _cam(light=(1000, 0, 0))
    assert rt.shadow_setup(cam0, 1000, (16384, 0, 0))[3] == 0
    # n = 1, negative L
    assert rt.shadow_setup(_cam(light=(-1, 0, 0)), 0, (0, 0, 0)) == ((0, 0, 0), (-8192, 0, 0), 2, 1)
    # n = 14: ds = L exactly
    P, ds, tm, n = rt.shadow_setup(_cam(light=(-9000, 100, 5)), 0, (0, 0, 0))
    assert (ds, tm, n) == ((-9000, 100, 5), 16384, 14)
    # n = 15: ds = floor(L / 2)
    P, ds, tm, n = rt.shadow_setup(_cam(light=(20000, 0, -1)), 0, (0, 0, 0))
    assert (ds, tm, n) == ((10000, 0, -1), 32768, 15)
    # n = 16: t_max_s = 0xFFFF; ds = floor(L / 4); P saturates
    cam16 = _cam(pos=(32000, 0, 0), light=(-32768, 0, 0))
    P, ds, tm, n = rt.shadow_setup(cam16, 0xFFFE, (16384, 0, 0))
    assert P == (32767, 0, 0) and n == 16 and tm == 0xFFFF and ds == ((-65535) >> 2, 0, 0)
    assert max(abs(c) for c in ds) <= 16384


def _two_tri_mem(order_far_first=False):
    mem = bytearray(4096)
    a = rt.pack_tri((-500, -500, 1000), (500, -500, 1000), (-500, 500, 1000), tri_id=5)
    b = rt.pack_tri((-500, -500, 2000), (500, -500, 2000), (-500, 500, 2000), tri_id=7)
    tris = (b, a) if order_far_first else (a, b)
    mem[256:288], mem[288:320] = tris
    mem[0:32] = rt.pack_bvh_node((-500, -500, 1000, 500, 500, 2000), (0,) * 6, rt.make_leaf_ref(0, 2), rt.EMPTY_REF)
    return mem


def test_any_hit():
    mem = _two_tri_mem(order_far_first=True)
    o, d = (-100, -100, 0), (0, 0, 16384)
    hit, _ = rt.trace_ray_ex(mem, 0, 256, o, d, 5000)
    assert hit[:2] == (1000, 5)
    hit, _ = rt.trace_ray_ex(mem, 0, 256, o, d, 5000, any_hit=True)
    assert hit[:2] == (2000, 7)


def test_from_prim_skip():
    mem = _two_tri_mem()
    # Ray starting on tri 5's plane side, coplanar-ish self ray: without skip it hits itself
    o, d = (-100, -100, 990), (0, 0, 16384)
    assert rt.trace_ray_ex(mem, 0, 256, o, d, 5000, t_min=0)[0][1] == 5
    assert rt.trace_ray_ex(mem, 0, 256, o, d, 5000, t_min=0, from_prim=5)[0][1] == 7
    assert rt.trace_ray_ex(mem, 0, 256, o, d, 5000, t_min=0, from_prim=7)[0][1] == 5
    # Mode 0: flags[15:2] = from_prim + 1 honoured only with fp_en
    mem[1024:1040] = rt.pack_ray((-100, -100, 0), d, 5000, flags=(5 + 1) << rt.FLAG_FP_SHIFT)
    rt.trace_batch(mem, 0, 256, 1024, 1536, 1, fp_en=False)
    assert rt.unpack_hit(mem[1536:1544])[1] == 5
    rt.trace_batch(mem, 0, 256, 1024, 1536, 1, fp_en=True)
    assert rt.unpack_hit(mem[1536:1544])[1] == 7
    # legacy trace_ray ignores flags[15:2]
    assert rt.trace_ray(mem, 0, 256, bytes(mem[1024:1040]))[1] == 5


def _comb_mem(depth, target_at):
    """Comb BVH: node i (0..depth-1): child0 -> node i+1, child1 -> dead-end node.
    The dead-end visited from node `target_at` holds the target tri (id 9); others hold a miss tri (id 3)."""
    mem = bytearray(8192)
    tri_base = 4096
    mem[tri_base:tri_base + 32] = rt.pack_tri((500, 500, 1000), (900, 500, 1000), (500, 900, 1000), tri_id=3)
    mem[tri_base + 32:tri_base + 64] = rt.pack_tri((-500, -500, 1000), (500, -500, 1000), (-500, 500, 1000), 9)
    de_miss, de_tgt = depth, depth + 1
    for i in range(depth):
        c0 = rt.make_inner_ref(i + 1) if i < depth - 1 else rt.make_leaf_ref(0, 1)
        c1 = rt.make_inner_ref(de_tgt if i == target_at else de_miss)
        mem[i * 32:(i + 1) * 32] = rt.pack_bvh_node(BIG, BIG, c0, c1)
    mem[de_miss * 32:(de_miss + 1) * 32] = rt.pack_bvh_node(BIG, (0,) * 6, rt.make_leaf_ref(0, 1), rt.EMPTY_REF)
    mem[de_tgt * 32:(de_tgt + 1) * 32] = rt.pack_bvh_node(BIG, (0,) * 6, rt.make_leaf_ref(1, 1), rt.EMPTY_REF)
    return mem, tri_base


def test_overflow_policy_matches_rtl():
    o, d = (-100, -100, 0), (0, 0, 16384)
    # Depth 15: node 14 has one inner child at sp=14 -> no drop; target reachable
    mem, tb = _comb_mem(15, 14)
    hit, ovf = rt.trace_ray_ex(mem, 0, tb, o, d, 5000)
    assert hit[1] == 9 and not ovf
    # Depth 20: node 15 sees two inner children at sp=15 -> RTL drops both (old model kept the far one)
    mem, tb = _comb_mem(20, 15)
    hit, ovf = rt.trace_ray_ex(mem, 0, tb, o, d, 5000)
    assert hit[1] == rt.MISS and ovf
    # Target pushed at sp=14 survives; the drop at node 15 is still counted
    mem, tb = _comb_mem(20, 14)
    hit, ovf = rt.trace_ray_ex(mem, 0, tb, o, d, 5000)
    assert hit[1] == 9 and ovf
    # ovf_cnt per go counts rays with a drop
    for i in range(3):
        mem[6144 + 16 * i:6160 + 16 * i] = rt.pack_ray(o, d, 5000)
    assert rt.trace_batch(mem, 0, tb, 6144, 7168, 3) == 3


def test_shadow_pass_bits_and_idempotent():
    # Floor tri (id 1) at y=0 and an occluder (id 2) at y=500 between part of the floor and the light
    mem = bytearray(rf.MEM_BYTES)
    tris = [((-3000, 0, -3000), (-3000, 0, 3000), (3000, 0, -3000)),
            ((-3000, 0, 3000), (3000, 0, 3000), (3000, 0, -3000)),
            ((-400, 500, -400), (-400, 500, 400), (400, 500, -400))]
    bvh, tb, _ = rf.build_bvh(tris)
    mem[0:len(bvh)] = bvh
    mem[0x1000:0x1000 + len(tb)] = tb
    cam = rf.make_camera((0, 2000, -2000), (0, 0, 0), light=(0, 3000, 0), hfov_deg=60, width=16, height=16)
    span = rt.Span(0, 0, 16, 16)
    rt.raygen_span(mem, 0, 0x1000, cam, span, 0x8000)
    before = bytes(mem[0x8000:0x8000 + 8 * 256])
    rt.shadow_span(mem, 0, 0x1000, cam, span, 0x8000)
    after = bytes(mem[0x8000:0x8000 + 8 * 256])
    occ = 0
    for i in range(256):
        tb0, tf0 = struct.unpack_from("<HH", before, 8 * i)
        r1 = struct.unpack_from("<4H", after, 8 * i)
        if tf0 == rt.MISS:
            assert after[8 * i:8 * i + 8] == before[8 * i:8 * i + 8]
            continue
        assert r1[0] == tb0 and r1[2:] == struct.unpack_from("<2H", before, 8 * i + 4)
        assert r1[1] & 0x7FFF == tf0
        if r1[1] & rt.SHADOW_BIT:
            occ += 1
            assert tf0 in (0, 1)       # only floor pixels can be shadowed by the occluder
    assert occ > 0
    # the occluder itself is lit (own triangle skipped)
    assert any(struct.unpack_from("<H", after, 8 * i + 2)[0] == 2 for i in range(256))
    rt.shadow_span(mem, 0, 0x1000, cam, span, 0x8000)
    assert bytes(mem[0x8000:0x8000 + 8 * 256]) == after


def test_raygen_matches_mode0_and_run_go():
    sc = rf.demo_scene()
    mem = bytearray(rf.MEM_BYTES)
    rf.load_scene(mem, sc)
    span = rt.Span(120, 90, 8, 6)
    rays = rt.raygen_rays(sc.camera, span)
    for i, r in enumerate(rays):
        mem[0xC_0000 + 16 * i:0xC_0010 + 16 * i] = r
    rt.trace_batch(mem, sc.bvh_base, sc.tri_base, 0xC_0000, 0xC_1000, len(rays))
    rt.run_go(mem, rt.ctrl_word(rt.MODE_RAYGEN), sc.bvh_base, sc.tri_base, hit_base=0xC_2000,
              cam_base=rf.RT_CAM_OFF, span=span.pack())
    assert mem[0xC_1000:0xC_1000 + 8 * 48] == mem[0xC_2000:0xC_2000 + 8 * 48]
    snap = bytes(mem)
    assert rt.run_go(mem, rt.ctrl_word(rt.MODE_RESERVED), sc.bvh_base, sc.tri_base, hit_base=0xC_2000,
                     cam_base=rf.RT_CAM_OFF, span=span.pack()) == 0
    rt.run_go(mem, rt.ctrl_word(rt.MODE_RAYGEN), sc.bvh_base, sc.tri_base, hit_base=0xC_3000,
              cam_base=rf.RT_CAM_OFF, span=rt.pack_span(120, 90, 0, 6))
    assert bytes(mem) == snap


def test_shade_kernel_matches_reference():
    prog = cm.build_rt_shade_kernel()
    assert len(prog) <= 48 and len(rf.shade_kernel_program()) == 2 * len(prog)
    rng = random.Random(16)
    w, h = 16, 6
    mem = bytearray(0x30000)
    hitwin, fb = 0x10000, 0x0
    table = bytes(rng.randrange(256) for _ in range(2 * 2047))
    mem[hitwin + 0xF000:hitwin + 0xF000 + len(table)] = table
    for i in range(w * h):
        r = rng.random()
        tf = rt.MISS if r < 0.25 else (rng.randrange(2047) | (rt.SHADOW_BIT if r < 0.6 else 0))
        struct.pack_into("<4H", mem, hitwin + 8 * i, rng.randrange(65535), tf, rng.randrange(65536), 0)
    x0, y0, bg = 40, 7, 0x1D           # bg > 15 is masked to 4 bits
    cm.run_dispatch(prog, mem, w // 2, h, base0=hitwin, base1=fb + y0 * 256 + x0 // 2,
                    args=(0xF000, bg, 256, 0))
    ref = rf.shade_span_ref(bytes(mem[hitwin:hitwin + 8 * w * h]), table, bg, w, h)
    for r in range(h):
        got = bytes(mem[fb + (y0 + r) * 256 + x0 // 2:fb + (y0 + r) * 256 + x0 // 2 + w // 2])
        assert got == ref[r * w // 2:(r + 1) * w // 2]
    # nothing outside the span was written
    assert not any(mem[fb:fb + y0 * 256]) and not any(mem[fb + (y0 + h) * 256:hitwin])


def test_psram_regions_do_not_overlap():
    taken = {
        "FB0": (0x0_0000, 0x1_0000), "FB1": (0x1_0000, 0x2_0000), "Z8": (0x2_0000, 0x3_E000),
        "OBJ_TABLES": (0x3_E000, 0x3_E400), "CMDPROC_RING_MAX": (0x3_8000, 0x4_8000),
        "MODEL": (0x4_0000, 0x7_C000), "UART_FEED_STUB": (0x8_0000, 0x8_0004),
    }
    regs = rf.regions()
    for n, (a, b) in regs.items():
        assert b <= rf.MEM_BYTES, n
        for m, (c, d) in taken.items():
            assert b <= c or a >= d, f"{n} overlaps {m}"
        for m, (c, d) in regs.items():
            assert m == n or b <= c or a >= d


def test_full_frame_320x240():
    sc = rf.demo_scene()
    assert len(sc.tris) <= 64
    res = rf.render_rt_frame(sc)
    assert len(res["spans"]) == 10 and all(s.w == 320 and s.h == 24 for s in res["spans"])
    hits = res["hits"]
    assert len(hits) == 320 * 240 * 8 and len(res["fb"]) == 240 * 256
    tf = np.frombuffer(hits, dtype="<u2").reshape(-1, 4)[:, 1]
    miss = tf == 0xFFFF
    shadow = ~miss & ((tf & 0x8000) != 0)
    lit = ~miss & ~shadow
    assert miss.sum() > 500 and lit.sum() > 500 and shadow.sum() > 500
    floor_ids = set(sc.names["floor"])
    floor_shadow = shadow & np.isin(tf & 0x7FFF, list(floor_ids))
    assert floor_shadow.sum() > 200          # cast shadows on the floor under the objects
    # framebuffer equals the plain-Python shade reference of the final hit records
    ref = np.array([rf.shade_pixel_ref(int(v), sc.shade_table, sc.bg) for v in tf], dtype=np.uint8)
    assert np.array_equal(res["idx"].reshape(-1), ref)
    assert res["ovf"] == 0
    if os.environ.get("RT_FRAME_PNG") == "1":
        from cracmodel import display, frame
        os.makedirs("sim/frames/rt_frame", exist_ok=True)
        frame.save_rgb_preview(res["idx"], display.DEFAULT_PALETTE, "sim/frames/rt_frame/model.png")


def _two_plane_scene(ids=(5, 7), zs=(900, 1200)):
    """Root leaf with two big triangles on the z axis; rays at 0xC_0000, hits at 0xC_1000."""
    mem = bytearray(0x10_0000)
    for i, (tid, z) in enumerate(zip(ids, zs)):
        mem[0x1000 + 32 * i:0x1000 + 32 * i + 32] = rt.pack_tri((-800, -800, z), (800, -800, z), (0, 800, z), tid)
    mem[0:32] = rt.pack_bvh_node(BIG, BIG, rt.make_leaf_ref(0, 2), rt.EMPTY_REF)
    mem[0xC_0000:0xC_0010] = rt.pack_ray((0, 0, 0), (0, 0, 16384), 6000, 0)
    return mem


def test_run_go_t_min_zero_keeps_old():
    """CTRL[31:16] = 0 keeps the held t_min (RTL behaviour): run_go must use t_min_prev."""
    assert rt.effective_t_min(rt.ctrl_word(rt.MODE_RAYBUF, t_min=0)) == 8
    assert rt.effective_t_min(rt.ctrl_word(rt.MODE_RAYBUF, t_min=0), 1000) == 1000
    assert rt.effective_t_min(rt.ctrl_word(rt.MODE_RAYBUF, t_min=20), 1000) == 20
    tri_of = lambda m: struct.unpack_from("<4H", m, 0xC_1000)[1]  # noqa: E731
    mem = _two_plane_scene()
    rt.run_go(mem, rt.ctrl_word(rt.MODE_RAYBUF, t_min=1000), 0, 0x1000, 0xC_0000, 0xC_1000, 1)
    assert tri_of(mem) == 7                                    # t_min 1000 skips the z=900 plane
    mem[0xC_1000:0xC_1008] = bytes(8)
    rt.run_go(mem, rt.ctrl_word(rt.MODE_RAYBUF, t_min=0), 0, 0x1000, 0xC_0000, 0xC_1000, 1, t_min_prev=1000)
    assert tri_of(mem) == 7                                    # 0 keeps 1000
    rt.run_go(mem, rt.ctrl_word(rt.MODE_RAYBUF, t_min=0), 0, 0x1000, 0xC_0000, 0xC_1000, 1)
    assert tri_of(mem) == 5                                    # 0 keeps the reset value 8


def test_from_prim_and_shadow_high_tri_ids():
    """from_prim compares all 15 bits: ids that share the low byte are not skipped together."""
    mem = _two_plane_scene(ids=(0x7FFE, 0x00FE))
    o, d = (0, 0, 0), (0, 0, 16384)
    assert rt.trace_ray_ex(mem, 0, 0x1000, o, d, 6000)[0][1] == 0x7FFE
    assert rt.trace_ray_ex(mem, 0, 0x1000, o, d, 6000, from_prim=0x7FFE)[0][1] == 0x00FE
    assert rt.trace_ray_ex(mem, 0, 0x1000, o, d, 6000, from_prim=0x00FE)[0][1] == 0x7FFE
    assert rt.trace_ray_ex(mem, 0, 0x1000, o, d, 6000, from_prim=0x01FE)[0][1] == 0x7FFE
    # Shadow pass on a hit with tri 0x00FE behind 0x7FFE from the light: occluded, bit 15 set, id kept
    cam = _cam(pos=(0, 0, 0), blc=(0, 0, 16384), light=(0, 0, 0))
    struct.pack_into("<4H", mem, 0x8000, 1200, 0x00FE, 0, 0)
    struct.pack_into("<4H", mem, 0x8008, 900, 0x7FFE | rt.SHADOW_BIT, 0, 0)
    rt.shadow_span(mem, 0, 0x1000, cam, rt.Span(0, 0, 2, 1), 0x8000)
    assert struct.unpack_from("<H", mem, 0x8002)[0] == 0x80FE
    assert struct.unpack_from("<H", mem, 0x800A)[0] == 0x7FFE
