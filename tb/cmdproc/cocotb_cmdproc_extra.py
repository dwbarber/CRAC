"""Exhaustive opcode, ring-wrap, malformed/zero-len, and IRQ tests for cmd_proc.sv (T8)."""
import random
import struct
import cocotb
from cocotb.triggers import FallingEdge, RisingEdge, Timer
from cracmodel import cmdproc as cp
from cracmodel.csr import CSR


class RingMemResponder:
    """Behavioral read-only memory responder for cmd_proc ring fetches."""

    def __init__(self, dut, base=0x10000, size=0x4000, seed=55, max_wait=1):
        self.dut = dut
        self.base = base
        self.mem = bytearray(size)
        self.rng = random.Random(seed)
        self.max_wait = max_wait
        self.fetches = []
        self.running = True

    def write_ring(self, rb_size, byte_offset, data: bytes):
        mask = rb_size - 1
        for i, b in enumerate(data):
            self.mem[(byte_offset + i) & mask] = b

    async def run(self):
        dut = self.dut
        dut.m_req_ready.value = 0
        dut.m_rvalid.value = 0
        dut.m_rdata.value = 0
        dut.m_done.value = 0

        while self.running:
            await FallingEdge(dut.clk)
            if not int(dut.rst_n.value) or not int(dut.m_req_valid.value):
                dut.m_req_ready.value = 0
                dut.m_rvalid.value = 0
                dut.m_done.value = 0
                continue

            for _ in range(self.rng.randint(0, self.max_wait)):
                dut.m_req_ready.value = 0
                await FallingEdge(dut.clk)
                if not int(dut.rst_n.value):
                    break
            if not int(dut.rst_n.value):
                continue

            addr = int(dut.m_req_addr.value)
            blen = int(dut.m_req_len.value) + 1
            assert blen <= 32 and (blen % 4) == 0, f"bad ring fetch len={blen}"
            off = addr - self.base
            assert 0 <= off and off + blen <= len(self.mem), f"ring fetch out of range: addr=0x{addr:x} len={blen}"
            self.fetches.append((off, blen))

            dut.m_req_ready.value = 1
            await RisingEdge(dut.clk)
            await FallingEdge(dut.clk)
            dut.m_req_ready.value = 0

            for i in range(blen):
                dut.m_rvalid.value = 1
                dut.m_rdata.value = self.mem[off + i]
                dut.m_done.value = 1 if (i == blen - 1) else 0
                await RisingEdge(dut.clk)
                await FallingEdge(dut.clk)
            dut.m_rvalid.value = 0
            dut.m_done.value = 0


class CsrSink:
    """Captures all internal CSR writes issued by cmd_proc with random gnt/rvalid delays."""

    def __init__(self, dut, seed=99):
        self.dut = dut
        self.rng = random.Random(seed)
        self.writes = []  # list of (addr, wdata)
        self.running = True

    async def run(self):
        dut = self.dut
        dut.m_csr_gnt.value = 0
        dut.m_csr_rvalid.value = 0
        while self.running:
            await FallingEdge(dut.clk)
            if not int(dut.rst_n.value) or not int(dut.m_csr_req.value):
                dut.m_csr_gnt.value = 0
                dut.m_csr_rvalid.value = 0
                continue
            for _ in range(self.rng.randint(0, 2)):
                dut.m_csr_gnt.value = 0
                await FallingEdge(dut.clk)
                if not int(dut.rst_n.value):
                    break
            if not int(dut.rst_n.value):
                continue
            assert int(dut.m_csr_we.value) == 1
            addr = int(dut.m_csr_addr.value)
            wdata = int(dut.m_csr_wdata.value)
            dut.m_csr_gnt.value = 1
            await RisingEdge(dut.clk)
            await FallingEdge(dut.clk)
            dut.m_csr_gnt.value = 0
            self.writes.append((addr, wdata))
            for _ in range(self.rng.randint(0, 1)):
                await FallingEdge(dut.clk)
            dut.m_csr_rvalid.value = 1
            await RisingEdge(dut.clk)
            await FallingEdge(dut.clk)
            dut.m_csr_rvalid.value = 0


async def csr_write(dut, addr, data):
    await FallingEdge(dut.clk)
    dut.csr_addr.value = addr
    dut.csr_wdata.value = data & 0xFFFFFFFF
    dut.csr_wr.value = 1
    await RisingEdge(dut.clk)
    await FallingEdge(dut.clk)
    dut.csr_wr.value = 0


async def csr_read(dut, addr):
    await FallingEdge(dut.clk)
    dut.csr_addr.value = addr
    dut.csr_wr.value = 0
    await Timer(1, "ns")
    return int(dut.csr_rdata.value)


