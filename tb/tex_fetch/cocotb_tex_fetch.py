"""Drives tex_fetch with random lookups and checks every texel, every PSRAM request and the
cache: hits issue no request, misses issue exactly one 1-byte read at tex_base + {v, u[7:1]},
frame_clear forces the next lookup to memory. Memory stalls on req_ready, has random latency,
and asserts done with the data byte or some cycles after it."""
import os, random
import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, ReadOnly, Timer

TEX = 0x180_0000

def texel(mem, base, u, v):
    b = mem.get(base + (v << 7) + (u >> 1), 0)
    return (b >> 4) if (u & 1) else (b & 15)

async def memory(dut, mem, rng, log):
    dut.m_req_ready.value = 0; dut.m_rvalid.value = 0; dut.m_done.value = 0; dut.m_rdata.value = 0
    while True:
        await RisingEdge(dut.clk)
        dut.m_rvalid.value = 0; dut.m_done.value = 0
        dut.m_req_ready.value = int(rng.random() < 0.5)
        await ReadOnly()
        if not (dut.m_req_valid.value and dut.m_req_ready.value):
            continue
        addr, ln = int(dut.m_req_addr.value), int(dut.m_req_len.value)
        assert ln == 0, f"texel read must be 1 byte, len={ln}"
        log.append(addr)
        await RisingEdge(dut.clk)
        dut.m_req_ready.value = 0
        for _ in range(rng.randrange(0, 6)):
            await RisingEdge(dut.clk)
        dut.m_rvalid.value = 1; dut.m_rdata.value = mem.get(addr, 0)
        late = rng.random() < 0.4
        dut.m_done.value = int(not late)
        if late:
            await RisingEdge(dut.clk)
            dut.m_rvalid.value = 0; dut.m_rdata.value = rng.randrange(256)   # garbage after the byte
            for _ in range(rng.randrange(0, 3)):
                await RisingEdge(dut.clk)
            dut.m_done.value = 1

@cocotb.test()
async def lookups(dut):
    rng = random.Random(int(os.environ.get("SEED", 1)))
    mem = {}
    bases = [TEX, TEX + 0x8000, TEX + 0x7F80]
    for b in bases:
        for a in range(b, b + 0x8000):
            mem[a] = rng.randrange(256)
    cocotb.start_soon(Clock(dut.clk, 10, "ns").start())
    dut.rst_n.value = 0; dut.req_valid.value = 0; dut.frame_clear.value = 0; dut.tiled_en.value = 0
    dut.tex_base.value = TEX; dut.req_u.value = 0; dut.req_v.value = 0; dut.req_lod.value = 0
    log = []
    cocotb.start_soon(memory(dut, mem, rng, log))
    await Timer(30, "ns"); dut.rst_n.value = 1
    await RisingEdge(dut.clk)

    cached = None                       # address of the byte the DUT should hold
    u = v = 0; base = TEX
    hits = misses = clears = 0
    for n in range(2500):
        r = rng.random()
        if r < 0.35:   u ^= 1                                   # other nibble of the same byte: hit
        elif r < 0.55: pass                                     # same texel again: hit
        elif r < 0.75: u = (u + 1) & 255                        # walk along a span (wraps 255 -> 0)
        elif r < 0.80: u, v = rng.choice((0, 255)), rng.choice((0, 255))
        elif r < 0.83: base = rng.choice(bases)
        else:          u, v = rng.randrange(256), rng.randrange(256)
        if rng.random() < 0.03:                                 # frame start invalidates the byte
            dut.frame_clear.value = 1
            await RisingEdge(dut.clk)
            dut.frame_clear.value = 0
            cached = None; clears += 1
        for _ in range(rng.randrange(0, 3)):
            await RisingEdge(dut.clk)
        addr = base + (v << 7) + (u >> 1)
        nlog = len(log)
        dut.tex_base.value = base; dut.req_u.value = u; dut.req_v.value = v; dut.req_valid.value = 1
        await RisingEdge(dut.clk)
        dut.req_valid.value = 0
        for _ in range(200):
            await ReadOnly()
            if dut.resp_valid.value:
                break
            await RisingEdge(dut.clk)
        else:
            assert False, f"lookup {n}: no response"
        got, want = int(dut.texel_data.value), texel(mem, base, u, v)
        assert got == want, f"lookup {n} base={base:x} u={u} v={v}: texel {got} want {want}"
        if addr == cached:
            assert len(log) == nlog, f"lookup {n}: cache hit went to memory"
            hits += 1
        else:
            assert log[nlog:] == [addr], f"lookup {n}: requests {[hex(a) for a in log[nlog:]]} want [{addr:#x}]"
            misses += 1
        cached = addr
        await RisingEdge(dut.clk)
        assert not dut.busy.value, "busy after the response"
    dut._log.info(f"{hits} hits, {misses} misses, {clears} frame clears")
    assert hits > 500 and misses > 500 and clears > 20
