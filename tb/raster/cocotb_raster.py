import os
from pathlib import Path
import cocotb
from cocotb.triggers import Timer, RisingEdge

async def _log_reqs(dut, log_path):
    lines = []
    while True:
        await RisingEdge(dut.clk)
        if int(dut.rst_n.value) and int(dut.req_valid.value) and int(dut.req_ready.value):
            lines.append(
                f"{int(dut.req_we.value)} {int(dut.req_addr.value):#x} {int(dut.req_len.value)}\n"
            )
            if int(dut.nframe.value) >= int(os.environ["NFRAMES"]):
                break
        if int(dut.nframe.value) >= int(os.environ["NFRAMES"]):
            break
    Path(log_path).write_text("".join(lines))


@cocotb.test(timeout_time=2000, timeout_unit="ms")
async def frames(dut):
    n = int(os.environ["NFRAMES"])
    reqlog = os.environ.get("REQLOG")
    texlog = os.environ.get("TEXLOG")
    mon = cocotb.start_soon(_log_reqs(dut, reqlog)) if reqlog else None
    dut.rst_n.value = 0
    await Timer(100, "ns")
    dut.rst_n.value = 1
    while int(dut.nframe.value) < n:
        await Timer(20, "us")
    if mon is not None:
        await mon
    if texlog:
        Path(texlog).write_text(f"{int(dut.tex_req_cnt.value)}\n")
