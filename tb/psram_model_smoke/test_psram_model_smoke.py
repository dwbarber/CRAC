import pytest
from pathlib import Path
from common.run import run, corner, PSRAM_MODEL

HERE = Path(__file__).parent

@pytest.mark.parametrize("corner_name,delay_mode", [("max", 0), ("min", 1)])
def test_psram_model_smoke(corner_name, delay_mode):
    params = corner(corner_name)
    params["DELAY_MODE"] = delay_mode
    run(f"psram_model_smoke_{corner_name}",
        [PSRAM_MODEL / "rtl" / "aps6404l.v", PSRAM_MODEL / "rtl" / "qspi_pmod.v", HERE / "tb_top.sv"],
        "tb_top", "cocotb_smoke", parameters=params, includes=[PSRAM_MODEL / "rtl"], test_dir=HERE)
