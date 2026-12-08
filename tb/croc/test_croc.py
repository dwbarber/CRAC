"""Tests for addon/10-croc: OBI->CSR async CDC bridge, SPI contention, strap, RV32I ISA, crt0, and C firmware."""
import json
import os
import shutil
import struct
import subprocess
from pathlib import Path
from common.run import REPO, run
from common.tb_unpack import unpack_fb
from cracmodel import fixed, raster, record

HERE = Path(__file__).parent
RISCV_GCC = os.environ.get("RISCV_GCC", "/opt/riscv/bin/riscv32-unknown-elf-gcc")
RISCV_OBJCOPY = os.environ.get("RISCV_OBJCOPY", "/opt/riscv/bin/riscv32-unknown-elf-objcopy")
RISCV_NM = os.environ.get("RISCV_NM", "/opt/riscv/bin/riscv32-unknown-elf-nm")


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


# ---------------------------------------------------------------------------
# W1: crt0.S .bss zero-initialization and .data copy (LMA==VMA and LMA!=VMA)
# ---------------------------------------------------------------------------

_CRT0_TEST_C = r"""
#include <stdint.h>

#define SENTINEL (*(volatile uint32_t *)0x10000FF8u)
#define OUT_BASE ((volatile uint32_t *)0x10000F80u)

volatile uint32_t bss_scalar;
volatile uint32_t bss_arr[8];
volatile uint32_t data_scalar = 0x12345678u;
volatile uint32_t data_arr[4] = {0xCAFEBABEu, 0xDEADBEEFu, 0x01020304u, 0x80000001u};

int main(void) {
    uint32_t err = 0;
    if (bss_scalar != 0u) err |= 1u;
    for (int i = 0; i < 8; i++) {
        if (bss_arr[i] != 0u) err |= 2u;
    }
    if (data_scalar != 0x12345678u) err |= 4u;
    if (data_arr[0] != 0xCAFEBABEu || data_arr[1] != 0xDEADBEEFu ||
        data_arr[2] != 0x01020304u || data_arr[3] != 0x80000001u) err |= 8u;

    /* Snapshot initial values before mutating */
    OUT_BASE[0] = bss_scalar;
    OUT_BASE[1] = bss_arr[7];
    OUT_BASE[2] = data_scalar;
    OUT_BASE[3] = data_arr[0];
    OUT_BASE[4] = data_arr[3];

    /* Confirm both sections live in writable SRAM */
    bss_scalar = 0x55AA33CCu;
    data_scalar = 0x87654321u;
    OUT_BASE[5] = bss_scalar;
    OUT_BASE[6] = data_scalar;

    SENTINEL = err ? (0xDEAD0000u | err) : 0x600DF00Du;
    return 0;
}
"""

_SPLIT_LMA_LD = r"""
ENTRY(_start)
MEMORY {
    SRAM (rwx) : ORIGIN = 0x10000000, LENGTH = 4K
}
SECTIONS {
    .text : {
        *(.text.start)
        *(.text*)
    } > SRAM
    .rodata : {
        *(.rodata*)
        *(.srodata*)
    } > SRAM
    . = ALIGN(4);
    _data_lma = .;
    .data 0x10000800 : AT(_data_lma) {
        . = ALIGN(4);
        __data_start = .;
        *(.data*)
        *(.sdata*)
        . = ALIGN(4);
        __data_end = .;
    } > SRAM
    __data_load = LOADADDR(.data);
    .bss (NOLOAD) : {
        . = ALIGN(4);
        __bss_start = .;
        *(.bss*)
        *(.sbss*)
        *(COMMON)
        *(.scommon)
        . = ALIGN(4);
        __bss_end = .;
    } > SRAM
    _stack_top = ORIGIN(SRAM) + LENGTH(SRAM) - 16;
}
"""


def _compile_rv32i_hex(tmp_path: Path, c_src: str, link_ld: Path, name: str) -> tuple[Path, dict[str, int]]:
    c_file = tmp_path / f"{name}.c"
    elf = tmp_path / f"{name}.elf"
    bin_f = tmp_path / f"{name}.bin"
    hex_f = tmp_path / f"{name}.hex"
    c_file.write_text(c_src)
    subprocess.run(
        [
            RISCV_GCC, "-march=rv32i", "-mabi=ilp32", "-Os", "-ffreestanding", "-nostdlib",
            "-Wall", "-Wextra", "-Werror", "-Wl,--no-warn-rwx-segments",
            "-T", str(link_ld), str(REPO / "sw/fw/crt0.S"), str(c_file), "-o", str(elf),
        ],
        check=True,
    )
    subprocess.run([RISCV_OBJCOPY, "-O", "binary", str(elf), str(bin_f)], check=True)
    raw = bin_f.read_bytes()
    raw += b"\x00" * ((-len(raw)) % 4)
    hex_f.write_text("\n".join(f"{w:08x}" for (w,) in struct.iter_unpack("<I", raw)) + "\n")
    nm_out = subprocess.check_output([RISCV_NM, str(elf)], text=True)
    syms = {}
    for line in nm_out.splitlines():
        parts = line.split()
        if len(parts) >= 3:
            syms[parts[2]] = int(parts[0], 16)
    return hex_f, syms


