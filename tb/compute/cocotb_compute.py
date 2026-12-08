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


async def load_prog(dut, prog):
    await csr_rw(dut, 1, CSR["COMP_PIDX"], 0)
    for ins in prog:
        await csr_rw(dut, 1, CSR["COMP_PDATA"], ins)


@cocotb.test(timeout_time=50, timeout_unit="ms")
async def compute_mandelbrot_and_life(dut):
    """Run Mandelbrot (32x24) and Game of Life (8x8) on compute_core, plus measure LSU stall ratio."""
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

    await csr_rw(dut, 1, CSR["IRQ_EXT_EN"], 0x4)  # enable compute done IRQ (bit 2)

    # 1. Mandelbrot 32x24 -> 0x1040000 (768 bytes)
    w, h = 32, 24
    x0 = (-2 * 4096) & 0xFFFF
    y0 = (-int(1.2 * 4096)) & 0xFFFF
    dx = (3 * 4096) // w
    dy = (int(2.4 * 4096)) // h
    await load_prog(dut, cm.build_mandelbrot_kernel())
    await csr_rw(dut, 1, CSR["COMP_GRID"], (h << 16) | w)
    await csr_rw(dut, 1, CSR["COMP_BASE0"], 0x1040000)
    await csr_rw(dut, 1, CSR["COMP_BASE1"], 0x1040000)
    await csr_rw(dut, 1, CSR["COMP_ARG01"], (y0 << 16) | x0)
    await csr_rw(dut, 1, CSR["COMP_ARG23"], (dy << 16) | dx)
    await csr_rw(dut, 1, CSR["COMP_CTRL"], 0x1)  # go

    for _ in range(3000):
        if int(dut.irq.value):
            break
        await Timer(10, "us")
    assert int(dut.irq.value) == 1, "expected Mandelbrot compute done IRQ"
    await csr_rw(dut, 1, CSR["COMP_CTRL"], 0x4)       # W1C done
    await csr_rw(dut, 1, CSR["IRQ_EXT_STATUS"], 0x4)  # W1C IRQ

    # 2. Conway's Game of Life 8x8: BASE0=0x1048000 -> BASE1=0x1049000 (with perf counters on!)
    await load_prog(dut, cm.build_life_kernel())
    await csr_rw(dut, 1, CSR["COMP_GRID"], (8 << 16) | 8)
    await csr_rw(dut, 1, CSR["COMP_BASE0"], 0x1048000)
    await csr_rw(dut, 1, CSR["COMP_BASE1"], 0x1049000)
    await csr_rw(dut, 1, CSR["COMP_ARG01"], 0)
    await csr_rw(dut, 1, CSR["COMP_ARG23"], 0)
    await csr_rw(dut, 1, CSR["PERF_CTRL"], 0x3)  # en=1 + clear
    await csr_rw(dut, 1, CSR["COMP_CTRL"], 0x1)  # go

    for _ in range(3000):
        if int(dut.irq.value):
            break
        await Timer(10, "us")
    assert int(dut.irq.value) == 1, "expected Life compute done IRQ"
    stall = await csr_rw(dut, 0, CSR["PERF_TEX_STALL"])
    busy_c = await csr_rw(dut, 0, CSR["PERF_SHADER_BUSY"])
    dut._log.info(f"Life 8x8 perf [sim]: comp_busy={busy_c} cyc, lsu_stall={stall} cyc ({100.0*stall/max(1,busy_c):.1f}%)")
    assert busy_c > 0 and stall > 0

    await FallingEdge(dut.clk_core)
    dut.dump_pulse.value = 1
    await RisingEdge(dut.clk_core)
    await FallingEdge(dut.clk_core)
    dut.dump_pulse.value = 0
    await Timer(100, "ns")
