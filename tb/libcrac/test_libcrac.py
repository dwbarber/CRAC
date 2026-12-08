"""libcrac (sw/libcrac, C) checked on the host: headers in sync with RTL/model, packet encoders vs
cracmodel.cmdproc, ring writer (wrap, back-pressure, fences), engine helpers vs the golden models,
crac_text vs cracmodel.overlay, and the rt_scene demo firmware end to end against render_rt_frame.
"""
import ctypes
import random
import subprocess
import sys
import re
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from libcrac_host import (RAMA, REPO, Dispatch, HostDevice, Mac, Ovl, Ring, build_lib,  # noqa: E402
                          demo_cfg)
from cracmodel import cmdproc as cp  # noqa: E402
from cracmodel import overlay as ov  # noqa: E402
from cracmodel import rt_frame as rf  # noqa: E402
from cracmodel import rt_unit as rt  # noqa: E402
from cracmodel import tensor_mac as tm  # noqa: E402
from cracmodel.csr import CSR  # noqa: E402

U32 = ctypes.c_uint32


@pytest.fixture(scope="module")
def lib():
    return build_lib()


def enc(lib, fn, *args):
    buf = (U32 * 64)()
    n = getattr(lib, fn)(buf, *args)
    return [buf[i] for i in range(n)]


def ring_on(lib, dev, off=0x3_8000, log2=12):
    r = Ring()
    lib.crac_ring_init(ctypes.byref(r), U32(RAMA + off), log2)
    return r


