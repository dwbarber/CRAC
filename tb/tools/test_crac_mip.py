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

# ---- PSRAM mip chain for the addon/16 mipmap texture unit (tex_fetch MIPMAP_EN=1) ----
ADDON16 = REPO / "model" / "cracmodel"                       # branches that already carry addon/16
if not (ADDON16 / "mipmap.py").is_file():
    ADDON16 = REPO.parent / "addon-16-mipmaps" / "model" / "cracmodel"   # sibling checkout of addon/16

def _addon16():
    """addon/16 cracmodel loaded as a separate package (cracmodel16) so it does not shadow ours."""
    if not (ADDON16 / "mipmap.py").is_file():
        pytest.skip("addon/16-mipmaps worktree not present")
    import importlib, importlib.util
    if "cracmodel16" not in sys.modules:
        spec = importlib.util.spec_from_file_location("cracmodel16", ADDON16 / "__init__.py",
                                                      submodule_search_locations=[str(ADDON16)])
        mod = importlib.util.module_from_spec(spec)
        sys.modules["cracmodel16"] = mod
        spec.loader.exec_module(mod)
    return importlib.import_module("cracmodel16.mipmap"), importlib.import_module("cracmodel16.raster")

def _texel(chain, u, v, lod, tiled):
    """Reference fetch written from tex_fetch.sv's address equations."""
    s, off = crac_mip.MIP_SIZES[lod], crac_mip.MIP_OFFSETS[lod]
    mu, mv = u >> lod, v >> lod
    if tiled:
        a = off + ((mv >> 2) * (s // 4) + (mu >> 2)) * 8 + (mv & 3) * 2 + ((mu & 3) >> 1)
    else:
        a = off + mv * (s // 2) + (mu >> 1)
    return (chain[a] >> 4) & 15 if mu & 1 else chain[a] & 15

def test_chain_layout_constants():
    assert crac_mip.MIP_OFFSETS == (0x0000, 0x8000, 0xA000, 0xA800)
    assert crac_mip.MIP_CHAIN_BYTES == 0xAA00
    for k in range(3):
        s = crac_mip.MIP_SIZES[k]
        assert crac_mip.MIP_OFFSETS[k] + s * s // 2 == crac_mip.MIP_OFFSETS[k + 1]
    assert crac_mip.MIP_OFFSETS[3] + 32 * 32 // 2 == crac_mip.MIP_CHAIN_BYTES

@pytest.mark.parametrize("tiled", [False, True])
def test_pack_chain(tiled):
    lv = crac_mip.chain(rand_tex(5), mode="ramp")
    blob = crac_mip.pack_chain(lv, tiled)
    assert len(blob) == 0xAA00
    assert crac_mip.pack_chain(lv[:4], tiled) == blob             # extra levels are ignored
    if not tiled:
        for k in range(4):
            o, s = crac_mip.MIP_OFFSETS[k], crac_mip.MIP_SIZES[k]
            assert blob[o:o + s * s // 2] == crac_mip.pack_level(lv[k])
    rng = np.random.default_rng(6)
    for u, v in rng.integers(0, 256, (2000, 2)):
        for k in range(4):
            assert _texel(blob, int(u), int(v), k, tiled) == lv[k][v >> k, u >> k]

def test_pack_level_tiled_small():
    t = np.arange(64, dtype=np.uint8).reshape(8, 8) & 15
    b = crac_mip.pack_level_tiled(t)
    # tile (0,0) rows 0..3 then tile (0,1)
    assert b[:2] == bytes([0x10, 0x32]) and b[2:4] == bytes([0x98, 0xBA]) and b[8:10] == bytes([0x54, 0x76])

def test_pack_chain_rejects_bad_levels():
    with pytest.raises(ValueError):
        crac_mip.pack_chain(crac_mip.chain(rand_tex(7))[:3])
    with pytest.raises(ValueError):
        crac_mip.pack_chain(crac_mip.chain(rand_tex(7, 128)))

@pytest.mark.parametrize("tiled", [False, True])
def test_chain_matches_addon16_model(tiled):
    mipmap, raster = _addon16()
    t = rand_tex(8)
    # same level images: the model's own box filter
    blob, mlv = mipmap.build_mip_chain(t, tiled=tiled)
    assert crac_mip.pack_chain(mlv, tiled) == blob
    for k, l in enumerate(mlv):
        assert crac_mip.pack_level_tiled(l) == mipmap.pack_level_4bpp(l, tiled=True), k
    # this tool's filters, packed by the model level by level
    for mode in ("rgb", "ramp"):
        lv = crac_mip.chain(t, mode=mode)
        ref = bytearray(mipmap.MIP_CHAIN_BYTES)
        for o, l in zip(mipmap.MIP_OFFSETS, lv[:4]):
            p = mipmap.pack_level_4bpp(l, tiled=tiled)
            ref[o:o + len(p)] = p
        blob = crac_mip.pack_chain(lv, tiled)
        assert blob == bytes(ref)
        for u, v, k in ((0, 0, 0), (255, 255, 3), (77, 130, 1), (13, 200, 2)):
            assert mipmap.sample_mip_chain(blob, u, v, k, tiled=tiled) == lv[k][v >> k, u >> k]
    assert raster.tile_texture_4bpp(crac_mip.pack_level(t)) == crac_mip.pack_level_tiled(t)

def test_cli_chain(tmp_path, capsys):
    t = rand_tex(9)
    (tmp_path / "t.bin").write_bytes(crac_mip.pack_level(t))
    lv = crac_mip.chain(t, mode="ramp")
    for tiled in (False, True):
        out = tmp_path / f"c{int(tiled)}.bin"
        args = [str(tmp_path / "t.bin"), "--mode", "ramp", "--chain", str(out)] + (["--tiled"] if tiled else [])
        assert crac_mip.main(args) == 0
        assert out.read_bytes() == crac_mip.pack_chain(lv, tiled)
    assert "chain" in capsys.readouterr().out
    assert crac_mip.main([str(tmp_path / "t.bin"), "--tiled"]) == 1

def test_load_model_mip_chain_option(tmp_path, capsys):
    import load_model
    good, bad = tmp_path / "c.bin", tmp_path / "bad.bin"
    good.write_bytes(crac_mip.pack_chain(crac_mip.chain(rand_tex(10)), True))
    bad.write_bytes(b"\0" * 100)
    assert load_model.main(["gompei", "--no-upload", "--mip-chain", str(good), "--mip-addr", "0x10000"]) == 0
    assert load_model.main(["gompei", "--no-upload", "--mip-chain", str(good)]) == 0
    assert "overwrites the scene texture" in capsys.readouterr().out
    assert load_model.main(["gompei", "--no-upload", "--mip-chain", str(bad)]) == 1
    assert load_model.main(["gompei", "--no-upload", "--mip-chain", str(good), "--mip-addr", "0x10001"]) == 1
