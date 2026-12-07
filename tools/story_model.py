#!/usr/bin/env python3
"""Toy int8 character model for the `story` demo (sw/demos/story.c) and its Python reference.

Context = the previous two characters. Per token:
  x      = concat(E[c1], E[c2])                       int8[2*EMB]   (two 16 B COPYs)
  y1     = W1 @ x                                     int32[HID]    (tensor MAC)
  h      = clamp(y1 >> SHIFT, 0, 127)                 int8[HID]     (CPU: ReLU + requant)
  logits = W2 @ h                                     int32[V]      (tensor MAC)
  next   = first index of max(logits)                               (CPU)
E and W1 are random (fixed seed). W2 is fit by template matching so that greedy decoding from the
first two characters of PHRASE reproduces the rest of it; build() retries seeds until it does.

`python3 tools/story_model.py` prints the generated text.
"""
from __future__ import annotations

import argparse
import math
import os
import struct
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[1]
if str(REPO / "model") not in sys.path:
    sys.path.insert(0, str(REPO / "model"))

from cracmodel import tensor_mac as tm  # noqa: E402

PHRASE = "HELLO CRAC GPU."
EMB = 16
HID = 32
SHIFT = 7
N_TOKENS = len(PHRASE) - 2

# RAM A offsets of the model and the demo buffers (additive demo region above the PSRAM model area).
E_OFF = 0x60000         # V x EMB int8
W1_OFF = 0x60400        # HID x 2*EMB int8
W2_OFF = 0x60800        # V x HID int8
X_OFF = 0x60C00         # 2*EMB int8 (layer-1 input)
H_OFF = 0x60C40         # HID int8 (layer-2 input)
Y1_OFF = 0x60C80        # HID int32
Y2_OFF = 0x60D00        # V int32
TEXT_OFF = 0x60E00      # generated characters, NUL padded to whole words


@dataclass
class StoryModel:
    vocab: str
    E: np.ndarray       # (V, EMB) int8
    W1: np.ndarray      # (HID, 2*EMB) int8
    W2: np.ndarray      # (V, HID) int8
    seed: int

    def image(self) -> dict[int, bytes]:
        """RAM A offset -> bytes the bench preloads."""
        return {E_OFF: self.E.tobytes(), W1_OFF: self.W1.tobytes(), W2_OFF: self.W2.tobytes()}


def hidden(m: StoryModel, c1: int, c2: int) -> np.ndarray:
    x = np.concatenate([m.E[c1], m.E[c2]]).astype(np.int64)
    y = m.W1.astype(np.int64) @ x
    return np.clip(y >> SHIFT, 0, 127).astype(np.int8)


def step_mac(mem: bytearray, m: StoryModel, c1: int, c2: int) -> int:
    """One token through cracmodel.tensor_mac on a RAM A image, the way the firmware does it."""
    v = len(m.vocab)
    mem[X_OFF:X_OFF + EMB] = mem[E_OFF + c1 * EMB:E_OFF + (c1 + 1) * EMB]
    mem[X_OFF + EMB:X_OFF + 2 * EMB] = mem[E_OFF + c2 * EMB:E_OFF + (c2 + 1) * EMB]
    tm.mac_run(mem, W1_OFF, X_OFF, Y1_OFF, HID, 2 * EMB)
    y1 = np.frombuffer(bytes(mem[Y1_OFF:Y1_OFF + 4 * HID]), dtype="<i4")
    mem[H_OFF:H_OFF + HID] = np.clip(y1 >> SHIFT, 0, 127).astype(np.int8).tobytes()
    tm.mac_run(mem, W2_OFF, H_OFF, Y2_OFF, v, HID)
    logits = np.frombuffer(bytes(mem[Y2_OFF:Y2_OFF + 4 * v]), dtype="<i4")
    return int(np.argmax(logits))       # first maximum, as the firmware


def generate_ref(m: StoryModel, prompt: str = PHRASE[:2], n: int = N_TOKENS) -> str:
    """Pure numpy reference (no PSRAM image)."""
    c1, c2 = m.vocab.index(prompt[0]), m.vocab.index(prompt[1])
    out = []
    for _ in range(n):
        logits = m.W2.astype(np.int64) @ hidden(m, c1, c2).astype(np.int64)
        nxt = int(np.argmax(logits))
        out.append(m.vocab[nxt])
        c1, c2 = c2, nxt
    return "".join(out)


