"""crac_core overlay flows: font upload over PORT3, text drawn with COPY (overlay.text_copy_ops),
raster rendering a baked scene, overlay mixed into scanout. Optional COPY_LOOP keeps a 4 KiB
COPY running on P4 while the frames are captured (heavy load). Results go to result.json;
pixel checks are done in pytest from the pin dump."""
import json
import os
import cocotb
import cocotb.utils
from cocotb.triggers import Timer, FallingEdge, RisingEdge
from common.csr import CsrMaster
from cracmodel import overlay
from cracmodel.csr import CSR

OVL_CTRL, OVL_BASE, OVL_WIN, OVL_STATUS = (CSR.get(n, a) for n, a in
    (("OVL_CTRL", 0x3A4), ("OVL_BASE", 0x3A8), ("OVL_WIN", 0x3AC), ("OVL_STATUS", 0x3B0)))


def model_errors(dut):
    return int(dut.pmod.ram_a.err_total.value), int(dut.pmod.ram_b.err_total.value), int(dut.flash.err_total.value)


async def copy_op(csr, src, dst, n, fill=False):
    await csr.write("COPY_SRC", src)
    await csr.write("COPY_DST", dst)
    await csr.write("COPY_LEN", n)
    await csr.write("COPY_CTRL", 0x3 if fill else 0x1)
    while True:
        st = await csr.read("COPY_CTRL")
        if (st & 0xC) == 0x8:
            break
    await csr.write("COPY_CTRL", 0x8)            # W1C done


@cocotb.test(timeout_time=900, timeout_unit="ms")
async def text_over_scene(dut):
    bpp = int(os.environ.get("OVL_BPP", "2"))
    texts = json.loads(os.environ["TEXTS"])                  # [[col, row, "text"], ...]
    cfg = json.loads(os.environ["OVL_CFG"])                  # {"ctrl":, "base":, "win":}
    font_base = int(os.environ.get("FONT_BASE", str(overlay.OVL_FONT_DEFAULT)))
    vga_frames = int(os.environ.get("VGA_FRAMES", "3"))
    copy_loop = int(os.environ.get("COPY_LOOP", "0"))
    min_frames = int(os.environ.get("MIN_RASTER_FRAMES", "3"))
    dut.rst_n.value = 0
    dut.dump_pulse.value = 0
    csr = CsrMaster(dut, dut.clk_core)
    await Timer(200, "ns")
    dut.rst_n.value = 1
    await Timer(1, "us")
    await csr.write("FEED_BASE", 0x1040000)
    while not (await csr.read("STATUS")) & 1:
        await Timer(5, "us")
    res = {"reset": [await csr.read(a) for a in (OVL_CTRL, OVL_BASE, OVL_WIN, OVL_STATUS)]}

    # 1. font upload through PORT3 (only the glyph codes the text uses)
    font = overlay.font_image(bpp)
    gb = 8 * bpp
    codes = sorted({ord(ch) for _, _, t in texts for ch in t})
    for c in codes:
        await csr.write("PORT3_ADDR", font_base + c * gb)
        for w in range(0, gb, 4):
            await csr.write("PORT3_WDATA", int.from_bytes(font[c * gb + w: c * gb + w + 4], "little"))
    # 2. text through COPY: 8 copies of bpp bytes per glyph
    nops = 0
    for col, row, t in texts:
        for src, dst, n in overlay.text_copy_ops(font_base, cfg["base"], col, row, t, bpp):
            await copy_op(csr, src, dst, n)
            nops += 1
    res["copy_ops"] = nops
    # 3. overlay on, raster running (scene loops), scanout on
    await csr.write(OVL_BASE, cfg["base"])
    await csr.write(OVL_WIN, cfg["win"])
    await csr.write(OVL_CTRL, cfg["ctrl"])
    await csr.write(OVL_STATUS, 0)                           # clear the miss counter
    await csr.write("CTRL", 0x00FF0035)
    t_run = cocotb.utils.get_sim_time("us")

    loop_runs = 0
    stop = False

    async def copy_looper():
        nonlocal loop_runs
        while not stop:
            await copy_op(csr, 0x1000000, 0x1060000, 4096)   # from FB0 (always initialised)
            loop_runs += 1
    if copy_loop:
        h = cocotb.start_soon(copy_looper())
    while int(dut.nframe.value) < min_frames:          # raster renders under the overlay (and COPY) load
        await Timer(100, "us")
    res["min_frames"] = min_frames
    res["raster_ms"] = (cocotb.utils.get_sim_time("us") - t_run) / 1000
    for _ in range(vga_frames):
        await FallingEdge(dut.vs_n)
    stop = True
    if copy_loop:
        await h
    res["copy_loops"] = loop_runs
    res["underruns"] = await csr.read("UNDERRUN_COUNT")
    res["status"] = await csr.read(OVL_STATUS)
    res["raster_frames"] = int(dut.nframe.value)
    res["model_errors"] = list(model_errors(dut))
    await RisingEdge(dut.clk_core)
    dut.dump_pulse.value = 1
    await RisingEdge(dut.clk_core)
    dut.dump_pulse.value = 0
    await Timer(100, "ns")
    dut._log.info(f"overlay core: {res}")
    with open("result.json", "w") as f:
        json.dump(res, f)


