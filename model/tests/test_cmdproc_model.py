"""Unit tests for model/cracmodel/cmdproc.py (packet encoding, ring wraparound, fences)."""
from cracmodel import cmdproc as cp
from cracmodel.csr import CSR


def test_cmdproc_ring_wraparound_and_fence():
    rb_size = 64  # small ring to force wraparound
    mem = bytearray(256)
    base = 64
    words = (
        cp.cmd_nop()
        + cp.cmd_set_reg(CSR["CTRL"], 0x00FF0013)
        + cp.cmd_push_words([0x11111111, 0x22222222, 0x33333333])
        + cp.cmd_swap()
        + cp.cmd_wait_idle(0x01)
        + cp.cmd_fence(0xCAFEBABE)
    )
    raw = cp.encode_bytes(words)
    # Place starting at offset 48 (wraps around 64-byte ring!)
    rptr = 48
    wptr = (rptr + len(raw)) & 0xFFFF
    for i, b in enumerate(raw):
        mem[base + ((rptr + i) & (rb_size - 1))] = b

    writes, fences, new_rptr, err = cp.execute_ring(mem, base, rb_size, rptr, wptr)
    assert not err
    assert new_rptr == wptr
    assert fences == [0xCAFEBABE]
    assert writes[0] == (CSR["CTRL"], 0x00FF0013)
    assert writes[-1] == (CSR["RASTER_PUSH"], cp.END_FRAME_WORD)
