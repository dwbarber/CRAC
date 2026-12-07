"""Randomized shapes, accumulate, stride, and int32 wrap corner tests for tensor_mac (T4)."""
import random
import struct
import numpy as np
import cocotb
from cocotb.triggers import FallingEdge, RisingEdge, Timer
from cracmodel import tensor_mac as tm
from cracmodel.csr import CSR


class TensorMemResponder:
    """Fast behavioral mem-port responder verifying <=32B burst cap."""

    def __init__(self, dut, size=0x10000, seed=77, max_wait=1):
        self.dut = dut
        self.mem = bytearray(size)
        self.rng = random.Random(seed)
        self.max_wait = max_wait
        self.req_count = 0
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
            assert blen <= 32, f"tensor_mac burst len {blen} exceeds 32 B cap"

            dut.m_req_ready.value = 1
            await RisingEdge(dut.clk)
            await FallingEdge(dut.clk)
            dut.m_req_ready.value = 0

            if we:
                for i in range(blen):
                    dut.m_wready.value = 1
                    dut.m_done.value = 1 if (i == blen - 1) else 0
                    await RisingEdge(dut.clk)
                    self.mem[addr + i] = int(dut.m_wdata.value) & 0xFF
                    await FallingEdge(dut.clk)
                dut.m_wready.value = 0
                dut.m_done.value = 0
            else:
                for i in range(blen):
                    dut.m_rvalid.value = 1
                    dut.m_rdata.value = self.mem[addr + i]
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


async def run_mac(dut, w_base, x_base, y_base, rows, cols, accum=False, stride=0, max_cycles=100000):
    await csr_write(dut, CSR["MAC_WBASE"], w_base)
    await csr_write(dut, CSR["MAC_XBASE"], x_base)
    await csr_write(dut, CSR["MAC_YBASE"], y_base)
    await csr_write(dut, CSR["MAC_DIMS"], ((cols & 0xFFFF) << 16) | (rows & 0xFFFF))
    await csr_write(dut, CSR["MAC_STRIDE"], stride)
    ctrl = 0x8 | (0x2 if accum else 0) | 0x1
    await FallingEdge(dut.clk)
    dut.csr_addr.value = CSR["MAC_CTRL"]
    dut.csr_wdata.value = ctrl
    dut.csr_wr.value = 1
    await RisingEdge(dut.clk)
    await Timer(1, "ns")
    if rows == 0 or cols == 0:
        assert int(dut.done_evt.value) == 1, "zero-dim MAC should pulse done_evt immediately"
        assert int(dut.busy.value) == 0
        await FallingEdge(dut.clk)
        dut.csr_wr.value = 0
        return
    await FallingEdge(dut.clk)
    dut.csr_wr.value = 0

    for _ in range(max_cycles):
        await RisingEdge(dut.clk)
        await Timer(1, "ns")
        if int(dut.done_evt.value):
            break
    else:
        raise AssertionError(f"tensor_mac timed out (rows={rows}, cols={cols})")
    assert int(dut.busy.value) == 0


@cocotb.test(timeout_time=40, timeout_unit="ms")
async def randomized_shapes_stride_and_accum(dut):
    """Randomized matrices vs numpy/golden across cols<64, cols==64, cols>64 (chunked), stride on/off, accum on/off."""
    await reset_dut(dut)
    resp = TensorMemResponder(dut, size=0x10000, seed=707, max_wait=0)
    task = cocotb.start_soon(resp.run())
    rng = np.random.default_rng(2026)

    w_base, x_base, y_base = 0x0100, 0x4000, 0x6000

    # 1. Single-pass shapes (cols <= 64) with stride=0 (off) and stride > cols (on), accum off & on
    single_shapes = [
        (1, 1, 0),
        (3, 7, 0),
        (5, 31, 0),
        (4, 32, 0),
        (6, 33, 0),
        (7, 63, 0),
        (8, 64, 0),
        (5, 19, 32),   # explicit stride > cols (padded rows)
        (4, 37, 64),   # explicit stride > cols across 32B burst boundary
    ]
    for rows, cols, stride in single_shapes:
        eff_stride = stride if stride != 0 else cols
        # Fill W region with random padding bytes first, then place matrix rows at eff_stride
        pad_w = rng.integers(-128, 128, size=(rows, eff_stride), dtype=np.int8)
        W = pad_w[:, :cols].copy()
        x = rng.integers(-128, 128, size=(cols,), dtype=np.int8)
        y_init = rng.integers(-500000, 500000, size=(rows,), dtype=np.int32)

        resp.mem[w_base : w_base + pad_w.nbytes] = pad_w.tobytes()
        resp.mem[x_base : x_base + x.nbytes] = x.tobytes()

        # accum = False: must overwrite existing non-zero y_init
        resp.mem[y_base : y_base + y_init.nbytes] = y_init.tobytes()
        ref_mem = bytearray(resp.mem)
        tm.mac_run(ref_mem, w_base, x_base, y_base, rows, cols, accumulate=False, w_stride=stride)
        await run_mac(dut, w_base, x_base, y_base, rows, cols, accum=False, stride=stride)
        got = np.frombuffer(resp.mem[y_base : y_base + rows * 4], dtype=np.int32)
        want = W.astype(np.int32) @ x.astype(np.int32)
        assert np.array_equal(got, want), f"shape=({rows},{cols}) stride={stride} accum=0 mismatch"
        assert resp.mem[y_base : y_base + rows * 4] == ref_mem[y_base : y_base + rows * 4]

        # accum = True: must add to pre-populated y_init
        resp.mem[y_base : y_base + y_init.nbytes] = y_init.tobytes()
        ref_mem = bytearray(resp.mem)
        tm.mac_run(ref_mem, w_base, x_base, y_base, rows, cols, accumulate=True, w_stride=stride)
        await run_mac(dut, w_base, x_base, y_base, rows, cols, accum=True, stride=stride)
        got_acc = np.frombuffer(resp.mem[y_base : y_base + rows * 4], dtype=np.int32)
        want_acc = (y_init.astype(np.int64) + want.astype(np.int64)).astype(np.int32)
        assert np.array_equal(got_acc, want_acc), f"shape=({rows},{cols}) stride={stride} accum=1 mismatch"
        assert resp.mem[y_base : y_base + rows * 4] == ref_mem[y_base : y_base + rows * 4]

    # 2. Multi-chunk shapes (cols > 64, non-multiples of 64)
    chunk_shapes = [
        (5, 65),    # 64 + 1
        (6, 100),   # 64 + 36
        (4, 172),   # 64 + 64 + 44
        (3, 195),   # 64 + 64 + 64 + 3
    ]
    for rows, cols in chunk_shapes:
        W = rng.integers(-128, 128, size=(rows, cols), dtype=np.int8)
        x = rng.integers(-128, 128, size=(cols,), dtype=np.int8)
        resp.mem[w_base : w_base + W.nbytes] = W.tobytes()
        resp.mem[x_base : x_base + x.nbytes] = x.tobytes()

        c = 0
        first = True
        while c < cols:
            n = min(64, cols - c)
            await run_mac(dut, w_base + c, x_base + c, y_base, rows, n, accum=(not first), stride=cols)
            c += n
            first = False

        got = np.frombuffer(resp.mem[y_base : y_base + rows * 4], dtype=np.int32)
        want = W.astype(np.int32) @ x.astype(np.int32)
        golden = tm.chunked_matvec_i8(W, x, vec_bytes=64)
        assert np.array_equal(got, want) and np.array_equal(got, golden), (
            f"chunked shape=({rows},{cols}) mismatch: got={got} want={want}"
        )

    # 3. Zero-dimension corner cases (rows==0 or cols==0 -> immediate done_evt, 0 mem requests)
    for rows, cols in [(0, 16), (8, 0), (0, 0)]:
        req_before = resp.req_count
        await run_mac(dut, w_base, x_base, y_base, rows, cols)
        assert resp.req_count == req_before

    resp.running = False
    await RisingEdge(dut.clk)
    task.kill()


