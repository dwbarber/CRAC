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


@cocotb.test(timeout_time=40, timeout_unit="ms")
async def copy_fill_and_scanout_stress(dut):
    """Test FILL + 4 KiB COPY under active VGA scanout: bit-exact data, IRQ, and 0 underruns."""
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

    # Enable VGA scanout (CTRL.scan_en = bit 2) so P0 actively contends with DMA on PSRAM!
    await csr_rw(dut, 1, CSR["CTRL"], 1 << 2)
    await csr_rw(dut, 1, CSR["IRQ_EXT_EN"], 0x2)  # enable copy_done IRQ (bit 1)

    # 1. FILL 137 bytes at 0x1044000 with repeating pattern 0xDEADBEEF
    await csr_rw(dut, 1, CSR["COPY_SRC"], 0xDEADBEEF)
    await csr_rw(dut, 1, CSR["COPY_DST"], 0x1044000)
    await csr_rw(dut, 1, CSR["COPY_LEN"], 137)
    await csr_rw(dut, 1, CSR["COPY_CTRL"], 0x3)  # go=1 | fill_mode=1

    for _ in range(500):
        if int(dut.irq.value):
            break
        await Timer(5, "us")
    assert int(dut.irq.value) == 1, "expected FILL done IRQ"
    assert (await csr_rw(dut, 0, CSR["IRQ_EXT_STATUS"]) & 0x2) == 0x2
    assert (await csr_rw(dut, 0, CSR["COPY_CTRL"]) & 0xC) == 0x8  # !busy, done=1
    await csr_rw(dut, 1, CSR["COPY_CTRL"], 0x8)       # W1C done
    await csr_rw(dut, 1, CSR["IRQ_EXT_STATUS"], 0x2)  # W1C IRQ

    # 2. COPY 4096 bytes (128 x 32B bursts) from 0x1040000 -> 0x1042000 while VGA scanout runs!
    await csr_rw(dut, 1, CSR["COPY_SRC"], 0x1040000)
    await csr_rw(dut, 1, CSR["COPY_DST"], 0x1042000)
    await csr_rw(dut, 1, CSR["COPY_LEN"], 4096)
    await csr_rw(dut, 1, CSR["COPY_CTRL"], 0x1)  # go=1 | fill_mode=0

    for _ in range(3000):
        if int(dut.irq.value):
            break
        await Timer(10, "us")
    assert int(dut.irq.value) == 1, "expected 4 KiB COPY done IRQ"
    assert int(dut.dbg_underrun.value) == 0, "VGA scanout underrun under full DMA load!"
    assert await csr_rw(dut, 0, CSR["UNDERRUN_COUNT"]) == 0

    # Dump destination memory slices for bit-exact verification
    await FallingEdge(dut.clk_core)
    dut.dump_pulse.value = 1
    await RisingEdge(dut.clk_core)
    await FallingEdge(dut.clk_core)
    dut.dump_pulse.value = 0
    await Timer(100, "ns")
