"""Power-up + 66h/99h reset + SPI 9Fh Read ID on both APS6404Ls through the timing model.
Expects KGD = 0x5D (datasheet Table 4) and err_total == 0 on both chips."""
import cocotb
from cocotb.triggers import Timer

T_HALF = 50  # ns -> 10 MHz SCK (9Fh limit is 33 MHz)

async def spi_byte(dut, out_byte, read=False):
    """Mode 0, MSB first: drive SD0 while SCK low, chip samples on rise; read SD1 late in the high phase."""
    val = 0
    for bit in range(7, -1, -1):
        dut.sd_o.value = (out_byte >> bit) & 1
        dut.sd_oe.value = 0b0001
        await Timer(T_HALF, "ns")
        dut.sck.value = 1
        await Timer(T_HALF - 5, "ns")          # sample just before the fall: far inside the window
        if read:
            v = dut.sd_i.value
            val = (val << 1) | int(v[2])         # cocotb bit order is MSB-first: index 2 = sd_i[1]
        await Timer(5, "ns")
        dut.sck.value = 0
    return val

async def command(dut, chip, data, nread=0):
    dut.cs_n.value = 0b111 & ~(1 << chip)
    await Timer(20, "ns")                        # tCSP
    for b in data:
        await spi_byte(dut, b)
    got = [await spi_byte(dut, 0, read=True) for _ in range(nread)]
    await Timer(20, "ns")                        # tCHD
    dut.cs_n.value = 0b111
    dut.sd_oe.value = 0
    await Timer(100, "ns")                       # tCPH / tRST
    return got

@cocotb.test()
async def read_id_both_rams(dut):
    dut.sck.value = 0; dut.cs_n.value = 0b111; dut.sd_o.value = 0; dut.sd_oe.value = 0
    await Timer(151, "us")                       # tPU
    for chip in (1, 2):                          # 1 = RAM A (CS1), 2 = RAM B (CS2)
        await command(dut, chip, [0x66])
        await command(dut, chip, [0x99])
        mfid, kgd = await command(dut, chip, [0x9F, 0, 0, 0], nread=2)
        dut._log.info(f"RAM{'AB'[chip-1]}: MFID {mfid:02X} KGD {kgd:02X}")
        assert kgd == 0x5D, f"KGD {kgd:02X}"
    for ram in (dut.pmod.ram_a, dut.pmod.ram_b):
        assert int(ram.err_total.value) == 0, f"{ram._name}: err_total {int(ram.err_total.value)}"
