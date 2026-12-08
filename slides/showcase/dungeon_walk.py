#!/usr/bin/env python3
"""Phase 5A: Hardware-rasterized first-person 3D dungeon walkthrough on CRAC.

Builds a 3D corridor mesh (walls + floor + ceiling quads, outward-wound toward the
corridors) from the exact same 10x10 `MAP` in `slides/showcase/generate.py`, applies
a host-side inverse camera transform (translate by (-px, -eye_y, -pz) and yaw-rotate
by -angle), and renders every frame through CRAC's actual hardware triangle pipeline:
  - Golden model preview / walkthrough: `cracmodel.{geom,raster,record,image,display,frame}`
  - Live Basys 3 FPGA walkthrough: `tools/crac_uart.Crac` (zero RTL changes)

Supports both:
  - Default Stage A+B compatible software near-plane pre-clip (`z >= 1.04` units) so
    it works cleanly on Stage A+B and Stage C-F bitstreams alike.
  - `--near-clip` Stage C+ hardware near-plane clipper (`geom.frame_words(...,
    near_clip=True, z_near=0x0080)` / `CSR_GEOM_CTRL[2]=1`, `CSR_GEOM_ZNEAR=0x0080`).

Examples:
  python3 slides/showcase/dungeon_walk.py --walkthrough --out-dir slides/out/dungeon_walk
  python3 slides/showcase/dungeon_walk.py --walkthrough --near-clip --out-dir slides/out/dungeon_walk_nc
  python3 slides/showcase/dungeon_walk.py --dry-run
  python3 slides/showcase/dungeon_walk.py --port /dev/ttyUSB1 [--near-clip]
"""
from __future__ import annotations

