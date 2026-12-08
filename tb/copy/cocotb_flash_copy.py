import cocotb
from cocotb.triggers import FallingEdge, RisingEdge, Timer
from cracmodel.csr import CSR


async def host_rw(dut, we, addr, wdata=0):
    await FallingEdge(dut.clk_core)
    dut.host_req.value = 1
    dut.host_we.value = we
    dut.host_addr.value = addr
    dut.host_wdata.value = wdata & 0xFFFFFFFF
    await Timer(1, "ns")
    while not int(dut.host_gnt.value):
        await FallingEdge(dut.clk_core)
        await Timer(1, "ns")
    await RisingEdge(dut.clk_core)
    await FallingEdge(dut.clk_core)
    dut.host_req.value = 0
    while not int(dut.host_rvalid.value):
        await FallingEdge(dut.clk_core)
    return int(dut.host_rdata.value)


async def reset_and_wait_mem(dut):
    dut.rst_n.value = 0
    dut.host_req.value = 0
    dut.host_we.value = 0
    dut.host_addr.value = 0
    dut.host_wdata.value = 0
    dut.dump_pulse.value = 0
    await Timer(200, "ns")
    dut.rst_n.value = 1
    while not int(dut.mem_ready.value):
        await Timer(2, "us")


async def wait_dma_irq(dut, max_us=20000):
    steps = max_us // 5
    for _ in range(steps):
        if int(dut.irq.value):
            return
        await Timer(5, "us")
    raise AssertionError("Timed out waiting for copy_engine IRQ")


async def dump_mem(dut):
    await FallingEdge(dut.clk_core)
    dut.dump_pulse.value = 1
    await RisingEdge(dut.clk_core)
    await FallingEdge(dut.clk_core)
    dut.dump_pulse.value = 0
    await Timer(100, "ns")


