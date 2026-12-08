"""Tests for rtl/tensor/tensor_mac.sv: bit-exact numpy int32 matvec + stories260K real weights."""
from pathlib import Path
import struct
import numpy as np
from common.run import REPO, run
from cracmodel import tensor_mac as tm

HERE = Path(__file__).parent
STORIES_DIR = Path.home() / "crac-work" / "llama2c"


def _read_memh(path: Path, nbytes: int) -> bytes:
    out = bytearray()
    for line in path.read_text().splitlines():
        s = line.strip()
        if not s or s.startswith("//") or s.startswith("@"):
            continue
        out.append(int(s, 16))
        if len(out) >= nbytes:
            break
    return bytes(out)


def _quantize_rows(W_f32: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    mx = np.max(np.abs(W_f32), axis=1, keepdims=True)
    scale = np.where(mx > 0, mx / 127.0, 1.0)
    W_i8 = np.clip(np.round(W_f32 / scale), -127, 127).astype(np.int8)
    return W_i8, scale[:, 0]


def test_tensor_mac_rtl_exact_and_stories260k():
    rng = np.random.default_rng(1337)
    ckpt = STORIES_DIR / "stories260K.bin"
    if ckpt.exists():
        # Use REAL stories260K.bin layer-0 wq (16x64 slice) and w2 (8x172 slice) weights!
        raw = ckpt.read_bytes()
        dim, hidden, n_layers, n_heads, n_kv, vocab, seq = struct.unpack("7i", raw[:28])
        vocab = abs(vocab)
        f = np.frombuffer(raw, dtype=np.float32, offset=28)
        off = vocab * dim + n_layers * dim  # skip tok + rms_att
        wq0 = f[off : off + dim * dim].reshape(dim, dim)
        kv_dim = dim * n_kv // n_heads
        off_w2 = off + n_layers * (dim * dim + kv_dim * dim + kv_dim * dim + dim * dim + dim + hidden * dim)
        w2_0 = f[off_w2 : off_w2 + dim * hidden].reshape(dim, hidden)
        W1, _ = _quantize_rows(wq0[:16, :64])
        W2, _ = _quantize_rows(w2_0[:8, :172])
    else:
        W1 = rng.integers(-127, 128, size=(16, 64), dtype=np.int8)
        W2 = rng.integers(-127, 128, size=(8, 172), dtype=np.int8)

    x1 = rng.integers(-127, 128, size=(64,), dtype=np.int8)
    x2 = rng.integers(-127, 128, size=(172,), dtype=np.int8)

    blob = bytearray(0x0C00)
    blob[0x0000 : 0x0000 + W1.nbytes] = W1.tobytes()
    blob[0x0400 : 0x0400 + x1.nbytes] = x1.tobytes()
    blob[0x0500 : 0x0500 + W2.nbytes] = W2.tobytes()
    blob[0x0B00 : 0x0B00 + x2.nbytes] = x2.tobytes()

    def prep(b: Path):
        (b / "mac_in.mem").write_text("\n".join(f"{v:02x}" for v in blob) + "\n")

    rtl = [REPO / "rtl/pkg/crac_mem_pkg.sv", REPO / "rtl/pkg/crac_pkg.sv"] + sorted(
        p for p in (REPO / "rtl").rglob("*.sv")
        if p.parent.name not in ("pkg", "chip")
    )
    srcs = [*rtl, REPO / "sim/verilator/qspi_fake.sv", HERE / "tb_tensor.sv"]
    build = run("tensor_mac_rtl", srcs, "tb_tensor", "cocotb_tensor", test_dir=HERE, prepare=prep)

    y1_got = np.frombuffer(_read_memh(build / "y1_out.mem", 16 * 4), dtype=np.int32)
    y2_got = np.frombuffer(_read_memh(build / "y2_out.mem", 8 * 4), dtype=np.int32)

    y1_want = W1.astype(np.int32) @ x1.astype(np.int32)
    y2_want = W2.astype(np.int32) @ x2.astype(np.int32)
    assert np.array_equal(y1_got, y1_want), f"16x64 MAC mismatch: {y1_got} != {y1_want}"
    assert np.array_equal(y2_got, y2_want), f"8x172 chunked MAC mismatch: {y2_got} != {y2_want}"
    assert np.array_equal(y2_got, tm.chunked_matvec_i8(W2, x2, vec_bytes=64))
