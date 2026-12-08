"""tools/crac_bvh.py: BVH2 structure and box containment (float and quantized), traversal vs
brute force on generated meshes, determinism, SAH vs median build, OBJ reader and CLI."""
import math, sys
import numpy as np
import pytest
from common.run import REPO
sys.path.insert(0, str(REPO / "tools"))
import crac_bvh                                            # noqa: E402


def soup(n, seed=1):
    rng = np.random.default_rng(seed)
    c = rng.uniform(-1, 1, (n, 1, 3))
    v = (c + rng.normal(0, 0.08, (n, 3, 3))).reshape(-1, 3)
    return v, np.arange(3 * n).reshape(-1, 3)


def sphere(nlat=12, nlon=16):
    """UV sphere; the pole rows contain zero-area triangles."""
    v = [(math.sin(math.pi * i / nlat) * math.cos(2 * math.pi * j / nlon),
          math.sin(math.pi * i / nlat) * math.sin(2 * math.pi * j / nlon),
          math.cos(math.pi * i / nlat)) for i in range(nlat + 1) for j in range(nlon)]
    t = []
    for i in range(nlat):
        for j in range(nlon):
            a, b = i * nlon + j, i * nlon + (j + 1) % nlon
            t += [(a, a + nlon, b), (b, a + nlon, b + nlon)]
    return np.array(v), np.array(t)


def degenerate():
    """Zero-area triangles (collinear, single point) mixed with normal ones."""
    v, t = soup(20, seed=3)
    extra = np.array([[0, 0, 0], [1, 1, 1], [2, 2, 2], [0.5, 0.5, 0.5]], float)
    v = np.vstack([v, extra])
    b = len(v) - 4
    t = np.vstack([t, [[b, b + 1, b + 2], [b + 3, b + 3, b + 3], [b, b, b + 1]] * 3])
    return v, t


def coincident():
    """Nested coplanar triangles all with bbox centroid (0, 0, 0), plus exact duplicates."""
    v = np.array([[x for x in p] for s in np.linspace(0.1, 1, 12)
                  for p in ((-s, -s, 0), (s, -s, 0), (0, s, 0))], float)
    t = np.vstack([np.arange(36).reshape(-1, 3), [[0, 1, 2]] * 3, [[33, 34, 35]] * 2])
    return v, t


MESHES = {
    "soup": soup(300),
    "sphere": sphere(),
    "single": (np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0.5]], float), np.array([[0, 1, 2]])),
    "three": (np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]], float),
              np.array([[0, 1, 2], [0, 1, 3], [0, 2, 3]])),
    "degenerate": degenerate(),
    "coincident": coincident(),
    "empty": (np.zeros((0, 3)), np.zeros((0, 3), int)),
}
BUILT = {k: crac_bvh.build(v, t) for k, (v, t) in MESHES.items()}


@pytest.mark.parametrize("name", MESHES)
def test_validate(name):
    v, t = MESHES[name]
    for leaf in (1, 2, 4, 8):
        b = crac_bvh.build(v, t, max_leaf=leaf)
        crac_bvh.validate(b, v, t, max_leaf=leaf)
    for c in BUILT[name].nodes[0]:
        assert c.node or c.count or c == crac_bvh.EMPTY


def test_small_scenes_root_shape():
    E = crac_bvh.EMPTY
    assert BUILT["empty"].nodes == [(E, E)]
    (c0, c1), = BUILT["single"].nodes
    assert (c0.node, c0.first, c0.count, c0.lo, c0.hi) == (0, 0, 1, (0, 0, 0), (1, 1, 0.5))
    assert c1 == E
    # two or more triangles: the root splits even when everything fits in one leaf
    assert [c.count for c in BUILT["three"].nodes[0]] in ([1, 2], [2, 1])
    # child 0's inner node directly follows its parent (pre-order)
    for i, n in enumerate(BUILT["soup"].nodes):
        if n[0].node:
            assert n[0].node == i + 1


def test_validate_catches_errors():
    v, t = MESHES["soup"]
    b = BUILT["soup"]
    n0 = b.nodes[0]
    bad = b._replace(nodes=[(n0[0]._replace(hi=tuple(x - 0.5 for x in n0[0].hi)), n0[1])] + b.nodes[1:])
    with pytest.raises(ValueError, match="contain"):
        crac_bvh.validate(bad, v, t)
    with pytest.raises(ValueError, match="permutation"):
        crac_bvh.validate(b._replace(tri_order=np.zeros_like(b.tri_order)), v, t)
    with pytest.raises(ValueError, match="depth"):
        crac_bvh.validate(b, v, t, max_depth=2)


