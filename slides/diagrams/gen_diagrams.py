#!/usr/bin/env python3
"""Generate crisp, high-contrast, CRAC-palette-aligned architecture & verification diagrams.

All diagrams use bold boxes, large labels, and exact default RGB222 colors so they stay
crystal-clear on both the 320x240 4bpp hardware framebuffer and the 1280x960 PDF.
"""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent

C_BG = (0, 0, 0)
C_DARK = (85, 85, 85)
C_MUTED = (170, 170, 170)
C_WHITE = (255, 255, 255)
C_RED = (255, 0, 0)
C_CRIMSON = (170, 0, 0)
C_GOLD = (255, 255, 0)
C_CREAM = (255, 255, 170)
C_NAVY = (0, 0, 85)
C_DBLUE = (0, 85, 170)
C_BLUE = (0, 170, 255)
C_CYAN = (85, 255, 255)


def font(size, bold=False):
    name = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
    for root in (Path("/usr/share/fonts/TTF"), Path("/usr/share/fonts/truetype/dejavu")):
        p = root / name
        if p.is_file():
            return ImageFont.truetype(str(p), size)
    return ImageFont.load_default()


def box(d, xy, title, sub="", fill=C_NAVY, outline=C_BLUE, title_col=C_WHITE, sub_col=C_CREAM, sc=4):
    x0, y0, x1, y1 = [v * sc for v in xy]
    d.rectangle((x0, y0, x1, y1), fill=fill, outline=outline, width=max(1, sc))
    ft = font(int(9.5 * sc), bold=True)
    fs = font(int(7.5 * sc), bold=False)
    tw = d.textlength(title, font=ft)
    cx = (x0 + x1) / 2
    if sub:
        d.text((cx - tw / 2, y0 + 5 * sc), title, font=ft, fill=title_col)
        sw = d.textlength(sub, font=fs)
        d.text((cx - sw / 2, y0 + 18 * sc), sub, font=fs, fill=sub_col)
    else:
        d.text((cx - tw / 2, (y0 + y1) / 2 - 5 * sc), title, font=ft, fill=title_col)


def arrow(d, p0, p1, col=C_GOLD, sc=4):
    x0, y0 = p0[0] * sc, p0[1] * sc
    x1, y1 = p1[0] * sc, p1[1] * sc
    d.line((x0, y0, x1, y1), fill=col, width=max(2, sc))
    # Simple arrowhead
    dx, dy = x1 - x0, y1 - y0
    L = max(1.0, (dx * dx + dy * dy) ** 0.5)
    ux, uy = dx / L, dy / L
    sz = 5 * sc
    p_l = (x1 - ux * sz - uy * sz * 0.5, y1 - uy * sz + ux * sz * 0.5)
    p_r = (x1 - ux * sz + uy * sz * 0.5, y1 - uy * sz - ux * sz * 0.5)
    d.polygon([(x1, y1), p_l, p_r], fill=col)


def make_arch_pipeline(sc=4):
    im = Image.new("RGB", (300 * sc, 180 * sc), C_BG)
    d = ImageDraw.Draw(im)
    # Row 1: Host / Boot / Geometry
    box(d, (4, 8, 84, 46), "SPI / UART", "CSR + PORT3", fill=C_CRIMSON, outline=C_RED, sc=sc)
    box(d, (104, 8, 194, 46), "boot_fsm", "Flash -> PSRAM", fill=C_NAVY, outline=C_BLUE, sc=sc)
    box(d, (214, 8, 296, 46), "obj_walker", "16-obj table", fill=C_NAVY, outline=C_BLUE, sc=sc)
    arrow(d, (84, 27), (104, 27), C_GOLD, sc)
    arrow(d, (194, 27), (214, 27), C_GOLD, sc)

    # Row 2: Geometry -> FIFO -> Raster -> Shader
    box(d, (4, 68, 92, 108), "geom_engine", "Q8.8 + NearClip", fill=C_DBLUE, outline=C_CYAN, sc=sc)
    box(d, (110, 68, 198, 108), "raster_top", "Edge + Z + UV", fill=C_DBLUE, outline=C_CYAN, sc=sc)
    box(d, (216, 68, 296, 108), "shader_core", "32-inst + tex", fill=C_DBLUE, outline=C_CYAN, sc=sc)
    arrow(d, (255, 46), (255, 58), C_GOLD, sc)
    d.line((48 * sc, 58 * sc, 255 * sc, 58 * sc), fill=C_GOLD, width=sc)
    arrow(d, (48, 58), (48, 68), C_GOLD, sc)
    arrow(d, (92, 88), (110, 88), C_GOLD, sc)
    arrow(d, (198, 88), (216, 88), C_GOLD, sc)

    # Row 3: Memory & Scanout + Stage D-F Expansion
    box(d, (4, 130, 142, 172), "psram_ctrl (5-Port)", "P0 VGA > P1..P4 RR", fill=C_NAVY, outline=C_GOLD, title_col=C_GOLD, sc=sc)
    box(d, (162, 130, 296, 172), "display_top + VGA", "64x8 CDC -> 640x480", fill=C_CRIMSON, outline=C_RED, sc=sc)
    arrow(d, (154, 108), (100, 130), C_CYAN, sc)
    arrow(d, (256, 108), (125, 130), C_CYAN, sc)
    arrow(d, (142, 151), (162, 151), C_GOLD, sc)
    im.save(HERE / "arch_pipeline.png")


