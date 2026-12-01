"""crac_fpga_top over its UART pin with the memory models on the Pmod pins (M1.2 bring-up path)."""
from pathlib import Path
from common.run import run, corner, REPO, PSRAM_MODEL

HERE = Path(__file__).parent

def srcs():
    rtl = [REPO / "rtl/pkg/crac_mem_pkg.sv", REPO / "rtl/pkg/crac_pkg.sv"] + sorted(p for p in (REPO / "rtl").rglob("*.sv") if p.parent.name != "pkg")
    fpga = sorted(p for p in (REPO / "fpga").rglob("*.sv") if p.name != "crac_m1_1_top.sv" and p.parent.name != "bram")
    return [PSRAM_MODEL / "rtl/aps6404l.v", PSRAM_MODEL / "rtl/qspi_pmod.v", REPO / "tb/models/w25q128.v",
            *rtl, *fpga, REPO / "tb/fpga_stubs/xilinx_stubs.sv", HERE / "tb_fpga_full.sv"]

def test_fpga_full_uart():
    run("fpga_full", srcs(), "tb_fpga_full", "cocotb_fpga_full", parameters=corner("max"),
        includes=[PSRAM_MODEL / "rtl"], test_dir=HERE)
