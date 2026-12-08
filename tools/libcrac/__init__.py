"""libcrac (Python host side): CSR access to a CRAC GPU over any transport.

    from libcrac import Crac, UartTransport, SpiTransport, SimTransport
    gpu = Crac(UartTransport("/dev/ttyUSB1"))      # Basys 3 UART CSR bridge (fpga/uart/uart_csr_bridge.sv)
    gpu = Crac(SpiTransport(xfer))                 # chip SPI CSR slave (rtl/csr/spi_csr.sv), xfer(out, nin) -> bytes
    gpu = Crac(SimTransport())                     # in-memory register file for tests
    gpu.wr("SHADER_LEN", 0); gpu.rd("ID"); gpu.load_shader("tools/shaders/fog.s")

Crac.run() executes the ("wr", addr, value) / ("rd", addr) generators from tools/crac_uart.py
(flash programming, raw PHY ops, shader loads), so every existing host sequence works on every
transport.
"""
from .regs import REGS, CRAC_ID, addr_of                       # noqa: F401
from .transport import (Transport, UartTransport, SpiTransport, SimTransport,   # noqa: F401
                        spi_write_frame, spi_read_header, spi_parse_read, SPI_MARKER)
from .device import Crac                                       # noqa: F401
