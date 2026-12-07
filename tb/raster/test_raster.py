"""raster_top frames bit-exact against cracmodel.raster.Renderer (fast fake memory)."""
from pathlib import Path
import random
import numpy as np
import pytest
from common.run import run, REPO

from cracmodel import raster, record, fixed, bake, shader

HERE = Path(__file__).parent
SRCS = [REPO / "rtl/raster/raster_div.sv", REPO / "rtl/raster/shader_core.sv", REPO / "rtl/raster/raster_top.sv", REPO / "tb/models/mem_fake.sv",
        HERE / "tb_raster.sv"]

def unpack_fb(path):
    toks = []
    for line in path.read_text().splitlines():          # Icarus adds "// 0x..." address comments
        line = line.split("//")[0].strip()
        if line and not line.startswith("@"):
            toks += line.split()
    b = np.array([-1 if "x" in t.lower() else int(t, 16) for t in toks], dtype=np.int16)
    b = b.reshape(240, 256)[:, :160]        # bytes 160..255 of a row are stride padding, never written
    assert (b >= 0).all(), "uninitialized (X) byte inside the visible framebuffer"
    b = b.astype(np.uint8)
    img = np.zeros((240, 320), np.uint8)
    img[:, 0::2] = b & 15; img[:, 1::2] = b >> 4
    return img

def random_scene(seed, n=200):
    rng = random.Random(seed)
    words = []
    for k in range(n):
        span = rng.choice((8, 40, 160, 900))
        cx, cy = rng.uniform(-40, 360), rng.uniform(-40, 280)
        vs = [record.Vertex(fixed.s11_4(cx + rng.uniform(-span, span)), fixed.s11_4(cy + rng.uniform(-span, span)),
                            fixed.u0_16(rng.choice((0.5, rng.random()))), fixed.u0_8(rng.random())) for _ in range(3)]
        if k % 17 == 0:                                       # sliver
            vs[2] = record.Vertex(vs[0].x + 1, vs[0].y + rng.choice((0, 1, 16)), vs[2].z, vs[2].i)
        h = record.Header(pal_base=rng.randrange(16), ramp_log2=rng.randrange(4), gouraud=rng.random() < .6,
                          z_test=rng.random() < .8, z_write=rng.random() < .8, dither=rng.random() < .5,
                          cull_back=rng.random() < .5, tri_id=k, has_uv=(k % 23 == 0))
        words += record.tri_words(h, vs)
    words.append(record.end_frame_word())
    return words

SCENES = {
    "cube":   lambda: bake.cube_anim(8)[:-1],         # first frames; END_ANIM dropped
    "torus":  lambda: bake.torus_anim(8)[:-1],
    "random": lambda: random_scene(11) + random_scene(12),
}

@pytest.mark.parametrize("scene,nframes,jitter", [("cube", 3, 0), ("torus", 2, 3), ("random", 2, 5)])
def test_raster_frames(scene, nframes, jitter):
    words = SCENES[scene]()
    def prep(b):
        (b / "words.mem").write_text("\n".join(f"{w:08x}" for w in words) + "\n")
    build = run(f"raster_{scene}", SRCS, "tb_raster", "cocotb_raster", test_dir=HERE,
                parameters=dict(NWORDS=len(words), JITTER=jitter), env=dict(NFRAMES=nframes), prepare=prep)
    frames = raster.split_frames(words)
    r = raster.Renderer()
    for k in range(nframes):
        want, frags = r.frame(frames[k])
        got = unpack_fb(build / f"frame_{k}.mem")
        bad = np.argwhere(got != want)
        assert bad.size == 0, f"{scene} frame {k}: {len(bad)} px differ, first (y,x)={tuple(bad[0])} got {got[tuple(bad[0])]} want {want[tuple(bad[0])]}"


