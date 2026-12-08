"""tools/crac_disasm.py: assemble(disassemble(p)) == p for every byte and random programs, and the CLI."""
import io, random, sys
import pytest
from common.run import REPO
sys.path.insert(0, str(REPO / "tools"))
import crac_asm, crac_disasm                               # noqa: E402
from cracmodel import shader                               # noqa: E402

def test_every_byte_roundtrips():
    for b in range(256):
        assert crac_asm.assemble(crac_disasm.disassemble(bytes([b]))) == bytes([b]), hex(b)

def test_random_programs_roundtrip():
    rng = random.Random(12)
    for _ in range(600):
        p = bytes(rng.randrange(256) for _ in range(rng.randrange(33)))
        for addr in (False, True):
            assert crac_asm.assemble(crac_disasm.disassemble(p, addresses=addr)) == p

@pytest.mark.parametrize("name", sorted(shader.SHADERS))
def test_builtin_programs(name):
    prog = shader.SHADERS[name]
    text = crac_disasm.disassemble(prog)
    assert crac_asm.assemble(text) == prog
    src = (REPO / "tools" / "shaders" / f"{name}.s").read_text()
    assert crac_disasm.disassemble(crac_asm.assemble(src)) == text
    assert crac_disasm.disassemble(crac_asm.assemble(text)) == text

def test_decode():
    d = crac_disasm.decode
    assert d(0x69) == ("add", ("r1", "r2"))
    assert d(0x1A) == ("lo", (10,)) and d(0x2F) == ("hi", (15,))
    assert d(0x00) == ("nop", ())
    assert d(0x05) == (".byte", (5,)) and d(0x3A) == (".byte", (0x3A,))
    assert d(0x31) == ("z8", ("r1",)) and d(0x36) == ("shr4", ("r2",))
    assert d(0xC2) == ("out", ("r2",)) and d(0xFF) == ("mlt", ("r3",))
    assert crac_disasm.line(0x05) == ".byte 0x05" and crac_disasm.line(0x00) == "nop"

def test_cli(tmp_path, capsys, monkeypatch):
    fog = shader.FOG
    want = crac_disasm.disassemble(fog)
    (tmp_path / "p.bin").write_bytes(fog)
    (tmp_path / "p.hex").write_text(" ".join(f"{b:02x}" for b in fog) + "\n")
    (tmp_path / "p.memh").write_bytes(crac_asm.format_prog(fog, "memh"))
    def run(*args):
        assert crac_disasm.main([str(a) for a in args]) == 0
        return capsys.readouterr().out
    assert run(tmp_path / "p.bin") == want
    assert run(tmp_path / "p.hex", "-f", "hex") == want
    assert run(tmp_path / "p.memh", "-f", "memh", "--len", len(fog)) == want
    padded = run(tmp_path / "p.memh", "-f", "memh")
    assert crac_asm.assemble(padded) == fog.ljust(32, b"\0")
    assert run("--shader", "fog") == want
    out = run("--shader", "wave", "--addresses")
    assert "; 00: 0x" in out and crac_asm.assemble(out) == shader.WAVE
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(fog.hex().encode())))
    assert run("-", "-f", "hex") == want
    assert crac_disasm.main(["--shader", "nope"]) == 1
    (tmp_path / "bad.hex").write_text("zz")
    assert crac_disasm.main([str(tmp_path / "bad.hex"), "-f", "hex"]) == 1
