; Pattern: shade XOR a 4-px checker (bit 2 of x ^ y).
        mov   r1, x
        mov   r2, y
        xor   r1, r2
        shr   r1, 2         ; r1 >>= 2
        lo    1             ; r0 = 1
        and   r1, r0
        shade r3
        xor   r3, r1
        out   r3
