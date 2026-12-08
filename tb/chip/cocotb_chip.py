import os
import cocotb
from cocotb.triggers import Timer

HALF = int(os.environ.get("SPI_HALF", "200"))   # ns: 2.5 MHz SPI by default

class Spi:
    def __init__(self, dut):
        self.d = dut
        dut.spi_sck.value = 0; dut.spi_cs_n.value = 1; dut.spi_mosi.value = 0

    async def xfer(self, out_bytes, nin=0):
        d = self.d
        d.spi_cs_n.value = 0
        await Timer(HALF, "ns")
        inb = []
        for b in list(out_bytes) + [0] * nin:
            v = 0
            for i in range(7, -1, -1):
                d.spi_mosi.value = (b >> i) & 1
                await Timer(HALF, "ns"); d.spi_sck.value = 1
                v = (v << 1) | int(d.spi_miso.value)
                await Timer(HALF, "ns"); d.spi_sck.value = 0
            inb.append(v)
        await Timer(HALF, "ns")
        d.spi_cs_n.value = 1
        await Timer(4 * HALF, "ns")
        return inb[len(out_bytes):]

    async def write(self, a, v):
        await self.xfer([0x80 | (a >> 8), a & 0xFF, v >> 24, (v >> 16) & 0xFF, (v >> 8) & 0xFF, v & 0xFF])

    async def read(self, a, maxwait=16):
        r = await self.xfer([a >> 8, a & 0xFF], maxwait + 5)
        k = r.index(0xA5)                        # zeros while in flight, then the marker
        return int.from_bytes(bytes(r[k + 1:k + 5]), "big")

def model_errors(dut):
    return int(dut.pmod.ram_a.err_total.value), int(dut.pmod.ram_b.err_total.value), int(dut.flash.err_total.value)

async def reset(dut, buttons=0, connected=1):
    dut.pad_buttons.value = buttons; dut.pad_connected.value = connected
    spi = Spi(dut)
    dut.rst_n.value = 0
    await Timer(300, "ns"); dut.rst_n.value = 1
    return spi

async def wait_boot(spi):
    while True:
        await Timer(20, "us")
        st = await spi.read(0x224)               # BOOT_STATUS
        if st & 1:
            return st

@cocotb.test(timeout_time=10, timeout_unit="ms")
async def spi_regs(dut):
    """Blank flash: boot error 1 + colour bars; SPI host reads/writes CSRs; the pad is read."""
    spi = await reset(dut, buttons=0b1010_0000_0101)
    assert await spi.read(0x000) == 0x43524143
    assert await spi.read(0x004) == 0x00020000                 # VERSION: Stage A
    assert await wait_boot(spi) == 0x11
    assert await spi.read(0x008) == 0x00FF003C
    assert await spi.read(0x030) == 0xEF4018                 # flash JEDEC through the pads
    assert await spi.read(0x034) == 0x0D5D0D5D
    await spi.write(0x210, 0x00123456)                       # POSE
    assert await spi.read(0x210) == 0x00123456
    await Timer(1500, "us")                                  # >= one pad poll (1 ms)
    assert await spi.read(0x218) == 0x80000000 | 0b1010_0000_0101   # PAD: present + buttons
    dut.pad_connected.value = 0
    await Timer(1500, "us")
    assert await spi.read(0x218) == 0                         # pulled down: absent
    assert model_errors(dut) == (0, 0, 0), model_errors(dut)

@cocotb.test(timeout_time=400, timeout_unit="ms")
async def boot_render(dut):
    """Cube or Stage B image in flash: boot, geometry, raster through timing models; frames dumped."""
    spi = await reset(dut, connected=0)
    assert await wait_boot(spi) == 0x01
    assert await spi.read(0x008) == 0x00FF0435
    n = int(os.environ.get("FRAMES", "1"))
    while int(dut.nframe.value) < n:
        await Timer(200, "us")
    stat = await spi.read(0x21C)
    underruns = await spi.read(0x020)
    assert underruns == 0, f"scanout underruns={underruns}"
    dut._log.info(f"GEOM_STAT {stat:08x} GEOM_CYCLES {await spi.read(0x220)} RASTER_CYCLES {await spi.read(0x024)}")
    assert model_errors(dut) == (0, 0, 0), model_errors(dut)


