#!/usr/bin/env python3
"""crac_asm.py: assembler for the shader_core pixel-shader ISA (rtl/raster/shader_core.sv,
golden model model/cracmodel/shader.py). One byte per instruction, up to 32 bytes per program.

Syntax (one instruction per line; ';' or '#' starts a comment; case-insensitive):

  nop                      00000000
  lo   IMM4                0001iiii   r0[3:0] = imm
  hi   IMM4                0010iiii   r0[7:4] = imm
  z8   rA                  001100aa   rA = z8
  shr4 rA                  001101aa   rA = rA >> 4
  sel  rA, rB              0100bbaa   rA = mask ? rA : rB
  mov  rA, rB              0101bbaa   rA = rB
  add  rA, rB              0110bbaa   rA += rB
  and  rA, rB              0111bbaa   rA &= rB
  or   rA, rB              1000bbaa   rA |= rB
  not  rA, rB              1001bbaa   rA = ~rB
  xor  rA, rB              1010bbaa   rA ^= rB
  sub  rA, rB              1011bbaa   rA -= rB
  out  rA                  110000aa   color = rA[3:0]
  tex  rA                  110001aa   rA[3:0] = texel
  frame rA                 110010aa   rA = frame
  tri  rA                  110011aa   rA = tri_id
  shade rA                 110100aa   rA[3:0] = shade
  x    rA                  110101aa   rA = x[7:0]
  y    rA                  110110aa   rA = y[7:0]
  u    rA                  110111aa   rA = u
  v    rA                  111000aa   rA = v
  shl  rA                  111001aa   rA <<= 1
  shr  rA                  111010aa   rA >>= 1
  clr  rA                  111011aa   rA = 0
  meq  rA                  111100aa   mask = rA == r0
  mne  rA                  111101aa   mask = rA != r0
  mge  rA                  111110aa   mask = rA >= r0
  mlt  rA                  111111aa   mask = rA <  r0

Pseudo-instructions and directives:
  li   r0, IMM8            lo IMM8[3:0] ; hi IMM8[7:4]     (r0 only; the ISA has no other immediates)
  mov  rA, SRC             SRC in z8 frame tri shade x y u v texel -> the matching load above
  shr  rA, N / shl rA, N   N copies of shr / shl
  .byte B[, B...]          raw bytes (the disassembler uses this for non-canonical nops)

Numbers: decimal, 0x hex, 0b binary. Underscores are allowed.

  crac_asm.py prog.s                    hex bytes on stdout
  crac_asm.py prog.s -f bin -o prog.bin raw bytes (boot image / image.build(shader=...))
  crac_asm.py prog.s -f csr             SHADER_PROG0..7 words + SHADER_LEN
  crac_asm.py prog.s -f memh            one byte per line ($readmemh)
  crac_asm.py prog.s -f py              Python bytes literal
  crac_asm.py prog.s --run shade=5,x=10,z8=0x80   run one pixel on the golden model, print color
"""
import argparse, re, sys

MAX_LEN = 32
SHADER_PROG0, SHADER_LEN = 0x140, 0x160           # cracmodel.csr

# mnemonic -> (opcode base, operand kind). Kinds: "" none, "imm4", "a" (rA), "ab" (rA, rB).
OPS = {
    "nop":  (0x00, ""),
    "lo":   (0x10, "imm4"), "hi": (0x20, "imm4"),
    "z8":   (0x30, "a"),    "shr4": (0x34, "a"),
    "sel":  (0x40, "ab"), "mov": (0x50, "ab"), "add": (0x60, "ab"), "and": (0x70, "ab"),
    "or":   (0x80, "ab"), "not": (0x90, "ab"), "xor": (0xA0, "ab"), "sub": (0xB0, "ab"),
}
for _i, _m in enumerate(["out", "tex", "frame", "tri", "shade", "x", "y", "u", "v",
                         "shl", "shr", "clr", "meq", "mne", "mge", "mlt"]):
    OPS[_m] = (0xC0 | (_i << 2), "a")

# 'mov rA, SRC' aliases for the special-source loads
SOURCES = {"z8": "z8", "frame": "frame", "tri": "tri", "tri_id": "tri", "shade": "shade",
           "x": "x", "y": "y", "u": "u", "v": "v", "texel": "tex", "tex": "tex"}

class AsmError(ValueError):
    pass

def _num(tok, line):
    try:
        return int(tok.replace("_", ""), 0)
    except ValueError:
        raise AsmError(f"line {line}: bad number '{tok}'") from None

def _reg(tok, line):
    m = re.fullmatch(r"r([0-3])", tok)
    if not m:
        raise AsmError(f"line {line}: expected r0..r3, got '{tok}'")
    return int(m.group(1))

def _encode(mn, args, line):
    if mn not in OPS:
        raise AsmError(f"line {line}: unknown mnemonic '{mn}'")
    base, kind = OPS[mn]
    want = {"": 0, "imm4": 1, "a": 1, "ab": 2}[kind]
    if len(args) != want:
        raise AsmError(f"line {line}: '{mn}' takes {want} operand(s), got {len(args)}")
    if kind == "imm4":
        imm = _num(args[0], line)
        if not 0 <= imm <= 15:
            raise AsmError(f"line {line}: immediate {imm} out of range 0..15")
        return base | imm
    if kind == "a":
        return base | _reg(args[0], line)
    if kind == "ab":
        return base | (_reg(args[1], line) << 2) | _reg(args[0], line)
    return base

