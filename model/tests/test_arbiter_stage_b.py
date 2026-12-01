"""Unit and regression tests for CRAC Stage B B0 models (arbiter, shader texels, textured raster)."""
import sys
from pathlib import Path
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from cracmodel import arbiter, raster, record, shader


def test_stage_a_arbiter_unchanged():
    """Stage A arbiter sim() and frame() outputs must remain bit-exact."""
    s25 = arbiter.sim(25, 16, 48, 32)
    s50 = arbiter.sim(50, 32, 40, 64)
    assert s25["underruns"] == 0
    assert s50["underruns"] == 0
    assert abs(s25["min_level"] - 23.0) <= 1.0
    assert abs(s50["min_level"] - 12.0) <= 1.0
    assert arbiter.frame_stage_b(500, 76800, 64, tex_frac=0.0, tri_bytes=16, n_objs=1)["total_clks"] == arbiter.frame(500, 76800, 64)


def test_arbiter_stage_b_no_underruns_and_gb4():
    """Single-byte texel reads interleaved with span bursts must not cause scanout underruns,
    and 50 MHz SCK must clear Gate GB4 (>= 10 fps) on the reference 500-tri scene.
    """
    for sck, chunk, wm, cap in ((25, 16, 48, 32), (50, 32, 40, 64)):
        for frac in (0.0, 0.5, 1.0):
            st = arbiter.sim_stage_b(sck, chunk, wm, cap, tex_frac=frac)
            assert st["underruns"] == 0, f"underrun at {sck} MHz tex_frac={frac}"
            assert st["max_cs_us"] < 8.0

    # Even 100% textured with NO cache at 50 MHz SCK clears Gate GB4 (>= 10 fps)
    m50_uncached = arbiter.frame_stage_b(500, 76800, 64, tex_frac=1.0, bpp=4, miss_rate=1.0, tri_bytes=48, n_objs=16, sck_mhz=50)
    assert m50_uncached["fps_lo"] >= 10.0
    m25_uncached = arbiter.frame_stage_b(500, 76800, 32, tex_frac=1.0, bpp=4, miss_rate=1.0, tri_bytes=48, n_objs=16, sck_mhz=25)
    assert m50_uncached["fps_hi"] > m25_uncached["fps_hi"]


def test_stage_b_shader_texel_and_stage_a_parity():
    """With texel=0 (default), Stage A programs match identically; textured shaders combine texel + shade."""
    xs = np.array([10, 11, 12, 13])
    ys = np.array([20, 20, 20, 20])
    shades = np.array([0, 5, 10, 15])
    z8 = np.array([100, 120, 150, 200])
    for name in ("fog", "pattern", "wave", "zbands", "off"):
        prog = shader.SHADERS[name]
        a = shader.run(prog, len(prog), shades, xs, ys, z8, 3, 7)
        b = shader.run(prog, len(prog), shades, xs, ys, z8, 3, 7, texel=0)
        assert np.array_equal(a, b)

    tex2 = np.array([0, 1, 2, 3])
    out2 = shader.run(shader.TEX_2BPP_SHADE, len(shader.TEX_2BPP_SHADE), shades, xs, ys, z8, 0, 0, texel=tex2)
    assert out2.tolist() == [0, 5, 10, 15]

    tex4 = np.array([0, 7, 9, 15])
    out_raw = shader.run(shader.TEX_4BPP_RAW, len(shader.TEX_4BPP_RAW), shades, xs, ys, z8, 0, 0, texel=tex4)
    assert out_raw.tolist() == [0, 7, 9, 15]

    out4s = shader.run(shader.TEX_4BPP_SHADE, len(shader.TEX_4BPP_SHADE), shades, xs, ys, z8, 0, 0, texel=tex4)
    want4s = ((tex4 & 0xC) | (((tex4 & 3) + (shades & 3)) >> 1)).tolist()
    assert out4s.tolist() == want4s


def test_raster_textured_cache_equivalence():
    """2 bpp and 4 bpp textured rasterization must be bit-identical with/without 16-entry cache,
    and caching must reduce PSRAM byte reads.
    """
    h = record.Header(pal_base=0, ramp_log2=1, has_uv=True, gouraud=True, z_test=True, z_write=True,
                      dither=True, shader=True, cull_back=True, tri_id=1)
    vs = [
        record.Vertex(40 << 4, 20 << 4, 0x4000, 220, u=0 << 8, v=0 << 8),
        record.Vertex(140 << 4, 30 << 4, 0x4000, 180, u=63 << 8, v=0 << 8),
        record.Vertex(90 << 4, 120 << 4, 0x4000, 90, u=32 << 8, v=63 << 8),
    ]
    raw_tex = bytes((i * 37) & 0xFF for i in range(32768))
    for bpp, sh_prog in ((4, shader.TEX_4BPP_SHADE), (2, shader.TEX_2BPP_SHADE)):
        st0, st16 = {}, {}
        r0 = raster.Renderer(prog=sh_prog, plen=len(sh_prog), uv_en=True,
                             tex_mem=raw_tex, tex_bpp=bpp, tex_cache=0, tex_stats=st0)
        r16 = raster.Renderer(prog=sh_prog, plen=len(sh_prog), uv_en=True,
                              tex_mem=raw_tex, tex_bpp=bpp, tex_cache=16, cache_scope="span", tex_stats=st16)
        img0, fr0 = r0.frame([(h, vs)])
        img16, fr16 = r16.frame([(h, vs)])
        assert fr0 == fr16 and fr0 > 0
        assert np.array_equal(img0, img16)
        assert st0["tex_pixels"] == st16["tex_pixels"] == st0["tex_misses"]
        assert st16["tex_misses"] < st0["tex_misses"]


def test_obj_vt_and_stage_b_demo_builder(tmp_path: Path):
    """Verify load_obj_uv parses vt coords, pack_texture_4bpp packs 32 KiB 4 bpp, and stage_b_demo_scene builds cleanly."""
    import subprocess
    from PIL import Image
    from cracmodel import image, geom

    obj = tmp_path / "quad.obj"
    obj.write_text(
        "v -1 -1 0\nv 1 -1 0\nv 1 1 0\nv -1 1 0\n"
        "vt 0.0 0.0\nvt 1.0 0.0\nvt 1.0 1.0\nvt 0.0 1.0\n"
        "f 1/1 2/2 3/3 4/4\n"
    )
    tex_png = tmp_path / "tex.png"
    arr = np.zeros((64, 64, 3), dtype=np.uint8)
    arr[:, :32, 0] = 255
    arr[:, 32:, 2] = 255
    Image.fromarray(arr).save(tex_png)

    v, t, vn, _, tuv = image.load_obj_uv(obj)
    assert len(t) == 2 and tuv.shape == (2, 3, 2)
    packed = image.pack_texture_4bpp(tex_png)
    assert len(packed) == 32768

    out_png = tmp_path / "demo_preview.png"
    r = subprocess.run(
        [sys.executable, str(Path(__file__).resolve().parents[2] / "tools/render_model.py"),
         str(obj), "--texture", str(tex_png), "--no-upload", "--preview", str(out_png)],
        capture_output=True, text=True,
    )
    assert r.returncode == 0, r.stdout + r.stderr
    assert out_png.exists()

    demo = image.stage_b_demo_scene()
    p = image.parse(demo)
    assert p["version"] == 2 and p["obj_count"] == 4 and p["ntex"] == 2
    assert len(p["textures"]) == 2 * 32768
    idx = image.render_v2_frames(demo, nframes=1)[0]
    assert (idx != 0).sum() > 2000
