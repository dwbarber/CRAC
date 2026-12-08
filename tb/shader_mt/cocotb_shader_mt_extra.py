"""Deeper corner-case tests for compute_core MT_EN=1 (T6):
- Both threads hitting LSU simultaneously (contention telemetry + bit-exact output)
- One thread finishing while the other waits (both polarities + odd grid size)
- MT=1 vs MT=0 bit-exact on BOTH Mandelbrot (32x24) and Game of Life (8x8)
"""
import cocotb
from cocotb.triggers import FallingEdge, RisingEdge, Timer
from cracmodel import compute as cm
from cracmodel.csr import CSR


async def csr_write(dut, addr, data):
    await FallingEdge(dut.clk)
    dut.csr_addr.value = addr
    dut.csr_wdata.value = data & 0xFFFFFFFF
    dut.csr_wr.value = 1
    await RisingEdge(dut.clk)
    await FallingEdge(dut.clk)
    dut.csr_wr.value = 0


async def sram_write_bytes(dut, base, data: bytes):
    for i, b in enumerate(data):
        await FallingEdge(dut.clk)
        dut.tb_addr.value = (base + i) & 0x3FFF
        dut.tb_wdata.value = b & 0xFF
        dut.tb_we.value = 1
        await RisingEdge(dut.clk)
    await FallingEdge(dut.clk)
    dut.tb_we.value = 0


async def sram_read_bytes(dut, base, nbytes: int) -> bytes:
    out = bytearray(nbytes)
    await FallingEdge(dut.clk)
    dut.tb_we.value = 0
    for i in range(nbytes):
        dut.tb_addr.value = (base + i) & 0x3FFF
        await Timer(1, "ns")
        out[i] = int(dut.tb_rdata.value) & 0xFF
    return bytes(out)


async def reset_dut(dut):
    dut.rst_n.value = 0
    dut.csr_wr.value = 0
    dut.csr_addr.value = 0
    dut.csr_wdata.value = 0
    dut.tb_we.value = 0
    dut.tb_addr.value = 0
    dut.tb_wdata.value = 0
    for _ in range(4):
        await RisingEdge(dut.clk)
    dut.rst_n.value = 1
    await RisingEdge(dut.clk)


async def dispatch(dut, prog, w, h, base0, base1, mt_en: bool, args=(0, 0, 0, 0), max_cycles=500000):
    await csr_write(dut, CSR["COMP_PIDX"], 0)
    for ins in prog:
        await csr_write(dut, CSR["COMP_PDATA"], ins)
    await csr_write(dut, CSR["COMP_GRID"], ((h & 0xFFFF) << 16) | (w & 0xFFFF))
    await csr_write(dut, CSR["COMP_BASE0"], base0)
    await csr_write(dut, CSR["COMP_BASE1"], base1)
    await csr_write(dut, CSR["COMP_ARG01"], ((args[1] & 0xFFFF) << 16) | (args[0] & 0xFFFF))
    await csr_write(dut, CSR["COMP_ARG23"], ((args[3] & 0xFFFF) << 16) | (args[2] & 0xFFFF))
    ctrl = 0x4 | (0x8 if mt_en else 0) | 0x1
    await csr_write(dut, CSR["COMP_CTRL"], ctrl)

    for _ in range(max_cycles):
        await RisingEdge(dut.clk)
        await Timer(1, "ns")
        if int(dut.done_evt.value):
            break
    else:
        raise AssertionError(f"compute_core MT={mt_en} timed out")
    assert int(dut.busy.value) == 0
    return int(dut.cyc_busy.value), int(dut.cyc_stall.value), int(dut.cnt_both_lsu_wait.value)


