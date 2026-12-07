"""tools/crac_mip.py: level filters, packing compatible with cracmodel.image.pack_texture_4bpp, CLI."""
import sys
import numpy as np
import pytest
from common.run import REPO
sys.path.insert(0, str(REPO / "tools"))
import crac_mip                                            # noqa: E402
from cracmodel import image, display                       # noqa: E402

def rand_tex(seed=0, size=256):
    return np.random.default_rng(seed).integers(0, 16, (size, size)).astype(np.uint8)

def test_level0_packing_matches_image_tool():
    t = rand_tex()
    assert crac_mip.pack_level(t) == image.pack_texture_4bpp(t)
    assert np.array_equal(crac_mip.unpack_level(image.pack_texture_4bpp(t), 256), t)

def test_chain_shapes_and_size():
    lv = crac_mip.chain(rand_tex(1))
    assert [l.shape[0] for l in lv] == [256 >> k for k in range(9)]
    total = sum(len(crac_mip.pack_level(l)) for l in lv)
    assert total == 32768 + 8192 + 2048 + 512 + 128 + 32 + 8 + 2 + 1      # ~ +33 %
    for k, l in enumerate(lv):
        assert np.array_equal(crac_mip.unpack_level(crac_mip.pack_level(l), l.shape[0]), l), k

@pytest.mark.parametrize("mode", ["rgb", "ramp"])
def test_uniform_blocks_are_kept(mode):
    small = rand_tex(2, 64)
    big = np.kron(small, np.ones((2, 2), np.uint8))
    assert np.array_equal(crac_mip.downsample(big, mode=mode), small)

def test_rgb_mode_nearest_of_mean():
    pal = crac_mip.palette_rgb()
    rng = np.random.default_rng(3)
    t = rand_tex(3, 32)
    out = crac_mip.downsample(t)
    for _ in range(100):
        y, x = rng.integers(0, 16, 2)
        mean = pal[t[2 * y:2 * y + 2, 2 * x:2 * x + 2].ravel()].mean(0)
        d = ((pal - mean) ** 2).sum(1)
        assert out[y, x] == int(np.argmin(d))
    # black + white on the grey ramp -> a mid grey
    blk = np.array([[0, 3], [3, 0]], np.uint8)
    assert crac_mip.downsample(blk)[0, 0] in (1, 2)

def test_ramp_mode():
    d = lambda b: int(crac_mip.downsample(np.array(b, np.uint8), mode="ramp")[0, 0])
    assert d([[4, 5], [6, 7]]) == 4 | 2          # red ramp, mean level 1.5 rounds up to 2
    assert d([[8, 8], [8, 9]]) == 8              # mean 0.25 -> 0
    assert d([[12, 13], [1, 15]]) == 12 | 1      # blue majority (3 of 4); levels 0,1,3 -> 1.33 -> 1
    assert d([[9, 5], [4, 10]]) == 8 | 2         # green/red tie, green first in raster order; mean 1.5 -> 2
    assert d([[5, 9], [4, 10]]) == 4 | 1         # red first; mean 0.5 -> 1

def test_cli(tmp_path, capsys):
    from PIL import Image
    t = rand_tex(4)
    (tmp_path / "t.bin").write_bytes(crac_mip.pack_level(t))
    rgb = crac_mip.palette_rgb()[t].astype(np.uint8)
    Image.fromarray(rgb).save(tmp_path / "t.png")
    assert crac_mip.main([str(tmp_path / "t.bin"), "-o", str(tmp_path / "m"), "--preview", str(tmp_path / "p.png")]) == 0
    assert "9 levels 256..1, 43691 B" in capsys.readouterr().out
    lv = crac_mip.chain(t)
    for k, l in enumerate(lv):
        assert (tmp_path / f"m_L{k}.bin").read_bytes() == crac_mip.pack_level(l)
    assert Image.open(tmp_path / "p.png").size == (528, 256)
    # palette-exact PNG converts back to the same indices
    assert crac_mip.main([str(tmp_path / "t.png"), "-o", str(tmp_path / "q"), "--mode", "ramp"]) == 0
    assert (tmp_path / "q_L0.bin").read_bytes() == crac_mip.pack_level(t)
    assert crac_mip.main([str(tmp_path / "t.png"), "--palette", "ocean_444"]) == 0
    assert crac_mip.main([str(tmp_path / "t.png"), "--palette", "nope"]) == 1
    (tmp_path / "short.bin").write_bytes(b"\0" * 10)
    assert crac_mip.main([str(tmp_path / "short.bin")]) == 1