def test_crt0_bss_clear_and_data_copy(tmp_path):
    """W1: crt0.S clears .bss (even with SRAM pre-filled 0xA5A5A5A5) and copies .data (LMA==VMA & LMA!=VMA)."""
    srcs = [HERE / "rv32i_obi_cpu.sv", HERE / "tb_rv32i_cpu.sv"]
    out_word_base = 0x0F80 // 4
    expected_out = [0, 0, 0x12345678, 0xCAFEBABE, 0x80000001, 0x55AA33CC, 0x87654321]

    # Case 1: standard sw/fw/link.ld (LMA == VMA), SRAM pre-filled with 0xA5A5A5A5
    hex1, syms1 = _compile_rv32i_hex(tmp_path, _CRT0_TEST_C, REPO / "sw/fw/link.ld", "crt0_same_lma")
    assert syms1["__bss_end"] > syms1["__bss_start"], "expected nonzero .bss size"
    assert syms1["__data_load"] == syms1["__data_start"]

    def prep1(b: Path):
        shutil.copy(hex1, b / "prog.hex")
        (b / "expect.json").write_text(json.dumps({
            "reads": [{"word_idx": out_word_base + i} for i in range(len(expected_out))]
        }))

    build1 = run(
        "rv32i_crt0_bss",
        srcs,
        "tb_rv32i_cpu",
        "cocotb_croc",
        test_dir=HERE,
        testcase="rv32i_cpu_run_and_dump",
        prepare=prep1,
        parameters={"SRAM_INIT": 0xA5A5A5A5},
    )
    res1 = json.loads((build1 / "results.json").read_text())
    assert res1["sentinel"] == 0x600DF00D
    for i, want in enumerate(expected_out):
        got = res1["words"][str(out_word_base + i)]
        assert got == want, f"LMA==VMA out[{i}]: got {got:#010x} want {want:#010x}"

    # Case 2: split LMA != VMA (relocated .data at 0x1000_0800), SRAM pre-filled with 0xA5A5A5A5
    split_ld = tmp_path / "split.ld"
    split_ld.write_text(_SPLIT_LMA_LD)
    hex2, syms2 = _compile_rv32i_hex(tmp_path, _CRT0_TEST_C, split_ld, "crt0_split_lma")
    assert syms2["__data_load"] != syms2["__data_start"], "expected LMA != VMA for split linker script"
    assert syms2["__data_start"] == 0x10000800

    def prep2(b: Path):
        shutil.copy(hex2, b / "prog.hex")
        (b / "expect.json").write_text(json.dumps({
            "reads": [{"word_idx": out_word_base + i} for i in range(len(expected_out))]
        }))

    build2 = run(
        "rv32i_crt0_data_copy",
        srcs,
        "tb_rv32i_cpu",
        "cocotb_croc",
        test_dir=HERE,
        testcase="rv32i_cpu_run_and_dump",
        prepare=prep2,
        parameters={"SRAM_INIT": 0xA5A5A5A5},
    )
    res2 = json.loads((build2 / "results.json").read_text())
    assert res2["sentinel"] == 0x600DF00D
    for i, want in enumerate(expected_out):
        got = res2["words"][str(out_word_base + i)]
        assert got == want, f"LMA!=VMA out[{i}]: got {got:#010x} want {want:#010x}"


# ---------------------------------------------------------------------------
# W2: Direct RV32I CPU-level test for SRA and SRAI sign-extension
# ---------------------------------------------------------------------------

def _enc_r(f7, rs2, rs1, f3, rd, op):
    return ((f7 & 0x7F) << 25) | ((rs2 & 0x1F) << 20) | ((rs1 & 0x1F) << 15) | ((f3 & 7) << 12) | ((rd & 0x1F) << 7) | (op & 0x7F)

def _enc_i(imm12, rs1, f3, rd, op):
    return ((imm12 & 0xFFF) << 20) | ((rs1 & 0x1F) << 15) | ((f3 & 7) << 12) | ((rd & 0x1F) << 7) | (op & 0x7F)

def _enc_s(imm12, rs2, rs1, f3, op):
    imm12 &= 0xFFF
    return ((imm12 >> 5) << 25) | ((rs2 & 0x1F) << 20) | ((rs1 & 0x1F) << 15) | ((f3 & 7) << 12) | ((imm12 & 0x1F) << 7) | (op & 0x7F)

def _enc_u(imm20, rd, op):
    return ((imm20 & 0xFFFFF) << 12) | ((rd & 0x1F) << 7) | (op & 0x7F)

def _enc_j(offset, rd):
    o = offset & 0x1FFFFF
    imm = (((o >> 20) & 1) << 19) | (((o >> 1) & 0x3FF) << 9) | (((o >> 11) & 1) << 8) | ((o >> 12) & 0xFF)
    return (imm << 12) | ((rd & 0x1F) << 7) | 0x6F

