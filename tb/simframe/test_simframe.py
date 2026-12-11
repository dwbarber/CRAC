"""simframe regression: scene -> RTL -> PNG -> bit-exact vs the golden model.

- test_framecheck: scripts/simframe.py check on a few scenes, backdoor (Icarus + APS6404L timing
  model) and scanout (Verilator + qspi_fake). `make framecheck-all` runs every scene.
- test_scene_properties: what each scene claims, checked on the golden images (so a scene that
  silently stops testing its case fails here, not only a pixel diff).
- test_framediff_*: the diff tool fails on a 1-pixel change and passes identical images.
"""
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from common.run import REPO

sys.path.insert(0, str(REPO / "scripts"))
import ref_raster  # noqa: E402

SCENES = REPO / "assets" / "scenes"
OUT = REPO / "build" / "simframe_pytest"


@pytest.mark.parametrize("scene,mode", [("border", "both"), ("shared_edge", "backdoor"), ("gradient", "scanout"), ("screendoor", "backdoor")])
def test_framecheck(scene, mode):
    r = subprocess.run([sys.executable, str(REPO / "scripts/simframe.py"), "check", str(SCENES / f"{scene}.txt"),
                        "--mode", mode, "--out", str(OUT)], capture_output=True, text=True, timeout=1800)
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-2000:]
    assert f"PASS: {scene}" in r.stdout


def _idx(name):
    return ref_raster.render(SCENES / f"{name}.txt")[0]


def test_scene_properties():
    b = _idx("border")
    assert set(b[0, 1:-1].ravel()) == {3} and set(b[239, 1:-1].ravel()) == {7}
    assert set(b[1:-1, 0].ravel()) == {11} and set(b[1:-1, 319].ravel()) == {15}
    assert set(b[1:-1, 1:-1].ravel()) == {0}
    assert set(np.unique(_idx("clear"))) == {6}
    d = _idx("degenerate")
    assert d[120, 160] == 7 and (d == 7).sum() == 1          # exactly one pixel
    assert set(np.unique(d)) == {0, 7, 11}                    # zero-area / sub-pixel: nothing
    c = _idx("clip")
    assert 3 not in c                                         # fully off-screen draws nothing
    assert {4, 8, 12, 6} <= set(np.unique(c))                 # partly off-screen ones are visible
    g = _idx("gradient")
    assert len(np.unique(g)) == 16
    s = _idx("screendoor")
    # pal 5 is screendoored (checker over Gouraud background), pal 12 is solid
    assert 5 in s and 12 in s
    assert (s[60:110, 80:140] == 5).any() and (s[60:110, 80:140] != 5).any()
    assert (s[130:170, 180:220] == 12).all()


def test_shared_edges_no_gap_no_overlap():
    """Fill rule on shared_edge.txt: each group of triangles sharing edges covers its union exactly once."""
    _, words, n = ref_raster.parse_scene(SCENES / "shared_edge.txt")
    from cracmodel import raster
    tris = raster.split_frames(words)[0]
    masks = []
    for t in tris:
        img, _ = raster.Renderer(clear_color=0, clear_z_en=False).frame([t])
        masks.append(img != 0)
    for group in ([0, 1], [2, 3, 4, 5], [6, 7], [8, 9]):
        cover = sum(masks[i].astype(int) for i in group)
        assert cover.max() == 1, f"triangles {group} overlap"
    # the fan covers the full square around its centre vertex (180..300 x 60..180): no gaps
    fan = sum(masks[i].astype(int) for i in (2, 3, 4, 5))
    assert fan[60:180, 180:300].min() == 1


def _diff(tmp_path, a, b):
    pa, pb = tmp_path / "a.png", tmp_path / "b.png"
    Image.fromarray(a).save(pa)
    Image.fromarray(b).save(pb)
    return subprocess.run([sys.executable, str(REPO / "scripts/framediff.py"), str(pa), str(pb),
                           "--out", str(tmp_path / "d.png")], capture_output=True, text=True)


def test_framediff_catches_one_pixel(tmp_path):
    a = np.zeros((240, 320, 3), np.uint8)
    b = a.copy()
    b[100, 150] = (0, 0, 255)
    r = _diff(tmp_path, a, b)
    assert r.returncode == 1 and "1 of 76800" in r.stdout and "(150, 100)" in r.stdout
    assert _diff(tmp_path, a, a.copy()).returncode == 0
