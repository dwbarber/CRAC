"""Host build of libcrac (system gcc, -DCRAC_HOST) driven through ctypes against a Python device.

HostDevice models the CSR side the firmware sees: Port 3 into a chip A byte image, the cmd_proc
ring executed by cracmodel.cmdproc.execute_ring on every CP_RB_WPTR write, and the engines started
by the ring's CSR writes (copy/fill, compute dispatch, tensor MAC, RT modes 0-2) run through their
golden models. Every CSR write that reaches the device (direct or from the ring) is logged.
"""
from __future__ import annotations

import ctypes
import re
import subprocess
from pathlib import Path

from cracmodel import cmdproc as cp
from cracmodel import compute as cm
from cracmodel import copy_engine as ce
from cracmodel import raster
from cracmodel import rt_unit as rt
from cracmodel import tensor_mac as tm
from cracmodel.csr import CRAC_ID, CSR

REPO = Path(__file__).resolve().parents[2]
LIB_DIR = REPO / "sw/libcrac"
DEMO_DIR = REPO / "sw/demos"
BUILD = REPO / "build/libcrac_host"
RAMA = 0x100_0000
FW_WORD_OFF = 0x1000          # host FW_WORD(i, v) -> crac_host_wr(0x1000 + 4i, v)

WR_FN = ctypes.CFUNCTYPE(None, ctypes.c_uint32, ctypes.c_uint32)
RD_FN = ctypes.CFUNCTYPE(ctypes.c_uint32, ctypes.c_uint32)


class Ring(ctypes.Structure):
    _fields_ = [("base", ctypes.c_uint32), ("size", ctypes.c_uint32), ("wptr", ctypes.c_uint32),
                ("pub", ctypes.c_uint32), ("fence", ctypes.c_uint32), ("nstage", ctypes.c_uint32),
                ("stage", ctypes.c_uint32 * 32)]


class Dispatch(ctypes.Structure):
    _fields_ = [("grid_w", ctypes.c_uint16), ("grid_h", ctypes.c_uint16), ("base0", ctypes.c_uint32),
                ("base1", ctypes.c_uint32), ("arg", ctypes.c_uint16 * 4)]


class Mac(ctypes.Structure):
    _fields_ = [("wbase", ctypes.c_uint32), ("xbase", ctypes.c_uint32), ("ybase", ctypes.c_uint32),
                ("rows", ctypes.c_uint16), ("cols", ctypes.c_uint16), ("stride", ctypes.c_uint16),
                ("accumulate", ctypes.c_uint8)]


class Ovl(ctypes.Structure):
    _fields_ = [("base", ctypes.c_uint32), ("y0", ctypes.c_uint8), ("h", ctypes.c_uint8),
                ("key", ctypes.c_uint8), ("map", ctypes.c_uint16)]


def demo_cfg() -> dict:
    """#define RTS_* values of sw/demos/rt_scene_cfg.h (ints and the caption string)."""
    out = {}
    for m in re.finditer(r"#define\s+RTS_(\w+)\s+(\"[^\"]*\"|\S+)", (DEMO_DIR / "rt_scene_cfg.h").read_text()):
        v = m.group(2)
        out[m.group(1)] = v[1:-1] if v.startswith('"') else int(v.rstrip("uU"), 0)
    return out


def build_lib() -> ctypes.CDLL:
    BUILD.mkdir(parents=True, exist_ok=True)
    so = BUILD / "libcrac_host.so"
    srcs = [LIB_DIR / "crac.c", DEMO_DIR / "rt_scene.c"]
    deps = srcs + [LIB_DIR / "crac.h", LIB_DIR / "crac_regs.h", DEMO_DIR / "rt_scene_cfg.h",
                   DEMO_DIR / "rt_scene_data.h", Path(__file__)]
    if not so.exists() or so.stat().st_mtime < max(p.stat().st_mtime for p in deps):
        subprocess.run(["gcc", "-std=c11", "-O1", "-Wall", "-Wextra", "-Werror", "-shared", "-fPIC",
                        "-DCRAC_HOST", f"-I{LIB_DIR}", f"-I{DEMO_DIR}", *map(str, srcs), "-o", str(so)],
                       check=True)
    lib = ctypes.CDLL(str(so))
    u32, p32 = ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32)
    for name in ("crac_enc_nop", "crac_enc_wait_vsync", "crac_enc_swap"):
        getattr(lib, name).argtypes = [p32]
    lib.crac_enc_set_reg.argtypes = [p32, u32, u32]
    lib.crac_enc_push_words.argtypes = [p32, p32, ctypes.c_uint]
    lib.crac_enc_wait_idle.argtypes = [p32, u32]
    lib.crac_enc_fence.argtypes = [p32, u32]
    lib.crac_fence.restype = u32
    lib.crac_text.restype = ctypes.c_int
    return lib


