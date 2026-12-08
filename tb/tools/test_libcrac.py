"""tools/libcrac: transports (UART bridge emulation, SPI framing against rtl/csr/spi_csr.sv,
in-memory) and the Crac device helpers."""
import sys
from pathlib import Path
import pytest
from common.run import run, REPO
sys.path.insert(0, str(REPO / "tools"))
sys.path.insert(0, str(Path(__file__).parent))
import crac_asm, crac_uart                                 # noqa: E402
import libcrac                                             # noqa: E402
from libcrac import Crac, SimTransport, SpiTransport, UartTransport, REGS   # noqa: E402
from test_crac_uart import FakeBridge                      # noqa: E402
from cracmodel import shader                               # noqa: E402

def test_regs():
    assert libcrac.addr_of("shader_len") == 0x160 and libcrac.addr_of(0x140) == 0x140
    assert REGS["RAW_RX"] == crac_uart.REGS["RAW_RX"] and REGS == crac_uart.REGS
    for bad in (0x1000, 0x141, -4):
        with pytest.raises(ValueError):
            libcrac.addr_of(bad)
    with pytest.raises(KeyError):
        libcrac.addr_of("NOPE")

def test_uart_transport_on_bridge_emulation():
    br = FakeBridge()
    gpu = Crac(UartTransport(br))
    assert gpu.rd("ID") == libcrac.CRAC_ID
    gpu.check_id()
    gpu.wr("SAMPLE_DLY", 5); assert gpu.rd(0x044) == 5
    gpu.modify("SAMPLE_DLY", 0x6, 0x2); assert gpu.rd("SAMPLE_DLY") == 3
    data = bytes(range(256)) * 5 + b"\x01\x02\x03"         # > PIPELINE words, odd tail
    gpu.write_mem(0x1000000, data)
    assert br.regs[REGS["PORT3_CTRL"]] == 1
    assert gpu.read_mem(0x1000000, len(data)) == data

def test_run_executes_crac_uart_generators():
    gpu = Crac(SimTransport())
    gpu.run(crac_uart.shader_ops(shader.WAVE))
    assert [(a, v) for op, a, v in gpu.t.log] == crac_asm.csr_words(shader.WAVE)
    # raw-op generator reads RAW_CTRL until not busy and returns RAW_RX bytes
    busy = iter([2, 2, 0])
    gpu.t.on_rd[REGS["RAW_CTRL"]] = lambda: next(busy)
    gpu.t.regs[REGS["RAW_RX"]] = 0x00401FEF
    assert gpu.run(crac_uart.raw_ops(0x9F, nread=3)) == bytes([0xEF, 0x1F, 0x40])

def test_load_shader_forms(tmp_path):
    for prog in (shader.FOG, (REPO / "tools/shaders/fog.s").read_text(), str(REPO / "tools/shaders/fog.s"),
                 REPO / "tools/shaders/fog.s"):
        gpu = Crac(SimTransport())
        assert gpu.load_shader(prog) == shader.FOG
        assert gpu.t.regs[REGS["SHADER_LEN"]] == len(shader.FOG)
        assert gpu.t.regs[REGS["SHADER_PROG0"]] == int.from_bytes(shader.FOG[:4], "little")

def test_check_id_mismatch():
    with pytest.raises(IOError):
        Crac(SimTransport()).check_id()

# ---------------------------------------------------------------- SPI framing
class FakeSpiSlave:
    """Byte-level stand-in for spi_csr.sv: `pending` zero bytes before the marker."""
    def __init__(self, pending=3):
        self.regs, self.pending = {}, pending
    def xfer(self, out, nin):
        we, addr = out[0] >> 7, ((out[0] & 0xF) << 8) | out[1]
        if we:
            assert nin == 0 and len(out) == 6
            self.regs[addr] = int.from_bytes(out[2:6], "big")
            return b""
        resp = b"\0" * self.pending + bytes([libcrac.SPI_MARKER]) + self.regs.get(addr, 0).to_bytes(4, "big")
        return (resp + b"\0" * nin)[:nin]

def test_spi_frames():
    assert libcrac.spi_write_frame(0x210, 0x00A55A01) == bytes([0x82, 0x10, 0x00, 0xA5, 0x5A, 0x01])
    assert libcrac.spi_read_header(0xFFC) == bytes([0x0F, 0xFC])
    assert libcrac.spi_parse_read(bytes([0, 0, 0xA5, 1, 2, 3, 4])) == 0x01020304
    assert libcrac.spi_parse_read(bytes([0xA5, 0xA5, 0, 0, 0])) == 0xA5000000      # data may hold 0xA5
    for bad in (bytes(8), bytes([0, 0xA5, 1, 2]), bytes([0, 0x12, 0xA5, 0, 0, 0, 0])):
        with pytest.raises(IOError):
            libcrac.spi_parse_read(bad)

@pytest.mark.parametrize("pending", [0, 5, 16])
def test_spi_transport(pending):
    sl = FakeSpiSlave(pending)
    gpu = Crac(SpiTransport(sl.xfer))
    gpu.wr("POSE", 0xDEADBEEF)
    assert sl.regs[0x210] == 0xDEADBEEF and gpu.rd("POSE") == 0xDEADBEEF
    gpu.load_shader(shader.Z_BANDS)
    assert sl.regs[0x160] == len(shader.Z_BANDS)

def test_spi_transport_against_rtl():
    """libcrac frames bit-banged into rtl/csr/spi_csr.sv with a CSR responder of random latency."""
    run("libcrac_spi", [REPO / "rtl/pkg/crac_mem_pkg.sv", REPO / "rtl/pkg/crac_pkg.sv", REPO / "rtl/common/sync2.sv",
                        REPO / "rtl/csr/spi_csr.sv"], "spi_csr", "cocotb_libcrac_spi", test_dir=Path(__file__).parent)
