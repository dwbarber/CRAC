"""Overlay plane (addon/17) in display_top: whole VGA frames bit-exact against
cracmodel.overlay.vga_with_overlay, main underrun_count == 0, overlay misses == 0 unless stated.

Link configurations are the tb/display ones (idle25 / gpu25 / gpu50 / overload). mem_rom holds
FB0 (test_fb) and the overlay buffer at OVL_BASE 0x10C_0000. The overlay CSRs are shadowed in
tb_overlay on vsync_evt exactly like crac_core.

Feature-off proofs: OVERLAY_EN=1 with OVL_CTRL.en=0 gives the same pin dump and P0 event trace
as OVERLAY_EN=0, and OVERLAY_EN=0 gives the same pin dump and bus counters as the parent
branch's display RTL (rebuilt from git) in the unchanged tb/display harness.
"""
import json
import random
import subprocess
from pathlib import Path

import numpy as np
import pytest
import os
from common.run import run as _run_sim, REPO
from cracmodel import display, frame, overlay

HERE = Path(__file__).parent
TAG = os.environ.get("OVL_BUILD_TAG", "")    # separate build/ dirs for concurrent runs of this bench


def run(name, *a, **k):
    return _run_sim(TAG + name, *a, **k)
PARENT_REV = "bf40134"        # addon/16b-rt-frame: the parent this branch must match with the feature off
RTL = [REPO / "rtl/pkg/crac_mem_pkg.sv", REPO / "rtl/pkg/crac_pkg.sv", *sorted((REPO / "rtl/common").glob("*.sv")),
       *sorted((REPO / "rtl/display").glob("*.sv"))]
SRCS = [*RTL, REPO / "fpga/bram/mem_rom.sv", HERE / "tb_overlay.sv"]
MEM_BASE = 0x100_0000
OVL_BASE = overlay.OVL_BASE_DEFAULT          # 0x10C_0000
LINK = {
    "idle25": dict(params=dict(LAT_CYC=32, BYTE_CYC=4, GPU_CYC=160, CHUNK=16, WM=48), env=dict(GPU_EN=0)),
    "gpu25":  dict(params=dict(LAT_CYC=32, BYTE_CYC=4, GPU_CYC=160, CHUNK=16, WM=48), env=dict(GPU_EN=1)),
    "gpu50":  dict(params=dict(LAT_CYC=16, BYTE_CYC=2, GPU_CYC=144, CHUNK=32, WM=40), env=dict(GPU_EN=1)),
}
PARENT_SHARE_GPU25 = 0.549


def frames_from_dump(path, rgb_bits=6):
    from display.test_display import frames_from_dump as f      # same pin format
    return f(path, rgb_bits)


