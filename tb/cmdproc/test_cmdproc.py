"""Tests for rtl/feeder/cmd_proc.sv: ring-buffer scene rendering bit-exact + wraparound + fence IRQ."""
from pathlib import Path
from common.run import REPO, run
from common.tb_unpack import unpack_fb
from cracmodel import cmdproc as cp, fixed, raster, record
from cracmodel.csr import CSR

HERE = Path(__file__).parent


def test_cmdproc_scene_and_fence_irq():
    # Two flat triangles pushed through the ring buffer (reproducing direct RASTER_PUSH / walker output)
    t1_h = record.Header(pal_base=5, z_test=False, z_write=False, tri_id=0)
    t1_v = [
        record.Vertex(fixed.s11_4(20), fixed.s11_4(20), 0, 0),
        record.Vertex(fixed.s11_4(90), fixed.s11_4(20), 0, 0),
        record.Vertex(fixed.s11_4(20), fixed.s11_4(80), 0, 0),
    ]
    t2_h = record.Header(pal_base=11, z_test=False, z_write=False, tri_id=1)
    t2_v = [
        record.Vertex(fixed.s11_4(50), fixed.s11_4(30), 0, 0),
        record.Vertex(fixed.s11_4(140), fixed.s11_4(60), 0, 0),
        record.Vertex(fixed.s11_4(40), fixed.s11_4(110), 0, 0),
    ]
    tri_words = record.tri_words(t1_h, t1_v) + record.tri_words(t2_h, t2_v)

    # Batch 1: SET_REG CTRL (run=1, scene_owner=1, clear_color=1, clear_color_en=1), PUSH_WORDS, SWAP, WAIT_IDLE, FENCE
    b1_words = (
        cp.cmd_nop()
        + cp.cmd_set_reg(CSR["CTRL"], 0x00FF_1013)
        + cp.cmd_push_words(tri_words)
        + cp.cmd_swap()
        + cp.cmd_wait_idle(0x01)
        + cp.cmd_fence(0xCAFEBABE)
    )
    b1_bytes = cp.encode_bytes(b1_words)
    # Batch 2 (wraps around 128-byte ring!): 10 NOPs + FENCE(0xDEADBEEF) = 48 bytes (96+48=144 > 128)
    b2_words = cp.cmd_nop() * 10 + cp.cmd_fence(0xDEADBEEF)
    b2_bytes = cp.encode_bytes(b2_words)

    rb_size = 128
    assert len(b1_bytes) < rb_size and len(b1_bytes) + len(b2_bytes) > rb_size, "must wrap 128B ring"
    ring = bytearray(rb_size)
    ring[:len(b1_bytes)] = b1_bytes

    def prep(b):
        (b / "rb.mem").write_text("\n".join(f"{x:02x}" for x in ring) + "\n")

    rtl = [REPO / "rtl/pkg/crac_mem_pkg.sv", REPO / "rtl/pkg/crac_pkg.sv"] + sorted(
        p for p in (REPO / "rtl").rglob("*.sv")
        if p.parent.name not in ("pkg", "chip")
    )
    srcs = [*rtl, REPO / "sim/verilator/qspi_fake.sv", HERE / "tb_cmdproc.sv"]
    build = run(
        "cmdproc_core", srcs, "tb_cmdproc", "cocotb_cmdproc",
        test_dir=HERE,
        env=dict(
            WPTR1=len(b1_bytes),
            WPTR2=len(b1_bytes) + len(b2_bytes),
            B2_WORDS=",".join(f"{w:08x}" for w in b2_words),
        ),
        prepare=prep,
    )

    want, _ = raster.Renderer(clear_color=1, clear_color_en=True, clear_z_en=False).frame([(t1_h, t1_v), (t2_h, t2_v)])
    got = unpack_fb(build / "frame_0.mem")
    assert (got == want).all(), f"cmdproc frame mismatch: {(got != want).sum()} px differ"
