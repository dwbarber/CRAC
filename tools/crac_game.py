#!/usr/bin/env python3
"""Playable CRAC host Pong game driving the PSRAM ring-buffer command processor.

Uses only CSR reads/writes and Port 3 PSRAM writes (works over UART on Basys 3
via tools/crac_uart.py or headless via SimTransport + cracmodel).
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path
from typing import Protocol

# Allow running directly as `python3 tools/crac_game.py`
_REPO = Path(__file__).resolve().parent.parent
if str(_REPO / "model") not in sys.path:
    sys.path.insert(0, str(_REPO / "model"))

from cracmodel import cmdproc as cp, fixed, raster, record
from cracmodel.csr import CSR

# Screen dimensions and default PSRAM ring-buffer placement (additive region)
W, H = 320, 240
DEFAULT_RB_BASE = 0x103F000
DEFAULT_RB_LOG2 = 12  # 4 KiB ring buffer

# CTRL value: run=1 (bit 0), scene_owner=1 (bit 1), clear_color_en=1 (bit 4), clear_color=0 ([15:12]), clear_z_en=0, z_clear=0xFF ([23:16])
CTRL_DIRECT_CLEAR = (1 << 0) | (1 << 1) | (1 << 4) | (0xFF << 16)

# 7-segment bitmaps for digits 0..9: bits [a, b, c, d, e, f, g]
SEG7 = (
    0b1111110,  # 0
    0b0110000,  # 1
    0b1101101,  # 2
    0b1111001,  # 3
    0b0110011,  # 4
    0b1011011,  # 5
    0b1011111,  # 6
    0b1110000,  # 7
    0b1111111,  # 8
    0b1111011,  # 9
)


class Transport(Protocol):
    def wr(self, addr: int, val: int) -> None: ...
    def rd(self, addr: int) -> int: ...
    def write_mem(self, addr: int, data: bytes) -> None: ...


class UartTransport:
    """Adapter around tools.crac_uart.Crac for Basys 3 hardware."""

    def __init__(self, crac):
        self.crac = crac

    def wr(self, addr: int, val: int) -> None:
        self.crac.wr(addr, val)

    def rd(self, addr: int) -> int:
        return self.crac.rd(addr)

    def write_mem(self, addr: int, data: bytes) -> None:
        self.crac.write_mem(addr, data)


class SimTransport:
    """In-memory CRAC ring-buffer + rasterizer transport for headless runs & tests."""

    def __init__(self, psram_size: int = 0x80000):
        self.mem = bytearray(psram_size)
        self.csrs: dict[int, int] = {}
        self.pad_state = 0
        self.frames: list = []
        self.fence_history: list[int] = []
        self.rb_base = 0
        self.rb_size = 1 << DEFAULT_RB_LOG2
        self.rptr = 0
        self.wptr = 0
        self.fence = 0
        self.err = False
        self.en = False
        self.irq_ext_status = 0
        self.irq_ext_en = 0
        self._pending_words: list[int] = []

    def _mem_off(self, addr: int) -> int:
        return addr & 0x7FFFF

    def wr(self, addr: int, val: int) -> None:
        val &= 0xFFFFFFFF
        self.csrs[addr] = val
        if addr == CSR["CP_RB_BASE"]:
            self.rb_base = self._mem_off(val)
        elif addr == CSR["CP_RB_SIZE"]:
            self.rb_size = 1 << (val & 0x1F)
        elif addr == CSR["CP_CTRL"]:
            if val & 2:
                self.rptr = 0
                self.wptr = 0
                self.fence = 0
                self.err = False
            self.en = bool(val & 1)
        elif addr == CSR["IRQ_EXT_STATUS"]:
            self.irq_ext_status &= ~val
        elif addr == CSR["IRQ_EXT_EN"]:
            self.irq_ext_en = val
        elif addr == CSR["CP_RB_WPTR"]:
            self.wptr = val & 0xFFFF
            if self.en:
                self._drain_cp()

    def rd(self, addr: int) -> int:
        if addr == CSR["CP_RB_RPTR"]:
            return self.rptr
        if addr == CSR["CP_FENCE"]:
            return self.fence
        if addr == CSR["IRQ_EXT_STATUS"]:
            return self.irq_ext_status
        if addr == CSR["PAD"]:
            return self.pad_state
        return self.csrs.get(addr, 0)

    def write_mem(self, addr: int, data: bytes) -> None:
        off = self._mem_off(addr)
        self.mem[off : off + len(data)] = data

    def _drain_cp(self) -> None:
        csr_writes, fences, new_rptr, err = cp.execute_ring(
            self.mem, self.rb_base, self.rb_size, self.rptr, self.wptr
        )
        self.rptr = new_rptr
        self.err = self.err or err
        for caddr, cval in csr_writes:
            if caddr == CSR["RASTER_PUSH"]:
                if cval == cp.END_FRAME_WORD:
                    tris = raster.split_frames(self._pending_words + [cp.END_FRAME_WORD])[0]
                    fb, _ = raster.Renderer(clear_color=0, clear_color_en=True, clear_z_en=False).frame(tris)
                    self.frames.append(fb)
                    self._pending_words.clear()
                else:
                    self._pending_words.append(cval)
            else:
                self.csrs[caddr] = cval
        for f in fences:
            self.fence = f
            self.fence_history.append(f)
            self.irq_ext_status |= 0x1


class RingSubmitter:
    """Manages PSRAM ring buffer pointer arithmetic, wraparound writes, and fences."""

    def __init__(
        self,
        transport: Transport,
        rb_base: int = DEFAULT_RB_BASE,
        size_log2: int = DEFAULT_RB_LOG2,
    ):
        self.t = transport
        self.rb_base = rb_base
        self.size_log2 = size_log2
        self.rb_size = 1 << size_log2
        self.wptr = 0
        self.fence_id = 0
        self.wraps = 0

    def init_cp(self) -> None:
        self.t.wr(CSR["CP_RB_BASE"], self.rb_base)
        self.t.wr(CSR["CP_RB_SIZE"], self.size_log2)
        self.t.wr(CSR["IRQ_EXT_EN"], 0x1)
        self.t.wr(CSR["CP_CTRL"], 0x3)  # en=1 | rst_ptrs=1
        self.wptr = 0
        self.fence_id = 0

    def _wait_space(self, nbytes: int, timeout_s: float = 2.0) -> None:
        assert nbytes <= self.rb_size, f"packet {nbytes}B exceeds ring size {self.rb_size}B"
        deadline = time.monotonic() + timeout_s
        while True:
            rptr = self.t.rd(CSR["CP_RB_RPTR"]) & 0xFFFF
            used = (self.wptr - rptr) & 0xFFFF
            if self.rb_size - used >= nbytes:
                return
            if time.monotonic() > deadline:
                raise TimeoutError(f"ring full: wptr={self.wptr} rptr={rptr}")
            time.sleep(0.001)

    def submit(self, words: list[int], wait_fence: bool = True) -> int:
        self.fence_id = (self.fence_id + 1) & 0xFFFFFFFF
        pkt = list(words) + cp.cmd_fence(self.fence_id)
        raw = cp.encode_bytes(pkt)
        nbytes = len(raw)
        self._wait_space(nbytes)

        mask = self.rb_size - 1
        off = self.wptr & mask
        first = min(nbytes, self.rb_size - off)
        self.t.write_mem(self.rb_base + off, raw[:first])
        if first < nbytes:
            self.t.write_mem(self.rb_base, raw[first:])
            self.wraps += 1

        self.wptr = (self.wptr + nbytes) & 0xFFFF
        self.t.wr(CSR["CP_RB_WPTR"], self.wptr)

        if wait_fence:
            self.wait_fence(self.fence_id)
        return self.fence_id

    def wait_fence(self, target: int, timeout_s: float = 2.0) -> None:
        deadline = time.monotonic() + timeout_s
        while True:
            if self.t.rd(CSR["CP_FENCE"]) == target:
                self.t.wr(CSR["IRQ_EXT_STATUS"], 0x1)
                return
            if time.monotonic() > deadline:
                raise TimeoutError(f"fence timeout waiting for {target:#x}")
            time.sleep(0.001)


def rect_tris(x0: int, y0: int, x1: int, y1: int, color: int, tri_id: int = 0) -> list[tuple]:
    """Emit 2 CCW screen-space triangles for an axis-aligned rectangle."""
    x0 = max(0, min(W - 1, int(x0)))
    x1 = max(0, min(W - 1, int(x1)))
    y0 = max(0, min(H - 1, int(y0)))
    y1 = max(0, min(H - 1, int(y1)))
    if x1 <= x0 or y1 <= y0:
        return []
    h = record.Header(pal_base=color & 0xF, z_test=False, z_write=False, tri_id=tri_id & 0xFF)
    v00 = record.Vertex(fixed.s11_4(x0), fixed.s11_4(y0), 0, 0)
    v10 = record.Vertex(fixed.s11_4(x1), fixed.s11_4(y0), 0, 0)
    v11 = record.Vertex(fixed.s11_4(x1), fixed.s11_4(y1), 0, 0)
    v01 = record.Vertex(fixed.s11_4(x0), fixed.s11_4(y1), 0, 0)
    return [(h, [v00, v10, v11]), (h, [v00, v11, v01])]


def digit_tris(digit: int, x: int, y: int, color: int = 15) -> list[tuple]:
    """Emit 7-segment triangles for a single decimal digit (0..9)."""
    bits = SEG7[digit % 10]
    t = 2  # stroke thickness
    w, h = 10, 16
    segs = [
        (x, y, x + w, y + t),                     # a (top)
        (x + w - t, y, x + w, y + h // 2),        # b (top-right)
        (x + w - t, y + h // 2, x + w, y + h),    # c (bot-right)
        (x, y + h - t, x + w, y + h),             # d (bottom)
        (x, y + h // 2, x + t, y + h),            # e (bot-left)
        (x, y, x + t, y + h // 2),                # f (top-left)
        (x, y + h // 2 - 1, x + w, y + h // 2 + 1),  # g (middle)
    ]
    out: list[tuple] = []
    for idx, box in enumerate(segs):
        if bits & (1 << (6 - idx)):
            out.extend(rect_tris(*box, color=color, tri_id=idx))
    return out


class PongGame:
    """Fixed-timestep Pong state machine emitting CRAC ring-buffer command packets."""

    def __init__(self):
        self.pad_h = 44
        self.pad_w = 8
        self.ball_sz = 8
        self.p1_y = (H - self.pad_h) // 2
        self.p2_y = (H - self.pad_h) // 2
        self.ball_x = W // 2
        self.ball_y = H // 2
        self.ball_vx = 4
        self.ball_vy = 3
        self.score1 = 0
        self.score2 = 0
        self.frame_idx = 0

    def step(self, pad_up: bool = False, pad_down: bool = False) -> None:
        # Player 1 paddle (left)
        if pad_up:
            self.p1_y = max(8, self.p1_y - 5)
        if pad_down:
            self.p1_y = min(H - 8 - self.pad_h, self.p1_y + 5)

        # AI paddle (right) tracks ball with capped speed
        p2_mid = self.p2_y + self.pad_h // 2
        if self.ball_y + self.ball_sz // 2 < p2_mid - 2:
            self.p2_y = max(8, self.p2_y - 3)
        elif self.ball_y + self.ball_sz // 2 > p2_mid + 2:
            self.p2_y = min(H - 8 - self.pad_h, self.p2_y + 3)

        # Ball motion + top/bottom walls
        self.ball_x += self.ball_vx
        self.ball_y += self.ball_vy
        if self.ball_y <= 6:
            self.ball_y = 6
            self.ball_vy = abs(self.ball_vy)
        elif self.ball_y + self.ball_sz >= H - 6:
            self.ball_y = H - 6 - self.ball_sz
            self.ball_vy = -abs(self.ball_vy)

        # Left paddle collision (x = 16..24)
        if (
            self.ball_vx < 0
            and 16 <= self.ball_x <= 16 + self.pad_w
            and self.p1_y - self.ball_sz <= self.ball_y <= self.p1_y + self.pad_h
        ):
            self.ball_x = 16 + self.pad_w
            self.ball_vx = abs(self.ball_vx)

        # Right paddle collision (x = W-24..W-16)
        if (
            self.ball_vx > 0
            and W - 16 - self.pad_w <= self.ball_x + self.ball_sz <= W - 16
            and self.p2_y - self.ball_sz <= self.ball_y <= self.p2_y + self.pad_h
        ):
            self.ball_x = W - 16 - self.pad_w - self.ball_sz
            self.ball_vx = -abs(self.ball_vx)

        # Scoring
        if self.ball_x < 0:
            self.score2 = (self.score2 + 1) % 10
            self._reset_ball(direction=1)
        elif self.ball_x > W:
            self.score1 = (self.score1 + 1) % 10
            self._reset_ball(direction=-1)

        self.frame_idx += 1

    def _reset_ball(self, direction: int) -> None:
        self.ball_x = W // 2 - self.ball_sz // 2
        self.ball_y = H // 2 - self.ball_sz // 2
        self.ball_vx = 4 * direction

    def scene_tris(self) -> list[tuple]:
        tris: list[tuple] = []
        # Top and bottom borders
        tris.extend(rect_tris(0, 0, W - 1, 5, color=7, tri_id=1))
        tris.extend(rect_tris(0, H - 5, W - 1, H - 1, color=7, tri_id=2))
        # Center dashed line
        for y in range(12, H - 12, 20):
            tris.extend(rect_tris(W // 2 - 2, y, W // 2 + 2, y + 10, color=8, tri_id=3))
        # Paddles & ball
        tris.extend(rect_tris(16, self.p1_y, 16 + self.pad_w, self.p1_y + self.pad_h, color=10, tri_id=4))
        tris.extend(rect_tris(W - 16 - self.pad_w, self.p2_y, W - 16, self.p2_y + self.pad_h, color=12, tri_id=5))
        tris.extend(rect_tris(self.ball_x, self.ball_y, self.ball_x + self.ball_sz, self.ball_y + self.ball_sz, color=15, tri_id=6))
        # Scores
        tris.extend(digit_tris(self.score1, W // 2 - 36, 16, color=14))
        tris.extend(digit_tris(self.score2, W // 2 + 26, 16, color=14))
        return tris

    def build_frame_packets(self, first_frame: bool = False) -> list[int]:
        """Build ring-buffer command words (SET_REG, PUSH_WORDS, SWAP, WAIT_IDLE)."""
        words: list[int] = []
        if first_frame:
            words.extend(cp.cmd_set_reg(CSR["CTRL"], CTRL_DIRECT_CLEAR))
        tri_words: list[int] = []
        for h, vs in self.scene_tris():
            tri_words.extend(record.tri_words(h, vs))
        words.extend(cp.cmd_push_words(tri_words))
        words.extend(cp.cmd_swap())
        words.extend(cp.cmd_wait_idle(0x01))
        return words


def run_game(transport: Transport, nframes: int, rb_log2: int = DEFAULT_RB_LOG2, script=None) -> tuple[PongGame, RingSubmitter]:
    """Run Pong for `nframes` frames over `transport` via the ring buffer."""
    sub = RingSubmitter(transport, size_log2=rb_log2)
    sub.init_cp()
    game = PongGame()
    for i in range(nframes):
        if script is not None:
            up, down = script(i, game)
        else:
            pad = transport.rd(CSR["PAD"])
            # SNES UP = bit 4, DOWN = bit 5 (active-high in PAD register)
            up = bool(pad & (1 << 4))
            down = bool(pad & (1 << 5))
        game.step(pad_up=up, pad_down=down)
        pkts = game.build_frame_packets(first_frame=(i == 0))
        sub.submit(pkts, wait_fence=True)
    return game, sub


def main() -> None:
    ap = argparse.ArgumentParser(description="CRAC ring-buffer Pong host game")
    ap.add_argument("--port", help="Serial port for Basys 3 UART (e.g. /dev/ttyUSB1)")
    ap.add_argument("--baud", type=int, default=1_000_000)
    ap.add_argument("--sim-frames", type=int, default=30, help="Frames to run in headless SimTransport mode")
    ap.add_argument("--out-dir", type=Path, help="Optional directory to save PNG frames (requires Pillow)")
    args = ap.parse_args()

    if args.port:
        from tools import crac_uart
        tr: Transport = UartTransport(crac_uart.Crac(args.port, args.baud))
        run_game(tr, nframes=10_000)
    else:
        sim = SimTransport()
        # Simple AI vs AI demo script
        def ai_p1(_i, g: PongGame):
            mid = g.p1_y + g.pad_h // 2
            return (g.ball_y < mid - 3, g.ball_y > mid + 3)

        game, sub = run_game(sim, nframes=args.sim_frames, script=ai_p1)
        print(
            f"Simulated {len(sim.frames)} frames, score={game.score1}-{game.score2}, "
            f"wptr={sub.wptr}, ring_wraps={sub.wraps}, last_fence={sub.fence_id}"
        )
        if args.out_dir:
            from PIL import Image
            from cracmodel import display
            args.out_dir.mkdir(parents=True, exist_ok=True)
            for idx, fb in enumerate(sim.frames):
                rgb = display.vga_from_index(fb)
                Image.fromarray(rgb).save(args.out_dir / f"pong_{idx:03d}.png")


if __name__ == "__main__":
    main()
