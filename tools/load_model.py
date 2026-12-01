#!/usr/bin/env python3
"""Load and render bundled Stage A models or built-in procedural scenes on the Basys 3 GPU.

Supported models:
  suzanne  bundled Suzanne monkey mesh (assets/models/suzanne.obj)
  built-in cube, torus, combo, rings, icosphere, saturn, pyramid, helix, city
  path     any .obj or .stl mesh file (<= 4095 triangles)

Examples:
  python tools/load_model.py suzanne --preview preview.png --no-upload
  python tools/load_model.py suzanne -p COM3 --color blue --shader fog
  python tools/load_model.py saturn -p COM3 --flash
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

BUNDLED_MODELS = {
    "suzanne": REPO / "assets" / "models" / "suzanne.obj",
}
ALL_MODEL_NAMES = ("suzanne",) + image.BUILTIN_MODELS
COLOR_BASE = {"grey": 0, "red": 4, "green": 8, "blue": 12}


def deg_to_u8(deg: float) -> int:
    return int(round((deg % 360.0) * 256.0 / 360.0)) & 0xFF


def render_preview(img: bytes, pose_tuple, out_png: Path) -> None:
    from PIL import Image
    import numpy as np

    p = image.parse(img)
    pose = geom.Pose(*pose_tuple, dist=p["dist"])
    words = geom.run(p["payload"], p["ntri"], 1, pose, [(0, False)])[0]
    tris = [(h, v) for h, v in record.parse(words) if h.op == record.OP_TRI]
    idx, _ = raster.Renderer(prog=p["shader"], plen=len(p["shader"])).frame(tris)
    codes = display.vga_from_index(idx, pal=p["palette"]).astype(np.uint16)
    rgb = (np.stack([(codes >> 4) & 3, (codes >> 2) & 3, codes & 3], axis=-1) * 85).astype(np.uint8)
    out_png.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(rgb).save(out_png)
    print(f"preview saved: {out_png} (640x480, {p['ntri']} tris)")


def build_image(a) -> bytes:
    pal = image.PALETTES[a.palette] if a.palette else None
    sh = shader.SHADERS[a.shader]
    key = a.model.lower()
    src = BUNDLED_MODELS[key] if key in BUNDLED_MODELS else a.model
    return image.get_image(
        src,
        shader=sh,
        pal_base=COLOR_BASE[a.color],
        multi_color=not a.single_color,
        gouraud=not a.flat,
        dither=not a.no_dither,
        two_sided=a.two_sided,
        scale=a.scale,
        dist=int(round(a.dist * 256)),
        palette=pal,
    )


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("model", help=f"model name ({', '.join(ALL_MODEL_NAMES)}) or .obj/.stl path")
    ap.add_argument("-p", "--port", default="COM3", help="Basys 3 UART port (default: COM3)")
    ap.add_argument("--light-deg", type=float, default=322.0, help="light azimuth in degrees (default: 322)")
    ap.add_argument("--spin-light", type=int, default=0, help="light angular speed per frame (-128..127)")
    ap.add_argument("--flat", action="store_true", help="use flat shading instead of Gouraud")
    ap.add_argument("--no-dither", action="store_true", help="disable 4x4 Bayer dithering")
    ap.add_argument("--two-sided", action="store_true", help="disable back-face culling")
    ap.add_argument("--color", default="green", choices=list(COLOR_BASE), help="color ramp for single-color mesh")
    ap.add_argument("--single-color", action="store_true", help="ignore .obj material groups and use --color")
    ap.add_argument("--palette", default=None, choices=list(image.PALETTES), help="16-entry RGB222 palette preset")
    ap.add_argument("--shader", default="off", choices=list(shader.SHADERS), help="pixel shader effect")
    ap.add_argument("--scale", type=float, default=1.35, help="normalized bounding radius (default: 1.35)")
    ap.add_argument("--dist", type=float, default=4.5, help="camera distance in model units (default: 4.5)")
    ap.add_argument("--rot-x", type=float, default=33.75, help="initial X tilt in degrees (default: 33.75)")
    ap.add_argument("--rot-y", type=float, default=0.0, help="initial Y yaw in degrees (default: 0)")
    ap.add_argument("--spin-x", type=int, default=1, help="X spin step per frame (-128..127, default: 1)")
    ap.add_argument("--spin-y", type=int, default=3, help="Y spin step per frame (-128..127, default: 3)")
    ap.add_argument("--no-spin", action="store_true", help="disable auto-spin")
    ap.add_argument("--preview", type=Path, default=None, help="render a 640x480 golden preview PNG")
    ap.add_argument("--flash", action="store_true", help="program boot image to Flash @ 0 instead of PSRAM")
    ap.add_argument("--no-upload", action="store_true", help="build/preview only; do not talk to hardware")
    a = ap.parse_args(argv)

    img = build_image(a)
    p = image.parse(img)
    pose = (deg_to_u8(a.rot_x), deg_to_u8(a.rot_y), deg_to_u8(a.light_deg))
    spin = (a.spin_x & 0xFF, a.spin_y & 0xFF, a.spin_light & 0xFF)
    print(f"model '{a.model}': {p['ntri']} triangles, {len(p['payload'])} B payload, shader={a.shader}")

    if a.preview is not None:
        render_preview(img, pose, a.preview)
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
