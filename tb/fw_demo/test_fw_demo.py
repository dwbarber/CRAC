"""Firmware system tests: sw/demos/{mandel_zoom,story,blur,pong}.hex (libcrac, C) on the RV32I stand-in
drive crac_croc_top (CMDPROC, COPY, COMPUTE, TENSOR, OVERLAY on) through the OBI bridge and the
cmd_proc ring. Every PSRAM region the firmware writes, the raster frames (pong) and the status words
must equal tb/fw_demo/demo_ref.py (golden models only).
"""
import json
import re
import shutil
import sys
import time
from pathlib import Path

import pytest

from common.run import REPO, run
from common.tb_unpack import unpack_fb

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(REPO / "tb/rt"))
import demo_ref as dr  # noqa: E402
from rtfx import write_memh  # noqa: E402

REFS = {"mandel_zoom": dr.ref_mandel_zoom, "story": dr.ref_story, "blur": dr.ref_blur,
        "pong": dr.ref_pong, "vtx_cull": dr.ref_vtx_cull, "stage_d": dr.ref_stage_d,
        "mandel_zoom_e": lambda: dr.ref_stage_e("mandel_zoom_e"), "story_e": lambda: dr.ref_stage_e("story_e")}


def sources():
    rtl = [REPO / "rtl/pkg/crac_mem_pkg.sv", REPO / "rtl/pkg/crac_pkg.sv"] + sorted(
        p for p in (REPO / "rtl").rglob("*.sv") if p.parent.name not in ("pkg", "chip"))
    return [*rtl, REPO / "sim/verilator/qspi_fake.sv", REPO / "tb/croc/rv32i_obi_cpu.sv", HERE / "tb_fw_demo.sv"]


def sram_words(name: str) -> int:
    m = re.search(rf"^SRAM_{name}\s*:=\s*(\d+)", (REPO / "sw/demos/Makefile").read_text(), re.M)
    return int(m.group(1)) // 4


@pytest.mark.parametrize("name", list(REFS))
def test_fw_demo_bit_exact(name):
    fw_hex = REPO / f"sw/demos/{name}.hex"
    assert fw_hex.exists(), f"sw/demos/{name}.hex missing (make -C sw/demos)"
    ref = REFS[name]()
    mem = bytearray(0x10_0000)
    for off, b in ref["preload"].items():
        mem[off:off + len(b)] = b

    def prep(b: Path):
        shutil.copy(fw_hex, b / "fw.hex")
        write_memh(b / "mem_a.mem", mem)
        (b / "dumps.json").write_text(json.dumps([list(d) for d in ref["dumps"]]))
        for f in [b / "results.json", *b.glob("frame_*.mem")]:
            f.unlink(missing_ok=True)

    t0 = time.time()
    sim = run(f"fw_demo_{name}", sources(), "tb_fw_demo", "cocotb_fw_demo", test_dir=HERE, prepare=prep,
              parameters={"SRAM_WORDS": sram_words(name), "STAGE": ref.get("stage", 0)})
    res = json.loads((sim / "results.json").read_text())
    print(f"fw_demo {name} [sim]: {res['cyc']} core clk, {res['nframes']} raster frames, "
          f"wall {time.time() - t0:.0f} s")
    assert res["sentinel"] == dr.DEMO_OK, f"sentinel {res['sentinel']:#x}"
    assert res["fence"] == ref["fences"], f"CP_FENCE {res['fence']} != {ref['fences']}"
    if ref["w1"] is None:       # stage_d: w1 = PERF_RASTER_CYC of the last frame (one 320x240 frame)
        assert res["w0"] == ref["w0"], hex(res["w0"])
        assert 1000 < res["w1"] < 2_000_000, f"PERF_RASTER_CYC {res['w1']}"
        print(f"fw_demo {name}: last frame raster {res['w1']} core clk [sim]")
    else:
        assert (res["w0"], res["w1"]) == (ref["w0"], ref["w1"]), (hex(res["w0"]), hex(res["w1"]))
    assert res["underrun"] == 0, "scanout underrun"
    for tag, lo, _ in ref["dumps"]:
        got, want = bytes.fromhex(res[tag]), ref["want"][tag]
        if got != want:
            i = next(k for k in range(len(want)) if got[k] != want[k])
            raise AssertionError(f"{name} {tag} byte {lo + i:#x}: RTL {got[i]:#04x} model {want[i]:#04x}")
    if "frames" in ref:
        assert res["nframes"] == len(ref["frames"]), f"{res['nframes']} raster frames"
        for k, want in enumerate(ref["frames"]):
            got = unpack_fb(sim / f"frame_{k}.mem")
            assert (got == want).all(), f"frame {k}: {(got != want).sum()} px differ"


def test_fw_demo_story_stories260k_weights():
    """W3: sw/demos/story.hex running in RTL with quantized stories260K weight slices is bit-exact."""
    fw_hex = REPO / "sw/demos/story.hex"
    assert fw_hex.exists(), "sw/demos/story.hex missing (make -C sw/demos)"
    ref, src = dr.ref_story_stories260k()
    mem = bytearray(0x10_0000)
    for off, b in ref["preload"].items():
        mem[off:off + len(b)] = b

    def prep(b: Path):
        shutil.copy(fw_hex, b / "fw.hex")
        write_memh(b / "mem_a.mem", mem)
        (b / "dumps.json").write_text(json.dumps([list(d) for d in ref["dumps"]]))
        (b / "results.json").unlink(missing_ok=True)

    t0 = time.time()
    sim = run("fw_demo_story_stories260k", sources(), "tb_fw_demo", "cocotb_fw_demo", test_dir=HERE, prepare=prep,
              parameters={"SRAM_WORDS": sram_words("story")})
    res = json.loads((sim / "results.json").read_text())
    print(f"fw_demo story ({src}) [sim]: {res['cyc']} core clk, wall {time.time() - t0:.1f} s, text={ref['text']!r}")
    assert res["sentinel"] == dr.DEMO_OK, f"sentinel {res['sentinel']:#x}"
    assert res["fence"] == ref["fences"]
    assert (res["w0"], res["w1"]) == (ref["w0"], ref["w1"])
    assert res["underrun"] == 0
    for tag, lo, _ in ref["dumps"]:
        got, want = bytes.fromhex(res[tag]), ref["want"][tag]
        assert got == want, f"stories260k story {tag} mismatch"
