import os
from pathlib import Path
import cocotb
from cocotb.triggers import FallingEdge, RisingEdge, Timer


async def _burst_write(dut, pfx, addr, data):
    req_v = getattr(dut, f"{pfx}_req_valid")
    req_r = getattr(dut, f"{pfx}_req_ready")
    req_w = getattr(dut, f"{pfx}_req_we")
    req_a = getattr(dut, f"{pfx}_req_addr")
    req_l = getattr(dut, f"{pfx}_req_len")
    wdata = getattr(dut, f"{pfx}_wdata")
    wready = getattr(dut, f"{pfx}_wready")
    done = getattr(dut, f"{pfx}_done")

    await FallingEdge(dut.clk)
    req_v.value = 1
    req_w.value = 1
    req_a.value = addr
    req_l.value = len(data) - 1
    idx = 0
    wdata.value = data[0]
    while True:
        await RisingEdge(dut.clk)
        if int(req_v.value) and int(req_r.value):
            await FallingEdge(dut.clk)
            req_v.value = 0
            break
    while True:
        await RisingEdge(dut.clk)
        if int(wready.value):
            idx += 1
            if idx < len(data):
                await FallingEdge(dut.clk)
                wdata.value = data[idx]
        if int(done.value):
            break
    assert idx == len(data), f"{pfx} write consumed {idx} != {len(data)}"


async def _burst_read(dut, pfx, addr, n):
    req_v = getattr(dut, f"{pfx}_req_valid")
    req_r = getattr(dut, f"{pfx}_req_ready")
    req_w = getattr(dut, f"{pfx}_req_we")
    req_a = getattr(dut, f"{pfx}_req_addr")
    req_l = getattr(dut, f"{pfx}_req_len")
    rvalid = getattr(dut, f"{pfx}_rvalid")
    rdata = getattr(dut, f"{pfx}_rdata")
    done = getattr(dut, f"{pfx}_done")

    await FallingEdge(dut.clk)
    req_v.value = 1
    req_w.value = 0
    req_a.value = addr
    req_l.value = n - 1
    while True:
        await RisingEdge(dut.clk)
        if int(req_v.value) and int(req_r.value):
            await FallingEdge(dut.clk)
            req_v.value = 0
            break
    out = []
    while True:
        await RisingEdge(dut.clk)
        if int(rvalid.value):
            out.append(int(rdata.value))
        if int(done.value):
            break
    assert len(out) == n, f"{pfx} read got {len(out)} != {n}"
    return bytes(out)


@cocotb.test(timeout_time=10, timeout_unit="ms")
async def concurrent_dual_bus(dut):
    """Run concurrent P1 (RAM A) and P2 (RAM B) write+read bursts; check 0 APS6404L errors & record cycles."""
    for pfx in ("p1", "p2"):
        getattr(dut, f"{pfx}_req_valid").value = 0
        getattr(dut, f"{pfx}_req_we").value = 0
        getattr(dut, f"{pfx}_req_addr").value = 0
        getattr(dut, f"{pfx}_req_len").value = 0
        getattr(dut, f"{pfx}_wdata").value = 0

    dut.rst_n.value = 0
    await Timer(200, "ns")
    dut.rst_n.value = 1
    while not int(dut.mem_ready.value):
        await Timer(5, "us")

    assert int(dut.ram_a_id.value) == 0x0D5D, f"ram_a_id={int(dut.ram_a_id.value):#x}"
    assert int(dut.ram_b_id.value) == 0x0D5D, f"ram_b_id={int(dut.ram_b_id.value):#x}"

    n_iter = 6
    b_len = 32

    async def worker(pfx, base, seed):
        for k in range(n_iter):
            addr = base + k * b_len
            pat = bytes(((seed + k * 29 + i * 7) & 0xFF) for i in range(b_len))
            await _burst_write(dut, pfx, addr, pat)
            got = await _burst_read(dut, pfx, addr, b_len)
            assert got == pat, f"{pfx} iter {k} mismatch at {addr:#x}"

    c0 = int(dut.cyc_cnt.value)
    t1 = cocotb.start_soon(worker("p1", 0x1010000, 11))
    t2 = cocotb.start_soon(worker("p2", 0x1810000, 97))
    await t1
    await t2
    elapsed = int(dut.cyc_cnt.value) - c0

    e0a = int(dut.pmod0.ram_a.err_total.value)
    e0b = int(dut.pmod0.ram_b.err_total.value)
    e1a = int(dut.pmod1.ram_a.err_total.value)
    assert (e0a, e0b, e1a) == (0, 0, 0), f"APS6404L errors: {(e0a, e0b, e1a)}"

    out_path = os.environ.get("CYCLES_FILE")
    if out_path:
        Path(out_path).write_text(f"{elapsed}\n")
    dut._log.info(f"concurrent_dual_bus completed in {elapsed} cycles, 0 APS6404L errors")
