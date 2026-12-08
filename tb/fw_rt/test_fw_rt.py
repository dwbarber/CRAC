"""Firmware system test: sw/demos/rt_scene.hex (libcrac, C) on the RV32I stand-in drives crac_croc_top
(CMDPROC, COPY, COMPUTE, RT, RT_FRAME, OVERLAY on) through the OBI bridge and the cmd_proc ring.
The bench preloads only the demo scene, camera, shade table and overlay font. FB0 must equal
cracmodel.rt_frame.render_rt_frame for the configured region and the overlay buffer must equal
cracmodel.overlay.draw_text of the caption (the firmware draws it with COPYs).
"""
import json
import shutil
import sys
import time
import pytest
from pathlib import Path

from common.run import REPO, run
from cracmodel import overlay as ov
from cracmodel import rt_frame as rf

HERE = Path(__file__).parent
sys.path.insert(0, str(REPO / "tb/libcrac"))
sys.path.insert(0, str(REPO / "tb/rt"))
from libcrac_host import demo_cfg  # noqa: E402
from rtfx import write_memh  # noqa: E402


def sources():
    rtl = [REPO / "rtl/pkg/crac_mem_pkg.sv", REPO / "rtl/pkg/crac_pkg.sv"] + sorted(
        p for p in (REPO / "rtl").rglob("*.sv") if p.parent.name not in ("pkg", "chip"))
    return [*rtl, REPO / "sim/verilator/qspi_fake.sv", REPO / "tb/croc/rv32i_obi_cpu.sv", HERE / "tb_fw_rt.sv"]


STAGE_F = 6     # crac_pkg::STAGE_F: RT unit + RT frame + 2 bpp overlay on top of Stage E


@pytest.mark.parametrize("stage", [0, STAGE_F])
def test_fw_rt_scene_bit_exact(stage):
    """rt_scene.hex renders the RT frame bit-exact: on the all-features bench (stage 0) and on the
    Stage F profile."""
    c = demo_cfg()
    fw_hex = REPO / "sw/demos/rt_scene.hex"
    assert fw_hex.exists(), "sw/demos/rt_scene.hex missing (make -C sw/demos)"
    scene = rf.demo_scene()
    mem = bytearray(rf.MEM_BYTES)
    rf.load_scene(mem, scene)
    font = ov.font_image(2)
    mem[ov.OVL_FONT_OFF:ov.OVL_FONT_OFF + len(font)] = font
    dumps = [["fb", rf.FB0_OFF, rf.FB0_OFF + rf.FB_BYTES - 1],
             ["ovl", ov.OVL_BUF_OFF, ov.OVL_BUF_OFF + ov.OVL_BUF_BYTES - 1]]

    def prep(b: Path):
        shutil.copy(fw_hex, b / "rt_scene.hex")
        write_memh(b / "mem_a.mem", mem)
        (b / "dumps.json").write_text(json.dumps(dumps))
        (b / "results.json").unlink(missing_ok=True)

    t0 = time.time()
    sim = run("fw_rt" if stage == 0 else f"fw_rt_stage{stage}", sources(), "tb_fw_rt", "cocotb_fw_rt",
              test_dir=HERE, prepare=prep, parameters={"STAGE": stage})
    res = json.loads((sim / "results.json").read_text())
    nspans = -(-c["H"] // c["SPAN_ROWS"])
    print(f"fw_rt stage {stage} [sim]: {c['W']}x{c['H']} in {nspans} spans, {res['cyc']} core clk, "
          f"wall {time.time() - t0:.0f} s")
    assert res["sentinel"] == 0x600DF00D, f"sentinel {res['sentinel']:#x}"
    assert res["cp_ctrl"] & 0x8 == 0, f"cmd_proc err (CP_CTRL={res['cp_ctrl']:#x})"
    assert res["fence"] == nspans + 1, f"CP_FENCE {res['fence']} != {nspans + 1}"
    assert res["ovl_ctrl"] == ov.OverlayCfg(enable=True).ctrl_word(), f"OVL_CTRL {res['ovl_ctrl']:#x}"
    assert res["underrun"] == 0, "scanout underrun"

    ref = rf.render_rt_frame(scene, c["X0"], c["Y0"], c["W"], c["H"])
    got_fb = bytes.fromhex(res["fb"])
    got, want = rf.fb_to_index(got_fb), ref["idx"]
    bad = (got != want).nonzero()
    assert not len(bad[0]), (f"{len(bad[0])} pixels differ; first x={bad[1][0]} y={bad[0][0]}: "
                             f"RTL {got[bad[0][0], bad[1][0]]} model {want[bad[0][0], bad[1][0]]}")
    assert got_fb == ref["fb"]
    reg = want[c["Y0"]:c["Y0"] + c["H"], c["X0"]:c["X0"] + c["W"]]
    assert len(set(reg.flatten().tolist())) >= 3, "region shows fewer than 3 shades"

    want_ovl = ov.draw_text(ov.new_buffer(), c["CAPTION_COL"], c["CAPTION_ROW"], c["CAPTION"])
    assert any(want_ovl), "empty caption"
    got_ovl = bytes.fromhex(res["ovl"])
    if got_ovl != bytes(want_ovl):
        i = next(k for k in range(len(want_ovl)) if got_ovl[k] != want_ovl[k])
        raise AssertionError(f"overlay byte {i:#x} (row {i // 128}): RTL {got_ovl[i]:#04x} model {want_ovl[i]:#04x}")
