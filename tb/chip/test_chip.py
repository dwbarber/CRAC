"""Pad-ring top (rtl/chip/chip.sv) on the APS6404L timing models + W25Q128: SPI host port,
gamepad through the pad cells, and power-up -> boot -> geometry -> raster bit-exact."""
from pathlib import Path
import pytest
from common.run import run, corner, REPO, PSRAM_MODEL
from common.tb_unpack import unpack_fb
from cracmodel import bake, display, geom, image, raster, record, shader

HERE = Path(__file__).parent

def srcs():
    rtl = [REPO / "rtl/pkg/crac_mem_pkg.sv", REPO / "rtl/pkg/crac_pkg.sv"] + sorted(p for p in (REPO / "rtl").rglob("*.sv") if p.parent.name != "pkg")
    return [PSRAM_MODEL / "rtl/aps6404l.v", PSRAM_MODEL / "rtl/qspi_pmod.v", REPO / "tb/models/w25q128.v",
            REPO / "tb/models/tsmc18_io_stub.v", *rtl, HERE / "tb_chip.sv"]

def _run(case, img, env=None, tag="", qe=1, corner_name="max"):
    p = corner(corner_name); p["DELAY_MODE"] = 0; p["FLASH_INIT"] = "flash.mem"; p["FLASH_QE"] = qe
    return run(f"chip_{corner_name}" + tag, srcs(), "tb_chip", "cocotb_chip", parameters=p, includes=[PSRAM_MODEL / "rtl"],
               test_dir=HERE, env=env or {}, testcase=case,
               prepare=lambda b: display.write_memh(img, str(b / "flash.mem")))

def test_chip_spi_regs():
    _run("spi_regs", b"\xff" * 64)

@pytest.mark.parametrize("qe", [1, 0])
def test_chip_boot_render(qe):
    """qe = 0: the flash's SR2.QE is clear, so boot reads use 1-bit 0Bh."""
    img = image.cube_image()
    build = _run("boot_render", img, env=dict(FRAMES=1), tag=f"_qe{qe}", qe=qe)
    p = image.parse(img)
    want, _ = raster.Renderer().frame([(h, v) for h, v in record.parse(geom.run(p["payload"], p["ntri"], 1)[0])
                                       if h.op == record.OP_TRI])
    got = unpack_fb(build / "frame_0.mem")
    assert (got == want).all(), f"{(got != want).sum()} px differ"

def test_chip_spi_fast():
    """f_core / 8 with zero-delay pads; on silicon budget pad delays too (BRINGUP: use <= 5 MHz)."""
    _run("spi_fast", b"\xff" * 64, env=dict(SPI_HALF=80), tag="_spifast")


@pytest.mark.parametrize("corner_name", ["max", "min"])
def test_chip_stage_b_textured_corners(corner_name):
    """B3: full pad-ring + APS6404L timing models at min/max corners on a Stage B textured v2 image."""
    tex = image.make_checker_texture(8, 12)
    m_cube = image.model_bytes_uv(bake.cube(), image.cube_tri_uvs(255.0), scale=1.05,
                                  pal_base=0, gouraud=True, dither=True, shader=True)
    obj = geom.ObjEntry(
        model_base=0x1040000, ntri=len(m_cube) // 48,
        flags=geom.OBJ_FLAG_VISIBLE | geom.OBJ_FLAG_SPIN | geom.OBJ_FLAG_TEXTURED,
        pos=(0, 0, 0), scale=256, ax=geom.AX0, ay=geom.AY0, sp_ax=1, sp_ay=3, tex_base_u16=0,
    )
    img = image.build_scene_v2([obj], m_cube, textures=tex, shader=shader.TEX_4BPP_SHADE)
    build = _run("boot_render", img, env=dict(FRAMES="1"),
                 tag=f"_stageb_{corner_name}", qe=1, corner_name=corner_name)
    want = image.render_v2_frames(img, nframes=1, pads=[(0, False)])[0]
    got = unpack_fb(build / "frame_0.mem")
    assert (got == want).all(), f"{corner_name}: {(got != want).sum()} px differ"


def test_chip_rgb444_pads():
    """Pad-ring RGB444 top (chip_rgb444.sv): 12-bit palette + scanlines verified across all 12 VGA pads."""
    p = corner("max"); p["DELAY_MODE"] = 0; p["FLASH_INIT"] = "flash.mem"; p["FLASH_QE"] = 1
    rtl = [REPO / "rtl/pkg/crac_mem_pkg.sv", REPO / "rtl/pkg/crac_pkg.sv"] + sorted(
        q for q in (REPO / "rtl").rglob("*.sv") if q.parent.name != "pkg"
    )
    s = [PSRAM_MODEL / "rtl/aps6404l.v", PSRAM_MODEL / "rtl/qspi_pmod.v", REPO / "tb/models/w25q128.v",
         REPO / "tb/models/tsmc18_io_stub.v", *rtl, HERE / "tb_chip_rgb444.sv"]
    run("chip_rgb444_pads", s, "tb_chip_rgb444", "cocotb_chip", parameters=p,
        includes=[PSRAM_MODEL / "rtl"], test_dir=HERE, env={}, testcase="rgb444_pads",
        prepare=lambda b: display.write_memh(b"\xff" * 64, str(b / "flash.mem")))