@cocotb.test(timeout_time=40, timeout_unit="ms")
async def flash_copy_quad_full(dut):
    """Test pre-boot gating, quad FLASH_COPY (0B, err, 16B, 13B, 137B page-cross, 512B RAM B) + scanout."""
    await reset_and_wait_mem(dut)

    # 1. Queue a 32-byte FLASH_COPY *while boot_fsm is still running* (boot_done == 0)
    assert int(dut.boot_done.value) == 0, "expected boot_fsm still running after mem_ready"
    await host_rw(dut, 1, CSR["IRQ_EXT_EN"], 0x2)  # enable copy_done IRQ (bit 1)
    await host_rw(dut, 1, CSR["COPY_SRC"], 0x001000)
    await host_rw(dut, 1, CSR["COPY_DST"], 0x1051000)
    await host_rw(dut, 1, CSR["COPY_LEN"], 32)
    await host_rw(dut, 1, CSR["COPY_CTRL"], 0x21)  # go=1 | flash_mode=1

    await Timer(200, "ns")
    assert int(dut.boot_done.value) == 0, "boot should still be in progress"
    assert int(dut.fcopy_req_obs.value) == 1, "copy_engine should assert fcopy_req"
    assert int(dut.fcopy_ack_obs.value) == 0, "boot_fsm must hold fcopy_ack=0 before boot_done!"
    ctrl = await host_rw(dut, 0, CSR["COPY_CTRL"])
    assert (ctrl & 0x3C) == 0x24, f"expected busy=1 flash_mode=1, got {ctrl:#x}"

    # Wait for boot_fsm to finish AND queued FLASH_COPY to complete automatically
    while not int(dut.boot_done.value):
        await Timer(5, "us")
    await wait_dma_irq(dut, max_us=10000)
    assert int(dut.fcopy_req_obs.value) == 0
    assert (await host_rw(dut, 0, CSR["BOOT_STATUS"])) == 0x01
    assert (await host_rw(dut, 0, CSR["COPY_CTRL"]) & 0x1C) == 0x08  # !busy, done=1, err=0
    assert (await host_rw(dut, 0, CSR["IRQ_EXT_STATUS"]) & 0x2) == 0x2
    await host_rw(dut, 1, CSR["COPY_CTRL"], 0x8)
    await host_rw(dut, 1, CSR["IRQ_EXT_STATUS"], 0x2)

    # Keep VGA scanout active (scan_en=1, run=0) so P0 continuously pulls FB0 during all DMA tests
    await host_rw(dut, 1, CSR["CTRL"], 1 << 2)

    # 2. Zero-length FLASH_COPY -> immediate done, no error
    await host_rw(dut, 1, CSR["COPY_SRC"], 0x001000)
    await host_rw(dut, 1, CSR["COPY_DST"], 0x1050000)
    await host_rw(dut, 1, CSR["COPY_LEN"], 0)
    await host_rw(dut, 1, CSR["COPY_CTRL"], 0x21)
    await wait_dma_irq(dut, max_us=100)
    assert (await host_rw(dut, 0, CSR["COPY_CTRL"]) & 0x1C) == 0x08
    await host_rw(dut, 1, CSR["COPY_CTRL"], 0x8)
    await host_rw(dut, 1, CSR["IRQ_EXT_STATUS"], 0x2)

    # 3. Illegal destination in flash space (dst[24]==0) -> immediate err=1, done=1, 0 flash protocol errors
    await host_rw(dut, 1, CSR["COPY_SRC"], 0x001000)
    await host_rw(dut, 1, CSR["COPY_DST"], 0x0005000)
    await host_rw(dut, 1, CSR["COPY_LEN"], 16)
    await host_rw(dut, 1, CSR["COPY_CTRL"], 0x21)
    await wait_dma_irq(dut, max_us=100)
    assert (await host_rw(dut, 0, CSR["COPY_CTRL"]) & 0x1C) == 0x18  # !busy, done=1, err=1
    await host_rw(dut, 1, CSR["COPY_CTRL"], 0x18)  # W1C done + err
    await host_rw(dut, 1, CSR["IRQ_EXT_STATUS"], 0x2)
    assert (await host_rw(dut, 0, CSR["COPY_CTRL"]) & 0x18) == 0x00

    # 4. Aligned single-burst (16 B) via explicit flash_mode=1: flash 0x1000 -> RAM A 0x1050000
    await host_rw(dut, 1, CSR["COPY_SRC"], 0x001000)
    await host_rw(dut, 1, CSR["COPY_DST"], 0x1050000)
    await host_rw(dut, 1, CSR["COPY_LEN"], 16)
    await host_rw(dut, 1, CSR["COPY_CTRL"], 0x21)
    await wait_dma_irq(dut, max_us=5000)
    assert (await host_rw(dut, 0, CSR["COPY_CTRL"]) & 0x1C) == 0x08
    await host_rw(dut, 1, CSR["COPY_CTRL"], 0x8)
    await host_rw(dut, 1, CSR["IRQ_EXT_STATUS"], 0x2)

    # 5. Unaligned partial burst (13 B): flash 0x1013 -> RAM A 0x1050105
    await host_rw(dut, 1, CSR["COPY_SRC"], 0x001013)
    await host_rw(dut, 1, CSR["COPY_DST"], 0x1050105)
    await host_rw(dut, 1, CSR["COPY_LEN"], 13)
    await host_rw(dut, 1, CSR["COPY_CTRL"], 0x21)
    await wait_dma_irq(dut, max_us=5000)
    assert (await host_rw(dut, 0, CSR["COPY_CTRL"]) & 0x1C) == 0x08
    await host_rw(dut, 1, CSR["COPY_CTRL"], 0x8)
    await host_rw(dut, 1, CSR["IRQ_EXT_STATUS"], 0x2)

    # 6. Multi-burst unaligned (137 B) via unified address (COPY_CTRL=0x01, src[24]=0),
    # crossing 16 B flash chunks AND 1 KiB PSRAM page boundary (0x503E0..0x50468)
    await host_rw(dut, 1, CSR["COPY_SRC"], 0x002003)
    await host_rw(dut, 1, CSR["COPY_DST"], 0x10503E0)
    await host_rw(dut, 1, CSR["COPY_LEN"], 137)
    await host_rw(dut, 1, CSR["COPY_CTRL"], 0x01)
    await wait_dma_irq(dut, max_us=10000)
    assert (await host_rw(dut, 0, CSR["COPY_CTRL"]) & 0x1C) == 0x08
    await host_rw(dut, 1, CSR["COPY_CTRL"], 0x8)
    await host_rw(dut, 1, CSR["IRQ_EXT_STATUS"], 0x2)

    # 7. Multi-burst 512 B from flash 0x3000 -> RAM B 0x1801000 under active VGA scanout
    await host_rw(dut, 1, CSR["COPY_SRC"], 0x003000)
    await host_rw(dut, 1, CSR["COPY_DST"], 0x1801000)
    await host_rw(dut, 1, CSR["COPY_LEN"], 512)
    await host_rw(dut, 1, CSR["COPY_CTRL"], 0x21)
    await wait_dma_irq(dut, max_us=20000)
    assert (await host_rw(dut, 0, CSR["COPY_CTRL"]) & 0x1C) == 0x08
    await host_rw(dut, 1, CSR["COPY_CTRL"], 0x8)
    await host_rw(dut, 1, CSR["IRQ_EXT_STATUS"], 0x2)

    # Check zero protocol errors and zero VGA scanout underruns
    assert int(dut.dbg_underrun.value) == 0, "VGA scanout underrun during quad FLASH_COPY!"
    assert await host_rw(dut, 0, CSR["UNDERRUN_COUNT"]) == 0
    assert int(dut.flash_errs.value) == 0, f"w25q128 errors: {int(dut.flash_errs.value)}"
    assert int(dut.ram_a_errs.value) == 0, f"RAM A errors: {int(dut.ram_a_errs.value)}"
    assert int(dut.ram_b_errs.value) == 0, f"RAM B errors: {int(dut.ram_b_errs.value)}"
    assert int(dut.fcopy_req_obs.value) == 0
    assert int(dut.fcopy_ack_obs.value) == 0

    await dump_mem(dut)


