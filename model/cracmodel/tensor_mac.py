"""Bit-exact golden model for rtl/tensor/tensor_mac.sv (streaming int8 MAC -> int32)."""
from __future__ import annotations

import struct
import numpy as np


def mac_run(
    mem: bytearray,
    w_base: int,
    x_base: int,
    y_base: int,
    rows: int,
    cols: int,
    accumulate: bool = False,
    w_stride: int = 0,
    vec_bytes: int = 64,
) -> None:
    """Execute one hardware MAC_RUN pass bit-exact with tensor_mac.sv."""
    if rows == 0 or cols == 0:
        return
    cols = min(cols, vec_bytes)  # RTL clamps CSR_MAC_DIMS cols to VEC_BYTES on write
    stride = w_stride if w_stride != 0 else cols
    x = np.frombuffer(mem, dtype=np.int8, count=cols, offset=x_base).astype(np.int32)
    for r in range(rows):
        w = np.frombuffer(mem, dtype=np.int8, count=cols, offset=w_base + r * stride).astype(np.int32)
        acc = int(np.dot(w, x))
        if accumulate:
            prev = struct.unpack_from("<i", mem, y_base + r * 4)[0]
            acc = ((acc + prev + (1 << 31)) & 0xFFFFFFFF) - (1 << 31)
        struct.pack_into("<i", mem, y_base + r * 4, acc)


def chunked_matvec_i8(W: np.ndarray, x: np.ndarray, vec_bytes: int = 64) -> np.ndarray:
    """Run arbitrary (rows, cols) int8 matvec via chunked <=vec_bytes passes using accumulate."""
    assert W.dtype == np.int8 and x.dtype == np.int8
    rows, cols = W.shape
    assert x.shape == (cols,)
    w_bytes = W.tobytes()
    x_bytes = x.tobytes()
    w_off = 0
    x_off = len(w_bytes)
    y_off = x_off + len(x_bytes)
    mem = bytearray(y_off + rows * 4)
    mem[w_off : w_off + len(w_bytes)] = w_bytes
    mem[x_off : x_off + len(x_bytes)] = x_bytes

    c = 0
    first = True
    while c < cols:
        n = min(vec_bytes, cols - c)
        mac_run(
            mem,
            w_base=w_off + c,
            x_base=x_off + c,
            y_base=y_off,
            rows=rows,
            cols=n,
            accumulate=(not first),
            w_stride=cols,
            vec_bytes=vec_bytes,
        )
        c += n
        first = False
    return np.frombuffer(mem, dtype=np.int32, count=rows, offset=y_off).copy()
