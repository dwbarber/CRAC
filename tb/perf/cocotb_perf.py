import random
import cocotb
from cocotb.triggers import RisingEdge, Timer
from cracmodel.csr import CSR
from cracmodel.perf import PerfCounters, COUNTER_ADDRS


async def _tick(dut):
    await RisingEdge(dut.clk)
    await Timer(1, "ns")


@cocotb.test(timeout_time=5, timeout_unit="ms")
async def perf_matches_model(dut):
    """Randomized trace + auto_freeze + W1P clear bit-exact against PerfCounters golden model."""
    m = PerfCounters()
    dut.rst_n.value = 0
    dut.csr_wr.value = 0
    dut.csr_addr.value = CSR["PERF_CTRL"]
    dut.csr_wdata.value = 0
    dut.evt_raster_busy.value = 0
    dut.evt_geom_busy.value = 0
    dut.evt_tex_stall.value = 0
    dut.evt_shader_busy.value = 0
    dut.evt_link_busy.value = 0
    dut.evt_frame_done.value = 0
    await _tick(dut)
    await _tick(dut)
    dut.rst_n.value = 1
    await _tick(dut)

    rng = random.Random(42)

    async def check_all():
        for addr in (CSR["PERF_CTRL"], *COUNTER_ADDRS):
            dut.csr_addr.value = addr
            await Timer(1, "ns")
            got = int(dut.csr_rdata.value)
            want = m.read(addr)
            assert got == want, f"addr {addr:#x}: got {got} != want {want}"

    await check_all()

    # Phase 1: disabled (events must not count)
    for _ in range(10):
        ev = [rng.randrange(2) for _ in range(9)]
        dut.evt_raster_busy.value = ev[0]
        dut.evt_geom_busy.value = ev[1]
        dut.evt_tex_stall.value = ev[2]
        dut.evt_shader_busy.value = ev[3]
        dut.evt_link_busy.value = sum(ev[4 + i] << i for i in range(5))
        dut.evt_frame_done.value = rng.randrange(2)
        m.step(ev, frame_done=int(dut.evt_frame_done.value))
        await _tick(dut)
    await check_all()

    # Phase 2: enable + auto_freeze, run random events until frame_done freezes counters
    dut.csr_wr.value = 1
    dut.csr_addr.value = CSR["PERF_CTRL"]
    dut.csr_wdata.value = 0b101
    m.step([0] * 9, wr=1, wdata=0b101)
    await _tick(dut)
    dut.csr_wr.value = 0
    await check_all()

    for cyc in range(80):
        ev = [rng.randrange(2) for _ in range(9)]
        fd = 1 if cyc == 45 else 0
        dut.evt_raster_busy.value = ev[0]
        dut.evt_geom_busy.value = ev[1]
        dut.evt_tex_stall.value = ev[2]
        dut.evt_shader_busy.value = ev[3]
        dut.evt_link_busy.value = sum(ev[4 + i] << i for i in range(5))
        dut.evt_frame_done.value = fd
        m.step(ev, frame_done=fd)
        await _tick(dut)
        if cyc in (10, 44, 45, 46, 79):
            await check_all()

    # Verify frozen bit is set after cyc 45 and remained frozen through cyc 79
    assert (m.read(CSR["PERF_CTRL"]) >> 3) & 1 == 1
    assert m.read(CSR["PERF_RASTER_CYC"]) > 0

    # Phase 3: W1P clear while enabled
    dut.csr_wr.value = 1
    dut.csr_addr.value = CSR["PERF_CTRL"]
    dut.csr_wdata.value = 0b011
    m.step([0] * 9, wr=1, wdata=0b011)
    await _tick(dut)
    dut.csr_wr.value = 0
    await check_all()
    assert all(m.read(a) == 0 for a in COUNTER_ADDRS)