@cocotb.test(timeout_time=20, timeout_unit="ms")
async def int32_wrap_and_extreme_int8_corners(dut):
    """Verify two's-complement 32-bit wrap on overflow/underflow and extreme -128 * -128 products."""
    await reset_dut(dut)
    resp = TensorMemResponder(dut, size=0x8000, seed=808, max_wait=0)
    task = cocotb.start_soon(resp.run())

    w_base, x_base, y_base = 0x0100, 0x1000, 0x2000
    cols = 64
    # 4 rows testing:
    # row 0: all -128 * -128 -> +16384 * 64 = +1048576, added to +0x7FFF_FF00 -> positive int32 wrap to negative!
    # row 1: all -128 * +127 -> -16256 * 64 = -1040384, added to -0x7FFF_FF00 -> negative int32 wrap to positive!
    # row 2: alternating +127 / -128 with y_init = +0x7FFF_FFFF -> exact +1 / -1 boundary crossings
    # row 3: all -128 * -128 without accumulate -> exact +1048576
    x = np.full((cols,), -128, dtype=np.int8)
    W = np.zeros((4, cols), dtype=np.int8)
    W[0, :] = -128
    W[1, :] = 127
    W[2, 0::2] = -128
    W[2, 1::2] = 127
    W[3, :] = -128

    y_init = np.array([0x7FFFFF00, -0x7FFFFF00, 0x7FFFFFFF, -12345], dtype=np.int32)
    resp.mem[w_base : w_base + W.nbytes] = W.tobytes()
    resp.mem[x_base : x_base + x.nbytes] = x.tobytes()
    resp.mem[y_base : y_base + y_init.nbytes] = y_init.tobytes()

    ref_mem = bytearray(resp.mem)
    tm.mac_run(ref_mem, w_base, x_base, y_base, rows=4, cols=cols, accumulate=True, w_stride=0)
    await run_mac(dut, w_base, x_base, y_base, rows=4, cols=cols, accum=True, stride=0)

    got = np.frombuffer(resp.mem[y_base : y_base + 16], dtype=np.int32)
    want = np.frombuffer(ref_mem[y_base : y_base + 16], dtype=np.int32)
    assert np.array_equal(got, want), f"int32 wrap mismatch: got={got.tolist()} want={want.tolist()}"
    # Explicitly assert wrap occurred (row 0 wrapped negative, row 1 wrapped positive)
    assert int(got[0]) < 0, f"expected positive wrap to negative on row 0, got {got[0]}"
    assert int(got[1]) > 0, f"expected negative wrap to positive on row 1, got {got[1]}"

    # Now row 3 only with accum=False to check pure -128 * -128 * 64 = +1048576
    await run_mac(dut, w_base + 3 * cols, x_base, y_base + 12, rows=1, cols=cols, accum=False, stride=0)
    val3 = struct.unpack_from("<i", resp.mem, y_base + 12)[0]
    assert val3 == 64 * 128 * 128, f"expected {64*128*128}, got {val3}"

    resp.running = False
    await RisingEdge(dut.clk)
    task.kill()
