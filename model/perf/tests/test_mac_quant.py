"""Tests for the int8 MAC quantization model (model/perf/mac_quant.py).

Checkpoint tests need stories260K.bin + tok512.bin (llama2.c tinyllamas); they are skipped
when the files are absent. Point CRAC_STORIES260K_DIR at the directory holding them."""
import os
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from perf import mac_quant as mq  # noqa: E402

CKPT_DIR = Path(os.environ.get("CRAC_STORIES260K_DIR", "/tmp/claude-1000/s/548759301891/scratchpad/mac/dl"))
HAVE_CKPT = (CKPT_DIR / "stories260K.bin").exists() and (CKPT_DIR / "tok512.bin").exists()
STORIES = mq.Config(dim=64, hidden_dim=172, n_layers=5, n_heads=8, n_kv_heads=4, vocab_size=512, seq_len=512)


def test_quant_sym_range_and_roundtrip():
    rng = np.random.default_rng(0)
    a = rng.normal(size=(16, 64)).astype(np.float32)
    q, s = mq.quant_sym(a, axis=1)
    assert q.min() >= -127 and q.max() <= 127
    assert np.all(np.abs(q * s - a) <= s / 2 + 1e-7)


def test_integer_dot_is_exact_int32():
    """The hardware contract: acc = sum int8*int8, exactly, and it fits int32."""
    rng = np.random.default_rng(1)
    W = rng.normal(size=(64, 172)).astype(np.float32)
    x = rng.normal(size=172).astype(np.float32)
    weights = {k: np.zeros((1, 2, 2), np.float32) for k in ("wq", "wk", "wv", "wo", "w1", "w2", "w3")}
    weights["cls"] = W
    st = {}
    qm = mq.QuantMatvec(weights, "row", stats=st)
    y = qm("cls", 0, W, x)
    qw, sw = qm.q[("cls", 0)]
    qx, sx = mq.quant_sym(x)
    acc32 = (qw.astype(np.int32) @ qx.astype(np.int32))
    assert np.array_equal(acc32.astype(np.int64), qw @ qx)
    # chunked accumulate (VEC_BYTES = 64): same int32 result
    acc_chunk = sum(qw[:, c:c + 64] @ qx[c:c + 64] for c in range(0, 172, 64))
    assert np.array_equal(acc_chunk, qw @ qx)
    assert np.allclose(y, acc32 * sw[:, 0] * sx, rtol=1e-5)
    assert st["cls"]["max_acc"] < 172 * 127 * 127


def test_worst_case_accumulator_width():
    # cols <= 512 int8 x int8 (symmetric, no -128) needs 24 signed bits
    assert int(np.ceil(np.log2(512 * 127 * 127 + 1))) + 1 == 24


def test_requant_mul_shift_close_to_exact():
    acc = np.arange(-150000, 150001, 997)
    scale = 127 / 150000
    y8, M, s, eff = mq.requant_mul_shift(acc, scale, mbits=16)
    assert M < (1 << 16)
    assert np.max(np.abs(y8 - np.clip(np.rint(acc * scale), -127, 127))) <= 1


def test_burst_cost_and_token_traffic():
    assert mq.burst_clks(32) == 160 and mq.burst_clks(64) == 320 and mq.burst_clks(12) == 80
    t = mq.token_traffic(STORIES, "row")
    assert t["weights"] == 259328
    assert 1.2e6 < t["clks"] < 1.6e6


@pytest.mark.skipif(not HAVE_CKPT, reason="stories260K checkpoint not present")
def test_stories260k_float_and_int8_row():
    cfg, w = mq.load_checkpoint(CKPT_DIR / "stories260K.bin")
    tk = mq.Tokenizer(CKPT_DIR / "tok512.bin", cfg.vocab_size)
    assert (cfg.dim, cfg.hidden_dim, cfg.n_layers, cfg.vocab_size) == (64, 172, 5, 512)
    f, _ = mq.generate(cfg, w, tk.encode("Once upon a time"), 40)
    assert tk.decode(f[1:]).startswith(" Once upon a time, there was a little girl")
    st = {}
    qm = mq.QuantMatvec(w, "row", stats=st)
    _, lf = mq.generate(cfg, w, f[:1], 0, force=f)
    _, lq = mq.generate(cfg, w, f[:1], 0, force=f, matvec=qm)
    assert np.mean(lf.argmax(1) == lq.argmax(1)) >= 0.9
    assert max(v["max_acc"] for v in st.values()) < (1 << 23)
