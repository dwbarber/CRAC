import os
import cocotb
from cocotb.triggers import Timer, RisingEdge

@cocotb.test(timeout_time=2000, timeout_unit="ms")
async def frames(dut):
    n = int(os.environ["NFRAMES"])
    dut.rst_n.value = 0
    await Timer(100, "ns")
    dut.rst_n.value = 1
    while int(dut.nframe.value) < n:
        await Timer(20, "us")
