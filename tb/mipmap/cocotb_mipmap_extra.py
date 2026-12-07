"""Cocotb driver for dynamic mip_cfg mid-frame writes, anim scroll, and grazing-angle tests (T7)."""
import json
import os
from pathlib import Path
import cocotb
from cocotb.triggers import RisingEdge, Timer


@cocotb.test(timeout_time=30, timeout_unit="ms")
async def run_mipmap_dyn(dut):
    init_cfg = int(os.environ.get("INIT_MIP_CFG", "0"))
    mid_cfg = int(os.environ.get("MID_MIP_CFG", str(init_cfg)))
    switch_at_px = int(os.environ.get("SWITCH_AT_PX", "-1"))
    scroll_u = int(os.environ.get("SCROLL_U", "0"))
    scroll_v = int(os.environ.get("SCROLL_V", "0"))

    dut.rst_n.value = 0
    dut.mip_cfg.value = init_cfg
    dut.scroll_u.value = scroll_u & 0xFF
    dut.scroll_v.value = scroll_v & 0xFF
    for _ in range(5):
        await RisingEdge(dut.clk)
    dut.rst_n.value = 1

    switched = False
    while int(dut.nframe.value) < 1:
        await RisingEdge(dut.clk)
        if not switched and switch_at_px >= 0 and int(dut.tex_px.value) >= switch_at_px:
            dut.mip_cfg.value = mid_cfg
            switched = True

    await Timer(200, "ns")
    stats = {
        "tex_px": int(dut.tex_px.value),
        "bursts": int(dut.tex_bursts.value),
        "bytes": int(dut.tex_bytes.value),
        "lod_px": [
            int(dut.lod_px0.value),
            int(dut.lod_px1.value),
            int(dut.lod_px2.value),
            int(dut.lod_px3.value),
        ],
        "switched": switched,
    }
    Path("stats.json").write_text(json.dumps(stats))
