import cocotb
from cocotb.triggers import FallingEdge, RisingEdge, Timer
from cracmodel import compute as cm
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


async def run_life(dut, out_base, mt_en):
    await csr_rw(dut, 1, CSR["COMP_GRID"], (8 << 16) | 8)
    await csr_rw(dut, 1, CSR["COMP_BASE0"], 0x1048000)
    await csr_rw(dut, 1, CSR["COMP_BASE1"], out_base)
    await csr_rw(dut, 1, CSR["PERF_CTRL"], 0x3)  # en + clear
    await csr_rw(dut, 1, CSR["COMP_CTRL"], 0x1 | (0x8 if mt_en else 0))
    for _ in range(3000):
        if int(dut.irq.value):
            break
        await Timer(5, "us")
    assert int(dut.irq.value) == 1, f"timeout mt_en={mt_en}"
    busy_c = await csr_rw(dut, 0, CSR["PERF_SHADER_BUSY"])
    stall_c = await csr_rw(dut, 0, CSR["PERF_TEX_STALL"])
    await csr_rw(dut, 1, CSR["COMP_CTRL"], 0x4)
    await csr_rw(dut, 1, CSR["IRQ_EXT_STATUS"], 0x4)
    return busy_c, stall_c


@cocotb.test(timeout_time=30, timeout_unit="ms")
async def shader_mt_1t_vs_2t_speedup(dut):
    """Compare 1-thread vs 2-thread execution of Game of Life 8x8 on compute_core."""
    dut.rst_n.value = 0
    dut.csr_req.value = 0
    dut.csr_we.value = 0
    dut.csr_addr.value = 0
    dut.csr_wdata.value = 0
    dut.dump_pulse.value = 0
    await Timer(200, "ns")
    dut.rst_n.value = 1
    while not int(dut.mem_ready.value):
        await Timer(1, "us")

    await csr_rw(dut, 1, CSR["IRQ_EXT_EN"], 0x4)
    await csr_rw(dut, 1, CSR["COMP_PIDX"], 0)
    for ins in cm.build_life_kernel():
        await csr_rw(dut, 1, CSR["COMP_PDATA"], ins)

    c1, s1 = await run_life(dut, 0x1049000, mt_en=False)
    c2, s2 = await run_life(dut, 0x104A000, mt_en=True)
    speedup = c1 / max(1, c2)
    dut._log.info(
        f"Life 8x8 MT [sim]: 1T={c1} cyc (stall {100.0*s1/c1:.1f}%), "
        f"2T={c2} cyc (stall {100.0*s2/c2:.1f}%), speedup={speedup:.3f}x"
    )
    assert c2 < c1, f"expected 2T ({c2}) faster than 1T ({c1})"
    assert speedup >= 1.15, f"expected >= 1.15x speedup, got {speedup:.3f}x"

    await FallingEdge(dut.clk_core)
    dut.dump_pulse.value = 1
    await RisingEdge(dut.clk_core)
    await FallingEdge(dut.clk_core)
    dut.dump_pulse.value = 0
    await Timer(100, "ns")
