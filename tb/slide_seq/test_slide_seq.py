import json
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


def test_slide_seq():
    build = REPO / "build" / "slide_seq"
    build.mkdir(parents=True, exist_ok=True)
    _prepare(build)
    run("slide_seq", [REPO / "fpga/basys3/slide_seq.sv"], "slide_seq", "cocotb_slide_seq",
        parameters={"ROM_AW": ROM_AW, "ROM_FILE": str(build / "slide_rom.mem"), "RST_CYC": 16},
        test_dir=Path(__file__).parent, env={"SLIDE_ROM_JSON": build / "rom.json"})
