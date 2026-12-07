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


async def run_mac(dut, w_addr, x_addr, y_addr, rows, cols, accum=False, stride=0):
    await csr_rw(dut, 1, CSR["MAC_WBASE"], w_addr)
    await csr_rw(dut, 1, CSR["MAC_XBASE"], x_addr)
    await csr_rw(dut, 1, CSR["MAC_YBASE"], y_addr)
    await csr_rw(dut, 1, CSR["MAC_DIMS"], (cols << 16) | rows)
    await csr_rw(dut, 1, CSR["MAC_STRIDE"], stride)
    await csr_rw(dut, 1, CSR["MAC_CTRL"], 0x1 | (0x2 if accum else 0))
    for _ in range(3000):
        if int(dut.irq.value):
            break
        await Timer(5, "us")
    assert int(dut.irq.value) == 1, "expected MAC done IRQ"
    assert (await csr_rw(dut, 0, CSR["IRQ_EXT_STATUS"]) & 0x8) == 0x8
    await csr_rw(dut, 1, CSR["MAC_CTRL"], 0x8)        # W1C done
    await csr_rw(dut, 1, CSR["IRQ_EXT_STATUS"], 0x8)  # W1C IRQ


@cocotb.test(timeout_time=30, timeout_unit="ms")
async def tensor_mac_direct_and_chunked(dut):
    """Run 16x64 direct matvec and 8x172 3-chunk accumulate matvec on tensor_mac RTL."""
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

    await csr_rw(dut, 1, CSR["IRQ_EXT_EN"], 0x8)  # enable MAC done IRQ (bit 3)

    # cols above VEC_BYTES are clamped on write (no x_buf overrun / 256 B read)
    for cols_w, cols_r in ((128, 64), (65, 64), (64, 64), (44, 44)):
        await csr_rw(dut, 1, CSR["MAC_DIMS"], (cols_w << 16) | 3)
        dims = await csr_rw(dut, 0, CSR["MAC_DIMS"])
        assert dims == (cols_r << 16) | 3, f"MAC_DIMS cols={cols_w} read {dims:#x}"

    # Layout at 0x1040000:
    #   +0x0000: W1 (16 x 64 = 1024 B)
    #   +0x0400: x1 (64 B)
    #   +0x0500: W2 (8 x 172 = 1376 B)
    #   +0x0B00: x2 (172 B)
    base = 0x1040000
    # 1. Direct 16x64 -> 0x1042000
    await run_mac(dut, base + 0x0000, base + 0x0400, 0x1042000, rows=16, cols=64, accum=False, stride=64)

    # 2. Chunked 8x172 (w2 shape: 64 + 64 + 44 with accumulate=0,1,1 and stride=172) -> 0x1042100
    await run_mac(dut, base + 0x0500 + 0,   base + 0x0B00 + 0,   0x1042100, rows=8, cols=64, accum=False, stride=172)
    await run_mac(dut, base + 0x0500 + 64,  base + 0x0B00 + 64,  0x1042100, rows=8, cols=64, accum=True,  stride=172)
    await run_mac(dut, base + 0x0500 + 128, base + 0x0B00 + 128, 0x1042100, rows=8, cols=44, accum=True,  stride=172)

    await FallingEdge(dut.clk_core)
    dut.dump_pulse.value = 1
    await RisingEdge(dut.clk_core)
    await FallingEdge(dut.clk_core)
    dut.dump_pulse.value = 0
    await Timer(100, "ns")
