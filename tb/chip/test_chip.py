"""Pad-ring top (rtl/chip/chip.sv) on the APS6404L timing models + W25Q128: SPI host port,
gamepad through the pad cells, and power-up -> boot -> geometry -> raster bit-exact."""
from pathlib import Path
import pytest
from common.run import run, corner, REPO, PSRAM_MODEL
from common.tb_unpack import unpack_fb
from cracmodel import display, geom, image, raster, record

HERE = Path(__file__).parent

def srcs():
    rtl = [REPO / "rtl/pkg/crac_mem_pkg.sv", REPO / "rtl/pkg/crac_pkg.sv"] + sorted(p for p in (REPO / "rtl").rglob("*.sv") if p.parent.name != "pkg")
    return [PSRAM_MODEL / "rtl/aps6404l.v", PSRAM_MODEL / "rtl/qspi_pmod.v", REPO / "tb/models/w25q128.v",
            REPO / "tb/models/tsmc18_io_stub.v", *rtl, HERE / "tb_chip.sv"]

def _run(case, img, env=None, tag="", qe=1):
    p = corner("max"); p["DELAY_MODE"] = 0; p["FLASH_INIT"] = "flash.mem"; p["FLASH_QE"] = qe
    return run("chip_max" + tag, srcs(), "tb_chip", "cocotb_chip", parameters=p, includes=[PSRAM_MODEL / "rtl"],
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
    """f_core / 8 with zero-delay pads; on silicon budget pad delays too (use <= 5 MHz)."""
    _run("spi_fast", b"\xff" * 64, env=dict(SPI_HALF=80), tag="_spifast")
