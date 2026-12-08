#!/usr/bin/env python3
"""rt_render.py (S6): Build a CRAC RT scene + BVH, render with the golden model, or drive
addon/16b raygen -> shadow -> compute shade on the Basys 3 FPGA via tools/crac_uart.py.

Modes:
  --model     Render using cracmodel.rt_frame.render_rt_frame and save RGB preview PNG.
  --dry-run   Build scene + BVH and verify the full UART CSR/Port-3 command sequence (no HW).
  --sim       Run the full crac_uart.Crac byte-level protocol against an in-process RT+compute
              UART bridge emulator, read back FB0, diff against the golden model, and write PNGs.
  --port DEV  Upload scene + shade kernel and run raygen/shadow/shade on Basys 3 over UART.

Examples:
  python3 tools/rt_render.py --model --out build/rt_frame/model.png
  python3 tools/rt_render.py --dry-run --scene demo
  python3 tools/rt_render.py --sim --scene simple --region 0,0,64,48 --out build/rt_sim.png --diff build/rt_diff.png
  python3 tools/rt_render.py --port /dev/ttyUSB1 --scene demo --readback --compare --out build/rt_hw.png
"""
from __future__ import annotations

import argparse
import json
import struct
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image

REPO = Path(__file__).resolve().parents[1]
for _p in (REPO / "model", REPO / "tools"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import crac_uart  # noqa: E402
from cracmodel import compute as cm  # noqa: E402
from cracmodel import display, frame  # noqa: E402
from cracmodel import rt_frame as rf  # noqa: E402
from cracmodel import rt_unit as rt  # noqa: E402
from cracmodel.csr import CRAC_ID  # noqa: E402


# ---------------------------------------------------------------------------
# Scene construction helpers
# ---------------------------------------------------------------------------

def _parse_vec3(s: str) -> tuple[int, int, int]:
    parts = [int(x.strip(), 0) for x in s.split(",")]
    if len(parts) != 3:
        raise ValueError(f"expected 3 comma-separated ints, got {s!r}")
    return parts[0], parts[1], parts[2]


def _parse_region(s: str) -> tuple[int, int, int, int]:
    parts = [int(x.strip(), 0) for x in s.split(",")]
    if len(parts) != 4:
        raise ValueError(f"expected X0,Y0,W,H, got {s!r}")
    x0, y0, w, h = parts
    if x0 < 0 or y0 < 0 or w <= 0 or h <= 0 or x0 + w > rf.FB_W or y0 + h > rf.FB_H:
        raise ValueError(f"region {parts} outside {rf.FB_W}x{rf.FB_H}")
    if (x0 % 2) != 0 or (w % 2) != 0:
        raise ValueError(f"region x0={x0} and w={w} must be even")
    return x0, y0, w, h


def _simple_objects():
    floor = [
        ((-3200, 0, -2600), (3200, 0, -2600), (3200, 0, 3600)),
        ((-3200, 0, -2600), (3200, 0, 3600), (-3200, 0, 3600)),
    ]
    floor = rf._orient(floor, (0, -1000, 500))
    return [
        ("floor", floor, (8, 4)),
        ("cube", rf._box((0, 600, 400), (600, 600, 600)), (4, 4)),
    ]


def _pyramid_objects():
    floor = [
        ((-3200, 0, -2600), (3200, 0, -2600), (3200, 0, 3600)),
        ((-3200, 0, -2600), (3200, 0, 3600), (-3200, 0, 3600)),
    ]
    floor = rf._orient(floor, (0, -1000, 500))
    return [
        ("floor", floor, (8, 4)),
        ("pyramid", rf._pyramid((-800, 0, 200), 650, 1400), (12, 3)),
        ("box", rf._box((900, 450, 500), (450, 450, 450)), (4, 4)),
    ]


def _scene_from_json(path: Path) -> tuple[list, dict]:
    spec = json.loads(path.read_text())
    objs = []
    for item in spec["objects"]:
        kind = item["type"]
        mat = tuple(item.get("mat", [4, 4]))
        name = item.get("name", kind)
        if kind == "box":
            tris = rf._box(tuple(item["center"]), tuple(item["half"]))
        elif kind == "pyramid":
            tris = rf._pyramid(tuple(item["base"]), int(item["half"]), int(item["height"]))
        elif kind == "sphere":
            tris = rf._sphere(tuple(item["center"]), int(item["radius"]),
                              int(item.get("slices", 6)), int(item.get("stacks", 4)))
        elif kind == "tris":
            tris = [tuple(tuple(int(c) for c in v) for v in t) for t in item["tris"]]
        else:
            raise ValueError(f"unknown object type {kind!r}")
        objs.append((name, tris, mat))
    return objs, spec


def build_scene(
    scene_name: str = "demo",
    cam_pos: tuple[int, int, int] | None = None,
    look_at: tuple[int, int, int] | None = None,
    light: tuple[int, int, int] | None = None,
    hfov_deg: float = 60.0,
) -> rf.RtScene:
    """Build an RtScene (BVH2 + packed triangles + camera + shade table)."""
    if scene_name == "demo" and cam_pos is None and look_at is None and light is None and hfov_deg == 60.0:
        return rf.demo_scene()

    default_pos = (0, 2600, -5600)
    default_look = (0, 300, 600)
    default_light = (-2600, 5200, -1400)
    bg = 15
    t_min = 8

    if scene_name == "demo":
        base = rf.demo_scene()
        objs = [(name, [base.tris[i] for i in ids], base.mats[ids[0]]) for name, ids in base.names.items()]
    elif scene_name == "simple":
        objs = _simple_objects()
    elif scene_name == "pyramid":
        objs = _pyramid_objects()
    else:
        p = Path(scene_name)
        if not p.exists():
            raise ValueError(f"unknown scene {scene_name!r} (expected demo|simple|pyramid or JSON file)")
        objs, spec = _scene_from_json(p)
        default_pos = tuple(spec.get("cam_pos", default_pos))
        default_look = tuple(spec.get("look_at", default_look))
        default_light = tuple(spec.get("light", default_light))
        bg = int(spec.get("bg", bg))
        t_min = int(spec.get("t_min", t_min))
        hfov_deg = float(spec.get("hfov_deg", hfov_deg))

    cam = rf.make_camera(
        pos=cam_pos or default_pos,
        look_at=look_at or default_look,
        light=light or default_light,
        hfov_deg=hfov_deg,
    )
    return rf.make_scene(objs, cam, bg=bg, t_min=t_min)


# ---------------------------------------------------------------------------
# Byte-level UART bridge emulator (for --dry-run and --sim without hardware)
# ---------------------------------------------------------------------------

class SimRtBridge:
    """Serial-port emulator implementing uart_csr_bridge.sv + Port 3 PSRAM + RT unit + Compute core."""

    def __init__(self, execute: bool = True, mem_bytes: int = rf.MEM_BYTES):
        self.execute = execute
        self.mem = bytearray(mem_bytes)
        self.regs: dict[int, int] = {
            crac_uart.REGS["ID"]: CRAC_ID,
            crac_uart.REGS["STATUS"]: 0x81,
            crac_uart.REGS["RT_CTRL"]: rt.T_MIN_RESET << rt.CTRL_TMIN_SHIFT,
        }
        self.rx = bytearray()
        self.tx = bytearray()
        self.prog = [0] * 48
        self.pidx = 0
        self.t_min = rt.T_MIN_RESET
        self.last_ovf = 0
        self.wr_count = 0
        self.rd_count = 0
        self.p3_bytes_written = 0
        self.rt_gos: list[tuple[int, int]] = []    # (mode, span_word)
        self.comp_gos: list[tuple[int, int]] = []  # (grid_w, grid_h)

    def write(self, b: bytes) -> None:
        self.rx += b
        while self.rx:
            c = self.rx[0]
            if c == ord("W") and len(self.rx) >= 7:
                a, d = struct.unpack("<HI", self.rx[1:7])
                del self.rx[:7]
                self._wr(a, d)
                self.tx += b"K"
            elif c == ord("R") and len(self.rx) >= 3:
                (a,) = struct.unpack("<H", self.rx[1:3])
                del self.rx[:3]
                self.tx += struct.pack("<I", self._rd(a))
            elif c not in (ord("W"), ord("R")):
                del self.rx[:1]
            else:
                break

    def read(self, n: int) -> bytes:
        out = bytes(self.tx[:n])
        del self.tx[:n]
        return out

    def reset_input_buffer(self) -> None:
        self.tx.clear()

    def _off(self, addr: int) -> int:
        o = (addr & 0x1FF_FFFF) - crac_uart.RAMA
        if not (0 <= o < len(self.mem)):
            raise ValueError(f"PSRAM address {addr:#x} outside {len(self.mem):#x} B Chip A image")
        return o

    def _wr(self, a: int, d: int) -> None:
        self.wr_count += 1
        R = crac_uart.REGS
        if a == R["PORT3_WDATA"]:
            p = self.regs.get(R["PORT3_ADDR"], 0)
            o = self._off(p)
            self.mem[o:o + 4] = d.to_bytes(4, "little")
            self.regs[R["PORT3_ADDR"]] = p + 4
            self.p3_bytes_written += 4
            return
        self.regs[a] = d
        if a == R["COMP_PIDX"]:
            self.pidx = d & 0x3F
        elif a == R["COMP_PDATA"]:
            if self.pidx < 48:
                self.prog[self.pidx] = d & 0xFFFF
            self.pidx = (self.pidx + 1) & 0x3F
        elif a == R["COMP_CTRL"] and (d & 1):
            g = self.regs.get(R["COMP_GRID"], 0)
            gw, gh = g & 0xFFFF, g >> 16
            self.comp_gos.append((gw, gh))
            if self.execute:
                a01 = self.regs.get(R["COMP_ARG01"], 0)
                a23 = self.regs.get(R["COMP_ARG23"], 0)
                cm.run_dispatch(
                    self.prog, self.mem, gw, gh,
                    self._off(self.regs[R["COMP_BASE0"]]),
                    self._off(self.regs[R["COMP_BASE1"]]),
                    (a01 & 0xFFFF, a01 >> 16, a23 & 0xFFFF, a23 >> 16),
                )
            self.regs[R["COMP_CTRL"]] = 0x4  # done=1, busy=0
        elif a == R["RT_CTRL"]:
            prev = self.t_min
            self.t_min = rt.effective_t_min(d, prev)
            if d & rt.CTRL_GO:
                mode = (d & rt.CTRL_MODE_MASK) >> rt.CTRL_MODE_SHIFT
                span_w = self.regs.get(R["RT_SPAN"], 0)
                self.rt_gos.append((mode, span_w))
                if self.execute:
                    self.last_ovf = rt.run_go(
                        self.mem, d,
                        self._off(self.regs[R["RT_BVH_BASE"]]),
                        self._off(self.regs[R["RT_TRI_BASE"]]),
                        self._off(self.regs[R["RT_RAY_BASE"]]) if self.regs.get(R["RT_RAY_BASE"]) else 0,
                        self._off(self.regs[R["RT_HIT_BASE"]]),
                        self.regs.get(R["RT_COUNT"], 0) & 0xFFFF,
                        self._off(self.regs[R["RT_CAM_BASE"]]) if self.regs.get(R["RT_CAM_BASE"]) else 0,
                        span_w,
                        t_min_prev=prev,
                    )
                else:
                    self.last_ovf = 0
                self.regs[R["RT_CTRL"]] = (
                    (self.t_min << rt.CTRL_TMIN_SHIFT)
                    | ((self.last_ovf & 0xFF) << rt.CTRL_OVF_SHIFT)
                    | rt.CTRL_DONE
                )

    def _rd(self, a: int) -> int:
        self.rd_count += 1
        R = crac_uart.REGS
        if a == R["PORT3_RDATA"]:
            p = self.regs.get(R["PORT3_ADDR"], 0)
            o = self._off(p)
            self.regs[R["PORT3_ADDR"]] = p + 4
            return int.from_bytes(self.mem[o:o + 4], "little")
        if a == R["PORT3_CTRL"]:
            return 0
        return self.regs.get(a, 0)


def make_sim_crac(execute: bool = True) -> tuple[crac_uart.Crac, SimRtBridge]:
    """Build a crac_uart.Crac instance backed by SimRtBridge (no serial port needed)."""
    bridge = SimRtBridge(execute=execute)
    c = crac_uart.Crac.__new__(crac_uart.Crac)
    c.s = bridge
    return c, bridge


# ---------------------------------------------------------------------------
# UART RT frame uploader & driver
# ---------------------------------------------------------------------------

def _poll_clear(c: crac_uart.Crac, reg: str, busy_mask: int, timeout_s: float = 30.0,
                poll_sleep: float = 0.0) -> int:
    t0 = time.monotonic()
    while True:
        v = c.rd(reg)
        if (v & busy_mask) == 0:
            return v
        if time.monotonic() - t0 > timeout_s:
            raise TimeoutError(f"timed out polling {reg} (last={v:#010x})")
        if poll_sleep > 0.0:
            time.sleep(poll_sleep)


def drive_rt_frame(
    c: crac_uart.Crac,
    scene: rf.RtScene,
    x0: int = 0,
    y0: int = 0,
    w: int = rf.FB_W,
    h: int = rf.FB_H,
    readback: bool = True,
    palette: list[int] | None = None,
    poll_sleep: float = 0.0,
) -> dict:
    """Upload scene + shade kernel over crac_uart.Crac and drive raygen -> shadow -> shade spans."""
    assert (x0 % 2) == 0 and (w % 2) == 0 and 0 < w <= rf.FB_W and 0 < h <= rf.FB_H
    t0 = time.monotonic()

    chip_id = c.rd("ID")
    if chip_id != CRAC_ID:
        raise RuntimeError(f"unexpected CRAC ID {chip_id:#010x} (expected {CRAC_ID:#010x})")

    # Keep scanout enabled (bit 2), stop raster/geometry so FB0 is undisturbed.
    c.wr("CTRL", 0x4)
    c.write_palette(display.DEFAULT_PALETTE if palette is None else palette)

    # 1. Upload BVH, triangles, camera record, and shade table via Port 3
    cam_bytes = scene.camera.pack()
    uploads = [
        (crac_uart.RAMA + scene.bvh_base, scene.bvh),
        (crac_uart.RAMA + scene.tri_base, scene.tri_bytes),
        (crac_uart.RAMA + rf.RT_CAM_OFF, cam_bytes),
        (crac_uart.RAMA + rf.RT_HITWIN_OFF + rf.RT_TBL_OFF, scene.shade_table),
    ]
    bytes_uploaded = 0
    for addr, blob in uploads:
        c.write_mem(addr, blob)
        bytes_uploaded += len(blob)

    # 2. Load 38-instruction compute shade kernel
    prog = cm.build_rt_shade_kernel()
    c.wr("COMP_PIDX", 0)
    for ins in prog:
        c.wr("COMP_PDATA", ins & 0xFFFF)

    # 3. Configure RT unit base addresses
    c.wr("RT_BVH_BASE", crac_uart.RAMA + scene.bvh_base)
    c.wr("RT_TRI_BASE", crac_uart.RAMA + scene.tri_base)
    c.wr("RT_CAM_BASE", crac_uart.RAMA + rf.RT_CAM_OFF)
    c.wr("RT_HIT_BASE", crac_uart.RAMA + rf.RT_HITWIN_OFF)

    # 4. Per-span raygen (mode 1) -> shadow pass (mode 2) -> compute shade dispatch
    rows = rf.span_rows(w)
    spans: list[rt.Span] = []
    ovf = 0
    ctrl_rg = (
        ((scene.t_min & 0xFFFF) << rt.CTRL_TMIN_SHIFT)
        | (rt.MODE_RAYGEN << rt.CTRL_MODE_SHIFT)
        | rt.CTRL_DONE
        | rt.CTRL_GO
    )
    ctrl_sh = (
        ((scene.t_min & 0xFFFF) << rt.CTRL_TMIN_SHIFT)
        | (rt.MODE_SHADOW << rt.CTRL_MODE_SHIFT)
        | rt.CTRL_DONE
        | rt.CTRL_GO
    )

    for ys in range(y0, y0 + h, rows):
        hh = min(rows, y0 + h - ys)
        sp = rt.Span(x0, ys, w, hh)
        spans.append(sp)
        c.wr("RT_SPAN", sp.pack())

        c.wr("RT_CTRL", ctrl_rg)
        st = _poll_clear(c, "RT_CTRL", rt.CTRL_BUSY, poll_sleep=poll_sleep)
        ovf += (st >> rt.CTRL_OVF_SHIFT) & 0xFF

        c.wr("RT_CTRL", ctrl_sh)
        st = _poll_clear(c, "RT_CTRL", rt.CTRL_BUSY, poll_sleep=poll_sleep)
        ovf += (st >> rt.CTRL_OVF_SHIFT) & 0xFF

        c.wr("COMP_GRID", (hh << 16) | (w // 2))
        c.wr("COMP_BASE0", crac_uart.RAMA + rf.RT_HITWIN_OFF)
        c.wr("COMP_BASE1", crac_uart.RAMA + rf.FB0_OFF + ys * rf.FB_STRIDE + (x0 // 2))
        c.wr("COMP_ARG01", ((scene.bg & 0xFFFF) << 16) | (rf.RT_TBL_OFF & 0xFFFF))
        c.wr("COMP_ARG23", rf.FB_STRIDE & 0xFFFF)
        c.wr("COMP_CTRL", 0x5)  # done W1C + go
        _poll_clear(c, "COMP_CTRL", 0x2, poll_sleep=poll_sleep)

    # 5. Optional FB0 readback
    fb = None
    idx = None
    if readback:
        if x0 == 0 and y0 == 0 and w == rf.FB_W and h == rf.FB_H:
            fb = c.read_mem(crac_uart.RAMA + rf.FB0_OFF, rf.FB_BYTES)
        else:
            buf = bytearray(rf.FB_BYTES)
            row_bytes = w // 2
            for y in range(y0, y0 + h):
                off = y * rf.FB_STRIDE + (x0 // 2)
                buf[off:off + row_bytes] = c.read_mem(crac_uart.RAMA + rf.FB0_OFF + off, row_bytes)
            fb = bytes(buf)
        idx = rf.fb_to_index(fb)

    return {
        "fb": fb,
        "idx": idx,
        "spans": spans,
        "ovf": ovf,
        "bytes_uploaded": bytes_uploaded,
        "elapsed_s": time.monotonic() - t0,
    }


# ---------------------------------------------------------------------------
# Pixel diff & PNG output
# ---------------------------------------------------------------------------

def compare_indices(got_idx: np.ndarray, ref_idx: np.ndarray,
                    region: tuple[int, int, int, int] | None = None) -> dict:
    """Compare two (240, 320) palette-index images, optionally restricted to (x0, y0, w, h)."""
    if region is not None:
        x0, y0, w, h = region
        g = got_idx[y0:y0 + h, x0:x0 + w]
        r = ref_idx[y0:y0 + h, x0:x0 + w]
    else:
        x0, y0 = 0, 0
        g, r = got_idx, ref_idx
    diff = g != r
    n_diff = int(diff.sum())
    first = None
    if n_diff:
        ys, xs = np.nonzero(diff)
        y, x = int(ys[0]), int(xs[0])
        first = (x0 + x, y0 + y, int(g[y, x]), int(r[y, x]))
    return {
        "diff_pixels": n_diff,
        "total_pixels": int(g.size),
        "max_abs_diff": int(np.max(np.abs(g.astype(np.int32) - r.astype(np.int32)))) if g.size else 0,
        "first_mismatch": first,
    }


def save_diff_png(got_idx: np.ndarray, ref_idx: np.ndarray, palette: list[int], path: str | Path) -> None:
    """Save an RGB diff image: dimmed reference where equal, bright magenta where mismatched."""
    lut = np.array([frame.rgb222_to_rgb888(c) for c in palette], dtype=np.uint8)
    rgb = (lut[ref_idx] // 3).astype(np.uint8)
    mask = got_idx != ref_idx
    rgb[mask] = np.array([255, 0, 255], dtype=np.uint8)
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(rgb, mode="RGB").save(p)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode_g = ap.add_mutually_exclusive_group()
    mode_g.add_argument("--model", action="store_true", help="render via Python golden model only")
    mode_g.add_argument("--dry-run", action="store_true", help="validate UART upload/drive sequence without executing")
    mode_g.add_argument("--sim", action="store_true", help="drive simulated UART RT+compute bridge & diff vs model")
    mode_g.add_argument("-p", "--port", default="", help="Basys 3 UART port (e.g. /dev/ttyUSB1)")

    ap.add_argument("--scene", default="demo", help="demo | simple | pyramid | path/to/scene.json")
    ap.add_argument("--region", default="0,0,320,240", help="render region X0,Y0,W,H (x0 and w even)")
    ap.add_argument("--cam", default="", help="camera position override X,Y,Z")
    ap.add_argument("--look", default="", help="camera look-at override X,Y,Z")
    ap.add_argument("--light", default="", help="point light override X,Y,Z")
    ap.add_argument("--hfov", type=float, default=60.0, help="horizontal FOV in degrees")
    ap.add_argument("--out", default="", help="output RGB preview PNG path")
    ap.add_argument("--index", default="", help="optional lossless palette-index PNG path")
    ap.add_argument("--diff", default="", help="optional RGB pixel-diff PNG path")
    ap.add_argument("--readback", action="store_true", help="read FB0 back over UART (hardware mode)")
    ap.add_argument("--compare", action="store_true", help="diff hardware readback against golden model")
    a = ap.parse_args(argv)

    x0, y0, w, h = _parse_region(a.region)
    scene = build_scene(
        a.scene,
        cam_pos=_parse_vec3(a.cam) if a.cam else None,
        look_at=_parse_vec3(a.look) if a.look else None,
        light=_parse_vec3(a.light) if a.light else None,
        hfov_deg=a.hfov,
    )
    print(f"scene={a.scene}: {len(scene.tris)} tris, bvh={len(scene.bvh)} B, "
          f"tri_bytes={len(scene.tri_bytes)} B, region=({x0},{y0},{w}x{h})")

    # Default to --model when no mode flag or --port is given
    use_model = a.model or (not a.dry_run and not a.sim and not a.port)

    if use_model:
        t0 = time.monotonic()
        res = rf.render_rt_frame(scene, x0=x0, y0=y0, w=w, h=h)
        dt = time.monotonic() - t0
        if a.out:
            Path(a.out).parent.mkdir(parents=True, exist_ok=True)
            frame.save_rgb_preview(res["idx"], display.DEFAULT_PALETTE, a.out)
        if a.index:
            Path(a.index).parent.mkdir(parents=True, exist_ok=True)
            frame.save_index_png(res["idx"], a.index)
        print(f"model render: {len(res['spans'])} spans, ovf={res['ovf']}, {dt:.2f}s"
              + (f" -> {a.out}" if a.out else ""))
        return 0

    if a.dry_run:
        c, br = make_sim_crac(execute=False)
        res = drive_rt_frame(c, scene, x0=x0, y0=y0, w=w, h=h, readback=False)
        print(f"dry-run OK: {len(res['spans'])} spans, uploaded {res['bytes_uploaded']} B "
              f"(port3 {br.p3_bytes_written} B), {br.wr_count} CSR writes, {br.rd_count} CSR reads, "
              f"{len(br.rt_gos)} RT gos, {len(br.comp_gos)} compute dispatches")
        return 0

    if a.sim:
        c, br = make_sim_crac(execute=True)
        hw = drive_rt_frame(c, scene, x0=x0, y0=y0, w=w, h=h, readback=True)
        ref = rf.render_rt_frame(scene, x0=x0, y0=y0, w=w, h=h)
        cmp = compare_indices(hw["idx"], ref["idx"], (x0, y0, w, h))
        if a.out:
            Path(a.out).parent.mkdir(parents=True, exist_ok=True)
            frame.save_rgb_preview(hw["idx"], display.DEFAULT_PALETTE, a.out)
        if a.index:
            Path(a.index).parent.mkdir(parents=True, exist_ok=True)
            frame.save_index_png(hw["idx"], a.index)
        if a.diff:
            save_diff_png(hw["idx"], ref["idx"], display.DEFAULT_PALETTE, a.diff)
        print(f"sim UART render: {len(hw['spans'])} spans, uploaded {hw['bytes_uploaded']} B, "
              f"ovf={hw['ovf']}, diff={cmp['diff_pixels']}/{cmp['total_pixels']} px, {hw['elapsed_s']:.2f}s")
        return 0 if cmp["diff_pixels"] == 0 else 1

    # Hardware mode (--port)
    c = crac_uart.Crac(a.port)
    need_rb = a.readback or a.compare or bool(a.out) or bool(a.index) or bool(a.diff)
    hw = drive_rt_frame(c, scene, x0=x0, y0=y0, w=w, h=h, readback=need_rb, poll_sleep=0.002)
    print(f"hardware render ({a.port}): {len(hw['spans'])} spans, uploaded {hw['bytes_uploaded']} B, "
          f"ovf={hw['ovf']}, {hw['elapsed_s']:.2f}s")
    if hw["idx"] is not None:
        if a.out:
            Path(a.out).parent.mkdir(parents=True, exist_ok=True)
            frame.save_rgb_preview(hw["idx"], display.DEFAULT_PALETTE, a.out)
        if a.index:
            Path(a.index).parent.mkdir(parents=True, exist_ok=True)
            frame.save_index_png(hw["idx"], a.index)
        if a.compare or a.diff:
            ref = rf.render_rt_frame(scene, x0=x0, y0=y0, w=w, h=h)
            cmp = compare_indices(hw["idx"], ref["idx"], (x0, y0, w, h))
            if a.diff:
                save_diff_png(hw["idx"], ref["idx"], display.DEFAULT_PALETTE, a.diff)
            print(f"pixel diff vs golden model: {cmp['diff_pixels']}/{cmp['total_pixels']} px "
                  f"(first={cmp['first_mismatch']})")
            return 0 if cmp["diff_pixels"] == 0 else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
