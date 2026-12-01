"""cocotb driver for one mem-port client of psram_ctrl (flattened port index i)."""
from cocotb.triggers import RisingEdge, ReadOnly

class MemPort:
    def __init__(self, dut, i, np=5):
        self.dut, self.i, self.np = dut, i, np
        self.clk = dut.clk

    def _set(self, name, width, value):
        sig = getattr(self.dut, name)
        cur = int(sig.value) if sig.value.is_resolvable else 0
        mask = ((1 << width) - 1) << (self.i * width)
        sig.value = (cur & ~mask) | ((value & ((1 << width) - 1)) << (self.i * width))

    def _get(self, name, width=1):
        return (int(getattr(self.dut, name).value) >> (self.i * width)) & ((1 << width) - 1)

    async def access(self, addr, n=None, wbytes=None):
        """Read n bytes or write wbytes at addr (unified 25-bit address). Returns read bytes."""
        we = wbytes is not None
        n = len(wbytes) if we else n
        assert 1 <= n <= 256
        wq = list(wbytes or [])
        await RisingEdge(self.clk)
        self._set("req_we", 1, int(we)); self._set("req_addr", 25, addr); self._set("req_len", 8, n - 1)
        self._set("wdata", 8, wq[0] if wq else 0)
        self._set("req_valid", 1, 1)
        while True:
            await ReadOnly()
            acc = self._get("req_ready")
            await RisingEdge(self.clk)
            if acc:
                break
        self._set("req_valid", 1, 0)
        got = []
        while True:
            await ReadOnly()
            take, rv, dn = self._get("wready"), self._get("rvalid"), self._get("done")
            if rv:
                v = self.dut.rdata.value
                got.append(int(v) if v.is_resolvable else -1)
            await RisingEdge(self.clk)
            if take:
                wq.pop(0)
                self._set("wdata", 8, wq[0] if wq else 0)
            if dn:
                return got
