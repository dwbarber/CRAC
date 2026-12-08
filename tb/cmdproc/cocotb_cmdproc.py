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


@cocotb.test(timeout_time=30, timeout_unit="ms")
async def cmdproc_render_and_fence_irq(dut):
    """Execute ring-buffer command list (SET_REG, PUSH_WORDS, SWAP, WAIT_IDLE, FENCE) + wraparound."""
    dut.rst_n.value = 0
    dut.csr_req.value = 0
    dut.csr_we.value = 0
    dut.csr_addr.value = 0
    dut.csr_wdata.value = 0
    await Timer(200, "ns")
    dut.rst_n.value = 1
    while not int(dut.mem_ready.value):
        await Timer(1, "us")

    # Reset default ring base sits in the free RAM A gap above the object tables,
    # clear of Z_DEFAULT (0x102_0000..0x103_DFFF) and TABLE0/1 (0x103_E000..0x103_E3FF).
    rb_reset = await csr_rw(dut, 0, CSR["CP_RB_BASE"])
    assert rb_reset == 0x103F000, f"CP_RB_BASE reset {rb_reset:#x}"

    # Configure 128-byte ring (size_log2=7) at the default base to exercise wraparound
    wptr1 = int(os.environ["WPTR1"])
    wptr2 = int(os.environ["WPTR2"])
    await csr_rw(dut, 1, CSR["CP_RB_BASE"], 0x103F000)
    await csr_rw(dut, 1, CSR["CP_RB_SIZE"], 7)           # 128 bytes
    await csr_rw(dut, 1, CSR["IRQ_EXT_EN"], 0x1)         # enable fence IRQ
    await csr_rw(dut, 1, CSR["CP_CTRL"], 0x3)            # en=1 + rst_ptrs
    await csr_rw(dut, 1, CSR["CP_RB_WPTR"], wptr1)

    # Wait for fence IRQ pin to assert
    for _ in range(1000):
        if int(dut.irq.value):
            break
        await Timer(20, "us")
    assert int(dut.irq.value) == 1, "expected fence IRQ to assert"
    assert await csr_rw(dut, 0, CSR["IRQ_EXT_STATUS"]) == 0x1
    assert await csr_rw(dut, 0, CSR["CP_FENCE"]) == 0xCAFEBABE
    assert await csr_rw(dut, 0, CSR["CP_RB_RPTR"]) == wptr1

    # W1C clears fence IRQ
    await csr_rw(dut, 1, CSR["IRQ_EXT_STATUS"], 0x1)
    assert int(dut.irq.value) == 0

    # Write second batch via Port 3 across the 128-byte ring wrap boundary
    b2_words = [int(h, 16) for h in os.environ["B2_WORDS"].split(",")]
    rb_base = 0x103F000
    pos = wptr1
    for w in b2_words:
        off = pos & 127
        await csr_rw(dut, 1, CSR["PORT3_ADDR"], rb_base + off)
        await csr_rw(dut, 1, CSR["PORT3_WDATA"], w)
        pos += 4
    await csr_rw(dut, 1, CSR["PORT3_CTRL"], 1)  # flush port 3 write buffer
    while (await csr_rw(dut, 0, CSR["PORT3_CTRL"]) >> 1) & 1:
        await Timer(1, "us")

    # Bump WPTR to execute wrapped second batch
    await csr_rw(dut, 1, CSR["CP_RB_WPTR"], wptr2)
    for _ in range(500):
        if int(dut.irq.value):
            break
        await Timer(10, "us")
    assert int(dut.irq.value) == 1, "expected second wrapped fence IRQ"
    assert await csr_rw(dut, 0, CSR["CP_FENCE"]) == 0xDEADBEEF
    assert await csr_rw(dut, 0, CSR["CP_RB_RPTR"]) == wptr2
    assert (await csr_rw(dut, 0, CSR["CP_CTRL"]) >> 3) & 1 == 0  # err == 0
