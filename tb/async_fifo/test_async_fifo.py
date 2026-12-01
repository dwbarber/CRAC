from pathlib import Path
import pytest
from common.run import run, REPO

HERE = Path(__file__).parent

@pytest.mark.parametrize("name,wper,rper,same", [
    ("core50_pix25", 20000, 39750, 0),    # the real ratio
    ("slow_writer",  39750, 20000, 0),    # reader faster than writer
    ("same_clock",   20000, 20000, 1),    # core = pix (FPGA bring-up variant)
])
def test_async_fifo(name, wper, rper, same):
    run(f"async_fifo_{name}", [REPO / "rtl/common/sync2.sv", REPO / "rtl/common/async_fifo.sv", HERE / "tb_async_fifo.sv"],
        "tb_async_fifo", "cocotb_async_fifo", parameters={"SAME_CLK": same}, test_dir=HERE,
        env=dict(WPER=wper, RPER=rper, SAME=same))
