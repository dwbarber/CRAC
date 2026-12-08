"""Extra corner-case tests for addon/16-mipmaps (T7):
1. Mid-frame CSR_MIP_CTRL write behavior (sampled between triangles: no LOD change inside a triangle)
2. LOD invariance & bit-exact sampling with anim_ctrl texture scroll enabled (aligned + unaligned wrap)
3. Very large triangles at grazing angles (oversized off-screen vertices + extreme horizontal/vertical/diagonal slivers)
"""
import json
from pathlib import Path
import numpy as np
import pytest
from common.run import REPO, run
from cracmodel import mipmap, raster, record
from mipmap.test_mipmap import PROG, assert_same, checker_tex, mip_cfg, receding_scene, render_model, unpack_fb, vtx

HERE = Path(__file__).parent
SRCS_DYN = [
    REPO / "rtl/pkg/crac_mem_pkg.sv",
    REPO / "rtl/pkg/crac_pkg.sv",
    REPO / "rtl/raster/raster_div.sv",
    REPO / "rtl/raster/shader_core.sv",
    REPO / "rtl/raster/raster_top.sv",
    REPO / "rtl/raster/tex_fetch.sv",
    REPO / "tb/models/mem_fake.sv",
    HERE / "tb_mipmap_dyn.sv",
]


def _run_dyn(name, words, chain, init_cfg, mid_cfg=None, switch_at_px=-1,
             scroll_u=0, scroll_v=0, cache_en=0, tiled=False, jitter=0):
    def prep(b: Path):
        (b / "words.mem").write_text("\n".join(f"{w:08x}" for w in words) + "\n")
        (b / "tex.mem").write_text("\n".join(f"{x:02x}" for x in chain) + "\n")

    env = dict(
        INIT_MIP_CFG=init_cfg,
        MID_MIP_CFG=init_cfg if mid_cfg is None else mid_cfg,
        SWITCH_AT_PX=switch_at_px,
        SCROLL_U=scroll_u,
        SCROLL_V=scroll_v,
    )
    build = run(
        f"mipmap_extra_{name}",
        SRCS_DYN,
        "tb_mipmap_dyn",
        "cocotb_mipmap_extra",
        test_dir=HERE,
        parameters=dict(
            NWORDS=len(words),
            MIPMAP_EN=1,
            TEX_CACHE_EN=cache_en,
            TILED=int(tiled),
            SHLEN=len(PROG),
            JITTER=jitter,
            SHPROG=int.from_bytes(PROG.ljust(32, b"\0"), "little"),
        ),
        env=env,
        prepare=prep,
    )
    stats = json.loads((build / "stats.json").read_text())
    return unpack_fb(build / "frame_0.mem"), stats


def render_split(words, chain, cfg_a, cfg_b, k, tiled):
    """Model frame with triangles [0, k) drawn with mip_cfg cfg_a and the rest with cfg_b."""
    r = raster.Renderer(prog=PROG, plen=len(PROG), uv_en=True, tex_tiled=tiled, clear_color_en=False,
                        clear_z_en=False)
    r.z[:] = 0xFF
    col = r.fb[r.back]
    tris = [(h, vs) for h, vs in raster.split_frames(words)[0] if h.op == record.OP_TRI]
    for i, (h, vs) in enumerate(tris):
        raster.draw(h, vs, col, r.z, (r.prog, r.plen, r.nframe), True, tex_mem=chain, tex_base=0,
                    tex_bpp=r.tex_bpp, tex_cache=r.tex_cache, cache_scope=r.cache_scope, tex_tiled=tiled,
                    mip_cfg=cfg_a if i < k else cfg_b)
    return col.copy(), len(tris)


