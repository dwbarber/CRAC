"""tools/crac_uart.py against a byte-level emulation of fpga/uart/uart_csr_bridge.sv + the CSR
map (register file, PORT3 auto-increment and write-combine memory, RAW_CTRL busy)."""
import struct, sys
from common.run import REPO
sys.path.insert(0, str(REPO / "tools"))
import crac_uart                                          # noqa: E402
from cracmodel import shader, display, frame              # noqa: E402

class FakeBridge:
    """Serial-port stand-in. Parses 'W' a0 a1 d0..d3 / 'R' a0 a1 like uart_csr_bridge.sv."""
    def __init__(self):
        self.regs = {0x000: 0x43524143, 0x030: 0xEF4018, 0x034: 0x0D5D0D5D, 0x038: 0x0200}
        self.mem, self.rx, self.tx = {}, bytearray(), bytearray()
    def write(self, b):
        self.rx += b
        while self.rx:
            c = self.rx[0]
            if c == ord("W") and len(self.rx) >= 7:
                a, d = struct.unpack("<HI", self.rx[1:7]); del self.rx[:7]; self._wr(a, d); self.tx += b"K"
            elif c == ord("R") and len(self.rx) >= 3:
                a, = struct.unpack("<H", self.rx[1:3]); del self.rx[:3]; self.tx += struct.pack("<I", self._rd(a))
            elif c not in (ord("W"), ord("R")):
                del self.rx[:1]                            # bridge ignores stray bytes
            else:
                break
    def read(self, n):
        out = bytes(self.tx[:n]); del self.tx[:n]; return out
    def reset_input_buffer(self):
        self.tx.clear()
    def _wr(self, a, d):
        if a == crac_uart.REGS["PORT3_WDATA"]:
            p = self.regs.get(crac_uart.REGS["PORT3_ADDR"], 0)
            for i in range(4): self.mem[p + i] = (d >> 8 * i) & 0xFF
            self.regs[crac_uart.REGS["PORT3_ADDR"]] = p + 4
        else:
            self.regs[a] = d
    def _rd(self, a):
        if a == crac_uart.REGS["PORT3_RDATA"]:
            p = self.regs[crac_uart.REGS["PORT3_ADDR"]]; self.regs[crac_uart.REGS["PORT3_ADDR"]] = p + 4
            return sum(self.mem.get(p + i, 0) << 8 * i for i in range(4))
        if a == crac_uart.REGS["RAW_CTRL"]:
            return 0                                       # never busy
        return self.regs.get(a, 0)

def make():
    c = crac_uart.Crac.__new__(crac_uart.Crac)
    c.s = FakeBridge()
    return c

def test_wr_rd_framing():
    c = make()
    assert c.rd("ID") == 0x43524143
    c.wr("SAMPLE_DLY", 5)
    assert c.rd("SAMPLE_DLY") == 5 and c.rd(0x044) == 5

def test_upload_framebuffer_roundtrip():
    c = make()
    fb = frame.pack_fb(display.test_fb())
    c.write_mem(0x1000000, fb)                             # pipelined 256-write batches + acks
    assert c.s.regs[crac_uart.REGS["PORT3_CTRL"]] == 1     # flushed at the end
    assert c.read_mem(0x1000000, 64) == fb[:64]
    assert bytes(c.s.mem[0x1000000 + i] for i in range(len(fb))) == fb

def test_shader_ops_and_run():
    c = make()
    c.run(crac_uart.shader_ops(shader.FOG))
    got = b"".join(c.s.regs[0x140 + 4 * i].to_bytes(4, "little") for i in range(8))
    assert got[:len(shader.FOG)] == shader.FOG and c.s.regs[0x160] == len(shader.FOG)

def test_raw_op_encoding_matches_crac_core():
    """Bit positions must match crac_core.sv's raw_op wiring."""
    core = (REPO / "rtl/crac_core.sv").read_text()
    for frag in (".raw_cs(raw_op[28:27])", ".raw_cmd(raw_op[7:0])", ".raw_addr_en(raw_op[18])",
                 ".raw_we(raw_op[22])", ".raw_dummy(raw_op[26:23])", ".raw_nbytes(raw_op[31:29])"):
        assert frag in core, frag
    ops = []
    g = crac_uart.raw_ops(0x02, addr=0x123456, tx=b"\x01\x02\x03")
    op = next(g)
    try:
        while True:
            ops.append(op); op = g.send(0 if op[0] == "rd" else None)
    except StopIteration:
        pass
    raw_op = ops[0][2]
    assert raw_op & 0xFF == 0x02 and (raw_op >> 29) == 3 and (raw_op >> 22) & 1 and (raw_op >> 18) & 1
    assert ops[1][2] == 0x123456 and ops[2][2] == 0x030201
