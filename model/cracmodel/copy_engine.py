"""Bit-exact golden model for rtl/feeder/copy_engine.sv (COPY and FILL DMA)."""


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
