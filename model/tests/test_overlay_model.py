"""Golden-model tests for the overlay plane (addon/17)."""
import numpy as np
import pytest

from cracmodel import copy_engine, display, font8x8, overlay as ov, rt_frame
from cracmodel.csr import CSR


def _rand_values(bpp, seed=1):
    return np.random.default_rng(seed).integers(0, 1 << bpp, 320).astype(np.uint8)


def _text_buffer(bpp=2):
    buf = ov.new_buffer()
    ov.draw_text(buf, 1, 1, "CRAC HUD 0123", bpp)
    ov.draw_text(buf, 0, 29, "fps:60 ~{|}", bpp, color=3)
    return buf


# 1
@pytest.mark.parametrize("bpp", [1, 2])
def test_pack_unpack_roundtrip(bpp):
    v = _rand_values(bpp)
    row = ov.pack_row(v, bpp)
    assert len(row) == 40 * bpp
    assert np.array_equal(ov.unpack_row(row, bpp), v)
    # pixel 0 in the low bits
    one = np.zeros(320, np.uint8)
    one[0] = 1
    assert ov.pack_row(one, bpp)[0] == 1
    one[:] = 0
    one[5] = 1
    assert ov.pack_row(one, bpp)[5 >> (3 if bpp == 1 else 2)] == (1 << (5 & 7) if bpp == 1 else 1 << 2)


def _glyph_vals(font2, code):
    g = font2[16 * code: 16 * code + 16]
    return np.array([ov.unpack_row(bytes(g[2 * r: 2 * r + 2]) + bytes(78), 2)[:8] for r in range(8)])


# 2
def test_font_2bpp_shadow():
    assert len(font8x8.FONT) == 95 * 8 and len(font8x8.FONT128) == 1024
    assert font8x8.FONT[:8] == bytes(8)                 # space
    assert any(font8x8.glyph("A"))
    f2 = ov.font_2bpp(font8x8.FONT128, fg=1, shadow=2)
    assert len(f2) == 2048
    for code in range(0x20, 0x7F):
        bits = np.array([[(font8x8.FONT128[8 * code + r] >> c) & 1 for c in range(8)] for r in range(8)], bool)
        vals = _glyph_vals(f2, code)
        assert np.array_equal(vals == 1, bits)
        exp_sh = np.zeros((8, 8), bool)
        exp_sh[1:, 1:] = bits[:-1, :-1]
        exp_sh &= ~bits
        assert np.array_equal(vals == 2, exp_sh), chr(code)
        assert not (vals == 3).any()
    nosh = ov.font_2bpp(font8x8.FONT128, fg=3, shadow=None)
    assert set(np.unique(_glyph_vals(nosh, ord("W")))) <= {0, 3}


# 3
@pytest.mark.parametrize("bpp", [1, 2])
def test_draw_text_addresses(bpp):
    buf = ov.new_buffer()
    ov.draw_text(buf, 7, 3, "Hi", bpp)
    fimg = ov.font_image(bpp)
    nz = set()
    for i, ch in enumerate("Hi"):
        for r in range(8):
            dst = (8 * 3 + r) * 128 + (7 + i) * bpp
            src = ord(ch) * 8 * bpp + r * bpp
            assert buf[dst: dst + bpp] == fimg[src: src + bpp]
            nz.update(range(dst, dst + bpp))
    assert all(b == 0 for a, b in enumerate(buf) if a not in nz)
    if bpp == 1:
        assert buf[(8 * 3 + 0) * 128 + 7] == font8x8.glyph("H")[0]


# 4
@pytest.mark.parametrize("bpp", [1, 2])
def test_copy_ops_match_draw_text(bpp):
    text = "LLM> hello, world!\nline 2 [ok]"
    mem = bytearray(rt_frame.MEM_BYTES)                 # RAMA-offset memory image
    fimg = ov.font_image(bpp)
    mem[ov.OVL_FONT_OFF: ov.OVL_FONT_OFF + len(fimg)] = fimg
    ops = ov.text_copy_ops(ov.OVL_FONT_OFF, ov.OVL_BUF_OFF, 2, 5, text, bpp)
    assert len(ops) == 8 * (len(text) - 1) and all(n == bpp for _, _, n in ops)
    for src, dst, n in ops:
        copy_engine.copy_bytes(mem, src, dst, n)
    ref = ov.draw_text(ov.new_buffer(), 2, 5, text, bpp)
    assert bytes(mem[ov.OVL_BUF_OFF: ov.OVL_BUF_OFF + ov.OVL_BUF_BYTES]) == bytes(ref)
    # same picture through the 25-bit address view
    cfg = ov.OverlayCfg(enable=True, bpp=bpp)
    a = ov.decode(ref, cfg)
    b = ov.decode(mem, cfg, mem_base=ov.MEM_RAMA_BASE)
    assert np.array_equal(a[0], b[0]) and np.array_equal(a[1], b[1])


