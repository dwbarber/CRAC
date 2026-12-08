"""tools/crac_vox.py: MagicaVoxel .vox reader/writer, face culling, procedural scenes,
OBJ/JSON export, and end-to-end BVH2 + ray-trace verification via tools/crac_bvh.py."""
import json
import struct
import sys
import numpy as np
import pytest
from common.run import REPO

sys.path.insert(0, str(REPO / "tools"))
import crac_bvh  # noqa: E402
import crac_vox  # noqa: E402


def _check_outward_ccw_normals(mesh, scale=1.0):
    """Verify every triangle has area 0.5*scale^2 and CCW cross product matching tri_normals."""
    v = mesh.verts[mesh.tris]
    cross = np.cross(v[:, 1] - v[:, 0], v[:, 2] - v[:, 0])
    norms = np.linalg.norm(cross, axis=1)
    expected_norm = scale * scale  # 2 * area of half-unit-square right triangle
    assert np.allclose(norms, expected_norm, atol=1e-9)
    unit = cross / norms[:, None]
    assert np.allclose(unit, mesh.tri_normals, atol=1e-9)


def test_vox_binary_format_and_rgba_indexing(tmp_path):
    pal = crac_vox.default_palette()
    pal[1] = (10, 20, 30, 255)
    pal[42] = (200, 100, 50, 255)
    pal[255] = (1, 2, 3, 255)
    voxels = np.array([[0, 0, 0, 1], [3, 2, 1, 42], [1, 1, 1, 255]], dtype=np.uint8)

    p = tmp_path / "sample.vox"
    blob = crac_vox.write_vox(p, voxels, size=(4, 4, 4), palette=pal)
    assert blob[:4] == b"VOX "
    assert struct.unpack_from("<I", blob, 4)[0] == 150
    assert blob[8:12] == b"MAIN"

    parsed = crac_vox.read_vox(p)
    assert parsed.version == 150
    assert len(parsed.models) == 1
    assert parsed.models[0].size == (4, 4, 4)
    assert np.array_equal(parsed.models[0].voxels, voxels)
    # Official MagicaVoxel 1-based RGBA mapping: palette[1..255] round-trips, palette[0] is empty
    assert parsed.palette[0].tolist() == [0, 0, 0, 0]
    assert parsed.palette[1].tolist() == [10, 20, 30, 255]
    assert parsed.palette[42].tolist() == [200, 100, 50, 255]
    assert parsed.palette[255].tolist() == [1, 2, 3, 255]


def test_vox_without_rgba_uses_default_palette():
    voxels = np.array([[0, 0, 0, 7]], dtype=np.uint8)
    blob = crac_vox.encode_vox(voxels, size=(2, 2, 2), palette=None)
    assert b"RGBA" not in blob
    parsed = crac_vox.parse_vox(blob)
    assert np.array_equal(parsed.palette, crac_vox.default_palette())
    assert parsed.palette[7, 3] == 255


def test_vox_skips_unknown_chunks_and_supports_multi_model():
    m0 = ((2, 2, 2), np.array([[0, 0, 0, 1]], dtype=np.uint8))
    m1 = ((3, 3, 3), np.array([[2, 2, 2, 2]], dtype=np.uint8))
    blob = crac_vox.encode_vox(models=[m0, m1])
    # Inject a synthetic unknown chunk ('nTRN') inside MAIN children
    extra = b"nTRN" + struct.pack("<II", 8, 0) + b"\x00" * 8
    _, main_c, main_ch = struct.unpack_from("<4sII", blob, 8)
    patched = blob[:8] + b"MAIN" + struct.pack("<II", main_c, main_ch + len(extra)) + blob[20:] + extra

    vox = crac_vox.parse_vox(patched)
    assert len(vox.models) == 2
    assert crac_vox.vox_to_mesh(vox, model_index=0).voxel_count == 1
    assert crac_vox.vox_to_mesh(vox, model_index=1).voxel_count == 1
    merged = crac_vox.vox_to_mesh(vox, model_index=-1)
    assert merged.voxel_count == 2 and len(merged.tris) == 24


def test_vox_error_handling():
    for bad in (b"", b"NOPE\x96\x00\x00\x00" + b"\0" * 16,
                b"VOX " + struct.pack("<I", 150) + b"XXXX" + struct.pack("<II", 0, 0),
                b"VOX " + struct.pack("<I", 150) + b"MAIN" + struct.pack("<II", 0, 999)):
        with pytest.raises(ValueError):
            crac_vox.parse_vox(bad)
    with pytest.raises(ValueError):
        crac_vox.encode_vox(np.array([[0, 0, 0, 0]]), size=(2, 2, 2))   # color_index 0 invalid
    with pytest.raises(ValueError):
        crac_vox.encode_vox(np.array([[2, 0, 0, 1]]), size=(2, 2, 2))   # x out of bounds


