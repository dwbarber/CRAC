"""Tests for rtl/raster/tex_fetch.sv 4x4 tiled block cache (bit-exactness + rotated speedup)."""
from pathlib import Path
from common.run import REPO, run
from cracmodel import raster

HERE = Path(__file__).parent


def test_tex_fetch_tiled_4x4_rotated_speedup():
    linear = bytes((i * 53 + 17) & 0xFF for i in range(32768))
    tiled = raster.tile_texture_4bpp(linear)
    mem_img = linear + tiled  # 0x0000..0x7FFF linear, 0x8000..0xFFFF 4x4 tiled

    def prep(b):
        (b / "tex.mem").write_text("\n".join(f"{x:02x}" for x in mem_img) + "\n")

    srcs = [
        REPO / "rtl/pkg/crac_mem_pkg.sv",
        REPO / "rtl/pkg/crac_pkg.sv",
        REPO / "rtl/raster/tex_fetch.sv",
        REPO / "tb/models/mem_fake.sv",
        HERE / "tb_tex_fetch.sv",
    ]
    run(
        "tex_fetch_4x4", srcs, "tb_tex_fetch", "cocotb_tex_fetch",
        test_dir=HERE, parameters=dict(TEX_CACHE_EN=1), prepare=prep,
    )
