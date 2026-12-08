"""crac_csr IRQ_STATUS: a W1C on the same clock as a new vsync / frame_done / underrun event keeps the
new event (the acknowledge only clears what was already pending)."""
import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, RisingEdge, Timer

IRQ_STATUS = 0x010
OUTS = ("clk", "rst_n", "req", "gnt", "we", "addr", "wdata", "rvalid", "rdata")


async def write(dut, addr, data, evt=0):
    """Single-cycle CSR write; evt (bit0 vsync, bit1 frame_done, bit2 underrun) pulses on the grant edge."""
    await FallingEdge(dut.clk)
    dut.req.value = 1
    dut.we.value = 1
    dut.addr.value = addr
    dut.wdata.value = data
    await Timer(1, "ns")
    assert int(dut.gnt.value) == 1
    dut.evt_vsync.value = evt & 1
    dut.evt_frame_done.value = (evt >> 1) & 1
    dut.evt_underrun.value = (evt >> 2) & 1
    await RisingEdge(dut.clk)
    await FallingEdge(dut.clk)
    dut.req.value = 0
    dut.evt_vsync.value = 0
    dut.evt_frame_done.value = 0
    dut.evt_underrun.value = 0


async def pulse(dut, evt):
    await FallingEdge(dut.clk)
    dut.evt_vsync.value = evt & 1
    dut.evt_frame_done.value = (evt >> 1) & 1
    dut.evt_underrun.value = (evt >> 2) & 1
    await FallingEdge(dut.clk)
    dut.evt_vsync.value = 0
    dut.evt_frame_done.value = 0
    dut.evt_underrun.value = 0


def status(dut):
    return int(dut.irq_status.value) & 7


@cocotb.test(timeout_time=1, timeout_unit="ms")
async def w1c_keeps_new_event(dut):
    cocotb.start_soon(Clock(dut.clk, 20, "ns").start())
    for sig in ("req", "we", "addr", "wdata", "evt_vsync", "evt_frame_done", "evt_underrun", "push_ready",
                "perf_rdata", "anim_rdata", "status", "underrun_count", "raster_cycles", "cap_eff", "flash_jedec",
                "flash_sr1", "flash_sr2", "ram_a_id", "ram_b_id", "p3_wr_ack", "p3_rd_ack", "p3_rd_data", "p3_busy",
                "raw_rx", "raw_busy", "ext_rdata"):
        getattr(dut, sig).value = 0
    dut.rst_n.value = 0
    await Timer(100, "ns")
    dut.rst_n.value = 1
    await pulse(dut, 0b001)                      # vsync pending
    assert status(dut) == 0b001
    await write(dut, IRQ_STATUS, 0b001, evt=0b010)   # ack vsync while frame_done arrives
    await Timer(1, "ns")
    assert status(dut) == 0b010, f"frame_done lost or vsync not cleared: {status(dut):03b}"
    await write(dut, IRQ_STATUS, 0b010, evt=0b010)   # ack frame_done while the next frame_done arrives
    await Timer(1, "ns")
    assert status(dut) == 0b010, f"new frame_done dropped by the W1C: {status(dut):03b}"
    await write(dut, IRQ_STATUS, 0b111)
    await Timer(1, "ns")
    assert status(dut) == 0
