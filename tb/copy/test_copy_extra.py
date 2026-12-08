"""Extra corner-case pytest wrappers for rtl/feeder/copy_engine.sv (T1)."""
from pathlib import Path
from common.run import REPO, run

HERE = Path(__file__).parent
SRCS = [
    REPO / "rtl/pkg/crac_mem_pkg.sv",
    REPO / "rtl/pkg/crac_pkg.sv",
    REPO / "rtl/feeder/copy_engine.sv",
    HERE / "tb_copy_unit.sv",
]


def test_copy_engine_corner_cases():
    run("copy_engine_extra", SRCS, "tb_copy_unit", "cocotb_copy_extra", test_dir=HERE)