@pytest.mark.parametrize("prog_name", ["FOG", "PATTERN"])
def test_raster_shader(prog_name):
    """M1.8: torus with the shader bit set, program in SHADER_PROG; frames bit-exact."""
    prog = getattr(shader, prog_name)
    words = bake.torus_anim(8, shader=True)[:-1]
    def prep(b):
        (b / "words.mem").write_text("\n".join(f"{w:08x}" for w in words) + "\n")
    nframes = 2
    build = run(f"raster_sh_{prog_name}", SRCS, "tb_raster", "cocotb_raster", test_dir=HERE,
                parameters=dict(NWORDS=len(words), JITTER=2, SHPROG=int.from_bytes(prog.ljust(32, b"\0"), "little"),
                                SHLEN=len(prog)),
                env=dict(NFRAMES=nframes), prepare=prep)
    frames = raster.split_frames(words)
    r = raster.Renderer(prog=prog, plen=len(prog))
    for k in range(nframes):
        want, _ = r.frame(frames[k])
        got = unpack_fb(build / f"frame_{k}.mem")
        assert (got == want).all(), f"{prog_name} frame {k}: {(got != want).sum()} px differ"


# ---------------------------------------------------------------- U/V slot (Stage B seam)
UV_PROGS = {"u": bytes([0xDC, 0x34, 0xC0]),                 # r0 = u; r0 >>= 4; color = r0
            "uxv": bytes([0xDC, 0xE1, 0xA4, 0x34, 0xC0])}   # r0 = u; r1 = v; r0 ^= r1; >>= 4; color

def uv_scene(seed, n=120):
    """Random triangles with U/V and the shader bit (some culled, slivers, off-screen, swaps)."""
    rng = random.Random(seed)
    words = []
    for k in range(n):
        span = rng.choice((10, 40, 120))
        cx, cy = rng.uniform(-20, 340), rng.uniform(-20, 260)
        vs = [record.Vertex(fixed.s11_4(cx + rng.uniform(-span, span)), fixed.s11_4(cy + rng.uniform(-span, span)),
                            fixed.u0_16(rng.random()), fixed.u0_8(rng.random()),
                            rng.randrange(65536), rng.randrange(65536)) for _ in range(3)]
        h = record.Header(pal_base=0, ramp_log2=3, gouraud=rng.random() < .5, has_uv=rng.random() < .85,
                          cull_back=rng.random() < .5, shader=True, tri_id=k)
        words += record.tri_words(h, vs)
    words.append(record.end_frame_word())
    return words

@pytest.mark.parametrize("prog_name,uv_en", [("u", 1), ("uxv", 1), ("uxv", 0)])
def test_raster_uv_slot(prog_name, uv_en):
    """UV_EN = 1: U/V planes reach the shader bit-exact with the model. UV_EN = 0 (Stage A):
    the same records give u = v = 0, as before the slot existed."""
    prog = UV_PROGS[prog_name]
    words = uv_scene(5)
    def prep(b):
        (b / "words.mem").write_text("\n".join(f"{w:08x}" for w in words) + "\n")
    build = run(f"raster_uv_{prog_name}_{uv_en}", SRCS, "tb_raster", "cocotb_raster", test_dir=HERE,
                parameters=dict(NWORDS=len(words), JITTER=2, UV_EN=uv_en, SHLEN=len(prog),
                                SHPROG=int.from_bytes(prog.ljust(32, b"\0"), "little")),
                env=dict(NFRAMES=1), prepare=prep)
    want, _ = raster.Renderer(prog=prog, plen=len(prog), uv_en=bool(uv_en)).frame(raster.split_frames(words)[0])
    got = unpack_fb(build / "frame_0.mem")
    assert (got == want).all(), f"{(got != want).sum()} px differ"
    if uv_en:
        assert len(np.unique(want)) > 8, "the scene should show many U/V-derived colors"

def test_raster_bayer2():
    """BAYER2_EN = 1 switches dithering to 2x2 Bayer bit-exact with the golden model."""
    words = random_scene(11, n=60)
    def prep(b):
        (b / "words.mem").write_text("\n".join(f"{w:08x}" for w in words) + "\n")
    build = run("raster_bayer2", SRCS, "tb_raster", "cocotb_raster", test_dir=HERE,
                parameters=dict(NWORDS=len(words), JITTER=2, BAYER2_EN=1),
                env=dict(NFRAMES=1), prepare=prep)
    frames = raster.split_frames(words)
    want, _ = raster.Renderer(bayer2=True).frame(frames[0])
    base, _ = raster.Renderer(bayer2=False).frame(frames[0])
    got = unpack_fb(build / "frame_0.mem")
    assert (got == want).all(), f"bayer2 frame 0: {(got != want).sum()} px differ"
    assert (want != base).any(), "expected bayer2 output to differ from bayer4"

