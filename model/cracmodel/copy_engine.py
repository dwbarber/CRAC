"""Bit-exact golden model for rtl/feeder/copy_engine.sv (COPY, FILL, and FLASH_COPY DMA)."""


def copy_bytes(mem: bytearray, src: int, dst: int, length: int, chunk: int = 32) -> None:
    """Copy `length` bytes from `src` to `dst` in `chunk`-byte bursts (matching RTL order)."""
    rem = length
    s, d = src, dst
    while rem > 0:
        n = min(rem, chunk)
        buf = bytes(mem[s : s + n])
        mem[d : d + n] = buf
        s += n
        d += n
        rem -= n


def fill_bytes(mem: bytearray, pattern32: int, dst: int, length: int) -> None:
    """Fill `length` bytes at `dst` with repeating little-endian 32-bit `pattern32`."""
    pat = [(pattern32 >> (8 * i)) & 0xFF for i in range(4)]
    for i in range(length):
        mem[dst + i] = pat[i & 3]


def flash_copy_bytes(
    flash: bytes | bytearray,
    psram: bytearray,
    flash_src: int,
    dst: int,
    length: int,
    flash_quad: bool = True,
) -> None:
    """Copy `length` bytes from 24-bit QSPI flash offset `flash_src` into `psram[dst:]`.

    Matches rtl/feeder/copy_engine.sv burst chunking (16 B in quad EBh mode, 4 B in 1-bit
    0Bh mode) and 24-bit flash address wrap-around.
    """
    if length <= 0:
        return
    chunk = 16 if flash_quad else 4
    flen = len(flash)
    rem = length
    s = flash_src & 0xFFFFFF
    d = dst
    while rem > 0:
        n = min(rem, chunk)
        buf = bytes(flash[(s + i) % flen] for i in range(n))
        psram[d : d + n] = buf
        s = (s + n) & 0xFFFFFF
        d += n
        rem -= n