import argparse
import math
import struct
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
SLIDES_DIR = HERE.parent
REPO = SLIDES_DIR.parent
for _p in (str(HERE), str(SLIDES_DIR), str(REPO / "model"), str(REPO / "tools")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import generate as showcase_gen  # noqa: E402
from cracmodel import display, frame, geom, image as crac_img, raster, record  # noqa: E402

MAP = showcase_gen.MAP

# Geometry scale in CRAC units (Q8.8, focal=260 px, Z-buffer spans tz in [2.0, 5.984]).
# CELL_SCALE = 1.28 gives full edge-to-edge corridor walls even at Stage A+B z_near=1.04.
CELL_SCALE = 1.28
WALL_H = 0.78          # wall height in maze-cell units (~1.00 CRAC unit)
EYE_Y = WALL_H * 0.5   # camera eye height in maze-cell units
Z_NEAR_SW = 1.04       # Stage A+B software near clip (> 1.0 unit = 256 Q8.8)
Z_NEAR_HW_Q88 = 0x0080 # Stage C+ hardware near clip (0.50 unit = 128 Q8.8)
Z_FAR = 6.20           # beyond hardware Z8=0xFF far saturation (5.984 units)
DEFAULT_LIGHT_ANGLE = 229

# 4x4 RGB222 dungeon palette:
#   0..3  grey stone (ceiling / dark stone)
#   4..7  brick red (E/W walls)
#   8..11 warm sandstone gold (N/S walls)
#  12..15 slate blue (floor)
DUNGEON_PALETTE = [
    0x00, 0x15, 0x2A, 0x3F,
    0x10, 0x20, 0x34, 0x39,
    0x14, 0x28, 0x3C, 0x3E,
    0x01, 0x06, 0x0B, 0x1F,
]

# Scripted 6-frame corridor walkthrough poses: (px, pz, angle_rad)
WALKTHROUGH_POSES = [
    (1.50, 1.50, 0.00),
    (2.50, 1.50, 0.00),
    (3.60, 1.50, 0.05),
    (4.80, 1.50, 0.35),
    (5.50, 1.80, 1.20),
    (5.50, 2.90, 1.57),
]


@dataclass(frozen=True)
class WorldTri:
    v0: tuple[float, float, float]
    v1: tuple[float, float, float]
    v2: tuple[float, float, float]
    normal: tuple[float, float, float]
    pal_base: int
    ramp_log2: int = 1
    dither: bool = True
    gouraud: bool = False


def can_move(px: float, pz: float, radius: float = 0.22, grid: tuple[str, ...] = MAP) -> bool:
    """Circle-vs-grid wall collision test against `MAP`."""
    h = len(grid)
    w = len(grid[0])
    if px - radius < 0.0 or px + radius >= w or pz - radius < 0.0 or pz + radius >= h:
        return False
    x0 = max(0, int(math.floor(px - radius)))
    x1 = min(w - 1, int(math.floor(px + radius)))
    z0 = max(0, int(math.floor(pz - radius)))
    z1 = min(h - 1, int(math.floor(pz + radius)))
    r2 = radius * radius
    for gz in range(z0, z1 + 1):
        for gx in range(x0, x1 + 1):
            if grid[gz][gx] != "0":
                cx = min(max(px, float(gx)), float(gx + 1))
                cz = min(max(pz, float(gz)), float(gz + 1))
                dx = px - cx
                dz = pz - cz
                if dx * dx + dz * dz < r2:
                    return False
    return True


def _oriented_tri(p0, p1, p2, outward, pal_base: int) -> WorldTri:
    a, b, c = np.asarray(p0, float), np.asarray(p1, float), np.asarray(p2, float)
    n = np.asarray(outward, float)
    nlen = float(np.linalg.norm(n))
    n = n / nlen if nlen > 1e-12 else np.array([0.0, 1.0, 0.0])
    if float(np.dot(np.cross(b - a, c - a), n)) < 0.0:
        p1, p2 = p2, p1
    return WorldTri(tuple(p0), tuple(p1), tuple(p2), (float(n[0]), float(n[1]), float(n[2])), pal_base)


def _quad_tris(pts, outward, pal_base: int) -> list[WorldTri]:
    return [
        _oriented_tri(pts[0], pts[1], pts[2], outward, pal_base),
        _oriented_tri(pts[0], pts[2], pts[3], outward, pal_base),
    ]


def build_dungeon_world(grid: tuple[str, ...] = MAP, wall_h: float = WALL_H) -> list[WorldTri]:
    """Build outward-wound corridor walls, floor, and ceiling triangles from `MAP`."""
    tris: list[WorldTri] = []
    h = len(grid)
    w = len(grid[0])
    for z in range(h):
        for x in range(w):
            cell = grid[z][x]
            if cell == "0":
                # Floor (normal +Y into corridor)
                tris.extend(_quad_tris(
                    [(x, 0.0, z), (x + 1, 0.0, z), (x + 1, 0.0, z + 1), (x, 0.0, z + 1)],
                    (0.0, 1.0, 0.0),
                    pal_base=12,
                ))
                # Ceiling (normal -Y into corridor)
                tris.extend(_quad_tris(
                    [(x, wall_h, z), (x + 1, wall_h, z), (x + 1, wall_h, z + 1), (x, wall_h, z + 1)],
                    (0.0, -1.0, 0.0),
                    pal_base=0,
                ))
            elif cell == "1":
                # Emit wall faces only where adjacent to an open corridor cell
                faces = [
                    (-1, 0, [(x, 0.0, z), (x, wall_h, z), (x, wall_h, z + 1), (x, 0.0, z + 1)], 4),
                    (1, 0, [(x + 1, 0.0, z), (x + 1, 0.0, z + 1), (x + 1, wall_h, z + 1), (x + 1, wall_h, z)], 4),
                    (0, -1, [(x, 0.0, z), (x + 1, 0.0, z), (x + 1, wall_h, z), (x, wall_h, z)], 8),
                    (0, 1, [(x, 0.0, z + 1), (x, wall_h, z + 1), (x + 1, wall_h, z + 1), (x + 1, 0.0, z + 1)], 8),
                ]
                for dx, dz, pts, pal_base in faces:
                    nx, nz = x + dx, z + dz
                    if 0 <= nx < w and 0 <= nz < h and grid[nz][nx] == "0":
                        tris.extend(_quad_tris(pts, (float(dx), 0.0, float(dz)), pal_base=pal_base))
    return tris


def _cam_transform_point(p, px: float, eye_y: float, pz: float, ca: float, sa: float, scale: float):
    dx = p[0] - px
    dy = p[1] - eye_y
    dz = p[2] - pz
    # Pure Y-rotation (det=+1): F=(ca, 0, sa), U=(0, 1, 0), R=(sa, 0, -ca)
    cx = (dx * sa - dz * ca) * scale
    cy = dy * scale
    cz = (dx * ca + dz * sa) * scale
    return (cx, cy, cz)


def _cam_transform_normal(n, ca: float, sa: float):
    return (n[0] * sa - n[2] * ca, n[1], n[0] * ca + n[2] * sa)


def _clip_tri_z_sw(v0, v1, v2, z_near: float):
    """Software Sutherland-Hodgman near-plane clip (z >= z_near) preserving winding."""
    verts = (v0, v1, v2)
    inside = [v[2] >= z_near for v in verts]
    n_in = sum(inside)
    if n_in == 0:
        return []
    if n_in == 3:
        return [(v0, v1, v2)]

    def lerp(a, b):
        t = (z_near - a[2]) / (b[2] - a[2])
        return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, z_near)

    if n_in == 1:
        k = inside.index(True)
        a, b, c = verts[k], verts[(k + 1) % 3], verts[(k + 2) % 3]
        return [(a, lerp(a, b), lerp(a, c))]
    k = inside.index(False)
    a, b, c = verts[k], verts[(k + 1) % 3], verts[(k + 2) % 3]
    pab = lerp(a, b)
    pac = lerp(a, c)
    return [(pab, b, c), (pab, c, pac)]


