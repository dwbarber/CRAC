"""Corner-case cocotb tests for rtl/feeder/copy_engine.sv (T1)."""
import random
import cocotb
from cocotb.triggers import FallingEdge, RisingEdge, Timer
from cracmodel import copy_engine as ce
from cracmodel.csr import CSR

PSRAM_A = 0x100_0000


class MemResponder:
    """Behavioral byte-addressed memory responder matching CRAC mem-port protocol."""

    def __init__(self, dut, size=0x10000, seed=42, max_wait=2):
        self.dut = dut
        self.mem = bytearray(size)
        self.rng = random.Random(seed)
        self.max_wait = max_wait
        self.req_count = 0
        self.max_burst_len = 0
        self.running = True

    async def run(self):
        dut = self.dut
        dut.m_req_ready.value = 0
        dut.m_wready.value = 0
        dut.m_rvalid.value = 0
        dut.m_rdata.value = 0
        dut.m_done.value = 0

        while self.running:
            await FallingEdge(dut.clk)
            if not int(dut.rst_n.value) or not int(dut.m_req_valid.value):
                dut.m_req_ready.value = 0
                dut.m_wready.value = 0
                dut.m_rvalid.value = 0
                dut.m_done.value = 0
                continue

            # Optional wait cycles before accepting request
            for _ in range(self.rng.randint(0, self.max_wait)):
                dut.m_req_ready.value = 0
                await FallingEdge(dut.clk)
                if not int(dut.rst_n.value):
                    break
            if not int(dut.rst_n.value):
                continue

            we = int(dut.m_req_we.value)
            addr = int(dut.m_req_addr.value)
            blen = int(dut.m_req_len.value) + 1
            self.req_count += 1
            if blen > self.max_burst_len:
                self.max_burst_len = blen
            assert blen <= 32, f"copy_engine burst len {blen} exceeds 32 B cap"

            dut.m_req_ready.value = 1
            await RisingEdge(dut.clk)
            await FallingEdge(dut.clk)
            dut.m_req_ready.value = 0

            if we:
                assert addr >= PSRAM_A, f"write addr 0x{addr:x} missing PSRAM bit 24"
                off = addr & 0xFFFFFF
                for i in range(blen):
                    for _ in range(self.rng.randint(0, 1)):
                        dut.m_wready.value = 0
                        dut.m_done.value = 0
                        await FallingEdge(dut.clk)
                    dut.m_wready.value = 1
                    dut.m_done.value = 1 if (i == blen - 1) else 0
                    await RisingEdge(dut.clk)
                    self.mem[off + i] = int(dut.m_wdata.value) & 0xFF
                    await FallingEdge(dut.clk)
                dut.m_wready.value = 0
                dut.m_done.value = 0
            else:
                off = addr & 0xFFFFFF
                for i in range(blen):
                    for _ in range(self.rng.randint(0, 1)):
                        dut.m_rvalid.value = 0
                        dut.m_done.value = 0
                        await FallingEdge(dut.clk)
                    dut.m_rvalid.value = 1
                    dut.m_rdata.value = self.mem[off + i]
                    dut.m_done.value = 1 if (i == blen - 1) else 0
                    await RisingEdge(dut.clk)
                    await FallingEdge(dut.clk)
                dut.m_rvalid.value = 0
                dut.m_done.value = 0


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


async def wait_done_evt(dut, max_cycles=50000):
    seen_evt = 0
    for _ in range(max_cycles):
        await RisingEdge(dut.clk)
        await Timer(1, "ns")
        if int(dut.done_evt.value):
            seen_evt += 1
            break
    assert seen_evt == 1, "timed out waiting for copy_engine done_evt"
    # Verify done_evt is a single-cycle pulse
    await RisingEdge(dut.clk)
    await Timer(1, "ns")
    assert int(dut.done_evt.value) == 0, "done_evt must be a 1-cycle pulse"
    assert int(dut.busy.value) == 0, "busy must be 0 after done_evt"
    ctrl = await csr_read(dut, CSR["COPY_CTRL"])
    assert (ctrl & 0xC) == 0x8, f"expected done=1, busy=0 in COPY_CTRL, got 0x{ctrl:x}"


