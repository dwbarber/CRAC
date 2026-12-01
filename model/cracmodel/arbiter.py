"""Pixel-clock-accurate arbiter and frame timing models."""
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
