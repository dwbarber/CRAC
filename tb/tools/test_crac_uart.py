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
        self.mem, self.rx, self.tx, self.writes = {}, bytearray(), bytearray(), []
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
        self.writes.append((a, d))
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


def test_mip_ctrl_and_raster_opt_encoding():
    import pytest
    assert crac_uart.REGS["MIP_CTRL"] == 0x3A0
    assert crac_uart.REGS["RASTER_OPT"] == 0x164
    # Reset default: en=0, max_lod=3, lod_bias=0 -> 6'b000_11_0 = 0x06
    assert crac_uart.encode_mip_ctrl(en=False, max_lod=3, lod_bias=0) == 0x06
    # Enabled default: en=1, max_lod=3, lod_bias=0 -> 6'b000_11_1 = 0x07
    assert crac_uart.encode_mip_ctrl(en=True, max_lod=3, lod_bias=0) == 0x07
    # Signed 3-bit bias round-trip across full domain (-4..+3) and max_lod (0..3)
    for en in (False, True):
        for max_lod in range(4):
            for bias in range(-4, 4):
                w = crac_uart.encode_mip_ctrl(en=en, max_lod=max_lod, lod_bias=bias)
                assert 0 <= w <= 0x3F
                assert crac_uart.decode_mip_ctrl(w) == {"en": en, "max_lod": max_lod, "lod_bias": bias}
    # Spot-check negative bias two's complement bit layout: bias=-1 -> 3'b111 in [5:3]
    assert crac_uart.encode_mip_ctrl(en=True, max_lod=2, lod_bias=-1) == (1 | (2 << 1) | (0b111 << 3))
    assert crac_uart.encode_mip_ctrl(en=True, max_lod=0, lod_bias=-4) == (1 | (0 << 1) | (0b100 << 3))
    for bad_lod in (-1, 4):
        with pytest.raises(ValueError):
            crac_uart.encode_mip_ctrl(max_lod=bad_lod)
    for bad_bias in (-5, 4):
        with pytest.raises(ValueError):
            crac_uart.encode_mip_ctrl(lod_bias=bad_bias)
    assert crac_uart.encode_raster_opt(bayer2=True, tex_jitter=False, tex_tiled=True) == 0b101
    assert crac_uart.encode_raster_opt(bayer2=False, tex_jitter=True, tex_tiled=True) == 0b110


def test_crac_set_mip_ctrl_and_mip_ops():
    c = make()
    c.set_raster_opt(bayer2=True, tex_jitter=False, tex_tiled=True)
    assert c.s.regs[0x164] == 0b101
    c.set_mip_ctrl(en=True, max_lod=2, lod_bias=-1)
    assert c.s.regs[0x3A0] == 0x3D
    c.run(crac_uart.mip_ops(en=True, max_lod=3, lod_bias=1, tex_tiled=True, bayer2=False, tex_jitter=True))
    assert c.s.regs[0x164] == 0b110
    assert c.s.regs[0x3A0] == crac_uart.encode_mip_ctrl(True, 3, 1)


def test_crac_uart_cli_mip(monkeypatch, capsys):
    c = make()
    c.wr("RASTER_OPT", 0b011)                              # bayer2 + tex_jitter already set
    monkeypatch.setattr(crac_uart, "Crac", lambda port: c)
    crac_uart.main(["-p", "FAKE", "mip", "on", "--max-lod", "2", "--lod-bias=-1", "--tiled"])
    assert c.s.regs[0x164] == 0b111                        # preserved [1:0], set [2]
    assert c.s.regs[0x3A0] == crac_uart.encode_mip_ctrl(True, 2, -1)
    crac_uart.main(["-p", "FAKE", "mip", "off", "--linear"])
    assert c.s.regs[0x164] == 0b011                        # cleared [2], preserved [1:0]
    assert c.s.regs[0x3A0] == crac_uart.encode_mip_ctrl(False, 3, 0)
    capsys.readouterr()
    crac_uart.main(["-p", "FAKE", "mip"])
    out = capsys.readouterr().out
    assert "en=off" in out and "tex_tiled=0" in out