async def reset_dut(dut):
    dut.rst_n.value = 0
    dut.csr_wr.value = 0
    dut.csr_addr.value = 0
    dut.csr_wdata.value = 0
    dut.evt_vsync.value = 0
    dut.busy_vec.value = 0
    dut.ext_irq_evts.value = 0
    dut.m_csr_gnt.value = 0
    dut.m_csr_rvalid.value = 0
    dut.m_req_ready.value = 0
    dut.m_rvalid.value = 0
    dut.m_rdata.value = 0
    dut.m_done.value = 0
    for _ in range(4):
        await RisingEdge(dut.clk)
    dut.rst_n.value = 1
    await RisingEdge(dut.clk)


async def wait_fence(dut, expected_val, max_cycles=5000):
    for _ in range(max_cycles):
        await RisingEdge(dut.clk)
        if await csr_read(dut, CSR["CP_FENCE"]) == expected_val:
            return
    got = await csr_read(dut, CSR["CP_FENCE"])
    raise AssertionError(f"timed out waiting for fence 0x{expected_val:08x}, got 0x{got:08x}")


async def wait_idle(dut, max_cycles=5000):
    for _ in range(max_cycles):
        await RisingEdge(dut.clk)
        await Timer(1, "ns")
        if not int(dut.cp_busy.value):
            return
    raise AssertionError("timed out waiting for cmd_proc idle")


@cocotb.test(timeout_time=30, timeout_unit="ms")
async def all_opcodes_and_events(dut):
    """Test every opcode in cmd_proc.sv: NOP (0 & >0), SET_REG, PUSH_WORDS, WAIT_VSYNC, WAIT_IDLE, FENCE, SWAP."""
    await reset_dut(dut)
    base = 0x10000
    rb_log2 = 8  # 256-byte ring
    rb_size = 1 << rb_log2
    mem = RingMemResponder(dut, base=base, size=rb_size, seed=11)
    sink = CsrSink(dut, seed=22)
    t_mem = cocotb.start_soon(mem.run())
    t_csr = cocotb.start_soon(sink.run())

    # Check RB_SIZE clamping (<6 -> 6, >15 -> 15)
    await csr_write(dut, CSR["CP_RB_SIZE"], 2)
    assert await csr_read(dut, CSR["CP_RB_SIZE"]) == 6
    await csr_write(dut, CSR["CP_RB_SIZE"], 20)
    assert await csr_read(dut, CSR["CP_RB_SIZE"]) == 15

    await csr_write(dut, CSR["CP_RB_BASE"], base)
    await csr_write(dut, CSR["CP_RB_SIZE"], rb_log2)
    await csr_write(dut, CSR["CP_CTRL"], 0x2)  # rst_ptrs
    await csr_write(dut, CSR["IRQ_EXT_EN"], 0x1F)  # enable all 5 ext IRQs

    # Build packet stream testing EVERY opcode:
    # 1. NOP(0) + NOP(len=3 with 3 dummy words skipped)
    # 2. SET_REG(0x040, 0x12345678)
    # 3. PUSH_WORDS([0xAAAA0001, 0xBBBB0002, 0xCCCC0003])
    # 4. SWAP -> writes (CSR_RASTER_PUSH, 0x20000001)
    # 5. FENCE(0x11110001)
    # 6. WAIT_VSYNC -> stalls until evt_vsync pulses!
    # 7. FENCE(0x22220002)
    # 8. WAIT_IDLE(mask=0x05) -> stalls while busy_vec[0] or busy_vec[2] is high!
    # 9. FENCE(0x33330003)
    pkts = (
        cp.cmd_nop()
        + [cp.pkt_hdr(cp.OP_NOP, 3), 0xDEAD0001, 0xDEAD0002, 0xDEAD0003]
        + cp.cmd_set_reg(0x040, 0x12345678)
        + cp.cmd_push_words([0xAAAA0001, 0xBBBB0002, 0xCCCC0003])
        + cp.cmd_swap()
        + cp.cmd_fence(0x11110001)
        + cp.cmd_wait_vsync()
        + cp.cmd_fence(0x22220002)
        + cp.cmd_wait_idle(0x05)
        + cp.cmd_fence(0x33330003)
    )
    raw = cp.encode_bytes(pkts)
    mem.write_ring(rb_size, 0, raw)

    # Set busy_vec = 0x2A (bits 1,3,5 -> outside mask 0x05) + bit 2 (inside mask 0x05!)
    dut.busy_vec.value = 0x2E  # bits 1,2,3,5
    await csr_write(dut, CSR["CP_RB_WPTR"], len(raw))
    await csr_write(dut, CSR["CP_CTRL"], 0x1)  # en=1

    # Should reach FENCE 1, then stall at WAIT_VSYNC
    await wait_fence(dut, 0x11110001)
    assert (await csr_read(dut, CSR["IRQ_EXT_STATUS"]) & 0x1) == 0x1
    assert int(dut.irq_ext.value) == 1
    await csr_write(dut, CSR["IRQ_EXT_STATUS"], 0x1)  # W1C fence IRQ

    # Give 30 cycles without vsync: must stay stalled at WAIT_VSYNC (fence must NOT advance!)
    for _ in range(30):
        await RisingEdge(dut.clk)
    assert int(dut.cp_busy.value) == 1
    assert await csr_read(dut, CSR["CP_FENCE"]) == 0x11110001

    # Pulse evt_vsync -> releases WAIT_VSYNC -> hits FENCE 2 -> stalls at WAIT_IDLE(0x05)
    await FallingEdge(dut.clk)
    dut.evt_vsync.value = 1
    await RisingEdge(dut.clk)
    await FallingEdge(dut.clk)
    dut.evt_vsync.value = 0

    await wait_fence(dut, 0x22220002)
    for _ in range(30):
        await RisingEdge(dut.clk)
    assert int(dut.cp_busy.value) == 1, "should remain stalled while busy_vec & 0x05 != 0"
    assert await csr_read(dut, CSR["CP_FENCE"]) == 0x22220002

    # Clear bit 2 while leaving unmasked bits 1,3,5 HIGH (0x2A & 0x05 == 0) -> must release!
    dut.busy_vec.value = 0x2A
    await wait_fence(dut, 0x33330003)
    await wait_idle(dut)

    expected_writes = [
        (0x040, 0x12345678),
        (CSR["RASTER_PUSH"], 0xAAAA0001),
        (CSR["RASTER_PUSH"], 0xBBBB0002),
        (CSR["RASTER_PUSH"], 0xCCCC0003),
        (CSR["RASTER_PUSH"], cp.END_FRAME_WORD),
    ]
    assert sink.writes == expected_writes, f"CSR writes mismatch: got={sink.writes}, want={expected_writes}"
    assert (await csr_read(dut, CSR["CP_CTRL"]) & 0x8) == 0, "err_f should remain 0 on valid opcodes"

    # Also test ext_irq_evts[3:0] latching & W1C
    await csr_write(dut, CSR["IRQ_EXT_STATUS"], 0x1F)
    await FallingEdge(dut.clk)
    dut.ext_irq_evts.value = 0b1010
    await RisingEdge(dut.clk)
    await FallingEdge(dut.clk)
    dut.ext_irq_evts.value = 0
    assert (await csr_read(dut, CSR["IRQ_EXT_STATUS"])) == 0b10100
    assert int(dut.irq_ext.value) == 1
    await csr_write(dut, CSR["IRQ_EXT_STATUS"], 0b10100)
    assert (await csr_read(dut, CSR["IRQ_EXT_STATUS"])) == 0

    mem.running = False
    sink.running = False
    await RisingEdge(dut.clk)
    t_mem.kill()
    t_csr.kill()


