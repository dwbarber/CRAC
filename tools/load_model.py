#!/usr/bin/env python3
"""Self-contained loader/previewer for bundled Stage B demos and built-in 3D models.

Supports:
  suzanne       Bundled Suzanne mesh (assets/models/suzanne.obj)
  mario         Bundled 2-object Stage B Mario (body Gouraud + textured decals)
  stage_b_demo  Built-in 4-object textured Stage B demo scene
  <builtin>     cube, torus, combo, rings, icosphere, saturn, pyramid, helix, city
  <file>        Any .obj or .stl path (optional --texture <256x256 image>)

Examples:
  python tools/load_model.py suzanne --preview /tmp/suz_b.png --no-upload
  python tools/load_model.py mario --preview /tmp/mario_b.png --no-upload
  python tools/load_model.py mario -p COM3
  python tools/load_model.py stage_b_demo -p COM3 --flash
"""
import argparse
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
ASSETS = REPO / "assets" / "models"
sys.path.insert(0, str(REPO / "model"))
sys.path.insert(0, str(REPO / "tools"))

from cracmodel import display, geom, image, raster, record, shader  # noqa: E402
import crac_uart                                                    # noqa: E402

COLOR_BASE = {"grey": 0, "red": 4, "green": 8, "blue": 12}
MARIO_PALETTE = image.PALETTES["mario"]


def deg_to_u8(deg: float) -> int:
    return int(round((deg % 360.0) * 256.0 / 360.0)) & 0xFF


def _codes_to_rgb(codes):
    import numpy as np
    c = codes.astype(np.uint16)
    return (np.stack([(c >> 4) & 3, (c >> 2) & 3, c & 3], axis=-1) * 85).astype(np.uint8)


def save_preview(img: bytes, pose_tuple, out_png: Path) -> None:
    from PIL import Image
    p = image.parse(img)
    if p["version"] == 2:
        idx = image.render_v2_frames(img, nframes=1)[0]
    else:
        pose = geom.Pose(*pose_tuple, dist=p["dist"])
        words = geom.run(p["payload"], p["ntri"], 1, pose, [(0, False)])[0]
        tris = [(h, v) for h, v in record.parse(words) if h.op == record.OP_TRI]
        idx, _ = raster.Renderer(prog=p["shader"], plen=len(p["shader"])).frame(tris)
    rgb = _codes_to_rgb(display.vga_from_index(idx, pal=p["palette"]))
    out_png.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(rgb).save(out_png)
    if p["version"] == 2:
        print(f"preview saved: {out_png} (640x480, {p['obj_count']} objs, {p['ntex']} textures)")
    else:
        print(f"preview saved: {out_png} (640x480, {p['ntri']} tris)")


def build_mario_scene(pal=None, dist=3.6, obj_scale=390, ax=4, ay=16, sp_ax=0, sp_ay=3,
                      spin_en=True, flat=False, dither=True, two_sided=False) -> bytes:
    pal = pal or MARIO_PALETTE
    vb, tb, vnb, gb, _ = image.load_obj_uv(ASSETS / "mario_body.obj")
    grp_cfg = {0: (0, 1), 1: (4, 1), 2: (8, 0), 3: (12, 1)}
    m_body = bytearray()
    for g in sorted(set(gb.tolist())):
        pb, rl2 = grp_cfg.get(g, (0, 1))
        m_body += image.model_bytes(
            (vb, tb[gb == g], vnb),
            scale=1.0,
            pal_base=pb,
            ramp_log2=rl2,
            gouraud=not flat,
            dither=dither,
            shader=False,
            two_sided=two_sided,
            preserve_winding=True,
        )
    m_body = bytes(m_body)

    vd, td, vnd, _, uvd = image.load_obj_uv(ASSETS / "mario_decals.obj")
    if uvd is None:
        raise ValueError("mario_decals.obj missing vt texture coordinates")
    m_decals = image.model_bytes_uv(
        (vd, td, vnd),
        uvd,
        scale=1.0,
        pal_base=0,
        ramp_log2=1,
        gouraud=False,
        dither=False,
        shader=True,
        two_sided=True,
        preserve_winding=True,
    )
    tex = image.pack_texture_4bpp(ASSETS / "mario_tex.png", palette=pal)

    b0 = 0x1040000
    b1 = b0 + len(m_body)
    flags_base = geom.OBJ_FLAG_VISIBLE | geom.OBJ_FLAG_PAD | (geom.OBJ_FLAG_SPIN if spin_en else 0)
    objs = [
        geom.ObjEntry(
            model_base=b0,
            ntri=len(m_body) // 32,
            flags=flags_base,
            scale=obj_scale,
            ax=ax,
            ay=ay,
            sp_ax=sp_ax & 0xFF,
            sp_ay=sp_ay & 0xFF,
        ),
        geom.ObjEntry(
            model_base=b1,
            ntri=len(m_decals) // 48,
            flags=flags_base | geom.OBJ_FLAG_TEXTURED,
            scale=obj_scale,
            ax=ax,
            ay=ay,
            sp_ax=sp_ax & 0xFF,
            sp_ay=sp_ay & 0xFF,
            tex_base_u16=0,
        ),
    ]
    return image.build_scene_v2(
        objs, m_body + m_decals, textures=tex,
        dist=int(round(dist * 256)), palette=pal, shader=shader.TEX_4BPP_RAW,
    )


