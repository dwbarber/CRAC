"""cmd_proc corner cases: FENCE sets the IRQ bit on the same edge as CP_FENCE (no stale bit after an
immediate W1C), CP_CTRL rst_ptrs waits for an in-flight ring burst, extra payload words of
WAIT_VSYNC / WAIT_IDLE / FENCE are skipped (as cracmodel.cmdproc.execute_ring does), and RB_WPTR is
word aligned."""
import cocotb
from cocotb.triggers import FallingEdge, RisingEdge, Timer
from cracmodel import cmdproc as cp
from cracmodel.csr import CSR
from cocotb_cmdproc_extra import CsrSink, RingMemResponder, csr_read, csr_write, reset_dut, wait_idle

BASE = 0x10000
LOG2 = 8
SIZE = 1 << LOG2


async def setup(dut, seed):
    await reset_dut(dut)
    mem = RingMemResponder(dut, base=BASE, size=SIZE, seed=seed, max_wait=0)
    sink = CsrSink(dut, seed=seed + 1)
    cocotb.start_soon(mem.run())
    cocotb.start_soon(sink.run())
    await csr_write(dut, CSR["CP_RB_BASE"], BASE)
    await csr_write(dut, CSR["CP_RB_SIZE"], LOG2)
    await csr_write(dut, CSR["CP_CTRL"], 0x2)
    return mem, sink


async def submit(dut, mem, words, off=0):
    raw = cp.encode_bytes(words)
    mem.write_ring(SIZE, off, raw)
    await csr_write(dut, CSR["CP_RB_WPTR"], off + len(raw))
    return off + len(raw)


@cocotb.test(timeout_time=10, timeout_unit="ms")
async def fence_irq_same_edge(dut):
    mem, _ = await setup(dut, 3)
    await csr_write(dut, CSR["IRQ_EXT_EN"], 0x1)
    await csr_write(dut, CSR["CP_CTRL"], 0x1)
    await submit(dut, mem, cp.cmd_nop() + cp.cmd_fence(0xFACE_0001))
    # Watch both registers every cycle; on the first cycle CP_FENCE shows the new value, irq_status[0]
    # must already be set. Acknowledge on that very cycle, then the bit must stay clear.
    dut.csr_addr.value = CSR["CP_FENCE"]
    for _ in range(2000):
        await RisingEdge(dut.clk)
        await Timer(1, "ns")
        if int(dut.csr_rdata.value) == 0xFACE_0001:
            break
    else:
        raise AssertionError("fence never landed")
    assert int(dut.dut.irq_status.value) & 1, "CP_FENCE visible before irq_status[0]"
    assert int(dut.irq_ext.value) == 1
    await FallingEdge(dut.clk)
    dut.csr_addr.value = CSR["IRQ_EXT_STATUS"]
    dut.csr_wdata.value = 0x1
    dut.csr_wr.value = 1
    await RisingEdge(dut.clk)
    await FallingEdge(dut.clk)
    dut.csr_wr.value = 0
    for _ in range(10):
        await RisingEdge(dut.clk)
        assert (await csr_read(dut, CSR["IRQ_EXT_STATUS"])) & 1 == 0, "fence IRQ re-set after W1C"
    assert int(dut.irq_ext.value) == 0