def test_face_culling_counts_and_winding():
    # Isolated single voxel: 6 exposed faces -> 12 tris, 8 unique corners
    m1 = crac_vox.vox_to_mesh(np.array([[2, 3, 4, 5]]))
    assert m1.voxel_count == 1
    assert len(m1.verts) == 8 and len(m1.tris) == 12
    assert m1.verts.min(0).tolist() == [2.0, 3.0, 4.0]
    assert m1.verts.max(0).tolist() == [3.0, 4.0, 5.0]
    assert (m1.tri_colors == 5).all()
    _check_outward_ccw_normals(m1)

    # Adjacent pair along each axis: 2 shared faces culled -> 10 faces = 20 tris, 12 verts
    for axis in ((1, 0, 0), (0, 1, 0), (0, 0, 1)):
        m2 = crac_vox.vox_to_mesh(np.array([[0, 0, 0, 1], [axis[0], axis[1], axis[2], 2]]))
        assert m2.voxel_count == 2 and len(m2.tris) == 20 and len(m2.verts) == 12
        _check_outward_ccw_normals(m2)

    # Solid NxNxN cubes: 6*N^2 faces = 12*N^2 tris
    for n in (1, 2, 3, 4):
        pts = [(x, y, z, 3) for x in range(n) for y in range(n) for z in range(n)]
        mn = crac_vox.vox_to_mesh(pts)
        assert mn.voxel_count == n ** 3
        assert len(mn.tris) == 12 * n * n
        _check_outward_ccw_normals(mn)

    # Hollow 3x3x3 cube (center voxel removed): outer 54 + inner 6 = 60 faces = 120 tris
    hollow = [(x, y, z, 4) for x in range(3) for y in range(3) for z in range(3)
              if (x, y, z) != (1, 1, 1)]
    mh = crac_vox.vox_to_mesh(hollow)
    assert mh.voxel_count == 26 and len(mh.tris) == 120
    _check_outward_ccw_normals(mh)

    # Duplicate voxels in XYZI do not produce duplicate triangles
    dup = crac_vox.vox_to_mesh(np.array([[1, 1, 1, 3], [1, 1, 1, 9]]))
    assert dup.voxel_count == 1 and len(dup.tris) == 12 and (dup.tri_colors == 9).all()

    # Empty voxel input produces empty mesh
    empty = crac_vox.vox_to_mesh(np.zeros((0, 4), dtype=np.uint8))
    assert empty.voxel_count == 0 and empty.verts.shape == (0, 3) and empty.tris.shape == (0, 3)


def test_transforms_preserve_winding_and_bounds():
    voxels, size, pal = crac_vox.scene_arch()
    vox = crac_vox.parse_vox(crac_vox.encode_vox(voxels, size=size, palette=pal))
    mesh = crac_vox.vox_to_mesh(vox, scale=0.5, center=True, y_up=True)
    assert np.allclose((mesh.verts.min(0) + mesh.verts.max(0)) * 0.5, [0.0, 0.0, 0.0], atol=1e-9)
    _check_outward_ccw_normals(mesh, scale=0.5)


