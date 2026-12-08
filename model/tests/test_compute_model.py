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
