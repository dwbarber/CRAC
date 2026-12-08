"""Tests for rtl/feeder/anim_ctrl.sv (gamepad scene select, flipbook, bounce, tex scroll)."""
from pathlib import Path
from common.run import REPO, run

HERE = Path(__file__).parent


def test_anim_ctrl_all_features():
    srcs = [
        REPO / "rtl/pkg/crac_mem_pkg.sv",
        REPO / "rtl/pkg/crac_pkg.sv",
        REPO / "rtl/feeder/anim_ctrl.sv",
        HERE / "tb_anim.sv",
    ]
    run("anim_ctrl", srcs, "tb_anim", "cocotb_anim", test_dir=HERE)
