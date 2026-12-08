"""Pytest wrappers for rtl/common/client_mux.sv fairness & starvation-bound tests (T2)."""
from pathlib import Path
from common.run import REPO, run

HERE = Path(__file__).parent
SRCS = [
    REPO / "rtl/common/client_mux.sv",
    HERE / "tb_client_mux.sv",
]


def test_client_mux_all7_fairness_rr():
    run(
        "client_mux_rr",
        SRCS,
        "tb_client_mux",
        "cocotb_client_mux",
        parameters={"N": 7, "HIGH_PRI_0": 0},
        testcase="fairness_all_7_slots_rr",
        test_dir=HERE,
    )


def test_client_mux_high_pri_0_starvation_bound():
    run(
        "client_mux_hp0",
        SRCS,
        "tb_client_mux",
        "cocotb_client_mux",
        parameters={"N": 7, "HIGH_PRI_0": 1},
        testcase="high_pri_0_saturation_fairness_and_starvation_bound",
        test_dir=HERE,
    )
