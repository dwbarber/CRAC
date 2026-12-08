"""RT frame flow on tb_rt_fx: raygen (mode 1) -> shadow pass (mode 2) -> shade kernel (compute_core)
per span, with VGA scanout active, for a region of the model demo scene. Shared by the 16x16 case in
tb/rt (test-fast) and the 80x60 case in tb/rt_frame (test-rt-frame).
"""
from pathlib import Path

import numpy as np
from PIL import Image

from common.run import REPO
from cracmodel import compute as cm
from cracmodel import display
from cracmodel import rt_frame as rf
from cracmodel import rt_unit as rt
from rtfx import RAMA, Script, check_go, first_diff, simulate


def build_flow(scene, x0, y0, w, h, scan=True):
    """Script for the region; the Script's model memory runs the same gos (RT + compute dispatch)."""
    mem = bytearray(rf.MEM_BYTES)
    rf.load_scene(mem, scene)
    s = Script(mem, frame_en=True)
    hw = rf.RT_HITWIN_OFF
    prog = cm.build_rt_shade_kernel()
    assert len(prog) <= 48
    if scan:
        s.w("CTRL", 1 << 2)                       # VGA scanout on: P0 contends with RT and compute
    s.w("IRQ_EXT_EN", 0x14)
    s.w("COMP_PIDX", 0)
    for ins in prog:
        s.w("COMP_PDATA", ins)
    s.rt_regs(bvh=scene.bvh_base, tri=scene.tri_base, cam=rf.RT_CAM_OFF, hit=hw)
    ctrl = lambda mode: rt.ctrl_word(mode, t_min=scene.t_min)  # noqa: E731
    rows = rf.span_rows(w)
    spans = []
    for k, ys in enumerate(range(y0, y0 + h, rows)):
        hh = min(rows, y0 + h - ys)
        sp = rt.Span(x0, ys, w, hh)
        spans.append((k, sp))
        to = 400 * w * hh + 2000                 # us of sim time: generous per-pixel budget
        s.rt_regs(span=sp)
        s.go_rt(ctrl(rt.MODE_RAYGEN), f"rg{k}", timeout_us=to)
        s.go_rt(ctrl(rt.MODE_SHADOW), f"sh{k}", timeout_us=to)
        s.dump(hw, rt.HIT_BYTES * w * hh, f"hits{k}")
        fb_off = rf.FB0_OFF + ys * rf.FB_STRIDE + x0 // 2
        s.w("COMP_GRID", (hh << 16) | (w // 2))
        s.w("COMP_BASE0", RAMA + hw)
        s.w("COMP_BASE1", RAMA + fb_off)
        s.w("COMP_ARG01", (scene.bg << 16) | rf.RT_TBL_OFF)
        s.w("COMP_ARG23", rf.FB_STRIDE)
        s.go_comp(f"comp{k}", timeout_us=to)
        cm.run_dispatch(prog, s.mem, w // 2, hh, base0=hw, base1=fb_off,
                        args=(rf.RT_TBL_OFF, scene.bg, rf.FB_STRIDE, 0))
    s.dump(rf.FB0_OFF, rf.FB_BYTES, "fb")
    if scan:
        s.underrun("ur")
    return s, spans


def crop_idx(fb: bytes, x0, y0, w, h):
    return rf.fb_to_index(fb)[y0:y0 + h, x0:x0 + w]


def write_png(path: Path, got: np.ndarray, want: np.ndarray, scale=4):
    """RTL | model | diff (red = mismatch) of palette-index crops, RGB222 default palette."""
    pal = np.array([[((c >> 4) & 3) * 85, ((c >> 2) & 3) * 85, (c & 3) * 85]
                    for c in display.DEFAULT_PALETTE[:16]], dtype=np.uint8)
    diff = np.zeros((*got.shape, 3), dtype=np.uint8)
    diff[got != want] = (255, 0, 0)
    gap = np.full((got.shape[0], 2, 3), 255, dtype=np.uint8)
    img = np.concatenate([pal[got], gap, pal[want], gap, diff], axis=1)
    img = img.repeat(scale, axis=0).repeat(scale, axis=1)
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(img).save(path)


def run_flow(name, x0, y0, w, h):
    """Simulate and check: hits and FB bytes equal to the model, zero underruns, PNG in build/."""
    scene = rf.demo_scene()
    s, spans = build_flow(scene, x0, y0, w, h)
    res, sim_dir = simulate(name, s, rt_frame_en=1)
    ref = rf.render_rt_frame(scene, x0, y0, w, h)          # independent end-to-end model path
    png = REPO / "build" / "rt_frame" / f"{name}.png"
    if "fb" in res:
        write_png(png, crop_idx(res["fb"], x0, y0, w, h), crop_idx(ref["fb"], x0, y0, w, h))
    for k, sp in spans:
        for tag in (f"rg{k}", f"sh{k}", f"comp{k}"):
            check_go(res, tag)
        assert res[f"hits{k}"] == s.exp[f"hits{k}"], \
            f"span {k} {sp}: hits after shadow pass: {first_diff(res[f'hits{k}'], s.exp[f'hits{k}'])}"
    assert s.exp["fb"] == ref["fb"], "lockstep model and render_rt_frame disagree (model issue)"
    got, want = crop_idx(res["fb"], x0, y0, w, h), crop_idx(ref["fb"], x0, y0, w, h)
    bad = np.argwhere(got != want)
    assert not len(bad), (f"{len(bad)} pixels differ; first at x={x0 + bad[0][1]} y={y0 + bad[0][0]}: "
                          f"RTL {got[tuple(bad[0])]} model {want[tuple(bad[0])]} (see {png})")
    assert res["fb"] == ref["fb"], f"FB0 bytes outside the region changed: {first_diff(res['fb'], ref['fb'], 256)}"
    assert res["ur"]["sticky"] == 0 and res["ur"]["count"] == 0, f"scanout underrun: {res['ur']}"
    # The region shows the scene: more than one shade, some shadow and some background
    tf = [int.from_bytes(ref["hits"][i + 2:i + 4], "little") for i in range(0, len(ref["hits"]), 8)]
    stats = dict(miss=sum(t == rt.MISS for t in tf),
                 shadow=sum(t != rt.MISS and bool(t & rt.SHADOW_BIT) for t in tf),
                 lit=sum(t != rt.MISS and not t & rt.SHADOW_BIT for t in tf),
                 colours=len(np.unique(want)), png=str(png), sim_dir=str(sim_dir))
    return stats
