from pathlib import Path
from common.run import run, REPO

def test_raster_div():
    run("raster_div", [REPO / "rtl/raster/raster_div.sv"], "raster_div", "cocotb_div", test_dir=Path(__file__).parent)
