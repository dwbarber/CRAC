"""Unit tests for model/cracmodel/mipmap.py."""
import numpy as np
from cracmodel import mipmap as mm


def test_mip_chain_and_lod_selection():
    # High-frequency 2x2 checkerboard (values 0 and 12) -> LOD 1 averages to 6 (zero aliasing!)
    yy, xx = np.mgrid[0:256, 0:256]
    checker = (((xx >> 1) ^ (yy >> 1)) & 1).astype(np.uint8) * 12
    for tiled in (False, True):
        chain, levels = mm.build_mip_chain(checker, tiled=tiled)
        assert len(chain) == mm.MIP_CHAIN_BYTES
        for lod in range(4):
            for u, v in [(0, 0), (13, 27), (129, 241), (255, 255)]:
                got = mm.sample_mip_chain(chain, u, v, lod, tiled=tiled)
                want = int(levels[lod][v >> lod, u >> lod])
                assert got == want, f"tiled={tiled} lod={lod} ({u},{v}): {got} != {want}"
    assert mm.select_lod(1 << 20, 0, 0, 0) == 0
    assert mm.select_lod(2 << 20, 0, 0, 0) == 1
    assert mm.select_lod(5 << 20, 0, 0, 0) == 2
    assert mm.select_lod(9 << 20, 0, 0, 0) == 3
    assert mm.select_lod(9 << 20, 0, 0, 0, max_lod=2) == 2


# ---------------------------------------------------------------- raster integration
import pytest
from cracmodel import raster, fixed, record

MIP_ON = 0b000_11_1      # mip_en=1, max_lod=3, bias 0
MIP_RESET = 0b000_11_0   # CSR_MIP_CTRL reset value (mip_en=0)


def _render(records, tex_mem, mip_cfg=None, tiled=False, stats=None, tex_base=0):
    kw = {} if mip_cfg is None else {"mip_cfg": mip_cfg}
    r = raster.Renderer(prog=mm.TEXEL_PROG, plen=2, uv_en=True, tex_stats=stats, tex_tiled=tiled, **kw)
    img, _ = r.frame(records, tex_mem=tex_mem, tex_base=tex_base)
    return img


def _far_mask(records):
    """Pixels covered by the far triangle (rendered alone with a constant colour)."""
    h, vs = records[0]
    col = np.zeros((240, 320), np.uint8); z = np.full((240, 320), 0xFF, np.uint8)
    hc = record.Header(pal_base=1, z_test=False, z_write=False)
    raster.draw(hc, vs, col, z)
    return col == 1


def _transitions(img, mask):
    both = mask[:, 1:] & mask[:, :-1]
    return int(((img[:, 1:] != img[:, :-1]) & both).sum())


@pytest.mark.parametrize("tiled", [False, True])
def test_fetch_texels_lod_matches_sample_mip_chain(tiled):
    rng = np.random.default_rng(16)
    tex = rng.integers(0, 16, (256, 256), dtype=np.uint8)
    chain, _ = mm.build_mip_chain(tex, tiled=tiled)
    base = 0x40000
    mem = bytes(base) + chain
    u8 = rng.integers(0, 256, (8, 64), dtype=np.int64)
    v8 = rng.integers(0, 256, (8, 64), dtype=np.int64)
    passed = np.ones(u8.shape, bool)
    for lod in range(4):
        got, *_ = raster.fetch_texels(u8, v8, passed, mem, tex_base=base, tex_tiled=tiled, lod=lod)
        want = np.vectorize(lambda u, v: mm.sample_mip_chain(chain, int(u), int(v), lod, tiled=tiled))(u8, v8)
        assert np.array_equal(got, want), f"lod={lod}"


def test_lod0_fetch_is_parent_addressing():
    tex = mm.checker_texture(3)
    lin, _ = mm.build_mip_chain(tex, tiled=False)
    u8, v8 = np.mgrid[0:256, 0:256]
    passed = np.ones(u8.shape, bool)
    a = raster.fetch_texels(u8, v8, passed, lin[:0x8000])
    b = raster.fetch_texels(u8, v8, passed, lin, lod=0)
    assert np.array_equal(a[0], b[0]) and a[1:3] == b[1:3]


