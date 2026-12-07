"""Tests for M-tex (4x4 tiled texture cache study) and M-bus2 (dual QSPI bus study)."""
from model.perf import bus2, tex_cache


def test_tile_4x4_layout_roundtrip():
    # Verify tiled_4x4_addr reads exact same nibble as linear layout for all (u, v) sample points
    linear = bytes((i * 37 + 13) & 0xFF for i in range(32768))
    tiled = tex_cache.tile_texture_4bpp(linear)
    assert len(tiled) == 32768
    for v in (0, 1, 3, 4, 17, 128, 255):
        for u in (0, 1, 2, 3, 4, 19, 127, 255):
            lin_b = linear[(v << 7) | (u >> 1)]
            lin_nib = (lin_b >> ((u & 1) * 4)) & 0xF
            _, t_addr, px = tex_cache.tiled_4x4_addr(u, v)
            t_b = tiled[t_addr + (px >> 1)]
            t_nib = (t_b >> ((px & 1) * 4)) & 0xF
            assert t_nib == lin_nib


def test_tile4x4_beats_uncached_and_1d_on_rotated():
    res = tex_cache.run_study()
    for sname in ("quad_0deg_1to1", "quad_30deg_1to1", "quad_45deg_1to1", "quad_60deg_1to1", "quad_45deg_mag", "receding_plane"):
        r_unc = res[sname]["uncached"]
        r_t4 = res[sname]["tile4x4_4e_dm"]
        assert r_t4["total_clks"] < r_unc["total_clks"], f"{sname}: tile4x4_4e should beat uncached"
        assert r_t4["speedup"] > 1.5, f"{sname}: expected >1.5x speedup, got {r_t4['speedup']:.2f}"
    # On every rotated scene, 4x4 4-entry beats 1D 16-byte line cache decisively
    for sname in ("quad_30deg_1to1", "quad_45deg_1to1", "quad_60deg_1to1", "quad_45deg_mag", "quad_45deg_min"):
        assert res[sname]["tile4x4_4e_dm"]["total_clks"] < res[sname]["line16_1d_1e"]["total_clks"]


def test_dual_bus_speedup_and_no_underruns():
    res = bus2.run_study()
    for label, row in res.items():
        assert row["single"]["underruns"] == 0
        assert row["dual"]["underruns"] == 0
        assert row["speedup"] > 1.2, f"{label}: expected dual-bus speedup > 1.2x, got {row['speedup']:.2f}"
        assert row["dual"]["min_slack"] >= row["single"]["min_slack"]
