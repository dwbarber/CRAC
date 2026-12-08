"""crac_csr IRQ_STATUS write-1-to-clear against same-cycle events."""
from pathlib import Path
from common.run import REPO, run

HERE = Path(__file__).parent


def test_irq_w1c_keeps_new_event():
    srcs = [REPO / "rtl/pkg/crac_mem_pkg.sv", REPO / "rtl/pkg/crac_pkg.sv", REPO / "rtl/csr/crac_csr.sv"]
    run("csr_irq", srcs, "crac_csr", "cocotb_csr_irq", test_dir=HERE)
