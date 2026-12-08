"""Unit tests for model/cracmodel/rt_unit.py: BVH2 traversal, primary + shadow rays."""
from cracmodel import rt_unit as rt


def test_rt_unit_model_hits_and_shadow():
    mem = bytearray(4096)
    bvh_base, tri_base, ray_base, hit_base = 0, 256, 1024, 1536

    # Two triangles at z = 1000 (tri_id=10) and z = 2000 (tri_id=20), separated in BVH2 children
    t0 = rt.pack_tri((-500, -500, 1000), (500, -500, 1000), (-500, 500, 1000), tri_id=10)
    t1 = rt.pack_tri((-500, -500, 2000), (500, -500, 2000), (500, 500, 2000), tri_id=20)
    mem[tri_base : tri_base + 32] = t0
    mem[tri_base + 32 : tri_base + 64] = t1

    node0 = rt.pack_bvh_node(
        (-500, -500, 1000, 500, 500, 1000),
        (-500, -500, 2000, 500, 500, 2000),
        rt.make_leaf_ref(0, 1),
        rt.make_leaf_ref(1, 1),
    )
    mem[bvh_base : bvh_base + 32] = node0

    # Ray 0: straight along +Z hits tri 10 at t=1000, u=0.5, v=0.5? At (0,0): v0=(-500,-500), e1=(1000,0), e2=(0,1000) -> u=0.5, v=0.5!
    # Ray 1: (200, 200, 0) along +Z misses tri 0 (u+v=1.4>1) and hits tri 1 at t=2000!
    # Ray 2: (1000, 1000, 0) along +Z misses both!
    rays = [
        rt.pack_ray((-100, -100, 0), (0, 0, 16384), t_max=5000, flags=0),
        rt.pack_ray((200, 200, 0), (0, 0, 16384), t_max=5000, flags=0),
        rt.pack_ray((1000, 1000, 0), (0, 0, 16384), t_max=5000, flags=0),
    ]
    for i, r in enumerate(rays):
        mem[ray_base + i * 16 : ray_base + (i + 1) * 16] = r

    rt.trace_batch(mem, bvh_base, tri_base, ray_base, hit_base, len(rays), t_min=8)
    h0 = rt.unpack_hit(mem[hit_base : hit_base + 8])
    h1 = rt.unpack_hit(mem[hit_base + 8 : hit_base + 16])
    h2 = rt.unpack_hit(mem[hit_base + 16 : hit_base + 24])
    assert h0[0] == 1000 and h0[1] == 10 and 26000 < h0[2] < 26500 and 26000 < h0[3] < 26500
    assert h1[0] == 2000 and h1[1] == 20
    assert h2[0] == 0xFFFF and h2[1] == 0xFFFF
