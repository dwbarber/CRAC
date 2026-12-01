"""crac_pkg.sv (RTL) and cracmodel (Python) must agree on the frozen record and CSR map."""
import re
from common.run import REPO
from cracmodel.csr import CSR, CRAC_ID
from cracmodel import record

PKG = (REPO / "rtl/pkg/crac_pkg.sv").read_text()
MEM = (REPO / "rtl/pkg/crac_mem_pkg.sv").read_text()

def sv_param(name):
    m = re.search(rf"\b{name}\s*=\s*(\d+)'h([0-9A-Fa-f_]+)", PKG)
    assert m, name
    return int(m.group(2).replace("_", ""), 16)

def test_csr_offsets_match():
    sv = {m.group(1): int(m.group(2), 16) for m in re.finditer(r"CSR_(\w+)\s*=\s*12'h([0-9A-Fa-f]+)", PKG)}
    assert sv == CSR
    assert sv_param("CRAC_ID") == CRAC_ID

def test_record_header_layout_matches_struct():
    # Field order/width in rec_hdr_t, MSB first, must produce the same bit positions as record.Header.
    body = re.search(r"typedef struct packed \{(.*?)\} rec_hdr_t;", PKG, re.S).group(1)
    widths = []
    for line in body.splitlines():
        line = line.split("//")[0].strip()
        if not line:
            continue
        m = re.match(r"(rec_op_e|logic(?:\s*\[(\d+):0\])?)\s+(\w+);", line)
        widths.append((m.group(3), 4 if m.group(1) == "rec_op_e" else int(m.group(2) or 0) + 1))
    assert sum(w for _, w in widths) == 32
    lsb, pos = 32, {}
    for n, w in widths:
        lsb -= w; pos[n] = lsb
    probe = {"op": 28, "pal_base": 24, "ramp_log2": 22, "has_uv": 21, "gouraud": 20, "z_test": 19,
             "z_write": 18, "dither": 17, "shader": 16, "cull_back": 15, "tri_id": 0}
    for n, b in probe.items():
        assert pos[n] == b, n
        h = record.Header(op=0, z_test=False, z_write=False)
        setattr(h, n, 1)
        assert h.word() == 1 << b, n

def test_op_codes_match():
    for name, val in [("OP_NOP", record.OP_NOP), ("OP_TRI", record.OP_TRI),
                      ("OP_END_FRAME", record.OP_END_FRAME), ("OP_END_ANIM", record.OP_END_ANIM)]:
        assert int(re.search(rf"{name}\s*=\s*4'd(\d+)", PKG).group(1)) == val

def test_default_palette_matches_model():
    from cracmodel.display import palette_packed
    m = re.search(r"PALETTE_DEFAULT\s*=\s*96'h([0-9A-Fa-f_]+)", PKG)
    assert int(m.group(1).replace("_", ""), 16) == palette_packed()

# ---------------------------------------------------------------- crac_mem_pkg vs the Python side
def mem_param(name):
    m = re.search(rf"\b{name}\s*=\s*(?:(\d+)'h([0-9A-Fa-f_]+)|(\d+))\s*[;,]", MEM)
    assert m, name
    return int(m.group(2).replace("_", ""), 16) if m.group(2) else int(m.group(3))

def test_mem_map_matches_tools_and_model():
    import sys
    sys.path.insert(0, str(REPO / "tools"))
    import crac_uart
    from cracmodel import image, geom
    assert mem_param("MEM_RAMA_BASE") == crac_uart.RAMA and mem_param("MEM_RAMB_BASE") == crac_uart.RAMB
    assert mem_param("MODEL_MAX_BYTES") == image.MAX_PAYLOAD
    assert mem_param("IMG_MAGIC").to_bytes(4, "little") == image.MAGIC
    assert mem_param("IMG_VERSION") == image.VERSION and mem_param("IMG_HDR_BYTES") == 64

def test_model_triangle_layout_matches_model():
    """Field offsets in crac_mem_pkg = where image.model_bytes() puts them (and geom.py reads them)."""
    from cracmodel import image, bake
    import struct
    t = image.model_bytes(bake.torus(nu=4, nv=3), scale=1.0, pal_base=5, ramp_log2=2, gouraud=True,
                          dither=True, shader=True, two_sided=True)[:32]
    assert mem_param("MT_BYTES") == len(t) == 32 and 1 << mem_param("MT_LOG2") == 32
    v0 = struct.unpack_from("<hhh", t, mem_param("MT_V0"))
    assert v0 == struct.unpack_from("<hhh", t, 0)
    a0, a1 = t[mem_param("MT_ATTR0")], t[mem_param("MT_ATTR1")]
    assert a0 & 15 == 5 and (a0 >> 4) & 3 == 2
    assert (a0 >> mem_param("MT_A0_GOURAUD")) & 1 and (a0 >> mem_param("MT_A0_DITHER")) & 1
    assert (a1 >> mem_param("MT_A1_SHADER")) & 1 and (a1 >> mem_param("MT_A1_TWO_SIDED")) & 1
    assert mem_param("MT_N0") == 18                       # geom.py: n at 18 + 3k + c
    assert mem_param("MT_MAX_TRIS") == 4095

def test_psram_map_values():
    assert mem_param("FB_STRIDE_LOG2") == 8 and mem_param("Z_STRIDE_LOG2") == 9
    assert "MEM_RAMA_BASE + 25'h4_0000" in MEM and "TRI_DEFAULT" not in PKG   # one home only
