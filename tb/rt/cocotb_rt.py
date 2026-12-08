import os
import cocotb
from cocotb.triggers import FallingEdge, RisingEdge, Timer
from cracmodel.csr import CSR


async def csr_rw(dut, we, addr, wdata=0):
    await FallingEdge(dut.clk_core)
    dut.csr_req.value = 1
    dut.csr_we.value = we
    dut.csr_addr.value = addr
    dut.csr_wdata.value = wdata & 0xFFFFFFFF
    await Timer(1, "ns")
    while not int(dut.csr_gnt.value):
        await FallingEdge(dut.clk_core)
        await Timer(1, "ns")
    await RisingEdge(dut.clk_core)
    await FallingEdge(dut.clk_core)
    dut.csr_req.value = 0
    while not int(dut.csr_rvalid.value):
        await FallingEdge(dut.clk_core)
    return int(dut.csr_rdata.value)


@cocotb.test(timeout_time=30, timeout_unit="ms")
async def rt_trace_bvh_batch(dut):
    """Trace batch of primary, oblique, and shadow rays through BVH2 on rt_unit RTL."""
    dut.rst_n.value = 0
    dut.csr_req.value = 0
    dut.csr_we.value = 0
    dut.csr_addr.value = 0
    dut.csr_wdata.value = 0
    dut.dump_pulse.value = 0
    await Timer(200, "ns")
    dut.rst_n.value = 1
    while not int(dut.mem_ready.value):
        await Timer(1, "us")

    n_rays = int(os.environ["N_RAYS"])
    base = int(os.environ.get("RT_BASE", "0x1040000"), 0)   # RAM A, or RAM B (0x1840000) with BUS2
    await csr_rw(dut, 1, CSR["IRQ_EXT_EN"], 0x10)  # RT done IRQ = bit 4
    await csr_rw(dut, 1, CSR["RT_BVH_BASE"], base + 0x000)
    await csr_rw(dut, 1, CSR["RT_TRI_BASE"], base + 0x200)
    await csr_rw(dut, 1, CSR["RT_RAY_BASE"], base + 0x800)
    await csr_rw(dut, 1, CSR["RT_HIT_BASE"], base + 0x1000)
    await csr_rw(dut, 1, CSR["RT_COUNT"], n_rays)
    await csr_rw(dut, 1, CSR["RT_CTRL"], (8 << 16) | 0x1)  # t_min=8, go=1

    for _ in range(400):
        if int(dut.irq.value):
            break
        await Timer(5, "us")
    if not int(dut.irq.value):
        u = dut.dut.g_rt.u_rt
        st = int(u.st.value)
        ridx = int(u.ray_idx.value)
        sp = int(u.stk_sp.value)
        rc = await csr_rw(dut, 0, CSR["RT_CTRL"])
        ie = await csr_rw(dut, 0, CSR["IRQ_EXT_STATUS"])
        assert False, f"RT timeout: st={st} ray_idx={ridx} stk_sp={sp} RT_CTRL={rc:#x} IRQ_EXT={ie:#x}"
    assert (await csr_rw(dut, 0, CSR["IRQ_EXT_STATUS"]) & 0x10) == 0x10
    await csr_rw(dut, 1, CSR["RT_CTRL"], 0x4)
    await csr_rw(dut, 1, CSR["IRQ_EXT_STATUS"], 0x10)

    await FallingEdge(dut.clk_core)
    dut.dump_pulse.value = 1
    await RisingEdge(dut.clk_core)
    await FallingEdge(dut.clk_core)
    dut.dump_pulse.value = 0
    await Timer(100, "ns")
