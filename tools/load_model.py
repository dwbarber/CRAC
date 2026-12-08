#!/usr/bin/env python3
"""Self-contained model loader for the CRAC GPU (live Basys 3 UART upload, flash burn, or PNG preview).

Built-in targets (no external files needed):
  suzanne       Bundled Blender monkey mesh (assets/models/suzanne.obj)
  mario         Bundled 2-object textured Mario scene (assets/models/mario_*.obj + mario_tex.png)
  stage_b_demo  4-object procedural Stage B textured scene
  tex_showcase  3-object texture showcase (atlas cube, CRAC chip slab, brick pyramid; 2 textures)
  cube, torus, combo, rings, icosphere, saturn, pyramid, helix, city

List what is available (no board needed):
  python3 tools/load_model.py --models      # model names, size, stage, description
  python3 tools/load_model.py --options     # every CLI option as a markdown table

Examples:
  python3 tools/load_model.py suzanne --ramp-shades 16 --rgb444 studio_444 --no-dither --soft-h --preview /tmp/suz_vq.png --no-upload
  python3 tools/load_model.py mario --preview /tmp/mario_vq.png --no-upload
  python3 tools/load_model.py mario -p COM3 --soft-h --tex-jitter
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

# 4x4 RGB222 Mario palette: [0..3]=white/gloves, [4..7]=red/cap/shirt, [8..11]=brown/skin, [12..15]=blue/overalls
MARIO_PALETTE = [
    0x00, 0x15, 0x2A, 0x3F,
    0x10, 0x20, 0x30, 0x34,
    0x14, 0x24, 0x39, 0x3C,
    0x01, 0x02, 0x03, 0x1F,
]

ALL_TARGETS = ("suzanne", "mario", "stage_b_demo", "tex_showcase") + image.BUILTIN_MODELS


def int_auto(text: str) -> int:
    return int(text, 0)


def deg_to_u8(deg: float) -> int:
    return int(round((deg % 360.0) * 256.0 / 360.0)) & 0xFF


def build_mario_scene(palette=None, gouraud=True, dither=True, two_sided=False,
                      obj_scale=390, dist_f=3.6, ax=4, ay=16, sp_ax=1, sp_ay=3,
                      spin_en=True, sh_prog=None):
    """Build the 2-object Stage B Mario scene from bundled assets/models/mario_* files."""
    pal = list(palette or MARIO_PALETTE)
    vb, tb, vnb, gb, _ = image.load_obj_uv(ASSETS / "mario_body.obj")
    vd, td, vnd, _, uvd = image.load_obj_uv(ASSETS / "mario_decals.obj")

    # Body groups: 0=white (0,1), 1=red (4,1), 2=brown (8,0), 3=blue (12,1)
    body_parts = bytearray()
    group_specs = [(0, 1), (4, 1), (8, 0), (12, 1)]
    for g in sorted(set(gb.tolist())):
        pb, rl2 = group_specs[g] if g < len(group_specs) else (0, 1)
        body_parts += image.model_bytes(
            (vb, tb[gb == g], vnb),
            scale=1.0, pal_base=pb, ramp_log2=rl2,
            gouraud=gouraud, dither=dither, shader=False,
            two_sided=two_sided, preserve_winding=True,
        )
    m_body = bytes(body_parts)

    m_decals = image.model_bytes_uv(
        (vd, td, vnd), uvd,
        scale=1.0, pal_base=0, ramp_log2=1,
        gouraud=False, dither=False, shader=True,
        two_sided=True, preserve_winding=True,
    )

    tex = image.pack_texture_4bpp(ASSETS / "mario_tex.png", palette=pal)
    b0 = 0x1040000
    b1 = b0 + len(m_body)
    models = m_body + m_decals

    base_flags = geom.OBJ_FLAG_VISIBLE | geom.OBJ_FLAG_PAD | (geom.OBJ_FLAG_SPIN if spin_en else 0)
    objs = [
        geom.ObjEntry(
            model_base=b0, ntri=len(m_body) // 32, flags=base_flags,
            scale=obj_scale, ax=ax, ay=ay, sp_ax=sp_ax, sp_ay=sp_ay,
        ),
        geom.ObjEntry(
            model_base=b1, ntri=len(m_decals) // 48, flags=base_flags | geom.OBJ_FLAG_TEXTURED,
            scale=obj_scale, ax=ax, ay=ay, sp_ax=sp_ax, sp_ay=sp_ay, tex_base_u16=0,
        ),
    ]
    prog = shader.TEX_4BPP_RAW if sh_prog is None else sh_prog
    return image.build_scene_v2(
        objs, models, textures=tex, dist=int(round(dist_f * 256)), palette=pal, shader=prog
    )


def render_preview(img: bytes, pose_tuple, out_png: Path, bayer2=False, tex_jitter=False,
                   scanlines=False, soft_h=False, pal12=None) -> None:
    from PIL import Image
    import numpy as np

    p = image.parse(img)
    if p["version"] == 2:
        models_by_base = {o.model_base: p["payload"][o.model_base - 0x1040000:] for o in p["objs"]}
        fo = geom.run_scene(p["objs"], models_by_base, 1, dist=p["dist"], return_per_obj=True)[0]
        rnd = raster.Renderer(
            prog=p["shader"], plen=len(p["shader"]), uv_en=True,
            tex_mem=p["textures"] or None, tex_bpp=4, tex_cache=1,
            bayer2=bayer2, tex_jitter=tex_jitter,
        )
        col = rnd.fb[rnd.back]
        col[:] = 0
        rnd.z[:] = 0xFF
        for obj, ow in fo:
            tbase = obj.tex_base_u16 << 7
            for h, vs in record.parse(ow):
                if h.op == record.OP_TRI:
                    raster.draw(
                        h, vs, col, rnd.z, (rnd.prog, rnd.plen, 0), True,
                        tex_mem=p["textures"] or None, tex_base=tbase, tex_bpp=4,
                        tex_cache=1, bayer2=bayer2, tex_jitter=tex_jitter,
                    )
        idx = col
        tri_count = sum(o.ntri for o in p["objs"])
    else:
        pose = geom.Pose(*pose_tuple, dist=p["dist"])
        words = geom.run(p["payload"], p["ntri"], 1, pose, [(0, False)])[0]
        tris = [(h, v) for h, v in record.parse(words) if h.op == record.OP_TRI]
        idx, _ = raster.Renderer(
            prog=p["shader"], plen=len(p["shader"]), bayer2=bayer2, tex_jitter=tex_jitter
        ).frame(tris)
        tri_count = p["ntri"]

    if pal12 is not None:
        rgb = display.vga_rgb888(idx, pal=pal12, rgb_bits=12, scanlines=scanlines, soft_h=soft_h)
    elif scanlines or soft_h:
        rgb = display.vga_rgb888(idx, pal=display.pal6_to_12(p["palette"]), rgb_bits=12,
                                 scanlines=scanlines, soft_h=soft_h)
    else:
        rgb = display.vga_rgb888(idx, pal=p["palette"], rgb_bits=6)
    out_png.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(rgb).save(out_png)
    print(f"preview saved: {out_png} (640x480, {tri_count} tris)")


# name -> (stage, description). Triangle counts are those of the default build.
MODEL_INFO = {
    "suzanne":      ("A", 968, "Blender monkey head (assets/models/suzanne.obj); single color ramp, see --color"),
    "mario":        ("B", 722, "2-object textured Mario scene (assets/models/mario_*.obj + mario_tex.png)"),
    "stage_b_demo": ("B", 176, "4-object procedural textured scene (2 textures)"),
    "tex_showcase": ("B", 30,  "texture showcase: atlas cube, CRAC chip slab, brick pyramid (2 textures)"),
    "cube":         ("A", 12,  "procedural cube"),
    "torus":        ("A", 256, "procedural torus, the donut (green ramp by default)"),
    "combo":        ("A", 276, "procedural combination of shapes"),
    "rings":        ("A", 384, "procedural nested rings"),
    "icosphere":    ("A", 320, "procedural icosphere (blue ramp by default)"),
    "saturn":       ("A", 208, "ringed planet with a moon, uses its own built-in palette"),
    "pyramid":      ("A", 16,  "procedural pyramid"),
    "helix":        ("A", 280, "procedural helix"),
    "city":         ("A", 156, "procedural city blocks"),
}

# option groups for the --options table
OPTION_GROUPS = [
    ("Connection", ["--port"]),
    ("Lighting & shading", ["--light-deg", "--spin-light", "--flat", "--two-sided", "--no-dither", "--dither",
                            "--ramp-shades", "--color", "--single-color", "--palette", "--rgb444", "--shader"]),
    ("Display / raster extras", ["--bayer2", "--tex-jitter", "--tex-tiled", "--scanlines", "--soft-h"]),
    ("Camera & spin", ["--scale", "--dist", "--rot-x", "--rot-y", "--spin-x", "--spin-y", "--no-spin"]),
    ("Mipmapping", ["--mip-chain", "--mip-addr", "--mipmap", "--no-mipmap", "--mip-max-lod", "--mip-bias"]),
    ("Output target", ["--preview", "--no-upload", "--flash"]),
]
# options that are only applied by a live UART upload (CSR writes), not baked into a --flash image
# effective defaults that main() applies in code (argparse default is None/off for these)
DEFAULT_TEXT = {
    "--port": "COM3 (Linux: /dev/ttyUSB1)",
    "--dither": "auto (on for 4 shades)",
    "--no-dither": "auto (on for 4 shades)",
    "--scale": "1.35 (mario: 1.52)",
    "--dist": "4.5 (mario: 3.6)",
    "--rot-x": "33.75 (mario: 5.6)",
    "--rot-y": "0 (mario: 22.5)",
    "--palette": "model's own / default",
    "--rgb444": "off (RGB222 palette)",
    "--mipmap": "auto (on when --mip-chain is given)",
}
LIVE_ONLY = {
    "--mip-chain", "--mip-addr", "--mipmap", "--no-mipmap", "--mip-max-lod", "--mip-bias",
    "--tex-tiled", "--rgb444", "--soft-h", "--scanlines", "--bayer2", "--tex-jitter",
}


def models_table() -> str:
    rows = ["| Model | Stage | Triangles | Description |", "|---|---|---|---|"]
    for name in ALL_TARGETS:
        stage, tris, desc = MODEL_INFO.get(name, ("A", "?", "built-in model"))
        rows.append(f"| `{name}` | {stage} | {tris} | {desc} |")
    rows.append("")
    rows.append("Any `.obj`, `.stl` or `.blend` file path also works as the model argument "
                "(see tools/render_model.py for `--texture`).")
    return "\n".join(rows)


def options_table(ap) -> str:
    by_flag = {}
    for act in ap._actions:
        for fl in act.option_strings:
            if fl.startswith("--"):
                by_flag[fl] = act
    out = []
    for group, flags in OPTION_GROUPS:
        out += [f"### {group}", "", "| Option | Value | Default | Description |", "|---|---|---|---|"]
        for fl in flags:
            act = by_flag[fl]
            names = ", ".join(f"`{o}`" for o in act.option_strings)
            if act.nargs == 0:
                val, dflt = "flag", "off"
            else:
                val = ", ".join(str(c) for c in act.choices) if act.choices else \
                    getattr(act.type, "__name__", "text")
                dflt = "-" if act.default is None else str(act.default)
            dflt = DEFAULT_TEXT.get(fl, dflt)
            note = " *(live upload only, not stored by `--flash`)*" if fl in LIVE_ONLY else ""
            out.append(f"| {names} | {val} | {dflt} | {act.help}{note} |")
        out.append("")
    return "\n".join(out)


def upload_live(c, img: bytes, p: dict, pose, spin, a, pal12=None, mip: bytes = None) -> None:
    """Upload image, optional palette/mip chain, and configure raster/display/mipmap CSRs."""
    c.upload_image(img, pose=pose, spin=spin, dist=p["dist"], spin_en=not a.no_spin)
    if pal12 is not None:
        c.write_palette_12(pal12)
    if mip is not None:
        c.write_mem(crac_uart.RAMB + a.mip_addr, mip)
        print(f"mip chain -> PSRAM 0x{crac_uart.RAMB + a.mip_addr:07X} (tex_base_u16 0x{a.mip_addr >> 7:04X})")
    c.set_raster_opt(bayer2=a.bayer2, tex_jitter=a.tex_jitter, tex_tiled=a.tex_tiled)
    c.set_disp_opt(scanlines=a.scanlines, soft_h=a.soft_h)
    mip_en = (mip is not None or a.mipmap) and not a.no_mipmap
    c.set_mip_ctrl(en=mip_en, max_lod=a.mip_max_lod, lod_bias=a.mip_bias)
    if mip_en or mip is not None:
        ctrl = crac_uart.encode_mip_ctrl(en=mip_en, max_lod=a.mip_max_lod, lod_bias=a.mip_bias)
        print(f"mipmap CSR_MIP_CTRL=0x{ctrl:02X} (en={int(mip_en)} max_lod={a.mip_max_lod} "
              f"bias={a.mip_bias}) tex_tiled={int(a.tex_tiled)}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("model", help=f"Target name ({', '.join(ALL_TARGETS)}) or .obj/.stl/.blend path")
    ap.add_argument("-p", "--port", default="COM3", help="Basys 3 UART port (default: COM3)")
    # Lighting & shading
    ap.add_argument("--light-deg", type=float, default=322.0, help="light azimuth in degrees (default: 322)")
    ap.add_argument("--spin-light", type=int, default=0, help="light angular speed per frame (-128..127)")
    ap.add_argument("--flat", action="store_true", help="use flat face shading instead of Gouraud")
    ap.add_argument("--no-dither", action="store_true", help="disable Bayer dithering")
    ap.add_argument("--dither", action="store_true", help="force Bayer dithering on")
    ap.add_argument("--ramp-shades", type=int, default=4, choices=[4, 8, 16],
                    help="shades per color ramp: 4 (default), 8 (2 ramps), or 16 (1 full ramp)")
    ap.add_argument("--bayer2", action="store_true", help="enable 2x2 Bayer dither (RASTER_OPT[0])")
    ap.add_argument("--tex-jitter", action="store_true", help="enable sub-texel Bayer UV jitter (RASTER_OPT[1])")
    ap.add_argument("--tex-tiled", "--mip-tiled", dest="tex_tiled", action="store_true",
                    help="enable 4x4 tiled texture fetch cache (RASTER_OPT[2]; use with crac_mip.py --tiled)")
    ap.add_argument("--two-sided", action="store_true", help="disable back-face culling")
    ap.add_argument("--color", default="green", choices=list(COLOR_BASE), help="color ramp for single-color mesh")
    ap.add_argument("--single-color", action="store_true", help="ignore .obj material groups and use --color")
    ap.add_argument("--palette", default=None, choices=list(image.PALETTES), help="16-entry RGB222 palette preset")
    ap.add_argument("--rgb444", default=None, choices=list(display.PALETTES_444),
                    help="12-bit RGB444 palette preset (FPGA PAL_RGB_BITS=12)")
    ap.add_argument("--scanlines", action="store_true", help="enable 5/8 odd-line scanlines (DISP_OPT[0])")
    ap.add_argument("--soft-h", action="store_true", help="enable odd-X horizontal averaging (DISP_OPT[1])")
    ap.add_argument("--shader", default="off", choices=list(shader.SHADERS), help="pixel shader effect")
    # Camera & spin
    ap.add_argument("--scale", type=float, default=None, help="normalized radius (or Q8.8/256 scale for mario)")
    ap.add_argument("--dist", type=float, default=None, help="camera distance in model units")
    ap.add_argument("--rot-x", type=float, default=None, help="initial X tilt in degrees")
    ap.add_argument("--rot-y", type=float, default=None, help="initial Y yaw in degrees")
    ap.add_argument("--spin-x", type=int, default=1, help="X spin step per frame (-128..127, default: 1)")
    ap.add_argument("--spin-y", type=int, default=3, help="Y spin step per frame (-128..127, default: 3)")
    ap.add_argument("--no-spin", action="store_true", help="disable auto-spin")
    # Output targets
    ap.add_argument("--preview", type=Path, default=None, help="render a 640x480 golden preview PNG")
    ap.add_argument("--flash", action="store_true", help="burn permanently to Flash @ 0 instead of PSRAM")
    ap.add_argument("--no-upload", action="store_true", help="build/preview only; do not talk to hardware")
    ap.add_argument("--mip-chain", type=Path, default=None,
                    help="after upload, write a crac_mip.py --chain blob (0xAA00 B) to PSRAM RAMB + --mip-addr "
                         "and enable CSR_MIP_CTRL")
    ap.add_argument("--mip-addr", type=int_auto, default=0,
                    help="byte offset in RAMB for --mip-chain (default 0 = tex_base_u16 0)")
    ap.add_argument("--mipmap", action="store_true",
                    help="enable hardware mipmap LOD selection (CSR_MIP_CTRL[0]=1; automatic with --mip-chain)")
    ap.add_argument("--no-mipmap", action="store_true",
                    help="keep CSR_MIP_CTRL[0]=0 even when uploading --mip-chain")
    ap.add_argument("--mip-max-lod", type=int, default=3, choices=[0, 1, 2, 3],
                    help="maximum mipmap LOD level 0..3 (CSR_MIP_CTRL[2:1], default 3)")
    ap.add_argument("--mip-bias", type=int, default=0, choices=list(range(-4, 4)),
                    help="signed 3-bit mipmap LOD bias -4..3 (CSR_MIP_CTRL[5:3], default 0)")
    ap.add_argument("--models", action="store_true", help="list the built-in model names and exit")
    ap.add_argument("--options", action="store_true", help="print all options as a markdown table and exit")
    raw = list(sys.argv[1:] if argv is None else argv)
    if "--models" in raw:
        print(models_table())
        return 0
    if "--options" in raw:
        print(options_table(ap))
        return 0
    a = ap.parse_args(argv)

    key = a.model.lower()
    pal = image.PALETTES[a.palette] if a.palette else None
    pal12 = display.PALETTES_444[a.rgb444] if a.rgb444 else None
    sh = shader.SHADERS[a.shader]
    eff_dither = True if a.dither else (False if a.no_dither else (a.ramp_shades == 4))

    if key == "stage_b_demo":
        img = image.stage_b_demo_scene()
        pose = (24, 0, 229)
    elif key == "tex_showcase":
        img = image.tex_showcase_scene(spin=not a.no_spin)
        pose = (24, 0, 229)
    elif key == "mario":
        mario_dist = 3.6 if a.dist is None else a.dist
        mario_scale = 390 if a.scale is None else int(round(a.scale * 256))
        ax = 4 if a.rot_x is None else deg_to_u8(a.rot_x)
        ay = 16 if a.rot_y is None else deg_to_u8(a.rot_y)
        sp_ax = 0 if a.no_spin else (a.spin_x & 0xFF)
        sp_ay = 0 if a.no_spin else (a.spin_y & 0xFF)
        sh_prog = shader.TEX_4BPP_RAW if a.shader == "off" else sh
        img = build_mario_scene(
            palette=pal, gouraud=not a.flat, dither=eff_dither, two_sided=a.two_sided,
            obj_scale=mario_scale, dist_f=mario_dist, ax=ax, ay=ay,
            sp_ax=sp_ax, sp_ay=sp_ay, spin_en=not a.no_spin, sh_prog=sh_prog,
        )
        pose = (ax, ay, deg_to_u8(a.light_deg))
    else:
        src = (ASSETS / "suzanne.obj") if key == "suzanne" else a.model
        scale = 1.35 if a.scale is None else a.scale
        dist_f = 4.5 if a.dist is None else a.dist
        rot_x = 33.75 if a.rot_x is None else a.rot_x
        rot_y = 0.0 if a.rot_y is None else a.rot_y
        img = image.get_image(
            src,
            shader=sh,
            pal_base=COLOR_BASE[a.color],
            multi_color=not a.single_color,
            gouraud=not a.flat,
            dither=eff_dither,
            two_sided=a.two_sided,
            scale=scale,
            dist=int(round(dist_f * 256)),
            palette=pal,
            ramp_shades=a.ramp_shades,
        )
        pose = (deg_to_u8(rot_x), deg_to_u8(rot_y), deg_to_u8(a.light_deg))

    p = image.parse(img)
    spin = (0, 0, 0) if a.no_spin else (a.spin_x & 0xFF, a.spin_y & 0xFF, a.spin_light & 0xFF)
    if p["version"] == 2:
        print(f"scene '{a.model}': {p['obj_count']} objs, {len(p['payload'])} B payload, {p['ntex']} textures")
    else:
        print(f"model '{a.model}': {p['ntri']} triangles, {len(p['payload'])} B payload, shader={a.shader}")

    mip = None
    if a.mip_chain is not None:
        mip = a.mip_chain.read_bytes()
        if len(mip) != 0xAA00:
            print(f"{a.mip_chain}: {len(mip)} B, want 43520 (crac_mip.py --chain)", file=sys.stderr)
            return 1
        if a.mip_addr & 0x7F or not 0 <= a.mip_addr <= 0x7FFFFF - 0xAA00:
            print("--mip-addr must be 128 B aligned and inside RAMB", file=sys.stderr)
            return 1
        if p["version"] == 2 and a.mip_addr < p["ntex"] * 0x8000:
            print(f"note: mip chain at RAMB+0x{a.mip_addr:X} overwrites the scene texture(s) there "
                  f"(level 0 should be the same image)")

    if a.preview is not None:
        render_preview(
            img, pose, a.preview,
            bayer2=a.bayer2, tex_jitter=a.tex_jitter,
            scanlines=a.scanlines, soft_h=a.soft_h, pal12=pal12,
        )
    if a.no_upload:
        return 0

    c = crac_uart.Crac(a.port)
    if a.flash:
        c.wr("CTRL", c.rd("CTRL") & ~1)
        c.flash_program(img, 0)
        print("flashed at offset 0; press btnC on Basys 3 to boot")
        return 0

    t0 = time.time()
    upload_live(c, img, p, pose, spin, a, pal12=pal12, mip=mip)
    dt = time.time() - t0
    f0, v0 = c.rd("FRAME_COUNT"), c.rd("VSYNC_COUNT")
    time.sleep(1.5)
    f1, v1 = c.rd("FRAME_COUNT"), c.rd("VSYNC_COUNT")
    fps = 60.0 * (f1 - f0) / max(v1 - v0, 1)
    print(f"uploaded to PSRAM in {dt:.2f} s | live {fps:.1f} fps | underruns={c.rd('UNDERRUN_COUNT')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
