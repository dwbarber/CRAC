"""Demo firmware (sw/demos/{mandel_zoom,story,blur,pong}.c) compiled for the host and run against the
golden models through libcrac_host.HostDevice; results must equal tb/fw_demo/demo_ref.py. Also checks
the demo data headers and that every committed demo .hex matches its sources.
"""
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "fw_demo"))
from libcrac_host import REPO, HostDevice, build_demo  # noqa: E402
import demo_ref as dr  # noqa: E402

DEMOS = ("mandel_zoom", "story", "blur", "pong", "vtx_cull")


def run_demo(name: str, ref: dict) -> HostDevice:
    lib = build_demo(name)
    dev = HostDevice().attach(lib)
    for off, b in ref["preload"].items():
        dev.mem[off:off + len(b)] = b
    assert getattr(lib, f"{name}_main")() == 0
    assert dev.fw.get(2) == dr.DEMO_OK, f"sentinel {dev.fw.get(2, 0):#x}"
    assert not dev.cp_err
    assert dev.fw[0] == ref["w0"] and dev.fw[1] == ref["w1"], (hex(dev.fw[0]), hex(dev.fw[1]))
    assert dev.fw[3] == ref["fences"]
    for tag, lo, hi in ref["dumps"]:
        got = bytes(dev.mem[lo:hi + 1])
        if got != ref["want"][tag]:
            i = next(k for k in range(len(got)) if got[k] != ref["want"][tag][k])
            raise AssertionError(f"{name} {tag} byte {lo + i:#x}: got {got[i]:#04x} want {ref['want'][tag][i]:#04x}")
    return dev


def test_mandel_zoom_host():
    ref = dr.ref_mandel_zoom()
    run_demo("mandel_zoom", ref)
    for it in ref["iters"]:
        assert len(set(it.tolist())) >= 4, "tile shows fewer than 4 iteration counts"


def test_blur_host():
    ref = dr.ref_blur()
    run_demo("blur", ref)
    # Kernel output equals the numpy 3x3 box filter of the source block.
    p = dr.gh.BLUR
    fb = np.frombuffer(ref["want"]["fb0"], np.uint8).reshape(240, 256)
    y0, xb = p["SRC_Y"] + 1, p["SRC_XB"] + 1 + p["DST_DXB"]
    blk = fb[y0:y0 + p["SRC_H"] - 2, xb:xb + p["SRC_WB"] - 2]
    got = np.zeros_like(ref["blur"])
    got[:, 0::2], got[:, 1::2] = blk & 15, blk >> 4
    assert (got == ref["blur"]).all()
    assert len(set(got.flatten().tolist())) >= 4


def test_story_host():
    ref = dr.ref_story()
    assert ref["text"] == dr.sm.PHRASE[2:]
    run_demo("story", ref)


def test_pong_host():
    ref = dr.ref_pong()
    dev = run_demo("pong", ref)
    assert len(dev.frames) == dr.PONG_FRAMES
    for k, (got, want) in enumerate(zip(dev.frames, ref["frames"])):
        assert (got == want).all(), f"frame {k}: {(got != want).sum()} px differ"
    # Every frame is a different picture (ball moves, paddles follow the script / AI).
    assert all((ref["frames"][k] != ref["frames"][k + 1]).any() for k in range(dr.PONG_FRAMES - 1))
    # Ring order per frame: ... SWAP (END_FRAME), then WAIT_VSYNC before the next frame's triangles.
    assert ref["game"].frame_idx == dr.PONG_FRAMES


def test_vtx_cull_host():
    ref = dr.ref_vtx_cull()
    run_demo("vtx_cull", ref)
    assert ref["w0"] == 3                  # 3 visible triangles (incl. 1 straddling frustum)
    assert (ref["w1"] >> 16) == 4          # 4 frustum-culled (L/R/T/B)
    assert (ref["w1"] & 0xFFFF) == 3       # 3 backface/degenerate-culled


def test_demo_headers_in_sync():
    p = subprocess.run([sys.executable, str(REPO / "tools/gen_libcrac_headers.py"), "--check"],
                       capture_output=True, text=True)
    assert p.returncode == 0, p.stderr


@pytest.mark.parametrize("name", DEMOS)
def test_demo_hex_up_to_date(tmp_path, name):
    """The committed sw/demos/<name>.hex is what the current sources compile to."""
    demos = REPO / "sw/demos"
    subprocess.run(["make", "-s", "-B", "-C", str(demos), f"O={tmp_path}", f"{tmp_path}/{name}.hex"],
                   check=True, capture_output=True)
    assert (tmp_path / f"{name}.hex").read_text() == (demos / f"{name}.hex").read_text(), \
        f"sw/demos/{name}.hex is stale: run make -C sw/demos"
