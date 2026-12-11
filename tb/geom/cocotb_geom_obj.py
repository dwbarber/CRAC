import os
import struct
import cocotb
from cocotb.triggers import Timer, RisingEdge


async def wr_obj(dut, idx, val):
    await RisingEdge(dut.clk)
    dut.obj_wr.value = 1; dut.obj_idx.value = idx; dut.obj_wdata.value = val
    await RisingEdge(dut.clk)
    dut.obj_wr.value = 0


async def wr_geom(dut, idx, val):
    await RisingEdge(dut.clk)
    dut.g_wr.value = 1; dut.g_idx.value = idx; dut.g_wdata.value = val
    await RisingEdge(dut.clk)
    dut.g_wr.value = 0


async def pulse_vsync(dut):
    await RisingEdge(dut.clk)
    dut.vsync_latch.value = 1
    await RisingEdge(dut.clk)
    dut.vsync_latch.value = 0
    await RisingEdge(dut.clk)


@cocotb.test(timeout_time=200, timeout_unit="ms")
async def obj_shadow_and_xform(dut):
    dut.en.value = 0; dut.obj_en.value = 1; dut.vsync_latch.value = 0
    dut.obj_wr.value = 0; dut.obj_idx.value = 0; dut.obj_wdata.value = 0
    dut.g_wr.value = 0; dut.g_idx.value = 0; dut.g_wdata.value = 0
    dut.rst_n.value = 0
    await Timer(100, "ns"); dut.rst_n.value = 1

    # Load first object into shadow bank, latch via vsync before enabling geometry
    w_a = struct.unpack("<8I", bytes.fromhex(os.environ["OBJ_A"]))
    w_b = struct.unpack("<8I", bytes.fromhex(os.environ["OBJ_B"]))
    for i, val in enumerate(w_a):
        await wr_obj(dut, i, val)
    await pulse_vsync(dut)

    # Start frame 0 using Object A
    dut.en.value = 1
    # Wait until geom starts reading triangles (mid-frame!), then write Object B into shadow registers
    while int(dut.dut.st.value) < 4:
        await RisingEdge(dut.clk)
    for i, val in enumerate(w_b):
        await wr_obj(dut, i, val)
        # Active registers must STILL hold Object A mid-frame!
        assert int(dut.u_blk.act_w[i].value) == w_a[i], f"word {i} leaked before vsync!"

    # Wait for frame 0 (Object A) to finish
    while int(dut.nframes.value) < 1:
        await Timer(2, "us")
    dut.en.value = 0
    while int(dut.busy.value):
        await RisingEdge(dut.clk)

    # Frame 1 BEFORE vsync: active block must STILL be Object A (shadow write hasn't latched yet)
    dut.en.value = 1
    while int(dut.nframes.value) < 2:
        await Timer(2, "us")
    dut.en.value = 0
    while int(dut.busy.value):
        await RisingEdge(dut.clk)

    # Now pulse vsync -> Object B becomes active for Frame 2
    await pulse_vsync(dut)
    for i in range(8):
        assert int(dut.u_blk.act_w[i].value) == w_b[i]
    dut.en.value = 1
    while int(dut.nframes.value) < 3:
        await Timer(2, "us")
    dut.en.value = 0
