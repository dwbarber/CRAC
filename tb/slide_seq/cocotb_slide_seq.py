"""slide_seq: scripts from the ROM must produce exactly the CSR traffic of the Python reference executor
(standalone.run_script) against the same fake slave; buttons clamp and coalesce; RESET pulses core_rst and
waits for boot; WAITCLR times out; DELAY waits."""
import json
import os
import random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge, RisingEdge

import standalone as sa
from slide_ref import MARK, FakeCsr


class Bench:
    def __init__(self, dut):
        self.dut = dut
        self.csr = FakeCsr()
        self.rng = random.Random(7)
        self.rst_cycles = 0
        self.boot_delay = 0

    async def slave(self):
        d = self.dut
        while True:
            await FallingEdge(d.clk)
            if d.core_rst.value == 1:
                self.rst_cycles += 1
                d.boot_done.value = 0
                self.csr.reset()
                self.boot_delay = 200
                continue
            if self.boot_delay:
                self.boot_delay -= 1
                if self.boot_delay == 0:
                    d.boot_done.value = 1
            if d.req.value != 1:
                continue
            for _ in range(self.rng.randint(0, 2)):
                await FallingEdge(d.clk)
            a, we, wd = int(d.addr.value), int(d.we.value), int(d.wdata.value)
            d.gnt.value = 1
            await FallingEdge(d.clk)
            d.gnt.value = 0
            rdv = 0
            if we:
                self.csr.wr(a, wd)
            else:
                rdv = self.csr.rd(a)
            for _ in range(self.rng.randint(0, 2)):
                await FallingEdge(d.clk)
            d.rdata.value = rdv
            d.rvalid.value = 1
            await FallingEdge(d.clk)
            d.rvalid.value = 0

    async def press(self, sig):
        await FallingEdge(self.dut.clk)
        sig.value = 1
        await FallingEdge(self.dut.clk)
        sig.value = 0

    async def wait_shown(self, n, limit=200_000):
        d = self.dut
        for _ in range(limit):
            await RisingEdge(d.clk)
            if d.shown.value == 1 and int(d.cur.value) == n and d.busy.value == 0:
                return
        raise AssertionError(f"slide {n} not shown (cur={int(d.cur.value)}, shown={d.shown.value})")


def reference(rom, n, csr):
    sa.run_script(csr, rom, rom[1 + n])
    return csr.log


