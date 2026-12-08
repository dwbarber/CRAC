"""Stage A full chip in Verilator (sim/verilator/tb_chip_vsim.sv): crac_top + zero-delay QSPI
fakes + a SNES pad model, no host. Power-up -> boot FSM loads the flash image -> geometry
engine -> raster. Frames are bit-exact with the golden model (geom.py -> raster.py), using
the pad states the engine logged; the logged pad states must equal the script."""
import subprocess
from pathlib import Path
import numpy as np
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

def sim(name, img: bytes, script, nframes, pad=True, handover=0, bake_words=None,
        flip_at=0, flip_obj_ctrl=0x0000_0D01, table1_bytes=None,
        stage_b_en=1, assert_no_underrun=0, stage=0, host_init=()):
    build = build_sim(name, [
        f"-GNFRAMES={nframes}", f"-GPAD_CONNECTED={int(pad)}",
        f"-GHANDOVER_AT={handover}", f"-GFLIP_AT={flip_at}",
        f"-GFLIP_OBJ_CTRL=32'h{flip_obj_ctrl:08x}",
        f"-GSTAGE_B_EN={int(stage_b_en)}",
        f"-GASSERT_NO_UNDERRUN={int(assert_no_underrun)}",
        f"-GSTAGE={stage}", f"-GN_INIT={len(host_init)}",
    ])
    if host_init:
        (build / "host_init.mem").write_text("".join(f"{a:08x}\n{d:08x}\n" for a, d in host_init))
    if bake_words:
        display.write_memh(record.to_bytes(bake_words), str(build / "bake.mem"))
    if table1_bytes is not None:
        display.write_memh(table1_bytes, str(build / "table1.mem"))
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
    "version":         (lambda: raw_header(version=3),                   0x21),
    "size":            (lambda: raw_header(size=0x3C004)[:64],           0x31),   # payload too large
    "ntri4096":        (lambda: raw_header(ntri=4096, size=131072)[:64], 0x41),
    "ntri_gt_payload": (lambda: raw_header(ntri=13, size=384),           0x41),
    "v2_zero_objs":    (lambda: raw_header(version=2, flags=1, ntri=0, size=32),  0x41),
    "v2_17_objs":      (lambda: raw_header(version=2, flags=1, ntri=17, size=32), 0x41),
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


def test_chip_stage_b_1obj_matches_stage_a():
    """B1b: 1-object v2 scene via obj_walker must render bit-identical to Stage A."""
    nf = 3
    m = image.model_bytes(bake.cube(), scale=1.1, pal_base=4, ramp_log2=1, gouraud=False, dither=False)
    ntri = len(m) // 32
    obj0 = geom.ObjEntry(
        model_base=0x1040000, ntri=ntri,
        flags=geom.OBJ_FLAG_VISIBLE | geom.OBJ_FLAG_PAD | geom.OBJ_FLAG_SPIN,
        pos=(0, 0, 0), scale=256, ax=geom.AX0, ay=geom.AY0, sp_ax=1, sp_ay=3,
    )
    img = image.build_scene_v2([obj0], m)
    build, lines = sim("b1b_1obj", img, [], nf, pad=False)
    assert field(lines, "boot") == "01"
    assert int(field(lines, "underruns")) == 0
    r = raster.Renderer()
    want = [r.frame([(h, v) for h, v in record.parse(w) if h.op == record.OP_TRI])[0]
            for w in geom.run(m, ntri, nf, geom.Pose(), [(0, False)] * nf)]
    check_frames(build, want, nf)


