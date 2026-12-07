"""Unit tests for model/cracmodel/near_clip.py (all 4 clip cases + fly-through sequence)."""
from cracmodel.near_clip import ViewVert, clip_triangle_near


def test_near_clip_all_four_cases():
    zn = 256  # 1.0 in Q8.8
    # 0 behind -> 1 unchanged tri
    t_in = (ViewVert(-256, 0, 512, 100), ViewVert(256, 0, 512, 200), ViewVert(0, 256, 768, 50))
    assert clip_triangle_near(t_in, zn) == [t_in]

    # 3 behind -> 0 tris
    t_out = (ViewVert(-256, 0, 100), ViewVert(256, 0, 120), ViewVert(0, 256, -50))
    assert clip_triangle_near(t_out, zn) == []

    # 2 behind, 1 in front -> 1 tri with clipped verts exactly at z_near
    t_one = (ViewVert(0, 0, 512, 200, 0x4000, 0x2000), ViewVert(512, 0, 0, 0, 0, 0), ViewVert(0, 512, 0, 0, 0, 0))
    out1 = clip_triangle_near(t_one, zn)
    assert len(out1) == 1
    v0, p01, p02 = out1[0]
    assert v0 == t_one[0]
    assert p01.z == zn and p02.z == zn
    assert p01.x == 256 and p02.y == 256
    assert p01.i == 100 and p01.u == 0x2000 and p01.v == 0x1000

    # 1 behind, 2 in front -> 2 tris forming the clipped quad, all verts z >= zn
    t_two = (ViewVert(0, 0, 0, 0), ViewVert(512, 0, 512, 200), ViewVert(0, 512, 512, 200))
    out2 = clip_triangle_near(t_two, zn)
    assert len(out2) == 2
    for tri in out2:
        assert all(v.z >= zn for v in tri)


def test_flythrough_corridor_no_negative_z():
    """Fly a corridor triangle past the camera across 20 steps; clipped outputs stay >= z_near."""
    zn = 256
    counts = []
    for step in range(20):
        z_shift = step * 64
        tri = (
            ViewVert(-256, -128, 768 - z_shift, 200),
            ViewVert(256, -128, 512 - z_shift, 150),
            ViewVert(0, 256, 256 - z_shift, 100),
        )
        clipped = clip_triangle_near(tri, zn)
        counts.append(len(clipped))
        for ct in clipped:
            assert all(v.z >= zn for v in ct)
    assert 1 in counts and 2 in counts and 0 in counts


def test_geom_near_clip_integration():
    """geom.run(..., near_clip=True) emits more triangles than reject-mode near the camera."""
    from cracmodel import bake, geom, image, record
    m = image.model_bytes(bake.torus(nu=8, nv=4), scale=1.25, gouraud=True, dither=True)
    ntri = len(m) // 32
    pose_kw = dict(dist=400, ax=0x10, ay=0x40, al=0xE5, spin=(-2, 5, 0))
    rej_words = sum(geom.run(m, ntri, 3, geom.Pose(**pose_kw), near_clip=False), [])
    clip_words = sum(geom.run(m, ntri, 3, geom.Pose(**pose_kw), near_clip=True), [])
    n_rej_tris = sum(1 for h, _ in record.parse(rej_words) if h.op == record.OP_TRI)
    n_clip_tris = sum(1 for h, _ in record.parse(clip_words) if h.op == record.OP_TRI)
    assert n_clip_tris > n_rej_tris
