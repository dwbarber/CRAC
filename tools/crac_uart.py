#!/usr/bin/env python3
"""crac_uart.py: host side of fpga/uart/uart_csr_bridge.sv (Basys 3, 1 Mbaud, 8N1).

  crac_uart.py [-p PORT] ids                      M1.2: flash JEDEC / SR, PSRAM IDs
  crac_uart.py status                             CTRL/STATUS, fps, underruns, raster cycles
  crac_uart.py rd ADDR | wr ADDR VALUE            any CSR (names from cracmodel.csr or hex)
  crac_uart.py upload-fb [testfb|FILE.png] [--fb 0|1]   M1.4: image into a framebuffer via PORT3
  crac_uart.py upload-bake cube|torus [--frames N]      M1.5: bake into PSRAM @ 0x1040000
  crac_uart.py flash-bake  cube|torus [--frames N]      M1.7: program the Pmod flash @ 0, FEED_BASE=0
  crac_uart.py soak [--ram A|B] [--size N] [--burst N] [--secs S]   M1.3 hardware soak (P4)
  crac_uart.py sweep [--secs S]                   M1.3: SCK_DIV x SAMPLE_DLY pass/fail table
  crac_uart.py shader fog|pattern|wave|zbands|off|FILE.s   M1.8: load a pixel-shader program
  crac_uart.py flash-image NAME_OR_FILE [--shader [NAME]]  Stage A: program boot image @ flash 0
  crac_uart.py upload-model NAME_OR_FILE [--shader [NAME]] [--color red|green|blue|grey] [--palette ...]  Instant PSRAM upload
  crac_uart.py demo [--secs 6] [--loops 1]              Cycle built-in 3D test animations live over PSRAM
  crac_uart.py geom                               Stage A: boot status, pose, pad, triangles, geometry clocks
  crac_uart.py pose AX AY AL [--dist Q8.8]        Stage A: set the pose (angles 0..255); spin on|off
  crac_uart.py mip [on|off] [--max-lod N] [--lod-bias N] [--tiled|--linear]   addon/16: CSR_MIP_CTRL & RASTER_OPT[2]

Needs pyserial. Protocol: 'W' a0 a1 d0..d3 -> 'K' ; 'R' a0 a1 -> d0..d3 (little-endian).
"""
import argparse, struct, sys, time
from pathlib import Path
REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "model"))
from cracmodel.csr import CSR                      # noqa: E402

EXTRA = {"ID_FLASH": 0x030, "ID_RAM": 0x034, "FLASH_SR": 0x038, "RAW_OP": 0x104, "RAW_ADDR": 0x108,
         "RAW_TX": 0x10C, "RAW_RX": 0x110, "SOAK_CTRL": 0x300, "SOAK_BASE": 0x304, "SOAK_SIZE": 0x308,
         "SOAK_BURST": 0x30C, "SOAK_PASSES": 0x310, "SOAK_ERRORS": 0x314, "SOAK_FIRST_ERR": 0x318,
         "MIP_CTRL": 0x3A0}
REGS = {**EXTRA, **CSR}
RAMA, RAMB = 0x1000000, 0x1800000

RASTER_OPT_BAYER2     = 1 << 0
RASTER_OPT_TEX_JITTER = 1 << 1
RASTER_OPT_TEX_TILED  = 1 << 2


def encode_raster_opt(bayer2=False, tex_jitter=False, tex_tiled=False) -> int:
    """CSR_RASTER_OPT (0x164): [0]=bayer2_en, [1]=tex_jitter_en, [2]=tex_tiled_en."""
    return ((RASTER_OPT_BAYER2 if bayer2 else 0)
            | (RASTER_OPT_TEX_JITTER if tex_jitter else 0)
            | (RASTER_OPT_TEX_TILED if tex_tiled else 0))


def encode_mip_ctrl(en=True, max_lod=3, lod_bias=0) -> int:
    """CSR_MIP_CTRL (0x3A0): [0]=mip_en, [2:1]=max_lod (0..3), [5:3]=lod_bias (s3, -4..+3)."""
    if not 0 <= max_lod <= 3:
        raise ValueError(f"max_lod must be 0..3, got {max_lod}")
    if not -4 <= lod_bias <= 3:
        raise ValueError(f"lod_bias must be -4..3, got {lod_bias}")
    return (1 if en else 0) | ((max_lod & 3) << 1) | ((lod_bias & 7) << 3)


