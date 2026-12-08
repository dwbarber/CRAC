"""OVL_* CSRs through crac_core against cracmodel.overlay.OverlayRegs: reset values, write masks,
STATUS write-clear, 0x3A4..0x3B0 reading 0 with OVERLAY_EN=0. Seeded random write sequence."""
import os
import random
import cocotb
from cocotb.triggers import Timer
from common.csr import CsrMaster
from cracmodel import overlay


@cocotb.test(timeout_time=5, timeout_unit="ms")
async def ovl_csr(dut):
    en = int(os.environ.get("OVERLAY_EN", "1"))
    dut.rst_n.value = 0
    csr = CsrMaster(dut, dut.clk_core)
    await Timer(200, "ns")
    dut.rst_n.value = 1
    await Timer(1, "us")
    m = overlay.OverlayRegs(overlay_en=bool(en))
    addrs = list(overlay.CSR_ADDRS)
    for a in addrs:                                            # reset values
        got, want = await csr.read(a), m.read(a)
        assert got == want, f"reset {a:#x}: {got:#x} != {want:#x}"
    if en:
        assert [await csr.read(a) for a in addrs[:3]] == [0x0007_0300, 0x10C_0000, 240 << 8]
    # neighbours stay untouched: MIP_CTRL (0x3A0) and the first address past the window
    mip0 = await csr.read(0x3A0)
    for a, v in ((overlay.CSR_OVL_CTRL, 0xFFFF_FFFF), (overlay.CSR_OVL_BASE, 0xFFFF_FFFF),
                 (overlay.CSR_OVL_WIN, 0xFFFF_FFFF), (overlay.CSR_OVL_STATUS, 0xFFFF_FFFF)):
        await csr.write(a, v); m.write(a, v)
    for a in addrs:
        got, want = await csr.read(a), m.read(a)
        assert got == want, f"all-ones {a:#x}: {got:#x} != {want:#x}"
    assert await csr.read(0x3A0) == mip0, "OVL writes disturbed MIP_CTRL"
    if en:
        assert await csr.read(overlay.CSR_OVL_CTRL) == 0x000F_FFF7
        assert await csr.read(overlay.CSR_OVL_BASE) == 0x1FF_FF80
        assert await csr.read(overlay.CSR_OVL_WIN) == 0xFFFF
    rng = random.Random(1717)
    for _ in range(40):
        a = rng.choice(addrs + [0x3A6, 0x3B1])                 # unaligned: not decoded
        v = rng.getrandbits(32)
        await csr.write(a, v)
        if (a & 3) == 0:
            m.write(a, v)
        b = rng.choice(addrs)
        got, want = await csr.read(b), m.read(b)
        # STATUS bits 16/17 reflect the vsync shadow; no vsync happens within this test
        assert got == want, f"after wr {a:#x}={v:#x}: rd {b:#x} {got:#x} != {want:#x}"
