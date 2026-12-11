"""Raster golden-model edge cases (the RTL is checked against this model bit-exactly)."""
import numpy as np
import pytest
from cracmodel import raster, record, fixed

def V(x, y, z=0.5, i=0.0):
    return record.Vertex(fixed.s11_4(x), fixed.s11_4(y), fixed.u0_16(z), fixed.u0_8(i))

def mask(h, vs):
    col = np.zeros((240, 320), np.uint8); z = np.full((240, 320), 255, np.uint8)
    raster.draw(h, vs, col, z)
    return col > 0

H1 = record.Header(pal_base=1, z_test=False)

@pytest.mark.parametrize("ox,oy", [(10, 10), (10.5, 20.25), (33.1, 7.9), (-5.3, -2.7)])
def test_shared_edge_square_no_gaps_no_double(ox, oy):
    a, b, c, d = V(ox, oy), V(ox + 40, oy), V(ox + 40, oy + 30), V(ox, oy + 30)
    m1, m2 = mask(H1, [a, b, c]), mask(H1, [a, c, d])
    assert not (m1 & m2).any(), "pixel drawn twice on the shared diagonal"
    xs, ys = np.arange(320)[None, :] * 16 + 8, np.arange(240)[:, None] * 16 + 8
    X0, Y0 = fixed.s11_4(ox) if ox >= 0 else fixed.s11_4(ox) - 65536, fixed.s11_4(oy) if oy >= 0 else fixed.s11_4(oy) - 65536
    # top-left rule for an axis-aligned square: left/top edges in, right/bottom out
    want = (xs >= X0) & (xs < X0 + 640) & (ys >= Y0) & (ys < Y0 + 480)
    assert ((m1 | m2) == want).all(), "gap or overreach"

def test_back_face_cull_and_swap():
    ccw = [V(10, 10), V(10, 40), V(40, 10)]                     # area2 < 0
    assert not mask(record.Header(pal_base=1, z_test=False, cull_back=True), ccw).any()
    assert mask(record.Header(pal_base=1, z_test=False, cull_back=False), ccw).sum() > 0

def test_z_tie_first_wins_and_nearer_wins():
    col = np.zeros((240, 320), np.uint8); z = np.full((240, 320), 255, np.uint8)
    t = [V(10, 10, 0.5), V(60, 10, 0.5), V(10, 60, 0.5)]
    raster.draw(record.Header(pal_base=1), t, col, z)
    raster.draw(record.Header(pal_base=2), t, col, z)          # same Z: strict less -> loses
    assert (col[15, 15] == 1)
    raster.draw(record.Header(pal_base=3), [V(10, 10, 0.4), V(60, 10, 0.4), V(10, 60, 0.4)], col, z)
    assert col[15, 15] == 3

def test_sliver_and_offscreen():
    assert mask(H1, [V(10, 10), V(300, 11), V(10, 10.0625)]).sum() <= 300
    assert not mask(H1, [V(-500, -500), V(-400, -500), V(-500, -400)]).any()
    big = mask(H1, [V(-900, -900), V(1000, -900), V(-900, 1000)])   # guard band: covers the screen corner
    assert big[0, 0] and big[50, 10] and not big[200, 10]     # hypotenuse is x + y = 100

def test_flat_vs_gouraud_intensity():
    t = [V(10, 10, 0.5, 0.0), V(200, 10, 0.5, 0.99), V(10, 200, 0.5, 0.99)]
    col = np.zeros((240, 320), np.uint8); z = np.full((240, 320), 255, np.uint8)
    raster.draw(record.Header(pal_base=0, ramp_log2=3, gouraud=True), t, col, z)
    assert col[12, 12] < col[12, 150]                           # brighter toward v1
    col[:] = 0; z[:] = 255
    raster.draw(record.Header(pal_base=0, ramp_log2=3, gouraud=False), t, col, z)
    assert col[12, 12] == col[12, 150] == 0                     # flat uses I of v0


def test_screendoor_off_identity():
    from cracmodel import bake
    for mesh, g in [(bake.cube(), False), (bake.torus(nu=8, nv=6), True)]:
        frames = raster.split_frames(bake.bake(mesh, 2, g, pal_base=4, ramp_log2=1, dither=g))
        r0 = raster.Renderer()
        r1 = raster.Renderer(screendoor=0)
        r2 = raster.Renderer(screendoor=(1 << 20) | (4 << 16))  # mask=0 with pal/match set -> still off
        for f in frames:
            img0, _ = r0.frame(f)
            img1, _ = r1.frame(f)
            img2, _ = r2.frame(f)
            np.testing.assert_array_equal(img0, img1)
            np.testing.assert_array_equal(img0, img2)
            np.testing.assert_array_equal(r0.z, r1.z)
            np.testing.assert_array_equal(r0.z, r2.z)


def test_screendoor_index():
    tri = [V(0, 0, 0.5, 0.0), V(640, 0, 0.5, 0.0), V(0, 480, 0.5, 0.0)]
    h = record.Header(pal_base=7, z_test=False, z_write=False)
    xs = np.arange(320)[None, :]
    ys = np.arange(240)[:, None]
    bit_idx = ((ys & 3) << 2) | (xs & 3)
    for b in range(16):
        col = np.zeros((240, 320), np.uint8)
        z = np.full((240, 320), 255, np.uint8)
        raster.draw(h, tri, col, z, screendoor=(1 << b))
        want = np.where(bit_idx == b, 0, 7)
        np.testing.assert_array_equal(col, want)


