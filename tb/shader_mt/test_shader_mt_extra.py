"""Extra corner-case pytest wrappers for addon/15-shader-mt (T6)."""
from pathlib import Path
from common.run import REPO, run

HERE = Path(__file__).parent
SRCS = [
    REPO / "rtl/pkg/crac_mem_pkg.sv",
    REPO / "rtl/pkg/crac_pkg.sv",
    REPO / "rtl/compute/compute_lsu.sv",
    REPO / "rtl/compute/compute_core.sv",
    HERE / "tb_shader_mt_unit.sv",
]


def test_shader_mt_contention_asymmetric_and_mandelbrot_life():
    run("shader_mt_extra", SRCS, "tb_shader_mt_unit", "cocotb_shader_mt_extra", test_dir=HERE)
