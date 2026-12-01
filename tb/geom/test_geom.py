"""geom_engine vs model/cracmodel/geom.py: every record word bit-exact, with a scripted
gamepad, a randomly drained FIFO, memory jitter and near-plane rejects."""
from pathlib import Path
import pytest
from common.run import run, REPO
from cracmodel import geom, image, bake, record

HERE = Path(__file__).parent
SRCS = [REPO / "rtl/pkg/crac_mem_pkg.sv", REPO / "rtl/pkg/crac_pkg.sv", REPO / "rtl/raster/raster_div.sv", REPO / "rtl/geom/sin_rom.sv",
        REPO / "rtl/geom/geom_engine.sv", REPO / "tb/models/mem_fake.sv", HERE / "tb_geom.sv"]

P = lambda *ks: sum(1 << k for k in ks)
SCRIPTS = {
    # (model, regs, pads per frame (buttons, present), pose kwargs)
    "torus_spin": ("torus", {}, [(0, False)] * 3, {}),
    "cube_pad":   ("cube", {}, [(P(geom.RIGHT, geom.A), True), (P(geom.UP, geom.L_BTN), True),
                                (P(geom.SELECT), True), (P(geom.SELECT, geom.B), True),
                                (P(geom.START, geom.LEFT, geom.R_BTN), True), (0xFFF, False)], {}),
    "near_reject": ("torus", {3: 400, 4: 0x00E54010, 5: 0x000005FE}, [(0, False)] * 3,
                    dict(dist=400, ax=0x10, ay=0x40, al=0xE5, spin=(-2, 5, 0))),
}

def model_for(name):
    if name == "torus":
        return image.model_bytes(bake.torus(nu=8, nv=4), scale=1.25, gouraud=True, dither=True)
    return image.model_bytes(bake.cube(), scale=1.1, pal_base=4, gouraud=False, dither=False)

@pytest.mark.parametrize("sc", list(SCRIPTS))
def test_geom(sc):
    mname, regs, pads, pose_kw = SCRIPTS[sc]
    m = model_for(mname); ntri = len(m) // 32
    regs = {2: ntri, **regs}
    def prep(b):
        (b / "model.mem").write_text("\n".join(f"{x:02x}" for x in m) + "\n")
        (b / "pads.mem").write_text("\n".join(f"{(pr << 12) | bt:04x}" for bt, pr in pads + [(0, False)] * 8) + "\n")
    build = run(f"geom_{sc}", SRCS, "tb_geom", "cocotb_geom", test_dir=HERE, testcase="frames",
                env=dict(NFRAMES=len(pads), REGS=",".join(f"{k}={v:#x}" for k, v in regs.items())), prepare=prep)
    got = [int(x, 16) for x in (build / "words.txt").read_text().split()]
    want = sum(geom.run(m, ntri, len(pads), geom.Pose(**pose_kw), pads), [])
    assert len(got) >= len(want)
    for i, (g, w) in enumerate(zip(got, want)):
        assert g == w, f"word {i}: got {g:08x} want {w:08x}"
    if sc == "near_reject":
        nt = sum(1 for h, _ in record.parse(want) if h.op == record.OP_TRI)
        assert nt < ntri * len(pads), "scenario should reject some triangles"

def test_sin_rom():
    run("geom_sin", SRCS, "tb_geom", "cocotb_geom", test_dir=HERE, testcase="sin_table",
        prepare=lambda b: ((b / "model.mem").write_text("00\n"), (b / "pads.mem").write_text("0\n")))

# ---------------------------------------------------------------- gate level
# The Yosys netlist (realistic standard-cell gate set) must give the same
# words: catches places where synthesis reads the SystemVerilog differently from the simulators.
import subprocess

def gate_netlist():
    out = REPO / "build" / "geom_gl" / "geom_engine_gl.v"
    out.parent.mkdir(parents=True, exist_ok=True)
    rtl = " ".join(str(p) for p in SRCS[:5])     # both packages, raster_div, sin_rom, geom_engine
    subprocess.run(["yosys", "-q", "-p", f"read_verilog -sv {rtl}; synth -flatten -top geom_engine; "
                    "abc -g AND,NAND,OR,NOR,XOR,XNOR,ANDNOT,ORNOT,MUX,AOI3,OAI3,AOI4,OAI4; opt_clean; "
                    f"write_verilog -noattr {out}"], check=True, capture_output=True)
    return out

