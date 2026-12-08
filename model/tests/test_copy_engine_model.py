"""Unit tests for model/cracmodel/copy_engine.py."""
from cracmodel import copy_engine as ce


def test_copy_and_fill_model():
    mem = bytearray(512)
    for i in range(137):
        mem[16 + i] = (i * 37 + 11) & 0xFF
    ce.copy_bytes(mem, 16, 200, 137)
    assert mem[200 : 200 + 137] == mem[16 : 16 + 137]

    ce.fill_bytes(mem, 0xDEADBEEF, 350, 75)
    want = bytes([0xEF, 0xBE, 0xAD, 0xDE][i & 3] for i in range(75))
    assert bytes(mem[350 : 350 + 75]) == want


def test_flash_copy_model():
    flash = bytes((i * 53 + 7) & 0xFF for i in range(4096))
    psram = bytearray(1024)

    # Zero-length no-op
    ce.flash_copy_bytes(flash, psram, 0x100, 0x10, 0, flash_quad=True)
    assert psram == bytearray(1024)

    # Aligned single-burst (16 B) and unaligned partial (13 B) in quad mode
    ce.flash_copy_bytes(flash, psram, 0x100, 0x20, 16, flash_quad=True)
    assert bytes(psram[0x20:0x30]) == flash[0x100:0x110]

    ce.flash_copy_bytes(flash, psram, 0x113, 0x45, 13, flash_quad=True)
    assert bytes(psram[0x45 : 0x45 + 13]) == flash[0x113 : 0x113 + 13]

    # Multi-burst unaligned in 1-bit mode (4 B chunks)
    ce.flash_copy_bytes(flash, psram, 0x205, 0x100, 137, flash_quad=False)
    assert bytes(psram[0x100 : 0x100 + 137]) == flash[0x205 : 0x205 + 137]

    # Wrap around flash image end
    ce.flash_copy_bytes(flash, psram, 4090, 0x200, 12, flash_quad=True)
    assert bytes(psram[0x200 : 0x200 + 12]) == flash[4090:4096] + flash[0:6]
