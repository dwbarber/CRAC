"""Bit-exact golden model, encoder, and demo kernels for rtl/compute/compute_core.sv."""
from __future__ import annotations

OP_ALU  = 0x0
OP_ADDI = 0x1
OP_LDI  = 0x2
OP_LDIH = 0x3
OP_MUL  = 0x4
OP_CMP  = 0x5
OP_BR   = 0x6
OP_LDG8 = 0x7
OP_STG8 = 0x8
OP_EXIT = 0xF

ALU_ADD, ALU_SUB, ALU_AND, ALU_OR, ALU_XOR, ALU_SHL, ALU_SHR, ALU_SAR = range(8)
CMP_EQ, CMP_NE, CMP_LT, CMP_GE, CMP_LTU, CMP_GEU = range(6)
BR_ALWAYS, BR_TRUE, BR_FALSE = 0, 1, 2


def _s16(v: int) -> int:
    v &= 0xFFFF
    return v - 0x10000 if v >= 0x8000 else v


def enc_alu(sub: int, rd: int, ra: int, rb: int) -> int:
    return (OP_ALU << 12) | ((rd & 7) << 9) | ((ra & 7) << 6) | ((rb & 7) << 3) | (sub & 7)


def enc_addi(rd: int, ra: int, simm6: int) -> int:
    assert -32 <= simm6 <= 31
    return (OP_ADDI << 12) | ((rd & 7) << 9) | ((ra & 7) << 6) | (simm6 & 0x3F)


def enc_ldi(rd: int, simm9: int) -> int:
    assert -256 <= simm9 <= 255
    return (OP_LDI << 12) | ((rd & 7) << 9) | (simm9 & 0x1FF)


def enc_ldih(rd: int, imm8: int) -> int:
    return (OP_LDIH << 12) | ((rd & 7) << 9) | (imm8 & 0xFF)


def enc_mul(rd: int, ra: int, rb: int, q412: bool = False) -> int:
    return (OP_MUL << 12) | ((rd & 7) << 9) | ((ra & 7) << 6) | ((rb & 7) << 3) | (1 if q412 else 0)


def enc_cmp(sub: int, ra: int, rb: int) -> int:
    return (OP_CMP << 12) | ((ra & 7) << 6) | ((rb & 7) << 3) | (sub & 7)


def enc_br(cond: int, target: int) -> int:
    return (OP_BR << 12) | ((cond & 7) << 6) | (target & 0x3F)


def enc_ldg8(rd: int, base_sel: int, ra: int) -> int:
    return (OP_LDG8 << 12) | ((rd & 7) << 9) | ((ra & 7) << 6) | (base_sel & 1)


def enc_stg8(rb: int, base_sel: int, ra: int) -> int:
    return (OP_STG8 << 12) | ((ra & 7) << 6) | ((rb & 7) << 3) | (base_sel & 1)


def enc_exit() -> int:
    return OP_EXIT << 12


def run_dispatch(
    prog: list[int],
    mem: bytearray,
    grid_w: int,
    grid_h: int,
    base0: int,
    base1: int,
    args: tuple[int, int, int, int] = (0, 0, 0, 0),
    max_steps: int = 4096,
) -> int:
    """Execute 2D compute dispatch bit-exact with compute_core.sv. Returns total instructions executed."""
    total = 0
    bases = (base0, base1)
    for ty in range(grid_h):
        for tx in range(grid_w):
            r = [
                tx & 0xFFFF,
                ty & 0xFFFF,
                grid_w & 0xFFFF,
                grid_h & 0xFFFF,
                args[0] & 0xFFFF,
                args[1] & 0xFFFF,
                args[2] & 0xFFFF,
                args[3] & 0xFFFF,
            ]
            pc = 0
            pred = False
            steps = 0
            while steps < max_steps:
                ins = prog[pc]
                op = (ins >> 12) & 0xF
                rd = (ins >> 9) & 7
                ra = (ins >> 6) & 7
                rb = (ins >> 3) & 7
                sub = ins & 7
                steps += 1
                total += 1

                if op == OP_ALU:
                    a, b = r[ra], r[rb]
                    if sub == ALU_ADD:
                        r[rd] = (a + b) & 0xFFFF
                    elif sub == ALU_SUB:
                        r[rd] = (a - b) & 0xFFFF
                    elif sub == ALU_AND:
                        r[rd] = a & b
                    elif sub == ALU_OR:
                        r[rd] = a | b
                    elif sub == ALU_XOR:
                        r[rd] = a ^ b
                    elif sub == ALU_SHL:
                        r[rd] = (a << (b & 15)) & 0xFFFF
                    elif sub == ALU_SHR:
                        r[rd] = a >> (b & 15)
                    else:
                        r[rd] = (_s16(a) >> (b & 15)) & 0xFFFF
                    pc = (pc + 1) & 0x3F
                elif op == OP_ADDI:
                    imm = ins & 0x3F
                    if imm >= 32:
                        imm -= 64
                    r[rd] = (r[ra] + imm) & 0xFFFF
                    pc = (pc + 1) & 0x3F
                elif op == OP_LDI:
                    imm = ins & 0x1FF
                    if imm >= 256:
                        imm -= 512
                    r[rd] = imm & 0xFFFF
                    pc = (pc + 1) & 0x3F
                elif op == OP_LDIH:
                    r[rd] = ((ins & 0xFF) << 8) | (r[rd] & 0xFF)
                    pc = (pc + 1) & 0x3F
                elif op == OP_MUL:
                    if sub & 1:
                        r[rd] = ((_s16(r[ra]) * _s16(r[rb])) >> 12) & 0xFFFF
                    else:
                        r[rd] = (r[ra] * r[rb]) & 0xFFFF
                    pc = (pc + 1) & 0x3F
                elif op == OP_CMP:
                    a, b = r[ra], r[rb]
                    if sub == CMP_EQ:
                        pred = a == b
                    elif sub == CMP_NE:
                        pred = a != b
                    elif sub == CMP_LT:
                        pred = _s16(a) < _s16(b)
                    elif sub == CMP_GE:
                        pred = _s16(a) >= _s16(b)
                    elif sub == CMP_LTU:
                        pred = a < b
                    else:
                        pred = a >= b
                    pc = (pc + 1) & 0x3F
                elif op == OP_BR:
                    take = (ra == BR_ALWAYS) or (ra == BR_TRUE and pred) or (ra == BR_FALSE and not pred)
                    pc = (ins & 0x3F) if take else ((pc + 1) & 0x3F)
                elif op == OP_LDG8:
                    r[rd] = mem[bases[sub & 1] + r[ra]]
                    pc = (pc + 1) & 0x3F
                elif op == OP_STG8:
                    mem[bases[sub & 1] + r[ra]] = r[rb] & 0xFF
                    pc = (pc + 1) & 0x3F
                elif op == OP_EXIT:
                    break
                else:
                    pc = (pc + 1) & 0x3F
    return total