def test_select_lod_bias_and_clamp_match_rtl():
    one = 1 << 20
    # rho boundaries exactly as raster_top g_mip: bit 21 -> 1, bit 22 -> 2, bits [31:23] -> 3
    assert mm.select_lod((2 << 20) - 1, 0, 0, 0) == 0
    assert mm.select_lod(0, -(4 << 20), 0, 0) == 2
    assert mm.select_lod(0, 0, 0, -(1 << 31)) == 3
    assert mm.select_lod(one, 0, 0, 0, lod_bias=3) == 3
    assert mm.select_lod(9 * one, 0, 0, 0, lod_bias=-4) == 0
    assert mm.select_lod(9 * one, 0, 0, 0, max_lod=0) == 0
    h, vs = mm.receding_quad_records()[0]
    s = raster.setup(h, vs)
    assert raster.mip_lod(s, 0b000_11_0) == 0            # mip_en=0
    assert raster.mip_lod(s, 0b111_11_1) == 1            # bias -1: 2 -> 1
    assert raster.mip_lod(s, 0b001_11_1) == 3            # bias +1: 2 -> 3
    assert raster.mip_lod(s, 0b011_01_1) == 1            # bias +3 clamped to max_lod 1
    assert raster.mip_lod(s, 0b100_11_1) == 0            # bias -4 clamped to 0


def test_receding_quad_lod_selection():
    recs = mm.receding_quad_records()
    assert raster.tri_lod(*recs[0], MIP_ON) == 2          # far: 4.25 texels/px
    assert raster.tri_lod(*recs[1], MIP_ON) == 0          # near: 1.39 texels/px
    assert raster.tri_lod(*recs[0], MIP_ON, uv_en=False) == 0
    # 1:1 triangle: 64 px for 64 texels -> gx = 1<<20 exactly -> LOD 0
    V = lambda x, y, u, v: record.Vertex(fixed.s11_4(x), fixed.s11_4(y), fixed.u0_16(0.5), 0, u, v)
    t11 = [V(20, 20, 0, 0), V(84, 20, 0x4000, 0), V(20, 84, 0, 0x4000)]
    h = record.Header(has_uv=True, shader=True)
    s = raster.setup(h, t11)
    assert s["u"][1] == 1 << 20 and s["v"][2] == 1 << 20
    assert raster.tri_lod(h, t11, MIP_ON) == 0


@pytest.mark.parametrize("tiled", [False, True])
def test_receding_quad_frame(tiled):
    recs = mm.receding_quad_records()
    tex = mm.checker_texture(1, 0, 15)
    chain, _ = mm.build_mip_chain(tex, tiled=tiled)
    lvl0 = chain[:0x8000]
    # mip off: identical to the parent renderer (no mip_cfg kwarg, LOD 0 texture only)
    ref = _render(recs, lvl0, tiled=tiled)
    assert np.array_equal(_render(recs, chain, mip_cfg=0, tiled=tiled), ref)
    assert np.array_equal(_render(recs, chain, mip_cfg=MIP_RESET, tiled=tiled), ref)
    on = _render(recs, chain, mip_cfg=MIP_ON, tiled=tiled)
    far = _far_mask(recs)
    # near triangle (LOD 0) renders exactly as with mip off
    rn = _render(recs[1:], chain, mip_cfg=MIP_ON, tiled=tiled)
    assert np.array_equal(rn, _render(recs[1:], lvl0, tiled=tiled))
    t_off, t_on = _transitions(ref, far), _transitions(on, far)
    assert t_on * 4 < t_off, (t_off, t_on)
    # bit-exact across layouts (tiled chain vs linear chain)
    lin_chain, _ = mm.build_mip_chain(tex, tiled=False)
    assert np.array_equal(on, _render(recs, lin_chain, mip_cfg=MIP_ON, tiled=False))


def test_receding_quad_tile_cache_misses_drop():
    recs = mm.receding_quad_records()
    chain, _ = mm.build_mip_chain(mm.checker_texture(1, 0, 15), tiled=True)
    st_off, st_on = {}, {}
    _render(recs, chain, mip_cfg=0, tiled=True, stats=st_off)
    _render(recs, chain, mip_cfg=MIP_ON, tiled=True, stats=st_on)
    assert st_on["tex_pixels"] == st_off["tex_pixels"]
    assert st_on["tex_misses"] <= st_off["tex_misses"]


def test_tile_cache_tag_includes_lod():
    # Same (u, v) at LOD 0 then LOD 1 lands in different tiles -> two misses, not a hit.
    chain, _ = mm.build_mip_chain(mm.checker_texture(1), tiled=True)
    u = np.zeros((1, 1), np.int64); v = np.zeros((1, 1), np.int64); p = np.ones((1, 1), bool)
    _, _, m0, tags = raster.fetch_texels(u, v, p, chain, tex_tiled=True, lod=0)
    _, _, m1, tags = raster.fetch_texels(u, v, p, chain, tex_tiled=True, lod=1, cache_tags=tags)
    _, _, m2, _ = raster.fetch_texels(u, v, p, chain, tex_tiled=True, lod=1, cache_tags=tags)
    assert (m0, m1, m2) == (1, 1, 0)
