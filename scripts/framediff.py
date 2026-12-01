#!/usr/bin/env python3
"""simframe Step 6: compare a simulated frame with the golden image.

usage: framediff.py <sim.png> <golden.png> [--out diff.png] [--tolerance N] [--max-list 10]

Prints PASS/FAIL, the number of mismatching pixels, the mismatch bounding box and the first
mismatches (x, y, got, expected). Writes a diff image: matching pixels dimmed to 25 %,
mismatches bright red. A pixel mismatches when any channel differs by more than --tolerance
(default 0: simulation must match exactly; real-board captures will need a tolerance).
Exit 0 on a match, 1 on a mismatch, 2 on bad input (missing file, size mismatch).
"""
import argparse
import sys
from pathlib import Path

import numpy as np
from PIL import Image


def compare(sim, gold, tolerance=0):
    """-> boolean mismatch mask (H, W)."""
    d = np.abs(sim.astype(np.int16) - gold.astype(np.int16))
    return (d > tolerance).any(axis=-1)


def diff_image(gold, bad):
    out = (gold.astype(np.uint16) // 4).astype(np.uint8)
    out[bad] = (255, 0, 0)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("sim")
    ap.add_argument("golden")
    ap.add_argument("--out", default=None, help="diff image (default: diff.png next to sim)")
    ap.add_argument("--tolerance", type=int, default=0)
    ap.add_argument("--max-list", type=int, default=10)
    a = ap.parse_args(argv)
    try:
        sim = np.asarray(Image.open(a.sim).convert("RGB"))
        gold = np.asarray(Image.open(a.golden).convert("RGB"))
    except (OSError, ValueError) as e:
        print(f"FAIL: {e}")
        return 2
    if sim.shape != gold.shape:
        print(f"FAIL: size {sim.shape[1]}x{sim.shape[0]} (sim) != {gold.shape[1]}x{gold.shape[0]} (golden)")
        return 2
    bad = compare(sim, gold, a.tolerance)
    out = Path(a.out) if a.out else Path(a.sim).with_name("diff.png")
    Image.fromarray(diff_image(gold, bad)).save(out)
    n = int(bad.sum())
    tag = f"{Path(a.sim).name} vs {Path(a.golden).name}"
    if n == 0:
        print(f"PASS: {tag}: {sim.shape[1]}x{sim.shape[0]}, 0 mismatches (tolerance {a.tolerance}) -> {out}")
        return 0
    ys, xs = np.nonzero(bad)
    print(f"FAIL: {tag}: {n} of {bad.size} pixels differ (tolerance {a.tolerance}); "
          f"bbox x {xs.min()}..{xs.max()}, y {ys.min()}..{ys.max()} -> {out}")
    for y, x in list(zip(ys, xs))[:a.max_list]:          # row-major: first = top-left-most
        print(f"  ({x}, {y}): got #{bytes(sim[y, x]).hex()} expected #{bytes(gold[y, x]).hex()}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
