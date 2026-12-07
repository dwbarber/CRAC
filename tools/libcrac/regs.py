"""CSR names -> byte offsets: model/cracmodel/csr.py plus the FPGA-only bridge/raw/soak registers."""
import sys
from pathlib import Path
_REPO = Path(__file__).resolve().parents[2]
if str(_REPO / "model") not in sys.path:
    sys.path.insert(0, str(_REPO / "model"))
from cracmodel.csr import CSR, CRAC_ID                         # noqa: E402

EXTRA = {"ID_FLASH": 0x030, "ID_RAM": 0x034, "FLASH_SR": 0x038, "RAW_OP": 0x104, "RAW_ADDR": 0x108,
         "RAW_TX": 0x10C, "RAW_RX": 0x110, "SOAK_CTRL": 0x300, "SOAK_BASE": 0x304, "SOAK_SIZE": 0x308,
         "SOAK_BURST": 0x30C, "SOAK_PASSES": 0x310, "SOAK_ERRORS": 0x314, "SOAK_FIRST_ERR": 0x318,
         "MIP_CTRL": 0x3A0}
REGS = {**EXTRA, **CSR}
CSR_SPACE = 0x1000                                             # 12-bit CSR byte address

def addr_of(a) -> int:
    """Register name (case-insensitive) or integer byte offset -> checked word-aligned offset."""
    if isinstance(a, str):
        key = a.upper()
        if key not in REGS:
            raise KeyError(f"unknown CSR '{a}'")
        a = REGS[key]
    if not 0 <= a < CSR_SPACE or a & 3:
        raise ValueError(f"CSR address 0x{a:X} not a word offset in 0..0x{CSR_SPACE - 1:X}")
    return a
