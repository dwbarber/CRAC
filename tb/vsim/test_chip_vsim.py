"""Stage A full chip in Verilator (sim/verilator/tb_chip_vsim.sv): crac_top + zero-delay QSPI
fakes + a SNES pad model, no host. Power-up -> boot FSM loads the flash image -> geometry
engine -> raster. Frames are bit-exact with the golden model (geom.py -> raster.py), using
the pad states the engine logged; the logged pad states must equal the script."""
import subprocess
from pathlib import Path
import pytest
from common.run import REPO
from common.tb_unpack import unpack_fb
from cracmodel import geom, image, raster, record, shader, display, bake

def build_sim(name, defines):
    build = REPO / "build" / f"vsim_chip_{name}"
    build.mkdir(parents=True, exist_ok=True)
    rtl = [REPO / "rtl/pkg/crac_mem_pkg.sv", REPO / "rtl/pkg/crac_pkg.sv"] + sorted(p for p in (REPO / "rtl").rglob("*.sv")
                                                    if p.parent.name not in ("pkg", "chip"))
    srcs = [*rtl, REPO / "sim/verilator/qspi_fake.sv", REPO / "sim/verilator/tb_chip_vsim.sv"]
    subprocess.run(["verilator", "--binary", "--timing", "-j", "0", "-Wno-fatal", "-Wno-lint", "-Wno-style",
                    "--Mdir", str(build), "--top-module", "tb_chip_vsim", *defines, *map(str, srcs), "-o", "vsim"],
                   check=True, capture_output=True)
    return build

def sim(name, img: bytes, script, nframes, pad=True, handover=0, bake_words=None):
    build = build_sim(name, [f"-GNFRAMES={nframes}", f"-GPAD_CONNECTED={int(pad)}", f"-GHANDOVER_AT={handover}"])
    if bake_words:
        display.write_memh(record.to_bytes(bake_words), str(build / "bake.mem"))
    display.write_memh(img, str(build / "image.mem"))
    (build / "pad_script.mem").write_text("\n".join(f"{b:03x}" for b in list(script) + [0] * (64 - len(script))) + "\n")
    subprocess.run([str(build / "vsim")], cwd=build, check=True, capture_output=True, text=True, timeout=900)
    log = (build / "log.txt").read_text()
    assert "TIMEOUT" not in log, log
    return build, log.splitlines()

def poses(lines):
    return [(int(l.split()[3], 16), bool(int(l.split()[2]))) for l in lines if l.startswith("pose")]

def field(lines, key):
    return next(l.split()[1] for l in lines if l.startswith(key + " "))

def check_frames(build, frames_want, nframes):
    for k in range(nframes):
        got = unpack_fb(build / f"frame_{k}.mem")
        assert (got == frames_want[k]).all(), f"frame {k}: {(got != frames_want[k]).sum()} px differ"

P = lambda *ks: sum(1 << k for k in ks)
CUSTOM_PAL = [0x00, 0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07, 0x00, 0x10, 0x20, 0x30, 0x34, 0x38, 0x3C, 0x3F]

def test_chip_torus_fog_pad():
    nf = 4
    img = image.build(image.model_bytes(bake.torus(), scale=1.25, gouraud=True, dither=True, shader=True,
                                        pal_base=8), ntri=256, palette=CUSTOM_PAL, shader=shader.FOG)
    script = [0, P(geom.RIGHT, geom.A), P(geom.L_BTN, geom.DOWN), P(geom.SELECT, geom.B), 0, 0]
    build, lines = sim("torus", img, script, nf)
    assert field(lines, "boot") == "01"
    assert int(field(lines, "ctrl"), 16) == 0x00FF0435
    assert int(field(lines, "pal"), 16) == display.palette_packed(CUSTOM_PAL)
    pads = poses(lines)
    assert pads[:nf] == [(b, True) for b in script[:nf]], pads
    p = image.parse(img)
    r = raster.Renderer(prog=shader.FOG, plen=len(shader.FOG))
    want = [r.frame([(h, v) for h, v in record.parse(w) if h.op == record.OP_TRI])[0]
            for w in geom.run(p["payload"], p["ntri"], nf, geom.Pose(), pads)]
    check_frames(build, want, nf)