def build_mandelbrot_kernel() -> list[int]:
    """Q4.12 Mandelbrot kernel (<= 15 iterations), writes iteration count byte to BASE1[ty*W + tx].
    Args: arg0=x0_q412, arg1=y0_q412, arg2=dx_q412, arg3=dy_q412.
    """
    p: list[int] = []
    # Setup: r4 = cr = x0 + tx*dx, r5 = ci = y0 + ty*dy, r7 = out_off = ty*W + tx
    p.append(enc_mul(6, 0, 6, q412=False))       # 0: r6 = tx * dx
    p.append(enc_alu(ALU_ADD, 4, 4, 6))          # 1: r4 = cr
    p.append(enc_mul(7, 1, 7, q412=False))       # 2: r7 = ty * dy
    p.append(enc_alu(ALU_ADD, 5, 5, 7))          # 3: r5 = ci
    p.append(enc_mul(7, 1, 2, q412=False))       # 4: r7 = ty * W
    p.append(enc_alu(ALU_ADD, 7, 7, 0))          # 5: r7 = out_off
    p.append(enc_ldi(0, 0))                      # 6: r0 = zr = 0
    p.append(enc_ldi(1, 0))                      # 7: r1 = zi = 0
    p.append(enc_ldi(6, 0))                      # 8: r6 = iter = 0
    loop = len(p)                                # 9
    p.append(enc_mul(2, 0, 0, q412=True))        # 9:  r2 = zr^2
    p.append(enc_mul(3, 1, 1, q412=True))        # 10: r3 = zi^2
    p.append(enc_alu(ALU_ADD, 2, 2, 3))          # 11: r2 = zr^2 + zi^2
    p.append(enc_ldi(3, 0))                      # 12: r3 = 0
    p.append(enc_ldih(3, 0x40))                  # 13: r3 = 0x4000 (4.0 in Q4.12)
    p.append(enc_cmp(CMP_GE, 2, 3))              # 14: pred = (mag2 >= 4.0)
    br_esc = len(p); p.append(0)                 # 15: BR_T done
    p.append(enc_ldi(3, 15))                     # 16: r3 = 15
    p.append(enc_cmp(CMP_GE, 6, 3))              # 17: pred = (iter >= 15)
    br_max = len(p); p.append(0)                 # 18: BR_T done
    p.append(enc_mul(2, 0, 0, q412=True))        # 19: r2 = zr^2
    p.append(enc_mul(3, 1, 1, q412=True))        # 20: r3 = zi^2
    p.append(enc_alu(ALU_SUB, 2, 2, 3))          # 21: r2 = zr^2 - zi^2
    p.append(enc_alu(ALU_ADD, 2, 2, 4))          # 22: r2 = new_zr
    p.append(enc_mul(3, 0, 1, q412=True))        # 23: r3 = zr * zi
    p.append(enc_alu(ALU_ADD, 3, 3, 3))          # 24: r3 = 2 * zr * zi
    p.append(enc_alu(ALU_ADD, 1, 3, 5))          # 25: r1 = new_zi
    p.append(enc_addi(0, 2, 0))                  # 26: r0 = new_zr
    p.append(enc_addi(6, 6, 1))                  # 27: iter++
    p.append(enc_br(BR_ALWAYS, loop))            # 28: goto loop
    done = len(p)                                # 29
    p[br_esc] = enc_br(BR_TRUE, done)
    p[br_max] = enc_br(BR_TRUE, done)
    p.append(enc_stg8(6, 1, 7))                  # 29: BASE1[out_off] = iter
    p.append(enc_exit())                         # 30: EXIT
    return p


