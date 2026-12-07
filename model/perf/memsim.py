"""Event-driven model of the CRAC memory system: psram_ctrl arbiter, per-port burst splitters,
an optional round-robin client_mux, and the scanout DMA with an analytic FIFO.

Time unit: core clocks. A bus is free at time t; among the requests ready at t it grants one
sub-burst per psram.split(), the sub-burst occupies the bus for psram.busy_clocks(), and its done
pulse is at grant + psram.done_offset(). Policies:
  'rtl'    : P0 strict priority, P1..P(N-1) round robin per sub-burst (current psram_ctrl).
  'strict' : fixed priority by port index (the plan's scanout > raster > geometry > client_mux).

Clients are generator processes. A process yields commands and is resumed with a time:
  ('mem', we, addr, nbytes, ready) -> resumed with the done time of the last sub-burst
  ('wait', key)                    -> resumed with the time the event was set
  ('set', key, time)               -> resumed immediately (value None)
Processes that never finish (saturating loads) stop being served once every 'main' process ends
or the 'until' time passes.
"""
from collections import defaultdict
from . import psram


class Proc:
    def __init__(self, name, gen, main=False):
        self.name, self.gen, self.main = name, gen, main
        self.done = False
        self.req = None          # [ready, we, subs, idx, t_first_ready]
        self.port = None
        self.end_time = None
        self.st = defaultdict(int)


class Port:
    """One arbiter port. Members > 1 means a round-robin client_mux in front of the port."""

    def __init__(self, idx, name, procs, mux_latency=0):
        self.idx, self.name, self.procs = idx, name, list(procs)
        for p in self.procs:
            p.port = self
        self.rr = len(self.procs) - 1
        self.active = None       # proc whose request owns the port's splitter
        self.mux_latency = mux_latency if len(self.procs) > 1 else 0
        self.st = defaultdict(int)

    def ready_time(self):
        if self.active is not None:
            return self.active.req[0]
        ts = [p.req[0] + self.mux_latency for p in self.procs if p.req is not None]
        return min(ts) if ts else None

    def pick(self, t):
        if self.active is not None:
            return self.active
        n = len(self.procs)
        for k in range(1, n + 1):
            p = self.procs[(self.rr + k) % n]
            if p.req is not None and p.req[0] + self.mux_latency <= t:
                self.rr = (self.rr + k) % n
                self.active = p
                return p
        return None


