#!/usr/bin/env python3
"""crac_mip.py: mip chains for 4 bpp palette-indexed CRAC textures.

Each level halves the size (256x256 -> ... -> 1x1). A 2x2 block of texel indices becomes one index:
  rgb   average the four palette colors, pick the nearest palette entry (squared RGB distance;
        ties go to the lower index)
  ramp  keep the 4-level ramp texel[3:2] most of the block uses (ties: the tied ramp whose first
        texel comes first in raster order) and round the mean level texel[1:0] of the
        block's texels on that ramp (half rounds up). Matches the texel = ramp << 2 | level
        convention of cracmodel.shader TEX_4BPP_SHADE and the default palette.

Levels are packed like cracmodel.image.pack_texture_4bpp (even x in the low nibble, row stride
size / 2 bytes; the 1x1 level takes one byte).

--chain writes the PSRAM blob the addon/16 mipmap texture unit (tex_fetch MIPMAP_EN=1) reads: the
first 4 levels (256, 128, 64, 32) at tex_base + 0x0000 / 0x8000 / 0xA000 / 0xA800, 0xAA00 bytes total.
Each level is linear (as above) or, with --tiled (RASTER_OPT[2] tiled fetch), 4x4 tiles of 8 bytes in
tile raster order (tile ty * size/4 + tx; row ly at +2*ly; even x in the low nibble).

  crac_mip.py TEX.png [--palette default|NAME_444] [--mode rgb|ramp] [-o PREFIX] [--preview OUT.png]
              [--chain OUT.bin [--tiled]]
      PREFIX_L0.bin ... PREFIX_L8.bin (packed levels); --preview writes all levels side by side.
"""
import argparse, sys
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "model"))
from cracmodel import display                               # noqa: E402

def palette_rgb(pal=None, bits=6):
    """(16, 3) int RGB888 for a 6-bit RGB222 or 12-bit RGB444 palette."""
    pal = np.array(display.DEFAULT_PALETTE if pal is None else pal, np.int64)
    if bits == 6:
        return np.stack([(pal >> 4) & 3, (pal >> 2) & 3, pal & 3], 1) * 85
    if bits == 12:
        return np.stack([(pal >> 8) & 15, (pal >> 4) & 15, pal & 15], 1) * 17
    raise ValueError("bits must be 6 or 12")

def _nearest(rgb, pal_rgb):
    d = ((rgb[..., None, :] - pal_rgb[None, None]) ** 2).sum(-1)
    return np.argmin(d, -1).astype(np.uint8)             # argmin: first minimum = lower index

