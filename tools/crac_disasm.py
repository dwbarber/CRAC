#!/usr/bin/env python3
"""crac_disasm.py: disassembler for the shader_core pixel-shader ISA (inverse of tools/crac_asm.py).

Output uses the assembler's canonical syntax, so assemble(disassemble(p)) == p for any bytes.
Bytes the hardware executes as nop but that are not the canonical 0x00 (0x01..0x0F, 0x38..0x3F)
come out as '.byte 0xNN'.

  crac_disasm.py prog.bin                    raw bytes
  crac_disasm.py prog.hex -f hex             hex string (whitespace allowed)
  crac_disasm.py prog.memh -f memh --len 9   one byte per line ($readmemh); --len drops the padding
  crac_disasm.py --shader fog --addresses    built-in program from cracmodel.shader
  crac_disasm.py - -f hex                    read stdin
"""
import argparse, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from crac_asm import OPS                           # noqa: E402

def _table():
    t = {}
    for m, (base, kind) in OPS.items():
        if kind == "":
            t[base] = (m, ())
        elif kind == "imm4":
            t.update({base | i: (m, (i,)) for i in range(16)})
        elif kind == "a":
            t.update({base | a: (m, (f"r{a}",)) for a in range(4)})
        else:
            t.update({base | (b << 2) | a: (m, (f"r{a}", f"r{b}")) for a in range(4) for b in range(4)})
    return t

DECODE = _table()

def decode(byte: int):
    """byte -> (mnemonic, operands). Non-canonical nops -> ('.byte', (byte,))."""
    return DECODE.get(byte & 0xFF, (".byte", (byte & 0xFF,)))

def line(byte: int) -> str:
    m, ops = decode(byte)
    if m == ".byte":
        return f".byte 0x{byte:02X}"
    return f"{m:<5} {', '.join(str(o) for o in ops)}".rstrip()

def disassemble(prog: bytes, addresses=False) -> str:
    out = []
    for pc, b in enumerate(prog):
        s = line(b)
        out.append(f"        {s:<16}; {pc:02d}: 0x{b:02X}" if addresses else s)
    return "\n".join(out) + ("\n" if out else "")

def _read(src, fmt):
    raw = sys.stdin.buffer.read() if src == "-" else Path(src).read_bytes()
    if fmt == "bin":
        return raw
    text = raw.decode()
    if fmt == "hex":
        return bytes.fromhex("".join(text.split()))
    return bytes(int(t, 16) for t in text.split() if not t.startswith("//"))   # memh

def main(argv=None):
    ap = argparse.ArgumentParser(description="shader_core disassembler")
    ap.add_argument("input", nargs="?", help="program file ('-' = stdin)")
    ap.add_argument("-f", "--format", choices=["bin", "hex", "memh"], default="bin")
    ap.add_argument("--len", type=int, help="only the first N bytes (e.g. SHADER_LEN)")
    ap.add_argument("--shader", help="built-in program name from cracmodel.shader.SHADERS")
    ap.add_argument("--addresses", action="store_true", help="add '; pc: byte' comments")
    a = ap.parse_args(argv)
    if a.shader:
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "model"))
        from cracmodel import shader
        if a.shader not in shader.SHADERS:
            print(f"unknown shader '{a.shader}' ({', '.join(shader.SHADERS)})", file=sys.stderr)
            return 1
        prog = shader.SHADERS[a.shader]
    elif a.input:
        try:
            prog = _read(a.input, a.format)
        except ValueError as e:
            print(f"{a.input}: {e}", file=sys.stderr)
            return 1
    else:
        ap.error("need INPUT or --shader")
    if a.len is not None:
        prog = prog[:a.len]
    sys.stdout.write(disassemble(prog, a.addresses))
    return 0

if __name__ == "__main__":
    sys.exit(main())
