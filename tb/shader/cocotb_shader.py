import random
import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, ReadOnly, NextTimeStep
from cracmodel import shader

@cocotb.test()
async def random_programs(dut):
    cocotb.start_soon(Clock(dut.clk, 10, "ns").start())
    dut.rst_n.value = 0; dut.start.value = 0
    await RisingEdge(dut.clk); dut.rst_n.value = 1
    rng = random.Random(8)
    progs = [shader.FOG, shader.PATTERN, shader.WAVE, shader.Z_BANDS,
             shader.TEX_4BPP_SHADE, shader.TEX_4BPP_RAW, shader.TEX_2BPP_SHADE] + [
        bytes(rng.randrange(256) for _ in range(32)) for _ in range(300)
    ]
    for k, prog in enumerate(progs):
        n = len(prog) if k < 7 else rng.randrange(1, 33)
        p = prog.ljust(32, b"\0")
        ins = dict(shade=rng.randrange(16), x=rng.randrange(320), y=rng.randrange(240), z8=rng.randrange(256),
                   tri_id=rng.randrange(256), frame=rng.randrange(256), u=rng.randrange(256), v=rng.randrange(256),
                   texel=(0 if k < 4 else rng.randrange(16)))
        want = int(shader.run(p, n, ins["shade"], ins["x"], ins["y"], ins["z8"], ins["tri_id"], ins["frame"],
                              ins["u"], ins["v"], ins["texel"]))
        await RisingEdge(dut.clk)
        dut.prog.value = int.from_bytes(p, "little"); dut.len.value = n
        dut.shade.value = ins["shade"]; dut.x.value = ins["x"] & 0xFF; dut.y.value = ins["y"]
        dut.z8.value = ins["z8"]; dut.tri_id.value = ins["tri_id"]; dut.frame.value = ins["frame"]
        dut.u.value = ins["u"]; dut.v.value = ins["v"]; dut.texel.value = ins["texel"]
        dut.start.value = 1
        await RisingEdge(dut.clk); dut.start.value = 0
        while True:
            await ReadOnly()
            if int(dut.done.value): break
            await RisingEdge(dut.clk)
        got = int(dut.color.value)
        assert got == want, f"program {k} len {n} {p.hex()} inputs {ins}: {got} != {want}"
        await NextTimeStep()
