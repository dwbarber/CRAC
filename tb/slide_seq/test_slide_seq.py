import json
import struct
import sys
from pathlib import Path

from common.run import run, REPO

sys.path.insert(0, str(REPO / "slides"))
sys.path.insert(0, str(Path(__file__).parent))

ROM_AW = 9


def _prepare(d):
    import standalone as sa
    from slide_ref import scripts
    sc = scripts()
    rom = sa.build_rom(sc, aw=ROM_AW)
    (d / "slide_rom.mem").write_text("".join(f"{w:08x}\n" for w in rom))
    (d / "rom.json").write_text(json.dumps(rom))
    # a different script set "in flash": slide 0 only writes MARK=0x55 (checks the power-up reload)
    alt = sa.build_rom([sa.wr(0x3F0, 0x55) + [0], sa.wr(0x3F0, 0x66) + [0]], aw=ROM_AW)
    used = 1 + 2 + 3 + 3
    (d / "rom_flash.json").write_text(json.dumps(list(struct.unpack(f"<{2 + used}I", sa.rom_image(alt[:used])))))


def test_slide_seq():
    build = REPO / "build" / "slide_seq"
    build.mkdir(parents=True, exist_ok=True)
    _prepare(build)
    run("slide_seq", [REPO / "fpga/basys3/slide_seq.sv"], "slide_seq", "cocotb_slide_seq",
        parameters={"ROM_AW": ROM_AW, "ROM_FILE": str(build / "slide_rom.mem"), "RST_CYC": 16},
        test_dir=Path(__file__).parent, env={"SLIDE_ROM_JSON": build / "rom.json"})


def test_rom_size_matches_top():
    """top_gpu's ROM must hold every word standalone.py can emit (2048 words once cut slides 11-17 off)."""
    import re
    import standalone as sa
    m = re.search(r"parameter int SLIDE_ROM_AW = (\d+)", (REPO / "fpga/basys3/top_gpu.sv").read_text())
    assert m and int(m.group(1)) == sa.ROM_AW
    m = re.search(r"parameter int    ROM_AW   = (\d+)", (REPO / "fpga/basys3/slide_seq.sv").read_text())
    assert m


def test_sw_flip():
    run("sw_flip", [REPO / "rtl/common/sync2.sv", REPO / "fpga/basys3/sw_flip.sv"], "sw_flip", "cocotb_sw_flip",
        parameters={"CYC": 20}, test_dir=Path(__file__).parent)
