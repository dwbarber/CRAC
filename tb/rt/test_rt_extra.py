"""Deeper corner-case & stress tests for rtl/rt/rt_unit.sv (T5):
- Degenerate triangles (zero area: coincident & collinear vertices)
- Rays parallel to triangles & near-zero |d| < 16 slab paths
- t_min / t_max exact boundary edges
- Randomized BVH2 trees of depths 1..18 including stack overflow (sp>=15/16) & ovf_cnt
- 500 random rays verified bit-exact against cracmodel.rt_unit
"""
import json
import math
import random
from pathlib import Path
from common.run import REPO, run
from cracmodel import rt_unit as rt

HERE = Path(__file__).parent
SRCS = [
    REPO / "rtl/pkg/crac_mem_pkg.sv",
    REPO / "rtl/pkg/crac_pkg.sv",
    REPO / "rtl/rt/rt_unit.sv",
    HERE / "tb_rt_unit.sv",
]


def _read_memh(path: Path, nbytes: int) -> bytes:
    out = bytearray()
    for line in path.read_text().splitlines():
        s = line.strip()
        if not s or s.startswith("//") or s.startswith("@"):
            continue
        out.append(int(s, 16))
        if len(out) >= nbytes:
            break
    return bytes(out)


def _norm_q14(vx: float, vy: float, vz: float) -> tuple[int, int, int]:
    L = math.sqrt(vx * vx + vy * vy + vz * vz)
    if L == 0.0:
        return (0, 0, 16384)
    return (
        max(-16384, min(16384, int(round(vx / L * 16384)))),
        max(-16384, min(16384, int(round(vy / L * 16384)))),
        max(-16384, min(16384, int(round(vz / L * 16384)))),
    )


def _tri_aabb(v0, v1, v2):
    return (
        min(v0[0], v1[0], v2[0]),
        min(v0[1], v1[1], v2[1]),
        min(v0[2], v1[2], v2[2]),
        max(v0[0], v1[0], v2[0]),
        max(v0[1], v1[1], v2[1]),
        max(v0[2], v1[2], v2[2]),
    )


def _merge_aabb(a, b):
    return (
        min(a[0], b[0]), min(a[1], b[1]), min(a[2], b[2]),
        max(a[3], b[3]), max(a[4], b[4]), max(a[5], b[5]),
    )


def _build_random_bvh2(tris_list, max_leaf=2, max_depth=6, rng=None):
    """Build a valid BVH2 over tris_list = [(v0, v1, v2, tid), ...].
    Returns (nodes_bytes, reordered_tris_list).
    """
    if rng is None:
        rng = random.Random(1)
    ordered = []
    nodes = []

    def rec(items, depth):
        # Returns (ref, aabb)
        if len(items) <= max_leaf or depth >= max_depth:
            first = len(ordered)
            ordered.extend(items)
            box = _tri_aabb(*items[0][:3])
            for t in items[1:]:
                box = _merge_aabb(box, _tri_aabb(*t[:3]))
            return rt.make_leaf_ref(first, len(items)), box

        # Split along a random or longest axis
        axis = rng.randint(0, 2)
        items_sorted = sorted(items, key=lambda t: (t[0][axis] + t[1][axis] + t[2][axis]))
        mid = len(items_sorted) // 2
        if mid == 0:
            mid = 1
        node_idx = len(nodes)
        nodes.append(None)  # placeholder
        ref0, box0 = rec(items_sorted[:mid], depth + 1)
        ref1, box1 = rec(items_sorted[mid:], depth + 1)
        nodes[node_idx] = rt.pack_bvh_node(box0, box1, ref0, ref1)
        return rt.make_inner_ref(node_idx), _merge_aabb(box0, box1)

    if len(tris_list) <= max_leaf:
        # Wrap single root node with 1 leaf + EMPTY_REF
        ordered.extend(tris_list)
        box = _tri_aabb(*tris_list[0][:3])
        for t in tris_list[1:]:
            box = _merge_aabb(box, _tri_aabb(*t[:3]))
        nodes.append(rt.pack_bvh_node(box, box, rt.make_leaf_ref(0, len(tris_list)), rt.EMPTY_REF))
    else:
        root_ref, _ = rec(tris_list, 0)
        assert (root_ref & (1 << 31)) == 0
    return b"".join(nodes), ordered


