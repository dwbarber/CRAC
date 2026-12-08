"""Overlay plane golden model (addon/17). Must match rtl/display/ovl_*.sv bit-exactly.

One bitmap layer (OVL_BPP = 2 by default, 1 as a build option) read by the display block and
mixed with the framebuffer palette index *before* the palette:

* overlay row r (0..n_rows-1) sits at base + r*128 and covers source row y0 + r;
  RB = 40*bpp bytes per row; 2 bpp pixel x = byte x>>2 bits [2(x&3)+1 : 2(x&3)] (pixel 0 low),
  1 bpp pixel x = byte x>>3 bit x&7;
* value == key -> transparent (1 bpp compares bit 0 only); else palette index map[v];
* an opaque overlay pixel replaces both VGA halves (pal_idx and pal_idx2): it never takes the
  RGB444 soft-H blend; a framebuffer pixel still blends with its *framebuffer* right neighbour;
* scanline dimming happens after the palette, so it applies to overlay pixels too;
* test_pattern suppresses mixing;
* an overlay FIFO miss shows the byte as key (transparent). With OVL_REPLAY = 1 the miss is
  stored in the replay shift register, so both VGA lines of the source row are transparent;
  with OVL_REPLAY = 0 (refetch) only that VGA line is affected.

CSRs (0x3A4..0x3B0) are applied through shadow registers latched at vsync (OverlayRegs).
Addresses are 25-bit PSRAM addresses; the overlay must be in RAM A or flash when PSRAM_BUS2_EN=1.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from . import display
from . import font8x8
from .frame import W, H

# ---------------------------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------------------------
CSR_OVL_CTRL = 0x3A4
CSR_OVL_BASE = 0x3A8
CSR_OVL_WIN = 0x3AC
CSR_OVL_STATUS = 0x3B0
CSR_ADDRS = (CSR_OVL_CTRL, CSR_OVL_BASE, CSR_OVL_WIN, CSR_OVL_STATUS)

MEM_RAMA_BASE = 0x100_0000
MEM_RAMB_BASE = 0x180_0000
ADDR_MASK = 0x1FF_FFFF            # 25-bit address space
OVL_BUF_OFF = 0xC_0000            # RAMA offset of the overlay buffer (30 KiB)
OVL_FONT_OFF = 0xC_8000           # RAMA offset of the font (2 KiB at 2 bpp, 1 KiB at 1 bpp)
OVL_BUF_BYTES = H * 128
OVL_FONT_BYTES = 128 * 16
OVL_BASE_DEFAULT = MEM_RAMA_BASE + OVL_BUF_OFF    # 0x10C_0000
OVL_FONT_DEFAULT = MEM_RAMA_BASE + OVL_FONT_OFF   # 0x10C_8000

ROW_STRIDE = 128
COLS = W // 8                      # 40 text columns
TEXT_ROWS = H // 8                 # 30 text rows (full-height buffer)

CTRL_WMASK = 0x000F_FFF7           # en [0], key [2:1], map [19:4]
BASE_MASK = 0x1FF_FF80             # [24:7]
WIN_MASK = 0x0000_FFFF             # y0 [7:0], h [15:8]
MAP_DEFAULT = 0x7030               # 1 -> 3 (white), 2 -> 0 (black), 3 -> 7 (orange)
CTRL_RESET = MAP_DEFAULT << 4      # 0x0007_0300
WIN_RESET = 240 << 8
UNDERRUN_MAX = 0xFFFF

# Link cost at the reference operating point (50 MHz core, SCK_DIV=1): EBh read of N bytes.
LAT_CYC = 32
BYTE_CYC = 4
LINE_CLK = 1590                    # one VGA line (800 px @ 25.157 MHz) in core clocks
FRAME_CLK = 525 * LINE_CLK         # 834,750
BURST = 16                         # overlay burst size


def map_unpack(map16: int) -> tuple:
    return tuple((map16 >> (4 * v)) & 0xF for v in range(4))


def map_pack(cmap) -> int:
    if isinstance(cmap, int):
        return cmap & 0xFFFF
    assert len(cmap) == 4
    return sum((int(c) & 0xF) << (4 * v) for v, c in enumerate(cmap))


def n_rows_of(y0: int, h: int) -> int:
    """Effective row count: (y0 >= 240) ? 0 : min(h, 240 - y0)."""
    y0 &= 0xFF
    h &= 0xFF
    return 0 if y0 >= H else min(h, H - y0)


# ---------------------------------------------------------------------------------------------
# Configuration (one frame's shadow state)
# ---------------------------------------------------------------------------------------------
@dataclass
class OverlayCfg:
    enable: bool = False
    bpp: int = 2
    key: int = 0
    cmap: tuple = map_unpack(MAP_DEFAULT)
    base: int = OVL_BASE_DEFAULT
    y0: int = 0
    h: int = 240
    replay: bool | None = None     # OVL_REPLAY build parameter; None -> 1 at 2 bpp, 0 at 1 bpp

    def __post_init__(self):
        if self.bpp not in (1, 2):
            raise ValueError("OVL_BPP must be 1 or 2")
        if self.replay is None:
            self.replay = self.bpp == 2
        if self.bpp == 2 and not self.replay:
            raise ValueError("OVL_BPP=2 requires OVL_REPLAY=1")
        self.cmap = map_unpack(map_pack(self.cmap))
        self.key &= 3

    # derived
    @property
    def rb(self) -> int:
        return 40 * self.bpp

    @property
    def key_eff(self) -> int:
        return self.key & (1 if self.bpp == 1 else 3)

    @property
    def base_eff(self) -> int:
        return self.base & BASE_MASK

    def n_rows(self) -> int:
        return n_rows_of(self.y0, self.h)

    def y_end(self) -> int:
        return (self.y0 & 0xFF) + self.n_rows()

    def active(self) -> bool:
        return bool(self.enable) and self.n_rows() != 0

    def map16(self) -> int:
        return map_pack(self.cmap)

    def ctrl_word(self) -> int:
        return (int(bool(self.enable)) | (self.key << 1) | (self.map16() << 4)) & CTRL_WMASK

    def csr_words(self) -> dict:
        """CSR address -> value to write (CTRL, BASE, WIN). bpp/replay are build parameters."""
        return {CSR_OVL_CTRL: self.ctrl_word(),
                CSR_OVL_BASE: self.base & BASE_MASK,
                CSR_OVL_WIN: ((self.h & 0xFF) << 8) | (self.y0 & 0xFF)}

    @classmethod
    def from_csr(cls, ctrl: int, base: int, win: int, bpp: int = 2, replay=None) -> "OverlayCfg":
        return cls(enable=bool(ctrl & 1), bpp=bpp, key=(ctrl >> 1) & 3,
                   cmap=map_unpack((ctrl >> 4) & 0xFFFF), base=base & BASE_MASK,
                   y0=win & 0xFF, h=(win >> 8) & 0xFF, replay=replay)

    def row_addr(self, r: int) -> int:
        """25-bit PSRAM address of overlay row r (wraps past 0x1FF_FFFF)."""
        return (self.base_eff + r * ROW_STRIDE) & ADDR_MASK


def buffer_bytes(cfg: OverlayCfg) -> int:
    """PSRAM span (bytes from base) the overlay DMA reads for this config: n_rows * 128."""
    return cfg.n_rows() * ROW_STRIDE


def fetch_bytes_per_frame(cfg: OverlayCfg) -> int:
    """Bytes the overlay DMA fetches per frame (0 when disabled)."""
    if not cfg.active():
        return 0
    return cfg.n_rows() * cfg.rb * (1 if cfg.replay else 2)


def check_placement(cfg: OverlayCfg, bus2_en: bool = False) -> None:
    """P0 read data comes from bus 0 only: a RAM-B base is unsupported with PSRAM_BUS2_EN=1."""
    lo = cfg.base_eff
    hi = (lo + max(buffer_bytes(cfg), 1) - 1) & ADDR_MASK
    if bus2_en and (lo >= MEM_RAMB_BASE or hi >= MEM_RAMB_BASE):
        raise ValueError(f"overlay base {lo:#x} in RAM B is unsupported with PSRAM_BUS2_EN=1")


def regions() -> dict:
    """RAMA-offset [start, end) of the overlay regions (for overlap checks)."""
    return {"OVL_BUF": (OVL_BUF_OFF, OVL_BUF_OFF + OVL_BUF_BYTES),
            "OVL_FONT": (OVL_FONT_OFF, OVL_FONT_OFF + OVL_FONT_BYTES)}


# ---------------------------------------------------------------------------------------------
# CSR block with vsync shadowing and the underrun counter (crac_core g_ovl)
# ---------------------------------------------------------------------------------------------
@dataclass
class OverlayRegs:
    overlay_en: bool = True            # OVERLAY_EN parameter; 0 -> window reads 0, writes ignored
    bpp: int = 2
    replay: bool | None = None
    ctrl: int = CTRL_RESET
    base: int = OVL_BASE_DEFAULT
    win: int = WIN_RESET
    underruns: int = 0
    dma_running: bool = False
    shadow: OverlayCfg = field(default=None)

    def __post_init__(self):
        if self.shadow is None:
            self.shadow = OverlayCfg(enable=False, bpp=self.bpp, replay=self.replay,
                                     key=0, cmap=map_unpack(MAP_DEFAULT), base=OVL_BASE_DEFAULT,
                                     y0=0, h=240)

    @staticmethod
    def decoded(addr: int) -> bool:
        return 0x3A4 <= addr <= 0x3B0 and (addr & 3) == 0

    def write(self, addr: int, data: int) -> None:
        if not (self.overlay_en and self.decoded(addr)):
            return
        data &= 0xFFFF_FFFF
        if addr == CSR_OVL_CTRL:
            self.ctrl = data & CTRL_WMASK
        elif addr == CSR_OVL_BASE:
            self.base = data & BASE_MASK
        elif addr == CSR_OVL_WIN:
            self.win = data & WIN_MASK
        elif addr == CSR_OVL_STATUS:
            self.underruns = 0                 # any write clears

    def read(self, addr: int) -> int:
        if not (self.overlay_en and self.decoded(addr)):
            return 0
        if addr == CSR_OVL_CTRL:
            return self.ctrl
        if addr == CSR_OVL_BASE:
            return self.base
        if addr == CSR_OVL_WIN:
            return self.win
        return (self.underruns & 0xFFFF) | (int(self.shadow.enable) << 16) | (int(self.dma_running) << 17)

    def live_cfg(self) -> OverlayCfg:
        return OverlayCfg.from_csr(self.ctrl, self.base, self.win, self.bpp, self.replay)

    def vsync(self, scan_en: bool = True) -> OverlayCfg:
        """frame_evt: copy en (&& scan_en), key, map, base, y0, n_rows into the shadow."""
        c = self.live_cfg()
        c.enable = bool(c.enable and scan_en)
        self.shadow = c
        self.dma_running = c.active()
        return c

    def miss(self, n: int = 1) -> None:
        self.underruns = min(UNDERRUN_MAX, self.underruns + n)


# ---------------------------------------------------------------------------------------------
# Buffer packing
# ---------------------------------------------------------------------------------------------
def new_buffer(rows: int = H) -> bytearray:
    return bytearray(rows * ROW_STRIDE)


def pack_row(values, bpp: int) -> bytes:
    """320 overlay values -> RB = 40*bpp bytes (pixel 0 in the low bits)."""
    v = np.asarray(values, dtype=np.uint8).reshape(W)
    if bpp == 2:
        v = (v & 3).reshape(W // 4, 4)
        return bytes((v[:, 0] | (v[:, 1] << 2) | (v[:, 2] << 4) | (v[:, 3] << 6)).astype(np.uint8))
    if bpp == 1:
        v = (v & 1).reshape(W // 8, 8)
        return bytes(sum(v[:, i] << i for i in range(8)).astype(np.uint8))
    raise ValueError("bpp must be 1 or 2")


def unpack_row(row: bytes, bpp: int) -> np.ndarray:
    """RB bytes -> (320,) uint8 overlay values."""
    b = np.frombuffer(bytes(row), dtype=np.uint8)
    if bpp == 2:
        assert b.size == 80
        return ((b[:, None] >> (2 * np.arange(4))[None, :]) & 3).reshape(W).astype(np.uint8)
    if bpp == 1:
        assert b.size == 40
        return ((b[:, None] >> np.arange(8)[None, :]) & 1).reshape(W).astype(np.uint8)
    raise ValueError("bpp must be 1 or 2")


# ---------------------------------------------------------------------------------------------
# Font and text
# ---------------------------------------------------------------------------------------------
def font_2bpp(font1: bytes = font8x8.FONT128, fg: int = 1, shadow: int | None = 2) -> bytes:
    """1 bpp code-indexed font (8 B/glyph) -> 2 bpp font (16 B/glyph, 2 B per row).

    Foreground pixels get `fg`; `shadow` goes to (+1, +1) of each foreground pixel when that spot
    is inside the 8x8 cell and not foreground itself. Everything else is 0.
    """
    n = len(font1) // 8
    out = bytearray(16 * n)
    for g in range(n):
        bits = np.array([[(font1[8 * g + r] >> c) & 1 for c in range(8)] for r in range(8)], bool)
        vals = np.zeros((8, 8), np.uint8)
        if shadow is not None:
            sh = np.zeros((8, 8), bool)
            sh[1:, 1:] = bits[:-1, :-1]
            vals[sh & ~bits] = shadow & 3
        vals[bits] = fg & 3
        for r in range(8):
            v = vals[r]
            out[16 * g + 2 * r] = int(v[0] | (v[1] << 2) | (v[2] << 4) | (v[3] << 6))
            out[16 * g + 2 * r + 1] = int(v[4] | (v[5] << 2) | (v[6] << 4) | (v[7] << 6))
    return bytes(out)


def font_image(bpp: int, color: int = 1, shadow: int | None = 2, font1: bytes = font8x8.FONT128) -> bytes:
    """Bytes to place at the font base: 1 KiB (1 bpp) or 2 KiB (2 bpp)."""
    if bpp == 1:
        return bytes(font1)
    return font_2bpp(font1, fg=color, shadow=shadow)


def _cells(x_char: int, y_char: int, text: str):
    """(col, row, code) per character; '\\n' moves to the next text row at column x_char."""
    col, row = x_char, y_char
    for ch in text:
        if ch == "\n":
            col, row = x_char, row + 1
            continue
        if not (0 <= col < COLS) or row < 0:
            raise ValueError(f"text cell ({col},{row}) outside the 40-column overlay")
        c = ord(ch)
        yield col, row, (c if c < 128 else 0)
        col += 1


def draw_text(buf: bytearray, x_char: int, y_char: int, text: str, bpp: int = 2,
              color: int = 1, shadow: int | None = 2, font: bytes = font8x8.FONT128) -> bytearray:
    """Draw `text` into an overlay buffer (bytes relative to OVL_BASE). Each character overwrites its
    whole 8x8 cell: glyph row r -> (8*y_char + r)*128 + x_char*bpp, bpp bytes. At 1 bpp `color`
    and `shadow` are ignored (foreground = 1)."""
    fimg = font_image(bpp, color, shadow, font)
    for col, row, code in _cells(x_char, y_char, text):
        for r in range(8):
            dst = (8 * row + r) * ROW_STRIDE + col * bpp
            if dst + bpp > len(buf):
                raise ValueError("text row outside the overlay buffer")
            src = code * 8 * bpp + r * bpp
            buf[dst: dst + bpp] = fimg[src: src + bpp]
    return buf


def text_copy_ops(font_base: int, buf_base: int, col: int, row: int, text: str, bpp: int = 2) -> list:
    """COPY-engine sequence drawing `text`: [(src, dst, len)], 8 copies of `bpp` bytes per glyph.
    Font in memory at font_base (font_image layout), overlay rows at buf_base + r*128."""
    ops = []
    for c, rw, code in _cells(col, row, text):
        for r in range(8):
            ops.append((font_base + code * 8 * bpp + r * bpp,
                        buf_base + (8 * rw + r) * ROW_STRIDE + c * bpp, bpp))
    return ops


# ---------------------------------------------------------------------------------------------
# Decode and mix
# ---------------------------------------------------------------------------------------------
def _row_bytes(mem, off: int, rb: int) -> bytes:
    out = bytearray(rb)
    lo, hi = max(off, 0), min(off + rb, len(mem))
    if hi > lo:
        out[lo - off: hi - off] = bytes(mem[lo:hi])
    return bytes(out)


def _keyfill(cfg: OverlayCfg) -> int:
    return (cfg.key_eff * 0x55) if cfg.bpp == 2 else (0xFF if cfg.key_eff & 1 else 0x00)


def decode_lines(ovl_mem, cfg: OverlayCfg, misses=None, mem_base: int | None = None):
    """Per VGA line overlay state -> (values (480,320) uint8, opaque (480,320) bool).

    `ovl_mem` holds the overlay buffer: index 0 = OVL_BASE, unless `mem_base` is given, in which
    case it is a memory image whose index 0 is 25-bit address mem_base.
    `misses` = iterable of (vga_line, byte_index) FIFO misses. With replay, a miss must be on an
    even line and also covers the following odd line (the SR stores the key fill).
    """
    vals = np.zeros((2 * H, W), np.uint8)
    opq = np.zeros((2 * H, W), bool)
    if not cfg.active():
        return vals, opq
    miss_by_line: dict = {}
    for line, byte in (misses or ()):
        if cfg.replay:
            if line & 1:
                raise ValueError("replay mode: the FIFO is only read on even VGA lines")
            lines = (line, line + 1)
        else:
            lines = (line,)
        for ln in lines:
            miss_by_line.setdefault(ln, set()).add(byte)
    kf = _keyfill(cfg)
    y0, ye = cfg.y0 & 0xFF, cfg.y_end()
    for y in range(y0, ye):
        r = y - y0
        off = (cfg.row_addr(r) - mem_base) if mem_base is not None else r * ROW_STRIDE
        raw = _row_bytes(ovl_mem, off, cfg.rb)
        for ln in (2 * y, 2 * y + 1):
            row = bytearray(raw)
            for b in miss_by_line.get(ln, ()):
                row[b] = kf
            v = unpack_row(row, cfg.bpp)
            vals[ln] = v
            opq[ln] = (v & 1) != (cfg.key_eff & 1) if cfg.bpp == 1 else v != cfg.key_eff
    return vals, opq


def decode(ovl_mem, cfg: OverlayCfg, misses=None, mem_base: int | None = None):
    """Source-row overlay -> (values (240,320), opaque (240,320)). `misses` = (y_src, byte)
    (replay semantics: the whole source row byte is transparent)."""
    lm = None if misses is None else [(2 * y, b) for y, b in misses]
    if lm is not None and not cfg.replay:
        lm = lm + [(ln + 1, b) for ln, b in lm]
    vals, opq = decode_lines(ovl_mem, cfg, lm, mem_base)
    return vals[0::2], opq[0::2]


def mix_frame(index_frame: np.ndarray, ovl_mem, cfg: OverlayCfg, misses=None,
              mem_base: int | None = None) -> np.ndarray:
    """Mix the overlay into a (240,320) palette-index frame (no soft-H, no test pattern)."""
    idx = np.asarray(index_frame, dtype=np.uint8)
    vals, opq = decode(ovl_mem, cfg, misses, mem_base)
    cm = np.array(cfg.cmap, dtype=np.uint8)
    return np.where(opq, cm[vals], idx).astype(np.uint8)


def overlay_index_lines(ovl_mem, cfg: OverlayCfg, misses=None, mem_base: int | None = None,
                        test_pattern: bool = False):
    """(opq1, oidx1) per VGA line and source pixel, as registered into pix stage 1."""
    vals, opq = decode_lines(ovl_mem, cfg, misses, mem_base)
    if test_pattern:
        opq = np.zeros_like(opq)
    return opq, np.array(cfg.cmap, dtype=np.uint8)[vals]


def vga_with_overlay(idx: np.ndarray, ovl_mem, cfg: OverlayCfg, pal=display.DEFAULT_PALETTE,
                     rgb_bits: int = 6, scanlines: bool = False, soft_h: bool = False,
                     test_pattern: bool = False, misses=None, mem_base: int | None = None) -> np.ndarray:
    """(240,320) indices + overlay -> (480,640) VGA codes, as display_top/pix_out produce them.
    `misses` = (vga_line, byte) FIFO misses (see decode_lines). Overlay off -> identical to
    display.vga_from_index."""
    if test_pattern:
        return display.vga_test_pattern(pal, rgb_bits, scanlines)
    if not cfg.active():
        return display.vga_from_index(idx, pal=pal, rgb_bits=rgb_bits, scanlines=scanlines, soft_h=soft_h)
    ovl = overlay_index_lines(ovl_mem, cfg, misses, mem_base)
    return display.vga_from_index(idx, pal=pal, rgb_bits=rgb_bits, scanlines=scanlines,
                                  soft_h=soft_h, ovl=ovl)


# ---------------------------------------------------------------------------------------------
# Bandwidth arithmetic (spec section 1.1; est. at 50 MHz core, SCK_DIV=1)
# ---------------------------------------------------------------------------------------------
def burst_clk(n: int) -> int:
    return LAT_CYC + BYTE_CYC * n


def row_fetch_clk(rb: int, burst: int = BURST) -> int:
    t, left = 0, rb
    while left > 0:
        n = min(burst, left)
        t += burst_clk(n)
        left -= n
    return t


def bandwidth_row(bpp_bits: int, replay: bool) -> dict:
    """Bytes and bus clocks per *source* row for a full-width overlay of `bpp_bits` per pixel."""
    rb = 40 * bpp_bits
    passes = 1 if replay else 2
    clk = passes * row_fetch_clk(rb)
    return {"bytes": passes * rb, "clk": clk, "share": clk * H / FRAME_CLK}


def band_share(bpp_bits: int, replay: bool, rows: int) -> float:
    return bandwidth_row(bpp_bits, replay)["clk"] * rows / FRAME_CLK


# ---------------------------------------------------------------------------------------------
# Golden demo content shared by the model tests and the RTL benches
# ---------------------------------------------------------------------------------------------
HUD_LINES = ((1, 1, "CRAC overlay 0123456789", 1),
             (1, 2, "!\"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~", 3),
             (1, 28, "LLM> The quick brown fox jumps", 1),
             (1, 29, "over the lazy dog. QWERTY gjpqy", 3))


def hud_demo(bpp: int = 2) -> bytearray:
    """Full-height overlay buffer (240 x 128 B) with the HUD_LINES text (2 bpp: fg 1/3, shadow 2)."""
    buf = new_buffer()
    for col, row, text, color in HUD_LINES:
        draw_text(buf, col, row, text, bpp, color=color if bpp == 2 else 1)
    return buf
