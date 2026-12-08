"""Golden model & packet encoder for rtl/feeder/cmd_proc.sv (ring-buffer command processor)."""
import struct
from .csr import CSR

OP_NOP        = 0x00
OP_SET_REG    = 0x01
OP_PUSH_WORDS = 0x02
OP_WAIT_VSYNC = 0x03
OP_WAIT_IDLE  = 0x04
OP_FENCE      = 0x05
OP_SWAP       = 0x06

END_FRAME_WORD = 0x2000_0001


def pkt_hdr(op: int, len_words: int = 0, sub: int = 0) -> int:
    return ((len_words & 0xFFFF) << 16) | ((sub & 0xFF) << 8) | (op & 0xFF)


def cmd_nop() -> list[int]:
    return [pkt_hdr(OP_NOP, 0)]


def cmd_set_reg(addr: int, val: int) -> list[int]:
    return [pkt_hdr(OP_SET_REG, 2), addr & 0xFFF, val & 0xFFFFFFFF]


def cmd_push_words(words: list[int]) -> list[int]:
    return [pkt_hdr(OP_PUSH_WORDS, len(words))] + [w & 0xFFFFFFFF for w in words]


def cmd_wait_vsync() -> list[int]:
    return [pkt_hdr(OP_WAIT_VSYNC, 0)]


def cmd_wait_idle(mask: int = 0x3F) -> list[int]:
    return [pkt_hdr(OP_WAIT_IDLE, 1), mask & 0xFF]


def cmd_fence(value: int) -> list[int]:
    return [pkt_hdr(OP_FENCE, 1), value & 0xFFFFFFFF]


def cmd_swap() -> list[int]:
    return [pkt_hdr(OP_SWAP, 0)]


def encode_bytes(words: list[int]) -> bytes:
    return b"".join(struct.pack("<I", w & 0xFFFFFFFF) for w in words)


def execute_ring(mem: bytearray, rb_base: int, rb_size: int, rptr: int, wptr: int):
    """Reference executor for ring buffer [rptr..wptr). Returns (csr_writes, fences, new_rptr, err)."""
    mask = rb_size - 1
    csr_writes = []
    fences = []
    err = False

    def pop_word():
        nonlocal rptr
        off = rb_base + (rptr & mask)
        w = struct.unpack_from("<I", mem, off)[0]
        rptr = (rptr + 4) & 0xFFFF
        return w

    while rptr != wptr:
        hdr = pop_word()
        op = hdr & 0xFF
        plen = (hdr >> 16) & 0xFFFF
        payload = [pop_word() for _ in range(plen)]
        if op == OP_NOP:
            pass
        elif op == OP_SET_REG and plen >= 2:
            csr_writes.append((payload[0] & 0xFFF, payload[1]))
        elif op == OP_PUSH_WORDS:
            for w in payload:
                csr_writes.append((CSR["RASTER_PUSH"], w))
        elif op == OP_WAIT_VSYNC:
            pass
        elif op == OP_WAIT_IDLE:
            pass
        elif op == OP_FENCE and plen >= 1:
            fences.append(payload[0])
        elif op == OP_SWAP:
            csr_writes.append((CSR["RASTER_PUSH"], END_FRAME_WORD))
        else:
            err = True
    return csr_writes, fences, rptr, err