def build_camera_model(
    world_tris: list[WorldTri],
    px: float,
    pz: float,
    angle: float,
    eye_y: float = EYE_Y,
    near_clip: bool = False,
    z_near_hw: int = Z_NEAR_HW_Q88,
    scale: float = CELL_SCALE,
) -> tuple[bytes, int]:
    """Transform `world_tris` into camera space and pack 32 B CRAC Stage A model bytes.

    When `near_clip=False` (Stage A+B compatible), clips triangles in software against
    `Z_NEAR_SW` so every uploaded vertex satisfies `tz >= 256`.
    When `near_clip=True` (Stage C+ hardware near-clipper), leaves straddling triangles
    unclipped so CRAC's hardware near-plane clipper (`z_near_hw`) performs the clip.
    """
    ca = math.cos(angle)
    sa = math.sin(angle)
    z_near_cull = (z_near_hw / 256.0) if near_clip else Z_NEAR_SW

    cam_tris = []
    for wt in world_tris:
        nc = _cam_transform_normal(wt.normal, ca, sa)
        c0 = _cam_transform_point(wt.v0, px, eye_y, pz, ca, sa, scale)
        c1 = _cam_transform_point(wt.v1, px, eye_y, pz, ca, sa, scale)
        c2 = _cam_transform_point(wt.v2, px, eye_y, pz, ca, sa, scale)

        # Plane back-face cull in camera space (camera at origin)
        if nc[0] * c0[0] + nc[1] * c0[1] + nc[2] * c0[2] >= 0.0:
            continue
        max_z = max(c0[2], c1[2], c2[2])
        min_z = min(c0[2], c1[2], c2[2])
        if max_z <= z_near_cull or min_z >= Z_FAR:
            continue

        if near_clip:
            pieces = [(c0, c1, c2)]
        else:
            pieces = _clip_tri_z_sw(c0, c1, c2, Z_NEAR_SW)

        for p0, p1, p2 in pieces:
            # Conservative horizontal frustum reject (screen half-angle tan = 160/260 = 0.615)
            if p0[2] > 0.0 and p1[2] > 0.0 and p2[2] > 0.0:
                if (p0[0] < -0.85 * p0[2] and p1[0] < -0.85 * p1[2] and p2[0] < -0.85 * p2[2]):
                    continue
                if (p0[0] > 0.85 * p0[2] and p1[0] > 0.85 * p1[2] and p2[0] > 0.85 * p2[2]):
                    continue
            z_sort = (min(p0[2], p1[2], p2[2]), (p0[2] + p1[2] + p2[2]) / 3.0)
            cam_tris.append((z_sort, p0, p1, p2, nc, wt))

    # Front-to-back sort resolves z8==0 ties (< 2.0 CRAC units) in favor of the closer surface
    cam_tris.sort(key=lambda item: item[0])

    out = bytearray()
    for _, p0, p1, p2, nc, wt in cam_tris:
        attr0 = (
            (wt.pal_base & 0xF)
            | ((wt.ramp_log2 & 3) << 4)
            | (0x40 if wt.gouraud else 0)
            | (0x80 if wt.dither else 0)
        )
        attr1 = 0  # shader=0, two_sided=0 (cull_back=1)
        for v in (p0, p1, p2):
            out += struct.pack("<hhh", crac_img.q88(v[0]), crac_img.q88(v[1]), crac_img.q88(v[2]))
        nq = bytes((crac_img.q17(nc[0]), crac_img.q17(nc[1]), crac_img.q17(nc[2])))
        out += nq * 3
        out += bytes((attr0, attr1, 0, 0, 0))
    return bytes(out), len(cam_tris)