def _li(prog: list[int], rd: int, val: int):
    val &= 0xFFFFFFFF
    lo = val & 0xFFF
    if lo >= 0x800:
        lo -= 0x1000
    hi = ((val - lo) >> 12) & 0xFFFFF
    prog.append(_enc_u(hi, rd, 0x37))            # LUI rd, hi
    prog.append(_enc_i(lo, rd, 0, rd, 0x13))     # ADDI rd, rd, lo

def _sra32(val: int, shamt: int) -> int:
    s = val & 0xFFFFFFFF
    if s >= 0x80000000:
        s -= 0x100000000
    return (s >> (shamt & 0x1F)) & 0xFFFFFFFF


def test_rv32i_sra_srai_sign_extension():
    """W2: Direct RV32I CPU test of SRA & SRAI (plus SRL/SRLI contrast) across pos/neg operands and shifts 0,1,15,31."""
    operands = [
        0x80000000,  # INT32_MIN (negative)
        0xFFFFFFFF,  # -1 (negative)
        0x81234567,  # negative mixed bits
        0xF0000001,  # negative with LSB set
        0x7FFFFFFF,  # INT32_MAX (positive)
        0x12345678,  # positive mixed bits
        0x00000001,  # +1 (positive)
        0x00000000,  # 0
    ]
    shifts = [0, 1, 15, 31]

    # Store results at 0x1000_0A00 (word index 640 .. 767; plenty of room below sentinel at 1022).
    out_base_addr = 0x10000A00
    out_word_base = 0x0A00 // 4
    prog: list[int] = []
    expected: list[tuple[str, int]] = []

    # x1 = out_base_addr
    _li(prog, 1, out_base_addr)

    def emit_store(reg: int, label: str, want: int):
        idx = len(expected)
        prog.append(_enc_s(idx * 4, reg, 1, 2, 0x23))  # SW reg, idx*4(x1)
        expected.append((label, want))

    for val in operands:
        _li(prog, 2, val)  # x2 = operand
        for sh in shifts:
            # 1. SRAI x3, x2, sh
            prog.append(_enc_i((0x20 << 5) | (sh & 0x1F), 2, 5, 3, 0x13))
            emit_store(3, f"SRAI({val:#010x}, {sh})", _sra32(val, sh))
            # 2. SRA x4, x2, x5 (with x5 = sh + 32 to also verify 5-bit shift mask)
            _li(prog, 5, sh + 32)
            prog.append(_enc_r(0x20, 5, 2, 5, 4, 0x33))
            emit_store(4, f"SRA({val:#010x}, {sh}+32)", _sra32(val, sh))

    # Contrast: SRLI & SRL on 0x80000000 must zero-fill (not sign-extend)
    _li(prog, 2, 0x80000000)
    for sh in (1, 15, 31):
        prog.append(_enc_i(sh & 0x1F, 2, 5, 3, 0x13))          # SRLI x3, x2, sh
        emit_store(3, f"SRLI(0x80000000, {sh})", (0x80000000 >> sh) & 0xFFFFFFFF)
        _li(prog, 5, sh)
        prog.append(_enc_r(0x00, 5, 2, 5, 4, 0x33))            # SRL x4, x2, x5
        emit_store(4, f"SRL(0x80000000, {sh})", (0x80000000 >> sh) & 0xFFFFFFFF)

    # Write DONE sentinel 0x600DF00D to 0x1000_0FF8 and spin
    _li(prog, 6, 0x10000FF8)
    _li(prog, 7, 0x600DF00D)
    prog.append(_enc_s(0, 7, 6, 2, 0x23))  # SW x7, 0(x6)
    prog.append(_enc_j(0, 0))              # J .

    assert len(prog) * 4 < 0x0A00, f"program ({len(prog)*4} B) overlaps output buffer"
    assert out_word_base + len(expected) < 1020

    def prep(b: Path):
        (b / "prog.hex").write_text("\n".join(f"{w:08x}" for w in prog) + "\n")
        (b / "expect.json").write_text(json.dumps({
            "reads": [{"word_idx": out_word_base + i} for i in range(len(expected))]
        }))

    srcs = [HERE / "rv32i_obi_cpu.sv", HERE / "tb_rv32i_cpu.sv"]
    build = run(
        "rv32i_sra_srai",
        srcs,
        "tb_rv32i_cpu",
        "cocotb_croc",
        test_dir=HERE,
        testcase="rv32i_cpu_run_and_dump",
        prepare=prep,
    )
    res = json.loads((build / "results.json").read_text())
    assert res["sentinel"] == 0x600DF00D
    for i, (label, want) in enumerate(expected):
        got = res["words"][str(out_word_base + i)]
        assert got == want, f"{label}: got {got:#010x} want {want:#010x}"


def test_csr_cdc_one_sided_resets():
    """R2-1: CPU-only and GPU-only resets never launch, replay or hang a CSR transaction."""
    srcs = [REPO / "rtl/common/rst_sync.sv", REPO / "rtl/common/sync2.sv", REPO / "rtl/croc/csr_cdc.sv",
            HERE / "tb_csr_cdc_rdc.sv"]
    run("csr_cdc_rdc", srcs, "tb_csr_cdc_rdc", "cocotb_csr_cdc_rdc", test_dir=HERE, testcase="one_sided_resets")