def text_buffer(bpp=2, seed=None, rows=240):
    """Overlay buffer (bytes from OVL_BASE): text lines with shadow, plus optional seeded noise rows."""
    buf = overlay.new_buffer(rows)
    lines = ["CRAC OVERLAY 0123456789 !?#$%&*()[]{}<>",
             "the quick brown fox jumps over the lazy",
             "THE QUICK BROWN FOX JUMPS OVER THE LAZY",
             "  pqgjy ~`'\"^_|\\/:;,.+-=@  ",
             "LLM> tokens stream here ... ok"]
    for k in range(rows // 8):
        if k % 3 != 2:
            t = lines[k % len(lines)]
            overlay.draw_text(buf, k % 3, k, t[:40 - (k % 3)], bpp)
    if seed is not None:                     # random values in every third text row band
        rng = random.Random(seed)
        for k in range(2, rows // 8, 3):
            for r in range(8):
                o = (8 * k + r) * overlay.ROW_STRIDE
                buf[o:o + 40 * bpp] = bytes(rng.getrandbits(8) for _ in range(40 * bpp))
    return buf


def mem_image(build: Path, fb_idx, bufs):
    """mem_rom image: FB0 at offset 0, overlay buffers at {25-bit address: bytes}."""
    lines = ["@0"] + [f"{b:02x}" for b in frame.pack_fb(fb_idx)]
    for addr, data in bufs.items():
        lines.append(f"@{addr - MEM_BASE:x}")
        lines += [f"{b:02x}" for b in data]
    (build / "mem.mem").write_text("\n".join(lines) + "\n")


def cfg_env(c: overlay.OverlayCfg):
    return json.dumps(dict(en=int(c.enable), key=c.key, map=c.map16(), base=c.base, y0=c.y0, h=c.h))


def run_bench(name, link, cfg, bufs, params=None, env=None, fb=None):
    fb = display.test_fb() if fb is None else fb
    lk = LINK[link]
    p = dict(lk["params"], OVL_BPP=cfg.bpp, OVL_REPLAY=int(cfg.replay))
    p.update(params or {})
    e = {"FRAMES": 2, **lk["env"], "OVL_CFG": cfg_env(cfg)}
    e.update(env or {})
    build = run(f"overlay_{name}", SRCS, "tb_overlay", "cocotb_overlay", parameters=p, test_dir=HERE,
                env=e, prepare=lambda b: mem_image(b, fb, bufs))
    res = json.loads((build / "result.json").read_text())
    return build, res


def check_frames(imgs, expects, tag):
    assert len(imgs) == len(expects), f"{tag}: {len(imgs)} frames captured, {len(expects)} expected"
    for k, (img, want) in enumerate(zip(imgs, expects)):
        bad = np.argwhere(img != want)
        assert bad.size == 0, (f"{tag} frame {k}: {len(bad)} wrong px, first at (y,x)={tuple(bad[0])} "
                               f"got {img[tuple(bad[0])]:#x} want {want[tuple(bad[0])]:#x}")


def ovl_cfg(**kw):
    kw.setdefault("enable", True)
    kw.setdefault("base", OVL_BASE)
    return overlay.OverlayCfg(**kw)


# ------------------------------------------------------------------------------------------ 10
@pytest.mark.parametrize("link", ["idle25", "gpu25", "gpu50"])
def test_overlay_frames(link):
    """Full-screen (h=240) 2 bpp text + shadow + seeded noise over test_fb."""
    cfg = ovl_cfg(bpp=2, y0=0, h=240)
    buf = text_buffer(2, seed=17)
    build, res = run_bench(f"frames_{link}", link, cfg, {OVL_BASE: buf})
    want = overlay.vga_with_overlay(display.test_fb(), buf, cfg)
    check_frames(frames_from_dump(build / "dump.txt"), [want, want], link)
    assert res["underruns"] == 0 and res["ovl_misses"] == 0, res
    assert res["frame_on"][1:] == [1, 1], res
    if link == "gpu25":
        exp = PARENT_SHARE_GPU25 + overlay.band_share(2, True, 240)
        assert abs(res["scan_share"] - exp) < 0.03, f"P0 share {res['scan_share']:.3f} vs est {exp:.3f}"
        assert abs(0.687 - exp) < 0.005


# ------------------------------------------------------------------------------------------ 11
def test_overlay_band():
    """8 text lines at the bottom (y0=176, h=64) under gpu25 contention; bus share +0.037."""
    cfg = ovl_cfg(bpp=2, y0=176, h=64)
    buf = text_buffer(2, rows=64)
    build, res = run_bench("band_gpu25", "gpu25", cfg, {OVL_BASE: buf})
    want = overlay.vga_with_overlay(display.test_fb(), buf, cfg)
    check_frames(frames_from_dump(build / "dump.txt"), [want, want], "band")
    assert res["underruns"] == 0 and res["ovl_misses"] == 0, res
    exp = PARENT_SHARE_GPU25 + overlay.band_share(2, True, 64)
    assert abs(res["scan_share"] - exp) < 0.03, f"P0 share {res['scan_share']:.3f} vs est {exp:.3f}"
    assert abs(0.586 - exp) < 0.005


# ------------------------------------------------------------------------------------------ 12
def test_overlay_cfg_change_next_frame():
    """base/y0/h/key/map written mid frame 0: frame 0 shows the old config, frames 1-2 the new."""
    base_b = OVL_BASE + 0x4000
    c0 = ovl_cfg(bpp=2, y0=16, h=100)
    c1 = ovl_cfg(bpp=2, y0=40, h=120, key=2, cmap=(9, 12, 0, 5), base=base_b)
    buf_a = text_buffer(2, seed=3, rows=100)
    buf_b = text_buffer(2, seed=4, rows=120)
    build, res = run_bench("cfg_change", "gpu25", c0, {OVL_BASE: buf_a, base_b: buf_b},
                           env=dict(FRAMES=3, OVL_CFG1=cfg_env(c1), CHANGE_FRAME=0))
    w0 = overlay.vga_with_overlay(display.test_fb(), buf_a, c0)
    w1 = overlay.vga_with_overlay(display.test_fb(), buf_b, c1)
    assert (w0 != w1).any()
    check_frames(frames_from_dump(build / "dump.txt"), [w0, w1, w1], "cfg_change")
    assert res["underruns"] == 0 and res["ovl_misses"] == 0, res


# ------------------------------------------------------------------------------------------ 13
def test_overlay_rgb444_soft_h_scanlines():
    """RGB444 palette with soft-H and 5/8 scanlines: overlay pixels never blend, FB pixels blend
    with their FB neighbour, dimming applies to overlay pixels too."""
    pal12 = display.PALETTES_444["studio_444"]
    cfg = ovl_cfg(bpp=2, y0=8, h=200, cmap=(0, 15, 1, 6))
    buf = text_buffer(2, seed=5, rows=200)
    build, res = run_bench("rgb444", "idle25", cfg, {OVL_BASE: buf}, params=dict(PAL_RGB_BITS=12),
                           env=dict(SCANLINES=1, SOFT_H=1, PAL12_HEX=",".join(f"{c:03x}" for c in pal12)))
    want = overlay.vga_with_overlay(display.test_fb(), buf, cfg, pal=pal12, rgb_bits=12,
                                    scanlines=True, soft_h=True)
    check_frames(frames_from_dump(build / "dump.txt", 12), [want, want], "rgb444")
    assert res["underruns"] == 0 and res["ovl_misses"] == 0, res


# ------------------------------------------------------------------------------------------ 14
def test_overlay_test_pattern():
    """CTRL.test_pattern: colour bars unchanged with the overlay enabled; the overlay stream keeps
    popping (no misses)."""
    cfg = ovl_cfg(bpp=2, y0=0, h=240)
    buf = text_buffer(2, seed=6)
    build, res = run_bench("bars", "idle25", cfg, {OVL_BASE: buf}, env=dict(TEST_PATTERN=1))
    want = display.hw_test_pattern()
    assert (overlay.vga_with_overlay(display.test_fb(), buf, cfg, test_pattern=True) == want).all()
    check_frames(frames_from_dump(build / "dump.txt"), [want, want], "bars")
    assert res["underruns"] == 0 and res["ovl_misses"] == 0, res


# ------------------------------------------------------------------------------------------ 15
def _parent_display_build():
    """Parent branch display RTL (git show) in the unchanged tb/display harness, gpu25 + idle25."""
    out = {}
    pdir = REPO / "build" / f"{TAG}overlay_parent_rtl"
    pdir.mkdir(parents=True, exist_ok=True)
    files = subprocess.run(["git", "-C", str(REPO), "ls-tree", "--name-only", PARENT_REV,
                            "rtl/pkg/", "rtl/common/", "rtl/display/"], check=True,
                           capture_output=True, text=True).stdout.split()
    srcs = {}
    for f in files:
        if not f.endswith(".sv"):
            continue
        dst = pdir / f.replace("/", "__")
        dst.write_text(subprocess.run(["git", "-C", str(REPO), "show", f"{PARENT_REV}:{f}"], check=True,
                                      capture_output=True, text=True).stdout)
        srcs[f] = dst
    order = [srcs["rtl/pkg/crac_mem_pkg.sv"], srcs["rtl/pkg/crac_pkg.sv"]] + \
        [v for k, v in sorted(srcs.items()) if not k.startswith("rtl/pkg/")]
    psrcs = [*order, REPO / "fpga/bram/mem_rom.sv", REPO / "tb/display/tb_display.sv"]
    for link in ("idle25", "gpu25"):
        lk = LINK[link]
        b = run(f"overlay_parent_{link}", psrcs, "tb_display", "cocotb_display", parameters=lk["params"],
                test_dir=REPO / "tb/display", env={"FRAMES": 2, **lk["env"]},
                prepare=lambda d: display.write_memh(frame.pack_fb(display.test_fb()), str(d / "testfb.mem")))
        out[link] = b
    return out


def test_overlay_off_identical():
    """OVERLAY_EN=1 + en=0 == OVERLAY_EN=0 (pin dump and P0 trace), and OVERLAY_EN=0 == parent
    RTL (pin dump and bus counters), for idle25 and gpu25."""
    parent = _parent_display_build()
    buf = text_buffer(2, seed=7)
    for link in ("idle25", "gpu25"):
        off = ovl_cfg(enable=False, bpp=2, y0=0, h=240)
        b1, r1 = run_bench(f"off_en1_{link}", link, off, {OVL_BASE: buf}, params=dict(OVERLAY_EN=1))
        b0, r0 = run_bench(f"off_en0_{link}", link, off, {OVL_BASE: buf}, params=dict(OVERLAY_EN=0))
        d1, d0 = (b / "dump.txt" for b in (b1, b0))
        assert d1.read_bytes() == d0.read_bytes(), f"{link}: pin dump differs, OVERLAY_EN=1/en=0 vs OVERLAY_EN=0"
        assert (b1 / "bus.txt").read_bytes() == (b0 / "bus.txt").read_bytes(), f"{link}: P0 trace differs"
        assert r1["ovl_reqs"] == 0 and r1["any_frame_on"] == 0 and r1["ovl_misses"] == 0, r1
        for k in ("underruns", "scan_share", "gpu_share"):
            assert r1[k] == r0[k], (k, r1[k], r0[k])
        pd = parent[link] / "dump.txt"
        assert d0.read_bytes() == pd.read_bytes(), f"{link}: OVERLAY_EN=0 pin dump differs from parent {PARENT_REV}"
        pu, ps, pg = (float(x) for x in (parent[link] / "result.txt").read_text().split())
        assert (r0["underruns"], r0["scan_share"], r0["gpu_share"]) == (pu, ps, pg), (r0, pu, ps, pg)
        check_frames(frames_from_dump(d0), [display.vga_from_index(display.test_fb())] * 2, f"off_{link}")


# ------------------------------------------------------------------------------------------ 16
@pytest.mark.parametrize("link", ["idle25", "gpu25"])
def test_overlay_bpp1_refetch(link):
    """Small build option OVL_BPP=1, OVL_REPLAY=0 (refetch every VGA line, 32 B FIFO)."""
    cfg = ovl_cfg(bpp=1, replay=False, y0=0, h=240, key=1, cmap=(4, 0, 0, 0))   # value 0 opaque -> idx 4
    buf = text_buffer(1, seed=8)
    build, res = run_bench(f"bpp1_{link}", link, cfg, {OVL_BASE: buf})
    want = overlay.vga_with_overlay(display.test_fb(), buf, cfg)
    check_frames(frames_from_dump(build / "dump.txt"), [want, want], f"bpp1_{link}")
    assert res["underruns"] == 0 and res["ovl_misses"] == 0, res
    if link == "gpu25":
        exp = PARENT_SHARE_GPU25 + overlay.band_share(1, False, 240)
        assert abs(res["scan_share"] - exp) < 0.03, f"P0 share {res['scan_share']:.3f} vs est {exp:.3f}"


# ------------------------------------------------------------------------------------------ 17
def _miss_blocks(img, full, none, bpp, replay):
    """Every overlay byte slot (8 VGA px at 2 bpp, 16 at 1 bpp) must equal the full-overlay
    image or the transparent (missed) one. Returns the set of (line, byte) slots shown missed."""
    span = 8 if bpp == 2 else 16
    missed = set()
    for ln in range(480):
        if (img[ln] == full[ln]).all():
            continue
        for b in range(640 // span):
            s = slice(b * span, (b + 1) * span)
            if (img[ln, s] == full[ln, s]).all():
                continue
            assert (img[ln, s] == none[ln, s]).all(), f"line {ln} byte {b}: neither overlay nor transparent"
            missed.add((ln, b))
    if replay:                                    # the SR keeps the key fill: odd line == even line
        def visible(l, b):
            sl = slice(b * span, (b + 1) * span)
            return (full[l, sl] != none[l, sl]).any()
        bad = [(l, b) for l, b in missed if visible(l ^ 1, b) and (l ^ 1, b) not in missed]
        assert not bad, f"replay: miss on one line of a source row only, at {bad[:4]}"
    return missed


def test_overlay_miss_recovery():
    """Overlay FIFO wr_en held low for 40 us (2000 core clk) in frame 0 (spec 8 #17).
    The dropped bytes never arrive, so the overlay stream stays shifted until the drain window
    realigns it: frame 0 is exact above the fault, misses are counted, the main scanout keeps
    0 underruns, and frame 1 is exact again. (The spec's "transparent bytes only" outcome holds for
    late bytes, not for dropped ones; late-byte starvation is covered by test_overlay_overload.)"""
    cfg = ovl_cfg(bpp=2, y0=0, h=240)
    buf = text_buffer(2, seed=9)
    build, res = run_bench("miss", "idle25", cfg, {OVL_BASE: buf}, env=dict(STARVE="0,5000,40"))
    full = overlay.vga_with_overlay(display.test_fb(), buf, cfg)
    imgs = frames_from_dump(build / "dump.txt")
    assert len(imgs) == 2
    bad = np.flatnonzero((imgs[0] != full).any(1))
    assert bad.size, "dropping overlay FIFO writes changed nothing in frame 0"
    t_line = int((5000 - 35 * 31.8) / 31.8)                    # VGA line where the fault starts (est.)
    assert bad[0] >= t_line - 4, f"frame 0 wrong from line {bad[0]}, before the fault (~{t_line})"
    check_frames(imgs[1:], [full], "miss frame 1")
    assert res["underruns"] == 0, res
    assert res["ovl_misses"] > 0, f"dropped bytes produced no overlay miss: {res}"


@pytest.mark.parametrize("tag,stall,frames,transparent_only_frame,recover_from", [
    ("100us",      "0,5000,100",    3, None, 1),
    ("12ms_vsync", "0,10000,12000", 4, 1,    2),
])
def test_overlay_gate_stall(tag, stall, frames, transparent_only_frame, recover_from):
    """Force ovl_port_mux.gate low under gpu25 load (100 us mid-frame, and 12 ms across vsync).
    Because bytes are delayed rather than dropped (and debt saturation 0xFF is sticky until drain),
    every affected byte slot shows either the exact overlay or transparent-only (never shifted),
    for the 12 ms across-vsync stall frame N+1 is transparent-only, frame N+2 recovers bit-exact,
    and main scanout keeps 0 underruns."""
    cfg = ovl_cfg(bpp=2, y0=0, h=240)
    buf = text_buffer(2, seed=11)
    build, res = run_bench(f"gate_stall_{tag}", "gpu25", cfg, {OVL_BASE: buf},
                           env=dict(FRAMES=frames, GATE_STALL=stall))
    full = overlay.vga_with_overlay(display.test_fb(), buf, cfg)
    none = display.vga_from_index(display.test_fb())
    imgs = frames_from_dump(build / "dump.txt")
    assert len(imgs) == frames
    assert res["underruns"] == 0, res
    assert res["ovl_misses"] > 0, f"{tag}: gate stall produced no overlay miss: {res}"
    missed0 = _miss_blocks(imgs[0], full, none, bpp=2, replay=True)
    assert missed0, f"{tag}: frame 0 had no transparent-only missed slots"
    if transparent_only_frame is not None:
        check_frames([imgs[transparent_only_frame]], [none], f"gate_stall_{tag} frame {transparent_only_frame} transparent")
    check_frames(imgs[recover_from:], [full] * (frames - recover_from), f"gate_stall_{tag} recovered")


# ------------------------------------------------------------------------------------------ 18
def test_overlay_overload():
    """128 B-class GPU bursts (544 clk) at 25 MHz: main underruns are counted; once contention stops
    both main and overlay recover and the last frame is exact."""
    cfg = ovl_cfg(bpp=2, y0=0, h=240)
    buf = text_buffer(2, seed=10)
    build, res = run_bench("overload", "gpu25", cfg, {OVL_BASE: buf},
                           params=dict(GPU_CYC=544, ASSERT_NO_UNDERRUN=0), env=dict(FRAMES=4, GPU_OFF_AFTER=2))
    imgs = frames_from_dump(build / "dump.txt")
    assert len(imgs) == 4
    assert res["underruns"] > 0, "544-clk GPU bursts at 25 MHz must underrun the main scanout"
    want = overlay.vga_with_overlay(display.test_fb(), buf, cfg)
    check_frames(imgs[-1:], [want], "overload recovered")


# ------------------------------------------------------------------- randomized (fixed seeds)
@pytest.mark.parametrize("seed", [101, 202])
def test_overlay_random(seed):
    """Random key/map/window/buffer and a random framebuffer, gpu25, two frames bit-exact."""
    rng = random.Random(seed)
    y0 = rng.randrange(0, 200)
    cfg = ovl_cfg(bpp=2, y0=y0, h=rng.randrange(1, 256), key=rng.randrange(4),
                  cmap=tuple(rng.randrange(16) for _ in range(4)))
    buf = bytes(rng.getrandbits(8) for _ in range(240 * 128))
    fb = np.array([[rng.randrange(16) for _ in range(320)] for _ in range(240)], np.uint8)
    build, res = run_bench(f"random_{seed}", "gpu25", cfg, {OVL_BASE: buf}, fb=fb)
    want = overlay.vga_with_overlay(fb, buf, cfg)
    check_frames(frames_from_dump(build / "dump.txt"), [want, want], f"random_{seed}")
    assert res["underruns"] == 0 and res["ovl_misses"] == 0, res
