"""Golden references for the demo firmware (sw/demos/{mandel_zoom,story,blur,pong}.c).

Each ref_<demo>() returns the bench preload image (RAM A offset -> bytes) and what the firmware must
leave behind, computed with the golden models only (cracmodel.compute / tensor_mac / overlay /
raster, tools/story_model.py, tools/crac_game.py). Shared by tb/fw_demo (RTL) and tb/libcrac (host).
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[2]
for p in (REPO / "model", REPO / "tools"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from cracmodel import compute as cm  # noqa: E402
from cracmodel import overlay as ov  # noqa: E402
from cracmodel import raster  # noqa: E402
import gen_libcrac_headers as gh  # noqa: E402
import story_model as sm  # noqa: E402
import crac_game as cg  # noqa: E402

FB0_OFF, FB1_OFF, FB_STRIDE, FB_BYTES = 0x00000, 0x10000, 256, 240 * 256
DEMO_OK = 0x600DF00D
FONT = {ov.OVL_FONT_OFF: ov.font_image(2)}
OVL_DUMP = ("ovl", ov.OVL_BUF_OFF, ov.OVL_BUF_OFF + ov.OVL_BUF_BYTES - 1)
FB0_DUMP = ("fb0", FB0_OFF, FB0_OFF + FB_BYTES - 1)


def _u16(v: int) -> int:
    return v & 0xFFFF


def overlay(*texts, bpp: int = 2) -> bytes:
    """Overlay buffer after the given (col, row, text) draws (each demo_caption clears its row first)."""
    buf = ov.new_buffer()
    for col, row, text in texts:
        buf[row * 1024:(row + 1) * 1024] = bytes(1024)
        ov.draw_text(buf, col, row, text, bpp=bpp)
    return bytes(buf)


def font(bpp: int = 2) -> dict:
    return {ov.OVL_FONT_OFF: ov.font_image(bpp)}


def ref_mandel_zoom(bpp: int = 2) -> dict:
    p = gh.MANDEL
    mem = bytearray(0x10_0000)
    prog = cm.build_mandelbrot_kernel()
    tw, th = p["TILE_W"], p["TILE_H"]
    total = 0
    for k in range(p["ZOOMS"]):
        dx = p["DX0"] >> k
        scr = p["SCRATCH_OFF"] + k * tw * th
        cm.run_dispatch(prog, mem, tw, th, scr, scr,
                        (_u16(p["CX"] - (tw // 2) * dx), _u16(p["CY"] - (th // 2) * dx), dx, dx))
        it = np.frombuffer(bytes(mem[scr:scr + tw * th]), np.uint8).reshape(th, tw)
        total += int(it.sum())
        fb = FB0_OFF + p["TILE_Y"] * FB_STRIDE + (p["TILE_X0"] + k * p["TILE_DX"]) // 2
        for y in range(th):
            row = it[y]
            mem[fb + y * FB_STRIDE:fb + y * FB_STRIDE + tw // 2] = bytes((row[0::2] & 15) | ((row[1::2] & 15) << 4))
    last = f"MANDELBROT ZOOM x{1 << (p['ZOOMS'] - 1)}"
    nscr = p["ZOOMS"] * tw * th
    return dict(
        preload=font(bpp), w0=p["ZOOMS"], w1=total, fences=p["ZOOMS"] + 1,
        dumps=[FB0_DUMP, OVL_DUMP, ("scratch", p["SCRATCH_OFF"], p["SCRATCH_OFF"] + nscr - 1)],
        want={"fb0": bytes(mem[FB0_OFF:FB0_OFF + FB_BYTES]),
              "scratch": bytes(mem[p["SCRATCH_OFF"]:p["SCRATCH_OFF"] + nscr]),
              "ovl": overlay((p["CAPTION_COL"], p["CAPTION_ROW"], last), bpp=bpp)},
        iters=[np.frombuffer(bytes(mem[p["SCRATCH_OFF"] + k * tw * th:p["SCRATCH_OFF"] + (k + 1) * tw * th]),
                             np.uint8) for k in range(p["ZOOMS"])])


def blur_source() -> np.ndarray:
    p = gh.BLUR
    return np.array([[gh.blur_pattern(x, y) for x in range(2 * p["SRC_WB"])] for y in range(p["SRC_H"])], np.uint8)


def ref_blur() -> dict:
    p = gh.BLUR
    mem = bytearray(0x10_0000)
    img = blur_source()
    for y in range(p["SRC_H"]):
        o = FB0_OFF + (p["SRC_Y"] + y) * FB_STRIDE + p["SRC_XB"]
        mem[o:o + p["SRC_WB"]] = bytes(img[y, 0::2] | (img[y, 1::2] << 4))
    gw, gh_ = p["SRC_WB"] - 2, p["SRC_H"] - 2
    cm.run_dispatch(cm.build_blur3x3_kernel(), mem, gw, gh_,
                    FB0_OFF + p["SRC_Y"] * FB_STRIDE + p["SRC_XB"],
                    FB0_OFF + (p["SRC_Y"] + 1) * FB_STRIDE + p["SRC_XB"] + 1 + p["DST_DXB"], (FB_STRIDE, 0, 0, 0))
    return dict(
        preload=dict(FONT), w0=2 * gw * gh_, w1=gw * gh_, fences=1,
        dumps=[FB0_DUMP, OVL_DUMP],
        want={"fb0": bytes(mem[FB0_OFF:FB0_OFF + FB_BYTES]),
              "ovl": overlay((p["CAPTION_COL"], p["CAPTION_ROW"], "BLUR 3X3"))},
        blur=cm.blur3x3_ref(img, 2, 1, 2 * gw, gh_))


def ref_story(model: sm.StoryModel | None = None, bpp: int = 2) -> dict:
    m = sm.build() if model is None else model
    text, mem = sm.generate_mac(m)
    assert text == sm.generate_ref(m)
    pre = font(bpp)
    pre.update(m.image())
    nwords = (sm.N_TOKENS + 4) // 4
    tbytes = text.encode().ljust(4 * nwords, b"\0")
    v = len(m.vocab)
    logits = np.frombuffer(bytes(mem[sm.Y2_OFF:sm.Y2_OFF + 4 * v]), "<i4")
    return dict(
        preload=pre, w0=sm.N_TOKENS, w1=int(logits.max()) & 0xFFFFFFFF, fences=2 * sm.N_TOKENS + 1, text=text,
        dumps=[OVL_DUMP, ("text", sm.TEXT_OFF, sm.TEXT_OFF + len(tbytes) - 1),
               ("bufs", sm.X_OFF, sm.Y2_OFF + 4 * v - 1)],
        want={"ovl": overlay((1, 1, "INT8 MAC STORY"), (1, 3, sm.PHRASE[:2] + text), bpp=bpp),
              "text": tbytes, "bufs": bytes(mem[sm.X_OFF:sm.Y2_OFF + 4 * v])})


def ref_story_stories260k() -> tuple[dict, str]:
    """Golden ref for sw/demos/story.hex preloaded with quantized stories260K weight slices."""
    m, src = sm.from_stories260k_slice()
    return ref_story(m), src


PONG_FRAMES = 4
PONG_SCRIPT = 0x5A       # bit 2f = up, bit 2f+1 = down (pong.c default)


def ref_pong(nframes: int = PONG_FRAMES, script: int = PONG_SCRIPT) -> dict:
    """crac_game.PongGame frames (index images) with the scripted input."""
    g = cg.PongGame()
    frames = []
    for f in range(nframes):
        pad = (script >> (2 * f)) & 3
        g.step(pad_up=bool(pad & 1), pad_down=bool(pad & 2))
        fb, _ = raster.Renderer(clear_color=0, clear_color_en=True, clear_z_en=False).frame(g.scene_tris())
        frames.append(fb)
    return dict(preload={}, w0=(g.ball_x & 0xFFFF) | (g.ball_y << 16), w1=g.p1_y | (g.p2_y << 16),
                fences=nframes + 1, dumps=[], want={}, frames=frames, game=g)


STAGE_D = 4              # crac_pkg::STAGE_D
STAGE_E = 5              # crac_pkg::STAGE_E


def ref_stage_e(name: str) -> dict:
    """sw/demos/{mandel_zoom,story}_e.c on the Stage E profile: same results, 1 bpp captions."""
    ref = {"mandel_zoom_e": ref_mandel_zoom, "story_e": ref_story}[name](bpp=1)
    ref["stage"] = STAGE_E
    return ref


def ref_stage_d(nframes: int = PONG_FRAMES, script: int = PONG_SCRIPT) -> dict:
    """sw/demos/stage_d.c: the pong frames plus the 1 bpp HUD line of the last frame; status word 1 is
    PERF_RASTER_CYC (checked for range, not bit-exact: the model is not cycle accurate)."""
    ref = ref_pong(nframes, script)
    g = ref["game"]
    buf = ov.new_buffer()
    ov.draw_text(buf, 1, 0, f"P1 {g.score1 % 10}  P2 {g.score2 % 10}  FRAME {(nframes - 1) % 10}", bpp=1)
    ref.update(preload={ov.OVL_FONT_OFF: ov.font_image(1)}, w1=None, fences=nframes + 2,  # + finish before the perf read
               dumps=[OVL_DUMP], want={"ovl": bytes(buf)},
               stage=STAGE_D)
    return ref


def ref_vtx_cull() -> dict:
    """Golden ref for sw/demos/vtx_cull.c (S5): compute vertex-transform + backface/frustum culling."""
    p = gh.VTX_CULL
    tris = gh.VTX_CULL_TRIS
    verts = [v for t in tris for v in t]
    mem = bytearray(0x10_0000)
    in_bytes = b"".join(bytes((x & 0xFF, y & 0xFF, z & 0xFF, 0)) for x, y, z in verts)
    mem[p["IN_OFF"]:p["IN_OFF"] + len(in_bytes)] = in_bytes

    cm.run_dispatch(cm.build_vtx_xform_kernel(), mem, len(verts), 1,
                    p["IN_OFF"], p["XFORM_OFF"],
                    (p["COS_Q412"] & 0xFFFF, p["SIN_Q412"] & 0xFFFF, p["CX_BIAS"], p["CY_BIAS"]))
    cm.run_dispatch(cm.build_tri_cull_kernel(), mem, len(tris), 1,
                    p["XFORM_OFF"], p["FLAGS_OFF"])

    xformed = bytes(mem[p["XFORM_OFF"]:p["XFORM_OFF"] + 4 * len(verts)])
    flags = bytes(mem[p["FLAGS_OFF"]:p["FLAGS_OFF"] + len(tris)])
    assert xformed == cm.vtx_xform_ref(verts, p["COS_Q412"], p["SIN_Q412"], p["CX_BIAS"], p["CY_BIAS"])
    assert flags == cm.tri_cull_ref(xformed)

    n_vis = sum(1 for f in flags if f == cm.CULL_VISIBLE)
    n_frust = sum(1 for f in flags if f == cm.CULL_FRUSTUM)
    n_back = sum(1 for f in flags if f == cm.CULL_BACKFACE)
    return dict(
        preload=dict(FONT),
        w0=n_vis,
        w1=(n_frust << 16) | n_back,
        fences=2,
        dumps=[
            OVL_DUMP,
            ("xform", p["XFORM_OFF"], p["XFORM_OFF"] + len(xformed) - 1),
            ("flags", p["FLAGS_OFF"], p["FLAGS_OFF"] + len(flags) - 1),
        ],
        want={
            "ovl": overlay((p["CAPTION_COL"], p["CAPTION_ROW"], "COMPUTE VTX CULL")),
            "xform": xformed,
            "flags": flags,
        },
        flags=list(flags),
    )
