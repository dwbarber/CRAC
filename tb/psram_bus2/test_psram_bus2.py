"""Dual QSPI PSRAM bus verification against APS6404L timing models (single vs dual speedup)."""
from pathlib import Path
from common.run import PSRAM_MODEL, REPO, corner, run

HERE = Path(__file__).parent


def test_psram_bus2_concurrent_speedup():
    srcs = [
        PSRAM_MODEL / "rtl/aps6404l.v",
        PSRAM_MODEL / "rtl/qspi_pmod.v",
        REPO / "tb/models/w25q128.v",
        REPO / "rtl/pkg/crac_mem_pkg.sv",
        REPO / "rtl/pkg/crac_pkg.sv",
        *sorted((REPO / "rtl/psram_ctrl").glob("*.sv")),
        HERE / "tb_psram_bus2.sv",
    ]
    cycles = {}
    for bus2 in (0, 1):
        p = corner("max")
        p["DELAY_MODE"] = 0
        p["PSRAM_BUS2_EN"] = bus2
        cf = f"cyc_bus2_{bus2}.txt"
        b = run(
            f"psram_bus2_{bus2}", srcs, "tb_psram_bus2", "cocotb_psram_bus2",
            parameters=p, includes=[PSRAM_MODEL / "rtl"], test_dir=HERE,
            env=dict(CYCLES_FILE=cf),
        )
        cycles[bus2] = int((b / cf).read_text().strip())

    speedup = cycles[0] / cycles[1]
    assert speedup > 1.6, f"expected dual-bus concurrent speedup >1.6x, got {speedup:.2f}x ({cycles})"
