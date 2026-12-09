"""Shared by the slide_seq bench and its Python reference: test scripts and a deterministic fake CSR slave."""
import standalone as sa

MARK = 0x3F0                     # unused CSR offset the scripts write as a "done" marker


def scripts():
    regs = [(k, 15 - k) for k in range(16)]
    timeout = [(sa.OP_WAITCLR << 28) | (1 << 12) | 0x3F4, 1] + sa.wr(MARK, 0x7)    # never clears: 4096-cycle timeout
    delay = [(sa.OP_DELAY << 28) | 300] + sa.wr(MARK, 0x9)
    return [
        sa.static_ops(sa.FLASH_BASE, regs)[:-1] + sa.wr(MARK, 0x1) + [0],      # 0: still slide
        [sa.OP_RESET << 28] + sa.wr(MARK, 0x2) + [0],                        # 1: live (RESET)
        sa.static_ops(sa.FLASH_BASE + sa.SLOT, regs, 0x3010)[:-1] + sa.wr(MARK, 0x3) + [0],  # 2: still + scan cfg
        timeout + delay + [0],                                                # 3: timeout + delay
        sa.copy(sa.FLASH_BASE, 0x120_0000, 40, 0x121_0000) + sa.copy(sa.FLASH_BASE + 64, 0x104_0000, 12)
        + sa.wr(MARK, 0xC) + [0],                                             # 4: COPY (two dsts, one dst)
    ]


class FakeCsr:
    """CSR slave whose read values depend only on the access sequence (so RTL and reference agree)."""

    def __init__(self):
        self.regs = {sa.R["CTRL"]: 0x00FF_0425, 0x3F4: 1}
        self.geom_left = 0
        self.raster_left = 0
        self.vs = 0
        self.log = []
        self.mem = {sa.FLASH_BASE + 4 * k: 0x1000_0000 + k for k in range(32)}
        self.p3 = 0

    def wr(self, a, v):
        a = sa.R.get(a, a) if isinstance(a, str) else a
        self.log.append((a, v & 0xFFFF_FFFF))
        if a == sa.R["CTRL"]:
            old = self.regs.get(a, 0)
            if (old & sa.GEOM_EN) and not (v & sa.GEOM_EN):
                self.geom_left = 3
            if v == sa.CTRL_STOP and (old & 1):
                self.raster_left = 2
        if a == sa.R["PORT3_ADDR"]:
            self.p3 = v & 0x1FF_FFFF
        elif a == sa.R["PORT3_WDATA"]:
            self.mem[self.p3] = v & 0xFFFF_FFFF
            self.p3 += 4
        self.regs[a] = v & 0xFFFF_FFFF

    def rd(self, a):
        a = sa.R.get(a, a) if isinstance(a, str) else a
        if a == sa.R["STATUS"]:
            v = (0x100 if self.geom_left else 0) | (0x2 if self.raster_left else 0)
            self.geom_left = max(0, self.geom_left - 1)
            self.raster_left = max(0, self.raster_left - 1)
            return v
        if a == sa.R["PORT3_RDATA"]:
            v = self.mem.get(self.p3, 0)
            self.p3 += 4
            return v
        if a == sa.R["VSYNC_COUNT"]:
            self.vs += 1
            return self.vs // 3
        return self.regs.get(a, 0)

    def reset(self):
        """What a core reset + flash boot leaves behind (geometry on again)."""
        self.regs = {sa.R["CTRL"]: 0x00FF_0425, 0x3F4: 1}
        self.geom_left = self.raster_left = 0
        self.p3 = 0
