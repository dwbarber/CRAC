"""Exhaustive opcode, branch, LSU write-combine, and 48-ins store tests for compute_core + compute_lsu (T3)."""
import random
import cocotb
from cocotb.triggers import FallingEdge, RisingEdge, Timer
from cracmodel import compute as cm
from cracmodel.csr import CSR


class ComputeMemResponder:
    """Fast behavioral mem-port responder recording burst history for LSU verification."""

    def __init__(self, dut, size=0x4000, seed=17, max_wait=1):
        self.dut = dut
        self.mem = bytearray(size)
        self.rng = random.Random(seed)
        self.max_wait = max_wait
        self.bursts = []  # list of (we, addr, length)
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
            self.bursts.append((we, addr, blen))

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
    dut.m_req_ready.value = 0
    dut.m_wready.value = 0
    dut.m_rvalid.value = 0
    dut.m_rdata.value = 0
    dut.m_done.value = 0
    for _ in range(4):
        await RisingEdge(dut.clk)
    dut.rst_n.value = 1
    await RisingEdge(dut.clk)


async def run_kernel(dut, prog, w, h, base0, base1, args=(0, 0, 0, 0), max_cycles=20000):
    await csr_write(dut, CSR["COMP_PIDX"], 0)
    for ins in prog:
        await csr_write(dut, CSR["COMP_PDATA"], ins)
    await csr_write(dut, CSR["COMP_GRID"], ((h & 0xFFFF) << 16) | (w & 0xFFFF))
    await csr_write(dut, CSR["COMP_BASE0"], base0)
    await csr_write(dut, CSR["COMP_BASE1"], base1)
    await csr_write(dut, CSR["COMP_ARG01"], ((args[1] & 0xFFFF) << 16) | (args[0] & 0xFFFF))
    await csr_write(dut, CSR["COMP_ARG23"], ((args[3] & 0xFFFF) << 16) | (args[2] & 0xFFFF))
    await csr_write(dut, CSR["COMP_CTRL"], 0x4 | 0x1)  # W1C done + go

    for _ in range(max_cycles):
        await RisingEdge(dut.clk)
        await Timer(1, "ns")
        if int(dut.done_evt.value):
            break
    else:
        raise AssertionError("compute_core timed out waiting for done_evt")
    assert int(dut.busy.value) == 0


def _store_u16_prog(reg_val, addr_reg, base_sel=1):
    """Emit instructions to store 16-bit reg_val as 2 bytes (lo, hi) at addr_reg, addr_reg+1 using r7 as scratch."""
    return [
        cm.enc_stg8(reg_val, base_sel, addr_reg),
        cm.enc_ldi(7, 8),
        cm.enc_alu(cm.ALU_SHR, 7, reg_val, 7),
        cm.enc_addi(addr_reg, addr_reg, 1),
        cm.enc_stg8(7, base_sel, addr_reg),
        cm.enc_addi(addr_reg, addr_reg, 1),
    ]


