import os, random
import cocotb
from cocotb.triggers import Timer, RisingEdge, ReadOnly, NextTimeStep
from common.memport import MemPort

RAMA, RAMB, FLASH = 0x1000000, 0x1800000, 0x0

def flash_byte(a):
    return (a * 7 + (a >> 8)) & 0xFF

class P1(MemPort):
    def __init__(self, dut):
        super().__init__(dut, 0, 1)
    def _set(self, name, width, value):
        getattr(self.dut, "p1_" + name).value = value
    def _get(self, name, width=1):
        return int(getattr(self.dut, "p1_" + name).value)

async def start(dut):
    div = int(os.environ.get("DIV", "1"))
    dut.sck_div.value = div; dut.sample_dly.value = 3 if div == 1 else 6
    dut.flash_quad.value = 1; dut.soak_en.value = 0; dut.solo_b.value = 0; dut.probe_en.value = 0; dut.raw_go.value = 0
    dut.p1_req_valid.value = 0; dut.p1_req_we.value = 0; dut.p1_req_addr.value = 0
    dut.p1_req_len.value = 0; dut.p1_wdata.value = 0
    dut.rst_n.value = 0
    await Timer(100, "ns")
    dut.rst_n.value = 1
    while not int(dut.mem_ready.value):
        await Timer(1, "us")
    return div

def model_errors(dut):
    return int(dut.pmod.ram_a.err_total.value), int(dut.pmod.ram_b.err_total.value), int(dut.flash.err_total.value)

@cocotb.test(timeout_time=20, timeout_unit="ms")
async def init_and_directed(dut):
    await start(dut)
    assert int(dut.flash_jedec.value) == 0xEF4018
    assert int(dut.ram_a_id.value) == 0x0D5D and int(dut.ram_b_id.value) == 0x0D5D
    assert int(dut.flash_sr2.value) & 2
    dut._log.info(f"cap_eff {int(dut.cap_eff.value)}  JEDEC {int(dut.flash_jedec.value):06X}")
    p = P1(dut)
    rng = random.Random(3)
    shadow = {}
    for k in range(40):
        base = rng.choice((RAMA, RAMB))
        n = rng.choice((1, 5, 32, 33, 100, 256))
        off = rng.randrange(0, 0x8000)
        if k % 4 == 0:
            off = (off | 0x3FF) - n // 2           # straddle a 1 KiB page
        data = [rng.randrange(256) for _ in range(n)]
        await p.access(base + off, wbytes=data)
        for i, b in enumerate(data):
            shadow[base + off + i] = b
        got = await p.access(base + off, n=n)
        assert got == data, f"{base + off:#x} n={n}"
    # re-read everything written (no corruption from later traffic)
    for a in sorted(shadow)[::97]:
        assert (await p.access(a, n=1)) == [shadow[a]]
    for quad in (1, 0):
        dut.flash_quad.value = quad
        for a, n in ((0, 64), (0x777, 200)):
            got = await p.access(FLASH + a, n=n)
            assert got == [flash_byte(a + i) for i in range(n)], f"flash quad={quad} @{a:#x}"
    # raw port: flash JEDEC
    await RisingEdge(dut.clk)
    dut.raw_go.value = 1
    await RisingEdge(dut.clk)
    dut.raw_go.value = 0
    await Timer(200, "ns")
    while int(dut.raw_busy.value):
        await Timer(100, "ns")
    assert int(dut.raw_rx.value) & 0xFFFFFF == 0x1840EF          # byte0 = EF in [7:0]
    assert model_errors(dut) == (0, 0, 0), model_errors(dut)

@cocotb.test(timeout_time=60, timeout_unit="ms")
async def soak_with_scanout_probe(dut):
    div = await start(dut)
    dut.soak_en.value = 1; dut.probe_en.value = 1
    p = P1(dut)
    rng = random.Random(9)
    while int(dut.passes_a.value) < 2 or int(dut.passes_b.value) < 2:
        a = RAMA + 0x20000 + rng.randrange(0, 0x1000)
        data = [rng.randrange(256) for _ in range(rng.choice((16, 64)))]
        await p.access(a, wbytes=data)
        assert (await p.access(a, n=len(data))) == data
        # Fixed priority: P1 would starve P3/P4 if it re-requested inside every CS gap.
        # (On chip the raster on P1 stalls as soon as the feeder on P2 starves.)
        await Timer(rng.randrange(2, 10), "us")
    pa, ea, pb, eb = (int(getattr(dut, n).value) for n in ("passes_a", "errors_a", "passes_b", "errors_b"))
    lat, probes = int(dut.max_lat.value), int(dut.probes.value)
    dut._log.info(f"soak A {pa} passes {ea} errors, B {pb} passes {eb} errors; "
                  f"P0 probes {probes}, max request->first byte {lat} clk")
    with open("soak.txt", "w") as f:
        f.write(f"{pa} {ea} {pb} {eb} {probes} {lat}\n")
    assert ea == 0 and eb == 0
    assert model_errors(dut) == (0, 0, 0), model_errors(dut)
    # P0 waits at most one other sub-burst (32 B write, 8+64 SCK) + its own 14-SCK header
    assert lat <= div * 2 * (8 + 64 + 16 + 14) + 20, f"P0 latency {lat}"


@cocotb.test(timeout_time=20, timeout_unit="ms")
async def p4_alone(dut):
    """Regression: P4 as the only requester after it was last granted (round-robin wrap,
    rr_last + 4 overflowed 3 bits and deadlocked P4 in crac_core)."""
    await start(dut)
    dut.solo_b.value = 1; dut.soak_en.value = 1
    while int(dut.passes_b.value) < 2:
        await Timer(50, "us")
    assert int(dut.errors_b.value) == 0
