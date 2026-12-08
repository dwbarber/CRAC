"""W3 tests: stories260K (llama2.c v0/v2 Q8_0) export, tensor_mac bit-exact forward pass, and story slice."""
import struct
import sys
from pathlib import Path

import numpy as np
import pytest

from common.run import REPO

if str(REPO / "tools") not in sys.path:
    sys.path.insert(0, str(REPO / "tools"))

import story_model as sm  # noqa: E402


def _write_v0_from_synthetic(path: Path, m: sm.Stories260KModel) -> None:
    c = m.cfg
    out = [struct.pack("<7i", c.dim, c.hidden_dim, c.n_layers, c.n_heads, c.n_kv_heads, c.vocab_size, c.seq_len)]
    out.append(sm.dequantize_q80(m.tok_q).astype(np.float32).tobytes())
    out.append(m.rms_att.astype(np.float32).tobytes())
    for k in ("wq", "wk", "wv", "wo"):
        out.append(np.stack([sm.dequantize_q80(m.layers[l][k]) for l in range(c.n_layers)]).astype(np.float32).tobytes())
    out.append(m.rms_ffn.astype(np.float32).tobytes())
    for k in ("w1", "w2", "w3"):
        out.append(np.stack([sm.dequantize_q80(m.layers[l][k]) for l in range(c.n_layers)]).astype(np.float32).tobytes())
    out.append(m.rms_final.astype(np.float32).tobytes())
    # freq_cis_real + freq_cis_imag
    out.append(bytes(2 * 4 * (c.seq_len * c.head_size // 2)))
    path.write_bytes(b"".join(out))


def test_stories_v2_export_and_mac_bit_exact_synthetic(tmp_path):
    """v0->v2 Q8_0 export roundtrip and 0-ULP tensor_mac match on a compact stories260K-shaped model."""
    m0 = sm.make_synthetic_stories_model(seed=7)
    v0_path = tmp_path / "mini_v0.bin"
    v2_path = tmp_path / "mini_v2.bin"
    _write_v0_from_synthetic(v0_path, m0)

    gs = sm.export_llama_v2(v0_path, v2_path, group_size=16)
    assert gs == 16
    assert sm.is_llama_v2(v2_path)
    m_v2 = sm.load_llama_q80(v2_path)
    assert m_v2.cfg == m0.cfg and m_v2.group_size == 16

    st_ref = sm.StoriesState(m_v2.cfg)
    st_mac = sm.StoriesState(m_v2.cfg)
    tok = sm.LLAMA_BOS
    for pos in range(4):
        l_ref = sm.forward_stories(m_v2, tok, pos, st_ref, use_mac=False)
        l_mac = sm.forward_stories(m_v2, tok, pos, st_mac, use_mac=True)
        assert np.array_equal(l_mac, l_ref), f"pos {pos}: tensor_mac logits differ from numpy Q8_0 reference"
        tok = int(np.argmax(l_mac))
    assert st_mac.mac_calls > 0


def test_stories260k_slice_matches_mac():
    """from_stories260k_slice() produces a valid StoryModel matching generate_ref and generate_mac."""
    m, src = sm.from_stories260k_slice()
    assert m.E.shape == (len(m.vocab), sm.EMB) and m.E.dtype == np.int8
    assert m.W1.shape == (sm.HID, 2 * sm.EMB) and m.W1.dtype == np.int8
    assert m.W2.shape == (len(m.vocab), sm.HID) and m.W2.dtype == np.int8
    t_ref = sm.generate_ref(m)
    t_mac, _ = sm.generate_mac(m)
    assert t_mac == t_ref and len(t_mac) == sm.N_TOKENS, f"{src}: {t_mac!r} != {t_ref!r}"


def test_stories260k_real_checkpoint_mac_bit_exact(tmp_path):
    """When ~/crac-work/llama2c/stories260K.bin is present, verify v2 export & 0-ULP tensor_mac decode."""
    ckpt = sm.default_llama_dir() / "stories260K.bin"
    tok_path = sm.default_llama_dir() / "tok512.bin"
    if not (ckpt.exists() and tok_path.exists()):
        pytest.skip(f"local stories260K checkpoint not found at {ckpt}")

    v2_path = tmp_path / "stories260K_q80.bin"
    gs = sm.export_llama_v2(ckpt, v2_path, group_size=64)
    assert gs == 4  # hidden_dim=172 is divisible by 4
    m = sm.load_llama_q80(v2_path)
    assert m.cfg == sm.LlamaConfig(dim=64, hidden_dim=172, n_layers=5, n_heads=8, n_kv_heads=4,
                                   vocab_size=512, seq_len=512)
    tok = sm.LlamaTokenizer(tok_path, m.cfg.vocab_size)

    # Verify exact 0-ULP logit match on first 3 positions AND full 16-step greedy decode
    st_ref = sm.StoriesState(m.cfg)
    st_mac = sm.StoriesState(m.cfg)
    ptoks = tok.encode("Once upon a time", bos=True)
    for pos in range(3):
        l_ref = sm.forward_stories(m, ptoks[pos], pos, st_ref, use_mac=False)
        l_mac = sm.forward_stories(m, ptoks[pos], pos, st_mac, use_mac=True)
        assert np.array_equal(l_mac, l_ref), f"pos {pos}: logit mismatch vs numpy Q8_0"

    ids_mac, text_mac, mac_calls = sm.generate_stories(m, tok, "Once upon a time", steps=16, use_mac=True)
    ids_ref, text_ref, _ = sm.generate_stories(m, tok, "Once upon a time", steps=16, use_mac=False)
    assert ids_mac == ids_ref
    assert text_mac == text_ref
    assert text_mac.startswith("Once upon a time, there was a little girl")
    assert mac_calls == 16 * 711  # 5*(64/4 + 64/4 + 64/4 + 64/4 + 64/4 + 172/4 + 64/4) + 64/4 = 5*139 + 16 = 711