async def reset_dut(dut):
    dut.rst_n.value = 0
    dut.csr_wr.value = 0
    dut.csr_addr.value = 0
    dut.csr_wdata.value = 0
    dut.m_req_ready.value = 0
    dut.m_wready.value = 0
    dut.m_rvalid.value = 0
    dut.m_rdata.value = 0
    dut.m_done.value = 0
    for _ in range(4):
        await RisingEdge(dut.clk)
    dut.rst_n.value = 1
    await RisingEdge(dut.clk)


@cocotb.test(timeout_time=20, timeout_unit="ms")
async def copy_zero_len_and_irq_flags(dut):
    """Zero-length COPY and FILL assert done_evt/done_f immediately with 0 memory requests."""
    await reset_dut(dut)
    resp = MemResponder(dut, size=0x4000, seed=101, max_wait=1)
    task = cocotb.start_soon(resp.run())

    for fill_mode in (0, 1):
        req_before = resp.req_count
        await csr_write(dut, CSR["COPY_SRC"], 0xCAFEBABE if fill_mode else (PSRAM_A | 0x1000))
        await csr_write(dut, CSR["COPY_DST"], PSRAM_A | 0x2000)
        await csr_write(dut, CSR["COPY_LEN"], 0)
        # Launch go=1 with fill_mode
        await FallingEdge(dut.clk)
        dut.csr_addr.value = CSR["COPY_CTRL"]
        dut.csr_wdata.value = (fill_mode << 1) | 0x1
        dut.csr_wr.value = 1
        await RisingEdge(dut.clk)
        await Timer(1, "ns")
        assert int(dut.done_evt.value) == 1, f"zero-len fill_mode={fill_mode} should pulse done_evt on next cycle"
        assert int(dut.busy.value) == 0
        await FallingEdge(dut.clk)
        dut.csr_wr.value = 0
        await RisingEdge(dut.clk)
        await Timer(1, "ns")
        assert int(dut.done_evt.value) == 0, "done_evt must clear after 1 cycle"

        ctrl = await csr_read(dut, CSR["COPY_CTRL"])
        assert (ctrl & 0xE) == (0x8 | (fill_mode << 1)), f"unexpected COPY_CTRL=0x{ctrl:x}"
        assert resp.req_count == req_before, "zero-length job must not issue any memory requests"

        # W1C clear done_f
        await csr_write(dut, CSR["COPY_CTRL"], 0x8)
        ctrl = await csr_read(dut, CSR["COPY_CTRL"])
        assert (ctrl & 0x8) == 0, "W1C should clear done_f"

    resp.running = False
    await RisingEdge(dut.clk)
    task.kill()


@cocotb.test(timeout_time=20, timeout_unit="ms")
async def fill_odd_lengths_and_guards(dut):
    """FILL with odd lengths (1, 3, 7, 17, 33, 64, 65) + guard bytes untouched."""
    await reset_dut(dut)
    resp = MemResponder(dut, size=0x8000, seed=202, max_wait=2)
    task = cocotb.start_soon(resp.run())

    guard = 0xA5
    patterns = [0x11223344, 0xDEADBEEF, 0x01020304, 0xF0E1D2C3, 0xA1B2C3D4, 0x55AA33CC, 0x76543210]
    lengths = [1, 3, 7, 17, 33, 64, 65]

    for idx, (length, pat) in enumerate(zip(lengths, patterns)):
        base = 0x1000 + idx * 0x200 + (idx % 7)  # intentionally unaligned dst offsets too
        for i in range(base - 16, base + length + 16):
            resp.mem[i] = guard
        ref = bytearray(resp.mem)
        ce.fill_bytes(ref, pat, base, length)

        await csr_write(dut, CSR["COPY_SRC"], pat)
        await csr_write(dut, CSR["COPY_DST"], PSRAM_A | base)
        await csr_write(dut, CSR["COPY_LEN"], length)
        await csr_write(dut, CSR["COPY_CTRL"], 0x8 | 0x2 | 0x1)  # W1C + fill + go
        await wait_done_evt(dut)

        assert resp.mem[base - 16 : base + length + 16] == ref[base - 16 : base + length + 16], (
            f"FILL len={length} dst=0x{base:x} mismatch"
        )
        # Explicitly verify guard bytes
        assert all(b == guard for b in resp.mem[base - 16 : base]), f"pre-guard corrupted for len={length}"
        assert all(b == guard for b in resp.mem[base + length : base + length + 16]), (
            f"post-guard corrupted for len={length}"
        )

    resp.running = False
    await RisingEdge(dut.clk)
    task.kill()


