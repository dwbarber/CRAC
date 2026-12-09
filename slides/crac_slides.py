#!/usr/bin/env python3
"""crac_slides.py: run the ECE574 class presentation on CRAC itself.

  python3 slides/crac_slides.py check   [DECK]            timing per presenter, TODOs, missing files
  python3 slides/crac_slides.py build   [DECK]            out/chip/*.png  (exactly what CRAC shows, 640x480 preview)
                                                          out/hires/*.png + out/CRAC_slides.pdf (the PDF for the repo)
  python3 slides/crac_slides.py present [DECK] -p PORT    preload static slides into PSRAM, then run the talk
  python3 slides/crac_slides.py present [DECK] --dry-run  rehearse the key flow without a board

Editing outside the script: build also writes out/edit/NN_id.png (320x240, indexed, the chip's exact
palette). Edit one in any paint program, save it somewhere like slides/edited/, and set
chip_image = "edited/NN_id.png" on that slide: build, the PDF and present then use your edited picture.
On slides with a live model keep the model's box empty (the hardware repaints it every frame).

How it works (no RTL change):
  * Static slides are drawn at 320x240 with the 16-entry palette, packed with cracmodel.frame.pack_fb and
    written into PSRAM A at 0x1200000 + n * 0x10000 (above the frozen map) through PORT3.
  * To show one, the raster is stopped and FB0_BASE / FB1_BASE both point at it. Scanout latches the base
    every frame, so the switch is instant and tear-free. Theme colors live in palette 0-7 on every slide,
    images get 8-15.
  * Demo slides restore FB0/FB1_BASE (automatically, just before CTRL.run goes back to 1) and use the
    existing crac_uart.py upload paths (upload_image / upload_scene_v2) for a live scene.

Presenter keys: right / space / PgDn / n = next, left / PgUp / p = back, 1-9 = the slide's actions,
  f = measure fps, b = black screen toggle, r = redo slide, g = jump to slide, t = restart timer, q = quit.
  Wireless clickers send PgDn/PgUp; keep this terminal focused.
"""
import argparse
import os
import struct
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

try:
    import tomllib
except ModuleNotFoundError:                     # Python < 3.11
    tomllib = None

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
sys.path.insert(0, str(REPO / "model"))
sys.path.insert(0, str(REPO / "tools"))

W, H = 320, 240
RAMA = 0x1000000
FB0_DEFAULT, FB1_DEFAULT = RAMA + 0x00000, RAMA + 0x10000
SLIDE_BASE, SLIDE_STRIDE = RAMA + 0x200000, 0x10000        # 61,440 B per 320x240 4 bpp frame
HIRES = 4                                                   # 1280x960 PDF pages

# Palette 0-7: theme (channel values 0/85/170/255, so exact in RGB222 and RGB444). 8-15: images.
THEME = {
    "bg": (0, 0, 0), "text": (255, 255, 255), "bar": (170, 0, 0), "accent": (255, 255, 85),
    "dim": (170, 170, 170), "c1": (85, 170, 255), "c2": (255, 85, 85), "grid": (85, 85, 85),
}
THEME_LIST = list(THEME.values())
BODY = (10, 33, 310, 224)

# 4-shade ramps (RGB222 levels 0..3, darkest first) for slides that carry a live 3D model.
RAMPS = {
    "grey": [(0, 0, 0), (1, 1, 1), (2, 2, 2), (3, 3, 3)], "red": [(1, 0, 0), (2, 0, 0), (3, 0, 0), (3, 1, 1)],
    "green": [(0, 1, 0), (0, 2, 0), (0, 3, 0), (1, 3, 1)], "blue": [(0, 0, 1), (0, 1, 2), (0, 2, 3), (1, 3, 3)],
    "gold": [(1, 1, 0), (2, 2, 0), (3, 3, 0), (3, 3, 2)], "cyan": [(0, 1, 1), (0, 2, 2), (0, 3, 3), (2, 3, 3)],
    "silver": [(1, 1, 1), (2, 2, 2), (2, 2, 2), (3, 3, 3)],
    "cream": [(1, 1, 0), (2, 2, 1), (3, 3, 2), (3, 3, 3)], "brown": [(1, 0, 0), (2, 1, 0), (3, 2, 1), (3, 2, 2)], "purple": [(1, 0, 1), (2, 0, 2), (3, 0, 3), (3, 1, 3)],
}
DEFAULT_RAMPS = ["grey", "red", "gold", "blue"]     # grey first: index 0 = black background, 3 = white text
TZ_MODEL, TZ_BACK = 3.6, 5.9                         # camera-space depth (units) of model centre and backdrop
DIST_UNITS = 1152 / 256                              # geom.DIST0

# Hybrid 8-shade RGB444 palette: slots 0..7 preserve theme colors; slots 8..15 hold an 8-step ocean blue ramp
SMOOTH8_PAL12 = [
    0x000, 0x556, 0xAAA, 0xFFF, 0x600, 0xA00, 0xEB3, 0xFF5,
    0x124, 0x246, 0x368, 0x58A, 0x7AC, 0x9CE, 0xBDF, 0xEFF,
]


def pal12_to_rgb(pal12):
    return [(((c >> 8) & 0xF) * 17, ((c >> 4) & 0xF) * 17, (c & 0xF) * 17) for c in pal12]


# ----------------------------------------------------------------------------------------------- deck
def load_deck(path: Path) -> dict:
    if tomllib is None:
        sys.exit("needs Python 3.11+ (tomllib)")
    with open(path, "rb") as f:
        deck = tomllib.load(f)
    deck.setdefault("deck", {})
    deck["_dir"] = path.parent
    slides = deck.get("slide", [])
    if not slides:
        sys.exit(f"{path}: no [[slide]] entries")
    for i, s in enumerate(slides):
        s.setdefault("kind", "demo" if "demo" in s else "static")
        if s.get("model3d") and s["kind"] in ("static", "title"):
            s["hybrid"] = True
        s.setdefault("id", f"s{i + 1:02d}")
        s.setdefault("title", "")
        s.setdefault("bullets", [])
        s.setdefault("secs", 60)
        s.setdefault("presenter", "")
        s.setdefault("notes", "")
        s.setdefault("keys", {})
    return deck


def asset(deck, rel):
    p = Path(rel)
    return p if p.is_absolute() else deck["_dir"] / p


# ----------------------------------------------------------------------------------------------- fonts
FONT_NAMES = {
    False: ["DejaVuSans.ttf", "LiberationSans-Regular.ttf", "Arial.ttf", "arial.ttf", "Helvetica.ttc"],
    True: ["DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf", "Arial Bold.ttf", "arialbd.ttf", "Helvetica.ttc"],
}
FONT_DIRS = ["/usr/share/fonts", "/usr/local/share/fonts", "~/.local/share/fonts", "~/.fonts",
             "C:/Windows/Fonts", "/Library/Fonts", "/System/Library/Fonts", "/System/Library/Fonts/Supplemental"]


def find_fonts(deck) -> dict:
    cfg = deck["deck"]
    found = {}
    for bold in (False, True):
        want = cfg.get("font_bold" if bold else "font")
        if want:
            found[bold] = str(asset(deck, want))
            continue
        index = {}
        for d in FONT_DIRS:
            d = Path(os.path.expanduser(d))
            if d.is_dir():
                for root, _, files in os.walk(d):
                    for f in files:
                        index.setdefault(f.lower(), os.path.join(root, f))
        for name in FONT_NAMES[bold]:
            if name.lower() in index:
                found[bold] = index[name.lower()]
                break
        else:
            sys.exit("no TTF font found: set font / font_bold in [deck] to a .ttf path")
    return found


# ----------------------------------------------------------------------------------------------- painter
class Painter:
    """Draws in 320x240 design units. scale=1, aa=False -> exact palette pixels for CRAC."""

    def __init__(self, fonts, scale=1, aa=False):
        self.s, self.aa, self.fonts, self._fc = scale, aa, fonts, {}
        self.im = Image.new("RGB", (W * scale, H * scale), THEME["bg"])
        self.d = ImageDraw.Draw(self.im)
        self.d.fontmode = "L" if aa else "1"
        self.img_colors = []

    def font(self, size, bold=False):
        k = (size, bold)
        if k not in self._fc:
            self._fc[k] = ImageFont.truetype(self.fonts[bold], int(round(size * self.s)))
        return self._fc[k]

    def width(self, txt, size, bold=False):
        return self.font(size, bold).getlength(txt) / self.s

    def rect(self, x0, y0, x1, y1, col, outline=None):
        s = self.s
        self.d.rectangle([x0 * s, y0 * s, x1 * s - 1, y1 * s - 1], fill=THEME[col] if col else None,
                         outline=THEME[outline] if outline else None, width=max(1, s) if outline else 0)

    def line(self, x0, y0, x1, y1, col):
        s = self.s
        self.d.line([x0 * s, y0 * s, x1 * s, y1 * s], fill=THEME[col], width=max(1, s))

    def text(self, x, y, txt, size, col="text", bold=False, anchor="la"):
        self.d.text((x * self.s, y * self.s), txt, font=self.font(size, bold), fill=THEME[col], anchor=anchor)

    def wrap(self, txt, size, maxw, bold=False):
        out, cur = [], ""
        for word in str(txt).split():
            t = (cur + " " + word).strip()
            if self.width(t, size, bold) <= maxw or not cur:
                cur = t
            else:
                out.append(cur)
                cur = word
        if cur:
            out.append(cur)
        return out or [""]

    def paste_image(self, path, box, chip_bits):
        """Fit an image into box. On the chip path it is reduced to 8 colors snapped to the output grid."""
        x0, y0, x1, y1 = box
        w, h = int(x1 - x0), int(y1 - y0)
        if not Path(path).is_file():
            self.rect(x0, y0, x1, y1, None, outline="grid")
            for i, ln in enumerate(self.wrap(f"TODO image: {Path(path).name}", 10, w - 8)):
                self.text(x0 + 4, y0 + 4 + 13 * i, ln, 10, "dim")
            return
        src = Image.open(path).convert("RGB")
        fit = ImageOps.contain(src, (w * self.s, h * self.s), Image.LANCZOS)
        if not self.aa:
            q = fit.quantize(colors=8, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.FLOYDSTEINBERG)
            step = 85 if chip_bits == 2 else 17
            pal = np.array(q.getpalette()[:24], dtype=float).reshape(-1, 3)
            pal = (np.round(pal / step) * step).astype(np.uint8)
            fit = Image.fromarray(pal[np.asarray(q)], "RGB")
            self.img_colors = [tuple(int(v) for v in c) for c in pal]
        ox = x0 * self.s + (w * self.s - fit.width) // 2
        oy = y0 * self.s + (h * self.s - fit.height) // 2
        self.im.paste(fit, (int(ox), int(oy)))


# ----------------------------------------------------------------------------------------------- layout
def draw_title_bar(p, s, num, total):
    p.rect(0, 0, W, 26, "bar")
    title = s["title"]
    size = 15
    while size > 11 and p.width(title, size, True) > (300 - p.width(s.get("section", ""), 10)):
        size -= 1
    p.text(8, 13, title, size, "text", bold=True, anchor="lm")
    if s.get("section") and 8 + p.width(title, size, True) + 8 + p.width(s["section"], 10) <= 312:
        p.text(312, 13, s["section"], 10, "accent", anchor="rm")
    p.text(312, 236, f"{num}/{total}", 9, "dim", anchor="rs")
    if s.get("presenter"):
        p.text(8, 236, s["presenter"], 9, "dim", anchor="ls")