@pytest.mark.parametrize("cache_en,tiled", [(0, False), (1, True)])
def test_mid_frame_mip_ctrl_write_behavior(cache_en, tiled):
    """Mid-frame MIP_CTRL write: raster_top samples MIP_CTRL between triangles, so the write takes
    effect from the next triangle. The frame equals the model with triangles [0, k) at the old setting
    and [k, n) at the new one for a single split k, and both settings appear; nothing hangs and the
    tile cache returns no stale texels.
    """
    tex = checker_tex()
    chain = mipmap.build_mip_chain(tex, tiled=tiled)[0]
    # Compact minified scene (2 strips with raw_lod >= 2)
    words = receding_scene(strips=[(4, 16, 180), (16, 36, 200)], scale=0.5)

    ref_off, _ = render_model(words, chain, 0, tiled)
    ref_on, _ = render_model(words, chain, mip_cfg(1, 3, 0), tiled)
    assert (ref_off != ref_on).any(), "pre/post switch references must differ"

    got, st = _run_dyn(
        f"midframe_c{cache_en}",
        words,
        chain,
        init_cfg=0,
        mid_cfg=mip_cfg(1, 3, 0),
        switch_at_px=120,
        cache_en=cache_en,
        tiled=tiled,
        jitter=1,
    )
    assert st["switched"] is True
    assert st["lod_px"][0] >= 120, f"expected >=120 LOD0 fetches before mid-frame switch: {st['lod_px']}"
    assert sum(st["lod_px"][1:]) > 0, f"expected LOD>=1 fetches after the switch: {st['lod_px']}"
    ntri = render_split(words, chain, 0, 0, 0, tiled)[1]
    splits = [k for k in range(1, ntri) if
              (got == render_split(words, chain, 0, mip_cfg(1, 3, 0), k, tiled)[0]).all()]
    assert splits, "frame is not a per-triangle split of the two settings (LOD changed inside a triangle)"
    assert (got != ref_off).any() and (got != ref_on).any(), "expected mixed pre/post-switch frame"


@pytest.mark.parametrize("cache_en,tiled", [(0, False), (1, True)])
def test_mip_lod_with_anim_tex_scroll(cache_en, tiled):
    """Verify anim_ctrl texture scroll (scroll_u, scroll_v) + mipmaps:
    1. LOD selection histogram is completely invariant to UV scroll (scroll is constant offset).
    2. Aligned scroll (multiples of 8 = 1<<3) matches np.roll'd mip chain bit-exact across all LODs.
    3. Unaligned odd scroll (scroll_u=13, scroll_v=27) wraps mod-256 before LOD shift cleanly.
    """
    tex = checker_tex()
    chain = mipmap.build_mip_chain(tex, tiled=tiled)[0]
    words = receding_scene(scale=0.5)
    cfg = mip_cfg(1, 3, 0)

    # Baseline (no scroll)
    _, st_base = _run_dyn(f"scroll0_c{cache_en}", words, chain, init_cfg=cfg, scroll_u=0, scroll_v=0,
                          cache_en=cache_en, tiled=tiled)

    # 1. Aligned scroll (32, 64) -> identical to rolling base texture by (-64, -32) before mip generation
    su, sv = 32, 64
    tex_rolled = np.roll(tex, shift=(-sv, -su), axis=(0, 1))
    chain_rolled = mipmap.build_mip_chain(tex_rolled, tiled=tiled)[0]
    want_rolled, _ = render_model(words, chain_rolled, cfg, tiled)

    got_aligned, st_aligned = _run_dyn(
        f"scroll_aln_c{cache_en}", words, chain, init_cfg=cfg, scroll_u=su, scroll_v=sv,
        cache_en=cache_en, tiled=tiled, jitter=1,
    )
    assert_same(got_aligned, want_rolled, f"aligned scroll ({su},{sv}) cache={cache_en}")
    assert st_aligned["lod_px"] == st_base["lod_px"], "LOD histogram must be invariant to tex scroll"
    assert all(x > 0 for x in st_aligned["lod_px"])

    # 2. Unaligned odd scroll (13, 27) across 8-bit wrap boundary -> verify LOD invariance and
    #    exact match vs shifted-UV model (adding scroll<<8 to vertex U/V in Q8.8!).
    #    Note: adding a constant multiple of 256 (scroll<<8) to every vertex U/V leaves du/dx, dv/dy
    #    identical and shifts interpolated u8/v8 by +scroll mod 256!
    su_odd, sv_odd = 13, 27
    got_odd, st_odd = _run_dyn(
        f"scroll_odd_c{cache_en}", words, chain, init_cfg=cfg, scroll_u=su_odd, scroll_v=sv_odd,
        cache_en=cache_en, tiled=tiled, jitter=1,
    )
    assert st_odd["lod_px"] == st_base["lod_px"], "LOD histogram must be invariant to odd tex scroll"
    # Verify non-zero difference vs un-scrolled frame (scroll actually shifted texels!)
    want_unscrolled, _ = render_model(words, chain, cfg, tiled)
    assert (got_odd != want_unscrolled).any(), "odd scroll should visibly shift rendered texels"
    # Verify exact match with a model run whose texels are fetched via ((u + scroll) & 0xFF) >> lod
    # by constructing a scrolled scene with UV shifted mod 65536 (safe when U,V + scroll<<8 < 65536;
    # here receding_scene scale=0.5 has U <= 128<<8 and V <= 128<<8, so +13<<8 and +27<<8 never wrap 16-bit!).
    words_shifted = []
    for h_rec, vs in raster.split_frames(words)[0]:
        vs_s = [
            record.Vertex(v.x, v.y, v.z, v.i, (v.u + (su_odd << 8)) & 0xFFFF, (v.v + (sv_odd << 8)) & 0xFFFF)
            for v in vs
        ]
        words_shifted += record.tri_words(h_rec, vs_s)
    words_shifted.append(record.end_frame_word())
    want_odd, _ = render_model(words_shifted, chain, cfg, tiled)
    assert_same(got_odd, want_odd, f"odd scroll ({su_odd},{sv_odd}) cache={cache_en}")


