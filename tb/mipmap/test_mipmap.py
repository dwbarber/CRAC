"""addon/16-mipmaps: raster_top + tex_fetch with MIPMAP_EN, frames bit-exact against
cracmodel.raster.Renderer(mip_cfg=...) on a receding checkerboard plane, plus texel traffic.

mip_cfg (CSR_MIP_CTRL[5:0]): bit0 enable, [2:1] max_lod, [5:3] signed lod bias.
"""
import json
from pathlib import Path
import random

import numpy as np
import pytest
from common.run import run, REPO

from cracmodel import raster, record, fixed, mipmap

HERE = Path(__file__).parent
SRCS = [REPO / "rtl/pkg/crac_mem_pkg.sv", REPO / "rtl/pkg/crac_pkg.sv",
        REPO / "rtl/raster/raster_div.sv", REPO / "rtl/raster/shader_core.sv", REPO / "rtl/raster/raster_top.sv",
        REPO / "rtl/raster/tex_fetch.sv", REPO / "tb/models/mem_fake.sv", HERE / "tb_mipmap.sv"]
PROG = bytes([0xC4, 0xC0])          # r0[3:0] = texel; color = r0[3:0]
TEX_BASE = 0x104_0000               # models region (PSRAM 0x40000+)
# (TEX_CACHE_EN, tiled layout): the uncached path on the linear chain, the 4x4 tile cache on the tiled chain
CACHE_CASES = [(0, False), (1, True)]


def mip_cfg(en=1, max_lod=3, bias=0):
    return (en & 1) | ((max_lod & 3) << 1) | ((bias & 7) << 3)


def checker_tex():
    """2-texel checkerboard (0/12) plus a coarse 0..3 ramp: every mip level looks different."""
    u = np.arange(256)[None, :]
    v = np.arange(256)[:, None]
    return ((((u >> 1) ^ (v >> 1)) & 1) * 12 + ((u >> 6) & 3) + 0 * v).astype(np.uint8)


def vtx(x, y, u, v, z=0.5):
    return record.Vertex(fixed.s11_4(x), fixed.s11_4(y), fixed.u0_16(z), fixed.u0_8(0.5),
                         int(u) & 0xFFFF, int(v) & 0xFFFF)


# Receding plane as horizontal strips (y_top, y_bottom, v texels covered): each strip maps the
# whole U range across a trapezoid that narrows towards the horizon, and the strips nearer the
# horizon squeeze more texels into fewer rows, so the per-triangle LOD climbs 0 -> 3.
STRIPS = [(4, 12, 160), (12, 30, 200), (30, 60, 160), (60, 100, 150), (100, 160, 110), (160, 236, 70)]


def half_width(y):
    return 40 + (y - 4) * 120 / 232          # 40 px at the horizon, 160 px at the bottom


def receding_scene(strips=STRIPS, seed=None, scale=0.5):
    """scale shrinks the plane on screen and in texture space alike (same texels/pixel, same LODs,
    fewer pixels to simulate)."""
    words = []
    k = 0
    rng = random.Random(seed)
    umax = int(255 * scale) << 8
    for y0, y1, vspan in strips:
        w0, w1 = half_width(y0) * scale, half_width(y1) * scale
        vspan = int(vspan * scale)
        y0, y1 = 4 + (y0 - 4) * scale, 4 + (y1 - 4) * scale
        v0 = rng.randrange(0, 256 - vspan) if seed is not None else 0
        tl, tr = vtx(160 - w0, y0, 0, v0 << 8), vtx(160 + w0, y0, umax, v0 << 8)
        bl, br = vtx(160 - w1, y1, 0, (v0 + vspan) << 8), vtx(160 + w1, y1, umax, (v0 + vspan) << 8)
        for vs in ((tl, tr, br), (tl, br, bl)):
            h = record.Header(pal_base=0, ramp_log2=3, has_uv=True, shader=True, tri_id=k & 0xFF)
            words += record.tri_words(h, list(vs))
            k += 1
    words.append(record.end_frame_word())
    return words


def tri_lods(words, cfg):
    """Per-triangle LOD from the golden model (scene sanity and LOD-use checks)."""
    return [raster.tri_lod(h, vs, cfg) for h, vs in raster.split_frames(words)[0]
            if raster.setup(h, vs) is not None]


