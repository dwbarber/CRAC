#!/usr/bin/env python3
"""Render the RT demo frame with the golden model (raygen -> shadow pass -> shade kernel).

Writes a 320x240 RGB preview with the default palette (and the raw index PNG with --index).
"""
import argparse
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "model"))

from cracmodel import display, frame  # noqa: E402
from cracmodel import rt_frame as rf  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", default="sim/frames/rt_frame/model.png", help="RGB preview PNG")
    ap.add_argument("--index", default="", help="optional lossless palette-index PNG")
    a = ap.parse_args()
    t0 = time.time()
    res = rf.render_rt_frame(rf.demo_scene())
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    frame.save_rgb_preview(res["idx"], display.DEFAULT_PALETTE, a.out)
    if a.index:
        frame.save_index_png(res["idx"], a.index)
    print(f"wrote {a.out} ({time.time() - t0:.1f} s, ovf={res['ovf']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
