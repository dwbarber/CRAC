"""Fairness, priority, and starvation-bound tests for rtl/common/client_mux.sv (T2)."""
import cocotb
from cocotb.triggers import FallingEdge, RisingEdge, Timer

N = 7


def pack_fields(vals, width):
    out = 0
    for i, v in enumerate(vals):
        out |= (v & ((1 << width) - 1)) << (i * width)
    return out


async def reset_dut(dut):
    dut.rst_n.value = 0
    dut.c_valid.value = 0
    dut.c_we.value = 0
    dut.c_addr.value = 0
    dut.c_len.value = 0
    dut.c_wdata.value = 0
    dut.m_ready.value = 0
    dut.m_wready.value = 0
    dut.m_rvalid.value = 0
    dut.m_done.value = 0
    for _ in range(4):
        await RisingEdge(dut.clk)
    dut.rst_n.value = 1
    await RisingEdge(dut.clk)


def setup_unique_client_payloads(dut):
    """Give each client slot i distinct addr/len/we/wdata so mux routing is checked on every grant."""
    addrs = [0x10000 + i * 0x100 for i in range(N)]
    lens = [i for i in range(N)]
    wes = sum(((i & 1) << i) for i in range(N))
    wdatas = [0xA0 + i for i in range(N)]
    dut.c_addr.value = pack_fields(addrs, 25)
    dut.c_len.value = pack_fields(lens, 8)
    dut.c_we.value = wes
    dut.c_wdata.value = pack_fields(wdatas, 8)
    return addrs, lens, wes, wdatas


async def do_one_grant(dut, valid_mask, addrs, lens, wes, wdatas, burst_beats=1, mid_valid_mask=None):
    """Drive c_valid, issue m_ready for 1 cycle, complete burst, return granted slot index."""
    await FallingEdge(dut.clk)
    dut.c_valid.value = valid_mask
    dut.m_ready.value = 1
    dut.m_wready.value = 0
    dut.m_rvalid.value = 0
    dut.m_done.value = 0
    await Timer(1, "ns")

    assert int(dut.m_valid.value) == 1, "m_valid must be 1 when any client requests"
    cr = int(dut.c_ready.value)
    # Exactly one bit set in c_ready
    assert cr != 0 and (cr & (cr - 1)) == 0, f"c_ready must be one-hot, got 0x{cr:x}"
    slot = cr.bit_length() - 1
    assert (valid_mask >> slot) & 1, f"granted slot {slot} was not requesting (mask=0x{valid_mask:x})"

    # Verify muxed request fields match granted slot
    assert int(dut.m_addr.value) == addrs[slot]
    assert int(dut.m_len.value) == lens[slot]
    assert int(dut.m_we.value) == ((wes >> slot) & 1)
    assert int(dut.m_wdata.value) == wdatas[slot]

    # Latch ownership on rising edge
    await RisingEdge(dut.clk)
    await FallingEdge(dut.clk)
    dut.m_ready.value = 0
    if mid_valid_mask is not None:
        dut.c_valid.value = mid_valid_mask

    we = (wes >> slot) & 1
    for b in range(burst_beats):
        is_last = (b == burst_beats - 1)
        dut.m_wready.value = 1 if we else 0
        dut.m_rvalid.value = 0 if we else 1
        dut.m_done.value = 1 if is_last else 0
        await Timer(1, "ns")
        # Owner must remain exclusive during entire burst even if higher-pri slot asserts mid-burst
        assert int(dut.c_ready.value) == 0, "c_ready must stay 0 while busy"
        if we:
            assert int(dut.c_wready.value) == (1 << slot), f"c_wready wrong during burst for slot {slot}"
            assert int(dut.c_rvalid.value) == 0
        else:
            assert int(dut.c_rvalid.value) == (1 << slot), f"c_rvalid wrong during burst for slot {slot}"
            assert int(dut.c_wready.value) == 0
        assert int(dut.c_done.value) == ((1 << slot) if is_last else 0)
        await RisingEdge(dut.clk)
        await FallingEdge(dut.clk)

    dut.m_wready.value = 0
    dut.m_rvalid.value = 0
    dut.m_done.value = 0
    return slot


@cocotb.test(timeout_time=30, timeout_unit="ms")
async def fairness_all_7_slots_rr(dut):
    """HIGH_PRI_0=0: all 7 slots requesting simultaneously over 1,050 grants -> exact 150 each."""
    await reset_dut(dut)
    addrs, lens, wes, wdatas = setup_unique_client_payloads(dut)

    counts = [0] * N
    total_grants = 1050
    all_mask = (1 << N) - 1
    for g in range(total_grants):
        slot = await do_one_grant(dut, all_mask, addrs, lens, wes, wdatas, burst_beats=1)
        assert slot == (g % N), f"grant {g}: expected slot {g % N}, got {slot}"
        counts[slot] += 1

    dut._log.info(f"HIGH_PRI_0=0 grants over {total_grants}: {counts}")
    assert counts == [150] * N, f"unfair grant distribution: {counts}"
    assert max(counts) - min(counts) == 0


