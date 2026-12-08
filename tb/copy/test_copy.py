"""Tests for rtl/feeder/copy_engine.sv and rtl/common/client_mux.sv."""
from pathlib import Path
from common.run import REPO, run
from cracmodel import copy_engine as ce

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


def test_copy_fill_and_scanout_no_underrun():
    src = bytes((i * 73 + 19) & 0xFF for i in range(4096))

    def prep(b: Path):
        (b / "src.mem").write_text("\n".join(f"{x:02x}" for x in src) + "\n")

    rtl = [REPO / "rtl/pkg/crac_mem_pkg.sv", REPO / "rtl/pkg/crac_pkg.sv"] + sorted(
        p for p in (REPO / "rtl").rglob("*.sv")
        if p.parent.name not in ("pkg", "chip")
    )
    srcs = [*rtl, REPO / "sim/verilator/qspi_fake.sv", HERE / "tb_copy.sv"]
    build = run("copy_engine_core", srcs, "tb_copy", "cocotb_copy", test_dir=HERE, prepare=prep)

    got_copy = _read_memh(build / "dst_copy.mem", 4096)
    assert got_copy == src, "4 KiB COPY mismatch vs source"

    want_fill = bytearray(137)
    ce.fill_bytes(want_fill, 0xDEADBEEF, 0, 137)
    got_fill = _read_memh(build / "dst_fill.mem", 137)
    assert got_fill == bytes(want_fill), "137 B FILL mismatch vs golden model"
