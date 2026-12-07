"""cocotb side of tb_fw_demo: reset, wait for the firmware sentinel, dump the regions in dumps.json."""
import json
import cocotb
from cocotb.triggers import FallingEdge, RisingEdge, Timer


def parse_memh(text: str) -> bytes:
    out = bytearray()
    for line in text.splitlines():
        s = line.split("//")[0].strip()
        if s and not s.startswith("@"):
            out.extend(int(t, 16) for t in s.split())
    return bytes(out)


async def dump(dut, lo, hi):
    await FallingEdge(dut.clk_core)
    dut.dump_lo.value = lo
    dut.dump_hi.value = hi
    dut.dump_pulse.value = 1
    await RisingEdge(dut.clk_core)
    await FallingEdge(dut.clk_core)
    dut.dump_pulse.value = 0
    await Timer(1, "ns")
    with open("dump.mem") as f:
        data = parse_memh(f.read())
    assert len(data) == hi - lo + 1, f"dump {lo:#x}..{hi:#x}: got {len(data)} bytes"
    return data.hex()


@cocotb.test(timeout_time=250, timeout_unit="ms")
async def fw_demo(dut):
    """Run fw.hex to its sentinel, then dump the regions listed in dumps.json."""
    with open("dumps.json") as f:
        dumps = json.load(f)
    dut.rst_n.value = 0
    dut.dump_pulse.value = 0
    dut.dump_lo.value = 0
    dut.dump_hi.value = 0
    await Timer(200, "ns")
    dut.rst_n.value = 1
    cp = dut.u_top.u_gpu.u_core.g_cp.u_cp
    t_us = 0
    while True:
        await Timer(20, "us")
        t_us += 20
        s = int(dut.sentinel.value)
        if s != 0:
            break
        if t_us % 5000 == 0:          # progress: CPU pc, ring pointers, cmd_proc state, fence
            dut._log.info(f"{t_us} us: pc={int(dut.u_cpu.pc.value):#x} rptr={int(cp.rb_rptr.value):#x} "
                          f"wptr={int(cp.rb_wptr.value):#x} st={int(cp.st.value)} fence={int(cp.fence_val.value)} "
                          f"busy={int(cp.busy_vec.value):#x} frames={int(dut.nframes.value)}")
    res = {"sentinel": s, "w0": int(dut.fw_word0.value), "w1": int(dut.fw_word1.value),
           "fence": int(dut.fw_fence.value), "cyc": int(dut.cyc.value),
           "underrun": int(dut.dbg_underrun.value), "nframes": int(dut.nframes.value)}
    for tag, lo, hi in dumps:
        res[tag] = await dump(dut, lo, hi)
    with open("results.json", "w") as f:
        json.dump(res, f)
    assert s == 0x600DF00D, f"firmware sentinel {s:#010x}"
