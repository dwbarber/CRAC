"""async_fifo: random push/pop across two clocks. Checks:
data order, no loss, wr_level >= true occupancy (conservative), never full above DEPTH."""
import os, random
import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, Timer, ReadOnly, NextTimeStep

@cocotb.test()
async def random_traffic(dut):
    wper, rper = int(os.environ["WPER"]), int(os.environ["RPER"])
    cocotb.start_soon(Clock(dut.wclk, wper, "ps").start())
    if os.environ.get("SAME") != "1":
        cocotb.start_soon(Clock(dut.rclk_in, rper, "ps").start(start_high=False))
    else:
        dut.rclk_in.value = 0
    dut.wrst_n.value = 0; dut.rrst_n.value = 0; dut.wr_en.value = 0; dut.rd_en.value = 0; dut.wdata.value = 0
    await Timer(5 * max(wper, rper), "ps")
    dut.wrst_n.value = 1; dut.rrst_n.value = 1
    sent, got = [], []
    rng = random.Random(int(os.environ.get("SEED", "1")))
    N = 3000
    state = {"pushed": 0, "popped": 0}

    async def writer():
        k = 0
        while k < N:
            await RisingEdge(dut.wclk)
            await ReadOnly()
            full = int(dut.full.value)
            lvl = int(dut.wr_level.value)
            true_occ = state["pushed"] - state["popped"]
            assert lvl >= true_occ, f"wr_level {lvl} < true occupancy {true_occ}"
            assert lvl <= 64
            await NextTimeStep()
            go = (not full) and rng.random() < 0.6
            dut.wr_en.value = int(go)
            if go:
                dut.wdata.value = k & 0xFF
                sent.append(k & 0xFF); k += 1
                state["pushed"] += 1
        await RisingEdge(dut.wclk)
        dut.wr_en.value = 0

    async def reader():
        while len(got) < N:
            await RisingEdge(dut.rclk if os.environ.get('SAME') != '1' else dut.wclk)
            await ReadOnly()
            empty = int(dut.empty.value)
            data = int(dut.rdata.value) if not empty else None
            await NextTimeStep()
            go = (not empty) and rng.random() < 0.5
            dut.rd_en.value = int(go)
            if go:
                got.append(data)
                state["popped"] += 1   # counted at decision; pop happens at the next edge

    w = cocotb.start_soon(writer())
    await reader()
    await w
    assert got == sent
