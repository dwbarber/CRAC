"""assets/models/models.toml: every library model's files exist, and each builds a scene that the golden
model renders through tools/load_model.py."""
import sys
import pytest
from common.run import REPO
sys.path.insert(0, str(REPO / "tools"))
import load_model                                         # noqa: E402
from cracmodel import image                               # noqa: E402

LIB = load_model.LIBRARY


def test_library_not_empty_and_listed():
    assert len(LIB) >= 17
    assert set(LIB) <= set(load_model.ALL_TARGETS)


@pytest.mark.parametrize("name", sorted(LIB))
def test_entry_files_and_palette(name):
    m = LIB[name]
    assert (load_model.ASSETS / m["model"]).is_file()
    assert m.get("source") and m.get("license")
    assert len(load_model.library_palette(m)) == 16
    if "tex" in m:
        t = load_model.ASSETS / m["tex"]
        assert t.is_file()
        if t.suffix == ".bin":
            assert t.stat().st_size == 32768
    elif "color" in m:
        assert m["color"] in m.get("ramps", load_model.DEFAULT_RAMPS)


@pytest.mark.parametrize("name", sorted(LIB))
def test_builds_and_previews(name, tmp_path):
    img = load_model.build_library_scene(name)
    p = image.parse(img)
    assert p["version"] == 2 and p["obj_count"] == 1
    assert p["ntex"] == (1 if "tex" in LIB[name] else 0)
    assert len(p["payload"]) <= image.MAX_PAYLOAD          # fits the PSRAM model region
    out = tmp_path / f"{name}.png"
    assert load_model.main([name, "--no-upload", "--preview", str(out)]) == 0
    assert out.stat().st_size > 0