class Scanout:
    """scanout_dma + async FIFO + pix_out consumption. Frame k starts at vsync_times[k].

    Request rule (scanout_dma): issue when issued - popped <= wm and issued - popped + n <= depth;
    popped is seen through the FIFO's gray-pointer sync (cdc clocks late). Byte j of the frame is
    consumed at pixel (35 + j // 160) * 800 + 4 * (j % 160) after vs_start (pix_out: vs_start at
    line 490, need at hc % 4 == 0 in active lines).
    """

    def __init__(self, vsync_times, f_core_mhz=psram.F_CORE_FPGA_MHZ, chunk=16, wm=48,
                 depth=psram.SCAN_FIFO_DEPTH, cdc=3, sync_lat=3, sck_div=1, lines=480):
        self.vs = list(vsync_times)
        self.r = f_core_mhz / psram.F_PIX_MHZ
        self.chunk, self.wm, self.depth, self.cdc, self.sync_lat = chunk, wm, depth, cdc, sync_lat
        self.sck_div = sck_div
        self.total = lines * psram.SRC_ROW_BYTES
        self.k = 0               # frame index
        self.issued = 0
        self.min_slack = float("inf")
        self.underruns = 0
        self.bytes = 0
        self.grants = 0
        self.busy = 0

    def _vs_pix0(self, k):
        return self.vs[k] - self.sync_lat        # vs_start in core clocks

    def pop_time(self, k, j):
        p = (35 + j // psram.SRC_ROW_BYTES) * psram.H_TOTAL + 4 * (j % psram.SRC_ROW_BYTES)
        return self._vs_pix0(k) + p * self.r

    def _n(self):
        col = self.issued % psram.SRC_ROW_BYTES
        return min(self.chunk, psram.SRC_ROW_BYTES - col)

    def ready_time(self, t):
        """Earliest time >= vsync of the current frame at which the DMA has a request pending."""
        while self.k < len(self.vs) and (self.issued >= self.total) and self.k + 1 < len(self.vs) and t >= self.vs[self.k + 1]:
            self.k += 1
            self.issued = 0
        if self.k >= len(self.vs) or self.issued >= self.total:
            if self.k + 1 < len(self.vs):
                return self.vs[self.k + 1]          # next frame start
            return None
        n = self._n()
        need_popped = self.issued - min(self.wm, self.depth - n)
        t0 = self.vs[self.k]
        if need_popped <= 0:
            return t0
        return max(t0, self.pop_time(self.k, need_popped - 1) + self.cdc)

    def advance_frame_if_needed(self, t):
        if self.issued >= self.total and self.k + 1 < len(self.vs) and t >= self.vs[self.k + 1]:
            self.k += 1
            self.issued = 0

    def grant(self, t):
        n = self._n()
        offs = psram.byte_arrival_offsets(n, self.sck_div)
        for i in range(n):
            s = self.pop_time(self.k, self.issued + i) - (t + offs[i] + self.cdc)
            if s < self.min_slack:
                self.min_slack = s
            if s < 0:
                self.underruns += 1
        self.issued += n
        self.bytes += n
        self.grants += 1
        d = psram.busy_clocks(False, n, self.sck_div)
        self.busy += d
        return d


class Bus:
    def __init__(self, ports, scanout=None, policy="rtl", sck_div=1, cap=None, cs_gap=1):
        self.ports = ports                       # list of Port (index 1..); port 0 is scanout
        self.scan = scanout
        self.policy = policy
        self.sck_div, self.cs_gap = sck_div, cs_gap
        self.cap = cap or psram.cap_for(sck_div)
        self.events, self.waiters = {}, defaultdict(list)
        self.rr_last = 0
        self.t = 0
        self.busy = 0

    # -------------------------------------------------------------- process plumbing
    def start(self, proc, t=0):
        self._advance(proc, t)

    def _advance(self, proc, value):
        while True:
            try:
                cmd = proc.gen.send(value)
            except StopIteration:
                proc.done = True
                proc.end_time = value
                return
            op = cmd[0]
            if op == "mem":
                _, we, addr, n, ready = cmd
                subs = psram.split(addr, n, self.cap)
                proc.req = [ready, we, subs, 0, ready]
                return
            if op == "wait":
                if cmd[1] in self.events:
                    value = self.events[cmd[1]]
                    continue
                self.waiters[cmd[1]].append(proc)
                return
            if op == "set":
                self.events[cmd[1]] = cmd[2]
                for w in self.waiters.pop(cmd[1], []):
                    self._advance(w, cmd[2])
                value = None
                continue
            raise ValueError(cmd)

    # -------------------------------------------------------------- arbitration
    def _choose(self, t):
        if self.scan is not None:
            rt = self.scan.ready_time(t)
            if rt is not None and rt <= t:
                return 0
        cands = [p for p in self.ports if (p.ready_time() is not None and p.ready_time() <= t)]
        cands = [p for p in cands if p.pick(t) is not None] if cands else []
        if not cands:
            return None
        if self.policy == "strict":
            return min(cands, key=lambda p: p.idx)
        n = max(p.idx for p in self.ports)
        best = None
        for p in cands:
            d = (p.idx - self.rr_last - 1) % n
            if best is None or d < best[0]:
                best = (d, p)
        return best[1]

    def _next_time(self, t):
        ts = []
        if self.scan is not None:
            rt = self.scan.ready_time(t)
            if rt is not None:
                ts.append(rt)
        for p in self.ports:
            rt = p.ready_time()
            if rt is not None:
                ts.append(rt)
        return min(ts) if ts else None

    def run(self, until=None):
        t = self.t
        mains = [pr for p in self.ports for pr in p.procs if pr.main]
        while True:
            if mains and all(pr.done for pr in mains):
                break
            if until is not None and t >= until:
                break
            sel = self._choose(t)
            if sel is None:
                nt = self._next_time(t)
                if nt is None:
                    break
                t = max(t + 1, int(nt + 0.999999)) if nt > t else t + 1
                continue
            if sel == 0:
                d = self.scan.grant(t)
                self.busy += d
                t += d
                continue
            port = sel
            proc = port.pick(t)
            ready, we, subs, i, t_first = proc.req
            addr, n = subs[i]
            d = psram.busy_clocks(we, n, self.sck_div, self.cs_gap)
            done = t + d - max(1, self.cs_gap)
            port.st["bytes"] += n
            port.st["grants"] += 1
            port.st["busy"] += d
            port.st["wait"] += t - ready
            port.st["max_wait"] = max(port.st["max_wait"], t - ready)
            proc.st["bytes"] += n
            proc.st["grants"] += 1
            proc.st["wait"] += t - ready
            self.busy += d
            if self.policy != "strict":
                self.rr_last = port.idx
            t += d
            if i + 1 < len(subs):
                proc.req = [done + 1, we, subs, i + 1, t_first]
            else:
                proc.req = None
                port.active = None
                proc.st["reqs"] += 1
                proc.st["lat"] += done - t_first
                self._advance(proc, done)
        self.t = t
        return t


# ------------------------------------------------------------------ simple client processes
def saturating(we, addr0, nbytes, think=1, stride=None, limit=None):
    """A client that always has the next request ready `think` clocks after the last done."""
    t, a, k = 0, addr0, 0
    stride = nbytes if stride is None else stride
    while limit is None or k < limit:
        t = yield ("mem", we, a, nbytes, t)
        t += think
        a += stride
        k += 1


def chain(ops, t0=0):
    """Replay a list of (think, we, addr, nbytes): each request `think` after the previous done."""
    t = t0
    for think, we, addr, n in ops:
        t = yield ("mem", we, addr, n, t + think)
    return t