def render_golden_view(
    world_tris: list[WorldTri],
    px: float,
    pz: float,
    angle: float,
    near_clip: bool = False,
    z_near_hw: int = Z_NEAR_HW_Q88,
    al: int = DEFAULT_LIGHT_ANGLE,
) -> dict:
    """Render one first-person frame using CRAC's exact geometry + rasterizer golden models."""
    model, ntri = build_camera_model(world_tris, px, pz, angle, near_clip=near_clip, z_near_hw=z_near_hw)
    pose = geom.Pose(ax=0, ay=0, al=al, dist=0, spin=(0, 0, 0), spin_en=False, pad_en=False)
    words, rejected = geom.frame_words(model, ntri, pose, near_clip=near_clip, z_near=z_near_hw)
    tris = [(h, vs) for h, vs in record.parse(words) if h.op == record.OP_TRI]
    idx, zbuf = raster.Renderer().frame(tris)
    return {
        "idx": idx,
        "zbuf": zbuf,
        "ntri_in": ntri,
        "ntri_emitted": len(tris),
        "ntri_rejected": rejected,
        "model_bytes": model,
    }


def upload_view_uart(
    dev,
    model_bytes: bytes,
    ntri: int,
    near_clip: bool = False,
    z_near_hw: int = Z_NEAR_HW_Q88,
    palette: list[int] | None = None,
    al: int = DEFAULT_LIGHT_ANGLE,
    init_palette: bool = True,
) -> None:
    """Upload camera-space dungeon model via UART (`Crac` or `DryRunCrac`) and trigger HW render."""
    import crac_uart

    RAMA = crac_uart.RAMA
    ctrl = dev.rd("CTRL")
    # Park tri_feeder on benign END_FRAME and stop geometry cleanly before overwriting PSRAM
    dev.write_mem(RAMA + 0x80000, struct.pack("<I", 0x20000000))
    dev.wr("FEED_BASE", RAMA + 0x80000)
    dev.wr("CTRL", (ctrl & ~(1 << 10)) | 1)
    t0 = time.monotonic()
    while dev.rd("STATUS") & (1 << 8):
        if time.monotonic() - t0 > 2.0:
            raise TimeoutError("timed out waiting for geom idle")
        time.sleep(0.005)
    dev.wr("CTRL", ctrl & ~((1 << 10) | 1))
    t0 = time.monotonic()
    while dev.rd("STATUS") & (1 << 1):
        if time.monotonic() - t0 > 2.0:
            raise TimeoutError("timed out waiting for raster idle")
        time.sleep(0.005)

    dev.wr("OBJ_CTRL", 1)  # single-object Stage A geometry mode
    dev.write_mem(RAMA + 0x40000, model_bytes if model_bytes else b"\0" * 32)
    if init_palette:
        dev.write_palette(DUNGEON_PALETTE if palette is None else palette)
        dev.run(crac_uart.shader_ops(b""))

    dev.wr("MODEL_BASE", RAMA + 0x40000)
    dev.wr("NTRI", ntri)
    dev.wr("DIST", 0)
    dev.wr("POSE", (al & 0xFF) << 16)
    dev.wr("SPIN", 0)
    if near_clip:
        dev.wr("GEOM_ZNEAR", z_near_hw & 0xFFFF)
        dev.wr("GEOM_CTRL", 1 << 2)  # CSR_GEOM_CTRL[2]=1 (hardware near-plane clip), spin=0, pad=0
    else:
        dev.wr("GEOM_CTRL", 0)       # Stage A+B compatible (spin=0, pad=0, near_clip=0)
    dev.wr("CTRL", 0x00FF0435)       # run=1, scanout_en=1, clear_c=1, clear_z=1, geom_en=1, cz=0xFF


