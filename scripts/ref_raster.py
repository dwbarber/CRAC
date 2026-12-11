#!/usr/bin/env python3
"""simframe Step 5: golden reference for a scene file.

A thin wrapper around the bit-exact golden model:
the scene is turned into the same raster records tb/simframe/tb_simframe.sv pushes
(model/cracmodel/record.py), rendered by model/cracmodel/raster.Renderer, and mapped through
the default palette exactly like the hardware (model/cracmodel/display.py). No second
rasterizer implementation lives here.

usage: ref_raster.py <scene.txt> <out_dir>
writes <out_dir>/golden_fb.png   320x240, palette index -> RGB222 -> 2-bit x 85 (= fb_000.png)
       <out_dir>/golden.png      640x480, as VGA scanout shows it (2x)      (= frame_000.png)
       <out_dir>/golden.idx      raw palette indices (same format as fb_000.idx)

Scene format (must match tb_simframe.sv; one item per line):
  x0 y0 x1 y1 x2 y2 color                                      flat, palette index 0..15
  gtri x0 y0 x1 y1 x2 y2 i0 i1 i2 pal_base ramp_log2 dither    Gouraud, I = 0..255
  clear c                                                      clear colour (first one wins)
  # ...                                                        comment; blank lines ignored
Coordinates are 320x240 source pixels, quantized to s11.4 as floor(v * 16 + 0.5).
Records: Z test off, Z write off, no culling, file order, tri_id = triangle index.
"""
import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "model"))
from cracmodel import display, raster, record   # noqa: E402


class SceneError(ValueError):
    pass


def fx(v: str) -> int:
    """s11.4 bit pattern, round half up (tb_simframe.sv fx())."""
    q = math.floor(float(v) * 16.0 + 0.5)
    if not -32768 <= q <= 32767:
        raise SceneError(f"coordinate {v} out of the s11.4 range")
    return q & 0xFFFF


def parse_scene_opts(path):
    """-> (clear_colour, record words incl. END_FRAME, triangle count, screendoor_csr)."""
    clear, sd_csr, words, ntri = None, None, [], 0
    for lineno, line in enumerate(Path(path).read_text().splitlines(), 1):
        tok = line.split()
        if not tok or tok[0].startswith("#"):
            continue
        try:
            if tok[0] == "clear":
                if clear is None:
                    clear = int(tok[1]) & 15
                continue
            if tok[0] == "screendoor":
                if sd_csr is None:
                    if len(tok) < 2:
                        raise SceneError("screendoor needs mask [pal]")
                    mask = int(tok[1], 0) & 0xFFFF
                    if len(tok) >= 3:
                        pal = int(tok[2], 0) & 15
                        sd_csr = (1 << 20) | (pal << 16) | mask
                    else:
                        sd_csr = mask
                continue
            if tok[0] == "gtri":
                if len(tok) < 13:
                    raise SceneError("gtri needs 12 fields")
                xy, iv = tok[1:7], [int(t) for t in tok[7:10]]
                pal, ramp, dith = int(tok[10]), int(tok[11]), int(tok[12])
                h = record.Header(pal_base=pal & 15, ramp_log2=ramp & 3, gouraud=True,
                                  z_test=False, z_write=False, dither=bool(dith), tri_id=ntri & 0xFFF)
            else:
                if len(tok) < 7:
                    raise SceneError("flat triangle needs 7 fields")
                xy, iv = tok[0:6], [0, 0, 0]
                h = record.Header(pal_base=int(tok[6]) & 15, z_test=False, z_write=False,
                                  tri_id=ntri & 0xFFF)
            vs = [record.Vertex(fx(xy[2 * k]), fx(xy[2 * k + 1]), 0, iv[k] & 0xFF) for k in range(3)]
        except (ValueError, IndexError) as e:
            raise SceneError(f"{path}:{lineno}: cannot parse {line!r}: {e}") from None
        words += record.tri_words(h, vs)
        ntri += 1
    words.append(record.end_frame_word())
    return (0 if clear is None else clear), words, ntri, (0 if sd_csr is None else sd_csr)


def parse_scene(path):
    """-> (clear_colour, record words incl. END_FRAME, triangle count)."""
    clear, words, ntri, _ = parse_scene_opts(path)
    return clear, words, ntri


def rgb888(codes: np.ndarray) -> np.ndarray:
    """RGB222 codes {R1 R0 G1 G0 B1 B0} -> uint8 RGB, each 2-bit channel x 85."""
    c = codes.astype(np.uint16)
    return (np.stack([(c >> 4) & 3, (c >> 2) & 3, c & 3], axis=-1) * 85).astype(np.uint8)


def render(path):
    """-> (240x320 palette indices, triangle count)."""
    clear, words, ntri, sd_csr = parse_scene_opts(path)
    frames = raster.split_frames(words)
    img, _ = raster.Renderer(
        clear_color=clear, clear_color_en=True, clear_z_en=False, screendoor=sd_csr
    ).frame(frames[0])
    return img, ntri


def write_idx(idx: np.ndarray, path):
    Path(path).write_text("".join("".join(f"{v:x}" for v in row) + "\n" for row in idx))


def main(argv):
    if len(argv) != 2:
        print(__doc__)
        return 2
    out = Path(argv[1])
    out.mkdir(parents=True, exist_ok=True)
    try:
        idx, ntri = render(argv[0])
    except SceneError as e:
        print(f"ref_raster: {e}")
        return 1
    pal = np.array(display.DEFAULT_PALETTE, dtype=np.uint8)
    Image.fromarray(rgb888(pal[idx])).save(out / "golden_fb.png")
    Image.fromarray(rgb888(display.vga_from_index(idx))).save(out / "golden.png")
    write_idx(idx, out / "golden.idx")
    print(f"ref_raster: {argv[0]}: {ntri} triangles -> {out}/golden.png (640x480), golden_fb.png (320x240)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
