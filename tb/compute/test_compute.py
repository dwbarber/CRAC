"""Tests for rtl/compute/compute_core.sv & compute_lsu.sv: Mandelbrot + Game of Life bit-exact."""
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


def test_compute_mandelbrot_and_life_rtl():
    # Initial 8x8 Life board: blinker + glider
    life_in = bytearray(64)
    for r, c in [(1, 2), (2, 3), (3, 1), (3, 2), (3, 3), (6, 4), (6, 5), (6, 6)]:
        life_in[r * 8 + c] = 1

    def prep(b: Path):
        (b / "life_in.mem").write_text("\n".join(f"{x:02x}" for x in life_in) + "\n")

    rtl = [REPO / "rtl/pkg/crac_mem_pkg.sv", REPO / "rtl/pkg/crac_pkg.sv"] + sorted(
        p for p in (REPO / "rtl").rglob("*.sv")
        if p.parent.name not in ("pkg", "chip")
    )
    srcs = [*rtl, REPO / "sim/verilator/qspi_fake.sv", HERE / "tb_compute.sv"]
    build = run("compute_core_rtl", srcs, "tb_compute", "cocotb_compute", test_dir=HERE, prepare=prep)

    # Golden Mandelbrot 32x24
    w, h = 32, 24
    x0 = (-2 * 4096) & 0xFFFF
    y0 = (-int(1.2 * 4096)) & 0xFFFF
    dx = (3 * 4096) // w
    dy = (int(2.4 * 4096)) // h
    m_mem = bytearray(w * h)
    cm.run_dispatch(cm.build_mandelbrot_kernel(), m_mem, w, h, 0, 0, args=(x0, y0, dx, dy))
    got_mandel = _read_memh(build / "mandel_out.mem", w * h)
    assert got_mandel == bytes(m_mem), "Mandelbrot 32x24 RTL mismatch vs golden model"

    # Golden Life 8x8
    l_mem = bytearray(128)
    l_mem[:64] = life_in
    cm.run_dispatch(cm.build_life_kernel(), l_mem, 8, 8, 0, 64)
    got_life = _read_memh(build / "life_out.mem", 64)
    assert got_life == bytes(l_mem[64:128]), "Game of Life 8x8 RTL mismatch vs golden model"
