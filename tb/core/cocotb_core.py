import os, random
import cocotb
from cocotb.triggers import Timer, FallingEdge
from common.csr import CsrMaster

async def boot(dut, writes=()):
    dut.soak_en.value = 0
    dut.rst_n.value = 0
    csr = CsrMaster(dut, dut.clk_core)
    await Timer(200, "ns")
    dut.rst_n.value = 1
    await Timer(1, "us")                 # past the reset synchronizers
    for a, v in writes:                  # e.g. FEED_BASE, before mem_ready starts the feeder
        await csr.write(a, v)
    while not (await csr.read("STATUS")) & 1:
        await Timer(5, "us")
    return csr

def model_errors(dut):
    return int(dut.pmod.ram_a.err_total.value), int(dut.pmod.ram_b.err_total.value), int(dut.flash.err_total.value)

@cocotb.test(timeout_time=5, timeout_unit="ms")
async def ids_and_port3(dut):
    csr = await boot(dut)
    assert await csr.read("ID") == 0x43524143
    jedec, ram, sr = await csr.read(0x030), await csr.read(0x034), await csr.read(0x038)
    dut._log.info(f"ID_FLASH {jedec:06X}  ID_RAM {ram:08X}  FLASH_SR {sr:04X}")
    assert jedec == 0xEF4018 and ram == 0x0D5D0D5D and (sr >> 8) & 2
    # PORT3: 1 KB upload to RAM B then read back (word reads)
    rng = random.Random(5)
    words = [rng.getrandbits(32) for _ in range(256)]
    await csr.write("PORT3_ADDR", 0x1801000)
    for w in words:
        await csr.write("PORT3_WDATA", w)
    await csr.write("PORT3_ADDR", 0x1801000)
    back = [await csr.read("PORT3_RDATA") for _ in range(256)]
    assert back == words
    # raw descriptor: flash JEDEC (cs 0, cmd 9F, 3 bytes)
    await csr.write(0x104, (3 << 29) | 0x9F)
    await csr.write("RAW_CTRL", 1)
    while (await csr.read("RAW_CTRL")) & 2:
        pass
    assert (await csr.read(0x110)) & 0xFFFFFF == 0x1840EF
    # palette writes land in the pixel-domain palette (index i at bits [6i+5:6i])
    await csr.write(0x0C0 + 4 * 5, 0x2D)
    await csr.write(0x0C0 + 4 * 15, 0x12)
    await Timer(100, "ns")
    pal = int(dut.dut.u_disp.u_pal.pal.value)
    assert (pal >> 30) & 0x3F == 0x2D and (pal >> 90) & 0x3F == 0x12 and pal & 0x3F == 0x00
    # shader registers read back; SHADER_LEN clamps at 32
    await csr.write(0x144, 0xA5A55A5A); await csr.write(0x160, 40)
    assert await csr.read(0x144) == 0xA5A55A5A and await csr.read(0x160) == 32
    assert model_errors(dut) == (0, 0, 0), model_errors(dut)

@cocotb.test(timeout_time=200, timeout_unit="ms")
async def scanout_from_psram(dut):
    frames = int(os.environ.get("FRAMES", "2"))
    csr = await boot(dut)
    dut.soak_en.value = int(os.environ.get("SOAK", "0"))
    for k in range(frames + 1):
        await FallingEdge(dut.vs_n)
    ur = await csr.read("UNDERRUN_COUNT")
    vs = await csr.read("VSYNC_COUNT")
    passes, errs = int(dut.soak_passes.value), int(dut.soak_errors.value)
    dut._log.info(f"underruns {ur}  vsyncs {vs}  soak passes {passes} errors {errs}")
    with open("result.txt", "w") as f:
        f.write(f"{ur} {passes} {errs}\n")
    assert ur == 0 and errs == 0
    assert model_errors(dut) == (0, 0, 0), model_errors(dut)

@cocotb.test(timeout_time=400, timeout_unit="ms")
async def render_frames(dut):
    """Feeder -> raster -> PSRAM with scanout running. Frame dumps are compared in pytest."""
    n = int(os.environ.get("NFRAMES", "2"))
    writes = [("FEED_BASE", int(os.environ["FEED_BASE"], 0))]
    if os.environ.get("FEED_1BIT") == "1":
        writes.append(("FEED_CFG", 1))
    writes.append(("CTRL", 0x00FF0035))          # run (CTRL resets with run = 0)
    csr = await boot(dut, writes)
    while int(dut.nframe.value) < n:
        await Timer(100, "us")
    cyc = await csr.read("RASTER_CYCLES")
    ur = await csr.read("UNDERRUN_COUNT")
    st = await csr.read("STATUS")
    # counters behind the host tool's fps readout, and IRQ status / W1C
    fc, vc, irq = await csr.read("FRAME_COUNT"), await csr.read("VSYNC_COUNT"), await csr.read("IRQ_STATUS")
    assert fc >= n and vc >= 1 and (irq & 3) == 3, (fc, vc, irq)          # vsync + frame_done seen
    await csr.write("IRQ_STATUS", 1)
    assert (await csr.read("IRQ_STATUS")) & 1 == 0                         # W1C (next vsync is ms away)
    await csr.write("IRQ_EN", 2)
    assert int(dut.dut.irq.value) == 1                                      # frame_done pending -> irq
    await csr.write("IRQ_STATUS", 2)
    assert int(dut.dut.irq.value) == 0
    dut._log.info(f"RASTER_CYCLES {cyc} (= {50e6 / max(cyc, 1):.1f} fps raster-limited), underruns {ur}, STATUS {st:08X}")
    with open("render.txt", "w") as f:
        f.write(f"{cyc} {ur}\n")
    assert ur == 0
    assert model_errors(dut) == (0, 0, 0), model_errors(dut)

async def run_ops(csr, gen):
    """Execute a tools/crac_uart.py register-op generator on the CSR bus."""
    try:
        op = next(gen)
        while True:
            if op[0] == "wr":
                await csr.write(op[1], op[2]); op = gen.send(None)
            else:
                op = gen.send(await csr.read(op[1]))
    except StopIteration as e:
        return e.value

@cocotb.test(timeout_time=400, timeout_unit="ms")
async def flash_program_via_tool(dut):
    """M1.7 host flow: tools/crac_uart.py's own flash_program_ops (erase + 4-byte page programs
    over raw descriptors) through the CSR bus into a blank flash, readback via PORT3, then
    the feeder renders from flash (QE = 0, so 1-bit 0Bh reads)."""
    import sys
    sys.path.insert(0, os.environ["TOOLS"])
    import crac_uart
    data = bytes.fromhex(open("bake.hex").read().strip())
    csr = await boot(dut)
    jedec = await run_ops(csr, crac_uart.raw_ops(0x9F, nread=3))
    assert jedec == bytes([0xEF, 0x40, 0x18]), jedec.hex()
    await run_ops(csr, crac_uart.flash_program_ops(data, 0))
    await csr.write("PORT3_ADDR", 0)
    back = b""
    for _ in range((len(data) + 3) // 4):
        back += (await csr.read("PORT3_RDATA")).to_bytes(4, "little")
    assert back[:len(data)] == data, "flash readback differs"
    assert model_errors(dut) == (0, 0, 0), model_errors(dut)
    await csr.write("FEED_BASE", 0)
    await csr.write("CTRL", 0x00FF0035)
    while int(dut.nframe.value) < 1:
        await Timer(100, "us")
    assert model_errors(dut) == (0, 0, 0), model_errors(dut)
