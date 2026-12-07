"""Drives tb_overlay: reset, overlay CSR inputs, N frames (awaiting vsync edges), optional
mid-frame configuration change, optional overlay starvation window, optional contention
switch-off (recovery). Frames are compared in pytest from the pin dump; counters go to
result.json. Knobs come in through environment variables (JSON for the overlay configs)."""
import json
import os
import cocotb
from cocotb.handle import Force, Release
from cocotb.triggers import Timer, FallingEdge, RisingEdge


def apply_cfg(dut, c):
    dut.c_ovl_en.value = int(c["en"])
    dut.c_ovl_key.value = int(c["key"])
    dut.c_ovl_map.value = int(c["map"])
    dut.c_ovl_base.value = int(c["base"])
    dut.c_ovl_y0.value = int(c["y0"])
    dut.c_ovl_h.value = int(c["h"])


def find_defs(handle, defname, depth=0):
    """Depth-first list of sub-scopes whose module definition is `defname`."""
    out = []
    if depth > 6:
        return out
    try:
        children = list(handle)
    except TypeError:
        return out
    for ch in children:
        if getattr(ch, "_def_name", None) == defname:
            out.append(ch)
        elif type(ch).__name__ in ("HierarchyObject", "HierarchyArrayObject"):
            out += find_defs(ch, defname, depth + 1)
    return out


@cocotb.test()
async def run_frames(dut):
    frames = int(os.environ.get("FRAMES", "3"))
    gpu_off = int(os.environ.get("GPU_OFF_AFTER", "-1"))
    cfg0 = json.loads(os.environ["OVL_CFG"])
    cfg1 = json.loads(os.environ["OVL_CFG1"]) if os.environ.get("OVL_CFG1") else None
    change_frame = int(os.environ.get("CHANGE_FRAME", "0"))     # displayed frame during which cfg1 is written
    starve = os.environ.get("STARVE", "")                       # "frame,start_us,len_us"
    gate_stall = os.environ.get("GATE_STALL", "")               # "frame,start_us,len_us" on ovl_port_mux.gate
    dut.rst_n.value = 0
    dut.test_pattern.value = int(os.environ.get("TEST_PATTERN", "0"))
    dut.scan_en.value = 1
    dut.scanline_en.value = int(os.environ.get("SCANLINES", "0"))
    dut.soft_h_en.value = int(os.environ.get("SOFT_H", "0"))
    dut.gpu_en.value = int(os.environ.get("GPU_EN", "0"))
    dut.stall_force.value = 0
    dut.pal_wr_en.value = 0
    dut.pal_lo_wr_en.value = 0
    apply_cfg(dut, cfg0)
    await Timer(200, "ns")
    dut.rst_n.value = 1
    while int(dut.rst_core_n.value) == 0:
        await RisingEdge(dut.clk_core)
    pal12_hex = os.environ.get("PAL12_HEX", "")
    if pal12_hex:
        for i, c in enumerate(int(x, 16) for x in pal12_hex.split(",")):
            r, g, b = (c >> 8) & 0xF, (c >> 4) & 0xF, c & 0xF
            dut.pal_wr_en.value = 1
            dut.pal_wr_idx.value = i
            dut.pal_wr_data.value = ((r >> 2) << 4) | ((g >> 2) << 2) | (b >> 2)
            await RisingEdge(dut.clk_core)
            dut.pal_wr_en.value = 0
            dut.pal_lo_wr_en.value = 1
            dut.pal_lo_wr_idx.value = i
            dut.pal_lo_wr_data.value = ((r & 3) << 4) | ((g & 3) << 2) | (b & 3)
            await RisingEdge(dut.clk_core)
            dut.pal_lo_wr_en.value = 0
    names = ("cyc_total", "cyc_scan", "cyc_gpu", "cyc_ovl")
    log = {"frame_on": [], "running_at_vs": []}
    gate_task = None

    async def _stall_gate(mux, st_us, ln_us):
        await Timer(st_us, "us")
        mux.gate.value = Force(0)
        await Timer(ln_us, "us")
        mux.gate.value = Release()

    for k in range(frames + 1):          # +1: the first vsync arms scanout
        await FallingEdge(dut.vs_n)
        log["frame_on"].append(int(dut.ovl_frame_on.value))
        log["running_at_vs"].append(int(dut.ovl_running.value))
        if k == 0:
            t0 = [int(getattr(dut, n).value) for n in names]
        if k == gpu_off:
            dut.gpu_en.value = 0
        disp = k                         # displayed frame index that starts now (0-based)
        if cfg1 is not None and disp == change_frame:
            await Timer(8, "ms")         # mid active video (vsync + 35 lines = 1.1 ms; frame 16.7 ms)
            apply_cfg(dut, cfg1)
        if starve and disp == int(starve.split(",")[0]):
            _, st_us, ln_us = (float(x) for x in starve.split(","))
            # spec 8 #17: hold the overlay FIFO wr_en low (the async_fifo that is not the main u_fifo)
            fifos = [f for f in find_defs(dut.dut, "async_fifo") if f._name != "u_fifo"]
            assert len(fifos) == 1, f"overlay async_fifo not found: {[f._path for f in fifos]}"
            await Timer(st_us, "us")
            fifos[0].wr_en.value = Force(0)
            await Timer(ln_us, "us")
            fifos[0].wr_en.value = Release()
        if gate_stall and disp == int(gate_stall.split(",")[0]):
            _, st_us, ln_us = (float(x) for x in gate_stall.split(","))
            # Force ovl_port_mux.gate (not ovl_want: Icarus merges ovl_want with ovl_dma.want)
            muxes = find_defs(dut.dut, "ovl_port_mux")
            assert len(muxes) == 1, f"ovl_port_mux not found: {[m._path for m in muxes]}"
            gate_task = cocotb.start_soon(_stall_gate(muxes[0], st_us, ln_us))
    if gate_task is not None:
        await gate_task
    t1 = [int(getattr(dut, n).value) for n in names]
    await Timer(1, "us")
    tot, scan, gpu, ovl = (b - a for a, b in zip(t0, t1))
    res = dict(underruns=int(dut.underrun_count.value), scan_share=scan / tot, gpu_share=gpu / tot,
               ovl_share=ovl / tot, ovl_misses=int(dut.ovl_misses.value), ovl_reqs=int(dut.ovl_reqs.value),
               ovl_bytes=int(dut.ovl_bytes.value), any_frame_on=int(dut.any_frame_on.value), **log)
    dut._log.info(f"overlay bench: {res}")
    with open("result.json", "w") as f:
        json.dump(res, f)
