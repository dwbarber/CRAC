"""Tests for rtl/compute/compute_core.sv & compute_lsu.sv: Mandelbrot, Life, and S5 vtx_cull bit-exact."""
import json
import sys
from pathlib import Path
from common.run import REPO, run
from cracmodel import compute as cm

HERE = Path(__file__).parent
if str(REPO / "tools") not in sys.path:
    sys.path.insert(0, str(REPO / "tools"))
import gen_libcrac_headers as gh  # noqa: E402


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
    build = run("compute_core_rtl", srcs, "tb_compute", "cocotb_compute", test_dir=HERE, prepare=prep,
                testcase="compute_mandelbrot_and_life")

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


def test_compute_vtx_cull_rtl():
    """S5: compute_core RTL vertex-transform & backface/frustum culling matches golden model bit-exact."""
    p = gh.VTX_CULL
    tris = gh.VTX_CULL_TRIS
    verts = [v for t in tris for v in t]
    in_bytes = b"".join(bytes((x & 0xFF, y & 0xFF, z & 0xFF, 0)) for x, y, z in verts)

    def prep(b: Path):
        (b / "life_in.mem").write_text("00\n")
        (b / "vtx_cull_in.json").write_text(json.dumps({
            "in_hex": in_bytes.hex(),
            "n_verts": len(verts),
            "n_tris": len(tris),
            "cos": p["COS_Q412"],
            "sin": p["SIN_Q412"],
            "cx": p["CX_BIAS"],
            "cy": p["CY_BIAS"],
        }))

    rtl = [REPO / "rtl/pkg/crac_mem_pkg.sv", REPO / "rtl/pkg/crac_pkg.sv"] + sorted(
        p_sv for p_sv in (REPO / "rtl").rglob("*.sv")
        if p_sv.parent.name not in ("pkg", "chip")
    )
    srcs = [*rtl, REPO / "sim/verilator/qspi_fake.sv", HERE / "tb_compute.sv"]
    build = run("compute_vtx_cull_rtl", srcs, "tb_compute", "cocotb_compute", test_dir=HERE, prepare=prep,
                testcase="compute_vtx_cull_pass")
    res = json.loads((build / "vtx_cull_out.json").read_text())
    got_xform = bytes.fromhex(res["xform_hex"])
    got_flags = bytes.fromhex(res["flags_hex"])

    want_xform = cm.vtx_xform_ref(verts, p["COS_Q412"], p["SIN_Q412"], p["CX_BIAS"], p["CY_BIAS"])
    want_flags = cm.tri_cull_ref(want_xform)
    assert got_xform == want_xform, "compute_core vtx_xform RTL mismatch vs golden model"
    assert got_flags == want_flags, f"compute_core tri_cull RTL mismatch: {list(got_flags)} != {list(want_flags)}"
    assert list(got_flags) == [1, 0, 1, 0, 2, 2, 2, 2, 1, 0]