@cocotb.test()
async def test_slide_seq(dut):
    rom = json.loads(open(os.environ["SLIDE_ROM_JSON"]).read())
    b = Bench(dut)
    cocotb.start_soon(Clock(dut.clk, 20, "ns").start())
    for s in (dut.next_p, dut.prev_p, dut.mem_ready, dut.boot_done, dut.gnt, dut.rvalid):
        s.value = 0
    dut.rdata.value = 0
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 5)
    dut.rst_n.value = 1
    cocotb.start_soon(b.slave())

    # 1) nothing before boot, then slide 1 (index 0) plays exactly like the reference
    await ClockCycles(dut.clk, 50)
    assert not b.csr.log, "CSR traffic before boot_done"
    dut.mem_ready.value = 1
    dut.boot_done.value = 1
    await b.wait_shown(0)
    ref = FakeCsr()
    want = [(sa.R["PORT3_ADDR"], sa.ROM_FLASH)] + reference(rom, 0, ref)   # ROM probe: no "SLID" -> built-in
    assert b.csr.log == want, f"slide 0 writes differ:\n rtl={b.csr.log[:12]}\n ref={want[:12]}"
    assert b.csr.regs[sa.R["FB0_BASE"]] == sa.FLASH_BASE and b.csr.regs[sa.R["FB1_BASE"]] == sa.FLASH_BASE
    assert b.csr.regs[sa.R["CTRL"]] == sa.CTRL_STOP
    assert b.csr.regs[MARK] == 1
    dut._log.info(f"slide 0: {len(want)} writes match the reference")

    # 2) next -> live slide: RESET holds core_rst, waits for boot_done, then continues the script
    b.csr.log.clear()
    await b.press(dut.next_p)
    await b.wait_shown(1)
    assert b.rst_cycles >= 16, f"core_rst held {b.rst_cycles} cycles"
    assert b.csr.log == [(MARK, 2)], b.csr.log

    # 3) next -> still slide with SCANOUT_CFG, starting from the live state (geometry drain path)
    b.csr.log.clear()
    pre = FakeCsr(); pre.regs = dict(b.csr.regs); pre.vs = b.csr.vs
    await b.press(dut.next_p)
    await b.wait_shown(2)
    want = reference(rom, 2, pre)
    assert b.csr.log == want, f"slide 2 writes differ:\n rtl={b.csr.log[:12]}\n ref={want[:12]}"
    assert (sa.R["SCANOUT_CFG"], 0x3010) in b.csr.log
    assert b.csr.regs[sa.R["FB0_BASE"]] == sa.FLASH_BASE + sa.SLOT

    # 4) timeout + delay slide; then next at the last slide clamps
    b.csr.log.clear()
    await b.press(dut.next_p)
    t0 = cocotb.utils.get_sim_time("ns")
    await b.wait_shown(3)
    dt = (cocotb.utils.get_sim_time("ns") - t0) / 20
    assert b.csr.log == [(MARK, 7), (MARK, 9)], b.csr.log
    assert dt >= 4096 + 300, f"timeout + delay took only {dt} cycles"
    # 4b) next -> COPY slide: two destinations then one, word for word as the reference, then the flush
    b.csr.log.clear()
    pre = FakeCsr(); pre.regs = dict(b.csr.regs); pre.mem = dict(b.csr.mem); pre.vs = b.csr.vs
    await b.press(dut.next_p)
    await b.wait_shown(4)
    want = reference(rom, 4, pre)
    assert b.csr.log == want, f"COPY writes differ:\n rtl={b.csr.log[:14]}\n ref={want[:14]}"
    for k in range(10):
        assert b.csr.mem[0x120_0000 + 4 * k] == 0x1000_0000 + k == b.csr.mem[0x121_0000 + 4 * k]
    for k in range(3):
        assert b.csr.mem[0x104_0000 + 4 * k] == 0x1000_0000 + 16 + k
    assert b.csr.regs[MARK] == 0xC
    # next at the last slide clamps
    b.csr.log.clear()
    await b.press(dut.next_p)
    await ClockCycles(dut.clk, 200)
    assert int(dut.cur.value) == 4 and dut.busy.value == 0 and not b.csr.log, "next past the end must clamp"

    # 5) five fast 'prev' presses coalesce: clamps at slide 0, which is shown last
    for _ in range(5):
        await b.press(dut.prev_p)
    await b.wait_shown(0, limit=400_000)
    await ClockCycles(dut.clk, 500)
    assert int(dut.cur.value) == 0 and dut.busy.value == 0
    assert b.csr.log[-1] == (MARK, 1)
    dut._log.info("buttons, RESET, timeout, delay, clamp and coalescing OK")


@cocotb.test()
async def test_rom_from_flash(dut):
    """With a "SLID" image at ROM_FLASH the sequencer runs the flash scripts, not the built-in ROM."""
    img = json.loads(open(os.environ["SLIDE_ROM_JSON"].replace("rom.json", "rom_flash.json")).read())
    b = Bench(dut)
    for k, w in enumerate(img):
        b.csr.mem[sa.ROM_FLASH + 4 * k] = w
    cocotb.start_soon(Clock(dut.clk, 20, "ns").start())
    for s in (dut.next_p, dut.prev_p, dut.gnt, dut.rvalid):
        s.value = 0
    dut.mem_ready.value = 1
    dut.boot_done.value = 1
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 5)
    dut.rst_n.value = 1
    cocotb.start_soon(b.slave())
    await b.wait_shown(0)
    assert b.csr.regs.get(MARK) == 0x55, b.csr.log[-4:]
    await b.press(dut.next_p)
    await b.wait_shown(1)
    assert b.csr.regs.get(MARK) == 0x66
    await b.press(dut.next_p)
    await ClockCycles(dut.clk, 200)
    assert int(dut.cur.value) == 1, "flash ROM has 2 slides: next must clamp at 1"
    dut._log.info("ROM reloaded from flash")
