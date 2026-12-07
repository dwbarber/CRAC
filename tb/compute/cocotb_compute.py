import cocotb
from cocotb.triggers import FallingEdge, RisingEdge, Timer
from cracmodel import compute as cm
from cracmodel.csr import CSR


async def csr_rw(dut, we, addr, wdata=0):
    await FallingEdge(dut.clk_core)
    dut.csr_req.value = 1
    dut.csr_we.value = we
    dut.csr_addr.value = addr
    dut.csr_wdata.value = wdata & 0xFFFFFFFF
    await Timer(1, "ns")
    while not int(dut.csr_gnt.value):
        await FallingEdge(dut.clk_core)
        await Timer(1, "ns")
    await RisingEdge(dut.clk_core)
    await FallingEdge(dut.clk_core)
    dut.csr_req.value = 0
    while not int(dut.csr_rvalid.value):
        await FallingEdge(dut.clk_core)
    return int(dut.csr_rdata.value)


async def load_prog(dut, prog):
    await csr_rw(dut, 1, CSR["COMP_PIDX"], 0)
    for ins in prog:
        await csr_rw(dut, 1, CSR["COMP_PDATA"], ins)


@cocotb.test(timeout_time=50, timeout_unit="ms")
async def compute_mandelbrot_and_life(dut):
    """Run Mandelbrot (32x24) and Game of Life (8x8) on compute_core, plus measure LSU stall ratio."""
    dut.rst_n.value = 0
    dut.csr_req.value = 0
    dut.csr_we.value = 0
    dut.csr_addr.value = 0
    dut.csr_wdata.value = 0
    dut.dump_pulse.value = 0
    await Timer(200, "ns")
    dut.rst_n.value = 1
    while not int(dut.mem_ready.value):
        await Timer(1, "us")

    await csr_rw(dut, 1, CSR["IRQ_EXT_EN"], 0x4)  # enable compute done IRQ (bit 2)

    # 1. Mandelbrot 32x24 -> 0x1040000 (768 bytes)
    w, h = 32, 24
    x0 = (-2 * 4096) & 0xFFFF
    y0 = (-int(1.2 * 4096)) & 0xFFFF
    dx = (3 * 4096) // w
    dy = (int(2.4 * 4096)) // h
    await load_prog(dut, cm.build_mandelbrot_kernel())
    await csr_rw(dut, 1, CSR["COMP_GRID"], (h << 16) | w)
    await csr_rw(dut, 1, CSR["COMP_BASE0"], 0x1040000)
    await csr_rw(dut, 1, CSR["COMP_BASE1"], 0x1040000)
    await csr_rw(dut, 1, CSR["COMP_ARG01"], (y0 << 16) | x0)
    await csr_rw(dut, 1, CSR["COMP_ARG23"], (dy << 16) | dx)
    await csr_rw(dut, 1, CSR["COMP_CTRL"], 0x1)  # go

    for _ in range(3000):
        if int(dut.irq.value):
            break
        await Timer(10, "us")
    assert int(dut.irq.value) == 1, "expected Mandelbrot compute done IRQ"
    await csr_rw(dut, 1, CSR["COMP_CTRL"], 0x4)       # W1C done
    await csr_rw(dut, 1, CSR["IRQ_EXT_STATUS"], 0x4)  # W1C IRQ

    # 2. Conway's Game of Life 8x8: BASE0=0x1048000 -> BASE1=0x1049000 (with perf counters on!)
    await load_prog(dut, cm.build_life_kernel())
    await csr_rw(dut, 1, CSR["COMP_GRID"], (8 << 16) | 8)
    await csr_rw(dut, 1, CSR["COMP_BASE0"], 0x1048000)
    await csr_rw(dut, 1, CSR["COMP_BASE1"], 0x1049000)
    await csr_rw(dut, 1, CSR["COMP_ARG01"], 0)
    await csr_rw(dut, 1, CSR["COMP_ARG23"], 0)
    await csr_rw(dut, 1, CSR["PERF_CTRL"], 0x3)  # en=1 + clear
    await csr_rw(dut, 1, CSR["COMP_CTRL"], 0x1)  # go

    for _ in range(3000):
        if int(dut.irq.value):
            break
        await Timer(10, "us")
    assert int(dut.irq.value) == 1, "expected Life compute done IRQ"
    stall = await csr_rw(dut, 0, CSR["PERF_TEX_STALL"])
    busy_c = await csr_rw(dut, 0, CSR["PERF_SHADER_BUSY"])
    dut._log.info(f"Life 8x8 perf [sim]: comp_busy={busy_c} cyc, lsu_stall={stall} cyc ({100.0*stall/max(1,busy_c):.1f}%)")
    assert busy_c > 0 and stall > 0

    await FallingEdge(dut.clk_core)
    dut.dump_pulse.value = 1
    await RisingEdge(dut.clk_core)
    await FallingEdge(dut.clk_core)
    dut.dump_pulse.value = 0
    await Timer(100, "ns")


