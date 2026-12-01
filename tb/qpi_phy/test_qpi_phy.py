"""qpi_phy against the APS6404L timing model (both corners) and the W25Q128 model.
The tap sweep must match the analytic capture window (third_party/psram_model/tools/qspi_timing.py)."""
from pathlib import Path
import importlib.util
import pytest
from common.run import run, corner, REPO, PSRAM_MODEL
from cracmodel.display import write_memh

HERE = Path(__file__).parent
SRCS = [PSRAM_MODEL / "rtl/aps6404l.v", PSRAM_MODEL / "rtl/qspi_pmod.v", REPO / "tb/models/w25q128.v",
        REPO / "rtl/psram_ctrl/qpi_phy.sv", HERE / "tb_phy.sv"]
T_KOH, T_ACLK = 1.5, {0: 5.5, 1: 2.0}

def flash_image(build: Path, n=1 << 16):
    write_memh(bytes((a * 7 + (a >> 8)) & 0xFF for a in range(n)), str(build / "flash.mem"))

def params(cname, mode):
    p = corner(cname); p["DELAY_MODE"] = mode
    return p

CORNERS = [("max", 0, 1), ("min", 1, 1), ("max", 0, 2), ("min", 1, 2)]

def _run(cname, mode, div, case):
    return run(f"qpi_phy_{cname}_div{div}", SRCS, "tb_phy", "cocotb_phy", parameters=params(cname, mode),
               includes=[PSRAM_MODEL / "rtl"], test_dir=HERE, env=dict(DIV=div), prepare=flash_image,
               testcase=case)

@pytest.mark.parametrize("cname,mode,div", CORNERS)
def test_phy_data(cname, mode, div):
    _run(cname, mode, div, "init_ids_and_data")

def test_phy_tcem_caught():
    _run("max", 0, 1, "tcem_violation_is_caught")

@pytest.mark.parametrize("cname,mode,div", CORNERS)
def test_phy_sweep(cname, mode, div):
    p = params(cname, mode)
    build = _run(cname, mode, div, "sample_delay_sweep")
    got = [bool(int(x)) for x in (build / "sweep.txt").read_text().split()]
    t_sck = 2 * div * 20.0
    open_ = p["T_SCK_OUT"] + T_ACLK[mode] + p["T_SD_IN"]
    close = t_sck + p["T_SCK_OUT"] + T_KOH + p["T_SD_IN"]
    want = [open_ < k * 10.0 < close for k in range(16)]
    assert got == want, f"taps passing {[k for k in range(16) if got[k]]} != predicted {[k for k in range(16) if want[k]]}"

def test_sweep_intersection_matches_qspi_timing():
    """Taps passing at BOTH corners must equal qspi_timing.py's guaranteed window at 25 MHz."""
    spec = importlib.util.spec_from_file_location("qspi_timing", PSRAM_MODEL / "tools/qspi_timing.py")
    qt = importlib.util.module_from_spec(spec); spec.loader.exec_module(qt)
    _, op, cl = qt.window(25.0, "basys3")
    a = [bool(int(x)) for x in (REPO / "build/qpi_phy_max_div1/sample_delay_sweep/sweep.txt").read_text().split()]
    b = [bool(int(x)) for x in (REPO / "build/qpi_phy_min_div1/sample_delay_sweep/sweep.txt").read_text().split()]
    both = [k for k in range(16) if a[k] and b[k]]
    assert both == [k for k in range(16) if op <= k * 10.0 <= cl] == [2, 3, 4]