def decode_mip_ctrl(val: int) -> dict:
    """Decode CSR_MIP_CTRL (0x3A0) into {'en', 'max_lod', 'lod_bias'}."""
    bias = (val >> 3) & 7
    if bias & 4:
        bias -= 8
    return {"en": bool(val & 1), "max_lod": (val >> 1) & 3, "lod_bias": bias}


def mip_ops(en=True, max_lod=3, lod_bias=0, tex_tiled=None, bayer2=False, tex_jitter=False):
    """Register-op sequence for CSR_MIP_CTRL (0x3A0) and optionally CSR_RASTER_OPT[2]."""
    if tex_tiled is not None:
        yield ("wr", REGS["RASTER_OPT"], encode_raster_opt(bayer2=bayer2, tex_jitter=tex_jitter,
                                                           tex_tiled=tex_tiled))
    yield ("wr", REGS["MIP_CTRL"], encode_mip_ctrl(en=en, max_lod=max_lod, lod_bias=lod_bias))

# ---------------------------------------------------------------- register-op sequences
# Generators yield ("wr", addr, value) or ("rd", addr) and receive the read value back.
# Crac.run() executes them over the UART; tb/core runs the same generators on the CSR bus.
def raw_ops(cmd, cs=0, addr=None, tx=b"", nread=0, dummy=0):
    """One raw PHY descriptor (1-bit SPI). Returns the bytes read."""
    n = len(tx) or nread
    op = (n << 29) | (cs << 27) | (dummy << 23) | ((1 if tx else 0) << 22) | ((1 if addr is not None else 0) << 18) | cmd
    yield ("wr", REGS["RAW_OP"], op)
    yield ("wr", REGS["RAW_ADDR"], addr or 0)
    yield ("wr", REGS["RAW_TX"], int.from_bytes(tx.ljust(4, b"\0"), "little"))
    yield ("wr", REGS["RAW_CTRL"], 1)
    while (yield ("rd", REGS["RAW_CTRL"])) & 2:
        pass
    rx = yield ("rd", REGS["RAW_RX"])
    return rx.to_bytes(4, "little")[:nread]

def flash_wait_ops():
    while (yield from raw_ops(0x05, nread=1))[0] & 1:            # SR1.BUSY
        pass

def flash_program_ops(data: bytes, base=0, progress=None):
    """Erase the 4 KB sectors, then 4-byte page programs (raw descriptors carry <= 4 bytes)."""
    for sector in range(base & ~0xFFF, base + len(data), 0x1000):
        yield from raw_ops(0x06); yield from raw_ops(0x20, addr=sector); yield from flash_wait_ops()
    for i in range(0, len(data), 4):
        chunk = data[i:i + 4]
        if chunk == b"\xff" * len(chunk):
            continue
        yield from raw_ops(0x06); yield from raw_ops(0x02, addr=base + i, tx=chunk); yield from flash_wait_ops()
        if progress and i % 4096 == 0:
            progress(i)

def shader_ops(prog: bytes):
    p = prog.ljust(32, b"\0")
    for i in range(8):
        yield ("wr", REGS["SHADER_PROG0"] + 4 * i, int.from_bytes(p[4 * i:4 * i + 4], "little"))
    yield ("wr", REGS["SHADER_LEN"], len(prog))