def main(argv=None) -> int:
    choices_help = f"suzanne, mario, stage_b_demo, {', '.join(image.BUILTIN_MODELS)}, or .obj/.stl path"
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("model", help=choices_help)
    ap.add_argument("-p", "--port", default="COM3", help="Basys 3 UART port (default: COM3)")
    ap.add_argument("--light-deg", type=float, default=322.0, help="light azimuth in degrees (default: 322)")
    ap.add_argument("--spin-light", type=int, default=0, help="light angular speed per frame (-128..127)")
    ap.add_argument("--flat", action="store_true", help="use flat face shading instead of Gouraud")
    ap.add_argument("--no-dither", action="store_true", help="disable 4x4 Bayer dithering")
    ap.add_argument("--two-sided", action="store_true", help="disable back-face culling")
    ap.add_argument("--color", default="green", choices=list(COLOR_BASE), help="color ramp for single-color mesh")
    ap.add_argument("--single-color", action="store_true", help="ignore .obj material groups and use --color")
    ap.add_argument("--palette", default=None, choices=list(image.PALETTES), help="16-entry RGB222 palette preset")
    ap.add_argument("--shader", default="off", choices=list(shader.SHADERS), help="pixel shader effect")
    ap.add_argument("--scale", type=float, default=None, help="normalized radius (v1) or Q8.8 object scale override")
    ap.add_argument("--dist", type=float, default=None, help="camera distance in model units (default: 3.6 mario, 4.5 else)")
    ap.add_argument("--rot-x", type=float, default=None, help="initial X tilt in degrees")
    ap.add_argument("--rot-y", type=float, default=None, help="initial Y yaw in degrees")
    ap.add_argument("--spin-x", type=int, default=None, help="X spin step per frame (-128..127)")
    ap.add_argument("--spin-y", type=int, default=None, help="Y spin step per frame (-128..127)")
    ap.add_argument("--no-spin", action="store_true", help="disable auto-spin")
    ap.add_argument("--texture", type=Path, default=None, help="256x256 texture image (.png/.jpg) for OBJ with vt UVs")
    ap.add_argument("--preview", type=Path, default=None, help="render a 640x480 golden preview PNG")
    ap.add_argument("--flash", action="store_true", help="burn permanently to Flash @ 0 instead of PSRAM")
    ap.add_argument("--no-upload", action="store_true", help="build/preview only; do not talk to hardware")
    a = ap.parse_args(argv)

    key = a.model.lower()
    pal = image.PALETTES[a.palette] if a.palette else None
    sh = shader.SHADERS[a.shader]
    dist = a.dist if a.dist is not None else (3.6 if key == "mario" else 4.5)
    rot_x_deg = a.rot_x if a.rot_x is not None else 33.75
    rot_y_deg = a.rot_y if a.rot_y is not None else 0.0
    spin_x = a.spin_x if a.spin_x is not None else (0 if key == "mario" else 1)
    spin_y = a.spin_y if a.spin_y is not None else 3

    if key == "stage_b_demo":
        img = image.stage_b_demo_scene()
        pose = (0, 0, 0)
        spin = (0, 0, 0)
    elif key == "mario":
        ax = deg_to_u8(a.rot_x) if a.rot_x is not None else 4
        ay = deg_to_u8(a.rot_y) if a.rot_y is not None else 16
        obj_scale = int(round(a.scale)) if (a.scale is not None and a.scale > 16) else (
            int(round(390 * (a.scale / 1.35))) if a.scale is not None else 390
        )
        img = build_mario_scene(
            pal=pal, dist=dist, obj_scale=obj_scale, ax=ax, ay=ay,
            sp_ax=spin_x, sp_ay=spin_y, spin_en=not a.no_spin,
            flat=a.flat, dither=not a.no_dither, two_sided=a.two_sided,
        )
        pose = (ax, ay, deg_to_u8(a.light_deg))
        spin = (spin_x & 0xFF, spin_y & 0xFF, a.spin_light & 0xFF)
    else:
        scale = a.scale if a.scale is not None else 1.35
        src = (ASSETS / "suzanne.obj") if key == "suzanne" else a.model
        if a.texture is not None:
            v, t, vn, _, tuv = image.load_obj_uv(src)
            if tuv is None:
                ap.error(f"{src} has no 'vt' texture coordinates")
            v, t, vn = image.normalize_mesh(v, t, vn, target_radius=scale)
            m = image.model_bytes_uv(
                (v, t, vn), tuv, scale=1.0, pal_base=COLOR_BASE[a.color],
                gouraud=not a.flat, dither=not a.no_dither, shader=True,
                two_sided=a.two_sided, preserve_winding=True,
            )
            sh_prog = shader.TEX_4BPP_SHADE if a.shader == "off" else sh
            tex = image.pack_texture_4bpp(a.texture, palette=pal)
            obj = geom.ObjEntry(
                model_base=0x1040000, ntri=len(t),
                flags=geom.OBJ_FLAG_VISIBLE | geom.OBJ_FLAG_PAD | (0 if a.no_spin else geom.OBJ_FLAG_SPIN) | geom.OBJ_FLAG_TEXTURED,
                ax=deg_to_u8(rot_x_deg), ay=deg_to_u8(rot_y_deg),
                sp_ax=0 if a.no_spin else (spin_x & 0xFF),
                sp_ay=0 if a.no_spin else (spin_y & 0xFF),
                tex_base_u16=0,
            )
            img = image.build_scene_v2([obj], m, textures=tex, dist=int(round(dist * 256)), palette=pal, shader=sh_prog)
        else:
            img = image.get_image(
                src,
                shader=sh,
                pal_base=COLOR_BASE[a.color],
                multi_color=not a.single_color,
                gouraud=not a.flat,
                dither=not a.no_dither,
                two_sided=a.two_sided,
                scale=scale,
                dist=int(round(dist * 256)),
                palette=pal,
            )
        pose = (deg_to_u8(rot_x_deg), deg_to_u8(rot_y_deg), deg_to_u8(a.light_deg))
        spin = (spin_x & 0xFF, spin_y & 0xFF, a.spin_light & 0xFF)

    p = image.parse(img)
    if p["version"] == 2:
        print(f"scene '{a.model}': {p['obj_count']} objs, {len(p['payload'])} B models, {p['ntex']} textures")
    else:
        print(f"model '{a.model}': {p['ntri']} triangles, {len(p['payload'])} B payload, shader={a.shader}")

    if a.preview is not None:
        save_preview(img, pose, a.preview)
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
    dt = time.time() - t0
    f0, v0 = c.rd("FRAME_COUNT"), c.rd("VSYNC_COUNT")
    time.sleep(1.5)
    f1, v1 = c.rd("FRAME_COUNT"), c.rd("VSYNC_COUNT")
    fps = 60.0 * (f1 - f0) / max(v1 - v0, 1)
    print(f"uploaded to PSRAM in {dt:.2f} s | live {fps:.1f} fps | underruns={c.rd('UNDERRUN_COUNT')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
