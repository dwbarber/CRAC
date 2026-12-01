"""Drives tb_display: reset, enable, run N frames (awaiting only vsync edges), with optional
contention switched off part-way (recovery check). Frame comparison is done afterwards in
pytest from the pin dump. Knobs come in through environment variables."""
import os
import cocotb
from cocotb.triggers import Timer, FallingEdge

@cocotb.test()
async def run_frames(dut):
    frames   = int(os.environ.get("FRAMES", "3"))
    gpu_off  = int(os.environ.get("GPU_OFF_AFTER", "-1"))     # vsync count at which contention stops
    dut.rst_n.value = 0
    dut.test_pattern.value = int(os.environ.get("TEST_PATTERN", "0"))
    dut.scan_en.value = 1
    dut.gpu_en.value = int(os.environ.get("GPU_EN", "0"))
    dut.stall_force.value = 0
    await Timer(200, "ns")
    dut.rst_n.value = 1
    vs = dut.vs_n
    names = ("cyc_total", "cyc_scan", "cyc_gpu")
    for k in range(frames + 1):          # +1: the first vsync arms scanout
        await FallingEdge(vs)
        if k == 0:                       # measure bus share over displayed frames only
            t0 = [int(getattr(dut, n).value) for n in names]
        if k == gpu_off:
            dut.gpu_en.value = 0
    t1 = [int(getattr(dut, n).value) for n in names]
    await Timer(1, "us")
    tot, scan, gpu = (b - a for a, b in zip(t0, t1))
    dut._log.info(f"bus share: scanout {scan/tot:.3f}  gpu {gpu/tot:.3f}  "
                  f"underruns {int(dut.underrun_count.value)}")
    with open("result.txt", "w") as f:
        f.write(f"{int(dut.underrun_count.value)} {scan/tot} {gpu/tot}\n")
