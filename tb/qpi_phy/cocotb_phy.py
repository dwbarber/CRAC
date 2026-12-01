import os, random
import cocotb
from cocotb.triggers import Timer
from common.phy_ops import txn, psram_power_up, qpi_write, qpi_read, errors, FLASH, RAM_A, RAM_B

def setup(dut, div=1, dly=3, gap=1):
    dut.sck_div.value = div; dut.sample_dly.value = dly; dut.cs_gap.value = gap
    dut.d_valid.value = 0; dut.wdata.value = 0

async def reset(dut):
    dut.rst_n.value = 0
    await Timer(100, "ns")
    dut.rst_n.value = 1

def flash_byte(a):                        # must match test_qpi_phy.flash_image()
    return (a * 7 + (a >> 8)) & 0xFF

@cocotb.test()
async def init_ids_and_data(dut):
    div = int(os.environ.get("DIV", "1"))
    setup(dut, div=div)
    await reset(dut)
    ids = await psram_power_up(dut)
    f_sck = 25.0 / div
    # tCEM-safe EBh length incl. this PHY's CS setup/finish (~200 ns): 90 B @ 25, 41 B @ 12.5 MHz
    nmax = int(((8000.0 - 200.0) * f_sck / 1000.0 - 14) // 2)
    for cs in (RAM_A, RAM_B):
        dut._log.info(f"RAM{'AB'[cs-1]} ID: MFID {ids[cs][0]:02X} KGD {ids[cs][1]:02X}")
        assert ids[cs] == [0x0D, 0x5D]
    rng = random.Random(7)
    shadow = {}
    for k in range(60):
        cs = rng.choice((RAM_A, RAM_B))
        n = min(rng.choice((1, 2, 3, 16, 31, 32, 64, 92)), nmax)
        a = rng.randrange(0, 1 << 16) & ~0 if k % 3 else (1024 - n // 2)   # some near a page end
        a = max(0, a)
        if (a % 1024) + n > 1024:          # one page crossing is legal; keep it simple: none
            a -= (a % 1024) + n - 1024
        data = [rng.randrange(256) for _ in range(n)]
        await qpi_write(dut, cs, a, data)
        for i, b in enumerate(data):
            shadow[(cs, a + i)] = b
        got = await qpi_read(dut, cs, a, n)
        assert got == data, f"cs{cs} @{a:#x} n={n}: {got[:8]} != {data[:8]}"
    # flash: JEDEC + SR2 in SPI, then 0Bh and EBh reads of the init image
    jedec = await txn(dut, FLASH, 0x9F, nread=3)
    sr2 = await txn(dut, FLASH, 0x35, nread=1)
    dut._log.info(f"flash JEDEC {bytes(jedec).hex()} SR2 {sr2[0]:02X}")
    assert jedec == [0xEF, 0x40, 0x18] and sr2[0] & 2
    for a, n in ((0, 16), (0x1234, 37)):
        want = [flash_byte(a + i) for i in range(n)]
        got0b = await txn(dut, FLASH, 0x0B, addr=a, dummy=8, nread=n)
        gotq = await txn(dut, FLASH, 0xEB, addr=a, addr_q=True, mode=0x00, dummy=4, data_q=True, nread=n)
        assert got0b == want and gotq == want
    assert errors(dut) == {"ram_a": 0, "ram_b": 0, "flash": 0}, errors(dut)

@cocotb.test()
async def sample_delay_sweep(dut):
    """Read a known pattern at every tap; write each tap's pass/fail to sweep.txt for pytest."""
    div = int(os.environ.get("DIV", "1"))
    setup(dut, div=div, dly=3)
    await reset(dut)
    await psram_power_up(dut)
    pattern = [(i * 37 + 11) & 0xFF for i in range(32)]
    await qpi_write(dut, RAM_A, 0x100, pattern)
    res = {}
    for k in range(0, 16):
        dut.sample_dly.value = k
        got = await qpi_read(dut, RAM_A, 0x100, 32)
        res[k] = (got == pattern)
    with open("sweep.txt", "w") as f:
        f.write(" ".join(str(int(res[k])) for k in range(16)) + "\n")
    assert errors(dut)["ram_a"] == 0, errors(dut)

@cocotb.test()
async def tcem_violation_is_caught(dut):
    """A 128 B read at 25 MHz SCK keeps CE# low 10.8 us > 8 us: the model must flag it.
    (burst_split prevents this in psram_ctrl; this proves the checker sees our PHY.)"""
    setup(dut, div=1, dly=3)
    await reset(dut)
    await psram_power_up(dut)
    before = int(dut.pmod.ram_a.errc[4].value)                 # E_TCEM
    await qpi_read(dut, RAM_A, 0, 128)
    await Timer(100, "ns")                                     # let CS# reach the pin
    assert int(dut.pmod.ram_a.errc[4].value) == before + 1
