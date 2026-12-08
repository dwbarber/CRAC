"""Golden model for rtl/csr/perf_counters.sv (24-bit saturating hardware performance counters)."""
from .csr import CSR

SAT24 = 0xFFFFFF
COUNTER_NAMES = (
    "raster_cyc", "geom_cyc", "tex_stall", "shader_busy",
    "link_p0", "link_p1", "link_p2", "link_p3", "link_p4",
)
COUNTER_ADDRS = (
    CSR["PERF_RASTER_CYC"], CSR["PERF_GEOM_CYC"], CSR["PERF_TEX_STALL"], CSR["PERF_SHADER_BUSY"],
    CSR["PERF_LINK_P0"], CSR["PERF_LINK_P1"], CSR["PERF_LINK_P2"], CSR["PERF_LINK_P3"], CSR["PERF_LINK_P4"],
)


class PerfCounters:
    """Bit-exact cycle model of perf_counters.sv."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.en = 0
        self.auto_freeze = 0
        self.frozen = 0
        self.cnt = [0] * 9

    def read(self, addr: int) -> int:
        if addr == CSR["PERF_CTRL"]:
            return (self.frozen << 3) | (self.auto_freeze << 2) | self.en
        for i, a in enumerate(COUNTER_ADDRS):
            if addr == a:
                return self.cnt[i]
        return 0

    def step(self, events, frame_done: int = 0, wr: int = 0, wdata: int = 0):
        """Advance one core clock.

        events: 9-tuple/list of booleans matching COUNTER_NAMES.
        Write to PERF_CTRL takes effect on this edge (clr clears counters and frozen).
        """
        counting = bool(self.en and not self.frozen)
        if wr:
            self.en = int(wdata) & 1
            clr = (int(wdata) >> 1) & 1
            self.auto_freeze = (int(wdata) >> 2) & 1
            if clr:
                self.cnt = [0] * 9
                self.frozen = 0
            elif self.en == 0:
                self.frozen = 0
            return
        if counting:
            for i in range(9):
                if events[i] and self.cnt[i] < SAT24:
                    self.cnt[i] += 1
            if self.auto_freeze and frame_done:
                self.frozen = 1