def test_screendoor_pal_match():
    t1 = [V(10, 10, 0.5), V(60, 10, 0.5), V(10, 60, 0.5)]
    t2 = [V(80, 10, 0.5), V(130, 10, 0.5), V(80, 60, 0.5)]
    csr = (1 << 20) | (5 << 16) | 0x5A5A
    col = np.zeros((240, 320), np.uint8)
    z = np.full((240, 320), 255, np.uint8)
    raster.draw(record.Header(pal_base=5, z_test=False), t1, col, z, screendoor=csr)
    raster.draw(record.Header(pal_base=9, z_test=False), t2, col, z, screendoor=csr)
    # t1 (pal 5) is patterned, t2 (pal 9) is solid
    col_ref = np.zeros((240, 320), np.uint8)
    z_ref = np.full((240, 320), 255, np.uint8)
    raster.draw(record.Header(pal_base=9, z_test=False), t2, col_ref, z_ref, screendoor=0)
    np.testing.assert_array_equal(col[:, 80:135], col_ref[:, 80:135])
    assert (col[12:30, 12:30] == 0).any() and (col[12:30, 12:30] == 5).any()


def test_screendoor_z_untouched():
    tri = [V(10, 10, 0.25), V(70, 10, 0.25), V(10, 70, 0.25)]
    col_init = np.full((240, 320), 3, np.uint8)
    z_init = np.full((240, 320), 0xA0, np.uint8)
    col, z = col_init.copy(), z_init.copy()
    csr = 0x5A5A
    raster.draw(record.Header(pal_base=6, z_test=True, z_write=True), tri, col, z, screendoor=csr)
    xs = np.arange(320)[None, :]
    ys = np.arange(240)[:, None]
    skipped = ((csr >> (((ys & 3) << 2) | (xs & 3))) & 1) == 1
    np.testing.assert_array_equal(col[skipped], col_init[skipped])
    np.testing.assert_array_equal(z[skipped], z_init[skipped])
    assert (col[~skipped] == 6).any() and (z[~skipped] < 0xA0).any()


def test_screendoor_tex_count():
    vs = [
        record.Vertex(fixed.s11_4(10), fixed.s11_4(10), fixed.u0_16(0.5), 0, 0, 0),
        record.Vertex(fixed.s11_4(74), fixed.s11_4(10), fixed.u0_16(0.5), 0, 0x4000, 0),
        record.Vertex(fixed.s11_4(10), fixed.s11_4(74), fixed.u0_16(0.5), 0, 0, 0x4000),
    ]
    h = record.Header(pal_base=2, has_uv=True, shader=True, z_test=True, z_write=True)
    tex_mem = bytes([0x5A] * 32768)
    prog = bytes([0x00])  # 1-byte NOP shader (still fetches texel for every passed pixel)
    st_off, st_on = {}, {}
    col0 = np.zeros((240, 320), np.uint8); z0 = np.full((240, 320), 255, np.uint8)
    raster.draw(h, vs, col0, z0, sh=(prog, 1, 0), uv_en=True, tex_mem=tex_mem, tex_stats=st_off, screendoor=0)
    col1 = np.zeros((240, 320), np.uint8); z1 = np.full((240, 320), 255, np.uint8)
    raster.draw(h, vs, col1, z1, sh=(prog, 1, 0), uv_en=True, tex_mem=tex_mem, tex_stats=st_on, screendoor=0x5A5A)
    assert st_off["tex_pixels"] > 0
    assert st_on["tex_pixels"] < st_off["tex_pixels"]
    assert st_on["tex_pixels"] == int((col1 == 2).sum())


def test_screendoor_full_mask():
    tri = [V(10, 10, 0.2), V(80, 10, 0.2), V(10, 80, 0.2)]
    col0 = np.full((240, 320), 4, np.uint8)
    z0 = np.full((240, 320), 0x80, np.uint8)
    col, z = col0.copy(), z0.copy()
    h = record.Header(pal_base=9, z_test=True, z_write=True)
    raster.draw(h, tri, col, z, screendoor=0xFFFF)
    np.testing.assert_array_equal(col, col0)
    np.testing.assert_array_equal(z, z0)
    assert raster.span_requests(h, tri, z0.copy(), screendoor=0xFFFF) == []


def test_tex_tiled_4x4_bit_exact_with_linear():
    linear = bytes((i * 53 + 17) & 0xFF for i in range(32768))
    tiled = raster.tile_texture_4bpp(linear)
    vs = [
        record.Vertex(fixed.s11_4(40), fixed.s11_4(20), fixed.u0_16(0.5), 0, 0, 0),
        record.Vertex(fixed.s11_4(150), fixed.s11_4(60), fixed.u0_16(0.5), 0, 0x8000, 0),
        record.Vertex(fixed.s11_4(20), fixed.s11_4(140), fixed.u0_16(0.5), 0, 0, 0x8000),
    ]
    h = record.Header(pal_base=0, has_uv=True, shader=True, z_test=True, z_write=True)
    prog = bytes([0xC4, 0xC0])  # output texel
    st_lin, st_til = {}, {}
    img_lin, _ = raster.Renderer(prog=prog, plen=2, uv_en=True, tex_mem=linear, tex_stats=st_lin).frame([(h, vs)])
    img_til, _ = raster.Renderer(prog=prog, plen=2, uv_en=True, tex_mem=tiled, tex_stats=st_til, tex_tiled=True).frame([(h, vs)])
    np.testing.assert_array_equal(img_til, img_lin)
    # 8B burst = 64 clk vs 1B uncached = 36 clk: verify >1.5x fewer PSRAM clocks on rotated tri
    assert st_til["tex_misses"] * 64 * 1.5 < st_lin["tex_misses"] * 36