def build_demo(name: str) -> ctypes.CDLL:
    """Host build of sw/demos/<name>.c + libcrac; the demo's main is <name>_main."""
    BUILD.mkdir(parents=True, exist_ok=True)
    so = BUILD / f"demo_{name}.so"
    srcs = [LIB_DIR / "crac.c", DEMO_DIR / f"{name}.c"]
    deps = srcs + [LIB_DIR / "crac.h", LIB_DIR / "crac_regs.h", Path(__file__),
                   *DEMO_DIR.glob("*.h")]
    if not so.exists() or so.stat().st_mtime < max(p.stat().st_mtime for p in deps):
        subprocess.run(["gcc", "-std=c11", "-O1", "-Wall", "-Wextra", "-Werror", "-shared", "-fPIC",
                        "-DCRAC_HOST", f"-I{LIB_DIR}", f"-I{DEMO_DIR}", *map(str, srcs), "-o", str(so)],
                       check=True)
    lib = ctypes.CDLL(str(so))
    getattr(lib, f"{name}_main").restype = ctypes.c_int
    return lib


class HostDevice:
    """CSR + PSRAM model behind the host hooks. Install with dev.attach(lib)."""

    def __init__(self, mem_bytes: int = 1 << 20, ram_ready_after: int = 3):
        self.mem = bytearray(mem_bytes)          # chip A offsets
        self.regs = {}
        self.log = []                            # every CSR write reaching the device: (addr, val)
        self.ring_log = []                       # writes issued by cmd_proc
        self.fw = {}                             # FW_WORD index -> value
        self.p3 = 0
        self.rptr = 0
        self.fence = 0
        self.cp_err = False
        self.cp_en = False
        self.prog = [0] * 48
        self.pidx = 0
        self.t_min = rt.T_MIN_RESET
        self.ready_after = ram_ready_after       # STATUS polls before mem_ready
        self.wptr_writes = 0
        self.raster_words = []                   # RASTER_PUSH words of the frame being built
        self.frames = []                         # (240, 320) index images, one per END_FRAME
        self._wr = WR_FN(self.wr)
        self._rd = RD_FN(self.rd)

    def attach(self, lib):
        lib.crac_host_set_hooks(self._wr, self._rd)
        return self

    # -------- helpers
    def off(self, addr: int) -> int:
        o = (addr & 0x1FF_FFFF) - RAMA
        assert 0 <= o < len(self.mem), f"PSRAM address {addr:#x} outside the chip A image"
        return o

    def r(self, name: str) -> int:
        return self.regs.get(CSR[name], 0)

    # -------- host hooks
    def rd(self, a: int) -> int:
        if a == CSR["ID"]:
            return CRAC_ID
        if a == CSR["STATUS"]:
            if self.ready_after:
                self.ready_after -= 1
                return 0
            return 0x81
        if a == CSR["PORT3_CTRL"]:
            return 0
        if a == CSR["PORT3_RDATA"]:
            o = self.off(self.p3)
            self.p3 += 4
            return int.from_bytes(self.mem[o:o + 4], "little")
        if a == CSR["CP_CTRL"]:
            return int(self.cp_en) | (int(self.cp_err) << 3)
        if a == CSR["CP_RB_RPTR"]:
            return self.rptr
        if a == CSR["CP_FENCE"]:
            return self.fence
        if a == CSR["RT_CTRL"]:
            return self.t_min << 16
        return self.regs.get(a, 0)

    def wr(self, a: int, v: int) -> None:
        if a >= FW_WORD_OFF:
            self.fw[(a - FW_WORD_OFF) >> 2] = v
            return
        self.log.append((a, v))
        if a == CSR["PORT3_ADDR"]:
            self.p3 = v
        elif a == CSR["PORT3_WDATA"]:
            o = self.off(self.p3)
            self.mem[o:o + 4] = v.to_bytes(4, "little")
            self.p3 += 4
        elif a == CSR["CP_CTRL"]:
            self.cp_en = bool(v & 1)
            if v & 2:
                self.rptr = 0
                self.regs[CSR["CP_RB_WPTR"]] = 0
                self.cp_err = False
        elif a == CSR["CP_RB_WPTR"]:
            self.regs[a] = v & 0xFFFF
            self.wptr_writes += 1
            self.run_ring()
        else:
            self.csr_write(a, v)

    # -------- cmd_proc + engines
    def run_ring(self):
        if not self.cp_en:
            return
        size = 1 << max(6, min(15, self.r("CP_RB_SIZE") or 12))
        base = self.off(self.r("CP_RB_BASE"))
        end = self.complete_end(base, size, self.rptr, self.r("CP_RB_WPTR"))
        writes, fences, self.rptr, err = cp.execute_ring(self.mem, base, size, self.rptr, end)
        self.cp_err |= err
        # execute_ring collects fences separately; replay in order is not needed for the checks
        # (fences only complete), so apply writes then publish the last fence.
        for a, v in writes:
            self.ring_log.append((a, v))
            self.csr_write(a, v)
        if fences:
            self.fence = fences[-1]

    def complete_end(self, base, size, rptr, wptr):
        """Byte offset after the last complete packet in [rptr, wptr): cmd_proc stalls inside a
        packet whose payload is not published yet, the reference executor would read past it."""
        mask, end = size - 1, rptr
        while (wptr - end) & 0xFFFF >= 4:
            o = base + (end & mask)
            plen = int.from_bytes(self.mem[o + 2:o + 4], "little")
            nxt = (end + 4 + 4 * plen) & 0xFFFF
            if (wptr - end) & 0xFFFF < 4 + 4 * plen:
                break
            end = nxt
        return end

    def csr_write(self, a: int, v: int) -> None:
        self.regs[a] = v
        if a == CSR["RASTER_PUSH"]:
            if v == cp.END_FRAME_WORD:
                tris = raster.split_frames(self.raster_words + [v])[0]
                c = self.r("CTRL")
                fb, _ = raster.Renderer(clear_color=(c >> 12) & 15, clear_z=(c >> 16) & 0xFF,
                                        clear_color_en=bool(c & 0x10), clear_z_en=bool(c & 0x20)).frame(tris)
                self.frames.append(fb)
                self.raster_words = []
            else:
                self.raster_words.append(v)
        elif a == CSR["COPY_CTRL"] and v & 1:
            n = self.r("COPY_LEN") & 0xFFFFF
            if v & 2:
                ce.fill_bytes(self.mem, self.r("COPY_SRC"), self.off(self.r("COPY_DST")), n)
            else:
                ce.copy_bytes(self.mem, self.off(self.r("COPY_SRC")), self.off(self.r("COPY_DST")), n)
        elif a == CSR["COMP_PIDX"]:
            self.pidx = v & 0x3F
        elif a == CSR["COMP_PDATA"]:
            self.prog[self.pidx] = v & 0xFFFF
            self.pidx += 1
        elif a == CSR["COMP_CTRL"] and v & 1:
            g, a01, a23 = self.r("COMP_GRID"), self.r("COMP_ARG01"), self.r("COMP_ARG23")
            cm.run_dispatch(self.prog, self.mem, g & 0xFFFF, g >> 16, self.off(self.r("COMP_BASE0")),
                            self.off(self.r("COMP_BASE1")),
                            (a01 & 0xFFFF, a01 >> 16, a23 & 0xFFFF, a23 >> 16))
        elif a == CSR["MAC_CTRL"] and v & 1:
            d = self.r("MAC_DIMS")
            tm.mac_run(self.mem, self.off(self.r("MAC_WBASE")), self.off(self.r("MAC_XBASE")),
                       self.off(self.r("MAC_YBASE")), d & 0xFFFF, d >> 16, accumulate=bool(v & 2),
                       w_stride=self.r("MAC_STRIDE") & 0xFFFF)
        elif a == CSR["RT_CTRL"]:
            prev = self.t_min
            self.t_min = rt.effective_t_min(v, prev)
            if v & 1:
                o = self.off
                rt.run_go(self.mem, v, o(self.r("RT_BVH_BASE")), o(self.r("RT_TRI_BASE")),
                          o(self.r("RT_RAY_BASE")) if self.r("RT_RAY_BASE") else 0,
                          o(self.r("RT_HIT_BASE")), self.r("RT_COUNT") & 0xFFFF,
                          o(self.r("RT_CAM_BASE")) if self.r("RT_CAM_BASE") else 0,
                          self.r("RT_SPAN"), t_min_prev=prev)


def words(arr, n):
    return [arr[i] for i in range(n)]
