#!/usr/bin/env python3
"""standalone.py: present from the Basys 3 alone (buttons, no PC, no UART during the talk).

  python3 slides/standalone.py build  [DECK]               slide images + flash image + slide_seq ROM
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
ROM_AW = 12
ROM_FILE = REPO / "build" / "slides" / "slide_rom.mem"
END_REC = RAMA + 0x80000        # 16 B OP_END_FRAME record the feeder sees while draining

# CSR map (cracmodel.csr names)
R = {"CTRL": 0x008, "STATUS": 0x00C, "VSYNC_COUNT": 0x01C, "UNDERRUN_COUNT": 0x020, "SCANOUT_CFG": 0x04C,
     "FB0_BASE": 0x060, "FB1_BASE": 0x064, "FEED_BASE": 0x06C, "FEED_CFG": 0x070, "PORT3_ADDR": 0x080,
     "PORT3_WDATA": 0x084, "PORT3_CTRL": 0x08C, "RASTER_PUSH": 0x0A0, "PALETTE0": 0x0C0,
     "RASTER_OPT": 0x164, "DISP_OPT": 0x168, "SCREENDOOR": 0x16C, "PALETTE_LO0": 0x180,
     "PERF_CTRL": 0x1C0, "ANIM_CTRL": 0x1E8, "OBJ_CTRL": 0x260, "MIP_CTRL": 0x3A0}
CTRL_STOP, CTRL_FLUSH = 0x00FF_0034, 0x00FF_0036
GEOM_EN, ST_RASTER_BUSY, ST_GEOM_BUSY = 1 << 10, 1 << 1, 1 << 8

OP_END, OP_WR, OP_RMW, OP_WAITCLR, OP_SKIPCLR, OP_WAITCHG, OP_RESET, OP_DELAY = range(8)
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


def live_ops():
    return [OP_RESET << 28, OP_END << 28]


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


def live_ids(deck):
    return list(deck.get("standalone", {}).get("live", ["demo_geometry"]))


def out_dir(deck):
    return deck["_dir"] / "out" / "standalone"


def cmd_build(deck, args):
    fonts = cs.find_fonts(deck)
    od = out_dir(deck)
    (od / "png").mkdir(parents=True, exist_ok=True)
    live = live_ids(deck)
    unknown = [x for x in live if x not in [s["id"] for s in deck["slide"]]]
    if unknown:
        raise SystemExit(f"[standalone] live lists unknown slide ids: {unknown}")
    image, scripts, manifest = bytearray(), [], []
    for i, s in enumerate(deck["slide"]):
        if s["id"] in live:
            scripts.append(live_ops())
            manifest.append({"n": i + 1, "id": s["id"], "kind": "live"})
            print(f"  {i + 1:2d} {s['id']:20s} live (boot model)")
            continue
        idx, pal = bg_last(*slide_frame(deck, fonts, i))
        slot = len(image) // SLOT
        addr = FLASH_BASE + slot * SLOT
        if addr + SLOT > FLASH_END:
            raise SystemExit("slides do not fit in the flash")
        image += pack_slot(idx)
        regs = cs.pal_codes(pal, 4)
        scripts.append(static_ops(addr, regs, args.scan_cfg))
        prog = sum(1 for k in range(0, SLOT, 4) if image[slot * SLOT + k: slot * SLOT + k + 4] != b"\xff" * 4)
        manifest.append({"n": i + 1, "id": s["id"], "kind": "still", "addr": addr, "regs": regs,
                         "program_words": prog})
        rgb = np.array(pal, np.uint8)[idx]
        rgb = ((rgb >> 4) * 17).astype(np.uint8)       # what RGB444 shows
        Image.fromarray(rgb).resize((640, 480), Image.NEAREST).save(od / "png" / f"{i + 1:02d}_{s['id']}.png")
        print(f"  {i + 1:2d} {s['id']:20s} still @ flash {addr:#08x}  ({prog * 4} B to program)")
    rom = build_rom(scripts)
    used = 1 + len(scripts) + sum(len(s) for s in scripts)
    (od / "slides_flash.bin").write_bytes(bytes(image))
    ROM_FILE.parent.mkdir(parents=True, exist_ok=True)
    ROM_FILE.write_text("".join(f"{w:08x}\n" for w in rom))
    (od / "slide_rom.mem").write_text(ROM_FILE.read_text())
    (od / "manifest.json").write_text(json.dumps({"flash_base": FLASH_BASE, "slot": SLOT, "slides": manifest},
                                                 indent=1))
    print(f"\n{len(scripts)} slides, {len(image) // SLOT} stills = {len(image)} B flash image "
          f"@ {FLASH_BASE:#x}..{FLASH_BASE + len(image):#x}\nROM {used}/{1 << ROM_AW} words -> {ROM_FILE}\n"
          f"previews: {od / 'png'}")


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
    od = out_dir(deck)
    img = (od / "slides_flash.bin").read_bytes()
    man = json.loads((od / "manifest.json").read_text())
    return img, man


def stop_scanout_from_flash(c):
    """Never program the flash while scanout reads it: park FBs in PSRAM and stop rendering."""
    c.wr("CTRL", CTRL_STOP)
    c.wr("FB0_BASE", RAMA)
    c.wr("FB1_BASE", RAMA + 0x10000)


def cmd_verify(deck, args, c=None):
    img, man = load_built(deck)
    if c is None:
        c, _ = connect(args.port)
    bad = []
    for k in range(len(img) // SLOT):
        addr = FLASH_BASE + k * SLOT
        got = read_rows(c, addr, H)
        want = b"".join(img[k * SLOT + y * 256: k * SLOT + y * 256 + 160] for y in range(H))
        diff = sum(1 for a, b in zip(got, want) if a != b)
        print(f"  slot {k:2d} @ {addr:#08x}: {'OK' if diff == 0 else f'{diff} bytes differ'}")
        if diff:
            bad.append(k)
    return bad


def cmd_flash(deck, args):
    img, man = load_built(deck)
    lo, hi = FLASH_BASE, FLASH_BASE + len(img)
    assert lo >= FLASH_BASE and hi <= FLASH_END and lo % SLOT == 0
    print(f"This erases and programs the Pmod flash {lo:#08x}..{hi:#08x} ({len(img) // SLOT} x 64 KiB blocks).\n"
          f"Below {FLASH_BASE:#x} (the boot image) is not touched.")
    if not args.yes and input("type 'flash' to continue: ").strip() != "flash":
        print("cancelled")
        return 1
    c, cu = connect(args.port)
    stop_scanout_from_flash(c)
    jedec = c.rd("ID_FLASH") & 0xFFFFFF
    if jedec not in (0xEF4018, 0xEF7018):                  # W25Q128JV-IQ / -IM
        raise SystemExit(f"unexpected flash JEDEC {jedec:06x} (want ef4018 / ef7018); not writing")
    t0 = time.time()
    for k in range(len(img) // SLOT):
        addr = FLASH_BASE + k * SLOT
        slot = img[k * SLOT:(k + 1) * SLOT]
        raw(c, cu, 0x06); raw(c, cu, 0xD8, addr=addr); flash_busy_wait(c, cu, 3.0)    # 64 KiB block erase
        program_blind(c, cu, addr, slot)
        print(f"  slot {k:2d} @ {addr:#08x} written ({time.time() - t0:.0f} s)")
    bad = cmd_verify(deck, args, c)
    for _ in range(2):                                   # rewrite words that did not stick (no erase needed
        if not bad:                                      # when only 1 -> 0 bits are missing)
            break
        for k in bad:
            addr = FLASH_BASE + k * SLOT
            program_blind(c, cu, addr, img[k * SLOT:(k + 1) * SLOT])
        bad = cmd_verify(deck, args, c)
    print("FLASH OK" if not bad else f"FLASH VERIFY FAILED in slots {bad}")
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
    ap.add_argument("cmd", choices=["build", "show", "scan-test", "flash", "verify"])
    ap.add_argument("deck", nargs="?", default=str(HERE / "deck.toml"))
    ap.add_argument("n", nargs="?", type=int, default=1, help="show: slide number (1-based)")
    ap.add_argument("-p", "--port", default="/dev/ttyUSB1")
    ap.add_argument("--scan-cfg", type=lambda x: int(x, 0), default=None,
                    help="SCANOUT_CFG for still slides ({wm[14:8], chunk[6:0]}); default: leave as is")
    ap.add_argument("--addr", type=lambda x: int(x, 0), default=0, help="scan-test: flash address to scan out")
    ap.add_argument("--yes", action="store_true", help="flash: skip the confirmation prompt")
    a = ap.parse_args(argv)
    if a.cmd == "scan-test":
        return cmd_scan_test(a)
    deck = cs.load_deck(Path(a.deck))
    return {"build": cmd_build, "show": cmd_show, "flash": cmd_flash,
            "verify": lambda d, x: 1 if cmd_verify(d, x) else 0}[a.cmd](deck, a) or 0


if __name__ == "__main__":
    sys.exit(main())
