"""Tests for addon/15-shader-mt: 2-thread compute latency hiding vs 1-thread baseline."""
from pathlib import Path
from common.run import REPO, run
from cracmodel import compute as cm

HERE = Path(__file__).parent


def _read_memh(path: Path, nbytes: int) -> bytes:
    out = bytearray()
    for line in path.read_text().splitlines():
        s = line.strip()
        if not s or s.startswith("//") or s.startswith("@"):
            continue
        out.append(int(s, 16))
        if len(out) >= nbytes:
            break
    return bytes(out)


def test_shader_mt_life_speedup_and_bit_exact():
    life_in = bytearray(64)
    for r, c in [(1, 2), (2, 3), (3, 1), (3, 2), (3, 3), (6, 4), (6, 5), (6, 6)]:
        life_in[r * 8 + c] = 1

    def prep(b: Path):
        (b / "life_in.mem").write_text("\n".join(f"{x:02x}" for x in life_in) + "\n")

    rtl = [REPO / "rtl/pkg/crac_mem_pkg.sv", REPO / "rtl/pkg/crac_pkg.sv"] + sorted(
        p for p in (REPO / "rtl").rglob("*.sv")
        if p.parent.name not in ("pkg", "chip")
    )
    srcs = [*rtl, REPO / "sim/verilator/qspi_fake.sv", HERE / "tb_shader_mt.sv"]
    build = run("shader_mt_rtl", srcs, "tb_shader_mt", "cocotb_shader_mt", test_dir=HERE, prepare=prep)

    l_mem = bytearray(128)
    l_mem[:64] = life_in
    cm.run_dispatch(cm.build_life_kernel(), l_mem, 8, 8, 0, 64)
    want = bytes(l_mem[64:128])
    assert _read_memh(build / "life_1t.mem", 64) == want
    assert _read_memh(build / "life_2t.mem", 64) == want
