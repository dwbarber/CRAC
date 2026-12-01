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
