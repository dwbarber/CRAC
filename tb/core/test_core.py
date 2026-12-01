"""crac_core integration (M1.2 IDs via CSR, M1.4 scanout from PSRAM) on the timing model."""
from pathlib import Path
import pytest
from common.run import run, corner, REPO, PSRAM_MODEL
from cracmodel import display, frame, bake, raster, record
import numpy as np

HERE = Path(__file__).parent

def srcs():
    rtl = [REPO / "rtl/pkg/crac_mem_pkg.sv", REPO / "rtl/pkg/crac_pkg.sv"] + sorted(p for p in (REPO / "rtl").rglob("*.sv") if p.parent.name != "pkg")
    return [PSRAM_MODEL / "rtl/aps6404l.v", PSRAM_MODEL / "rtl/qspi_pmod.v", REPO / "tb/models/w25q128.v",
            *rtl, REPO / "fpga/soak/prbs_soak.sv", HERE / "tb_core.sv"]

def preload(build: Path):
    display.write_memh(frame.pack_fb(display.test_fb()), str(build / "fb.mem"))

def frames_from_dump(path):
    from display.test_display import frames_from_dump as f    # same pin format
    return f(path)

def _run(case, cname="max", mode=0, env=None, extra=None, prepare=preload, tag=""):
    p = corner(cname); p["DELAY_MODE"] = mode; p.update(extra or {})
    return run(f"core_{cname}{tag}", srcs(), "tb_core", "cocotb_core", parameters=p, includes=[PSRAM_MODEL / "rtl"],
               test_dir=HERE, env=env or {}, prepare=prepare, testcase=case)

def test_core_ids_port3():
    _run("ids_and_port3")

@pytest.mark.parametrize("cname,mode,soak", [("max", 0, 0), ("min", 1, 1)])
def test_core_scanout_from_psram(cname, mode, soak):
    build = _run("scanout_from_psram", cname, mode, env=dict(FRAMES=2, SOAK=soak))
    ur, passes, errs = (int(x) for x in (build / "result.txt").read_text().split())
    assert ur == 0 and errs == 0
    if soak:
        assert passes >= 2, "contention traffic should make progress during scanout"
    imgs = frames_from_dump(build / "dump.txt")
    want = display.vga_from_index(display.test_fb())
    assert len(imgs) >= 2
    for k, img in enumerate(imgs[-2:]):
        bad = (img != want).sum()
        assert bad == 0, f"frame {k}: {bad} wrong pixels"


def _bake_words(nframes):
    return bake.cube_anim(nframes)

@pytest.mark.parametrize("src,qe", [("flash", 1), ("flash", 0), ("psram", 1)])
def test_core_render(src, qe):
    """M1.5 / M1.7 in sim: baked cube from flash (quad or 1-bit) or PSRAM -> RTL frames bit-exact."""
    words = _bake_words(8)
    data = record.to_bytes(words)
    def prep(b):
        preload(b)
        display.write_memh(data, str(b / "bake.mem"))
    extra = {"FLASH_QE": qe}
    if src == "flash":
        extra["FLASH_INIT"] = "bake.mem"; base = "0x0"
    else:
        extra["BAKE_PSRAM"] = "bake.mem"; base = "0x1040000"
    from common.tb_unpack import unpack_fb
    nf = 2
    build = _run("render_frames", "max", 0, env=dict(NFRAMES=nf, FEED_BASE=base, FEED_1BIT=0),
                 extra=extra, prepare=prep, tag=f"_{src}{qe}")
    frames = raster.split_frames(words)
    r = raster.Renderer()
    for k in range(nf):
        want, _ = r.frame(frames[k])
        got = unpack_fb(build / f"frame_{k}.mem")
        bad = np.argwhere(got != want)
        assert bad.size == 0, f"frame {k}: {len(bad)} px differ"

def test_core_flash_program_via_tool():
    """The host tool's flash-programming sequence works through the RTL; the result renders."""
    words = bake.cube_anim(2)
    data = record.to_bytes(words)
    def prep(b):
        preload(b)
        (b / "bake.hex").write_text(data.hex())
    from common.tb_unpack import unpack_fb
    build = _run("flash_program_via_tool", "max", 0, env=dict(TOOLS=str(REPO / "tools")),
                 extra={"FLASH_QE": 0}, prepare=prep, tag="_prog")
    want, _ = raster.Renderer().frame(raster.split_frames(words)[0])
    got = unpack_fb(build / "frame_0.mem")
    assert (got == want).all(), f"{(got != want).sum()} px differ"

def test_core_render_torus_min_corner():
    """Full system at the min (hold-side) corner, Gouraud + dither torus (256 tris) from PSRAM."""
    words = bake.torus_anim(8)
    data = record.to_bytes(words)
    def prep(b):
        preload(b)
        display.write_memh(data, str(b / "bake.mem"))
    from common.tb_unpack import unpack_fb
    build = _run("render_frames", "min", 1, env=dict(NFRAMES=2, FEED_BASE="0x1040000", FEED_1BIT=0),
                 extra={"BAKE_PSRAM": "bake.mem"}, prepare=prep, tag="_torus")
    frames = raster.split_frames(words)
    r = raster.Renderer()
    for k in range(2):
        want, _ = r.frame(frames[k])
        got = unpack_fb(build / f"frame_{k}.mem")
        assert (got == want).all(), f"frame {k}: {(got != want).sum()} px differ"
