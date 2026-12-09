"""Simulation regression for fpga/basys3/top_gpu.sv:
Boots Flash images (combo with FOG shader, cube) via boot_fsm on QSPI Pmod JB,
exercises Basys 3 button->SNES gamepad (btnR), and verifies both backdoor frame dumps
and VGA scanout (vga_capture + framediff) are bit-exact with the golden model.
"""
import subprocess
import sys
from pathlib import Path

import pytest
from common.run import REPO
from common.tb_unpack import unpack_fb
from cracmodel import display, geom, image, raster, record, shader

BUILD = REPO / "build" / "top_gpu_sim"


def build_sim() -> Path:
    exe = BUILD / "vsim"
    pkg = [REPO / "rtl/pkg/crac_mem_pkg.sv", REPO / "rtl/pkg/crac_pkg.sv"]
    rtl = sorted(
        p for p in (REPO / "rtl").rglob("*.sv")
        if p.parent.name not in ("pkg", "chip")
    )
    fpga = [
        REPO / "tb/fpga_stubs/xilinx_stubs.sv",
        *sorted((REPO / "fpga/uart").glob("*.sv")),
        *sorted((REPO / "fpga/soak").glob("*.sv")),
        REPO / "fpga/basys3/clocks.sv",
        REPO / "fpga/basys3/btn_to_snes.sv",
        REPO / "fpga/basys3/seg7_fps.sv",
        REPO / "fpga/basys3/slide_seq.sv",
        REPO / "fpga/basys3/sw_flip.sv",
        REPO / "fpga/basys3/top_gpu.sv",
    ]
    tb = [
        REPO / "sim/verilator/qspi_fake.sv",
        REPO / "tb/simframe/vga_capture.sv",
        REPO / "tb/top_gpu/tb_top_gpu.sv",
    ]
    srcs = pkg + rtl + fpga + tb
    if exe.exists() and all(s.stat().st_mtime <= exe.stat().st_mtime for s in srcs):
        return exe
    BUILD.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            "verilator", "--binary", "--timing", "-j", "0",
            "-Wno-fatal", "-Wno-lint", "-Wno-style",
            "--Mdir", str(BUILD), "--top-module", "tb_top_gpu",
            *map(str, srcs), "-o", "vsim",
        ],
        check=True,
    )
    return exe


def run_image(tmp_path: Path, img: bytes, prog: bytes):
    exe = build_sim()
    display.write_memh(img, str(tmp_path / "image.mem"))
    r = subprocess.run(
        [str(exe), f"+OUT={tmp_path}"],
        cwd=tmp_path, capture_output=True, text=True, timeout=600,
    )
    log = (tmp_path / "log.txt").read_text()
    assert r.returncode == 0 and "TOP_GPU DONE" in log, log + "\n" + r.stdout + r.stderr
    lines = log.splitlines()
    boot = next(l.split()[1] for l in lines if l.startswith("boot "))
    assert boot == "01", f"unexpected boot status: {boot}"

    poses = [
        (int(l.split()[3], 16), bool(int(l.split()[2])))
        for l in lines if l.startswith("pose ")
    ]
    # btnR asserted right after frame 0 dumps; pose 1+ must see pad_present=1 and Right (bit 7 = 0x080)
    assert any(pr and (bt & 0x080) for bt, pr in poses[1:]), f"btnR not seen in poses: {poses}"

    p = image.parse(img)
    rend = raster.Renderer(prog=prog, plen=len(prog))
    nf = 2
    want = [
        rend.frame([(h, v) for h, v in record.parse(w) if h.op == record.OP_TRI])[0]
        for w in geom.run(p["payload"], p["ntri"], nf, geom.Pose(), poses[:nf])
    ]
    for k in range(nf):
        got = unpack_fb(tmp_path / f"frame_{k}.mem")
        assert (got == want[k]).all(), f"frame {k}: {(got != want[k]).sum()} px differ"

    # Also verify full VGA scanout frame_000.ppm (frame 1) matches golden PNG bit-exactly
    subprocess.run([sys.executable, str(REPO / "scripts/ppm2png.py"), str(tmp_path)], check=True)
    from PIL import Image
    import numpy as np
    vga_codes = display.vga_from_index(want[nf - 1], pal=p["palette"])
    c = vga_codes.astype(np.uint16)
    gold_rgb = (np.stack([(c >> 4) & 3, (c >> 2) & 3, c & 3], axis=-1) * 85).astype(np.uint8)
    gold_png = tmp_path / "golden.png"
    Image.fromarray(gold_rgb).save(gold_png)
    diff = subprocess.run(
        [sys.executable, str(REPO / "scripts/framediff.py"),
         str(tmp_path / "frame_000.png"), str(gold_png), "--out", str(tmp_path / "diff.png")],
        capture_output=True, text=True,
    )
    assert diff.returncode == 0, diff.stdout + diff.stderr


def test_top_gpu_combo_fog(tmp_path: Path):
    run_image(tmp_path, image.combo_image(shader.FOG), shader.FOG)


def test_top_gpu_cube(tmp_path: Path):
    run_image(tmp_path, image.cube_image(), b"")


def test_top_gpu_saturn(tmp_path: Path):
    run_image(tmp_path, image.saturn_image(), b"")


def test_top_gpu_stage_b_demo(tmp_path: Path):
    """Stage B: boot 4-object mixed textured v2 demo on top_gpu, verify backdoor frames + VGA scanout."""
    exe = build_sim()
    img = image.stage_b_demo_scene()
    p = image.parse(img)
    n_objs = len(p["objs"])
    display.write_memh(img, str(tmp_path / "image.mem"))
    r = subprocess.run(
        [str(exe), f"+OUT={tmp_path}"],
        cwd=tmp_path, capture_output=True, text=True, timeout=600,
    )
    log = (tmp_path / "log.txt").read_text()
    assert r.returncode == 0 and "TOP_GPU DONE" in log, log + "\n" + r.stdout + r.stderr
    lines = log.splitlines()
    boot = next(l.split()[1] for l in lines if l.startswith("boot "))
    assert boot == "01", f"unexpected boot status: {boot}"

    poses = [
        (int(l.split()[3], 16), bool(int(l.split()[2])))
        for l in lines if l.startswith("pose ")
    ]
    assert any(pr and (bt & 0x080) for bt, pr in poses[1:]), f"btnR not seen in poses: {poses}"

    nf = 2
    want = image.render_v2_frames(img, nframes=nf, pads=poses[:nf])
    for k in range(nf):
        got = unpack_fb(tmp_path / f"frame_{k}.mem")
        assert (got == want[k]).all(), f"frame {k}: {(got != want[k]).sum()} px differ"

    subprocess.run([sys.executable, str(REPO / "scripts/ppm2png.py"), str(tmp_path)], check=True)
    from PIL import Image
    import numpy as np
    vga_codes = display.vga_from_index(want[nf - 1], pal=p["palette"])
    c = vga_codes.astype(np.uint16)
    gold_rgb = (np.stack([(c >> 4) & 3, (c >> 2) & 3, c & 3], axis=-1) * 85).astype(np.uint8)
    gold_png = tmp_path / "golden.png"
    Image.fromarray(gold_rgb).save(gold_png)
    diff = subprocess.run(
        [sys.executable, str(REPO / "scripts/framediff.py"),
         str(tmp_path / "frame_000.png"), str(gold_png), "--out", str(tmp_path / "diff.png")],
        capture_output=True, text=True,
    )
    assert diff.returncode == 0, diff.stdout + diff.stderr