# ------------------------------------------------------------------ headers
def test_headers_in_sync():
    p = subprocess.run([sys.executable, str(REPO / "tools/gen_libcrac_headers.py"), "--check"],
                       capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    regs = dict(re.findall(r"#define CRAC_CSR_(\w+)\s+0x([0-9A-F]+)u", (REPO / "sw/libcrac/crac_regs.h").read_text()))
    for name, off in CSR.items():
        assert name in regs, f"CSR {name} missing from crac_regs.h"
        assert int(regs[name], 16) == off, f"CSR {name}: header {regs[name]} != model {off:#x}"


def test_bitfields_match_model(lib):
    h = (REPO / "sw/libcrac/crac.h").read_text()
    d = {m[0]: m[1] for m in re.findall(r"#define (CRAC_\w+)\s+\(?([0-9xA-Fa-fu <]+)\)?", h)}

    def val(n):
        return eval(d[n].replace("u", ""))  # noqa: S307 - constant expressions from our header
    assert val("CRAC_RT_FP_EN") == rt.CTRL_FP_EN
    assert val("CRAC_RT_RG_ANY_HIT") == rt.CTRL_RG_ANY_HIT
    assert val("CRAC_RT_RG_CULL_BACK") == rt.CTRL_RG_CULL_BACK
    assert val("CRAC_RT_MODE_SHIFT") == rt.CTRL_MODE_SHIFT
    assert val("CRAC_RT_TMIN_SHIFT") == rt.CTRL_TMIN_SHIFT
    assert val("CRAC_OVL_MAP_DEFAULT") == ov.MAP_DEFAULT
    for op in ("NOP", "SET_REG", "PUSH_WORDS", "WAIT_VSYNC", "WAIT_IDLE", "FENCE", "SWAP"):
        assert val(f"CRAC_OP_{op}") == getattr(cp, f"OP_{op}")


# ------------------------------------------------------------------ encoders
def test_packet_encoders_match_cmdproc(lib):
    rng = random.Random(7)
    assert enc(lib, "crac_enc_nop") == cp.cmd_nop()
    assert enc(lib, "crac_enc_wait_vsync") == cp.cmd_wait_vsync()
    assert enc(lib, "crac_enc_swap") == cp.cmd_swap()
    for _ in range(200):
        a, v = rng.getrandbits(16), rng.getrandbits(32)
        assert enc(lib, "crac_enc_set_reg", U32(a), U32(v)) == cp.cmd_set_reg(a, v)
        m = rng.getrandbits(8)
        assert enc(lib, "crac_enc_wait_idle", U32(m)) == cp.cmd_wait_idle(m)
        assert enc(lib, "crac_enc_fence", U32(v)) == cp.cmd_fence(v)
        ws = [rng.getrandbits(32) for _ in range(rng.randint(0, 16))]
        arr = (U32 * max(1, len(ws)))(*ws)
        assert enc(lib, "crac_enc_push_words", arr, len(ws)) == cp.cmd_push_words(ws)


def test_span_and_rt_ctrl_words(lib):
    lib.crac_host_rt_span.restype = U32
    for x0, y0, w, h in ((0, 0, 320, 240), (128, 86, 16, 8), (318, 239, 2, 1)):
        assert lib.crac_host_rt_span(x0, y0, w, h) == rt.pack_span(x0, y0, w, h)
    lib.crac_host_rt_ctrl.restype = U32
    flags = rt.CTRL_RG_ANY_HIT | rt.CTRL_RG_CULL_BACK
    assert lib.crac_host_rt_ctrl(1, 8, flags) == rt.ctrl_word(1, 8, rg_any_hit=True, rg_cull_back=True) | rt.CTRL_DONE
    assert lib.crac_host_rt_ctrl(2, 0, 0) == rt.ctrl_word(2, 0) | rt.CTRL_DONE


# ------------------------------------------------------------------ ring buffer
def test_ring_wrap_and_backpressure(lib):
    """128 B ring (smaller than one 32-word stage flush): flushes wait for the reader and packets
    straddle the wrap. (The reference executor needs whole packets in the ring, so the ring must be
    larger than the 68 B PUSH_WORDS chunk; cmd_proc itself streams packets of any length.)"""
    dev = HostDevice().attach(lib)
    r = ring_on(lib, dev, log2=7)
    assert r.size == 128
    want = []
    rng = random.Random(3)
    for i in range(300):
        a, v = 0x3C0 + 4 * (i % 8), rng.getrandbits(32)
        lib.crac_rb_set_reg(ctypes.byref(r), a, U32(v))
        want.append((a, v))
        if i % 37 == 0:
            ws = [rng.getrandbits(32) for _ in range(rng.randint(1, 40))]
            lib.crac_rb_push_words(ctypes.byref(r), (U32 * len(ws))(*ws), len(ws))
            want += [(CSR["RASTER_PUSH"], w) for w in ws]
    f = lib.crac_fence(ctypes.byref(r))
    lib.crac_fence_wait(ctypes.byref(r), f)
    assert dev.ring_log == want
    assert dev.fence == f and not dev.cp_err
    assert dev.rptr == r.wptr and r.pub == r.wptr
    assert r.wptr > 2 * r.size or dev.wptr_writes > 20      # the ring wrapped many times


def test_submit_publishes_only_complete_packets(lib):
    dev = HostDevice().attach(lib)
    r = ring_on(lib, dev)
    lib.crac_rb_set_reg(ctypes.byref(r), CSR["COMP_ARG01"], 5)
    assert dev.ring_log == [] and dev.wptr_writes == 0       # staged, not yet visible
    lib.crac_submit(ctypes.byref(r))
    assert dev.ring_log == [(CSR["COMP_ARG01"], 5)] and r.pub == 12


def test_mem_write_read_roundtrip(lib):
    dev = HostDevice().attach(lib)
    ws = [0x11223344, 0xDEADBEEF, 0, 0xFFFFFFFF]
    lib.crac_mem_write(U32(RAMA + 0x1234 * 4), (U32 * 4)(*ws), 4)
    out = (U32 * 4)()
    lib.crac_mem_read(U32(RAMA + 0x1234 * 4), out, 4)
    assert list(out) == ws


# ------------------------------------------------------------------ engines vs models
def test_copy_fill_mac_trace_vs_models(lib):
    dev = HostDevice().attach(lib)
    r = ring_on(lib, dev)
    rng = random.Random(11)
    src = bytes(rng.getrandbits(8) for _ in range(300))
    dev.mem[0x5_0000:0x5_0000 + 300] = src
    lib.crac_copy(ctypes.byref(r), U32(RAMA + 0x5_0000), U32(RAMA + 0x5_1003), 300)
    lib.crac_fill(ctypes.byref(r), U32(0xA1B2C3D4), U32(RAMA + 0x5_2001), 37)
    # tensor: 5 x 20 int8 W with a 24 B stride, accumulate onto preset y
    W = bytes(rng.getrandbits(8) for _ in range(5 * 24))
    x = bytes(rng.getrandbits(8) for _ in range(20))
    y0 = bytes(rng.getrandbits(8) for _ in range(20))
    dev.mem[0x6_0000:0x6_0000 + len(W)] = W
    dev.mem[0x6_1000:0x6_1000 + 20] = x
    dev.mem[0x6_2000:0x6_2000 + 20] = y0
    m = Mac(RAMA + 0x6_0000, RAMA + 0x6_1000, RAMA + 0x6_2000, 5, 20, 24, 1)
    lib.crac_mac(ctypes.byref(r), ctypes.byref(m))
    lib.crac_finish(ctypes.byref(r))
    assert not dev.cp_err
    ref = bytearray(len(dev.mem))
    ref[0x5_0000:0x5_0000 + 300] = src
    ref[0x5_1003:0x5_1003 + 300] = src
    ref[0x5_2001:0x5_2001 + 37] = (bytes.fromhex("d4c3b2a1") * 10)[:37]
    ref[0x6_0000:0x6_0000 + len(W)] = W
    ref[0x6_1000:0x6_1000 + 20] = x
    ref[0x6_2000:0x6_2000 + 20] = y0
    tm.mac_run(ref, 0x6_0000, 0x6_1000, 0x6_2000, 5, 20, accumulate=True, w_stride=24)
    ref[0x3_8000:0x3_9000] = dev.mem[0x3_8000:0x3_9000]          # the ring itself
    assert dev.mem == ref
    # the go writes and their WAIT_IDLE engines, in order
    gos = [(a, v) for a, v in dev.ring_log if a in (CSR["COPY_CTRL"], CSR["MAC_CTRL"])]
    assert gos == [(CSR["COPY_CTRL"], 0x9), (CSR["COPY_CTRL"], 0xB), (CSR["MAC_CTRL"], 0xB)]


def test_ring_words_for_dispatch_and_rt(lib):
    """Exact packet stream of the compute / RT helpers (cmdproc encoders, WAIT_IDLE on the engine)."""
    dev = HostDevice().attach(lib)
    r = ring_on(lib, dev)
    d = Dispatch(8, 4, RAMA + 0xA_0000, RAMA + 0x5640, (ctypes.c_uint16 * 4)(0xF000, 15, 256, 0))
    lib.crac_dispatch(ctypes.byref(r), ctypes.byref(d))
    span = rt.pack_span(128, 86, 16, 4)
    lib.crac_rt_raygen(ctypes.byref(r), U32(span), 8, rt.CTRL_RG_ANY_HIT)
    lib.crac_rt_shadow(ctypes.byref(r), U32(span), 8)
    lib.crac_trace(ctypes.byref(r), U32(RAMA + 0x7_0000), U32(RAMA + 0x7_8000), 12, 0, rt.CTRL_FP_EN)
    want = []
    for a, v in ((CSR["COMP_GRID"], (4 << 16) | 8), (CSR["COMP_BASE0"], RAMA + 0xA_0000),
                 (CSR["COMP_BASE1"], RAMA + 0x5640), (CSR["COMP_ARG01"], (15 << 16) | 0xF000),
                 (CSR["COMP_ARG23"], 256), (CSR["COMP_CTRL"], 0x5)):
        want += cp.cmd_set_reg(a, v)
    want += cp.cmd_wait_idle(1 << 3)
    want += cp.cmd_set_reg(CSR["RT_SPAN"], span)
    want += cp.cmd_set_reg(CSR["RT_CTRL"], rt.ctrl_word(rt.MODE_RAYGEN, 8, rg_any_hit=True) | rt.CTRL_DONE)
    want += cp.cmd_wait_idle(1 << 5)
    want += cp.cmd_set_reg(CSR["RT_SPAN"], span)
    want += cp.cmd_set_reg(CSR["RT_CTRL"], rt.ctrl_word(rt.MODE_SHADOW, 8) | rt.CTRL_DONE)
    want += cp.cmd_wait_idle(1 << 5)
    want += cp.cmd_set_reg(CSR["RT_RAY_BASE"], RAMA + 0x7_0000)
    want += cp.cmd_set_reg(CSR["RT_HIT_BASE"], RAMA + 0x7_8000)
    want += cp.cmd_set_reg(CSR["RT_COUNT"], 12)
    want += cp.cmd_set_reg(CSR["RT_CTRL"], rt.ctrl_word(rt.MODE_RAYBUF, 0, fp_en=True) | rt.CTRL_DONE)
    want += cp.cmd_wait_idle(1 << 5)
    got = [r.stage[i] for i in range(r.nstage)]
    lib.crac_rb_flush(ctypes.byref(r))
    o = 0x3_8000
    ring_words = [int.from_bytes(dev.mem[o + 4 * i:o + 4 * i + 4], "little") for i in range(r.wptr // 4)]
    assert ring_words == want, (got, want)


@pytest.mark.parametrize("bpp", [1, 2])
def test_text_matches_overlay_model(lib, bpp):
    dev = HostDevice().attach(lib)
    r = ring_on(lib, dev)
    font = ov.font_image(bpp)
    dev.mem[ov.OVL_FONT_OFF:ov.OVL_FONT_OFF + len(font)] = font
    text = "CRAC libcrac\nfence 0x2A ~{}|"
    n = lib.crac_text(ctypes.byref(r), U32(RAMA + ov.OVL_FONT_OFF), U32(RAMA + ov.OVL_BUF_OFF), 3, 2,
                      text.encode(), bpp)
    lib.crac_finish(ctypes.byref(r))
    assert n == len(text) - 1
    copies = []
    regs = {}
    for a, v in dev.ring_log:
        regs[a] = v
        if a == CSR["COPY_CTRL"] and v & 1:
            copies.append((regs[CSR["COPY_SRC"]], regs[CSR["COPY_DST"]], regs[CSR["COPY_LEN"]]))
    assert copies == ov.text_copy_ops(RAMA + ov.OVL_FONT_OFF, RAMA + ov.OVL_BUF_OFF, 3, 2, text, bpp)
    want = ov.draw_text(ov.new_buffer(), 3, 2, text, bpp=bpp)
    got = dev.mem[ov.OVL_BUF_OFF:ov.OVL_BUF_OFF + ov.OVL_BUF_BYTES]
    assert got == want


def test_text_rejects_column_overflow(lib):
    dev = HostDevice().attach(lib)
    r = ring_on(lib, dev)
    assert lib.crac_text(ctypes.byref(r), U32(RAMA + ov.OVL_FONT_OFF), U32(RAMA + ov.OVL_BUF_OFF), 38, 0,
                         b"abc", 2) == -1


def test_overlay_enable_words(lib):
    dev = HostDevice().attach(lib)
    r = ring_on(lib, dev)
    o = Ovl(RAMA + ov.OVL_BUF_OFF, 16, 32, 2, 0x1234)
    lib.crac_ovl_enable(ctypes.byref(r), ctypes.byref(o))
    lib.crac_finish(ctypes.byref(r))
    cfg = ov.OverlayCfg(enable=True, key=2, cmap=ov.map_unpack(0x1234), base=RAMA + ov.OVL_BUF_OFF, y0=16, h=32)
    want = cfg.csr_words()
    got = {a: v for a, v in dev.ring_log if a in want}
    assert got == want


# ------------------------------------------------------------------ demo firmware on the host model
def test_rt_scene_firmware_host_model(lib):
    c = demo_cfg()
    dev = HostDevice().attach(lib)
    scene = rf.demo_scene()
    rf.load_scene(dev.mem, scene)
    font = ov.font_image(2)
    dev.mem[ov.OVL_FONT_OFF:ov.OVL_FONT_OFF + len(font)] = font
    assert lib.rt_scene_main() == 0
    assert dev.fw[2] == 0x600DF00D, f"sentinel {dev.fw.get(2, 0):#x}"
    nspans = -(-c["H"] // c["SPAN_ROWS"])
    assert dev.fw[3] == nspans + 1 and not dev.cp_err
    ref = rf.render_rt_frame(scene, c["X0"], c["Y0"], c["W"], c["H"])
    assert bytes(dev.mem[:rf.FB_BYTES]) == ref["fb"]
    want = ov.draw_text(ov.new_buffer(), c["CAPTION_COL"], c["CAPTION_ROW"], c["CAPTION"])
    assert dev.mem[ov.OVL_BUF_OFF:ov.OVL_BUF_OFF + ov.OVL_BUF_BYTES] == want
    assert dev.fw[1] == dev.regs[CSR["OVL_CTRL"]] == ov.OverlayCfg(enable=True).ctrl_word()


# ------------------------------------------------------------------ committed firmware image
RISCV_GCC = Path("/opt/riscv/bin/riscv32-unknown-elf-gcc")


@pytest.mark.skipif(not RISCV_GCC.exists(), reason="RISC-V toolchain not installed")
def test_rt_scene_hex_up_to_date(tmp_path):
    """The committed sw/demos/rt_scene.hex is what the current sources compile to."""
    demos = REPO / "sw/demos"
    subprocess.run(["make", "-s", "-B", "-C", str(demos), f"O={tmp_path}"], check=True, capture_output=True)
    assert (tmp_path / "rt_scene.hex").read_text() == (demos / "rt_scene.hex").read_text(), \
        "sw/demos/rt_scene.hex is stale: run make -C sw/demos"