def bullet_lines(p, items, size, maxw):
    lines = []                                   # (indent, is_first_line, text)
    for it in items:
        lvl = 1 if str(it).startswith("- ") else 0
        txt = str(it)[2:] if lvl else str(it)
        ind = 10 + 12 * lvl
        for k, ln in enumerate(p.wrap(txt, size - lvl, maxw - ind)):
            lines.append((lvl, ind, k == 0, ln))
    return lines


def bullets_height(p, items, size, maxw):
    return len(bullet_lines(p, items, size, maxw)) * (size + 4)


def draw_bullets(p, items, box, sizes=(13, 12, 11, 10)):
    x0, y0, x1, y1 = box
    for size in sizes:
        if bullets_height(p, items, size, x1 - x0) <= y1 - y0:
            break
    y = y0
    for lvl, ind, first, ln in bullet_lines(p, items, size, x1 - x0):
        sz = size - lvl
        if first:
            cy = y + sz // 2 + 1
            if lvl == 0:
                p.rect(x0 + 2, cy - 2, x0 + 6, cy + 2, "accent")
            else:
                p.line(x0 + ind - 8, cy, x0 + ind - 4, cy, "dim")
        p.text(x0 + ind, y, ln, sz, "text" if lvl == 0 else "dim")
        y += size + 4
    return y


def draw_table(p, rows, box, emph=False):
    x0, y0, x1, y1 = box
    rows = [[str(c) for c in r] for r in rows]
    ncol = max(len(r) for r in rows)
    rows = [r + [""] * (ncol - len(r)) for r in rows]
    for size in (11, 10, 9):
        widths = [max(p.width(r[c], size, i == 0) for i, r in enumerate(rows)) + 8 for c in range(ncol)]
        rh = size + 6
        if sum(widths) <= x1 - x0 and rh * len(rows) <= y1 - y0:
            break
    if sum(widths) > x1 - x0 or rh * len(rows) > y1 - y0:
        print(f"  WARNING: table too big for the slide, shorten it: {rows[0]}")
    extra = max(0, (x1 - x0) - sum(widths))
    widths = [w + extra / ncol for w in widths]
    y = y0
    for i, r in enumerate(rows):
        if i == 0:
            p.rect(x0, y, x1, y + rh, "bar")
        x = x0
        for c, cell in enumerate(r):
            col = "text" if (i == 0 or c == 0) else ("accent" if "TODO" in cell else "text")
            if emph and i > 0 and c == 0:
                col = "accent"
            p.text(x + 4, y + rh / 2, cell, size, col, bold=(i == 0), anchor="lm")
            x += widths[c]
        y += rh
        p.line(x0, y, x1, y, "grid")
    return y


def draw_bars(p, chart, box):
    x0, y0, x1, y1 = box
    labels, values = chart["labels"], [float(v) for v in chart["values"]]
    unit = chart.get("unit", "")
    top = y0
    if chart.get("title"):
        p.text(x0, y0, chart["title"], 11, "accent", bold=True)
        top += 16
    size = 11
    lw = max(p.width(l, size) for l in labels) + 6
    vmax = float(chart.get("max", max(values) or 1))
    vw = max(p.width(f"{v:g}{unit}", size) for v in values) + 6
    n = len(labels)
    bh = min(18, (y1 - top) / n - 4)
    for i, (l, v) in enumerate(zip(labels, values)):
        y = top + i * (bh + 4)
        p.text(x0, y + bh / 2, l, size, "text", anchor="lm")
        bw = (x1 - x0 - lw - vw) * max(0.0, v) / vmax
        p.rect(x0 + lw, y, x0 + lw + max(1, bw), y + bh, "c1" if i % 2 == 0 else "c2")
        p.text(x0 + lw + bw + 4, y + bh / 2, f"{v:g}{unit}", size, "text", anchor="lm")
    return top + n * (bh + 4)


def model_box(s):
    """Screen box (x0, y0, x1, y1) of a slide's live model."""
    m = s["model3d"]
    if m.get("box"):
        b = m["box"]
        return (b[0], b[1], b[0] + b[2], b[1] + b[3])
    if s["kind"] == "title":
        return (10, 4, 310, 96)
    x0, y0, x1, y1 = BODY
    if not s["bullets"]:
        return (x0, y0, x1, y1)
    mid = x0 + (x1 - x0) * float(s.get("split", 0.55))
    return (int(mid), y0, x1, y1)


def draw_slide(deck, fonts, idx, scale=1, aa=False, chip_bits=2, still=None):
    slides = deck["slide"]
    s = slides[idx]
    p = Painter(fonts, scale, aa)
    if s["kind"] == "title":
        draw_title_slide(deck, p, s, chip_bits)
        if s.get("hybrid") and still is not None:
            paste_still_box(p, still, model_box(s))
        return p
    draw_title_bar(p, s, idx + 1, len(slides))
    x0, y0, x1, y1 = BODY
    if s.get("hero"):
        hx1 = model_box(s)[0] - 6 if s.get("hybrid") else x1
        for ln in p.wrap(s["hero"], 16, hx1 - x0, True):
            p.text((x0 + hx1) / 2, y0 + 2, ln, 16, "accent", bold=True, anchor="ma")
            y0 += 21
        y0 += 4
    visual = None
    if s["kind"] == "demo":
        visual = ("still", still)
    elif s.get("image"):
        visual = ("image", asset(deck, s["image"]))
    elif s.get("table"):
        visual = ("table", s["table"])
    elif s.get("bars"):
        visual = ("bars", s["bars"])
    if s.get("hybrid"):
        # The model box is repainted by the chip every frame: keep everything else out of it.
        bx = model_box(s)
        if bx[1] > y0 + 8:
            # Box sits low (e.g. bottom-right corner): bullets + visual full width above it, stacked.
            ay1 = bx[1] - 4
            if visual and visual[0] != "still":
                if s["bullets"]:
                    need = min(bullets_height(p, s["bullets"], 12, x1 - x0), (ay1 - y0) * 0.5)
                    yb = draw_bullets(p, s["bullets"], (x0, y0, x1, y0 + need), sizes=(12, 11, 10))
                    vbox = (x0, yb + 4, x1, ay1)
                else:
                    vbox = (x0, y0, x1, ay1)
                draw_visual(p, visual, vbox, chip_bits, bool(s.get("table_emph")))
            elif s["bullets"]:
                draw_bullets(p, s["bullets"], (x0, y0, x1, ay1))
        else:
            if visual and visual[0] != "still":
                ax1 = bx[0] - 6
                if s["bullets"]:
                    need = min(bullets_height(p, s["bullets"], 12, ax1 - x0), (y1 - y0) * 0.5)
                    yb = draw_bullets(p, s["bullets"], (x0, y0, ax1, y0 + need), sizes=(12, 11, 10))
                    vbox = (x0, yb + 4, ax1, y1)
                else:
                    vbox = (x0, y0, ax1, y1)
                draw_visual(p, visual, vbox, chip_bits, bool(s.get("table_emph")))
            elif s["bullets"]:
                draw_bullets(p, s["bullets"], (x0, y0, bx[0] - 6, y1))
        if still is not None:
            paste_still_box(p, still, bx)
        return p
    if s.get("box") and visual and visual[0] == "image":
        bx = s["box"]
        draw_bullets(p, s["bullets"], (x0, y0, x1, y1))
        p.paste_image(visual[1], (bx[0], bx[1], bx[0] + bx[2], bx[1] + bx[3]), chip_bits)
        return p
    if not visual:
        draw_bullets(p, s["bullets"], (x0, y0, x1, y1))
        return p
    layout = s.get("layout", "stack" if visual[0] == "table" else "split")
    if not s["bullets"]:
        vbox = (x0, y0, x1, y1)
    elif layout == "split":
        mid = x0 + (x1 - x0) * float(s.get("split", 0.5))
        draw_bullets(p, s["bullets"], (x0, y0, mid - 6, y1))
        vbox = (mid + 2, y0, x1, y1)
    else:
        need = min(bullets_height(p, s["bullets"], 12, x1 - x0), (y1 - y0) * 0.5)
        yb = draw_bullets(p, s["bullets"], (x0, y0, x1, y0 + need), sizes=(12, 11, 10))
        vbox = (x0, yb + 4, x1, y1)
    draw_visual(p, visual, vbox, chip_bits, bool(s.get("table_emph")))
    return p


def draw_visual(p, visual, vbox, chip_bits, emph=False):
    kind, val = visual
    if kind == "table":
        draw_table(p, val, vbox, emph)
    elif kind == "bars":
        draw_bars(p, val, vbox)
    elif kind == "image":
        p.paste_image(val, vbox, chip_bits)
    elif kind == "still":
        if val is not None and Path(val).is_file():
            p.paste_image(val, vbox, chip_bits)
        else:
            vx0, vy0, vx1, vy1 = vbox
            p.rect(vx0, vy0, vx1, vy1, None, outline="accent")
            p.text((vx0 + vx1) / 2, (vy0 + vy1) / 2, "LIVE ON CRAC", 14, "accent", True, anchor="mm")
    return p


def paste_still_box(p, still, box):
    """Copy the box region of a golden 320x240 RGB frame onto the page (nearest-neighbour upscale)."""
    x0, y0, x1, y1 = (int(v) for v in box)
    crop = Image.fromarray(still[y0:y1, x0:x1])
    if p.s != 1:
        crop = crop.resize((crop.width * p.s, crop.height * p.s), Image.NEAREST)
    p.im.paste(crop, (x0 * p.s, y0 * p.s))


def draw_title_slide(deck, p, s, chip_bits):
    y = 100 if s.get("hybrid") else 40
    ts = 16 if s.get("hybrid") else 22
    for ln in p.wrap(s["title"], ts, 300, True):
        p.text(W / 2, y, ln, ts, "text", bold=True, anchor="ma")
        y += ts + 6
    if s.get("subtitle"):
        for ln in p.wrap(s["subtitle"], 13, 290):
            p.text(W / 2, y + 4, ln, 13, "accent", anchor="ma")
            y += 17
    gap = 9 if s.get("hybrid") else 12
    p.rect(60, y + gap, 260, y + gap + 2, "bar")
    y += gap + 12
    for ln in s.get("lines", []):
        p.text(W / 2, y, ln, 11, "dim", anchor="ma")
        y += 15
    if s.get("hero"):
        for ln in p.wrap(s["hero"], 12, 290, True):
            p.text(W / 2, y + 6, ln, 12, "c1", bold=True, anchor="ma")
            y += 16
    if s.get("image"):
        bx = s.get("box", [240, 190, 72, 44])
        p.paste_image(asset(deck, s["image"]), (bx[0], bx[1], bx[0] + bx[2], bx[1] + bx[3]), chip_bits)


def slide_palette(s):
    """16 RGB222 codes for a slide with a live model: 4 named ramps, or an explicit palette6 list."""
    if s.get("palette6"):
        codes = [int(c) for c in s["palette6"]]
    else:
        names = s.get("ramps", DEFAULT_RAMPS)
        codes = [(r << 4) | (g << 2) | b for n in names for r, g, b in RAMPS[n]]
    if len(codes) != 16:
        raise ValueError(f"slide {s['id']}: palette must have 16 entries")
    return codes