def make_mem_display(sc=4):
    im = Image.new("RGB", (300 * sc, 180 * sc), C_BG)
    d = ImageDraw.Draw(im)
    # Left: PSRAM A & B address map
    box(d, (4, 6, 146, 36), "W25Q128 Flash (CS0)", "0x000000: Boot v1/v2", fill=C_CRIMSON, outline=C_RED, sc=sc)
    box(d, (4, 42, 146, 74), "RAM A: FB0 / FB1", "0x1000000 / 0x1010000", fill=C_NAVY, outline=C_BLUE, sc=sc)
    box(d, (4, 80, 146, 112), "RAM A: Z8 + Models", "0x1020000 / 0x1040000", fill=C_NAVY, outline=C_BLUE, sc=sc)
    box(d, (4, 118, 146, 146), "RAM A: Slide Pool", "0x1100000 (96x64KiB)", fill=C_DBLUE, outline=C_GOLD, title_col=C_GOLD, sc=sc)
    box(d, (4, 152, 146, 176), "RAM B: 4bpp Textures", "0x1800000 (256x32KiB)", fill=C_NAVY, outline=C_CYAN, sc=sc)

    # Right: Priority & CDC path
    box(d, (166, 10, 296, 56), "5-Port Arbiter", "P0 Scanout = STRICT #1", fill=C_DBLUE, outline=C_GOLD, title_col=C_GOLD, sc=sc)
    box(d, (166, 72, 296, 116), "64x8 async_fifo", "50 MHz -> 25.157 MHz", fill=C_NAVY, outline=C_CYAN, sc=sc)
    box(d, (166, 132, 296, 174), "pix_out + Palette", "2x -> 640x480@60Hz", fill=C_CRIMSON, outline=C_RED, sc=sc)
    arrow(d, (146, 58), (166, 33), C_GOLD, sc)
    arrow(d, (231, 56), (231, 72), C_GOLD, sc)
    arrow(d, (231, 116), (231, 132), C_GOLD, sc)
    im.save(HERE / "mem_display.png")


def make_verif_flow(sc=4):
    im = Image.new("RGB", (300 * sc, 180 * sc), C_BG)
    d = ImageDraw.Draw(im)
    box(d, (6, 10, 140, 52), "Python Golden Model", "Bit-exact Q8.8 + Raster", fill=C_DBLUE, outline=C_CYAN, sc=sc)
    box(d, (160, 10, 294, 52), "SystemVerilog RTL", "Icarus + Verilator + GL", fill=C_NAVY, outline=C_BLUE, sc=sc)
    box(d, (54, 72, 246, 112), "Bit-Exact Comparator", "426 fast | 10/10 scenes | 27 vsim", fill=C_CRIMSON, outline=C_GOLD, title_col=C_GOLD, sc=sc)
    box(d, (6, 132, 144, 174), "Yosys Formal Equiv", "10,472/10,472 (0 diff)", fill=C_NAVY, outline=C_CYAN, sc=sc)
    box(d, (156, 132, 294, 174), "APS6404L + Real Croc", "Timing model | 7/7 OBI", fill=C_NAVY, outline=C_BLUE, sc=sc)
    arrow(d, (73, 52), (110, 72), C_GOLD, sc)
    arrow(d, (227, 52), (190, 72), C_GOLD, sc)
    arrow(d, (110, 112), (75, 132), C_CYAN, sc)
    arrow(d, (190, 112), (225, 132), C_CYAN, sc)
    im.save(HERE / "verif_flow.png")


def make_opt_compare(sc=4):
    im = Image.new("RGB", (300 * sc, 180 * sc), C_BG)
    d = ImageDraw.Draw(im)
    ft = font(int(10 * sc), bold=True)
    fs = font(int(8 * sc), bold=False)
    d.text((8 * sc, 6 * sc), "Measured Sim Improvements [sim]", font=ft, fill=C_GOLD)

    items = [
        ("Tex Cache (4x4 tile)", "Stall: 3.76M -> 2.15M clks", 1.0, 2.15 / 3.76, "1.18x raster"),
        ("Compute 2T MT", "Load stall: 74.5% -> 0.4%", 0.745, 0.04, "1.31x Life"),
        ("Dual PSRAM Bus2", "Concurrent bandwidth", 0.50, 0.995, "1.99x BW"),
    ]
    y = 28
    for title, desc, b0, b1, badge in items:
        d.text((8 * sc, y * sc), title, font=font(int(9 * sc), bold=True), fill=C_WHITE)
        d.text((140 * sc, y * sc), badge, font=font(int(9 * sc), bold=True), fill=C_CYAN)
        d.text((8 * sc, (y + 12) * sc), desc, font=fs, fill=C_MUTED)
        # Before bar (red) & After bar (blue/gold)
        d.rectangle((8 * sc, (y + 24) * sc, int((8 + 180 * b0) * sc), (y + 32) * sc), fill=C_CRIMSON)
        d.text((int((12 + 180 * b0) * sc), (y + 23) * sc), "Before", font=fs, fill=C_RED)
        d.rectangle((8 * sc, (y + 35) * sc, int((8 + 180 * b1) * sc), (y + 43) * sc), fill=C_BLUE)
        d.text((int((12 + 180 * b1) * sc), (y + 34) * sc), "After", font=fs, fill=C_CYAN)
        y += 50
    im.save(HERE / "opt_compare.png")


def main():
    make_arch_pipeline()
    make_mem_display()
    make_verif_flow()
    make_opt_compare()
    print("generated 4 diagrams in", HERE)


if __name__ == "__main__":
    main()