async def p3_write(dut, addr, data: bytes):
    data = data + b"\x00" * ((-len(data)) % 4)
    await csr_rw(dut, 1, CSR["PORT3_ADDR"], addr)
    for i in range(0, len(data), 4):
        w = int.from_bytes(data[i:i + 4], "little")
        await csr_rw(dut, 1, CSR["PORT3_WDATA"], w)
    await csr_rw(dut, 1, CSR["PORT3_CTRL"], 1)  # flush write-combine buffer
    while (await csr_rw(dut, 0, CSR["PORT3_CTRL"])) & 2:
        await Timer(100, "ns")


async def p3_read(dut, addr, nbytes: int) -> bytes:
    await csr_rw(dut, 1, CSR["PORT3_ADDR"], addr)
    out = bytearray()
    for _ in range((nbytes + 3) // 4):
        w = await csr_rw(dut, 0, CSR["PORT3_RDATA"])
        out += w.to_bytes(4, "little")
    return bytes(out[:nbytes])


@cocotb.test(timeout_time=30, timeout_unit="ms")
async def compute_vtx_cull_pass(dut):
    """S5: run compute vertex-transform + backface/frustum culling kernels on compute_core RTL."""
    import json

    with open("vtx_cull_in.json") as f:
        cfg = json.load(f)
    in_bytes = bytes.fromhex(cfg["in_hex"])
    n_verts = cfg["n_verts"]
    n_tris = cfg["n_tris"]
    cos_q, sin_q, cx, cy = cfg["cos"], cfg["sin"], cfg["cx"], cfg["cy"]

    dut.rst_n.value = 0
    dut.csr_req.value = 0
    dut.csr_we.value = 0
    dut.csr_addr.value = 0
    dut.csr_wdata.value = 0
    dut.dump_pulse.value = 0
    await Timer(200, "ns")
    dut.rst_n.value = 1
    while not int(dut.mem_ready.value):
        await Timer(1, "us")

    await csr_rw(dut, 1, CSR["IRQ_EXT_EN"], 0x4)
    in_addr, xform_addr, flags_addr = 0x1050000, 0x1050200, 0x1050400
    await p3_write(dut, in_addr, in_bytes)
    # Zero output buffers (qspi_fake starts X in tb_compute, and xform leaves byte +2 untouched)
    await p3_write(dut, xform_addr, bytes(4 * n_verts))
    await p3_write(dut, flags_addr, bytes((n_tris + 3) & ~3))

    # Pass 1: vertex transform + 4-bit Cohen-Sutherland outcode
    await load_prog(dut, cm.build_vtx_xform_kernel())
    await csr_rw(dut, 1, CSR["COMP_GRID"], (1 << 16) | n_verts)
    await csr_rw(dut, 1, CSR["COMP_BASE0"], in_addr)
    await csr_rw(dut, 1, CSR["COMP_BASE1"], xform_addr)
    await csr_rw(dut, 1, CSR["COMP_ARG01"], ((sin_q & 0xFFFF) << 16) | (cos_q & 0xFFFF))
    await csr_rw(dut, 1, CSR["COMP_ARG23"], ((cy & 0xFFFF) << 16) | (cx & 0xFFFF))
    await csr_rw(dut, 1, CSR["COMP_CTRL"], 0x1)
    for _ in range(3000):
        if int(dut.irq.value):
            break
        await Timer(10, "us")
    assert int(dut.irq.value) == 1, "Pass 1 (vtx_xform) compute IRQ timeout"
    await csr_rw(dut, 1, CSR["COMP_CTRL"], 0x4)
    await csr_rw(dut, 1, CSR["IRQ_EXT_STATUS"], 0x4)

    # Pass 2: frustum + backface culling
    await load_prog(dut, cm.build_tri_cull_kernel())
    await csr_rw(dut, 1, CSR["COMP_GRID"], (1 << 16) | n_tris)
    await csr_rw(dut, 1, CSR["COMP_BASE0"], xform_addr)
    await csr_rw(dut, 1, CSR["COMP_BASE1"], flags_addr)
    await csr_rw(dut, 1, CSR["COMP_ARG01"], 0)
    await csr_rw(dut, 1, CSR["COMP_ARG23"], 0)
    await csr_rw(dut, 1, CSR["COMP_CTRL"], 0x1)
    for _ in range(3000):
        if int(dut.irq.value):
            break
        await Timer(10, "us")
    assert int(dut.irq.value) == 1, "Pass 2 (tri_cull) compute IRQ timeout"
    await csr_rw(dut, 1, CSR["COMP_CTRL"], 0x4)
    await csr_rw(dut, 1, CSR["IRQ_EXT_STATUS"], 0x4)

    got_xform = await p3_read(dut, xform_addr, 4 * n_verts)
    got_flags = await p3_read(dut, flags_addr, n_tris)
    with open("vtx_cull_out.json", "w") as f:
        json.dump({"xform_hex": got_xform.hex(), "flags_hex": got_flags.hex()}, f)
