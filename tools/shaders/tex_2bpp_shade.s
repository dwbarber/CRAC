; 2 bpp texel picks the 4-level palette ramp (texel[1:0] << 2); 2-bit Gouraud shade picks brightness.
        tex   r1            ; r1[3:0] = texel
        shl   r1, 2         ; texel[1:0] << 2
        shade r2
        lo    3             ; r0 = 0x03
        and   r2, r0        ; shade[1:0]
        or    r1, r2
        out   r1