def run_walkthrough(
    out_dir: str | Path,
    near_clip: bool = False,
    z_near_hw: int = Z_NEAR_HW_Q88,
    poses: list[tuple[float, float, float]] | None = None,
    save_gif: bool = True,
) -> list[dict]:
    """Render scripted corridor walkthrough frames via CRAC's golden model as 320x240 PNGs."""
    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)
    world_tris = build_dungeon_world()
    poses = WALKTHROUGH_POSES if poses is None else poses

    results = []
    gif_frames = []
    mode_tag = f"HW near_clip (z_near={z_near_hw:#06x})" if near_clip else "Stage A+B SW pre-clip"
    print(f"dungeon_walk walkthrough [{mode_tag}]: {len(world_tris)} world tris, {len(poses)} frames")
    for i, (px, pz, ang) in enumerate(poses):
        assert can_move(px, pz), f"walkthrough pose {i} ({px}, {pz}) collides with wall"
        res = render_golden_view(world_tris, px, pz, ang, near_clip=near_clip, z_near_hw=z_near_hw)
        png_path = out_path / f"frame_{i:02d}.png"
        frame.save_rgb_preview(res["idx"], DUNGEON_PALETTE, str(png_path))
        non_bg = int(np.count_nonzero(res["idx"] != 0))
        res["path"] = png_path
        res["non_bg_pixels"] = non_bg
        results.append(res)
        if save_gif:
            gif_frames.append(Image.open(png_path).convert("RGB"))
        print(
            f"  frame {i:02d}: pos=({px:.2f},{pz:.2f}) ang={math.degrees(ang):+5.1f}deg "
            f"in={res['ntri_in']:3d} emit={res['ntri_emitted']:3d} rej={res['ntri_rejected']:2d} "
            f"non_bg={non_bg:5d}/76800 -> {png_path}"
        )

    if save_gif and gif_frames:
        gif_path = out_path / "walkthrough.gif"
        gif_frames[0].save(
            gif_path, save_all=True, append_images=gif_frames[1:], duration=450, loop=0
        )
        print(f"  animated GIF -> {gif_path}")

    print(f"walkthrough complete: {len(results)} frames rendered, 0 errors")
    return results


def run_dry_run(near_clip: bool = False, z_near_hw: int = Z_NEAR_HW_Q88) -> dict:
    """Verify full UART CSR/PSRAM upload sequence with `DryRunCrac` for 3 camera steps."""
    import crac_slides

    world_tris = build_dungeon_world()
    dev = crac_slides.DryRunCrac()
    steps = WALKTHROUGH_POSES[:3]
    tri_counts = []
    for i, (px, pz, ang) in enumerate(steps):
        assert can_move(px, pz), f"dry-run pose {i} collides with wall"
        model, ntri = build_camera_model(world_tris, px, pz, ang, near_clip=near_clip, z_near_hw=z_near_hw)
        upload_view_uart(
            dev, model, ntri, near_clip=near_clip, z_near_hw=z_near_hw, init_palette=(i == 0)
        )
        tri_counts.append(ntri)

    print(
        f"dungeon_walk dry-run OK ({'near_clip' if near_clip else 'stage-ab'}): "
        f"{len(steps)} steps, tris={tri_counts}, "
        f"{dev.total_bytes} B uploaded, {len(dev.ops)} CSR/mem ops"
    )
    return {
        "steps": len(steps),
        "tri_counts": tri_counts,
        "total_bytes": dev.total_bytes,
        "ops": dev.ops,
        "regs": dict(dev.regs),
    }


