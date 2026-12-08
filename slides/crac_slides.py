#!/usr/bin/env python3
"""CRAC live presentation builder, golden-model previewer, and UART presenter.

Subcommands:
  python3 slides/crac_slides.py check   [slides/deck.toml]
  python3 slides/crac_slides.py build   [slides/deck.toml] [--rgb444] [--pdf-pixel] [--out-dir DIR]
  python3 slides/crac_slides.py present [slides/deck.toml] [--dry-run | -p PORT] [--no-preload] [--rgb444]
"""
import argparse
import copy
import json
import math
import struct
import sys
import time
import tomllib
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
for _p in (str(HERE), str(REPO / "model"), str(REPO / "tools")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import crac_models
import crac_tex

# Hardware constants (Stage A + B baseline memory map, no RTL changes)
W, H = 320, 240
FB_STRIDE = 256
FB_BYTES = H * FB_STRIDE          # 61,440 B (0x0F000)
SLIDE_FB_STRIDE = 0x10000         # 64 KiB aligned per framebuffer copy
SLIDE_FB_POOL_BASE = 0x1100000    # PSRAM A + 1 MiB .. + 7 MiB (96 x 64 KiB slots)
MAX_SLIDE_COPIES = 96

RAMA = 0x1000000
RAMB = 0x1800000
FB0_DEFAULT = RAMA + 0x00000
FB1_DEFAULT = RAMA + 0x10000
Z_DEFAULT = RAMA + 0x20000
TABLE0_DEFAULT = RAMA + 0x3E000
TABLE1_DEFAULT = RAMA + 0x3E200
MODEL_DEFAULT = RAMA + 0x40000
EOF_SENTINEL = RAMA + 0x80000

CTRL_STATIC = 0x00FF0004   # scanout_en=1, run=0, geom_en=0
CTRL_HYBRID = 0x00FF0425   # run=1, scanout_en=1, clear_c=0, clear_z=1, geom_en=1, clear_z=0xFF
CTRL_DEMO   = 0x00FF0435   # run=1, scanout_en=1, clear_c=1, clear_z=1, geom_en=1, clear_z=0xFF

# 4-shade RGB222 ramps (index 0 of grey is exact black 0x00 for hybrid live boxes)
RAMPS = {
    "grey":   [0x00, 0x15, 0x2A, 0x3F],
    "red":    [0x10, 0x20, 0x30, 0x35],
    "gold":   [0x14, 0x28, 0x3C, 0x3E],
    "blue":   [0x01, 0x06, 0x0B, 0x1F],
    "green":  [0x04, 0x08, 0x0C, 0x1D],
    "cyan":   [0x05, 0x0A, 0x0F, 0x2F],
    "cream":  [0x15, 0x29, 0x3E, 0x3F],
    "purple": [0x11, 0x22, 0x33, 0x3B],
}
DEFAULT_RAMPS = ["grey", "red", "gold", "blue"]


@dataclass
class SlideCanvas:
    """Thin wrapper holding a PIL Image so callers can access .im or pass directly to to_index."""
    im: Image.Image


def code6_to_rgb(code: int) -> tuple[int, int, int]:
    return (((code >> 4) & 3) * 85, ((code >> 2) & 3) * 85, (code & 3) * 85)


def rgb_to_code6(rgb) -> int:
    r, g, b = rgb
    return ((min(3, (int(r) + 42) // 85) << 4)
            | (min(3, (int(g) + 42) // 85) << 2)
            | min(3, (int(b) + 42) // 85))


def rgb_to_code12(rgb) -> int:
    r, g, b = rgb
    return ((min(15, (int(r) + 8) // 17) << 8)
            | (min(15, (int(g) + 8) // 17) << 4)
            | min(15, (int(b) + 8) // 17))


def load_deck(path) -> dict:
    """Load and normalize a CRAC presentation TOML deck."""
    p = Path(path).resolve()
    with p.open("rb") as f:
        data = tomllib.load(f)
    deck = copy.deepcopy(data)
    deck.setdefault("deck", {})
    deck["_dir"] = p.parent
    deck["_path"] = p
    for i, s in enumerate(deck.get("slide", [])):
        s.setdefault("kind", "demo" if "demo" in s else "static")
        s["hybrid"] = bool(s.get("model3d") and s["kind"] in ("title", "static"))
        for k, v in dict(
            id=f"s{i + 1:02d}", title="", bullets=[], secs=60,
            presenter="", notes="", keys={},
        ).items():
            s.setdefault(k, v)
    return deck


def deck_out_dir(deck: dict, override=None) -> Path:
    """Per-deck isolated output directory so building the gallery never overwrites the main deck."""
    if override is not None:
        return Path(override)
    base = Path(deck.get("_dir", HERE))
    custom = deck.get("deck", {}).get("out_dir")
    if custom:
        p = Path(custom)
        return p if p.is_absolute() else (base / p)
    stem = Path(deck.get("_path", base / "deck.toml")).stem
    return base / "out" / stem


def asset(deck: dict, rel: str) -> Path:
    """Resolve an asset path relative to the deck directory (or repo root for assets/...)."""
    p = Path(rel)
    if p.is_absolute():
        return p
    base = Path(deck.get("_dir", HERE))
    cand = base / p
    if cand.exists():
        return cand
    repo_cand = REPO / p
    if repo_cand.exists():
        return repo_cand
    return cand


def find_fonts(deck=None) -> dict:
    """Locate crisp TrueType fonts (regular, bold, mono) with clean fallback."""
    roots = [
        Path("/usr/share/fonts/TTF"),
        Path("/usr/share/fonts/truetype/dejavu"),
        Path("/usr/share/fonts/dejavu"),
        Path("/usr/share/fonts/truetype/liberation"),
    ]
    found = {}
    for key, names in [
        ("reg", ("DejaVuSans.ttf", "LiberationSans-Regular.ttf", "Arial.ttf")),
        ("bold", ("DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf", "Arialbd.ttf")),
        ("mono", ("DejaVuSansMono.ttf", "DejaVuSansMono-Bold.ttf", "LiberationMono-Regular.ttf")),
    ]:
        for name in names:
            for root in roots:
                p = root / name
                if p.is_file():
                    found[key] = str(p)
                    break
            if key in found:
                break
    return found


def _font(fonts: dict, key: str, size: int):
    p = fonts.get(key) or fonts.get("reg")
    if p:
        try:
            return ImageFont.truetype(p, max(6, int(round(size))))
        except OSError:
            pass
    return ImageFont.load_default()


def slide_palette(s: dict) -> list[int]:
    """Return 16 RGB222 integer codes (0..63) for slide s."""
    if s.get("palette6"):
        return [int(c) & 0x3F for c in s["palette6"][:16]]
    ramps = s.get("ramps") or DEFAULT_RAMPS
    codes = []
    for name in ramps[:4]:
        codes.extend(RAMPS.get(name, RAMPS["grey"]))
    while len(codes) < 16:
        codes.append(0)
    return codes[:16]


def model_box(s: dict) -> tuple[int, int, int, int]:
    """Return (x0, y0, x1, y1) live 3D region on the 320x240 framebuffer."""
    m = s.get("model3d") or {}
    b = m.get("box")
    if b and len(b) == 4:
        x, y, w, h = (int(v) for v in b)
        return (x, y, x + w, y + h)
    if s.get("kind") == "title":
        return (10, 4, 310, 96)
    if s.get("bullets"):
        split = float(s.get("split", 0.55))
        x0 = int(math.floor(10 + 300 * split))
        return (x0, 33, 310, 224)
    return (10, 33, 310, 224)


def _wrap_text(draw: ImageDraw.ImageDraw, text: str, font, max_w: int) -> list[str]:
    words = text.split()
    if not words:
        return [""]
    lines, cur = [], words[0]
    for w in words[1:]:
        cand = cur + " " + w
        if draw.textlength(cand, font=font) <= max_w:
            cur = cand
        else:
            lines.append(cur)
            cur = w
    lines.append(cur)
    return lines


def _fit_image(im: Image.Image, max_w: int, max_h: int, nearest=False) -> Image.Image:
    iw, ih = im.size
    if iw <= 0 or ih <= 0 or max_w <= 0 or max_h <= 0:
        return im
    ratio = min(max_w / iw, max_h / ih)
    nw, nh = max(1, int(round(iw * ratio))), max(1, int(round(ih * ratio)))
    resample = Image.Resampling.NEAREST if nearest else Image.Resampling.LANCZOS
    return im.resize((nw, nh), resample)


def _paste_still(im: Image.Image, still, box_px: tuple[int, int, int, int], nearest=False):
    x0, y0, x1, y1 = box_px
    bw, bh = max(1, x1 - x0), max(1, y1 - y0)
    if isinstance(still, np.ndarray):
        src = Image.fromarray(still.astype(np.uint8), mode="RGB")
        # If still is a full 320x240 framebuffer and box is a sub-box, crop the box region
        if still.shape[:2] == (H, W) and (bw < im.width or bh < im.height):
            sc_x, sc_y = im.width / W, im.height / H
            cx0, cy0 = int(round(x0 / sc_x)), int(round(y0 / sc_y))
            cx1, cy1 = int(round(x1 / sc_x)), int(round(y1 / sc_y))
            crop = src.crop((cx0, cy0, cx1, cy1)).resize((bw, bh), Image.Resampling.NEAREST)
            im.paste(crop, (x0, y0))
            return
    elif isinstance(still, (str, Path)):
        src = Image.open(still).convert("RGB")
    elif isinstance(still, Image.Image):
        src = still.convert("RGB")
    else:
        return
    fitted = _fit_image(src, bw, bh, nearest=nearest)
    ox = x0 + (bw - fitted.width) // 2
    oy = y0 + (bh - fitted.height) // 2
    im.paste(fitted, (ox, oy))


def draw_slide(deck: dict, fonts: dict, i: int, scale: int = 1, hires: bool = False,
               bits: int = 2, still=None) -> SlideCanvas:
    """Render slide i into a 320*scale x 240*scale RGB image (SlideCanvas)."""
    s = deck["slide"][i]
    n_slides = len(deck["slide"])
    sc = max(1, int(scale))
    cw, ch = W * sc, H * sc
    im = Image.new("RGB", (cw, ch), (0, 0, 0))
    d = ImageDraw.Draw(im)

    # Palette-aligned colors (quantize cleanly to default grey/red/gold/blue RGB222 ramps)
    C_BG = (0, 0, 0)
    C_DARK = (85, 85, 85)
    C_MUTED = (170, 170, 170)
    C_WHITE = (255, 255, 255)
    C_RED = (255, 0, 0)
    C_CRIMSON = (170, 0, 0)
    C_GOLD = (255, 255, 0)
    C_CREAM = (255, 255, 170)
    C_BLUE = (0, 170, 255)
    C_CYAN = (85, 255, 255)
    C_NAVY = (0, 0, 85)
    C_DARKBLUE = (0, 85, 170)

    def S(v):
        return int(round(v * sc))

    f_title = _font(fonts, "bold", 15 * sc)
    f_big = _font(fonts, "bold", 20 * sc)
    f_sub = _font(fonts, "reg", 10 * sc)
    f_sec = _font(fonts, "bold", 8 * sc)
    f_body = _font(fonts, "reg", 10 * sc)
    f_sub_b = _font(fonts, "reg", 9 * sc)
    f_small = _font(fonts, "reg", 8 * sc)
    f_tbl_h = _font(fonts, "bold", 7.8 * sc)
    f_tbl = _font(fonts, "reg", 7.8 * sc)

    kind = s.get("kind", "static")
    hybrid = bool(s.get("hybrid") or (s.get("model3d") and kind in ("title", "static")))

    # --- TITLE SLIDE ---
    if kind == "title":
        top_y = 104 if hybrid else 24
        if hybrid:
            bx0, by0, bx1, by1 = model_box(s)
            top_y = max(top_y, by1 + 6)
            if still is not None:
                _paste_still(im, still, (S(bx0), S(by0), S(bx1), S(by1)), nearest=True)
        else:
            d.rectangle((0, 0, cw - 1, S(4)), fill=C_CRIMSON)
            if s.get("image"):
                p = asset(deck, s["image"])
                if p.is_file():
                    bx = s.get("box") or [10, 10, 300, 88]
                    _paste_still(im, p, (S(bx[0]), S(bx[1]), S(bx[0] + bx[2]), S(bx[1] + bx[3])))
                    top_y = max(top_y, bx[1] + bx[3] + 6)

        y = S(top_y)
        d.rectangle((S(10), y, S(310), y + S(2)), fill=C_RED)
        y += S(6)
        for line in _wrap_text(d, s.get("title", ""), f_big, S(300)):
            d.text((S(12), y), line, font=f_big, fill=C_WHITE)
            y += S(22)
        if s.get("subtitle"):
            for line in _wrap_text(d, s["subtitle"], f_sub, S(296)):
                d.text((S(12), y), line, font=f_sub, fill=C_GOLD)
                y += S(13)
        if s.get("hero"):
            y += S(3)
            d.text((S(12), y), s["hero"], font=f_sub, fill=C_CYAN)
            y += S(13)
        y += S(4)
        for line in s.get("lines", []):
            d.text((S(12), y), line, font=f_small, fill=C_MUTED)
            y += S(11)
        # Footer
        d.rectangle((0, S(228), cw - 1, ch - 1), fill=C_NAVY)
        d.text((S(10), S(230)), f"CRAC GPU  |  ECE574", font=f_small, fill=C_CYAN)
        d.text((S(274), S(230)), f"{i + 1:02d}/{n_slides:02d}", font=f_small, fill=C_GOLD)
        # Ensure live box stays strictly black (index 0) on base render
        if hybrid and still is None:
            bx0, by0, bx1, by1 = model_box(s)
            d.rectangle((S(bx0), S(by0), S(bx1) - 1, S(by1) - 1), fill=C_BG)
        return SlideCanvas(im)

    # --- STANDARD HEADER (static, hybrid, demo-PDF) ---
    d.rectangle((0, 0, cw - 1, S(26)), fill=C_NAVY)
    d.rectangle((0, S(26), cw - 1, S(28)), fill=C_RED)
    title_x = S(8)
    sec = s.get("section", "")
    if sec:
        badge_w = int(d.textlength(sec.upper(), font=f_sec)) + S(8)
        d.rectangle((S(cw // sc - 6) - badge_w, S(6), S(cw // sc - 6), S(19)), fill=C_CRIMSON)
        d.text((S(cw // sc - 6) - badge_w + S(4), S(8)), sec.upper(), font=f_sec, fill=C_WHITE)
        max_title_w = cw - S(16) - badge_w
    else:
        max_title_w = cw - S(16)
    title_txt = s.get("title", "")
    # Auto-shrink title font (14 -> 10) so no header title clips next to the section badge
    t_sz = 14
    while t_sz > 10 and d.textlength(title_txt, font=_font(fonts, "bold", t_sz * sc)) > max_title_w:
        t_sz -= 1
    f_title = _font(fonts, "bold", t_sz * sc)
    while title_txt and d.textlength(title_txt, font=f_title) > max_title_w:
        title_txt = title_txt[:-1]
    d.text((title_x, S(5 + (14 - t_sz) * 0.45)), title_txt, font=f_title, fill=C_WHITE)

    # Footer bar (y=227..239) — never overlaps default model_box y=33..224
    d.rectangle((0, S(227), cw - 1, ch - 1), fill=C_NAVY)
    pres = s.get("presenter", "")
    foot_l = f"{pres}  |  {sec}" if (pres and sec) else (pres or sec or "CRAC GPU")
    d.text((S(8), S(229)), foot_l, font=f_small, fill=C_MUTED)
    d.text((S(284), S(229)), f"{i + 1:02d}/{n_slides:02d}", font=f_small, fill=C_GOLD)

    # Determine layout regions
    body_top = 33
    body_bot = 224
    has_hero = bool(s.get("hero"))
    hero_h = 18 if has_hero else 0
    content_bot = body_bot - hero_h

    def draw_bullets(x0_u, y0_u, x1_u, y1_u):
        y = S(y0_u)
        max_w = max(S(40), S(x1_u - x0_u - 10))
        for b in s.get("bullets", []):
            is_sub = b.startswith("- ") or b.startswith("  ")
            txt = b[2:].strip() if b.startswith("- ") else b.strip()
            fnt = f_sub_b if is_sub else f_body
            indent = S(12) if is_sub else S(4)
            col = C_CREAM if is_sub else C_WHITE
            bullet_col = C_BLUE if is_sub else C_GOLD
            lines = _wrap_text(d, txt, fnt, max(S(30), S(x1_u - x0_u) - indent - S(8)))
            if y + S(11) > S(y1_u):
                break
            d.rectangle((S(x0_u) + indent, y + S(4), S(x0_u) + indent + S(3), y + S(7)), fill=bullet_col)
            for li, line in enumerate(lines):
                if y + S(11) > S(y1_u):
                    break
                d.text((S(x0_u) + indent + S(7), y), line, font=fnt, fill=col)
                y += S(11 if is_sub else 12)
            y += S(3 if is_sub else 4)
        return y / sc

    # --- HYBRID SLIDE ---
    if hybrid:
        bx0, by0, bx1, by1 = model_box(s)
        # Anchor bullets strictly left of model_box when box is on the right
        if s.get("bullets") and bx0 > 60:
            draw_bullets(8, body_top, bx0 - 4, content_bot)
        elif s.get("bullets") and by0 > 60:
            draw_bullets(8, body_top, 312, by0 - 4)
        if has_hero:
            hx1 = (bx0 - 6) if bx0 > 60 else 312
            d.rectangle((S(8), S(content_bot + 2), S(hx1), S(body_bot - 1)), fill=C_DARKBLUE)
            htxt = s["hero"]
            max_hw = max(S(20), S(hx1 - 14))
            while htxt and d.textlength(htxt, font=f_small) > max_hw:
                htxt = htxt[:-1]
            d.text((S(11), S(content_bot + 5)), htxt, font=f_small, fill=C_GOLD)
        if still is not None:
            _paste_still(im, still, (S(bx0), S(by0), S(bx1), S(by1)), nearest=True)
        return SlideCanvas(im)

    # --- DEMO SLIDE (PDF / annotated view) ---
    if kind == "demo":
        split = float(s.get("split", 0.44))
        mid = int(round(10 + 300 * split))
        if s.get("bullets"):
            draw_bullets(8, body_top, mid - 4, content_bot)
        vis_box = (S(mid), S(body_top), S(312), S(content_bot))
        if still is not None:
            _paste_still(im, still, vis_box, nearest=True)
        else:
            d.rectangle(vis_box, outline=C_BLUE, width=max(1, sc))
            d.text((S(mid + 10), S(115)), "LIVE GPU DEMO", font=f_body, fill=C_GOLD)
        if has_hero:
            d.rectangle((S(8), S(content_bot + 2), S(312), S(body_bot - 1)), fill=C_DARKBLUE)
            d.text((S(12), S(content_bot + 5)), s["hero"], font=f_small, fill=C_GOLD)
        return SlideCanvas(im)

    # --- STATIC SLIDE (text + optional image / table / bars) ---
    has_vis = bool(s.get("image") or s.get("table") or s.get("bars"))
    layout = s.get("layout") or ("stack" if s.get("table") else "split")
    split = float(s.get("split", 0.50))

    if has_vis and s.get("bullets"):
        if layout == "stack":
            y_after = draw_bullets(8, body_top, 312, body_top + int((content_bot - body_top) * 0.45))
            vx0, vy0, vx1, vy1 = 8, int(max(body_top + 28, y_after + 2)), 312, content_bot
        else:
            mid = int(round(10 + 300 * split))
            draw_bullets(8, body_top, mid - 4, content_bot)
            vx0, vy0, vx1, vy1 = mid, body_top, 312, content_bot
    elif has_vis:
        vx0, vy0, vx1, vy1 = 8, body_top, 312, content_bot
    else:
        draw_bullets(8, body_top, 312, content_bot)
        vx0 = vy0 = vx1 = vy1 = 0

    if s.get("image"):
        bx = s.get("box")
        if bx and len(bx) == 4:
            ix0, iy0, ix1, iy1 = bx[0], bx[1], bx[0] + bx[2], bx[1] + bx[3]
        else:
            ix0, iy0, ix1, iy1 = vx0, vy0, vx1, vy1
        p = asset(deck, s["image"])
        if p.is_file():
            _paste_still(im, p, (S(ix0), S(iy0), S(ix1), S(iy1)), nearest=(sc == 1))
        else:
            d.rectangle((S(ix0), S(iy0), S(ix1), S(iy1)), outline=C_RED, width=max(1, sc))
            d.text((S(ix0 + 6), S(iy0 + 8)), f"Missing: {s['image']}", font=f_small, fill=C_RED)

    elif s.get("table"):
        rows = s["table"]
        ncols = max(len(r) for r in rows)
        nrows = len(rows)
        tw = max(40, vx1 - vx0)
        th = max(30, vy1 - vy0)
        row_h = min(20, max(12, th // max(1, nrows)))
        # Compute proportional column widths from max text length
        col_lens = [max(len(str(r[c])) if c < len(r) else 1 for r in rows) for c in range(ncols)]
        tot_len = max(1, sum(col_lens))
        col_ws = [max(24, int(tw * cl / tot_len)) for cl in col_lens]
        # Scale to fit exact tw
        s_w = sum(col_ws)
        col_ws = [int(w * tw / s_w) for w in col_ws]
        col_ws[-1] += tw - sum(col_ws)
        for ri, r in enumerate(rows):
            ry0 = vy0 + ri * row_h
            if ry0 + row_h > vy1 + 2:
                break
            bg = C_DARKBLUE if ri == 0 else (C_NAVY if ri % 2 == 1 else C_BG)
            d.rectangle((S(vx0), S(ry0), S(vx1), S(ry0 + row_h - 1)), fill=bg, outline=C_DARK)
            cx = vx0
            for ci in range(ncols):
                cw_i = col_ws[ci]
                cell = str(r[ci]) if ci < len(r) else ""
                fnt = f_tbl_h if ri == 0 else f_tbl
                col = C_GOLD if ri == 0 else (C_CYAN if ci == 0 else C_WHITE)
                while cell and d.textlength(cell, font=fnt) > S(cw_i - 5):
                    cell = cell[:-1]
                d.text((S(cx + 3), S(ry0 + 2)), cell, font=fnt, fill=col)
                cx += cw_i

    elif s.get("bars"):
        b = s["bars"]
        labels = b.get("labels", [])
        vals = [float(v) for v in b.get("values", [])]
        unit = b.get("unit", "")
        vmax = max(vals) if vals and max(vals) > 0 else 1.0
        n = max(1, len(labels))
        row_h = min(26, max(14, (vy1 - vy0) // n))
        bar_cols = [C_BLUE, C_GOLD, C_RED, C_CYAN]
        lbl_w = min(92, (vx1 - vx0) // 3)
        bar_max = max(20, (vx1 - vx0) - lbl_w - 38)
        for bi, (lbl, val) in enumerate(zip(labels, vals)):
            ry = vy0 + bi * row_h + 2
            if ry + row_h > vy1 + 2:
                break
            d.text((S(vx0 + 2), S(ry + 2)), str(lbl), font=f_small, fill=C_WHITE)
            bw = max(2, int(round(bar_max * val / vmax)))
            bx = vx0 + lbl_w
            d.rectangle((S(bx), S(ry + 2), S(bx + bw), S(ry + row_h - 5)), fill=bar_cols[bi % len(bar_cols)])
            vtxt = f"{val:g}{(' ' + unit) if unit else ''}"
            d.text((S(bx + bw + 4), S(ry + 2)), vtxt, font=f_small, fill=C_CREAM)

    if has_hero:
        d.rectangle((S(8), S(content_bot + 2), S(312), S(body_bot - 1)), fill=C_DARKBLUE)
        d.text((S(12), S(content_bot + 5)), s["hero"], font=f_small, fill=C_GOLD)

    return SlideCanvas(im)


def to_index(canvas_or_im, bits: int = 2, fixed=None):
    """Quantize a 320x240 RGB SlideCanvas or PIL Image to (idx_240x320_uint8, pal_16_rgb_tuples)."""
    im = canvas_or_im.im if hasattr(canvas_or_im, "im") else canvas_or_im
    if im.size != (W, H):
        im = im.convert("RGB").resize((W, H), Image.Resampling.LANCZOS)
    else:
        im = im.convert("RGB")
    arr = np.asarray(im, dtype=np.int32)
    if fixed is not None:
        pal_rgb = [code6_to_rgb(int(c)) for c in fixed[:16]]
        while len(pal_rgb) < 16:
            pal_rgb.append((0, 0, 0))
    else:
        # Derive 16-color palette snapped to hardware bit depth (index 0 always black)
        q = im.quantize(colors=15, method=Image.Quantize.MEDIANCUT)
        raw_pal = q.getpalette()[: 15 * 3]
        step = 85 if bits <= 2 else 17
        pal_rgb = [(0, 0, 0)]
        for k in range(0, len(raw_pal), 3):
            r = min(255, int(round(raw_pal[k] / step)) * step)
            g = min(255, int(round(raw_pal[k + 1] / step)) * step)
            b = min(255, int(round(raw_pal[k + 2] / step)) * step)
            if (r, g, b) not in pal_rgb:
                pal_rgb.append((r, g, b))
        for fallback in (code6_to_rgb(c) for r in DEFAULT_RAMPS for c in RAMPS[r]):
            if len(pal_rgb) >= 16:
                break
            if fallback not in pal_rgb:
                pal_rgb.append(fallback)
        pal_rgb = pal_rgb[:16]

    pal_arr = np.array(pal_rgb, dtype=np.int32)
    diff = arr[:, :, None, :] - pal_arr[None, None, :, :]
    idx = np.argmin((diff * diff).sum(axis=-1), axis=-1).astype(np.uint8)
    # Force exact black pixels to index 0 when pal_rgb[0] == (0,0,0)
    if pal_rgb[0] == (0, 0, 0):
        black_mask = (arr[:, :, 0] == 0) & (arr[:, :, 1] == 0) & (arr[:, :, 2] == 0)
        idx = np.where(black_mask, 0, idx).astype(np.uint8)
    return idx, [list(c) for c in pal_rgb]


def edited_index(deck: dict, s: dict, bits: int = 2, fixed=None):
    """Load an external 320x240 chip_image override and quantize to CRAC 4bpp indexed."""
    p = asset(deck, s["chip_image"])
    with Image.open(p) as im:
        return to_index(im.convert("RGB"), bits=bits, fixed=fixed)


def chip_index(deck: dict, fonts: dict, i: int, bits: int = 2):
    """Return (idx_240x320_uint8, pal_16) for slide i's chip framebuffer."""
    s = deck["slide"][i]
    use_fixed = bool(s.get("hybrid") or s.get("palette6") or s.get("ramps"))
    fixed = slide_palette(s) if (use_fixed and bits <= 2) else None
    if s.get("chip_image"):
        return edited_index(deck, s, bits=bits, fixed=fixed)
    return to_index(draw_slide(deck, fonts, i, 1, False, bits), bits=bits, fixed=fixed)


def index_to_rgb(idx: np.ndarray, pal) -> np.ndarray:
    """Convert (H, W) 4bpp index array + 16-entry RGB palette to (H, W, 3) uint8 RGB."""
    pal_arr = np.array(pal, dtype=np.uint8)
    return pal_arr[np.asarray(idx, dtype=np.uint8) & 0xF]


def pack_fb_4bpp(idx: np.ndarray) -> bytes:
    """Pack (240, 320) 4bpp index array into CRAC's 61,440 B framebuffer (256 B/row stride)."""
    idx = np.asarray(idx, dtype=np.uint8)
    assert idx.shape == (H, W), f"expected {(H, W)}, got {idx.shape}"
    even = idx[:, 0::2] & 0xF
    odd = idx[:, 1::2] & 0xF
    packed = ((odd << 4) | even).astype(np.uint8)   # (240, 160)
    padded = np.zeros((H, FB_STRIDE), dtype=np.uint8)
    padded[:, : W // 2] = packed
    return padded.tobytes()


def clamped_uvs(obj_path, ntri: int | None = None) -> np.ndarray:
    """Parse OBJ vt coordinates per triangle and clamp [0..1] -> [0..255] (exact 1.0 -> 255.0).

    Preserves the CRAC hardware UV=1.0 clamp workaround so Q8.8 UVs never wrap from 256 to 0.
    """
    p = Path(obj_path)
    vts = []
    face_uvs = []
    for raw in p.read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if parts[0] == "vt" and len(parts) >= 3:
            u = float(parts[1])
            v = 1.0 - float(parts[2])   # OBJ v=0 bottom -> image v=0 top
            vts.append((u, v))
        elif parts[0] == "f" and len(parts) >= 4:
            toks = parts[1:]
            # Fan-triangulate polygons
            for k in range(1, len(toks) - 1):
                tri_t = [toks[0], toks[k], toks[k + 1]]
                uv_tri = []
                for tok in tri_t:
                    fields = tok.split("/")
                    if len(fields) >= 2 and fields[1]:
                        ti = int(fields[1])
                        uv = vts[ti - 1] if ti > 0 else vts[ti]
                    else:
                        uv = (0.0, 0.0)
                    u_c = float(np.clip(uv[0], 0.0, 1.0)) * 255.0
                    v_c = float(np.clip(uv[1], 0.0, 1.0)) * 255.0
                    uv_tri.append((u_c, v_c))
                face_uvs.append(uv_tri)
    arr = np.array(face_uvs, dtype=float)
    if ntri is not None and len(arr) != ntri:
        raise ValueError(f"{obj_path}: expected {ntri} UV triangles, got {len(arr)}")
    return arr


def _color_pal_base(s: dict, color_name: str | None) -> int:
    ramps = list(s.get("ramps") or DEFAULT_RAMPS)
    if not color_name:
        return 12   # 4th ramp (default blue)
    key = color_name.lower()
    if key in ramps:
        return ramps.index(key) * 4
    fallback = {"grey": 0, "red": 4, "gold": 8, "green": 8, "blue": 12, "cyan": 12}
    return fallback.get(key, 12)


def _load_model_mesh(deck: dict, model_spec: str, want_uv: bool = False):
    """Load (verts, tris, vn, tri_uvs_or_None) from an OBJ path, built-in name, or text:WORD."""
    from cracmodel import image as crac_img
    if model_spec.startswith("text:") or model_spec.lower() in crac_models.BUILTINS:
        v, t, vn = crac_models.get_mesh(model_spec)
        return v, t, vn, None
    p = asset(deck, model_spec)
    if p.is_file() and p.suffix.lower() == ".obj":
        v, t, vn, _, _ = crac_img.load_obj_uv(p)
        uvs = clamped_uvs(p, len(t)) if want_uv else None
        return v, t, vn, uvs
    if model_spec.lower() == "suzanne":
        p = REPO / "assets/models/suzanne.obj"
        v, t, vn, _, _ = crac_img.load_obj_uv(p)
        return v, t, vn, None
    if model_spec.lower() in crac_img.BUILTIN_MODELS:
        v, t, vn = crac_img.builtin_mesh(model_spec.lower())
        return v, t, vn, None
    raise FileNotFoundError(f"Model not found: {model_spec}")


def _backdrop_quad_bytes(box: tuple[int, int, int, int], dist_q88: int) -> bytes:
    """Build 2 unlit black triangles (index 0, z8=0xFE) covering box=(x0,y0,x1,y1) exactly."""
    from cracmodel import image as crac_img
    x0, y0, x1, y1 = box
    tz_bg = 1528.0 / 256.0      # z_u16 = (1528-512)*64 = 65024 -> z8 = 0xFE (< 0xFF clear_z)
    vz = tz_bg - (dist_q88 / 256.0)
    # Inset by 0 px on left/top and cover full [x0, x1) x [y0, y1)
    vx0 = (x0 - 160.0) * tz_bg / 260.0
    vx1 = (x1 - 160.0) * tz_bg / 260.0
    vy_top = (120.0 - y0) * tz_bg / 260.0
    vy_bot = (120.0 - y1) * tz_bg / 260.0
    verts = np.array([
        [vx0, vy_top, vz],
        [vx1, vy_top, vz],
        [vx1, vy_bot, vz],
        [vx0, vy_bot, vz],
    ], dtype=float)
    # Winding [[0,2,1],[0,3,2]] gives face normal (0, 0, +1) away from light (Lz < 0) -> dot < 0 -> I=46 -> index 0 (pure black!)
    tris = np.array([[0, 2, 1], [0, 3, 2]], dtype=np.int32)
    vn = np.array([[0.0, 0.0, 1.0]] * 4, dtype=float)
    return crac_img.model_bytes(
        (verts, tris, vn), scale=1.0, pal_base=0, ramp_log2=1,
        gouraud=False, dither=False, shader=False, two_sided=True, preserve_winding=True,
    )


def build_hybrid_scene(deck: dict, s: dict):
    """Build a Stage B v2 CRAC scene (backdrop quad + live 3D model) for hybrid slide s."""
    from cracmodel import geom, image as crac_img, shader as crac_sh
    m = s["model3d"]
    box = model_box(s)
    x0, y0, x1, y1 = box
    bw, bh = x1 - x0, y1 - y0
    cx, cy = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
    dist_f = float(m.get("dist", 4.5))
    dist_q88 = int(round(dist_f * 256))
    size_px = float(m.get("size", 0.42 * min(bw, bh)))
    # Choose world bounding radius r so closest front vertex projects within <= size_px
    r_world = size_px * dist_f / (260.0 + size_px)

    has_tex = bool(m.get("tex"))
    v, t, vn, uvs = _load_model_mesh(deck, m["model"], want_uv=has_tex)
    # Center on bounding-box midpoint and normalize max vertex radius to 1.0
    v = np.asarray(v, dtype=float)
    center = 0.5 * (v.min(axis=0) + v.max(axis=0))
    v = v - center
    max_r = float(np.linalg.norm(v, axis=1).max())
    if max_r > 1e-9:
        v = v / max_r

    pal = slide_palette(s)
    pal_base = _color_pal_base(s, m.get("color"))
    flat = bool(m.get("flat", False))
    dither = bool(m.get("dither", not has_tex))
    two_sided = bool(m.get("two_sided", False))

    m_bg = _backdrop_quad_bytes(box, dist_q88)
    tex_bytes = b""
    sh_prog = crac_sh.SHADERS.get(m.get("shader", "off"), b"")

    if has_tex:
        tex_path = asset(deck, m["tex"])
        if tex_path.suffix.lower() == ".bin":
            tex_bytes = tex_path.read_bytes()[:32768].ljust(32768, b"\0")
        else:
            _, _, tex_bytes = crac_tex.quantize_texture(tex_path, codes=pal)
        if uvs is None:
            raise ValueError(f"{m['model']}: texture specified but OBJ has no vt coordinates")
        m_obj = crac_img.model_bytes_uv(
            (v, t, vn), uvs, scale=1.0, pal_base=pal_base, ramp_log2=1,
            gouraud=not flat, dither=dither, shader=True,
            two_sided=two_sided, preserve_winding=True,
        )
        if not sh_prog:
            sh_prog = crac_sh.TEX_4BPP_SHADE
        obj_flags = geom.OBJ_FLAG_VISIBLE | geom.OBJ_FLAG_SPIN | geom.OBJ_FLAG_PAD | geom.OBJ_FLAG_TEXTURED
        obj_ntri = len(m_obj) // 48
    else:
        m_obj = crac_img.model_bytes(
            (v, t, vn), scale=1.0, pal_base=pal_base, ramp_log2=1,
            gouraud=not flat, dither=dither, shader=bool(sh_prog),
            two_sided=two_sided, preserve_winding=True,
        )
        obj_flags = geom.OBJ_FLAG_VISIBLE | geom.OBJ_FLAG_SPIN | geom.OBJ_FLAG_PAD
        obj_ntri = len(m_obj) // 32

    rot = m.get("rot", [24, 0])
    spin = m.get("spin", [1, 3])
    pos_x = int(round((cx - 160.0) * dist_f / 260.0 * 256.0))
    pos_y = int(round((120.0 - cy) * dist_f / 260.0 * 256.0))
    obj_scale = max(1, int(round(r_world * 256.0)))

    b_bg = MODEL_DEFAULT
    b_obj = b_bg + len(m_bg)
    objs = [
        geom.ObjEntry(
            model_base=b_bg, ntri=len(m_bg) // 32,
            flags=geom.OBJ_FLAG_VISIBLE, pos=(0, 0, 0), scale=256,
            ax=0, ay=0, sp_ax=0, sp_ay=0, tex_base_u16=0,
        ),
        geom.ObjEntry(
            model_base=b_obj, ntri=obj_ntri,
            flags=obj_flags, pos=(pos_x, pos_y, 0), scale=obj_scale,
            ax=int(rot[0]) & 0xFF, ay=int(rot[1]) & 0xFF,
            sp_ax=int(spin[0]) & 0xFF, sp_ay=int(spin[1]) & 0xFF,
            tex_base_u16=0,
        ),
    ]
    img = crac_img.build_scene_v2(objs, m_bg + m_obj, textures=tex_bytes, dist=dist_q88,
                                  palette=pal, shader=sh_prog)
    return img, box, obj_ntri


def hybrid_render(deck: dict, fonts: dict, i: int, frame: int = 20):
    """Render hybrid slide i at animation frame `frame` using CRAC's actual golden model.

    Prints a warning to stdout if any model pixel lands outside model_box(s).
    Returns (rgb_320x240_uint8, idx_320x240_uint8).
    """
    from cracmodel import geom, image as crac_img, raster, record
    s = deck["slide"][i]
    codes = slide_palette(s)
    if s.get("chip_image"):
        base_idx, pal = edited_index(deck, s, 2, fixed=codes)
    else:
        base_idx, pal = to_index(draw_slide(deck, fonts, i, 1, False, 2), 2, fixed=codes)

    img, box, _ = build_hybrid_scene(deck, s)
    p = crac_img.parse(img)
    x0, y0, x1, y1 = box

    # Advance object 1's pose to `frame`
    objs = copy.deepcopy(p["objs"])
    o1 = objs[1]
    sp_x = o1.sp_ax - 256 if o1.sp_ax >= 128 else o1.sp_ax
    sp_y = o1.sp_ay - 256 if o1.sp_ay >= 128 else o1.sp_ay
    o1.ax = (o1.ax + sp_x * int(frame)) & 0xFF
    o1.ay = (o1.ay + sp_y * int(frame)) & 0xFF
    o1.flags &= ~geom.OBJ_FLAG_SPIN

    models_by_base = {o.model_base: p["payload"][o.model_base - MODEL_DEFAULT:] for o in objs}
    frame_objs = geom.run_scene(objs, models_by_base, 1, dist=p["dist"], return_per_obj=True)[0]

    col = base_idx.copy()
    zbuf = np.full((H, W), 0xFF, dtype=np.uint8)
    sh = (p["shader"], len(p["shader"]), int(frame))
    outside_pixels = 0
    for idx_obj, (obj, ow) in enumerate(frame_objs):
        tbase = obj.tex_base_u16 << 7
        before = col.copy() if idx_obj == 1 else None
        for h, vs in record.parse(ow):
            if h.op == record.OP_TRI:
                raster.draw(
                    h, vs, col, zbuf, sh, True,
                    tex_mem=p["textures"] or None, tex_base=tbase, tex_bpp=4, tex_cache=1,
                )
        if before is not None:
            mask = np.ones((H, W), dtype=bool)
            mask[y0:y1, x0:x1] = False
            outside_pixels = int(np.count_nonzero((col != before) & mask))

    if outside_pixels > 0:
        print(f"WARNING [{s['id']}] frame={frame}: {outside_pixels} model pixel(s) rendered outside box {[x0, y0, x1 - x0, y1 - y0]} — reduce model3d.size!")
    rgb = index_to_rgb(col, pal)
    return rgb, col


def check_hybrid_bounds(deck: dict, fonts: dict, i: int, frames=(0, 32, 64, 96, 128, 160, 192, 224)):
    """Verify a hybrid slide's live model stays inside model_box across multiple animation frames."""
    from cracmodel import geom, image as crac_img, raster, record
    s = deck["slide"][i]
    img, box, ntri = build_hybrid_scene(deck, s)
    p = crac_img.parse(img)
    x0, y0, x1, y1 = box
    mask = np.ones((H, W), dtype=bool)
    mask[y0:y1, x0:x1] = False
    worst_frame, worst_px = None, 0
    for fr in frames:
        objs = copy.deepcopy(p["objs"])
        o1 = objs[1]
        sp_x = o1.sp_ax - 256 if o1.sp_ax >= 128 else o1.sp_ax
        sp_y = o1.sp_ay - 256 if o1.sp_ay >= 128 else o1.sp_ay
        o1.ax = (o1.ax + sp_x * fr) & 0xFF
        o1.ay = (o1.ay + sp_y * fr) & 0xFF
        o1.flags &= ~geom.OBJ_FLAG_SPIN
        models_by_base = {o.model_base: p["payload"][o.model_base - MODEL_DEFAULT:] for o in objs}
        frame_objs = geom.run_scene(objs, models_by_base, 1, dist=p["dist"], return_per_obj=True)[0]
        col = np.zeros((H, W), dtype=np.uint8)
        zbuf = np.full((H, W), 0xFF, dtype=np.uint8)
        obj, ow = frame_objs[1]
        tbase = obj.tex_base_u16 << 7
        for h, vs in record.parse(ow):
            if h.op == record.OP_TRI:
                raster.draw(h, vs, col, zbuf, (p["shader"], len(p["shader"]), fr), True,
                            tex_mem=p["textures"] or None, tex_base=tbase, tex_bpp=4, tex_cache=1)
        out_px = int(np.count_nonzero((col != 0) & mask))
        if out_px > worst_px:
            worst_px, worst_frame = out_px, fr
    return dict(ntri=ntri, box=box, worst_frame=worst_frame, outside_pixels=worst_px)


def build_demo_scene(deck: dict, s: dict):
    """Build a Stage A or Stage B CRAC image for a full-screen demo slide."""
    from cracmodel import geom, image as crac_img, shader as crac_sh
    dm = s.get("demo") or {}
    scene = dm.get("scene", "")
    if scene == "stage_b":
        return crac_img.stage_b_demo_scene(), (24, 0, 229)
    if scene == "tex_showcase":
        return crac_img.tex_showcase_scene(spin=bool(dm.get("spin", True))), (24, 0, 229)
    if scene == "mario":
        import load_model
        return load_model.build_mario_scene(), (4, 16, 229)
    if scene == "flat_vs_gouraud":
        # Side-by-side identical torus/teapot: left flat, right Gouraud, exact same camera & light
        m_spec = dm.get("model", "showcase/teapot.obj")
        v, t, vn, _ = _load_model_mesh(deck, m_spec, want_uv=False)
        v = np.asarray(v, dtype=float)
        v = v - 0.5 * (v.min(axis=0) + v.max(axis=0))
        v /= max(1e-9, float(np.linalg.norm(v, axis=1).max()))
        m_flat = crac_img.model_bytes((v, t, vn), scale=1.0, pal_base=8, ramp_log2=1,
                                      gouraud=False, dither=False, shader=False, preserve_winding=True)
        m_gour = crac_img.model_bytes((v, t, vn), scale=1.0, pal_base=8, ramp_log2=1,
                                      gouraud=True, dither=True, shader=False, preserve_winding=True)
        b0 = MODEL_DEFAULT
        b1 = b0 + len(m_flat)
        objs = [
            geom.ObjEntry(model_base=b0, ntri=len(m_flat) // 32,
                          flags=geom.OBJ_FLAG_VISIBLE | geom.OBJ_FLAG_SPIN | geom.OBJ_FLAG_PAD,
                          pos=(-280, 0, 0), scale=260, ax=20, ay=16, sp_ax=0, sp_ay=2),
            geom.ObjEntry(model_base=b1, ntri=len(m_gour) // 32,
                          flags=geom.OBJ_FLAG_VISIBLE | geom.OBJ_FLAG_SPIN | geom.OBJ_FLAG_PAD,
                          pos=(280, 0, 0), scale=260, ax=20, ay=16, sp_ax=0, sp_ay=2),
        ]
        pal = slide_palette(s)
        return crac_img.build_scene_v2(objs, m_flat + m_gour, dist=1152, palette=pal), (20, 16, 229)

    # Single-model demo
    m_spec = dm.get("model", "torus")
    sh = crac_sh.SHADERS.get(dm.get("shader", "off"), b"")
    pal = crac_img.PALETTES.get(dm["palette"]) if dm.get("palette") in crac_img.PALETTES else slide_palette(s)
    pal_base = _color_pal_base(s, dm.get("color", "blue"))
    scale = float(dm.get("scale", 1.35))
    dist_q88 = int(round(float(dm.get("dist", 4.5)) * 256))
    flat = bool(dm.get("flat", False))
    v, t, vn, uvs = _load_model_mesh(deck, m_spec, want_uv=bool(dm.get("tex")))
    v = np.asarray(v, dtype=float)
    v = v - 0.5 * (v.min(axis=0) + v.max(axis=0))
    v /= max(1e-9, float(np.linalg.norm(v, axis=1).max()))
    if dm.get("tex"):
        _, _, tex_b = crac_tex.quantize_texture(asset(deck, dm["tex"]), codes=pal)
        mb = crac_img.model_bytes_uv((v, t, vn), uvs, scale=scale, pal_base=pal_base,
                                     gouraud=not flat, dither=True, shader=True, preserve_winding=True)
        rot = dm.get("rot", [24, 0])
        sp = dm.get("spin", [1, 3]) if isinstance(dm.get("spin"), list) else ([1, 3] if dm.get("spin", True) else [0, 0])
        obj = geom.ObjEntry(model_base=MODEL_DEFAULT, ntri=len(mb) // 48,
                            flags=geom.OBJ_FLAG_VISIBLE | geom.OBJ_FLAG_SPIN | geom.OBJ_FLAG_PAD | geom.OBJ_FLAG_TEXTURED,
                            ax=rot[0] & 0xFF, ay=rot[1] & 0xFF, sp_ax=sp[0] & 0xFF, sp_ay=sp[1] & 0xFF)
        return crac_img.build_scene_v2([obj], mb, textures=tex_b, dist=dist_q88, palette=pal,
                                       shader=sh or crac_sh.TEX_4BPP_SHADE), (rot[0], rot[1], 229)
    mb = crac_img.model_bytes((v, t, vn), scale=scale, pal_base=pal_base,
                              gouraud=not flat, dither=True, shader=bool(sh), preserve_winding=True)
    img = crac_img.build(mb, geom_model=True, ntri=len(mb) // 32, dist=dist_q88, palette=pal, shader=sh)
    rot = dm.get("rot", [24, 0])
    return img, (int(rot[0]) & 0xFF, int(rot[1]) & 0xFF, 229)


def golden_still(deck: dict, s: dict, out_path: Path):
    """Render a golden-model PNG still for a full-screen demo slide."""
    from cracmodel import display, geom, image as crac_img, raster, record
    img, pose_t = build_demo_scene(deck, s)
    p = crac_img.parse(img)
    if p["version"] == 2:
        idx = crac_img.render_v2_frames(img, nframes=1)[0]
    else:
        pose = geom.Pose(*pose_t, dist=p["dist"])
        words = geom.run(p["payload"], p["ntri"], 1, pose, [(0, False)])[0]
        tris = [(h, v) for h, v in record.parse(words) if h.op == record.OP_TRI]
        idx, _ = raster.Renderer(prog=p["shader"], plen=len(p["shader"])).frame(tris)
    rgb = display.vga_rgb888(idx, pal=p["palette"], rgb_bits=6)
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(rgb).save(out_path)
    return out_path


# ---------------------------------------------------------------- PSRAM allocation & Dry-Run / Live Presenter
def allocate_psram(deck: dict) -> list[dict]:
    """Allocate non-overlapping 64 KiB PSRAM A slots (0x110_0000..) for static & hybrid slides."""
    slots = []
    next_copy = 0
    for i, s in enumerate(deck["slide"]):
        if s["kind"] == "demo":
            slots.append(dict(index=i, id=s["id"], mode="demo", copies=0, fb0=FB0_DEFAULT, fb1=FB1_DEFAULT))
        elif s["hybrid"]:
            fb0 = SLIDE_FB_POOL_BASE + next_copy * SLIDE_FB_STRIDE
            fb1 = SLIDE_FB_POOL_BASE + (next_copy + 1) * SLIDE_FB_STRIDE
            next_copy += 2
            slots.append(dict(index=i, id=s["id"], mode="hybrid", copies=2, fb0=fb0, fb1=fb1))
        else:
            fb0 = SLIDE_FB_POOL_BASE + next_copy * SLIDE_FB_STRIDE
            next_copy += 1
            slots.append(dict(index=i, id=s["id"], mode="static", copies=1, fb0=fb0, fb1=fb0))
    if next_copy > MAX_SLIDE_COPIES:
        raise ValueError(f"Deck uses {next_copy} framebuffer copies (max {MAX_SLIDE_COPIES})")
    return slots


class DryRunCrac:
    """In-memory mock of crac_uart.Crac recording every register write & memory upload."""

    def __init__(self):
        self.ops = []
        self.regs = {"CTRL": CTRL_STATIC, "STATUS": 0, "OBJ_CTRL": 0,
                     "FRAME_COUNT": 0, "VSYNC_COUNT": 60, "UNDERRUN_COUNT": 0}
        self.mem_writes = []
        self.total_bytes = 0

    def wr(self, a, v):
        self.ops.append(("wr", a, int(v) & 0xFFFFFFFF))
        self.regs[a] = int(v) & 0xFFFFFFFF

    def rd(self, a):
        self.ops.append(("rd", a))
        return self.regs.get(a, 0)

    def write_mem(self, addr, data: bytes):
        assert addr % 4 == 0, f"unaligned PSRAM write {addr:#x}"
        self.mem_writes.append((addr, len(data)))
        self.total_bytes += len(data)
        self.ops.append(("write_mem", addr, len(data)))

    def write_palette(self, pal):
        self.ops.append(("write_palette", list(pal[:16])))

    def write_palette_12(self, pal12):
        self.ops.append(("write_palette_12", list(pal12[:16])))

    def run(self, gen):
        try:
            op = next(gen)
            while True:
                op = gen.send(self.wr(op[1], op[2]) if op[0] == "wr" else self.rd(op[1]))
        except StopIteration as e:
            return e.value

    def set_raster_opt(self, bayer2=False, tex_jitter=False):
        self.wr("RASTER_OPT", (1 if bayer2 else 0) | (2 if tex_jitter else 0))

    def set_disp_opt(self, scanlines=False, soft_h=False):
        self.wr("DISP_OPT", (1 if scanlines else 0) | (2 if soft_h else 0))

    def upload_image(self, img: bytes, pose=None, spin=None, dist=None, spin_en=True):
        from cracmodel import image as crac_img
        p = crac_img.parse(img)
        if p["version"] == 2:
            return self.upload_scene_v2(img, dist=dist)
        self.wr("OBJ_CTRL", 1)
        self.write_mem(MODEL_DEFAULT, p["payload"])
        self.write_palette(p["palette"])
        self.wr("MODEL_BASE", MODEL_DEFAULT)
        self.wr("NTRI", p["ntri"])
        self.wr("DIST", p["dist"] if dist is None else (dist & 0xFFFF))
        self.wr("GEOM_CTRL", 2 | (1 if spin_en else 0))
        self.wr("CTRL", CTRL_DEMO)
        return p

    def upload_scene_v2(self, img: bytes, dist=None):
        from cracmodel import image as crac_img
        p = crac_img.parse(img)
        self.wr("FEED_CFG", 0)
        self.wr("OBJ_CTRL", self.rd("OBJ_CTRL") & ~(1 << 11))
        self.write_mem(EOF_SENTINEL, struct.pack("<I", 0x20000000))
        self.wr("FEED_BASE", EOF_SENTINEL)
        self.wr("CTRL", CTRL_STATIC)
        self.write_mem(TABLE0_DEFAULT, p["table"])
        self.write_mem(MODEL_DEFAULT, p["payload"])
        if p["textures"]:
            self.write_mem(RAMB, p["textures"])
        self.write_palette(p["palette"])
        self.wr("TABLE_BASE0", TABLE0_DEFAULT)
        self.wr("TABLE_BASE1", TABLE1_DEFAULT)
        self.wr("DIST", p["dist"] if dist is None else (dist & 0xFFFF))
        self.wr("OBJ_CTRL", (1 << 11) | (1 << 10) | (p["obj_count"] & 0x1F))
        self.wr("CTRL", CTRL_DEMO)
        return p


class Presenter:
    """Drives static, hybrid, and demo transitions on real or dry-run CRAC hardware."""

    SHADER_CYCLE = ["off", "fog", "wave", "pattern", "zbands"]

    def __init__(self, deck: dict, dev, rgb444: bool = False):
        self.deck = deck
        self.dev = dev
        self.rgb444 = rgb444
        self.fonts = find_fonts(deck)
        self.slots = allocate_psram(deck)
        self.cur = -1
        self.shader_idx = 0
        self.bayer2 = False
        self.tex_jitter = False
        self.scanlines = False
        self.soft_h = False

    def _stop_pipeline(self):
        self.dev.wr("FEED_CFG", 0)
        self.dev.wr("OBJ_CTRL", self.dev.rd("OBJ_CTRL") & ~(1 << 11))
        self.dev.write_mem(EOF_SENTINEL, struct.pack("<I", 0x20000000))
        self.dev.wr("FEED_BASE", EOF_SENTINEL)
        ctrl = self.dev.rd("CTRL")
        self.dev.wr("CTRL", (ctrl & ~(1 << 10)) | 1)
        t0 = time.time()
        while self.dev.rd("STATUS") & ((1 << 8) | (1 << 1)):
            if time.time() - t0 > 3.0:
                raise TimeoutError("timed out waiting for GPU idle")
            time.sleep(0.005)
        self.dev.wr("CTRL", CTRL_STATIC)

    def preload(self):
        """Preload all static (1x) and hybrid (2x) framebuffers into PSRAM via PORT3."""
        self._stop_pipeline()
        for slot in self.slots:
            if slot["copies"] == 0:
                continue
            i = slot["index"]
            bits = 4 if (self.rgb444 and slot["mode"] == "static") else 2
            idx, _ = chip_index(self.deck, self.fonts, i, bits=bits)
            fb_bytes = pack_fb_4bpp(idx)
            self.dev.write_mem(slot["fb0"], fb_bytes)
            if slot["copies"] == 2:
                self.dev.write_mem(slot["fb1"], fb_bytes)

    def show(self, i: int):
        """Transition cleanly from any mode to slide i (static, hybrid, or demo)."""
        import crac_uart
        from cracmodel import image as crac_img
        s = self.deck["slide"][i]
        slot = self.slots[i]
        self._stop_pipeline()

        if slot["mode"] == "static":
            bits = 4 if self.rgb444 else 2
            _, pal = chip_index(self.deck, self.fonts, i, bits=bits)
            if self.rgb444:
                self.dev.write_palette_12([rgb_to_code12(c) for c in pal])
            else:
                self.dev.write_palette([rgb_to_code6(c) for c in pal])
            self.dev.wr("FB0_BASE", slot["fb0"])
            self.dev.wr("FB1_BASE", slot["fb0"])
            self.dev.wr("CTRL", CTRL_STATIC)

        elif slot["mode"] == "hybrid":
            img, _, _ = build_hybrid_scene(self.deck, s)
            p = crac_img.parse(img)
            self.dev.write_mem(TABLE0_DEFAULT, p["table"])
            self.dev.write_mem(MODEL_DEFAULT, p["payload"])
            if p["textures"]:
                self.dev.write_mem(RAMB, p["textures"])
            self.dev.write_palette(p["palette"])
            self.dev.run(crac_uart.shader_ops(p["shader"]))
            self.dev.wr("FB0_BASE", slot["fb0"])
            self.dev.wr("FB1_BASE", slot["fb1"])
            self.dev.wr("Z_BASE", Z_DEFAULT)
            self.dev.wr("TABLE_BASE0", TABLE0_DEFAULT)
            self.dev.wr("TABLE_BASE1", TABLE1_DEFAULT)
            self.dev.wr("DIST", p["dist"])
            self.dev.wr("OBJ_CTRL", (1 << 11) | (1 << 10) | (p["obj_count"] & 0x1F))
            # Hybrid CTRL: color clear OFF, Z clear ON, geom ON, run ON, scanout ON
            self.dev.wr("CTRL", CTRL_HYBRID)

        else:  # full-screen demo
            self.dev.wr("FB0_BASE", FB0_DEFAULT)
            self.dev.wr("FB1_BASE", FB1_DEFAULT)
            self.dev.wr("Z_BASE", Z_DEFAULT)
            img, pose = build_demo_scene(self.deck, s)
            p = crac_img.parse(img)
            self.dev.upload_image(img, pose=pose, dist=p["dist"], spin_en=True)

        self.cur = i
        return slot

    def measure_fps(self, sample_s: float = 1.0) -> dict:
        f0, v0 = self.dev.rd("FRAME_COUNT"), self.dev.rd("VSYNC_COUNT")
        time.sleep(sample_s)
        f1, v1 = self.dev.rd("FRAME_COUNT"), self.dev.rd("VSYNC_COUNT")
        fps = 60.0 * (f1 - f0) / max(v1 - v0, 1)
        out = dict(
            fps=round(fps, 1),
            underruns=self.dev.rd("UNDERRUN_COUNT"),
            geom_stat=self.dev.rd("GEOM_STAT"),
            geom_cycles=self.dev.rd("GEOM_CYCLES"),
            raster_cycles=self.dev.rd("RASTER_CYCLES"),
        )
        # Optional Stage C+ perf_counters (0x1C0..0x1E4): read non-intrusively, report only if non-zero
        p_cyc = self.dev.rd(0x1C0)
        if p_cyc:
            out["perf_frame_cyc"] = p_cyc
            out["perf_raster_cyc"] = self.dev.rd(0x1C4)
            out["perf_tex_stall"] = self.dev.rd(0x1D0)
        return out

    def cycle_shader(self):
        import crac_uart
        from cracmodel import shader as crac_sh
        self.shader_idx = (self.shader_idx + 1) % len(self.SHADER_CYCLE)
        name = self.SHADER_CYCLE[self.shader_idx]
        self.dev.run(crac_uart.shader_ops(crac_sh.SHADERS[name]))
        return name


# ---------------------------------------------------------------- CLI: check / build / present
def cmd_check(deck_path: Path, check_bounds: bool = False) -> int:
    deck = load_deck(deck_path)
    fonts = find_fonts(deck)
    slots = allocate_psram(deck)
    total = sum(int(s.get("secs", 60)) for s in deck["slide"])
    limit = int(deck["deck"].get("limit_secs", 900))
    per = {}
    errors = []
    warnings = []
    for i, s in enumerate(deck["slide"]):
        p = s.get("presenter") or "(unassigned)"
        per[p] = per.get(p, 0) + int(s.get("secs", 60))
        if "TODO" in json.dumps(s):
            warnings.append(f"  [{s['id']}] contains TODO")
        for k in ("image", "chip_image", "pdf_image"):
            if s.get(k) and not asset(deck, s[k]).is_file():
                errors.append(f"  [{s['id']}] missing {k}: {s[k]}")
        for k in ("model3d", "demo"):
            m = s.get(k) or {}
            for a in ("model", "tex"):
                v = m.get(a, "")
                if v and (a == "tex" or Path(v).suffix.lower() in (".obj", ".stl")) and not asset(deck, v).is_file():
                    errors.append(f"  [{s['id']}] missing {k}.{a}: {v}")
        if s["hybrid"]:
            idx, _ = chip_index(deck, fonts, i, 2)
            x0, y0, x1, y1 = model_box(s)
            if (idx[y0:y1, x0:x1] != 0).any():
                warnings.append(f"  [{s['id']}] non-black pixels inside model_box {[x0, y0, x1 - x0, y1 - y0]}")
            if check_bounds:
                res = check_hybrid_bounds(deck, fonts, i)
                if res["outside_pixels"] > 0:
                    warnings.append(
                        f"  [{s['id']}] hybrid model ({res['ntri']} tris) spills {res['outside_pixels']} px "
                        f"outside box at frame {res['worst_frame']}"
                    )

    copies = sum(sl["copies"] for sl in slots)
    print(f"Deck: {deck_path} ({len(deck['slide'])} slides, {copies}/{MAX_SLIDE_COPIES} PSRAM FB copies)")
    print(f"Time: {total // 60}:{total % 60:02d} / {limit // 60}:{limit % 60:02d} ({limit - total:+d}s margin)")
    for k, v in per.items():
        print(f"  {k:14s}: {v // 60}:{v % 60:02d} ({100 * v / max(1, total):.0f}%)")
    if warnings:
        print("Warnings:")
        print("\n".join(warnings))
    if errors:
        print("Errors:")
        print("\n".join(errors))
        return 1
    if total > limit:
        print(f"ERROR: deck exceeds limit by {total - limit}s")
        return 1
    print("CHECK OK")
    return 0


def cmd_build(deck_path: Path, rgb444: bool = False, pdf_pixel: bool = False, out_dir=None) -> int:
    deck = load_deck(deck_path)
    fonts = find_fonts(deck)
    out = deck_out_dir(deck, out_dir)
    chip_dir = out / "chip"
    fb_dir = out / "fb"
    pdf_dir = out / "pdf_pages"
    for d in (chip_dir, fb_dir, pdf_dir):
        d.mkdir(parents=True, exist_ok=True)

    bits = 4 if rgb444 else 2
    pdf_images = []
    manifest = {"deck": str(deck_path), "out_dir": str(out), "slides": []}

    for i, s in enumerate(deck["slide"]):
        sid = s["id"]
        tag = f"{i + 1:02d}_{sid}"
        still = None
        if s["hybrid"]:
            rgb_hyb, idx_hyb = hybrid_render(deck, fonts, i, frame=int(s["model3d"].get("pdf_frame", 20)))
            still = rgb_hyb
            base_idx, base_pal = chip_index(deck, fonts, i, bits=2)
            Image.fromarray(index_to_rgb(base_idx, base_pal)).save(chip_dir / f"{tag}_base.png")
            Image.fromarray(rgb_hyb).save(chip_dir / f"{tag}_golden.png")
            (fb_dir / f"{tag}.fb").write_bytes(pack_fb_4bpp(base_idx))
            page = Image.fromarray(rgb_hyb).resize((1280, 960), Image.Resampling.NEAREST) if pdf_pixel \
                else draw_slide(deck, fonts, i, scale=4, hires=True, bits=2, still=still).im
        elif s["kind"] == "demo":
            still_path = asset(deck, s["pdf_image"]) if s.get("pdf_image") else None
            if still_path is None or not still_path.is_file():
                still_path = golden_still(deck, s, chip_dir / f"{tag}_demo.png")
            page = draw_slide(deck, fonts, i, scale=4, hires=True, bits=bits, still=still_path).im
        else:
            idx, pal = chip_index(deck, fonts, i, bits=bits)
            rgb = index_to_rgb(idx, pal)
            Image.fromarray(rgb).save(chip_dir / f"{tag}.png")
            (fb_dir / f"{tag}.fb").write_bytes(pack_fb_4bpp(idx))
            page = Image.fromarray(rgb).resize((1280, 960), Image.Resampling.NEAREST) if (pdf_pixel or s.get("chip_image")) \
                else draw_slide(deck, fonts, i, scale=4, hires=True, bits=bits).im

        page.save(pdf_dir / f"{tag}.png")
        pdf_images.append(page.convert("RGB"))
        manifest["slides"].append({"index": i, "id": sid, "kind": s["kind"], "hybrid": s["hybrid"]})

    pdf_name = deck["deck"].get("pdf_name", f"{deck_path.stem}.pdf")
    pdf_path = out / pdf_name
    if pdf_images:
        pdf_images[0].save(pdf_path, save_all=True, append_images=pdf_images[1:], resolution=144.0)
        # Also write a convenience copy at slides/out/<pdf_name> (unique per deck)
        top_pdf = Path(deck["_dir"]) / "out" / pdf_name
        top_pdf.parent.mkdir(parents=True, exist_ok=True)
        if top_pdf.resolve() != pdf_path.resolve():
            top_pdf.write_bytes(pdf_path.read_bytes())
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(f"BUILT {len(pdf_images)} slides -> {out}")
    print(f"PDF: {pdf_path}")
    return 0


def cmd_present(deck_path: Path, port: str = "/dev/ttyUSB1", dry_run: bool = False,
                no_preload: bool = False, rgb444: bool = False) -> int:
    deck = load_deck(deck_path)
    if dry_run:
        dev = DryRunCrac()
        pres = Presenter(deck, dev, rgb444=rgb444)
        if not no_preload:
            pres.preload()
        preload_bytes = dev.total_bytes
        # Walk every slide forward, then backward, verifying every transition
        n = len(deck["slide"])
        for i in range(n):
            pres.show(i)
        for i in range(n - 2, -1, -1):
            pres.show(i)
        est_s = preload_bytes / 100_000.0   # ~100 KB/s effective @ 1 Mbaud UART
        print(f"DRY-RUN OK: {n} slides, {sum(s['copies'] for s in pres.slots)}/{MAX_SLIDE_COPIES} FB copies")
        print(f"  Preload: {preload_bytes:,} B (~{est_s:.1f} s est. @ 1 Mbaud UART)")
        print(f"  Transitions verified: {2 * n - 1} ({len(dev.ops)} total CSR/mem ops)")
        return 0

    import crac_uart
    dev = crac_uart.Crac(port)
    pres = Presenter(deck, dev, rgb444=rgb444)
    if not no_preload:
        print("Preloading static & hybrid framebuffers to PSRAM...", flush=True)
        t0 = time.time()
        pres.preload()
        print(f"Preload complete in {time.time() - t0:.2f} s", flush=True)

    n = len(deck["slide"])
    idx = 0
    pres.show(idx)
    print("Controls: [Enter/n] next | [p] prev | [g N] jump | [f] FPS | [s] shader | [b/j/l/h] opt | [r] reload | [q] quit")
    while True:
        s = deck["slide"][idx]
        print(f"\n[{idx + 1}/{n}] {s['id']}: {s['title']} ({s['secs']}s, {s['presenter']})")
        if s.get("notes"):
            print(f"  Notes: {s['notes']}")
        try:
            cmd = input("crac> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if cmd in ("", "n", "next"):
            idx = min(n - 1, idx + 1)
            pres.show(idx)
        elif cmd in ("p", "prev"):
            idx = max(0, idx - 1)
            pres.show(idx)
        elif cmd == "r":
            pres.show(idx)
        elif cmd.startswith("g "):
            target = int(cmd.split()[1]) - 1
            if 0 <= target < n:
                idx = target
                pres.show(idx)
        elif cmd == "f":
            print("  Telemetry:", pres.measure_fps(1.0))
        elif cmd == "s":
            print("  Shader ->", pres.cycle_shader())
        elif cmd == "b":
            pres.bayer2 = not pres.bayer2
            dev.set_raster_opt(bayer2=pres.bayer2, tex_jitter=pres.tex_jitter)
            print("  bayer2 =", pres.bayer2)
        elif cmd == "j":
            pres.tex_jitter = not pres.tex_jitter
            dev.set_raster_opt(bayer2=pres.bayer2, tex_jitter=pres.tex_jitter)
            print("  tex_jitter =", pres.tex_jitter)
        elif cmd == "l":
            pres.scanlines = not pres.scanlines
            dev.set_disp_opt(scanlines=pres.scanlines, soft_h=pres.soft_h)
            print("  scanlines =", pres.scanlines)
        elif cmd == "h":
            pres.soft_h = not pres.soft_h
            dev.set_disp_opt(scanlines=pres.scanlines, soft_h=pres.soft_h)
            print("  soft_h =", pres.soft_h)
        elif cmd in ("q", "quit"):
            break
        elif cmd in s.get("keys", {}):
            act = s["keys"][cmd]
            print(f"  Key action: {act}")
            if act == "shader:next":
                print("  Shader ->", pres.cycle_shader())
            elif act.startswith("model:"):
                tmp = copy.deepcopy(s)
                tmp.setdefault("demo", {})["model"] = act.split(":", 1)[1]
                tmp["demo"].pop("scene", None)
                img, pose = build_demo_scene(deck, tmp)
                dev.upload_image(img, pose=pose, spin_en=True)
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_chk = sub.add_parser("check", help="Validate deck timing, assets, boxes, and PSRAM slots")
    p_chk.add_argument("deck", nargs="?", type=Path, default=HERE / "deck.toml")
    p_chk.add_argument("--bounds", action="store_true", help="Run multi-frame golden bounding-box check on all hybrids")

    p_bld = sub.add_parser("build", help="Build chip PNGs, 4bpp FB binaries, and presentation PDF")
    p_bld.add_argument("deck", nargs="?", type=Path, default=HERE / "deck.toml")
    p_bld.add_argument("--rgb444", action="store_true")
    p_bld.add_argument("--pdf-pixel", action="store_true")
    p_bld.add_argument("--out-dir", type=Path, default=None)

    p_prs = sub.add_parser("present", help="Present live on Basys 3 over UART (or --dry-run)")
    p_prs.add_argument("deck", nargs="?", type=Path, default=HERE / "deck.toml")
    p_prs.add_argument("-p", "--port", default="/dev/ttyUSB1")
    p_prs.add_argument("--dry-run", action="store_true")
    p_prs.add_argument("--no-preload", action="store_true")
    p_prs.add_argument("--rgb444", action="store_true")

    a = ap.parse_args(argv)
    if a.cmd == "check":
        return cmd_check(a.deck, check_bounds=a.bounds)
    if a.cmd == "build":
        return cmd_build(a.deck, rgb444=a.rgb444, pdf_pixel=a.pdf_pixel, out_dir=a.out_dir)
    return cmd_present(a.deck, port=a.port, dry_run=a.dry_run, no_preload=a.no_preload, rgb444=a.rgb444)


if __name__ == "__main__":
    sys.exit(main())