def test_raster_tex_jitter():
    """TEX_JITTER_EN = 1 applies dithered sub-texel jitter bit-exact with the golden model."""
    prog = UV_PROGS["uxv"]
    words = uv_scene(5)
    def prep(b):
        (b / "words.mem").write_text("\n".join(f"{w:08x}" for w in words) + "\n")
    build = run("raster_tex_jitter", SRCS, "tb_raster", "cocotb_raster", test_dir=HERE,
                parameters=dict(NWORDS=len(words), JITTER=2, UV_EN=1, TEX_JITTER_EN=1, SHLEN=len(prog),
                                SHPROG=int.from_bytes(prog.ljust(32, b"\0"), "little")),
                env=dict(NFRAMES=1), prepare=prep)
    rec = raster.split_frames(words)[0]
    want, _ = raster.Renderer(prog=prog, plen=len(prog), uv_en=True, tex_jitter=True).frame(rec)
    base, _ = raster.Renderer(prog=prog, plen=len(prog), uv_en=True, tex_jitter=False).frame(rec)
    got = unpack_fb(build / "frame_0.mem")
    assert (got == want).all(), f"tex_jitter: {(got != want).sum()} px differ"
    assert (want != base).any(), "expected tex_jitter output to differ from nearest"


def unpack_z(path):
    toks = []
    for line in path.read_text().splitlines():
        line = line.split("//")[0].strip()
        if line and not line.startswith("@"):
            toks += line.split()
    b = np.array([-1 if "x" in t.lower() else int(t, 16) for t in toks], dtype=np.int16)
    b = b.reshape(240, 512)[:, :320]
    assert (b >= 0).all(), "uninitialized (X) byte inside the visible Z buffer"
    return b.astype(np.uint8)


@pytest.mark.parametrize(
    "name,scene,sd_cfg,nframes",
    [
        ("cube_5a5a", "cube", 0x5A5A, 2),
        ("random_5a5a", "random", 0x5A5A, 1),
        ("random_0505_pal", "random", (1 << 20) | (7 << 16) | 0x0505, 1),
        ("torus_fafa", "torus", 0xFAFA, 1),
    ],
)
def test_raster_screendoor(name, scene, sd_cfg, nframes):
    """SCREENDOOR_EN = 1 frames and Z buffer match golden model bit-exactly."""
    words = SCENES[scene]()
    def prep(b):
        (b / "words.mem").write_text("\n".join(f"{w:08x}" for w in words) + "\n")
    build = run(
        f"raster_sd_{name}", SRCS, "tb_raster", "cocotb_raster", test_dir=HERE,
        parameters=dict(NWORDS=len(words), JITTER=2, SCREENDOOR_EN=1, SD_CFG=sd_cfg, DUMP_Z=1),
        env=dict(NFRAMES=nframes), prepare=prep,
    )
    frames = raster.split_frames(words)
    r = raster.Renderer(screendoor=sd_cfg)
    r_base = raster.Renderer(screendoor=0)
    any_diff = False
    for k in range(nframes):
        want, _ = r.frame(frames[k])
        base, _ = r_base.frame(frames[k])
        if (want != base).any():
            any_diff = True
        got = unpack_fb(build / f"frame_{k}.mem")
        bad = np.argwhere(got != want)
        assert bad.size == 0, f"{name} frame {k}: {len(bad)} color px differ, first {tuple(bad[0])}"
        got_z = unpack_z(build / f"z_{k}.mem")
        bad_z = np.argwhere(got_z != r.z)
        assert bad_z.size == 0, f"{name} frame {k}: {len(bad_z)} Z px differ, first {tuple(bad_z[0])}"
    assert any_diff, f"{name}: screendoor should visibly change at least one pixel"


