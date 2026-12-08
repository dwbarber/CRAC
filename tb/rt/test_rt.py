"""Tests for rtl/rt/rt_unit.sv: bit-exact BVH2 + fixed-point MT hits vs Python golden tracer."""
import math
from pathlib import Path

import pytest
from common.run import REPO, run
from cracmodel import rt_unit as rt

HERE = Path(__file__).parent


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
    return (
        max(-16384, min(16384, int(round(vx / L * 16384)))),
        max(-16384, min(16384, int(round(vy / L * 16384)))),
        max(-16384, min(16384, int(round(vz / L * 16384)))),
    )


@pytest.mark.parametrize("bus2", [0, 1], ids=["ram_a", "ram_b_bus2"])
def test_rt_unit_bvh2_bit_exact(bus2):
    """16-ray BVH2 batch, bit-exact with the model; ram_b_bus2 puts the scene and hits in RAM B behind
    the second PSRAM bus, where m_done comes after the last read byte."""
    # Multi-level BVH2 (root -> inner child 1 + leaf child 2) with 5 triangles
    mem = bytearray(0x2000)
    bvh_base, tri_base, ray_base, hit_base = 0x000, 0x200, 0x800, 0x1000

    tris = [
        ((-600, -600, 1200), (200, -600, 1200), (-600, 400, 1200), 101),  # 0: near left
        ((-200, -400, 2200), (600, -400, 2200), (200, 600, 2200),  102),  # 1: mid
        ((100,  -500, 1600), (900, -500, 1400), (400, 500, 1800),  103),  # 2: angled right
        ((-900, -900, 3200), (900, -900, 3200), (0, 900, 3200),    104),  # 3: backdrop
        ((-400, -300, 900),  (100, -300, 900),  (-150, 200, 900),  105),  # 4: front occluder
    ]
    for i, (v0, v1, v2, tid) in enumerate(tris):
        mem[tri_base + i * 32 : tri_base + (i + 1) * 32] = rt.pack_tri(v0, v1, v2, tid)

    # Node 0 (root): child0 -> inner node 1 (tris 0, 1, 4); child1 -> leaf (tris 2, 3)
    node0 = rt.pack_bvh_node(
        (-600, -600, 900, 600, 600, 2200),
        (-900, -900, 1400, 900, 900, 3200),
        rt.make_inner_ref(1),
        rt.make_leaf_ref(2, 2),
    )
    # Node 1: child0 -> leaf (tri 4); child1 -> leaf (tris 0, 1)
    node1 = rt.pack_bvh_node(
        (-400, -300, 900, 100, 200, 900),
        (-600, -600, 1200, 600, 600, 2200),
        rt.make_leaf_ref(4, 1),
        rt.make_leaf_ref(0, 2),
    )
    mem[bvh_base + 0 : bvh_base + 32] = node0
    mem[bvh_base + 32 : bvh_base + 64] = node1

    # 16 rays: axis-aligned, oblique, misses, backface-culled, and shadow (any_hit=1)
    rays = [
        rt.pack_ray((-150, -100, 0), _norm_q14(0, 0, 1), 6000, 0),            # hits tri 105 (nearest)
        rt.pack_ray((-450, -450, 0), _norm_q14(0, 0, 1), 6000, 0),            # hits tri 101
        rt.pack_ray((350, 0, 0),     _norm_q14(0, 0, 1), 6000, 0),            # hits tri 103
        rt.pack_ray((0, 400, 0),     _norm_q14(0, 0, 1), 6000, 0),            # hits tri 102 or 104
        rt.pack_ray((1500, 1500, 0), _norm_q14(0, 0, 1), 6000, 0),            # miss
        rt.pack_ray((0, 0, 0),       _norm_q14(0.25, -0.1, 1.0), 6000, 0),    # oblique right
        rt.pack_ray((0, 0, 0),       _norm_q14(-0.3, 0.1, 1.0), 6000, 0),     # oblique left
        rt.pack_ray((-100, -50, 0),  _norm_q14(0.05, 0.05, 1.0), 6000, 1),    # shadow (any_hit)
        rt.pack_ray((0, 0, 4000),    _norm_q14(0, 0, -1), 6000, 0),           # reverse -Z ray
        rt.pack_ray((0, 0, 4000),    _norm_q14(0, 0, -1), 6000, 2),           # reverse + cull_back
        rt.pack_ray((-200, 0, 0),    _norm_q14(0.15, -0.15, 0.95), 6000, 0),
        rt.pack_ray((200, -200, 0),  _norm_q14(-0.1, 0.2, 0.97), 6000, 0),
        rt.pack_ray((0, 0, 0),       _norm_q14(0, 0, 1), 800, 0),             # t_max clips tri 105
        rt.pack_ray((400, 400, 0),   _norm_q14(-0.2, -0.2, 0.96), 6000, 0),
        rt.pack_ray((-800, -800, 0), _norm_q14(0.02, 0.02, 1.0), 6000, 0),    # backdrop corner
        rt.pack_ray((0, 0, 0),       _norm_q14(0.8, 0.6, 0.0), 6000, 0),      # dz == 0 miss
    ]
    for i, rb in enumerate(rays):
        mem[ray_base + i * 16 : ray_base + (i + 1) * 16] = rb

    def prep(b: Path):
        (b / "rt_scene.mem").write_text("\n".join(f"{v:02x}" for v in mem[:0x1000]) + "\n")

    rtl = [REPO / "rtl/pkg/crac_mem_pkg.sv", REPO / "rtl/pkg/crac_pkg.sv"] + sorted(
        p for p in (REPO / "rtl").rglob("*.sv")
        if p.parent.name not in ("pkg", "chip")
    )
    srcs = [*rtl, REPO / "sim/verilator/qspi_fake.sv", HERE / "tb_rt.sv"]
    build = run(
        "rt_unit_rtl" + ("_bus2" if bus2 else ""), srcs, "tb_rt", "cocotb_rt", test_dir=HERE,
        env=dict(N_RAYS=len(rays), RT_BASE=hex(0x1840000 if bus2 else 0x1040000)), prepare=prep,
        parameters={"BUS2": bus2},
    )

    rt.trace_batch(mem, bvh_base, tri_base, ray_base, hit_base, len(rays), t_min=8)
    got_raw = _read_memh(build / "hits_out.mem", len(rays) * 8)

    hits = 0
    for i in range(len(rays)):
        want = rt.unpack_hit(mem[hit_base + i * 8 : hit_base + (i + 1) * 8])
        got = rt.unpack_hit(got_raw[i * 8 : (i + 1) * 8])
        assert got == want, f"ray {i}: RTL hit {got} != golden {want}"
        if got[1] != 0xFFFF:
            hits += 1
    assert hits >= 8, f"expected >= 8 hitting rays in batch, got {hits}"
