"""Int8 streaming-MAC quantization model for a llama2.c-class LM (stories260K).

Answers: how much error do int8 matvecs (int8 W x int8 x -> int32 acc) add vs float, for
several weight-scale granularities, and what does the hardware need (accumulator width,
vector buffer size, output format, PSRAM traffic).

Pieces:
  load_checkpoint()   llama2.c v0 .bin -> (Config, weights dict, shared_cls)
  Tokenizer           llama2.c tokenizer.bin + BPE encode/decode
  Model.forward()     run.c forward pass with a pluggable matvec (float or int8 schemes)
  QuantMatvec         int8 weight/activation quantizer + exact integer dot products
  burst_clks()        PSRAM read cost per psram_ctrl (EBh, 6 dummies), est.

Integer semantics of the hardware MAC (the part the RTL must match):
  acc[r] = sum_c int8(W[r, c]) * int8(x[c])        exact, signed, no saturation (width checked)
  flags.accumulate: acc[r] += y_prev[r] (int32 read back), for rows longer than VEC_BYTES.
Scales (per tensor / per row / per group) are applied by the CPU afterwards.
"""
import struct
from dataclasses import dataclass
from pathlib import Path

import numpy as np


# --------------------------------------------------------------------------- checkpoint
@dataclass
class Config:
    dim: int
    hidden_dim: int
    n_layers: int
    n_heads: int
    n_kv_heads: int
    vocab_size: int
    seq_len: int

    @property
    def head_size(self):
        return self.dim // self.n_heads

    @property
    def kv_dim(self):
        return self.dim * self.n_kv_heads // self.n_heads


