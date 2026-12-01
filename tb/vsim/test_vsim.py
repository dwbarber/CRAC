"""Verilator full-chip run (sim/verilator): crac_core + zero-delay QSPI fakes renders the torus
bake from PSRAM. Frames must be bit-exact with the golden model. Fast (~5 s); no timing model."""
import subprocess
from pathlib import Path
import numpy as np
from common.run import REPO
from common.tb_unpack import unpack_fb
from cracmodel import bake, raster, record, display, shader
import pytest

@pytest.mark.parametrize("prog_name,shader_en", [("none", 1), ("FOG", 1), ("FOG", 0)])
def test_vsim_torus(prog_name, shader_en, nframes=3):
    """With SHADER_EN = 0 the program is loaded and the shader bit set, but output = plain Gouraud."""
    prog = b"" if prog_name == "none" else getattr(shader, prog_name)
    build = REPO / "build" / f"vsim_full_{prog_name}_{shader_en}"
    build.mkdir(parents=True, exist_ok=True)
    rtl = [REPO / "rtl/pkg/crac_mem_pkg.sv", REPO / "rtl/pkg/crac_pkg.sv"] + sorted(p for p in (REPO / "rtl").rglob("*.sv") if p.parent.name != "pkg")
    srcs = [*rtl, REPO / "sim/verilator/qspi_fake.sv", REPO / "sim/verilator/tb_vsim.sv"]
    subprocess.run(["verilator", "--binary", "--timing", "-j", "0", "-Wno-fatal", "-Wno-lint", "-Wno-style",
                    "--Mdir", str(build), "--top-module", "tb_vsim", f"-GNFRAMES={nframes}", f"-GSHPROG=256'h{int.from_bytes(prog.ljust(32, bytes(1)), 'little'):064x}",
                    f"-GSHLEN={len(prog)}", f"-GSHADER_EN={shader_en}", *map(str, srcs),
                    "-o", "vsim"], check=True, capture_output=True)
    words = bake.torus_anim(8, shader=bool(prog))
    display.write_memh(record.to_bytes(words), str(build / "bake.mem"))
    out = subprocess.run([str(build / "vsim")], cwd=build, check=True, capture_output=True, text=True, timeout=600).stdout
    assert "TIMEOUT" not in out, out
    assert "ids ef401802000d5d0d5d" in out, out
    frames = raster.split_frames(words)
    r = raster.Renderer(prog=prog, plen=len(prog) if shader_en else 0)
    for k in range(nframes):
        want, _ = r.frame(frames[k])
        got = unpack_fb(build / f"frame_{k}.mem")
        assert (got == want).all(), f"frame {k}: {(got != want).sum()} px differ"
