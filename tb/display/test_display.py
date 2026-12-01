"""M1.1 display path: whole VGA frames, bit-exact against the golden model, plus sync timing.

Configurations (link model; mem_rom emulates the PSRAM link):
  idle25   : 25 MHz SCK timing, no other traffic
  gpu25    : 25 MHz SCK, GPU bursts of 32 B (16+64 SCK = 160 core clk), chunk 16 / wm 48
  gpu50    : 50 MHz SCK, GPU bursts of 64 B (16+128 SCK = 144 core clk), chunk 32 / wm 40
  bars     : CTRL.test_pattern hardware colour bars
  overload : 25 MHz with 128 B GPU bursts (Ref §3 "underruns badly"): underruns must be
             counted, then contention stops and the following frames must be exact again.
"""
from pathlib import Path
import numpy as np
import pytest
from common.run import run, REPO
from cracmodel import display, frame

HERE = Path(__file__).parent
SRCS = [REPO / "rtl/pkg/crac_mem_pkg.sv", REPO / "rtl/pkg/crac_pkg.sv", *sorted((REPO / "rtl/common").glob("*.sv")),
        *sorted((REPO / "rtl/display").glob("*.sv")), REPO / "fpga/bram/mem_rom.sv", HERE / "tb_display.sv"]
H_TOT, V_TOT = 800, 525

def write_fb(build: Path):
    display.write_memh(frame.pack_fb(display.test_fb()), str(build / "testfb.mem"))

def frames_from_dump(path: Path):
    v = np.array([int(l, 16) for l in path.read_text().split()], dtype=np.uint16)
    de, hs, vs, rgb = (v >> 8) & 1, (v >> 7) & 1, (v >> 6) & 1, (v & 0x3F).astype(np.uint8)
    falls = np.flatnonzero((vs[:-1] == 1) & (vs[1:] == 0)) + 1          # vsync start
    out = []
    for a, b in zip(falls[:-1], falls[1:]):
        assert b - a == H_TOT * V_TOT, f"frame length {b - a}"
        assert vs[a:a + 2 * H_TOT].sum() == 0 and vs[a + 2 * H_TOT] == 1, "vsync width != 2 lines"
        d = de[a:b]
        assert d.sum() == 640 * 480, f"active pixels {d.sum()}"
        img = rgb[a:b][d == 1].reshape(480, 640)
        # hsync: 96 low, starting 16 pixels after each active run ends
        first_line = a + 35 * H_TOT                                    # vsync 2 + back porch 33 lines
        de_end = first_line + 640
        assert de[first_line:de_end].all() and de[de_end] == 0
        assert hs[de_end:de_end + 16].all() and not hs[de_end + 16:de_end + 112].any() \
            and hs[de_end + 112] == 1, "hsync position/width"
        out.append(img)
    return out

CONFIGS = {
    "idle25":   dict(params=dict(LAT_CYC=32, BYTE_CYC=4, GPU_CYC=160, CHUNK=16, WM=48), env=dict(GPU_EN=0)),
    "gpu25":    dict(params=dict(LAT_CYC=32, BYTE_CYC=4, GPU_CYC=160, CHUNK=16, WM=48), env=dict(GPU_EN=1)),
    "gpu50":    dict(params=dict(LAT_CYC=16, BYTE_CYC=2, GPU_CYC=144, CHUNK=32, WM=40), env=dict(GPU_EN=1)),
    "bars":     dict(params=dict(LAT_CYC=32, BYTE_CYC=4, GPU_CYC=160, CHUNK=16, WM=48),
                     env=dict(GPU_EN=0, TEST_PATTERN=1)),
    "overload": dict(params=dict(LAT_CYC=32, BYTE_CYC=4, GPU_CYC=544, CHUNK=16, WM=48, ASSERT_NO_UNDERRUN=0),
                     env=dict(GPU_EN=1, FRAMES=4, GPU_OFF_AFTER=2)),
}

@pytest.mark.parametrize("cfg", list(CONFIGS))
def test_display_frames(cfg):
    c = CONFIGS[cfg]
    env = {"FRAMES": 2, **c["env"]}
    build = run(f"display_{cfg}", SRCS, "tb_display", "cocotb_display", parameters=c["params"],
                test_dir=HERE, env=env, prepare=write_fb)
    frames = frames_from_dump(build / "dump.txt")
    underruns, so_share, gpu_share = (float(x) for x in (build / "result.txt").read_text().split())
    expect = display.hw_test_pattern() if env.get("TEST_PATTERN") else display.vga_from_index(display.test_fb())
    displayed = frames             # the dump starts at the vsync that arms scanout
    assert len(displayed) == env["FRAMES"]
    if cfg == "overload":
        assert underruns > 0, "128 B GPU bursts at 25 MHz must underrun (Ref §3)"
        assert (displayed[-1] == expect).all(), "display did not recover after contention stopped"
        return
    assert underruns == 0
    for k, img in enumerate(displayed):
        bad = np.argwhere(img != expect)
        assert bad.size == 0, f"frame {k}: {len(bad)} wrong pixels, first at (y,x)={tuple(bad[0])}"
    if cfg == "gpu25":
        assert abs(so_share - 0.549) < 0.03, f"scanout share {so_share:.3f} vs model 0.549"
