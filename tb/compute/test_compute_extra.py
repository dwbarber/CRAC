"""Extra unit-level corner-case pytest wrappers for compute_core + compute_lsu (T3)."""
from pathlib import Path
from common.run import REPO, run

HERE = Path(__file__).parent
SRCS = [
    REPO / "rtl/pkg/crac_mem_pkg.sv",
    REPO / "rtl/pkg/crac_pkg.sv",
    REPO / "rtl/compute/compute_lsu.sv",
    REPO / "rtl/compute/compute_core.sv",
    HERE / "tb_compute_unit.sv",
]


def test_compute_opcodes_lsu_and_prog_store():
    run("compute_unit_extra", SRCS, "tb_compute_unit", "cocotb_compute_extra", test_dir=HERE)
