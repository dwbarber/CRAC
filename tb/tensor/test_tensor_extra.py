"""Extra unit-level corner-case pytest wrappers for rtl/tensor/tensor_mac.sv (T4)."""
from pathlib import Path
from common.run import REPO, run

HERE = Path(__file__).parent
SRCS = [
    REPO / "rtl/pkg/crac_mem_pkg.sv",
    REPO / "rtl/pkg/crac_pkg.sv",
    REPO / "rtl/tensor/tensor_mac.sv",
    HERE / "tb_tensor_unit.sv",
]


def test_tensor_mac_shapes_stride_accum_and_wrap():
    run("tensor_mac_extra", SRCS, "tb_tensor_unit", "cocotb_tensor_extra", test_dir=HERE)
