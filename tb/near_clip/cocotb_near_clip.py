import json
import os
import cocotb
from cocotb.triggers import RisingEdge, Timer


async def wr(dut, idx, val):
    await RisingEdge(dut.clk)
    dut.reg_wr.value = 1
    dut.reg_idx.value = idx
    dut.reg_wdata.value = val
    await RisingEdge(dut.clk)
    dut.reg_wr.value = 0


async def rd(dut, idx):
    dut.reg_idx.value = idx
    await Timer(1, "ns")
    return int(dut.reg_rdata.value)


@cocotb.test(timeout_time=200, timeout_unit="ms")
async def run_frames(dut):
    dut.en.value = 0
    dut.reg_wr.value = 0
    dut.reg_idx.value = 0
    dut.reg_wdata.value = 0

    obj = json.loads(os.environ.get("OBJ_CFG", "{}"))
    dut.obj_en.value = obj.get("obj_en", 0)
    dut.obj_textured.value = obj.get("obj_textured", 0)
    dut.obj_ntri.value = obj.get("obj_ntri", 0)
    dut.obj_visible.value = obj.get("obj_visible", 1)
    dut.obj_pad_en.value = obj.get("obj_pad_en", 0)
    dut.obj_spin_en.value = obj.get("obj_spin_en", 0)
    dut.obj_gouraud_ovr.value = obj.get("obj_gouraud_ovr", 0)
    dut.obj_pal_ovr.value = obj.get("obj_pal_ovr", 0)
    dut.obj_pal_offset.value = obj.get("obj_pal_offset", 0)
    dut.obj_pos_x.value = obj.get("obj_pos_x", 0) & 0xFFFF
    dut.obj_pos_y.value = obj.get("obj_pos_y", 0) & 0xFFFF
    dut.obj_pos_z.value = obj.get("obj_pos_z", 0) & 0xFFFF
    dut.obj_scale.value = obj.get("obj_scale", 256)
    dut.obj_ax.value = obj.get("obj_ax", 0)
    dut.obj_ay.value = obj.get("obj_ay", 0)
    dut.obj_sp_ax.value = obj.get("obj_sp_ax", 0)
    dut.obj_sp_ay.value = obj.get("obj_sp_ay", 0)

    dut.rst_n.value = 0
    await Timer(100, "ns")
    dut.rst_n.value = 1
    await RisingEdge(dut.clk)

    # Check reset CSR values before writing
    ctrl_rst = await rd(dut, 0)
    znear_rst = await rd(dut, 10)

    for k, v in (x.split("=") for x in os.environ.get("REGS", "").split(",") if x):
        await wr(dut, int(k), int(v, 0))

    ctrl_after = await rd(dut, 0)
    znear_after = await rd(dut, 10)

    dut.en.value = 1
    n = int(os.environ["NFRAMES"])
    while int(dut.nframes.value) < n:
        await Timer(5, "us")
    dut.en.value = 0
    await RisingEdge(dut.clk)
    await RisingEdge(dut.clk)
    stat = await rd(dut, 7)

    with open("csr_info.json", "w") as f:
        json.dump(
            dict(
                ctrl_rst=ctrl_rst,
                znear_rst=znear_rst,
                ctrl_after=ctrl_after,
                znear_after=znear_after,
                stat=stat,
                st_emit=stat & 0xFFFF,
                st_rej=(stat >> 16) & 0xFFFF,
            ),
            f,
        )