def render_rtl(name, words, chain, mipmap_en, cfg, cache_en, tiled, jitter=0):
    def prep(b):
        (b / "words.mem").write_text("\n".join(f"{w:08x}" for w in words) + "\n")
        (b / "tex.mem").write_text("\n".join(f"{x:02x}" for x in chain) + "\n")
    build = run(f"mipmap_{name}", SRCS, "tb_mipmap", "cocotb_mipmap", test_dir=HERE,
                parameters=dict(NWORDS=len(words), MIPMAP_EN=mipmap_en, MIP_CFG=cfg, TEX_CACHE_EN=cache_en,
                                TILED=int(tiled), SHLEN=len(PROG), JITTER=jitter,
                                SHPROG=int.from_bytes(PROG.ljust(32, b"\0"), "little")),
                env=dict(NFRAMES=1), prepare=prep)
    stats = json.loads((build / "stats.json").read_text())
    reqs = [tuple(int(t, 16) if i == 0 else int(t) for i, t in enumerate(l.split()))
            for l in (build / "texreqs.log").read_text().splitlines()]
    return unpack_fb(build / "frame_0.mem"), stats, reqs


def unpack_fb(path):
    """Icarus $writememh of the back buffer -> (240, 320) 4bpp indices (same as tb/raster)."""
    toks = []
    for line in path.read_text().splitlines():
        line = line.split("//")[0].strip()
        if line and not line.startswith("@"):
            toks += line.split()
    b = np.array([-1 if "x" in t.lower() else int(t, 16) for t in toks], dtype=np.int16)
    b = b.reshape(240, 256)[:, :160]
    assert (b >= 0).all(), "uninitialized (X) byte inside the visible framebuffer"
    b = b.astype(np.uint8)
    img = np.zeros((240, 320), np.uint8)
    img[:, 0::2] = b & 15
    img[:, 1::2] = b >> 4
    return img


def render_model(words, chain, cfg, tiled, parent=False):
    tex_stats = {}
    kw = {} if parent else dict(mip_cfg=cfg)
    r = raster.Renderer(prog=PROG, plen=len(PROG), uv_en=True, tex_tiled=tiled, tex_stats=tex_stats,
                        clear_color_en=False, clear_z_en=False, **kw)
    r.z[:] = 0xFF                    # the bench preloads Z = 0xFF and FB = 0 instead of clearing
    img, _ = r.frame(raster.split_frames(words)[0], tex_mem=chain, tex_base=0)
    return img, tex_stats


def assert_same(got, want, what):
    bad = np.argwhere(got != want)
    assert bad.size == 0, (f"{what}: {len(bad)} px differ, first (y,x)={tuple(bad[0])} "
                           f"got {got[tuple(bad[0])]} want {want[tuple(bad[0])]}")


@pytest.fixture(scope="module")
def chains():
    tex = checker_tex()
    return {t: mipmap.build_mip_chain(tex, tiled=t)[0] for t in (False, True)}


def test_scene_spans_all_lods():
    """The receding plane must exercise every LOD (pure model, guards the scene design)."""
    assert sorted(set(tri_lods(receding_scene(), mip_cfg(1, 3, 0))))[:4] == [0, 1, 2, 3]


@pytest.mark.parametrize("cache_en,tiled", CACHE_CASES)
def test_mip_off_matches_parent(chains, cache_en, tiled):
    """(1) MIPMAP_EN=0, and MIPMAP_EN=1 with mip_cfg=0: same frame as the parent model (LOD 0
    only) and the identical texture burst sequence."""
    words = receding_scene()
    chain = chains[tiled]
    want, _ = render_model(words, chain, 0, tiled, parent=True)
    want_m, _ = render_model(words, chain, 0, tiled)
    assert_same(want_m, want, "model mip_cfg=0 vs parent model")
    g0, s0, r0 = render_rtl(f"off_c{cache_en}", words, chain, 0, mip_cfg(1, 3, 0), cache_en, tiled)
    g1, s1, r1 = render_rtl(f"cfg0_c{cache_en}", words, chain, 1, 0, cache_en, tiled)
    assert_same(g0, want, "MIPMAP_EN=0 (mip_cfg ignored)")
    assert_same(g1, want, "MIPMAP_EN=1 mip_cfg=0")
    assert s0["lod_px"][1:] == [0, 0, 0] and s1["lod_px"][1:] == [0, 0, 0]
    assert r0 == r1, f"texture bursts differ: {len(r0)} vs {len(r1)}"
    assert all(a < TEX_BASE + 0x8000 for a, _ in r0), "LOD 0 fetch outside the LOD 0 region"