@pytest.mark.parametrize("n_objs", [4, 16])
def test_chip_stage_b_multi_objects(n_objs):
    """B1b: 4- and 16-object scenes instancing shared meshes match Python run_scene() bit-exact."""
    nf = 2
    ov, ot, on = image.octahedron()
    m_oct = image.model_bytes((ov * 0.45, ot, on), scale=1.0, pal_base=8, gouraud=True, dither=True)
    ntri_oct = len(m_oct) // 32
    objs = []
    if n_objs == 4:
        offsets = [(-180, -140, 0, 4, 220), (180, -140, 40, 8, 256), (-180, 140, -40, 12, 200), (180, 140, 20, 0, 300)]
        for i, (px, py, pz, pb, sc) in enumerate(offsets):
            objs.append(geom.ObjEntry(
                model_base=0x1040000, ntri=ntri_oct,
                flags=geom.OBJ_FLAG_VISIBLE | geom.OBJ_FLAG_SPIN | geom.OBJ_FLAG_PAL_OVR,
                pal_offset=pb | (1 << 4), pos=(px, py, pz), scale=sc,
                ax=i * 25, ay=i * 40, sp_ax=1 + (i & 1), sp_ay=2 + i,
            ))
    else:
        for gy in range(4):
            for gx in range(4):
                idx = gy * 4 + gx
                objs.append(geom.ObjEntry(
                    model_base=0x1040000, ntri=ntri_oct,
                    flags=geom.OBJ_FLAG_VISIBLE | geom.OBJ_FLAG_SPIN | geom.OBJ_FLAG_PAL_OVR,
                    pal_offset=((idx % 4) * 4) | (1 << 4),
                    pos=((gx - 1.5) * 140, (gy - 1.5) * 110, (idx & 1) * 40),
                    scale=110, ax=idx * 16, ay=idx * 32, sp_ax=1, sp_ay=2 + (idx & 3),
                ))
                objs[-1].pos = (int(round(objs[-1].pos[0])), int(round(objs[-1].pos[1])), int(objs[-1].pos[2]))

    img = image.build_scene_v2(objs, m_oct)
    build, lines = sim(f"b1b_{n_objs}obj", img, [], nf, pad=False)
    assert field(lines, "boot") == "01"
    assert int(field(lines, "underruns")) == 0
    r = raster.Renderer()
    want_words = geom.run_scene(objs, {0x1040000: m_oct}, nf)
    want = [r.frame([(h, v) for h, v in record.parse(w) if h.op == record.OP_TRI])[0] for w in want_words]
    check_frames(build, want, nf)


def test_chip_stage_b_table_flip():
    """B1b: host updates Table 1 and flips TABLE_SEL mid-run; switch occurs cleanly at vsync."""
    nf = 3
    m_cube = image.model_bytes(bake.cube(), scale=1.0, pal_base=4, gouraud=False, dither=False)
    ov, ot, on = image.octahedron()
    m_oct = image.model_bytes((ov * 0.9, ot, on), scale=1.0, pal_base=12, gouraud=True, dither=True)
    m_all = m_cube + m_oct
    ntri_c, ntri_o = len(m_cube) // 32, len(m_oct) // 32

    t0_objs = [
        geom.ObjEntry(model_base=0x1040000, ntri=ntri_c,
                      flags=geom.OBJ_FLAG_VISIBLE | geom.OBJ_FLAG_SPIN,
                      pos=(-120, 0, 0), scale=180, ax=10, ay=20, sp_ax=1, sp_ay=3),
    ]
    t1_objs = [
        geom.ObjEntry(model_base=0x1040000 + len(m_cube), ntri=ntri_o,
                      flags=geom.OBJ_FLAG_VISIBLE | geom.OBJ_FLAG_SPIN,
                      pos=(120, 0, 0), scale=220, ax=30, ay=50, sp_ax=2, sp_ay=4),
    ]
    tbl1 = t1_objs[0].pack().ljust(512, b"\0")
    img = image.build_scene_v2(t0_objs, m_all)
    # OBJ_CTRL = walker_en(1<<11) | obj_block_en(1<<10) | table_sel_next(1<<8) | obj_count(1) = 0x0D01
    build, lines = sim("b1b_flip", img, [], nf, pad=False, flip_at=1, flip_obj_ctrl=0x0000_0D01, table1_bytes=tbl1)
    assert field(lines, "boot") == "01"
    assert int(field(lines, "underruns")) == 0
    w_t0 = geom.run_scene(t0_objs, {0x1040000: m_cube}, nf)
    w_t1 = geom.run_scene(t1_objs, {0x1040000 + len(m_cube): m_oct}, nf)
    r = raster.Renderer()
    # Frame 0..1 ran Table 0 before vsync latched table_sel; Frame 2 uses Table 1
    f0 = r.frame([(h, v) for h, v in record.parse(w_t0[0]) if h.op == record.OP_TRI])[0]
    f1 = r.frame([(h, v) for h, v in record.parse(w_t0[1]) if h.op == record.OP_TRI])[0]
    f2 = r.frame([(h, v) for h, v in record.parse(w_t1[2]) if h.op == record.OP_TRI])[0]
    check_frames(build, [f0, f1, f2], nf)