# 5
def test_key_and_map():
    fb = display.test_fb()
    buf = ov.new_buffer()
    row = np.tile(np.array([0, 1, 2, 3], np.uint8), 80)
    for r in range(240):
        buf[r * 128: r * 128 + 80] = ov.pack_row(row, 2)
    cfg = ov.OverlayCfg(enable=True, key=2, cmap=(9, 3, 5, 7))
    out = ov.mix_frame(fb, buf, cfg)
    exp = np.where(row == 2, fb, np.array([9, 3, 5, 7], np.uint8)[row])
    assert np.array_equal(out, exp)
    # default map/key: 0 transparent, 1 -> 3, 2 -> 0, 3 -> 7
    out = ov.mix_frame(fb, buf, ov.OverlayCfg(enable=True))
    assert np.array_equal(out, np.where(row == 0, fb, np.array([0, 3, 0, 7], np.uint8)[row]))
    # 1 bpp: only key[0] and map[0..1] matter
    b1 = ov.new_buffer()
    r1 = np.tile(np.array([0, 1], np.uint8), 160)
    for r in range(240):
        b1[r * 128: r * 128 + 40] = ov.pack_row(r1, 1)
    out = ov.mix_frame(fb, b1, ov.OverlayCfg(enable=True, bpp=1, key=3, cmap=(12, 13, 14, 15)))
    assert np.array_equal(out, np.where(r1 == 1, fb, 12))   # key[0]=1 -> value 1 transparent
    # miss -> transparent (4 pixels at 2 bpp), CSR/csr.py names and reset words
    out = ov.mix_frame(fb, buf, cfg, misses=[(10, 3)])
    assert np.array_equal(out[10, 12:16], fb[10, 12:16])
    assert CSR["OVL_CTRL"] == 0x3A4 and CSR["OVL_STATUS"] == 0x3B0
    d = ov.OverlayCfg().csr_words()
    assert d == {0x3A4: 0x0007_0300 & ~1, 0x3A8: 0x10C_0000, 0x3AC: 240 << 8}
    assert ov.OverlayCfg.from_csr(*[cfg.csr_words()[a] for a in (0x3A4, 0x3A8, 0x3AC)]) == cfg


# 6
def test_window_clamp():
    assert ov.n_rows_of(0, 0) == 0
    assert ov.n_rows_of(240, 10) == 0 and ov.n_rows_of(255, 255) == 0
    assert ov.n_rows_of(200, 100) == 40 and ov.n_rows_of(176, 64) == 64
    fb = display.test_fb()
    buf = bytearray([0x55]) * (240 * 128)       # all value 1 (opaque)
    assert np.array_equal(ov.mix_frame(fb, buf, ov.OverlayCfg(enable=True, h=0)), fb)
    assert np.array_equal(ov.mix_frame(fb, buf, ov.OverlayCfg(enable=True, y0=240)), fb)
    out = ov.mix_frame(fb, buf, ov.OverlayCfg(enable=True, y0=200, h=100))
    assert np.array_equal(out[:200], fb[:200]) and (out[200:] == 3).all()
    assert ov.buffer_bytes(ov.OverlayCfg(enable=True, y0=200, h=100)) == 40 * 128
    # overlay row 0 covers source row y0
    b2 = ov.new_buffer()
    b2[0:80] = bytes([0xFF]) * 80
    out = ov.mix_frame(fb, b2, ov.OverlayCfg(enable=True, y0=17, h=3))
    assert (out[17] == 7).all() and np.array_equal(np.delete(out, 17, 0), np.delete(fb, 17, 0))
    # CSR block: vsync latching, masks, STATUS
    regs = ov.OverlayRegs()
    assert regs.read(0x3A4) == 0x0007_0300 and regs.read(0x3AC) == 0xF000
    regs.write(0x3A8, 0x1FF_FFFF)
    assert regs.read(0x3A8) == 0x1FF_FF80
    regs.write(0x3A4, 0xFFFF_FFFF)
    assert regs.read(0x3A4) == 0x000F_FFF7
    assert regs.shadow.enable is False                  # not yet latched
    regs.write(0x3AC, (100 << 8) | 200)
    sh = regs.vsync(scan_en=True)
    assert sh.enable and sh.n_rows() == 40 and regs.read(0x3B0) == (1 << 16) | (1 << 17)
    regs.write(0x3A4, 0)                                 # mid-frame write: shadow unchanged
    assert regs.shadow.enable
    regs.miss(0x1_0005)
    assert regs.read(0x3B0) & 0xFFFF == 0xFFFF          # saturating
    regs.write(0x3B0, 0)
    assert regs.read(0x3B0) & 0xFFFF == 0
    assert not regs.vsync().enable
    regs.write(0x3A4, 1)
    assert not regs.vsync(scan_en=False).enable
    off = ov.OverlayRegs(overlay_en=False)
    off.write(0x3A4, 1)
    assert all(off.read(a) == 0 for a in ov.CSR_ADDRS)


