"""sync2: output follows input after exactly 2 destination clocks; reset value holds."""
import random
import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, FallingEdge, Timer, ReadOnly

@cocotb.test()
async def two_cycle_latency(dut):
    cocotb.start_soon(Clock(dut.clk, 20, "ns").start())
    dut.rst_n.value = 0; dut.d.value = 0
    await Timer(50, "ns")
    await ReadOnly()
    assert int(dut.q.value) == 0
    await RisingEdge(dut.clk); dut.rst_n.value = 1
    hist = [0, 0]
    rng = random.Random(1)
    for _ in range(200):
        v = rng.randrange(16)
        dut.d.value = v
        await RisingEdge(dut.clk)
        hist.append(v)
        await ReadOnly()
        assert int(dut.q.value) == hist[-2], f"q={int(dut.q.value)} expected {hist[-2]}"
        await FallingEdge(dut.clk)               # leave the read-only phase before driving d