def test_chip_stage_b_invisible_and_zero_tri():
    """B1b: invisible entries and ntri=0 objects are skipped while still emitting one END_FRAME."""
    nf = 2
    m = image.model_bytes(bake.cube(), scale=1.0, pal_base=4, gouraud=False, dither=False)
    objs = [
        geom.ObjEntry(model_base=0x1040000, ntri=len(m) // 32, flags=0),
        geom.ObjEntry(model_base=0x1040000, ntri=0, flags=geom.OBJ_FLAG_VISIBLE),
    ]
    img = image.build_scene_v2(objs, m)
    build, lines = sim("b1b_empty", img, [], nf, pad=False)
    assert field(lines, "boot") == "01"
    assert int(field(lines, "underruns")) == 0
    r = raster.Renderer()
    check_frames(build, [r.frame([])[0], r.frame([])[0]], nf)


def test_chip_stage_b_textured_demo():
    """B2: full-chip 4-object mixed scene (2 textured cubes on RAM B + torus + octahedron) bit-exact."""
    nf = 2
    img = image.stage_b_demo_scene()
    build, lines = sim("b2_texdemo", img, [], nf, pad=False)
    assert field(lines, "boot") == "01"
    assert int(field(lines, "underruns")) == 0
    want = image.render_v2_frames(img, nframes=nf, pads=[(0, False)] * nf)
    check_frames(build, want, nf)


def test_chip_stage_b_tex_showcase():
    """Texture showcase (tools/tex_demo.py): atlas sub-rectangles, two texture slots, rotated UVs,
    full-range 0..255.99 UVs, bit-exact on the full chip with no scanout underruns."""
    nf = 2
    img = image.tex_showcase_scene()
    build, lines = sim("b2_tex_showcase", img, [], nf, pad=False, assert_no_underrun=1)
    assert field(lines, "boot") == "01"
    assert int(field(lines, "underruns")) == 0
    want = image.render_v2_frames(img, nframes=nf, pads=[(0, False)] * nf)
    check_frames(build, want, nf)


def test_chip_stage_a_regression_stage_b_off():
    """B3: STAGE_B_EN=0 preserves exact Stage A behavior on v1 cube image."""
    nf = 2
    img = image.cube_image()
    build, lines = sim("b3_stage_a_off", img, [], nf, pad=False, stage_b_en=0, assert_no_underrun=1)
    assert field(lines, "boot") == "01"
    assert int(field(lines, "underruns")) == 0
    p = image.parse(img)
    r = raster.Renderer(uv_en=False)
    want = [r.frame([(h, v) for h, v in record.parse(w) if h.op == record.OP_TRI])[0]
            for w in geom.run(p["payload"], p["ntri"], nf, geom.Pose(), [(0, False)] * nf)]
    check_frames(build, want, nf)


def test_chip_stage_b_16obj_mixed_textured():
    """B3: 16 objects (8 textured with 2 distinct RAM B textures + 8 untextured) bit-exact."""
    nf = 2
    m_cube = image.model_bytes_uv(bake.cube(), image.cube_tri_uvs(255.0), scale=0.45,
                                  pal_base=0, gouraud=True, dither=True, shader=True)
    ov, ot, on = image.octahedron()
    m_oct = image.model_bytes((ov * 0.42, ot, on), scale=1.0, pal_base=4, gouraud=True, dither=True)
    m_all = m_cube + m_oct
    ntri_c = len(m_cube) // 48
    ntri_o = len(m_oct) // 32
    base_oct = 0x1040000 + len(m_cube)
    tex0 = image.make_checker_texture(8, 12)
    tex1 = image.make_checker_texture(4, 8)
    objs = []
    for gy in range(4):
        for gx in range(4):
            idx = gy * 4 + gx
            px = int(round((gx - 1.5) * 145))
            py = int(round((gy - 1.5) * 105))
            pz = 30 if (idx & 1) else -20
            if (idx & 1) == 0:
                objs.append(geom.ObjEntry(
                    model_base=0x1040000, ntri=ntri_c,
                    flags=geom.OBJ_FLAG_VISIBLE | geom.OBJ_FLAG_SPIN | geom.OBJ_FLAG_TEXTURED,
                    pos=(px, py, pz), scale=150, ax=idx * 20, ay=idx * 35, sp_ax=1, sp_ay=2 + (idx & 3),
                    tex_base_u16=0 if (idx & 2) == 0 else 256,
                ))
            else:
                objs.append(geom.ObjEntry(
                    model_base=base_oct, ntri=ntri_o,
                    flags=geom.OBJ_FLAG_VISIBLE | geom.OBJ_FLAG_SPIN | geom.OBJ_FLAG_PAL_OVR,
                    pal_offset=(((idx >> 1) & 3) * 4) | (1 << 4),
                    pos=(px, py, pz), scale=160, ax=idx * 15, ay=idx * 28, sp_ax=2, sp_ay=1 + (idx & 3),
                ))
    img = image.build_scene_v2(objs, m_all, textures=tex0 + tex1, shader=shader.TEX_4BPP_SHADE)
    build, lines = sim("b3_16obj_tex", img, [], nf, pad=False, assert_no_underrun=1)
    assert field(lines, "boot") == "01"
    assert int(field(lines, "underruns")) == 0
    want = image.render_v2_frames(img, nframes=nf, pads=[(0, False)] * nf)
    check_frames(build, want, nf)


def test_chip_stage_b_uv_wrap_and_page_cross():
    """B3: non-periodic texture exercising u=255->0 nibbles and 1 KiB PSRAM page cross (v=7->8)."""
    nf = 1
    yy, xx = np.mgrid[0:256, 0:256]
    idx_tex = (((yy * 13 + xx * 7) ^ (yy >> 3) ^ (xx >> 4)) & 0xF).astype(np.uint8)
    tex = image.pack_texture_4bpp(idx_tex)
    # Build two front-facing triangles covering screen with UVs right across u=255 / u=0 and v=4..12
    tri_uvs = np.zeros((12, 3, 2), float)
    for k in range(12):
        if k & 1:
            tri_uvs[k] = [(248.0, 4.0), (255.99, 4.0), (255.99, 12.0)]
        else:
            tri_uvs[k] = [(0.0, 4.0), (8.0, 12.0), (0.0, 12.0)]
    m_cube = image.model_bytes_uv(bake.cube(), tri_uvs, scale=1.2, pal_base=0,
                                  gouraud=True, dither=False, shader=True)
    obj = geom.ObjEntry(
        model_base=0x1040000, ntri=len(m_cube) // 48,
        flags=geom.OBJ_FLAG_VISIBLE | geom.OBJ_FLAG_TEXTURED,
        pos=(0, 0, 0), scale=320, ax=12, ay=18, sp_ax=0, sp_ay=0, tex_base_u16=0,
    )
    img = image.build_scene_v2([obj], m_cube, textures=tex, shader=shader.TEX_4BPP_SHADE)
    build, lines = sim("b3_uv_wrap", img, [], nf, pad=False, assert_no_underrun=1)
    assert field(lines, "boot") == "01"
    assert int(field(lines, "underruns")) == 0
    want = image.render_v2_frames(img, nframes=nf, pads=[(0, False)] * nf)
    check_frames(build, want, nf)


def test_chip_stage_b_heavy_tex_stall_no_underrun():
    """B3: large overlapping near-fullscreen textured cubes still achieve 0 scanout underruns."""
    nf = 2
    tex = image.make_checker_texture(8, 12)
    m_cube = image.model_bytes_uv(bake.cube(), image.cube_tri_uvs(255.0), scale=1.25,
                                  pal_base=0, gouraud=True, dither=True, shader=True)
    ntri = len(m_cube) // 48
    objs = [
        geom.ObjEntry(model_base=0x1040000, ntri=ntri,
                      flags=geom.OBJ_FLAG_VISIBLE | geom.OBJ_FLAG_SPIN | geom.OBJ_FLAG_TEXTURED,
                      pos=(-60, -30, 0), scale=420, ax=20, ay=35, sp_ax=2, sp_ay=3, tex_base_u16=0),
        geom.ObjEntry(model_base=0x1040000, ntri=ntri,
                      flags=geom.OBJ_FLAG_VISIBLE | geom.OBJ_FLAG_SPIN | geom.OBJ_FLAG_TEXTURED,
                      pos=(60, 30, 30), scale=400, ax=70, ay=15, sp_ax=1, sp_ay=4, tex_base_u16=0),
    ]
    img = image.build_scene_v2(objs, m_cube, textures=tex, shader=shader.TEX_4BPP_SHADE)
    build, lines = sim("b3_heavy_stall", img, [], nf, pad=False, assert_no_underrun=1)
    assert field(lines, "boot") == "01"
    assert int(field(lines, "underruns")) == 0
    want = image.render_v2_frames(img, nframes=nf, pads=[(0, False)] * nf)
    check_frames(build, want, nf)


STAGE_C = 3     # crac_pkg::STAGE_C


def test_chip_stage_c_profile_idle_matches_showcase():
    """Stage C profile (screen-door, perf, tiled cache, mipmaps, animation built in) with every feature
    CSR at reset: the texture showcase frames equal the parent's golden frames."""
    nf = 2
    img = image.tex_showcase_scene()
    build, lines = sim("c_idle_showcase", img, [], nf, pad=False, assert_no_underrun=1, stage=STAGE_C)
    assert field(lines, "boot") == "01"
    assert int(field(lines, "underruns")) == 0
    want = image.render_v2_frames(img, nframes=nf, pads=[(0, False)] * nf)
    check_frames(build, want, nf)


def test_chip_stage_c_demo():
    """Stage C demo on the full chip: mip-chained tiled textures with the tile cache, a receding mipmapped
    floor (LOD 0..3 in use), a screen-door glass slab on palette base 5, perf counters on. Frames are
    bit-exact with the golden model; no scanout underruns."""
    from cracmodel.csr import CSR
    nf = 2
    img = image.stage_c_scene()
    init = [(CSR["SCREENDOOR"], image.STAGE_C_SCREENDOOR), (CSR["MIP_CTRL"], image.STAGE_C_MIP_CFG),
            (CSR["RASTER_OPT"], 1 << 2), (CSR["PERF_CTRL"], 1)]
    build, lines = sim("c_demo", img, [], nf, pad=False, assert_no_underrun=1, stage=STAGE_C, host_init=init)
    assert field(lines, "boot") == "01"
    assert any(l.startswith("host_init 4") for l in lines), lines
    assert int(field(lines, "underruns")) == 0
    want = image.render_v2_frames(img, nframes=nf, pads=[(0, False)] * nf, screendoor=image.STAGE_C_SCREENDOOR,
                                  mip_cfg=image.STAGE_C_MIP_CFG, tex_tiled=True)
    check_frames(build, want, nf)
    perf = [int(x) for x in next(l for l in lines if l.startswith("perf ")).split()[1:]]
    raster_cyc = sum(int(l.split()[5]) for l in lines if l.startswith("frame "))
    assert perf[0] == raster_cyc, (perf[0], raster_cyc)        # PERF_RASTER_CYC = raster busy clocks
    # Same scene with linear textures and the tile cache off: identical frames, more texel stall.
    img_lin = image.stage_c_scene(tiled=False)
    init_lin = [(a, d) for a, d in init if a != CSR["RASTER_OPT"]] + [(CSR["RASTER_OPT"], 0)]
    build_l, lines_l = sim("c_demo_lin", img_lin, [], nf, pad=False, assert_no_underrun=1, stage=STAGE_C,
                           host_init=init_lin)
    check_frames(build_l, want, nf)
    perf_l = [int(x) for x in next(l for l in lines_l if l.startswith("perf ")).split()[1:]]
    print(f"stage C demo, {nf} frames [sim]: raster {perf[0]} / {perf_l[0]} core clk, texel stall "
          f"{perf[2]} / {perf_l[2]} (tiled cache / linear), raster speedup {perf_l[0] / perf[0]:.2f}x")
    assert perf[2] < perf_l[2]