@pytest.mark.parametrize("scene", ["cube", "random"])
def test_raster_screendoor_csr_off(scene):
    """SCREENDOOR_EN = 1 with SD_CFG = 0 matches parent model bit-exactly (color and Z)."""
    words = SCENES[scene]()
    def prep(b):
        (b / "words.mem").write_text("\n".join(f"{w:08x}" for w in words) + "\n")
    build = run(
        f"raster_sd_off_{scene}", SRCS, "tb_raster", "cocotb_raster", test_dir=HERE,
        parameters=dict(NWORDS=len(words), JITTER=2, SCREENDOOR_EN=1, SD_CFG=0, DUMP_Z=1),
        env=dict(NFRAMES=1), prepare=prep,
    )
    frames = raster.split_frames(words)
    r = raster.Renderer()
    want, _ = r.frame(frames[0])
    assert (unpack_fb(build / "frame_0.mem") == want).all()
    assert (unpack_z(build / "z_0.mem") == r.z).all()


@pytest.mark.parametrize("sd_cfg", [0, 0x5A5A, 0xFFFF])
def test_raster_screendoor_traffic(sd_cfg):
    """Accepted P1 memory requests match raster.span_requests() exactly (mask off, 50%, 100%)."""
    words = random_scene(11, n=40)
    def prep(b):
        (b / "words.mem").write_text("\n".join(f"{w:08x}" for w in words) + "\n")
    req_file = f"reqs_{sd_cfg:04x}.log"
    build = run(
        f"raster_sd_traffic_{sd_cfg:04x}", SRCS, "tb_raster", "cocotb_raster", test_dir=HERE,
        parameters=dict(NWORDS=len(words), JITTER=0, SCREENDOOR_EN=1, SD_CFG=sd_cfg, CLR_C=1, CLR_Z=1),
        env=dict(NFRAMES=1, REQLOG=req_file), prepare=prep,
    )
    got_reqs = []
    for line in (build / req_file).read_text().splitlines():
        we_s, addr_s, len_s = line.split()
        got_reqs.append((int(we_s), int(addr_s, 16), int(len_s)))
    bb, zb = 0x1010000, 0x1020000
    want_reqs = []
    for cy in range(240):
        want_reqs.append((1, bb + (cy << 8), 159))
        want_reqs.append((1, zb + (cy << 9), 159))
        want_reqs.append((1, zb + (cy << 9) + 160, 159))
    zbuf = np.full((240, 320), 0xFF, np.uint8)
    for h, vs in raster.split_frames(words)[0]:
        want_reqs.extend(raster.span_requests(h, vs, zbuf, screendoor=sd_cfg, bb=bb, zb=zb))
    assert got_reqs == want_reqs, (
        f"sd_cfg={sd_cfg:#x}: got {len(got_reqs)} reqs, want {len(want_reqs)}"
    )
    if sd_cfg == 0xFFFF:
        assert len(got_reqs) == 240 * 3, "full mask should emit zero triangle memory requests"


