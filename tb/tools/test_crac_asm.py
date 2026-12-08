"""tools/crac_asm.py: encoding table vs the shader_core ISA, round trip against every shader
program in model/cracmodel/shader.py, and assembled binaries executed on the golden model."""
import random, sys
import numpy as np
import pytest
from common.run import REPO
sys.path.insert(0, str(REPO / "tools"))
import crac_asm                                            # noqa: E402
import crac_uart                                           # noqa: E402
from cracmodel import shader                               # noqa: E402
from cracmodel.csr import CSR                              # noqa: E402

SHADER_DIR = REPO / "tools" / "shaders"
NOPS = set(range(0x00, 0x10)) | set(range(0x38, 0x40))     # bytes shader_core executes as nop

def canonical():
    """byte -> canonical source line, from the OPS table."""
    out = {}
    for m, (base, kind) in crac_asm.OPS.items():
        if kind == "":
            lines = {base: m}
        elif kind == "imm4":
            lines = {base | i: f"{m} {i}" for i in range(16)}
        elif kind == "a":
            lines = {base | a: f"{m} r{a}" for a in range(4)}
        else:
            lines = {base | (b << 2) | a: f"{m} r{a}, r{b}" for a in range(4) for b in range(4)}
        for byte, line in lines.items():
            assert byte not in out, f"0x{byte:02X} encoded twice ({out[byte]}, {line})"
            out[byte] = line
    return out

def test_table_covers_isa():
    enc = canonical()
    # every byte is either exactly one canonical instruction or a decoder nop
    assert set(enc) | NOPS == set(range(256))
    assert set(enc) & NOPS == {0x00}
    for byte, line in enc.items():
        assert crac_asm.assemble(line) == bytes([byte]), line

@pytest.mark.parametrize("name", sorted(shader.SHADERS))
def test_existing_programs_roundtrip(name):
    src = (SHADER_DIR / f"{name}.s").read_text()
    assert crac_asm.assemble(src) == shader.SHADERS[name]

def test_every_source_has_a_model_program():
    assert {p.stem for p in SHADER_DIR.glob("*.s")} == set(shader.SHADERS)

def test_canonical_reassembles_programs():
    enc = canonical()
    for name, prog in shader.SHADERS.items():
        src = "\n".join(enc[b] if b in enc else f".byte 0x{b:02X}" for b in prog)
        assert crac_asm.assemble(src) == prog, name

def test_pseudo_ops_and_syntax():
    a = crac_asm.assemble
    assert a("li r0, 0x5A") == bytes([0x1A, 0x25])
    assert a("mov r1, x\nmov r2, Y\nmov r3, texel\nmov r0, tri_id\nmov r1, z8") == \
        a("x r1\ny r2\ntex r3\ntri r0\nz8 r1")
    assert a("shr r1, 3") == a("shr r1") * 3
    assert a("shl r2, 0") == b""
    assert a("  ADD R1 , R2   ; comment\n# full-line comment\n\n") == bytes([0x69])
    assert a(".byte 0x38, 0b1, 2_0") == bytes([0x38, 0x01, 20])
    assert a("lo 0b1111\nhi 0xf") == bytes([0x1F, 0x2F])

@pytest.mark.parametrize("src", [
    "foo r1", "add r1", "add r1, r4", "lo 16", "hi -1", "li r1, 3", "li r0, 256", "out",
    ".byte 256", ".byte", "add r1,", "nop r1", "shr r1, 33", "mov r1, w",
    "nop\n" * 33,
])
def test_errors(src):
    with pytest.raises(crac_asm.AsmError):
        crac_asm.assemble(src)

def test_csr_words_match_uart_loader():
    for prog in shader.SHADERS.values():
        assert crac_asm.csr_words(prog) == [(op[1], op[2]) for op in crac_uart.shader_ops(prog)]
    words = crac_asm.csr_words(b"\x01\x02\x03\x04\x05")
    assert words[0] == (CSR["SHADER_PROG0"], 0x04030201) and words[1] == (CSR["SHADER_PROG0"] + 4, 5)
    assert words[-1] == (CSR["SHADER_LEN"], 5)

# ---------------------------------------------------------------- assembled binaries on the golden model
def run1(src, **ins):
    return crac_asm.run_pixel(crac_asm.assemble(src), **ins)