@cocotb.test(timeout_time=30, timeout_unit="ms")
async def high_pri_0_saturation_fairness_and_starvation_bound(dut):
    """HIGH_PRI_0=1: strict slot-0 priority, non-preemption mid-burst, and starvation bound over 1,000+ grants."""
    await reset_dut(dut)
    addrs, lens, wes, wdatas = setup_unique_client_payloads(dut)
    all_mask = (1 << N) - 1
    non0_mask = all_mask & ~1

    # 1. Continuous 100% slot-0 saturation: strict priority gives slot 0 all 100 grants
    sat_counts = [0] * N
    for _ in range(100):
        slot = await do_one_grant(dut, all_mask, addrs, lens, wes, wdatas, burst_beats=1)
        sat_counts[slot] += 1
    assert sat_counts[0] == 100 and sum(sat_counts[1:]) == 0, (
        f"HIGH_PRI_0=1 under 100% slot-0 saturation should grant only slot 0, got {sat_counts}"
    )

    # 2. Mid-burst non-preemption: grant slot 1..6 a 4-beat burst, assert slot 0 mid-burst ->
    #    owner holds until m_done, then slot 0 wins the very next grant.
    owner = await do_one_grant(dut, non0_mask, addrs, lens, wes, wdatas, burst_beats=4, mid_valid_mask=all_mask)
    assert owner in range(1, N)
    next_slot = await do_one_grant(dut, all_mask, addrs, lens, wes, wdatas, burst_beats=1)
    assert next_slot == 0, f"slot 0 should win immediately after in-flight burst finishes, got {next_slot}"

    # 3. Slot 0 idle, slots 1..6 all requesting over 1,002 grants -> exact 167 each
    idle0_counts = [0] * N
    prev_slot = None
    for _ in range(1002):
        slot = await do_one_grant(dut, non0_mask, addrs, lens, wes, wdatas, burst_beats=1)
        assert slot != 0
        if prev_slot is not None:
            exp = 1 if prev_slot == N - 1 else prev_slot + 1
            assert slot == exp, f"slots 1..6 RR order broken: prev={prev_slot}, got={slot}"
        prev_slot = slot
        idle0_counts[slot] += 1
    dut._log.info(f"HIGH_PRI_0=1 (slot 0 idle) grants over 1002: {idle0_counts}")
    assert idle0_counts[0] == 0 and idle0_counts[1:] == [167] * (N - 1)

    # 4. Bounded texture (slot 0) duty cycle: burst B=3 grants, cooldown C=1 grant (75% tex load)
    #    over 1,200 grants with all slots 1..6 continuously requesting.
    #    Theoretical starvation bound for any slot i in 1..6:
    #    between consecutive grants of slot i, there are (N-2)=5 other non-0 grants and
    #    at most (N-1)*B = 18 slot-0 grants -> max inter-grant distance <= (N-1)*(B+1) = 24 grants!
    B = 3
    total = 1200
    counts = [0] * N
    last_grant = [-1] * N
    max_gap = [0] * N
    non0_seq = []

    for g in range(total):
        tex_req = (g % (B + 1)) < B
        mask = all_mask if tex_req else non0_mask
        slot = await do_one_grant(dut, mask, addrs, lens, wes, wdatas, burst_beats=1)
        counts[slot] += 1
        if last_grant[slot] >= 0:
            gap = g - last_grant[slot]
            if gap > max_gap[slot]:
                max_gap[slot] = gap
        last_grant[slot] = g
        if slot != 0:
            non0_seq.append(slot)

    dut._log.info(f"HIGH_PRI_0=1 (75% tex load, B={B}) grants over {total}: {counts}, max_gap={max_gap}")
    # Slot 0 gets 900 grants, slots 1..6 get 300 grants total -> 50 each
    assert counts[0] == 900, f"expected 900 tex grants, got {counts[0]}"
    assert counts[1:] == [50] * (N - 1), f"unfair non-0 grants under tex load: {counts[1:]}"
    # Verify rr_ptr was not corrupted by slot-0 preemptions: non0_seq is strictly cyclic mod 6
    for a, b in zip(non0_seq, non0_seq[1:]):
        exp = 1 if a == N - 1 else a + 1
        assert b == exp, f"rr_ptr corrupted across slot-0 preemption: {a} -> {b}"
    # Starvation bound check: every slot 1..6 waited <= (N-1)*(B+1) = 24 grants
    bound = (N - 1) * (B + 1)
    for i in range(1, N):
        assert max_gap[i] == bound, f"slot {i} max gap {max_gap[i]} != exact theoretical bound {bound}"