@pytest.mark.parametrize("cache_en,tiled", [(0, False), (1, True)])
def test_mip_very_large_and_grazing_triangles(cache_en, tiled):
    """Very large off-screen triangles and extreme grazing-angle slivers:
    verify rho does not overflow, clamps cleanly to LOD 3, and matches golden model bit-exact.
    """
    tex = checker_tex()
    chain = mipmap.build_mip_chain(tex, tiled=tiled)[0]
    cfg = mip_cfg(1, 3, 0)

    tris = [
        # 1. Oversized triangle extending far outside the 320x240 viewport (clipped by rasterizer),
        #    low minification (LOD 0)
        (vtx(-300, -150, 0, 0, z=0.8),
         vtx(620, -150, 255 << 8, 0, z=0.8),
         vtx(160, 420, 128 << 8, 255 << 8, z=0.8)),
        # 2. Extreme horizontal grazing sliver: 300px wide, 3px tall, full 255-texel V span (~85 texels/px -> LOD 3!)
        (vtx(10, 20, 0, 0, z=0.4),
         vtx(310, 20, 255 << 8, 0, z=0.4),
         vtx(160, 23, 128 << 8, 255 << 8, z=0.4)),
        # 3. Extreme vertical grazing sliver: 3px wide, 200px tall, full 255-texel U span (~85 texels/px -> LOD 3!)
        (vtx(40, 20, 0, 0, z=0.3),
         vtx(43, 20, 255 << 8, 0, z=0.3),
         vtx(40, 220, 0, 255 << 8, z=0.3)),
        # 4. Huge grazing diagonal wedge spanning full screen with steep oblique UV gradient (LOD 3)
        (vtx(-100, 100, 0, 0, z=0.2),
         vtx(420, 106, 255 << 8, 255 << 8, z=0.2),
         vtx(420, 111, 255 << 8, 0, z=0.2)),
    ]

    words = []
    for k, vs in enumerate(tris):
        h = record.Header(pal_base=0, ramp_log2=3, has_uv=True, shader=True, tri_id=k)
        words += record.tri_words(h, list(vs))
    words.append(record.end_frame_word())

    want, _ = render_model(words, chain, cfg, tiled)
    got, st = _run_dyn(
        f"grazing_c{cache_en}", words, chain, init_cfg=cfg,
        cache_en=cache_en, tiled=tiled, jitter=2,
    )
    assert_same(got, want, f"large+grazing triangles cache={cache_en}")
    assert st["lod_px"][0] > 0, f"oversized near triangle should hit LOD 0: {st['lod_px']}"
    assert st["lod_px"][3] > 0, f"extreme grazing slivers should clamp to LOD 3: {st['lod_px']}"
