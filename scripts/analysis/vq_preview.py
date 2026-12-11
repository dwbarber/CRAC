#!/usr/bin/env python3
"""Render before/after comparison previews for the visual-quality branch and count distinct ramp colors."""
import argparse
import sys
from pathlib import Path

import numpy as np
from PIL import Image

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "model"))
sys.path.insert(0, str(REPO / "tools"))

from cracmodel import display, geom, image, raster, record, shader  # noqa: E402
import render_model  # noqa: E402

OUT_DIR = REPO / "sim" / "frames" / "visual_quality"
SUZANNE = REPO / "assets" / "models" / "suzanne.obj"
POSE_SUZANNE = (15.0, 342.0, 322.0)


def count_ramp_colors():
    """Count unique output colors per ramp for single-hue 4-shade vs hue-shifting 8/16-shade palettes."""
    specs = [
        ("default (grey/R/G/B, 4x4)", image.PALETTES["default"], 4),
        ("saturn (4x4)",               image.PALETTES["saturn"], 4),
        ("cool_warm_8 (hue-shift 2x8)", image.PALETTES["cool_warm_8"], 8),
        ("sunset_16 (hue-shift 1x16)",  image.PALETTES["sunset_16"], 16),
        ("ocean_16 (hue-shift 1x16)",   image.PALETTES["ocean_16"], 16),
        ("studio_16 (hue-shift 1x16)",  image.PALETTES["studio_16"], 16),
    ]
    rows = []
    for label, pal, nsh in specs:
        counts = [len(set(pal[i:i + nsh])) for i in range(0, 16, nsh)]
        rows.append((label, nsh, counts, len(set(pal))))
    return rows


def render_step1():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    print("=== Distinct RGB222 Colors Per Ramp ===")
    for label, nsh, counts, total in count_ramp_colors():
        print(f"  {label:30s}: per_ramp={counts}, total_unique={total}/16")

    # Suzanne (CC0) 4 / 8 / 16 shades
    cases = [
        ("suzanne_s1_4shade.png", SUZANNE, dict(color="green", palette="default", ramp_shades=4, dither=True)),
        ("suzanne_s1_8shade.png", SUZANNE, dict(color="grey", palette="cool_warm_8", ramp_shades=8, dither=False)),
        ("suzanne_s1_16shade.png", SUZANNE, dict(color="grey", palette="studio_16", ramp_shades=16, dither=False)),
        ("icosphere_s1_4shade.png", "icosphere", dict(color="blue", palette="default", ramp_shades=4, dither=True)),
        ("icosphere_s1_16shade.png", "icosphere", dict(color="grey", palette="ocean_16", ramp_shades=16, dither=False)),
    ]
    for fname, model_src, kw in cases:
        argv = [str(model_src), "--no-upload", "--rot-x", str(POSE_SUZANNE[0]),
                "--rot-y", str(POSE_SUZANNE[1]), "--light-deg", str(POSE_SUZANNE[2]),
                "--ramp-shades", str(kw["ramp_shades"]), "--palette", kw["palette"],
                "--color", kw["color"],
                "--dither" if kw["dither"] else "--no-dither",
                "--preview", str(OUT_DIR / fname)]
        render_model.main(argv)


def render_step2():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for fname, flag in [
        ("suzanne_s2_bayer4.png", []),
        ("suzanne_s2_bayer2.png", ["--bayer2"]),
        ("suzanne_s2_nodither.png", ["--no-dither"]),
    ]:
        argv = [str(SUZANNE), "--no-upload", "--rot-x", str(POSE_SUZANNE[0]),
                "--rot-y", str(POSE_SUZANNE[1]), "--light-deg", str(POSE_SUZANNE[2]),
                "--ramp-shades", "4", "--palette", "default", "--color", "grey",
                "--preview", str(OUT_DIR / fname), *flag]
        if not flag:
            argv.append("--dither")
        elif flag == ["--bayer2"]:
            argv.append("--dither")
        render_model.main(argv)


