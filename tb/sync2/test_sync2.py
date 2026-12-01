from pathlib import Path
from common.run import run, REPO

def test_sync2():
    run("sync2", [REPO / "rtl/pkg/crac_mem_pkg.sv", REPO / "rtl/pkg/crac_pkg.sv", REPO / "rtl/common/sync2.sv"], "sync2", "cocotb_sync2",
        parameters={"W": 4}, test_dir=Path(__file__).parent)
