#!/usr/bin/env python3
"""crac_llama.py: llama2.c checkpoint reader/exporter and a numpy reference forward pass.

Formats (all little endian):
  v0 (legacy, run.c):  7 x int32 header (dim, hidden_dim, n_layers, n_heads, n_kv_heads,
                       vocab_size, seq_len; vocab_size < 0 means an unshared classifier), then
                       float32 tensors tok, rms_att, wq, wk, wv, wo, rms_ffn, w1, w2, w3,
                       rms_final, freq_cis_real, freq_cis_imag, [wcls].
  v2 (int8, runq.c):   256-byte header: u32 magic 0x616b3432 "ak42", i32 version 2, 7 x int32
                       params, u8 shared_classifier, i32 group_size, zero pad. Then float32
                       rms_att (all layers), rms_ffn (all layers), rms_final, then Q8_0 tensors
                       (int8 values, then float32 per-group scales) for tok, wq[0..L-1], wk[..],
                       wv[..], wo[..], w1[..], w2[..], w3[..], [wcls].
  tokenizer (tok*.bin): int32 max_token_length, then per token: float32 score, int32 len, bytes.

Every weight matrix is kept as llama2.c stores it: (out, in) row-major, so the last axis is the
input dimension and matmul is W @ x. The forward pass mirrors run.c (Float) or runq.c (Q80)
step by step in float32, including the sequential summation order of the C loops.

Quantizers are pluggable: a Quantizer turns a weight matrix into a QTensor and defines how a
matmul with an activation vector is computed (including any activation quantization).

  crac_llama.py info CKPT
  crac_llama.py export CKPT OUT.bin --group-size 64
  crac_llama.py generate CKPT -z TOK [-i PROMPT] [-n STEPS] [--quant float|q80] [--group-size N]

CKPT may be a v0 or a v2 file (detected by the magic). Data files are looked up in
$CRAC_LLAMA_DIR (default ~/crac-work/llama2c) when a bare file name is given.
"""
import argparse, math, os, struct, sys
from collections import namedtuple
from dataclasses import dataclass, field
from pathlib import Path
import numpy as np

F32 = np.float32
MAGIC, VERSION, HEADER_BYTES = 0x616B3432, 2, 256
BOS, EOS = 1, 2
LAYER_MATS = ("wq", "wk", "wv", "wo", "w1", "w2", "w3")

def data_dir():
    return Path(os.environ.get("CRAC_LLAMA_DIR", "~/crac-work/llama2c")).expanduser()

def find(path):
    p = Path(path).expanduser()
    return p if p.exists() or p.parent != Path(".") else data_dir() / p

class Config(namedtuple("Config", "dim hidden_dim n_layers n_heads n_kv_heads vocab_size seq_len")):
    @property
    def head_size(self):
        return self.dim // self.n_heads
    @property
    def kv_dim(self):
        return self.dim * self.n_kv_heads // self.n_heads

def shapes(c):
    """Tensor name -> shape, in v0 file order (without freq_cis and wcls)."""
    L, d, h, kv = c.n_layers, c.dim, c.hidden_dim, c.kv_dim
    return {"tok": (c.vocab_size, d), "rms_att": (L, d), "wq": (L, d, d), "wk": (L, kv, d),
            "wv": (L, kv, d), "wo": (L, d, d), "rms_ffn": (L, d), "w1": (L, h, d),
            "w2": (L, d, h), "w3": (L, h, d), "rms_final": (d,)}

def n_params(c, shared=True):
    n = sum(math.prod(s) for s in shapes(c).values())
    return n if shared else n + c.vocab_size * c.dim

