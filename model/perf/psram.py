"""PSRAM/QPI transaction timing, matched to rtl/psram_ctrl (qpi_phy + mem_port_split + psram_ctrl).

All times are core clocks. Calibrated against the full-chip Verilator run (tb_chip_vsim, 50 MHz core,
sck_div = 1, cs_gap = 1, sample_dly = 3): grant -> done is 31 + 4N clocks for an N-byte EBh read and
19 + 4N for an N-byte 38h write, and the next grant can come one clock after done.

QPI units (one SCK period each): command 2, address 6, dummy 6 (reads only), data 2 per byte.
Each SCK period is 2 * sck_div core clocks; a fixed 3-clock load/finish overhead and one gap clock
(cs_gap = 1) are added.
"""

F_CORE_FPGA_MHZ = 50.0
F_PIX_MHZ = 1000.0 / 39.75          # Basys 3 MMCM pixel clock (25.157 MHz)
H_TOTAL, V_TOTAL, H_ACTIVE, V_ACTIVE = 800, 525, 640, 480
V_FP, V_SYNC = 10, 2
SRC_ROW_BYTES = 160                  # 320 px * 4 bpp
SCAN_FIFO_DEPTH = 64
PAGE_BYTES = 1024
RD_DUMMY = 6


def cap_for(sck_div: int) -> int:
    """psram_ctrl cap_max: tCEM <= 8 us burst cap by SCK divider (burst_cap CSR = 0)."""
    d = max(1, sck_div)
    return {1: 32, 2: 32, 3: 24, 4: 16, 5: 11, 6: 8, 7: 5}.get(d, 4)


def busy_clocks(we: bool, nbytes: int, sck_div: int = 1, cs_gap: int = 1) -> int:
    """Bus occupancy of one sub-burst: grant to next possible grant (done + gap)."""
    units = 2 + 6 + (0 if we else RD_DUMMY) + 2 * nbytes
    return 2 * max(1, sck_div) * units + 3 + max(1, cs_gap)


def done_offset(we: bool, nbytes: int, sck_div: int = 1, cs_gap: int = 1) -> int:
    """Grant -> done pulse (the clock the client sees its sub-burst finish)."""
    return busy_clocks(we, nbytes, sck_div, cs_gap) - max(1, cs_gap)


def byte_arrival_offsets(nbytes: int, sck_div: int = 1):
    """Grant -> rvalid clock of each read byte (last byte 2 clocks before done at sck_div 1)."""
    k = 2 * max(1, sck_div)
    first = k * (2 + 6 + RD_DUMMY) + 2 * k          # after cmd/addr/dummy and one byte (2 units)
    return [first + i * 2 * k for i in range(nbytes)]


def split(addr: int, nbytes: int, cap: int):
    """mem_port_split: sub-bursts clamped to cap and (PSRAM only) to the 1 KiB page."""
    out = []
    a, left = addr, nbytes
    while left > 0:
        sub = min(left, cap)
        if a >> 24 & 1:
            sub = min(sub, PAGE_BYTES - (a & (PAGE_BYTES - 1)))
        out.append((a, sub))
        a += sub
        left -= sub
    return out


def vsync_period_clocks(f_core_mhz: float = F_CORE_FPGA_MHZ) -> float:
    return H_TOTAL * V_TOTAL * f_core_mhz / F_PIX_MHZ
