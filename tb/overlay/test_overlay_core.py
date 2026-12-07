"""Overlay plane through crac_core on the APS6404L timing model: font over PORT3, text drawn by
COPY, raster rendering a baked scene underneath, frames bit-exact against
raster.Renderer + overlay.vga_with_overlay, main UNDERRUN_COUNT == 0 (ASSERT_NO_UNDERRUN=1)."""
import json
from pathlib import Path

import numpy as np
import pytest
import os
from common.run import run as _run_sim, corner, REPO, PSRAM_MODEL
from cracmodel import bake, display, frame, overlay, raster, record

HERE = Path(__file__).parent
TAG = os.environ.get("OVL_BUILD_TAG", "")    # separate build/ dirs for concurrent runs of this bench


def run(name, *a, **k):
    return _run_sim(TAG + name, *a, **k)
BASE = overlay.OVL_BASE_DEFAULT


def srcs():
    rtl = [REPO / "rtl/pkg/crac_mem_pkg.sv", REPO / "rtl/pkg/crac_pkg.sv"] + sorted(
        p for p in (REPO / "rtl").rglob("*.sv") if p.parent.name not in ("pkg", "chip"))
    return [PSRAM_MODEL / "rtl/aps6404l.v", PSRAM_MODEL / "rtl/qspi_pmod.v", REPO / "tb/models/w25q128.v",
            *rtl, HERE / "tb_overlay_core.sv"]


def read_memh(path: Path, n: int) -> bytes:
    out = bytearray()
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("//") or line.startswith("@"):
            continue
        out.append(int(line, 16) if "x" not in line.lower() else 0xEE)
        if len(out) >= n:
            break
    return bytes(out)


def scene():
    """Baked 4-frame cube loop; every VGA frame must show one of these renders (or the FB preload)."""
    words = bake.cube_anim(4)
    r = raster.Renderer()
    renders = [r.frame(f)[0] for f in raster.split_frames(words)]
    return record.to_bytes(words), renders


def run_core(tag, texts, cfg, env=None):
    data, rendered = scene()

    def prep(b):
        display.write_memh(frame.pack_fb(display.test_fb()), str(b / "fb.mem"))
        display.write_memh(data, str(b / "bake.mem"))
        display.write_memh(bytes(overlay.OVL_BUF_BYTES), str(b / "ovl_clear.mem"))
    p = corner("max")
    p.update(DELAY_MODE=0, OVL_BPP=cfg.bpp, OVL_REPLAY=int(cfg.replay))
    w = cfg.csr_words()
    e = dict(TEXTS=json.dumps(texts), OVL_BPP=cfg.bpp,
             OVL_CFG=json.dumps(dict(ctrl=w[overlay.CSR_OVL_CTRL], base=w[overlay.CSR_OVL_BASE],
                                     win=w[overlay.CSR_OVL_WIN])))
    e.update(env or {})
    build = run(f"overlay_core_{tag}", srcs(), "tb_overlay_core", "cocotb_overlay_core", parameters=p,
                includes=[PSRAM_MODEL / "rtl"], test_dir=HERE, env=e, prepare=prep, testcase="text_over_scene")
    res = json.loads((build / "result.json").read_text())
    # model: the same text in a fresh buffer
    buf = overlay.new_buffer()
    for col, row, t in texts:
        overlay.draw_text(buf, col, row, t, cfg.bpp)
    return build, res, buf, rendered


def check_core(build, res, buf, rendered, cfg, frames_strict=True):
    assert res["model_errors"] == [0, 0, 0], res
    assert res["underruns"] == 0, f"main scanout underran: {res}"
    assert res["reset"] == [overlay.CTRL_RESET, overlay.OVL_BASE_DEFAULT, overlay.WIN_RESET, 0], \
        [hex(x) for x in res["reset"]]
    got_buf = read_memh(build / "ovl_buf.mem", overlay.OVL_BUF_BYTES)
    rows = [r for r in range(240) if got_buf[r * 128:(r + 1) * 128] != bytes(buf[r * 128:(r + 1) * 128])]
    assert not rows, f"overlay buffer after COPY differs from draw_text in rows {rows[:6]}"
    assert (res["status"] >> 16) & 1 == 1, f"OVL_STATUS.frame_on not set: {res['status']:#x}"
    from display.test_display import frames_from_dump
    imgs = frames_from_dump(build / "dump.txt")
    cands = {f"render{k}": overlay.vga_with_overlay(fb, buf, cfg) for k, fb in enumerate(rendered)}
    cands["preload"] = overlay.vga_with_overlay(display.test_fb(), buf, cfg)
    misses = res["status"] & 0xFFFF
    assert res["raster_frames"] >= res.get("min_frames", 3), f"raster should keep rendering: {res}"
    if not frames_strict and misses:
        return misses
    for k, img in enumerate(imgs[-2:]):
        errs = {n: int((img != c).sum()) for n, c in cands.items()}
        assert min(errs.values()) == 0, f"VGA frame -{2 - k}: wrong px vs {errs}"
    return misses


