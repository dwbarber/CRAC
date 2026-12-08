#!/usr/bin/env python3
"""Phase 5C: Optional CPU DDA raycaster comparison streaming to CRAC VGA via PORT3.

Reuses `MAP`, `cast`, `rayview`, and `RAMPS` from `slides/showcase/generate.py` to
render a 320x240 4bpp indexed CRAC framebuffer with:
  - First-person host-CPU DDA view (adjustable `--fov`)
  - Top-down 10x10 minimap with visible cast rays and player marker
  - Explicit on-screen banner: "CPU DDA (HOST) -> CRAC VGA"

Examples:
  python3 slides/showcase/raycast_cpu.py --out slides/out/raycast_cpu/preview.png
  python3 slides/showcase/raycast_cpu.py --fov 80 --out slides/out/raycast_cpu/fov80.png
  python3 slides/showcase/raycast_cpu.py --dry-run
  python3 slides/showcase/raycast_cpu.py --port /dev/ttyUSB1
"""
from __future__ import annotations

import argparse
import math
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
SLIDES_DIR = HERE.parent
REPO = SLIDES_DIR.parent
for _p in (str(HERE), str(SLIDES_DIR), str(REPO / "model"), str(REPO / "tools")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import crac_slides  # noqa: E402
import generate as showcase_gen  # noqa: E402

MAP = showcase_gen.MAP
RAMPS = showcase_gen.RAMPS
cast = showcase_gen.cast
rayview = showcase_gen.rayview

W, H = crac_slides.W, crac_slides.H
BANNER_TEXT = "CPU DDA (HOST) -> CRAC VGA"
DEFAULT_FOV_DEG = round(math.degrees(2.0 * math.atan(0.66)), 2)  # matches generate.rayview (.66)
PALETTE_6BIT = [crac_slides.rgb_to_code6(rgb) for rgb in RAMPS]
_FLAT_PALETTE = [c for p in RAMPS for c in p] + [0] * (768 - 3 * len(RAMPS))


def can_move(px: float, pz: float, radius: float = 0.22, grid: tuple[str, ...] = MAP) -> bool:
    """Circle-vs-grid wall collision test against `MAP`."""
    gh = len(grid)
    gw = len(grid[0])
    if px - radius < 0.0 or px + radius >= gw or pz - radius < 0.0 or pz + radius >= gh:
        return False
    x0 = max(0, int(math.floor(px - radius)))
    x1 = min(gw - 1, int(math.floor(px + radius)))
    z0 = max(0, int(math.floor(pz - radius)))
    z1 = min(gh - 1, int(math.floor(pz + radius)))
    r2 = radius * radius
    for gz in range(z0, z1 + 1):
        for gx in range(x0, x1 + 1):
            if grid[gz][gx] != "0":
                cx = min(max(px, float(gx)), float(gx + 1))
                cz = min(max(pz, float(gz)), float(gz + 1))
                if (px - cx) ** 2 + (pz - cz) ** 2 < r2:
                    return False
    return True


def _dda_view(px: float, pz: float, angle: float, w: int, h: int, fov_deg: float):
    """Render first-person DDA view using `generate.rayview` (at default FOV) or `generate.cast`."""
    plane = math.tan(math.radians(fov_deg) / 2.0)
    if abs(plane - 0.66) < 1e-3:
        return rayview(angle=angle, w=w, h=h, px=px, pz=pz)
    im = Image.new("P", (w, h), 1)
    im.putpalette(_FLAT_PALETTE)
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, w - 1, h // 2 - 1), fill=0)
    d.rectangle((0, h // 2, w - 1, h - 1), fill=1)
    hits = []
    ca, sa = math.cos(angle), math.sin(angle)
    for x in range(w):
        s = (2.0 * (x + 0.5) / w - 1.0) * plane
        dx = ca - s * sa
        dz = sa + s * ca
        dist, side, _ = cast(px, pz, dx, dz)
        hh = min(h * 8, int(h / max(dist, 0.001)))
        shade = 2 if dist < 2.4 else (1 if dist < 5.0 else 0)
        col = (8 if side else 12) + shade
        d.line((x, max(0, (h - hh) // 2), x, min(h - 1, (h + hh) // 2)), fill=col)
        hits.append((px + dist * dx, pz + dist * dz))
    return im, hits


def render_frame(
    px: float = 1.5,
    pz: float = 1.5,
    angle: float = 0.31,
    fov_deg: float = DEFAULT_FOV_DEG,
) -> tuple[Image.Image, np.ndarray]:
    """Render a full 320x240 4bpp indexed frame (PIL 'P' image + (240,320) uint8 index array)."""
    im = Image.new("P", (W, H), 0)
    im.putpalette(_FLAT_PALETTE)
    d = ImageDraw.Draw(im)

    # Top header banner explicitly labeling host CPU DDA
    d.rectangle((0, 0, W - 1, 17), fill=12)
    d.line((0, 18, W - 1, 18), fill=6)
    d.text((6, 4), BANNER_TEXT, font=showcase_gen.font(10), fill=3)
    d.text((254, 4), f"FOV {fov_deg:4.0f}", font=showcase_gen.font(10), fill=10)

    # Right pane: 210x212 first-person DDA view
    vx, vy, vw, vh = 106, 22, 210, 212
    view, hits = _dda_view(px, pz, angle, w=vw, h=vh, fov_deg=fov_deg)
    im.paste(view, (vx, vy))
    d.rectangle((vx - 1, vy - 1, vx + vw, vy + vh), outline=2)

    # Left pane: top-down 10x10 minimap with visible cast rays + player dot
    d.text((6, 23), "MAP / RAYS", font=showcase_gen.font(10), fill=3)
    k = 9
    ox, oz = 6, 39
    d.rectangle((ox - 1, oz - 1, ox + 10 * k, oz + 10 * k), outline=1)
    for z, row in enumerate(MAP):
        for x, v in enumerate(row):
            if v == "1":
                d.rectangle((ox + x * k, oz + z * k, ox + (x + 1) * k - 1, oz + (z + 1) * k - 1), fill=2)
    step_ray = max(1, len(hits) // 10)
    for hx, hz in hits[::step_ray]:
        d.line((ox + px * k, oz + pz * k, ox + hx * k, oz + hz * k), fill=10, width=1)
    d.ellipse((ox + px * k - 2, oz + pz * k - 2, ox + px * k + 2, oz + pz * k + 2), fill=6)

    # Info block under minimap
    f_sm = showcase_gen.font(9)
    d.text((6, 138), "1 ray / column", font=f_sm, fill=3)
    d.text((6, 152), "Host CPU only", font=f_sm, fill=11)
    d.text((6, 166), "PORT3 -> FB0", font=f_sm, fill=14)
    d.text((6, 184), f"pos ({px:.1f},{pz:.1f})", font=f_sm, fill=2)
    d.text((6, 198), f"ang {math.degrees(angle):+5.0f}d", font=f_sm, fill=2)
    d.text((6, 218), "WASD/Arr  q", font=f_sm, fill=1)

    idx = np.asarray(im, dtype=np.uint8)
    assert idx.shape == (H, W) and int(idx.max()) <= 15
    return im, idx


def upload_fb_port3(dev, idx: np.ndarray, init_palette: bool = True) -> int:
    """Upload 320x240 4bpp frame to CRAC FB0 via UART PORT3 (`Crac` or `DryRunCrac`)."""
    fb_bytes = crac_slides.pack_fb_4bpp(idx)
    if init_palette:
        dev.wr("CTRL", crac_slides.CTRL_STATIC)
        dev.write_palette(PALETTE_6BIT)
        dev.wr("FB0_BASE", crac_slides.FB0_DEFAULT)
        dev.wr("FB1_BASE", crac_slides.FB0_DEFAULT)
    dev.write_mem(crac_slides.FB0_DEFAULT, fb_bytes)
    return len(fb_bytes)


def run_dry_run(fov_deg: float = DEFAULT_FOV_DEG) -> dict:
    """Verify PORT3 framebuffer upload sequence via `crac_slides.DryRunCrac` + `pack_fb_4bpp`."""
    dev = crac_slides.DryRunCrac()
    _, idx = render_frame(px=1.5, pz=1.5, angle=0.31, fov_deg=fov_deg)
    nbytes = upload_fb_port3(dev, idx, init_palette=True)
    print(
        f"raycast_cpu dry-run OK: {W}x{H} 4bpp (max_idx={int(idx.max())}), "
        f"uploaded {nbytes} B to FB0 ({crac_slides.FB0_DEFAULT:#x}), {len(dev.ops)} ops"
    )
    return {"bytes": nbytes, "max_idx": int(idx.max()), "ops": dev.ops, "regs": dict(dev.regs)}


def _read_key() -> str:
    import termios
    import tty

    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    try:
        tty.setraw(fd)
        ch = sys.stdin.read(1)
        if ch == "\x1b":
            return ch + sys.stdin.read(2)
        return ch
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)


def run_interactive_fpga(port: str, fov_deg: float = DEFAULT_FOV_DEG) -> int:
    """Interactive WASD/arrow CPU DDA streaming over UART PORT3 to CRAC VGA."""
    import crac_uart

    dev = crac_uart.Crac(port)
    px, pz, ang = 1.5, 1.5, 0.31
    step = 0.25
    turn = math.radians(15.0)
    print(f"{BANNER_TEXT} on {port} (FOV={fov_deg:.1f}deg)")
    print("Controls: W/Up=fwd, S/Down=back, A/Left=turn left, D/Right=turn right, [/]=FOV, q=quit")

    first = True
    while True:
        t0 = time.monotonic()
        _, idx = render_frame(px=px, pz=pz, angle=ang, fov_deg=fov_deg)
        nbytes = upload_fb_port3(dev, idx, init_palette=first)
        dt_ms = (time.monotonic() - t0) * 1000.0
        first = False
        print(
            f"\rpos=({px:.2f},{pz:.2f}) ang={math.degrees(ang):+6.1f}deg "
            f"fov={fov_deg:4.0f} {nbytes}B {dt_ms:5.0f}ms   ",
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
            ang -= turn
        elif k in ("d", "D", "\x1b[C"):
            ang += turn
        elif k == "[":
            fov_deg = max(30.0, fov_deg - 5.0)
        elif k == "]":
            fov_deg = min(110.0, fov_deg + 5.0)
        if dx != 0.0 or dz != 0.0:
            if can_move(px + dx, pz):
                px += dx
            if can_move(px, pz + dz):
                pz += dz


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--out", default="", help="save 320x240 indexed PNG preview")
    ap.add_argument("--dry-run", action="store_true", help="verify PORT3 FB upload via DryRunCrac")
    ap.add_argument("-p", "--port", default="", help="live Basys 3 UART port (e.g. /dev/ttyUSB1)")
    ap.add_argument("--fov", type=float, default=DEFAULT_FOV_DEG, help="horizontal FOV in degrees")
    ap.add_argument("--px", type=float, default=1.5, help="starting grid X")
    ap.add_argument("--pz", type=float, default=1.5, help="starting grid Z")
    ap.add_argument("--angle", type=float, default=0.31, help="starting view angle (radians)")
    a = ap.parse_args(argv)

    if a.dry_run:
        run_dry_run(fov_deg=a.fov)
        return 0
    if a.port:
        return run_interactive_fpga(a.port, fov_deg=a.fov)

    im, idx = render_frame(px=a.px, pz=a.pz, angle=a.angle, fov_deg=a.fov)
    out = Path(a.out) if a.out else Path("slides/out/raycast_cpu/preview.png")
    out.parent.mkdir(parents=True, exist_ok=True)
    im.save(out)
    print(f"wrote {out} ({W}x{H} indexed 4bpp, max_idx={int(idx.max())}, fov={a.fov:.1f}deg)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