def build_life_kernel() -> list[int]:
    """Toroidal Conway's Game of Life kernel (power-of-two W, H).
    Reads 0/1 grid from BASE0, writes next gen to BASE1.
    Args: arg0 = W-1 (x_mask), arg1 = H-1 (y_mask).
    """
    # Registers during nested loop:
    # r0=tx, r1=ty, r2=W, r3=sum, r4=dy(-1..1), r5=dx(-1..1), r6=tmp/addr, r7=tmp
    p: list[int] = []
    # Note: W_mask=arg0=r4, H_mask=arg1=r5; since W and H are power-of-two we get mask = r2-1!
    p.append(enc_ldi(3, 0))                      # 0: sum = 0
    p.append(enc_ldi(4, -1))                     # 1: dy = -1
    dy_loop = len(p)                             # 2
    p.append(enc_ldi(5, -1))                     # 2: dx = -1
    dx_loop = len(p)                             # 3
    p.append(enc_alu(ALU_ADD, 6, 1, 4))          # 3: r6 = ty + dy
    p.append(enc_addi(7, 2, -1))                 # 4: r7 = W - 1 (square grid W == H)
    p.append(enc_alu(ALU_AND, 6, 6, 7))          # 5: r6 = (ty + dy) & (H-1)
    p.append(enc_mul(6, 6, 2, q412=False))       # 6: r6 = ny * W
    p.append(enc_alu(ALU_ADD, 7, 0, 5))          # 7: r7 = tx + dx
    p.append(enc_addi(4, 4, 0))                  # 8: (keep dy) wait - compute mask without clobbering
    # Let's keep mask simple: square grid mask = r2 - 1 -> compute in r7 using spare? Better: use p cleanly!
    p.clear()
    # Clean allocation for arbitrary power-of-2 square grid (W==H in r2; r3=sum; r4=dy; r5=dx; r6,r7=scratch):
    # Wait: use arg0 (r4) -> no, compute mask = r2 - 1 before AND!
    # Wait: if r6 = ny*W, we still need mask = r2-1 ANDed with (tx+dx). Let's do x first!
    # r6 = (tx + dx) & (W-1):
    #   r6 = tx + dx; r7 = W - 1; r6 = r6 & r7
    # Then ny = (ty + dy) & (W-1):
    #   r7 = ty + dy; (wait: we need W-1 again -> r7 = r7 & mask? Only 2 temps!)
    # Easy! Keep mask in r2? No, keep W in r2 and compute mask in r7 before, OR use arg0=W-1 in r4 and pack dy/dx!
    # Even simpler: we have r3=sum, r4=dy, r5=dx -> compute ny first into r6, then shift/mul!
    # Wait: for W=16 (arg0=15, arg1=4=log2(W)), let's NOT hardcode W=16:
    # r0=tx, r1=ty, r2=W, r3=H (untouched? No, r3 can hold H-1 after setup!).
    # Wait: we don't need H after setup! So:
    #   r0=tx, r1=ty, r2=W, r3=sum, r4=W-1 (from arg0!), r5=dy, r6=dx, r7=scratch!
    # WAIT: only 1 scratch (r7)? Let's trace:
    #   r7 = ty + dy; r7 = r7 & r4; r7 = r7 * W (Wait: need nx too!)
    #   Instead: r3 = sum; r4 = (W-1); r5 = dy; r6 = dx -> 1 scratch isn't enough for ny*W + nx UNLESS we store ny*W in r5? No!
    #   Aha! Pack `tx` and `ty`? No, we don't need `r2=W` during dx loop if we compute `ny*W` ONCE in the outer dy loop!!
    #   GENIUS!! Look at outer dy loop:
    #   r0=tx, r1=ty, r2=W, r3=sum, r4=dy, r5=row_base (= ny*W), r6=dx, r7=scratch!
    p.append(enc_ldi(3, 0))                      # 0:  r3 = sum = 0
    p.append(enc_ldi(4, -1))                     # 1:  r4 = dy = -1
    dy_loop = len(p)                             # 2
    p.append(enc_alu(ALU_ADD, 5, 1, 4))          # 2:  r5 = ty + dy
    p.append(enc_addi(7, 2, -1))                 # 3:  r7 = W - 1 (square grid)
    p.append(enc_alu(ALU_AND, 5, 5, 7))          # 4:  r5 = ny = (ty + dy) & (W - 1)
    p.append(enc_mul(5, 5, 2, q412=False))       # 5:  r5 = ny * W (row_base)
    p.append(enc_ldi(6, -1))                     # 6:  r6 = dx = -1
    dx_loop = len(p)                             # 7
    p.append(enc_alu(ALU_ADD, 7, 0, 6))          # 7:  r7 = tx + dx
    p.append(enc_addi(6, 6, 1))                  # 8:  dx++ (pre-increment! free to use r6 after? keep compare against 2!)
    # Wait: we need W-1 to mask r7! Compute in r4? No, don't clobber dy!
    # Use r7 = (tx + dx) -> mask with (W-1): put (W-1) in r2? Wait: we only need W at step 5!
    # Put W-1 in r4? No! Look: step 8 doesn't need r4 during dx_loop? Still need dy at end of dx_loop!
    # WAIT: we have 8 registers:
    #   0: tx
    #   1: ty
    #   2: W (and W-1 = r2 - 1!)
    #   3: sum
    #   4: row_base (= ny * W)
    #   5: dy
    #   6: dx
    #   7: addr
    # Wait: to do `r7 = (tx + dx) & (W - 1)` without clobbering 0..6, we can do `SUB r7, r7, r2` if `r7 >= W` or `ADD r7, r7, r2` if `r7 < 0`!
    # YES!! Since `dx in {-1, 0, 1}`, `tx + dx` is in `[-1 .. W]`!
    # That works for ANY W and ANY H (doesn't even need power-of-2!!)!
    p.clear()
    # Arbitrary W (r2), H (from arg1? No, r3 initially holds H! Wait: keep sum in r7? No, compute center & write at end!)
    # Actually for square grid (W == H == r2), using wrap `if <0 += W; if >=W -= W`:
    # r0=tx, r1=ty, r2=W, r3=sum, r4=dy, r5=row_base, r6=dx, r7=tmp
    p.append(enc_ldi(3, 0))                      # 0:  sum = 0
    p.append(enc_ldi(4, -1))                     # 1:  dy = -1
    dy_loop = len(p)                             # 2
    p.append(enc_alu(ALU_ADD, 5, 1, 4))          # 2:  r5 = ty + dy
    p.append(enc_ldi(7, 0))                      # 3:  r7 = 0
    p.append(enc_cmp(CMP_LT, 5, 7))              # 4:  r5 < 0?
    p.append(enc_br(BR_FALSE, 7))                # 5:  if >= 0 skip
    p.append(enc_alu(ALU_ADD, 5, 5, 2))          # 6:  r5 += W
    p.append(enc_cmp(CMP_GE, 5, 2))              # 7:  r5 >= W?
    p.append(enc_br(BR_FALSE, 10))               # 8:  if < W skip
    p.append(enc_alu(ALU_SUB, 5, 5, 2))          # 9:  r5 -= W
    p.append(enc_mul(5, 5, 2, q412=False))       # 10: r5 = ny * W
    p.append(enc_ldi(6, -1))                     # 11: dx = -1
    dx_loop = len(p)                             # 12
    p.append(enc_alu(ALU_ADD, 7, 0, 6))          # 12: r7 = tx + dx
    p.append(enc_cmp(CMP_GE, 7, 2))              # 13: r7 >= W?
    p.append(enc_br(BR_FALSE, 16))               # 14: skip
    p.append(enc_alu(ALU_SUB, 7, 7, 2))          # 15: r7 -= W
    p.append(enc_ldi(7, 0) if False else enc_cmp(CMP_LT, 7, 2))  # wait: check < 0 using r7 < 0 (unsigned >= W!)
    # GENIUS!! For unsigned 16-bit: `-1` is `0xFFFF >= W`, and `W` is `W >= W`!
    # Check signed `< 0`: compare against `r0`? No, check `r7 == 0xFFFF`? Even cleaner:
    # After `r7 = tx + dx`:
    #   if `CMP_LTU(r7, r2)` -> ALREADY IN `[0 .. W-1]`!
    #   else if `r6 == -1` (i.e. `tx+dx == -1`, `CMP_LT(r7, r2)` is TRUE since -1 < W signed!): `r7 += W`!
    #   else (`tx+dx == W`): `r7 -= W`!
    p.pop()  # remove placeholder at 16
    p.pop(); p.pop(); p.pop()  # remove 13,14,15
    # Redo 13..19 cleanly:
    p.append(enc_cmp(CMP_LTU, 7, 2))             # 13: 0 <= r7 < W?
    p.append(enc_br(BR_TRUE, 20))                # 14: in bounds -> load!
    p.append(enc_cmp(CMP_LT, 7, 2))              # 15: signed r7 < W -> must be -1!
    p.append(enc_br(BR_FALSE, 19))               # 16: else must be W
    p.append(enc_alu(ALU_ADD, 7, 7, 2))          # 17: r7 = W - 1
    p.append(enc_br(BR_ALWAYS, 20))              # 18: -> load
    p.append(enc_alu(ALU_SUB, 7, 7, 2))          # 19: r7 = 0
    # 20: load cell and accumulate
    p.append(enc_alu(ALU_ADD, 7, 5, 7))          # 20: addr = ny*W + nx
    p.append(enc_ldg8(7, 0, 7))                  # 21: r7 = BASE0[addr]
    p.append(enc_alu(ALU_ADD, 3, 3, 7))          # 22: sum += cell
    p.append(enc_addi(6, 6, 1))                  # 23: dx++
    p.append(enc_ldi(7, 2))                      # 24: r7 = 2
    p.append(enc_cmp(CMP_LT, 6, 7))              # 25: dx < 2?
    p.append(enc_br(BR_TRUE, dx_loop))           # 26: loop dx
    p.append(enc_addi(4, 4, 1))                  # 27: dy++
    p.append(enc_ldi(7, 2))                      # 28: r7 = 2
    p.append(enc_cmp(CMP_LT, 4, 7))              # 29: dy < 2?
    p.append(enc_br(BR_TRUE, dy_loop))           # 30: loop dy
    # 31: compute out_off = ty*W + tx, load center cell, apply Conway rule: alive = (sum==3) || (center && sum==4)
    p.append(enc_mul(5, 1, 2, q412=False))       # 31: r5 = ty * W
    p.append(enc_alu(ALU_ADD, 5, 5, 0))          # 32: r5 = out_off
    p.append(enc_ldg8(4, 0, 5))                  # 33: r4 = center cell (0 or 1)
    p.append(enc_ldi(6, 0))                      # 34: r6 = next_state = 0
    p.append(enc_ldi(7, 3))                      # 35: r7 = 3
    p.append(enc_cmp(CMP_EQ, 3, 7))              # 36: sum == 3?
    p.append(enc_br(BR_TRUE, 43))                # 37: alive!
    p.append(enc_ldi(7, 4))                      # 38: r7 = 4
    p.append(enc_cmp(CMP_EQ, 3, 7))              # 39: sum == 4?
    p.append(enc_br(BR_FALSE, 44))               # 40: dead
    p.append(enc_ldi(7, 1))                      # 41: r7 = 1
    p.append(enc_cmp(CMP_EQ, 4, 7))              # 42: center == 1?
    p.append(enc_br(BR_FALSE, 44))               # 43: (wait - shift target!)
    # Fix exact indices cleanly!
    p = p[:34]
    p.append(enc_ldi(6, 0))                      # 34: r6 = 0 (dead)
    p.append(enc_ldi(7, 3))                      # 35: r7 = 3
    p.append(enc_cmp(CMP_EQ, 3, 7))              # 36: sum == 3?
    p.append(enc_br(BR_TRUE, 44))                # 37: -> set alive (44)
    p.append(enc_ldi(7, 4))                      # 38: r7 = 4
    p.append(enc_cmp(CMP_EQ, 3, 7))              # 39: sum == 4?
    p.append(enc_br(BR_FALSE, 45))               # 40: -> store (45)
    p.append(enc_ldi(7, 1))                      # 41: r7 = 1
    p.append(enc_cmp(CMP_EQ, 4, 7))              # 42: center == 1?
    p.append(enc_br(BR_FALSE, 45))               # 43: -> store (45)
    p.append(enc_ldi(6, 1))                      # 44: r6 = 1 (alive)
    p.append(enc_stg8(6, 1, 5))                  # 45: BASE1[out_off] = r6
    p.append(enc_exit())                         # 46: EXIT
    assert len(p) <= 48, f"Life kernel {len(p)} > 48"
    return p


