import os
import cocotb
from cocotb.triggers import Timer, RisingEdge

async def wr(dut, idx, val):
    await RisingEdge(dut.clk)
    dut.reg_wr.value = 1; dut.reg_idx.value = idx; dut.reg_wdata.value = val
    await RisingEdge(dut.clk)
    dut.reg_wr.value = 0

@cocotb.test(timeout_time=200, timeout_unit="ms")
async def frames(dut):
    dut.en.value = 0; dut.reg_wr.value = 0; dut.reg_idx.value = 0; dut.reg_wdata.value = 0; dut.sa.value = 0
    dut.rst_n.value = 0
    await Timer(100, "ns"); dut.rst_n.value = 1
    for k, v in (x.split("=") for x in os.environ["REGS"].split(",") if x):
        await wr(dut, int(k), int(v, 0))
    dut.en.value = 1
    n = int(os.environ["NFRAMES"])
    while int(dut.nframes.value) < n:
        await Timer(5, "us")
    dut.en.value = 0

@cocotb.test()
async def sin_table(dut):
    import sys
    from cracmodel import geom
    for a in range(256):
        dut.sa.value = a
        await Timer(1, "ns")
        assert dut.ss.value.signed_integer == geom.sin8(a), a
