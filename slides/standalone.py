#!/usr/bin/env python3
"""standalone.py: present from the Basys 3 alone (buttons, no PC, no UART during the talk).

  python3 slides/standalone.py build  [DECK]               slide images + flash image + slide_seq ROM
  python3 slides/standalone.py preview [DECK] [--only ids]  animated GIFs of the live slides (golden model, no board)
  python3 slides/standalone.py show   [DECK] -p PORT N     run slide N's script over UART (no flash write)
  python3 slides/standalone.py scan-test -p PORT [--addr A] scanout straight from flash: underruns in 2 s
  python3 slides/standalone.py flash  [DECK] -p PORT       erase + program + verify the slide region (asks first)
  python3 slides/standalone.py verify [DECK] -p PORT       read the slide region back and compare

How it works:
  * Every slide is a 320x240 4 bpp image in the Pmod flash at FLASH_BASE + n * 64 KiB (stride 256 B/row,
    the framebuffer layout). Scanout reads it from flash directly: a slide is FB0/FB1_BASE + 16 palette
    entries. The boot image at flash 0 is never touched (the region below FLASH_BASE is refused).
  * Slides listed in [standalone] live (default: demo_geometry) are shown live instead: the RESET op re-runs
    the flash boot, so the boot model spins exactly as at power-up (btnU/btnD + sw[3:1] drive the pose).
    Every other slide, demo slides included, is its golden-model still.
  * fpga/basys3/slide_seq.sv plays one CSR script per slide from build/slides/slide_rom.mem.
    Build the bitstream with:  SLIDES=1 make bit TOP=top_gpu STAGE=3
  * The palette is permuted so the most common color is index 15: background bytes stay 0xFF (erased
    flash), so most of a slide needs no page programs.
"""
import argparse
import json
import struct
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(REPO / "model"))
sys.path.insert(0, str(REPO / "tools"))

import crac_slides as cs                                     # noqa: E402

W, H = 320, 240
RAMA = 0x1000000
FLASH_BASE = 0x80_0000          # 8 MB into the 16 MB W25Q128: far above any boot image
SLOT = 0x1_0000                 # 64 KiB per slide (one flash block); 61,440 B used
FLASH_END = 0x100_0000
ROM_AW = 13
ROM_FILE = REPO / "build" / "slides" / "slide_rom.mem"
END_REC = RAMA + 0x80000        # 16 B OP_END_FRAME record the feeder sees while draining

# CSR map (cracmodel.csr names)
R = {"CTRL": 0x008, "STATUS": 0x00C, "FRAME_COUNT": 0x018, "VSYNC_COUNT": 0x01C, "UNDERRUN_COUNT": 0x020, "SCANOUT_CFG": 0x04C,
     "FB0_BASE": 0x060, "FB1_BASE": 0x064, "FEED_BASE": 0x06C, "FEED_CFG": 0x070, "PORT3_ADDR": 0x080,
     "PORT3_WDATA": 0x084, "PORT3_RDATA": 0x088, "PORT3_CTRL": 0x08C, "RASTER_PUSH": 0x0A0, "PALETTE0": 0x0C0,
     "RASTER_OPT": 0x164, "DISP_OPT": 0x168, "SCREENDOOR": 0x16C, "PALETTE_LO0": 0x180,
     "PERF_CTRL": 0x1C0, "ANIM_CTRL": 0x1E8, "OBJ_CTRL": 0x260, "MIP_CTRL": 0x3A0}
CTRL_STOP, CTRL_FLUSH = 0x00FF_0034, 0x00FF_0036
GEOM_EN, ST_RASTER_BUSY, ST_GEOM_BUSY = 1 << 10, 1 << 1, 1 << 8

OP_END, OP_WR, OP_RMW, OP_WAITCLR, OP_SKIPCLR, OP_WAITCHG, OP_RESET, OP_DELAY, OP_COPY = range(9)
NO_DST = 0xFFFF_FFFF
CLK_HZ = 50_000_000


# ------------------------------------------------------------------------------------------ script ops
def _tmo(secs):
    return min(0xFFFF, max(1, int(secs * CLK_HZ) >> 12))


def wr(a, d):
    return [(OP_WR << 28) | R.get(a, a), d & 0xFFFF_FFFF]


def rmw(a, and_m, or_m):
    return [(OP_RMW << 28) | R[a], and_m & 0xFFFF_FFFF, or_m & 0xFFFF_FFFF]


def waitclr(a, mask, secs):
    return [(OP_WAITCLR << 28) | (_tmo(secs) << 12) | R[a], mask]


def skipclr(a, mask, block):
    """Skip `block` (a list of ROM words) when (CSR & mask) == 0."""
    return [(OP_SKIPCLR << 28) | (len(block) << 20) | R[a], mask] + block


def waitchg(a, secs):
    return [(OP_WAITCHG << 28) | (_tmo(secs) << 12) | R[a]]


