import cocotb
from cocotb.triggers import FallingEdge, RisingEdge, Timer
from cracmodel import fixed, record
from cracmodel.csr import CSR


async def csr_rw(dut, we, addr, wdata=0):
    await FallingEdge(dut.clk_core)
    dut.csr_req.value = 1
    dut.csr_we.value = we
    dut.csr_addr.value = addr
    dut.csr_wdata.value = wdata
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
async def perf_core_matches_trace(dut):
    """Render one small triangle with PERF_CTRL auto_freeze=1 and verify CSR counts match HW trace."""
    dut.rst_n.value = 0
    dut.csr_req.value = 0
    dut.csr_we.value = 0
    dut.csr_addr.value = 0
    dut.csr_wdata.value = 0
    await Timer(200, "ns")
    dut.rst_n.value = 1
    while not int(dut.mem_ready.value):
        await Timer(1, "us")

    # Enable + clear + auto_freeze on frame_done
    await csr_rw(dut, 1, CSR["PERF_CTRL"], 0b111)
    assert await csr_rw(dut, 0, CSR["PERF_CTRL"]) == 0b0101

    # CTRL: run=1, scene_owner=1, scanout_en=0, clear_color_en=0, clear_z_en=0 (fast)
    await csr_rw(dut, 1, CSR["CTRL"], 0x00FF_0003)

    # Push one 20x20 flat triangle + END_FRAME
    h = record.Header(pal_base=5, z_test=False, z_write=False, tri_id=0)
    vs = [
        record.Vertex(fixed.s11_4(20), fixed.s11_4(20), 0, 0),
        record.Vertex(fixed.s11_4(40), fixed.s11_4(20), 0, 0),
        record.Vertex(fixed.s11_4(20), fixed.s11_4(40), 0, 0),
    ]
    for w in record.tri_words(h, vs) + [record.end_frame_word()]:
        await csr_rw(dut, 1, CSR["RASTER_PUSH"], w)

    # Wait until PERF_CTRL.frozen (bit 3) is set by frame_done
    for _ in range(500):
        ctrl = await csr_rw(dut, 0, CSR["PERF_CTRL"])
        if (ctrl >> 3) & 1:
            break
        await Timer(10, "us")
    assert (ctrl >> 3) & 1 == 1, "PERF_CTRL.frozen never asserted on frame_done"

    perf_raster = await csr_rw(dut, 0, CSR["PERF_RASTER_CYC"])
    perf_p1 = await csr_rw(dut, 0, CSR["PERF_LINK_P1"])
    raster_cyc = await csr_rw(dut, 0, CSR["RASTER_CYCLES"])
    mon_raster = int(dut.mon_raster.value)
    mon_p1 = int(dut.mon_p1.value)

    assert perf_raster > 0 and perf_p1 > 0
    assert perf_raster == mon_raster, f"PERF_RASTER_CYC {perf_raster} != monitor {mon_raster}"
    assert perf_p1 == mon_p1, f"PERF_LINK_P1 {perf_p1} != monitor {mon_p1}"
    # raster_top latches cycles <= cyc on S_END before clearing busy, so busy is high for cycles + 1 edges
    assert perf_raster == raster_cyc + 1, f"PERF_RASTER_CYC {perf_raster} != RASTER_CYCLES+1 {raster_cyc + 1}"