def test_overlay_core_text_over_scene():
    """Text band (y0=160, h=80) drawn by COPY over the rendered cube; 0 main underruns, 0 misses."""
    cfg = overlay.OverlayCfg(enable=True, bpp=2, base=BASE, y0=160, h=80)
    texts = [[0, 0, "CRAC> hello, overlay"], [2, 3, "fps 60 tri 12"], [30, 9, "~END~"]]
    build, res, buf, rendered = run_core("text", texts, cfg)
    misses = check_core(build, res, buf, rendered, cfg)
    assert misses == 0, f"overlay misses {misses}"


def test_overlay_core_max_load():
    """Full-screen overlay (h=240) + raster looping the scene + a looping 4 KiB COPY on P4:
    UNDERRUN_COUNT == 0 is hard; overlay misses are reported (target 0) and the frames are
    checked when there are none."""
    cfg = overlay.OverlayCfg(enable=True, bpp=2, base=BASE, y0=0, h=240)
    texts = [[0, 0, "MAX LOAD"], [10, 14, "middle"], [32, 29, "bottom"]]
    build, res, buf, rendered = run_core("maxload", texts, cfg, env=dict(COPY_LOOP=1, MIN_RASTER_FRAMES=2))
    misses = check_core(build, res, buf, rendered, cfg, frames_strict=False)
    print(f"max load: overlay misses {misses}, copy loops {res['copy_loops']}, raster frames {res['raster_frames']}")
    assert res["copy_loops"] >= 2, res
    if misses:                                 # spec: reported, target 0 (main underruns are the hard limit)
        import warnings
        warnings.warn(f"overlay misses under max load: {misses}")


def test_overlay_core_midframe_csr():
    """Mid-frame OVL_* CSR writes via crac_core's real CSR bus path: shadow latch at vsync prevents
    mid-frame tearing on frame 0 (cfg0 -> cfg1) and frame 1 (cfg1 -> en=0), taking effect cleanly
    on frame 1 and frame 2 respectively with 0 underruns and 0 misses."""
    fb = display.test_fb()
    base_a = BASE
    base_b = BASE + 0x4000
    cfg0 = overlay.OverlayCfg(enable=True, bpp=2, base=base_a, y0=16, h=80)
    cfg1 = overlay.OverlayCfg(enable=True, bpp=2, base=base_b, y0=40, h=100, key=2, cmap=(9, 12, 0, 5))
    cfg2 = overlay.OverlayCfg(enable=False, bpp=2, base=base_b, y0=40, h=100, key=2, cmap=(9, 12, 0, 5))

    buf_a = overlay.new_buffer(rows=80)
    overlay.draw_text(buf_a, 1, 1, "FRAME 0 OLD CFG", 2)
    overlay.draw_text(buf_a, 4, 6, "NO TEARING HERE", 2)
    buf_b = overlay.new_buffer(rows=100)
    overlay.draw_text(buf_b, 2, 2, "FRAME 1 NEW CFG", 2)
    overlay.draw_text(buf_b, 6, 9, "SHADOW APPLIED!", 2)

    combined = bytearray(overlay.OVL_BUF_BYTES)
    combined[0:len(buf_a)] = buf_a
    combined[0x4000:0x4000 + len(buf_b)] = buf_b

    def prep(b):
        display.write_memh(frame.pack_fb(fb), str(b / "fb.mem"))
        display.write_memh(bytes(combined), str(b / "ovl_clear.mem"))

    def cfg_words(c):
        w = c.csr_words()
        return json.dumps(dict(ctrl=w[overlay.CSR_OVL_CTRL], base=w[overlay.CSR_OVL_BASE],
                               win=w[overlay.CSR_OVL_WIN]))

    p = corner("max")
    p.update(DELAY_MODE=0, OVL_BPP=2, OVL_REPLAY=1, BAKE_PSRAM="")
    e = dict(OVL_CFG0=cfg_words(cfg0), OVL_CFG1=cfg_words(cfg1), OVL_CFG2=cfg_words(cfg2))
    build = run("overlay_core_midframe", srcs(), "tb_overlay_core", "cocotb_overlay_core", parameters=p,
                includes=[PSRAM_MODEL / "rtl"], test_dir=HERE, env=e, prepare=prep,
                testcase="midframe_csr_change")
    res = json.loads((build / "result.json").read_text())
    assert res["model_errors"] == [0, 0, 0], res
    assert res["underruns"] == 0, res
    assert (res["status"] & 0xFFFF) == 0, f"overlay misses during midframe CSR test: {res}"

    from display.test_display import frames_from_dump
    imgs = frames_from_dump(build / "dump.txt")
    w0 = overlay.vga_with_overlay(fb, buf_a, cfg0)
    w1 = overlay.vga_with_overlay(fb, buf_b, cfg1)
    w2 = display.vga_from_index(fb)
    assert (w0 != w1).any() and (w1 != w2).any() and (w0 != w2).any()
    assert len(imgs) == 3, f"expected 3 frames, got {len(imgs)}"
    for k, (got, want, label) in enumerate([(imgs[0], w0, "frame0_cfg0"),
                                            (imgs[1], w1, "frame1_cfg1"),
                                            (imgs[2], w2, "frame2_off")]):
        bad = np.argwhere(got != want)
        assert bad.size == 0, (f"{label}: {len(bad)} wrong px, first at {tuple(bad[0])} "
                               f"got {got[tuple(bad[0])]:#x} want {want[tuple(bad[0])]:#x}")
