; 4 bpp texel shaded by Gouraud: keep the ramp (texel[3:2]),
; brightness = (texel[1:0] + shade[1:0]) >> 1.
        tex   r1            ; r1[3:0] = texel
        mov   r2, r1
        lo    12            ; r0 = 0x0C (ramp mask)
        and   r2, r0        ; texel & 0xC
        lo    3             ; r0 = 0x03 (level mask)
        and   r1, r0        ; texel & 3
        shade r3
        and   r3, r0        ; shade & 3
        add   r1, r3        ; 0..6
        shr   r1            ; 0..3
        or    r2, r1
        out   r2