RT_SHADE_TBL_OFF = 0xF000     # default arg0: shade table offset inside the hit window (base0)
RT_SHADE_FB_STRIDE = 256      # arg2: framebuffer stride (crac_mem_pkg FB_STRIDE_LOG2 = 8)


def build_rt_shade_kernel() -> list[int]:
    """RT shade kernel (addon/16b spec 3.8): hit records + shade table -> packed 4 bpp FB bytes.

    Dispatch: grid = (w/2, h), one thread per FB byte (pixel pair, even x in the low nibble).
    base0 = hit window (hits at 0, 8 B per pixel, row-major over the span; table at arg0),
    base1 = FB + y0*stride + x0/2. Args: arg0 = tbl_off, arg1 = bg (0..15), arg2 = stride, arg3 unused.
    Palette byte = base0[tbl_off + 2*tri[14:0] + shadow_bit]; a miss (tri_field 0xFFFF) uses bg.
    """
    p = [
        enc_mul(3, 1, 6),                # 0  r3 = ty*stride
        enc_alu(ALU_ADD, 3, 3, 0),       # 1  r3 = fb_off
        enc_mul(6, 1, 2),                # 2  r6 = ty*gw
        enc_alu(ALU_ADD, 6, 6, 0),       # 3  r6 = p (pair index)
        enc_ldi(7, 4),                   # 4
        enc_alu(ALU_SHL, 6, 6, 7),       # 5  r6 = 16p
        enc_addi(6, 6, 2),               # 6  r6 = &tri_lo of pixel A
        enc_ldi(0, 0),                   # 7  acc = 0
        enc_ldg8(7, 0, 6),               # 8  LOOP: tri lo
        enc_addi(2, 6, 1),               # 9
        enc_ldg8(2, 0, 2),               # 10 tri hi
        enc_ldi(1, 8),                   # 11
        enc_alu(ALU_SHL, 2, 2, 1),       # 12
        enc_alu(ALU_OR, 7, 7, 2),        # 13 r7 = tri16
        enc_ldi(2, -1),                  # 14 r2 = 0xFFFF
        enc_cmp(CMP_EQ, 7, 2),           # 15
        enc_br(BR_TRUE, 24),             # 16 miss -> 24
        enc_ldi(1, 15),                  # 17
        enc_alu(ALU_SHR, 2, 7, 1),       # 18 r2 = shadow bit
        enc_alu(ALU_ADD, 7, 7, 7),       # 19 r7 = 2*tri[14:0]
        enc_alu(ALU_ADD, 7, 7, 2),       # 20 + s
        enc_alu(ALU_ADD, 7, 7, 4),       # 21 + tbl_off
        enc_ldg8(7, 0, 7),               # 22 palette index
        enc_br(BR_ALWAYS, 25),           # 23
        enc_addi(7, 5, 0),               # 24 MISS: bg
        enc_ldi(1, 15),                  # 25 JOIN
        enc_alu(ALU_AND, 7, 7, 1),       # 26 nibble
        enc_ldi(1, 4),                   # 27
        enc_alu(ALU_SHL, 7, 7, 1),       # 28 nib << 4
        enc_alu(ALU_SHR, 0, 0, 1),       # 29 acc >> 4
        enc_alu(ALU_OR, 0, 0, 7),        # 30
        enc_addi(6, 6, 8),               # 31 next record
        enc_ldi(1, 8),                   # 32
        enc_alu(ALU_AND, 2, 6, 1),       # 33
        enc_cmp(CMP_EQ, 2, 1),           # 34 bit3 set -> pixel B pending
        enc_br(BR_TRUE, 8),              # 35
        enc_stg8(0, 1, 3),               # 36 FB byte
        enc_exit(),                      # 37
    ]
    assert len(p) == 38
    return p


