"""CSR_MIP_CTRL through crac_core: decode, reset value, readback and wiring to raster_top."""
import os
import cocotb
from cocotb.triggers import RisingEdge, Timer
from cracmodel.csr import CSR

RESET_CFG = 0b000_11_0  # en=0, max_lod=3, bias=0


async def csr_rw(dut, we, addr, wdata=0):
    await RisingEdge(dut.dut.clk_core)
    dut.csr_req.value = 1
    dut.csr_we.value = we
    dut.csr_addr.value = addr
    dut.csr_wdata.value = wdata
    await RisingEdge(dut.dut.clk_core)
    while not int(dut.csr_gnt.value):
        await RisingEdge(dut.dut.clk_core)
    dut.csr_req.value = 0
    while not int(dut.csr_rvalid.value):
        await RisingEdge(dut.dut.clk_core)
    return int(dut.csr_rdata.value)


@cocotb.test(timeout_time=5, timeout_unit="ms")
async def mip_ctrl_csr(dut):
    mip_en = int(os.environ.get("MIP_EN", "1"))
    dut.rst_n.value = 0
    dut.csr_req.value = 0
    dut.csr_we.value = 0
    dut.csr_addr.value = 0
    dut.csr_wdata.value = 0
    await Timer(200, "ns")
    dut.rst_n.value = 1
    await Timer(1, "us")

    raster = dut.dut.u_raster
    assert int(dut.dut.mip_cfg.value) == RESET_CFG
    assert int(raster.tex_lod.value) == 0
    if mip_en:
        assert await csr_rw(dut, 0, CSR["MIP_CTRL"]) == RESET_CFG
        for cfg in (0b101_01_1, 0b011_10_1, 0b000_00_0, 0x3F):
            await csr_rw(dut, 1, CSR["MIP_CTRL"], 0xFFFF_FFC0 | cfg)  # upper bits ignored
            assert await csr_rw(dut, 0, CSR["MIP_CTRL"]) == cfg
            assert int(raster.mip_cfg.value) == cfg, "mip_cfg not wired to raster_top"
    else:
        # Feature off: the register never changes and the raster LOD stays 0.
        await csr_rw(dut, 1, CSR["MIP_CTRL"], 0b101_01_1)
        await csr_rw(dut, 0, CSR["MIP_CTRL"])
        assert int(dut.dut.mip_cfg.value) == RESET_CFG
        assert int(raster.tex_lod.value) == 0
