import random
import cocotb
from cocotb.triggers import RisingEdge, Timer
from cracmodel.anim import AnimCtrl
from cracmodel.csr import CSR

ADDRS = (
    CSR["ANIM_CTRL"], CSR["ANIM_VEL"], CSR["ANIM_BOUNDS"],
    CSR["ANIM_FLIPBOOK"], CSR["ANIM_TEX_SCROLL"],
)


async def _tick(dut):
    await RisingEdge(dut.clk)
    await Timer(1, "ns")


def _s16(v):
    v &= 0xFFFF
    return v - 0x10000 if (v & 0x8000) else v


@cocotb.test(timeout_time=5, timeout_unit="ms")
async def anim_matches_model(dut):
    """Verify all 4 animation features bit-exact against cracmodel.anim.AnimCtrl."""
    m = AnimCtrl()
    dut.rst_n.value = 0
    dut.csr_wr.value = 0
    dut.csr_addr.value = CSR["ANIM_CTRL"]
    dut.csr_wdata.value = 0
    dut.evt_frame_done.value = 0
    dut.pad_btn.value = 0
    dut.pad_present.value = 0
    await _tick(dut)
    await _tick(dut)
    dut.rst_n.value = 1
    await _tick(dut)

    async def check():
        for a in ADDRS:
            dut.csr_addr.value = a
            await Timer(1, "ns")
            assert int(dut.csr_rdata.value) == m.read(a), f"CSR {a:#x}: got {int(dut.csr_rdata.value):#x} != {m.read(a):#x}"
        o = m.outputs()
        assert bool(int(dut.scene_ovr.value)) == o["scene_ovr"]
        assert int(dut.scene_sel.value) == o["scene_sel"]
        assert int(dut.model_off.value) == o["model_off"]
        assert _s16(int(dut.pos_dx.value)) == o["pos_dx"]
        assert _s16(int(dut.pos_dy.value)) == o["pos_dy"]
        assert int(dut.scroll_u.value) == o["scroll_u"]
        assert int(dut.scroll_v.value) == o["scroll_v"]

    async def wr(a, v):
        dut.csr_wr.value = 1
        dut.csr_addr.value = a
        dut.csr_wdata.value = v & 0xFFFFFFFF
        m.step(wr=1, addr=a, wdata=v & 0xFFFFFFFF)
        await _tick(dut)
        dut.csr_wr.value = 0

    await check()
    await wr(CSR["ANIM_VEL"], (((-25) & 0xFFFF) << 16) | 35)
    await wr(CSR["ANIM_BOUNDS"], (45 << 16) | 60)
    await wr(CSR["ANIM_FLIPBOOK"], (2 << 24) | (4 << 16) | 8)
    await wr(CSR["ANIM_TEX_SCROLL"], (((-3) & 0xFF) << 8) | 5)
    await wr(CSR["ANIM_CTRL"], 0x1F)
    await check()

    rng = random.Random(99)
    for k in range(60):
        fd = 1 if (k % 2 == 0) else 0
        pb = ((rng.randrange(2) << 11) | (rng.randrange(2) << 10))
        pp = 1
        dut.evt_frame_done.value = fd
        dut.pad_btn.value = pb
        dut.pad_present.value = pp
        m.step(frame_done=fd, pad_btn=pb, pad_present=pp)
        await _tick(dut)
        await check()
