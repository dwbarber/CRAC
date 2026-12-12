#!/usr/bin/env python3
"""make_gifs.py: render looping Stage A rotation GIFs with the golden model (no board needed).

Stage A look = defaults: 4-shade ramps, default RGB222 palette, dither on, Gouraud shading.
  suzanne : grey ramp      donut (torus) : green ramp      saturn : its own built-in palette

  python3 tools/make_gifs.py                      # writes stageA_gifs/{suzanne,donut,saturn}.gif
  python3 tools/make_gifs.py --frames 48 --out my_gifs --only suzanne donut
"""
import argparse
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "model"))
sys.path.insert(0, str(REPO / "tools"))

from cracmodel import display, geom, image, raster, record, shader  # noqa: E402
import load_model                                                   # noqa: E402

# name -> (model key / path, color ramp or None for the model's own palette, X tilt deg, mesh scale)
SPECS = {
    "suzanne": (load_model.ASSETS / "suzanne.obj", "grey", 15.0, 2.0),
    "donut":   ("torus", "green", 40.0, 1.35),
    "saturn":  ("saturn", None, 20.0, 1.35),
}


def render_frame(p, ax, ay, al):
    """One 640x480 RGB frame at the given pose (same path as load_model --preview)."""
    pose = geom.Pose(ax, ay, al, dist=p["dist"])
    words = geom.run(p["payload"], p["ntri"], 1, pose, [(0, False)])[0]
    tris = [(h, v) for h, v in record.parse(words) if h.op == record.OP_TRI]
    idx, _ = raster.Renderer(prog=p["shader"], plen=len(p["shader"])).frame(tris)
    return display.vga_rgb888(idx, pal=p["palette"], rgb_bits=6)


def make_gif(name, out_dir, frames, ms, tilt_override, light_deg, half):
    from PIL import Image
    src, color, tilt, mscale = SPECS[name]
    if tilt_override is not None:
        tilt = tilt_override
    img = image.get_image(
        src, shader=shader.SHADERS["off"],
        pal_base=load_model.COLOR_BASE[color or "green"],
        multi_color=color is None,          # named ramp -> single color; None -> keep model's own colors
        gouraud=True, dither=True, two_sided=False,
        scale=mscale, dist=int(round(4.5 * 256)), palette=None, ramp_shades=4,
    )
    p = image.parse(img)
    if p["version"] != 1:
        raise SystemExit(f"{name}: expected a single-model (Stage A) image, got version {p['version']}")
    ax, al = load_model.deg_to_u8(tilt), load_model.deg_to_u8(light_deg)
    imgs = []
    for i in range(frames):
        ay = round(i * 256 / frames) & 0xFF            # one full 360 deg turn over all frames
        rgb = render_frame(p, ax, ay, al)
        im = Image.fromarray(rgb)
        if half:
            im = im.resize((320, 240), Image.NEAREST)
        imgs.append(im)
        print(f"\r{name}: frame {i + 1}/{frames}", end="", flush=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{name}.gif"
    imgs[0].save(path, save_all=True, append_images=imgs[1:], duration=ms, loop=0, optimize=False)
    print(f"\r{name}: wrote {path} ({frames} frames, {path.stat().st_size // 1024} KB)")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=Path("stageA_gifs"))
    ap.add_argument("--frames", type=int, default=36, help="frames per full turn (default 36)")
    ap.add_argument("--ms", type=int, default=60, help="ms per frame (default 60)")
    ap.add_argument("--only", nargs="+", choices=list(SPECS), default=list(SPECS))
    ap.add_argument("--tilt", type=float, default=None, help="override X tilt (degrees) for all models")
    ap.add_argument("--light-deg", type=float, default=322.0)
    ap.add_argument("--half", action="store_true", help="320x240 output (the native framebuffer size)")
    a = ap.parse_args()
    for name in a.only:
        make_gif(name, a.out, a.frames, a.ms, a.tilt, a.light_deg, a.half)
    return 0


if __name__ == "__main__":
    sys.exit(main())
