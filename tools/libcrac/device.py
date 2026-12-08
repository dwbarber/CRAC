"""Crac: named CSR access and the common host sequences on top of a Transport."""
from pathlib import Path
from .regs import REGS, CRAC_ID, addr_of

class Crac:
    def __init__(self, transport):
        self.t = transport

    # ---- registers
    def wr(self, reg, value):
        self.t.wr(addr_of(reg), value & 0xFFFFFFFF)

    def rd(self, reg) -> int:
        return self.t.rd(addr_of(reg))

    def modify(self, reg, mask, value):
        """Read-modify-write of the bits in mask."""
        old = self.rd(reg)
        self.wr(reg, (old & ~mask) | (value & mask))

    def run(self, gen):
        """Execute a ("wr", addr, value) / ("rd", addr) generator (tools/crac_uart.py *_ops)."""
        try:
            op = next(gen)
            while True:
                op = gen.send(self.t.wr(addr_of(op[1]), op[2]) if op[0] == "wr" else self.t.rd(addr_of(op[1])))
        except StopIteration as e:
            return e.value

    def check_id(self):
        got = self.rd("ID")
        if got != CRAC_ID:
            raise IOError(f"CRAC ID mismatch: 0x{got:08X} (want 0x{CRAC_ID:08X})")
        return self.rd("VERSION")

    # ---- PSRAM through port 3 (PORT3_ADDR auto-increments; CTRL=1 flushes the write combiner)
    def write_mem(self, addr: int, data: bytes):
        data = bytes(data) + b"\0" * (-len(data) % 4)
        self.wr("PORT3_ADDR", addr)
        self.t.wr_many(REGS["PORT3_WDATA"], [int.from_bytes(data[i:i + 4], "little") for i in range(0, len(data), 4)])
        self.wr("PORT3_CTRL", 1)

    def read_mem(self, addr: int, n: int) -> bytes:
        self.wr("PORT3_ADDR", addr)
        return b"".join(self.rd("PORT3_RDATA").to_bytes(4, "little") for _ in range((n + 3) // 4))[:n]

    # ---- shader / palette
    def load_shader(self, prog):
        """prog: bytes, assembly source text, or a path to a .s file."""
        import sys
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        import crac_asm
        if isinstance(prog, Path) or (isinstance(prog, str) and prog.endswith(".s") and "\n" not in prog):
            prog = Path(prog).read_text()
        if isinstance(prog, str):
            prog = crac_asm.assemble(prog)
        for a, v in crac_asm.csr_words(bytes(prog)):
            self.t.wr(a, v)
        return bytes(prog)

    def write_palette(self, pal):
        """16 entries of 6-bit RGB222 (PALETTE0..15)."""
        for i, c in enumerate(pal[:16]):
            self.t.wr(REGS["PALETTE0"] + 4 * i, c & 0x3F)