def test_raster_screendoor_tex():
    """Textured screendoor: RTL frame bit-exact and texel fetch count equals model tex_pixels."""
    prog = bytes([0xC4, 0xC0])  # r0[3:0] = texel; color = r0[3:0]
    rng_s = random.Random(7)
    words = []
    for k in range(40):
        span = rng_s.choice((10, 40, 120))
        cx, cy = rng_s.uniform(-20, 340), rng_s.uniform(-20, 260)
        vs = [record.Vertex(fixed.s11_4(cx + rng_s.uniform(-span, span)), fixed.s11_4(cy + rng_s.uniform(-span, span)),
                            fixed.u0_16(rng_s.random()), fixed.u0_8(rng_s.random()),
                            rng_s.randrange(65536), rng_s.randrange(65536)) for _ in range(3)]
        h = record.Header(pal_base=0, ramp_log2=3, gouraud=rng_s.random() < .5, has_uv=True,
                          cull_back=rng_s.random() < .5, shader=True, tri_id=k)
        words += record.tri_words(h, vs)
    words.append(record.end_frame_word())
    rng = random.Random(123)
    tex_bytes = bytes(rng.randrange(256) for _ in range(32768))
    results = {}
    for label, sd_cfg in [("off", 0), ("on", 0x5A5A)]:
        def prep(b, tb=tex_bytes, w=words):
            (b / "words.mem").write_text("\n".join(f"{x:08x}" for x in w) + "\n")
            (b / "tex.mem").write_text("\n".join(f"{x:02x}" for x in tb) + "\n")
        texlog = f"tex_{label}.log"
        build = run(
            f"raster_sd_tex_{label}", SRCS, "tb_raster", "cocotb_raster", test_dir=HERE,
            parameters=dict(
                NWORDS=len(words), JITTER=1, UV_EN=1, TEX_RESP=1, SCREENDOOR_EN=1, SD_CFG=sd_cfg,
                SHLEN=len(prog), SHPROG=int.from_bytes(prog.ljust(32, b"\0"), "little"),
            ),
            env=dict(NFRAMES=1, TEXLOG=texlog), prepare=prep,
        )
        stats = {}
        want, _ = raster.Renderer(
            prog=prog, plen=len(prog), uv_en=True, tex_mem=tex_bytes, tex_stats=stats, screendoor=sd_cfg,
        ).frame(raster.split_frames(words)[0])
        got = unpack_fb(build / "frame_0.mem")
        assert (got == want).all(), f"tex {label}: {(got != want).sum()} px differ"
        rtl_cnt = int((build / texlog).read_text().strip())
        assert rtl_cnt == stats["tex_pixels"], f"tex {label}: rtl {rtl_cnt} != model {stats['tex_pixels']}"
        results[label] = rtl_cnt
    assert results["on"] < results["off"], f"expected fewer texel fetches with mask on: {results}"

# ---------------------------------------------------------------- gate level
# raster_top as a Yosys netlist (same gate set as area.py --realistic) on the hardest scenes.
import subprocess

def gate_netlist():
    out = REPO / "build" / "raster_gl" / "raster_top_gl.v"
    if not out.exists():
        out.parent.mkdir(parents=True, exist_ok=True)
        rtl = " ".join(str(p) for p in [REPO / "rtl/pkg/crac_mem_pkg.sv", REPO / "rtl/pkg/crac_pkg.sv", *SRCS[:3]])
        subprocess.run(["yosys", "-q", "-p", f"read_verilog -sv {rtl}; synth -flatten -top raster_top; "
                        "abc -g AND,NAND,OR,NOR,XOR,XNOR,ANDNOT,ORNOT,MUX,AOI3,OAI3,AOI4,OAI4; opt_clean; "
                        f"write_verilog -noattr {out}"], check=True, capture_output=True)
    return out

@pytest.mark.skipif(not __import__("os").environ.get("GL_RASTER"), reason="~1 h per frame at gate level: GL_RASTER=1")
@pytest.mark.parametrize("scene,prog_name", [("random", None), ("torus", "FOG")])
def test_raster_gate_level(scene, prog_name):
    prog = getattr(shader, prog_name) if prog_name else b""
    words = SCENES[scene]() if not prog else bake.torus_anim(8, shader=True)[:-1]
    def prep(b):
        (b / "words.mem").write_text("\n".join(f"{w:08x}" for w in words) + "\n")
    srcs = [gate_netlist(), REPO / "tb/models/mem_fake.sv", HERE / "tb_raster.sv"]
    build = run(f"raster_gl_{scene}", srcs, "tb_raster", "cocotb_raster", test_dir=HERE,
                parameters=dict(NWORDS=len(words), JITTER=3, SHPROG=int.from_bytes(prog.ljust(32, b"\0"), "little"),
                                SHLEN=len(prog)), env=dict(NFRAMES=1), prepare=prep)
    want, _ = raster.Renderer(prog=prog, plen=len(prog)).frame(raster.split_frames(words)[0])
    got = unpack_fb(build / "frame_0.mem")
    assert (got == want).all(), f"{scene}: {(got != want).sum()} px differ"

