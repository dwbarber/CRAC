"""Extra unit-level corner-case pytest wrappers for rtl/feeder/cmd_proc.sv (T8)."""
from pathlib import Path
from common.run import REPO, run

HERE = Path(__file__).parent
SRCS = [
    REPO / "rtl/pkg/crac_mem_pkg.sv",
    REPO / "rtl/pkg/crac_pkg.sv",
    REPO / "rtl/feeder/cmd_proc.sv",
    HERE / "tb_cmdproc_unit.sv",
]


def test_cmdproc_all_opcodes_wrap_and_malformed():
    run("cmdproc_unit_extra", SRCS, "tb_cmdproc_unit", "cocotb_cmdproc_extra", test_dir=HERE)


def test_cmdproc_fence_irq_rst_ptrs_and_payload_skip():
    """FENCE IRQ edge, rst_ptrs during a burst, skipped extra payload words, word-aligned RB_WPTR."""
    run("cmdproc_unit_fixes", SRCS, "tb_cmdproc_unit", "cocotb_cmdproc_fixes", test_dir=HERE)
