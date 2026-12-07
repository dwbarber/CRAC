; Wave: scrolling diagonal stripes ((x + y + frame) >> 3) & 1 XORed onto shade.
        x     r1
        y     r2
        add   r1, r2
        frame r2
        add   r1, r2
        shr   r1, 3         ; r1 >>= 3
        lo    1             ; r0 = 1
        and   r1, r0
        shade r3
        xor   r3, r1
        out   r3
