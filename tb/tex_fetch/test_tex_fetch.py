"""tex_fetch: 4 bpp texel reader with a 1-byte last-read cache, against a Python texture memory."""
from pathlib import Path
import pytest
from common.run import run, REPO

HERE = Path(__file__).parent
SRCS = [REPO / "rtl/pkg/crac_mem_pkg.sv", REPO / "rtl/raster/tex_fetch.sv"]

@pytest.mark.parametrize("seed", [1, 2, 3])
def test_tex_fetch(seed):
    run(f"tex_fetch_{seed}", SRCS, "tex_fetch", "cocotb_tex_fetch", test_dir=HERE, env=dict(SEED=seed))
