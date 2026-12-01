#!/usr/bin/env python3
"""simframe Step 4: convert every .ppm in a folder to .png and print a quick text check.

usage: ppm2png.py <dir> [<dir> ...]
For each image: size and the 5 most common colours (count, share). Exit 1 if a PPM can't be read.
"""
import sys
from collections import Counter
from pathlib import Path
from PIL import Image


def summarize(img: Image.Image, top: int = 5) -> str:
    px = img.convert("RGB").tobytes()
    cnt = Counter(px[i:i + 3] for i in range(0, len(px), 3))
    n = img.width * img.height
    cols = ", ".join(f"#{c.hex()} {k} ({100 * k / n:.1f}%)" for c, k in cnt.most_common(top))
    return f"{img.width}x{img.height}, {len(cnt)} colours: {cols}"


def convert_dir(d: Path) -> int:
    bad = 0
    for ppm in sorted(d.glob("*.ppm")):
        try:
            img = Image.open(ppm)
            img.load()
        except Exception as e:                        # truncated frame, wrong header, ...
            print(f"{ppm}: ERROR {e}")
            bad += 1
            continue
        png = ppm.with_suffix(".png")
        img.save(png)
        print(f"{png.name}: {summarize(img)}")
    return bad


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    return 1 if sum(convert_dir(Path(a)) for a in argv) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