BLUR_DIV9_MUL = 57     # floor(s * 57 / 512) == floor(s / 9) for s in 0..135 (9 nibbles)
BLUR_DIV9_SHIFT = 9


def build_blur3x3_kernel() -> list[int]:
    """3x3 box blur of a packed 4 bpp framebuffer region (one thread per output byte = pixel pair).

    Dispatch: grid = (w/2, h). base0 = source byte one row above and one byte left of the region's
    first byte (the 1-pixel border is read, never written); base1 = destination byte of the region.
    Args: arg0 = stride in bytes (source and destination), arg1..arg3 unused.
    Pixel (2tx, ty) = floor(sum of the 3x3 nibbles around it / 9); the even pixel is the low nibble.
    Per source row k: b0 = byte tx-1 (its high nibble is pixel 2tx-1), b1 = byte tx, b2 = byte tx+1
    (its low nibble is pixel 2tx+2); acc0 += hi(b0) + lo(b1) + hi(b1), acc1 += lo(b1) + hi(b1) + lo(b2).
    """
    p = [
        enc_mul(1, 1, 4),                # 0  r1 = ty*stride
        enc_alu(ALU_ADD, 0, 0, 1),       # 1  r0 = off (row ty-1, byte tx-1 relative to base0)
        enc_ldi(2, 0),                   # 2  acc0
        enc_ldi(3, 0),                   # 3  acc1
        enc_ldi(5, 3),                   # 4  rows left
        enc_ldi(1, 0),                   # 5  zero
        enc_ldg8(6, 0, 0),               # 6  LOOP: b0
        enc_ldi(7, 4),                   # 7
        enc_alu(ALU_SHR, 6, 6, 7),       # 8  hi(b0)
        enc_alu(ALU_ADD, 2, 2, 6),       # 9
        enc_addi(6, 0, 2),               # 10
        enc_ldg8(6, 0, 6),               # 11 b2
        enc_ldi(7, 15),                  # 12
        enc_alu(ALU_AND, 6, 6, 7),       # 13 lo(b2)
        enc_alu(ALU_ADD, 3, 3, 6),       # 14
        enc_addi(6, 0, 1),               # 15
        enc_ldg8(6, 0, 6),               # 16 b1
        enc_ldi(7, 15),                  # 17
        enc_alu(ALU_AND, 7, 6, 7),       # 18 lo(b1)
        enc_alu(ALU_ADD, 2, 2, 7),       # 19
        enc_alu(ALU_ADD, 3, 3, 7),       # 20
        enc_ldi(7, 4),                   # 21
        enc_alu(ALU_SHR, 6, 6, 7),       # 22 hi(b1)
        enc_alu(ALU_ADD, 2, 2, 6),       # 23
        enc_alu(ALU_ADD, 3, 3, 6),       # 24
        enc_alu(ALU_ADD, 0, 0, 4),       # 25 next source row
        enc_addi(5, 5, -1),              # 26
        enc_cmp(CMP_NE, 5, 1),           # 27
        enc_br(BR_TRUE, 6),              # 28
        enc_ldi(6, BLUR_DIV9_MUL),       # 29
        enc_mul(2, 2, 6),                # 30
        enc_mul(3, 3, 6),                # 31
        enc_ldi(7, BLUR_DIV9_SHIFT),     # 32
        enc_alu(ALU_SHR, 2, 2, 7),       # 33 pixel 2tx
        enc_alu(ALU_SHR, 3, 3, 7),       # 34 pixel 2tx+1
        enc_ldi(7, 4),                   # 35
        enc_alu(ALU_SHL, 3, 3, 7),       # 36
        enc_alu(ALU_OR, 2, 2, 3),        # 37 packed byte
        enc_alu(ALU_SUB, 0, 0, 4),       # 38 back to row ty
        enc_alu(ALU_SUB, 0, 0, 4),       # 39
        enc_alu(ALU_SUB, 0, 0, 4),       # 40 r0 = ty*stride + tx
        enc_stg8(2, 1, 0),               # 41 BASE1[ty*stride + tx]
        enc_exit(),                      # 42
    ]
    assert len(p) == 43
    return p


