"""Tests for the RT fixed-point precision model (model/perf/rt_fixed.py, rt_bvh.py)."""
import struct
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from perf import rt_bvh as B, rt_fixed as F  # noqa: E402

FMT = F.Fmt()                                  # recommended: DF 14, OF 0, MW 24, TF 4, float 1/dir IM 16


def _scene(subdiv=2):
    tris = np.concatenate([B.normalize(B.icosphere(subdiv), 0.6),
                           B.box((-1.0, -0.8, -1.0), (1.0, -0.7, 1.0))])
    return B.quantize(tris, 16383)


def _rays(s, w=40, h=30, fmt=FMT):
    O, D = B.camera_rays(w, h, [0.3, 0.5, -2.5], [0, -0.1, 0])
    return F.quant_rays(O, D, fmt, s)


def test_burst_cost():
    assert F.burst_clk(32) == 160
    assert F.burst_clk(20) == 112
    assert F.burst_clk(64) == 320


def test_exact_integer_matches_float_reference():
    q, s = _scene()
    Oi, Di = _rays(s)
    ref = F.mt_float(Oi.astype(float), Di / (1 << 14), q.astype(float))
    c = F.compare(ref, F.mt_fixed(Oi, Di, q, replace(FMT, MW=None)), FMT)
    assert c["hits"] > 300 and c["hitmiss"] == 0 and c["wrong_nontie"] == 0
    assert c["t_rel_max"] < 1e-5


def test_recommended_format_precision():
    q, s = _scene()
    Oi, Di = _rays(s)
    ref = F.mt_float(Oi.astype(float), Di / (1 << 14), q.astype(float))
    F.WIDTHS.clear()
    c = F.compare(ref, F.mt_fixed(Oi, Di, q, FMT), FMT)
    assert c["hitmiss"] == 0 and c["wrong_nontie"] == 0
    assert c["t_rel_max"] < 1e-3 and c["uv_err_max"] < 0.02
    # static widths: P', Q' <= 24 bits, T <= 17 bits, dot products <= 43 bits
    assert F.WIDTHS["P'"] <= 24 and F.WIDTHS["Q'"] <= 24 and F.WIDTHS["T"] <= 17
    assert max(F.WIDTHS[k] for k in ("det", "u_n", "v_n", "t_n")) <= 43


def test_no_cracks_on_closed_mesh():
    q, s = B.quantize(B.normalize(B.icosphere(2)), 16383)
    eye = np.array([0.4, 0.7, -3.0]) * s
    O, D = F.crack_rays(q, eye, per_edge=3)
    Oi, Di = F.quant_rays(O, D, FMT, 1.0)
    exact = F.mt_fixed(Oi, Di, q, replace(FMT, MW=None))[0] >= 0
    fixed = F.mt_fixed(Oi, Di, q, FMT)[0] >= 0
    assert exact.sum() > 500
    assert int((exact & ~fixed).sum()) == 0


def test_traversal_matches_bruteforce_and_stack_depth():
    q, s = _scene()
    bvh = B.BVH(q, leaf_max=4)
    Oi, Di = _rays(s, 24, 18)
    bf = F.mt_fixed(Oi, Di, bvh.tris, FMT)
    depth = 0
    for i in range(len(Oi)):
        r = F.trace_bvh(bvh, Oi[i], Di[i], FMT)
        assert r["tri"] == bf[0][i]
        depth = max(depth, r["depth"])
    assert depth <= 16


def test_slab_is_conservative():
    """Boxes that contain the exact hit point are never rejected (float-like 1/dir)."""
    rng = np.random.default_rng(3)
    for fmt in (FMT, replace(FMT, IM=11)):
        for _ in range(300):
            O = rng.integers(-16000, 16000, 3)
            D = rng.normal(size=3)
            D[rng.integers(0, 3)] *= rng.choice([1.0, 1e-3, 0.0])
            D /= np.linalg.norm(D)
            Di = np.rint(D * 16384).astype(np.int64)
            t = rng.uniform(1, 20000)
            p = O + t * Di / 16384.0
            lo = np.floor(p).astype(int) - rng.integers(0, 50, 3)
            hi = np.ceil(p).astype(int) + rng.integers(0, 50, 3)
            box = [int(x) for x in np.concatenate([lo, hi])]
            hit, _ = F.slab(box, [int(x) for x in O], F.ray_inv(Di, fmt), fmt, 1 << 40)
            assert hit


def test_packed_layouts():
    q, _ = _scene(1)
    bvh = B.BVH(q, leaf_max=4)
    nodes, tris = bvh.pack_nodes(), bvh.pack_tris()
    assert len(nodes) == 32 * len(bvh.nodes) and len(tris) == 32 * len(q)
    b0 = struct.unpack_from("<6h6hII", nodes, 0)
    assert list(b0[:6]) == [int(x) for x in bvh.nodes[0][0]]
    for ref in b0[12:]:
        if ref >> 31 and ref != 0xFFFF_FFFF:
            assert 1 <= ((ref >> 27) & 15) + 1 <= 4
    v = struct.unpack_from("<9hH", tris, 0)
    t0 = bvh.tris[0]
    assert list(v[:3]) == list(t0[0]) and list(v[3:6]) == list(t0[1] - t0[0]) and list(v[6:9]) == list(t0[2] - t0[0])