@cocotb.test(timeout_time=10, timeout_unit="ms")
async def rst_ptrs_waits_for_burst(dut):
    mem, sink = await setup(dut, 5)
    # A burst of 8 PUSH_WORDS payload words; rst_ptrs lands while the ring bytes stream in.
    await csr_write(dut, CSR["CP_CTRL"], 0x1)
    await submit(dut, mem, cp.cmd_push_words([0x1000 + i for i in range(7)]))
    while not int(dut.m_rvalid.value):
        await RisingEdge(dut.clk)
    await RisingEdge(dut.clk)
    await RisingEdge(dut.clk)
    nfetch = len(mem.fetches)
    # rst_ptrs with en = 1, then new work submitted at once, all while the old burst still streams.
    await FallingEdge(dut.clk)
    dut.csr_addr.value = CSR["CP_CTRL"]
    dut.csr_wdata.value = 0x3
    dut.csr_wr.value = 1
    await RisingEdge(dut.clk)
    await FallingEdge(dut.clk)
    dut.csr_wr.value = 0
    new = cp.encode_bytes(cp.cmd_set_reg(0x040, 0x5A5A_0001) + cp.cmd_fence(0xBEEF_0002))
    await FallingEdge(dut.clk)
    dut.csr_addr.value = CSR["CP_RB_WPTR"]
    dut.csr_wdata.value = len(new)
    dut.csr_wr.value = 1
    await RisingEdge(dut.clk)
    await FallingEdge(dut.clk)
    dut.csr_wr.value = 0
    # No new ring request may start until the cut burst has delivered m_done.
    saw_done = False
    for _ in range(200):
        await RisingEdge(dut.clk)
        await Timer(1, "ns")
        if int(dut.m_done.value):
            saw_done = True
            break
        assert int(dut.m_req_valid.value) == 0, "new ring fetch issued during the cut burst"
    assert saw_done, "burst cut short"
    mem.write_ring(SIZE, 0, new)
    for _ in range(3000):
        await RisingEdge(dut.clk)
        if await csr_read(dut, CSR["CP_FENCE"]) == 0xBEEF_0002:
            break
    await wait_idle(dut)
    assert len(mem.fetches) >= nfetch + 1
    assert mem.fetches[nfetch][0] == 0, "restart did not fetch from ring offset 0"
    assert sink.writes == [(0x040, 0x5A5A_0001)], f"cut burst executed or new work lost: {sink.writes}"
    assert await csr_read(dut, CSR["CP_RB_RPTR"]) == len(new)


@cocotb.test(timeout_time=20, timeout_unit="ms")
async def extra_payload_words_skipped(dut):
    mem, sink = await setup(dut, 7)
    poison = cp.cmd_fence(0xBAD0_0001)[0]           # looks like a FENCE header if executed
    words = (
        [cp.pkt_hdr(cp.OP_WAIT_VSYNC, 2), poison, 0xBAD0_0001]
        + [cp.pkt_hdr(cp.OP_WAIT_IDLE, 3), 0x01, poison, 0xBAD0_0002]
        + [cp.pkt_hdr(cp.OP_FENCE, 3), 0x600D_0001, poison, 0xBAD0_0003]
        + cp.cmd_set_reg(0x044, 0x1234_5678)
        + cp.cmd_fence(0x600D_0002)
    )
    raw = cp.encode_bytes(words)
    mem.write_ring(SIZE, 0, raw)
    want_writes, want_fences, want_rptr, err = cp.execute_ring(bytes(mem.mem), 0, SIZE, 0, len(raw))
    assert not err and want_fences == [0x600D_0001, 0x600D_0002]
    await csr_write(dut, CSR["CP_CTRL"], 0x1)
    await csr_write(dut, CSR["CP_RB_WPTR"], len(raw))
    fences = []
    for _ in range(20000):
        await RisingEdge(dut.clk)
        dut.evt_vsync.value = 1 if (_ % 97) == 50 else 0
        f = await csr_read(dut, CSR["CP_FENCE"])
        if not fences or fences[-1] != f:
            if f:
                fences.append(f)
        if f == 0x600D_0002 and not int(dut.cp_busy.value):
            break
    dut.evt_vsync.value = 0
    assert fences == want_fences, [hex(x) for x in fences]
    assert sink.writes == want_writes, sink.writes
    assert await csr_read(dut, CSR["CP_RB_RPTR"]) == want_rptr
    assert (await csr_read(dut, CSR["CP_CTRL"])) & 0x8 == 0, "error flag set"


@cocotb.test(timeout_time=5, timeout_unit="ms")
async def wptr_word_aligned(dut):
    await setup(dut, 9)
    await csr_write(dut, CSR["CP_RB_WPTR"], 0x0016)
    assert await csr_read(dut, CSR["CP_RB_WPTR"]) == 0x0014