def blur3x3_ref(img, x0: int, y0: int, w: int, h: int):
    """Reference for build_blur3x3_kernel: (h, w) uint8 nibbles, floor(3x3 sum / 9) around img[y0+j, x0+i]
    (img = palette indices, (rows, cols) with the 1-pixel border present)."""
    import numpy as np
    a = np.asarray(img, dtype=np.int32)
    out = np.zeros((h, w), np.uint8)
    for j in range(h):
        for i in range(w):
            out[j, i] = a[y0 + j - 1:y0 + j + 2, x0 + i - 1:x0 + i + 2].sum() // 9
    return out


# ---------------------------------------------------------------------------
# Compute vertex-transform & backface/frustum culling kernels (S5)
# ---------------------------------------------------------------------------

VTX_X_MIN, VTX_X_MAX = 48, 207     # biased half-res X frustum (maps to 320 px: 2*(bx-48))
VTX_Y_MIN, VTX_Y_MAX = 68, 187     # biased half-res Y frustum (maps to 240 px: 2*(by-68))
CULL_BACKFACE = 0
CULL_VISIBLE = 1
CULL_FRUSTUM = 2


def build_vtx_xform_kernel() -> list[int]:
    """Pass 1 (S5): 3D Y-rotation + screen translation + 4-bit Cohen-Sutherland frustum outcode.

    Dispatch: grid = (N_VERTS, 1).
    BASE0[4*tx + 0..2]: input signed int8 (x, y, z) model coordinates (byte 3 unused).
    BASE1[4*tx + 0..3]: output [bx_u8, by_u8, 0, outcode], where:
      bx = ((mul_q412(x*16, cos) + mul_q412(z*16, sin)) >> 4) + cx_bias
      by = y + cy_bias
      outcode = bit0(bx < 48) | bit1(bx > 207) | bit2(by < 68) | bit3(by > 187)
    Args: arg0 = cos (Q4.12 s16), arg1 = sin (Q4.12 s16), arg2 = cx_bias, arg3 = cy_bias.
    """
    p = [
        enc_ldi(1, 2),                   # 0  r1 = 2
        enc_alu(ALU_SHL, 0, 0, 1),       # 1  r0 = 4*tx
        enc_addi(2, 0, 1),               # 2  &y
        enc_ldg8(2, 0, 2),               # 3  r2 = y_u8
        enc_ldi(1, 8),                   # 4
        enc_alu(ALU_SHL, 2, 2, 1),       # 5
        enc_alu(ALU_SAR, 2, 2, 1),       # 6  r2 = y_s16
        enc_alu(ALU_ADD, 2, 2, 7),       # 7  r2 = by = y_s16 + cy_bias
        enc_addi(7, 0, 1),               # 8  r7 free
        enc_stg8(2, 1, 7),               # 9  BASE1[4*tx + 1] = by
        enc_ldi(3, 0),                   # 10 r3 = outcode = 0
        enc_ldi(1, VTX_Y_MIN),           # 11
        enc_cmp(CMP_LT, 2, 1),           # 12 by < Y_MIN?
        enc_br(BR_FALSE, 15),            # 13
        enc_addi(3, 3, 4),               # 14 bit 2 (top)
        enc_ldi(1, VTX_Y_MAX),           # 15
        enc_cmp(CMP_LT, 1, 2),           # 16 Y_MAX < by?
        enc_br(BR_FALSE, 19),            # 17
        enc_addi(3, 3, 8),               # 18 bit 3 (bottom)
        enc_ldg8(2, 0, 0),               # 19 r2 = x_u8
        enc_ldi(1, 8),                   # 20
        enc_alu(ALU_SHL, 2, 2, 1),       # 21
        enc_ldi(1, 4),                   # 22
        enc_alu(ALU_SAR, 2, 2, 1),       # 23 r2 = x_s11_4 (x_s8 * 16)
        enc_addi(7, 0, 2),               # 24 &z
        enc_ldg8(7, 0, 7),               # 25 r7 = z_u8
        enc_ldi(1, 8),                   # 26
        enc_alu(ALU_SHL, 7, 7, 1),       # 27
        enc_ldi(1, 4),                   # 28
        enc_alu(ALU_SAR, 7, 7, 1),       # 29 r7 = z_s11_4 (z_s8 * 16)
        enc_mul(2, 2, 4, q412=True),     # 30 r2 = x * cos (s11.4)
        enc_mul(7, 7, 5, q412=True),     # 31 r7 = z * sin (s11.4)
        enc_alu(ALU_ADD, 2, 2, 7),       # 32 r2 = rx (s11.4)
        enc_alu(ALU_SAR, 2, 2, 1),       # 33 r2 = rx (r1 == 4)
        enc_alu(ALU_ADD, 2, 2, 6),       # 34 r2 = bx = rx + cx_bias
        enc_stg8(2, 1, 0),               # 35 BASE1[4*tx + 0] = bx
        enc_ldi(1, VTX_X_MIN),           # 36
        enc_cmp(CMP_LT, 2, 1),           # 37 bx < X_MIN?
        enc_br(BR_FALSE, 40),            # 38
        enc_addi(3, 3, 1),               # 39 bit 0 (left)
        enc_ldi(1, VTX_X_MAX),           # 40
        enc_cmp(CMP_LT, 1, 2),           # 41 X_MAX < bx?
        enc_br(BR_FALSE, 44),            # 42
        enc_addi(3, 3, 2),               # 43 bit 1 (right)
        enc_addi(1, 0, 3),               # 44 &outcode
        enc_stg8(3, 1, 1),               # 45 BASE1[4*tx + 3] = outcode
        enc_exit(),                      # 46
    ]
    assert len(p) == 47
    return p