def assemble_line(text, line=0):
    """Assemble one source line (comments allowed). Returns bytes (possibly empty)."""
    text = re.split(r"[;#]", text, maxsplit=1)[0].strip().lower()
    if not text:
        return b""
    mn, _, rest = text.partition(" ")
    args = [a.strip() for a in rest.split(",")] if rest.strip() else []
    if any(not a for a in args):
        raise AsmError(f"line {line}: empty operand")
    if mn == ".byte":
        vals = [_num(a, line) for a in args]
        if not args or any(not 0 <= b <= 255 for b in vals):
            raise AsmError(f"line {line}: .byte needs values 0..255")
        return bytes(vals)
    if mn == "li":
        if len(args) != 2 or _reg(args[0], line) != 0:
            raise AsmError(f"line {line}: li only loads r0 (li r0, IMM8)")
        imm = _num(args[1], line)
        if not 0 <= imm <= 255:
            raise AsmError(f"line {line}: immediate {imm} out of range 0..255")
        return bytes([OPS["lo"][0] | (imm & 15), OPS["hi"][0] | (imm >> 4)])
    if mn == "mov" and len(args) == 2 and args[1] in SOURCES:
        return bytes([_encode(SOURCES[args[1]], args[:1], line)])
    if mn in ("shl", "shr") and len(args) == 2:
        n = _num(args[1], line)
        if not 0 <= n <= MAX_LEN:
            raise AsmError(f"line {line}: shift count {n} out of range")
        return bytes([_encode(mn, args[:1], line)]) * n
    return bytes([_encode(mn, args, line)])

def assemble(src: str, max_len=MAX_LEN) -> bytes:
    """Assemble a whole program. Raises AsmError on any error or if it exceeds max_len bytes."""
    out = bytearray()
    for i, text in enumerate(src.splitlines(), 1):
        out += assemble_line(text, i)
    if max_len is not None and len(out) > max_len:
        raise AsmError(f"program is {len(out)} bytes; shader_core holds {max_len}")
    return bytes(out)

def csr_words(prog: bytes):
    """(addr, value) CSR writes that load prog: SHADER_PROG0..7 (little-endian), then SHADER_LEN.
    Same order and values as tools/crac_uart.py shader_ops()."""
    if len(prog) > MAX_LEN:
        raise AsmError(f"program is {len(prog)} bytes; shader_core holds {MAX_LEN}")
    p = prog.ljust(MAX_LEN, b"\0")
    return [(SHADER_PROG0 + 4 * i, int.from_bytes(p[4 * i:4 * i + 4], "little")) for i in range(8)] + \
           [(SHADER_LEN, len(prog))]

def prog_word(prog: bytes) -> int:
    """The 256-bit shader_core 'prog' port value (byte k = instruction k)."""
    return int.from_bytes(prog.ljust(MAX_LEN, b"\0"), "little")

PIXEL_INPUTS = ("shade", "x", "y", "z8", "tri_id", "frame", "u", "v", "texel")

def parse_inputs(text):
    """'shade=5,x=0x10' -> {'shade': 5, 'x': 16}"""
    out = {}
    for item in filter(None, (t.strip() for t in text.split(","))):
        k, eq, v = item.partition("=")
        k = k.strip().lower()
        if not eq or k not in PIXEL_INPUTS:
            raise ValueError(f"bad input '{item}' (keys: {', '.join(PIXEL_INPUTS)})")
        out[k] = int(v.strip().replace("_", ""), 0)
    return out

def run_pixel(prog: bytes, **ins) -> int:
    """Run prog for one pixel on the golden model (model/cracmodel/shader.py) -> color index."""
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "model"))
    from cracmodel import shader
    v = {k: ins.get(k, 0) for k in PIXEL_INPUTS}
    return int(shader.run(prog, len(prog), v["shade"], v["x"], v["y"], v["z8"], v["tri_id"], v["frame"],
                          v["u"], v["v"], v["texel"]))

def format_prog(prog: bytes, fmt: str):
    if fmt == "bin":
        return prog
    if fmt == "hex":
        return (prog.hex() + "\n").encode()
    if fmt == "memh":
        return "".join(f"{b:02x}\n" for b in prog.ljust(MAX_LEN, b"\0")).encode()
    if fmt == "py":
        return (f"bytes([{', '.join(f'0x{b:02X}' for b in prog)}])\n").encode()
    if fmt == "csr":
        return "".join(f"0x{a:03X} 0x{v:08X}\n" for a, v in csr_words(prog)).encode()
    raise ValueError(fmt)

def main(argv=None):
    ap = argparse.ArgumentParser(description="shader_core assembler")
    ap.add_argument("src", help="assembly source file ('-' = stdin)")
    ap.add_argument("-f", "--format", choices=["hex", "bin", "memh", "py", "csr"], default="hex")
    ap.add_argument("-o", "--output", help="output file (default stdout)")
    ap.add_argument("--run", metavar="K=V,...", help="run one pixel on the golden model "
                    f"(inputs {', '.join(PIXEL_INPUTS)}; default 0) and print the color index")
    a = ap.parse_args(argv)
    src = sys.stdin.read() if a.src == "-" else open(a.src).read()
    try:
        prog = assemble(src)
    except AsmError as e:
        print(f"{a.src}: {e}", file=sys.stderr)
        return 1
    if a.run is not None:
        try:
            ins = parse_inputs(a.run)
        except ValueError as e:
            print(f"--run: {e}", file=sys.stderr)
            return 1
        print(run_pixel(prog, **ins))
        return 0
    data = format_prog(prog, a.format)
    if a.output:
        open(a.output, "wb").write(data)
    else:
        sys.stdout.buffer.write(data)
    return 0

if __name__ == "__main__":
    sys.exit(main())
