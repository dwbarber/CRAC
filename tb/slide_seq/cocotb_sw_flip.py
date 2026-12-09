"""sw_flip: one pulse per debounced flip (both directions), none at power-up, bounces ignored."""
import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, RisingEdge


async def count_pulses(dut, cycles):
    n = 0
    for _ in range(cycles):
        await RisingEdge(dut.clk)
        n += int(dut.pulse.value)
    return n


@cocotb.test()
async def test_sw_flip(dut):
    cocotb.start_soon(Clock(dut.clk, 20, "ns").start())
    dut.sw.value = 1                                   # switch left up before power-up
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 3)
    dut.rst_n.value = 1
    assert await count_pulses(dut, 200) == 0, "switch already up at power-up must not fire"
    dut.sw.value = 0                                   # flip down
    assert await count_pulses(dut, 200) == 1
    for _ in range(5):                                 # bounces shorter than CYC
        dut.sw.value = 1
        await ClockCycles(dut.clk, 5)
        dut.sw.value = 0
        await ClockCycles(dut.clk, 5)
    assert await count_pulses(dut, 200) == 0, "bounce fired"
    dut.sw.value = 1                                   # flip up
    assert await count_pulses(dut, 200) == 1
    dut._log.info("sw_flip OK")
