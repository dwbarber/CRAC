"""tri_feeder playback semantics: loop, next_anim (with wrap), pause/step, restart."""
from pathlib import Path
import pytest
from common.run import run, REPO
from cracmodel import record

HERE = Path(__file__).parent
SRCS = [REPO / "rtl/feeder/tri_feeder.sv", REPO / "tb/models/mem_fake.sv", HERE / "tb_feeder.sv"]

def anim(a, nframes, last):
    w = []
    for f in range(nframes):
        v = [record.Vertex(0, 0, 0, 0)] * 3
        w += record.tri_words(record.Header(tri_id=a * 16 + f, has_uv=(f == 1)), v)   # one record with U/V
        w.append(record.end_frame_word())
    w.append(record.Header(op=record.OP_END_ANIM, z_test=False, z_write=False, tri_id=int(last)).word())
    return w

A = [0, 1, 2]; B = [16, 17]
EXPECT = {
    "loop":    A + A + A[:2],
    "next":    [0, 1, 16, 17, 16, 17, 0, 1, 2][:9],
    "pause":   [0, 1, 1, 1, 1, 2, 2, 2, 0, 1],
    "restart": [0, 1, 16, 17, 0, 1, 2],     # restart pulsed while B1 streams: takes effect at its END_FRAME
}

@pytest.mark.parametrize("sc", list(EXPECT))
def test_feeder(sc):
    words = anim(0, 3, False) + anim(1, 2, True)
    data = record.to_bytes(words)
    def prep(b):
        (b / "bake.mem").write_text("\n".join(f"{x:02x}" for x in data) + "\n")
    build = run(f"feeder_{sc}", SRCS, "tb_feeder", "cocotb_feeder", test_dir=HERE, env=dict(SCENARIO=sc), prepare=prep)
    got = [int(x) for x in (build / "frames.txt").read_text().split()]
    want = EXPECT[sc]
    assert got[:len(want)] == want, f"{sc}: got {got[:len(want)]}, want {want}"