# ---------------------------------------------------------------- textured spans (TEX_EN + tex_fetch)
SRCS_TEX = [REPO / "rtl/pkg/crac_mem_pkg.sv", *SRCS[:3], REPO / "rtl/raster/tex_fetch.sv", *SRCS[3:]]

def tex_scene(seed, n=90):
    """Textured triangles: random U/V over the full u8.8 range (incl. 0 and 0xFFFF corners),
    Z-tested overlaps (failing pixels must not fetch), culling, slivers and off-screen clipping."""
    rng = random.Random(seed)
    edge = (0, 1, 0x00FF, 0x0100, 0x7FFF, 0x8000, 0xFEFF, 0xFF00, 0xFFFF)
    words = []
    for k in range(n):
        span = rng.choice((6, 30, 90, 200))
        cx, cy = rng.uniform(-30, 350), rng.uniform(-30, 270)
        uv = lambda: rng.choice(edge) if rng.random() < .3 else rng.randrange(65536)
        vs = [record.Vertex(fixed.s11_4(cx + rng.uniform(-span, span)), fixed.s11_4(cy + rng.uniform(-span, span)),
                            fixed.u0_16(rng.random()), fixed.u0_8(rng.random()), uv(), uv()) for _ in range(3)]
        if k % 13 == 0:                                      # sliver
            vs[2] = record.Vertex(vs[0].x + 1, vs[0].y + 16, vs[2].z, vs[2].i, vs[2].u, vs[2].v)
        h = record.Header(pal_base=0, ramp_log2=3, gouraud=rng.random() < .5, has_uv=rng.random() < .9,
                          z_test=rng.random() < .8, z_write=True, dither=rng.random() < .3,
                          cull_back=rng.random() < .5, shader=True, tri_id=k)
        words += record.tri_words(h, vs)
    words.append(record.end_frame_word())
    return words

@pytest.mark.parametrize("prog_name,jitter,tex_off", [("tex_4bpp_raw", 0, 0x0000),
                                                      ("tex_4bpp_shade", 0, 0x4F80),
                                                      ("tex_4bpp_raw", 1, 0x0080)])
def test_raster_textured(prog_name, jitter, tex_off):
    """raster_top TEX_EN = 1 + tex_fetch on a slow, jittery texture memory: every textured pixel
    fetches the right 4 bpp texel (address, nibble, clamp at u/v = 0 and 255, non-zero base,
    cache hit/miss, Z-failing pixels skipped) bit-exact with the golden model."""
    prog = shader.STAGE_B_SHADERS[prog_name]
    words = tex_scene(21 + tex_off)
    rng = np.random.default_rng(7)
    texmem = rng.integers(0, 256, 1 << 16, dtype=np.uint8)   # non-periodic: any address slip shows
    def prep(b):
        (b / "words.mem").write_text("\n".join(f"{w:08x}" for w in words) + "\n")
        (b / "tex.mem").write_text("\n".join(f"{x:02x}" for x in texmem) + "\n")
    build = run(f"raster_tex_{prog_name}_{jitter}_{tex_off:x}", SRCS_TEX, "tb_raster", "cocotb_raster",
                test_dir=HERE,
                parameters=dict(NWORDS=len(words), JITTER=3, TEX_EN=1, TEX_OFF=tex_off, TEX_JITTER_EN=jitter,
                                SHLEN=len(prog), SHPROG=int.from_bytes(prog.ljust(32, b"\0"), "little")),
                env=dict(NFRAMES=1), prepare=prep)
    rec = raster.split_frames(words)[0]
    want, _ = raster.Renderer(prog=prog, plen=len(prog), uv_en=True, tex_mem=texmem.tobytes(),
                              tex_base=tex_off, tex_jitter=bool(jitter)).frame(rec)
    got = unpack_fb(build / "frame_0.mem")
    bad = np.argwhere(got != want)
    assert bad.size == 0, f"{len(bad)} px differ, first (y,x)={tuple(bad[0])} got {got[tuple(bad[0])]} want {want[tuple(bad[0])]}"
    assert len(np.unique(want)) >= 12, "texture should show most palette indices"