def copy(src, dst0, nbytes, dst1=NO_DST):
    """COPY op(s): nbytes (multiple of 4) word by word through PORT3, flash/PSRAM -> one or two PSRAM dsts."""
    ops, off, words = [], 0, (nbytes + 3) // 4
    while words:
        n = min(words, 0xFFFF)
        ops += [(OP_COPY << 28) | (n << 12), src + off, dst0 + off,
                NO_DST if dst1 == NO_DST else dst1 + off]
        off += 4 * n
        words -= n
    return ops


def quiesce_ops():
    """Same order as crac_slides.Show.quiesce (geometry drains before the walker goes off)."""
    ops = wr("PORT3_ADDR", END_REC)
    for w in (0, 0, 0, 0x3000_0001):
        ops += wr("PORT3_WDATA", w)
    ops += wr("PORT3_CTRL", 1) + wr("FEED_BASE", END_REC) + wr("FEED_CFG", 0)
    # geometry on (a live slide): keep run=1, drop geom_en, wait until geometry/walker are idle
    ops += skipclr("CTRL", GEOM_EN, rmw("CTRL", ~GEOM_EN, 1) + waitclr("STATUS", ST_GEOM_BUSY, 4.0))
    ops += wr("OBJ_CTRL", 1) + wr("CTRL", CTRL_STOP) + waitclr("STATUS", ST_RASTER_BUSY, 0.5)
    # raster parked in S_HDR waiting for OP_END_FRAME: push one (FBs still in PSRAM here)
    ops += skipclr("STATUS", ST_RASTER_BUSY,
                   wr("CTRL", CTRL_FLUSH) + wr("RASTER_PUSH", 0x2000_0000)
                   + waitclr("STATUS", ST_RASTER_BUSY, 2.0) + wr("CTRL", CTRL_STOP))
    for a, v in [("RASTER_OPT", 0), ("DISP_OPT", 0), ("SCREENDOOR", 0), ("MIP_CTRL", 0),
                 ("ANIM_CTRL", 0x10), ("ANIM_CTRL", 0), ("PERF_CTRL", 0x2), ("PERF_CTRL", 0)]:
        ops += wr(a, v)
    return ops


def static_ops(addr, regs, scan_cfg=None):
    ops = quiesce_ops()
    if scan_cfg is not None:
        ops += wr("SCANOUT_CFG", scan_cfg)
    ops += waitchg("VSYNC_COUNT", 0.05)
    for k, (hi, lo) in enumerate(regs):
        ops += wr(R["PALETTE0"] + 4 * k, hi) + wr(R["PALETTE_LO0"] + 4 * k, lo)
    return ops + wr("FB0_BASE", addr) + wr("FB1_BASE", addr) + [OP_END << 28]


def rom_image(words):
    """Flash copy of the script ROM that slide_seq loads at power-up."""
    return struct.pack(f"<{2 + len(words)}I", ROM_MAGIC, len(words), *words)


def build_rom(scripts, aw=ROM_AW):
    n = len(scripts)
    rom, starts = [n], []
    pc = 1 + n
    for s in scripts:
        starts.append(pc)
        pc += len(s)
    rom += starts
    for s in scripts:
        rom += s
    if len(rom) > (1 << aw):
        raise ValueError(f"slide ROM needs {len(rom)} words > {1 << aw} (raise ROM_AW)")
    return rom + [0] * ((1 << aw) - len(rom))


# ------------------------------------------------------------------------------------------ images
def slide_frame(deck, fonts, i, bits=4):
    """(240,320) uint8 indices + 16 (r,g,b) for slide i exactly as the standalone deck shows it."""
    s = deck["slide"][i]
    if s.get("hybrid"):
        idx, img, _, pal, _ = cs._hybrid_data(deck, fonts, i)
        col, _ = cs.golden_frame(img, idx, int(s["model3d"].get("pdf_frame", 20)))
        return col.astype(np.uint8), [tuple(c) for c in pal]
    if s["kind"] == "demo" and not s.get("chip_image"):
        out = deck["_dir"] / "out" / "stills"
        still = cs.asset(deck, s["pdf_image"]) if s.get("pdf_image") else \
            cs.golden_still(deck, s, out / f"{i + 1:02d}_{s['id']}.png")
        return cs.to_index(cs.draw_slide(deck, fonts, i, 1, False, bits, still), bits)
    return cs.chip_index(deck, fonts, i, bits)


def bg_last(idx, pal):
    """Permute so the most frequent index becomes 15 (0xF nibbles = erased flash)."""
    counts = np.bincount(idx.ravel(), minlength=16)
    top = int(counts.argmax())
    perm = list(range(16))
    perm[top], perm[15] = 15, top                     # old index -> new index
    lut = np.array(perm, np.uint8)
    newpal = [None] * 16
    for old, new in enumerate(perm):
        newpal[new] = pal[old]
    return lut[idx], newpal


