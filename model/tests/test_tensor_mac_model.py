"""Unit tests for model/cracmodel/tensor_mac.py: exact numpy int32 + chunked w2 accumulate."""
import numpy as np
from cracmodel import tensor_mac as tm


def test_tensor_mac_exact_and_chunked_w2():
    rng = np.random.default_rng(42)
    # 1. Direct 64x64 (dim=64)
    W = rng.integers(-127, 128, size=(64, 64), dtype=np.int8)
    x = rng.integers(-127, 128, size=(64,), dtype=np.int8)
    want = W.astype(np.int32) @ x.astype(np.int32)
    got = tm.chunked_matvec_i8(W, x, vec_bytes=64)
    assert np.array_equal(got, want)

    # 2. Chunked 64x172 (stories260K w2 shape: 64 + 64 + 44 with accumulate)
    W2 = rng.integers(-127, 128, size=(64, 172), dtype=np.int8)
    x2 = rng.integers(-127, 128, size=(172,), dtype=np.int8)
    want2 = W2.astype(np.int32) @ x2.astype(np.int32)
    got2 = tm.chunked_matvec_i8(W2, x2, vec_bytes=64)
    assert np.array_equal(got2, want2)