def _build_deep_spine_bvh(depth: int, tri_target):
    """Build a BVH2 of exact `depth` levels where EVERY level has TWO overlapping inner children
    (except the bottom leaves), forcing stk_sp to grow by +1 per level so depth >= 16 triggers
    genuine stack overflow!
    Node layout:
      - Main spine: nodes 0 .. depth-2 (depth-1 inner nodes).
      - Side decoy inner nodes: depth-1 .. 2*(depth-1)-1 (each decoy is an inner node pointing to a dummy leaf).
      At level d (0..depth-2):
        child0 (nearer) -> main spine node d+1 (or target leaf at d==depth-2)
        child1 (farther) -> decoy inner node (depth-1 + d)
      Because both child0 and child1 are INNER nodes and both hit the ray, each pop pushes 2 -> net +1 stack depth!
    """
    box_near = (-500, -500, 800, 500, 500, 2000)
    box_far = (-500, -500, 1200, 500, 500, 2200)
    tris = [
        tri_target,  # tri 0 at z=1000
        ((-400, -400, 1500), (400, -400, 1500), (0, 400, 1500), 999),  # tri 1 decoy at z=1500
    ]
    if depth <= 1:
        node0 = rt.pack_bvh_node(box_near, box_far, rt.make_leaf_ref(0, 1), rt.make_leaf_ref(1, 1))
        return node0, tris

    n_spine = depth
    nodes = [b""] * (2 * n_spine)
    for d in range(n_spine):
        decoy_idx = n_spine + d
        if d < n_spine - 1:
            ref0 = rt.make_inner_ref(d + 1)
        else:
            ref0 = rt.make_leaf_ref(0, 1)
        ref1 = rt.make_inner_ref(decoy_idx)
        nodes[d] = rt.pack_bvh_node(box_near, box_far, ref0, ref1)
        # Decoy inner node points to leaf tri 1
        nodes[decoy_idx] = rt.pack_bvh_node(box_far, box_far, rt.make_leaf_ref(1, 1), rt.EMPTY_REF)
    return b"".join(nodes), tris