def pack_slot(idx):
    out = bytearray(b"\xff" * SLOT)
    for y in range(H):
        row = idx[y].astype(np.uint8)
        out[y * 256: y * 256 + W // 2] = bytes(row[0::2] | (row[1::2] << 4))
    return bytes(out)


def unpack_slot(data):
    idx = np.zeros((H, W), np.uint8)
    for y in range(H):
        b = np.frombuffer(data[y * 256: y * 256 + W // 2], np.uint8)
        idx[y, 0::2], idx[y, 1::2] = b & 0xF, b >> 4
    return idx


def still_ids(deck):
    """Slides forced to a still image ([standalone] stills = [...]); every other model/demo slide is live."""
    return set(deck.get("standalone", {}).get("stills", []))


def out_dir(deck):
    return deck["_dir"] / "out" / "standalone"


class Recorder:
    """Stands in for crac_slides' UART board: records what the presenter's own upload code does after
    quiesce() and turns it into slide_seq ops. write_mem data goes to the flash blob region (COPY ops);
    STATUS polls become WAITCLR; while blanked (demo set-up) palette writes are held back, as the presenter does."""

    def __init__(self, blobs, blob_base):
        import crac_uart
        self.cu, self.REGS = crac_uart, crac_uart.REGS
        self.ops, self.blobs, self.blob_base = [], blobs, blob_base
        self.parked, self.blanked, self.pal = False, False, {}
        self.pal_addrs = {self.REGS["PALETTE0"] + 4 * k for k in range(16)} | \
                         {self.REGS["PALETTE_LO0"] + 4 * k for k in range(16)}

    def _a(self, a):
        return self.REGS[a] if isinstance(a, str) else a

    def wr(self, a, v):
        a = self._a(a)
        if a in self.pal_addrs:
            self.pal[a] = v
            if self.blanked:
                return
        self.ops += wr(a, v)

    def rd(self, a):
        a = self._a(a)
        if a == R["STATUS"]:                       # every STATUS read in the upload paths is an idle poll
            self.ops += waitclr("STATUS", ST_GEOM_BUSY | ST_RASTER_BUSY, 3.0)
            return 0
        return {R["CTRL"]: CTRL_STOP, R["OBJ_CTRL"]: 1}.get(a, 0)   # state quiesce() leaves behind

    def write_mem(self, addr, data):
        data = bytes(data) + b"\0" * (-len(data) % 4)
        if len(data) <= 64:
            self.ops += wr("PORT3_ADDR", addr)
            for k in range(0, len(data), 4):
                self.ops += wr("PORT3_WDATA", int.from_bytes(data[k:k + 4], "little"))
            self.ops += wr("PORT3_CTRL", 1)
            return
        self.ops += copy(self.blob(data), addr, len(data))

    def blob(self, data):
        """Flash address of data in the blob region (deduplicated)."""
        data = bytes(data)
        for off, d in self.blobs:
            if d == data:
                return self.blob_base + off
        off = sum(len(d) for _, d in self.blobs[-1:]) + (self.blobs[-1][0] if self.blobs else 0)
        off = (off + 255) & ~255
        self.blobs.append((off, data))
        return self.blob_base + off

    def burst(self, pairs):
        for a, v in pairs:
            self.wr(a, v)

    def run(self, gen):
        try:
            op = next(gen)
            while True:
                op = gen.send(self.wr(op[1], op[2]) if op[0] == "wr" else self.rd(op[1]))
        except StopIteration as e:
            return e.value

    def blank(self):
        self.blanked = True
        for a in sorted(self.pal_addrs):
            self.ops += wr(a, 0)

    def reveal(self, wait=True):
        if wait:                                    # one new frame + two vsyncs, then the real palette
            self.ops += waitchg("FRAME_COUNT", 3.0) + waitchg("VSYNC_COUNT", 0.1) + waitchg("VSYNC_COUNT", 0.1)
        self.blanked = False
        for a in sorted(self.pal):
            self.ops += wr(a, self.pal[a])

    def palette_hi(self):
        return [self.pal.get(self.REGS["PALETTE0"] + 4 * k, 0) for k in range(16)]

    # crac_uart.Crac methods the presenter calls, run unchanged on this recorder
    def __getattr__(self, name):
        f = getattr(self.cu.Crac, name)
        return f.__get__(self, type(self))


def presenter(deck, rec):
    """A crac_slides.Show that talks to the recorder (no serial port, quiesce done by our own ops)."""
    sh = cs.Show.__new__(cs.Show)
    sh.deck, sh.slides = deck, deck["slide"]
    sh.args = argparse.Namespace(rgb444=True, dry_run=False, no_preload=True)
    sh.bits, sh.fonts = 4, cs.find_fonts(deck)
    sh.c, sh.cu = rec, rec.cu
    sh.mode, sh.cur, sh.black, sh.t0 = "static", 0, False, None
    sh.static, sh.scenes, sh.hybrid_on = {}, {}, False
    sh.st, sh.opts, sh.msg = {}, {}, ""
    sh.stage_state = {"ovl_cfg": None, "ovl_on": False, "rt_az": 0, "mandel_zoom": 0, "mandel_pal": 0}
    sh.quiesce = lambda: None
    return sh


HYB0, HYB1 = RAMA + 0x200000, RAMA + 0x210000     # PSRAM copies of a live slide's text (above the frozen map)


def live_hybrid_ops(deck, fonts, i, slot_addr, rec):
    """Text from flash into both PSRAM buffers, then crac_slides.Show.show_hybrid's own set-up."""
    idx, img, regs, _, _ = cs._hybrid_data(deck, fonts, i)
    sh = presenter(deck, rec)
    sh.static[i] = (HYB0, regs, HYB1)
    sh.scenes[i] = img
    rec.ops = quiesce_ops() + copy(slot_addr, HYB0, SLOT_USED, HYB1)
    sh.show_hybrid(i)
    return rec.ops + [OP_END << 28], idx, regs


STAGE_C_TUMBLE = (0, 1, 2)            # cube, chip slab, pyramid; the floor and the glass pane keep their spin


def tumble_stage_c(img):
    """Stage C scene with x spin on the textured objects (the golden-model scene spins them about y only)."""
    from cracmodel import image
    p = image.parse(img)
    t = bytearray(p["table"])
    for k in STAGE_C_TUMBLE:
        if k < p["obj_count"] and t[32 * k + 19] == 0:
            t[32 * k + 19] = 1                          # w4[31:24] = sp_ax
    off = img.find(p["table"])
    return img[:off] + bytes(t) + img[off + len(t):]


class stage_c_tumble:
    """Context: crac_slides' Stage C demo builds a tumbling scene (deck [standalone] stage_c_tumble, default on)."""

    def __init__(self, deck):
        self.on = deck.get("standalone", {}).get("stage_c_tumble", True)

    def __enter__(self):
        from cracmodel import image
        self.orig = image.stage_c_scene
        if self.on:
            image.stage_c_scene = lambda *a, **k: tumble_stage_c(self.orig(*a, **k))
        return self

    def __exit__(self, *exc):
        from cracmodel import image
        image.stage_c_scene = self.orig


def live_demo_ops(deck, i, rec):
    """crac_slides' demo path: blank, upload the scene (Show.upload_demo), reveal after a fresh frame."""
    s = deck["slide"][i]
    sh = presenter(deck, rec)
    rec.ops = quiesce_ops()
    rec.blank()
    sh.st = dict(s["demo"])
    sh.opts = {"dither2x2": sh.st.get("dither2x2", False)}
    with stage_c_tumble(deck):
        sh.upload_demo()
    if sh.st.get("scene") == "stage_c" and not deck.get("standalone", {}).get("stage_c_scroll", False):
        rec.wr("ANIM_CTRL", 0)          # UV scroll off: the board showed a texture band with it on (spin stays)
    rec.reveal()
    return rec.ops + [OP_END << 28]


SLOT_USED = 239 * 256 + 160                       # bytes of a slot holding pixels (last row's tail unused)
BLOB_BASE = FLASH_BASE + 0x40_0000                 # scene tables / meshes / textures for live slides
ROM_FLASH = BLOB_BASE - SLOT                       # slide_seq reloads its scripts from here at power-up
ROM_MAGIC = 0x534C_4944                           # "SLID"


def cmd_build(deck, args):
    fonts = cs.find_fonts(deck)
    od = out_dir(deck)
    (od / "png").mkdir(parents=True, exist_ok=True)
    stills = still_ids(deck)
    unknown = stills - {s["id"] for s in deck["slide"]}
    if unknown:
        raise SystemExit(f"[standalone] stills lists unknown slide ids: {sorted(unknown)}")
    image, scripts, manifest, blobs = bytearray(), [], [], []
    rec_blobs = blobs
    for i, s in enumerate(deck["slide"]):
        live = ((s.get("hybrid") or s["kind"] == "demo") and s["id"] not in stills and s.get("board") != "still"
                and not args.all_stills)
        if live and s["kind"] == "demo":
            ops = live_demo_ops(deck, i, Recorder(rec_blobs, BLOB_BASE))
            scripts.append(ops)
            manifest.append({"n": i + 1, "id": s["id"], "kind": "live-demo"})
            print(f"  {i + 1:2d} {s['id']:20s} live demo ({s['demo']})")
            continue
        slot = len(image) // SLOT
        addr = FLASH_BASE + slot * SLOT
        if addr + SLOT > ROM_FLASH:
            raise SystemExit("slides do not fit below the script ROM block")
        if live:                                   # text slide with a live model: palette fixed by the scene
            ops, idx, regs = live_hybrid_ops(deck, fonts, i, addr, Recorder(rec_blobs, BLOB_BASE))
            pal = [((((hi >> 4) & 3) << 2 | (lo >> 4) & 3) * 17, (((hi >> 2) & 3) << 2 | (lo >> 2) & 3) * 17,
                    ((hi & 3) << 2 | lo & 3) * 17) for hi, lo in regs]
            kind = "live-text"
        else:
            idx, pal = bg_last(*slide_frame(deck, fonts, i))
            regs = cs.pal_codes(pal, 4)
            ops = static_ops(addr, regs, args.scan_cfg)
            kind = "still"
        image += pack_slot(idx)
        scripts.append(ops)
        prog = sum(1 for k in range(0, SLOT, 4) if image[slot * SLOT + k: slot * SLOT + k + 4] != b"\xff" * 4)
        manifest.append({"n": i + 1, "id": s["id"], "kind": kind, "addr": addr, "regs": regs, "program_words": prog})
        rgb = np.array(pal, np.uint8)[idx]
        rgb = ((rgb >> 4) * 17).astype(np.uint8)       # what RGB444 shows
        Image.fromarray(rgb).resize((640, 480), Image.NEAREST).save(od / "png" / f"{i + 1:02d}_{s['id']}.png")
        print(f"  {i + 1:2d} {s['id']:20s} {kind:9s} @ flash {addr:#08x}  ({prog * 4} B to program)")
    blob = bytearray()
    for off, d in blobs:
        blob += b"\xff" * (off - len(blob)) + d
    if BLOB_BASE + len(blob) > FLASH_END:
        raise SystemExit("scene blobs do not fit in the flash")
    rom = build_rom(scripts)
    used = 1 + len(scripts) + sum(len(x) for x in scripts)
    (od / "slides_flash.bin").write_bytes(bytes(image))
    (od / "blobs_flash.bin").write_bytes(bytes(blob))
    (od / "rom_flash.bin").write_bytes(rom_image(rom[:used]))
    ROM_FILE.parent.mkdir(parents=True, exist_ok=True)
    ROM_FILE.write_text("".join(f"{w:08x}\n" for w in rom))
    (od / "slide_rom.mem").write_text(ROM_FILE.read_text())
    (od / "manifest.json").write_text(json.dumps({"flash_base": FLASH_BASE, "slot": SLOT, "blob_base": BLOB_BASE,
                                                 "blob_bytes": len(blob), "slides": manifest}, indent=1))
    print(f"\n{len(scripts)} slides: {len(image) // SLOT} images = {len(image)} B @ {FLASH_BASE:#x}, "
          f"scene data {len(blob)} B @ {BLOB_BASE:#x}\nROM {used}/{1 << ROM_AW} words -> {ROM_FILE}\n"
          f"previews: {od / 'png'}")


# ------------------------------------------------------------------------------------------ preview (no board)
def anim_frames(deck, fonts, i, n, step):
    """Golden-model frames of slide i as the board renders it: (list of (240,320) indices, palette, spill px).
    spill = most pixels any frame drew outside the model box (live text slides; trails over the text)."""
    from cracmodel import geom, image, raster, record
    s = deck["slide"][i]
    if s.get("hybrid"):
        base, img, _, pal, box = cs._hybrid_data(deck, fonts, i)
        p = image.parse(img)
        models = {o.model_base: p["payload"][o.model_base - 0x1040000:] for o in p["objs"]}
        per = geom.run_scene(p["objs"], models, n * step, dist=p["dist"], return_per_obj=True)
        x0, y0, x1, y1 = (int(round(v)) for v in box)
        out = np.ones(base.shape, bool); out[y0:y1, x0:x1] = False
        frames, spill = [], 0
        for f in range(0, n * step, step):
            rnd = raster.Renderer(prog=p["shader"], plen=len(p["shader"]), uv_en=True,
                                  tex_mem=p["textures"] or None, tex_bpp=4, tex_cache=1)
            col = rnd.fb[rnd.back]; col[:] = base; rnd.z[:] = 0xFF
            for obj, ow in per[f]:
                for hd, vs in record.parse(ow):
                    if hd.op == record.OP_TRI:
                        raster.draw(hd, vs, col, rnd.z, (rnd.prog, rnd.plen, 0), True,
                                    tex_mem=p["textures"] or None, tex_base=obj.tex_base_u16 << 7, tex_bpp=4,
                                    tex_cache=1)
            spill = max(spill, int((col[out] != base[out]).sum()))
            frames.append(col.copy())
        return frames, [tuple(c) for c in pal], spill
    st = dict(s["demo"])
    if st.get("scene") == "stage_c":
        with stage_c_tumble(deck):
            img = image.stage_c_scene(spin=True, tiled=True)
        fr = image.render_v2_frames(img, nframes=n * step, pads=[(0, False)] * (n * step),
                                    screendoor=image.STAGE_C_SCREENDOOR, mip_cfg=image.STAGE_C_MIP_CFG,
                                    tex_tiled=True)
    else:
        img = cs.demo_image(deck, st)
        p = image.parse(img)
        if p["version"] == 2:
            fr = image.render_v2_frames(img, nframes=n * step, bayer2=st.get("dither2x2", False))
        else:                                       # single-model image: crac_uart.upload_image's pose / SPIN
            pose = geom.Pose(24, 0, 229, dist=p["dist"], spin=(1, 3, 0), spin_en=st.get("spin", True))
            fr = []
            for words in geom.run(p["payload"], p["ntri"], n * step, pose, [(0, False)] * (n * step)):
                tris = [(h, v) for h, v in record.parse(words) if h.op == record.OP_TRI]
                fr.append(raster.Renderer(prog=p["shader"], plen=len(p["shader"])).frame(tris)[0])
    pal = [cs.code_rgb(c) for c in image.parse(img)["palette"]]
    return [np.asarray(f) for f in fr[::step]], pal, 0


def cmd_preview(deck, args):
    """Animated GIFs of every live slide from the golden model (bit-exact with the RTL) + box-fit check."""
    fonts = cs.find_fonts(deck)
    od = out_dir(deck) / "anim"
    od.mkdir(parents=True, exist_ok=True)
    want = set(args.only.split(",")) if args.only else None
    bad = 0
    for i, s in enumerate(deck["slide"]):
        if not (s.get("hybrid") or s["kind"] == "demo") or s.get("board") == "still" or s["id"] in still_ids(deck):
            continue
        if want and s["id"] not in want and str(i + 1) not in want:
            continue
        t = time.time()
        frames, pal, spill = anim_frames(deck, fonts, i, args.frames, args.step)
        lut = ((np.array(pal, np.uint8) >> 4) * 17).astype(np.uint8)
        ims = [Image.fromarray(lut[f]).resize((640, 480), Image.NEAREST) for f in frames]
        gif = od / f"{i + 1:02d}_{s['id']}.gif"
        ims[0].save(gif, save_all=True, append_images=ims[1:], duration=int(1000 * args.step / 20), loop=0)
        note = "" if spill == 0 else f"  WARNING: model leaves its box by up to {spill} px (lower model3d.size)"
        bad += spill > 0
        print(f"  {i + 1:2d} {s['id']:16s} {len(frames)} frames ({time.time() - t:.0f} s) -> {gif.name}{note}")
    print(f"\nGIFs in {od}  (~20 fps board speed; open in a browser or image viewer)")
    return 1 if bad else 0


# ------------------------------------------------------------------------------------------ board side
def run_script(c, words, pc, log=None):
    """Execute one slide's script over the UART bridge (same semantics as slide_seq.sv)."""
    while True:
        w = words[pc]; pc += 1
        op, a = w >> 28, w & 0xFFF
        if op == OP_END:
            return
        if op == OP_WR:
            c.wr(a, words[pc]); pc += 1
        elif op == OP_RMW:
            c.wr(a, (c.rd(a) & words[pc]) | words[pc + 1]); pc += 2
        elif op in (OP_WAITCLR, OP_WAITCHG):
            t_end = time.time() + (((w >> 12) & 0xFFFF) << 12) / CLK_HZ
            if op == OP_WAITCLR:
                mask = words[pc]; pc += 1
                while (c.rd(a) & mask) and time.time() < t_end:
                    pass
            else:
                v0 = c.rd(a)
                while c.rd(a) == v0 and time.time() < t_end:
                    pass
        elif op == OP_SKIPCLR:
            mask = words[pc]; pc += 1
            if (c.rd(a) & mask) == 0:
                pc += (w >> 20) & 0xFF
        elif op == OP_COPY:
            src, d0, d1 = words[pc], words[pc + 1], words[pc + 2]; pc += 3
            for k in range((w >> 12) & 0xFFFF):
                c.wr("PORT3_ADDR", src + 4 * k); v = c.rd("PORT3_RDATA")
                c.wr("PORT3_ADDR", d0 + 4 * k); c.wr("PORT3_WDATA", v)
                if d1 != NO_DST:
                    c.wr("PORT3_ADDR", d1 + 4 * k); c.wr("PORT3_WDATA", v)
            c.wr("PORT3_CTRL", 1)
        elif op == OP_RESET:
            raise RuntimeError("RESET op needs the slide_seq bitstream (press btnC for the same effect)")
        elif op == OP_DELAY:
            time.sleep((w & 0xFFF_FFFF) / CLK_HZ)
        else:
            raise ValueError(f"bad op {op} at {pc - 1}")


def connect(port):
    import crac_uart
    c = crac_uart.Crac(port)
    try:
        c.s.set_low_latency_mode(True)              # FTDI latency 16 ms -> 1 ms per CSR read
    except Exception:                               # noqa: BLE001 (not every platform/driver supports it)
        pass
    return c, crac_uart


def read_rows(c, addr, nrows):
    """Read the 160 used bytes of each 256 B row through PORT3, one CSR read at a time
    (the UART bridge drops command bytes that arrive while it is answering a read)."""
    out = bytearray()
    for y in range(nrows):
        c.wr("PORT3_ADDR", addr + y * 256)
        for _ in range(40):
            out += struct.pack("<I", c.rd("PORT3_RDATA"))
    return bytes(out)


def raw(c, cu, cmd, **kw):
    return c.run(cu.raw_ops(cmd, **kw))


def flash_busy_wait(c, cu, secs=3.0):
    t = time.time()
    while raw(c, cu, 0x05, nread=1)[0] & 1:
        if time.time() - t > secs:
            raise TimeoutError("flash stayed busy")


def program_blind(c, cu, addr, data):
    """WREN + 4-byte page program per non-0xFF word, pipelined without polling. One PP takes <= ~90 us;
    the next one is >= 56 UART bytes (560 us) later. verify() catches anything that did not stick."""
    pkt = bytearray()
    nwr = 0

    def w(reg, val):
        nonlocal nwr
        pkt.extend(b"W" + struct.pack("<H", cu.REGS[reg] if isinstance(reg, str) else reg) + struct.pack("<I", val))
        nwr += 1

    for i in range(0, len(data), 4):
        chunk = data[i:i + 4]
        if chunk == b"\xff" * 4:
            continue
        for op, a, tx in ((0x06, None, b""), (0x02, addr + i, chunk)):
            n = len(tx)
            w("RAW_OP", (n << 29) | (1 << 22 if tx else 0) | (1 << 18 if a is not None else 0) | op)
            w("RAW_ADDR", a or 0)
            w("RAW_TX", int.from_bytes(tx.ljust(4, b"\0"), "little"))
            w("RAW_CTRL", 1)
        if len(pkt) >= 7 * 256:
            c.s.write(pkt)
            if c.s.read(nwr) != b"K" * nwr:
                raise IOError("write ack")
            pkt.clear(); nwr = 0
    if pkt:
        c.s.write(pkt)
        if c.s.read(nwr) != b"K" * nwr:
            raise IOError("write ack")
    flash_busy_wait(c, cu)


def load_built(deck):
    """64 KiB flash blocks to write: (addr, 64 KiB data, bytes to verify, 'slot' | 'blob')."""
    od = out_dir(deck)
    img = (od / "slides_flash.bin").read_bytes()
    blob = (od / "blobs_flash.bin").read_bytes() if (od / "blobs_flash.bin").is_file() else b""
    man = json.loads((od / "manifest.json").read_text())
    blocks = [(FLASH_BASE + k, img[k:k + SLOT], SLOT, "slot") for k in range(0, len(img), SLOT)]
    rom = od / "rom_flash.bin"
    if rom.is_file():
        d = rom.read_bytes()
        blocks.append((ROM_FLASH, d.ljust(SLOT, b"\xff"), len(d), "rom"))
    for k in range(0, len(blob), SLOT):
        d = blob[k:k + SLOT]
        blocks.append((BLOB_BASE + k, d.ljust(SLOT, b"\xff"), len(d), "blob"))
    return blocks, man


def stop_scanout_from_flash(c):
    """Never program the flash while scanout reads it: park FBs in PSRAM and stop rendering."""
    c.wr("CTRL", CTRL_STOP)
    c.wr("FB0_BASE", RAMA)
    c.wr("FB1_BASE", RAMA + 0x10000)


def read_linear(c, addr, n):
    c.wr("PORT3_ADDR", addr)
    return b"".join(struct.pack("<I", c.rd("PORT3_RDATA")) for _ in range((n + 3) // 4))[:n]


def verify_block(c, blk):
    addr, data, n, kind = blk
    if kind == "slot":
        got = read_rows(c, addr, H)
        want = b"".join(data[y * 256: y * 256 + 160] for y in range(H))
    else:
        got, want = read_linear(c, addr, n), data[:n]
    return sum(1 for a, b in zip(got, want) if a != b)


def cmd_verify(deck, args, c=None, blocks=None):
    if blocks is None:
        blocks, _ = load_built(deck)
    if c is None:
        c, _ = connect(args.port)
    bad = []
    for blk in blocks:
        diff = verify_block(c, blk)
        print(f"  {blk[3]} @ {blk[0]:#08x}: {'OK' if diff == 0 else f'{diff} bytes differ'}")
        if diff:
            bad.append(blk)
    return bad


def cmd_flash(deck, args):
    blocks, man = load_built(deck)
    for addr, data, _, _ in blocks:
        assert FLASH_BASE <= addr and addr + SLOT <= FLASH_END and addr % SLOT == 0 and len(data) == SLOT
    print(f"This erases and programs {len(blocks)} x 64 KiB blocks of the Pmod flash between {blocks[0][0]:#08x} and "
          f"{blocks[-1][0] + SLOT:#08x}.\nBelow {FLASH_BASE:#x} (the boot image) is not touched.")
    if not args.yes and input("type 'flash' to continue: ").strip() != "flash":
        print("cancelled")
        return 1
    c, cu = connect(args.port)
    stop_scanout_from_flash(c)
    jedec = c.rd("ID_FLASH") & 0xFFFFFF
    if jedec not in (0xEF4018, 0xEF7018):                  # W25Q128JV-IQ / -IM
        raise SystemExit(f"unexpected flash JEDEC {jedec:06x} (want ef4018 / ef7018); not writing")
    import hashlib
    state_f = out_dir(deck) / "flashed.json"           # what this tool last wrote and verified, per block
    state = {} if args.full or not state_f.is_file() else json.loads(state_f.read_text())
    key = lambda blk: hashlib.sha256(blk[1]).hexdigest()
    todo = [blk for blk in blocks if state.get(f"{blk[0]:#x}") != key(blk)]
    print(f"  {len(blocks) - len(todo)} of {len(blocks)} blocks unchanged since the last write (skipped; --full "
          f"rewrites all)")
    t0 = time.time()
    for addr, data, _, kind in todo:
        raw(c, cu, 0x06); raw(c, cu, 0xD8, addr=addr); flash_busy_wait(c, cu, 3.0)    # 64 KiB block erase
        program_blind(c, cu, addr, data)
        print(f"  {kind} @ {addr:#08x} written ({time.time() - t0:.0f} s)")
    blocks = todo
    bad = cmd_verify(deck, args, c, blocks) if blocks else []
    for _ in range(2):                                   # rewrite words that did not stick (no erase needed
        if not bad:                                      # when only 1 -> 0 bits are missing)
            break
        for addr, data, _, _ in bad:
            program_blind(c, cu, addr, data)
        bad = cmd_verify(deck, args, c, bad)
    for blk in blocks:
        if blk not in bad:
            state[f"{blk[0]:#x}"] = key(blk)
    state_f.write_text(json.dumps(state, indent=1))
    print("FLASH OK" if not bad else f"FLASH VERIFY FAILED at {[hex(b[0]) for b in bad]}")
    return 0 if not bad else 1


def cmd_show(deck, args):
    rom = [int(x, 16) for x in ROM_FILE.read_text().split()]
    n = rom[0]
    if not 1 <= args.n <= n:
        raise SystemExit(f"slide 1..{n}")
    c, _ = connect(args.port)
    run_script(c, rom, rom[args.n])
    print(f"slide {args.n} shown; UNDERRUN_COUNT={c.rd('UNDERRUN_COUNT')}")


def cmd_scan_test(args):
    """Read-only: scan out straight from flash for 2 s and count underruns, then restore."""
    c, _ = connect(args.port)
    sr = c.rd("FLASH_SR")
    print(f"flash JEDEC {c.rd('ID_FLASH') & 0xFFFFFF:06x}  SR {sr:#06x}  (quad reads need SR2.QE = bit 9)")
    fb0, fb1, ctrl, scfg = c.rd("FB0_BASE"), c.rd("FB1_BASE"), c.rd("CTRL"), c.rd("SCANOUT_CFG")
    if ctrl & GEOM_EN:
        print("geometry is running: stop it first (e.g. 'show' a still slide), so the raster never writes to flash")
        return 1
    c.wr("CTRL", CTRL_STOP)
    try:
        for cfg in ([scfg] + ([args.scan_cfg] if args.scan_cfg is not None else [])):
            c.wr("SCANOUT_CFG", cfg)
            c.wr("FB0_BASE", args.addr); c.wr("FB1_BASE", args.addr)
            time.sleep(0.1)
            u0, v0 = c.rd("UNDERRUN_COUNT"), c.rd("VSYNC_COUNT")
            time.sleep(2.0)
            u1, v1 = c.rd("UNDERRUN_COUNT"), c.rd("VSYNC_COUNT")
            print(f"  SCANOUT_CFG={cfg:#06x}: {v1 - v0} frames, {u1 - u0} underruns from flash @ {args.addr:#x}")
    finally:
        c.wr("FB0_BASE", fb0); c.wr("FB1_BASE", fb1); c.wr("SCANOUT_CFG", scfg); c.wr("CTRL", ctrl)
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["build", "preview", "show", "scan-test", "flash", "verify"])
    ap.add_argument("deck", nargs="?", default=str(HERE / "deck.toml"))
    ap.add_argument("n", nargs="?", type=int, default=1, help="show: slide number (1-based)")
    ap.add_argument("-p", "--port", default="/dev/ttyUSB1")
    ap.add_argument("--scan-cfg", type=lambda x: int(x, 0), default=None,
                    help="SCANOUT_CFG for still slides ({wm[14:8], chunk[6:0]}); default: leave as is")
    ap.add_argument("--addr", type=lambda x: int(x, 0), default=0, help="scan-test: flash address to scan out")
    ap.add_argument("--yes", action="store_true", help="flash: skip the confirmation prompt")
    ap.add_argument("--full", action="store_true", help="flash: rewrite every block, not only the changed ones")
    ap.add_argument("--all-stills", action="store_true", help="build: every slide a still (no live models)")
    ap.add_argument("--frames", type=int, default=64, help="preview: frames per GIF")
    ap.add_argument("--step", type=int, default=4, help="preview: board frames between GIF frames (64 x 4 = one x turn)")
    ap.add_argument("--only", default="", help="preview: comma-separated slide ids or numbers")
    a = ap.parse_args(argv)
    if a.cmd == "scan-test":
        return cmd_scan_test(a)
    deck = cs.load_deck(Path(a.deck))
    return {"build": cmd_build, "preview": cmd_preview, "show": cmd_show, "flash": cmd_flash,
            "verify": lambda d, x: 1 if cmd_verify(d, x) else 0}[a.cmd](deck, a) or 0


if __name__ == "__main__":
    sys.exit(main())
