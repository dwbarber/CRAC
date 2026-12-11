"""Replay a full-chip RTL memory trace (perf/vsim_trace.py) through memsim with changed memory
parameters: texel cache organisation, arbiter policy, extra clients, a second bus.

What is replayed, per frame (raster start B to raster end E):
  * raster (P1): every request with its think time = request clock - previous done. Think times hold
    the raster's compute (setup, walk, header waits) and do not depend on memory, except the colour
    write of a textured span, which waits for the shader: its ready time is recomputed as
    max(previous done + c_prev, shader end + c_tail).
  * shader/texel chain (P4): for textured spans, every texel lookup (u, v, tex_base) in RTL order;
    lookup k+1 comes gap_k clocks after response k (shader run time, measured per lookup). A cache
    model decides hit or miss; a miss reads the cache's fill burst.
  * geometry/walker (P2): replayed with its think times.
  * scanout (P0): analytic FIFO model from the trace's vsync times.
Assumption (documented in the reports): think times that include waits on the geometry engine
(raster header waits, 1-3 % of a frame) are kept as recorded.
"""
from collections import defaultdict
from . import psram, memsim

ST_SP_EVAL, ST_SP_CWR = 13, 16


def load(path):
    ev = []
    with open(path) as f:
        for line in f:
            p = line.split()
            if p:
                ev.append(p)
    return ev


def frames(ev):
    B = [int(e[1]) for e in ev if e[0] == "B"]
    E = [int(e[1]) for e in ev if e[0] == "E"]
    V = [int(e[1]) for e in ev if e[0] == "V"]
    return list(zip(B, E)), V


def requests(ev, port, t0, t1):
    """Group grants of one port into client requests (a request starts at its Q edge)."""
    reqs, cur = [], None
    for e in ev:
        k = e[0]
        if k not in ("Q", "G", "D"):
            continue
        c, p = int(e[1]), int(e[2])
        if p != port or c < t0 or c > t1 + 2000:
            continue
        if k == "Q":
            if cur is not None:
                reqs.append(cur)
            cur = dict(q=c, we=None, addr=None, n=0, done=None, grants=[])
        elif k == "G" and cur is not None:
            we, addr, ln = int(e[3]), int(e[4], 16), int(e[5]) + 1
            if cur["we"] is None:
                cur["we"], cur["addr"] = we, addr
            cur["n"] += ln
            cur["grants"].append(c)
        elif k == "D" and cur is not None:
            cur["done"] = c
    if cur is not None:
        reqs.append(cur)
    return [r for r in reqs if r["done"] is not None and r["q"] <= t1]


class FrameTrace:
    """Everything the replay needs for one frame of an RTL trace."""

    def __init__(self, ev, fidx):
        (fr, V) = frames(ev)
        self.B, self.E = fr[fidx]
        self.V = V
        B, E = self.B, self.E
        self.raster = requests(ev, 1, B, E)
        self.geom = requests(ev, 2, B, E)
        self.tex_reqs = requests(ev, 4, B, E)
        # spans: EVAL entries, texel lookups (X) and responses (Y)
        evals, X, Y = [], [], []
        for e in ev:
            if e[0] == "T" and int(e[2]) == ST_SP_EVAL and B <= int(e[1]) <= E:
                evals.append(int(e[1]))
            elif e[0] == "X" and B <= int(e[1]) <= E:
                X.append((int(e[1]), int(e[2], 16), int(e[3], 16), int(e[4], 16)))
            elif e[0] == "Y" and B <= int(e[1]) <= E:
                Y.append(int(e[1]))
        assert len(X) == len(Y), (len(X), len(Y))
        self.lookups = [(x[0], y, x[1], x[2], x[3]) for x, y in zip(X, Y)]
        self._spans(evals)

    def _spans(self, evals):
        """Attach each textured span (EVAL with lookups) to the raster colour write that follows it."""
        import bisect
        qs = [r["q"] for r in self.raster]
        dones = [r["done"] for r in self.raster]
        by_eval = defaultdict(list)
        for lk in self.lookups:
            i = bisect.bisect_right(evals, lk[0]) - 1
            by_eval[evals[i]].append(lk)
        self.spans = {}                      # raster op index of the colour write -> span dict
        c_prev, c_tail = [], []
        for ev_t, lks in by_eval.items():
            a = bisect.bisect_right(dones, ev_t) - 1           # anchor: last raster op done before EVAL
            w = bisect.bisect_left(qs, lks[-1][1])             # first raster request after the last response
            # the colour write is the first write request after the anchor whose q >= last response
            while w < len(self.raster) and not (self.raster[w]["we"] == 1 and self.raster[w]["q"] >= lks[-1][1]):
                w += 1
            if w >= len(self.raster):
                continue
            gaps = [lks[0][0] - dones[a]] + [lks[k][0] - lks[k - 1][1] for k in range(1, len(lks))]
            sp = dict(anchor=a, gaps=gaps, lk=[(l[2], l[3], l[4]) for l in lks], y_last=lks[-1][1])
            self.spans[w] = sp
            q = self.raster[w]["q"]
            c_prev.append(q - dones[w - 1])
            c_tail.append(q - lks[-1][1])
        # constants: the write follows the previous op by c_prev when not shader-bound, and the last
        # texel response by c_tail when shader-bound (mode of the smaller of the two)
        from collections import Counter
        self.c_prev = Counter(c for c, t in zip(c_prev, c_tail) if c <= t).most_common(1)
        self.c_tail = Counter(t for c, t in zip(c_prev, c_tail) if t < c).most_common(1)
        self.c_prev = self.c_prev[0][0] if self.c_prev else 3
        self.c_tail = self.c_tail[0][0] if self.c_tail else 16

    def summary(self):
        return dict(raster_cycles=self.E - self.B, raster_reqs=len(self.raster), geom_reqs=len(self.geom),
                    lookups=len(self.lookups), tex_reads=len(self.tex_reqs), tex_spans=len(self.spans),
                    c_prev=self.c_prev, c_tail=self.c_tail)