@cocotb.test(timeout_time=60, timeout_unit="ms")
async def mt_simultaneous_lsu_contention(dut):
    """Both threads hit LSU back-to-back simultaneously: verify contention occurs & output is bit-exact."""
    await reset_dut(dut)
    base0, base1 = 0x0100, 0x0300
    w, h = 8, 4  # 32 threads
    src = bytes(((i * 53 + 17) & 0xFF) for i in range(64))
    await sram_write_bytes(dut, base0, src)

    # Heavy LSU-bound kernel: every thread immediately does LDG8, LDG8, ADD, STG8, LDG8, XOR, STG8
    # (forces thread 0 and thread 1 to collide on lsu_busy repeatedly!)
    prog = [
        cm.enc_mul(6, 1, 2, q412=False),     # r6 = ty * W
        cm.enc_alu(cm.ALU_ADD, 6, 6, 0),     # r6 = idx = ty*W + tx
        cm.enc_ldg8(4, 0, 6),                # r4 = BASE0[idx]
        cm.enc_addi(7, 6, 16),               # r7 = idx + 16
        cm.enc_ldg8(5, 0, 7),                # r5 = BASE0[idx + 16]
        cm.enc_alu(cm.ALU_ADD, 4, 4, 5),     # r4 = r4 + r5
        cm.enc_stg8(4, 1, 6),                # BASE1[idx] = r4
        cm.enc_ldg8(5, 1, 6),                # RAW reload BASE1[idx] (also stresses WC flush + MT!)
        cm.enc_alu(cm.ALU_XOR, 5, 5, 6),     # r5 ^= idx
        cm.enc_stg8(5, 1, 6),                # BASE1[idx] = r5
        cm.enc_exit(),
    ]

    ref = bytearray(0x4000)
    ref[base0 : base0 + len(src)] = src
    cm.run_dispatch(prog, ref, w, h, base0, base1)
    want = bytes(ref[base1 : base1 + w * h])

    await sram_write_bytes(dut, base1, bytes(w * h))
    c0, s0, w0 = await dispatch(dut, prog, w, h, base0, base1, mt_en=False)
    got0 = await sram_read_bytes(dut, base1, w * h)
    assert got0 == want, "MT=0 LSU contention kernel mismatch vs golden"
    assert w0 == 0, "MT=0 cannot have dual-thread LSU contention"

    await sram_write_bytes(dut, base1, bytes(w * h))
    c1, s1, w1 = await dispatch(dut, prog, w, h, base0, base1, mt_en=True)
    got1 = await sram_read_bytes(dut, base1, w * h)
    assert got1 == want and got1 == got0, "MT=1 LSU contention kernel mismatch vs MT=0 / golden"
    dut._log.info(f"LSU contention: 1T={c0} cyc, 2T={c1} cyc, dual_lsu_wait_cycles={w1}")
    assert w1 > 0, "expected both threads to genuinely contend for LSU simultaneously!"


@cocotb.test(timeout_time=60, timeout_unit="ms")
async def mt_asymmetric_thread_exit_and_odd_grid(dut):
    """One thread exits immediately while peer waits on LSU (both polarities) + odd 3x3 grid."""
    await reset_dut(dut)
    base0, base1 = 0x0500, 0x0700
    src = bytes(((i * 29 + 5) & 0xFF) for i in range(64))
    await sram_write_bytes(dut, base0, src)

    # Kernel: if ((tx & 1) == arg0) -> immediate EXIT (writes nothing);
    #         else -> 3 slow LDG8s, accumulate, STG8 to BASE1[idx]
    prog = [
        cm.enc_ldi(7, 1),                    # 0: r7 = 1
        cm.enc_alu(cm.ALU_AND, 7, 0, 7),     # 1: r7 = tx & 1
        cm.enc_cmp(cm.CMP_EQ, 7, 4),         # 2: (tx & 1) == arg0 ?
        cm.enc_br(cm.BR_TRUE, 13),           # 3: fast-exit thread!
        cm.enc_mul(6, 1, 2, q412=False),     # 4: r6 = ty * W
        cm.enc_alu(cm.ALU_ADD, 6, 6, 0),     # 5: r6 = idx
        cm.enc_ldg8(5, 0, 6),                # 6: r5 = BASE0[idx]
        cm.enc_addi(7, 6, 1),                # 7: r7 = idx + 1
        cm.enc_ldg8(7, 0, 7),                # 8: r7 = BASE0[idx + 1]
        cm.enc_alu(cm.ALU_ADD, 5, 5, 7),     # 9: r5 += r7
        cm.enc_addi(7, 6, 2),                # 10: r7 = idx + 2
        cm.enc_ldg8(7, 0, 7),                # 11: r7 = BASE0[idx + 2]
        cm.enc_alu(cm.ALU_ADD, 5, 5, 7),     # 12: wait - store before exit!
    ]
    # Cleanly include STG8 + EXIT:
    prog = [
        cm.enc_ldi(7, 1),                    # 0
        cm.enc_alu(cm.ALU_AND, 7, 0, 7),     # 1
        cm.enc_cmp(cm.CMP_EQ, 7, 4),         # 2
        cm.enc_br(cm.BR_TRUE, 14),           # 3: immediate exit
        cm.enc_mul(6, 1, 2, q412=False),     # 4
        cm.enc_alu(cm.ALU_ADD, 6, 6, 0),     # 5
        cm.enc_ldg8(5, 0, 6),                # 6
        cm.enc_addi(7, 6, 1),                # 7
        cm.enc_ldg8(7, 0, 7),                # 8
        cm.enc_alu(cm.ALU_ADD, 5, 5, 7),     # 9
        cm.enc_addi(7, 6, 2),                # 10
        cm.enc_ldg8(7, 0, 7),                # 11
        cm.enc_alu(cm.ALU_ADD, 5, 5, 7),     # 12
        cm.enc_stg8(5, 1, 6),                # 13
        cm.enc_exit(),                       # 14
    ]

    for w, h in [(8, 2), (3, 3)]:
        for fast_parity in (0, 1):
            sentinel = bytes([0xEE] * (w * h))
            ref = bytearray(0x4000)
            ref[base0 : base0 + len(src)] = src
            ref[base1 : base1 + w * h] = sentinel
            cm.run_dispatch(prog, ref, w, h, base0, base1, args=(fast_parity, 0, 0, 0))
            want = bytes(ref[base1 : base1 + w * h])

            await sram_write_bytes(dut, base1, sentinel)
            await dispatch(dut, prog, w, h, base0, base1, mt_en=False, args=(fast_parity, 0, 0, 0))
            got0 = await sram_read_bytes(dut, base1, w * h)

            await sram_write_bytes(dut, base1, sentinel)
            await dispatch(dut, prog, w, h, base0, base1, mt_en=True, args=(fast_parity, 0, 0, 0))
            got1 = await sram_read_bytes(dut, base1, w * h)

            assert got0 == want and got1 == want, (
                f"asymmetric exit grid={w}x{h} parity={fast_parity} mismatch"
            )