def load_checkpoint(path):
    """Parse a llama2.c legacy (v0) checkpoint. Matrices are (out, in) row-major as in run.c."""
    raw = Path(path).read_bytes()
    hdr = struct.unpack("7i", raw[:28])
    shared = hdr[5] > 0
    cfg = Config(hdr[0], hdr[1], hdr[2], hdr[3], hdr[4], abs(hdr[5]), hdr[6])
    f = np.frombuffer(raw, dtype=np.float32, offset=28)
    L, d, h, v, kv, hs = cfg.n_layers, cfg.dim, cfg.hidden_dim, cfg.vocab_size, cfg.kv_dim, cfg.head_size
    shapes = [("tok", (v, d)), ("rms_att", (L, d)), ("wq", (L, d, d)), ("wk", (L, kv, d)),
              ("wv", (L, kv, d)), ("wo", (L, d, d)), ("rms_ffn", (L, d)), ("w1", (L, h, d)),
              ("w2", (L, d, h)), ("w3", (L, h, d)), ("rms_final", (d,)),
              ("freq_re", (cfg.seq_len, hs // 2)), ("freq_im", (cfg.seq_len, hs // 2))]
    w, o = {}, 0
    for name, shp in shapes:
        n = int(np.prod(shp))
        w[name] = f[o:o + n].reshape(shp).astype(np.float32)
        o += n
    w["cls"] = w["tok"] if shared else f[o:o + v * d].reshape(v, d).astype(np.float32)
    return cfg, w


class Tokenizer:
    """llama2.c tokenizer.bin: max_len, then per token (float score, int len, bytes)."""

    def __init__(self, path, vocab_size):
        raw = Path(path).read_bytes()
        o = 4
        self.vocab, self.scores = [], []
        for _ in range(vocab_size):
            s, n = struct.unpack_from("fi", raw, o)
            o += 8
            self.vocab.append(raw[o:o + n])
            self.scores.append(s)
            o += n
        self.lookup = {t: i for i, t in enumerate(self.vocab)}

    def encode(self, text, bos=True):
        toks = []
        if text:
            toks.append(self.lookup[b" "])                    # dummy prefix, as run.c
        for ch in text.encode():
            b = bytes([ch])
            toks.append(self.lookup[b] if b in self.lookup else ch + 3)
        while True:                                            # greedy best-score merges
            best, bi = -1e10, -1
            for i in range(len(toks) - 1):
                m = self.vocab[toks[i]] + self.vocab[toks[i + 1]]
                j = self.lookup.get(m)
                if j is not None and self.scores[j] > best:
                    best, bi = self.scores[j], i
            if bi < 0:
                break
            toks[bi:bi + 2] = [self.lookup[self.vocab[toks[bi]] + self.vocab[toks[bi + 1]]]]
        return ([1] if bos else []) + toks

    def decode(self, toks):
        return b"".join(self.vocab[t] for t in toks).decode(errors="replace")


# --------------------------------------------------------------------------- quantization
def quant_sym(a, axis=None, bits=8):
    """Symmetric int quantization, scale = maxabs / (2^(bits-1)-1). Returns (q int64, scale)."""
    qmax = (1 << (bits - 1)) - 1
    m = np.max(np.abs(a), axis=axis, keepdims=axis is not None)
    s = np.where(m > 0, m / qmax, 1.0)
    q = np.clip(np.rint(a / s), -qmax, qmax).astype(np.int64)
    return q, s


class QuantMatvec:
    """Int8 matvec with a chosen weight-scale granularity.

    scheme: 'tensor' (one scale per matrix), 'row' (one per output row), 'group<GS>' (one per
    GS input columns, runq style; the hardware then returns one int32 partial per group).
    Activations: int8, one dynamic scale per vector ('tensor'/'row') or per group ('group').
    out_bits: None = int32 accumulators go to the CPU; 8 = requantize y to int8 with a per-call
    shift (pure power-of-two scale, the cheap hardware option).
    """

    def __init__(self, weights, scheme="row", out_bits=None, stats=None, x_pow2=False, wscale_bits=None, wbits=8):
        self.scheme, self.out_bits, self.stats = scheme, out_bits, stats
        self.wbits = wbits                # weight bits (8; 4 for the low-bit what-if)
        self.x_pow2 = x_pow2              # activation scale rounded up to a power of two
        self.wscale_bits = wscale_bits    # weight scales stored as wscale_bits mantissa + exponent
        self.gs = int(scheme[5:]) if scheme.startswith("group") else None
        self.q = {}
        for name in ("wq", "wk", "wv", "wo", "w1", "w2", "w3"):
            for l in range(weights[name].shape[0]):
                self.q[(name, l)] = self._quant_w(weights[name][l])
        self.q[("cls", 0)] = self._quant_w(weights["cls"])

    def _quant_w(self, W):
        if self.scheme == "tensor":
            return self._ws(*quant_sym(W, bits=self.wbits))
        if self.scheme == "row":
            return self._ws(*quant_sym(W, axis=1, bits=self.wbits))
        r, c = W.shape
        W = np.pad(W, ((0, 0), (0, (-c) % self.gs)))          # last group zero-padded
        g = W.reshape(r, -1, self.gs)
        return self._ws(*quant_sym(g, axis=2, bits=self.wbits))             # (r, ng, gs), (r, ng, 1)

    def _ws(self, q, s):
        if self.wscale_bits:                               # mantissa/exponent, as firmware stores it
            e = np.floor(np.log2(s)) - (self.wscale_bits - 1)
            s = np.rint(s / 2.0 ** e) * 2.0 ** e
        return q, s

    def _qx(self, x, axis=None):
        q, s = quant_sym(x, axis=axis)
        if self.x_pow2:
            s = 2.0 ** np.ceil(np.log2(s))
            q = np.clip(np.rint(x / s), -127, 127).astype(np.int64)
        return q, s

    def __call__(self, name, layer, W, x):
        qw, sw = self.q[(name, layer)]
        if self.gs is None:
            qx, sx = self._qx(x)
            acc = qw @ qx                                  # exact int64 = int32 hw acc
            y = acc * (sw.reshape(-1) if self.scheme == "row" else sw) * sx
            self._acc(name, acc, qw.shape[1])
        else:
            gx = np.pad(x, (0, (-len(x)) % self.gs)).reshape(-1, self.gs)
            qx, sx = self._qx(gx, axis=1)                 # (ng, gs), (ng, 1)
            acc = np.einsum("rgk,gk->rg", qw, qx)          # per-group int32 partials
            y = (acc * sw[..., 0] * sx[:, 0][None, :]).sum(axis=1)
            self._acc(name, acc, self.gs)
        if self.out_bits:
            y = requant_shift(y, self.out_bits)
        return y.astype(np.float32)

    def _acc(self, name, acc, cols):
        if self.stats is not None:
            st = self.stats.setdefault(name, {"max_acc": 0, "cols": cols})
            st["max_acc"] = max(st["max_acc"], int(np.max(np.abs(acc))))


def requant_shift(y, bits=8):
    """Model int8 output with a per-call power-of-two scale (the 'pure shift' requant)."""
    qmax = (1 << (bits - 1)) - 1
    m = float(np.max(np.abs(y)))
    if m == 0:
        return y
    step = 2.0 ** np.ceil(np.log2(m / qmax))
    return np.clip(np.rint(y / step), -qmax, qmax) * step


def requant_mul_shift(acc, scale, mbits=16, out_bits=8):
    """Integer requant y8 = sat((acc * M + 2^(s-1)) >> s), M an unsigned mbits multiplier.
    scale is the real factor (acc -> y8 units). Returns (y8, M, s, effective_scale)."""
    s = 0
    while scale * (1 << (s + 1)) < (1 << mbits) and s < 62:
        s += 1
    M = int(round(scale * (1 << s)))
    M = min(M, (1 << mbits) - 1)
    qmax = (1 << (out_bits - 1)) - 1
    a = np.asarray(acc, dtype=np.int64)
    y = (a * M + (1 << (s - 1) if s else 0)) >> s
    return np.clip(y, -qmax, qmax), M, s, M / (1 << s)


def float_matvec(name, layer, W, x):
    return (W @ x).astype(np.float32)


# --------------------------------------------------------------------------- forward pass
def rmsnorm(x, w):
    return w * x / np.sqrt(np.mean(x * x) + 1e-5)


def softmax(x):
    e = np.exp(x - np.max(x))
    return e / e.sum()


class Model:
    """run.c forward pass; matvec(name, layer, W, x) is pluggable. Optionally records the
    float inputs of every matvec (for per-matrix error measurement)."""

    def __init__(self, cfg, w, matvec=float_matvec, record=None):
        self.c, self.w, self.mv, self.record = cfg, w, matvec, record
        L, S, kv = cfg.n_layers, cfg.seq_len, cfg.kv_dim
        self.kc = np.zeros((L, S, kv), np.float32)
        self.vc = np.zeros((L, S, kv), np.float32)

    def _softmax(self, v):
        return softmax(v)

    def _silu(self, h):
        return h / (1.0 + np.exp(-h))

    def _mv(self, name, l, x):
        W = self.w[name][l] if name != "cls" else self.w["cls"]
        if self.record is not None:
            self.record.setdefault(name, []).append((l, x.copy()))
        return self.mv(name, l, W, x)

    def forward(self, tok, pos):
        c, w = self.c, self.w
        hs, kvm = c.head_size, c.n_heads // c.n_kv_heads
        x = w["tok"][tok].copy()
        fr, fi = w["freq_re"][pos], w["freq_im"][pos]
        for l in range(c.n_layers):
            xb = rmsnorm(x, w["rms_att"][l])
            q, k, v = self._mv("wq", l, xb), self._mv("wk", l, xb), self._mv("wv", l, xb)
            for vec, n in ((q, c.dim), (k, c.kv_dim)):     # RoPE, pairs within each head
                a = vec.reshape(-1, hs // 2, 2)
                re, im = a[..., 0].copy(), a[..., 1].copy()
                a[..., 0] = re * fr - im * fi
                a[..., 1] = re * fi + im * fr
            self.kc[l, pos], self.vc[l, pos] = k, v
            out = np.zeros(c.dim, np.float32)
            for h in range(c.n_heads):
                qh = q[h * hs:(h + 1) * hs]
                kh = self.kc[l, :pos + 1, (h // kvm) * hs:(h // kvm + 1) * hs]
                vh = self.vc[l, :pos + 1, (h // kvm) * hs:(h // kvm + 1) * hs]
                att = self._softmax(kh @ qh / np.sqrt(hs))
                out[h * hs:(h + 1) * hs] = att @ vh
            x = x + self._mv("wo", l, out)
            xb = rmsnorm(x, w["rms_ffn"][l])
            h1, h3 = self._mv("w1", l, xb), self._mv("w3", l, xb)
            hb = self._silu(h1) * h3
            x = x + self._mv("w2", l, hb)
        x = rmsnorm(x, w["rms_final"])
        return self._mv("cls", 0, x)


class FirmwareModel(Model):
    """Integer-firmware emulation: every CPU-side value is rounded to Q(31-frac).frac
    (default Q16.16 int32), exp/sigmoid come from 256-entry LUTs, RoPE sin/cos are Q1.14."""

    def __init__(self, cfg, w, matvec, frac=16, lut=256, trig_frac=14):
        super().__init__(cfg, w, matvec)
        self.frac, self.lut, self.tf = frac, lut, trig_frac
        self.w = dict(w)
        self.w["freq_re"] = np.rint(w["freq_re"] * (1 << trig_frac)) / (1 << trig_frac)
        self.w["freq_im"] = np.rint(w["freq_im"] * (1 << trig_frac)) / (1 << trig_frac)

    def fx(self, v):
        return np.rint(np.asarray(v, np.float64) * (1 << self.frac)) / (1 << self.frac)

    def _mv(self, name, l, x):
        return self.fx(super()._mv(name, l, self.fx(x)))

    def exp_lut(self, x):                                   # x <= 0: 2^(int) * LUT[frac]
        t = x / np.log(2.0)
        ip = np.floor(t)
        fr = np.floor((t - ip) * self.lut) / self.lut
        return self.fx(np.exp2(fr) * np.exp2(ip))

    def sigmoid_lut(self, x):                               # LUT over [-8, 8), saturated outside
        step = 16.0 / self.lut
        xi = np.clip(np.floor(x / step) * step + step / 2, -8 + step / 2, 8 - step / 2)
        return self.fx(np.where(x >= 8, 1.0, np.where(x < -8, 0.0, 1.0 / (1.0 + np.exp(-xi)))))

    def _softmax(self, v):
        e = self.exp_lut(self.fx(v - np.max(v)))
        return self.fx(e / e.sum())

    def _silu(self, h):
        return self.fx(h * self.sigmoid_lut(h))


def generate(cfg, w, prompt_toks, steps, matvec=float_matvec, force=None, model_cls=None):
    """Greedy decode. force: token list to teacher-force (returns per-step logits too)."""
    m = (model_cls or Model)(cfg, w, matvec)
    toks, logits_all = list(prompt_toks), []
    seq = force if force is not None else None
    tok = toks[0]
    n = len(seq) - 1 if seq is not None else steps
    out = [tok]
    for pos in range(n):
        lg = m.forward(tok, pos)
        logits_all.append(lg)
        if seq is not None:
            nxt = seq[pos + 1]
        elif pos + 1 < len(toks):
            nxt = toks[pos + 1]
        else:
            nxt = int(np.argmax(lg))
        out.append(nxt)
        tok = nxt
    return out, np.array(logits_all)


# --------------------------------------------------------------------------- PSRAM cost (est.)
def burst_clks(nbytes, cap=32, rd_ovh=32, clk_per_byte=4):
    """Core clocks to read nbytes as cap-sized EBh bursts (50 MHz core, sck_div 1), est."""
    full, rem = divmod(nbytes, cap)
    return full * (rd_ovh + clk_per_byte * cap) + ((rd_ovh + clk_per_byte * rem) if rem else 0)


def token_traffic(cfg, scheme="row", scale_bytes=2, out_bytes=4, contiguous=True):
    """Bytes and core clocks the MAC moves per token (weights + scales + x + y), est."""
    d, h, kv, L, v = cfg.dim, cfg.hidden_dim, cfg.kv_dim, cfg.n_layers, cfg.vocab_size
    mats = [(d, d), (kv, d), (kv, d), (d, d), (h, d), (d, h), (h, d)] * L + [(v, d)]
    wbytes = sbytes = iobytes = clks = 0
    for rows, cols in mats:
        wb = rows * cols
        if scheme == "row":
            sb = rows * scale_bytes
            yb = rows * out_bytes
        elif scheme == "tensor":
            sb, yb = scale_bytes, rows * out_bytes
        else:
            gs = int(scheme[5:])
            sb = rows * -(-cols // gs) * scale_bytes
            yb = rows * -(-cols // gs) * out_bytes                   # one partial per group
        wbytes += wb; sbytes += sb; iobytes += cols + yb
        clks += (burst_clks(wb) if contiguous else rows * burst_clks(cols)) + burst_clks(cols) \
            + burst_clks(yb, rd_ovh=20)                              # writes: 20 clk overhead
    return dict(weights=wbytes, scales=sbytes, io=iobytes, clks=clks)


# --------------------------------------------------------------------------- study driver
def study(ckpt_dir, steps=256, prompts=("Once upon a time", "Tom and his dog", "The little bird",
                                        "One day, Lily went to the park", "Sam was sad because")):
    """Print teacher-forced top-1 agreement and KL vs float for the main schemes [model]."""
    ckpt_dir = Path(ckpt_dir)
    cfg, w = load_checkpoint(ckpt_dir / "stories260K.bin")
    tk = Tokenizer(ckpt_dir / "tok512.bin", cfg.vocab_size)
    ref = {p: generate(cfg, w, tk.encode(p), steps)[0] for p in prompts}
    runs = [("tensor", QuantMatvec(w, "tensor"), None), ("row", QuantMatvec(w, "row"), None),
            ("group64", QuantMatvec(w, "group64"), None), ("group32", QuantMatvec(w, "group32"), None),
            ("row int8-out (shift)", QuantMatvec(w, "row", out_bits=8), None),
            ("row + firmware Q16.16", QuantMatvec(w, "row", wscale_bits=16), FirmwareModel)]
    for label, qm, mc in runs:
        top1, kl = [], []
        for p in prompts:
            f = ref[p]
            _, lf = generate(cfg, w, f[:1], 0, force=f)
            _, lq = generate(cfg, w, f[:1], 0, force=f, matvec=qm, model_cls=mc)
            top1.append(np.mean(lf.argmax(1) == lq.argmax(1)))
            pf = np.exp(lf - lf.max(1, keepdims=True)); pf /= pf.sum(1, keepdims=True)
            pq = np.exp(lq - lq.max(1, keepdims=True)); pq /= pq.sum(1, keepdims=True)
            kl.append(np.mean(np.sum(pf * (np.log(pf + 1e-12) - np.log(pq + 1e-12)), 1)))
        print(f"{label:24s} teacher-forced top1 {np.mean(top1) * 100:6.2f}%  KL {np.mean(kl):.5f} [model]")
    for sch in ("row", "group64", "group32"):
        t = token_traffic(cfg, sch)
        print(f"{sch:8s} MAC traffic {t['weights'] + t['io']} B/token, {t['clks'] / 50e3:.1f} ms/token at "
              f"50 MHz core / 25 MHz SCK with the whole bus (est.)")


if __name__ == "__main__":
    import sys
    study(sys.argv[1] if len(sys.argv) > 1 else ".")