def test_chip_cube_no_pad():
    nf = 3
    img = image.cube_image()
    build, lines = sim("cube", img, [P(geom.START)] * 8, nf, pad=False)
    pads = poses(lines)
    assert all(pr is False and bt == 0 for bt, pr in pads), pads
    p = image.parse(img)
    r = raster.Renderer()
    want = [r.frame([(h, v) for h, v in record.parse(w) if h.op == record.OP_TRI])[0]
            for w in geom.run(p["payload"], p["ntri"], nf, geom.Pose(), pads)]
    check_frames(build, want, nf)

def test_chip_bake_image():
    """flags = 0: the payload is a raster-record bake; the boot FSM starts the M1 feeder."""
    nf = 2
    words = bake.torus_anim(4)
    img = image.build(record.to_bytes(words), geom_model=False)
    build, lines = sim("bake", img, [], nf)
    assert field(lines, "boot") == "01"
    assert int(field(lines, "ctrl"), 16) == 0x00FF0035
    r = raster.Renderer()
    frames = raster.split_frames(words)
    check_frames(build, [r.frame(frames[k])[0] for k in range(nf)], nf)

def raw_header(version=1, flags=1, ntri=12, size=384):
    import struct
    return (b"CRAC" + struct.pack("<BBHIHBB", version, flags, ntri, size, 1152, 0, 0) + bytes(48)).ljust(64 + size, b"\0")

BAD = {
    "blank":           (lambda: b"\xff" * 64,                           0x11),   # bad magic
    "version":         (lambda: raw_header(version=2),                   0x21),
    "size":            (lambda: raw_header(size=0x3C004)[:64],           0x31),   # payload too large
    "ntri4096":        (lambda: raw_header(ntri=4096, size=131072)[:64], 0x41),
    "ntri_gt_payload": (lambda: raw_header(ntri=13, size=384),           0x41),
}

@pytest.mark.parametrize("name", list(BAD))
def test_chip_bad_image(name):
    """Bad images: error code, colour bars on, run off, boot_done still raised for the host."""
    img, status = BAD[name][0](), BAD[name][1]
    _, lines = sim(f"bad_{name}", img, [], 0)
    assert int(field(lines, "boot"), 16) == status
    assert int(field(lines, "ctrl"), 16) == 0x00FF003C

def test_chip_handover_geometry_to_feeder():
    """Host clears CTRL.geom_en while running: the engine finishes its frame, then the feeder
    plays a bake. Every dumped frame is a whole geometry frame or a whole bake frame, in order."""
    nf, ho = 6, 2
    img = image.cube_image()
    words = bake.torus_anim(4)
    build, lines = sim("handover", img, [], nf, pad=False, handover=ho, bake_words=words)
    assert any(l.startswith("handover") for l in lines)
    p = image.parse(img)
    pads = poses(lines)
    geo = geom.run(p["payload"], p["ntri"], len(pads), geom.Pose(), pads)
    # the raster's input stream: whole geometry frames, then the bake from its start, no splice
    got = [int(x, 16) for x in (build / "raster_words.txt").read_text().split()]
    assert words[-1] >> 28 == record.OP_END_ANIM
    bake_stream = words[:-1] * 4                          # the feeder drops END_ANIM and loops
    k = next((k for k in range(1, len(geo) + 1)
              if got == (sum(geo[:k], []) + bake_stream)[:len(got)]), None)
    assert k is not None, "raster input is not whole geometry frames followed by the bake"
    assert int(field(lines, "geom_busy")) == 0, "geometry engine did not finish and go idle"
    r = raster.Renderer()
    seq = [[(h, v) for h, v in record.parse(w) if h.op == record.OP_TRI] for w in geo[:k]] + raster.split_frames(words)
    check_frames(build, [r.frame(f)[0] for f in seq[:nf]], nf)
