"""Arbiter and render performance models for scanout vs GPU/texture PSRAM traffic."""
# Pixel-clock-accurate scanout FIFO vs GPU-burst arbiter model.
# 640x480@60 raster (800x525), 320x240 4bpp source, each source line fetched twice, no line buffer.
# Time step = 1 SCK clock. pix clock = 25 MHz.
def sim(sck_mhz, chunk, wm, gpu_cap, fifo=64, frames=2, gpu_kind='mix', rd_ovh=16, wr_ovh=10):
    spp = sck_mhz/25.0
    H,V=800,525
    total=int(H*V*frames*spp)
    level=0.0; minlvl=1e9; underrun=0
    busy=0; mode=None
    gpu_clk=0; gpu_bytes=0; so_clk=0; toggle=0
    deliver=[]; cur_line=-1; fetched=0; maxcs=0
    start_off=int(480*H*spp)
    for t in range(start_off, start_off+total):
        pt = t/spp
        x = int(pt)%H; y=(int(pt)//H)%V
        active = (x<640 and y<480)
        if active and (int(pt)%4==0) and (int(pt)!=int((t-1)/spp)):
            level-=1
            if level<0: underrun+=1
            if fetched<160 or deliver: minlvl=min(minlvl,level)
        fl = y if x<640 else (y+1)%V
        if fl!=cur_line:
            cur_line=fl; fetched=0
        want = (cur_line<480) and fetched<160
        if busy>0:
            busy-=1
            if mode=='so':
                so_clk+=1
                if deliver and deliver[0]==busy:
                    deliver.pop(0); level+=1
            else: gpu_clk+=1
            continue
        if want and level<=wm and (fifo-level)>=min(chunk,160-fetched):
            n=min(chunk,160-fetched)
            dur=rd_ovh+2*n
            deliver=[dur-(14+2*(i+1)) for i in range(n)]
            busy=dur; mode='so'; fetched+=n; maxcs=max(maxcs,dur-2)
        else:
            k=toggle%3; toggle+=1
            if gpu_kind=='read': k=0
            dur = (rd_ovh if k==0 else wr_ovh) + 2*gpu_cap
            busy=dur; mode='gpu'; gpu_bytes+=gpu_cap; maxcs=max(maxcs,dur-2)
    return dict(min_level=minlvl, underruns=underrun, gpu_share=gpu_clk/total,
                so_share=so_clk/total, max_cs_us=maxcs/sck_mhz)


import math
def frame(ntri, frags, cap, packed=False, tinygpu=False):
    clear = (115200 // cap) * (2 * cap + 10)            # colour 38,400 B + Z 76,800 B
    A = frags / ntri; h = math.sqrt(2 * A); w = A / h   # rows and mean row width of a triangle
    if tinygpu: raster = ntri * (h * (2 * w) / 4) * 70
    else:       raster = ntri * h * ((26 if packed else 52) + 6 * w)
    return clear + raster + ntri * 48                   # + triangle fetch
gpu_clk_per_s = {25: 0.434 * 25e6, 50: 0.763 * 50e6}    # from the arbiter model; cap 32 / 64 B
# fps = gpu_clk_per_s / frame(...), times 0.85 for the low end


# ---------------------------------------------------------------- Stage B models (B0)
def sim_stage_b(sck_mhz, chunk, wm, gpu_cap, fifo=64, frames=2, tex_frac=0.0,
                tex_read_clks=18, mean_span=9, rd_ovh=16, wr_ovh=10):
    """Clock-accurate scanout FIFO vs Stage B GPU arbiter model (with 1-byte texel reads).
    Mixes span bursts (Z/C read/write of mean_span bytes) with texel 1-byte reads (dur = tex_read_clks)
    according to tex_frac (0.0..1.0).
    """
    spp = sck_mhz / 25.0
    H, V = 800, 525
    total = int(H * V * frames * spp)
    level = 0.0; minlvl = 1e9; underrun = 0
    busy = 0; mode = None
    gpu_clk = 0; tex_clk = 0; tex_reads = 0; so_clk = 0; toggle = 0
    deliver = []; cur_line = -1; fetched = 0; maxcs = 0
    start_off = int(480 * H * spp)
    # Schedule ~tex_frac * mean_span texel reads per 4-burst span cycle (~2.5 bursts avg per span).
    span_ops = 4
    span_tex_quota = tex_frac * mean_span
    tex_acc = 0.0
    span_phase = 0
    for t in range(start_off, start_off + total):
        pt = t / spp
        x = int(pt) % H; y = (int(pt) // H) % V
        active = (x < 640 and y < 480)
        if active and (int(pt) % 4 == 0) and (int(pt) != int((t - 1) / spp)):
            level -= 1
            if level < 0: underrun += 1
            if fetched < 160 or deliver: minlvl = min(minlvl, level)
        fl = y if x < 640 else (y + 1) % V
        if fl != cur_line:
            cur_line = fl; fetched = 0
        want = (cur_line < 480) and fetched < 160
        if busy > 0:
            busy -= 1
            if mode == 'so':
                so_clk += 1
                if deliver and deliver[0] == busy:
                    deliver.pop(0); level += 1
            else:
                gpu_clk += 1
                if mode == 'tex':
                    tex_clk += 1
            continue
        if want and level <= wm and (fifo - level) >= min(chunk, 160 - fetched):
            n = min(chunk, 160 - fetched)
            dur = rd_ovh + 2 * n
            deliver = [dur - (14 + 2 * (i + 1)) for i in range(n)]
            busy = dur; mode = 'so'; fetched += n; maxcs = max(maxcs, dur - 2)
        else:
            if tex_acc >= 1.0:
                tex_acc -= 1.0
                dur = tex_read_clks
                busy = dur; mode = 'tex'; tex_reads += 1; maxcs = max(maxcs, dur - 2)
            else:
                k = toggle % 3; toggle += 1
                if tex_frac <= 0.0:
                    dur = (rd_ovh if k == 0 else wr_ovh) + 2 * gpu_cap
                else:
                    # Realistic span traffic: mix full gpu_cap bursts (clear/tri fetch) & span reads/writes
                    n = gpu_cap if (toggle % 5 == 0) else min(gpu_cap, mean_span)
                    dur = (rd_ovh if k == 0 else wr_ovh) + 2 * n
                busy = dur; mode = 'gpu'; maxcs = max(maxcs, dur - 2)
                span_phase += 1
                if span_phase >= span_ops:
                    span_phase = 0
                    tex_acc += span_tex_quota
    return dict(
        min_level=minlvl,
        underruns=underrun,
        gpu_share=gpu_clk / total,
        tex_share=tex_clk / total,
        so_share=so_clk / total,
        tex_reads=tex_reads,
        max_cs_us=maxcs / sck_mhz,
    )


def tri_fetch_clks(tri_bytes, cap, rd_ovh=16):
    """Exact QPI read clocks for fetching one model triangle, splitting at burst cap."""
    nbursts = (tri_bytes + cap - 1) // cap
    return nbursts * rd_ovh + 2 * tri_bytes


def frame_stage_b(ntri, frags, cap, tex_frac=0.0, bpp=4, miss_rate=1.0,
                  tri_bytes=32, n_objs=1, tex_read_clks=18,
                  rd_ovh=16, wr_ovh=10, clear_z=True, sck_mhz=None, gpu_share=None):
    """Stage B SCK-clock & fps model extending Stage A `frame()`.
    Counts framebuffer/Z clear, raster span ops, model triangle fetch, object table fetch (32 B/obj),
    and per-pixel single-byte texel reads (non-burstable, ~18 SCK clocks per cache miss).
    """
    if sck_mhz is None:
        sck_mhz = 25 if cap <= 32 else 50
    if gpu_share is None:
        gpu_share = 0.434 if sck_mhz <= 25 else 0.763

    clr_bytes = 38400 + (76800 if clear_z else 0)
    clear_clks = (clr_bytes // cap) * (2 * cap + wr_ovh)

    A = frags / max(ntri, 1)
    h = math.sqrt(2 * A)
    w = A / h
    # Keep Stage A baseline span cost formula for 0% textured parity with `frame()`
    raster_clks = ntri * h * (52 + 6 * w)

    tri_clks_each = tri_fetch_clks(tri_bytes, cap, rd_ovh=rd_ovh)
    tri_clks = ntri * tri_clks_each
    table_clks = (n_objs * (rd_ovh + 2 * 32)) if n_objs > 1 else 0

    tex_bytes_needed = frags * tex_frac * miss_rate
    tex_clks = tex_bytes_needed * tex_read_clks

    total_clks = clear_clks + raster_clks + tri_clks + table_clks + tex_clks
    eff_clks_per_s = gpu_share * sck_mhz * 1e6
    fps_hi = eff_clks_per_s / total_clks
    fps_lo = 0.85 * fps_hi
    return dict(
        sck_mhz=sck_mhz,
        cap=cap,
        tex_frac=tex_frac,
        bpp=bpp,
        miss_rate=miss_rate,
        tri_bytes=tri_bytes,
        n_objs=n_objs,
        clear_clks=clear_clks,
        raster_clks=raster_clks,
        tri_clks=tri_clks,
        table_clks=table_clks,
        tex_clks=tex_clks,
        total_clks=total_clks,
        fps_hi=fps_hi,
        fps_lo=fps_lo,
    )
