import os
import cocotb
from cocotb.triggers import FallingEdge, RisingEdge, Timer
from cracmodel.csr import CSR


async def csr_rw(dut, we, addr, wdata=0):
    await FallingEdge(dut.clk_core)
    dut.csr_req.value = 1
    dut.csr_we.value = we
    dut.csr_addr.value = addr
    dut.csr_wdata.value = wdata & 0xFFFFFFFF
    await Timer(1, "ns")
    while not int(dut.csr_gnt.value):
        await FallingEdge(dut.clk_core)
        await Timer(1, "ns")
    await RisingEdge(dut.clk_core)
    await FallingEdge(dut.clk_core)
    dut.csr_req.value = 0
    while not int(dut.csr_rvalid.value):
        await FallingEdge(dut.clk_core)
    return int(dut.csr_rdata.value)


@cocotb.test(timeout_time=60, timeout_unit="ms")
async def pong_frame_via_ring_buffer(dut):
    dut.rst_n.value = 0
    dut.csr_req.value = 0
    dut.csr_we.value = 0
    dut.csr_addr.value = 0
    dut.csr_wdata.value = 0
    await Timer(200, "ns")
    dut.rst_n.value = 1
    while not int(dut.mem_ready.value):
        await Timer(1, "us")

    wptr = int(os.environ["WPTR"])
    fence = int(os.environ["FENCE"])
    await csr_rw(dut, 1, CSR["CP_RB_BASE"], 0x103F000)
    await csr_rw(dut, 1, CSR["CP_RB_SIZE"], 12)       # 4 KiB ring
    await csr_rw(dut, 1, CSR["IRQ_EXT_EN"], 0x1)
    await csr_rw(dut, 1, CSR["CP_CTRL"], 0x3)
    await csr_rw(dut, 1, CSR["CP_RB_WPTR"], wptr)

    for _ in range(2500):
        if int(dut.irq.value):
            break
        await Timer(20, "us")
    assert int(dut.irq.value) == 1, "expected Pong frame fence IRQ"
    assert await csr_rw(dut, 0, CSR["CP_FENCE"]) == fence
    assert await csr_rw(dut, 0, CSR["CP_RB_RPTR"]) == wptr
    assert (await csr_rw(dut, 0, CSR["CP_CTRL"]) >> 3) & 1 == 0