def test_load_model_mip_chain_csrs(tmp_path, monkeypatch, capsys):
    import load_model
    chain = bytes(i & 0xFF for i in range(0xAA00))
    chain_path = tmp_path / "chain.bin"
    chain_path.write_bytes(chain)

    CracCls = crac_uart.Crac

    def run_upload(argv):
        c = CracCls.__new__(CracCls)
        c.s = FakeBridge()
        monkeypatch.setattr(load_model.crac_uart, "Crac", lambda port: c)
        monkeypatch.setattr(load_model.time, "sleep", lambda _: None)
        rc = load_model.main(argv)
        assert rc == 0
        return c

    # 1. --mip-chain enables CSR_MIP_CTRL automatically; --tex-tiled sets RASTER_OPT[2]
    c = run_upload(["gompei", "-p", "FAKE", "--mip-chain", str(chain_path), "--mip-addr", "0x10000",
                    "--tex-tiled", "--bayer2", "--mip-max-lod", "2", "--mip-bias=-1"])
    assert c.s.regs[0x3A0] == crac_uart.encode_mip_ctrl(en=True, max_lod=2, lod_bias=-1)
    assert c.s.regs[0x164] == 0b101
    # Verify mip chain bytes landed in RAMB + 0x10000 and PORT3 flush happened BEFORE CSR_MIP_CTRL write
    base = crac_uart.RAMB + 0x10000
    assert bytes(c.s.mem[base + i] for i in range(64)) == chain[:64]
    assert bytes(c.s.mem[base + 0xAA00 - 64 + i] for i in range(64)) == chain[-64:]
    p3_flushes = [idx for idx, (a, _) in enumerate(c.s.writes) if a == crac_uart.REGS["PORT3_CTRL"]]
    mip_writes = [idx for idx, (a, _) in enumerate(c.s.writes) if a == 0x3A0]
    ropt_writes = [idx for idx, (a, _) in enumerate(c.s.writes) if a == 0x164]
    assert p3_flushes[-1] < ropt_writes[-1] < mip_writes[-1]

    # 2. --mip-chain without --tex-tiled enables CSR_MIP_CTRL with linear fetch (RASTER_OPT[2]=0)
    c2 = run_upload(["gompei", "-p", "FAKE", "--mip-chain", str(chain_path)])
    assert c2.s.regs[0x3A0] == 0x07
    assert c2.s.regs[0x164] == 0

    # 3. --mip-chain with --no-mipmap uploads blob but keeps CSR_MIP_CTRL[0]=0
    c3 = run_upload(["gompei", "-p", "FAKE", "--mip-chain", str(chain_path), "--no-mipmap"])
    assert c3.s.regs[0x3A0] == 0x06

    # 4. --mipmap without --mip-chain enables CSR_MIP_CTRL and --mip-tiled alias sets RASTER_OPT[2]
    c4 = run_upload(["gompei", "-p", "FAKE", "--mipmap", "--mip-tiled", "--mip-bias", "2"])
    assert c4.s.regs[0x3A0] == crac_uart.encode_mip_ctrl(en=True, max_lod=3, lod_bias=2)
    assert c4.s.regs[0x164] == 0b100

    # 5. Plain upload disables CSR_MIP_CTRL (reset default 0x06) and clears RASTER_OPT[2]
    c5 = run_upload(["gompei", "-p", "FAKE"])
    assert c5.s.regs[0x3A0] == 0x06
    assert c5.s.regs[0x164] == 0

    # 6. --options table includes all new flags
    capsys.readouterr()
    assert load_model.main(["--options"]) == 0
    opts = capsys.readouterr().out
    for flag in ("--tex-tiled", "--mip-tiled", "--mipmap", "--no-mipmap", "--mip-max-lod", "--mip-bias"):
        assert flag in opts
