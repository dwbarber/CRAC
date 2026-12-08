"""Unit tests for model/cracmodel/compute.py: Mandelbrot and Conway's Game of Life."""
from cracmodel import compute as cm


def test_mandelbrot_kernel_model():
    w, h = 16, 12
    mem = bytearray(512)
    prog = cm.build_mandelbrot_kernel()
    # x in [-2.0, +1.0], y in [-1.2, +1.2] in Q4.12 (4096 = 1.0)
    x0 = (-2 * 4096) & 0xFFFF
    y0 = (-int(1.2 * 4096)) & 0xFFFF
    dx = (3 * 4096) // w
    dy = (int(2.4 * 4096)) // h
    cm.run_dispatch(prog, mem, w, h, base0=0, base1=0, args=(x0, y0, dx, dy))
    # Inside set near (-0.5, 0) must hit max iter 15; corner (-2, -1.2) escapes quickly (< 3)
    assert mem[0] < 3
    assert mem[(h // 2) * w + (w // 2)] == 15


def test_life_kernel_glider_and_blinker():
    w = 8
    mem = bytearray(256)
    base0, base1 = 0, 64
    # Blinker at row 3, cols 2..4 -> next gen is vertical at col 3, rows 2..4
    for c in (2, 3, 4):
        mem[base0 + 3 * w + c] = 1
    prog = cm.build_life_kernel()
    cm.run_dispatch(prog, mem, w, w, base0=base0, base1=base1)
    got = {(r, c) for r in range(w) for c in range(w) if mem[base1 + r * w + c]}
    assert got == {(2, 3), (3, 3), (4, 3)}, f"blinker step 1 wrong: {got}"
    # Step 2 back to horizontal
    cm.run_dispatch(prog, mem, w, w, base0=base1, base1=base0)
    got2 = {(r, c) for r in range(w) for c in range(w) if mem[base0 + r * w + c]}
    assert got2 == {(3, 2), (3, 3), (3, 4)}, f"blinker step 2 wrong: {got2}"


def _pack_fb(img, stride):
    """(rows, cols) nibbles -> packed 4 bpp bytes (even x in the low nibble), `stride` B per row."""
    rows, cols = img.shape
    out = bytearray(rows * stride)
    for y in range(rows):
        for x in range(0, cols, 2):
            out[y * stride + x // 2] = int(img[y, x]) | (int(img[y, x + 1]) << 4)
    return out


def test_blur3x3_kernel_matches_reference():
    import numpy as np
    rng = np.random.default_rng(5)
    stride, rows, cols = 64, 20, 48
    prog = cm.build_blur3x3_kernel()
    assert len(prog) <= 48
    for img in (rng.integers(0, 16, (rows, cols)), np.full((rows, cols), 15),
                np.indices((rows, cols)).sum(0) % 16):
        img = img.astype(np.uint8)
        src = _pack_fb(img, stride)
        dst_off = len(src)
        mem = bytearray(src) + bytearray(rows * stride)
        # Region: x 2..45 (22 bytes), y 1..18; base0 = byte (x0/2 - 1) of row y0 - 1.
        x0, y0, w, h = 2, 1, 44, 18
        n = cm.run_dispatch(prog, mem, w // 2, h, base0=(y0 - 1) * stride + x0 // 2 - 1,
                            base1=dst_off + y0 * stride + x0 // 2, args=(stride, 0, 0, 0))
        assert n > 0
        want = cm.blur3x3_ref(img, x0, y0, w, h)
        got = np.zeros((h, w), np.uint8)
        for j in range(h):
            for i in range(0, w, 2):
                b = mem[dst_off + (y0 + j) * stride + (x0 + i) // 2]
                got[j, i], got[j, i + 1] = b & 15, b >> 4
        assert (got == want).all(), f"{(got != want).sum()} pixels differ"
        # Nothing outside the region was written.
        untouched = [k for k in range(rows * stride)
                     if not (y0 <= k // stride < y0 + h and x0 // 2 <= k % stride < (x0 + w) // 2)]
        assert all(mem[dst_off + k] == 0 for k in untouched)


def test_blur_div9_exact():
    for s in range(9 * 15 + 1):
        assert (s * cm.BLUR_DIV9_MUL) >> cm.BLUR_DIV9_SHIFT == s // 9