# ------------------------------------------------------------------ texel caches
class TexCache:
    """Texel cache models. lookup() -> None on hit, else (fill_addr, fill_bytes).

    kind 'none'    : every lookup reads 1 byte (no cache)
    kind 'rtl1'    : current tex_fetch: 1-byte last-read register
    kind 'line1d'  : linear layout, lines of line_bytes, sets x ways (LRU)
    kind 'block'   : tiled layout of bw x bh texel blocks (4 bpp), sets x ways (LRU)
    """

    def __init__(self, kind="rtl1", line_bytes=16, bw=4, bh=4, sets=1, ways=1, hit_lat=1):
        self.kind, self.line_bytes, self.bw, self.bh = kind, line_bytes, bw, bh
        self.sets, self.ways, self.hit_lat = sets, ways, hit_lat
        self.reset()

    def reset(self):
        self.tags = [[] for _ in range(self.sets)]
        self.last = None
        self.hits = self.misses = 0

    @property
    def fill_bytes(self):
        if self.kind in ("none", "rtl1"):
            return 1
        if self.kind == "line1d":
            return self.line_bytes
        return self.bw * self.bh // 2

    @property
    def data_bits(self):
        if self.kind == "none":
            return 0
        if self.kind == "rtl1":
            return 8
        return self.sets * self.ways * self.fill_bytes * 8

    def _lru(self, s, tag):
        lst = self.tags[s]
        if tag in lst:
            lst.remove(tag)
            lst.insert(0, tag)
            self.hits += 1
            return True
        lst.insert(0, tag)
        del lst[self.ways:]
        self.misses += 1
        return False

    def lookup(self, u, v, base):
        if self.kind == "none":
            self.misses += 1
            return (base + (v << 7) + (u >> 1), 1)
        if self.kind == "rtl1":
            a = base + (v << 7) + (u >> 1)
            if a == self.last:
                self.hits += 1
                return None
            self.last = a
            self.misses += 1
            return (a, 1)
        if self.kind == "line1d":
            a = base + (v << 7) + (u >> 1)
            tag = a // self.line_bytes
            s = tag % self.sets
            if self._lru(s, tag):
                return None
            return (tag * self.line_bytes, self.line_bytes)
        # tiled blocks: tile (tu, tv) of a 256 x 256 texture, bw*bh/2 bytes per tile, row-major tiles
        tu, tv = u // self.bw, v // self.bh
        nb = self.fill_bytes
        tile = tv * (256 // self.bw) + tu
        tag = (base, tile)
        s = (tu ^ (tv * 3)) % self.sets if self.sets > 1 else 0
        if self._lru(s, tag):
            return None
        return (base + tile * nb, nb)


# ------------------------------------------------------------------ replay
def replay(ft: FrameTrace, cache=None, policy="rtl", extra_ports=(), scan_kw=None, sck_div=1,
           route=None, until_pad=4_000_000, tex_port_procs=None):
    """Replay one frame. Returns dict with raster cycles and per-port stats.

    extra_ports: list of (idx, name, [Proc...]) added to the arbiter (e.g. P3 client_mux load).
    route: optional callable(addr) -> bus index for a 2-bus system (see bus2.py); None = 1 bus.
    """
    cache = cache or TexCache("rtl1")
    cache.reset()
    t0 = ft.B
    events = {}

    def raster_proc():
        t = t0
        dones = []
        for i, r in enumerate(ft.raster):
            prev_done = dones[-1] if dones else t0
            think = r["q"] - (ft.raster[i - 1]["done"] if i else ft.B)
            if i in ft.spans:
                tex_end = yield ("wait", ("span", i))
                ready = max(prev_done + ft.c_prev, tex_end + ft.c_tail)
            else:
                ready = prev_done + think
            if any(sp["anchor"] == i for sp in ()):
                pass
            d = yield ("mem", r["we"], r["addr"], r["n"], ready)
            dones.append(d)
            for w in anchor_of.get(i, ()):
                yield ("set", ("anchor", w), d)
        yield ("set", "raster_end", dones[-1] if dones else t0)
        return dones[-1] if dones else t0

    anchor_of = defaultdict(list)
    for w, sp in ft.spans.items():
        anchor_of[sp["anchor"]].append(w)

    def tex_proc():
        for w in sorted(ft.spans):
            sp = ft.spans[w]
            a_done = yield ("wait", ("anchor", w))
            y = None
            for k, (u, v, base) in enumerate(sp["lk"]):
                x = (a_done if k == 0 else y) + sp["gaps"][k]
                miss = cache.lookup(u, v, base)
                if miss is None:
                    y = x + cache.hit_lat
                else:
                    d = yield ("mem", 0, miss[0], miss[1], x + 1)
                    y = d + 2
            yield ("set", ("span", w), y)

    def geom_proc():
        t = t0
        for i, r in enumerate(ft.geom):
            think = r["q"] - (ft.geom[i - 1]["done"] if i else ft.B)
            t = yield ("mem", r["we"], r["addr"], r["n"], (t if i else t0) + think)

    pr = memsim.Proc("raster", raster_proc(), main=True)
    pt = memsim.Proc("tex", tex_proc())
    pg = memsim.Proc("geom", geom_proc())
    vs = [v for v in ft.V if v >= ft.B - 900_000]
    scan = memsim.Scanout(vs, sck_div=sck_div, **(scan_kw or {}))
    if route is None:
        ports = [memsim.Port(1, "raster", [pr]), memsim.Port(2, "geom", [pg])]
        p4 = [pt] + list(tex_port_procs or [])
        ports.append(memsim.Port(4, "tex", p4))
        for idx, name, procs in extra_ports:
            ports.append(memsim.Port(idx, name, procs))
        ports.sort(key=lambda p: p.idx)
        bus = memsim.Bus(ports, scan, policy=policy, sck_div=sck_div)
        for p in ports:
            for q in p.procs:
                bus.start(q, t0)
        bus.t = min(t0, vs[0]) if vs else t0
        bus.run(until=t0 + until_pad)
        end = pr.end_time
        return dict(raster_cycles=(end - t0) if end else None, ports={p.name: dict(p.st) for p in ports},
                    procs={q.name: dict(q.st) for p in ports for q in p.procs},
                    scan=dict(min_slack=scan.min_slack, underruns=scan.underruns, bytes=scan.bytes,
                              busy=scan.busy), bus_busy=bus.busy,
                    hits=cache.hits, misses=cache.misses)
    raise NotImplementedError("2-bus replay lives in perf.bus2")


def fps(raster_cycles, f_core_mhz=psram.F_CORE_FPGA_MHZ):
    """(uncapped fps, vsync-locked fps): the raster starts at swap and the swap waits for vsync."""
    import math
    tv = psram.vsync_period_clocks(f_core_mhz)
    raw = f_core_mhz * 1e6 / raster_cycles
    locked = 60.0 * (f_core_mhz * 1e6 / tv / 60.0) / math.ceil(raster_cycles / tv)
    return raw, locked
