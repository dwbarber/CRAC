import os
import cocotb
from cocotb.triggers import Timer, FallingEdge

@cocotb.test()
async def frames(dut):
    dut.btnC.value = 1
    dut.sw.value = int(os.environ.get("SW", "0"))
    await Timer(500, "ns")
    dut.btnC.value = 0
    for _ in range(3):
        await FallingEdge(dut.vs)
    await Timer(1, "us")
    led = int(dut.led.value)
    assert led & 0b0010, "led1 (locked) should be on"
    assert not (led & 0b0001), "led0: underrun seen"