@cocotb.test(timeout_time=30, timeout_unit="ms")
async def all_opcodes_vs_golden(dut):
    """Test every opcode and sub-op individually against cracmodel.compute.run_dispatch."""
    await reset_dut(dut)
    resp = ComputeMemResponder(dut, size=0x4000, seed=101, max_wait=0)
    task = cocotb.start_soon(resp.run())

    base0, base1 = 0x0100, 0x0800

    # 1. ALU ops (all 8 sub-ops) across corner operand pairs (signed/unsigned/shift-edge)
    alu_pairs = [
        (0x1234, 0x0003),
        (0xFFFF, 0x0001),
        (0x8000, 0x000F),
        (0x8000, 0x0013),  # shift amount > 15 tests vb[3:0] masking
        (0x7FFF, 0x8000),
        (0xA55A, 0x0000),
    ]
    for sub in range(8):
        prog = [
            cm.enc_ldi(0, 0),
            cm.enc_alu(sub, 6, 4, 5),  # r6 = op(arg0, arg1)
            *_store_u16_prog(6, 0, base_sel=1),
            cm.enc_exit(),
        ]
        for a, b in alu_pairs:
            ref = bytearray(resp.mem)
            cm.run_dispatch(prog, ref, 1, 1, base0, base1, args=(a, b, 0, 0))
            await run_kernel(dut, prog, 1, 1, base0, base1, args=(a, b, 0, 0))
            assert resp.mem[base1 : base1 + 2] == ref[base1 : base1 + 2], (
                f"ALU sub={sub} a=0x{a:04x} b=0x{b:04x}: got={resp.mem[base1:base1+2].hex()} ref={ref[base1:base1+2].hex()}"
            )

    # 2. ADDI (-32, 0, +31), LDI (-256, 0, +255), LDIH (preserves low byte!)
    imm_prog = [
        cm.enc_ldi(0, 0),          # addr = 0
        cm.enc_addi(6, 4, -32),    # arg0 - 32
        *_store_u16_prog(6, 0),
        cm.enc_addi(6, 4, 31),     # arg0 + 31
        *_store_u16_prog(6, 0),
        cm.enc_ldi(6, -256),       # 0xFF00
        *_store_u16_prog(6, 0),
        cm.enc_ldi(6, 255),        # 0x00FF
        *_store_u16_prog(6, 0),
        cm.enc_ldih(6, 0xA5),      # 0xA5FF (low byte 0xFF preserved!)
        *_store_u16_prog(6, 0),
        cm.enc_ldi(6, 0x3C),
        cm.enc_ldih(6, 0x00),      # 0x003C
        *_store_u16_prog(6, 0),
        cm.enc_exit(),
    ]
    assert len(imm_prog) <= 48
    for a in (0x0000, 0x0010, 0x7FF0, 0x8000, 0xFFE5):
        ref = bytearray(resp.mem)
        cm.run_dispatch(imm_prog, ref, 1, 1, base0, base1, args=(a, 0, 0, 0))
        await run_kernel(dut, imm_prog, 1, 1, base0, base1, args=(a, 0, 0, 0))
        assert resp.mem[base1 : base1 + 12] == ref[base1 : base1 + 12], f"ADDI/LDI/LDIH mismatch for a=0x{a:04x}"

    # 3. MUL: both q412=False (low 16) and q412=True (signed [27:12])
    mul_prog = [
        cm.enc_ldi(0, 0),
        cm.enc_mul(6, 4, 5, q412=False),
        *_store_u16_prog(6, 0),
        cm.enc_mul(6, 4, 5, q412=True),
        *_store_u16_prog(6, 0),
        cm.enc_exit(),
    ]
    mul_pairs = [
        (0x1000, 0x1000),  # 1.0 * 1.0 = 1.0
        (0xF000, 0x2000),  # -1.0 * 2.0 = -2.0
        (0xE800, 0xE800),  # -1.5 * -1.5 = +2.25
        (0x8000, 0x8000),  # -8.0 * -8.0 (signed extreme)
        (0x7FFF, 0x7FFF),
        (0x1234, 0xABCD),
    ]
    for a, b in mul_pairs:
        ref = bytearray(resp.mem)
        cm.run_dispatch(mul_prog, ref, 1, 1, base0, base1, args=(a, b, 0, 0))
        await run_kernel(dut, mul_prog, 1, 1, base0, base1, args=(a, b, 0, 0))
        assert resp.mem[base1 : base1 + 4] == ref[base1 : base1 + 4], f"MUL mismatch a=0x{a:04x} b=0x{b:04x}"

    # 4. CMP (all 6 sub-ops) + BR (BR_TRUE, BR_FALSE, BR_ALWAYS, invalid ra=3)
    cmp_pairs = [
        (0x0000, 0x0000),
        (0x0001, 0x0002),
        (0x7FFF, 0x8000),  # signed: +32767 > -32768; unsigned: 0x7FFF < 0x8000
        (0x8000, 0x7FFF),
        (0xFFFF, 0x0000),  # signed: -1 < 0; unsigned: 65535 > 0
        (0xFFFF, 0xFFFF),
    ]
    for sub in range(6):
        # Program writes 2 bytes: [0] = 1 if BR_TRUE taken else 0, [1] = 1 if BR_FALSE taken else 0
        p = [
            cm.enc_ldi(0, 0),            # 0: addr = 0
            cm.enc_ldi(6, 0),            # 1: res_t = 0
            cm.enc_cmp(sub, 4, 5),       # 2: pred = cmp(arg0, arg1)
            cm.enc_br(cm.BR_TRUE, 5),    # 3: if pred goto 5
            cm.enc_br(cm.BR_ALWAYS, 6),  # 4: else goto 6
            cm.enc_ldi(6, 1),            # 5: res_t = 1
            cm.enc_stg8(6, 1, 0),        # 6: BASE1[0] = res_t
            cm.enc_ldi(6, 0),            # 7: res_f = 0
            cm.enc_br(cm.BR_FALSE, 10),  # 8: if !pred goto 10
            cm.enc_br(cm.BR_ALWAYS, 11), # 9: else goto 11
            cm.enc_ldi(6, 1),            # 10: res_f = 1
            cm.enc_addi(0, 0, 1),        # 11: addr = 1
            cm.enc_stg8(6, 1, 0),        # 12: BASE1[1] = res_f
            cm.enc_ldi(6, 0x55),         # 13: test invalid br cond (ra=3 -> never taken)
            cm.enc_br(3, 16),            # 14: ra=3 -> fall through
            cm.enc_ldi(6, 0xAA),         # 15: must execute!
            cm.enc_addi(0, 0, 1),        # 16: addr = 2
            cm.enc_stg8(6, 1, 0),        # 17: BASE1[2] = 0xAA
            cm.enc_exit(),               # 18
        ]
        for a, b in cmp_pairs:
            ref = bytearray(resp.mem)
            cm.run_dispatch(p, ref, 1, 1, base0, base1, args=(a, b, 0, 0))
            await run_kernel(dut, p, 1, 1, base0, base1, args=(a, b, 0, 0))
            assert resp.mem[base1 : base1 + 3] == ref[base1 : base1 + 3], (
                f"CMP/BR sub={sub} a=0x{a:04x} b=0x{b:04x}: got={resp.mem[base1:base1+3].hex()} ref={ref[base1:base1+3].hex()}"
            )
            assert resp.mem[base1 + 2] == 0xAA, "invalid BR cond ra=3 should not branch"

    # 5. LDG8 + STG8 on BOTH base0 (sub=0) and base1 (sub=1), verifying unsigned zero-extension
    resp.mem[base0 + 5] = 0xFE
    resp.mem[base1 + 9] = 0x81
    mem_prog = [
        cm.enc_ldi(0, 5),
        cm.enc_ldg8(6, 0, 0),      # r6 = BASE0[5] = 0x00FE (must zero-extend, NOT 0xFFFE!)
        cm.enc_ldi(0, 0),
        *_store_u16_prog(6, 0, base_sel=0),  # store 16-bit r6 to BASE0[0..1]
        cm.enc_ldi(0, 9),
        cm.enc_ldg8(6, 1, 0),      # r6 = BASE1[9] = 0x0081
        cm.enc_ldi(0, 2),
        *_store_u16_prog(6, 0, base_sel=1),  # store 16-bit r6 to BASE1[2..3]
        cm.enc_exit(),
    ]
    ref = bytearray(resp.mem)
    cm.run_dispatch(mem_prog, ref, 1, 1, base0, base1)
    await run_kernel(dut, mem_prog, 1, 1, base0, base1)
    assert resp.mem[base0 : base0 + 2] == bytes([0xFE, 0x00]) == ref[base0 : base0 + 2]
    assert resp.mem[base1 + 2 : base1 + 4] == bytes([0x81, 0x00]) == ref[base1 + 2 : base1 + 4]

    # 6. Zero-sized grid edge case (W=0 or H=0 -> immediate done_evt, 0 bursts)
    for gw, gh in [(0, 4), (4, 0), (0, 0)]:
        bursts_before = len(resp.bursts)
        await csr_write(dut, CSR["COMP_GRID"], (gh << 16) | gw)
        await FallingEdge(dut.clk)
        dut.csr_addr.value = CSR["COMP_CTRL"]
        dut.csr_wdata.value = 0x4 | 0x1
        dut.csr_wr.value = 1
        await RisingEdge(dut.clk)
        await Timer(1, "ns")
        assert int(dut.done_evt.value) == 1, f"zero grid ({gw}x{gh}) should assert done_evt immediately"
        assert int(dut.busy.value) == 0
        await FallingEdge(dut.clk)
        dut.csr_wr.value = 0
        assert len(resp.bursts) == bursts_before

    resp.running = False
    await RisingEdge(dut.clk)
    task.kill()