@pytest.mark.parametrize("name", MESHES)
def test_quantized_contains(name):
    v, t = MESHES[name]
    b = BUILT[name]
    origin, scale = crac_bvh.fit_grid(v)
    q = crac_bvh.quantize(b, origin, scale)
    crac_bvh.validate(b, v, t, quant=q)
    assert q.lo.dtype == np.int64 and q.lo.shape == (len(b.nodes), 2, 3)
    if len(t) > 1:
        g = crac_bvh.to_grid(v, origin, scale)
        assert g.min() >= 0 and g.max() <= 65535 and np.ceil(g.max()) == 65535
    # coarse grid, and a grid that clips the scene (clamping keeps containment of clamped coords)
    crac_bvh.validate(b, v, t, quant=crac_bvh.quantize(b, *crac_bvh.fit_grid(v, bits=6), bits=6))
    crac_bvh.validate(b, v, t, quant=crac_bvh.quantize(b, (0.1, -0.2, 0.0), (90.0, 70.0, 130.0), 8))


def test_quantized_empty_child():
    q = crac_bvh.quantize(BUILT["single"], *crac_bvh.fit_grid(MESHES["single"][0]))
    assert q.lo[0, 1].tolist() == [65535] * 3 and q.hi[0, 1].tolist() == [0] * 3
    assert q.lo[0, 0].tolist() == [0, 0, 0] and q.hi[0, 0].tolist() == [65535, 65535, 32768]


def rays(v, t, n, rng):
    """Half random rays (many miss, some start inside the scene), half aimed at triangles."""
    lo, hi = (v.min(0), v.max(0)) if len(v) else (np.zeros(3), np.ones(3))
    pad = (hi - lo) * 0.5 + 0.1
    out = []
    for k in range(n):
        o = rng.uniform(lo - pad, hi + pad)
        if k % 2 and len(t):
            w = rng.dirichlet([1, 1, 1])
            d = w @ v[t[rng.integers(len(t))]] - o
        else:
            d = rng.normal(size=3)
        if k % 7 == 0:
            d[rng.integers(3)] = 0.0                # axis-parallel component
        out.append((o, d))
    return out


def test_intersect_matches_brute():
    rng = np.random.default_rng(7)
    counts = {"soup": 700, "sphere": 500, "degenerate": 300, "coincident": 300, "single": 100,
              "three": 100, "empty": 20}
    hits = misses = inside = 0
    for name, n in counts.items():
        v, t = MESHES[name]
        b = BUILT[name]
        for o, d in rays(v, t, n, rng):
            got = crac_bvh.intersect(b, v, t, o, d)
            ref = crac_bvh.intersect_brute(v, t, o, d)
            if ref is None:
                assert got is None, (name, o, d)
                misses += 1
                continue
            assert got is not None and got[1] == ref[1], (name, o, d, got, ref)
            assert abs(got[0] - ref[0]) <= 1e-9 and abs(got[2] - ref[2]) <= 1e-9
            hits += 1
            inside += name == "sphere" and np.linalg.norm(o) < 1
    assert hits + misses >= 2000 and hits > 500 and misses > 300 and inside > 20


def test_tmax_and_inside():
    v, t = MESHES["sphere"]
    b = BUILT["sphere"]
    h = crac_bvh.intersect(b, v, t, (0, 0, 0), (0.3, 0.2, 1))
    assert h is not None and 0.9 < h[0] * math.hypot(0.3, 0.2, 1) <= 1.0
    assert crac_bvh.intersect(b, v, t, (0, 0, 0), (0.3, 0.2, 1), tmax=h[0] * 0.99) is None
    assert crac_bvh.intersect_brute(v, t, (0, 0, 0), (0.3, 0.2, 1), tmax=h[0] * 0.99) is None


def test_trace_stats_beat_brute():
    v, t = MESHES["soup"]
    b = BUILT["soup"]
    tot = 0
    for o, d in crac_bvh.camera_rays(v, 10):
        h, nodes, tests = crac_bvh.trace(b, v, t, o, d)
        assert nodes >= 1 and h == crac_bvh.intersect_brute(v, t, o, d)
        tot += tests
    assert tot / 100 < len(t) / 5


