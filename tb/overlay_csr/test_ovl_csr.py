"""Fast crac_core check of the overlay CSR block (addon/17): OVERLAY_EN=1 (2 bpp and 1 bpp builds)
and OVERLAY_EN=0 (window falls through, reads 0)."""
from pathlib import Path
import pytest
from common.run import REPO, run

HERE = Path(__file__).parent


@pytest.mark.parametrize("en,bpp,replay", [(1, 2, 1), (1, 1, 0), (0, 2, 1)])
def test_ovl_csr(en, bpp, replay):
    rtl = [REPO / "rtl/pkg/crac_mem_pkg.sv", REPO / "rtl/pkg/crac_pkg.sv"] + sorted(
        p for p in (REPO / "rtl").rglob("*.sv") if p.parent.name not in ("pkg", "chip"))
    srcs = [*rtl, REPO / "sim/verilator/qspi_fake.sv", HERE / "tb_ovl_csr.sv"]
    run(f"ovl_csr_{en}{bpp}{replay}", srcs, "tb_ovl_csr", "cocotb_ovl_csr",
        parameters=dict(OVERLAY_EN=en, OVL_BPP=bpp, OVL_REPLAY=replay), test_dir=HERE, env=dict(OVERLAY_EN=en))
