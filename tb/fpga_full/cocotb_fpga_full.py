"""UART-level bring-up test: banner text (M1.2) and the CSR bridge, as tools/crac_uart.py uses it."""
import struct
import cocotb
from cocotb.triggers import Timer, FallingEdge

BIT = 1000  # ns at 1 Mbaud

async def uart_send(dut, data: bytes):
    for byte in data:
        dut.rx.value = 0; await Timer(BIT, "ns")
        for i in range(8):
            dut.rx.value = (byte >> i) & 1; await Timer(BIT, "ns")
        dut.rx.value = 1; await Timer(BIT, "ns")

async def uart_recv(dut, n, timeout_us=2000):
    out = bytearray()
    for _ in range(n):
        t = 0
        while int(dut.tx.value) == 1:
            await Timer(100, "ns"); t += 0.1
            if t > timeout_us:
                raise TimeoutError(f"uart rx timeout after {bytes(out)!r}")
        await Timer(BIT // 2, "ns")               # middle of the start bit
        v = 0
        for i in range(8):
            await Timer(BIT, "ns"); v |= int(dut.tx.value) << i
        await Timer(BIT, "ns")                      # stop bit
        out.append(v)
    return bytes(out)

@cocotb.test(timeout_time=20, timeout_unit="ms")
async def banner_and_bridge(dut):
    dut.rx.value = 1; dut.btnC.value = 1
    await Timer(1, "us"); dut.btnC.value = 0
    banner = await uart_recv(dut, 36, timeout_us=3000)
    dut._log.info(f"banner: {banner!r}")
    assert banner == b"CRAC F=EF4018 S=0000 A=0D5D B=0D5D\r\n", banner
    async def rd(a):
        await uart_send(dut, b"R" + struct.pack("<H", a))
        return struct.unpack("<I", await uart_recv(dut, 4))[0]
    async def wr(a, v):
        await uart_send(dut, b"W" + struct.pack("<HI", a, v))
        assert await uart_recv(dut, 1) == b"K"
    assert await rd(0x000) == 0x43524143
    assert await rd(0x034) == 0x0D5D0D5D
    await wr(0x044, 5); assert await rd(0x044) == 5; await wr(0x044, 3)
    await wr(0x30C, 16); assert await rd(0x30C) == 16                 # FPGA soak window
    assert int(dut.pmod.ram_a.err_total.value) == 0 and int(dut.pmod.ram_b.err_total.value) == 0