@cocotb.test(timeout_time=10, timeout_unit="ms")
async def spi_fast(dut):
    """Register traffic at the SPI clock in SPI_HALF (the limit is f_core / 8 = 80 ns half-period)."""
    spi = await reset(dut)
    for k in range(20):
        assert await spi.read(0x000) == 0x43524143
        await spi.write(0x210, 0x00A55A00 + k)
        assert await spi.read(0x210) == 0x00A55A00 + k


@cocotb.test(timeout_time=30, timeout_unit="ms")
async def rgb444_pads(dut):
    """Pad-level RGB444 verification: PALETTE0 + PALETTE_LO0 + 5/8 scanlines across all 12 VGA pads."""
    from cocotb.triggers import RisingEdge
    spi = await reset(dut, connected=0)
    assert await wait_boot(spi) == 0x11                       # blank flash -> test_pattern bars active

    # Program distinct 12-bit RGB444 entries for all 16 palette slots (non-zero hi and lo bits)
    want12 = []
    for i in range(16):
        hi = ((i & 3) << 4) | (((i >> 2) & 3) << 2) | ((i ^ 3) & 3)
        lo = (((3 - (i & 3)) & 3) << 4) | (((i + 1) & 3) << 2) | (((i >> 1) ^ 2) & 3)
        await spi.write(0x0C0 + 4 * i, hi)
        await spi.write(0x180 + 4 * i, lo)
        r4 = ((hi >> 4) & 3) << 2 | ((lo >> 4) & 3)
        g4 = ((hi >> 2) & 3) << 2 | ((lo >> 2) & 3)
        b4 = (hi & 3) << 2 | (lo & 3)
        want12.append((r4 << 8) | (g4 << 4) | b4)

    # Wait for active top half of VGA test bars (vc < 240, bar = hc[9:6])
    pix = dut.dut.u_core.u_top.u_core.u_disp.u_pix
    # Wait until vc == 10 and hc == 0
    while True:
        await RisingEdge(dut.clk_pix)
        if int(pix.vc.value) == 10 and int(pix.hc.value) == 0:
            break
    # Sample center of each of the 16 40-px bars (Note: stage 2 delays output by 2 pix clocks)
    # Wait: bars in pix_out.sv line 81 are hc1_hi[4:1] = hc1[9:6] -> 64-px wide? Wait: hc1_hi is hc[9:5], so hc1_hi[4:1] = hc[9:6] -> 10 bars (0..9) of 64 px each!
    seen = {}
    for _ in range(700):
        await RisingEdge(dut.clk_pix)
        if int(pix.de.value):
            hc_out = (int(pix.hc.value) - 2) & 0x3FF
            bar = (hc_out >> 6) & 15
            if (hc_out & 63) == 32:
                seen[bar] = int(dut.rgb12.value)
    assert len(seen) == 10, f"expected 10 bars across 640px, got {len(seen)}"
    for bar, got in seen.items():
        assert got == want12[bar], f"bar {bar}: got {got:#05x} != want {want12[bar]:#05x}"

    # Verify PALETTE0 write clears pal_lo[1] to 0
    await spi.write(0x0C4, 0x3F)  # entry 1: hi=3F, lo cleared -> 0xCCC
    while True:
        await RisingEdge(dut.clk_pix)
        if int(pix.vc.value) == 20 and int(pix.hc.value) == 0:
            break
    got_bar1 = None
    for _ in range(200):
        await RisingEdge(dut.clk_pix)
        if int(pix.de.value):
            hc_out = (int(pix.hc.value) - 2) & 0x3FF
            if hc_out == 64 + 32:
                got_bar1 = int(dut.rgb12.value)
                break
    assert got_bar1 == 0xCCC, f"PALETTE0 should clear lo bits: got {got_bar1:#05x}, want 0xccc"

    # Enable scanlines (DISP_OPT[0]=1) and verify odd line (vc1=25) applies 5/8 scaling on 12-bit pad output
    await spi.write(0x168, 1)
    while True:
        await RisingEdge(dut.clk_pix)
        if int(pix.vc.value) == 25 and int(pix.hc.value) == 0:
            break
    got_odd = None
    for _ in range(200):
        await RisingEdge(dut.clk_pix)
        if int(pix.de.value):
            hc_out = (int(pix.hc.value) - 2) & 0x3FF
            if hc_out == 64 + 32:
                got_odd = int(dut.rgb12.value)
                break
    # 0xC * 5 // 8 = 60 // 8 = 7 -> 0x777
    assert got_odd == 0x777, f"RGB444 5/8 scanline on 0xCCC: got {got_odd:#05x}, want 0x777"
    assert model_errors(dut) == (0, 0, 0), model_errors(dut)