def build_tri_cull_kernel() -> list[int]:
    """Pass 2 (S5): Cohen-Sutherland 4-plane frustum reject + 2D signed-area backface cull.

    Dispatch: grid = (N_TRIS, 1).
    BASE0[12*tx + 0..11]: 3 transformed vertices [bx, by, _, outcode] from Pass 1.
    BASE1[tx]: CULL_VISIBLE (1), CULL_BACKFACE (0), or CULL_FRUSTUM (2).
    """
    p = [
        enc_ldi(7, 12),                  # 0
        enc_mul(1, 0, 7),                # 1  r1 = 12*tx
        enc_addi(7, 1, 3),               # 2  &oc0
        enc_ldg8(2, 0, 7),               # 3  r2 = oc0
        enc_addi(7, 1, 7),               # 4  &oc1
        enc_ldg8(3, 0, 7),               # 5  r3 = oc1
        enc_alu(ALU_AND, 2, 2, 3),       # 6  oc0 & oc1
        enc_addi(7, 1, 11),              # 7  &oc2
        enc_ldg8(3, 0, 7),               # 8  r3 = oc2
        enc_alu(ALU_AND, 2, 2, 3),       # 9  oc_all
        enc_ldi(3, 0),                   # 10
        enc_cmp(CMP_NE, 2, 3),           # 11 oc_all != 0?
        enc_br(BR_TRUE, 36),             # 12 -> FRUSTUM
        enc_ldg8(2, 0, 1),               # 13 r2 = x0
        enc_addi(1, 1, 1),               # 14
        enc_ldg8(3, 0, 1),               # 15 r3 = y0
        enc_addi(1, 1, 3),               # 16
        enc_ldg8(4, 0, 1),               # 17 r4 = x1
        enc_addi(1, 1, 1),               # 18
        enc_ldg8(5, 0, 1),               # 19 r5 = y1
        enc_addi(1, 1, 3),               # 20
        enc_ldg8(6, 0, 1),               # 21 r6 = x2
        enc_addi(1, 1, 1),               # 22
        enc_ldg8(7, 0, 1),               # 23 r7 = y2
        enc_alu(ALU_SUB, 4, 4, 2),       # 24 r4 = dx1 = x1 - x0
        enc_alu(ALU_SUB, 6, 6, 2),       # 25 r6 = dx2 = x2 - x0
        enc_alu(ALU_SUB, 5, 5, 3),       # 26 r5 = dy1 = y1 - y0
        enc_alu(ALU_SUB, 7, 7, 3),       # 27 r7 = dy2 = y2 - y0
        enc_mul(4, 4, 7),                # 28 r4 = dx1 * dy2
        enc_mul(5, 5, 6),                # 29 r5 = dy1 * dx2
        enc_alu(ALU_SUB, 4, 4, 5),       # 30 r4 = cross = dx1*dy2 - dy1*dx2
        enc_ldi(2, CULL_VISIBLE),        # 31 r2 = 1 (visible)
        enc_cmp(CMP_LT, 4, 2),           # 32 cross < 1 (signed)?
        enc_br(BR_FALSE, 37),            # 33 -> STORE (visible)
        enc_ldi(2, CULL_BACKFACE),       # 34 r2 = 0 (backface)
        enc_br(BR_ALWAYS, 37),           # 35 -> STORE
        enc_ldi(2, CULL_FRUSTUM),        # 36 FRUSTUM: r2 = 2
        enc_stg8(2, 1, 0),               # 37 STORE: BASE1[tx] = r2
        enc_exit(),                      # 38
    ]
    assert len(p) == 39
    return p