def render_step3():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    # Build magnified planar quad facing camera with checkerboard and gradient 256x256 textures
    v = np.array([[-1.0, -1.0, 0.0], [1.0, -1.0, 0.0], [1.0, 1.0, 0.0], [-1.0, 1.0, 0.0]], float)
    t = np.array([[0, 1, 2], [0, 2, 3]], int)
    n = np.array([[0.0, 0.0, -1.0]] * 4, float)
    # Zoom onto a 16x16 texel patch across the whole screen (~20 screen px per texel!)
    tri_uvs = np.array([
        [(100.0, 100.0), (116.0, 100.0), (116.0, 116.0)],
        [(100.0, 100.0), (116.0, 116.0), (100.0, 116.0)],
    ], float)
    m = image.model_bytes_uv((v, t, n), tri_uvs, scale=1.0, pal_base=0, gouraud=False,
                               dither=False, shader=True, two_sided=True, preserve_winding=True)
    yy, xx = np.mgrid[0:256, 0:256]
    chk_idx = np.where(((xx >> 2) ^ (yy >> 2)) & 1, 15, 4).astype(np.uint8)
    grd_idx = ((xx + yy) >> 5).clip(0, 15).astype(np.uint8)
    pal_grad = image.PALETTES["studio_16"]
    for tag, tex_idx, pal in [("checker", chk_idx, image.PALETTES["default"]),
                               ("grad", grd_idx, pal_grad)]:
        tex = image.pack_texture_4bpp(tex_idx, palette=pal)
        obj = geom.ObjEntry(model_base=0x1040000, ntri=2,
                            flags=geom.OBJ_FLAG_VISIBLE | geom.OBJ_FLAG_TEXTURED,
                            pos=(0, 0, 0), scale=360, ax=0, ay=0, sp_ax=0, sp_ay=0, tex_base_u16=0)
        img = image.build_scene_v2([obj], m, textures=tex, palette=pal, shader=shader.TEX_4BPP_RAW)
        for jflag, sfx in [(False, "off"), (True, "jitter")]:
            p = image.parse(img)
            fo = geom.run_scene(p["objs"], {0x1040000: p["payload"]}, 1, dist=p["dist"], return_per_obj=True)[0]
            rnd = raster.Renderer(prog=p["shader"], plen=len(p["shader"]), uv_en=True,
                                  tex_mem=p["textures"], tex_bpp=4, tex_cache=1, tex_jitter=jflag)
            col = rnd.fb[1]; col[:] = 0; rnd.z[:] = 0xFF
            for o, ow in fo:
                for h, vs in record.parse(ow):
                    if h.op == record.OP_TRI:
                        raster.draw(h, vs, col, rnd.z, (rnd.prog, rnd.plen, 0), True,
                                    tex_mem=p["textures"], tex_base=0, tex_bpp=4, tex_cache=1, tex_jitter=jflag)
            codes = display.vga_from_index(col, pal=pal).astype(np.uint16)
            rgb = (np.stack([(codes >> 4) & 3, (codes >> 2) & 3, codes & 3], axis=-1) * 85).astype(np.uint8)
            Image.fromarray(rgb).save(OUT_DIR / f"tex_s3_{tag}_{sfx}.png")
            print(f"preview saved: {OUT_DIR / f'tex_s3_{tag}_{sfx}.png'}")


def render_step4_5():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    # Step 4: RGB222 vs RGB444 on Suzanne + icosphere
    render_model.main([str(SUZANNE), "--no-upload", "--rot-x", str(POSE_SUZANNE[0]),
                       "--rot-y", str(POSE_SUZANNE[1]), "--light-deg", str(POSE_SUZANNE[2]),
                       "--ramp-shades", "16", "--palette", "studio_16", "--no-dither",
                       "--preview", str(OUT_DIR / "suzanne_s4_rgb222_16.png")])
    for fname, mod, extra in [
        ("suzanne_s4_rgb444_16.png", SUZANNE, ["--rgb444", "studio_444"]),
        ("icosphere_s4_rgb444_16.png", "icosphere", ["--rgb444", "ocean_444"]),
        ("suzanne_s5_scanlines.png", SUZANNE, ["--rgb444", "studio_444", "--scanlines"]),
        ("suzanne_s5_soft_h.png", SUZANNE, ["--rgb444", "studio_444", "--soft-h"]),
        ("suzanne_s5_all.png", SUZANNE, ["--rgb444", "studio_444", "--soft-h", "--scanlines"]),
    ]:
        render_model.main([str(mod), "--no-upload", "--rot-x", str(POSE_SUZANNE[0]),
                           "--rot-y", str(POSE_SUZANNE[1]), "--light-deg", str(POSE_SUZANNE[2]),
                           "--ramp-shades", "16", "--palette", "studio_16", "--no-dither",
                           "--preview", str(OUT_DIR / fname), *extra])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--step", choices=["1", "2", "3", "45", "all"], default="1")
    a = ap.parse_args()
    if a.step in ("1", "all"):
        render_step1()
    if a.step in ("2", "all"):
        render_step2()
    if a.step in ("3", "all"):
        render_step3()
    if a.step in ("45", "all"):
        render_step4_5()


if __name__ == "__main__":
    main()
