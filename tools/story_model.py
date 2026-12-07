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

import sys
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


if __name__ == "__main__":
    mdl = build()
    print(f"seed {mdl.seed}, vocab {mdl.vocab!r}: {PHRASE[:2]!r} -> {generate_ref(mdl)!r}")