@cocotb.test(timeout_time=30, timeout_unit="ms")
async def ring_wraparound_and_malformed_zero_len_packets(dut):
    """Multi-wrap on 64-byte min ring + malformed opcodes + zero-length & oversized packets."""
    await reset_dut(dut)
    base = 0x20000
    rb_log2 = 6  # minimum 64-byte ring -> forces constant wrapping across boundary!
    rb_size = 1 << rb_log2
    mem = RingMemResponder(dut, base=base, size=rb_size, seed=33, max_wait=1)
    sink = CsrSink(dut, seed=44)
    t_mem = cocotb.start_soon(mem.run())
    t_csr = cocotb.start_soon(sink.run())

    await csr_write(dut, CSR["CP_RB_BASE"], base)
    await csr_write(dut, CSR["CP_RB_SIZE"], rb_log2)
    await csr_write(dut, CSR["CP_CTRL"], 0x2)  # rst_ptrs
    await csr_write(dut, CSR["CP_CTRL"], 0x1)  # en=1

    # 1. Submit 6 consecutive batches that wrap the 64-byte ring >5 times,
    #    with PUSH_WORDS and SET_REG packets deliberately straddling the 64B boundary!
    wptr = 0
    expected_writes = []
    for b in range(6):
        words = (
            cp.cmd_set_reg(0x010 + b * 4, 0x1000_0000 + b)
            + cp.cmd_push_words([0x5000 + b * 16 + k for k in range(7)])
            + cp.cmd_swap()
            + cp.cmd_fence(0xF000_0000 + b)
        )
        raw = cp.encode_bytes(words)
        assert len(raw) < rb_size  # fits in ring while drained per batch
        mem.write_ring(rb_size, wptr, raw)
        wptr = (wptr + len(raw)) & 0xFFFF
        await csr_write(dut, CSR["CP_RB_WPTR"], wptr)
        await wait_fence(dut, 0xF000_0000 + b)
        await wait_idle(dut)
        assert await csr_read(dut, CSR["CP_RB_RPTR"]) == wptr

        expected_writes.append((0x010 + b * 4, 0x1000_0000 + b))
        for k in range(7):
            expected_writes.append((CSR["RASTER_PUSH"], 0x5000 + b * 16 + k))
        expected_writes.append((CSR["RASTER_PUSH"], cp.END_FRAME_WORD))

    assert sink.writes == expected_writes
    assert wptr > 4 * rb_size, f"expected >4 full ring wraps, wptr={wptr}"
    # Verify NO memory fetch ever crossed the ring end (off + blen <= rb_size)
    assert all(off + blen <= rb_size for off, blen in mem.fetches)
    assert (await csr_read(dut, CSR["CP_CTRL"]) & 0x8) == 0

    # 2. Zero-length & short/overlong packets (no err_f, must NOT hang or corrupt subsequent commands):
    #    - PUSH_WORDS len=0 -> 0 writes
    #    - WAIT_IDLE  len=0 -> no stall (even with busy_vec=0x3F!)
    #    - FENCE      len=0 -> no fence update
    #    - SET_REG    len=0 -> skipped, no write
    #    - SET_REG    len=1 (+1 dummy word) -> skipped, no write
    #    - SET_REG    len=4 (+addr, +data, +2 trailing words) -> writes (addr, data) and skips 2 trailing words!
    #    - Trailing valid FENCE(0xABCD0001)
    sink.writes.clear()
    dut.busy_vec.value = 0x3F
    edge_words = (
        [cp.pkt_hdr(cp.OP_PUSH_WORDS, 0)]
        + [cp.pkt_hdr(cp.OP_WAIT_IDLE, 0)]
        + [cp.pkt_hdr(cp.OP_FENCE, 0)]
        + [cp.pkt_hdr(cp.OP_SET_REG, 0)]
        + [cp.pkt_hdr(cp.OP_SET_REG, 1), 0xBAD0_0001]
        + [cp.pkt_hdr(cp.OP_SET_REG, 4), 0x080, 0x55AA_1234, 0xDEAD_BEE1, 0xDEAD_BEE2]
        + cp.cmd_fence(0xABCD0001)
    )
    raw = cp.encode_bytes(edge_words)
    assert len(raw) <= rb_size
    mem.write_ring(rb_size, wptr, raw)
    wptr = (wptr + len(raw)) & 0xFFFF
    await csr_write(dut, CSR["CP_RB_WPTR"], wptr)
    await wait_fence(dut, 0xABCD0001)
    await wait_idle(dut)
    assert sink.writes == [(0x080, 0x55AA_1234)], f"zero/short/overlong packet CSR writes wrong: {sink.writes}"
    assert (await csr_read(dut, CSR["CP_CTRL"]) & 0x8) == 0, "valid opcodes with 0/short len should not set err_f"

    # 3. Unknown / malformed opcodes (len=0 and len=3) -> MUST set err_f, skip payload cleanly,
    #    and still execute trailing FENCE(0xABCD0002)! Then rst_ptrs clears err_f.
    bad_words = (
        [cp.pkt_hdr(0x7F, 0)]
        + [cp.pkt_hdr(0xEE, 3), 0x11111111, 0x22222222, 0x33333333]
        + cp.cmd_fence(0xABCD0002)
    )
    raw = cp.encode_bytes(bad_words)
    mem.write_ring(rb_size, wptr, raw)
    wptr = (wptr + len(raw)) & 0xFFFF
    await csr_write(dut, CSR["CP_RB_WPTR"], wptr)
    await wait_fence(dut, 0xABCD0002)
    await wait_idle(dut)
    assert (await csr_read(dut, CSR["CP_CTRL"]) & 0x8) == 0x8, "unknown opcode must set err_f!"

    # rst_ptrs clears err_f, rptr, wptr
    await csr_write(dut, CSR["CP_CTRL"], 0x2)
    assert (await csr_read(dut, CSR["CP_CTRL"]) & 0x8) == 0, "rst_ptrs must clear err_f"
    assert await csr_read(dut, CSR["CP_RB_RPTR"]) == 0
    assert await csr_read(dut, CSR["CP_RB_WPTR"]) == 0

    mem.running = False
    sink.running = False
    await RisingEdge(dut.clk)
    t_mem.kill()
    t_csr.kill()