def test_deterministic():
    for name, (v, t) in MESHES.items():
        a, b = crac_bvh.build(v, t), crac_bvh.build(v.copy(), t.copy())
        assert a.nodes == BUILT[name].nodes == b.nodes
        assert np.array_equal(a.tri_order, b.tri_order)


def test_sah_beats_median():
    for seed in (1, 2):
        v, t = soup(400, seed)
        sah = crac_bvh.sah_cost(crac_bvh.build(v, t))
        med = crac_bvh.build(v, t, method="median")
        crac_bvh.validate(med, v, t)
        assert sah < crac_bvh.sah_cost(med)


def test_read_obj(tmp_path):
    p = tmp_path / "m.obj"
    p.write_text("# comment\nv 0 0 0\nv 1 0 0\nv 1 1 0 1.0\nv 0 1 0\nvn 0 0 1\nvt 0 0\n"
                 "o thing\nf 1/1/1 2/2/1 3/3/1 4/4/1\nf -4 -2 -1\n\n")
    v, t = crac_bvh.read_obj(p)
    assert v.shape == (4, 3)
    assert t.tolist() == [[0, 1, 2], [0, 2, 3], [0, 2, 3]]


def test_cli(tmp_path, capsys):
    v, t = sphere(6, 8)
    p = tmp_path / "s.obj"
    p.write_text("".join(f"v {x} {y} {z}\n" for x, y, z in v)
                 + "".join(f"f {a + 1} {b + 1} {c + 1}\n" for a, b, c in t))
    assert crac_bvh.main([str(p), "--max-leaf", "2", "--stats", "--res", "8"]) == 0
    out = capsys.readouterr().out
    assert f"{len(t)} tris" in out and "nodes" in out and "SAH cost" in out
    assert "leaf sizes: " in out and "64 primary rays" in out
    assert crac_bvh.main([str(tmp_path / "missing.obj")]) == 1


@pytest.mark.parametrize("name", ["soup", "sphere", "single", "degenerate"])
def test_serialize_roundtrip(name):
    v, t = MESHES[name]
    b = BUILT[name]
    q = crac_bvh.quantize(b, *crac_bvh.fit_grid(v))
    nb, tb = crac_bvh.serialize(b, q, v, t)
    L = crac_bvh.PROVISIONAL
    assert len(nb) == L.node_size * len(b.nodes) and len(tb) == L.tri_size * len(t)
    nodes, tris = crac_bvh.deserialize(nb, tb)
    for i, n in enumerate(b.nodes):
        for s, c in enumerate(n):
            lo, hi, node, first, count = nodes[i][s]
            assert (node, first if count else 0, count) == (c.node, c.first if c.count else 0, c.count)
            assert lo == tuple(q.lo[i, s]) and hi == tuple(q.hi[i, s])
    assert [r["id"] for r in tris] == b.tri_order.tolist()
    top = (1 << q.bits) - 1
    g = np.clip(np.rint(crac_bvh.to_grid(v, q.origin, q.scale)), 0, top)
    for r in tris:
        assert all(r[f"v{k}"] == tuple(g[t[r["id"], k]]) for k in range(3))


def test_custom_layout():
    """A different table (48 B nodes, refs swapped, 16 B triangles without ids) is honored."""
    L = crac_bvh.Layout(
        node_size=48,
        node_fields=(("c1_ref", 0, "<I"), ("c0_ref", 4, "<I"), ("c0_lo", 8, "<3H"), ("c0_hi", 14, "<3H"),
                     ("c1_lo", 20, "<3H"), ("c1_hi", 26, "<3H")),
        tri_size=18, tri_fields=(("v0", 0, "<3H"), ("v1", 6, "<3H"), ("v2", 12, "<3H")),
        ref=lambda c: c.node * 2 + 1 if c.node else (c.first << 8 | c.count) << 1,
        unref=lambda r: (r >> 1, 0, 0) if r & 1 else (0, r >> 9, (r >> 1) & 0xFF))
    v, t = MESHES["soup"]
    b = BUILT["soup"]
    q = crac_bvh.quantize(b, *crac_bvh.fit_grid(v))
    nb, tb = crac_bvh.serialize(b, q, v, t, L)
    assert len(nb) == 48 * len(b.nodes) and len(tb) == 18 * len(t)
    nodes, _ = crac_bvh.deserialize(nb, tb, L)
    assert [tuple(x[2:] for x in n) for n in nodes] == \
        [tuple((c.node, c.first if c.count else 0, c.count) for c in n) for n in b.nodes]