def code_rgb(c):
    return (((c >> 4) & 3) * 85, ((c >> 2) & 3) * 85, (c & 3) * 85)


def to_index(p: Painter, chip_bits=2, fixed=None, fixed_rgb=None):
    """RGB canvas (scale 1, no AA) -> (240,320) uint8 indices + 16 (r,g,b) palette.
    fixed / fixed_rgb = 16 palette entries (hybrid slides): every drawn color maps to its nearest entry."""
    if fixed_rgb is not None:
        pal = list(fixed_rgb)
    else:
        pal = [code_rgb(c) for c in fixed] if fixed else list(THEME_LIST)
    for c in ([] if (fixed or fixed_rgb is not None) else p.img_colors):
        if c not in pal and len(pal) < 16:
            pal.append(c)
    pal += [THEME["bg"]] * (16 - len(pal))
    arr = np.asarray(p.im, dtype=np.int32)
    codes = (arr[..., 0] << 16) | (arr[..., 1] << 8) | arr[..., 2]
    uniq, inv = np.unique(codes, return_inverse=True)
    palc = np.array(pal, dtype=np.int32)
    lut = np.zeros(len(uniq), dtype=np.uint8)
    for k, u in enumerate(uniq):
        rgb = np.array([(u >> 16) & 255, (u >> 8) & 255, u & 255])
        lut[k] = int(np.argmin(((palc - rgb) ** 2).sum(axis=1)))
    return lut[inv].reshape(H, W).astype(np.uint8), pal


def index_to_rgb(idx, pal):
    return np.array(pal, dtype=np.uint8)[idx]


def pal_codes(pal, chip_bits):
    """16 (r,g,b) -> list of (hi6, lo6) register values (hi = RGB222 PALETTE, lo = PALETTE_LO)."""
    out = []
    for r, g, b in pal:
        if chip_bits == 2:
            out.append((((r >> 6) << 4) | ((g >> 6) << 2) | (b >> 6), 0))
        else:
            r4, g4, b4 = r >> 4, g >> 4, b >> 4
            out.append((((r4 >> 2) << 4) | ((g4 >> 2) << 2) | (b4 >> 2), ((r4 & 3) << 4) | ((g4 & 3) << 2) | (b4 & 3)))
    return out


# ----------------------------------------------------------------------------------------------- demos
def flat_vs_gouraud_scene(ramp=4, palette=None):
    """Same torus twice: left Gouraud + dither, right flat. Shows the per-object/per-triangle shading switch."""
    from cracmodel import bake, geom, image
    mesh = bake.torus(nu=14, nv=7)
    ramp_log2 = {4: 1, 16: 3}[ramp]                # 16: both tori share one 16-shade palette ramp
    m_g = image.model_bytes(mesh, scale=0.8, pal_base=0 if ramp == 16 else 8,
                            ramp_log2=ramp_log2, gouraud=True, dither=True)
    m_f = image.model_bytes(mesh, scale=0.8, pal_base=0 if ramp == 16 else 12,
                            ramp_log2=ramp_log2, gouraud=False, dither=False)
    b0 = 0x1040000
    flags = geom.OBJ_FLAG_VISIBLE | geom.OBJ_FLAG_SPIN
    objs = [geom.ObjEntry(model_base=b0, ntri=len(m_g) // 32, flags=flags | geom.OBJ_FLAG_GOURAUD,
                          pos=(-330, 0, 0), scale=256, ax=24, ay=0, sp_ax=1, sp_ay=2),
            geom.ObjEntry(model_base=b0 + len(m_g), ntri=len(m_f) // 32, flags=flags,
                          pos=(330, 0, 0), scale=256, ax=24, ay=0, sp_ax=1, sp_ay=2)]
    return image.build_scene_v2(objs, m_g + m_f, palette=palette)


# ----------------------------------------------------------------------------------------------- mesh scenes
BUILTIN_MESHES = ("torus", "icosphere", "cube", "octahedron")


def q88(x):
    return int(round(x * 256))


def resolve_model(deck, options):
    defaults = deck.get("models", {}).get(options.get("model"), {})
    return {**defaults, **options, "model": defaults["model"]} if defaults else options


def load_parts(deck, m):
    """model3d / demo table -> [(mesh, ramp, flat, preserve_winding, tri_uvs or None)]."""
    import crac_models
    from cracmodel import bake, image
    src = str(m.get("model", "torus"))
    color, flat = m.get("color", "blue"), bool(m.get("flat", False))
    if src.startswith("text:") or src in crac_models.MODELS:
        return [(mesh, ramp if "color" not in m else color, f, True, None) for mesh, ramp, f in crac_models.get(src)]
    if src in BUILTIN_MESHES:
        mesh = {"torus": lambda: bake.torus(nu=16, nv=8), "icosphere": lambda: image.icosphere_mesh(subdiv=2),
                "cube": bake.cube, "octahedron": image.octahedron}[src]()
        return [(mesh, color, flat, False, None)]
    path = asset(deck, src)
    if not path.is_file():
        raise FileNotFoundError(f"model {src!r}: not a built-in ({BUILTIN_MESHES}, {sorted(crac_models.MODELS)}, "
                                f"text:WORD) and no such file")
    v, t, vn, _groups, uvs = image.load_obj_uv(path)
    if uvs is not None:
        uvs = clamped_uvs(path, len(t))
    if m.get("tex") and uvs is None:
        raise ValueError(f"{src}: tex given but the OBJ has no vt coordinates")
    return [((v, t, vn), color, flat, bool(m.get("preserve_winding")), uvs if m.get("tex") else None)]


def clamped_uvs(path, ntri):
    """Per-triangle UVs in texel units, clamped to the edge. Same fan order as image.load_obj_uv,
    which wraps with % 1.0 and so turns an exact u or v of 1.0 (common in Blender exports) into 0."""
    vt, out = [], []
    for raw in Path(path).read_text(errors="replace").splitlines():
        tok = raw.split("#", 1)[0].split()
        if not tok:
            continue
        if tok[0] == "vt" and len(tok) >= 3:
            u, v = (min(max(float(x), 0.0), 1.0) for x in tok[1:3])
            vt.append((u * 255.0, (1.0 - v) * 255.0))
        elif tok[0] == "f" and len(tok) >= 4:
            ids = []
            for item in tok[1:]:
                ti = int(item.split("/")[1])
                ids.append(ti - 1 if ti > 0 else len(vt) + ti)
            for k in range(1, len(ids) - 1):
                out.append([vt[ids[0]], vt[ids[k]], vt[ids[k + 1]]])
    if len(out) != ntri:
        raise ValueError(f"{path}: UV triangles {len(out)} != mesh triangles {ntri}")
    return np.array(out, float)


def normalize_parts(parts):
    allv = np.concatenate([np.asarray(p[0][0], float) for p in parts])
    c = (allv.min(axis=0) + allv.max(axis=0)) / 2
    r = float(np.linalg.norm(allv - c, axis=1).max()) or 1.0
    return [(((np.asarray(mesh[0], float) - c) / r, mesh[1], mesh[2]), *rest) for mesh, *rest in parts]


def load_texture(deck, src, codes):
    """.bin (32 KiB, as-is) or .png (indexed PNG -> its indices; RGB -> nearest of the slide palette)."""
    from cracmodel import image
    path = asset(deck, src)
    if path.suffix.lower() == ".bin":
        data = path.read_bytes()
        if len(data) != 32768:
            raise ValueError(f"{src}: expected 32768 bytes, got {len(data)}")
        return data
    im = Image.open(path)
    if im.mode == "P":
        idx = np.asarray(im.resize((256, 256), Image.NEAREST), dtype=np.uint8) & 0xF
        return image.pack_texture_4bpp(idx)
    return image.pack_texture_4bpp(im, palette=codes)


def mesh_scene(deck, m, codes, names, box, backdrop):
    """Build a v2 scene image whose model fits in box (screen px). With backdrop, an unlit quad of
    palette index 0 sits behind it and repaints exactly the box every frame, so the color clear can be
    off and the slide text around the box survives."""
    from cracmodel import geom, image, shader
    m = resolve_model(deck, m)
    saturn = m.get("model") == "saturn"
    parts = [] if saturn else normalize_parts(load_parts(deck, m))
    x0, y0, x1, y1 = box
    cx, cy, w, h = (x0 + x1) / 2, (y0 + y1) / 2, x1 - x0, y1 - y0
    r_px = float(m.get("size", 0.40 * min(w, h)))
    r_u = r_px * TZ_MODEL / 260
    pos = (q88((cx - 160) * TZ_MODEL / 260), q88(-(cy - 120) * TZ_MODEL / 260), q88(TZ_MODEL - DIST_UNITS))
    spin, rot = m.get("spin", [1, 3]), m.get("rot", [24, 0])
    smooth8 = bool(m.get("smooth8", False))
    dither_opt = bool(m.get("dither", not m.get("flat", False) and not smooth8))
    models, textures, objs, base = b"", b"", [], 0x1040000
    if saturn:
        planet = image.parse(image.saturn_image())
        models = planet["payload"]
        flags = geom.OBJ_FLAG_VISIBLE | geom.OBJ_FLAG_GOURAUD | (geom.OBJ_FLAG_PAD if m.get("pad") else 0)
        if any(spin):
            flags |= geom.OBJ_FLAG_SPIN
        objs.append(geom.ObjEntry(model_base=base, ntri=planet["ntri"], flags=flags, pos=pos,
                                  scale=q88(r_u / 1.57), ax=rot[0] & 255, ay=rot[1] & 255,
                                  sp_ax=spin[0] & 255, sp_ay=spin[1] & 255))
    for mesh, ramp, flat, keep, uvs in parts:
        if smooth8 and uvs is None and not keep:
            pb, rl2, g_on, d_on = 8, 2, True, dither_opt
        else:
            if isinstance(ramp, str):
                if ramp not in names:
                    raise ValueError(f"color {ramp!r} is not one of this slide's ramps {names}; add it to ramps")
                pb = 4 * names.index(ramp)
            else:
                pb = int(ramp)
            rl2, g_on, d_on = 1, not flat, bool(m.get("dither", not flat))
        flags = geom.OBJ_FLAG_VISIBLE | (geom.OBJ_FLAG_SPIN if any(spin) else 0) | (geom.OBJ_FLAG_GOURAUD if g_on else 0)
        if m.get("pad"):
            flags |= geom.OBJ_FLAG_PAD                   # buttons / switches turn it (live demo slides)
        tex_slot = 0
        if uvs is not None:
            mb = image.model_bytes_uv(mesh, uvs, 1.0, pal_base=0, gouraud=not flat, dither=False, shader=True,
                                      preserve_winding=keep)
            tex_slot = len(textures) // 32768
            textures += load_texture(deck, m["tex"], codes)
            flags |= geom.OBJ_FLAG_TEXTURED
            rec = 48
        else:
            mb = image.model_bytes(mesh, 1.0, pal_base=pb, ramp_log2=rl2, gouraud=g_on, dither=d_on,
                                   preserve_winding=keep)
            rec = 32
        objs.append(geom.ObjEntry(model_base=base + len(models), ntri=len(mb) // rec, flags=flags, pos=pos,
                                  scale=q88(r_u), ax=rot[0] & 0xFF, ay=rot[1] & 0xFF,
                                  sp_ax=spin[0] & 0xFF, sp_ay=spin[1] & 0xFF, tex_base_u16=tex_slot * 256))
        models += mb
    if backdrop:
        hw, hh = (w / 2) * TZ_BACK / 260, (h / 2) * TZ_BACK / 260
        v = np.array([(-hw, -hh, 0), (-hw, hh, 0), (hw, hh, 0), (hw, -hh, 0)], float)
        vn = np.tile([0.0, -1.0, 0.0], (4, 1))            # faces away from the light: I = ambient -> shade 0
        mb = image.model_bytes((v, np.array([(0, 1, 2), (0, 2, 3)]), vn), 1.0, pal_base=0, ramp_log2=0,
                               gouraud=True, dither=False, preserve_winding=True)
        objs.append(geom.ObjEntry(model_base=base + len(models), ntri=len(mb) // 32, flags=geom.OBJ_FLAG_VISIBLE,
                                  pos=(q88((cx - 160) * TZ_BACK / 260), q88(-(cy - 120) * TZ_BACK / 260),
                                       q88(TZ_BACK - DIST_UNITS)),
                                  scale=256, ax=0, ay=0, sp_ax=0, sp_ay=0))
        models += mb
    return image.build_scene_v2(objs, models, textures=textures, palette=codes,
                                shader=shader.TEX_4BPP_SHADE if textures else b"")