def downsample(idx, pal_rgb=None, mode="rgb"):
    """One level: (2h, 2w) index array -> (h, w)."""
    idx = np.asarray(idx, np.int64) & 15
    h, w = idx.shape
    assert h % 2 == 0 and w % 2 == 0, "level size must be even"
    blk = idx.reshape(h // 2, 2, w // 2, 2).transpose(0, 2, 1, 3).reshape(h // 2, w // 2, 4)
    if mode == "rgb":
        pal_rgb = palette_rgb() if pal_rgb is None else np.asarray(pal_rgb, np.int64)
        mean = pal_rgb[blk].astype(np.float64).mean(2)
        return _nearest(mean, pal_rgb.astype(np.float64))
    if mode == "ramp":
        ramp, lev = blk >> 2, blk & 3
        cnt = (ramp[..., None] == np.arange(4)).sum(2)            # (h, w, 4)
        best = cnt.max(2, keepdims=True)
        tied = (cnt == best)[np.arange(h // 2)[:, None, None], np.arange(w // 2)[None, :, None], ramp]
        r = ramp[np.arange(h // 2)[:, None], np.arange(w // 2)[None, :], np.argmax(tied, 2)]
        on = ramp == r[..., None]
        n = on.sum(2)
        lsum = np.where(on, lev, 0).sum(2)
        level = (2 * lsum + n) // (2 * n)                          # round half up
        return ((r << 2) | level).astype(np.uint8)
    raise ValueError(f"mode must be rgb or ramp, not {mode!r}")

def chain(idx, pal_rgb=None, mode="rgb", min_size=1):
    """[level0, level1, ...] down to min_size (square power-of-two input)."""
    lv = [np.asarray(idx, np.uint8) & 15]
    h, w = lv[0].shape
    assert h == w and h & (h - 1) == 0, "texture must be square, power of two"
    while lv[-1].shape[0] > min_size:
        lv.append(downsample(lv[-1], pal_rgb, mode))
    return lv

def pack_level(idx) -> bytes:
    """4 bpp, even x in the low nibble; a 1-texel-wide level uses one byte per row (high nibble 0)."""
    idx = np.asarray(idx, np.uint8) & 15
    if idx.shape[1] == 1:
        return idx[:, 0].tobytes()
    return ((idx[:, 1::2] << 4) | idx[:, 0::2]).astype(np.uint8).tobytes()

MIP_SIZES = (256, 128, 64, 32)
MIP_OFFSETS = (0x0000, 0x8000, 0xA000, 0xA800)
MIP_CHAIN_BYTES = 0xAA00

def pack_level_tiled(idx) -> bytes:
    """4x4 tiles, 8 B each, tiles in raster order; inside a tile 2 B per row, even x in the low nibble."""
    idx = np.asarray(idx, np.uint8) & 15
    s = idx.shape[0]
    assert idx.shape == (s, s) and s % 4 == 0, "tiled level must be square, multiple of 4"
    t = idx.reshape(s // 4, 4, s // 4, 4).transpose(0, 2, 1, 3)           # (ty, tx, ly, lx)
    return ((t[..., 1::2] << 4) | t[..., 0::2]).astype(np.uint8).tobytes()

def pack_chain(levels, tiled=False) -> bytes:
    """PSRAM mip chain for tex_fetch MIPMAP_EN=1: levels[0..3] (256/128/64/32) at MIP_OFFSETS."""
    if len(levels) < 4:
        raise ValueError(f"need 4 levels (256..32), got {len(levels)}")
    buf = bytearray(MIP_CHAIN_BYTES)
    for off, size, lv in zip(MIP_OFFSETS, MIP_SIZES, levels):
        if np.shape(lv) != (size, size):
            raise ValueError(f"level at 0x{off:04X} must be {size}x{size}, got {np.shape(lv)}")
        data = pack_level_tiled(lv) if tiled else pack_level(lv)
        buf[off:off + len(data)] = data
    return bytes(buf)

def unpack_level(data: bytes, size: int):
    if size == 1:
        return np.frombuffer(data[:1], np.uint8).reshape(1, 1) & 15
    b = np.frombuffer(data[:size * size // 2], np.uint8).reshape(size, size // 2)
    out = np.empty((size, size), np.uint8)
    out[:, 0::2], out[:, 1::2] = b & 15, b >> 4
    return out

def load_indices(path, pal_rgb, size=256):
    """Image file -> (size, size) nearest-palette indices (same rule as pack_texture_4bpp)."""
    from PIL import Image
    im = Image.open(path).convert("RGB").resize((size, size))
    return _nearest(np.asarray(im, np.int64), pal_rgb)

def main(argv=None):
    ap = argparse.ArgumentParser(description="4 bpp mip chain generator")
    ap.add_argument("texture", help="image file (converted to palette indices) or a 32 KiB packed .bin")
    ap.add_argument("--palette", default="default", help="default (RGB222) or a cracmodel.display PALETTES_444 name")
    ap.add_argument("--mode", choices=["rgb", "ramp"], default="rgb")
    ap.add_argument("--size", type=int, default=256)
    ap.add_argument("-o", "--out", help="output prefix for PREFIX_L<n>.bin")
    ap.add_argument("--preview", help="PNG with all levels side by side")
    ap.add_argument("--chain", help="write the 4-level PSRAM mip chain (0xAA00 B) for the mipmap texture unit")
    ap.add_argument("--tiled", action="store_true", help="--chain levels in 4x4 tiled layout (RASTER_OPT[2])")
    a = ap.parse_args(argv)
    if a.palette == "default":
        prgb = palette_rgb()
    elif a.palette in display.PALETTES_444:
        prgb = palette_rgb(display.PALETTES_444[a.palette], 12)
    else:
        print(f"unknown palette '{a.palette}'", file=sys.stderr)
        return 1
    if a.texture.endswith(".bin"):
        data = Path(a.texture).read_bytes()
        if len(data) != a.size * a.size // 2:
            print(f"{a.texture}: {len(data)} B, want {a.size * a.size // 2}", file=sys.stderr)
            return 1
        idx = unpack_level(data, a.size)
    else:
        idx = load_indices(a.texture, prgb, a.size)
    levels = chain(idx, prgb, a.mode)
    total = 0
    for n, lv in enumerate(levels):
        data = pack_level(lv)
        total += len(data)
        if a.out:
            Path(f"{a.out}_L{n}.bin").write_bytes(data)
    print(f"{len(levels)} levels {levels[0].shape[0]}..{levels[-1].shape[0]}, {total} B "
          f"(+{100 * (total - len(pack_level(levels[0]))) / len(pack_level(levels[0])):.1f} %)")
    if a.tiled and not a.chain:
        print("--tiled only applies to --chain", file=sys.stderr)
        return 1
    if a.chain:
        if levels[0].shape[0] != 256:
            print("--chain needs a 256x256 texture (--size 256)", file=sys.stderr)
            return 1
        Path(a.chain).write_bytes(pack_chain(levels, a.tiled))
        print(f"chain {a.chain}: {MIP_CHAIN_BYTES} B, {'tiled' if a.tiled else 'linear'}, "
              f"levels at " + " ".join(f"+0x{o:04X}" for o in MIP_OFFSETS))
    if a.preview:
        from PIL import Image
        s = levels[0].shape[0]
        canvas = np.zeros((s, s * 2 + 16, 3), np.uint8)
        x = 0
        for lv in levels:
            canvas[:lv.shape[0], x:x + lv.shape[1]] = prgb[lv]
            x += lv.shape[1] + (1 if lv.shape[1] > 1 else 0)
        Image.fromarray(canvas).save(a.preview)
    return 0

if __name__ == "__main__":
    sys.exit(main())