# 7
def test_soft_h_scanline_rules():
    pal = display.PALETTES_444["sunset_444"]
    fb = display.test_fb()
    buf = _text_buffer()
    cfg = ov.OverlayCfg(enable=True)
    out = ov.vga_with_overlay(fb, buf, cfg, pal=pal, rgb_bits=12, scanlines=True, soft_h=True)
    vals, opq = ov.decode(buf, cfg)
    lut = np.array(pal, np.uint16)
    base = display.vga_from_index(fb, pal=pal, rgb_bits=12, scanlines=True, soft_h=True)
    assert opq.any() and (~opq).any()
    ys, xs = np.nonzero(opq)
    for y, x in list(zip(ys, xs))[::37]:
        c = int(lut[cfg.cmap[vals[y, x]]])
        assert out[2 * y, 2 * x] == c and out[2 * y, 2 * x + 1] == c     # no blend
        dim = ((((c >> 8) & 15) * 5 >> 3) << 8) | ((((c >> 4) & 15) * 5 >> 3) << 4) | ((c & 15) * 5 >> 3)
        assert out[2 * y + 1, 2 * x] == dim and out[2 * y + 1, 2 * x + 1] == dim
    # framebuffer pixels (incl. those left of an overlay pixel) blend with the fb neighbour
    m = np.repeat(np.repeat(~opq, 2, 0), 2, 1)
    assert np.array_equal(out[m], base[m])
    # RGB222 scanlines: odd lines black; no soft-H at 6 bits
    o6 = ov.vga_with_overlay(fb, buf, cfg, scanlines=True)
    assert (o6[1::2] == 0).all()
    assert np.array_equal(o6[0::2], ov.vga_with_overlay(fb, buf, cfg)[0::2])
    # without soft-H, mixing before the palette == palette of the mixed index frame
    assert np.array_equal(ov.vga_with_overlay(fb, buf, cfg), display.vga_from_index(ov.mix_frame(fb, buf, cfg)))
    # test pattern suppresses mixing
    assert np.array_equal(ov.vga_with_overlay(fb, buf, cfg, test_pattern=True), display.hw_test_pattern())
    # replay vs refetch misses: replay covers both VGA lines, refetch only one
    o_r = ov.vga_with_overlay(fb, buf, cfg, misses=[(16, 0)])
    assert np.array_equal(o_r[16:18, 0:8], display.vga_from_index(fb)[16:18, 0:8])
    c1 = ov.OverlayCfg(enable=True, bpp=1)
    b1 = bytearray([0xFF]) * (240 * 128)
    o_f = ov.vga_with_overlay(fb, b1, c1, misses=[(17, 0)])
    assert (o_f[16, 0:16] == display.DEFAULT_PALETTE[3]).all()
    assert np.array_equal(o_f[17, 0:16], display.vga_from_index(fb)[17, 0:16])
    with pytest.raises(ValueError):
        ov.vga_with_overlay(fb, buf, cfg, misses=[(17, 0)])
    with pytest.raises(ValueError):
        ov.OverlayCfg(bpp=2, replay=False)


# 8
@pytest.mark.parametrize("rgb_bits,scan,soft", [(6, False, False), (6, True, False),
                                                (12, False, True), (12, True, True)])