def _read_key() -> str:
    """Read one keypress (including ANSI arrow-key escape sequences) from raw tty."""
    import termios
    import tty

    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    try:
        tty.setraw(fd)
        ch = sys.stdin.read(1)
        if ch == "\x1b":
            nxt = sys.stdin.read(2)
            return ch + nxt
        return ch
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)


def run_interactive_fpga(port: str, near_clip: bool = False, z_near_hw: int = Z_NEAR_HW_Q88) -> int:
    """Interactive WASD + arrow keys / 'q' live FPGA first-person dungeon walkthrough."""
    import crac_uart

    world_tris = build_dungeon_world()
    dev = crac_uart.Crac(port)
    px, pz, ang = 1.50, 1.50, 0.0
    step = 0.25
    turn = math.radians(15.0)

    print(
        f"CRAC Hardware Rasterized Dungeon on {port} "
        f"({'Stage C+ HW near_clip' if near_clip else 'Stage A+B SW pre-clip'})"
    )
    print("Controls: W/Up=forward, S/Down=back, A/Left=turn left, D/Right=turn right, q=quit")

    first = True
    while True:
        model, ntri = build_camera_model(world_tris, px, pz, ang, near_clip=near_clip, z_near_hw=z_near_hw)
        t0 = time.monotonic()
        upload_view_uart(
            dev, model, ntri, near_clip=near_clip, z_near_hw=z_near_hw, init_palette=first
        )
        dt_ms = (time.monotonic() - t0) * 1000.0
        first = False
        print(
            f"\rpos=({px:.2f},{pz:.2f}) ang={math.degrees(ang):+6.1f}deg "
            f"tris={ntri:3d} upload={dt_ms:5.1f}ms   ",
            end="",
            flush=True,
        )
        k = _read_key()
        if k in ("q", "Q", "\x03"):
            print("\nbye")
            return 0
        dx, dz = 0.0, 0.0
        if k in ("w", "W", "\x1b[A"):
            dx, dz = step * math.cos(ang), step * math.sin(ang)
        elif k in ("s", "S", "\x1b[B"):
            dx, dz = -step * math.cos(ang), -step * math.sin(ang)
        elif k in ("a", "A", "\x1b[D"):
            ang += turn
        elif k in ("d", "D", "\x1b[C"):
            ang -= turn
        if dx != 0.0 or dz != 0.0:
            # Slide along axes independently so rubbing a wall feels smooth
            if can_move(px + dx, pz):
                px += dx
            if can_move(px, pz + dz):
                pz += dz


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--walkthrough", action="store_true", help="render 6-frame golden walkthrough")
    mode.add_argument("--dry-run", action="store_true", help="verify UART CSR/PSRAM sequence (3 steps)")
    mode.add_argument("-p", "--port", default="", help="live Basys 3 UART port (e.g. /dev/ttyUSB1)")
    ap.add_argument("--out-dir", default="slides/out/dungeon_walk", help="walkthrough output directory")
    ap.add_argument(
        "--near-clip",
        action="store_true",
        help="use CRAC Stage C+ hardware near-plane clipper (CSR_GEOM_CTRL[2]=1, z_near=0x0080)",
    )
    ap.add_argument("--z-near", type=lambda x: int(x, 0), default=Z_NEAR_HW_Q88, help="HW z_near Q8.8")
    ap.add_argument("--no-gif", action="store_true", help="skip writing walkthrough.gif")
    a = ap.parse_args(argv)

    if a.dry_run:
        run_dry_run(near_clip=a.near_clip, z_near_hw=a.z_near)
        return 0
    if a.port:
        return run_interactive_fpga(a.port, near_clip=a.near_clip, z_near_hw=a.z_near)
    # Default to --walkthrough when no mode flag is provided
    run_walkthrough(a.out_dir, near_clip=a.near_clip, z_near_hw=a.z_near, save_gif=not a.no_gif)
    return 0


if __name__ == "__main__":
    sys.exit(main())
