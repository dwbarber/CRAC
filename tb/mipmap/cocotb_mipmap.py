import json
import os
from pathlib import Path
import cocotb
from cocotb.triggers import Timer


@cocotb.test(timeout_time=500, timeout_unit="ms")
async def frames(dut):
    n = int(os.environ["NFRAMES"])
    dut.rst_n.value = 0
    await Timer(100, "ns")
    dut.rst_n.value = 1
    while int(dut.nframe.value) < n:
        await Timer(10, "us")
    stats = dict(tex_px=int(dut.tex_px.value), bursts=int(dut.tex_bursts.value),
                 bytes=int(dut.tex_bytes.value),
                 lod_px=[int(getattr(dut, f"lod_px{k}").value) for k in range(4)])
    Path("stats.json").write_text(json.dumps(stats) + "\n")
