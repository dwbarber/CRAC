; Z-bands: animated depth contours ((z8 + frame) >> 4) & 1 XORed onto shade.
        z8    r1
        frame r2
        add   r1, r2
        shr4  r1
        lo    1             ; r0 = 1
        and   r1, r0
        shade r3
        xor   r3, r1
        out   r3
