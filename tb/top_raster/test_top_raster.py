"""Simulation regression for fpga/basys3/top_raster.sv:
Verifies scenes SW[2:0]=0, 1, 2 plus live switch 0->1 through top_raster + qspi_fake + vga_capture
are bit-exact (0 pixel mismatches) against the simframe golden reference.
"""
import subprocess
import sys
from pathlib import Path

import pytest
from common.run import REPO

BUILD = REPO / "build" / "top_raster_sim"
SCENES_BY_ID = [
    (0, "one_tri"),
    (1, "shared_edge"),
    (2, "many"),
]


def build_sim() -> Path:
    exe = BUILD / "vsim"
    pkg = [REPO / "rtl/pkg/crac_mem_pkg.sv", REPO / "rtl/pkg/crac_pkg.sv"]
    rtl = sorted(
        p for p in (REPO / "rtl").rglob("*.sv")
        if p.parent.name in ("common", "psram_ctrl", "display", "raster")
    )
    fpga = [
        REPO / "tb/fpga_stubs/xilinx_stubs.sv",
        REPO / "fpga/basys3/clocks.sv",
        REPO / "fpga/basys3/scene_rom.sv",
        REPO / "fpga/basys3/top_raster.sv",
    ]
    tb = [
        REPO / "sim/verilator/qspi_fake.sv",
        REPO / "tb/simframe/vga_capture.sv",
        REPO / "tb/top_raster/tb_top_raster.sv",
    ]
    srcs = pkg + rtl + fpga + tb
    if exe.exists() and all(s.stat().st_mtime <= exe.stat().st_mtime for s in srcs):
        return exe
    BUILD.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            "verilator", "--binary", "--timing", "-j", "0",
            "-Wno-fatal", "-Wno-lint", "-Wno-style",
            "--Mdir", str(BUILD), "--top-module", "tb_top_raster",
            *map(str, srcs), "-o", "vsim",
        ],
        check=True,
    )
    return exe


def check_frame(frame_ppm: Path, scene_name: str, outdir: Path) -> None:
    subprocess.run([sys.executable, str(REPO / "scripts/ppm2png.py"), str(outdir)], check=True)
    subprocess.run(
        [sys.executable, str(REPO / "scripts/ref_raster.py"),
         str(REPO / "assets/scenes" / f"{scene_name}.txt"), str(outdir)],
        check=True,
    )
    png = frame_ppm.with_suffix(".png")
    diff = outdir / f"diff_{scene_name}.png"
    r = subprocess.run(
        [sys.executable, str(REPO / "scripts/framediff.py"),
         str(png), str(outdir / "golden.png"), "--out", str(diff)],
        capture_output=True, text=True,
    )
    assert r.returncode == 0, r.stdout + r.stderr


@pytest.mark.parametrize("scene_id,scene_name", SCENES_BY_ID)
def test_top_raster_scene(scene_id: int, scene_name: str, tmp_path: Path):
    exe = build_sim()
    r = subprocess.run(
        [str(exe), f"+SCENE_ID={scene_id}", f"+OUT={tmp_path}"],
        capture_output=True, text=True, timeout=180,
    )
    assert r.returncode == 0 and "TOP_RASTER DONE" in r.stdout, r.stdout + r.stderr
    check_frame(tmp_path / "frame_000.ppm", scene_name, tmp_path)


def test_top_raster_live_switch(tmp_path: Path):
    exe = build_sim()
    r = subprocess.run(
        [str(exe), "+SCENE_ID=0", "+SWITCH_TO=1", f"+OUT={tmp_path}"],
        capture_output=True, text=True, timeout=240,
    )
    assert r.returncode == 0 and "TOP_RASTER DONE" in r.stdout, r.stdout + r.stderr
    check_frame(tmp_path / "frame_000.ppm", "one_tri", tmp_path)
    check_frame(tmp_path / "frame_001.ppm", "shared_edge", tmp_path)
