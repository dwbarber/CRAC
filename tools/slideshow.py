#!/usr/bin/env python3
"""slideshow.py: show a PDF (or a folder of PNG/JPG pages) on the CRAC display.

Each page is fitted into 320x240, reduced to 16 colors at the chip's color depth (RGB444, or RGB222 with
--rgb222) and packed as a 4 bpp framebuffer, exactly what scanout shows. The slides are preloaded into
PSRAM; showing one stops the raster and points FB0_BASE/FB1_BASE at it, with its own 16-entry palette.

  slideshow.py talk.pdf --preview               window with the slides as CRAC shows them (Left/Right, q)
  slideshow.py talk.pdf --out build/slides       write the 640x480 VGA previews as PNGs
  slideshow.py talk.pdf -p /dev/ttyUSB1          play on the Basys 3 over the UART bridge (Windows: -p COM3)
  slideshow.py pages/ -p COM3 --no-preload       reuse slides already in PSRAM (board not power-cycled)

Board keys: Right/Space/n = next, Left/p = previous, Home/End, g = go to slide, b = blank, q = quit
(restores the framebuffer bases; reload a model afterwards). PDF pages need poppler's `pdftoppm`.
"""
from __future__ import annotations

import argparse
import shutil
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
from PIL import Image

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "model"))
sys.path.insert(0, str(REPO / "tools"))
from cracmodel import display, frame                     # noqa: E402

W, H = frame.W, frame.H
RAMA = 0x1000000
SLIDE_BASE, SLIDE_STRIDE = RAMA + 0x200000, 0x10000      # 61,440 B per 320x240 4 bpp frame, 64 KiB apart
FB0_DEFAULT, FB1_DEFAULT = RAMA + 0x00000, RAMA + 0x10000
MAX_SLIDES = 96                                          # 6 MiB of RAM A above SLIDE_BASE
CTRL_STOP, CTRL_FLUSH = 0x00FF_0034, 0x00FF_0036         # run=0, scanout on (FLUSH: + scene_owner)
ST_RASTER_BUSY, ST_GEOM_BUSY = 1 << 1, 1 << 8
IMG_EXT = {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp"}


# ------------------------------------------------------------------------------------------- pages
def load_pages(src: Path, dpi: int = 100) -> list[Image.Image]:
    """PDF -> one RGB image per page (pdftoppm), or every image in a folder (sorted by name)."""
    if src.is_dir():
        files = sorted(p for p in src.iterdir() if p.suffix.lower() in IMG_EXT)
        if not files:
            raise SystemExit(f"{src}: no images")
        return [Image.open(p).convert("RGB") for p in files]
    if src.suffix.lower() in IMG_EXT:
        return [Image.open(src).convert("RGB")]
    if src.suffix.lower() != ".pdf":
        raise SystemExit(f"{src}: expected a .pdf, an image or a folder of images")
    if not shutil.which("pdftoppm"):
        raise SystemExit("pdftoppm not found: install poppler-utils, or export the pages as PNGs into a folder")
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["pdftoppm", "-r", str(dpi), "-png", str(src), f"{tmp}/p"], check=True)
        files = sorted(Path(tmp).glob("p*.png"), key=lambda p: int(p.stem.split("-")[-1]))
        return [Image.open(p).convert("RGB") for p in files]