@pytest.mark.parametrize("cache_en,tiled", CACHE_CASES)
def test_mip_on_bit_exact(chains, cache_en, tiled):
    """(2) mip enabled, max_lod=3, bias 0: bit-exact with the golden model, all LODs used."""
    words = receding_scene()
    chain = chains[tiled]
    cfg = mip_cfg(1, 3, 0)
    want, mst = render_model(words, chain, cfg, tiled)
    off, _ = render_model(words, chain, 0, tiled)
    assert (want != off).any(), "mip on should change the receding region"
    got, st, reqs = render_rtl(f"on_c{cache_en}", words, chain, 1, cfg, cache_en, tiled, jitter=2)
    assert_same(got, want, f"mip on cache={cache_en}")
    assert all(x > 0 for x in st["lod_px"]), f"every LOD should be fetched: {st['lod_px']}"
    if "tex_pixels" in mst:
        assert st["tex_px"] == mst["tex_pixels"]
    assert all(TEX_BASE <= a and a + n < TEX_BASE + mipmap.MIP_CHAIN_BYTES for a, n in reqs)


@pytest.mark.parametrize("name,cfg", [("bias_p1", mip_cfg(1, 3, 1)), ("bias_m1", mip_cfg(1, 3, -1)),
                                      ("maxlod1", mip_cfg(1, 1, 0)), ("maxlod1_p3", mip_cfg(1, 1, 3)),
                                      ("bias_m4", mip_cfg(1, 3, -4))])
def test_mip_bias_and_clamp(chains, name, cfg):
    """(3) LOD bias +1/-1 (and extremes) and max_lod=1 clamping, bit-exact; uncached linear chain."""
    words = receding_scene()
    chain = chains[False]
    want, _ = render_model(words, chain, cfg, False)
    got, st, _ = render_rtl(name, words, chain, 1, cfg, 0, False)
    assert_same(got, want, name)
    max_lod = (cfg >> 1) & 3
    assert all(n == 0 for n in st["lod_px"][max_lod + 1:]), f"LOD above max_lod fetched: {st['lod_px']}"
    lods = tri_lods(words, cfg)
    for k in range(4):
        assert (st["lod_px"][k] > 0) == (k in lods), f"{name}: lod {k} use mismatch {st['lod_px']} vs {set(lods)}"


def test_mip_random_seeded(chains):
    """Randomized strips (fixed seed) with random cfg, tiled + cache, bit-exact."""
    rng = random.Random(1616)
    strips = []
    y = 2
    while y < 230:
        hgt = rng.choice((3, 5, 9, 17, 30))
        strips.append((y, min(238, y + hgt), rng.randrange(16, 250)))
        y += hgt
    words = receding_scene(strips, seed=7)
    cfg = mip_cfg(1, 3, rng.choice((-1, 0, 1)))
    assert len(set(tri_lods(words, cfg))) >= 3, "random scene should mix LODs"
    want, _ = render_model(words, chains[True], cfg, True)
    got, _, _ = render_rtl("rand", words, chains[True], 1, cfg, 1, True, jitter=3)
    assert_same(got, want, f"random cfg={cfg:#x}")


@pytest.mark.parametrize("cache_en,tiled", CACHE_CASES)
def test_mip_far_traffic(chains, cache_en, tiled):
    """(4) Far (minified) region only: texture bursts and bytes with mip on <= mip off."""
    far = receding_scene(STRIPS[:3])
    assert min(tri_lods(far, mip_cfg(1, 3, 0))) >= 1
    chain = chains[tiled]
    res = {}
    for label, cfg in (("off", 0), ("on", mip_cfg(1, 3, 0))):
        want, _ = render_model(far, chain, cfg, tiled)
        got, st, _ = render_rtl(f"far_{label}_c{cache_en}", far, chain, 1, cfg, cache_en, tiled)
        assert_same(got, want, f"far {label}")
        res[label] = st
    assert res["on"]["bursts"] <= res["off"]["bursts"], res
    assert res["on"]["bytes"] <= res["off"]["bytes"], res
    if cache_en:
        assert res["on"]["bursts"] < res["off"]["bursts"], f"tile cache should hit more at minified LODs: {res}"


@pytest.mark.parametrize("mip_en", [1, 0])
def test_mip_ctrl_csr_core(mip_en):
    """CSR_MIP_CTRL (0x3A0) decode, reset value 0b000110, readback and wiring through crac_core."""
    here = Path(__file__).parent
    rtl = [REPO / "rtl/pkg/crac_mem_pkg.sv", REPO / "rtl/pkg/crac_pkg.sv"] + sorted(
        p for p in (REPO / "rtl").rglob("*.sv") if p.parent.name not in ("pkg", "chip"))
    srcs = [*rtl, REPO / "sim/verilator/qspi_fake.sv", here / "tb_mip_core.sv"]
    run(f"mip_core_{mip_en}", srcs, "tb_mip_core", "cocotb_mip_core", test_dir=here,
        parameters={"MIPMAP_EN": mip_en}, env={"MIP_EN": mip_en})