@pytest.mark.parametrize("sc", ["cube_pad", "near_reject"])
def test_geom_gate_level(sc):
    mname, regs, pads, pose_kw = SCRIPTS[sc]
    m = model_for(mname); ntri = len(m) // 32
    regs = {2: ntri, **regs}
    def prep(b):
        (b / "model.mem").write_text("\n".join(f"{x:02x}" for x in m) + "\n")
        (b / "pads.mem").write_text("\n".join(f"{(pr << 12) | bt:04x}" for bt, pr in pads + [(0, False)] * 8) + "\n")
    srcs = [gate_netlist(), REPO / "rtl/geom/sin_rom.sv", REPO / "tb/models/mem_fake.sv", HERE / "tb_geom.sv"]
    build = run(f"geom_gl_{sc}", srcs, "tb_geom", "cocotb_geom", test_dir=HERE, testcase="frames",
                env=dict(NFRAMES=len(pads), REGS=",".join(f"{k}={v:#x}" for k, v in regs.items())), prepare=prep)
    got = [int(x, 16) for x in (build / "words.txt").read_text().split()]
    want = sum(geom.run(m, ntri, len(pads), geom.Pose(**pose_kw), pads), [])
    assert got[:len(want)] == want, next(f"word {i}: got {g:08x} want {w:08x}" for i, (g, w) in enumerate(zip(got, want)) if g != w)


def test_obj_reg_block_vsync_and_xform():
    """Mid-frame CSR writes wait until vsync; per-object translate/scale matches geom.run_scene,
    and 1-object default ObjEntry matches Stage A bit-exact."""
    m = model_for("cube")
    ntri = len(m) // 32
    # Object A: identity position/scale, matches Stage A
    obj_a = geom.ObjEntry(
        model_base=0x1040000, ntri=ntri,
        flags=geom.OBJ_FLAG_VISIBLE | geom.OBJ_FLAG_PAD | geom.OBJ_FLAG_SPIN,
        pos=(0, 0, 0), scale=256, ax=geom.AX0, ay=geom.AY0, sp_ax=1, sp_ay=3,
    )
    # Object B: shifted (-0.75, +0.50, +0.25) Q8.8, half scale (128), blue palette override
    obj_b = geom.ObjEntry(
        model_base=0x1040000, ntri=ntri,
        flags=geom.OBJ_FLAG_VISIBLE | geom.OBJ_FLAG_SPIN | geom.OBJ_FLAG_PAL_OVR,
        pal_offset=12 | (1 << 4),
        pos=(-192, 128, 64), scale=128, ax=10, ay=40, sp_ax=2, sp_ay=5,
    )
    srcs = [
        REPO / "rtl/pkg/crac_mem_pkg.sv", REPO / "rtl/pkg/crac_pkg.sv",
        REPO / "rtl/raster/raster_div.sv", REPO / "rtl/geom/sin_rom.sv",
        REPO / "rtl/geom/obj_reg_block.sv", REPO / "rtl/geom/geom_engine.sv",
        REPO / "tb/models/mem_fake.sv", HERE / "tb_geom_obj.sv",
    ]
    build = run(
        "geom_obj_b1a", srcs, "tb_geom_obj", "cocotb_geom_obj", test_dir=HERE,
        testcase="obj_shadow_and_xform",
        env=dict(OBJ_A=obj_a.pack().hex(), OBJ_B=obj_b.pack().hex()),
        prepare=lambda b: (b / "model.mem").write_text("\n".join(f"{x:02x}" for x in m) + "\n"),
    )
    got = [int(x, 16) for x in (build / "words.txt").read_text().split()]
    models = {0x1040000: m}
    # Frame 0 & 1 ran Object A (Stage A bit-exact!), Frame 2 ran Object B (after vsync)
    f_stage_a = geom.run(m, ntri, 2)
    f_b_seq = geom.run_scene([obj_a], models, 2, single_obj_mode=True)
    assert f_b_seq == f_stage_a
    f_obj_b = geom.run_scene([obj_b], models, 3, single_obj_mode=True)[2]
    frames_got, cur = [], []
    for w in got:
        cur.append(w)
        if w == 0x20000001:
            frames_got.append(cur); cur = []
    assert len(frames_got) >= 3
    for fi, (gf, wf) in enumerate(((frames_got[0], f_stage_a[0]), (frames_got[1], f_stage_a[1]), (frames_got[2], f_obj_b))):
        assert gf == wf, next((f"frame {fi} word {i}: got {g:08x} want {w:08x}" for i, (g, w) in enumerate(zip(gf, wf)) if g != w), f"frame {fi} len {len(gf)} vs {len(wf)}")
