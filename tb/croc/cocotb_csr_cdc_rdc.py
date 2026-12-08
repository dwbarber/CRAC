"""csr_cdc reset contract: a reset of either domain resets both handshake toggles, so a one-sided reset
never launches a spurious CSR access or replays the last CPU write, and a transaction cut by a GPU reset
completes instead of hanging the CPU side."""
import cocotb
from cocotb.triggers import FallingEdge, RisingEdge, Timer


async def txn(dut, we, addr, wdata=0, limit=2000):
    await FallingEdge(dut.clk_cpu)
    dut.m_req.value = 1
    dut.m_we.value = we
    dut.m_addr.value = addr
    dut.m_wdata.value = wdata
    await Timer(1, "ns")
    n = 0
    while not int(dut.m_gnt.value):
        await FallingEdge(dut.clk_cpu)
        await Timer(1, "ns")
        n += 1
        assert n < limit, "no grant"
    await RisingEdge(dut.clk_cpu)
    await FallingEdge(dut.clk_cpu)
    dut.m_req.value = 0
    n = 0
    while not int(dut.m_rvalid.value):
        await FallingEdge(dut.clk_cpu)
        n += 1
        assert n < limit, "no response"
    return int(dut.m_rdata.value)


async def settle(dut, ns=2000):
    await Timer(ns, "ns")


async def pulse(sig, ns=200):
    sig.value = 0
    await Timer(ns, "ns")
    sig.value = 1


@cocotb.test(timeout_time=2, timeout_unit="ms")
async def one_sided_resets(dut):
    for s in (dut.m_req, dut.m_we, dut.m_addr, dut.m_wdata, dut.slow):
        s.value = 0
    dut.rst_cpu_in_n.value = 0
    dut.rst_core_in_n.value = 0
    await Timer(200, "ns")
    dut.rst_cpu_in_n.value = 1
    dut.rst_core_in_n.value = 1
    await settle(dut, 500)

    # Scenario A: odd number of completed transactions (req_tog = ack_tog = 1), then CPU-only reset.
    await txn(dut, 1, 0x010, 0x1111_0001)
    assert int(dut.n_acc.value) == 1
    await pulse(dut.rst_cpu_in_n)
    await settle(dut)
    assert int(dut.n_acc.value) == 1, f"spurious access after CPU-only reset ({int(dut.n_acc.value)} accesses)"

    # Scenario C: CPU toggle at 1 after an odd count, then GPU-only reset: no replay of the last write.
    await txn(dut, 1, 0x014, 0x2222_0002)
    n = int(dut.n_acc.value)
    assert n == 2
    await pulse(dut.rst_core_in_n)
    await settle(dut)
    assert int(dut.n_acc.value) == n, "last CPU write replayed after GPU-only reset"

    # Bridge still works after both events; read back what was written.
    assert await txn(dut, 0, 0x014) == 0x2222_0002
    assert await txn(dut, 0, 0x010) == 0x1111_0001
    n = int(dut.n_acc.value)

    # GPU reset in the middle of a slow transaction: the CPU side completes (no hang), and nothing
    # is replayed afterwards.
    dut.slow.value = 1
    t = cocotb.start_soon(txn(dut, 1, 0x018, 0x3333_0003))
    while int(dut.n_acc.value) == n:
        await RisingEdge(dut.clk_core)
    await Timer(60, "ns")
    await pulse(dut.rst_core_in_n)
    await t
    await settle(dut)
    assert int(dut.n_acc.value) == n + 1, "transaction replayed after GPU reset mid-transaction"
    dut.slow.value = 0
    assert await txn(dut, 0, 0x018) == 0x3333_0003

    # CPU reset in the middle of a slow transaction: no second access, bridge usable afterwards.
    dut.slow.value = 1
    n = int(dut.n_acc.value)
    t = cocotb.start_soon(txn(dut, 1, 0x01C, 0x4444_0004))
    while int(dut.n_acc.value) == n:
        await RisingEdge(dut.clk_core)
    await pulse(dut.rst_cpu_in_n)
    t.kill()
    dut.m_req.value = 0
    await settle(dut)
    assert int(dut.n_acc.value) == n + 1, "extra access after CPU reset mid-transaction"
    dut.slow.value = 0
    await txn(dut, 1, 0x020, 0x5555_0005)
    assert int(dut.last_wdata.value) == 0x5555_0005 and int(dut.last_addr.value) == 0x020

    # CPU request while the GPU side is held in reset waits for the release, then executes once.
    dut.rst_core_in_n.value = 0
    n = int(dut.n_acc.value)
    t = cocotb.start_soon(txn(dut, 1, 0x024, 0x6666_0006))
    await settle(dut, 1000)
    assert int(dut.n_acc.value) == n, "access issued while GPU side in reset"
    dut.rst_core_in_n.value = 1
    await t
    await settle(dut, 500)
    assert int(dut.n_acc.value) == n + 1
    assert int(dut.last_wdata.value) == 0x6666_0006
