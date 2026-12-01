"""cocotb helpers that drive qpi_phy descriptor ports directly (tb/qpi_phy)."""
from cocotb.triggers import RisingEdge, ReadOnly, NextTimeStep, Timer

FLASH, RAM_A, RAM_B = 0, 1, 2

async def txn(dut, cs, cmd, cmd_q=False, addr=None, addr_q=False, mode=None, dummy=0,
              data_q=False, wbytes=None, nread=0):
    """One CS# transaction. Returns the bytes read."""
    clk = dut.dut.clk
    while True:
        await RisingEdge(clk); await ReadOnly()
        if int(dut.d_ready.value):
            break
    await NextTimeStep()
    dut.d_cs.value = cs; dut.d_cmd.value = cmd; dut.d_cmd_q.value = int(cmd_q)
    dut.d_addr_en.value = int(addr is not None); dut.d_addr.value = addr or 0; dut.d_addr_q.value = int(addr_q)
    dut.d_mode_en.value = int(mode is not None); dut.d_mode.value = mode or 0
    dut.d_dummy.value = dummy; dut.d_data_q.value = int(data_q)
    dut.d_we.value = int(wbytes is not None)
    n = len(wbytes) if wbytes is not None else nread
    dut.d_nbytes.value = n
    wq = list(wbytes or [])
    dut.wdata.value = wq[0] if wq else 0
    dut.d_valid.value = 1
    await RisingEdge(clk)
    dut.d_valid.value = 0
    got = []
    while True:
        await ReadOnly()
        take = int(dut.w_take.value)        # PHY latches wdata at the coming edge
        if int(dut.rvalid.value):
            v = dut.rdata.value
            got.append(int(v) if v.is_resolvable else -1)
        is_done = int(dut.done.value)
        if is_done:
            await RisingEdge(clk)          # leave the read-only phase before returning
            break
        await RisingEdge(clk)
        if take:                            # that byte is consumed now; present the next
            wq.pop(0)
            if wq:
                dut.wdata.value = wq[0]
    return got

async def psram_power_up(dut, wait_us=151):
    await Timer(wait_us, "us")
    ids = {}
    for cs in (RAM_A, RAM_B):
        await txn(dut, cs, 0x66)
        await txn(dut, cs, 0x99)
        ids[cs] = await txn(dut, cs, 0x9F, addr=0, nread=2)
        await txn(dut, cs, 0x35)
    return ids

async def qpi_write(dut, cs, addr, data):
    await txn(dut, cs, 0x38, cmd_q=True, addr=addr, addr_q=True, data_q=True, wbytes=data)

async def qpi_read(dut, cs, addr, n):
    return await txn(dut, cs, 0xEB, cmd_q=True, addr=addr, addr_q=True, dummy=6, data_q=True, nread=n)

def errors(dut):
    return {"ram_a": int(dut.pmod.ram_a.err_total.value), "ram_b": int(dut.pmod.ram_b.err_total.value),
            "flash": int(dut.flash.err_total.value)}