@cocotb.test(timeout_time=40, timeout_unit="ms")
async def flash_copy_1bit_spi(dut):
    """Test 1-bit SPI flash (0Bh, QE=0) multi-burst FLASH_COPY with active VGA scanout (0 underruns)."""
    await reset_and_wait_mem(dut)
    while not int(dut.boot_done.value):
        await Timer(5, "us")
    assert (await host_rw(dut, 0, CSR["BOOT_STATUS"])) == 0x01

    # Active VGA scanout + DMA IRQ
    await host_rw(dut, 1, CSR["CTRL"], 1 << 2)
    await host_rw(dut, 1, CSR["IRQ_EXT_EN"], 0x2)

    # Unaligned 75 B copy in 1-bit SPI mode (uses 4 B chunks so scanout never underruns)
    await host_rw(dut, 1, CSR["COPY_SRC"], 0x001005)
    await host_rw(dut, 1, CSR["COPY_DST"], 0x1050000)
    await host_rw(dut, 1, CSR["COPY_LEN"], 75)
    await host_rw(dut, 1, CSR["COPY_CTRL"], 0x21)

    await wait_dma_irq(dut, max_us=15000)
    assert (await host_rw(dut, 0, CSR["COPY_CTRL"]) & 0x1C) == 0x08
    assert int(dut.dbg_underrun.value) == 0, "VGA scanout underrun during 1-bit SPI FLASH_COPY!"
    assert await host_rw(dut, 0, CSR["UNDERRUN_COUNT"]) == 0
    assert int(dut.flash_errs.value) == 0, f"w25q128 errors: {int(dut.flash_errs.value)}"
    assert int(dut.ram_a_errs.value) == 0, f"RAM A errors: {int(dut.ram_a_errs.value)}"
    assert int(dut.ram_b_errs.value) == 0, f"RAM B errors: {int(dut.ram_b_errs.value)}"

    await dump_mem(dut)


@cocotb.test(timeout_time=20, timeout_unit="ms")
async def boot_copy_en_0_compat(dut):
    """Verify COPY_EN=0 keeps boot_fsm bit-identical and COPY CSRs inert."""
    await reset_and_wait_mem(dut)
    while not int(dut.boot_done.value):
        await Timer(5, "us")

    assert (await host_rw(dut, 0, CSR["BOOT_STATUS"])) == 0x01
    assert int(dut.fcopy_req_obs.value) == 0
    assert int(dut.fcopy_ack_obs.value) == 0

    # Writing COPY CSRs when COPY_EN=0 must be ignored (forwarded to ext_rdata=0)
    await host_rw(dut, 1, CSR["COPY_SRC"], 0x001000)
    await host_rw(dut, 1, CSR["COPY_DST"], 0x1050000)
    await host_rw(dut, 1, CSR["COPY_LEN"], 32)
    await host_rw(dut, 1, CSR["COPY_CTRL"], 0x21)
    await Timer(5, "us")
    assert (await host_rw(dut, 0, CSR["COPY_CTRL"])) == 0
    assert int(dut.fcopy_req_obs.value) == 0
    assert int(dut.fcopy_ack_obs.value) == 0
    assert int(dut.flash_errs.value) == 0
    assert int(dut.ram_a_errs.value) == 0
    assert int(dut.ram_b_errs.value) == 0

    await dump_mem(dut)


@cocotb.test(timeout_time=20, timeout_unit="ms")
async def flash_copy_stage_d_profile(dut):
    """Verify Stage D profile (STAGE=4, COPY_EN=0) enables boot_fsm flash hand-off for FLASH_COPY."""
    await reset_and_wait_mem(dut)
    while not int(dut.boot_done.value):
        await Timer(5, "us")
    assert (await host_rw(dut, 0, CSR["BOOT_STATUS"])) == 0x01

    await host_rw(dut, 1, CSR["IRQ_EXT_EN"], 0x2)
    await host_rw(dut, 1, CSR["COPY_SRC"], 0x001000)
    await host_rw(dut, 1, CSR["COPY_DST"], 0x1050000)
    await host_rw(dut, 1, CSR["COPY_LEN"], 16)
    await host_rw(dut, 1, CSR["COPY_CTRL"], 0x21)

    await wait_dma_irq(dut, max_us=5000)
    assert (await host_rw(dut, 0, CSR["COPY_CTRL"]) & 0x1C) == 0x08
    await host_rw(dut, 1, CSR["COPY_CTRL"], 0x8)
    await host_rw(dut, 1, CSR["IRQ_EXT_STATUS"], 0x2)

    assert int(dut.flash_errs.value) == 0, f"w25q128 errors: {int(dut.flash_errs.value)}"
    assert int(dut.ram_a_errs.value) == 0, f"RAM A errors: {int(dut.ram_a_errs.value)}"
    assert int(dut.ram_b_errs.value) == 0, f"RAM B errors: {int(dut.ram_b_errs.value)}"
    assert int(dut.dbg_underrun.value) == 0, "VGA scanout underrun during Stage D FLASH_COPY!"

    await dump_mem(dut)
