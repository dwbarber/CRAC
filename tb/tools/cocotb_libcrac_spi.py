"""spi_csr.sv driven with tools/libcrac SPI frames; CSR side is a register file with random gnt/rvalid delay."""
import random, sys
import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, Timer
from common.run import REPO
sys.path.insert(0, str(REPO / "tools"))
import libcrac                                             # noqa: E402

HALF = 100                                                 # ns; core clock 12.5 ns

async def xfer(dut, out, nin):
    dut.spi_cs_n.value = 0
    await Timer(HALF, "ns")
    got = []
    for b in list(out) + [0] * nin:
        v = 0
        for i in range(7, -1, -1):
            dut.spi_mosi.value = (b >> i) & 1
            await Timer(HALF, "ns"); dut.spi_sck.value = 1
            v = (v << 1) | int(dut.spi_miso.value)
            await Timer(HALF, "ns"); dut.spi_sck.value = 0
        got.append(v)
    await Timer(HALF, "ns")
    dut.spi_cs_n.value = 1
    await Timer(4 * HALF, "ns")
    return bytes(got[len(out):])

async def csr_responder(dut, regs, rng):
    dut.gnt.value = 0; dut.rvalid.value = 0; dut.rdata.value = 0
    while True:
        await RisingEdge(dut.clk)
        dut.rvalid.value = 0
        if int(dut.req.value):
            for _ in range(rng.randrange(4)):
                await RisingEdge(dut.clk)
            dut.gnt.value = 1
            we, addr, wdata = int(dut.we.value), int(dut.addr.value), int(dut.wdata.value)
            await RisingEdge(dut.clk)
            dut.gnt.value = 0
            for _ in range(rng.randrange(12)):
                await RisingEdge(dut.clk)
            if we:
                regs[addr] = wdata
            dut.rdata.value = regs.get(addr, 0); dut.rvalid.value = 1

@cocotb.test()
async def libcrac_frames(dut):
    cocotb.start_soon(Clock(dut.clk, 12, "ns").start())
    dut.spi_sck.value = 0; dut.spi_cs_n.value = 1; dut.spi_mosi.value = 0
    dut.rst_n.value = 0
    await Timer(100, "ns"); dut.rst_n.value = 1
    rng, regs = random.Random(5), {}
    cocotb.start_soon(csr_responder(dut, regs, rng))
    model = {}
    for k in range(40):
        addr = rng.randrange(0x400) * 4
        val = rng.getrandbits(32) if k % 3 else 0xA5A5A5A5
        frame = libcrac.spi_write_frame(addr, val)
        await xfer(dut, frame, 0)
        model[addr] = val
        await Timer(rng.randrange(1, 4) * 200, "ns")       # let the write retire before the next frame
        resp = await xfer(dut, libcrac.spi_read_header(addr), libcrac.transport.SPI_READ_WAIT + 5)
        got = libcrac.spi_parse_read(resp)
        assert got == model[addr], f"addr 0x{addr:03X}: 0x{got:08X} != 0x{model[addr]:08X}"
    assert regs == model
