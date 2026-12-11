"""crac_m1_1_top on simulated pins: the frame read back from vgaRed/Green/Blue[3:2] must equal
the golden model (wiring, reset, BRAM init, RGB222 -> 12-bit DAC mapping)."""
from pathlib import Path
import numpy as np
import pytest
from common.run import run, REPO
from cracmodel import display, frame

HERE = Path(__file__).parent

def srcs():
    rtl = [REPO / "rtl/pkg/crac_mem_pkg.sv", REPO / "rtl/pkg/crac_pkg.sv"] + sorted(p for p in (REPO / "rtl").rglob("*.sv") if p.parent.name != "pkg")
    return rtl + sorted((REPO / "fpga").rglob("*.sv")) + [REPO / "tb/fpga_stubs/xilinx_stubs.sv", HERE / "tb_fpga_top.sv"]

def write_fb(build: Path):
    display.write_memh(frame.pack_fb(display.test_fb()), str(build / "testfb.mem"))

@pytest.mark.parametrize("sw,expect", [(0, "fb"), (1, "bars")])
def test_fpga_top_pins(sw, expect):
    build = run(f"fpga_top_sw{sw}", srcs(), "tb_fpga_top", "cocotb_fpga_top", test_dir=HERE,
                env=dict(SW=sw), prepare=write_fb)
    v = np.array([int(l, 16) for l in (build / "pins.txt").read_text().split()], dtype=np.uint16)
    hs, vs = (v >> 13) & 1, (v >> 12) & 1
    r, g, b = (v >> 8) & 0xF, (v >> 4) & 0xF, v & 0xF
    assert not ((r | g | b) & 0b0011).any(), "low DAC bits must stay 0"
    rgb = ((r >> 2) << 4) | ((g >> 2) << 2) | (b >> 2)
    falls = np.flatnonzero((vs[:-1] == 1) & (vs[1:] == 0)) + 1
    assert len(falls) >= 3
    a = falls[1]                                         # second full frame
    img = np.stack([rgb[a + (35 + L) * 800: a + (35 + L) * 800 + 640] for L in range(480)])
    want = display.vga_from_index(display.test_fb()) if expect == "fb" else display.hw_test_pattern()
    bad = np.argwhere(img != want)
    assert bad.size == 0, f"{len(bad)} wrong pixels, first at {tuple(bad[0])}"
    # blanking must be black
    assert (rgb[a + 35 * 800 + 640: a + 35 * 800 + 800] == 0).all()
