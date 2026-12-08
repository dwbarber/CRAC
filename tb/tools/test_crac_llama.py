"""Tests for tools/crac_llama.py (checkpoint I/O, Q8_0 export, forward pass, tokenizer)."""
import struct
import sys
from pathlib import Path
import numpy as np
import pytest

TOOLS_DIR = Path(__file__).resolve().parents[2] / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import crac_llama as cl


def _make_weights(c, shared=True, seed=7):
    rng = np.random.default_rng(seed)
    w = {}
    for name, shp in cl.shapes(c).items():
        if name.startswith("rms_"):
            w[name] = (0.5 + rng.random(shp)).astype(cl.F32)
        else:
            w[name] = (rng.standard_normal(shp) * 0.25).astype(cl.F32)
    w["wcls"] = w["tok"] if shared else (rng.standard_normal((c.vocab_size, c.dim)) * 0.25).astype(cl.F32)
    return w


def _write_tiny_tokenizer(path):
    vocab = [
        (b"<unk>", 0.0),
        (b"<s>", 0.0),
        (b"</s>", 0.0),
    ]
    # Byte fallback tokens 3..258
    for b in range(256):
        vocab.append((f"<0x{b:02X}>".encode("ascii"), -100.0))
    # ASCII pieces + merge
    vocab.extend([
        (b" ", -1.0),
        (b"h", -2.0),
        (b"i", -2.0),
        (b"hi", 5.0),
        (b" hi", 10.0),
    ])
    max_len = max(len(t) for t, _ in vocab)
    out = [struct.pack("<i", max_len)]
    for piece, score in vocab:
        out.append(struct.pack("<fi", score, len(piece)))
        out.append(piece)
    Path(path).write_bytes(b"".join(out))
    return len(vocab)


@pytest.mark.parametrize("shared", [True, False])
def test_v0_and_v2_roundtrip(tmp_path, shared):
    c = cl.Config(dim=16, hidden_dim=24, n_layers=2, n_heads=4, n_kv_heads=2, vocab_size=32, seq_len=16)
    w = _make_weights(c, shared=shared, seed=11 if shared else 19)
    v0 = tmp_path / "m.bin"
    v2 = tmp_path / "m_q80.bin"

    cl.write_v0(v0, c, w, shared=shared)
    assert not cl.is_v2(v0)
    c0, w0, sh0 = cl.read_v0(v0)
    assert c0 == c and sh0 is shared
    for k in cl.shapes(c):
        np.testing.assert_array_equal(w0[k], w[k])
    np.testing.assert_array_equal(w0["wcls"], w["wcls"])

    gs = cl.write_v2(v2, c0, w0, group_size=16, shared=shared)
    assert gs == 8  # gcd-backoff to divide both 16 and 24
    assert cl.is_v2(v2)
    assert v2.stat().st_size == cl.v2_bytes(c, gs, shared)

    m_mem = cl.Model.build(c, w, cl.Q80(gs))
    m_disk = cl.Model.from_v2(v2)
    s_mem, s_disk = cl.State(c), cl.State(c)
    for pos, tok in enumerate([1, 5, 12]):
        l_mem = cl.forward(m_mem, tok, pos, s_mem)
        l_disk = cl.forward(m_disk, tok, pos, s_disk)
        np.testing.assert_array_equal(l_mem, l_disk)


def test_q80_matmul_close_to_float():
    rng = np.random.default_rng(42)
    W = (rng.standard_normal((16, 32)) * 0.5).astype(cl.F32)
    x = (rng.standard_normal(32) * 0.5).astype(cl.F32)
    f_q = cl.Float()
    q_q = cl.Q80(group_size=16)
    y_ref = f_q.qmatmul(f_q.quantize(W), x)
    y_q = q_q.qmatmul(q_q.quantize(W), x)
    rel = np.linalg.norm(y_q - y_ref) / np.linalg.norm(y_ref)
    assert rel < 0.03


def test_tokenizer_and_cli(tmp_path, capsys):
    tok_path = tmp_path / "tok.bin"
    vocab_size = _write_tiny_tokenizer(tok_path)
    tok = cl.Tokenizer(tok_path, vocab_size=vocab_size)
    ids = tok.encode("hi", bos=True, eos=False)
    assert ids[0] == cl.BOS
    assert tok.decode_ids(ids) == "hi"

    c = cl.Config(dim=8, hidden_dim=16, n_layers=1, n_heads=2, n_kv_heads=2, vocab_size=vocab_size, seq_len=8)
    w = _make_weights(c, shared=True, seed=3)
    v0 = tmp_path / "tiny.bin"
    v2 = tmp_path / "tiny_v2.bin"
    cl.write_v0(v0, c, w, shared=True)

    assert cl.main(["info", str(v0)]) == 0
    assert "format v0" in capsys.readouterr().out
    assert cl.main(["export", str(v0), str(v2), "--group-size", "8"]) == 0
    assert "wrote" in capsys.readouterr().out
    assert cl.main(["info", str(v2)]) == 0
    assert "format v2" in capsys.readouterr().out
    assert cl.main(["generate", str(v2), "-z", str(tok_path), "-i", "hi", "-n", "4"]) == 0
    _ = capsys.readouterr().out