def golden_frame(img, base_idx=None, frame=0):
    """Bit-exact golden-model frame of a v2 scene. base_idx = what is already in the framebuffer
    (color clear off, as on hybrid slides); None = cleared to 0 first."""
    from cracmodel import geom, image, raster, record
    p = image.parse(img)
    models_by_base = {o.model_base: p["payload"][o.model_base - 0x1040000:] for o in p["objs"]}
    per = geom.run_scene(p["objs"], models_by_base, frame + 1, dist=p["dist"], return_per_obj=True)
    rnd = raster.Renderer(prog=p["shader"], plen=len(p["shader"]), uv_en=True, tex_mem=p["textures"] or None,
                          tex_bpp=4, tex_cache=1)
    col = rnd.fb[rnd.back]
    col[:] = 0 if base_idx is None else base_idx
    rnd.z[:] = 0xFF
    for obj, ow in per[frame]:
        for hd, vs in record.parse(ow):
            if hd.op == record.OP_TRI:
                raster.draw(hd, vs, col, rnd.z, (rnd.prog, rnd.plen, 0), True, tex_mem=p["textures"] or None,
                            tex_base=obj.tex_base_u16 << 7, tex_bpp=4, tex_cache=1)
    return col.copy(), [code_rgb(c) for c in p["palette"]]


SHADER_CYCLE = ["off", "fog", "wave", "pattern", "zbands"]
COLOR_BASE = {"grey": 0, "red": 4, "green": 8, "blue": 12}


def demo_image(deck, st: dict) -> bytes:
    from cracmodel import image, shader
    if st.get("scene"):
        name = st["scene"]
        if name == "stage_b":
            return image.stage_b_demo_scene()
        if name == "flat_vs_gouraud":
            ramp = int(st.get("ramp", 4))
            palette = image.PALETTES[st.get("palette") or "ocean_16"] if ramp == 16 else None
            return flat_vs_gouraud_scene(ramp, palette)
        raise ValueError(f"unknown scene {name!r} (stage_b | flat_vs_gouraud)")
    if st.get("models"):                              # several models side by side, full screen
        names = st.get("ramps", DEFAULT_RAMPS)
        codes = [int(c) for c in st["palette6"]] if st.get("palette6") else \
            [(r << 4) | (g << 2) | b for n in names for r, g, b in RAMPS[n]]
        ms = [{**({"pad": True} if st.get("pad") else {}), **mm} for mm in st["models"]]
        return arranged_scene(deck, ms, codes, names, backdrop=False)
    registered = st.get("model") in deck.get("models", {})
    st = resolve_model(deck, st)
    model = st.get("model", "torus")
    import crac_models
    if st.get("tex") or str(model).startswith("text:") or model in crac_models.MODELS or (
            registered and (str(model).endswith(".obj") or model == "octahedron")):
        names = st.get("ramps", DEFAULT_RAMPS)
        codes = [int(c) for c in st["palette6"]] if st.get("palette6") else \
            [(r << 4) | (g << 2) | b for n in names for r, g, b in RAMPS[n]]
        mesh_options = {"color": names[-1], **st}
        return mesh_scene(deck, mesh_options, codes, names, (0, 0, W, H), backdrop=False)
    if str(model).lower().endswith((".obj", ".stl", ".blend")):
        model = str(asset(deck, model))
    sh = shader.SHADERS[st.get("shader", "off")]
    pal = image.PALETTES[st["palette"]] if st.get("palette") else None
    return image.get_image(model, shader=sh, pal_base=COLOR_BASE[st.get("color", "green")],
                           gouraud=not st.get("flat", False), dither=bool(st.get("dither", not st.get("flat", False))),
                           palette=pal, ramp_shades=int(st.get("ramp", 4)), scale=float(st.get("scale", 1.35)))


def save_vga_rgb(rgb, out_png: Path):
    out_png.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(rgb).save(out_png)
    return out_png


def _ovl_rgb(idx, buf, cfg, pal, rgb_bits):
    from cracmodel import display, overlay
    codes = overlay.vga_with_overlay(idx, bytes(buf), cfg, pal=pal, rgb_bits=rgb_bits).astype(np.uint16)
    if rgb_bits == 12:
        return (np.stack([(codes >> 8) & 0xF, (codes >> 4) & 0xF, codes & 0xF], axis=-1) * 17).astype(np.uint8)
    return (np.stack([(codes >> 4) & 3, (codes >> 2) & 3, codes & 3], axis=-1) * 85).astype(np.uint8)


