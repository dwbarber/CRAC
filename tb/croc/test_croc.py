"""Tests for addon/10-croc: OBI->CSR async CDC bridge, SPI contention, strap, and RV32I C firmware."""
import shutil
from pathlib import Path
from common.run import REPO, run
from common.tb_unpack import unpack_fb
from cracmodel import fixed, raster, record

HERE = Path(__file__).parent


def test_obi_bridge_cdc_and_contention():
    srcs = [
        REPO / "rtl/common/rst_sync.sv",
        REPO / "rtl/common/sync2.sv",
        REPO / "rtl/csr/csr_arb.sv",
        REPO / "rtl/croc/obi_to_csr.sv",
        REPO / "rtl/croc/csr_cdc.sv",
        REPO / "rtl/croc/crac_croc_bridge.sv",
        HERE / "tb_croc_bridge.sv",
    ]
    run(
        "croc_bridge",
        srcs,
        "tb_croc_bridge",
        "cocotb_croc",
        test_dir=HERE,
        testcase="bridge_cdc_contention_and_strap",
    )


def test_croc_fw_ring_to_golden_frame():
    fw_hex = REPO / "sw/fw/boot_ring.hex"
    assert fw_hex.exists(), "compiled firmware sw/fw/boot_ring.hex missing"

    def prep(b: Path):
        shutil.copy(fw_hex, b / "boot_ring.hex")

    rtl = [REPO / "rtl/pkg/crac_mem_pkg.sv", REPO / "rtl/pkg/crac_pkg.sv"] + sorted(
        p for p in (REPO / "rtl").rglob("*.sv")
        if p.parent.name not in ("pkg", "chip")
    )
    srcs = [*rtl, REPO / "sim/verilator/qspi_fake.sv", HERE / "rv32i_obi_cpu.sv", HERE / "tb_croc_fw.sv"]
    build = run(
        "croc_fw",
        srcs,
        "tb_croc_fw",
        "cocotb_croc",
        test_dir=HERE,
        testcase="croc_fw_drives_ring_to_frame",
        prepare=prep,
    )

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
    want, _ = raster.Renderer(clear_color=1, clear_color_en=True, clear_z_en=False).frame([(t1_h, t1_v), (t2_h, t2_v)])
    got = unpack_fb(build / "frame_0.mem")
    assert (got == want).all(), f"Croc FW frame mismatch: {(got != want).sum()} px differ"