def test_overlay_off_identity(rgb_bits, scan, soft):
    pal = display.DEFAULT_PALETTE if rgb_bits == 6 else display.PALETTES_444["ocean_444"]
    fb = display.test_fb()
    buf = _text_buffer()
    ref = display.vga_from_index(fb, pal=pal, rgb_bits=rgb_bits, scanlines=scan, soft_h=soft)
    for cfg in (ov.OverlayCfg(enable=False), ov.OverlayCfg(enable=True, h=0),
                ov.OverlayCfg(enable=True, y0=250)):
        out = ov.vga_with_overlay(fb, buf, cfg, pal=pal, rgb_bits=rgb_bits, scanlines=scan, soft_h=soft)
        assert out.dtype == ref.dtype and np.array_equal(out, ref)
        assert ov.fetch_bytes_per_frame(cfg) == 0
    # all-transparent but enabled overlay through the mixer path is also identical
    out = ov.vga_with_overlay(fb, ov.new_buffer(), ov.OverlayCfg(enable=True), pal=pal,
                              rgb_bits=rgb_bits, scanlines=scan, soft_h=soft)
    assert np.array_equal(out, ref)


# 9
def test_bandwidth_table():
    assert ov.burst_clk(16) == 96 and ov.burst_clk(32) == 160
    assert ov.FRAME_CLK == 834_750
    t = {k: ov.bandwidth_row(*k) for k in [(4, True), (2, False), (2, True), (1, False), (1, True)]}
    assert (t[(4, True)]["bytes"], t[(4, True)]["clk"]) == (160, 960)
    assert (t[(2, False)]["bytes"], t[(2, False)]["clk"]) == (160, 960)
    assert (t[(2, True)]["bytes"], t[(2, True)]["clk"]) == (80, 480)
    assert (t[(1, False)]["bytes"], t[(1, False)]["clk"]) == (80, 512)
    assert (t[(1, True)]["bytes"], t[(1, True)]["clk"]) == (40, 256)
    assert round(t[(4, True)]["share"], 3) == 0.276
    assert round(t[(2, True)]["share"], 3) == 0.138
    assert round(t[(1, False)]["share"], 3) == 0.147
    assert round(t[(1, True)]["share"], 3) == 0.074
    assert round(ov.band_share(2, True, 64), 3) == 0.037
    assert ov.fetch_bytes_per_frame(ov.OverlayCfg(enable=True)) == 240 * 80
    assert ov.fetch_bytes_per_frame(ov.OverlayCfg(enable=True, bpp=1)) == 240 * 80
    # main scanout: 10 x 16 B bursts per active line = 960 clk of 1590
    assert round(10 * ov.burst_clk(16) / ov.LINE_CLK, 3) == 0.604


def test_regions_and_placement():
    a0, a1 = ov.regions()["OVL_BUF"]
    f0, f1 = ov.regions()["OVL_FONT"]
    assert a1 <= f0 and f1 <= rt_frame.MEM_BYTES
    for s, e in rt_frame.regions().values():
        for s2, e2 in ov.regions().values():
            assert e <= s2 or e2 <= s
    assert ov.OVL_BASE_DEFAULT == 0x10C_0000 and ov.OVL_FONT_DEFAULT == 0x10C_8000
    ov.check_placement(ov.OverlayCfg(enable=True), bus2_en=True)
    with pytest.raises(ValueError):
        ov.check_placement(ov.OverlayCfg(enable=True, base=0x180_0000), bus2_en=True)
    ov.check_placement(ov.OverlayCfg(enable=True, base=0x180_0000), bus2_en=False)
    # 25-bit wrap of the row address
    assert ov.OverlayCfg(base=0x1FF_FF80).row_addr(1) == 0


def test_hud_demo_golden():
    """Pins the shared golden buffer (font + text layout) the RTL benches preload."""
    import hashlib
    h = {b: hashlib.sha256(bytes(ov.hud_demo(b))).hexdigest()[:16] for b in (1, 2)}
    assert h == {1: "fb442ee7346ae9b5", 2: "991e399af6fe6d86"}
    assert hashlib.sha256(font8x8.FONT).hexdigest()[:16] == "6351127423d5268a"
    out = ov.mix_frame(display.test_fb(), ov.hud_demo(2), ov.OverlayCfg(enable=True))
    assert (out != display.test_fb()).sum() > 0
