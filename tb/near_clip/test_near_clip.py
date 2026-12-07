"""Cocotb tests for near-plane clipping in rtl/geom/geom_engine.sv (addon/07-near-clip)."""
import json
import struct
import subprocess
from pathlib import Path
import pytest
from common.run import REPO, run
from cracmodel import bake, geom, image, record

HERE = Path(__file__).parent
RTL_SRCS = [
    REPO / "rtl/pkg/crac_mem_pkg.sv",
    REPO / "rtl/pkg/crac_pkg.sv",
    REPO / "rtl/raster/raster_div.sv",
    REPO / "rtl/geom/sin_rom.sv",
    REPO / "rtl/geom/geom_engine.sv",
]
TB_SRCS = RTL_SRCS + [REPO / "tb/models/mem_fake.sv", HERE / "tb_near_clip.sv"]


def pack_tri32(verts, norms, attr0=0x40, attr1=0x00):
    """Pack one 32 B model triangle: verts=[(x,y,z),...], norms=[(nx,ny,nz),...]."""
    b = bytearray(32)
    for k in range(3):
        struct.pack_into("<hhh", b, 6 * k, *verts[k])
        struct.pack_into("<bbb", b, 18 + 3 * k, *norms[k])
    b[27] = attr0
    b[28] = attr1
    return bytes(b)


def pack_tri48(verts, norms, uvs, attr0=0x40, attr1=0x01):
    """Pack one 48 B textured model triangle with u8.8 UVs."""
    b = bytearray(48)
    b[:32] = pack_tri32(verts, norms, attr0=attr0, attr1=attr1)
    for k in range(3):
        struct.pack_into("<HH", b, 32 + 4 * k, uvs[k][0], uvs[k][1])
    return bytes(b)


def _run_tb(name, model_bytes, nframes, regs, pads=None, obj_cfg=None, near_clip_en=1, srcs=None):
    pads = pads or [(0, False)] * nframes
    def prep(b):
        (b / "model.mem").write_text("\n".join(f"{x:02x}" for x in model_bytes) + "\n")
        (b / "pads.mem").write_text("\n".join(f"{(pr << 12) | bt:04x}" for bt, pr in pads + [(0, False)] * 8) + "\n")

    env = dict(
        NFRAMES=str(nframes),
        REGS=",".join(f"{k}={v:#x}" for k, v in regs.items()),
        OBJ_CFG=json.dumps(obj_cfg or {}),
    )
    params = dict(NEAR_CLIP_EN=near_clip_en) if srcs is None else None
    build = run(
        name, srcs or TB_SRCS, "tb_near_clip", "cocotb_near_clip",
        test_dir=HERE, testcase="run_frames", env=env, parameters=params, prepare=prep,
    )
    words = [int(x, 16) for x in (build / "words.txt").read_text().split()]
    csr = json.loads((build / "csr_info.json").read_text())
    return words, csr


def _all_cases_model():
    """9 triangles exercising 0, 1, 2, 3 vertices behind z_near=256 (all rotations + z==z_near boundary)."""
    n_a = [(0, 127, 0), (127, 0, 0), (0, 0, -127)]
    n_b = [(90, 90, 0), (-90, 90, 0), (0, 0, 127)]
    tris = [
        # 0 behind (pass-through) -> 1 tri
        pack_tri32([(-256, -128, 512), (256, -128, 640), (0, 256, 768)], n_a, attr0=0x41),
        # 3 behind (culled) -> 0 tris
        pack_tri32([(-256, 0, 100), (256, 0, 255), (0, 256, -128)], n_b, attr0=0x42),
        # 2 behind, 1 inside (rotations 0, 1, 2) -> 1 tri each
        pack_tri32([(0, 0, 512), (512, -128, 0), (-256, 512, -128)], n_a, attr0=0x43),
        pack_tri32([(512, -128, 0), (0, 0, 512), (-256, 512, -128)], n_a, attr0=0x44),
        pack_tri32([(-256, 512, -128), (512, -128, 0), (0, 0, 512)], n_a, attr0=0x45),
        # 1 behind, 2 inside (rotations 0, 1, 2) -> 2 tris each
        pack_tri32([(0, 0, -64), (512, -128, 512), (-256, 512, 640)], n_b, attr0=0x46),
        pack_tri32([(512, -128, 512), (0, 0, -64), (-256, 512, 640)], n_b, attr0=0x47),
        pack_tri32([(-256, 512, 640), (512, -128, 512), (0, 0, -64)], n_b, attr0=0x48),
        # Boundary: one vertex exactly at z_near=256 (t_q16 == 0 / t_q16 == 65536)
        pack_tri32([(-200, 100, 128), (300, -100, 256), (100, 300, 512)], n_a, attr0=0x49),
    ]
    return b"".join(tris), len(tris)