@cocotb.test(timeout_time=20, timeout_unit="ms")
async def copy_overlapping_src_dst(dut):
    """Verify RTL behavior for overlapping COPY: dst<src, dst>src (<32, ==32), dst==src.

    RTL copies forward in <=32-byte chunks (read chunk into 32B buf_mem, then write chunk),
    matching cracmodel.copy_engine.copy_bytes(..., chunk=32):
      - dst < src: preserves original source bytes (memmove-like).
      - dst > src (dst - src < len): chunk k writes into dst+32k before chunk k+1 reads src+32(k+1),
        producing deterministic chunk-propagated overlap (NOT backward memmove).
      - dst == src: memory unchanged.
    """
    await reset_dut(dut)
    resp = MemResponder(dut, size=0x8000, seed=303, max_wait=1)
    task = cocotb.start_soon(resp.run())

    cases = [
        ("dst_lt_src_16", 0x1010, 0x1000, 96),
        ("dst_lt_src_odd", 0x1407, 0x1400, 73),
        ("dst_gt_src_16", 0x2000, 0x2010, 96),
        ("dst_gt_src_5",  0x2400, 0x2405, 73),
        ("dst_gt_src_32", 0x2800, 0x2820, 96),
        ("dst_eq_src",    0x3000, 0x3000, 65),
    ]

    for name, src, dst, length in cases:
        lo = min(src, dst) - 16
        hi = max(src, dst) + length + 16
        for a in range(lo, hi):
            resp.mem[a] = ((a * 37 + 11) ^ (a >> 3)) & 0xFF
        orig = bytes(resp.mem[src : src + length])
        ref = bytearray(resp.mem)
        ce.copy_bytes(ref, src, dst, length, chunk=32)

        await csr_write(dut, CSR["COPY_SRC"], PSRAM_A | src)
        await csr_write(dut, CSR["COPY_DST"], PSRAM_A | dst)
        await csr_write(dut, CSR["COPY_LEN"], length)
        await csr_write(dut, CSR["COPY_CTRL"], 0x8 | 0x1)  # W1C + copy + go
        await wait_done_evt(dut)

        assert resp.mem[lo:hi] == ref[lo:hi], f"overlap case {name} mismatch vs chunk=32 golden model"
        if dst <= src:
            assert bytes(resp.mem[dst : dst + length]) == orig, (
                f"overlap case {name} (dst<=src) must preserve original source bytes"
            )
        if dst - src == 32 and length == 96:
            # First 32 bytes propagate across all 3 chunks
            blk = orig[:32]
            assert bytes(resp.mem[dst : dst + 96]) == blk * 3

    resp.running = False
    await RisingEdge(dut.clk)
    task.kill()


