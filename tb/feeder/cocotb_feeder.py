import os
import cocotb
from cocotb.triggers import Timer, RisingEdge

async def at_frames(dut, n):
    while int(dut.nframes.value) < n:
        await Timer(1, "us")

async def pulse(dut, sig):
    await RisingEdge(dut.clk); getattr(dut, sig).value = 1
    await RisingEdge(dut.clk); getattr(dut, sig).value = 0

@cocotb.test(timeout_time=50, timeout_unit="ms")
async def scenario(dut):
    sc = os.environ["SCENARIO"]
    for s in ("en", "pause", "step", "next_anim", "restart"):
        getattr(dut, s).value = 0
    dut.rst_n.value = 0
    await Timer(100, "ns"); dut.rst_n.value = 1; dut.en.value = 1
    if sc == "loop":
        await at_frames(dut, 8)
    elif sc == "next":
        await at_frames(dut, 1); await pulse(dut, "next_anim")       # during A1
        await at_frames(dut, 5); await pulse(dut, "next_anim")       # during B: wraps to A (B is last)
        await at_frames(dut, 9)
    elif sc == "pause":
        await at_frames(dut, 1); dut.pause.value = 1                  # A1 then repeats
        await at_frames(dut, 4); await pulse(dut, "step")             # step lets one frame through
        await at_frames(dut, 7); dut.pause.value = 0
        await at_frames(dut, 10)
    elif sc == "restart":
        await at_frames(dut, 1); await pulse(dut, "next_anim")       # into B ...
        await at_frames(dut, 3); await pulse(dut, "restart")         # ... restart while B1 streams -> A0
        await at_frames(dut, 7)
