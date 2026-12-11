"""psram_ctrl (arbiter + split + PHY + init) against the timing model, both corners."""
from pathlib import Path
import pytest
from common.run import run, corner, REPO, PSRAM_MODEL
from cracmodel.display import write_memh

HERE = Path(__file__).parent
SRCS = [PSRAM_MODEL / "rtl/aps6404l.v", PSRAM_MODEL / "rtl/qspi_pmod.v", REPO / "tb/models/w25q128.v",
        *sorted((REPO / "rtl/psram_ctrl").glob("*.sv")), REPO / "fpga/soak/prbs_soak.sv", HERE / "tb_psram_ctrl.sv"]

def flash_image(build: Path, n=1 << 16):
    write_memh(bytes((a * 7 + (a >> 8)) & 0xFF for a in range(n)), str(build / "flash.mem"))

CASES = [("max", 0, 1), ("min", 1, 1), ("max", 0, 2), ("min", 1, 2)]

@pytest.mark.parametrize("cname,mode,div", CASES)
@pytest.mark.parametrize("case", ["init_and_directed", "soak_with_scanout_probe", "p4_alone"])
def test_psram_ctrl(cname, mode, div, case):
    p = corner(cname); p["DELAY_MODE"] = mode
    run(f"psram_ctrl_{cname}_div{div}", SRCS, "tb_psram_ctrl", "cocotb_psram_ctrl", parameters=p,
        includes=[PSRAM_MODEL / "rtl"], test_dir=HERE, env=dict(DIV=div), prepare=flash_image, testcase=case)