@cocotb.test(timeout_time=300, timeout_unit="ms")
async def midframe_csr_change(dut):
    """Mid-frame OVL_* CSR writes through crac_core's real CSR bus path:
    frame 0 shows cfg0 (no mid-frame tearing when cfg1 is written mid-frame 0),
    frame 1 shows cfg1 (no mid-frame tearing when en=0 is written mid-frame 1),
    frame 2 shows plain framebuffer with OVL_STATUS.frame_on == 0."""
    cfg0 = json.loads(os.environ["OVL_CFG0"])
    cfg1 = json.loads(os.environ["OVL_CFG1"])
    cfg2 = json.loads(os.environ["OVL_CFG2"])
    dut.rst_n.value = 0
    dut.dump_pulse.value = 0
    csr = CsrMaster(dut, dut.clk_core)
    await Timer(200, "ns")
    dut.rst_n.value = 1
    await Timer(1, "us")
    while not (await csr.read("STATUS")) & 1:
        await Timer(5, "us")

    await csr.write(OVL_BASE, cfg0["base"])
    await csr.write(OVL_WIN, cfg0["win"])
    await csr.write(OVL_CTRL, cfg0["ctrl"])
    await csr.write(OVL_STATUS, 0)
    await csr.write("CTRL", 0x4)                             # scan_en=1, raster off

    # Vsync 0: arms scanout, latches sh_ovl_* = cfg0 -> displayed frame 0 starts
    await FallingEdge(dut.vs_n)
    await Timer(500, "us")
    st_f0 = await csr.read(OVL_STATUS)
    assert ((st_f0 >> 16) & 1) == 1, f"frame 0 frame_on not set: {st_f0:#x}"

    # Mid-frame 0 (~8 ms): write cfg1 through real CSR bus; CSR readback must update immediately
    await Timer(7500, "us")
    await csr.write(OVL_BASE, cfg1["base"])
    await csr.write(OVL_WIN, cfg1["win"])
    await csr.write(OVL_CTRL, cfg1["ctrl"])
    rb1 = [await csr.read(OVL_CTRL), await csr.read(OVL_BASE), await csr.read(OVL_WIN)]
    assert rb1 == [cfg1["ctrl"], cfg1["base"], cfg1["win"]], f"mid-frame 0 readback {rb1}"

    # Vsync 1: latches sh_ovl_* = cfg1 -> displayed frame 1 starts
    await FallingEdge(dut.vs_n)
    await Timer(500, "us")
    st_f1 = await csr.read(OVL_STATUS)
    assert ((st_f1 >> 16) & 1) == 1, f"frame 1 frame_on not set: {st_f1:#x}"

    # Mid-frame 1 (~8 ms): disable overlay (en=0) through real CSR bus
    await Timer(7500, "us")
    await csr.write(OVL_CTRL, cfg2["ctrl"])
    assert await csr.read(OVL_CTRL) == cfg2["ctrl"]

    # Vsync 2: latches sh_ovl_en = 0 -> displayed frame 2 starts (plain FB)
    await FallingEdge(dut.vs_n)
    await Timer(500, "us")
    st_f2 = await csr.read(OVL_STATUS)
    assert ((st_f2 >> 16) & 1) == 0, f"frame 2 frame_on still set: {st_f2:#x}"

    # Vsync 3: ends displayed frame 2
    await FallingEdge(dut.vs_n)
    await Timer(1, "us")
    res = dict(
        underruns=await csr.read("UNDERRUN_COUNT"),
        status=await csr.read(OVL_STATUS),
        st_frames=[st_f0, st_f1, st_f2],
        model_errors=list(model_errors(dut)),
    )
    dut._log.info(f"overlay core midframe: {res}")
    with open("result.json", "w") as f:
        json.dump(res, f)
