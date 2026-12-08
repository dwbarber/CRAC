"""Plan-driven cocotb runner for tb_rt_fx.sv.

The pytest side writes plan.json (a list of steps) into the sim directory; this module executes
the steps in order on one simulation and writes results.json. Steps:
  ["w", addr, data]                      CSR write
  ["r", addr, tag]                       CSR read -> res[tag] (int)
  ["go", addr, val, irq_bit, tag, timeout_us, during, w1c]
                                         CSR write that starts a unit, then wait for irq (IRQ_EXT_EN
                                         must enable irq_bit). `during` = [[addr, val], ...] CSR writes
                                         issued while the unit is busy. Then reads `addr` and
                                         IRQ_EXT_STATUS, writes w1c to addr (done clear) and W1Cs
                                         the IRQ bit.
                                         res[tag] = dict(cycles, cs, ctrl, irq_status, timeout)
  ["dump", lo, hi, tag]                  chip A bytes [lo, hi] -> res[tag] (hex string)
  ["underrun", tag]                      res[tag] = dict(sticky, count)
"""
import json
import cocotb
from cocotb.triggers import FallingEdge, First, RisingEdge, Timer
from cracmodel.csr import CSR


async def csr_rw(dut, we, addr, wdata=0):
    await FallingEdge(dut.clk_core)
    dut.csr_req.value = 1
    dut.csr_we.value = we
    dut.csr_addr.value = addr
    dut.csr_wdata.value = wdata & 0xFFFFFFFF
    await Timer(1, "ns")
    while not int(dut.csr_gnt.value):
        await FallingEdge(dut.clk_core)
        await Timer(1, "ns")
    await RisingEdge(dut.clk_core)
    await FallingEdge(dut.clk_core)
    dut.csr_req.value = 0
    while not int(dut.csr_rvalid.value):
        await FallingEdge(dut.clk_core)
    return int(dut.csr_rdata.value)


def _parse_memh(text: str) -> bytes:
    out = bytearray()
    for line in text.splitlines():
        s = line.split("//")[0].strip()
        if not s or s.startswith("@"):
            continue
        for tok in s.split():
            out.append(int(tok, 16))
    return bytes(out)


async def dump(dut, lo, hi):
    await FallingEdge(dut.clk_core)
    dut.dump_lo.value = lo
    dut.dump_hi.value = hi
    dut.dump_pulse.value = 1
    await RisingEdge(dut.clk_core)
    await FallingEdge(dut.clk_core)
    dut.dump_pulse.value = 0
    await Timer(1, "ns")
    with open("dump.mem") as f:
        data = _parse_memh(f.read())
    assert len(data) == hi - lo + 1, f"dump {lo:#x}..{hi:#x}: got {len(data)} bytes"
    return data.hex()


@cocotb.test(timeout_time=2000, timeout_unit="sec")
async def rt_fx_plan(dut):
    """Execute plan.json on crac_core + RT frame unit and record results.json."""
    with open("plan.json") as f:
        plan = json.load(f)
    dut.rst_n.value = 0
    dut.csr_req.value = 0
    dut.csr_we.value = 0
    dut.csr_addr.value = 0
    dut.csr_wdata.value = 0
    dut.dump_pulse.value = 0
    dut.dump_lo.value = 0
    dut.dump_hi.value = 0
    await Timer(200, "ns")
    dut.rst_n.value = 1
    while not int(dut.mem_ready.value):
        await Timer(1, "us")

    res = {}
    for step in plan:
        op = step[0]
        if op == "w":
            await csr_rw(dut, 1, step[1], step[2])
        elif op == "r":
            res[step[2]] = await csr_rw(dut, 0, step[1])
        elif op == "go":
            _, addr, val, irq_bit, tag, timeout_us, during, w1c = step
            cs0 = int(dut.a_cs_cnt.value)
            await csr_rw(dut, 1, addr, val)
            c0 = int(dut.cyc.value)
            for a, v in during:
                await csr_rw(dut, 1, a, v)
            timeout = False
            if not int(dut.irq.value):
                t = Timer(timeout_us, "us")
                got = await First(RisingEdge(dut.irq), t)
                timeout = got is t
            for _ in range(2):              # irq_cyc latches on the clock after the irq edge
                await RisingEdge(dut.clk_core)
            await Timer(1, "ns")
            r = dict(cycles=int(dut.irq_cyc.value) - c0, cs=int(dut.a_cs_cnt.value) - cs0, timeout=timeout)
            r["ctrl"] = await csr_rw(dut, 0, addr)
            r["irq_status"] = await csr_rw(dut, 0, CSR["IRQ_EXT_STATUS"])
            if timeout:
                try:
                    u = dut.dut.g_rt.u_rt
                    r["rt_st"] = int(u.st.value)
                except Exception:  # noqa: BLE001 - debug info only
                    pass
            await csr_rw(dut, 1, addr, w1c)
            await csr_rw(dut, 1, CSR["IRQ_EXT_STATUS"], 1 << irq_bit)
            res[tag] = r
            if timeout:
                dut._log.error(f"{tag}: timeout after {timeout_us} us: {r}")
        elif op == "dump":
            res[step[3]] = await dump(dut, step[1], step[2])
        elif op == "underrun":
            res[step[1]] = dict(sticky=int(dut.dbg_underrun.value),
                                count=await csr_rw(dut, 0, CSR["UNDERRUN_COUNT"]))
        else:
            raise ValueError(f"unknown plan op {op!r}")
        with open("results.json", "w") as f:
            json.dump(res, f)
    await Timer(100, "ns")
