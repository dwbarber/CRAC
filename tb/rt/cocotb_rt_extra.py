"""Cocotb driver for standalone rt_unit corner-case, deep-BVH overflow, and 500-ray batch tests (T5)."""
import json
from pathlib import Path
import cocotb
from cocotb.triggers import FallingEdge, RisingEdge, Timer
from cracmodel.csr import CSR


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


@cocotb.test(timeout_time=120, timeout_unit="ms")
async def rt_extra_jobs(dut):
    """Execute all RT jobs from rt_jobs.json, verify done_evt + ovf_cnt, then dump SRAM."""
    dut.rst_n.value = 0
    dut.csr_wr.value = 0
    dut.csr_addr.value = 0
    dut.csr_wdata.value = 0
    dut.dump_pulse.value = 0
    for _ in range(4):
        await RisingEdge(dut.clk)
    dut.rst_n.value = 1
    await RisingEdge(dut.clk)

    jobs = json.loads(Path("rt_jobs.json").read_text())
    for job in jobs:
        name = job["name"]
        await csr_write(dut, CSR["RT_BVH_BASE"], job["bvh_base"])
        await csr_write(dut, CSR["RT_TRI_BASE"], job["tri_base"])
        await csr_write(dut, CSR["RT_RAY_BASE"], job["ray_base"])
        await csr_write(dut, CSR["RT_HIT_BASE"], job["hit_base"])
        await csr_write(dut, CSR["RT_COUNT"], job["count"])
        t_min = job["t_min"]
        await csr_write(dut, CSR["RT_CTRL"], ((t_min & 0xFFFF) << 16) | 0x4 | 0x1)

        # Wait for done_evt
        for _ in range(2_000_000):
            await RisingEdge(dut.clk)
            await Timer(1, "ns")
            if int(dut.done_evt.value):
                break
        else:
            raise AssertionError(f"RT job '{name}' timed out!")

        assert int(dut.busy.value) == 0
        ctrl = await csr_read(dut, CSR["RT_CTRL"])
        assert (ctrl & 0x4) == 0x4, f"RT job '{name}': done flag not set (ctrl=0x{ctrl:x})"
        ovf_got = (ctrl >> 8) & 0xFF
        ovf_want = min(255, job["expected_ovf"])
        dut._log.info(f"RT job '{name}': rays={job['count']} ovf={ovf_got} (want {ovf_want})")
        assert ovf_got == ovf_want, f"RT job '{name}': ovf_cnt={ovf_got} != expected {ovf_want}"

    await FallingEdge(dut.clk)
    dut.dump_pulse.value = 1
    await RisingEdge(dut.clk)
    await FallingEdge(dut.clk)
    dut.dump_pulse.value = 0
    await RisingEdge(dut.clk)
