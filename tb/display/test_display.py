"""M1.1 display path: whole VGA frames, bit-exact against the golden model, plus sync timing.

Configurations (mem_rom emulates the PSRAM link):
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

def frames_from_dump(path: Path, rgb_bits: int = 6):
    v = np.array([int(l, 16) for l in path.read_text().split()], dtype=np.uint16)
    mask = (1 << rgb_bits) - 1
    vs_s, hs_s, de_s = rgb_bits, rgb_bits + 1, rgb_bits + 2
    de, hs, vs = (v >> de_s) & 1, (v >> hs_s) & 1, (v >> vs_s) & 1
    rgb = (v & mask).astype(np.uint16 if rgb_bits > 8 else np.uint8)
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


@pytest.mark.parametrize("name,rgb_bits,scanlines,soft_h,legacy_chk", [
    ("rgb444_basic",              12, 0, 0, False),
    ("rgb444_legacy_pal6_zeroes", 12, 0, 0, True),
    ("rgb444_scanlines",          12, 1, 0, False),
    ("rgb444_soft_h",             12, 0, 1, False),
    ("rgb444_both",               12, 1, 1, False),
    ("rgb222_scanlines",           6, 1, 0, False),
])
def test_display_visual_quality(name, rgb_bits, scanlines, soft_h, legacy_chk):
    """Step 4 & 5: RGB444 palette, legacy PALETTE0 clear of pal_lo, 5/8 scanlines, and soft_h upscale."""
    pal12 = display.PALETTES_444["studio_444"]
    env = dict(FRAMES=2, GPU_EN=0, SCANLINES=scanlines, SOFT_H=soft_h)
    if legacy_chk:
        env["LEGACY_PAL6_CHECK"] = "1"
        env["PAL6_HEX"] = ",".join(f"{c:02x}" for c in display.DEFAULT_PALETTE)
        pal_ref = display.pal6_to_12(display.DEFAULT_PALETTE)
    elif rgb_bits == 12:
        env["PAL12_HEX"] = ",".join(f"{c:03x}" for c in pal12)
        pal_ref = pal12
    else:
        pal_ref = display.DEFAULT_PALETTE
    build = run(f"display_{name}", SRCS, "tb_display", "cocotb_display",
                parameters=dict(LAT_CYC=32, BYTE_CYC=4, GPU_CYC=160, CHUNK=16, WM=48, PAL_RGB_BITS=rgb_bits),
                test_dir=HERE, env=env, prepare=write_fb)
    frames = frames_from_dump(build / "dump.txt", rgb_bits=rgb_bits)
    underruns, _, _ = (float(x) for x in (build / "result.txt").read_text().split())
    assert underruns == 0
    expect = display.vga_from_index(display.test_fb(), pal=pal_ref, rgb_bits=rgb_bits,
                                    scanlines=bool(scanlines), soft_h=bool(soft_h))
    assert len(frames) == 2
    for k, img in enumerate(frames):
        bad = np.argwhere(img != expect)
        assert bad.size == 0, f"{name} frame {k}: {len(bad)} wrong px, first at (y,x)={tuple(bad[0])}"