class Crac:
    def __init__(self, port, baud=1_000_000):
        import serial
        self.s = serial.Serial(port, baud, timeout=1)
        self.s.write(b"\0" * 8); time.sleep(0.05); self.s.reset_input_buffer()

    def _addr(self, a):
        return REGS[a] if isinstance(a, str) else a

    def wr(self, a, v):
        self.s.write(b"W" + struct.pack("<HI", self._addr(a), v & 0xFFFFFFFF))
        if self.s.read(1) != b"K":
            raise IOError("no ack")

    def rd(self, a):
        self.s.write(b"R" + struct.pack("<H", self._addr(a)))
        d = self.s.read(4)
        if len(d) != 4:
            raise IOError("read timeout")
        return struct.unpack("<I", d)[0]

    # ---- port 3
    def write_mem(self, addr, data: bytes):
        data = data + b"\0" * (-len(data) % 4)
        self.wr("PORT3_ADDR", addr)
        out = bytearray()
        for i in range(0, len(data), 4):
            out += b"W" + struct.pack("<H", REGS["PORT3_WDATA"]) + data[i:i + 4]
        for i in range(0, len(out), 7 * 256):            # pipeline 256 writes, then collect acks
            chunk = out[i:i + 7 * 256]
            self.s.write(chunk)
            if self.s.read(len(chunk) // 7) != b"K" * (len(chunk) // 7):
                raise IOError("port3 write ack")
        self.wr("PORT3_CTRL", 1)

    def read_mem(self, addr, n):
        self.wr("PORT3_ADDR", addr)
        return b"".join(struct.pack("<I", self.rd("PORT3_RDATA")) for _ in range((n + 3) // 4))[:n]

    # ---- generator executor + flash programming
    def run(self, gen):
        try:
            op = next(gen)
            while True:
                op = gen.send(self.wr(op[1], op[2]) if op[0] == "wr" else self.rd(op[1]))
        except StopIteration as e:
            return e.value

    def flash_program(self, data: bytes, base=0):
        self.run(flash_program_ops(data, base, lambda i: print(f"\r  programmed {i}/{len(data)} B", end="", flush=True)))
        print()

    def write_palette(self, pal):
        for i, c in enumerate(pal[:16]):
            self.wr(REGS["PALETTE0"] + 4 * i, c & 0x3F)

    def write_palette_12(self, pal12):
        for i, c in enumerate(pal12[:16]):
            r, g, b = (c >> 8) & 0xF, (c >> 4) & 0xF, c & 0xF
            hi = ((r >> 2) << 4) | ((g >> 2) << 2) | (b >> 2)
            lo = ((r & 3) << 4) | ((g & 3) << 2) | (b & 3)
            self.wr(REGS["PALETTE0"] + 4 * i, hi)
            self.wr(REGS["PALETTE_LO0"] + 4 * i, lo)

    def set_raster_opt(self, bayer2=False, tex_jitter=False, tex_tiled=False):
        self.wr("RASTER_OPT", encode_raster_opt(bayer2=bayer2, tex_jitter=tex_jitter, tex_tiled=tex_tiled))

    def set_mip_ctrl(self, en=True, max_lod=3, lod_bias=0):
        self.wr("MIP_CTRL", encode_mip_ctrl(en=en, max_lod=max_lod, lod_bias=lod_bias))

    def set_disp_opt(self, scanlines=False, soft_h=False):
        self.wr("DISP_OPT", (1 if scanlines else 0) | (2 if soft_h else 0))

    def upload_scene_v2(self, img: bytes, dist=None):
        """Upload a Stage B v2 multi-object (+ optional textures) image into PSRAM and start walker."""
        from cracmodel import image
        p = image.parse(img)
        if p["version"] != 2:
            raise ValueError("upload_scene_v2 expects a v2 CRAC scene image")
        ctrl = self.rd("CTRL")
        self.wr("FEED_CFG", 0)
        self.wr("OBJ_CTRL", self.rd("OBJ_CTRL") & ~(1 << 11))
        self.write_mem(RAMA + 0x80000, struct.pack("<I", 0x20000000))
        self.wr("FEED_BASE", RAMA + 0x80000)
        # Keep CTRL.run=1 while stopping geometry/walker so in-flight walker/raster frames finish cleanly.
        self.wr("CTRL", (ctrl & ~(1 << 10)) | 1)
        t0 = time.time()
        while self.rd("STATUS") & ((1 << 8) | (1 << 1)):
            if time.time() - t0 > 3.0:
                raise TimeoutError("timed out waiting for geom/walker/raster idle")
            time.sleep(0.005)
        self.wr("CTRL", ctrl & ~((1 << 10) | 1))
        self.write_mem(RAMA + 0x3E000, p["table"])
        self.write_mem(RAMA + 0x40000, p["payload"])
        if p["textures"]:
            self.write_mem(RAMB, p["textures"])
        self.write_palette(p["palette"])
        self.run(shader_ops(p["shader"]))
        self.wr("TABLE_BASE0", RAMA + 0x3E000)
        self.wr("TABLE_BASE1", RAMA + 0x3E200)
        self.wr("DIST", p["dist"] if dist is None else (dist & 0xFFFF))
        self.wr("OBJ_CTRL", (1 << 11) | (1 << 10) | (p["obj_count"] & 0x1F))
        self.wr("CTRL", 0x00FF0435)
        return p

    def flip_table(self, table_sel: int, new_table: bytes = None, obj_count: int = None):
        """Write an inactive table slot (0 or 1) and request a vsync-latched TABLE_SEL flip."""
        if new_table is not None:
            dst = RAMA + (0x3E200 if (table_sel & 1) else 0x3E000)
            self.write_mem(dst, new_table.ljust(512, b"\0")[:512])
        cur = self.rd("OBJ_CTRL")
        cnt = (obj_count & 0x1F) if obj_count is not None else (cur & 0x1F)
        nxt = ((cur & ~0x11F) | ((table_sel & 1) << 8) | cnt | (1 << 11) | (1 << 10))
        self.wr("OBJ_CTRL", nxt)

    def upload_image(self, img: bytes, pose=None, spin=None, dist=None, spin_en=True):
        """Upload a CRAC geometry image straight into PSRAM 0x1040000 and start rendering (< 0.5 s)."""
        from cracmodel import image
        p = image.parse(img)
        if p["version"] == 2:
            return self.upload_scene_v2(img, dist=dist)
        if not p["geom"]:
            raise ValueError("upload_image expects a geometry model image")
        ctrl = self.rd("CTRL")
        # Point tri_feeder at a benign OP_END_FRAME at 0x1080000 so it cannot push garbage if it
        # wakes up when geom_en drops, then clear geom_en while keeping run=1 so raster drains.
        self.write_mem(RAMA + 0x80000, struct.pack("<I", 0x20000000))
        self.wr("FEED_BASE", RAMA + 0x80000)
        self.wr("CTRL", (ctrl & ~(1 << 10)) | 1)
        t0 = time.time()
        while self.rd("STATUS") & (1 << 8):
            if time.time() - t0 > 2.0:
                raise TimeoutError("timed out waiting for geom idle")
            time.sleep(0.005)
        self.wr("CTRL", ctrl & ~((1 << 10) | 1))
        t0 = time.time()
        while self.rd("STATUS") & (1 << 1):
            if time.time() - t0 > 2.0:
                raise TimeoutError("timed out waiting for raster idle")
            time.sleep(0.005)
        self.wr("OBJ_CTRL", 1)                         # disable walker & obj_block for Stage A image
        self.write_mem(RAMA + 0x40000, p["payload"])
        self.write_palette(p["palette"])
        self.run(shader_ops(p["shader"]))
        self.wr("MODEL_BASE", RAMA + 0x40000)
        self.wr("NTRI", p["ntri"])
        self.wr("DIST", p["dist"] if dist is None else (dist & 0xFFFF))
        if pose is not None:
            ax, ay, al = pose
            self.wr("POSE", ((al & 0xFF) << 16) | ((ay & 0xFF) << 8) | (ax & 0xFF))
        else:
            self.wr("POSE", (229 << 16) | (0 << 8) | 24)
        if spin is not None:
            sx, sy, sl = spin
            self.wr("SPIN", ((sl & 0xFF) << 16) | ((sy & 0xFF) << 8) | (sx & 0xFF))
        else:
            self.wr("SPIN", (0 << 16) | (3 << 8) | 1)
        self.wr("GEOM_CTRL", 2 | (1 if spin_en else 0))
        self.wr("CTRL", 0x00FF0435)
        return p

def bake_words(name, frames, shader=False):
    from cracmodel import bake, record
    w = bake.cube_anim(frames) if name == "cube" else bake.torus_anim(frames, shader=shader)
    return record.to_bytes(w)

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-p", "--port", default="/dev/ttyUSB1")
    ap.add_argument("cmd")
    ap.add_argument("args", nargs="*")
    ap.add_argument("--fb", type=int, default=0)
    ap.add_argument("--frames", type=int, default=48)
    ap.add_argument("--ram", default="B")
    ap.add_argument("--size", type=lambda x: int(x, 0), default=0x10000)
    ap.add_argument("--burst", type=int, default=32)
    ap.add_argument("--secs", type=float, default=5.0)
    ap.add_argument("--loops", type=int, default=1)
    ap.add_argument("--shader", nargs="?", const="fog", default=None,
                    help="pixel shader name (fog|pattern|wave|zbands|off; bare --shader = fog)")
    ap.add_argument("--color", default="green", choices=["grey", "red", "green", "blue"])
    ap.add_argument("--palette", default=None, choices=["default", "saturn", "sunset", "ocean", "neon"])
    ap.add_argument("--flat", action="store_true")
    ap.add_argument("--two-sided", action="store_true")
    ap.add_argument("--scale", type=float, default=1.35)
    ap.add_argument("--dist", type=float, default=0.0, help="camera distance (model units) for 'pose'")
    ap.add_argument("--max-lod", type=int, default=3, choices=range(0, 4), help="MIP_CTRL[2:1] max LOD (0..3)")
    ap.add_argument("--lod-bias", type=int, default=0, choices=range(-4, 4), help="MIP_CTRL[5:3] signed LOD bias (-4..3)")
    ap.add_argument("--tiled", "--tex-tiled", dest="tiled", action="store_true", help="set RASTER_OPT[2] tiled texture fetch")
    ap.add_argument("--linear", action="store_true", help="clear RASTER_OPT[2] tiled texture fetch")
    a = ap.parse_args(argv)
    c = Crac(a.port)

    if a.cmd == "ids":
        jedec, ram, sr = c.rd("ID_FLASH"), c.rd("ID_RAM"), c.rd("FLASH_SR")
        print(f"flash JEDEC {jedec:06X} (expect EF4018)  SR1 {sr & 0xFF:02X}  SR2 {sr >> 8:02X}  QE={(sr >> 9) & 1}")
        print(f"RAM A MFID {ram >> 8 & 0xFF:02X} KGD {ram & 0xFF:02X}   RAM B MFID {ram >> 24:02X} KGD {ram >> 16 & 0xFF:02X}"
              "   (expect KGD 5D; MFID 0D unverified)")
    elif a.cmd == "status":
        f0, v0 = c.rd("FRAME_COUNT"), c.rd("VSYNC_COUNT"); time.sleep(2); f1, v1 = c.rd("FRAME_COUNT"), c.rd("VSYNC_COUNT")
        print(f"CTRL {c.rd('CTRL'):08X} STATUS {c.rd('STATUS'):08X} underruns {c.rd('UNDERRUN_COUNT')} "
              f"raster cycles {c.rd('RASTER_CYCLES')}  fps {60.0 * (f1 - f0) / max(v1 - v0, 1):.1f}")
    elif a.cmd == "rd":
        print(f"{c.rd(int(a.args[0], 16) if a.args[0][0].isdigit() else a.args[0]):08X}")
    elif a.cmd == "wr":
        c.wr(int(a.args[0], 16) if a.args[0][0].isdigit() else a.args[0], int(a.args[1], 0))
    elif a.cmd == "upload-fb":
        import numpy as np
        from cracmodel import display, frame
        src = a.args[0] if a.args else "testfb"
        if src == "testfb":
            idx = display.test_fb()
        else:
            from PIL import Image
            idx = (np.asarray(Image.open(src).convert("L").resize((320, 240))) >> 4).astype(np.uint8)
        c.wr("CTRL", c.rd("CTRL") & ~1)                  # stop the raster so it can't overwrite
        c.write_mem(RAMA + (0x10000 if a.fb else 0), frame.pack_fb(idx))
        print("uploaded; FB0 is displayed after reset (STATUS.front_buf = 0)")
    elif a.cmd in ("upload-bake", "flash-bake"):
        data = bake_words(a.args[0] if a.args else "cube", a.frames, bool(a.shader))
        cur = c.rd("FEED_BASE")
        running = c.rd("CTRL") & 1
        if a.cmd == "upload-bake":
            # write into the region that is NOT playing, then switch on a frame boundary
            base = 0x1100000 if cur == 0x1040000 else 0x1040000
            c.write_mem(base, data)
        else:
            if running and cur < 0x1000000:
                sys.exit("the feeder is reading the flash; set CTRL.run=0 (wr CTRL 0x00FF0034) first")
            base = 0
            c.flash_program(data, 0)
        c.wr("FEED_BASE", base)
        ctrl = c.rd("CTRL")
        if ctrl & (1 << 10):                             # a geometry image booted: hand the FIFO over.
            ctrl &= ~(1 << 10)                           # Keep run on so the raster drains the engine's
            c.wr("CTRL", ctrl | 1)                       # last frame; the feeder starts once it is idle
            while c.rd("STATUS") & (1 << 8):             # STATUS[8] = geometry busy
                time.sleep(0.01)
            running = 0                                  # feeder starts fresh at FEED_BASE
        c.wr("CTRL", (ctrl | 1) | (1 << 9) if running else (ctrl | 1))   # feed_restart if already running
        print(f"{len(data)} B at {base:#x}; playing (FEED_BASE={base:#x})")
    elif a.cmd == "soak":
        base = RAMA + 0x100000 if a.ram.upper() == "A" else RAMB
        c.wr("SOAK_CTRL", 0); c.wr("SOAK_BASE", base); c.wr("SOAK_SIZE", a.size); c.wr("SOAK_BURST", a.burst)
        c.wr("SOAK_CTRL", 1); t0 = time.time()
        while time.time() - t0 < a.secs:
            time.sleep(1)
            print(f"\r  passes {c.rd('SOAK_PASSES')} errors {c.rd('SOAK_ERRORS')}", end="", flush=True)
        print(); c.wr("SOAK_CTRL", 0)
        if c.rd("SOAK_ERRORS"):
            print(f"  first error at {c.rd('SOAK_FIRST_ERR'):07X}")
    elif a.cmd == "sweep":
        print("SCK_DIV  SAMPLE_DLY 0..15 (o = pass, X = errors)")
        for div in (2, 1):
            c.wr("SCK_DIV", div); row = ""
            for k in range(16):
                c.wr("SAMPLE_DLY", k); c.wr("SOAK_CTRL", 0)
                c.wr("SOAK_BASE", RAMB); c.wr("SOAK_SIZE", 0x4000); c.wr("SOAK_BURST", 32); c.wr("SOAK_CTRL", 1)
                time.sleep(a.secs / 16)
                row += "o" if (c.rd("SOAK_ERRORS") == 0 and c.rd("SOAK_PASSES") > 0) else "X"
                c.wr("SOAK_CTRL", 0)
            print(f"  {div}      {row}")
        c.wr("SCK_DIV", 1); c.wr("SAMPLE_DLY", 3)
        print("compare: python3 third_party/psram_model/tools/qspi_timing.py --core-mult 4 (25 MHz row)")
    elif a.cmd == "shader":
        from cracmodel import shader
        name = a.args[0] if a.args else "off"
        if name in shader.SHADERS:
            prog = shader.SHADERS[name]
        else:                                          # assembly source file (tools/crac_asm.py)
            import crac_asm
            prog = crac_asm.assemble(Path(name).read_text())
        c.run(shader_ops(prog))
        print(f"shader '{name}' loaded ({len(prog)} bytes)")
    elif a.cmd in ("flash-image", "upload-model"):
        from cracmodel import image, shader
        name = a.args[0] if a.args else "torus"
        sh = shader.SHADERS[a.shader or "off"]
        pal = image.PALETTES[a.palette] if a.palette else None
        pal_base = {"grey": 0, "red": 4, "green": 8, "blue": 12}[a.color]
        img = image.get_image(name, shader=sh, pal_base=pal_base, gouraud=not a.flat,
                              two_sided=a.two_sided, scale=a.scale, palette=pal)
        if a.cmd == "flash-image":
            c.wr("CTRL", c.rd("CTRL") & ~1)
            c.flash_program(img, 0)
            print(f"\n{len(img)} B CRAC image ({name}) at flash 0; press btnC (reset) to boot it")
        else:
            t0 = time.time()
            p = c.upload_image(img, dist=int(a.dist * 256) if a.dist else None)
            print(f"uploaded '{name}' ({p['ntri']} tris, {len(p['payload'])} B) in {time.time() - t0:.2f} s; running")
    elif a.cmd == "demo":
        from cracmodel import image, shader
        playlist = [
            ("combo",     "fog"),
            ("rings",     "off"),
            ("icosphere", "wave"),
            ("saturn",    "off"),
            ("pyramid",   "pattern"),
            ("helix",     "fog"),
            ("city",      "zbands"),
        ]
        hold = max(1.0, a.secs)
        for loop in range(a.loops):
            for name, sh_name in playlist:
                img = image.get_image(name, shader=shader.SHADERS[sh_name])
                t0 = time.time()
                p = c.upload_image(img)
                dt = time.time() - t0
                f0, v0 = c.rd("FRAME_COUNT"), c.rd("VSYNC_COUNT")
                time.sleep(hold)
                f1, v1 = c.rd("FRAME_COUNT"), c.rd("VSYNC_COUNT")
                fps = 60.0 * (f1 - f0) / max(v1 - v0, 1)
                ur = c.rd("UNDERRUN_COUNT")
                print(f"[{loop + 1}/{a.loops}] {name:10s} shader={sh_name:7s} tris={p['ntri']:3d} "
                      f"upload={dt:.2f}s fps={fps:4.1f} underruns={ur}")
    elif a.cmd == "flip-table":
        sel = int(a.args[0], 0) if a.args else 1
        c.flip_table(sel)
        print(f"requested TABLE_SEL={sel & 1} (OBJ_CTRL={c.rd('OBJ_CTRL'):08X})")
    elif a.cmd == "geom":
        bs, pad, st = c.rd("BOOT_STATUS"), c.rd("PAD"), c.rd("GEOM_STAT")
        pose, cyc, ntri = c.rd("POSE"), c.rd("GEOM_CYCLES"), c.rd("NTRI")
        print(f"boot done={bs & 1} err={bs >> 4}   CTRL {c.rd('CTRL'):08X}  (geom_en = CTRL[10])")
        print(f"pose ax={pose & 0xFF} ay={pose >> 8 & 0xFF} al={pose >> 16 & 0xFF}  dist={c.rd('DIST') / 256:.2f}"
              f"  spin {'on' if c.rd('GEOM_CTRL') & 1 else 'off'}")
        print(f"pad {'present' if pad >> 31 else 'absent'} buttons {pad & 0xFFF:012b} (R L X A > < v ^ St Se Y B)")
        print(f"triangles {ntri}: emitted {st & 0xFFFF} rejected {st >> 16}  geometry {cyc} clocks/frame "
              f"({cyc / max(ntri, 1):.0f}/tri)  raster {c.rd('RASTER_CYCLES')}")
    elif a.cmd == "pose":
        if a.args[0] in ("on", "off"):
            c.wr("GEOM_CTRL", (c.rd("GEOM_CTRL") & ~1) | (a.args[0] == "on"))
        else:
            ax, ay, al = (int(x, 0) & 0xFF for x in a.args[:3])
            c.wr("POSE", (al << 16) | (ay << 8) | ax)
            if a.dist:
                c.wr("DIST", int(a.dist * 256))
    elif a.cmd == "mip":
        if not a.args:
            cfg = decode_mip_ctrl(c.rd("MIP_CTRL"))
            ropt = c.rd("RASTER_OPT")
            print(f"MIP_CTRL: en={'on' if cfg['en'] else 'off'} max_lod={cfg['max_lod']} "
                  f"lod_bias={cfg['lod_bias']}  RASTER_OPT[2] tex_tiled={(ropt >> 2) & 1}")
        elif a.args[0] in ("on", "off"):
            en = a.args[0] == "on"
            if a.tiled or a.linear:
                ropt = c.rd("RASTER_OPT")
                ropt = (ropt | RASTER_OPT_TEX_TILED) if a.tiled else (ropt & ~RASTER_OPT_TEX_TILED)
                c.wr("RASTER_OPT", ropt)
            c.set_mip_ctrl(en=en, max_lod=a.max_lod, lod_bias=a.lod_bias)
            print(f"MIP_CTRL={encode_mip_ctrl(en, a.max_lod, a.lod_bias):#04x} "
                  f"(en={'on' if en else 'off'} max_lod={a.max_lod} lod_bias={a.lod_bias})")
        else:
            ap.error("mip expects 'on', 'off', or no arguments")
    else:
        ap.error(f"unknown command {a.cmd}")

if __name__ == "__main__":
    main()
