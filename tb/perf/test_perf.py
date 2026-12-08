"""Tests for rtl/csr/perf_counters.sv (unit + core CSR integration)."""
from pathlib import Path
from common.run import REPO, run

HERE = Path(__file__).parent


def test_perf_counters_unit():
    srcs = [
        REPO / "rtl/pkg/crac_mem_pkg.sv",
        REPO / "rtl/pkg/crac_pkg.sv",
        REPO / "rtl/csr/perf_counters.sv",
        HERE / "tb_perf.sv",
    ]
    run("perf_unit", srcs, "tb_perf", "cocotb_perf", test_dir=HERE)


def test_perf_core_integration():
    """crac_core with PERF_EN=1: PERF_RASTER_CYC matches RASTER_CYCLES and PERF_LINK_P1 matches P1 link busy."""
    rtl = [REPO / "rtl/pkg/crac_mem_pkg.sv", REPO / "rtl/pkg/crac_pkg.sv"] + sorted(
        p for p in (REPO / "rtl").rglob("*.sv")
        if p.parent.name not in ("pkg", "chip")
    )
    srcs = [*rtl, REPO / "sim/verilator/qspi_fake.sv", HERE / "tb_perf_core.sv"]
    run("perf_core", srcs, "tb_perf_core", "cocotb_perf_core", test_dir=HERE)
