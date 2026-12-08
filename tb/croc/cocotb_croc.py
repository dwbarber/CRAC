import random
import cocotb
from cocotb.triggers import FallingEdge, RisingEdge, Timer


async def obi_txn(dut, we, addr, wdata=0, be=0xF, aid=0):
    await FallingEdge(dut.clk_cpu)
    dut.obi_req.value = 1
    dut.obi_we.value = we
    dut.obi_be.value = be
    dut.obi_addr.value = addr & 0xFFFFFFFF
    dut.obi_wdata.value = wdata & 0xFFFFFFFF
    dut.obi_aid.value = aid & 0xF
    await Timer(1, "ns")
    while not int(dut.obi_gnt.value):
        await FallingEdge(dut.clk_cpu)
        await Timer(1, "ns")
    await RisingEdge(dut.clk_cpu)
    await FallingEdge(dut.clk_cpu)
    dut.obi_req.value = 0
    while not int(dut.obi_rvalid.value):
        await FallingEdge(dut.clk_cpu)
    return int(dut.obi_rdata.value), int(dut.obi_rid.value), int(dut.obi_err.value)


async def spi_txn(dut, we, addr, wdata=0):
    await FallingEdge(dut.clk_core)
    dut.spi_req.value = 1
    dut.spi_we.value = we
    dut.spi_addr.value = addr & 0xFFF
    dut.spi_wdata.value = wdata & 0xFFFFFFFF
    await Timer(1, "ns")
    while not int(dut.spi_gnt.value):
        await FallingEdge(dut.clk_core)
        await Timer(1, "ns")
    await RisingEdge(dut.clk_core)
    await FallingEdge(dut.clk_core)
    dut.spi_req.value = 0
    while not int(dut.spi_rvalid.value):
        await FallingEdge(dut.clk_core)
    return int(dut.spi_rdata.value)


@cocotb.test(timeout_time=5, timeout_unit="ms")
async def bridge_cdc_contention_and_strap(dut):
    """Test OBI->CSR async CDC, error handling, concurrent SPI contention, IRQ sync, and strap."""
    dut.rst_n.value = 0
    dut.croc_rst_strap.value = 0
    dut.obi_req.value = 0
    dut.obi_we.value = 0
    dut.obi_be.value = 0xF
    dut.obi_addr.value = 0
    dut.obi_wdata.value = 0
    dut.obi_aid.value = 0
    dut.spi_req.value = 0
    dut.spi_we.value = 0
    dut.spi_addr.value = 0
    dut.spi_wdata.value = 0
    dut.gpu_irq_in.value = 0
    await Timer(200, "ns")
    dut.rst_n.value = 1
    await Timer(200, "ns")

    # 1. Error responses: out-of-window & non-word write
    _, rid, err = await obi_txn(dut, 0, 0x2000_2000, aid=0xA)
    assert err == 1 and rid == 0xA, "expected err=1 for out-of-window read"
    _, rid, err = await obi_txn(dut, 1, 0x2000_1010, wdata=0x1234, be=0x3, aid=0x5)
    assert err == 1 and rid == 0x5, "expected err=1 for halfword write"

    # 2. Concurrent randomized OBI (regs 0..31) & SPI (regs 32..63) traffic across async clocks
    rng = random.Random(2026)
    obi_exp = {}
    spi_exp = {}

    async def obi_worker():
        for i in range(40):
            idx = rng.randint(0, 31)
            val = rng.getrandbits(32)
            aid = i & 0xF
            _, rid, err = await obi_txn(dut, 1, 0x2000_1000 + idx * 4, val, 0xF, aid)
            assert err == 0 and rid == aid
            obi_exp[idx] = val
            got, rid, err = await obi_txn(dut, 0, 0x2000_1000 + idx * 4, 0, 0xF, (aid ^ 7) & 0xF)
            assert err == 0 and rid == ((aid ^ 7) & 0xF) and got == val, f"OBI mismatch @{idx}: {got:#x} != {val:#x}"

    async def spi_worker():
        for _ in range(50):
            idx = rng.randint(32, 63)
            val = rng.getrandbits(32)
            await spi_txn(dut, 1, idx * 4, val)
            spi_exp[idx] = val
            got = await spi_txn(dut, 0, idx * 4)
            assert got == val, f"SPI mismatch @{idx}: {got:#x} != {val:#x}"

    t1 = cocotb.start_soon(obi_worker())
    t2 = cocotb.start_soon(spi_worker())
    await t1
    await t2

    # 3. GPU IRQ synchronizes to clk_cpu
    dut.gpu_irq_in.value = 1
    await Timer(200, "ns")
    assert int(dut.cpu_irq.value) == 1
    dut.gpu_irq_in.value = 0
    await Timer(200, "ns")
    assert int(dut.cpu_irq.value) == 0

    # 4. croc_rst_strap = 1 isolates Croc OBI while SPI still succeeds
    dut.croc_rst_strap.value = 1
    dut.gpu_irq_in.value = 1
    await Timer(200, "ns")
    assert int(dut.cpu_irq.value) == 0, "strap must gate cpu_irq"
    dut.obi_req.value = 1
    dut.obi_addr.value = 0x2000_1000
    await Timer(100, "ns")
    assert int(dut.obi_gnt.value) == 0, "strap must hold off OBI grants"
    dut.obi_req.value = 0
    await spi_txn(dut, 1, 40 * 4, 0x5A5A_C3C3)
    assert await spi_txn(dut, 0, 40 * 4) == 0x5A5A_C3C3


@cocotb.test(timeout_time=30, timeout_unit="ms")
async def croc_fw_drives_ring_to_frame(dut):
    """Run compiled RISC-V C firmware across async CDC -> cmd_proc -> golden framebuffer."""
    dut.rst_n.value = 0
    dut.croc_rst_strap.value = 0
    await Timer(200, "ns")
    dut.rst_n.value = 1

    for _ in range(1200):
        if int(dut.sentinel.value) == 0x600DF00D:
            break
        await Timer(20, "us")
    got = int(dut.sentinel.value)
    assert got == 0x600DF00D, f"firmware did not reach DONE_SENTINEL (got {got:#010x})"


@cocotb.test(timeout_time=5, timeout_unit="ms")
async def rv32i_cpu_run_and_dump(dut):
    """Run standalone rv32i_obi_cpu until sentinel == 0x600DF00D (or 0xDEADxxxx), then dump requested words."""
    import json

    with open("expect.json") as f:
        spec = json.load(f)

    dut.rst_n.value = 0
    dut.dbg_sram_idx.value = 0
    await Timer(100, "ns")
    dut.rst_n.value = 1

    # Wait until sentinel reaches DONE (0x600DF00D) or error (0xDEADxxxx); note SRAM may start at 0xA5A5A5A5.
    got = 0
    for _ in range(2000):
        await Timer(2, "us")
        got = int(dut.sentinel.value)
        if got == 0x600DF00D or (got >> 16) == 0xDEAD:
            break
    assert got == 0x600DF00D, f"CPU sentinel {got:#010x} != 0x600DF00D"

    out = {}
    for entry in spec["reads"]:
        idx = entry["word_idx"]
        dut.dbg_sram_idx.value = idx
        await Timer(1, "ns")
        out[str(idx)] = int(dut.dbg_sram_data.value)
    with open("results.json", "w") as f:
        json.dump({"sentinel": got, "words": out}, f)
