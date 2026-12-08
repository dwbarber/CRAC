"""Dual QSPI PSRAM bus study (M-bus2, feeds addon/05-psram-bus2).

Models splitting CRAC's memory ports across two independent APS6404L QSPI buses:
  - Bus 0 (RAM A): scanout (P0) + raster FB/Z (P1)
  - Bus 1 (RAM B): geometry/walker (P2) + port3/client_mux (P3: copy, MAC, RT, cmd) + texels (P4)

Compares single-bus vs dual-bus frame render time, throughput speedup, and scanout FIFO slack
under both pure 3D textured frames and concurrent DMA/compute load.
"""
from . import memsim, psram


def make_synthetic_frame_ops(ntris=48, spans_per_tri=18, textured=True):
    """Build representative P1 (raster), P2 (geom), and P4 (texel) request streams."""
    p1_ops, p2_ops, p4_ops = [], [], []
    fb_base, z_base, mod_base, tex_base = 0x1010000, 0x1020000, 0x1040000, 0x1080000
    for k in range(ntris):
        # Geometry reads 48 B textured triangle record (or 32 B)
        p2_ops.append((40, False, mod_base + k * 48, 48))
        for s in range(spans_per_tri):
            y = (k * 3 + s) % 240
            x = (s * 16) % 304
            # Raster: Z read (16 B), Z write (16 B), color write (8 B)
            p1_ops.append((25, False, z_base + (y << 9) + x, 16))
            if textured:
                # 4x4 tiled cache: ~1.5 misses/span (8 B each) vs uncached 16x1 B
                p4_ops.append((12, False, tex_base + ((k * 17 + s * 3) & 0x3FFF) * 8, 8))
            p1_ops.append((8, True, z_base + (y << 9) + x, 16))
            p1_ops.append((6, True, fb_base + (y << 8) + (x >> 1), 8))
    return p1_ops, p2_ops, p4_ops


def run_single_bus(p1_ops, p2_ops, p4_ops, dma_load=False, sck_div=1, policy="rtl"):
    vs_period = psram.vsync_period_clocks()
    vs = [int(i * vs_period) for i in range(6)]
    scan = memsim.Scanout(vs, sck_div=sck_div)
    procs_p1 = [memsim.Proc("raster", memsim.chain(p1_ops), main=True)]
    procs_p2 = [memsim.Proc("geom", memsim.chain(p2_ops), main=True)]
    procs_p4 = [memsim.Proc("tex", memsim.chain(p4_ops), main=True)]
    ports = [
        memsim.Port(1, "raster", procs_p1),
        memsim.Port(2, "geom", procs_p2),
        memsim.Port(4, "tex", procs_p4),
    ]
    if dma_load:
        dma = memsim.Proc("dma", memsim.saturating(False, 0x10A0000, 32, think=4), main=False)
        ports.append(memsim.Port(3, "client_mux", [dma]))
    bus = memsim.Bus(ports, scanout=scan, policy=policy, sck_div=sck_div)
    for port in ports:
        for pr in port.procs:
            bus.start(pr, None)
    t_end = bus.run()
    return dict(
        cycles=t_end,
        fps=psram.F_CORE_FPGA_MHZ * 1e6 / t_end if t_end else 0.0,
        underruns=scan.underruns,
        min_slack=scan.min_slack,
        bus0_util=bus.busy / t_end if t_end else 0.0,
        bus1_util=0.0,
    )


def run_dual_bus(p1_ops, p2_ops, p4_ops, dma_load=False, sck_div=1, policy="rtl"):
    """Bus 0 serves scanout + raster; Bus 1 serves geom + tex + client_mux concurrently."""
    vs_period = psram.vsync_period_clocks()
    vs = [int(i * vs_period) for i in range(6)]
    scan = memsim.Scanout(vs, sck_div=sck_div)

    p1 = memsim.Proc("raster", memsim.chain(p1_ops), main=True)
    bus0 = memsim.Bus([memsim.Port(1, "raster", [p1])], scanout=scan, policy=policy, sck_div=sck_div)
    bus0.start(p1, None)
    t0 = bus0.run()

    p2 = memsim.Proc("geom", memsim.chain(p2_ops), main=True)
    p4 = memsim.Proc("tex", memsim.chain(p4_ops), main=True)
    b1_ports = [memsim.Port(1, "geom", [p2]), memsim.Port(2, "tex", [p4])]
    if dma_load:
        dma = memsim.Proc("dma", memsim.saturating(False, 0x20A0000, 32, think=4), main=False)
        b1_ports.append(memsim.Port(3, "client_mux", [dma]))
    bus1 = memsim.Bus(b1_ports, scanout=None, policy=policy, sck_div=sck_div)
    for port in b1_ports:
        for pr in port.procs:
            bus1.start(pr, None)
    t1 = bus1.run()

    t_end = max(t0, t1)
    return dict(
        cycles=t_end,
        fps=psram.F_CORE_FPGA_MHZ * 1e6 / t_end if t_end else 0.0,
        underruns=scan.underruns,
        min_slack=scan.min_slack,
        bus0_cycles=t0,
        bus1_cycles=t1,
        bus0_util=bus0.busy / t0 if t0 else 0.0,
        bus1_util=bus1.busy / t1 if t1 else 0.0,
    )


def run_study():
    results = {}
    for label, dma in [("textured_3d", False), ("textured_3d_plus_dma", True)]:
        p1, p2, p4 = make_synthetic_frame_ops(ntris=64, spans_per_tri=20, textured=True)
        r1 = run_single_bus(p1, p2, p4, dma_load=dma)
        r2 = run_dual_bus(p1, p2, p4, dma_load=dma)
        results[label] = dict(
            single=r1,
            dual=r2,
            speedup=r1["cycles"] / r2["cycles"] if r2["cycles"] else 1.0,
        )
    return results
