#!/usr/bin/env python3
"""Phase 5B: Real hardware ray-traced dungeon on CRAC's `rt_unit.sv` (Stage F, STAGE=6).

Converts the exact 10x10 `MAP` from `slides/showcase/generate.py` into a
`tools/rt_render.py`-compatible JSON scene (`slides/showcase/rt_dungeon.json`) using
`"type": "box"` wall blocks + floor in s16 fixed-point integer coordinates matching
`cracmodel.rt_frame` bounds (`[-3600, +3600]`).

The first-person camera sits inside the maze corridor at grid `(1.5, 1.5)` looking
down the hallway, with an elevated point light casting real hardware ray-traced
shadows through the corridor doorways onto the floor and opposite wall.

IMPORTANT (Live FPGA requirement):
  Live hardware execution (`--port /dev/ttyUSB1`) requires a Stage F (`STAGE=6`)
  Basys 3 bitstream with `rt_unit.sv` + `compute_core.sv` enabled:
    make bit TOP=top_gpu STAGE=6
  (Already verified on Basys 3 xc7a35t: 93% LUTs / WNS +0.527 ns [measured].)

Examples:
  python3 slides/showcase/rt_dungeon.py --write-json
  python3 tools/rt_render.py --model --scene slides/showcase/rt_dungeon.json --region 0,0,160,120 --out slides/out/rt_dungeon/model_160x120.png
  python3 tools/rt_render.py --dry-run --scene slides/showcase/rt_dungeon.json --region 0,0,160,120
  python3 tools/rt_render.py --sim --scene slides/showcase/rt_dungeon.json --region 0,0,64,48 --out slides/out/rt_dungeon/sim_64x48.png --diff slides/out/rt_dungeon/diff_64x48.png
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SLIDES_DIR = HERE.parent
REPO = SLIDES_DIR.parent
for _p in (str(HERE), str(REPO / "model"), str(REPO / "tools")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import generate as showcase_gen  # noqa: E402
import rt_render  # noqa: E402

MAP = showcase_gen.MAP
DEFAULT_JSON = HERE / "rt_dungeon.json"

STAGE_F_NOTE = (
    "NOTE: Live FPGA ray-tracing execution requires a Stage F (STAGE=6) Basys 3 bitstream "
    "(`make bit TOP=top_gpu STAGE=6`, verified 93% LUTs / WNS +0.527 ns [measured])."
)

# Integer coordinate scale matching cracmodel.rt_frame demo_scene bounds (-3600..+3600)
CELL_SIZE = 720       # 10 cells * 720 = 7200 -> centered [-3600, +3600]
WALL_HEIGHT = 840     # wall Y spans [0, 840]
FLOOR_THICK = 80      # thin floor box Y spans [-80, 0] (top face at Y=0)
GRID_HALF = 5.0       # center of 10x10 MAP


def grid_to_rt(gx: float, gy: float, gz: float) -> list[int]:
    """Convert maze grid coordinates (gx, gy, gz) to s16 RT integer grid coordinates."""
    return [
        int(round((gx - GRID_HALF) * CELL_SIZE)),
        int(round(gy)),
        int(round((gz - GRID_HALF) * CELL_SIZE)),
    ]


def _merge_wall_boxes(grid: tuple[str, ...] = MAP) -> list[tuple[int, int, int, int]]:
    """Merge solid '1' cells into maximal axis-aligned rectangles (x0, z0, x1, z1).

    Keeps the BVH2 shallow (ovf=0) and well under the 64 KiB RT_SCENE_BYTES budget
    while reproducing the exact 10x10 `MAP` geometry.
    """
    h = len(grid)
    w = len(grid[0])
    used = [[False] * w for _ in range(h)]
    rects: list[tuple[int, int, int, int]] = []
    for z in range(h):
        for x in range(w):
            if grid[z][x] != "1" or used[z][x]:
                continue
            # Expand horizontally as far as possible
            x1 = x + 1
            while x1 < w and grid[z][x1] == "1" and not used[z][x1]:
                x1 += 1
            # Expand vertically while the whole horizontal span is solid & unused
            z1 = z + 1
            while z1 < h and all(grid[z1][xx] == "1" and not used[z1][xx] for xx in range(x, x1)):
                z1 += 1
            for zz in range(z, z1):
                for xx in range(x, x1):
                    used[zz][xx] = True
            rects.append((x, z, x1, z1))
    return rects


def build_rt_dungeon_spec(grid: tuple[str, ...] = MAP) -> dict:
    """Build a `tools/rt_render.py`-compatible JSON scene dict from `MAP`."""
    h = len(grid)
    w = len(grid[0])
    half_x = (w * CELL_SIZE) // 2
    half_z = (h * CELL_SIZE) // 2

    objects = [
        {
            "name": "floor",
            "type": "box",
            "center": [0, -(FLOOR_THICK // 2), 0],
            "half": [half_x, FLOOR_THICK // 2, half_z],
            "mat": [8, 4],  # green ramp (8=shadowed dark green, 9..11=lit)
        }
    ]

    for idx, (x0, z0, x1, z1) in enumerate(_merge_wall_boxes(grid)):
        rx0 = int(round((x0 - GRID_HALF) * CELL_SIZE))
        rx1 = int(round((x1 - GRID_HALF) * CELL_SIZE))
        rz0 = int(round((z0 - GRID_HALF) * CELL_SIZE))
        rz1 = int(round((z1 - GRID_HALF) * CELL_SIZE))
        cx = (rx0 + rx1) // 2
        cz = (rz0 + rz1) // 2
        hx = (rx1 - rx0) // 2
        hz = (rz1 - rz0) // 2
        is_perimeter = (x0 == 0 or z0 == 0 or x1 == w or z1 == h)
        # Perimeter walls in brick red (4..7); interior maze walls in blue stone (12..14)
        mat = [4, 4] if is_perimeter else [12, 3]
        objects.append({
            "name": f"wall_{idx:02d}",
            "type": "box",
            "center": [cx, WALL_HEIGHT // 2, cz],
            "half": [hx, WALL_HEIGHT // 2, hz],
            "mat": mat,
        })

    # First-person camera inside corridor at grid (1.5, 1.5), looking down row-1 hallway
    cam_pos = grid_to_rt(1.5, 580, 1.5)       # [-2520, 580, -2520]
    look_at = grid_to_rt(7.5, 220, 1.85)      # [ 1800, 220, -2268]
    # Elevated point light shining across interior walls to cast sharp shadows into the corridor
    light = grid_to_rt(1.0, 2100, 3.9)        # [-2880, 2100, -792]

    return {
        "description": "CRAC Phase 5B Hardware Ray-Traced Dungeon (10x10 MAP from slides/showcase/generate.py)",
        "cam_pos": cam_pos,
        "look_at": look_at,
        "light": light,
        "hfov_deg": 66.0,
        "bg": 15,      # sky cyan in DEFAULT_PALETTE
        "t_min": 8,
        "objects": objects,
    }


def write_rt_dungeon_json(path: str | Path = DEFAULT_JSON) -> Path:
    """Generate and write `rt_dungeon.json`."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    spec = build_rt_dungeon_spec()
    p.write_text(json.dumps(spec, indent=2) + "\n")
    return p


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--write-json", action="store_true", help="write slides/showcase/rt_dungeon.json and exit")
    ap.add_argument("--json-path", default=str(DEFAULT_JSON), help="path for generated RT JSON scene")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--model", action="store_true", help="render via golden model (tools/rt_render.py --model)")
    mode.add_argument("--dry-run", action="store_true", help="validate UART RT sequence (tools/rt_render.py --dry-run)")
    mode.add_argument("--sim", action="store_true", help="run byte-level UART RT+compute sim & diff")
    mode.add_argument("-p", "--port", default="", help="Basys 3 Stage F UART port (e.g. /dev/ttyUSB1)")
    ap.add_argument("--region", default="0,0,160,120", help="render region X0,Y0,W,H")
    ap.add_argument("--out", default="", help="output RGB preview PNG path")
    ap.add_argument("--diff", default="", help="optional diff PNG path (--sim / --port)")
    a = ap.parse_args(argv)

    json_path = write_rt_dungeon_json(a.json_path)
    spec = json.loads(json_path.read_text())
    print(f"wrote {json_path} ({len(spec['objects'])} boxes = {len(spec['objects']) * 12} tris)")
    print(STAGE_F_NOTE)
    if a.write_json and not (a.model or a.dry_run or a.sim or a.port):
        return 0

    rt_args = ["--scene", str(json_path), "--region", a.region]
    if a.dry_run:
        rt_args.append("--dry-run")
    elif a.sim:
        rt_args.append("--sim")
    elif a.port:
        rt_args.extend(["--port", a.port, "--readback", "--compare"])
    else:
        rt_args.append("--model")
    if a.out:
        rt_args.extend(["--out", a.out])
    if a.diff:
        rt_args.extend(["--diff", a.diff])
    return rt_render.main(rt_args)


if __name__ == "__main__":
    sys.exit(main())
