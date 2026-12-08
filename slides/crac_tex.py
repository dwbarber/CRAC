#!/usr/bin/env python3
"""Convert images into CRAC 256x256 4bpp indexed PNG and/or 32 KiB raw RAM-B .bin textures.

Usage:
  python3 slides/crac_tex.py input.png -o out_indexed.png --bin out_tex.bin
  python3 slides/crac_tex.py input.png --ramps grey,red,gold,blue --dither -o out.png
"""
import argparse
import sys
from pathlib import Path
import numpy as np
from PIL import Image

REPO = Path(__file__).resolve().parents[1]
if str(REPO / "model") not in sys.path:
    sys.path.insert(0, str(REPO / "model"))

RAMPS = {
    "grey":   [0x00, 0x15, 0x2A, 0x3F],
    "red":    [0x10, 0x20, 0x30, 0x35],
    "gold":   [0x14, 0x28, 0x3C, 0x3E],
    "blue":   [0x01, 0x06, 0x0B, 0x1F],
    "green":  [0x04, 0x08, 0x0C, 0x1D],
    "cyan":   [0x05, 0x0A, 0x0F, 0x2F],
    "cream":  [0x15, 0x29, 0x3E, 0x3F],
    "purple": [0x11, 0x22, 0x33, 0x3B],
}


def codes_to_rgb(codes):
    return [(((c >> 4) & 3) * 85, ((c >> 2) & 3) * 85, (c & 3) * 85) for c in codes]


def quantize_texture(src_path: Path, codes=None, dither=False, flip_v=False):
    """Return (idx_256x256_uint8, pal_rgb_16, raw_32k_bytes)."""
    codes = list(codes) if codes is not None else (RAMPS["grey"] + RAMPS["red"] + RAMPS["gold"] + RAMPS["blue"])
    pal_rgb = codes_to_rgb(codes[:16])
    with Image.open(src_path) as im:
        if im.mode == "P" and im.size == (256, 256) and not dither:
            arr = np.asarray(im, dtype=np.uint8)
            if arr.max() < 16:
                idx = np.flipud(arr) if flip_v else arr.copy()
                even = idx[:, 0::2] & 0xF
                odd = idx[:, 1::2] & 0xF
                raw = ((odd << 4) | even).astype(np.uint8).tobytes()
                return idx, pal_rgb, raw
        rgb_im = im.convert("RGB").resize((256, 256), Image.Resampling.LANCZOS)
        if flip_v:
            rgb_im = rgb_im.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
        if dither:
            pal_img = Image.new("P", (1, 1))
            pal_img.putpalette([c for p in pal_rgb for c in p] + [0] * (768 - 48))
            q = rgb_im.quantize(palette=pal_img, dither=Image.Dither.FLOYDSTEINBERG)
            idx = np.asarray(q, dtype=np.uint8) & 0xF
        else:
            arr = np.asarray(rgb_im, dtype=np.int32)
            pal_arr = np.array(pal_rgb, dtype=np.int32)
            diff = arr[:, :, None, :] - pal_arr[None, None, :, :]
            idx = np.argmin((diff * diff).sum(axis=-1), axis=-1).astype(np.uint8)
    even = idx[:, 0::2] & 0xF
    odd = idx[:, 1::2] & 0xF
    raw = ((odd << 4) | even).astype(np.uint8).tobytes()
    return idx, pal_rgb, raw


def save_indexed_png(idx: np.ndarray, pal_rgb, out_path: Path):
    im = Image.fromarray(idx.astype(np.uint8), mode="P")
    im.putpalette([c for p in pal_rgb for c in p] + [0] * (768 - 3 * len(pal_rgb)))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    im.save(out_path)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("input", type=Path, help="Input image (.png, .jpg, .bmp) or 32 KiB .bin")
    ap.add_argument("-o", "--output", type=Path, default=None, help="Output 256x256 4bpp indexed PNG")
    ap.add_argument("--bin", dest="bin_out", type=Path, default=None, help="Output 32 KiB raw 4bpp .bin")
    ap.add_argument("--ramps", default="grey,red,gold,blue", help="Four comma-separated ramp names")
    ap.add_argument("--dither", action="store_true", help="Use Floyd-Steinberg dithering")
    ap.add_argument("--flip-v", action="store_true", help="Flip image vertically")
    a = ap.parse_args(argv)

    names = [x.strip() for x in a.ramps.split(",") if x.strip()]
    if len(names) != 4 or any(n not in RAMPS for n in names):
        ap.error(f"--ramps needs 4 names from {', '.join(RAMPS)}")
    codes = [c for n in names for c in RAMPS[n]]

    idx, pal_rgb, raw = quantize_texture(a.input, codes=codes, dither=a.dither, flip_v=a.flip_v)
    if a.output:
        save_indexed_png(idx, pal_rgb, a.output)
        print(f"wrote {a.output} (256x256 4bpp indexed PNG, max_idx={int(idx.max())})")
    if a.bin_out:
        a.bin_out.parent.mkdir(parents=True, exist_ok=True)
        a.bin_out.write_bytes(raw)
        print(f"wrote {a.bin_out} ({len(raw)} bytes)")
    if not a.output and not a.bin_out:
        print(f"checked {a.input}: 256x256, {len(raw)} B packed, unique indices={len(np.unique(idx))}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