def test_near_clip_all_cases_and_rotations():
    """0-behind, 1-behind (2 tris), 2-behind (1 tri), 3-behind (culled), all 3 rotations + boundary."""
    m, ntri = _all_cases_model()
    # spin=0, pad=0, near_clip_en=1 (CSR_GEOM_CTRL=0x4), dist=0, pose=(ax=0,ay=0,al=0xE5)
    regs = {0: 0x4, 2: ntri, 3: 0, 4: 0x00E5_0000, 5: 0}
    got, csr = _run_tb("nc_cases", m, 1, regs, near_clip_en=1)
    assert csr["ctrl_rst"] == 0x3
    assert csr["znear_rst"] == 0x0100
    assert csr["ctrl_after"] == 0x4

    pose = geom.Pose(ax=0, ay=0, al=0xE5, dist=0, spin=(0, 0, 0), spin_en=False, pad_en=False)
    want = geom.run(m, ntri, 1, pose, near_clip=True, z_near=0x0100)[0]
    assert got[:len(want)] == want, next(
        f"word {i}: got {g:08x} want {w:08x}" for i, (g, w) in enumerate(zip(got, want)) if g != w
    )
    # 1 (0-behind) + 0 (3-behind) + 3*1 (2-behind) + 3*2 (1-behind) + 2 (boundary 1-behind) = 12 tris, 1 rej
    assert csr["st_emit"] == 12
    assert csr["st_rej"] == 1


def test_near_clip_textured_stage_b_custom_znear():
    """Stage B textured 48 B triangles with UV interpolation, obj_pos/obj_scale, and custom CSR_GEOM_ZNEAR."""
    zn = 0x0180  # 1.5 in Q8.8
    n = [(0, 127, 0), (100, 60, -40), (-80, 90, 20)]
    uvs_a = [(0x0000, 0x0000), (0x8000, 0x4000), (0x4000, 0xC000)]
    uvs_b = [(0xFFFF, 0x0000), (0x1000, 0xE000), (0x7777, 0x3333)]
    tris = [
        pack_tri48([(-200, -100, 300), (200, -100, 400), (0, 200, 500)], n, uvs_a),   # 0 behind
        pack_tri48([(0, 0, 100), (300, -100, 600), (-300, 300, 700)], n, uvs_b),      # 1 behind -> 2 tris
        pack_tri48([(0, 0, 600), (400, -200, 100), (-400, 200, 50)], n, uvs_a),       # 2 behind -> 1 tri
        pack_tri48([(-100, 0, 50), (100, 0, 100), (0, 100, -50)], n, uvs_b),          # 3 behind -> 0 tris
    ]
    m = b"".join(tris)
    ntri = len(tris)
    obj = geom.ObjEntry(
        model_base=0x1040000, ntri=ntri,
        flags=geom.OBJ_FLAG_VISIBLE | geom.OBJ_FLAG_TEXTURED | geom.OBJ_FLAG_GOURAUD,
        pos=(-64, 32, 64), scale=320, ax=0, ay=0, sp_ax=0, sp_ay=0,
    )
    obj_cfg = dict(
        obj_en=1, obj_textured=1, obj_ntri=ntri, obj_visible=1,
        obj_pad_en=0, obj_spin_en=0, obj_gouraud_ovr=1, obj_pal_ovr=0, obj_pal_offset=0,
        obj_pos_x=-64, obj_pos_y=32, obj_pos_z=64, obj_scale=320,
        obj_ax=0, obj_ay=0, obj_sp_ax=0, obj_sp_ay=0,
    )
    regs = {0: 0x4, 3: 0, 4: 0x00E5_0000, 10: zn}
    got, csr = _run_tb("nc_tex_stageb", m, 1, regs, obj_cfg=obj_cfg, near_clip_en=1)
    assert csr["znear_after"] == zn

    want = geom.run_scene(
        [obj], {0x1040000: m}, 1, dist=0, spin_en=False, pad_en=False,
        single_obj_mode=True, near_clip=True, z_near=zn,
    )[0]
    assert got[:len(want)] == want, next(
        f"word {i}: got {g:08x} want {w:08x}" for i, (g, w) in enumerate(zip(got, want)) if g != w
    )
    # 1 + 2 + 1 + 0 = 4 emitted textured triangles, 1 rejected
    assert csr["st_emit"] == 4
    assert csr["st_rej"] == 1