@pytest.mark.parametrize("name", sorted(crac_vox.SCENES))
def test_procedural_scenes_vox_to_bvh_and_raytrace(name, tmp_path):
    voxels, size, pal = crac_vox.SCENES[name]()
    vox_path = tmp_path / f"{name}.vox"
    crac_vox.write_vox(vox_path, voxels, size=size, palette=pal)

    vox = crac_vox.read_vox(vox_path)
    mesh = crac_vox.vox_to_mesh(vox)
    assert mesh.voxel_count > 10
    assert len(mesh.tris) < mesh.voxel_count * 12  # face culling removed interior faces
    _check_outward_ccw_normals(mesh)

    # Build, quantize, validate, and serialize/deserialize BVH2
    bvh, quant, depth = crac_vox.build_bvh(mesh, max_leaf=4, bins=16)
    assert depth >= 1
    nb, tb = crac_bvh.serialize(bvh, quant, mesh.verts, mesh.tris)
    nodes, tris = crac_bvh.deserialize(nb, tb)
    assert len(nodes) == len(bvh.nodes) and len(tris) == len(mesh.tris)

    # Ray-trace vs brute force across random, targeted, and axis-parallel rays
    rng = np.random.default_rng(100 + list(crac_vox.SCENES).index(name))
    lo, hi = mesh.verts.min(0), mesh.verts.max(0)
    pad = (hi - lo) * 0.5 + 0.5
    hits = misses = tot_tests = 0
    n_rays = 250
    for k in range(n_rays):
        o = rng.uniform(lo - pad, hi + pad)
        if k % 2:
            w = rng.dirichlet([1, 1, 1])
            d = w @ mesh.verts[mesh.tris[rng.integers(len(mesh.tris))]] - o
        else:
            d = rng.normal(size=3)
        if k % 7 == 0:
            d[rng.integers(3)] = 0.0
        got, visited, tests = crac_bvh.trace(bvh, mesh.verts, mesh.tris, o, d)
        ref = crac_bvh.intersect_brute(mesh.verts, mesh.tris, o, d)
        assert visited >= 1
        tot_tests += tests
        if ref is None:
            assert got is None, (name, o, d)
            misses += 1
        else:
            assert got is not None and got[1] == ref[1], (name, o, d, got, ref)
            assert abs(got[0] - ref[0]) <= 1e-9
            hits += 1
    assert hits > 50 and misses > 10
    assert tot_tests / n_rays < len(mesh.tris) / 3


def test_arch_hollow_opening_ray_passes_through():
    """Ray fired cleanly through the center of the hollow arch must miss; pillar/lintel rays hit."""
    voxels, size, pal = crac_vox.scene_arch(width=9, depth=3, height=7)
    mesh = crac_vox.vox_to_mesh(crac_vox.parse_vox(crac_vox.encode_vox(voxels, size=size, palette=pal)))
    bvh, _, _ = crac_vox.build_bvh(mesh)
    # Center of opening: x=4.5, z=2.5, travelling along +y from y=-5
    assert crac_bvh.intersect(bvh, mesh.verts, mesh.tris, (4.5, -5.0, 2.5), (0.0, 1.0, 0.0)) is None
    # Left pillar (x=0.5, z=2.5), right pillar (x=8.5, z=2.5), top lintel (x=4.5, z=5.5) must hit at y=0 (t=5.0)
    for rx, rz in ((0.5, 2.5), (8.5, 2.5), (4.5, 5.5)):
        hit = crac_bvh.intersect(bvh, mesh.verts, mesh.tris, (rx, -5.0, rz), (0.0, 1.0, 0.0))
        assert hit is not None and abs(hit[0] - 5.0) <= 1e-9


def test_obj_json_export_and_cli(tmp_path, capsys):
    vox_out = tmp_path / "pyr.vox"
    obj_out = tmp_path / "pyr.obj"
    json_out = tmp_path / "pyr.json"
    bvh_prefix = str(tmp_path / "pyr_bvh")

    rc = crac_vox.main([
        "--gen", "pyramid",
        "--write-vox", str(vox_out),
        "--obj", str(obj_out),
        "--json", str(json_out),
        "--bvh", bvh_prefix,
        "--stats", "--res", "8",
    ])
    assert rc == 0
    out = capsys.readouterr().out
    assert "gen:pyramid:" in out and "BVH2:" in out and "64 primary rays:" in out

    # OBJ round-trip matches crac_bvh.read_obj
    mesh = crac_vox.vox_to_mesh(crac_vox.read_vox(vox_out))
    ov, ot = crac_bvh.read_obj(obj_out)
    assert np.allclose(ov, mesh.verts) and np.array_equal(ot, mesh.tris)

    # JSON export contains matching geometry and palette
    doc = json.loads(json_out.read_text())
    assert doc["voxel_count"] == mesh.voxel_count
    assert len(doc["verts"]) == len(mesh.verts) and len(doc["tris"]) == len(mesh.tris)
    assert len(doc["tri_colors"]) == len(mesh.tris) and len(doc["palette"]) >= 1

    # Serialized BVH files exist and deserialize cleanly
    nb = (tmp_path / "pyr_bvh.nodes").read_bytes()
    tb = (tmp_path / "pyr_bvh.tris").read_bytes()
    nodes, tris = crac_bvh.deserialize(nb, tb)
    assert len(nodes) >= 1 and len(tris) == len(mesh.tris)

    # CLI reading the .vox file directly also works
    assert crac_vox.main([str(vox_out), "--stats", "--res", "6"]) == 0
    # CLI error cases
    assert crac_vox.main([]) == 1
    assert crac_vox.main([str(vox_out), "--gen", "arch"]) == 1
    assert crac_vox.main([str(tmp_path / "missing.vox")]) == 1