def test_rt_unit_corner_cases_deep_bvh_and_500_random_rays():
    mem = bytearray(65536)
    jobs = []
    ptr = 0

    def alloc(nbytes: int) -> int:
        nonlocal ptr
        # 32-byte align
        ptr = (ptr + 31) & ~31
        base = ptr
        ptr += nbytes
        assert ptr <= len(mem), f"SRAM overflow at {ptr}"
        return base

    def add_job(name: str, bvh_bytes: bytes, tris: list, rays: list[bytes], t_min: int = 8):
        bvh_base = alloc(len(bvh_bytes))
        tri_base = alloc(len(tris) * 32)
        ray_base = alloc(len(rays) * 16)
        hit_base = alloc(len(rays) * 8)
        mem[bvh_base : bvh_base + len(bvh_bytes)] = bvh_bytes
        for i, (v0, v1, v2, tid) in enumerate(tris):
            mem[tri_base + i * 32 : tri_base + (i + 1) * 32] = rt.pack_tri(v0, v1, v2, tid)
        for i, rb in enumerate(rays):
            mem[ray_base + i * 16 : ray_base + (i + 1) * 16] = rb

        # Compute exact golden reference + overflow count
        expected_hits = []
        ovf_cnt = 0
        for rb in rays:
            ox, oy, oz, dx, dy, dz, t_max, flags = (
                int.from_bytes(rb[0:2], "little", signed=True),
                int.from_bytes(rb[2:4], "little", signed=True),
                int.from_bytes(rb[4:6], "little", signed=True),
                int.from_bytes(rb[6:8], "little", signed=True),
                int.from_bytes(rb[8:10], "little", signed=True),
                int.from_bytes(rb[10:12], "little", signed=True),
                int.from_bytes(rb[12:14], "little", signed=False),
                int.from_bytes(rb[14:16], "little", signed=False),
            )
            hit, ovf = rt.trace_ray_ex(
                mem, bvh_base, tri_base, (ox, oy, oz), (dx, dy, dz), t_max,
                t_min=t_min, any_hit=bool(flags & 1), cull_back=bool(flags & 2),
            )
            expected_hits.append(hit)
            if ovf:
                ovf_cnt += 1

        jobs.append({
            "name": name,
            "bvh_base": bvh_base,
            "tri_base": tri_base,
            "ray_base": ray_base,
            "hit_base": hit_base,
            "count": len(rays),
            "t_min": t_min,
            "expected_ovf": ovf_cnt,
            "expected_hits": expected_hits,
        })

    # ------------------------------------------------------------------
    # 1. Degenerate triangles (zero area) + parallel rays + t_min/t_max boundaries
    # ------------------------------------------------------------------
    degen_tris = [
        ((0, 0, 1000), (0, 0, 1000), (0, 0, 1000), 1),        # all vertices coincident
        ((-100, -100, 1000), (-100, -100, 1000), (200, 200, 1000), 2),  # v0 == v1
        ((-200, 0, 1000), (0, 0, 1000), (200, 0, 1000), 3),   # collinear (zero area)
        ((-500, -500, 1000), (500, -500, 1000), (0, 500, 1000), 42),  # valid reference tri at z=1000
    ]
    box_all = (-600, -600, 900, 600, 600, 1100)
    bvh_degen = rt.pack_bvh_node(
        box_all, box_all,
        rt.make_leaf_ref(0, 3),  # 3 degenerate tris
        rt.make_leaf_ref(3, 1),  # 1 valid tri at z=1000
    )
    corner_rays = [
        # Aimed straight at degenerate tris + valid tri at z=1000 -> must skip degenerate and hit tri 42
        rt.pack_ray((0, 0, 0), _norm_q14(0, 0, 1), 5000, 0),
        # Ray parallel to xy-plane of triangle (dz=0) inside z=1000 plane
        rt.pack_ray((-800, 0, 1000), _norm_q14(1, 0, 0), 5000, 0),
        # Ray parallel to xy-plane with near-zero dz (|dz| = 8 < 16 triggers d_zero!)
        rt.pack_ray((-800, 0, 1000), (16384, 0, 8), 5000, 0),
        # Ray parallel to xy-plane outside z=1000
        rt.pack_ray((-800, 0, 500), _norm_q14(1, 0, 0), 5000, 0),
        # t_max boundary around z=1000
        rt.pack_ray((0, 0, 0), _norm_q14(0, 0, 1), 999, 0),
        rt.pack_ray((0, 0, 0), _norm_q14(0, 0, 1), 1000, 0),
        rt.pack_ray((0, 0, 0), _norm_q14(0, 0, 1), 1001, 0),
        rt.pack_ray((0, 0, 0), _norm_q14(0, 0, 1), 0, 0),      # t_max == 0
        # Backface culling on tri 42 from +Z looking -Z
        rt.pack_ray((0, 0, 2000), _norm_q14(0, 0, -1), 5000, 0),
        rt.pack_ray((0, 0, 2000), _norm_q14(0, 0, -1), 5000, rt.FLAG_CULL_BACK),
        rt.pack_ray((0, 0, 0), _norm_q14(0, 0, 1), 5000, rt.FLAG_CULL_BACK),
        rt.pack_ray((0, 0, 0), _norm_q14(0, 0, 1), 5000, rt.FLAG_ANY_HIT),
    ]
    add_job("corners_degen_parallel_tmax", bvh_degen, degen_tris, corner_rays, t_min=8)

    # Pure degenerate-only BVH (every triangle has 0 area -> all rays must miss cleanly!)
    bvh_pure_degen = rt.pack_bvh_node(box_all, box_all, rt.make_leaf_ref(0, 3), rt.EMPTY_REF)
    add_job(
        "pure_degenerate_tris",
        bvh_pure_degen,
        degen_tris[:3],
        [
            rt.pack_ray((0, 0, 0), _norm_q14(0, 0, 1), 5000, 0),
            rt.pack_ray((-100, -100, 0), _norm_q14(0, 0, 1), 5000, 0),
            rt.pack_ray((50, 0, 0), _norm_q14(0, 0, 1), 5000, 0),
        ],
        t_min=8,
    )

    # t_min boundary sweep around exact z=1000 hit
    tmin_ray = [rt.pack_ray((0, 0, 0), _norm_q14(0, 0, 1), 5000, 0)]
    for tm_val in (999, 1000, 1001, 5000):
        add_job(f"tmin_edge_{tm_val}", bvh_degen, degen_tris, tmin_ray, t_min=tm_val)

    # ------------------------------------------------------------------
    # 2. Deep BVHs of depths 1, 3, 6, 12, 16, 17, 18 (incl. genuine stack overflow!)
    # ------------------------------------------------------------------
    target_tri = ((-300, -300, 1000), (300, -300, 1000), (0, 300, 1000), 777)
    spine_rays = [
        rt.pack_ray((0, 0, 0), _norm_q14(0, 0, 1), 5000, 0),
        rt.pack_ray((50, -50, 0), _norm_q14(0.02, 0.01, 1.0), 5000, 0),
        rt.pack_ray((1200, 1200, 0), _norm_q14(0, 0, 1), 5000, 0),  # miss
    ]
    for depth in (1, 3, 6, 12, 16, 17, 18):
        bvh_d, tris_d = _build_deep_spine_bvh(depth, target_tri)
        add_job(f"deep_bvh_d{depth}", bvh_d, tris_d, spine_rays, t_min=8)

    # Confirm our depth-17 and depth-18 jobs genuinely trigger stack overflow!
    assert any(j["name"] == "deep_bvh_d17" and j["expected_ovf"] > 0 for j in jobs), (
        "depth-17 spine BVH must trigger genuine stack overflow"
    )
    assert any(j["name"] == "deep_bvh_d18" and j["expected_ovf"] > 0 for j in jobs), (
        "depth-18 spine BVH must trigger genuine stack overflow"
    )

    # ------------------------------------------------------------------
    # 3. 500 randomized rays against a randomized 32-triangle BVH2
    # ------------------------------------------------------------------
    rng = random.Random(20261207)
    rand_tris = []
    for tid in range(1, 33):
        cx = rng.randint(-600, 600)
        cy = rng.randint(-600, 600)
        cz = rng.randint(600, 2200)
        v0 = (cx + rng.randint(-380, 380), cy + rng.randint(-380, 380), cz + rng.randint(-120, 120))
        v1 = (cx + rng.randint(-380, 380), cy + rng.randint(-380, 380), cz + rng.randint(-120, 120))
        v2 = (cx + rng.randint(-380, 380), cy + rng.randint(-380, 380), cz + rng.randint(-120, 120))
        rand_tris.append((v0, v1, v2, tid))
    bvh_rand, ordered_tris = _build_random_bvh2(rand_tris, max_leaf=2, max_depth=6, rng=rng)

    rand_rays = []
    for _ in range(500):
        ox = rng.randint(-300, 300)
        oy = rng.randint(-300, 300)
        oz = rng.randint(-150, 150)
        dx = rng.uniform(-0.55, 0.55)
        dy = rng.uniform(-0.55, 0.55)
        dz = rng.uniform(0.5, 1.0)
        t_max = rng.randint(800, 6000)
        flags = rng.choice([0, 0, 0, rt.FLAG_ANY_HIT, rt.FLAG_CULL_BACK, rt.FLAG_ANY_HIT | rt.FLAG_CULL_BACK])
        rand_rays.append(rt.pack_ray((ox, oy, oz), _norm_q14(dx, dy, dz), t_max, flags))
    add_job("random_500_rays_32tri_bvh", bvh_rand, ordered_tris, rand_rays, t_min=8)

    # Prepare build files
    def prep(b: Path):
        (b / "rt_extra_in.mem").write_text("\n".join(f"{v:02x}" for v in mem) + "\n")
        # Strip expected_hits from json (verified in pytest below)
        manifest = [{k: v for k, v in j.items() if k != "expected_hits"} for j in jobs]
        (b / "rt_jobs.json").write_text(json.dumps(manifest, indent=2))

    build = run("rt_unit_extra", SRCS, "tb_rt_unit", "cocotb_rt_extra", test_dir=HERE, prepare=prep)
    out_mem = _read_memh(build / "rt_extra_out.mem", len(mem))

    # Bit-exact check across EVERY job and EVERY ray
    total_rays = 0
    total_hits = 0
    for j in jobs:
        hb = j["hit_base"]
        for i, want in enumerate(j["expected_hits"]):
            got = rt.unpack_hit(out_mem[hb + i * 8 : hb + (i + 1) * 8])
            assert got == want, f"job '{j['name']}' ray {i}: RTL {got} != golden {want}"
            total_rays += 1
            if got[1] != 0xFFFF:
                total_hits += 1

    assert total_rays >= 530
    assert total_hits >= 100, f"expected plenty of hits in 500-ray randomized batch, got {total_hits}"
