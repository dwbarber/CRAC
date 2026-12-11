#!/usr/bin/env python3
"""Upload and render any custom .obj/.stl 3D model (or built-in demo) live on the Basys 3 GPU.

Examples:
  python tools/render_model.py my_model.obj -p COM3 --color blue --light-deg 60 --spin-light 2
  python tools/render_model.py my_part.stl  -p COM3 --palette sunset --shader fog --two-sided
  python tools/render_model.py rings        -p COM3
  python tools/render_model.py my_model.obj --no-upload --preview preview.png
"""
import argparse
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "model"))
sys.path.insert(0, str(REPO / "tools"))

from cracmodel import display, geom, image, raster, record, shader  # noqa: E402
import crac_uart                                                    # noqa: E402

COLOR_BASE = {"grey": 0, "red": 4, "green": 8, "blue": 12}


def deg_to_u8(deg: float) -> int:
    return int(round((deg % 360.0) * 256.0 / 360.0)) & 0xFF


def render_preview(img: bytes, pose_tuple, out_png: Path, bayer2=False, tex_jitter=False,
                   scanlines=False, soft_h=False, pal12=None) -> None:
    from PIL import Image
    import numpy as np

    p = image.parse(img)
    pose = geom.Pose(*pose_tuple, dist=p["dist"])
    if p["version"] == 2:
        models_by_base = {o.model_base: p["payload"][o.model_base - 0x1040000:] for o in p["objs"]}
        fo = geom.run_scene(p["objs"], models_by_base, 1, dist=p["dist"], return_per_obj=True)[0]
        rnd = raster.Renderer(prog=p["shader"], plen=len(p["shader"]), uv_en=True,
                              tex_mem=p["textures"] or None, tex_bpp=4, tex_cache=1,
                              **({"bayer2": True} if bayer2 else {}),
                              **({"tex_jitter": True} if tex_jitter else {}))
        col = rnd.fb[rnd.back]; col[:] = 0; rnd.z[:] = 0xFF
        for obj, ow in fo:
            tbase = obj.tex_base_u16 << 7
            for h, vs in record.parse(ow):
                if h.op == record.OP_TRI:
                    raster.draw(h, vs, col, rnd.z, (rnd.prog, rnd.plen, 0), True,
                                tex_mem=p["textures"] or None, tex_base=tbase, tex_bpp=4,
                                tex_cache=1,
                                **({"bayer2": True} if bayer2 else {}),
                                **({"tex_jitter": True} if tex_jitter else {}))
        idx = col
    else:
        words = geom.run(p["payload"], p["ntri"], 1, pose, [(0, False)])[0]
        tris = [(h, v) for h, v in record.parse(words) if h.op == record.OP_TRI]
        idx, _ = raster.Renderer(prog=p["shader"], plen=len(p["shader"]),
                                 **({"bayer2": True} if bayer2 else {}),
                                 **({"tex_jitter": True} if tex_jitter else {})).frame(tris)
    if pal12 is not None and hasattr(display, "vga_rgb888"):
        rgb = display.vga_rgb888(idx, pal=pal12, rgb_bits=12, scanlines=scanlines, soft_h=soft_h)
    else:
        codes = display.vga_from_index(idx, pal=p["palette"]).astype(np.uint16)
        rgb = (np.stack([(codes >> 4) & 3, (codes >> 2) & 3, codes & 3], axis=-1) * 85).astype(np.uint8)
    out_png.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(rgb).save(out_png)
    print(f"preview saved: {out_png} (640x480, {p['ntri']} tris)")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("model", nargs="?", default=None,
                    help=f".obj/.stl/.blend file path or built-in name: {', '.join(image.BUILTIN_MODELS)}")
    ap.add_argument("-p", "--port", default="COM3", help="Basys 3 UART port (default: COM3)")
    # Lighting & shading
    ap.add_argument("--light-deg", type=float, default=322.0, help="light azimuth in degrees (default: 322)")
    ap.add_argument("--spin-light", type=int, default=0, help="light angular speed per frame (-128..127)")
    ap.add_argument("--flat", action="store_true", help="use flat face shading instead of Gouraud")
    ap.add_argument("--no-dither", action="store_true", help="disable Bayer dithering")
    ap.add_argument("--dither", action="store_true", help="force Bayer dithering on")
    ap.add_argument("--ramp-shades", type=int, default=4, choices=[4, 8, 16],
                    help="shades per color ramp: 4 (default), 8 (2 ramps), or 16 (1 full ramp)")
    ap.add_argument("--bayer2", action="store_true", help="use lighter 2x2 Bayer pattern (RASTER_OPT[0])")
    ap.add_argument("--tex-jitter", action="store_true", help="sub-texel Bayer UV jitter (RASTER_OPT[1])")
    ap.add_argument("--two-sided", action="store_true", help="disable back-face culling")
    ap.add_argument("--color", default="green", choices=list(COLOR_BASE), help="color ramp for single-color mesh")
    ap.add_argument("--single-color", action="store_true", help="ignore .obj material groups and use --color")
    ap.add_argument("--palette", default=None, choices=list(image.PALETTES), help="16-entry RGB222 palette preset")
    ap.add_argument("--rgb444", default=None, help="12-bit RGB444 palette preset name (visual-quality FPGA)")
    ap.add_argument("--scanlines", action="store_true", help="enable 62.5%% odd-line scanlines (DISP_OPT[0])")
    ap.add_argument("--soft-h", action="store_true", help="enable horizontal neighbor averaging (DISP_OPT[1])")
    ap.add_argument("--shader", default="off", choices=list(shader.SHADERS), help="pixel shader effect")
    # Camera & spin
    ap.add_argument("--scale", type=float, default=1.35, help="target normalized radius (default: 1.35)")
    ap.add_argument("--dist", type=float, default=4.5, help="camera distance in model units (default: 4.5)")
    ap.add_argument("--rot-x", type=float, default=33.75, help="initial X tilt in degrees (default: 33.75)")
    ap.add_argument("--rot-y", type=float, default=0.0, help="initial Y yaw in degrees (default: 0)")
    ap.add_argument("--spin-x", type=int, default=1, help="X spin step per frame (-128..127, default: 1)")
    ap.add_argument("--spin-y", type=int, default=3, help="Y spin step per frame (-128..127, default: 3)")
    ap.add_argument("--no-spin", action="store_true", help="disable auto-spin")
    ap.add_argument("--texture", type=Path, default=None, help="256x256 texture image (.png/.jpg) for OBJ models with vt UVs (Stage B)")
    ap.add_argument("--stage-b-demo", action="store_true", help="render built-in 4-object textured Stage B demo scene")
    # Output targets
    ap.add_argument("--preview", type=Path, default=None, help="render a 640x480 golden preview PNG")
    ap.add_argument("--flash", action="store_true", help="burn permanently to Flash @ 0 instead of PSRAM")
    ap.add_argument("--no-upload", action="store_true", help="build/preview only; do not talk to hardware")
    a = ap.parse_args(argv)

    if a.stage_b_demo:
        img = image.stage_b_demo_scene()
        p = image.parse(img)
        print(f"stage_b_demo: {p['obj_count']} objs, {len(p['payload'])} B models, {p['ntex']} textures")
        if a.preview is not None:
            from PIL import Image
            import numpy as np
            idx = image.render_v2_frames(img, nframes=1)[0]
            codes = display.vga_from_index(idx, pal=p["palette"]).astype(np.uint16)
            rgb = (np.stack([(codes >> 4) & 3, (codes >> 2) & 3, codes & 3], axis=-1) * 85).astype(np.uint8)
            a.preview.parent.mkdir(parents=True, exist_ok=True)
            Image.fromarray(rgb).save(a.preview)
            print(f"preview saved: {a.preview}")
        if a.no_upload:
            return 0
        c = crac_uart.Crac(a.port)
        if a.flash:
            c.wr("CTRL", c.rd("CTRL") & ~1)
            c.flash_program(img, 0)
        else:
            c.upload_scene_v2(img)
        return 0
    if a.model is None:
        ap.error("provide a model name/.obj/.stl path or pass --stage-b-demo")

    pal = image.PALETTES[a.palette] if a.palette else None
    pal12 = getattr(display, "PALETTES_444", {}).get(a.rgb444) if a.rgb444 else None
    sh = shader.SHADERS[a.shader]
    eff_dither = True if a.dither else (False if a.no_dither else (a.ramp_shades == 4 and a.texture is None))
    if a.texture is not None:
        v, t, vn, _, tuv = image.load_obj_uv(a.model)
        if tuv is None:
            ap.error(f"{a.model} has no 'vt' texture coordinates")
        v, t, vn = image.normalize_mesh(v, t, vn, target_radius=a.scale)
        m = image.model_bytes_uv((v, t, vn), tuv, scale=1.0, pal_base=COLOR_BASE[a.color],
                                 gouraud=not a.flat, dither=eff_dither, shader=True,
                                 two_sided=a.two_sided, preserve_winding=True)
        sh_prog = shader.TEX_4BPP_SHADE if a.shader == "off" else sh
        tex = image.pack_texture_4bpp(a.texture, palette=pal)
        obj = geom.ObjEntry(
            model_base=0x1040000, ntri=len(t),
            flags=geom.OBJ_FLAG_VISIBLE | geom.OBJ_FLAG_PAD | geom.OBJ_FLAG_SPIN | geom.OBJ_FLAG_TEXTURED,
            ax=deg_to_u8(a.rot_x), ay=deg_to_u8(a.rot_y), sp_ax=a.spin_x, sp_ay=a.spin_y, tex_base_u16=0,
        )
        img = image.build_scene_v2([obj], m, textures=tex, dist=int(round(a.dist * 256)), palette=pal, shader=sh_prog)
    else:
        img = image.get_image(
            a.model,
            shader=sh,
            pal_base=COLOR_BASE[a.color],
            multi_color=not a.single_color,
            gouraud=not a.flat,
            dither=eff_dither,
            two_sided=a.two_sided,
            scale=a.scale,
            dist=int(round(a.dist * 256)),
            palette=pal,
            ramp_shades=a.ramp_shades,
        )
    p = image.parse(img)
    pose = (deg_to_u8(a.rot_x), deg_to_u8(a.rot_y), deg_to_u8(a.light_deg))
    spin = (a.spin_x & 0xFF, a.spin_y & 0xFF, a.spin_light & 0xFF)
    print(f"model '{a.model}': {p['ntri']} triangles, {len(p['payload'])} B payload, shader={a.shader}")

    if a.preview is not None:
        render_preview(img, pose, a.preview, bayer2=a.bayer2, tex_jitter=a.tex_jitter,
                       scanlines=a.scanlines, soft_h=a.soft_h, pal12=pal12)
    if a.no_upload:
        return 0

    c = crac_uart.Crac(a.port)
    if a.flash:
        c.wr("CTRL", c.rd("CTRL") & ~1)
        c.flash_program(img, 0)
        print("flashed at offset 0; press btnC on Basys 3 to boot")
        return 0

    t0 = time.time()
    c.upload_image(img, pose=pose, spin=spin, dist=p["dist"], spin_en=not a.no_spin)
    if pal12 is not None and hasattr(c, "write_palette_12"):
        c.write_palette_12(pal12)
    if hasattr(c, "set_raster_opt"):
        c.set_raster_opt(bayer2=a.bayer2, tex_jitter=a.tex_jitter)
    if hasattr(c, "set_disp_opt"):
        c.set_disp_opt(scanlines=a.scanlines, soft_h=a.soft_h)
    dt = time.time() - t0
    f0, v0 = c.rd("FRAME_COUNT"), c.rd("VSYNC_COUNT")
    time.sleep(1.5)
    f1, v1 = c.rd("FRAME_COUNT"), c.rd("VSYNC_COUNT")
    fps = 60.0 * (f1 - f0) / max(v1 - v0, 1)
    print(f"uploaded to PSRAM in {dt:.2f} s | live {fps:.1f} fps | underruns={c.rd('UNDERRUN_COUNT')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