def test_near_clip_flythrough():
    """Fly a spinning torus close to the camera across 6 frames, exercising all clip cases bit-exact."""
    m = image.model_bytes(bake.torus(nu=8, nv=4), scale=1.25, gouraud=True, dither=True)
    ntri = len(m) // 32
    pose_kw = dict(dist=350, ax=0x10, ay=0x40, al=0xE5, spin=(-2, 5, 0))
    # Zoom camera in via pad A button over 6 frames
    pads = [(1 << geom.A, True)] * 6
    regs = {0: 0x7, 2: ntri, 3: 350, 4: 0x00E5_4010, 5: 0x0000_05FE}
    got, _ = _run_tb("nc_flythrough", m, len(pads), regs, pads=pads, near_clip_en=1)
    want_frames = geom.run(m, ntri, len(pads), geom.Pose(**pose_kw), pads=pads, near_clip=True)
    want = sum(want_frames, [])
    assert got[:len(want)] == want, next(
        f"word {i}: got {g:08x} want {w:08x}" for i, (g, w) in enumerate(zip(got, want)) if g != w
    )
    # Confirm clipping actually preserved triangles compared to reject mode
    rej_want = sum(geom.run(m, ntri, len(pads), geom.Pose(**pose_kw), pads=pads, near_clip=False), [])
    n_clip = sum(1 for h, _ in record.parse(want) if h.op == record.OP_TRI)
    n_rej = sum(1 for h, _ in record.parse(rej_want) if h.op == record.OP_TRI)
    assert n_clip > n_rej


def test_near_clip_runtime_disable():
    """With NEAR_CLIP_EN=1 and CSR_GEOM_CTRL[2]=0, behavior is bit-identical to legacy reject mode."""
    m = image.model_bytes(bake.torus(nu=8, nv=4), scale=1.25, gouraud=True, dither=True)
    ntri = len(m) // 32
    pose_kw = dict(dist=400, ax=0x10, ay=0x40, al=0xE5, spin=(-2, 5, 0))
    regs = {0: 0x3, 2: ntri, 3: 400, 4: 0x00E5_4010, 5: 0x0000_05FE}
    got, csr = _run_tb("nc_rt_off", m, 3, regs, near_clip_en=1)
    assert csr["ctrl_after"] == 0x3
    want = sum(geom.run(m, ntri, 3, geom.Pose(**pose_kw), near_clip=False), [])
    assert got[:len(want)] == want


def test_near_clip_feature_off_equivalence():
    """With NEAR_CLIP_EN=0, CSR writes to bit 2 and ZNEAR are ignored and output matches parent bit-exact."""
    m = image.model_bytes(bake.torus(nu=8, nv=4), scale=1.25, gouraud=True, dither=True)
    ntri = len(m) // 32
    pose_kw = dict(dist=400, ax=0x10, ay=0x40, al=0xE5, spin=(-2, 5, 0))
    regs = {0: 0x7, 2: ntri, 3: 400, 4: 0x00E5_4010, 5: 0x0000_05FE, 10: 0x0200}
    got, csr = _run_tb("nc_param_off", m, 3, regs, near_clip_en=0)
    assert csr["ctrl_rst"] == 0x3
    assert csr["ctrl_after"] == 0x3
    assert csr["znear_rst"] == 0
    assert csr["znear_after"] == 0
    want = sum(geom.run(m, ntri, 3, geom.Pose(**pose_kw), near_clip=False), [])
    assert got[:len(want)] == want


def test_near_clip_gate_level():
    """Yosys gate-level netlist of geom_engine with NEAR_CLIP_EN=1 matches golden model bit-exact."""
    out = REPO / "build" / "near_clip_gl" / "geom_engine_nc_gl.v"
    out.parent.mkdir(parents=True, exist_ok=True)
    rtl = " ".join(str(p) for p in RTL_SRCS)
    subprocess.run(
        [
            "yosys", "-q", "-p",
            f"read_verilog -sv {rtl}; chparam -set NEAR_CLIP_EN 1 geom_engine; "
            f"synth -flatten -top geom_engine; "
            f"abc -g AND,NAND,OR,NOR,XOR,XNOR,ANDNOT,ORNOT,MUX,AOI3,OAI3,AOI4,OAI4; opt_clean; "
            f"write_verilog -noattr {out}",
        ],
        check=True, capture_output=True,
    )
    # Gate-level wrapper instantiates netlist (no parameter on flattened top)
    gl_tb = out.parent / "tb_near_clip_gl.sv"
    tb_src = (HERE / "tb_near_clip.sv").read_text().replace(
        "geom_engine #(.NEAR_CLIP_EN(NEAR_CLIP_EN)) dut", "geom_engine dut"
    )
    gl_tb.write_text(tb_src)
    m, ntri = _all_cases_model()
    regs = {0: 0x4, 2: ntri, 3: 0, 4: 0x00E5_0000, 5: 0}
    got, csr = _run_tb(
        "nc_gl", m, 1, regs, near_clip_en=1,
        srcs=[out, REPO / "tb/models/mem_fake.sv", gl_tb],
    )
    pose = geom.Pose(ax=0, ay=0, al=0xE5, dist=0, spin=(0, 0, 0), spin_en=False, pad_en=False)
    want = geom.run(m, ntri, 1, pose, near_clip=True, z_near=0x0100)[0]
    assert got[:len(want)] == want
    assert csr["st_emit"] == 12
    assert csr["st_rej"] == 1
