"""Tests for procedural 3D animations, animated shaders, OBJ/STL mesh loader, and render_model.py."""
import struct
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "model"))

from cracmodel import display, geom, image, raster, record, shader  # noqa: E402


@pytest.mark.parametrize("name", image.BUILTIN_MODELS)
def test_builtin_models_valid_and_render(name):
    sh = shader.SHADERS["wave"] if name == "icosphere" else shader.SHADERS["fog"] if name in ("combo", "helix") else b""
    img = image.get_image(name, shader=sh)
    p = image.parse(img)
    assert p["geom"] is True
    assert 0 < p["ntri"] <= 4095
    assert p["size"] == 32 * p["ntri"] <= image.MAX_PAYLOAD
    words = geom.run(p["payload"], p["ntri"], 1, geom.Pose(), [(0, False)])[0]
    tris = [(h, v) for h, v in record.parse(words) if h.op == record.OP_TRI]
    idx, _ = raster.Renderer(prog=p["shader"], plen=len(p["shader"])).frame(tris)
    assert (idx != 0).sum() > 20, f"{name} rendered nearly empty"


def test_shaders_wave_and_zbands_non_trivial():
    x = np.arange(32)
    y = np.arange(32)
    z8 = np.arange(32) * 8
    w0 = shader.run(shader.WAVE, len(shader.WAVE), np.full(32, 9), x, y, z8, 0, frame=0)
    w1 = shader.run(shader.WAVE, len(shader.WAVE), np.full(32, 9), x, y, z8, 0, frame=8)
    assert not np.array_equal(w0, w1)
    z0 = shader.run(shader.Z_BANDS, len(shader.Z_BANDS), np.full(32, 9), x, y, z8, 0, frame=0)
    z1 = shader.run(shader.Z_BANDS, len(shader.Z_BANDS), np.full(32, 9), x, y, z8, 0, frame=16)
    assert not np.array_equal(z0, z1)


def test_load_obj_quads_neg_indices_groups_and_preview(tmp_path: Path):
    obj = tmp_path / "prism.obj"
    obj.write_text(
        "# sample obj with quad, negative indices, and 2 materials\n"
        "usemtl body\n"
        "v 0 0 0\nv 10 0 0\nv 10 10 0\nv 0 10 0\nv 5 5 10\n"
        "f 1 2 3 4\n"
        "usemtl tip\n"
        "f -5 -4 -1\n"
        "f -4 -3 -1\n"
        "f -3 -2 -1\n"
        "f -2 -5 -1\n"
    )
    img = image.get_image(obj, shader=shader.FOG, palette=image.PALETTES["sunset"])
    p = image.parse(img)
    assert p["ntri"] == 6
    assert p["palette"] == image.PALETTES["sunset"]

    out_png = tmp_path / "preview.png"
    r = subprocess.run(
        [sys.executable, str(REPO / "tools/render_model.py"), str(obj),
         "--no-upload", "--preview", str(out_png), "--shader", "fog", "--light-deg", "90"],
        capture_output=True, text=True,
    )
    assert r.returncode == 0, r.stdout + r.stderr
    assert out_png.exists() and Image.open(out_png).size == (640, 480)


def test_load_stl_ascii_and_binary(tmp_path: Path):
    ascii_stl = tmp_path / "tri_ascii.stl"
    ascii_stl.write_text(
        "solid t\n"
        "  facet normal 0 0 1\n    outer loop\n"
        "      vertex 0 0 0\n      vertex 1 0 0\n      vertex 0 1 0\n"
        "    endloop\n  endfacet\n"
        "  facet normal 0 0 -1\n    outer loop\n"
        "      vertex 0 0 0\n      vertex 0 1 0\n      vertex 1 0 0\n"
        "    endloop\n  endfacet\n"
        "endsolid t\n"
    )
    assert image.parse(image.get_image(ascii_stl))["ntri"] == 2

    bin_stl = tmp_path / "tri_bin.stl"
    hdr = b"binary stl test".ljust(80, b"\0")
    rec = struct.pack("<12fH", 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0)
    bin_stl.write_bytes(hdr + struct.pack("<I", 1) + rec)
    assert image.parse(image.get_image(bin_stl))["ntri"] == 1


def test_obj_over_4095_triangles_rejected(tmp_path: Path):
    big = tmp_path / "big.obj"
    lines = ["v 0 0 0", "v 1 0 0", "v 0 1 0"] + ["f 1 2 3"] * 4096
    big.write_text("\n".join(lines) + "\n")
    with pytest.raises(ValueError, match="4095"):
        image.get_image(big)
