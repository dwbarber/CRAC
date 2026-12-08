"""Tests for tools/crac_game.py: ring-buffer Pong gameplay, wraparound, and RTL frame render."""
import sys
from pathlib import Path
from common.run import REPO, run
from common.tb_unpack import unpack_fb

sys.path.insert(0, str(REPO / "tools"))
import crac_game  # noqa: E402
from cracmodel import cmdproc as cp, raster  # noqa: E402


def test_pong_sim_loop_and_ring_wrap():
    """Run 25 frames through SimTransport with a 4 KiB ring; verify motion, wraparound, and fences."""
    sim = crac_game.SimTransport()

    def script(i, g):
        return (i % 6 < 3, i % 6 >= 3)

    game, sub = crac_game.run_game(sim, nframes=25, rb_log2=12, script=script)
    assert len(sim.frames) == 25
    assert sub.wraps >= 1, f"expected ring wraparound over 25 frames, got {sub.wraps}"
    assert sim.fence_history == list(range(1, 26))
    assert not sim.err
    # Frame 0 and frame 10 must differ (ball/paddles moved)
    assert (sim.frames[0] != sim.frames[10]).any()
    # Non-trivial pixels rendered (borders + net + paddles + ball + scores)
    assert (sim.frames[0] != 0).sum() > 2000


def test_pong_scoring_and_pad_input():
    """Verify SNES PAD input moves player paddle and ball scores when unblocked."""
    sim = crac_game.SimTransport()
    sim.pad_state = 1 << 4  # UP
    game_up, _ = crac_game.run_game(sim, nframes=30, rb_log2=12)
    assert game_up.p1_y == 8, "UP pad input should clamp P1 paddle at top border"

    sim2 = crac_game.SimTransport()
    sim2.pad_state = 1 << 5  # DOWN -> moves paddle out of ball path so AI scores
    game, _ = crac_game.run_game(sim2, nframes=150, rb_log2=12)
    assert game.p1_y == crac_game.H - 8 - game.pad_h
    assert game.score2 >= 1, f"expected AI score when P1 clamped at bottom, got {game.score1}-{game.score2}"


def test_pong_frame_on_cmdproc_rtl():
    """Submit a real PongGame ring-buffer frame to crac_core #(.CMDPROC_EN(1)) and check bit-exact FB."""
    game = crac_game.PongGame()
    game.step(pad_up=True)
    words = game.build_frame_packets(first_frame=True) + cp.cmd_fence(0x504F4E47)
    raw = cp.encode_bytes(words)
    assert len(raw) < 4096, f"single Pong frame ({len(raw)} B) must fit in 4 KiB ring"

    rb = bytearray(4096)
    rb[: len(raw)] = raw

    def prep(b: Path):
        (b / "rb.mem").write_text("\n".join(f"{x:02x}" for x in rb) + "\n")

    rtl = [REPO / "rtl/pkg/crac_mem_pkg.sv", REPO / "rtl/pkg/crac_pkg.sv"] + sorted(
        p for p in (REPO / "rtl").rglob("*.sv")
        if p.parent.name not in ("pkg", "chip")
    )
    tb_dir = REPO / "tb/cmdproc"
    srcs = [*rtl, REPO / "sim/verilator/qspi_fake.sv", tb_dir / "tb_cmdproc.sv"]
    build = run(
        "crac_game_rtl",
        srcs,
        "tb_cmdproc",
        "cocotb_game_rtl",
        test_dir=Path(__file__).parent,
        env=dict(WPTR=len(raw), FENCE=0x504F4E47),
        prepare=prep,
    )
    want, _ = raster.Renderer(clear_color=0, clear_color_en=True, clear_z_en=False).frame(game.scene_tris())
    got = unpack_fb(build / "frame_0.mem")
    assert (got == want).all(), f"Pong RTL frame mismatch: {(got != want).sum()} px differ"
