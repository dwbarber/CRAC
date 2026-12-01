import numpy as np
import pytest
from cracmodel import fixed, record, arbiter, frame

def test_fixed_s11_4_range_and_rounding():
    assert fixed.s11_4(0.5) == 8
    assert fixed.s11_4(-1 / 16) == 0xFFFF
    assert fixed.s11_4(5000) == 0x7FFF and fixed.s11_4(-5000) == 0x8000      # saturate
    assert fixed.from_fixed(fixed.s11_4(-123.25), 4, 16, True) == -123.25

def test_record_roundtrip():
    vs = [record.Vertex(fixed.s11_4(x), fixed.s11_4(y), fixed.u0_16(z), fixed.u0_8(i))
          for x, y, z, i in [(10.5, 20.25, 0.5, 0.25), (-3, 300, 0.1, 1.0), (319.9375, -1024, 0, 0)]]
    h = record.Header(pal_base=4, ramp_log2=1, gouraud=True, dither=True, tri_id=77)
    w = record.tri_words(h, vs) + [record.end_frame_word()]
    assert len(w) == 8
    (h2, v2), (ef, none) = record.parse(w)
    assert h2 == h and v2 == vs and ef.op == record.OP_END_FRAME and none is None
    assert len(record.to_bytes(w)) == 32

def test_record_uv_words():
    vs = [record.Vertex(0, 0, 0, 0, u=0x1234, v=0xABCD)] * 3
    w = record.tri_words(record.Header(has_uv=True), vs)
    assert len(w) == 10 and w[7] == 0xABCD1234
    assert record.parse(w)[0][1] == vs

def test_header_field_range_checked():
    with pytest.raises(ValueError):
        record.Header(pal_base=16).word()

# Regression against the arbiter/render reference parameters.
@pytest.mark.parametrize("cfg,min_level,under,so,gpu", [
    ((25, 16, 48, 32), 23, 0, 0.549, 0.434),
    ((50, 32, 40, 64), 12, 0, 0.229, 0.763),
])
def test_arbiter_model_matches_docs(cfg, min_level, under, so, gpu):
    r = arbiter.sim(*cfg, frames=1)
    assert r["min_level"] == min_level and r["underruns"] == under
    assert abs(r["so_share"] - so) < 0.001 and abs(r["gpu_share"] - gpu) < 0.001
    assert r["max_cs_us"] < 3.2

def test_arbiter_64B_cap_at_25MHz_underruns():
    assert arbiter.sim(25, 16, 48, 64, frames=1)["underruns"] > 0

def test_render_model_fps_in_doc_range():
    fps25 = arbiter.gpu_clk_per_s[25] / arbiter.frame(500, 76800, 32)
    fps50 = arbiter.gpu_clk_per_s[50] / arbiter.frame(500, 76800, 64)
    assert 0.85 * 8 <= fps25 <= 9.5 and 0.85 * 27 <= fps50 <= 33

def test_pack_fb_stride_and_nibbles(tmp_path):
    idx = np.zeros((240, 320), np.uint8)
    idx[1, 0], idx[1, 1], idx[239, 319] = 3, 12, 15
    fb = frame.pack_fb(idx)
    assert len(fb) == 0xF000 and fb[256] == 0xC3 and fb[239 * 256 + 159] == 0xF0
    p = tmp_path / "a.png"
    frame.save_index_png(idx, str(p))
    assert (frame.load_index_png(str(p)) == idx).all()

def test_preview_levels_match_basys3_dac():
    assert frame.rgb222_to_rgb888(0b111111) == (204, 204, 204)

# ------------------------------------------------------------------ display model
from cracmodel import display

def test_vga_from_index_doubles_both_axes():
    idx = display.test_fb()
    v = display.vga_from_index(idx)
    assert v.shape == (480, 640)
    assert (v[0::2] == v[1::2]).all() and (v[:, 0::2] == v[:, 1::2]).all()
    assert v[200 * 2, 7 * 2] == display.DEFAULT_PALETTE[idx[200, 7]]

def test_test_fb_regions():
    idx = display.test_fb()
    assert idx.max() == 15 and idx[0, 5] == 3 and idx[50, 319] == 3
    assert idx[121, 1] != idx[121, 2]            # checkerboard alternates every pixel

def test_hw_test_pattern_bars():
    v = display.hw_test_pattern()
    assert v[0, 0] == display.DEFAULT_PALETTE[0] and v[0, 639] == display.DEFAULT_PALETTE[9]