def generate_mac(m: StoryModel, mem: bytearray | None = None, prompt: str = PHRASE[:2],
                 n: int = N_TOKENS) -> tuple[str, bytearray]:
    """Same as generate_ref, through tensor_mac.mac_run on a 1 MiB RAM A image. Returns (text, image)."""
    if mem is None:
        mem = bytearray(0x10_0000)
        for off, b in m.image().items():
            mem[off:off + len(b)] = b
    c1, c2 = m.vocab.index(prompt[0]), m.vocab.index(prompt[1])
    out = []
    for _ in range(n):
        nxt = step_mac(mem, m, c1, c2)
        out.append(m.vocab[nxt])
        c1, c2 = c2, nxt
    return "".join(out), mem


def _fit(seed: int) -> StoryModel:
    vocab = "".join(sorted(set(PHRASE)))
    rng = np.random.default_rng(seed)
    E = rng.integers(-64, 64, size=(len(vocab), EMB), dtype=np.int8)
    W1 = rng.integers(-16, 17, size=(HID, 2 * EMB), dtype=np.int8)
    m = StoryModel(vocab, E, W1, np.zeros((len(vocab), HID), np.int8), seed)
    acc = np.zeros((len(vocab), HID), np.float64)
    hs = [hidden(m, vocab.index(PHRASE[i]), vocab.index(PHRASE[i + 1])).astype(np.float64)
          for i in range(len(PHRASE) - 2)]
    mean = np.mean(hs, axis=0)
    for i, h in enumerate(hs):
        acc[vocab.index(PHRASE[i + 2])] += (h - mean) / (np.linalg.norm(h - mean) + 1e-9)
    mx = np.abs(acc).max()
    m.W2 = np.clip(np.round(acc * 127 / mx), -127, 127).astype(np.int8)
    return m


def build(max_tries: int = 200) -> StoryModel:
    for seed in range(max_tries):
        m = _fit(seed)
        if generate_ref(m) == PHRASE[2:]:
            return m
    raise RuntimeError("no seed reproduces the phrase")


# ---------------------------------------------------------------------------
# stories260K (llama2.c v0 float32 / v2 Q8_0) support on cracmodel.tensor_mac
# ---------------------------------------------------------------------------

F32 = np.float32
LLAMA_MAGIC = 0x616B3432
LLAMA_V2_VERSION = 2
LLAMA_V2_HEADER_BYTES = 256
LLAMA_BOS = 1
LLAMA_LAYER_MATS = ("wq", "wk", "wv", "wo", "w1", "w2", "w3")


def default_llama_dir() -> Path:
    return Path(os.environ.get("CRAC_LLAMA_DIR", "~/crac-work/llama2c")).expanduser()


@dataclass(frozen=True)
class LlamaConfig:
    dim: int
    hidden_dim: int
    n_layers: int
    n_heads: int
    n_kv_heads: int
    vocab_size: int
    seq_len: int

    @property
    def head_size(self) -> int:
        return self.dim // self.n_heads

    @property
    def kv_dim(self) -> int:
        return self.dim * self.n_kv_heads // self.n_heads


@dataclass
class Q80Tensor:
    q: np.ndarray        # int8, shape (..., in_dim)
    scale: np.ndarray    # float32, shape (..., in_dim // group_size)
    group_size: int


@dataclass
class Stories260KModel:
    cfg: LlamaConfig
    group_size: int
    shared: bool
    emb: np.ndarray              # float32 (vocab_size, dim) dequantized from tok Q8_0
    tok_q: Q80Tensor             # Q8_0 (vocab_size, dim)
    rms_att: np.ndarray          # float32 (n_layers, dim)
    rms_ffn: np.ndarray          # float32 (n_layers, dim)
    rms_final: np.ndarray        # float32 (dim,)
    layers: list[dict[str, Q80Tensor]]
    wcls: Q80Tensor


def _llama_shapes(c: LlamaConfig) -> dict[str, tuple[int, ...]]:
    L, d, h, kv = c.n_layers, c.dim, c.hidden_dim, c.kv_dim
    return {
        "tok": (c.vocab_size, d),
        "rms_att": (L, d),
        "wq": (L, d, d),
        "wk": (L, kv, d),
        "wv": (L, kv, d),
        "wo": (L, d, d),
        "rms_ffn": (L, d),
        "w1": (L, h, d),
        "w2": (L, d, h),
        "w3": (L, h, d),
        "rms_final": (d,),
    }


