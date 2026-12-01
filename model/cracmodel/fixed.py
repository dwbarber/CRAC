"""Fixed-point helpers: XY s11.4, Z u0.16, I u0.8, UV u8.8."""

def to_fixed(v: float, frac: int, bits: int, signed: bool) -> int:
    """Round-to-nearest, saturate, return as an unsigned bit pattern of width `bits`."""
    q = int(round(v * (1 << frac)))
    lo, hi = (-(1 << (bits - 1)), (1 << (bits - 1)) - 1) if signed else (0, (1 << bits) - 1)
    q = max(lo, min(hi, q))
    return q & ((1 << bits) - 1)

def from_fixed(q: int, frac: int, bits: int, signed: bool) -> float:
    q &= (1 << bits) - 1
    if signed and q >> (bits - 1):
        q -= 1 << bits
    return q / (1 << frac)

def s11_4(v: float) -> int: return to_fixed(v, 4, 16, True)
def u0_16(v: float) -> int: return to_fixed(v, 16, 16, False)
def u0_8(v: float) -> int:  return to_fixed(v, 8, 8, False)
def u8_8(v: float) -> int:  return to_fixed(v, 8, 16, False)