def golden_still(deck, s, out_png: Path):
    """Bit-exact golden-model frame of the demo's first state, for the PDF. Returns the path or None."""
    try:
        from cracmodel import compute, display, image, overlay, raster, rt_frame
        st = dict(s["demo"])
        sc = st.get("scene")
        if sc == "stage_c":
            img = image.stage_c_scene(spin=False, tiled=True)
            idx = image.render_v2_frames(img, nframes=1, pads=[(0, False)], screendoor=image.STAGE_C_SCREENDOOR,
                                         mip_cfg=image.STAGE_C_MIP_CFG, tex_tiled=True)[0]
            return save_vga_rgb(display.vga_rgb888(idx, pal=image.parse(img)["palette"], rgb_bits=6), out_png)
        if sc == "stage_d":
            import crac_game
            sub = crac_game.RingSubmitter(crac_game.SimTransport(), size_log2=12)
            sub.init_cp()
            g = crac_game.PongGame()
            for i in range(6):
                g.step(pad_up=(i < 3), pad_down=(i >= 3))
                sub.submit(g.build_frame_packets(first_frame=(i == 0)), wait_fence=True)
            buf = overlay.new_buffer()
            overlay.draw_text(buf, 1, 1, "CRAC STAGE D: CMD_PROC PONG", bpp=1, color=1)
            cfg = overlay.OverlayCfg(enable=True, bpp=1, key=0, cmap=(0, 3, 0, 7), base=RAMA + 0xC0000, y0=0, h=48, replay=False)
            return save_vga_rgb(_ovl_rgb(sub.t.frames[-1], buf, cfg, display.DEFAULT_PALETTE, 6), out_png)
        if sc == "stage_e":
            mprog = compute.build_mandelbrot_kernel()
            mw, mh = 160, 120
            ref = bytearray(mw * mh)
            compute.run_dispatch(mprog, ref, mw, mh, 0, 0, ((-0x2000) & 0xFFFF, (-0x1800) & 0xFFFF, 0x3000 // mw, 0x3000 // mh))
            arr = np.frombuffer(bytes(ref), dtype=np.uint8).reshape(mh, mw)
            idx = np.repeat(np.repeat(arr, 2, axis=0), 2, axis=1) & 0xF
            buf = overlay.new_buffer()
            overlay.draw_text(buf, 1, 1, "CRAC STAGE E: 2T COMPUTE + AI", bpp=1, color=1)
            overlay.draw_text(buf, 1, 3, "TENSOR LM: HELLO CRAC GPU.", bpp=1, color=1)
            cfg = overlay.OverlayCfg(enable=True, bpp=1, key=0, cmap=(0, 15, 0, 15), base=RAMA + 0xC0000, y0=0, h=48, replay=False)
            return save_vga_rgb(_ovl_rgb(idx, buf, cfg, display.PALETTES_444["ocean_444"], 12), out_png)
        if sc == "stage_f":
            import rt_render
            ref = rt_frame.render_rt_frame(rt_render.build_scene("demo"))
            buf = overlay.new_buffer()
            overlay.draw_text(buf, 1, 1, "CRAC STAGE F: BVH2 RAY TRACING", bpp=2, color=1)
            overlay.draw_text(buf, 1, 28, "RAYGEN+SHADOW+SHADE 320X240", bpp=2, color=3)
            cfg = overlay.OverlayCfg(enable=True, bpp=2, key=0, cmap=(0, 3, 0, 7), base=RAMA + 0xC0000, y0=0, h=240, replay=True)
            return save_vga_rgb(_ovl_rgb(ref["idx"], buf, cfg, display.DEFAULT_PALETTE, 6), out_png)
        import render_model
        img = demo_image(deck, st)
        render_model.render_preview(img, (24, 0, 229), out_png, bayer2=st.get("dither2x2", False))
        return out_png
    except Exception as e:                                       # noqa: BLE001
        print(f"  ({s['id']}: no golden still: {e})")
        return None


# ----------------------------------------------------------------------------------------------- check / build
def cmd_check(deck):
    slides = deck["slide"]
    limit = int(deck["deck"].get("limit_secs", 900))
    per, total = {}, 0
    print(f"{'#':>2}  {'kind':6} {'secs':>4}  {'presenter':10} title")
    for i, s in enumerate(slides):
        print(f"{i + 1:2d}  {s['kind']:6} {s['secs']:4d}  {s['presenter'][:10]:10} {s['title']}")
        per[s["presenter"]] = per.get(s["presenter"], 0) + s["secs"]
        total += s["secs"]
    print(f"\nplanned {total // 60}:{total % 60:02d} of {limit // 60}:{limit % 60:02d}"
          f"  ({'OVER' if total > limit else f'{limit - total} s spare'})")
    for k, v in per.items():
        print(f"  {k or '(none)':12} {v // 60}:{v % 60:02d}  ({100 * v / max(total, 1):.0f} %)")
    todos = []
    for i, s in enumerate(slides):
        blob = " ".join(str(x) for x in [s["title"], s.get("hero", ""), *s["bullets"],
                                          *[c for r in s.get("table", []) for c in r]])
        if "TODO" in blob:
            todos.append(f"  slide {i + 1} ({s['id']}): has TODO text")
        for key in ("image",):
            if s.get(key) and not asset(deck, s[key]).is_file():
                todos.append(f"  slide {i + 1} ({s['id']}): missing file {s[key]}")
    print("\nTODO / missing:" if todos else "\nno TODOs, all files present")
    print("\n".join(todos))


def edited_index(deck, s, bits, fixed=None):
    """chip_image override: an edited 320x240 PNG used instead of the generated slide.
    Indexed PNGs keep their indices (palette taken from the file); RGB ones are reduced to 16 colors."""
    im = Image.open(asset(deck, s["chip_image"]))
    if im.size != (W, H):
        im = im.resize((W, H), Image.NEAREST)
    if fixed:
        rgb = np.asarray(im.convert("RGB"), np.int32)
        pal = np.array([c if isinstance(c, tuple) else code_rgb(c) for c in fixed], np.int32)
        return ((rgb[:, :, None] - pal[None, None]) ** 2).sum(-1).argmin(-1).astype(np.uint8), [tuple(x) for x in pal]
    step = 85 if bits == 2 else 17
    if im.mode == "P" and np.asarray(im).max() < 16:
        idx = np.asarray(im, np.uint8)
        pal = np.array(im.getpalette()[:48], float).reshape(16, 3)
    else:
        q = im.convert("RGB").quantize(colors=16, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
        idx = np.asarray(q, np.uint8)
        pal = np.array(q.getpalette()[:48], float).reshape(-1, 3)
        pal = np.vstack([pal, np.zeros((16 - len(pal), 3))])
    pal = (np.round(pal / step) * step).astype(int)
    return idx, [tuple(int(v) for v in c) for c in pal]


def chip_index(deck, fonts, i, bits):
    """(240,320) indices + 16 RGB palette of a static slide: the generated render or its chip_image."""
    s = deck["slide"][i]
    if s.get("chip_image"):
        return edited_index(deck, s, bits)
    return to_index(draw_slide(deck, fonts, i, 1, False, bits), bits)


def arranged_scene(deck, models, codes, names, backdrop=True):
    """Join independently framed models into one object table and shared palette."""
    from cracmodel import image
    objects, payload, textures = [], bytearray(), bytearray()
    for model in models:
        x, y, w, h = model["box"]
        scene = image.parse(mesh_scene(deck, model, codes, names, (x, y, x + w, y + h), backdrop=backdrop))
        for obj in scene["objs"]:
            obj.model_base += len(payload)
            obj.tex_base_u16 += len(textures) >> 7
        objects.extend(scene["objs"])
        payload.extend(scene["payload"])
        textures.extend(scene["textures"])
    from cracmodel import shader
    return image.build_scene_v2(objects, bytes(payload), textures=bytes(textures), palette=codes,
                                shader=shader.TEX_4BPP_SHADE if textures else b"")


def _hybrid_data(deck, fonts, i):
    """Full hybrid data: (idx, img, regs[(hi, lo)], pal_rgb, box)."""
    s = deck["slide"][i]
    m3d = s["model3d"]
    box = model_box(s)
    if m3d.get("smooth8"):
        pal_rgb = pal12_to_rgb(SMOOTH8_PAL12)
        regs = pal_codes(pal_rgb, 4)
        codes = [hi for hi, _ in regs]
        if s.get("chip_image"):
            idx, _ = edited_index(deck, s, 4, fixed=pal_rgb)
        else:
            idx, _ = to_index(draw_slide(deck, fonts, i, 1, False, 4), 4, fixed_rgb=pal_rgb)
    else:
        codes = slide_palette(s)
        pal_rgb = [code_rgb(c) for c in codes]
        regs = [(c, 0) for c in codes]
        if s.get("chip_image"):
            idx, _ = edited_index(deck, s, 2, fixed=codes)
        else:
            idx, _ = to_index(draw_slide(deck, fonts, i, 1, False, 2), 2, fixed=codes)
    names = s.get("ramps", DEFAULT_RAMPS)
    if "models" in m3d:
        img = arranged_scene(deck, m3d["models"], codes, names)
    else:
        img = mesh_scene(deck, m3d, codes, names, box, backdrop=True)
    return idx, img, regs, pal_rgb, box


def hybrid_base(deck, fonts, i):
    """Index image of a hybrid slide without its model (what is preloaded) + its scene image."""
    idx, img, regs, _, box = _hybrid_data(deck, fonts, i)
    return idx, img, [hi for hi, _ in regs], box


def hybrid_render(deck, fonts, i, frame=20):
    """Golden composite of a hybrid slide: (320x240 RGB, same array for the PDF still). Checks the box."""
    idx, img, _, pal, box = _hybrid_data(deck, fonts, i)
    col, _ = golden_frame(img, idx, frame)
    x0, y0, x1, y1 = (int(round(v)) for v in box)
    outside = np.ones((H, W), bool)
    outside[y0:y1, x0:x1] = False
    if (col[outside] != idx[outside]).any():
        n = int((col[outside] != idx[outside]).sum())
        print(f"  WARNING slide {i + 1}: model drew {n} px outside its box (would leave trails); "
              f"lower model3d.size")
    rgb = np.array(pal, dtype=np.uint8)[col]
    return rgb, rgb


def save_indexed(idx, pal, path):
    im = Image.fromarray(idx.astype(np.uint8), "P")
    im.putpalette([v for c in pal for v in c] + [0] * (768 - 3 * len(pal)))
    im.save(path)


def cmd_build(deck, args):
    fonts = find_fonts(deck)
    out = deck["_dir"] / "out"
    for d in ("chip", "hires", "stills", "edit"):
        (out / d).mkdir(parents=True, exist_ok=True)
    bits = 4 if args.rgb444 else 2
    pages = []
    for i, s in enumerate(deck["slide"]):
        still = None
        if s["kind"] == "demo":
            still = asset(deck, s["pdf_image"]) if s.get("pdf_image") else None
            if still is None and not args.no_stills:
                still = golden_still(deck, s, out / "stills" / f"{i + 1:02d}_{s['id']}.png")
        if s.get("hybrid"):
            rgb, still = hybrid_render(deck, fonts, i, frame=int(s["model3d"].get("pdf_frame", 20)))
        else:
            if s.get("chip_image") or s["kind"] != "demo":
                idx, pal = chip_index(deck, fonts, i, bits)
            else:
                idx, pal = to_index(draw_slide(deck, fonts, i, 1, False, bits, still), bits)
            rgb = index_to_rgb(idx, pal)
            if s["kind"] != "demo":
                save_indexed(idx, pal, out / "edit" / f"{i + 1:02d}_{s['id']}.png")
        Image.fromarray(rgb).resize((640, 480), Image.NEAREST).save(out / "chip" / f"{i + 1:02d}_{s['id']}.png")
        if s.get("hybrid"):
            idx_e, _, _, pal_e, _ = _hybrid_data(deck, fonts, i)
            save_indexed(idx_e, pal_e, out / "edit" / f"{i + 1:02d}_{s['id']}.png")
        if args.pdf_pixel or s.get("chip_image"):
            page = Image.fromarray(rgb).resize((W * HIRES, H * HIRES), Image.NEAREST)
        else:
            page = draw_slide(deck, fonts, i, HIRES, True, bits, still).im
        page.save(out / "hires" / f"{i + 1:02d}_{s['id']}.png")
        pages.append(page.convert("RGB"))
        print(f"  {i + 1:2d} {s['id']:20s} {s['kind']}")
    pdf = out / deck["deck"].get("pdf_name", "CRAC_slides.pdf")
    pages[0].save(pdf, save_all=True, append_images=pages[1:], resolution=96)
    print(f"\n{len(pages)} slides -> {out / 'chip'} (what CRAC shows), {out / 'hires'}, {pdf}")


# ----------------------------------------------------------------------------------------------- board
class FakeSerial:
    """--dry-run: acks every write, reads return 0 (so every 'busy' bit is clear)."""

    def __init__(self):
        self.buf, self.n_w = b"", 0

    def write(self, data):
        i = 0
        while i < len(data):
            c = data[i:i + 1]
            if c == b"W":
                self.buf += b"K"; self.n_w += 1; i += 7
            elif c == b"R":
                self.buf += b"\0\0\0\0"; i += 3
            else:
                i += 1
        return len(data)

    def read(self, n):
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def reset_input_buffer(self):
        self.buf = b""

    def close(self):
        pass


def make_board(port, dry):
    import crac_uart

    pal_hi = [crac_uart.REGS["PALETTE0"] + 4 * k for k in range(16)]
    pal_lo = [crac_uart.REGS["PALETTE_LO0"] + 4 * k for k in range(16)]
    pal_addrs = set(pal_hi) | set(pal_lo)

    class SlideCrac(crac_uart.Crac):
        """Crac that restores FB0/FB1_BASE right before anything restarts the raster, and can blank the
        display (all-black palette) while a demo slide is being set up. While blanked, palette writes are
        held in a shadow copy and applied by reveal(), so stale framebuffer contents never show."""
        parked = False
        blanked = False

        def __init__(self, port_name):
            self.pal = {}                         # software mirror: the palette CSRs are write-only (read 0)
            if dry:
                self.s = FakeSerial()
            else:
                super().__init__(port_name)

        def wr(self, a, v):
            addr = self._addr(a)
            if addr in pal_addrs:
                self.pal[addr] = v
                if self.blanked:
                    return
            if self.parked and addr == crac_uart.REGS["CTRL"] and (v & 1):
                self.parked = False
                super().wr("FB0_BASE", FB0_DEFAULT)
                super().wr("FB1_BASE", FB1_DEFAULT)
            super().wr(a, v)

        def blank(self):
            """Black out the screen. Palette writes keep updating the mirror and are applied by reveal()."""
            if self.blanked:
                return
            for a in pal_hi + pal_lo:
                super().wr(a, 0)
            self.blanked = True

        def reveal(self):
            if not self.blanked:
                return
            self.blanked = False
            for a in pal_hi + pal_lo:
                super().wr(a, self.pal.get(a, 0))

        def palette_hi(self):
            return [self.pal.get(a, 0) for a in pal_hi]

        def burst(self, pairs):
            for a, v in pairs:
                if self._addr(a) in pal_addrs:
                    self.pal[self._addr(a)] = v
            if self.blanked:
                pairs = [(a, v) for a, v in pairs if self._addr(a) not in pal_addrs]
                if not pairs:
                    return
            out = b"".join(b"W" + struct.pack("<HI", self._addr(a), v & 0xFFFFFFFF) for a, v in pairs)
            self.s.write(out)
            if self.s.read(len(pairs)) != b"K" * len(pairs):
                raise IOError("burst write ack")

    return SlideCrac(port), crac_uart


class Show:
    def __init__(self, deck, args):
        self.deck, self.args = deck, args
        self.slides = deck["slide"]
        self.bits = 4 if args.rgb444 else 2
        self.fonts = find_fonts(deck)
        self.c, self.cu = make_board(args.port, args.dry_run)
        self.mode = "demo"                        # assume something may be rendering at start
        self.cur, self.black, self.t0 = 0, False, None
        self.static = {}                          # slide index -> (psram addr, palette regs[, 2nd copy addr])
        self.scenes = {}                          # hybrid slide index -> v2 scene image
        self.hybrid_on = False
        self.st, self.opts, self.msg = {}, {}, ""
        self.stage_state = {"ovl_cfg": None, "ovl_on": False, "rt_az": 0, "mandel_zoom": 0, "mandel_pal": 0}

    # -- static slides
    def preload(self):
        from cracmodel import frame
        self.quiesce()
        n = 0
        for i, s in enumerate(self.slides):
            if s["kind"] == "demo":
                continue
            addr = SLIDE_BASE + n * SLIDE_STRIDE
            if s.get("hybrid"):
                idx, img, regs, _, _ = _hybrid_data(self.deck, self.fonts, i)
                self.static[i] = (addr, regs, addr + SLIDE_STRIDE)
                self.scenes[i] = img
                copies = 2
            else:
                idx, pal = chip_index(self.deck, self.fonts, i, self.bits)
                self.static[i] = (addr, pal_codes(pal, self.bits))
                copies = 1
            if not self.args.no_preload:
                t = time.time()
                for k in range(copies):
                    self.c.write_mem(addr + k * SLIDE_STRIDE, frame.pack_fb(idx))
                print(f"\r  preloaded slide {i + 1} ({time.time() - t:.1f} s)   ", end="", flush=True)
            n += copies
        print()

    def quiesce(self):
        """Stop geometry/walker/raster and clear Stage C-F overlays cleanly."""
        c = self.c
        R = self.cu.REGS
        c.write_mem(RAMA + 0x80000, struct.pack("<IIII", 0, 0, 0, 0x3000_0001))
        c.wr("FEED_BASE", RAMA + 0x80000)
        c.wr("FEED_CFG", 0)
        ctrl = c.rd("CTRL")
        if (ctrl & (1 << 10)) or (c.rd("STATUS") & (1 << 8)):
            # Drop geom_en while keeping run=1 ONLY until geom/walker drains its in-flight frame. The walker must
            # stay enabled until then: with OBJ_CTRL=1 a running geometry engine falls back to the legacy
            # single-model path and renders whatever MODEL_BASE/NTRI last pointed at (an old demo mesh).
            c.wr("CTRL", (ctrl & ~(1 << 10)) | 1)
            t = time.time()
            while c.rd("STATUS") & (1 << 8):
                if time.time() - t > 4.0:
                    raise TimeoutError("geometry/walker did not go idle")
                time.sleep(0.002)
        c.wr("OBJ_CTRL", 0x0000_0001)  # walker_en=0, obj_block_en=0 (geometry is idle now)
        # Drop run=0 BEFORE waiting for raster_busy so raster cannot start a new frame!
        c.wr("CTRL", 0x00FF_0034)  # run=0, scanout_en=1
        t = time.time()
        while (c.rd("STATUS") & (1 << 1)) and (time.time() - t < 0.5):
            time.sleep(0.005)
        if c.rd("STATUS") & (1 << 1):
            # If raster was already parked in S_HDR waiting for OP_END_FRAME, flush cleanly
            c.wr("CTRL", 0x00FF_0036)  # run=0, scene_owner=1, scanout_en=1
            c.wr("RASTER_PUSH", 0x2000_0000)
            t = time.time()
            while c.rd("STATUS") & (1 << 1):
                if time.time() - t > 2.0:
                    raise TimeoutError("raster did not go idle after OP_END_FRAME flush")
                time.sleep(0.002)
            c.wr("CTRL", 0x00FF_0034)
        # Reset Stage B-F optional controls (unimplemented CSRs on earlier bitstreams safely ignore writes)
        for a, v in [
            (R["RASTER_OPT"], 0), (R["DISP_OPT"], 0), (R["SCREENDOOR"], 0), (R["MIP_CTRL"], 0),
            (R["ANIM_CTRL"], 0x10), (R["ANIM_CTRL"], 0), (R["PERF_CTRL"], 0x2), (R["PERF_CTRL"], 0),
            (R["CP_CTRL"], 0x2), (R["CP_CTRL"], 0), (R["OVL_CTRL"], 0x0007_0300), (R["OVL_STATUS"], 0),
        ] + [(R["PALETTE_LO0"] + 4 * k, 0) for k in range(16)]:
            c.wr(a, v)
        self.opts = {}
        self.stage_state["ovl_cfg"] = None
        self.stage_state["ovl_on"] = False
        self.mode = "static"

    def show_hybrid(self, i):
        """Slide text in both framebuffers + live model in its box: color clear off, Z clear on."""
        from cracmodel import image
        import crac_uart
        self.quiesce()
        c, R = self.c, self.cu.REGS
        addr, regs, addr2 = self.static[i]
        m3d = self.slides[i]["model3d"]
        p = image.parse(self.scenes[i])
        c.parked = False
        pairs = (
            [(R["PALETTE0"] + 4 * k, hi) for k, (hi, _) in enumerate(regs)]
            + [(R["PALETTE_LO0"] + 4 * k, lo) for k, (_, lo) in enumerate(regs)]
            + [("FB0_BASE", addr), ("FB1_BASE", addr2)]
        )
        c.burst(pairs)
        c.wr("FEED_CFG", 0)
        c.wr("OBJ_CTRL", 0x0000_0001)
        c.write_mem(RAMA + 0x3E000, p["table"])
        c.write_mem(RAMA + 0x40000, p["payload"])
        if p["textures"]:
            c.write_mem(0x1800000, p["textures"])
        c.run(crac_uart.shader_ops(p["shader"]))
        c.wr("TABLE_BASE0", RAMA + 0x3E000)
        c.wr("TABLE_BASE1", RAMA + 0x3E200)
        c.wr("DIST", p["dist"])
        # spin on, pad off: zooming moves the backdrop that clears the model box, so a zoomed model
        # leaves copies behind (zoom out) or draws over the text (zoom in)
        c.wr("GEOM_CTRL", 0x1)
        c.wr("OBJ_CTRL", (1 << 11) | (1 << 10) | (p["obj_count"] & 0x1F))
        c.wr("DISP_OPT", 2 if (m3d.get("smooth8") or m3d.get("soft_h")) else 0)
        c.wr("CTRL", 0x00FF0425)                  # run, scanout, clear Z only, geometry on
        self.mode, self.hybrid_on = "demo", True
        self.msg = f"hybrid slide: text @ {addr:#x}/{addr2:#x}, model {m3d.get('model')}"

    def show_static(self, i):
        self.hybrid_on = False
        self.quiesce()
        addr, regs = self.static[i]
        pairs = [(self.cu.REGS["PALETTE0"] + 4 * k, hi) for k, (hi, _) in enumerate(regs)]
        pairs += [(self.cu.REGS["PALETTE_LO0"] + 4 * k, lo) for k, (_, lo) in enumerate(regs)]
        pairs += [("FB0_BASE", addr), ("FB1_BASE", addr)]
        v0, t = self.c.rd("VSYNC_COUNT"), time.time()
        while self.c.rd("VSYNC_COUNT") == v0 and time.time() - t < 0.05:
            pass
        self.c.burst(pairs)
        self.c.parked = True
        self.mode = "static"

    # -- demo slides & Stage C-F live showcase handlers
    def _set_overlay_hud(self, line1, line2="", bpp=1, cmap=(0, 15, 0, 15), y0=0, h=48, replay=False, color1=1, color2=1):
        from cracmodel import overlay
        # OVL_BPP is a build parameter (crac_top: STAGE_F -> 2 bpp, STAGE_D/E -> 1 bpp) with no CSR to read it
        # back. Draw the HUD at the loaded bitstream's depth or the glyph bits are decoded at the wrong width.
        hw_bpp = int(self.deck["deck"].get("ovl_bpp", 2))
        if bpp != hw_bpp:
            bpp, replay = hw_bpp, (hw_bpp == 2) or replay
        ovl_base = RAMA + 0xC0000
        buf = overlay.new_buffer()
        overlay.draw_text(buf, 1, 1, line1, bpp=bpp, color=color1)
        if line2:
            overlay.draw_text(buf, 1, 28 if h >= 240 else 3, line2, bpp=bpp, color=color2)
        self.c.write_mem(ovl_base, bytes(buf))
        cfg = overlay.OverlayCfg(enable=True, bpp=bpp, key=0, cmap=cmap, base=ovl_base, y0=y0, h=h, replay=replay)
        for a, v in cfg.csr_words().items():
            self.c.wr(a, v)
        self.c.wr("OVL_STATUS", 0)
        self.stage_state["ovl_cfg"] = cfg
        self.stage_state["ovl_on"] = True

    def _run_stage_c(self):
        from cracmodel import image
        import crac_uart
        self.quiesce()
        self.c.parked = False
        self.c.burst([("FB0_BASE", FB0_DEFAULT), ("FB1_BASE", FB1_DEFAULT)])
        img = image.stage_c_scene(spin=True, tiled=True)
        self.c.upload_scene_v2(img)
        self.opts = {"tiled": True, "screendoor": True, "mipmap": True, "scroll": False, "softh": False}
        self._apply_stage_c_opts()
        self.c.wr("GEOM_CTRL", 0x3)
        self.mode = "demo"
        self.msg = "live Stage C: tiled=1 mip=1 screendoor=1 (no UV scroll)"

    def _apply_stage_c_opts(self):
        from cracmodel import image
        o = self.opts
        self.c.wr("SCREENDOOR", image.STAGE_C_SCREENDOOR if o.get("screendoor", True) else 0)
        self.c.wr("MIP_CTRL", image.STAGE_C_MIP_CFG if o.get("mipmap", True) else 0)
        self.c.set_raster_opt(tex_tiled=o.get("tiled", True))
        self.c.set_disp_opt(soft_h=o.get("softh", False))
        self.c.wr("ANIM_TEX_SCROLL", 1)
        self.c.wr("ANIM_CTRL", 0x18)
        self.c.wr("ANIM_CTRL", 0x08 if o.get("scroll", False) else 0)
        self.msg = "Stage C: " + " ".join(f"{k}={int(v)}" for k, v in o.items())

    def _run_stage_d(self):
        from cracmodel import display
        self.quiesce()
        self.c.parked = False
        self.c.burst([("FB0_BASE", FB0_DEFAULT), ("FB1_BASE", FB1_DEFAULT)])
        # Exercise Copy/Fill DMA + show spinning combo with 1bpp overlay HUD
        self.c.wr("COPY_SRC", 0xA55A_3CC3)
        self.c.wr("COPY_DST", RAMA + 0x95000)
        self.c.wr("COPY_LEN", 4096)
        self.c.wr("COPY_CTRL", 0xB)
        t0 = time.monotonic()
        while ((self.c.rd("COPY_CTRL") >> 2) & 1) and (time.monotonic() - t0 < 2.0):
            pass
        self.st = {"model": "combo", "shader": "fog", "ramp": 4, "color": "blue", "spin": True}
        self.c.upload_image(demo_image(self.deck, self.st), spin_en=True)
        self._set_overlay_hud("CRAC STAGE D: CMD_PROC + DMA", "1=OVL HUD  2=PONG  3=256KB DMA",
                              bpp=1, cmap=(0, 3, 0, 7), y0=0, h=48, replay=False)
        self.mode = "demo"
        self.msg = "live Stage D: DMA 4KB OK + 1bpp HUD (1=ovl, 2=Pong, 3=DMA)"

    def _stage_d_action(self, arg):
        import crac_game
        from cracmodel import display
        if arg == "pong":
            self.quiesce()
            self.c.parked = False
            self.c.burst([("FB0_BASE", FB0_DEFAULT), ("FB1_BASE", FB1_DEFAULT)])
            self.c.write_palette(display.DEFAULT_PALETTE)
            sub = crac_game.RingSubmitter(crac_game.UartTransport(self.c), rb_base=RAMA + 0x9F000, size_log2=12)
            sub.init_cp()
            g = crac_game.PongGame()
            for i in range(18):
                g.step(pad_up=(i % 6 < 3), pad_down=(i % 6 >= 3))
                sub.submit(g.build_frame_packets(first_frame=(i == 0)), wait_fence=True)
            self.c.wr("CTRL", 0x00FF_0034)
            self._set_overlay_hud("CRAC STAGE D: CMD_PROC PONG", f"18 FRAMES VIA RING ({sub.fence_id} FENCES)",
                                  bpp=1, cmap=(0, 3, 0, 7), y0=0, h=48, replay=False)
            self.mode = "static"
            self.msg = f"cmd_proc Pong rendered 18 frames (fences={sub.fence_id})"
        elif arg == "dma":
            t0 = time.monotonic()
            for src, dst, fill in ((0xCAFE_BEEF, RAMA + 0x100000, 1),
                                   (RAMA + 0x100000, 0x1900000, 0),
                                   (0x1900000, RAMA + 0x140000, 0)):
                self.c.wr("COPY_SRC", src); self.c.wr("COPY_DST", dst)
                self.c.wr("COPY_LEN", 262144); self.c.wr("COPY_CTRL", 0x8 | (fill << 1) | 1)
                while (self.c.rd("COPY_CTRL") >> 2) & 1:
                    pass
            self.msg = f"Copy DMA: filled/copied 256 KB RAM A<->B in {time.monotonic() - t0:.2f} s"

    def _run_story_lm(self):
        import story_model
        m = story_model.build()
        for off, blob in m.image().items():
            self.c.write_mem(RAMA + off, blob)
        v = len(m.vocab)
        c1, c2 = m.vocab.index(story_model.PHRASE[0]), m.vocab.index(story_model.PHRASE[1])
        gen = [story_model.PHRASE[0], story_model.PHRASE[1]]
        for _ in range(story_model.N_TOKENS):
            for idx_c, dst_off in ((c1, 0), (c2, story_model.EMB)):
                self.c.wr("COPY_SRC", RAMA + story_model.E_OFF + idx_c * story_model.EMB)
                self.c.wr("COPY_DST", RAMA + story_model.X_OFF + dst_off)
                self.c.wr("COPY_LEN", story_model.EMB)
                self.c.wr("COPY_CTRL", 0x9)
                while (self.c.rd("COPY_CTRL") >> 2) & 1:
                    pass
            self.c.wr("MAC_WBASE", RAMA + story_model.W1_OFF); self.c.wr("MAC_XBASE", RAMA + story_model.X_OFF)
            self.c.wr("MAC_YBASE", RAMA + story_model.Y1_OFF)
            self.c.wr("MAC_DIMS", ((2 * story_model.EMB) << 16) | story_model.HID); self.c.wr("MAC_STRIDE", 0)
            self.c.wr("MAC_CTRL", 0x9)
            while (self.c.rd("MAC_CTRL") >> 2) & 1:
                pass
            y1 = np.frombuffer(self.c.read_mem(RAMA + story_model.Y1_OFF, 4 * story_model.HID), dtype="<i4")
            h = np.clip(y1 >> story_model.SHIFT, 0, 127).astype(np.int8)
            self.c.write_mem(RAMA + story_model.H_OFF, h.tobytes())
            self.c.wr("MAC_WBASE", RAMA + story_model.W2_OFF); self.c.wr("MAC_XBASE", RAMA + story_model.H_OFF)
            self.c.wr("MAC_YBASE", RAMA + story_model.Y2_OFF)
            self.c.wr("MAC_DIMS", (story_model.HID << 16) | v); self.c.wr("MAC_STRIDE", 0)
            self.c.wr("MAC_CTRL", 0x9)
            while (self.c.rd("MAC_CTRL") >> 2) & 1:
                pass
            logits = np.frombuffer(self.c.read_mem(RAMA + story_model.Y2_OFF, 4 * v), dtype="<i4")
            nxt = int(np.argmax(logits))
            gen.append(m.vocab[nxt])
            c1, c2 = c2, nxt
        return "".join(gen)

    def _run_mandel(self, mt=True, zoom=0):
        from cracmodel import compute
        if "mprog" not in self.stage_state:
            self.stage_state["mprog"] = compute.build_mandelbrot_kernel()
        mprog = self.stage_state["mprog"]
        self.c.wr("COMP_PIDX", 0)
        for ins in mprog:
            self.c.wr("COMP_PDATA", ins & 0xFFFF)
        views = [(-0x2000, -0x1800, 0x3000), (-0x1400, -0x0600, 0x0A00), (-0x1180, -0x0380, 0x0300)]
        x0, y0, span = views[zoom % len(views)]
        mw, mh = 160, 120
        dx, dy = span // mw, span // mh
        out_addr = RAMA + 0xB8000
        self.c.wr("PERF_CTRL", 0x3)
        self.c.wr("COMP_GRID", (mh << 16) | mw)
        self.c.wr("COMP_BASE0", out_addr); self.c.wr("COMP_BASE1", out_addr)
        self.c.wr("COMP_ARG01", ((y0 & 0xFFFF) << 16) | (x0 & 0xFFFF))
        self.c.wr("COMP_ARG23", ((dy & 0xFFFF) << 16) | (dx & 0xFFFF))
        self.c.wr("COMP_CTRL", 0xD if mt else 0x5)
        while (self.c.rd("COMP_CTRL") >> 1) & 1:
            time.sleep(0.001)
        cyc = self.c.rd("PERF_SHADER_BUSY")
        self.c.wr("PERF_CTRL", 0x2)
        return out_addr, cyc

    def _run_stage_e(self, run_lm=True):
        from cracmodel import display
        self.quiesce()
        self.c.parked = False
        self.c.burst([("FB0_BASE", FB0_DEFAULT), ("FB1_BASE", FB0_DEFAULT)])
        z = self.stage_state["mandel_zoom"]
        out_addr, cyc = self._run_mandel(mt=True, zoom=z)
        got = self.c.read_mem(out_addr, 160 * 120)
        arr = np.frombuffer(got, dtype=np.uint8).reshape(120, 160)
        idx = np.repeat(np.repeat(arr, 2, axis=0), 2, axis=1) & 0xF
        packed = ((idx[:, 0::2] | (idx[:, 1::2] << 4)).astype(np.uint8)).tobytes()
        for y in range(240):
            self.c.write_mem(FB0_DEFAULT + y * 256, packed[y * 160:(y + 1) * 160])
        pal_names = ["ocean_444", "sunset_444", "cool_warm_444", "studio_444"]
        pname = pal_names[self.stage_state["mandel_pal"] % len(pal_names)]
        self.c.write_palette_12(display.PALETTES_444[pname])
        self.c.reveal()                           # Mandelbrot is complete in FB0: show it while the LM runs
        phrase = self._run_story_lm() if run_lm else self.stage_state.get("phrase", "HELLO CRAC GPU.")
        self.stage_state["phrase"] = phrase
        self._set_overlay_hud("CRAC STAGE E: 2T COMPUTE + AI", f"TENSOR LM: {phrase}",
                              bpp=1, cmap=(0, 15, 0, 15), y0=0, h=48, replay=False)
        self.c.wr("CTRL", 0x00FF_0034)
        self.mode = "static"
        self.msg = f"Stage E: 2T Mandelbrot ({cyc} clk) + LM '{phrase}' ({pname})"

    def _stage_e_action(self, arg):
        from cracmodel import display
        if arg == "bench":
            _, c1 = self._run_mandel(mt=False, zoom=self.stage_state["mandel_zoom"])
            _, c2 = self._run_mandel(mt=True, zoom=self.stage_state["mandel_zoom"])
            self.msg = f"Mandelbrot 1T={c1} clk vs 2T={c2} clk ({c1 / max(c2, 1):.2f}x speedup)"
        elif arg == "zoom":
            self.stage_state["mandel_zoom"] = (self.stage_state["mandel_zoom"] + 1) % 3
            self._run_stage_e(run_lm=False)
        elif arg == "pal":
            self.stage_state["mandel_pal"] = (self.stage_state["mandel_pal"] + 1) % 4
            pal_names = ["ocean_444", "sunset_444", "cool_warm_444", "studio_444"]
            pname = pal_names[self.stage_state["mandel_pal"]]
            self.c.write_palette_12(display.PALETTES_444[pname])
            self.msg = f"Mandelbrot palette: {pname}"
        elif arg == "lm":
            t0 = time.monotonic()
            phrase = self._run_story_lm()
            self.msg = f"Tensor Story LM generated '{phrase}' in {time.monotonic() - t0:.2f} s"

    def _run_stage_f(self, full=False):
        import math, rt_render
        self.quiesce()
        self.c.parked = False
        self.c.burst([("FB0_BASE", FB0_DEFAULT), ("FB1_BASE", FB0_DEFAULT)])
        az = math.radians(self.stage_state["rt_az"])
        cam_pos = (int(round(-6200 * math.sin(az))), 2600, int(round(600 - 6200 * math.cos(az))))
        scene = rt_render.build_scene("demo", cam_pos=cam_pos)
        if not full:
            # Fill background to sky index 15 cleanly via copy DMA before fast 160x120 center trace
            self.c.wr("COPY_SRC", 0xFFFF_FFFF); self.c.wr("COPY_DST", FB0_DEFAULT)
            self.c.wr("COPY_LEN", 240 * 256); self.c.wr("COPY_CTRL", 0xB)
            while (self.c.rd("COPY_CTRL") >> 2) & 1:
                pass
            self.c.reveal()                       # sky is filled: let the preview trace appear progressively
            hw = rt_render.drive_rt_frame(self.c, scene, x0=80, y0=60, w=160, h=120, readback=False, poll_sleep=0.002)
            label = f"160x120 preview az={self.stage_state['rt_az']}deg"
        else:
            hw = rt_render.drive_rt_frame(self.c, scene, readback=False, poll_sleep=0.002)
            label = f"320x240 full az={self.stage_state['rt_az']}deg"
        self._set_overlay_hud("CRAC STAGE F: BVH2 RAY TRACING", "1=FULL 320X240  2/3=ORBIT  4=HUD",
                              bpp=2, cmap=(0, 3, 0, 7), y0=0, h=240, replay=True, color1=1, color2=3)
        self.c.wr("CTRL", 0x00FF_0034)
        self.mode = "static"
        self.msg = f"Stage F RT ({label}): {hw['elapsed_s']:.2f} s, ovf={hw['ovf']}"

    def _stage_f_action(self, arg):
        if arg == "full":
            self._run_stage_f(full=True)
        elif arg == "left":
            self.stage_state["rt_az"] -= 25
            self._run_stage_f(full=False)
        elif arg == "right":
            self.stage_state["rt_az"] += 25
            self._run_stage_f(full=False)

    def upload_demo(self):
        from cracmodel import display
        sc = self.st.get("scene")
        if sc == "stage_c":
            self._run_stage_c(); return
        if sc == "stage_d":
            self._run_stage_d(); return
        if sc == "stage_e":
            self._run_stage_e(); return
        if sc == "stage_f":
            self._run_stage_f(full=False); return
        self.c.parked = False
        self.c.burst([("FB0_BASE", FB0_DEFAULT), ("FB1_BASE", FB1_DEFAULT)])
        img = demo_image(self.deck, self.st)
        # every live demo sets RASTER_OPT itself: leaving Stage C must not keep the tiled texture layout
        self.c.set_raster_opt(bayer2=self.opts.get("dither2x2", False), tex_jitter=self.opts.get("jitter", False))
        t = time.time()
        if self.st.get("scene"):
            self.c.upload_scene_v2(img)
        else:
            self.c.upload_image(img, spin_en=self.st.get("spin", True))
        # full-screen demo: spin + pad (zoom and turning are safe: the whole frame is redrawn)
        self.c.wr("GEOM_CTRL", 0x2 | int(bool(self.st.get("spin", True))))
        if self.st.get("pal12"):
            self.c.write_palette_12(display.PALETTES_444[self.st["pal12"]])
        else:
            for k in range(16):
                self.c.wr(self.cu.REGS["PALETTE_LO0"] + 4 * k, 0)
        self.c.set_disp_opt(soft_h=bool(self.st.get("softh", False)))
        self.mode = "demo"
        what = self.st.get("scene") or Path(str(self.st.get("model", "torus"))).name
        self.msg = f"live: {what} shader={self.st.get('shader', 'off')} ramp={self.st.get('ramp', 4)}" \
                   f"{' flat' if self.st.get('flat') else ''}  ({time.time() - t:.2f} s)"

    def action(self, act):
        kind, _, arg = str(act).partition(":")
        st = self.st
        if kind == "model":
            st.pop("scene", None); st.pop("pal12", None); st.pop("dither", None); st.pop("softh", None)
            if arg in self.deck.get("models", {}):
                self.st = {"model": arg, "spin": st.get("spin", True)}
            else:
                st["model"] = arg
            self.upload_demo()
        elif kind == "smooth_suzanne":
            st.pop("scene", None)
            st.update({"model": "../assets/models/suzanne.obj", "shader": "off", "ramp": 16,
                       "pal12": "studio_444", "dither": False, "softh": True, "flat": False})
            self.upload_demo()
        elif kind == "scene":
            st["scene"] = arg; self.upload_demo()
        elif kind == "stage_d":
            self._stage_d_action(arg)
        elif kind == "stage_e":
            self._stage_e_action(arg)
        elif kind == "stage_f":
            self._stage_f_action(arg)
        elif kind == "shader":
            if st.pop("scene", None):
                st.setdefault("model", "icosphere")
            st["shader"] = SHADER_CYCLE[(SHADER_CYCLE.index(st.get("shader", "off")) + 1) % len(SHADER_CYCLE)] \
                if arg in ("", "next") else arg
            self.upload_demo()
        elif kind == "ramp":
            if st.get("scene") == "flat_vs_gouraud":      # torus pair: 16 <-> 4 shades
                st["ramp"] = 4 if int(st.get("ramp", 4)) == 16 else 16
                self.upload_demo()
                return
            n, _, pal = arg.partition(":")
            if st.pop("scene", None):
                st.setdefault("model", "icosphere")
            st["ramp"] = int(n); st["palette"] = pal or None; self.upload_demo()
        elif kind == "flat":
            if st.pop("scene", None):
                st.setdefault("model", "icosphere")
            st["flat"] = not st.get("flat", False); self.upload_demo()
        elif kind == "spin":
            st["spin"] = not st.get("spin", True)
            self.c.wr("GEOM_CTRL", (self.c.rd("GEOM_CTRL") & ~1) | int(st["spin"]))
            self.msg = f"spin {'on' if st['spin'] else 'off'}"
        elif kind == "toggle":
            if arg == "ovl":
                cfg = self.stage_state.get("ovl_cfg")
                if cfg is not None:
                    self.stage_state["ovl_on"] = not self.stage_state["ovl_on"]
                    cw = cfg.ctrl_word()
                    self.c.wr("OVL_CTRL", cw if self.stage_state["ovl_on"] else (cw & ~1))
                    self.msg = f"overlay HUD {'ON' if self.stage_state['ovl_on'] else 'OFF'}"
                return
            self.opts[arg] = not self.opts.get(arg, False)
            if self.st.get("scene") == "stage_c":
                self._apply_stage_c_opts(); return
            o = self.opts
            self.c.set_raster_opt(bayer2=o.get("dither2x2", False), tex_jitter=o.get("jitter", False))
            self.c.set_disp_opt(scanlines=o.get("scanlines", False), soft_h=o.get("softh", False))
            self.msg = "options: " + (", ".join(k for k, v in o.items() if v) or "all off")
        else:
            self.msg = f"unknown action {act!r}"

    # -- navigation
    def show(self, i):
        self.cur, self.black = i, False
        s = self.slides[i]
        if s.get("hybrid"):
            self.show_hybrid(i)
        elif s["kind"] == "demo":
            # Demo slides render into the shared FB0/FB1_DEFAULT buffers, which still hold the last demo's
            # frame (or a hybrid model drawn while draining). Keep the screen black until a fresh frame is up.
            # quiesce() drains a hybrid slide into its own buffers: every demo handler then points
            # FB0/FB1_BASE at the defaults explicitly, so no parked restore is needed here.
            self.hybrid_on = False
            self.c.parked = False
            self.c.blank()
            try:
                self.quiesce()
                self.st = dict(s["demo"])
                self.opts = {"dither2x2": self.st.get("dither2x2", False)}
                self.upload_demo()
                self._reveal_when_ready()
            finally:
                self.c.reveal()
        else:
            self.show_static(i)
            self.msg = f"static slide @ {self.static[i][0]:#x}"

    def _reveal_when_ready(self, timeout=3.0):
        """If the raster is running, wait for one new frame plus two vsyncs (it is then the front buffer)."""
        c = self.c
        if not c.blanked or self.args.dry_run or not (c.rd("CTRL") & 1):
            c.reveal()
            return
        t = time.time()
        f0 = c.rd("FRAME_COUNT")
        while c.rd("FRAME_COUNT") == f0 and time.time() - t < timeout:
            time.sleep(0.003)
        v0 = c.rd("VSYNC_COUNT")
        while ((c.rd("VSYNC_COUNT") - v0) & 0xFFFFFFFF) < 2 and time.time() - t < timeout:
            time.sleep(0.003)
        c.reveal()

    def toggle_black(self):
        self.black = not self.black
        if self.black:
            self.c.burst([(self.cu.REGS["PALETTE0"] + 4 * k, 0) for k in range(16)])
            self.msg = "black (b again to restore)"
        else:
            self.show(self.cur)

    def fps(self):
        c = self.c
        f0, v0 = c.rd("FRAME_COUNT"), c.rd("VSYNC_COUNT")
        time.sleep(1.0)
        f1, v1 = c.rd("FRAME_COUNT"), c.rd("VSYNC_COUNT")
        self.msg = f"fps {60.0 * (f1 - f0) / max(v1 - v0, 1):.1f}  underruns {c.rd('UNDERRUN_COUNT')}"

    def screen(self):
        s, n = self.slides[self.cur], len(self.slides)
        limit = int(self.deck["deck"].get("limit_secs", 900))
        plan = sum(x["secs"] for x in self.slides[:self.cur])
        lines = ["\033[2J\033[H" if not self.args.no_clear else "",
                 f"CRAC slides  [{self.cur + 1}/{n}]  {s['presenter']}  ({s['kind']}, {s['secs']} s)"]
        if self.t0:
            el = time.time() - self.t0
            d = el - plan
            lines.append(f"elapsed {int(el) // 60}:{int(el) % 60:02d}   plan {plan // 60}:{plan % 60:02d}"
                         f"   {'behind' if d > 0 else 'ahead'} {abs(int(d))} s   hard stop {limit // 60}:00")
        else:
            lines.append("timer starts when you leave slide 1 (t = restart)")
        lines += ["", f"  {s['title']}", ""]
        if s["notes"]:
            lines += ["NOTES: " + s["notes"], ""]
        if s["keys"]:
            lines.append("KEYS:  " + "   ".join(f"{k}={v}" for k, v in s["keys"].items()))
        if self.cur + 1 < n:
            nx = self.slides[self.cur + 1]
            lines.append(f"NEXT:  [{self.cur + 2}] {nx['title']}  ({nx['presenter']})")
        lines += ["", f"> {self.msg}", "keys: ->/space/PgDn next  <-/PgUp back  1-9 actions  f fps  b black"
                                          "  r redo  g jump  t timer  q quit"]
        print("\n".join(lines), flush=True)

    def run(self):
        print("connecting / preloading ...")
        self.preload()
        self.show(0)
        while True:
            self.screen()
            k = getkey()
            try:
                if k in ("right", "pgdn", " ", "n", "down"):
                    if self.cur + 1 < len(self.slides):
                        if self.cur == 0 and self.t0 is None:
                            self.t0 = time.time()
                        self.show(self.cur + 1)
                elif k in ("left", "pgup", "p", "up"):
                    if self.cur > 0:
                        self.show(self.cur - 1)
                elif k in ("q", "\x03"):
                    break
                elif k == "r":
                    self.show(self.cur)
                elif k == "b":
                    self.toggle_black()
                elif k == "f":
                    self.fps()
                elif k == "t":
                    self.t0 = time.time()
                elif k == "g":
                    num = input("\njump to slide #: ").strip()
                    if num.isdigit() and 1 <= int(num) <= len(self.slides):
                        self.show(int(num) - 1)
                elif k in self.slides[self.cur]["keys"]:
                    if self.slides[self.cur]["kind"] == "demo" or self.slides[self.cur].get("hybrid"):
                        self.action(self.slides[self.cur]["keys"][k])
            except (IOError, OSError, TimeoutError) as e:
                self.msg = f"ERROR {e}: reconnecting; press r to redo the slide"
                try:
                    self.c.s.close()
                except Exception:                                # noqa: BLE001
                    pass
                time.sleep(0.5)
                try:
                    self.c, self.cu = make_board(self.args.port, self.args.dry_run)
                    self.mode = "demo"
                except Exception as e2:                          # noqa: BLE001
                    self.msg += f" (reconnect failed: {e2})"


def getkey():
    """One keypress; arrows/PgUp/PgDn as names. Works in Linux/macOS terminals and Windows consoles."""
    if os.name == "nt":
        import msvcrt
        ch = msvcrt.getwch()
        if ch in ("\x00", "\xe0"):
            return {"M": "right", "K": "left", "Q": "pgdn", "I": "pgup", "P": "down", "H": "up"}.get(msvcrt.getwch(), "")
        return ch
    import select
    import termios
    import tty
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    try:
        tty.setraw(fd)
        ch = os.read(fd, 1).decode(errors="ignore")
        if ch == "\x1b":
            seq = ""
            while select.select([fd], [], [], 0.05)[0] and len(seq) < 4:
                seq += os.read(fd, 1).decode(errors="ignore")
            return {"[C": "right", "[D": "left", "[6~": "pgdn", "[5~": "pgup", "[B": "down", "[A": "up"}.get(seq, "")
        return ch
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)


# ----------------------------------------------------------------------------------------------- main
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["check", "build", "present"])
    ap.add_argument("deck", nargs="?", default=str(HERE / "deck.toml"))
    ap.add_argument("-p", "--port", default="/dev/ttyUSB1")
    ap.add_argument("--rgb444", action="store_true",
                    help="12-bit palette for static slides (FPGA build only; default RGB222 = the ASIC's output)")
    ap.add_argument("--no-stills", action="store_true", help="build: skip golden-model stills for demo slides")
    ap.add_argument("--pdf-pixel", action="store_true", help="build: PDF pages = the chip render, 4x nearest")
    ap.add_argument("--no-preload", action="store_true", help="present: slides already in PSRAM (same power-up)")
    ap.add_argument("--dry-run", action="store_true", help="present: no board, fake acks")
    ap.add_argument("--no-clear", action="store_true", help="present: don't clear the terminal")
    a = ap.parse_args(argv)
    deck = load_deck(Path(a.deck).resolve())
    if a.cmd == "check":
        cmd_check(deck)
    elif a.cmd == "build":
        cmd_build(deck, a)
    else:
        Show(deck, a).run()


if __name__ == "__main__":
    main()