def pick_group_size(c: LlamaConfig, group_size: int = 64) -> int:
    gs = group_size
    while gs > 1 and (c.dim % gs or c.hidden_dim % gs):
        gs //= 2
    return gs


def _round_away(v: np.ndarray) -> np.ndarray:
    v64 = np.asarray(v, np.float64)
    return np.sign(v64) * np.floor(np.abs(v64) + 0.5)


def quantize_q80(x: np.ndarray, group_size: int, rounding: str = "even") -> Q80Tensor:
    arr = np.asarray(x, F32)
    if arr.shape[-1] % group_size:
        raise ValueError(f"last axis {arr.shape[-1]} not divisible by group_size {group_size}")
    g = arr.reshape(*arr.shape[:-1], arr.shape[-1] // group_size, group_size)
    scale = (np.abs(g).max(-1) / F32(127.0)).astype(F32)
    with np.errstate(divide="ignore", invalid="ignore"):
        v = g / scale[..., None]
    v = np.where(scale[..., None] == 0, F32(0), v)
    q = (np.rint(v) if rounding == "even" else _round_away(v)).astype(np.int8)
    return Q80Tensor(q.reshape(arr.shape), scale, group_size)


def dequantize_q80(qt: Q80Tensor) -> np.ndarray:
    gs = qt.group_size
    q = qt.q.reshape(*qt.q.shape[:-1], qt.q.shape[-1] // gs, gs).astype(F32)
    return (q * qt.scale[..., None]).reshape(qt.q.shape).astype(F32)


def is_llama_v2(path: Path) -> bool:
    with open(path, "rb") as f:
        hdr = f.read(4)
    return len(hdr) == 4 and struct.unpack("<I", hdr)[0] == LLAMA_MAGIC


def read_llama_v0(path: Path) -> tuple[LlamaConfig, dict[str, np.ndarray], bool]:
    buf = Path(path).read_bytes()
    hdr = struct.unpack_from("<7i", buf, 0)
    shared = hdr[5] > 0
    c = LlamaConfig(*hdr[:5], abs(hdr[5]), hdr[6])
    w, off = {}, 28
    for name, shp in _llama_shapes(c).items():
        n = math.prod(shp)
        w[name] = np.frombuffer(buf, F32, n, off).reshape(shp).copy()
        off += 4 * n
    off += 2 * 4 * (c.seq_len * c.head_size // 2)  # freq_cis_real, freq_cis_imag
    if shared:
        w["wcls"] = w["tok"]
    else:
        w["wcls"] = np.frombuffer(buf, F32, c.vocab_size * c.dim, off).reshape(c.vocab_size, c.dim).copy()
        off += 4 * c.vocab_size * c.dim
    if off != len(buf):
        raise ValueError(f"{path}: {len(buf)} B, header implies {off} B")
    return c, w, shared


def export_llama_v2(src_path: Path, dst_path: Path, group_size: int = 64) -> int:
    """Export a llama2.c v0 float32 checkpoint to v2 Q8_0 format. Returns actual group_size."""
    c, w, shared = read_llama_v0(src_path)
    gs = pick_group_size(c, group_size)
    hdr = struct.pack(
        "<Ii7iBi",
        LLAMA_MAGIC, LLAMA_V2_VERSION,
        c.dim, c.hidden_dim, c.n_layers, c.n_heads, c.n_kv_heads, c.vocab_size, c.seq_len,
        int(shared), gs,
    )
    out = [hdr + b"\0" * (LLAMA_V2_HEADER_BYTES - len(hdr))]
    for k in ("rms_att", "rms_ffn", "rms_final"):
        out.append(np.ascontiguousarray(w[k], F32).tobytes())
    mats = [w["tok"]] + [w[k][l] for k in LLAMA_LAYER_MATS for l in range(c.n_layers)]
    if not shared:
        mats.append(w["wcls"])
    for mat in mats:
        qt = quantize_q80(mat, gs, rounding="even")
        out.extend([qt.q.tobytes(), qt.scale.astype(F32).tobytes()])
    Path(dst_path).write_bytes(b"".join(out))
    return gs


def read_llama_v2(path: Path) -> Stories260KModel:
    buf = Path(path).read_bytes()
    magic, ver, *p = struct.unpack_from("<Ii7i", buf, 0)
    if magic != LLAMA_MAGIC or ver != LLAMA_V2_VERSION:
        raise ValueError(f"{path}: not a llama2.c v2 file (magic={magic:#x}, ver={ver})")
    c = LlamaConfig(*p)
    shared_u8, gs = struct.unpack_from("<Bi", buf, 36)
    shared = bool(shared_u8)
    off, sh = LLAMA_V2_HEADER_BYTES, _llama_shapes(c)

    def take(dtype, n):
        nonlocal off
        a = np.frombuffer(buf, dtype, n, off).copy()
        off += a.nbytes
        return a

    fl = {k: take(F32, math.prod(sh[k])).reshape(sh[k]) for k in ("rms_att", "rms_ffn", "rms_final")}

    def take_qt(shp):
        q = take(np.int8, math.prod(shp)).reshape(shp)
        s = take(F32, math.prod(shp) // gs).reshape(*shp[:-1], shp[-1] // gs)
        return Q80Tensor(q, s, gs)

    tok_q = take_qt(sh["tok"])
    layers: list[dict[str, Q80Tensor]] = [{} for _ in range(c.n_layers)]
    for k in LLAMA_LAYER_MATS:
        for l in range(c.n_layers):
            layers[l][k] = take_qt(sh[k][1:])
    wcls = tok_q if shared else take_qt((c.vocab_size, c.dim))
    if off != len(buf):
        raise ValueError(f"{path}: {len(buf)} B, header implies {off} B")
    return Stories260KModel(
        cfg=c, group_size=gs, shared=shared, emb=dequantize_q80(tok_q), tok_q=tok_q,
        rms_att=fl["rms_att"], rms_ffn=fl["rms_ffn"], rms_final=fl["rms_final"],
        layers=layers, wcls=wcls,
    )


def load_llama_q80(path: Path, group_size: int = 64) -> Stories260KModel:
    """Load either a v0 float32 checkpoint (quantizing to Q8_0) or a v2 Q8_0 file."""
    path = Path(path)
    if is_llama_v2(path):
        return read_llama_v2(path)
    c, w, shared = read_llama_v0(path)
    gs = pick_group_size(c, group_size)
    tok_q = quantize_q80(w["tok"], gs, rounding="even")
    layers = [{k: quantize_q80(w[k][l], gs, rounding="even") for k in LLAMA_LAYER_MATS} for l in range(c.n_layers)]
    wcls = tok_q if shared else quantize_q80(w["wcls"], gs, rounding="even")
    return Stories260KModel(
        cfg=c, group_size=gs, shared=shared, emb=dequantize_q80(tok_q), tok_q=tok_q,
        rms_att=w["rms_att"], rms_ffn=w["rms_ffn"], rms_final=w["rms_final"],
        layers=layers, wcls=wcls,
    )


def make_synthetic_stories_model(seed: int = 42) -> Stories260KModel:
    """Compact stories260K-architecture Q8_0 model for deterministic tests without external weights."""
    rng = np.random.default_rng(seed)
    c = LlamaConfig(dim=32, hidden_dim=64, n_layers=2, n_heads=4, n_kv_heads=2, vocab_size=64, seq_len=32)
    gs = pick_group_size(c, 16)
    sh = _llama_shapes(c)
    w = {k: rng.normal(0.0, 0.25, size=s).astype(F32) for k, s in sh.items()}
    for k in ("rms_att", "rms_ffn", "rms_final"):
        w[k] = np.ones(sh[k], dtype=F32)
    tok_q = quantize_q80(w["tok"], gs, rounding="even")
    layers = [{k: quantize_q80(w[k][l], gs, rounding="even") for k in LLAMA_LAYER_MATS} for l in range(c.n_layers)]
    return Stories260KModel(
        cfg=c, group_size=gs, shared=True, emb=dequantize_q80(tok_q), tok_q=tok_q,
        rms_att=w["rms_att"], rms_ffn=w["rms_ffn"], rms_final=w["rms_final"],
        layers=layers, wcls=tok_q,
    )


class LlamaTokenizer:
    """Minimal llama2.c tok*.bin reader/encoder/decoder."""

    def __init__(self, path: Path, vocab_size: int | None = None):
        buf = Path(path).read_bytes()
        (self.max_token_length,), off = struct.unpack_from("<i", buf, 0), 4
        self.vocab: list[bytes] = []
        self.scores: list[np.float32] = []
        while off < len(buf) and (vocab_size is None or len(self.vocab) < vocab_size):
            s, n = struct.unpack_from("<fi", buf, off)
            self.vocab.append(buf[off + 8:off + 8 + n])
            self.scores.append(F32(s))
            off += 8 + n
        self.lookup: dict[bytes, int] = {}
        for i, t in enumerate(self.vocab):
            self.lookup.setdefault(t, i)

    def encode(self, text: str, bos: bool = True) -> list[int]:
        data = text.encode("utf-8")
        toks = [LLAMA_BOS] if bos else []
        if data:
            toks.append(self.lookup.get(b" ", -1))
        i = 0
        while i < len(data):
            j = i + 1
            while j < len(data) and (data[j] & 0xC0) == 0x80 and j - i < 4:
                j += 1
            cp = data[i:j]
            tid = self.lookup.get(cp)
            toks += [tid] if tid is not None else [b + 3 for b in cp]
            i = j
        while True:
            best, bid, bidx = F32(-1e10), -1, -1
            for k in range(len(toks) - 1):
                tid = self.lookup.get(self.vocab[toks[k]] + self.vocab[toks[k + 1]])
                if tid is not None and self.scores[tid] > best:
                    best, bid, bidx = self.scores[tid], tid, k
            if bidx < 0:
                break
            toks[bidx:bidx + 2] = [bid]
        return toks

    def decode(self, prev: int, token: int) -> bytes:
        piece = self.vocab[token]
        if prev == LLAMA_BOS and piece[:1] == b" ":
            piece = piece[1:]
        if len(piece) == 6 and piece[:3] == b"<0x" and piece[5:] == b">":
            try:
                piece = bytes([int(piece[3:5], 16)])
            except ValueError:
                pass
        return piece


def _seq_sum(terms: np.ndarray) -> np.ndarray:
    acc = np.zeros(terms.shape[:-1], F32)
    for j in range(terms.shape[-1]):
        acc += terms[..., j]
    return acc


def _rmsnorm(x: np.ndarray, weight: np.ndarray) -> np.ndarray:
    ss = F32(0)
    for v in x * x:
        ss = F32(ss + v)
    ss = F32(ss / F32(x.size))
    ss = F32(ss + F32(1e-5))
    ss = F32(F32(1.0) / np.sqrt(ss))
    return (weight * (ss * x)).astype(F32)


def _softmax(x: np.ndarray) -> np.ndarray:
    e = np.exp(x - x.max(-1, keepdims=True)).astype(F32)
    return (e / _seq_sum(e)[..., None]).astype(F32)


def _rope(vec: np.ndarray, pos: int, head_size: int, n: int) -> None:
    i = np.arange(0, n, 2)
    freq = (F32(1.0) / np.power(F32(10000.0), (i % head_size).astype(F32) / F32(head_size))).astype(F32)
    val = (F32(pos) * freq).astype(F32)
    fcr, fci = np.cos(val), np.sin(val)
    v0, v1 = vec[i].copy(), vec[i + 1].copy()
    vec[i] = v0 * fcr - v1 * fci
    vec[i + 1] = v0 * fci + v1 * fcr


def q80_matvec_ref(qt: Q80Tensor, xq: Q80Tensor) -> np.ndarray:
    """Pure numpy Q8_0 matvec matching llama2.c runq.c sequential group sum."""
    gs = qt.group_size
    d, n = qt.q.shape
    G = n // gs
    ival = (qt.q.reshape(d, G, gs).astype(np.int32) * xq.q.reshape(G, gs).astype(np.int32)).sum(-1)
    terms = (ival.astype(F32) * qt.scale) * xq.scale
    return _seq_sum(terms)


def q80_matvec_mac(qt: Q80Tensor, xq: Q80Tensor, mem: bytearray | None = None) -> tuple[np.ndarray, int]:
    """Q8_0 matvec executing every group's int8 dot product via cracmodel.tensor_mac.mac_run.

    Returns (float32 output (d,), mac_calls). Bit-exact (0 ULP) with q80_matvec_ref.
    """
    gs = qt.group_size
    d, n = qt.q.shape
    assert gs <= 64, f"group_size {gs} exceeds tensor_mac VEC_BYTES=64"
    G = n // gs
    w_bytes = qt.q.tobytes()
    x_bytes = xq.q.tobytes()
    need = len(w_bytes) + len(x_bytes) + 4 * d
    if mem is None or len(mem) < need:
        mem = bytearray(need)
    w_off = 0
    x_off = len(w_bytes)
    y_off = x_off + len(x_bytes)
    mem[w_off:w_off + len(w_bytes)] = w_bytes
    mem[x_off:x_off + len(x_bytes)] = x_bytes

    acc = np.zeros(d, F32)
    for g in range(G):
        tm.mac_run(mem, w_off + g * gs, x_off + g * gs, y_off, d, gs, accumulate=False, w_stride=n)
        ival = np.frombuffer(mem, dtype="<i4", count=d, offset=y_off)
        acc += (ival.astype(F32) * qt.scale[:, g]) * xq.scale[g]
    return acc, G


class StoriesState:
    def __init__(self, c: LlamaConfig):
        self.key_cache = np.zeros((c.n_layers, c.seq_len, c.kv_dim), F32)
        self.value_cache = np.zeros((c.n_layers, c.seq_len, c.kv_dim), F32)
        self.mac_calls = 0


def forward_stories(model: Stories260KModel, token: int, pos: int, state: StoriesState,
                    use_mac: bool = True, mem: bytearray | None = None) -> np.ndarray:
    """One token forward pass of a Q8_0 llama2.c model (via tensor_mac.mac_run when use_mac=True)."""
    c, gs = model.cfg, model.group_size
    hs, kv_dim, kv_mul = c.head_size, c.kv_dim, c.n_heads // c.n_kv_heads
    if use_mac and mem is None:
        mem = bytearray(0x20000)

    def mm(qt: Q80Tensor, xq: Q80Tensor) -> np.ndarray:
        if use_mac:
            out, calls = q80_matvec_mac(qt, xq, mem)
            state.mac_calls += calls
            return out
        return q80_matvec_ref(qt, xq)

    x = model.emb[token].astype(F32).copy()
    for l, lw in enumerate(model.layers):
        xb = _rmsnorm(x, model.rms_att[l])
        xa = quantize_q80(xb, gs, rounding="away")
        q = mm(lw["wq"], xa)
        k = state.key_cache[l, pos]
        v = state.value_cache[l, pos]
        k[:] = mm(lw["wk"], xa)
        v[:] = mm(lw["wv"], xa)
        _rope(q, pos, hs, c.dim)
        _rope(k, pos, hs, kv_dim)
        qh = q.reshape(c.n_heads, hs)
        kh = state.key_cache[l, :pos + 1].reshape(pos + 1, c.n_kv_heads, hs)[:, np.arange(c.n_heads) // kv_mul]
        vh = state.value_cache[l, :pos + 1].reshape(pos + 1, c.n_kv_heads, hs)[:, np.arange(c.n_heads) // kv_mul]
        score = _seq_sum(qh[None] * kh).T / np.sqrt(F32(hs))
        att = _softmax(score.astype(F32))
        out = np.zeros((c.n_heads, hs), F32)
        for t in range(pos + 1):
            out += att[:, t, None] * vh[t]
        xb2 = mm(lw["wo"], quantize_q80(out.reshape(c.dim), gs, rounding="away"))
        x = (x + xb2).astype(F32)
        xb = _rmsnorm(x, model.rms_ffn[l])
        xa = quantize_q80(xb, gs, rounding="away")
        hb, hb2 = mm(lw["w1"], xa), mm(lw["w3"], xa)
        hb = (hb * (F32(1.0) / (F32(1.0) + np.exp(-hb)))).astype(F32) * hb2
        x = (x + mm(lw["w2"], quantize_q80(hb.astype(F32), gs, rounding="away"))).astype(F32)
    x = _rmsnorm(x, model.rms_final)
    return mm(model.wcls, quantize_q80(x, gs, rounding="away"))


def generate_stories(model: Stories260KModel, tok: LlamaTokenizer, prompt: str = "",
                     steps: int = 20, use_mac: bool = True) -> tuple[list[int], str, int]:
    """Greedy decoding on Stories260KModel. Returns (token_ids, decoded_text, mac_calls)."""
    c = model.cfg
    steps = min(steps, c.seq_len)
    ptoks = tok.encode(prompt, bos=True)
    state = StoriesState(c)
    mem = bytearray(0x20000) if use_mac else None
    ids = [ptoks[0]]
    out = bytearray()
    token, pos = ptoks[0], 0
    while pos < steps:
        logits = forward_stories(model, token, pos, state, use_mac=use_mac, mem=mem)
        nxt = ptoks[pos + 1] if pos < len(ptoks) - 1 else int(np.argmax(logits))
        pos += 1
        if nxt == LLAMA_BOS:
            break
        out += tok.decode(token, nxt)
        ids.append(nxt)
        token = nxt
    return ids, out.decode("utf-8", errors="replace"), state.mac_calls


def from_stories260k_slice(ckpt_path: Path | None = None) -> tuple[StoryModel, str]:
    """Build a StoryModel compatible with sw/demos/story.c from real stories260K Q8_0 weight slices.

    Uses real stories260K.bin quantized tok[:12, :16], layer-0 w1[:32, :32], and layer-0 w2[:12, :32]
    when the checkpoint exists locally; falls back to make_synthetic_stories_model() otherwise.
    Returns (StoryModel, source_tag).
    """
    vocab = "".join(sorted(set(PHRASE)))
    v = len(vocab)
    cand = Path(ckpt_path) if ckpt_path is not None else (default_llama_dir() / "stories260K.bin")
    if cand.exists():
        lm = load_llama_q80(cand, group_size=64)
        src = f"stories260K ({cand.name}, gs={lm.group_size})"
    else:
        lm = make_synthetic_stories_model()
        src = f"synthetic-stories260k (gs={lm.group_size})"
    E = np.ascontiguousarray(lm.tok_q.q[:v, :EMB], dtype=np.int8)
    W1 = np.ascontiguousarray(lm.layers[0]["w1"].q[:HID, :2 * EMB], dtype=np.int8)
    W2 = np.ascontiguousarray(lm.layers[0]["w2"].q[:v, :HID], dtype=np.int8)
    return StoryModel(vocab=vocab, E=E, W1=W1, W2=W2, seed=-1), src


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--stories260k", nargs="?", const="", default=None,
                    help="run stories260K Q8_0 on cracmodel.tensor_mac (optional checkpoint path)")
    ap.add_argument("-z", "--tokenizer", default="", help="tokenizer path (default: tok512.bin)")
    ap.add_argument("-i", "--prompt", default="Once upon a time", help="prompt for --stories260k")
    ap.add_argument("-n", "--steps", type=int, default=16, help="decoding steps for --stories260k")
    ap.add_argument("--group-size", type=int, default=64, help="Q8_0 group size (auto-reduced)")
    ap.add_argument("--export-v2", default="", help="optional path to export llama2.c v2 Q8_0 file")
    a = ap.parse_args(argv)

    if a.stories260k is None:
        mdl = build()
        print(f"seed {mdl.seed}, vocab {mdl.vocab!r}: {PHRASE[:2]!r} -> {generate_ref(mdl)!r}")
        return 0

    ckpt = Path(a.stories260k) if a.stories260k else (default_llama_dir() / "stories260K.bin")
    tok_p = Path(a.tokenizer) if a.tokenizer else (ckpt.parent / "tok512.bin")
    if a.export_v2:
        gs = export_llama_v2(ckpt, Path(a.export_v2), a.group_size)
        print(f"exported v2 Q8_0: {a.export_v2} ({Path(a.export_v2).stat().st_size} B, gs={gs})")
        ckpt = Path(a.export_v2)

    t0 = time.time()
    lm = load_llama_q80(ckpt, a.group_size)
    tok = LlamaTokenizer(tok_p, lm.cfg.vocab_size)
    ids_mac, text_mac, calls = generate_stories(lm, tok, a.prompt, a.steps, use_mac=True)
    dt_mac = time.time() - t0
    ids_ref, text_ref, _ = generate_stories(lm, tok, a.prompt, a.steps, use_mac=False)
    assert ids_mac == ids_ref and text_mac == text_ref, "MAC vs numpy Q8_0 mismatch!"
    print(f"stories260K Q8_0 (gs={lm.group_size}, {a.steps} steps, {calls} tensor_mac calls, {dt_mac:.2f}s) [model]:")
    print(f"  text: {text_mac!r}")
    print(f"  ids:  {ids_mac}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