@cocotb.test(timeout_time=120, timeout_unit="ms")
async def mt1_vs_mt0_mandelbrot_and_life_bit_exact(dut):
    """MT=1 vs MT=0 bit-exact against golden model on BOTH Mandelbrot (32x24) and Game of Life (8x8)."""
    await reset_dut(dut)

    # 1. Mandelbrot 32x24
    w, h = 32, 24
    x0 = (-2 * 4096) & 0xFFFF
    y0 = (-int(1.2 * 4096)) & 0xFFFF
    dx = (3 * 4096) // w
    dy = (int(2.4 * 4096)) // h
    m_prog = cm.build_mandelbrot_kernel()
    m_ref = bytearray(w * h)
    cm.run_dispatch(m_prog, m_ref, w, h, 0, 0, args=(x0, y0, dx, dy))

    out0, out1 = 0x1000, 0x1800
    c_m0, s_m0, _ = await dispatch(dut, m_prog, w, h, out0, out0, mt_en=False, args=(x0, y0, dx, dy))
    got_m0 = await sram_read_bytes(dut, out0, w * h)
    c_m1, s_m1, _ = await dispatch(dut, m_prog, w, h, out1, out1, mt_en=True, args=(x0, y0, dx, dy))
    got_m1 = await sram_read_bytes(dut, out1, w * h)

    assert got_m0 == bytes(m_ref), "Mandelbrot MT=0 mismatch vs golden"
    assert got_m1 == bytes(m_ref) and got_m1 == got_m0, "Mandelbrot MT=1 mismatch vs MT=0 / golden"
    dut._log.info(f"Mandelbrot 32x24: 1T={c_m0} cyc (stall {s_m0}), 2T={c_m1} cyc (stall {s_m1})")

    # 2. Game of Life 8x8
    life_in = bytearray(64)
    for r, c in [(1, 2), (2, 3), (3, 1), (3, 2), (3, 3), (6, 4), (6, 5), (6, 6)]:
        life_in[r * 8 + c] = 1
    l_base, l_out0, l_out1 = 0x2000, 0x2100, 0x2200
    await sram_write_bytes(dut, l_base, bytes(life_in))

    l_prog = cm.build_life_kernel()
    l_ref = bytearray(128)
    l_ref[:64] = life_in
    cm.run_dispatch(l_prog, l_ref, 8, 8, 0, 64)
    l_want = bytes(l_ref[64:128])

    c_l0, s_l0, w_l0 = await dispatch(dut, l_prog, 8, 8, l_base, l_out0, mt_en=False)
    got_l0 = await sram_read_bytes(dut, l_out0, 64)
    c_l1, s_l1, w_l1 = await dispatch(dut, l_prog, 8, 8, l_base, l_out1, mt_en=True)
    got_l1 = await sram_read_bytes(dut, l_out1, 64)

    assert got_l0 == l_want, "Game of Life MT=0 mismatch vs golden"
    assert got_l1 == l_want and got_l1 == got_l0, "Game of Life MT=1 mismatch vs MT=0 / golden"
    speedup = c_l0 / max(1, c_l1)
    dut._log.info(f"Life 8x8: 1T={c_l0} cyc, 2T={c_l1} cyc, speedup={speedup:.3f}x, lsu_contention={w_l1} cyc")
    assert c_l1 < c_l0, f"expected MT=1 ({c_l1}) faster than MT=0 ({c_l0}) on Life"
