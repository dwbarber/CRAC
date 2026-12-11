"""cocotb master for the CRAC CSR bus (OBI subset: req/gnt, rvalid)."""
from cocotb.triggers import RisingEdge, ReadOnly
from cracmodel.csr import CSR

class CsrMaster:
    def __init__(self, dut, clk):
        self.dut, self.clk = dut, clk
        dut.csr_req.value = 0; dut.csr_we.value = 0; dut.csr_addr.value = 0; dut.csr_wdata.value = 0

    async def _xfer(self, addr, we, data=0):
        d = self.dut
        if isinstance(addr, str):
            addr = CSR[addr]
        await RisingEdge(self.clk)
        d.csr_req.value = 1; d.csr_we.value = int(we); d.csr_addr.value = addr; d.csr_wdata.value = data
        while True:
            await ReadOnly()
            g = int(d.csr_gnt.value)
            await RisingEdge(self.clk)
            if g:
                break
        d.csr_req.value = 0
        while True:
            await ReadOnly()
            if int(d.csr_rvalid.value):
                v = int(d.csr_rdata.value)
                await RisingEdge(self.clk)
                return v
            await RisingEdge(self.clk)

    async def write(self, addr, data):
        await self._xfer(addr, True, data)

    async def read(self, addr):
        return await self._xfer(addr, False)
