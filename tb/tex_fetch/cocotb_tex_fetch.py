import math
from pathlib import Path
import cocotb
from cocotb.triggers import RisingEdge, Timer
from cracmodel import fixed, raster, record


def _quad_uv_stream(angle_deg, size=48.0, uv_scale=48.0):
    rad = math.radians(angle_deg)
    ca, sa = math.cos(rad), math.sin(rad)
    cx, cy = 80.0, 80.0
    corners = [
        (-size / 2, -size / 2, 0, 0),
        (size / 2, -size / 2, uv_scale, 0),
        (size / 2, size / 2, uv_scale, uv_scale),
        (-size / 2, size / 2, 0, uv_scale),
    ]
    vs = []
    for x, y, u, v in corners:
        rx = cx + x * ca - y * sa
        ry = cy + x * sa + y * ca
        vs.append(
            record.Vertex(
                fixed.s11_4(rx), fixed.s11_4(ry), fixed.u0_16(0.5), 255,
                int(round(u * 256)) & 0xFFFF, int(round(v * 256)) & 0xFFFF,
            )
        )
    h = record.Header(pal_base=0, has_uv=True, shader=True, z_test=False, z_write=False, cull_back=False)
    stream = []
    for tri in ([vs[0], vs[1], vs[2]], [vs[0], vs[2], vs[3]]):
        s = raster.setup(h, tri)
        for y in range(s["ymin"], s["ymax"] + 1):
            for x in range(s["xmin"], s["xmax"] + 1):
                dx, dy = x - s["xmin"], y - s["ymin"]
                if all(e0 + dx * sx + dy * sy >= 0 for e0, sx, sy in s["edges"]):
                    uo, ugx, ugy = s["u"]
                    vo, vgx, vgy = s["v"]
                    u8 = max(0, min(65535, (uo + dx * ugx + dy * ugy) >> raster.F)) >> 8
                    v8 = max(0, min(65535, (vo + dx * vgx + dy * vgy) >> raster.F)) >> 8
                    stream.append((u8, v8))
    return stream


async def _run_stream(dut, uv_stream, linear_tex, tiled_en, tex_base):
    dut.tiled_en.value = 1 if tiled_en else 0
    dut.tex_base.value = tex_base
    dut.frame_clear.value = 1
    dut.req_valid.value = 0
    await RisingEdge(dut.clk)
    await Timer(1, "ns")
    dut.frame_clear.value = 0

    c0 = int(dut.cyc_cnt.value)
    r0 = int(dut.mem_reqs.value)
    for u, v in uv_stream:
        dut.req_u.value = u
        dut.req_v.value = v
        dut.req_valid.value = 1
        await RisingEdge(dut.clk)
        await Timer(1, "ns")
        dut.req_valid.value = 0
        while not int(dut.resp_valid.value):
            await RisingEdge(dut.clk)
            await Timer(1, "ns")
        got = int(dut.texel_data.value)
        b = linear_tex[(v << 7) | (u >> 1)]
        want = (b >> ((u & 1) * 4)) & 0xF
        assert got == want, f"tiled={tiled_en} (u={u},v={v}): got {got:#x} != want {want:#x}"
    return int(dut.cyc_cnt.value) - c0, int(dut.mem_reqs.value) - r0


@cocotb.test(timeout_time=50, timeout_unit="ms")
async def tex_cache_rotated_speedup(dut):
    """4x4 tiled block cache is bit-exact and faster than linear uncached on 0/30/45/60 deg quads."""
    linear_tex = bytes((i * 53 + 17) & 0xFF for i in range(32768))
    dut.rst_n.value = 0
    dut.frame_clear.value = 0
    dut.tiled_en.value = 0
    dut.req_valid.value = 0
    dut.tex_base.value = 0x1000000
    dut.req_u.value = 0
    dut.req_v.value = 0
    for _ in range(3):
        await RisingEdge(dut.clk)
    dut.rst_n.value = 1
    await RisingEdge(dut.clk)

    for ang in (0, 30, 45, 60):
        stream = _quad_uv_stream(ang)
        cyc_lin, req_lin = await _run_stream(dut, stream, linear_tex, tiled_en=False, tex_base=0x1000000)
        cyc_til, req_til = await _run_stream(dut, stream, linear_tex, tiled_en=True, tex_base=0x1008000)
        speedup = cyc_lin / cyc_til
        dut._log.info(
            f"angle={ang:2d} deg: linear {cyc_lin} clk ({req_lin} reqs) -> "
            f"tiled4x4 {cyc_til} clk ({req_til} reqs), speedup={speedup:.2f}x"
        )
        min_sp = 1.15 if ang == 0 else 1.4
        assert speedup > min_sp, f"angle={ang} deg: expected >{min_sp}x speedup, got {speedup:.2f}x"
