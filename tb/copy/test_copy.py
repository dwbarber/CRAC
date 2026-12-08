"""Tests for rtl/feeder/copy_engine.sv, rtl/common/client_mux.sv, and boot_fsm FLASH_COPY hook."""
from pathlib import Path
from common.run import PSRAM_MODEL, REPO, corner, run
from cracmodel import copy_engine as ce, display, image, record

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


def _rtl_srcs():
    return [REPO / "rtl/pkg/crac_mem_pkg.sv", REPO / "rtl/pkg/crac_pkg.sv"] + sorted(
        p for p in (REPO / "rtl").rglob("*.sv")
        if p.parent.name not in ("pkg", "chip")
    )


def _make_flash_image() -> tuple[bytes, bytes]:
    """Build a 16 KiB flash image: valid v1 bake boot image at 0x0 + test patterns at 0x1000..0x3FFF."""
    # 64 words (256 B) valid v1 bake payload: 63 NOPs + END_FRAME(present=0)
    words = [0x0000_0000] * 63 + [record.end_frame_word(present=False)]
    payload = record.to_bytes(words)
    boot_img = image.build(payload, geom_model=False)
    flash = bytearray([0xFF] * 0x4000)
    flash[0 : len(boot_img)] = boot_img
    for addr in range(0x1000, 0x4000):
        flash[addr] = ((addr * 73) ^ (addr >> 4) ^ 0xA5) & 0xFF
    return bytes(flash), payload


def test_copy_fill_and_scanout_no_underrun():
    src = bytes((i * 73 + 19) & 0xFF for i in range(4096))

    def prep(b: Path):
        (b / "src.mem").write_text("\n".join(f"{x:02x}" for x in src) + "\n")

    srcs = [*_rtl_srcs(), REPO / "sim/verilator/qspi_fake.sv", HERE / "tb_copy.sv"]
    build = run("copy_engine_core", srcs, "tb_copy", "cocotb_copy", test_dir=HERE, prepare=prep)

    got_copy = _read_memh(build / "dst_copy.mem", 4096)
    assert got_copy == src, "4 KiB COPY mismatch vs source"

    want_fill = bytearray(137)
    ce.fill_bytes(want_fill, 0xDEADBEEF, 0, 137)
    got_fill = _read_memh(build / "dst_fill.mem", 137)
    assert got_fill == bytes(want_fill), "137 B FILL mismatch vs golden model"


def _flash_srcs():
    return [
        PSRAM_MODEL / "rtl/aps6404l.v",
        PSRAM_MODEL / "rtl/qspi_pmod.v",
        REPO / "tb/models/w25q128.v",
        *_rtl_srcs(),
        HERE / "tb_flash_copy.sv",
    ]


def test_flash_copy_quad_and_scanout():
    flash, boot_payload = _make_flash_image()

    def prep(b: Path):
        display.write_memh(flash, str(b / "flash.mem"))

    params = corner("max")
    params.update(DELAY_MODE=0, COPY_EN=1, FLASH_QE=1, FLASH_INIT="flash.mem")
    build = run(
        "flash_copy_quad", _flash_srcs(), "tb_flash_copy", "cocotb_flash_copy",
        parameters=params, includes=[PSRAM_MODEL / "rtl"],
        test_dir=HERE, prepare=prep, testcase="flash_copy_quad_full",
    )

    assert _read_memh(build / "boot_dst.mem", len(boot_payload)) == boot_payload

    for fname, fsrc, length, label in [
        ("dst_preboot.mem",   0x1000, 32,  "pre-boot queued 32 B FLASH_COPY"),
        ("dst_aligned.mem",   0x1000, 16,  "16 B aligned FLASH_COPY"),
        ("dst_unaligned.mem", 0x1013, 13,  "13 B unaligned FLASH_COPY"),
        ("dst_pagecross.mem", 0x2003, 137, "137 B page-crossing FLASH_COPY"),
        ("dst_ramb.mem",      0x3000, 512, "512 B RAM B FLASH_COPY"),
    ]:
        want = bytearray(length)
        ce.flash_copy_bytes(flash, want, fsrc, 0, length, flash_quad=True)
        got = _read_memh(build / fname, length)
        assert got == bytes(want), f"{label} mismatch"


def test_flash_copy_1bit_spi_no_underrun():
    flash, boot_payload = _make_flash_image()

    def prep(b: Path):
        display.write_memh(flash, str(b / "flash.mem"))

    params = corner("max")
    params.update(DELAY_MODE=0, COPY_EN=1, FLASH_QE=0, FLASH_INIT="flash.mem")
    build = run(
        "flash_copy_1bit", _flash_srcs(), "tb_flash_copy", "cocotb_flash_copy",
        parameters=params, includes=[PSRAM_MODEL / "rtl"],
        test_dir=HERE, prepare=prep, testcase="flash_copy_1bit_spi",
    )

    assert _read_memh(build / "boot_dst.mem", len(boot_payload)) == boot_payload
    got_a = _read_memh(build / "dst_aligned.mem", 75)
    want_a = bytearray(75)
    ce.flash_copy_bytes(flash, want_a, 0x1005, 0, 75, flash_quad=False)
    assert got_a == bytes(want_a), "75 B 1-bit SPI FLASH_COPY mismatch"


def test_boot_copy_en_0_compat():
    flash, boot_payload = _make_flash_image()

    def prep(b: Path):
        display.write_memh(flash, str(b / "flash.mem"))

    params = corner("max")
    params.update(DELAY_MODE=0, COPY_EN=0, FLASH_QE=1, FLASH_INIT="flash.mem")
    build = run(
        "flash_copy_en0", _flash_srcs(), "tb_flash_copy", "cocotb_flash_copy",
        parameters=params, includes=[PSRAM_MODEL / "rtl"],
        test_dir=HERE, prepare=prep, testcase="boot_copy_en_0_compat",
    )

    assert _read_memh(build / "boot_dst.mem", len(boot_payload)) == boot_payload


def test_flash_copy_stage_d_profile():
    flash, boot_payload = _make_flash_image()

    def prep(b: Path):
        display.write_memh(flash, str(b / "flash.mem"))

    params = corner("max")
    params.update(DELAY_MODE=0, STAGE=4, COPY_EN=0, FLASH_QE=1, FLASH_INIT="flash.mem")
    build = run(
        "flash_copy_stage_d", _flash_srcs(), "tb_flash_copy", "cocotb_flash_copy",
        parameters=params, includes=[PSRAM_MODEL / "rtl"],
        test_dir=HERE, prepare=prep, testcase="flash_copy_stage_d_profile",
    )

    assert _read_memh(build / "boot_dst.mem", len(boot_payload)) == boot_payload
    want = bytearray(16)
    ce.flash_copy_bytes(flash, want, 0x1000, 0, 16, flash_quad=True)
    got = _read_memh(build / "dst_aligned.mem", 16)
    assert got == bytes(want), "Stage D (STAGE=4, COPY_EN=0) 16 B FLASH_COPY mismatch"
