#!/usr/bin/env python3
"""crac_tex.py: edit CRAC 4 bpp textures as ordinary PNGs before they go onto a model.

  from-image ART.png -o tex.png [PAL]      any picture -> 256x256 indexed PNG in the CRAC palette (start here)
  export     TEX.bin -o tex.png [PAL]      32 KiB texture -> indexed PNG you can edit
  import     tex.png -o TEX.bin [PAL]      edited PNG -> 32 KiB texture (128 B rows, even u = low nibble)
  preview    tex.png|TEX.bin -o p.png [PAL]  how it looks after TEX_4BPP_SHADE at 4 light levels

  PAL (pick one; default = the slides' grey/red/gold/blue ramps):
    --ramps grey,red,gold,blue           4 named ramps, darkest shade first (names as in crac_slides.RAMPS)
    --palette6 0,21,42,63,...            16 RGB222 codes (r<<4 | g<<2 | b)
    --palette-json gompei_mesh.json      a JSON with "palette_rgb222"

Edit the PNG in anything that keeps indexed color (Aseprite, GIMP in Indexed mode, LibreSprite,
Photopea with an indexed export). If the editor saves RGB instead, import maps every pixel to the
nearest palette entry, so stay on the palette colors.

How the hardware colors a texel (TEX_4BPP_SHADE): texel = ramp*4 + level; the pixel shown is
ramp*4 + ((level + light) >> 1), light 0..3 from Gouraud. So paint level 3 for the brightest parts and
expect lit faces to land one step lower than the level you paint on the dark side.
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "model"))


def palette_codes(a):
    if a.palette6:
        codes = [int(x, 0) for x in a.palette6.split(",")]
    elif a.palette_json:
        codes = [int(x) for x in json.loads(Path(a.palette_json).read_text())["palette_rgb222"]]
    else:
        from crac_slides import RAMPS, DEFAULT_RAMPS
        names = a.ramps.split(",") if a.ramps else DEFAULT_RAMPS
        codes = [(r << 4) | (g << 2) | b for n in names for r, g, b in RAMPS[n]]
    if len(codes) != 16:
        sys.exit(f"palette needs 16 entries, got {len(codes)}")
    return codes


def rgb_of(codes):
    return np.array([(((c >> 4) & 3) * 85, ((c >> 2) & 3) * 85, (c & 3) * 85) for c in codes], np.uint8)


def to_png(idx, codes, path):
    im = Image.fromarray(idx.astype(np.uint8), "P")
    im.putpalette(rgb_of(codes).flatten().tolist() + [0] * (768 - 48))
    im.save(path)


def read_index(path, codes):
    p = Path(path)
    if p.suffix.lower() == ".bin":
        b = np.frombuffer(p.read_bytes(), np.uint8)
        if b.size != 32768:
            sys.exit(f"{p}: expected 32768 bytes, got {b.size}")
        b = b.reshape(256, 128)
        idx = np.zeros((256, 256), np.uint8)
        idx[:, 0::2], idx[:, 1::2] = b & 0xF, b >> 4
        return idx
    im = Image.open(p)
    if im.size != (256, 256):
        print(f"note: {p} is {im.size}, resizing to 256x256 (nearest)")
        im = im.resize((256, 256), Image.NEAREST)
    if im.mode == "P":
        idx = np.asarray(im, np.uint8)
        if idx.max() > 15:
            sys.exit(f"{p}: uses palette index {idx.max()}; only 0..15 exist on CRAC")
        return idx
    return nearest(np.asarray(im.convert("RGB"), np.int32), codes)


def nearest(rgb, codes):
    pal = rgb_of(codes).astype(np.int32)
    d = ((rgb[:, :, None, :] - pal[None, None]) ** 2).sum(-1)
    return d.argmin(-1).astype(np.uint8)


def pack(idx):
    return ((idx[:, 1::2] << 4) | (idx[:, 0::2] & 0xF)).astype(np.uint8).tobytes()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["from-image", "export", "import", "preview"])
    ap.add_argument("src")
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--ramps")
    ap.add_argument("--palette6")
    ap.add_argument("--palette-json")
    ap.add_argument("--dither", action="store_true", help="from-image: Floyd-Steinberg instead of nearest")
    a = ap.parse_args()
    codes = palette_codes(a)
    if a.cmd == "from-image":
        im = Image.open(a.src).convert("RGB").resize((256, 256), Image.LANCZOS)
        if a.dither:
            pim = Image.new("P", (1, 1))
            pim.putpalette(rgb_of(codes).flatten().tolist() + [0] * (768 - 48))
            idx = np.asarray(im.quantize(palette=pim, dither=Image.Dither.FLOYDSTEINBERG), np.uint8)
        else:
            idx = nearest(np.asarray(im, np.int32), codes)
        to_png(idx, codes, a.out)
    elif a.cmd == "export":
        to_png(read_index(a.src, codes), codes, a.out)
    elif a.cmd == "import":
        Path(a.out).write_bytes(pack(read_index(a.src, codes)))
    else:
        idx = read_index(a.src, codes)
        rgb = rgb_of(codes)
        tiles = [rgb[(idx & 0xC) | (((idx & 3) + light) >> 1)] for light in range(4)]
        out = Image.fromarray(np.concatenate(tiles, axis=1)).resize((1024 * 2, 256 * 2), Image.NEAREST)
        out.save(a.out)
        print("left to right: light 0 (shadow) .. light 3 (fully lit)")
    print(f"wrote {a.out}")


if __name__ == "__main__":
    main()