def fit(img: Image.Image, bg=(0, 0, 0)) -> Image.Image:
    """Scale to fit 320x240 keeping the aspect ratio, centered on a background of color bg."""
    s = min(W / img.width, H / img.height)
    w, h = max(1, round(img.width * s)), max(1, round(img.height * s))
    out = Image.new("RGB", (W, H), bg)
    out.paste(img.resize((w, h), Image.LANCZOS), ((W - w) // 2, (H - h) // 2))
    return out


def quantize(img: Image.Image, bits: int = 4, dither: bool = False) -> tuple[np.ndarray, list[int]]:
    """320x240 RGB -> ((240,320) uint8 indices 0..15, 16 palette entries as RGB444 codes).

    bits = 4 (RGB444) or 2 (RGB222: the low two bits of every channel are 0, as on the 6-bit chip)."""
    a = np.asarray(img.convert("RGB"), dtype=np.uint16)
    lv = (1 << bits) - 1
    q = (a * lv + 127) // 255                                       # channel levels 0..lv
    snapped = Image.fromarray((q * 255 // lv).astype(np.uint8), "RGB")
    pimg = snapped.quantize(colors=16, method=Image.Quantize.MEDIANCUT,
                            dither=Image.Dither.FLOYDSTEINBERG if dither else Image.Dither.NONE)
    idx = np.asarray(pimg, dtype=np.uint8).copy()
    rgb = (pimg.getpalette() or [])[:48]
    rgb += [0] * (48 - len(rgb))
    pal = []
    for k in range(16):
        r, g, b = (((c * lv + 127) // 255) << (4 - bits) for c in rgb[3 * k:3 * k + 3])
        pal.append((r << 8) | (g << 4) | b)
    return idx, pal


def vga_preview(idx: np.ndarray, pal12: list[int]) -> Image.Image:
    """What the monitor shows: the golden display model, 640x480 RGB."""
    return Image.fromarray(display.vga_rgb888(idx, pal=pal12, rgb_bits=12), "RGB")


def pal_regs(pal12: list[int]) -> list[tuple[int, int]]:
    """RGB444 codes -> (PALETTE hi RGB222, PALETTE_LO low bits) register pairs, as crac_uart.write_palette_12."""
    out = []
    for c in pal12:
        r, g, b = (c >> 8) & 0xF, (c >> 4) & 0xF, c & 0xF
        out.append((((r >> 2) << 4) | ((g >> 2) << 2) | (b >> 2), ((r & 3) << 4) | ((g & 3) << 2) | (b & 3)))
    return out


class Slide:
    def __init__(self, img: Image.Image, bits: int, dither: bool):
        self.idx, self.pal = quantize(fit(img), bits, dither)
        self.fb = frame.pack_fb(self.idx)


# ------------------------------------------------------------------------------------------- board
class Board:
    """CSR access through crac_uart.Crac, plus a pipelined burst of writes."""

    def __init__(self, crac):
        import crac_uart
        self.c, self.R = crac, crac_uart.REGS

    def burst(self, pairs):
        out = b"".join(b"W" + struct.pack("<HI", self.R[a] if isinstance(a, str) else a, v & 0xFFFFFFFF)
                       for a, v in pairs)
        self.c.s.write(out)
        if self.c.s.read(len(pairs)) != b"K" * len(pairs):
            raise IOError("CSR burst: missing acks")

    def wait(self, mask, secs):
        t = time.time()
        while self.c.rd("STATUS") & mask:
            if time.time() - t > secs:
                raise TimeoutError(f"STATUS & {mask:#x} did not clear")
            time.sleep(0.002)

    def quiesce(self):
        """Stop geometry/walker and the raster so nothing writes into PSRAM while slides are up."""
        c = self.c
        c.write_mem(RAMA + 0x80000, struct.pack("<IIII", 0, 0, 0, 0x3000_0001))   # empty, looping feed
        c.wr("FEED_BASE", RAMA + 0x80000)
        c.wr("FEED_CFG", 0)
        ctrl = c.rd("CTRL")
        if (ctrl & (1 << 10)) or (c.rd("STATUS") & ST_GEOM_BUSY):
            c.wr("CTRL", (ctrl & ~(1 << 10)) | 1)          # geometry off, run on until its frame drains
            self.wait(ST_GEOM_BUSY, 4.0)
        c.wr("OBJ_CTRL", 0x0000_0001)                     # walker and object block off
        c.wr("CTRL", CTRL_STOP)
        t = time.time()
        while (c.rd("STATUS") & ST_RASTER_BUSY) and time.time() - t < 0.5:
            time.sleep(0.005)
        if c.rd("STATUS") & ST_RASTER_BUSY:               # raster parked on a header: hand it an END_FRAME
            c.wr("CTRL", CTRL_FLUSH)
            c.wr("RASTER_PUSH", 0x2000_0000)
            self.wait(ST_RASTER_BUSY, 2.0)
            c.wr("CTRL", CTRL_STOP)

    def preload(self, slides):
        for i, s in enumerate(slides):
            t = time.time()
            self.c.write_mem(SLIDE_BASE + i * SLIDE_STRIDE, s.fb)
            print(f"\r  preloaded slide {i + 1}/{len(slides)} ({time.time() - t:.1f} s)  ", end="", flush=True)
        print()

    def show(self, i, slide):
        addr = SLIDE_BASE + i * SLIDE_STRIDE
        regs = pal_regs(slide.pal)
        pairs = [(self.R["PALETTE0"] + 4 * k, hi) for k, (hi, _) in enumerate(regs)]
        pairs += [(self.R["PALETTE_LO0"] + 4 * k, lo) for k, (_, lo) in enumerate(regs)]
        pairs += [("FB0_BASE", addr), ("FB1_BASE", addr)]
        v0, t = self.c.rd("VSYNC_COUNT"), time.time()
        while self.c.rd("VSYNC_COUNT") == v0 and time.time() - t < 0.05:   # change it right after a vsync
            pass
        self.burst(pairs)

    def blank(self):
        self.burst([(self.R["PALETTE0"] + 4 * k, 0) for k in range(16)]
                   + [(self.R["PALETTE_LO0"] + 4 * k, 0) for k in range(16)])

    def restore(self):
        self.burst([("FB0_BASE", FB0_DEFAULT), ("FB1_BASE", FB1_DEFAULT)])


def slide_plan(n: int, start: int = 0):
    """Key -> new index, for the board loop (kept separate so it can be tested)."""
    def step(cur, key):
        if key in ("right", " ", "n", "\r", "pagedown"):
            return min(cur + 1, n - 1)
        if key in ("left", "p", "pageup"):
            return max(cur - 1, 0)
        if key == "home":
            return 0
        if key == "end":
            return n - 1
        return cur
    return step


def read_key():
    """One key from the terminal: arrows/Home/End/PgUp/PgDn decoded, else the character."""
    if sys.platform == "win32":
        import msvcrt
        ch = msvcrt.getwch()
        if ch in ("\x00", "\xe0"):
            return {"K": "left", "M": "right", "G": "home", "O": "end", "I": "pageup", "Q": "pagedown"}.get(
                msvcrt.getwch(), "")
        return ch
    import termios, tty
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    try:
        tty.setraw(fd)
        ch = sys.stdin.read(1)
        if ch == "\x1b":
            seq = sys.stdin.read(2)
            if seq in ("[5", "[6"):
                sys.stdin.read(1)
            return {"[C": "right", "[D": "left", "[H": "home", "[F": "end", "[5": "pageup", "[6": "pagedown"}.get(seq, "")
        return "q" if ch == "\x03" else ch
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)


def play(board: Board, slides, preload=True):
    board.quiesce()
    if preload:
        board.preload(slides)
    n, cur, step = len(slides), 0, slide_plan(len(slides))
    board.show(cur, slides[cur])
    print("Right/Space next, Left previous, Home/End, g goto, b blank, q quit")
    try:
        while True:
            print(f"\r  slide {cur + 1}/{n}   ", end="", flush=True)
            key = read_key()
            if key in ("q", "\x1b"):
                break
            if key == "b":
                board.blank(); continue
            if key == "g":
                try:
                    cur = min(max(int(input("\n  go to slide: ")) - 1, 0), n - 1)
                except ValueError:
                    pass
            else:
                cur = step(cur, key)
            board.show(cur, slides[cur])
    finally:
        board.restore()
        print("\n  framebuffer bases restored (raster stopped; reload a model to render again)")


# ------------------------------------------------------------------------------------------- preview
def preview_window(slides):
    import tkinter as tk
    from PIL import ImageTk
    root = tk.Tk()
    root.title("CRAC slides")
    label = tk.Label(root, bg="black")
    label.pack()
    state = {"i": 0}
    imgs = [ImageTk.PhotoImage(vga_preview(s.idx, s.pal)) for s in slides]

    def show():
        label.configure(image=imgs[state["i"]])
        root.title(f"CRAC slides {state['i'] + 1}/{len(slides)} (640x480 as on the VGA output)")

    def key(e):
        k = e.keysym.lower()
        if k in ("q", "escape"):
            root.destroy(); return
        state["i"] = slide_plan(len(slides))(state["i"], {"next": "pagedown", "prior": "pageup",
                                                           "space": " ", "return": "\r"}.get(k, k))
        show()
    root.bind("<Key>", key)
    show()
    root.mainloop()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("src", type=Path, help="PDF, image, or folder of images (one slide each)")
    ap.add_argument("-p", "--port", help="serial port of the Basys 3 UART bridge")
    ap.add_argument("--preview", action="store_true", help="open a preview window")
    ap.add_argument("--out", type=Path, help="write 640x480 VGA preview PNGs here")
    ap.add_argument("--rgb222", action="store_true", help="6-bit color bitstream/ASIC (default: RGB444)")
    ap.add_argument("--dither", action="store_true", help="Floyd-Steinberg dither (photos)")
    ap.add_argument("--dpi", type=int, default=100, help="PDF render resolution before scaling")
    ap.add_argument("--no-preload", action="store_true", help="slides are already in PSRAM")
    a = ap.parse_args(argv)

    pages = load_pages(a.src, a.dpi)
    if len(pages) > MAX_SLIDES:
        raise SystemExit(f"{len(pages)} slides; at most {MAX_SLIDES} fit in PSRAM")
    slides = [Slide(p, 2 if a.rgb222 else 4, a.dither) for p in pages]
    print(f"{len(slides)} slides from {a.src}")
    if a.out:
        a.out.mkdir(parents=True, exist_ok=True)
        for i, s in enumerate(slides):
            vga_preview(s.idx, s.pal).save(a.out / f"slide_{i + 1:02d}.png")
        print(f"previews -> {a.out}")
    if a.preview:
        preview_window(slides)
    if a.port:
        import crac_uart
        play(Board(crac_uart.Crac(a.port)), slides, preload=not a.no_preload)
    if not (a.out or a.preview or a.port):
        print("nothing to do: give --preview, --out DIR or -p PORT")


if __name__ == "__main__":
    main()