@pytest.mark.parametrize("src,ins,want", [
    ("li r0, 0x5A\nout r0", {}, 0xA),
    ("hi 7\nshr4 r0\nout r0", {}, 7),
    ("z8 r2\nshr4 r2\nout r2", dict(z8=0xC3), 0xC),
    ("x r1\nout r1", dict(x=0x1F7), 7),                       # x[7:0]
    ("y r1\nshr4 r1\nout r1", dict(y=0xA5), 0xA),
    ("u r3\nshr4 r3\nout r3", dict(u=0x9F), 9),
    ("v r3\nout r3", dict(v=0x9E), 0xE),
    ("frame r1\nout r1", dict(frame=0x33), 3),
    ("tri r1\nshr4 r1\nout r1", dict(tri_id=0x6A), 6),
    ("tex r2\nout r2", dict(texel=11), 11),
    ("shade r1\nout r1", dict(shade=13), 13),
    ("", dict(shade=9), 9),                                   # empty program keeps shade
    ("li r0, 3\nmov r1, r0\nadd r1, r0\nout r1", {}, 6),
    ("li r0, 3\nmov r1, r0\nsub r1, r0\nsub r1, r0\nout r1", {}, 0xD),   # 0 - 3 = 0xFD
    ("li r0, 0x0C\nmov r1, r0\nli r0, 0x0A\nand r1, r0\nout r1", {}, 8),
    ("li r0, 0x0C\nmov r1, r0\nli r0, 0x0A\nor r1, r0\nout r1", {}, 0xE),
    ("li r0, 0x0C\nmov r1, r0\nli r0, 0x0A\nxor r1, r0\nout r1", {}, 6),
    ("li r0, 0x05\nnot r1, r0\nout r1", {}, 0xA),
    ("li r0, 0x81\nshl r0\nout r0", {}, 2),
    ("li r0, 0x81\nshr r0, 1\nout r0", {}, 0),
    ("li r0, 0x18\nshr r0, 3\nout r0", {}, 3),
    ("li r0, 0x55\nclr r0\nout r0", {}, 0),
    # mask: sel keeps rA when mask, else takes rB
    ("li r0, 5\nmov r1, r0\nli r0, 9\nmov r2, r0\nli r0, 5\nmeq r1\nsel r1, r2\nout r1", {}, 5),
    ("li r0, 5\nmov r1, r0\nli r0, 9\nmov r2, r0\nli r0, 6\nmeq r1\nsel r1, r2\nout r1", {}, 9),
    ("li r0, 5\nmov r1, r0\nli r0, 9\nmov r2, r0\nli r0, 6\nmne r1\nsel r1, r2\nout r1", {}, 5),
    ("li r0, 5\nmov r1, r0\nli r0, 9\nmov r2, r0\nli r0, 5\nmge r1\nsel r1, r2\nout r1", {}, 5),
    ("li r0, 5\nmov r1, r0\nli r0, 9\nmov r2, r0\nli r0, 6\nmge r1\nsel r1, r2\nout r1", {}, 9),
    ("li r0, 5\nmov r1, r0\nli r0, 9\nmov r2, r0\nli r0, 6\nmlt r1\nsel r1, r2\nout r1", {}, 5),
    ("li r0, 7\nmov r1, r0\nli r0, 2\nmov r2, r0\nsel r1, r2\nout r1", {}, 2),   # mask starts 0
])
def test_model_runs_assembled(src, ins, want):
    assert run1(src, **ins) == want

def test_noncanonical_nops_are_nops_in_model():
    rng = random.Random(3)
    body = "x r1\ny r2\nadd r1, r2\nli r0, 0x47\nmlt r1\nsel r1, r0\nout r1\n"
    for nop in sorted(NOPS):
        for _ in range(4):
            ins = dict(shade=rng.randrange(16), x=rng.randrange(256), y=rng.randrange(256))
            plain = run1(body, **ins)
            with_nop = run1(f".byte 0x{nop:02X}\n" + body.replace("mlt r1\n", f"mlt r1\n.byte 0x{nop:02X}\n"), **ins)
            assert plain == with_nop, hex(nop)

def test_assembled_sources_match_model_on_random_pixels():
    rng = np.random.default_rng(1)
    n = 512
    ins = dict(shade=rng.integers(0, 16, n), x=rng.integers(0, 320, n), y=rng.integers(0, 240, n),
               z8=rng.integers(0, 256, n), u=rng.integers(0, 256, n), v=rng.integers(0, 256, n),
               texel=rng.integers(0, 16, n))
    for name, ref in shader.SHADERS.items():
        prog = crac_asm.assemble((SHADER_DIR / f"{name}.s").read_text())
        for frame in (0, 77):
            a = shader.run(prog, len(prog), ins["shade"], ins["x"], ins["y"], ins["z8"], 5, frame,
                           ins["u"], ins["v"], ins["texel"])
            b = shader.run(ref, len(ref), ins["shade"], ins["x"], ins["y"], ins["z8"], 5, frame,
                           ins["u"], ins["v"], ins["texel"])
            assert np.array_equal(a, b), name

# ---------------------------------------------------------------- command line
def test_cli_formats(tmp_path, capsys):
    src = tmp_path / "p.s"
    src.write_text((SHADER_DIR / "fog.s").read_text())
    for fmt in ("bin", "hex", "memh", "py", "csr"):
        out = tmp_path / f"p.{fmt}"
        assert crac_asm.main([str(src), "-f", fmt, "-o", str(out)]) == 0
        data = out.read_bytes()
        if fmt == "bin":
            assert data == shader.FOG
        elif fmt == "hex":
            assert bytes.fromhex(data.decode().strip()) == shader.FOG
        elif fmt == "memh":
            lines = data.decode().split()
            assert len(lines) == 32 and bytes(int(x, 16) for x in lines) == shader.FOG.ljust(32, b"\0")
        elif fmt == "py":
            assert eval(data.decode()) == shader.FOG
        else:
            got = [tuple(int(t, 16) for t in l.split()) for l in data.decode().splitlines()]
            assert got == crac_asm.csr_words(shader.FOG)
    assert crac_asm.main([str(src), "--run", "shade=0xB,z8=0x20"]) == 0
    assert capsys.readouterr().out.strip() == str(int(shader.run(shader.FOG, 9, 11, 0, 0, 0x20, 0, 0)))
    bad = tmp_path / "bad.s"
    bad.write_text("nop\nfoo r1\n")
    assert crac_asm.main([str(bad)]) == 1
    assert "line 2" in capsys.readouterr().err
    assert crac_asm.main([str(src), "--run", "q=1"]) == 1
