from pathlib import Path
from common.run import run, REPO

def test_shader_core_vs_model():
    run("shader_core", [REPO / "rtl/raster/shader_core.sv"], "shader_core", "cocotb_shader", test_dir=Path(__file__).parent)
