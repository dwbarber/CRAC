import random
import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, ReadOnly, NextTimeStep
from cracmodel.raster import tdiv, sat32

@cocotb.test()
async def random_divisions(dut):
    cocotb.start_soon(Clock(dut.clk, 10, "ns").start())
    dut.rst_n.value = 0; dut.start.value = 0; dut.num.value = 0; dut.den.value = 1
    await RisingEdge(dut.clk); dut.rst_n.value = 1
    rng = random.Random(4)
    cases = [(0, 1), (1, 1), (-1, 1), (-(1 << 51), 1), ((1 << 51) - 1, 1), (7, 2), (-7, 2), ((1 << 31) * 5, 5),
             (-(1 << 31) * 5, 5), (((1 << 31) - 1) * 3, 3), (-((1 << 31) + 1) * 3, 3)]
    for _ in range(300):
        d = rng.randrange(1, 1 << rng.choice((4, 20, 35)))
        n = rng.randrange(-(1 << 51), 1 << 51) >> rng.randrange(0, 50)
        cases.append((n, d))
    for n, d in cases:
        await RisingEdge(dut.clk)
        dut.num.value = n & ((1 << 52) - 1); dut.den.value = d; dut.start.value = 1
        await RisingEdge(dut.clk); dut.start.value = 0
        while True:
            await ReadOnly()
            if not int(dut.busy.value): break
            await RisingEdge(dut.clk)
        q = dut.q.value.signed_integer
        assert q == sat32(tdiv(n, d)), f"{n}/{d}: {q} != {sat32(tdiv(n, d))}"
        await NextTimeStep()
