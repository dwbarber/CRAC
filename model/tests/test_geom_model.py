"""Golden-model checks for Stage A geometry (geom.py) and the flash image (image.py)."""
import math
import numpy as np
from cracmodel import geom, image, bake, record, raster

def test_sin_table():
    for a in range(256):
        assert abs(geom.sin8(a) - 16384 * math.sin(2 * math.pi * a / 256)) <= 0.5 + 1e-9
        assert geom.sin8(a) == -geom.sin8(a + 128)
    assert geom.cos8(0) == 16384 and geom.sin8(64) == 16384

def test_light_is_unit():
    for al in range(0, 256, 7):
        L = geom.light(al)
        assert abs(math.sqrt(sum(c * c for c in L)) - 16384) < 16

def test_image_roundtrip():
    img = image.torus_image()
    p = image.parse(img)
    assert p["version"] == 1 and p["geom"] and p["ntri"] == 256 and len(p["payload"]) == 256 * 32
    assert p["dist"] == geom.DIST0 and len(img) == 64 + 256 * 32

def test_front_faces_project_clockwise():
    """Outward winding: with the raster's cull_back, a convex mesh shows only its camera-facing
    triangles, which is roughly half of them, and the visible ones have area2 > 0."""
    m = image.model_bytes(bake.cube(), gouraud=False)
    for ay in (0, 20, 77, 150):
        pose = geom.Pose(ax=30, ay=ay, spin_en=False)
        words, _ = geom.frame_words(m, 12, pose)
        vis = [raster.setup(h, v) for h, v in record.parse(words) if h.op == record.OP_TRI]
        nvis = sum(s is not None for s in vis)
        assert 4 <= nvis <= 6, nvis                     # 2 or 3 faces of a cube

def test_pose_rules():
    p = geom.Pose(spin=(0, 0, 0))
    p.update(1 << geom.RIGHT, True); assert p.ay == 2
    p.update(1 << geom.LEFT, False); assert p.ay == 2          # absent pad: ignored
    p.update(1 << geom.A, True); assert p.dist == geom.DIST0 - 16
    p.update((1 << geom.A) | (1 << geom.B), True); assert p.dist == geom.DIST0 - 16
    p.update(1 << geom.SELECT, True); assert not p.spin_en
    p.update(1 << geom.SELECT, True); assert not p.spin_en     # held: no second toggle
    p.update(0, True); p.update(1 << geom.SELECT, True); assert p.spin_en
    p.update(1 << geom.START, True); assert (p.ax, p.ay, p.al) == (geom.AX0, geom.AY0, geom.AL0)
    for _ in range(300):
        p.update(1 << geom.A, True)
    assert p.dist == geom.DIST_MIN

def test_record_fields_in_range():
    """Every emitted vertex fits the RTL's datapath widths (clamps never needed for the torus)."""
    m = image.model_bytes(bake.torus(), scale=1.25)
    for f in geom.run(m, 256, 4):
        for h, vs in record.parse(f):
            if h.op == record.OP_TRI:
                for v in vs:
                    assert 0 <= v.i <= 255 and 0 <= v.z <= 65535