@cocotb.test(timeout_time=30, timeout_unit="ms")
async def copy_large_multiburst_and_back_to_back(dut):
    """Large multi-burst COPY/FILL (4103 B & 2055 B), busy CSR-write ignore, and back-to-back jobs."""
    await reset_dut(dut)
    resp = MemResponder(dut, size=0x10000, seed=404, max_wait=0)
    task = cocotb.start_soon(resp.run())

    # 1. Large COPY: 4103 bytes (128 * 32 + 7)
    src_a, dst_a, len_a = 0x0200, 0x4200, 4103
    for i in range(len_a):
        resp.mem[src_a + i] = ((i * 97 + 13) ^ (i >> 5)) & 0xFF
    ref = bytearray(resp.mem)
    ce.copy_bytes(ref, src_a, dst_a, len_a)

    await csr_write(dut, CSR["COPY_SRC"], PSRAM_A | src_a)
    await csr_write(dut, CSR["COPY_DST"], PSRAM_A | dst_a)
    await csr_write(dut, CSR["COPY_LEN"], len_a)
    await csr_write(dut, CSR["COPY_CTRL"], 0x8 | 0x1)

    # While busy, attempt to corrupt SRC/DST/LEN/CTRL; must be ignored!
    await RisingEdge(dut.clk)
    assert int(dut.busy.value) == 1
    await csr_write(dut, CSR["COPY_SRC"], 0x0000)
    await csr_write(dut, CSR["COPY_DST"], 0x0000)
    await csr_write(dut, CSR["COPY_LEN"], 1)
    await csr_write(dut, CSR["COPY_CTRL"], 0x3)  # fill+go while busy
    assert await csr_read(dut, CSR["COPY_SRC"]) == (PSRAM_A | src_a)
    assert await csr_read(dut, CSR["COPY_DST"]) == (PSRAM_A | dst_a)
    assert await csr_read(dut, CSR["COPY_LEN"]) == len_a

    await wait_done_evt(dut)
    assert resp.mem[dst_a : dst_a + len_a] == ref[dst_a : dst_a + len_a]
    assert resp.max_burst_len == 32

    # 2. Large FILL: 2055 bytes (64 * 32 + 7)
    dst_b, len_b, pat_b = 0x8000, 2055, 0x89ABCDEF
    ce.fill_bytes(ref, pat_b, dst_b, len_b)
    await csr_write(dut, CSR["COPY_SRC"], pat_b)
    await csr_write(dut, CSR["COPY_DST"], PSRAM_A | dst_b)
    await csr_write(dut, CSR["COPY_LEN"], len_b)
    await csr_write(dut, CSR["COPY_CTRL"], 0x8 | 0x2 | 0x1)
    await wait_done_evt(dut)
    assert resp.mem[dst_b : dst_b + len_b] == ref[dst_b : dst_b + len_b]

    # 3. Back-to-back sequence: FILL -> COPY -> zero-len -> FILL with no idle pause
    jobs = [
        ("fill", 0x12345678, 0xA000, 45),
        ("copy", 0xA000,     0xA100, 45),
        ("copy", 0xA100,     0xA200, 0),
        ("fill", 0xFEDCBA98, 0xA300, 19),
    ]
    for kind, src, dst, length in jobs:
        if kind == "fill":
            ce.fill_bytes(ref, src, dst, length)
            ctrl_val = 0x8 | 0x2 | 0x1
        else:
            ce.copy_bytes(ref, src, dst, length)
            ctrl_val = 0x8 | 0x1
        await csr_write(dut, CSR["COPY_SRC"], src if kind == "fill" else (PSRAM_A | src))
        await csr_write(dut, CSR["COPY_DST"], PSRAM_A | dst)
        await csr_write(dut, CSR["COPY_LEN"], length)
        if length == 0:
            await FallingEdge(dut.clk)
            dut.csr_addr.value = CSR["COPY_CTRL"]
            dut.csr_wdata.value = ctrl_val
            dut.csr_wr.value = 1
            await RisingEdge(dut.clk)
            await Timer(1, "ns")
            assert int(dut.done_evt.value) == 1
            await FallingEdge(dut.clk)
            dut.csr_wr.value = 0
        else:
            await csr_write(dut, CSR["COPY_CTRL"], ctrl_val)
            await wait_done_evt(dut)

    assert resp.mem[0xA000:0xA400] == ref[0xA000:0xA400], "back-to-back job sequence mismatch"

    resp.running = False
    await RisingEdge(dut.clk)
    task.kill()