@cocotb.test(timeout_time=30, timeout_unit="ms")
async def lsu_partial_line_wc_flush_and_raw_hazard(dut):
    """Verify LSU write-combine buffer: partial-line flush on exit, 16B full-line split, miss flush, and RAW load hazard."""
    await reset_dut(dut)
    resp = ComputeMemResponder(dut, size=0x4000, seed=202, max_wait=1)
    task = cocotb.start_soon(resp.run())

    guard = 0xCC
    base0, base1 = 0x1000, 0x1200

    # 1. Partial-line WC flushes on kernel exit for lengths 1, 3, 7, 15, 16, 17, 33
    # Kernel: for i in 0..arg0-1: BASE1[i] = (i * 13 + 7) & 0xFF
    prog_seq = [
        cm.enc_ldi(0, 0),           # 0: i = 0
        cm.enc_ldi(1, 7),           # 1: val = 7
        cm.enc_cmp(cm.CMP_LTU, 0, 4),  # 2: i < N?
        cm.enc_br(cm.BR_FALSE, 8),  # 3: exit loop
        cm.enc_stg8(1, 1, 0),       # 4: BASE1[i] = val
        cm.enc_addi(0, 0, 1),       # 5: i++
        cm.enc_addi(1, 1, 13),      # 6: val += 13
        cm.enc_br(cm.BR_ALWAYS, 2), # 7: loop
        cm.enc_exit(),              # 8
    ]
    for n in (1, 3, 7, 15, 16, 17, 33):
        for a in range(base1 - 16, base1 + n + 16):
            resp.mem[a] = guard
        ref = bytearray(resp.mem)
        cm.run_dispatch(prog_seq, ref, 1, 1, base0, base1, args=(n, 0, 0, 0))
        resp.bursts.clear()
        await run_kernel(dut, prog_seq, 1, 1, base0, base1, args=(n, 0, 0, 0))

        assert resp.mem[base1 - 16 : base1 + n + 16] == ref[base1 - 16 : base1 + n + 16], f"WC flush mismatch n={n}"
        # Verify exact write-combine burst lengths!
        exp_lens = [16] * (n // 16) + ([n % 16] if (n % 16) else [])
        got_lens = [blen for we, addr, blen in resp.bursts if we == 1]
        assert got_lens == exp_lens, f"WC burst lengths for n={n}: got={got_lens}, expected={exp_lens}"

    # 2. Non-contiguous store miss flush + Store-then-Load RAW hazard (must flush dirty WC before LD8!)
    for a in range(base1, base1 + 64):
        resp.mem[a] = 0x11
    prog_raw = [
        cm.enc_ldi(0, 0),
        cm.enc_ldi(1, 0x42),
        cm.enc_stg8(1, 1, 0),       # BASE1[0] = 0x42 (in WC buf, dirty)
        cm.enc_ldi(0, 1),
        cm.enc_ldi(1, 0x99),
        cm.enc_stg8(1, 1, 0),       # BASE1[1] = 0x99 (WC hit, cnt=2)
        cm.enc_ldi(0, 10),
        cm.enc_ldi(1, 0x77),
        cm.enc_stg8(1, 1, 0),       # BASE1[10] = 0x77 (WC miss -> flushes [0..1], starts [10])
        cm.enc_ldi(0, 10),
        cm.enc_ldg8(2, 1, 0),       # LD BASE1[10] -> RAW hazard! must flush [10] BEFORE reading -> 0x77!
        cm.enc_ldi(0, 0),
        cm.enc_ldg8(3, 1, 0),       # LD BASE1[0] -> 0x42
        cm.enc_alu(cm.ALU_ADD, 2, 2, 3),  # 0x77 + 0x42 = 0xB9
        cm.enc_ldi(0, 20),
        cm.enc_stg8(2, 1, 0),       # BASE1[20] = 0xB9 (partial 1B flushed on exit)
        cm.enc_exit(),
    ]
    ref = bytearray(resp.mem)
    cm.run_dispatch(prog_raw, ref, 1, 1, base0, base1)
    resp.bursts.clear()
    await run_kernel(dut, prog_raw, 1, 1, base0, base1)
    assert resp.mem[base1 : base1 + 32] == ref[base1 : base1 + 32]
    assert resp.mem[base1 + 20] == 0xB9, f"RAW hazard failed: got 0x{resp.mem[base1+20]:02x}"
    # Burst sequence should be: WR(0,2), WR(10,1), RD(10,1), RD(0,1), WR(20,1)
    assert resp.bursts == [
        (1, base1 + 0, 2),
        (1, base1 + 10, 1),
        (0, base1 + 10, 1),
        (0, base1 + 0, 1),
        (1, base1 + 20, 1),
    ], f"unexpected LSU burst trace: {resp.bursts}"

    resp.running = False
    await RisingEdge(dut.clk)
    task.kill()


@cocotb.test(timeout_time=30, timeout_unit="ms")
async def full_48_instruction_program_store(dut):
    """Exercise all 48 slots (PC=0..47) of compute_core's program store, plus PC=48 implicit EXIT."""
    await reset_dut(dut)
    resp = ComputeMemResponder(dut, size=0x4000, seed=303, max_wait=0)
    task = cocotb.start_soon(resp.run())

    base0, base1 = 0x2000, 0x2100

    # 1. Exact 48-instruction program (PC=0..47) with explicit EXIT at PC=47,
    #    including a backward branch to PC=0? Let's do forward/backward + touch every single slot!
    #    r6 starts at 0, then 44 ADDI instructions (+1..+3), store at PC=46, EXIT at PC=47.
    prog48 = [cm.enc_ldi(6, 0), cm.enc_ldi(0, 0)]  # PC 0, 1
    for k in range(44):                            # PC 2..45 (44 instructions)
        prog48.append(cm.enc_addi(6, 6, (k % 5) + 1))
    prog48.append(cm.enc_stg8(6, 1, 0))            # PC 46
    prog48.append(cm.enc_exit())                   # PC 47
    assert len(prog48) == 48

    ref = bytearray(resp.mem)
    cm.run_dispatch(prog48, ref, 1, 1, base0, base1)
    await run_kernel(dut, prog48, 1, 1, base0, base1)
    assert resp.mem[base1] == ref[base1], f"48-ins prog mismatch: got 0x{resp.mem[base1]:02x} ref 0x{ref[base1]:02x}"

    # 2. Exact 48-instruction program with STG8 at PC=47 and NO explicit EXIT (PC=48 -> implicit 16'hF000 EXIT)
    prog48_falloff = [cm.enc_ldi(6, 10), cm.enc_ldi(0, 1)]  # PC 0, 1
    for k in range(45):                                     # PC 2..46
        prog48_falloff.append(cm.enc_addi(6, 6, 3))
    prog48_falloff.append(cm.enc_stg8(6, 1, 0))             # PC 47: BASE1[1] = (10 + 45*3) & 0xFF = 145
    assert len(prog48_falloff) == 48

    await run_kernel(dut, prog48_falloff, 1, 1, base0, base1)
    assert resp.mem[base1 + 1] == ((10 + 45 * 3) & 0xFF), (
        f"PC=47 store + PC=48 implicit EXIT failed: got {resp.mem[base1 + 1]}"
    )

    # 3. Backward branch to PC=0 edge case: loop incrementing r4 (initially 0) until r4 == 5
    #    PC 0: r4 = r4 + 1
    #    PC 1: cmp r4 < 5
    #    PC 2: br_true 0
    #    PC 3: stg8 r4 -> BASE1[2]
    #    PC 4: exit
    prog_br0 = [
        cm.enc_addi(4, 4, 1),          # 0
        cm.enc_ldi(5, 5),              # 1
        cm.enc_cmp(cm.CMP_LT, 4, 5),   # 2
        cm.enc_br(cm.BR_TRUE, 0),      # 3: branch back to PC=0
        cm.enc_ldi(0, 2),              # 4
        cm.enc_stg8(4, 1, 0),          # 5
        cm.enc_exit(),                 # 6
    ]
    ref = bytearray(resp.mem)
    cm.run_dispatch(prog_br0, ref, 1, 1, base0, base1, args=(0, 0, 0, 0))
    await run_kernel(dut, prog_br0, 1, 1, base0, base1, args=(0, 0, 0, 0))
    assert resp.mem[base1 + 2] == 5 == ref[base1 + 2]

    resp.running = False
    await RisingEdge(dut.clk)
    task.kill()


@cocotb.test(timeout_time=30, timeout_unit="ms")
async def program_store_locked_while_busy(dut):
    """COMP_PIDX / COMP_PDATA writes during a dispatch are ignored: the running kernel is not
    rewritten and PIDX is unchanged (the store is read-only while busy, like GRID/BASE/ARG)."""
    await reset_dut(dut)
    resp = ComputeMemResponder(dut, size=0x4000, seed=404, max_wait=1)
    task = cocotb.start_soon(resp.run())
    base0, base1 = 0x1000, 0x1000
    prog = [cm.enc_ldi(6, 0)] + [cm.enc_addi(6, 6, 3)] * 20 + [cm.enc_stg8(6, 1, 0), cm.enc_exit()]
    w, h = 16, 8
    await csr_write(dut, CSR["COMP_PIDX"], 0)
    for ins in prog:
        await csr_write(dut, CSR["COMP_PDATA"], ins)
    assert await csr_read(dut, CSR["COMP_PIDX"]) == len(prog)
    await csr_write(dut, CSR["COMP_GRID"], (h << 16) | w)
    await csr_write(dut, CSR["COMP_BASE0"], base0)
    await csr_write(dut, CSR["COMP_BASE1"], base1)
    await csr_write(dut, CSR["COMP_CTRL"], 0x4 | 0x1)
    for _ in range(20):
        await RisingEdge(dut.clk)
    assert int(dut.busy.value) == 1
    await csr_write(dut, CSR["COMP_PIDX"], 1)
    for _ in range(8):
        await csr_write(dut, CSR["COMP_PDATA"], cm.enc_addi(6, 6, -7))
    assert await csr_read(dut, CSR["COMP_PIDX"]) == len(prog), "PIDX changed while busy"
    for _ in range(50000):
        await RisingEdge(dut.clk)
        await Timer(1, "ns")
        if int(dut.done_evt.value):
            break
    else:
        raise AssertionError("compute_core timed out")
    want = bytearray(0x4000)
    cm.run_dispatch(prog, want, w, h, base0, base1, (0, 0, 0, 0))
    assert resp.mem[base1] == want[base1] == 60, (resp.mem[base1], want[base1])
    resp.running = False
    task.kill()
