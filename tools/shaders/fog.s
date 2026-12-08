; Fog by Z: pixels with z8 >= 0x90 drop to the darkest entry of their 4-level ramp.
        z8    r1            ; r1 = z8
        hi    9             ; r0 = 0x90
        mlt   r1            ; mask = r1 < r0  (near)
        shade r2            ; r2 = shade
        shade r3            ; r3 = shade
        lo    12            ; r0 = 0x9C (low nibble 1100 = ramp-base mask)
        and   r3, r0        ; r3 = ramp base
        sel   r2, r3        ; r2 = mask ? r2 : r3
        out   r2
