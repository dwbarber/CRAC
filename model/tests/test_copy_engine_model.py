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
