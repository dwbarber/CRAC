"""S6 unit tests for tools/rt_render.py: scene/BVH build, --model, --dry-run, --sim UART E2E, PNG + diff."""
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

from common.run import REPO

for _p in (REPO / "model", REPO / "tools"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import crac_uart  # noqa: E402
import rt_render as rr  # noqa: E402
from cracmodel import compute as cm  # noqa: E402
from cracmodel import display, frame  # noqa: E402
from cracmodel import rt_frame as rf  # noqa: E402
from cracmodel import rt_unit as rt  # noqa: E402


def test_build_scenes_and_json(tmp_path):
    """Built-in scenes (demo, simple, pyramid) and JSON scenes build valid BVH2 + shade tables."""
    s_demo = rr.build_scene("demo")
    assert len(s_demo.tris) == 56
    assert len(s_demo.shade_table) == 2 * len(s_demo.tris)

    s_simple = rr.build_scene("simple")
    assert len(s_simple.tris) == 14
    s_pyr = rr.build_scene("pyramid", light=(-1000, 4000, -1000))
    assert len(s_pyr.tris) == 20
    assert s_pyr.camera.light == (-1000, 4000, -1000)

    spec = {
        "cam_pos": [0, 2000, -4500],
        "look_at": [0, 300, 300],
        "light": [-1500, 4000, -1200],
        "bg": 15,
        "objects": [
            {"name": "box", "type": "box", "center": [0, 400, 200], "half": [400, 400, 400], "mat": [4, 4]},
        ],
    }
    jp = tmp_path / "custom.json"
    jp.write_text(json.dumps(spec))
    s_json = rr.build_scene(str(jp))
    assert len(s_json.tris) == 12
    assert s_json.camera.pos == (0, 2000, -4500)


def test_dry_run_uart_sequence():
    """--dry-run exercises full Port 3 upload, shade kernel load, and per-span raygen/shadow/shade CSRs."""
    scene = rr.build_scene("demo")
    c, br = rr.make_sim_crac(execute=False)
    res = rr.drive_rt_frame(c, scene, x0=0, y0=0, w=320, h=240, readback=False)

    # 320 px wide -> span_rows(320) = 24 -> 10 spans for 240 rows
    assert len(res["spans"]) == 10
    assert len(br.rt_gos) == 20  # 10 raygen + 10 shadow
    assert [m for m, _ in br.rt_gos] == [rt.MODE_RAYGEN, rt.MODE_SHADOW] * 10
    assert len(br.comp_gos) == 10
    assert all(g == (160, 24) for g in br.comp_gos)

    # Verify uploaded memory in bridge matches scene buffers byte-for-byte
    assert bytes(br.mem[scene.bvh_base:scene.bvh_base + len(scene.bvh)]) == scene.bvh
    assert bytes(br.mem[scene.tri_base:scene.tri_base + len(scene.tri_bytes)]) == scene.tri_bytes
    assert bytes(br.mem[rf.RT_CAM_OFF:rf.RT_CAM_OFF + rt.CAM_BYTES]) == scene.camera.pack()
    tbl_off = rf.RT_HITWIN_OFF + rf.RT_TBL_OFF
    assert bytes(br.mem[tbl_off:tbl_off + len(scene.shade_table)]) == scene.shade_table

    # Verify loaded compute shade kernel matches cracmodel.compute.build_rt_shade_kernel()
    want_prog = cm.build_rt_shade_kernel()
    assert br.prog[:len(want_prog)] == want_prog
    assert br.regs[crac_uart.REGS["RT_BVH_BASE"]] == crac_uart.RAMA + scene.bvh_base
    assert br.regs[crac_uart.REGS["RT_TRI_BASE"]] == crac_uart.RAMA + scene.tri_base
    assert br.regs[crac_uart.REGS["RT_CAM_BASE"]] == crac_uart.RAMA + rf.RT_CAM_OFF
    assert br.regs[crac_uart.REGS["RT_HIT_BASE"]] == crac_uart.RAMA + rf.RT_HITWIN_OFF


def test_sim_mode_e2e_bit_exact_and_png(tmp_path):
    """Full end-to-end --sim pipeline over crac_uart.Crac matches golden model bit-exact (0 diff px)."""
    out_png = tmp_path / "sim.png"
    idx_png = tmp_path / "sim_idx.png"
    diff_png = tmp_path / "sim_diff.png"
    rc = rr.main([
        "--sim", "--scene", "demo", "--region", "80,88,64,48",
        "--out", str(out_png), "--index", str(idx_png), "--diff", str(diff_png),
    ])
    assert rc == 0
    assert out_png.exists() and idx_png.exists() and diff_png.exists()

    # Check PNG dimensions and that the rendered tile contains multiple palette colors (not blank)
    rgb = np.asarray(Image.open(out_png))
    assert rgb.shape == (rf.FB_H, rf.FB_W, 3)
    got_idx = frame.load_index_png(str(idx_png))
    tile = got_idx[88:136, 80:144]
    assert len(set(tile.flatten().tolist())) >= 4, "expected multiple shaded colors in demo tile"

    # Compare against golden model directly
    ref = rf.render_rt_frame(rr.build_scene("demo"), x0=80, y0=88, w=64, h=48)
    assert np.array_equal(got_idx, ref["idx"])

    # Multi-span --sim check (w=320, h=28 -> 2 spans: 24 + 4 rows) on simple scene
    c, br = rr.make_sim_crac(execute=True)
    s_simple = rr.build_scene("simple")
    hw2 = rr.drive_rt_frame(c, s_simple, x0=0, y0=100, w=320, h=28, readback=True)
    assert len(hw2["spans"]) == 2
    ref2 = rf.render_rt_frame(s_simple, x0=0, y0=100, w=320, h=28)
    assert rr.compare_indices(hw2["idx"], ref2["idx"], (0, 100, 320, 28))["diff_pixels"] == 0


def test_cli_model_and_dry_run_modes(tmp_path):
    """CLI --model and --dry-run exit 0 and emit valid PNGs."""
    out_png = tmp_path / "model.png"
    rc_m = rr.main(["--model", "--scene", "simple", "--region", "96,80,48,40", "--out", str(out_png)])
    assert rc_m == 0 and out_png.exists()
    assert np.asarray(Image.open(out_png)).shape == (rf.FB_H, rf.FB_W, 3)

    rc_d = rr.main(["--dry-run", "--scene", "demo"])
    assert rc_d == 0


def test_compare_and_diff_png_highlights_mismatches(tmp_path):
    """compare_indices and save_diff_png accurately report and mark mismatched pixels."""
    ref = rf.render_rt_frame(rr.build_scene("simple"), x0=112, y0=96, w=32, h=24)["idx"]
    got = ref.copy()
    # Inject 3 known mismatches inside the tile
    pts = [(115, 100), (120, 105), (130, 110)]
    for x, y in pts:
        got[y, x] = (int(got[y, x]) + 1) & 0xF

    cmp = rr.compare_indices(got, ref, (112, 96, 32, 24))
    assert cmp["diff_pixels"] == 3
    assert cmp["first_mismatch"][:2] == (115, 100)

    diff_path = tmp_path / "diff.png"
    rr.save_diff_png(got, ref, display.DEFAULT_PALETTE, diff_path)
    diff_rgb = np.asarray(Image.open(diff_path))
    assert diff_rgb.shape == (rf.FB_H, rf.FB_W, 3)
    for x, y in pts:
        assert tuple(diff_rgb[y, x].tolist()) == (255, 0, 255)
    # Unchanged pixel is dimmed reference, not magenta
    assert tuple(diff_rgb[96, 112].tolist()) != (255, 0, 255)