def vtx_xform_ref(verts: list[tuple[int, int, int]], cos_q412: int, sin_q412: int,
                  cx_bias: int = 128, cy_bias: int = 128) -> bytes:
    """Pure-Python reference for build_vtx_xform_kernel. verts = [(x_s8, y_s8, z_s8), ...]."""
    out = bytearray()
    c_s = _s16(cos_q412)
    s_s = _s16(sin_q412)
    cx_s = _s16(cx_bias)
    cy_s = _s16(cy_bias)
    for x, y, z in verts:
        xs = _s16(((x & 0xFF) << 8)) >> 4      # s8 * 16 (s11.4)
        zs = _s16(((z & 0xFF) << 8)) >> 4
        ys = _s16(((y & 0xFF) << 8)) >> 8
        rx = _s16((_s16((xs * c_s) >> 12) + _s16((zs * s_s) >> 12))) >> 4
        bx = _s16(rx + cx_s)
        by = _s16(ys + cy_s)
        oc = (1 if bx < VTX_X_MIN else 0) | (2 if bx > VTX_X_MAX else 0) | \
             (4 if by < VTX_Y_MIN else 0) | (8 if by > VTX_Y_MAX else 0)
        out += bytes((bx & 0xFF, by & 0xFF, 0, oc))
    return bytes(out)


def tri_cull_ref(xformed: bytes) -> bytes:
    """Pure-Python reference for build_tri_cull_kernel. xformed = 12 B per triangle."""
    assert len(xformed) % 12 == 0
    out = bytearray()
    for i in range(0, len(xformed), 12):
        x0, y0, _, oc0 = xformed[i:i + 4]
        x1, y1, _, oc1 = xformed[i + 4:i + 8]
        x2, y2, _, oc2 = xformed[i + 8:i + 12]
        if (oc0 & oc1 & oc2) != 0:
            out.append(CULL_FRUSTUM)
        else:
            cross = _s16(_s16((x1 - x0) * (y2 - y0)) - _s16((y1 - y0) * (x2 - x0)))
            out.append(CULL_VISIBLE if cross > 0 else CULL_BACKFACE)
    return bytes(out)


def prog_bytes(prog: list[int]) -> bytes:
    """Little-endian 16-bit instruction words (COMP_PDATA load order)."""
    return b"".join((w & 0xFFFF).to_bytes(2, "little") for w in prog)
