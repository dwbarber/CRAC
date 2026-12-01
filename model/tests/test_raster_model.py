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
