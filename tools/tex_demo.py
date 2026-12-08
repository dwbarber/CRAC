#!/usr/bin/env python3
"""tex_demo.py: render the texture showcase scene with the bit-exact golden model.

Writes to build/tex_demo/ (or --out):
  showcase.gif   one full turn of the atlas cube (64 frames, 640x480 as the VGA scanout)
  textures.png   the two 256x256 4 bpp textures as stored in PSRAM, through the palette
  jitter.png     zoomed crop: nearest texel vs RASTER_OPT.tex_jitter (sub-texel Bayer jitter)
  frame_00.png   first frame at full scanout size

  python3 tools/tex_demo.py
  python3 tools/load_model.py tex_showcase -p <port>       # same scene on the Basys 3
"""
import argparse
import sys
from pathlib import Path

import numpy as np
from PIL import Image

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "model"))
from cracmodel import display, image  # noqa: E402


def rgb(idx, pal):
    return display.vga_rgb888(idx, pal=pal, rgb_bits=6)


def texture_rgb(tex_bytes, pal):
    """32 KiB packed 4 bpp texture -> (256, 256, 3) RGB (even u = low nibble)."""
    b = np.frombuffer(tex_bytes, np.uint8).reshape(256, 128)
    idx = np.zeros((256, 256), np.uint8)
    idx[:, 0::2], idx[:, 1::2] = b & 15, b >> 4
    p = np.array(pal, np.int32)
    lut = np.stack([((p >> 4) & 3) * 85, ((p >> 2) & 3) * 85, (p & 3) * 85], axis=1).astype(np.uint8)
    return lut[idx]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=REPO / "build" / "tex_demo")
    ap.add_argument("--frames", type=int, default=64, help="64 = one full turn of the atlas cube")
    a = ap.parse_args(argv)
    a.out.mkdir(parents=True, exist_ok=True)

    img = image.tex_showcase_scene()
    p = image.parse(img)
    pal = p["palette"]
    frames = image.render_v2_frames(img, nframes=a.frames)
    pics = [Image.fromarray(rgb(f, pal)) for f in frames]
    pics[0].save(a.out / "frame_00.png")
    pics[0].save(a.out / "showcase.gif", save_all=True, append_images=pics[1:], duration=50, loop=0)

    tex = p["textures"]
    sheet = np.full((256 * 2, 256 * 4 + 32, 3), 0, np.uint8)
    for k in range(2):
        t = texture_rgb(tex[k * 32768:(k + 1) * 32768], pal).repeat(2, 0).repeat(2, 1)
        sheet[:, k * (512 + 32):k * (512 + 32) + 512] = t
    Image.fromarray(sheet).save(a.out / "textures.png")

    k = 6                                                   # a frame with the label face at an angle
    j_off = image.render_v2_frames(img, nframes=k + 1)[k]
    j_on = image.render_v2_frames(img, nframes=k + 1, tex_jitter=True)[k]
    ys, xs = np.nonzero(j_off)
    cy, cx = int(ys.mean()) - 10, 160
    crop = lambda f: rgb(f, pal)[2 * (cy - 40):2 * (cy + 40), 2 * (cx - 60):2 * (cx + 60)].repeat(2, 0).repeat(2, 1)
    off_c, on_c = crop(j_off), crop(j_on)
    gap = np.zeros((off_c.shape[0], 16, 3), np.uint8)
    Image.fromarray(np.hstack([off_c, gap, on_c])).save(a.out / "jitter.png")

    used = sorted(set(np.unique(np.stack(frames))))
    print(f"tex_showcase: {p['obj_count']} objects, {len(p['payload'])} B geometry, {p['ntex']} textures; "
          f"{a.frames} frames, {len(used)} palette indices used -> {a.out}")


if __name__ == "__main__":
    sys.exit(main())