# ---------------------------------------------------------------------------------------- v0 --
def read_v0(path):
    """-> (Config, weights dict, shared). weights['wcls'] is weights['tok'] when shared."""
    buf = Path(path).read_bytes()
    hdr = struct.unpack_from("<7i", buf, 0)
    shared = hdr[5] > 0
    c = Config(*hdr[:5], abs(hdr[5]), hdr[6])
    w, off = {}, 28
    for name, shp in shapes(c).items():
        n = math.prod(shp)
        w[name] = np.frombuffer(buf, F32, n, off).reshape(shp).copy()
        off += 4 * n
    off += 2 * 4 * (c.seq_len * c.head_size // 2)               # freq_cis_real, freq_cis_imag
    if shared:
        w["wcls"] = w["tok"]
    else:
        w["wcls"] = np.frombuffer(buf, F32, c.vocab_size * c.dim, off).reshape(c.vocab_size, c.dim).copy()
        off += 4 * c.vocab_size * c.dim
    if off != len(buf):
        raise ValueError(f"{path}: {len(buf)} B, header implies {off} B")
    return c, w, shared

def write_v0(path, c, w, shared=True):
    """Legacy v0 file; freq_cis tables are written as run.c-style cos/sin (run.c ignores them)."""
    out = [struct.pack("<7i", *c[:5], c.vocab_size if shared else -c.vocab_size, c.seq_len)]
    out += [np.ascontiguousarray(w[k], F32).tobytes() for k in shapes(c)]
    hs = c.head_size
    freq = 1.0 / 10000.0 ** (np.arange(0, hs, 2, dtype=np.float64) / hs)
    ang = np.outer(np.arange(c.seq_len), freq)
    out += [np.cos(ang).astype(F32).tobytes(), np.sin(ang).astype(F32).tobytes()]
    if not shared:
        out.append(np.ascontiguousarray(w["wcls"], F32).tobytes())
    Path(path).write_bytes(b"".join(out))

# ------------------------------------------------------------------------------- quantizers --
@dataclass
class QTensor:
    q: np.ndarray                    # quantized values (int8 for Q80, float32 for Float)
    scale: np.ndarray = None         # per-group scales, shape q.shape[:-1] + (groups,)
    meta: dict = field(default_factory=dict)

def _seq_sum(terms):
    """Sum terms[..., j] over the last axis in index order in float32 (the C loop order)."""
    acc = np.zeros(terms.shape[:-1], F32)
    for j in range(terms.shape[-1]):
        acc += terms[..., j]
    return acc

class Quantizer:
    name = "base"
    def quantize(self, w):                 # float32 array, last axis = input dim -> QTensor
        raise NotImplementedError
    def dequantize(self, qt):              # -> float32 array of the original shape
        raise NotImplementedError
    def qmatmul(self, qt, x):              # qt (d, n), x (n,) float32 -> (d,) float32
        raise NotImplementedError

class Float(Quantizer):
    """No quantization; matmul is run.c's: val += w[i*n + j] * x[j] for j in order, float32."""
    name = "float"
    def quantize(self, w):
        w = np.asarray(w, F32)
        return QTensor(w, None, {"wt": np.ascontiguousarray(np.swapaxes(w, -1, -2))})
    def dequantize(self, qt):
        return qt.q
    def qmatmul(self, qt, x):
        wt = qt.meta.get("wt")
        if wt is None:
            wt = np.ascontiguousarray(qt.q.T)
        x = np.asarray(x, F32)
        acc = np.zeros(wt.shape[1], F32)
        for j in range(wt.shape[0]):
            acc += wt[j] * x[j]
        return acc

def round_away(v):
    """C round(): half away from zero (float64 so v + 0.5 does not round up first)."""
    v = np.asarray(v, np.float64)
    return np.sign(v) * np.floor(np.abs(v) + 0.5)

class Q80(Quantizer):
    """llama2.c Q8_0: groups of group_size along the input axis, scale = max|w| / 127.

    Weights are rounded like export.py quantize_q80 (torch.round: half to even) unless
    weight_round='away'; activations are rounded like runq.c quantize() (round: half away).
    qmatmul is runq.c matmul: int32 dot per group, then val += (float)ival * w_s * x_s.
    """
    name = "q80"
    def __init__(self, group_size=64, weight_round="even"):
        self.gs, self.weight_round = group_size, weight_round
    def _quant(self, x, rnd):
        x = np.asarray(x, F32)
        if x.shape[-1] % self.gs:
            raise ValueError(f"last axis {x.shape[-1]} not a multiple of group size {self.gs}")
        g = x.reshape(*x.shape[:-1], x.shape[-1] // self.gs, self.gs)
        scale = (np.abs(g).max(-1) / F32(127.0)).astype(F32)
        with np.errstate(divide="ignore", invalid="ignore"):
            v = g / scale[..., None]
        v = np.where(scale[..., None] == 0, F32(0), v)
        q = (np.rint(v) if rnd == "even" else round_away(v)).astype(np.int8)
        return QTensor(q.reshape(x.shape), scale, {"group_size": self.gs})
    def quantize(self, w):
        return self._quant(w, self.weight_round)
    def quantize_act(self, x):
        return self._quant(x, "away")
    def dequantize(self, qt):
        gs = qt.meta.get("group_size", self.gs)
        q = qt.q.reshape(*qt.q.shape[:-1], qt.q.shape[-1] // gs, gs).astype(F32)
        return (q * qt.scale[..., None]).reshape(qt.q.shape).astype(F32)
    def qmatmul(self, qt, x):
        gs = qt.meta.get("group_size", self.gs)
        xq = x if isinstance(x, QTensor) else self.quantize_act(x)
        d, n = qt.q.shape
        G = n // gs
        ival = (qt.q.reshape(d, G, gs).astype(np.int32) * xq.q.reshape(G, gs).astype(np.int32)).sum(-1)
        terms = (ival.astype(F32) * qt.scale) * xq.scale     # ((float)ival * w_s) * x_s
        return _seq_sum(terms)

QUANTIZERS = {"float": lambda gs: Float(), "q80": lambda gs: Q80(gs)}

def pick_group_size(c, gs):
    """Halve gs until it divides dim and hidden_dim (export.py backs off the same way on dim)."""
    while gs > 1 and (c.dim % gs or c.hidden_dim % gs):
        gs //= 2
    return gs

# ---------------------------------------------------------------------------------------- v2 --
def write_v2(path, c, w, group_size=64, shared=True, quant=None):
    """llama2.c export.py version2_export layout. Returns the group size used."""
    gs = pick_group_size(c, group_size)
    qz = quant or Q80(gs)
    hdr = struct.pack("<Ii7iBi", MAGIC, VERSION, *c, int(shared), gs)
    out = [hdr + b"\0" * (HEADER_BYTES - len(hdr))]
    out += [np.ascontiguousarray(w[k], F32).tobytes() for k in ("rms_att", "rms_ffn", "rms_final")]
    mats = [w["tok"]] + [w[k][l] for k in LAYER_MATS for l in range(c.n_layers)]
    if not shared:
        mats.append(w["wcls"])
    for m in mats:
        qt = qz.quantize(m)
        out += [qt.q.tobytes(), qt.scale.astype(F32).tobytes()]
    Path(path).write_bytes(b"".join(out))
    return gs

def read_v2(path):
    """-> (Config, shared, group_size, float dict (rms_*), QTensor dict (tok, wq..w3 stacked, wcls))."""
    buf = Path(path).read_bytes()
    magic, ver, *p = struct.unpack_from("<Ii7i", buf, 0)
    if magic != MAGIC or ver != VERSION:
        raise ValueError(f"{path}: not a llama2.c version 2 file (magic {magic:#x}, version {ver})")
    c = Config(*p)
    shared, gs = struct.unpack_from("<Bi", buf, 36)
    off, sh = HEADER_BYTES, shapes(c)
    def take(dtype, n):
        nonlocal off
        a = np.frombuffer(buf, dtype, n, off).copy()
        off += a.nbytes
        return a
    fl = {k: take(F32, math.prod(sh[k])).reshape(sh[k]) for k in ("rms_att", "rms_ffn", "rms_final")}
    def qt(shp):
        q = take(np.int8, math.prod(shp)).reshape(shp)
        s = take(F32, math.prod(shp) // gs).reshape(*shp[:-1], shp[-1] // gs)
        return q, s
    qd = {"tok": QTensor(*qt(sh["tok"]), {"group_size": gs})}
    for k in LAYER_MATS:
        parts = [qt(sh[k][1:]) for _ in range(c.n_layers)]
        qd[k] = QTensor(np.stack([a for a, _ in parts]), np.stack([b for _, b in parts]), {"group_size": gs})
    qd["wcls"] = qd["tok"] if shared else QTensor(*qt((c.vocab_size, c.dim)), {"group_size": gs})
    if off != len(buf):
        raise ValueError(f"{path}: {len(buf)} B, header implies {off} B")
    return c, bool(shared), gs, fl, qd

def v2_bytes(c, gs, shared=True):
    n = HEADER_BYTES + 4 * (2 * c.n_layers * c.dim + c.dim)
    mats = n_params(c, shared) - 2 * c.n_layers * c.dim - c.dim
    return n + mats + 4 * mats // gs

def is_v2(path):
    with open(path, "rb") as f:
        return struct.unpack("<I", f.read(4).ljust(4, b"\0"))[0] == MAGIC

# ------------------------------------------------------------------------------------ model --
class Model:
    """Weights prepared for one quantizer. layers[l][name] are QTensors of (out, in) matrices."""
    def __init__(self, c, quant, emb, rms_att, rms_ffn, rms_final, layers, wcls):
        self.cfg, self.quant, self.emb = c, quant, emb
        self.rms_att, self.rms_ffn, self.rms_final = rms_att, rms_ffn, rms_final
        self.layers, self.wcls = layers, wcls
        self.src = None                        # float weights when built from a v0 checkpoint

    @classmethod
    def build(cls, c, w, quant=None):
        """From float weights. Q80 dequantizes the embedding from Q8_0 (runq.c); Float uses it as is."""
        quant = quant or Float()
        layers = []
        for l in range(c.n_layers):
            layers.append({k: quant.quantize(w[k][l]) for k in LAYER_MATS})
        qtok = quant.quantize(w["tok"])
        wcls = qtok if w["wcls"] is w["tok"] else quant.quantize(w["wcls"])
        m = cls(c, quant, quant.dequantize(qtok), w["rms_att"], w["rms_ffn"], w["rms_final"], layers, wcls)
        m.src = w
        return m

    @classmethod
    def from_v2(cls, path):
        c, shared, gs, fl, qd = read_v2(path)
        quant = Q80(gs)
        layers = [{k: QTensor(qd[k].q[l], qd[k].scale[l], {"group_size": gs}) for k in LAYER_MATS}
                  for l in range(c.n_layers)]
        return cls(c, quant, quant.dequantize(qd["tok"]), fl["rms_att"], fl["rms_ffn"], fl["rms_final"],
                   layers, qd["wcls"])

def load(path, quant="float", group_size=64):
    """Model from a v0 or v2 checkpoint. v2 files always run as Q80 with their own group size."""
    path = find(path)
    if is_v2(path):
        return Model.from_v2(path)
    c, w, _ = read_v0(path)
    gs = pick_group_size(c, group_size)
    return Model.build(c, w, QUANTIZERS[quant](gs))

class State:
    def __init__(self, c):
        self.key_cache = np.zeros((c.n_layers, c.seq_len, c.kv_dim), F32)
        self.value_cache = np.zeros((c.n_layers, c.seq_len, c.kv_dim), F32)

def rmsnorm(x, weight):
    """run.c rmsnorm: sequential float32 sum of squares, ss/size + 1e-5, 1/sqrt, w * (ss * x)."""
    ss = F32(0)
    for v in x * x:
        ss = F32(ss + v)
    ss = F32(ss / F32(x.size))
    ss = F32(ss + F32(1e-5))
    ss = F32(F32(1.0) / np.sqrt(ss))
    return (weight * (ss * x)).astype(F32)

def softmax(x):
    """run.c softmax over the last axis: subtract max, expf, sequential sum, divide."""
    e = np.exp(x - x.max(-1, keepdims=True)).astype(F32)
    return (e / _seq_sum(e)[..., None]).astype(F32)

def rope(vec, pos, head_size, n):
    """Rotate pairs (i, i+1) for i < n with freq = 1 / 10000^((i % head_size) / head_size)."""
    i = np.arange(0, n, 2)
    freq = (F32(1.0) / np.power(F32(10000.0), (i % head_size).astype(F32) / F32(head_size))).astype(F32)
    val = (F32(pos) * freq).astype(F32)
    fcr, fci = np.cos(val), np.sin(val)
    v0, v1 = vec[i].copy(), vec[i + 1].copy()
    vec[i] = v0 * fcr - v1 * fci
    vec[i + 1] = v0 * fci + v1 * fcr

def forward(model, token, pos, state):
    """One token at position pos; fills the KV cache, returns float32 logits (vocab,)."""
    c, qz = model.cfg, model.quant
    hs, kv_dim, kv_mul = c.head_size, c.kv_dim, c.n_heads // c.n_kv_heads
    mm = qz.qmatmul
    act = qz.quantize_act if hasattr(qz, "quantize_act") else (lambda v: v)   # quantize once, reuse
    x = model.emb[token].astype(F32).copy()
    for l, lw in enumerate(model.layers):
        xb = rmsnorm(x, model.rms_att[l])
        xa = act(xb)
        q = mm(lw["wq"], xa)
        k = state.key_cache[l, pos]
        v = state.value_cache[l, pos]
        k[:] = mm(lw["wk"], xa)
        v[:] = mm(lw["wv"], xa)
        rope(q, pos, hs, c.dim)
        rope(k, pos, hs, kv_dim)
        # attention for all heads at once; dot products and weighted sums keep C's loop order
        qh = q.reshape(c.n_heads, hs)
        kh = state.key_cache[l, :pos + 1].reshape(pos + 1, c.n_kv_heads, hs)[:, np.arange(c.n_heads) // kv_mul]
        vh = state.value_cache[l, :pos + 1].reshape(pos + 1, c.n_kv_heads, hs)[:, np.arange(c.n_heads) // kv_mul]
        score = _seq_sum(qh[None] * kh).T / np.sqrt(F32(hs))          # (n_heads, T)
        att = softmax(score.astype(F32))
        out = np.zeros((c.n_heads, hs), F32)
        for t in range(pos + 1):
            out += att[:, t, None] * vh[t]
        xb2 = mm(lw["wo"], act(out.reshape(c.dim)))
        x = (x + xb2).astype(F32)
        xb = rmsnorm(x, model.rms_ffn[l])
        xa = act(xb)
        hb, hb2 = mm(lw["w1"], xa), mm(lw["w3"], xa)
        hb = (hb * (F32(1.0) / (F32(1.0) + np.exp(-hb)))).astype(F32) * hb2
        x = (x + mm(lw["w2"], act(hb.astype(F32)))).astype(F32)
    x = rmsnorm(x, model.rms_final)
    return mm(model.wcls, act(x))

# -------------------------------------------------------------------------------- tokenizer --
class Tokenizer:
    def __init__(self, path, vocab_size=None):
        buf = Path(find(path)).read_bytes()
        (self.max_token_length,), off = struct.unpack_from("<i", buf, 0), 4
        self.vocab, self.scores = [], []
        while off < len(buf) and (vocab_size is None or len(self.vocab) < vocab_size):
            s, n = struct.unpack_from("<fi", buf, off)
            self.vocab.append(buf[off + 8:off + 8 + n])
            self.scores.append(F32(s))
            off += 8 + n
        self.lookup = {}
        for i, t in enumerate(self.vocab):
            self.lookup.setdefault(t, i)

    def encode(self, text, bos=True, eos=False):
        """run.c encode(): dummy prefix ' ', UTF-8 codepoint lookup with byte fallback (+3),
        then repeatedly merge the adjacent pair whose concatenation has the best score."""
        data = text.encode("utf-8") if isinstance(text, str) else bytes(text)
        toks = [BOS] if bos else []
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
            for i in range(len(toks) - 1):
                tid = self.lookup.get(self.vocab[toks[i]] + self.vocab[toks[i + 1]])
                if tid is not None and self.scores[tid] > best:
                    best, bid, bidx = self.scores[tid], tid, i
            if bidx < 0:
                break
            toks[bidx:bidx + 2] = [bid]
        if eos:
            toks.append(EOS)
        return toks

    def decode(self, prev, token):
        """run.c decode(): piece bytes, leading space stripped after BOS, <0xXX> -> raw byte."""
        piece = self.vocab[token]
        if prev == BOS and piece[:1] == b" ":
            piece = piece[1:]
        if len(piece) == 6 and piece[:3] == b"<0x" and piece[5:] == b">":
            try:
                piece = bytes([int(piece[3:5], 16)])
            except ValueError:
                pass
        return piece

    def decode_ids(self, ids):
        """Text for a token sequence as run.c prints it (BOS itself prints nothing)."""
        ids = list(ids)
        prev = None
        out = []
        for t in ids:
            if prev is not None or t != BOS:
                out.append(self.decode(prev, t))
            prev = t
        return b"".join(out).decode("utf-8", errors="replace")

def generate(model, tok, prompt="", steps=256, quant=None):
    """run.c generate() with temperature 0 (argmax). steps counts positions including the
    prompt, as run.c -n does. quant, if given, rebuilds the model from its float weights with
    that quantizer. Returns (token ids including BOS, decoded text)."""
    if quant is not None and quant is not model.quant:
        if model.src is None:
            raise ValueError("model has no float weights to requantize (loaded from a v2 file)")
        model = Model.build(model.cfg, model.src, quant)
    c = model.cfg
    steps = min(steps, c.seq_len) if steps > 0 else c.seq_len
    ptoks = tok.encode(prompt, True, False)
    state, ids, out = State(c), [ptoks[0]], b""
    token, pos = ptoks[0], 0
    while pos < steps:
        logits = forward(model, token, pos, state)
        nxt = ptoks[pos + 1] if pos < len(ptoks) - 1 else int(np.argmax(logits))
        pos += 1
        if nxt == BOS:
            break
        out += tok.decode(token, nxt)
        ids.append(nxt)
        token = nxt
    return ids, out.decode("utf-8", errors="replace")

# -------------------------------------------------------------------------------------- CLI --
def main(argv=None):
    ap = argparse.ArgumentParser(description="llama2.c checkpoint tools and reference forward pass")
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("info", help="config, parameter count, int8 size")
    p.add_argument("ckpt")
    p.add_argument("--group-size", type=int, default=64)
    p = sp.add_parser("export", help="write a llama2.c version 2 (Q8_0) file")
    p.add_argument("ckpt")
    p.add_argument("out")
    p.add_argument("--group-size", type=int, default=64)
    p = sp.add_parser("generate", help="greedy generation")
    p.add_argument("ckpt")
    p.add_argument("-z", "--tokenizer", default="tok512.bin")
    p.add_argument("-i", "--prompt", default="")
    p.add_argument("-n", "--steps", type=int, default=256)
    p.add_argument("--quant", choices=sorted(QUANTIZERS), default="float")
    p.add_argument("--group-size", type=int, default=64)
    a = ap.parse_args(argv)
    ckpt = find(a.ckpt)
    if a.cmd == "info":
        if is_v2(ckpt):
            c, shared, gs, _, _ = read_v2(ckpt)
            print(f"format v2 (Q8_0), group size {gs}")
        else:
            c, _, shared = read_v0(ckpt)
            gs = pick_group_size(c, a.group_size)
            print("format v0 (float32)")
        print(" ".join(f"{k}={v}" for k, v in c._asdict().items()) + f" head_size={c.head_size} kv_dim={c.kv_dim}")
        print(f"shared classifier: {'yes' if shared else 'no'}")
        print(f"parameters: {n_params(c, shared)}")
        print(f"bytes at int8 (v2, group size {gs}): {v2_bytes(c, gs, shared)}")
    elif a.cmd == "export":
        c, w, shared = read_v0(ckpt)
        gs = write_v2(a.out, c, w, a.group_size, shared)
        if gs != a.group_size:
            print(f"group size reduced {a.group_size} -> {gs} to divide dim {c.dim} and hidden_dim {c.hidden_dim}")
        print(f"wrote {a.out}: {Path(a.out).stat().st_size} B, group size {gs}")
    else:
        model = load(ckpt, a.quant, a.group_size)
        if isinstance(model.quant, Q80) and model.quant.gs != a.group_size:
            print(f"group size {model.quant.gs}", file=sys.stderr)
        tok = Tokenizer(a.tokenizer, model.cfg.vocab_size)
        _, text = generate(model, tok, a.prompt, a.steps)
        print(text)
    return 0

if __name__ == "__main__":
    sys.exit(main())
