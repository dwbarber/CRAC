"""CSR transports. Each provides wr(addr, value) and rd(addr) -> int on 12-bit byte addresses and
32-bit values; wr_many(addr, values) writes the same address repeatedly (PORT3_WDATA streaming)
and may be pipelined."""
import struct, time

class Transport:
    def wr(self, addr: int, value: int):
        raise NotImplementedError
    def rd(self, addr: int) -> int:
        raise NotImplementedError
    def wr_many(self, addr: int, values):
        for v in values:
            self.wr(addr, v)
    def close(self):
        pass

# ---------------------------------------------------------------- UART (fpga/uart/uart_csr_bridge.sv)
class UartTransport(Transport):
    """'W' a0 a1 d0..d3 -> 'K' ; 'R' a0 a1 -> d0..d3 (little-endian), 1 Mbaud 8N1.
    port: device path, or an already open serial-like object (write/read/reset_input_buffer)."""
    PIPELINE = 256                                              # writes in flight before collecting acks

    def __init__(self, port, baud=1_000_000):
        if isinstance(port, str):
            import serial
            port = serial.Serial(port, baud, timeout=1)
            port.write(b"\0" * 8); time.sleep(0.05)
        self.s = port
        self.s.reset_input_buffer()

    def wr(self, addr, value):
        self.s.write(b"W" + struct.pack("<HI", addr, value & 0xFFFFFFFF))
        if self.s.read(1) != b"K":
            raise IOError(f"UART: no ack for write 0x{addr:03X}")

    def rd(self, addr):
        self.s.write(b"R" + struct.pack("<H", addr))
        d = self.s.read(4)
        if len(d) != 4:
            raise IOError(f"UART: read timeout 0x{addr:03X}")
        return struct.unpack("<I", d)[0]

    def wr_many(self, addr, values):
        frames = [b"W" + struct.pack("<HI", addr, v & 0xFFFFFFFF) for v in values]
        for i in range(0, len(frames), self.PIPELINE):
            chunk = frames[i:i + self.PIPELINE]
            self.s.write(b"".join(chunk))
            if self.s.read(len(chunk)) != b"K" * len(chunk):
                raise IOError(f"UART: write acks 0x{addr:03X}")

    def close(self):
        if hasattr(self.s, "close"):
            self.s.close()

# ---------------------------------------------------------------- SPI (rtl/csr/spi_csr.sv, mode 0, MSB first)
# One CS-low frame per access. Header byte 0 = {we, 3'b0, addr[11:8]}, byte 1 = addr[7:0].
# Write: 4 data bytes MSB first. Read: the slave returns 0x00 bytes while the CSR access is
# pending, then the 0xA5 marker and 4 data bytes MSB first (byte-aligned).
SPI_MARKER = 0xA5
SPI_READ_WAIT = 16                                              # dummy bytes allowed for the pending access

def spi_write_frame(addr: int, value: int) -> bytes:
    return bytes([0x80 | (addr >> 8) & 0xF, addr & 0xFF]) + (value & 0xFFFFFFFF).to_bytes(4, "big")

def spi_read_header(addr: int) -> bytes:
    return bytes([(addr >> 8) & 0xF, addr & 0xFF])

def spi_parse_read(resp: bytes) -> int:
    """resp = MISO bytes clocked after the 2 header bytes."""
    for k, b in enumerate(resp):
        if b == SPI_MARKER:
            if len(resp) < k + 5:
                break
            return int.from_bytes(resp[k + 1:k + 5], "big")
        if b != 0:
            raise IOError(f"SPI: unexpected byte 0x{b:02X} before the read marker")
    raise IOError("SPI: read marker not seen (increase wait)")

class SpiTransport(Transport):
    """xfer(out: bytes, nin: int) -> bytes: one CS-low frame that sends `out`, then clocks `nin`
    zero bytes and returns the nin bytes read during them (any USB-SPI adapter, or a simulator)."""
    def __init__(self, xfer, wait=SPI_READ_WAIT):
        self.xfer, self.wait = xfer, wait

    def wr(self, addr, value):
        self.xfer(spi_write_frame(addr, value), 0)

    def rd(self, addr):
        return spi_parse_read(bytes(self.xfer(spi_read_header(addr), self.wait + 5)))

# ---------------------------------------------------------------- in-memory register file
class SimTransport(Transport):
    """Plain register file with optional per-address hooks: on_wr[addr](value) and
    on_rd[addr]() -> value override the store. Logs every access in .log as (op, addr, value)."""
    def __init__(self, regs=None):
        self.regs = dict(regs or {})
        self.on_wr, self.on_rd, self.log = {}, {}, []

    def wr(self, addr, value):
        value &= 0xFFFFFFFF
        self.log.append(("wr", addr, value))
        if addr in self.on_wr:
            self.on_wr[addr](value)
        else:
            self.regs[addr] = value

    def rd(self, addr):
        v = self.on_rd[addr]() if addr in self.on_rd else self.regs.get(addr, 0)
        self.log.append(("rd", addr, v))
        return v
